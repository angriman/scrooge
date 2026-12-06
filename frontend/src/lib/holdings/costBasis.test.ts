import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { HeldInstrument, Position } from '#lib/types.js';
import HoldingDetails from './HoldingDetails.svelte';
import HoldingsList from './HoldingsList.svelte';
import {
	canUsePerShare,
	defaultCostTarget,
	impliedCostPreview,
	isShortPosition,
	missingCostPositions,
	parseCostInput,
	todayIso,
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
	it('disables per-share mode on options and short or zero positions', () => {
		expect(canUsePerShare({ type: 'etf' }, { quantity: '10' })).toBe(true);
		expect(canUsePerShare({ type: 'option' }, { quantity: '2' })).toBe(false);
		expect(canUsePerShare({ type: 'stock' }, { quantity: '-5' })).toBe(false);
		expect(canUsePerShare({ type: 'stock' }, { quantity: '0' })).toBe(false);
		expect(isShortPosition({ quantity: '-1' })).toBe(true);
		expect(isShortPosition({ quantity: '1' })).toBe(false);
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
		expect(todayIso(new Date(2026, 9, 5))).toBe('2026-10-05');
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
	});
});
