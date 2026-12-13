import { createRawSnippet } from 'svelte';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CurrencyTotal, Transaction } from '#lib/types.js';
import Summary from './Summary.svelte';
import {
	groupByDay,
	hasNonZero,
	hasWideCurrency,
	summarizeTotals,
	summaryView
} from './summary.js';

function row(overrides: Partial<Transaction> = {}): Transaction {
	return {
		id: 't1',
		owner: 'Lukas',
		account: 'Migros',
		date: '2026-09-16',
		booking_date: '2026-09-17',
		amount: '-10.25',
		currency: 'CHF',
		description: 'Groceries',
		counterparty: 'Coop',
		kind: 'expense',
		category: 'Groceries',
		category_parent: 'Food',
		file: 1,
		original: null,
		recurring: null,
		changeable: true,
		merchant: 'Coop',
		category_context: true,
		...overrides
	};
}

describe('groupByDay', () => {
	it('groups consecutive rows by occurrence date and sums per currency without float drift', () => {
		const rows = [
			row({ id: '1', date: '2026-09-16', amount: '-0.10', currency: 'CHF' }),
			row({ id: '2', date: '2026-09-16', amount: '-0.20', currency: 'CHF' }),
			row({ id: '3', date: '2026-09-16', amount: '12.50', currency: 'USD' }),
			row({ id: '4', date: '2026-09-15', amount: '-45.00', currency: 'CHF' })
		];
		const groups = groupByDay(rows, false);
		expect(groups.map((g) => g.day)).toEqual(['2026-09-16', '2026-09-15']);
		expect(groups[0].totals).toEqual([
			{ currency: 'CHF', total: '-0.30' },
			{ currency: 'USD', total: '12.50' }
		]);
		expect(groups[1].totals).toEqual([{ currency: 'CHF', total: '-45.00' }]);
	});

	it('groups by booking_date when booking is true', () => {
		const rows = [
			row({ id: '1', date: '2026-09-16', booking_date: '2026-09-18', amount: '-25.00' }),
			row({ id: '2', date: '2026-09-17', booking_date: '2026-09-18', amount: '-15.50' })
		];
		const groups = groupByDay(rows, true);
		expect(groups).toHaveLength(1);
		expect(groups[0].day).toBe('2026-09-18');
		expect(groups[0].totals).toEqual([{ currency: 'CHF', total: '-40.50' }]);
	});
});

describe('hasWideCurrency', () => {
	afterEach(() => {
		setCurrencyDisplay('symbol');
	});

	it('returns false when empty or containing only single-character currency symbols', () => {
		expect(hasWideCurrency([])).toBe(false);
		expect(hasWideCurrency(['USD', 'EUR', 'GBP', 'JPY'])).toBe(false);
		expect(hasWideCurrency([' usd ', 'eur', 'jpy'])).toBe(false);
	});

	it('returns true when any currency renders as a multi-character unit', () => {
		expect(hasWideCurrency(['USD', 'CHF'])).toBe(true);
		expect(hasWideCurrency(['CAD'])).toBe(true);

		setCurrencyDisplay('code');
		expect(hasWideCurrency(['USD', 'EUR', 'GBP'])).toBe(true);
		expect(hasWideCurrency(['JPY'])).toBe(true);
	});
});

const stripHtml = (html: string) =>
	html
		.replace(/<!--[\s\S]*?-->/g, '')
		.replace(/<[^>]+>/g, ' ')
		.replace(/\s+/g, ' ')
		.trim();

function totalItem(
	overrides: Partial<CurrencyTotal> & Pick<CurrencyTotal, 'currency' | 'count' | 'total'>
): CurrencyTotal {
	const money_in = overrides.money_in ?? '0';
	const money_out = overrides.money_out ?? '0';
	return {
		money_in,
		money_out,
		cashflow_in: overrides.cashflow_in ?? money_in,
		cashflow_out: overrides.cashflow_out ?? money_out,
		transfer_in: overrides.transfer_in ?? '0',
		transfer_out: overrides.transfer_out ?? '0',
		transfers: overrides.transfers ?? '0',
		transfer_count: overrides.transfer_count ?? 0,
		...overrides
	};
}

describe('transactions summary totals', () => {
	afterEach(() => {
		setLanguage('en');
		setCurrencyDisplay('symbol');
	});

	it('detects non-zero decimal amounts exactly without floats', () => {
		expect(hasNonZero('0')).toBe(false);
		expect(hasNonZero('0.00')).toBe(false);
		expect(hasNonZero('-0.00')).toBe(false);
		expect(hasNonZero('+0')).toBe(false);
		expect(hasNonZero('0.000000001')).toBe(true);
		expect(hasNonZero('-45.20')).toBe(true);
		expect(hasNonZero('1500')).toBe(true);
	});

	it('summarizes one-sided, two-sided, and transfer-separated currencies accurately', () => {
		const oneSided: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 2,
				total: '-125.20',
				money_in: '0',
				money_out: '-125.20'
			})
		];
		expect(summarizeTotals(oneSided)).toEqual({
			detailed: false,
			hasTransfers: false,
			items: [
				{
					currency: 'CHF',
					moneyIn: null,
					moneyOut: '125.20',
					transfers: null,
					net: '-125.20',
					multiPart: false
				}
			]
		});

		const mixed: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 10,
				total: '20.00',
				money_in: '1500.00',
				money_out: '-1480.00'
			}),
			totalItem({ currency: 'EUR', count: 1, total: '-30.00', money_in: '0', money_out: '-30.00' }),
			totalItem({ currency: 'GBP', count: 1, total: '0', money_in: '0', money_out: '0' })
		];
		expect(summarizeTotals(mixed)).toEqual({
			detailed: true,
			hasTransfers: false,
			items: [
				{
					currency: 'CHF',
					moneyIn: '1500.00',
					moneyOut: '1480.00',
					transfers: null,
					net: '20.00',
					multiPart: true
				},
				{
					currency: 'EUR',
					moneyIn: null,
					moneyOut: '30.00',
					transfers: null,
					net: '-30.00',
					multiPart: false
				},
				{
					currency: 'GBP',
					moneyIn: null,
					moneyOut: null,
					transfers: null,
					net: '0',
					multiPart: false
				}
			]
		});

		// Zero-amount in-kind security transfer does not activate hasTransfers.
		const zeroTransfer: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 2,
				total: '-45.20',
				money_in: '0',
				money_out: '-45.20',
				cashflow_in: '0',
				cashflow_out: '-45.20',
				transfer_in: '0',
				transfer_out: '0',
				transfers: '0',
				transfer_count: 1
			})
		];
		expect(summarizeTotals(zeroTransfer)).toEqual({
			detailed: false,
			hasTransfers: false,
			items: [
				{
					currency: 'CHF',
					moneyIn: null,
					moneyOut: '45.20',
					transfers: null,
					net: '-45.20',
					multiPart: false
				}
			]
		});
	});

	it('classifies summary presentation mode into grid, inline, or prose', () => {
		const grid = summaryView(
			summarizeTotals([
				totalItem({
					currency: 'CHF',
					count: 10,
					total: '20.00',
					money_in: '1500.00',
					money_out: '-1480.00'
				}),
				totalItem({
					currency: 'EUR',
					count: 1,
					total: '-30.00',
					money_in: '0',
					money_out: '-30.00'
				})
			])
		);
		expect(grid.mode).toBe('grid');
		if (grid.mode === 'grid') {
			expect(grid.items.map((item) => item.currency)).toEqual(['CHF', 'EUR']);
		}

		const inline = summaryView(
			summarizeTotals([
				totalItem({
					currency: 'CHF',
					count: 4,
					total: '20.00',
					money_in: '100.00',
					money_out: '-80.00'
				})
			])
		);
		expect(inline.mode).toBe('inline');
		if (inline.mode === 'inline') {
			expect(inline.item.currency).toBe('CHF');
		}

		const prose = summaryView(
			summarizeTotals([
				totalItem({
					currency: 'CHF',
					count: 2,
					total: '-125.20',
					money_in: '0',
					money_out: '-125.20'
				})
			])
		);
		expect(prose.mode).toBe('prose');

		const emptyProse = summaryView(summarizeTotals([]));
		expect(emptyProse).toEqual({ mode: 'prose', items: [] });
	});

	it('keeps concise singular/plural prose when all currencies are one-sided, transfer-only, or zero', () => {
		setCurrencyDisplay('code');
		const single = render(Summary, {
			props: {
				count: 1,
				totals: [
					totalItem({
						currency: 'CHF',
						count: 1,
						total: '-45.20',
						money_in: '0',
						money_out: '-45.20'
					})
				]
			}
		}).body;
		expect(stripHtml(single)).toBe('1 transaction adds up to −45 .20 CHF');

		const outflowsOnly = render(Summary, {
			props: {
				count: 3,
				totals: [
					totalItem({
						currency: 'CHF',
						count: 2,
						total: '-125.20',
						money_in: '0',
						money_out: '-125.20'
					}),
					totalItem({
						currency: 'EUR',
						count: 1,
						total: '-30.00',
						money_in: '0',
						money_out: '-30.00'
					})
				]
			}
		}).body;
		expect(stripHtml(outflowsOnly)).toBe('3 transactions add up to −125 .20 CHF and −30 .00 EUR');
		expect(outflowsOnly).not.toContain('In ');

		const inflowsOnly = render(Summary, {
			props: {
				count: 2,
				totals: [
					totalItem({
						currency: 'CHF',
						count: 2,
						total: '12100',
						money_in: '12100',
						money_out: '0'
					})
				]
			}
		}).body;
		expect(stripHtml(inflowsOnly)).toBe('2 transactions add up to 12’100 .00 CHF');
		expect(inflowsOnly).not.toContain('Out ');

		// Transfer-only filters (even with both inflows and outflows) stay concise without In/Out wording.
		const transfersOnly = render(Summary, {
			props: {
				count: 3,
				totals: [
					totalItem({
						currency: 'CHF',
						count: 2,
						total: '-500.00',
						money_in: '1000.00',
						money_out: '-1500.00',
						cashflow_in: '0',
						cashflow_out: '0',
						transfer_in: '1000.00',
						transfer_out: '-1500.00',
						transfers: '-500.00',
						transfer_count: 2
					}),
					totalItem({
						currency: 'EUR',
						count: 1,
						total: '300.00',
						money_in: '300.00',
						money_out: '0',
						cashflow_in: '0',
						cashflow_out: '0',
						transfer_in: '300.00',
						transfer_out: '0',
						transfers: '300.00',
						transfer_count: 1
					})
				]
			}
		}).body;
		expect(stripHtml(transfersOnly)).toBe('3 transactions add up to −500 .00 CHF and 300 .00 EUR');
		expect(transfersOnly).not.toContain('In ');
		expect(transfersOnly).not.toContain('Out ');
		expect(transfersOnly).not.toContain('<table');

		const zeroOnly = render(Summary, {
			props: {
				count: 1,
				totals: [
					totalItem({ currency: 'CHF', count: 1, total: '0', money_in: '0', money_out: '0' })
				]
			}
		}).body;
		expect(stripHtml(zeroOnly)).toBe('1 transaction adds up to 0 .00 CHF');
		expect(zeroOnly).not.toContain('<table');

		const empty = render(Summary, {
			props: {
				count: 0,
				totals: []
			}
		}).body;
		expect(stripHtml(empty)).toBe('0 transactions');
		expect(empty).toContain('aria-live="polite"');
		expect(empty).not.toContain('<table');
	});

	it('keeps single-currency two-sided totals inline beside the count in EN and IT', () => {
		setCurrencyDisplay('code');
		const twoSided: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 12,
				total: '-20.00',
				money_in: '1500.00',
				money_out: '-1520.00'
			})
		];

		const enBody = render(Summary, { props: { count: 12, totals: twoSided } }).body;
		expect(stripHtml(enBody)).toBe(
			'12 transactions In 1’500 .00 CHF · Out 1’520 .00 CHF · Net −20 .00 CHF'
		);
		expect(enBody).toContain('aria-live="polite"');
		expect(enBody).toContain('text-gain');
		expect(enBody).toContain('whitespace-nowrap');
		expect(enBody).not.toContain('Transfers');
		// Single currency stays flat inline without pill chrome or a stacked table.
		expect(enBody).not.toContain('bg-sunken');
		expect(enBody).not.toContain('rounded-control');
		expect(enBody).not.toContain('<table');

		setLanguage('it');
		const itBody = render(Summary, { props: { count: 12, totals: twoSided } }).body;
		expect(stripHtml(itBody)).toBe(
			'12 movimenti Entrate 1’500 .00 CHF · Uscite 1’520 .00 CHF · Netto −20 .00 CHF'
		);
		expect(itBody).not.toContain('<table');
	});

	it('separates Transfers inline for single-currency mixed, one-sided, and canceling transfer totals', () => {
		setCurrencyDisplay('code');
		const mixed: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 15,
				total: '2500.00',
				money_in: '6000.00',
				money_out: '-3500.00',
				cashflow_in: '6000.00',
				cashflow_out: '-2000.00',
				transfer_in: '0',
				transfer_out: '-1500.00',
				transfers: '-1500.00',
				transfer_count: 2
			})
		];

		const enMixed = render(Summary, { props: { count: 15, totals: mixed } }).body;
		expect(stripHtml(enMixed)).toBe(
			'15 transactions In 6’000 .00 CHF · Out 2’000 .00 CHF · Transfers −1’500 .00 CHF · Net 2’500 .00 CHF'
		);
		expect(enMixed).toContain('text-ink-secondary');
		expect(enMixed).not.toContain('<table');

		// One-sided regular outflow + positive transfer omits zero In and adds explicit '+' sign.
		const outPlusTransfer: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 4,
				total: '500.00',
				money_in: '1000.00',
				money_out: '-500.00',
				cashflow_in: '0',
				cashflow_out: '-500.00',
				transfer_in: '1000.00',
				transfer_out: '0',
				transfers: '1000.00',
				transfer_count: 1
			})
		];
		const outBody = render(Summary, { props: { count: 4, totals: outPlusTransfer } }).body;
		expect(stripHtml(outBody)).toBe(
			'4 transactions Out 500 .00 CHF · Transfers +1’000 .00 CHF · Net 500 .00 CHF'
		);

		// One-sided regular inflow + negative transfer omits zero Out.
		const inPlusTransfer: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 3,
				total: '4500.00',
				money_in: '6000.00',
				money_out: '-1500.00',
				cashflow_in: '6000.00',
				cashflow_out: '0',
				transfer_in: '0',
				transfer_out: '-1500.00',
				transfers: '-1500.00',
				transfer_count: 1
			})
		];
		const inBody = render(Summary, { props: { count: 3, totals: inPlusTransfer } }).body;
		expect(stripHtml(inBody)).toBe(
			'3 transactions In 6’000 .00 CHF · Transfers −1’500 .00 CHF · Net 4’500 .00 CHF'
		);

		// Paired canceling transfers (+1000 and -1000) show Transfers 0.00 without a leading '+'.
		const canceling: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 3,
				total: '-500.00',
				money_in: '1000.00',
				money_out: '-1500.00',
				cashflow_in: '0',
				cashflow_out: '-500.00',
				transfer_in: '1000.00',
				transfer_out: '-1000.00',
				transfers: '0',
				transfer_count: 2
			})
		];
		const cancelingBody = render(Summary, { props: { count: 3, totals: canceling } }).body;
		expect(stripHtml(cancelingBody)).toBe(
			'3 transactions Out 500 .00 CHF · Transfers 0 .00 CHF · Net −500 .00 CHF'
		);

		setLanguage('it');
		const itMixed = render(Summary, { props: { count: 15, totals: mixed } }).body;
		expect(stripHtml(itMixed)).toBe(
			'15 movimenti Entrate 6’000 .00 CHF · Uscite 2’000 .00 CHF · Trasferimenti −1’500 .00 CHF · Netto 2’500 .00 CHF'
		);
	});

	it('frames multi-currency detailed totals in separated single-row columns for 2, 3, and 4 currencies and bordered tiles for 5+ currencies', () => {
		setCurrencyDisplay('code');
		const twoCurrencies: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 5,
				total: '20.00',
				money_in: '1500.00',
				money_out: '-1480.00'
			}),
			totalItem({ currency: 'EUR', count: 2, total: '-30.00', money_in: '0', money_out: '-30.00' })
		];
		const twoBody = render(Summary, { props: { count: 7, totals: twoCurrencies } }).body;
		expect(twoBody).toContain('aria-live="polite"');
		expect(twoBody).toContain('rounded-panel border border-line bg-panel');
		expect(twoBody).not.toContain('<table');

		const twoList = twoBody.match(/<ul[^>]*>[\s\S]*?<\/ul>/)?.[0] ?? '';
		expect(twoList).toContain('md:grid-cols-2');
		expect(twoList).toContain('md:divide-x');
		expect(twoBody.indexOf('7 transactions')).toBeGreaterThan(-1);
		expect(twoBody.indexOf('7 transactions')).toBeLessThan(twoBody.indexOf('<ul'));

		const twoItems = [...twoList.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) => ({
			html: m[0],
			text: stripHtml(m[1])
		}));
		expect(twoItems).toHaveLength(2);
		expect(twoItems[0].text).toBe('CHF Net 20 .00 In 1’500 .00 Out 1’480 .00');
		expect(twoItems[0].html).toContain('text-gain');
		expect(twoItems[0].html).toContain('<dl');
		expect(twoItems[0].text.match(/\bCHF\b/g)).toHaveLength(1);

		expect(twoItems[1].text).toBe('EUR Net −30 .00 Out 30 .00');
		expect(twoItems[1].text).not.toContain('In ');
		expect(twoItems[1].html).not.toContain('text-gain');

		const threeCurrencies: CurrencyTotal[] = [
			...twoCurrencies,
			totalItem({ currency: 'USD', count: 1, total: '50.00', money_in: '50.00', money_out: '0' })
		];
		const threeBody = render(Summary, { props: { count: 8, totals: threeCurrencies } }).body;
		const threeList = threeBody.match(/<ul[^>]*>[\s\S]*?<\/ul>/)?.[0] ?? '';
		expect(threeList).toContain('md:grid-cols-3');
		expect(threeList).toContain('md:divide-x');
		const threeItems = [...threeList.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) =>
			stripHtml(m[1])
		);
		expect(threeItems).toEqual([
			'CHF Net 20 .00 In 1’500 .00 Out 1’480 .00',
			'EUR Net −30 .00 Out 30 .00',
			'USD Net 50 .00 In 50 .00'
		]);

		const fourCurrencies: CurrencyTotal[] = [
			...threeCurrencies,
			totalItem({ currency: 'GBP', count: 1, total: '0', money_in: '0', money_out: '0' })
		];
		const fourBody = render(Summary, { props: { count: 9, totals: fourCurrencies } }).body;
		const fourList = fourBody.match(/<ul[^>]*>[\s\S]*?<\/ul>/)?.[0] ?? '';
		expect(fourList).toContain('sm:grid-cols-2');
		expect(fourList).toContain('lg:grid-cols-4');

		const fourItems = [...fourList.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) => ({
			html: m[0],
			text: stripHtml(m[1])
		}));
		expect(fourItems).toHaveLength(4);
		expect(fourItems[0].html).toContain('sm:border-r');
		expect(fourItems[1].html).toContain('lg:border-r');
		expect(fourItems[2].html).toContain('sm:border-t');
		expect(fourItems[2].html).toContain('sm:border-r');
		expect(fourItems[3].text).toBe('GBP Net 0 .00');
		expect(fourItems[3].text).not.toContain('In ');
		expect(fourItems[3].text).not.toContain('Out ');
		expect(fourItems[3].text).not.toContain('Transfers');
		expect(fourItems[3].html).not.toContain('<dl');

		const fiveCurrencies: CurrencyTotal[] = [
			...fourCurrencies,
			totalItem({ currency: 'JPY', count: 2, total: '0', money_in: '0', money_out: '0' })
		];
		const fiveBody = render(Summary, { props: { count: 11, totals: fiveCurrencies } }).body;
		const fiveList = fiveBody.match(/<ul[^>]*>[\s\S]*?<\/ul>/)?.[0] ?? '';
		expect(fiveList).toContain('xl:grid-cols-4');
		const fiveItems = [...fiveList.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) => m[0]);
		expect(fiveItems).toHaveLength(5);
		expect(fiveItems[0]).toContain('border-line');
		expect(fiveItems[0]).toContain('rounded-control');
	});

	it('renders Transfers in multi-currency grids with explicit signs and omits zero parts', () => {
		setCurrencyDisplay('code');
		const mixedWithTransfers: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 6,
				total: '-980.00',
				money_in: '1500.00',
				money_out: '-2480.00',
				cashflow_in: '1500.00',
				cashflow_out: '-1480.00',
				transfer_in: '0',
				transfer_out: '-1000.00',
				transfers: '-1000.00',
				transfer_count: 1
			}),
			totalItem({
				currency: 'EUR',
				count: 1,
				total: '300.00',
				money_in: '300.00',
				money_out: '0',
				cashflow_in: '0',
				cashflow_out: '0',
				transfer_in: '300.00',
				transfer_out: '0',
				transfers: '300.00',
				transfer_count: 1
			}),
			totalItem({
				currency: 'USD',
				count: 3,
				total: '-500.00',
				money_in: '1000.00',
				money_out: '-1500.00',
				cashflow_in: '0',
				cashflow_out: '-500.00',
				transfer_in: '1000.00',
				transfer_out: '-1000.00',
				transfers: '0',
				transfer_count: 2
			})
		];

		const enBody = render(Summary, { props: { count: 10, totals: mixedWithTransfers } }).body;
		const enItems = [...enBody.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) => stripHtml(m[1]));
		expect(enItems).toEqual([
			'CHF Net −980 .00 In 1’500 .00 Out 1’480 .00 Transfers −1’000 .00',
			'EUR Net 300 .00 Transfers +300 .00',
			'USD Net −500 .00 Out 500 .00 Transfers 0 .00'
		]);

		setLanguage('it');
		const itBody = render(Summary, { props: { count: 10, totals: mixedWithTransfers } }).body;
		const itItems = [...itBody.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) => stripHtml(m[1]));
		expect(itItems).toEqual([
			'CHF Netto −980 .00 Entrate 1’500 .00 Uscite 1’480 .00 Trasferimenti −1’000 .00',
			'EUR Netto 300 .00 Trasferimenti +300 .00',
			'USD Netto −500 .00 Uscite 500 .00 Trasferimenti 0 .00'
		]);
	});

	it('localizes multi-currency grid labels in Italian and respects symbol vs code display', () => {
		const mixed: CurrencyTotal[] = [
			totalItem({
				currency: 'CHF',
				count: 4,
				total: '1192.94',
				money_in: '13369.81',
				money_out: '-12176.87'
			}),
			totalItem({
				currency: 'EUR',
				count: 2,
				total: '-250.54',
				money_in: '412.27',
				money_out: '-662.81'
			}),
			totalItem({
				currency: 'USD',
				count: 3,
				total: '-10254.63',
				money_in: '29415.09',
				money_out: '-39669.72'
			})
		];

		setLanguage('it');
		setCurrencyDisplay('symbol');
		const symbolBody = render(Summary, { props: { count: 9, totals: mixed } }).body;
		const symbolItems = [...symbolBody.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) =>
			stripHtml(m[1])
		);
		expect(symbolItems).toEqual([
			'Fr. Netto 1’192 .94 Entrate 13’369 .81 Uscite 12’176 .87',
			'€ Netto −250 .54 Entrate 412 .27 Uscite 662 .81',
			'$ Netto −10’254 .63 Entrate 29’415 .09 Uscite 39’669 .72'
		]);

		setCurrencyDisplay('code');
		const codeBody = render(Summary, { props: { count: 9, totals: mixed } }).body;
		const codeItems = [...codeBody.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((m) =>
			stripHtml(m[1])
		);
		expect(codeItems.map((text) => text.split(' ')[0])).toEqual(['CHF', 'EUR', 'USD']);
	});

	it('renders optional actions snippet in grid, inline, and prose modes inside the framed panel', () => {
		setCurrencyDisplay('code');
		const actions = createRawSnippet(() => ({
			render: () => '<a href="/transactions.csv">Download CSV</a>'
		}));

		const gridBody = render(Summary, {
			props: {
				count: 7,
				totals: [
					totalItem({
						currency: 'CHF',
						count: 5,
						total: '20.00',
						money_in: '1500.00',
						money_out: '-1480.00'
					}),
					totalItem({
						currency: 'EUR',
						count: 2,
						total: '-30.00',
						money_in: '0',
						money_out: '-30.00'
					})
				],
				actions
			}
		}).body;
		expect(gridBody).toContain('Download CSV');
		expect(gridBody.indexOf('Download CSV')).toBeLessThan(gridBody.indexOf('<ul'));

		const inlineBody = render(Summary, {
			props: {
				count: 12,
				totals: [
					totalItem({
						currency: 'CHF',
						count: 12,
						total: '-20.00',
						money_in: '1500.00',
						money_out: '-1520.00'
					})
				],
				actions
			}
		}).body;
		expect(inlineBody).toContain('rounded-panel border border-line bg-panel');
		expect(inlineBody).toContain('Download CSV');

		const proseBody = render(Summary, {
			props: {
				count: 1,
				totals: [
					totalItem({
						currency: 'CHF',
						count: 1,
						total: '-45.20',
						money_in: '0',
						money_out: '-45.20'
					})
				],
				actions
			}
		}).body;
		expect(proseBody).toContain('rounded-panel border border-line bg-panel');
		expect(proseBody).toContain('Download CSV');

		const withoutActions = render(Summary, {
			props: {
				count: 1,
				totals: [
					totalItem({
						currency: 'CHF',
						count: 1,
						total: '-45.20',
						money_in: '0',
						money_out: '-45.20'
					})
				]
			}
		}).body;
		expect(withoutActions).not.toContain('Download CSV');
	});
});
