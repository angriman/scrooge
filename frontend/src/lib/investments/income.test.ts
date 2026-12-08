import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { PayingHolding, PayoutsReport } from '#lib/types.js';
import Income from './Income.svelte';
import {
	change,
	firstStatementMonth,
	highest,
	INTEREST_COLOR,
	isTrailing,
	kindsOf,
	maxGross,
	monthLabel,
	monthTickLabel,
	net,
	niceCeiling,
	paid,
	resolveMonthIndex,
	stack,
	summarizePayoutChange,
	trailingFrom,
	transactionsOf,
	visibleTickIndices,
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
		// Single-kind holdings filter by category so bank-account payouts/reclaims (kind=income)
		// match and credit interest excludes margin debit interest (interest_charged).
		// An account only one person has keeps everyone's figures shown.
		expect(transactionsOf(CASH, { first: null, last: null }, null).toString()).toBe(
			'category=interest&account=IBKR+USD'
		);
		// One both have opens the rows of the person it is named after.
		const hers = { ...CASH, name: 'IBKR USD (Anna)', owner: 'Anna' };
		expect(transactionsOf(hers, range, null).toString()).toBe(
			'owner=Anna&from=2025-09-01&to=2026-08-31&category=interest&account=IBKR+USD'
		);
		const reclaim: PayingHolding = {
			...ACME,
			key: 'TAX OFFICE',
			name: 'TAX OFFICE',
			symbol: null,
			type: null,
			dividends: '0.00',
			interest: '0.00',
			tax: '250.00'
		};
		expect(transactionsOf(reclaim, range, 'Lukas').toString()).toBe(
			'owner=Lukas&from=2025-09-01&to=2026-08-31&category=withholding_tax&text=TAX+OFFICE'
		);
		const dividendOnly: PayingHolding = { ...ACME, tax: '0.00' };
		expect(transactionsOf(dividendOnly, range, 'Lukas').toString()).toBe(
			'owner=Lukas&from=2025-09-01&to=2026-08-31&category=dividends&text=ACME'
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
		// 1-of-2 and 0-of-2 configured households ignore empty partners with first=null.
		const partial = [
			{ name: 'Anna', first: null },
			{ name: 'Lukas', first: '2025-04-12' }
		];
		expect(firstStatementMonth(partial, null)).toBe('2025-04-01');
		expect(firstStatementMonth(partial, 'Lukas')).toBe('2025-04-01');
		expect(firstStatementMonth(partial, 'Anna')).toBeNull();
		expect(
			firstStatementMonth(
				[
					{ name: 'Anna', first: null },
					{ name: 'Lukas', first: null }
				],
				null
			)
		).toBeNull();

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

	it('uses a high-contrast semantic token for interest and respects hidden series', () => {
		expect(INTEREST_COLOR).toBe('var(--data-3)');
		const payout = { dividends: '90', interest: '30', tax: '0' };
		expect(stack(payout, 2, new Set(['dividends']))).toEqual({ dividends: 0, interest: 60 });
		expect(stack(payout, 2, new Set(['interest']))).toEqual({ dividends: 180, interest: 0 });
		expect(maxGross([payout])).toBe(120);
		expect(maxGross([payout], new Set(['dividends']))).toBe(30);
		expect(maxGross([{ dividends: '0', interest: '0', tax: '0' }])).toBe(0);
	});

	it('computes clean rounded y-axis ceilings and non-overlapping year-labeled x-axis ticks', () => {
		expect(niceCeiling(0)).toBe(0);
		expect(niceCeiling(-5)).toBe(0);
		expect(niceCeiling(76)).toBe(80);
		expect(niceCeiling(235)).toBe(250);
		expect(niceCeiling(1000)).toBe(1000);

		expect(monthTickLabel('2026-01', false)).toBe('Jan');
		expect(monthTickLabel('2026-01', true)).toBe('Jan 2026');
		expect(monthTickLabel('2026-03', true)).toBe('Mar');

		setLanguage('it');
		expect(monthTickLabel('2026-01', true)).toBe('Gen 2026');
		setLanguage('en');

		const twoYears = Array.from({ length: 24 }, (_, i) => {
			const total = 2024 * 12 + 11 + i;
			const y = Math.floor(total / 12);
			const m = String((total % 12) + 1).padStart(2, '0');
			return { month: `${y}-${m}` };
		});
		const narrow = visibleTickIndices(twoYears, 14, true);
		expect(narrow.has(1)).toBe(true); // Jan 2025 prioritized
		expect(narrow.has(13)).toBe(true); // Jan 2026 prioritized
		expect(visibleTickIndices([], 20, false).size).toBe(0);
	});

	it('navigates chart months with keyboard keys', () => {
		expect(resolveMonthIndex('ArrowLeft', 3, 12)).toBe(2);
		expect(resolveMonthIndex('ArrowLeft', 0, 12)).toBe(0);
		expect(resolveMonthIndex('ArrowRight', 11, 12)).toBe(11);
		expect(resolveMonthIndex('ArrowRight', null, 12)).toBe(11);
		expect(resolveMonthIndex('Home', 5, 12)).toBe(0);
		expect(resolveMonthIndex('End', 5, 12)).toBe(11);
		expect(resolveMonthIndex('Escape', 5, 12)).toBeNull();
		expect(resolveMonthIndex('a', 5, 12)).toBeUndefined();
		expect(resolveMonthIndex('ArrowLeft', 0, 0)).toBeUndefined();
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

describe('investments Income.svelte rendering', () => {
	it('renders the hero header with top-right range, accessible YoY and info triggers, solid chart gridlines, persistent aria-live, and Panel-wrapped holdings in English', () => {
		setLanguage('en');
		const { body } = render(Income, {
			props: {
				income: sampleReport(),
				logos: {},
				range: 'Past year · 1 Sep 2025 – 31 Aug 2026',
				owner: null,
				peopleCount: 2
			}
		});
		expect(body).toContain('<h2 id="paid"');
		expect(body).toContain('Household payouts');
		expect(body).toMatch(
			/<header[^>]*>[\s\S]*?<h2 id="paid"[\s\S]*?Past year · 1 Sep 2025 – 31 Aug 2026[\s\S]*?<\/header>/
		);
		expect(body).toContain('+28.6% YoY');
		expect(body).toContain('bg-gain-soft text-gain');
		expect(body).toContain('aria-label="+28.6% YoY: Compared with the same dates a year earlier"');
		expect(body).not.toContain('title="Compared with the same dates a year earlier"');
		expect(body).toContain('After tax');
		expect(body).toContain('aria-label="About investment payouts"');
		expect(body).toMatch(/aria-label="About investment payouts"[^>]*size-11[^>]*sm:size-7/);
		expect(body).toContain('role="button"');
		expect(body).toContain('data-month-hit="0"');
		expect(body).toContain('stroke-chart-grid');
		expect(body).not.toContain('stroke-dasharray="3 3"');
		expect(body).toContain('<p class="sr-only" role="status" aria-live="polite"></p>');
		expect(body).toMatch(/<section[^>]*id="paying-title"[^>]*rounded-panel[^>]*bg-panel/);
		expect(body).not.toContain('overflow-hidden rounded-panel border border-line bg-panel');
		expect(body).toContain('[content-visibility:auto]');
		expect(body).toContain('<span class="sr-only">Dividends: </span>');
		expect(body).toContain('<span class="sr-only">Interest: </span>');
		expect(body).toContain('<span class="sr-only">Tax withheld: </span>');
		expect(body).toContain('<span class="sr-only">Net: </span>');
		expect(body).toContain('<span class="sr-only">Last paid: </span>');
		// Default LogoBadge is rendered even when no uploaded logos exist (#363)
		expect(body).toContain('>AC<');
		expect(body).toContain('Net');
		expect(body).toContain('gross 180 · tax 14');
		expect(body).toContain('166'); // net(ACME) = 180 - 13.50 = 166.50
		expect(body).not.toContain('on the same months a year before');
	});

	it('localizes the accessible a/a popover trigger, household and owner titles, and unattributed cash row copy in Italian', () => {
		setLanguage('it');
		const ownerView = render(Income, {
			props: {
				income: sampleReport({
					totals: { dividends: '100.00', interest: '0.00', tax: '-30.00', net: '70.00' },
					year_before: { dividends: '100.00', interest: '0.00', tax: '-15.00', net: '85.00' },
					holdings: [ACME, CASH]
				}),
				logos: {},
				range: 'Ultimo anno',
				owner: 'Anna',
				peopleCount: 2
			}
		});
		expect(ownerView.body).toContain('Proventi di Anna');
		expect(ownerView.body).toContain('−17.6% a/a');
		expect(ownerView.body).toContain('bg-loss-soft text-loss');
		expect(ownerView.body).toContain(
			'aria-label="−17.6% a/a: Rispetto alle stesse date un anno prima"'
		);
		expect(ownerView.body).not.toContain('title="Rispetto alle stesse date un anno prima"');
		expect(ownerView.body).toContain('Al netto delle ritenute');
		expect(ownerView.body).toContain('aria-label="Informazioni sui proventi da investimenti"');
		expect(ownerView.body).toMatch(
			/Liquidità<\/span>[\s\S]*?<span aria-hidden="true">·<\/span>[\s\S]*?<span class="truncate">pagamenti non associati<\/span>/
		);
		expect(ownerView.body).not.toContain('rispetto agli stessi mesi dell’anno scorso');

		const householdView = render(Income, {
			props: {
				income: sampleReport(),
				logos: {},
				range: 'Ultimo anno',
				owner: null,
				peopleCount: 2
			}
		});
		expect(householdView.body).toContain('Proventi familiari');
		expect(householdView.body).not.toContain('Proventi del nucleo');
	});

	it('separates holding metadata cleanly for unattributed cash rows and omits leading dots when asset and key match', () => {
		setLanguage('en');
		const bareHolding: PayingHolding = {
			...ACME,
			key: 'MISC',
			name: 'MISC',
			symbol: null,
			type: null,
			account: null,
			tax: '0.00'
		};
		const { body } = render(Income, {
			props: {
				income: sampleReport({ holdings: [CASH, bareHolding] }),
				logos: {},
				range: 'Past year',
				owner: null
			}
		});
		expect(body).toMatch(
			/Cash<\/span>[\s\S]*?<span aria-hidden="true">·<\/span>[\s\S]*?<span class="truncate">unattributed payments<\/span>/
		);
		expect(body).not.toContain('payments that name nothing');
		// Bare row with no asset, no secondary meta, and no tax renders last-paid date directly with no separator dot.
		const clean = body.replace(/<!--[\s\S]*?-->/g, '');
		expect(clean).toMatch(
			/>MISC<\/span>\s*<span class="block text-caption text-ink-muted sm:hidden">last 15 Jun 2026<\/span>/
		);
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
				range: 'Past year',
				owner: null
			}
		});
		expect(flat.body).toContain('0.0% YoY');
		expect(flat.body).toContain('bg-sunken text-ink-secondary dark:bg-raised');

		const noPrior = render(Income, {
			props: {
				income: sampleReport({ year_before: null }),
				logos: {},
				range: 'Past year',
				owner: null
			}
		});
		expect(noPrior.body).not.toContain('YoY');
	});

	it('omits the chart SVG, currency actions, and holdings list on an empty 1-month range inside the Panel', () => {
		setLanguage('en');
		const { body } = render(Income, {
			props: {
				income: sampleReport({
					totals: { dividends: '0.00', interest: '0.00', tax: '0.00', net: '0.00' },
					year_before: null,
					months: [{ month: '2026-11', dividends: '0.00', interest: '0.00', tax: '0.00' }],
					holdings: []
				}),
				logos: {},
				range: 'Past month',
				owner: null
			}
		});
		expect(body).toContain('Nothing was paid this month.');
		expect(body).toMatch(/<section[^>]*id="paying-title"[^>]*rounded-panel[^>]*bg-panel/);
		expect(body).not.toContain('Amounts in');
		expect(body).not.toContain('<ul');
		expect(body).not.toContain('role="img"');
		expect(body).not.toContain('data-month-hit');
	});
});
