import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { MonthRecap } from '#lib/types.js';
import MonthSection from './MonthSection.svelte';
import {
	hasArrivedAccounts,
	savingsRateDetails,
	showTwelveMonthRate,
	useYtdVsUsualHint
} from './monthRecap.js';

function makeRecap(overrides: Partial<MonthRecap> = {}): MonthRecap {
	return {
		currency: 'CHF',
		month: '2026-09',
		first: '2026-09-01',
		last: '2026-09-30',
		over: true,
		ytd: false,
		months: 1,
		before_day: '2026-08-31',
		before: '100000.00',
		after: '105000.00',
		moved: '5000.00',
		income: '8000.00',
		work: '7500.00',
		spent: '4000.00',
		saved: '4000.00',
		arrived: '0.00',
		other: '1000.00',
		rate: '50.0',
		rate_year: '42.0',
		rate_salary: '53.3',
		rate_salary_year: '45.0',
		categories: [
			{
				name: 'Groceries',
				spent: '1200.00',
				usual: '1000.00',
				against_usual: '20.0'
			}
		],
		missing: [],
		earlier: null,
		later: null,
		...overrides
	};
}

afterEach(() => {
	setLanguage('en');
});

describe('monthRecap helpers', () => {
	it('hides trailing 12-month rate only for completed 12-month YTD periods', () => {
		expect(showTwelveMonthRate({ ytd: false, months: 1, over: true })).toBe(true);
		expect(showTwelveMonthRate({ ytd: true, months: 9, over: true })).toBe(true);
		expect(showTwelveMonthRate({ ytd: true, months: 12, over: false })).toBe(true);
		expect(showTwelveMonthRate({ ytd: true, months: 12, over: true })).toBe(false);
	});

	it('builds savings-rate popover details and respects salaryMetrics', () => {
		const recap = makeRecap();
		expect(savingsRateDetails(recap, true)).toEqual({
			rate: '50%',
			salaryRate: '53%',
			twelveMonthRate: '42%',
			twelveMonthSalaryRate: '45%'
		});
		expect(savingsRateDetails(recap, false)).toEqual({
			rate: '50%',
			salaryRate: null,
			twelveMonthRate: '42%',
			twelveMonthSalaryRate: null
		});
		expect(savingsRateDetails(makeRecap({ rate: null }), true)).toBeNull();
		expect(
			savingsRateDetails(makeRecap({ ytd: true, months: 12, over: true, rate_year: '50.0' }), true)
		).toEqual({
			rate: '50%',
			salaryRate: '53%',
			twelveMonthRate: null,
			twelveMonthSalaryRate: null
		});
	});

	it('detects non-zero arrived account balances', () => {
		expect(hasArrivedAccounts({ arrived: '0.00' })).toBe(false);
		expect(hasArrivedAccounts({ arrived: '2500.00' })).toBe(true);
		expect(hasArrivedAccounts({ arrived: '-100.00' })).toBe(true);
	});

	it('uses the multi-month YTD vs-usual hint only when YTD spans more than one month', () => {
		expect(useYtdVsUsualHint({ ytd: false, months: 1 })).toBe(false);
		expect(useYtdVsUsualHint({ ytd: true, months: 1 })).toBe(false);
		expect(useYtdVsUsualHint({ ytd: true, months: 2 })).toBe(true);
		expect(useYtdVsUsualHint({ ytd: true, months: 12 })).toBe(true);
	});
});

describe('MonthSection.svelte rendering', () => {
	it('renders a single-line attribution footer with Saved, clickable rate hint, and Markets and other', () => {
		const { body } = render(MonthSection, {
			props: { recap: makeRecap() }
		});
		expect(body).toContain('How net worth moved');
		expect(body).not.toContain('What was saved, and what markets and everything else added');
		expect(body).toContain('Saved:');
		expect(body).toContain('(50%)');
		expect(body).toContain('aria-label="Savings rate: 50%"');
		expect(body).toContain('Markets and other:');
		// No legacy 3-column KPI grid or hover-only title tooltip in the footer
		expect(body).not.toContain('sm:grid-cols-3');
		expect(body).not.toContain('title="Trailing 12-month rolling savings rate');
		// Preserves Spending right-aligned vs usual clickable ColumnHint with concise aria-label
		expect(body).toContain('aria-label="vs usual"');
		expect(body).not.toContain('Compared with the usual month (median of the 12 preceding months)');
		// Arrow glyph sits outside localized copy as aria-hidden and loading wrapper respects reduced motion.
		expect(body).toContain('Cash flow<span aria-hidden="true">→</span>');
		expect(body).toContain('motion-reduce:transition-none');
	});

	it('includes New accounts in the attribution footer only when arrived is non-zero', () => {
		const withoutArrived = render(MonthSection, {
			props: { recap: makeRecap({ arrived: '0.00' }) }
		}).body;
		expect(withoutArrived).not.toContain('New accounts:');

		const withArrived = render(MonthSection, {
			props: { recap: makeRecap({ arrived: '2500.00' }) }
		}).body;
		expect(withArrived).toContain('New accounts:');
		expect(withArrived).toContain('Markets and other:');
	});

	it('omits the rate trigger when savings rate is null and omits Markets and other when history starts mid-period', () => {
		const { body } = render(MonthSection, {
			props: { recap: makeRecap({ rate: null, before: null, moved: null, other: null }) }
		});
		expect(body).toContain('Saved:');
		expect(body).not.toContain('aria-label="Savings rate:');
		expect(body).not.toContain('Markets and other:');
	});

	it('renders full-year YTD rate and keeps closed ColumnHint aria-label concise', () => {
		const fullYearYtd = makeRecap({
			ytd: true,
			months: 12,
			first: '2026-01-01',
			last: '2026-12-31',
			over: true,
			rate: '45.0',
			rate_year: '45.0'
		});
		expect(useYtdVsUsualHint(fullYearYtd)).toBe(true);
		const { body } = render(MonthSection, {
			props: { recap: fullYearYtd }
		});
		expect(body).toContain('(45%)');
		expect(body).toContain('aria-label="vs usual"');
		expect(body).not.toContain(
			'Compared with 12 usual months (each category’s median of the 12 preceding months)'
		);
	});

	it('localizes the attribution footer, rate aria-label, and Spending vs abituale header in Italian', () => {
		setLanguage('it');
		const { body } = render(MonthSection, {
			props: { recap: makeRecap({ arrived: '1500.00' }) }
		});
		expect(body).toContain('Variazione del patrimonio');
		expect(body).toContain('Risparmiato:');
		expect(body).toContain('aria-label="Tasso di risparmio: 50%"');
		expect(body).toContain('Nuovi conti:');
		expect(body).toContain('Mercati e altro:');
		expect(body).toContain('vs abituale');
		expect(body).toContain('Flussi di cassa<span aria-hidden="true">→</span>');
	});
});
