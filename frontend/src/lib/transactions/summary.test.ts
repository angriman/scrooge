import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CurrencyTotal, Transaction } from '#lib/types.js';
import Summary from './Summary.svelte';
import { groupByDay, hasNonZero, hasWideCurrency, summarizeTotals } from './summary.js';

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

	it('summarizes one-sided and two-sided currencies accurately', () => {
		const oneSided: CurrencyTotal[] = [
			{ currency: 'CHF', count: 2, total: '-125.20', money_in: '0', money_out: '-125.20' }
		];
		expect(summarizeTotals(oneSided)).toEqual({
			detailed: false,
			items: [
				{
					currency: 'CHF',
					moneyIn: null,
					moneyOut: '125.20',
					net: '-125.20',
					twoSided: false
				}
			]
		});

		const mixed: CurrencyTotal[] = [
			{ currency: 'CHF', count: 10, total: '20.00', money_in: '1500.00', money_out: '-1480.00' },
			{ currency: 'EUR', count: 1, total: '-30.00', money_in: '0', money_out: '-30.00' },
			{ currency: 'GBP', count: 1, total: '0', money_in: '0', money_out: '0' }
		];
		expect(summarizeTotals(mixed)).toEqual({
			detailed: true,
			items: [
				{
					currency: 'CHF',
					moneyIn: '1500.00',
					moneyOut: '1480.00',
					net: '20.00',
					twoSided: true
				},
				{
					currency: 'EUR',
					moneyIn: null,
					moneyOut: '30.00',
					net: '-30.00',
					twoSided: false
				},
				{
					currency: 'GBP',
					moneyIn: null,
					moneyOut: null,
					net: '0',
					twoSided: false
				}
			]
		});
	});

	it('keeps concise singular/plural prose when all currencies are one-sided or zero', () => {
		setCurrencyDisplay('code');
		const single = render(Summary, {
			props: {
				count: 1,
				totals: [{ currency: 'CHF', count: 1, total: '-45.20', money_in: '0', money_out: '-45.20' }]
			}
		}).body;
		expect(stripHtml(single)).toBe('1 transaction adds up to −45 .20 CHF');

		const outflowsOnly = render(Summary, {
			props: {
				count: 3,
				totals: [
					{ currency: 'CHF', count: 2, total: '-125.20', money_in: '0', money_out: '-125.20' },
					{ currency: 'EUR', count: 1, total: '-30.00', money_in: '0', money_out: '-30.00' }
				]
			}
		}).body;
		expect(stripHtml(outflowsOnly)).toBe('3 transactions add up to −125 .20 CHF and −30 .00 EUR');
		expect(outflowsOnly).not.toContain('In ');

		const inflowsOnly = render(Summary, {
			props: {
				count: 2,
				totals: [{ currency: 'CHF', count: 2, total: '12100', money_in: '12100', money_out: '0' }]
			}
		}).body;
		expect(stripHtml(inflowsOnly)).toBe('2 transactions add up to 12’100 .00 CHF');
		expect(inflowsOnly).not.toContain('Out ');

		const zeroOnly = render(Summary, {
			props: {
				count: 1,
				totals: [{ currency: 'CHF', count: 1, total: '0', money_in: '0', money_out: '0' }]
			}
		}).body;
		expect(stripHtml(zeroOnly)).toBe('1 transaction adds up to 0 .00 CHF');
	});

	it('renders In, Out, and Net totals for two-sided currencies in EN and IT', () => {
		setCurrencyDisplay('code');
		const twoSided: CurrencyTotal[] = [
			{ currency: 'CHF', count: 12, total: '-20.00', money_in: '1500.00', money_out: '-1520.00' }
		];

		const enBody = render(Summary, { props: { count: 12, totals: twoSided } }).body;
		expect(stripHtml(enBody)).toBe(
			'12 transactions In 1’500 .00 CHF · Out 1’520 .00 CHF · Net −20 .00 CHF'
		);
		expect(enBody).toContain('text-gain');
		expect(enBody).toContain('whitespace-nowrap');
		// Single currency stays flat without pill chrome.
		expect(enBody).not.toContain('bg-sunken');

		setLanguage('it');
		const itBody = render(Summary, { props: { count: 12, totals: twoSided } }).body;
		expect(stripHtml(itBody)).toBe(
			'12 movimenti Entrate 1’500 .00 CHF · Uscite 1’520 .00 CHF · Netto −20 .00 CHF'
		);
	});

	it('renders mixed multi-currency totals without redundant zeros on one-sided siblings', () => {
		setCurrencyDisplay('code');
		const mixed: CurrencyTotal[] = [
			{ currency: 'CHF', count: 5, total: '20.00', money_in: '1500.00', money_out: '-1480.00' },
			{ currency: 'EUR', count: 2, total: '-30.00', money_in: '0', money_out: '-30.00' },
			{ currency: 'USD', count: 1, total: '50.00', money_in: '50.00', money_out: '0' },
			{ currency: 'GBP', count: 1, total: '0', money_in: '0', money_out: '0' }
		];
		const body = render(Summary, { props: { count: 9, totals: mixed } }).body;
		expect(stripHtml(body)).toBe(
			'9 transactions In 1’500 .00 CHF · Out 1’480 .00 CHF · Net 20 .00 CHF Out 30 .00 EUR In 50 .00 USD Net 0 .00 GBP'
		);
		// Multi-currency detailed view groups each currency cleanly.
		expect(body).toContain('bg-sunken');
	});
});
