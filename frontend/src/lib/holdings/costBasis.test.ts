import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { HeldInstrument, Position } from '#lib/types.js';
import CostBasisDialog from './CostBasisDialog.svelte';
import CostBasisFields from './CostBasisFields.svelte';
import HoldingDetails from './HoldingDetails.svelte';
import HoldingsList from './HoldingsList.svelte';
import {
	canUsePerShare,
	defaultCostTarget,
	impliedCostPreview,
	isShortPosition,
	missingCostPositions,
	parseCostInput,
	validateCostInput
} from './costBasis.js';

afterEach(() => {
	setLanguage('en');
});

function makePosition(fields: Partial<Position> = {}): Position {
	return {
		owner: 'Lukas',
		account: 'IBKR USD',
		quantity: '10',
		price: '55',
		price_day: '2026-09-30',
		price_is_trade: false,
		value_native: '550.00',
		value: '495.00',
		cost_native: null,
		gain_native: null,
		gain_percent: null,
		cost_source: 'unknown',
		cost_date: null,
		cost_note: '',
		returns: null,
		...fields
	};
}

function makeHolding(symbol: string, fields: Partial<HeldInstrument> = {}): HeldInstrument {
	const positions = fields.positions ?? [makePosition()];
	return {
		symbol,
		name: '',
		asset: 'ETFs',
		type: 'etf',
		currency: 'USD',
		maturity: null,
		price_is_trade: false,
		value: '495.00',
		share: '50.0',
		cost: null,
		gain: null,
		return_percent: null,
		cost_source: 'unknown',
		returns: null,
		positions,
		...fields
	};
}

describe('costBasis helpers', () => {
	it('disables per-share mode on options and short, zero, or unknown-quantity positions', () => {
		expect(canUsePerShare({ type: 'etf' }, { quantity: '10' })).toBe(true);
		expect(canUsePerShare({ type: 'option' }, { quantity: '2' })).toBe(false);
		expect(canUsePerShare({ type: 'stock' }, { quantity: '-5' })).toBe(false);
		expect(canUsePerShare({ type: 'stock' }, { quantity: '0' })).toBe(false);
		expect(canUsePerShare({ type: 'stock' }, { quantity: null })).toBe(false);
		expect(isShortPosition({ quantity: '-1' })).toBe(true);
		expect(isShortPosition({ quantity: '1' })).toBe(false);
		expect(isShortPosition({ quantity: null })).toBe(false);
	});

	it('parses and validates total vs per-share cost inputs', () => {
		const etf = { type: 'etf' };
		const longPos = { quantity: '10' };
		const shortPos = { quantity: '-1' };

		expect(parseCostInput('1250.50')).toBe(1250.5);
		expect(parseCostInput(' -910 ')).toBe(-910);
		expect(parseCostInput('abc')).toBeNull();
		expect(parseCostInput('')).toBeNull();

		expect(validateCostInput('', 'total', etf, longPos)).toBe('holdings.costBasisErrorRequired');
		expect(validateCostInput('nope', 'total', etf, longPos)).toBe('holdings.costBasisErrorNumber');
		expect(validateCostInput('1.1234567891', 'total', etf, longPos)).toBe(
			'holdings.costBasisErrorPrecision'
		);
		expect(validateCostInput('-10', 'total', etf, longPos)).toBe('holdings.costBasisErrorNegative');
		expect(validateCostInput('-10', 'per_share', etf, longPos)).toBe(
			'holdings.costBasisErrorNegative'
		);
		expect(validateCostInput('0', 'total', etf, longPos)).toBeNull();
		expect(validateCostInput('50.25', 'per_share', etf, longPos)).toBeNull();
		expect(validateCostInput('-910', 'total', { type: 'option' }, shortPos)).toBeNull();
		expect(validateCostInput('10', 'per_share', { type: 'option' }, longPos)).toBe(
			'holdings.costBasisErrorNumber'
		);
	});

	it('computes live implied total and per-share previews', () => {
		const etf = { type: 'etf' };
		const pos = { quantity: '10' };
		expect(impliedCostPreview('52.5', 'per_share', etf, pos)).toEqual({
			kind: 'total',
			amount: '525.00'
		});
		expect(impliedCostPreview('500', 'total', etf, pos)).toEqual({
			kind: 'per_share',
			amount: '50.00'
		});
		expect(impliedCostPreview('-10', 'total', etf, pos)).toBeNull();
		expect(impliedCostPreview('50', 'total', { type: 'option' }, pos)).toBeNull();
	});

	it('finds missing-cost positions and picks best default cost target', () => {
		const known = makePosition({
			account: 'Revolut USD',
			cost_native: '100.00',
			cost_source: 'trades'
		});
		const unknown = makePosition({ account: 'IBKR USD', cost_source: 'unknown' });
		const manual = makePosition({
			account: 'Typed Broker',
			cost_native: '200.00',
			cost_source: 'manual'
		});
		const hMixed = makeHolding('WIDG', { cost_source: 'unknown', positions: [known, unknown] });
		const hManual = makeHolding('TYPD', {
			cost_source: 'manual',
			cost: '200.00',
			gain: '50.00',
			positions: [manual]
		});

		expect(missingCostPositions([hMixed, hManual])).toEqual([
			{ holding: hMixed, position: unknown }
		]);
		expect(defaultCostTarget(hMixed).position).toBe(unknown);
		expect(defaultCostTarget(hManual).position).toBe(manual);
	});
});

describe('HoldingsList and HoldingDetails cost basis UI', () => {
	it('renders Missing cost and Manual cost badges and hides Set cost basis in read-only mode', () => {
		const missing = makeHolding('OLDS', { cost_source: 'unknown' });
		const manual = makeHolding('TYPD', {
			cost_source: 'manual',
			cost: '400.00',
			gain: '95.00',
			return_percent: '23.75',
			positions: [
				makePosition({
					cost_native: '400.00',
					gain_native: '150.00',
					gain_percent: '37.50',
					cost_source: 'manual',
					cost_date: '2025-06-01',
					cost_note: 'opening lot'
				})
			]
		});

		const writable = render(HoldingsList, {
			props: {
				holdings: [missing, manual],
				logos: {},
				currency: 'CHF',
				onchoose: () => {},
				oneditcost: () => {}
			}
		}).body;
		expect(writable).toContain('Missing cost');
		expect(writable).toContain('Manual cost');
		expect(writable).toContain('Set cost basis');
		// Verify there are no nested <button> tags inside another <button>
		expect(writable).not.toMatch(/<button\b[^>]*>(?:(?!<\/button>).)*<button\b/s);

		const readOnly = render(HoldingsList, {
			props: {
				holdings: [missing, manual],
				logos: {},
				currency: 'CHF',
				onchoose: () => {},
				oneditcost: null
			}
		}).body;
		expect(readOnly).toContain('Missing cost');
		expect(readOnly).toContain('Manual cost');
		expect(readOnly).not.toContain('Set cost basis');
	});

	it('renders per-position cost basis actions in HoldingDetails and localizes in Italian', () => {
		const mixedHolding = makeHolding('WIDG', {
			cost_source: 'unknown',
			positions: [
				makePosition({ account: 'IBKR USD', cost_source: 'unknown' }),
				makePosition({
					account: 'Typed Broker',
					cost_native: '300.00',
					gain_native: '50.00',
					gain_percent: '16.67',
					cost_source: 'manual',
					cost_date: '2025-06-01',
					cost_note: 'opening'
				})
			]
		});

		const enWritable = render(HoldingDetails, {
			props: {
				holding: mixedHolding,
				hasLogo: false,
				currency: 'CHF',
				lastDay: '2026-09-30',
				people: false,
				token: 'tok',
				oneditcost: () => {}
			}
		}).body;
		expect(enWritable).toContain('Set cost basis');
		expect(enWritable).toContain('Manual cost');
		expect(enWritable).toContain('Edit');
		// Manual cost note renders visibly instead of hover-only title, headers have scope="col", and inline actions have >= 44px mobile targets.
		expect(enWritable).toContain('>opening<');
		expect(enWritable).not.toContain('title="opening"');
		expect(enWritable.match(/scope="col"/g)).toHaveLength(6);
		expect(enWritable).toContain('min-h-11');
		expect(enWritable).toContain('sm:min-h-0');

		const enReadOnly = render(HoldingDetails, {
			props: {
				holding: mixedHolding,
				hasLogo: false,
				currency: 'CHF',
				lastDay: '2026-09-30',
				people: false,
				token: null,
				oneditcost: null
			}
		}).body;
		expect(enReadOnly).toContain('Manual cost');
		expect(enReadOnly).not.toContain('Set cost basis');
		expect(enReadOnly).not.toContain('Edit cost basis');

		setLanguage('it');
		const itWritable = render(HoldingDetails, {
			props: {
				holding: mixedHolding,
				hasLogo: false,
				currency: 'CHF',
				lastDay: '2026-09-30',
				people: false,
				token: 'tok',
				oneditcost: () => {}
			}
		}).body;
		expect(itWritable).toContain('Imposta costo di carico');
		expect(itWritable).toContain('Costo manuale');
		expect(itWritable).toContain('Modifica');
		expect(itWritable).toContain('Posizioni, in USD');
		expect(itWritable).toContain('dei titoli');
	});

	it('renders HoldingDetails section headings, currency units, option spacing, and responsive positions layout', () => {
		const optionHolding = makeHolding('AAPL 16OCT26 90 C', {
			asset: 'Options',
			type: 'option',
			currency: 'USD',
			share: '12.5',
			gain: '120.00',
			return_percent: '25.0',
			cost: '480.00',
			cost_source: 'trades',
			option: {
				underlying: 'AAPL',
				expiry: '2026-10-16',
				strike: '90',
				put_call: 'call',
				multiplier: '100'
			},
			positions: [
				makePosition({
					account: 'Tastytrade',
					owner: 'Anna',
					quantity: '1',
					price: '6.25',
					value_native: '625.00',
					cost_native: '480.00',
					gain_native: '120.00',
					gain_percent: '25.00',
					cost_source: 'trades'
				})
			]
		});

		const { body } = render(HoldingDetails, {
			props: {
				holding: optionHolding,
				hasLogo: false,
				currency: 'EUR',
				lastDay: '2026-09-30',
				people: true,
				token: 'tok',
				oneditcost: () => {}
			}
		});

		// Proper space between Long/Short and Call/Put, 3-column desktop option grid, labeled share.
		expect(body).toContain('Long Call');
		expect(body).not.toContain('LongCall');
		expect(body).toContain('sm:grid-cols-3');
		expect(body).not.toContain('sm:grid-cols-4');
		expect(body).toContain('of securities');

		// Unified <h3> section headers for chart and positions + aria-labelledby linkage.
		expect(body).toMatch(
			/<h3[^>]*text-small font-medium text-ink-secondary[^>]*>[^<]*Value over time, in EUR/
		);
		expect(body).toMatch(
			/<h3 id="([^"]+)" class="mb-2 text-small font-medium text-ink-secondary">Positions, in USD<\/h3>/
		);
		const titleMatch = body.match(/<h3 id="([^"]+)"[^>]*>Positions, in USD<\/h3>/);
		expect(titleMatch).not.toBeNull();
		const titleId = titleMatch![1];
		expect(body).toContain(`aria-labelledby="${titleId}"`);

		// Stacked mobile list + desktop table with align-top, currency symbols on Price/Value/Cost, and no -my-2 overlap on cost buttons.
		const clean = body.replace(/<!--[\s\S]*?-->/g, '');
		expect(body).toContain('sm:hidden');
		expect(body).toContain('hidden overflow-x-auto sm:block');
		expect(body).toContain('align-top');
		expect(clean).toMatch(/6\.25\s*<span[^>]*>\$<\/span>/);
		expect(clean).toMatch(/480\.00\s*<span[^>]*>\$<\/span>/);

		const detailsSource = readFileSync(new URL('./HoldingDetails.svelte', import.meta.url), 'utf8');
		expect(detailsSource).toContain('{#key holding.symbol}');
		expect(detailsSource).toContain('money(geometry.max, 0)');
		expect(detailsSource).toContain('money(geometry.min, 0)');
		expect(detailsSource).toContain('stroke="var(--surface-panel)"');
		expect(detailsSource).toContain('-mr-3.5');
		expect(detailsSource).toContain('sm:mr-0');
		expect(detailsSource).not.toMatch(/-my-2[^"]*holdings\.setCostBasis/);
		expect(detailsSource).not.toMatch(/-my-2[^"]*editCostBasis/);

		const logoControlSource = readFileSync(
			new URL('./LogoControl.svelte', import.meta.url),
			'utf8'
		);
		expect(logoControlSource).toContain(
			'mt-5 flex flex-wrap items-center gap-2 border-t border-line pt-4'
		);

		const sidePanelSource = readFileSync(
			new URL('./HoldingSidePanel.svelte', import.meta.url),
			'utf8'
		);
		expect(sidePanelSource).toContain('<Logo');
		expect(sidePanelSource).toContain('holdingMetaTokens(holding)');
		expect(sidePanelSource).toContain('<span aria-hidden="true">·</span>');
	});

	it('renders CostBasisDialog safely for Settings rows with null value_native and zero or null quantity', () => {
		setLanguage('en');
		const closedBody = render(CostBasisDialog, {
			props: {
				target: {
					holding: {
						symbol: 'SOLD',
						name: 'Sold Equity',
						asset: 'Stocks',
						type: 'stock',
						currency: 'USD'
					},
					position: {
						owner: 'Lukas',
						account: 'Broker USD',
						quantity: '0',
						value_native: null,
						cost_native: '500',
						cost_source: 'manual',
						cost_date: '2025-06-01',
						cost_note: 'closed lot'
					}
				},
				token: 'tok',
				people: true,
				onclose: () => {},
				onsaved: () => {}
			}
		}).body;
		expect(closedBody).not.toContain('Current value');
		expect(closedBody).not.toContain('Avg cost per share');

		const unknownQtyBody = render(CostBasisDialog, {
			props: {
				target: {
					holding: {
						symbol: 'GONE',
						name: '',
						asset: 'Stocks',
						type: 'stock',
						currency: 'CHF'
					},
					position: {
						owner: 'Lukas',
						account: 'Typed Broker',
						quantity: null,
						value_native: null,
						cost_native: '250',
						cost_source: 'manual',
						cost_date: null,
						cost_note: ''
					}
				},
				token: 'tok',
				people: false,
				onclose: () => {},
				onsaved: () => {}
			}
		}).body;
		expect(unknownQtyBody).not.toContain('Current value');
		expect(unknownQtyBody).not.toContain('Quantity:');
	});

	it('renders shared CostBasisFields in both stacked dialog and compact inline layouts', () => {
		setLanguage('en');
		const stacked = render(CostBasisFields, {
			props: {
				mode: 'per_share',
				amount: '52.5',
				costDate: '2025-06-01',
				note: 'opening lot',
				currency: 'USD',
				maxDate: '2026-12-06',
				showPerShare: true,
				preview: { kind: 'total', amount: '525.00' },
				autofocus: true,
				layout: 'stacked'
			}
		}).body;
		expect(stacked).toContain('Avg cost per share');
		expect(stacked).toContain('Implied total: 525.00 USD');
		expect(stacked).toContain('max="2026-12-06"');
		expect(stacked).toContain('opening lot');

		const compactShort = render(CostBasisFields, {
			props: {
				mode: 'total',
				amount: '',
				costDate: '',
				note: '',
				currency: '',
				maxDate: '2026-12-06',
				showPerShare: false,
				preview: null,
				shortHint: true,
				layout: 'compact'
			}
		}).body;
		expect(compactShort).not.toContain('Avg cost per share');
		expect(compactShort).toContain('sm:grid-cols-2');
		expect(compactShort).toContain('short position');
	});
});
