import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { money } from '#lib/format/number.js';
import { setLanguage, t } from '#lib/i18n/index.svelte.js';
import type { HeldInstrument, HoldingReturns, Portfolio, Position, Rung } from '#lib/types.js';
import Bills from './Bills.svelte';
import HoldingReturnsView from './HoldingReturns.svelte';
import HoldingsList from './HoldingsList.svelte';
import {
	HOLDINGS_GRID,
	columnsOf,
	dashNotes,
	findHolding,
	hasUnknownCostReturn,
	holdingKey,
	holdingParam,
	periodLines,
	realisedText,
	returnHeaderKey,
	sortHoldings,
	sortOptions,
	tileReturnTone,
	visibleSecurities,
	withheldNote,
	yearOf,
	yearReturn
} from './returns.js';

const NONE = { first: null, percent: null, amount: null };

function returns(year: string | null, first = '2026-03-02'): HoldingReturns {
	return {
		periods: [
			{ range: '1m', first: '2026-10-26', percent: '1.50', amount: '15.00' },
			{ range: 'ytd', ...NONE },
			year === null
				? { range: '1y', ...NONE }
				: { range: '1y', first: '2025-11-26', percent: year, amount: '100.00' },
			{ range: 'all', first, percent: '20.00', amount: '200.00' }
		],
		realised: '80.00',
		unrealised: '120.00',
		dividends: '12.00',
		tax: '-1.80',
		sold: true,
		too_small: false
	};
}

const POSITION: Position = {
	owner: 'Lukas',
	account: 'IBKR',
	quantity: '10',
	price: '100',
	price_day: '2026-11-25',
	price_is_trade: false,
	value_native: '1000.00',
	value: '1000.00',
	cost_native: '900.00',
	gain_native: '100.00',
	gain_percent: '11.11',
	cost_source: 'trades',
	cost_date: null,
	cost_note: '',
	returns: returns('10.00')
};

function holding(symbol: string, fields: Partial<HeldInstrument> = {}): HeldInstrument {
	return {
		symbol,
		name: '',
		asset: 'ETFs',
		type: 'etf',
		currency: 'USD',
		maturity: null,
		price_is_trade: false,
		value: '1000.00',
		share: '50.00',
		cost: '900.00',
		gain: '100.00',
		return_percent: '11.11',
		cost_source: 'trades',
		returns: returns('10.00'),
		positions: [POSITION],
		...fields
	};
}

describe('holdingKey, holdingParam and findHolding', () => {
	const acmeUsd = holding('ACME', { currency: 'USD', asset: 'ETFs' });
	const acmeEur = holding('ACME', { currency: 'EUR', asset: 'ETFs' });
	const widg = holding('WIDG', { currency: 'CHF', asset: 'Stocks' });

	it('builds a full key and uses a bare symbol when unique across holdings', () => {
		expect(holdingKey(widg)).toBe('WIDG|CHF|Stocks');
		expect(holdingParam(widg, [acmeUsd, widg])).toBe('WIDG');
		expect(holdingParam(acmeUsd, [acmeUsd, widg])).toBe('ACME');
	});

	it('falls back to the full key when two holdings share a symbol', () => {
		const list = [acmeUsd, acmeEur, widg];
		expect(holdingParam(acmeUsd, list)).toBe('ACME|USD|ETFs');
		expect(holdingParam(acmeEur, list)).toBe('ACME|EUR|ETFs');
		expect(holdingParam(widg, list)).toBe('WIDG');
	});

	it('resolves by full key first, then by symbol, and returns null when missing', () => {
		const list = [acmeUsd, acmeEur, widg];
		expect(findHolding(list, 'ACME|EUR|ETFs')).toBe(acmeEur);
		expect(findHolding(list, 'WIDG')).toBe(widg);
		expect(findHolding(list, 'ACME')).toBe(acmeUsd);
		expect(findHolding(list, 'NOPE')).toBeNull();
		expect(findHolding(list, '')).toBeNull();
		expect(findHolding(list, null)).toBeNull();
	});
});

describe('sortHoldings', () => {
	const acme = holding('ACME', { gain: '50.00', returns: returns('30.00') });
	const widg = holding('WIDG', { gain: '300.00', returns: returns(null) });
	const gadg = holding('GADG', { gain: null, returns: returns('-5.00') });

	it('keeps the order of value, and puts the most first otherwise', () => {
		expect(sortHoldings([acme, widg, gadg], 'value')).toEqual([acme, widg, gadg]);
		expect(sortHoldings([acme, widg, gadg], 'gain').map((h) => h.symbol)).toEqual([
			'WIDG',
			'ACME',
			'GADG'
		]);
	});

	it('puts a holding not held all year last by the return over it', () => {
		expect(sortHoldings([widg, gadg, acme], 'year').map((h) => h.symbol)).toEqual([
			'ACME',
			'GADG',
			'WIDG'
		]);
		expect(yearReturn(null)).toBeNull();
		expect(yearOf(widg.returns)).toBeNull();
		expect(yearOf(acme.returns)?.amount).toBe('100.00');
	});
});

describe('columnsOf', () => {
	it('is the holding alone in one account', () => {
		const one = holding('ACME');
		expect(columnsOf(one, false)).toEqual([{ label: 'Return', returns: one.returns }]);
	});

	it('is every account together, then each, with whose it is when both are listed', () => {
		const anna = { ...POSITION, owner: 'Anna', returns: returns(null, '2026-06-01') };
		const both = holding('ACME', { positions: [POSITION, anna] });
		expect(columnsOf(both, true).map((column) => column.label)).toEqual([
			'All',
			'IBKR, Lukas',
			'IBKR, Anna'
		]);
		expect(columnsOf(both, false)[2].label).toBe('IBKR');
	});
});

describe('periodLines', () => {
	it('is a line a range, a figure a column, and says since when it was bought', () => {
		const lines = periodLines([{ label: 'Return', returns: returns('10.00') }]);
		expect(lines.map((line) => line.label)).toEqual([
			'1 month',
			'This year',
			'1 year',
			'Since bought'
		]);
		expect(lines[1].cells).toEqual([{ percent: null, amount: null }]);
		expect(lines[3]).toEqual({
			label: 'Since bought',
			note: 'from 2 Mar 2026',
			cells: [{ percent: '20.00', amount: '200.00' }]
		});
	});

	it('says no day when the accounts were bought on different ones', () => {
		const lines = periodLines([
			{ label: 'All accounts', returns: returns('10.00') },
			{ label: 'IBKR', returns: returns('10.00', '2026-06-01') },
			{ label: 'Other', returns: null }
		]);
		expect(lines[3].note).toBe('');
		expect(lines[3].cells[2]).toEqual({ percent: null, amount: null });
		expect(periodLines([{ label: 'Return', returns: null }])).toEqual([]);
	});
});

describe('withheldNote', () => {
	it('says what was withheld, when anything was', () => {
		expect(withheldNote(returns('1.00'), money)).toBe('1.80 withheld');
		expect(withheldNote({ ...returns('1.00'), tax: '0.00' }, money)).toBe('');
		expect(withheldNote(null, money)).toBe('');
	});
});

describe('realisedText', () => {
	it('says none sold when nothing was, and the amount when it is known', () => {
		expect(realisedText(returns('1.00'), money)).toBe('80.00');
		expect(realisedText({ ...returns('1.00'), sold: false, realised: '0.00' }, money)).toBe(
			'none sold'
		);
		expect(realisedText({ ...returns('1.00'), realised: null }, money)).toBeNull();
		expect(realisedText(null, money)).toBeNull();
	});
});

describe('dashNotes', () => {
	const small: HoldingReturns = {
		...returns(null),
		periods: returns(null).periods.map((period) => ({ ...period, ...NONE })),
		too_small: true
	};

	it('says a holding too small for a return is, and not that it was not held', () => {
		const columns = [{ label: 'Return', returns: small }];
		expect(dashNotes(columns, periodLines(columns))).toEqual([
			'Never worth 100 CHF at the start of a day, so too small for a return.'
		]);
	});

	it('names the accounts too small, and says a dash elsewhere is a range not held through', () => {
		const columns = [
			{ label: 'All', returns: returns(null) },
			{ label: 'IBKR', returns: returns('10.00') },
			{ label: 'Schwab', returns: small }
		];
		expect(dashNotes(columns, periodLines(columns))).toEqual([
			'Schwab: never worth 100 CHF at the start of a day, so too small for a return.',
			'– Not held through all of the range.'
		]);
	});

	it('says nothing when every range has a return', () => {
		const full: HoldingReturns = {
			...returns('1.00'),
			periods: returns('1.00').periods.map((period) => ({
				...period,
				first: '2025-01-01',
				percent: '1.00',
				amount: '1.00'
			}))
		};
		const columns = [{ label: 'Return', returns: full }];
		expect(dashNotes(columns, periodLines(columns))).toEqual([]);
	});

	it('localizes holdings returns labels and notes in Italian', () => {
		setLanguage('it');
		try {
			expect(sortOptions().map((o) => o.label)).toEqual(['Valore', 'Guadagno', 'Rendimento', '1A']);
			expect(t(returnHeaderKey('value'))).toBe('Guadagno / Rend.');
			expect(t(returnHeaderKey('gain'))).toBe('Guadagno / Rend.');
			expect(t(returnHeaderKey('return'))).toBe('Guadagno / Rend.');
			expect(t(returnHeaderKey('year'))).toBe('Rendimento 1A');
			expect(t('holdings.colShare')).toBe('Quota');
			const columns = columnsOf(holding('ACME'), false);
			expect(columns[0].label).toBe('Rendimento');
			expect(periodLines(columns)[3]).toMatchObject({
				label: 'Dall’acquisto',
				note: 'dal 2 Mar 2026'
			});
			expect(withheldNote(returns('1.00'), money)).toBe('1.80 ritenuti');
			expect(realisedText({ ...returns('1.00'), sold: false }, money)).toBe('nessuna vendita');
		} finally {
			setLanguage('en');
		}
	});

	it('detects unknown-cost dashes in Realised/Unrealised and renders an accessible footnote in EN and IT', () => {
		const known = returns('10.00');
		const unsoldNullRealised = { ...known, sold: false, realised: null };
		const soldUnknownRealised = { ...known, sold: true, realised: null };
		const unknownUnrealised = { ...known, unrealised: null };

		expect(hasUnknownCostReturn([{ label: 'Return', returns: known }])).toBe(false);
		expect(hasUnknownCostReturn([{ label: 'Return', returns: null }])).toBe(false);
		expect(hasUnknownCostReturn([{ label: 'Return', returns: unsoldNullRealised }])).toBe(false);
		expect(hasUnknownCostReturn([{ label: 'Return', returns: soldUnknownRealised }])).toBe(true);
		expect(hasUnknownCostReturn([{ label: 'Return', returns: unknownUnrealised }])).toBe(true);

		const knownBody = render(HoldingReturnsView, {
			props: {
				holding: holding('ACME', { returns: unsoldNullRealised }),
				currency: 'EUR',
				people: false
			}
		}).body;
		expect(knownBody).toContain('mt-5 border-t border-line pt-4');
		expect(knownBody).toMatch(
			/<h3 id="[^"]+" class="mb-2 text-small font-medium text-ink-secondary">/
		);
		expect(knownBody).not.toContain('missing cost basis');

		const unknownBody = render(HoldingReturnsView, {
			props: {
				holding: holding('ACME', { returns: unknownUnrealised }),
				currency: 'EUR',
				people: false
			}
		}).body;
		expect(unknownBody).toContain('– Realised or unrealised gain not known (missing cost basis).');

		setLanguage('it');
		try {
			const itBody = render(HoldingReturnsView, {
				props: {
					holding: holding('ACME', { returns: soldUnknownRealised }),
					currency: 'EUR',
					people: false
				}
			}).body;
			expect(itBody).toContain(
				'– Guadagno realizzato o non realizzato non noto (costo di carico mancante).'
			);
		} finally {
			setLanguage('en');
		}
	});
});

describe('HOLDINGS_GRID and returnHeaderKey', () => {
	it('exports the shared 5-column desktop grid template', () => {
		expect(HOLDINGS_GRID).toBe('sm:grid-cols-[minmax(0,1fr)_9rem_7.5rem_10rem_auto]');
	});

	it('picks Gain / Return for value, gain and return sorts, and 1Y return for year sort', () => {
		expect(returnHeaderKey('value')).toBe('holdings.colGainReturn');
		expect(returnHeaderKey('gain')).toBe('holdings.colGainReturn');
		expect(returnHeaderKey('return')).toBe('holdings.colGainReturn');
		expect(returnHeaderKey('year')).toBe('holdings.colYearReturn');

		expect(t(returnHeaderKey('value'))).toBe('Gain / Return');
		expect(t(returnHeaderKey('year'))).toBe('1Y return');
		expect(t('holdings.colShare')).toBe('Share');
	});
});

describe('HoldingsList rendering and Investments page section ordering', () => {
	it('renders standardized Share bar and flex-aligned Value and Gain / Return cells across states', () => {
		const list = [
			holding('ACME', { value: '16961.00', share: '78.40', gain: '195.00', return_percent: '1.2' }),
			holding('WIDG', {
				value: '1062.00',
				share: '4.90',
				gain: '-649.00',
				return_percent: '-38.0'
			}),
			holding('FLAT', { value: '869.00', share: '4.00', gain: '0.00', return_percent: '0.0' }),
			holding('SHRT', {
				asset: 'Options',
				value: '-685.00',
				share: '-3.20',
				gain: null,
				return_percent: null
			})
		];

		const { body } = render(HoldingsList, {
			props: { holdings: list, logos: {}, currency: 'EUR', onchoose: () => {} }
		});

		expect(body).toContain(HOLDINGS_GRID);
		// Standardized Share bar from #243 (no narrow w-14 override).
		expect(body).toContain('w-20');
		expect(body).toContain('min-w-12');
		expect(body).not.toContain('w-14');
		expect(body).toContain('78.4%');
		expect(body).toContain('−3.2%');
		expect(body).toContain('bg-loss');
		// Flex-aligned Value and Gain/Return cells so single-line Change and fallbacks center cleanly.
		expect(body).toContain('flex items-center justify-end text-right');
		expect(body).toContain(
			'hidden items-center justify-end text-right text-small leading-tight sm:flex'
		);
		expect(body).toContain('no change');
		expect(body).toContain('cost not known');
	});

	it('renders tinted monogram badges instead of blank spacers when some holdings have logos', () => {
		const list = [
			holding('WIDG', { asset: 'ETFs', name: 'Widget World ETF' }),
			holding('GADG', { asset: 'Stocks', name: 'Gadget Corp' }),
			holding('CH0000000001', { asset: 'Funds', type: 'fund', name: 'Finpension Global 100' })
		];
		const { body } = render(HoldingsList, {
			props: {
				holdings: list,
				logos: { WIDG: '/logos/WIDG?v=abc123' },
				currency: 'EUR',
				onchoose: () => {}
			}
		});
		expect(body).toContain('/logos/WIDG?v=abc123');
		expect(body).toContain('var(--asset-stocks)');
		expect(body).toContain('>GA<');
		expect(body).toContain('var(--asset-funds)');
		expect(body).toContain('>FG<');
		expect(body).not.toContain('<span class="size-7 shrink-0" aria-hidden="true"></span>');
	});

	it('localizes fallback Gain / Return labels in Italian', () => {
		setLanguage('it');
		try {
			const list = [
				holding('FLAT', { gain: '0.00', return_percent: '0.0' }),
				holding('UNK', { gain: null, return_percent: null })
			];
			const { body } = render(HoldingsList, {
				props: { holdings: list, logos: {}, currency: 'EUR', onchoose: () => {} }
			});
			expect(body).toContain('nessuna variazione');
			expect(body).toContain('costo non noto');
		} finally {
			setLanguage('en');
		}
	});

	it('renders a Last trade price badge with tooltip only on trade-priced holdings in EN and IT', () => {
		const list = [
			holding('GADG', { price_is_trade: true }),
			holding('WIDG', { price_is_trade: false })
		];
		const enBody = render(HoldingsList, {
			props: { holdings: list, logos: {}, currency: 'EUR', onchoose: () => {} }
		}).body;
		expect(enBody.match(/Last trade price/g)).toHaveLength(1);
		expect(enBody).toContain(
			'No stored close is available; valued at the price of the last trade.'
		);

		setLanguage('it');
		try {
			const itBody = render(HoldingsList, {
				props: { holdings: list, logos: {}, currency: 'EUR', onchoose: () => {} }
			}).body;
			expect(itBody.match(/Ultimo prezzo scambiato/g)).toHaveLength(1);
			expect(itBody).toContain(
				'Nessuna chiusura disponibile; valutato all’ultimo prezzo di scambio.'
			);
		} finally {
			setLanguage('en');
		}
	});

	it('uses HeroHeader on Securities, drops held.notes dump, and preserves Investments section ordering', () => {
		const pageSource = readFileSync(
			new URL('../../routes/investments/+page.svelte', import.meta.url),
			'utf8'
		);
		const holdingsIdx = pageSource.indexOf('<HoldingsList');
		const spreadIdx = pageSource.indexOf('<Spread');
		const billsIdx = pageSource.indexOf('<Bills');
		const accountsIdx = pageSource.indexOf('<AccountsBreakdown');

		expect(pageSource).toContain('<HeroHeader');
		expect(pageSource).not.toContain('held.notes');
		expect(pageSource).toContain("t('investments.gainCoverage'");
		expect(pageSource).toContain("t('investments.gainCoveragePositions'");
		expect(pageSource).toContain("t('investments.gainCoverageTitle')");
		expect(pageSource).not.toContain('unknownCostOne');
		expect(pageSource).not.toContain('unknownCostMany');
		expect(holdingsIdx).toBeGreaterThan(-1);
		expect(spreadIdx).toBeGreaterThan(holdingsIdx);
		expect(billsIdx).toBeGreaterThan(spreadIdx);
		expect(accountsIdx).toBeGreaterThan(billsIdx);
		expect(pageSource).toContain('pensions={hasPensions ? pensions : null}');
		expect(pageSource).toContain('role="alert"');
		expect(pageSource).toContain('<HoldingSidePanel');
		expect(pageSource).toContain('returnFocus={returnCostFocus}');
		expect(pageSource).toContain("heroShown ? 'mt-6 rounded-panel p-4 sm:p-5'");
		// Every EmptyState on the route uses level="h2" so there is no duplicate <h1>.
		const emptyStates = [...pageSource.matchAll(/<EmptyState[\s\S]*?\/>/g)];
		expect(emptyStates.length).toBeGreaterThanOrEqual(4);
		for (const match of emptyStates) {
			expect(match[0]).toContain('level="h2"');
		}
	});

	it('uses neutral tone for 0.0% treemap returns and accessible HoldingsMap styling', () => {
		expect(tileReturnTone(null)).toBe('text-ink-secondary');
		expect(tileReturnTone('0.00')).toBe('text-ink-secondary');
		expect(tileReturnTone('-0.01')).toBe('text-ink-secondary');
		expect(tileReturnTone('0.04')).toBe('text-ink-secondary');
		expect(tileReturnTone('0.05')).toBe('text-gain');
		expect(tileReturnTone('-0.05')).toBe('text-loss');
		expect(tileReturnTone('12.3')).toBe('text-gain');
		expect(tileReturnTone('-7.1')).toBe('text-loss');

		const mapSource = readFileSync(new URL('./HoldingsMap.svelte', import.meta.url), 'utf8');
		expect(mapSource).toContain('tileReturnTone(holding.return_percent)');
		expect(mapSource).toContain('motion-reduce:transition-none');
		expect(mapSource).toContain('10%, var(--surface-panel)');
		expect(mapSource).not.toContain('startsWith');
	});

	it('renders HoldingsList with sr-only column labels, content-visibility, and clickable badge popovers', () => {
		const list = [
			holding('ACME', { price_is_trade: true, cost_source: 'unknown' }),
			holding('WIDG', { cost_source: 'manual' })
		];
		const { body } = render(HoldingsList, {
			props: {
				holdings: list,
				logos: {},
				currency: 'EUR',
				onchoose: () => {},
				oneditcost: () => {}
			}
		});

		expect(body).toContain('[content-visibility:auto]');
		expect(body).toContain('<span class="sr-only">Share: </span>');
		expect(body).toContain('<span class="sr-only">Value: </span>');
		expect(body).toContain('<span class="sr-only">Gain / Return: </span>');
		expect(body).toContain('min-h-11');
		expect(body).not.toContain('title="No stored close');
		expect(body).not.toContain('title="Cost basis could not');
		expect(body).not.toContain('title="Cost basis entered manually.');
		expect(body).not.toMatch(/<button\b[^>]*>(?:(?!<\/button>).)*<button\b/s);
	});

	it('renders Bills with horizontal scroll wrapper, column padding, scope="col", and accurate interest tone', () => {
		const ladder: Rung[] = [
			{
				symbol: 'BILL1',
				name: 'T-bill',
				maturity: '2026-12-24',
				days: 18,
				owner: 'Anna',
				account: 'Tastytrade',
				currency: 'USD',
				face: '10000.00',
				value_native: '9972.63',
				value: '9100.00',
				interest: '149.00'
			},
			{
				symbol: 'BILL2',
				name: 'T-bill no cost',
				maturity: '2027-01-15',
				days: 40,
				owner: 'Lukas',
				account: 'IBKR USD',
				currency: 'USD',
				face: '5000.00',
				value_native: '4990.00',
				value: '4550.00',
				interest: null
			},
			{
				symbol: 'BILL3',
				name: 'T-bill flat',
				maturity: '2027-02-01',
				days: 57,
				owner: 'Lukas',
				account: 'IBKR USD',
				currency: 'USD',
				face: '5000.00',
				value_native: '5000.00',
				value: '4560.00',
				interest: '0.00'
			},
			{
				symbol: 'BILL4',
				name: 'T-bill neg',
				maturity: '2027-03-01',
				days: 85,
				owner: 'Lukas',
				account: 'IBKR USD',
				currency: 'USD',
				face: '5000.00',
				value_native: '5010.00',
				value: '4570.00',
				interest: '-10.00'
			}
		];
		const { body } = render(Bills, {
			props: { ladder, from: '2026-12-06', people: true }
		});
		expect(body).toContain('overflow-x-auto');
		expect(body.match(/scope="col"/g)).toHaveLength(4);
		expect(body).toContain('pl-3 text-right');
		// Positive interest gets text-gain; null gets text-ink-muted; flat gets text-ink-secondary; negative gets text-loss.
		expect(body).toMatch(/text-gain[^>]*>\s*\+149\.00\s*</);
		expect(body).toMatch(/text-ink-muted[^>]*>\s*–\s*</);
		expect(body).toMatch(/text-ink-secondary[^>]*>\s*\+0\.00\s*</);
		expect(body).toMatch(/text-loss[^>]*>\s*−10\.00\s*</);
		expect(body).not.toMatch(/text-gain[^>]*>\s*–\s*</);
	});
});

describe('visibleSecurities', () => {
	function portfolio(holdings: HeldInstrument[], overrides: Partial<Portfolio> = {}): Portfolio {
		return {
			currency: 'EUR',
			day: '2026-11-25',
			through: '2026-11-25',
			total: '1500.00',
			cost: '1200.00',
			gain: '300.00',
			return_percent: '25.00',
			unknown_cost: 0,
			accounts: 2,
			holdings,
			spread: { asset: [], currency: [], account: [], owner: [] },
			ladder_day: null,
			ladder: [],
			notes: [],
			...overrides
		};
	}

	it('returns the portfolio untouched when showOptions is true or no options exist', () => {
		const etf = holding('VT', { value: '1000.00', share: '80.0' });
		const opt = holding('AAPL260619C00250000', {
			asset: 'Options',
			type: 'option',
			value: '250.00',
			cost: '200.00',
			gain: '50.00',
			share: '20.0'
		});
		const withOpt = portfolio([etf, opt]);
		expect(visibleSecurities(withOpt, true)).toBe(withOpt);
		const withoutOpt = portfolio([etf]);
		expect(visibleSecurities(withoutOpt, false)).toBe(withoutOpt);
	});

	it('filters out options and recomputes total, gain, return %, accounts, unknown_cost, and shares', () => {
		const etf = holding('VT', {
			value: '1000.00',
			cost: '800.00',
			gain: '200.00',
			share: '50.0',
			positions: [POSITION]
		});
		const stock = holding('MSFT', {
			asset: 'Stocks',
			type: 'stock',
			value: '500.00',
			cost: '400.00',
			gain: '100.00',
			share: '25.0',
			positions: [{ ...POSITION, account: 'IBKR' }]
		});
		const opt = holding('AAPL260619C00250000', {
			asset: 'Options',
			type: 'option',
			value: '500.00',
			cost: '450.00',
			gain: '50.00',
			share: '25.0',
			positions: [{ ...POSITION, account: 'Tastytrade', cost_native: null }]
		});
		const base = portfolio([etf, stock, opt], {
			total: '2000.00',
			cost: '1650.00',
			gain: '350.00',
			return_percent: '21.21',
			unknown_cost: 1,
			accounts: 2
		});

		const filtered = visibleSecurities(base, false);
		expect(filtered.holdings.map((h) => h.symbol)).toEqual(['VT', 'MSFT']);
		expect(filtered.total).toBe('1500.00');
		expect(filtered.cost).toBe('1200.00');
		expect(filtered.gain).toBe('300.00');
		expect(filtered.return_percent).toBe('25.00');
		expect(filtered.unknown_cost).toBe(0);
		expect(filtered.accounts).toBe(1);
		expect(filtered.holdings.map((h) => h.share)).toEqual(['66.7', '33.3']);
		// Original spread stays untouched.
		expect(filtered.spread).toBe(base.spread);
	});

	it('handles an options-only portfolio cleanly when options are hidden', () => {
		const opt = holding('AAPL260619C00250000', {
			asset: 'Options',
			type: 'option',
			value: '250.00',
			cost: '200.00',
			gain: '50.00',
			share: '100.0'
		});
		const filtered = visibleSecurities(
			portfolio([opt], { total: '250.00', cost: '200.00', gain: '50.00', accounts: 1 }),
			false
		);
		expect(filtered.holdings).toEqual([]);
		expect(filtered.total).toBe('0');
		expect(filtered.cost).toBe('0.00');
		expect(filtered.gain).toBe('0.00');
		expect(filtered.return_percent).toBeNull();
		expect(filtered.accounts).toBe(0);
	});
});
