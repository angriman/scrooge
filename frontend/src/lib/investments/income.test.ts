import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { PayingHolding, PayoutsReport } from '#lib/types.js';
import Income from './Income.svelte';
import {
	change,
	firstStatementMonth,
	highest,
	isTrailing,
	kindsOf,
	monthLabel,
	net,
	paid,
	stack,
	summarizePayoutChange,
	trailingFrom,
	transactionsOf,
	withheld
} from './income.js';

afterEach(() => {
	setLanguage('en');
});

const ACME: PayingHolding = {
	key: 'ACME',
	name: 'ACME Corp',
	symbol: 'ACME',
	type: 'stock',
	maturity: null,
	account: null,
	owner: null,
	dividends: '180.00',
	interest: '0.00',
	tax: '-13.50',
	count: 3,
	last: '2026-06-15'
};
const CASH: PayingHolding = {
	...ACME,
	key: 'IBKR USD',
	name: 'IBKR USD',
	symbol: null,
	type: null,
	maturity: null,
	account: 'IBKR USD',
	owner: null,
	dividends: '0.00',
	interest: '18.00',
	tax: '0.00'
};

describe('what investments paid', () => {
	it('adds dividends and interest, before and after tax', () => {
		expect(paid({ dividends: '180.00', interest: '18.50', tax: '-13.50' })).toBe('198.50');
		expect(net({ dividends: '180.00', interest: '18.50', tax: '-13.50' })).toBe('185.00');
		expect(net({ dividends: '180.00', interest: '18.50', tax: '0.00' })).toBe('198.50');
		expect(net({ dividends: '0.00', interest: '0.00', tax: '-5.00' })).toBe('-5.00');
		expect(net({ dividends: '120', interest: '30', tax: '-20', net: '130' })).toBe('130');
		expect(withheld('-13.50')).toBe('13.50');
		expect(withheld('0.00')).toBe('0.00');
	});

	it('compares with the year before after tax, only when something was left then', () => {
		const now = { dividends: '150', interest: '0', tax: '-15' };
		// Net is 135 vs 105 (+28.6%), not gross 150 vs 120 (+25.0%).
		expect(change(now, { dividends: '100', interest: '20', tax: '-15' })).toBe('28.6');
		// Same gross with more tax withheld is a drop in net income.
		expect(
			change(
				{ dividends: '100', interest: '0', tax: '-30' },
				{ dividends: '100', interest: '0', tax: '-15' }
			)
		).toBe('-17.6');
		// Uses API-provided net amounts directly when present.
		expect(
			change(
				{ dividends: '150', interest: '0', tax: '-20', net: '130' },
				{ dividends: '115', interest: '0', tax: '-15', net: '100' }
			)
		).toBe('30.0');
		expect(
			change(
				{ dividends: '0', interest: '0', tax: '-10' },
				{ dividends: '100', interest: '0', tax: '0' }
			)
		).toBe('-110.0');
		expect(change(now, { dividends: '0', interest: '0', tax: '0' })).toBeNull();
		expect(change(now, { dividends: '15', interest: '0', tax: '-15' })).toBeNull();
		expect(change(now, { dividends: '0', interest: '0', tax: '-15' })).toBeNull();
		expect(change(now, null)).toBeNull();
	});

	it('stacks the columns of the chart from nothing up', () => {
		const months = [
			{ dividends: '90', interest: '10', tax: '0' },
			{ dividends: '0', interest: '-4', tax: '0' }
		];
		expect(highest(months)).toBe(100);
		expect(highest([])).toBe(1);
		expect(stack(months[0], 2)).toEqual({ dividends: 180, interest: 20 });
		expect(stack(months[1], 2)).toEqual({ dividends: 0, interest: 0 });
		expect(monthLabel('2026-03')).toBe('Mar');
	});

	it('opens the transactions a holding is made of', () => {
		const range = { first: '2025-09-01', last: '2026-08-31' };
		expect(transactionsOf(ACME, range, 'Anna').toString()).toBe(
			'owner=Anna&from=2025-09-01&to=2026-08-31&kind=dividend%2Ctax&text=ACME'
		);
		// An account only one person has keeps everyone's figures shown.
		expect(transactionsOf(CASH, { first: null, last: null }, null).toString()).toBe(
			'kind=interest&account=IBKR+USD'
		);
		// One both have opens the rows of the person it is named after.
		const hers = { ...CASH, name: 'IBKR USD (Anna)', owner: 'Anna' };
		expect(transactionsOf(hers, range, null).toString()).toBe(
			'owner=Anna&from=2025-09-01&to=2026-08-31&kind=interest&account=IBKR+USD'
		);
		expect(kindsOf({ ...CASH, interest: '0', tax: '-4.50' })).toEqual(['tax']);
		expect(kindsOf({ ...CASH, interest: '0' })).toEqual(['dividend', 'interest', 'tax']);
	});

	it('knows when the range is the last twelve months', () => {
		expect(trailingFrom('2026-08-31')).toBe('2025-09-01');
		expect(trailingFrom('2026-12-31')).toBe('2026-01-01');
		const through = '2026-08-31';
		expect(isTrailing({ first: '2025-09-01', last: through, through })).toBe(true);
		expect(isTrailing({ first: '2026-01-01', last: through, through })).toBe(false);
		expect(isTrailing({ first: '2025-09-01', last: '2026-07-31', through })).toBe(false);
		expect(isTrailing({ first: null, last: null, through: null })).toBe(false);

		// When statements start inside the 12-month window, clamped 12m/YTD matches trailing.
		const people = [
			{ name: 'Lukas', first: '2025-01-15' },
			{ name: 'Anna', first: '2026-01-06' }
		];
		expect(firstStatementMonth(people, 'Anna')).toBe('2026-01-01');
		expect(firstStatementMonth(people, 'Lukas')).toBe('2025-01-01');
		expect(firstStatementMonth(people, null)).toBe('2025-01-01');
		expect(firstStatementMonth([{ name: 'Anna', first: null }], null)).toBeNull();

		expect(isTrailing({ first: '2026-01-01', last: through, through }, '2026-01-01')).toBe(true);
		expect(isTrailing({ first: '2026-03-01', last: through, through }, '2026-01-01')).toBe(false);
		// Longer history ("all") is not trailing.
		expect(isTrailing({ first: '2025-01-01', last: through, through }, '2025-01-01')).toBe(false);
	});
	it('renders asset-tinted monogram badges instead of blank spacers when some payers have logos', () => {
		const report: PayoutsReport = {
			currency: 'CHF',
			first: '2026-01-01',
			last: '2026-06-30',
			through: '2026-06-30',
			totals: { dividends: '200.00', interest: '18.00', tax: '-13.50', net: '204.50' },
			year_before: null,
			trailing: { dividends: '200.00', interest: '18.00', tax: '-13.50', net: '204.50' },
			months: [{ month: '2026-06', dividends: '200.00', interest: '18.00', tax: '-13.50' }],
			holdings: [
				{ ...ACME, key: 'WIDG', symbol: 'WIDG', name: 'Widget ETF', type: 'etf' },
				ACME,
				CASH
			]
		};
		const { body } = render(Income, {
			props: {
				income: report,
				logos: { WIDG: '/logos/WIDG?v=abc123' },
				range: 'in 2026',
				owner: null
			}
		});
		expect(body).toContain('/logos/WIDG?v=abc123');
		expect(body).toContain('var(--asset-stocks)');
		expect(body).toContain('>AC<');
		expect(body).toContain('var(--asset-cash)');
		expect(body).not.toContain('<span class="size-7 shrink-0" aria-hidden="true"></span>');
	});

	it('summarizes YoY payout changes with gain, loss, neutral zero, and null handling', () => {
		expect(summarizePayoutChange('28.6')).toEqual({ formatted: '+28.6%', tone: 'gain' });
		expect(summarizePayoutChange('-17.6')).toEqual({ formatted: '−17.6%', tone: 'loss' });
		expect(summarizePayoutChange('0.0')).toEqual({ formatted: '0.0%', tone: 'neutral' });
		expect(summarizePayoutChange('-0.04')).toEqual({ formatted: '0.0%', tone: 'neutral' });
		expect(summarizePayoutChange('0.04')).toEqual({ formatted: '0.0%', tone: 'neutral' });
		expect(summarizePayoutChange(null)).toBeNull();
	});
});

function sampleReport(overrides: Partial<PayoutsReport> = {}): PayoutsReport {
	return {
		currency: 'CHF',
		first: '2025-09-01',
		last: '2026-08-31',
		through: '2026-08-31',
		totals: { dividends: '150.00', interest: '0.00', tax: '-15.00', net: '135.00' },
		year_before: { dividends: '100.00', interest: '20.00', tax: '-15.00', net: '105.00' },
		trailing: { dividends: '150.00', interest: '0.00', tax: '-15.00', net: '135.00' },
		months: [{ month: '2026-06', dividends: '150.00', interest: '0.00', tax: '-15.00' }],
		holdings: [ACME],
		...overrides
	};
}

describe('investments Income.svelte YoY badge rendering', () => {
	it('renders the compact YoY chip with tooltip and persistent after-tax note in English', () => {
		setLanguage('en');
		const { body } = render(Income, {
			props: {
				income: sampleReport(),
				logos: {},
				range: 'over the past year',
				owner: null
			}
		});
		expect(body).toContain('+28.6% YoY');
		expect(body).toContain('bg-gain-soft text-gain');
		expect(body).toContain('title="Compared with the same dates a year earlier"');
		expect(body).toContain('Dividends and interest, after the tax withheld.');
		expect(body).not.toContain('on the same months a year before');
	});

	it('localizes the compact a/a chip and tooltip in Italian', () => {
		setLanguage('it');
		const { body } = render(Income, {
			props: {
				income: sampleReport({
					totals: { dividends: '100.00', interest: '0.00', tax: '-30.00', net: '70.00' },
					year_before: { dividends: '100.00', interest: '0.00', tax: '-15.00', net: '85.00' }
				}),
				logos: {},
				range: 'nell’ultimo anno',
				owner: null
			}
		});
		expect(body).toContain('−17.6% a/a');
		expect(body).toContain('bg-loss-soft text-loss');
		expect(body).toContain('title="Rispetto alle stesse date un anno prima"');
		expect(body).toContain('Dividendi e interessi, al netto delle ritenute.');
		expect(body).not.toContain('rispetto agli stessi mesi dell’anno scorso');
	});

	it('renders a neutral 0.0% YoY chip on flat payouts and omits the chip when year_before is null', () => {
		setLanguage('en');
		const flat = render(Income, {
			props: {
				income: sampleReport({
					totals: { dividends: '100.00', interest: '0.00', tax: '0.00', net: '100.00' },
					year_before: { dividends: '100.00', interest: '0.00', tax: '0.00', net: '100.00' }
				}),
				logos: {},
				range: 'over the past year',
				owner: null
			}
		});
		expect(flat.body).toContain('0.0% YoY');
		expect(flat.body).toContain('bg-sunken text-ink-secondary dark:bg-raised');
		expect(flat.body).toContain('Dividends and interest, after the tax withheld.');

		const noPrior = render(Income, {
			props: {
				income: sampleReport({ year_before: null }),
				logos: {},
				range: 'over the past year',
				owner: null
			}
		});
		expect(noPrior.body).not.toContain('YoY');
		expect(noPrior.body).toContain('Dividends and interest, after the tax withheld.');
	});
});
