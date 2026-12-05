import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { MonthRecap } from '#lib/types.js';
import MonthSection from './MonthSection.svelte';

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

describe('MonthSection.svelte rendering', () => {
	it('omits the redundant moved subtitle, spreads 3 metrics in a responsive grid, and explains 12-month rate', () => {
		const { body } = render(MonthSection, {
			props: { recap: makeRecap() }
		});
		expect(body).toContain('How net worth moved');
		expect(body).not.toContain('What was saved, and what markets and everything else added');
		expect(body).toContain('grid-cols-2');
		expect(body).toContain('sm:grid-cols-3');
		expect(body).not.toContain('sm:grid-cols-2');
		expect(body).toContain('Saved');
		expect(body).toContain('Savings rate');
		expect(body).toContain('12-month rate');
		expect(body).toContain(
			'title="Trailing 12-month rolling savings rate (compared with the selected period)"'
		);
		// Preserves #312 Spending right-aligned vs usual header (now clickable ColumnHint)
		expect(body).toContain('vs usual');
		expect(body).toContain('Compared with the usual month (median of the 12 preceding months)');
	});

	it('hides 12-month rate and switches to sm:grid-cols-2 when full-year YTD spans 12 complete months', () => {
		const fullYearYtd = makeRecap({
			ytd: true,
			months: 12,
			first: '2026-01-01',
			last: '2026-12-31',
			over: true,
			rate: '45.0',
			rate_year: '45.0'
		});
		const { body } = render(MonthSection, {
			props: { recap: fullYearYtd }
		});
		expect(body).toContain('sm:grid-cols-2');
		expect(body).not.toContain('sm:grid-cols-3');
		expect(body).not.toContain('12-month rate');
		expect(body).toContain('Savings rate');
		expect(body).toContain(
			'Compared with 12 usual months (each category’s median of the 12 preceding months)'
		);
	});

	it('keeps 12-month rate visible for partial-year YTD and incomplete December YTD', () => {
		const nineMonthYtd = render(MonthSection, {
			props: {
				recap: makeRecap({
					ytd: true,
					months: 9,
					first: '2026-01-01',
					last: '2026-09-30',
					over: true
				})
			}
		}).body;
		expect(nineMonthYtd).toContain('sm:grid-cols-3');
		expect(nineMonthYtd).toContain('12-month rate');

		const incompleteDecYtd = render(MonthSection, {
			props: {
				recap: makeRecap({
					ytd: true,
					months: 12,
					first: '2026-01-01',
					last: '2026-12-15',
					over: false
				})
			}
		}).body;
		expect(incompleteDecYtd).toContain('sm:grid-cols-3');
		expect(incompleteDecYtd).toContain('12-month rate');
	});

	it('localizes 12-month rate tooltip and Spending vs abituale header in Italian', () => {
		setLanguage('it');
		const { body } = render(MonthSection, {
			props: { recap: makeRecap() }
		});
		expect(body).toContain('Variazione del patrimonio');
		expect(body).not.toContain('Il risparmio del mese e il contributo di mercati e altro');
		expect(body).toContain('Tasso a 12 mesi');
		expect(body).toContain(
			'title="Tasso di risparmio mobile degli ultimi 12 mesi (rispetto al periodo selezionato)"'
		);
		expect(body).toContain('vs abituale');
	});
});
