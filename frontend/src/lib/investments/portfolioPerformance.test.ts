import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type {
	PortfolioAccountChoice,
	PortfolioPerformanceReport,
	PortfolioSlice
} from '#lib/types.js';
import {
	accountKindLabel,
	accountsButtonLabel,
	accountsParamFor,
	choiceState,
	contributionAt,
	isAllSelection,
	isDefaultSelection,
	parseTop,
	sanitizeAccountsParam,
	selectedLeafKeys,
	shownTwr,
	shownTwrAt,
	sliceColors,
	sliceLabel,
	toChartSeries,
	topParam,
	topSlices
} from './portfolioPerformance.js';

function makeSlice(
	overrides: Partial<PortfolioSlice> & Pick<PortfolioSlice, 'key' | 'kind'>
): PortfolioSlice {
	return {
		name: overrides.key,
		symbol: null,
		asset: null,
		currency: null,
		owner: null,
		gain: '0.00',
		twr: null,
		twr_since: null,
		values: ['0.00', '0.00'],
		returns: [],
		contributions: [],
		...overrides
	};
}

const CHOICES: PortfolioAccountChoice[] = [
	{
		key: 'Lukas:IBKR',
		owner: 'Lukas',
		name: 'IBKR',
		accounts: ['IBKR USD'],
		kind: 'investment',
		default_included: true,
		included: true
	},
	{
		key: 'Anna:Pillar 3a',
		owner: 'Anna',
		name: 'Pillar 3a',
		accounts: ['Pillar 3a'],
		kind: 'pillar3a',
		default_included: true,
		included: true
	},
	{
		key: 'Lukas:Migros',
		owner: 'Lukas',
		name: 'Migros',
		accounts: ['Migros'],
		kind: 'bank',
		default_included: false,
		included: false
	}
];

describe('portfolioPerformance helpers', () => {
	it('parses and formats customizable top-X limits', () => {
		expect(parseTop(null)).toBe(5);
		expect(parseTop('abc')).toBe(5);
		expect(parseTop('0')).toBe(1);
		expect(parseTop('99')).toBe(50);
		expect(parseTop('7')).toBe(7);
		expect(topParam(5)).toBeNull();
		expect(topParam(3)).toBe('3');
	});

	it('encodes and sanitizes account filter parameters cleanly', () => {
		expect(accountsParamFor(CHOICES, new Set(['Lukas:IBKR', 'Anna:Pillar 3a']))).toBeNull();
		expect(accountsParamFor(CHOICES, new Set())).toBe('none');
		expect(
			accountsParamFor(CHOICES, new Set(['Lukas:IBKR', 'Anna:Pillar 3a', 'Lukas:Migros']))
		).toBe('*');
		expect(accountsParamFor(CHOICES, new Set(['Lukas:IBKR']))).toBe('Lukas:IBKR');

		expect(sanitizeAccountsParam('Lukas:IBKR|Anna:Pillar 3a', 'Anna')).toBe('Anna:Pillar 3a');
		expect(sanitizeAccountsParam('Lukas:IBKR', 'Anna')).toBeNull();
		expect(sanitizeAccountsParam('*', 'Anna')).toBe('*');
	});

	it('formats the accounts trigger label and kind labels in English and Italian', () => {
		expect(accountsButtonLabel(CHOICES, true)).toBe('Accounts');
		const solo = CHOICES.map((c) => ({ ...c, included: c.key === 'Lukas:IBKR' }));
		expect(accountsButtonLabel(solo, true)).toBe('IBKR (Lukas)');
		expect(accountsButtonLabel(solo, false)).toBe('IBKR');
		const customTwo = CHOICES.map((c) => ({ ...c, included: c.key !== 'Anna:Pillar 3a' }));
		expect(accountsButtonLabel(customTwo, true)).toBe('2 of 3 accounts');
		expect(accountKindLabel('investment')).toBe('Investment');
		expect(accountKindLabel('pillar3a')).toBe('Pillar 3a');

		setLanguage('it');
		try {
			expect(accountsButtonLabel(CHOICES, true)).toBe('Conti');
			expect(accountsButtonLabel(customTwo, true)).toBe('2 di 3 conti');
			expect(accountKindLabel('investment')).toBe('Investimenti');
			expect(accountKindLabel('pillar3a')).toBe('Pilastro 3a');
		} finally {
			setLanguage('en');
		}
	});

	it('handles multi-currency sub-accounts for tri-state, URL encoding, labels, and owner sanitization', () => {
		const multi: PortfolioAccountChoice[] = [
			{
				key: 'Lukas:IBKR',
				owner: 'Lukas',
				name: 'IBKR',
				accounts: ['IBKR CHF', 'IBKR USD'],
				kind: 'investment',
				default_included: true,
				included: true,
				sub_accounts: [
					{ key: 'Lukas:IBKR CHF', name: 'IBKR CHF', currency: 'CHF', included: true },
					{ key: 'Lukas:IBKR USD', name: 'IBKR USD', currency: 'USD', included: true }
				]
			},
			{
				key: 'Lukas:Revolut',
				owner: 'Lukas',
				name: 'Revolut',
				accounts: ['Revolut CHF', 'Revolut EUR', 'Revolut USD'],
				kind: 'bank',
				default_included: false,
				included: false,
				sub_accounts: [
					{ key: 'Lukas:Revolut CHF', name: 'Revolut CHF', currency: 'CHF', included: false },
					{ key: 'Lukas:Revolut EUR', name: 'Revolut EUR', currency: 'EUR', included: false },
					{ key: 'Lukas:Revolut USD', name: 'Revolut USD', currency: 'USD', included: false }
				]
			}
		];

		expect(choiceState(multi[0])).toBe('checked');
		expect(choiceState(multi[1])).toBe('unchecked');
		expect(isDefaultSelection(multi)).toBe(true);
		expect(isAllSelection(multi)).toBe(false);
		expect([...selectedLeafKeys(multi)]).toEqual(['Lukas:IBKR CHF', 'Lukas:IBKR USD']);

		// All sub-accounts of Revolut selected emits parent key; default returns null; all returns *.
		expect(accountsParamFor(multi, new Set(['Lukas:IBKR CHF', 'Lukas:IBKR USD']))).toBeNull();
		expect(
			accountsParamFor(
				multi,
				new Set(['Lukas:Revolut CHF', 'Lukas:Revolut EUR', 'Lukas:Revolut USD'])
			)
		).toBe('Lukas:Revolut');
		expect(accountsParamFor(multi, new Set(['Lukas:Revolut CHF', 'Lukas:Revolut EUR']))).toBe(
			'Lukas:Revolut CHF|Lukas:Revolut EUR'
		);
		expect(
			accountsParamFor(
				multi,
				new Set([
					'Lukas:IBKR CHF',
					'Lukas:IBKR USD',
					'Lukas:Revolut CHF',
					'Lukas:Revolut EUR',
					'Lukas:Revolut USD'
				])
			)
		).toBe('*');

		// Partial sub-account state reports mixed and formats button labels accurately.
		const singleSub: PortfolioAccountChoice[] = [
			{
				...multi[0],
				included: false,
				sub_accounts: multi[0].sub_accounts!.map((s) => ({ ...s, included: false }))
			},
			{
				...multi[1],
				included: true,
				sub_accounts: multi[1].sub_accounts!.map((s) => ({
					...s,
					included: s.key === 'Lukas:Revolut EUR'
				}))
			}
		];
		expect(choiceState(singleSub[1])).toBe('mixed');
		expect(isDefaultSelection(singleSub)).toBe(false);
		expect(accountsButtonLabel(singleSub, false)).toBe('Revolut EUR');
		expect(accountsButtonLabel(singleSub, true)).toBe('Revolut EUR (Lukas)');

		const twoOfThree: PortfolioAccountChoice[] = [
			singleSub[0],
			{
				...multi[1],
				included: true,
				sub_accounts: multi[1].sub_accounts!.map((s) => ({
					...s,
					included: s.key !== 'Lukas:Revolut USD'
				}))
			}
		];
		expect(accountsButtonLabel(twoOfThree, false)).toBe('Revolut (2/3)');
		expect(accountsButtonLabel(twoOfThree, true)).toBe('Revolut (Lukas) (2/3)');

		// Owner sanitization preserves sub-account keys belonging to the selected owner.
		expect(sanitizeAccountsParam('Lukas:Revolut EUR|Anna:Revolut CHF', 'Lukas')).toBe(
			'Lukas:Revolut EUR'
		);
	});

	it('aggregates slices beyond top-X into Others with exact cent sums', () => {
		const items = [
			makeSlice({
				key: 'a',
				kind: 'holding',
				symbol: 'AAA',
				gain: '300.00',
				values: ['0.00', '100.00', '300.00']
			}),
			makeSlice({
				key: 't',
				kind: 'trading',
				name: 'Trading',
				gain: '-150.00',
				values: ['0.00', '-50.00', '-150.00']
			}),
			makeSlice({
				key: 'b',
				kind: 'holding',
				symbol: 'BBB',
				gain: '40.25',
				values: ['0.00', '10.10', '40.25'],
				contributions: ['0.00', '1.01', '4.03']
			}),
			makeSlice({
				key: 'interest',
				kind: 'interest',
				name: 'Interest',
				gain: '12.00',
				values: ['0.00', '4.00', '12.00'],
				contributions: ['0.00', '0.40', '1.20']
			}),
			makeSlice({
				key: 'fees',
				kind: 'fees',
				name: 'Fees',
				gain: '-6.00',
				values: ['0.00', '-2.00', '-6.00'],
				contributions: ['0.00', '-0.20', '-0.60']
			}),
			makeSlice({
				key: 'c',
				kind: 'cash',
				name: 'Cash & FX',
				gain: '-5.05',
				values: ['0.00', '-2.00', '-5.05'],
				contributions: ['0.00', '-0.20', '-0.51']
			})
		];
		const cut = topSlices(items, 2);
		expect(cut.map((s) => s.key)).toEqual(['a', 't', 'others']);
		expect(cut[2].values).toEqual(['0.00', '10.10', '41.20']);
		expect(cut[2].gain).toBe('41.20');
		expect(cut[2].returns).toEqual([]);
		expect(cut[2].contributions).toEqual(['0.00', '1.01', '4.12']);

		const colors = sliceColors(cut);
		expect(colors.get('others')).toBe('var(--data-other)');
		expect(colors.get('a')).toBe('var(--data-1)');
		// Reordering slices keeps each instrument's colour stable across range changes.
		expect(sliceColors([...cut].reverse()).get('a')).toBe(colors.get('a'));
		// Semantic asset colour is preserved for single-asset holdings and cash slices.
		const etfAndCash = [
			makeSlice({ key: 'h:widg', kind: 'holding', symbol: 'WIDG', asset: 'ETFs' }),
			makeSlice({ key: 'cash', kind: 'cash', name: 'Cash' })
		];
		const assetAssigned = sliceColors(etfAndCash);
		expect(assetAssigned.get('h:widg')).toBe('var(--asset-etfs)');
		expect(assetAssigned.get('cash')).toBe('var(--asset-cash)');
		const allColors = sliceColors(items);
		expect(allColors.get('interest')).toMatch(/^var\(--data-\d+\)$/);
		expect(allColors.get('fees')).toMatch(/^var\(--data-\d+\)$/);
		expect(allColors.get('interest')).not.toBe(allColors.get('fees'));
	});

	it('writes a slice contribution in percentage points on days the portfolio has a return', () => {
		setLanguage('en');
		const report = { returns: [null, '0.00', '4.10'] } as unknown as PortfolioPerformanceReport;
		const slice = makeSlice({
			key: 'a',
			kind: 'holding',
			contributions: ['0.00', '0.00', '3.25']
		});
		expect(contributionAt(report, slice, 2)).toBe('+3.2 pp');
		expect(contributionAt(report, slice, 1)).toBe('+0.0 pp');
		expect(contributionAt(report, slice, 0)).toBeUndefined();
		expect(contributionAt(report, makeSlice({ key: 'b', kind: 'cash' }), 2)).toBeUndefined();
		expect(
			contributionAt(
				report,
				makeSlice({ key: 'c', kind: 'cash', contributions: ['0', '0', '-1.04'] }),
				2
			)
		).toBe('−1.0 pp');
		setLanguage('it');
		expect(contributionAt(report, slice, 2)).toBe('+3.2 p.p.');
		setLanguage('en');
	});

	it('builds localized slice labels and resolves headline TWR on legend filtering', () => {
		const isinFund = makeSlice({
			key: 'h1',
			kind: 'holding',
			symbol: 'CH0000000011',
			name: 'Alpha World',
			twr: '12.40',
			values: ['0.00', '100.00', '200.00'],
			returns: [null, '6.00', '12.40'],
			gain: '200.00'
		});
		const secondHolding = makeSlice({
			key: 'h2',
			kind: 'holding',
			symbol: 'ACME',
			name: 'Acme ETF',
			twr: '5.00',
			values: ['0.00', '20.00', '50.00'],
			returns: ['0.00', '2.00', '5.00'],
			gain: '50.00'
		});
		const trading = makeSlice({
			key: 'trading',
			kind: 'trading',
			name: 'Trading',
			twr: null,
			values: ['0.00', '40.00', '80.00'],
			returns: [],
			gain: '80.00'
		});
		expect(sliceLabel(isinFund, [isinFund, trading], true)).toBe('Alpha World');
		expect(sliceLabel(trading, [isinFund, trading], true)).toBe('Trading');

		const shares = makeSlice({ key: 'h3', kind: 'holding', symbol: 'WIDG', asset: 'ETFs' });
		const options = makeSlice({ key: 'h4', kind: 'holding', symbol: 'WIDG', asset: 'Options' });
		const interest = makeSlice({ key: 'interest', kind: 'interest', name: 'Interest' });
		const fees = makeSlice({ key: 'fees', kind: 'fees', name: 'Fees' });
		const cash = makeSlice({ key: 'cash', kind: 'cash', name: 'Cash & FX' });
		const special = [shares, options, interest, fees, cash];
		expect(sliceLabel(shares, special, false)).toBe('WIDG');
		expect(sliceLabel(options, special, false)).toBe('WIDG options');
		expect(sliceLabel(interest, special, false)).toBe('Interest');
		expect(sliceLabel(fees, special, false)).toBe('Fees');
		expect(sliceLabel(cash, special, false)).toBe('Cash & FX');
		setLanguage('it');
		try {
			expect(sliceLabel(options, special, false)).toBe('Opzioni WIDG');
			expect(sliceLabel(interest, special, false)).toBe('Interessi');
			expect(sliceLabel(fees, special, false)).toBe('Commissioni');
			expect(sliceLabel(cash, special, false)).toBe('Liquidità e cambi');
		} finally {
			setLanguage('en');
		}

		const report: PortfolioPerformanceReport = {
			currency: 'CHF',
			range: 'ytd',
			first: '2026-01-01',
			base: '2025-12-31',
			last: '2026-09-30',
			through: '2026-09-30',
			history_first: '2025-01-01',
			history_last: '2026-09-30',
			accounts: CHOICES,
			totals: {
				start: '1000.00',
				end: '1330.00',
				net_flows: '0.00',
				gain: '330.00',
				twr: '28.00',
				mwr: '28.00',
				mwr_a_year: false,
				twr_since: null
			},
			values: ['0.00', '160.00', '330.00'],
			returns: ['0.00', '14.50', '28.00'],
			series: [
				{
					day: '2025-12-31',
					value: '1000.00',
					invested: '1000.00',
					benchmarks: [],
					twr: '0.00',
					benchmark_returns: []
				},
				{
					day: '2026-05-01',
					value: '1160.00',
					invested: '1000.00',
					benchmarks: [],
					twr: '14.50',
					benchmark_returns: []
				},
				{
					day: '2026-09-30',
					value: '1330.00',
					invested: '1000.00',
					benchmarks: [],
					twr: '28.00',
					benchmark_returns: []
				}
			],
			by_account: [],
			by_holding: [isinFund, secondHolding, trading],
			baselines: [],
			missing_baselines: [],
			available_baselines: [],
			notes: []
		};

		const built = toChartSeries(report, 'holding', 5);
		expect(built.series.parts).toHaveLength(3);
		expect(shownTwr(report, built.slices, new Set()).twr).toBe('28.00');
		expect(shownTwrAt(report, built.slices, new Set(), 1).twr).toBe('14.50');
		expect(shownTwr(report, built.slices, new Set(['trading', 'h2'])).twr).toBe('12.40');
		expect(shownTwrAt(report, built.slices, new Set(['trading', 'h2']), 0).twr).toBeNull();
		expect(shownTwrAt(report, built.slices, new Set(['trading', 'h2']), 1).twr).toBe('6.00');
		// Multi-slice partial filtering has no combined TWR.
		expect(shownTwrAt(report, built.slices, new Set(['trading']), 1).twr).toBeNull();
		// Single slice without TWR returns (e.g. Trading) resolves to null.
		expect(shownTwr(report, built.slices, new Set(['h1', 'h2'])).twr).toBeNull();
		expect(shownTwrAt(report, built.slices, new Set(['h1', 'h2']), 1).twr).toBeNull();
	});
});
