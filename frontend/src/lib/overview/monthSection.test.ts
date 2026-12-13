import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { MonthRecap } from '#lib/types.js';
import MonthSection from './MonthSection.svelte';
import {
	clampPickerYear,
	hasArrivedAccounts,
	monthGridCells,
	monthHistoryBounds,
	savingsRateDetails,
	showTwelveMonthRate,
	useYtdVsUsualHint
} from './monthRecap.js';

const monthSectionSource = readFileSync(new URL('./MonthSection.svelte', import.meta.url), 'utf8');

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

	it('derives month history bounds across single-month, single-year, multi-year, and fallback fixtures', () => {
		expect(
			monthHistoryBounds({
				month: '2026-09',
				earlier: null,
				later: null,
				first_month: '2026-09',
				last_month: '2026-09'
			})
		).toEqual({ first: '2026-09', last: '2026-09', years: [2026], multiMonth: false });

		expect(
			monthHistoryBounds({
				month: '2026-06',
				earlier: '2026-05',
				later: '2026-07',
				first_month: '2026-04',
				last_month: '2026-09'
			})
		).toEqual({ first: '2026-04', last: '2026-09', years: [2026], multiMonth: true });

		const multiYear = monthHistoryBounds({
			month: '2026-03',
			earlier: '2026-02',
			later: null,
			first_month: '2024-09',
			last_month: '2026-03'
		});
		expect(multiYear).toEqual({
			first: '2024-09',
			last: '2026-03',
			years: [2024, 2025, 2026],
			multiMonth: true
		});
		expect(clampPickerYear(2020, multiYear)).toBe(2024);
		expect(clampPickerYear(2025, multiYear)).toBe(2025);
		expect(clampPickerYear(2030, multiYear)).toBe(2026);

		// Fallback when first_month/last_month are omitted (legacy/owner-narrowed fixtures).
		expect(
			monthHistoryBounds({
				month: '2026-09',
				earlier: '2026-08',
				later: null
			})
		).toEqual({ first: '2026-08', last: '2026-09', years: [2026], multiMonth: true });

		expect(
			monthHistoryBounds({
				month: '2026-09',
				earlier: null,
				later: null
			})
		).toEqual({ first: '2026-09', last: '2026-09', years: [2026], multiMonth: false });
	});

	it('builds localized 12-month grid cells disabling out-of-history months and preserving WCAG Label-in-Name', () => {
		const bounds = { first: '2024-09', last: '2026-03' };

		// Partial start year (2024): Jan..Aug disabled, Sep..Dec enabled.
		const startYear = monthGridCells(2024, '2026-03', bounds);
		expect(startYear).toHaveLength(12);
		expect(startYear.filter((cell) => !cell.disabled).map((cell) => cell.month)).toEqual([
			'2024-09',
			'2024-10',
			'2024-11',
			'2024-12'
		]);
		expect(startYear.some((cell) => cell.active)).toBe(false);

		// Full middle year (2025): all 12 enabled.
		const middleYear = monthGridCells(2025, '2026-03', bounds);
		expect(middleYear.every((cell) => !cell.disabled)).toBe(true);

		// Partial end year (2026): Jan..Mar enabled, Mar active, Apr..Dec disabled.
		const endYear = monthGridCells(2026, '2026-03', bounds);
		expect(endYear.filter((cell) => !cell.disabled).map((cell) => cell.month)).toEqual([
			'2026-01',
			'2026-02',
			'2026-03'
		]);
		expect(endYear.find((cell) => cell.active)?.month).toBe('2026-03');
		for (const cell of endYear) {
			expect(cell.ariaLabel.toLowerCase()).toContain(cell.label.toLowerCase());
		}

		setLanguage('it');
		const italian = monthGridCells(2026, '2026-03', bounds);
		expect(italian[0]).toMatchObject({ month: '2026-01', label: 'Gen', ariaLabel: 'Gennaio 2026' });
		expect(italian[2]).toMatchObject({
			month: '2026-03',
			label: 'Mar',
			ariaLabel: 'Marzo 2026',
			active: true
		});
		for (const cell of italian) {
			expect(cell.ariaLabel.toLowerCase()).toContain(cell.label.toLowerCase());
		}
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

	it('keeps heading non-interactive for single-month, YTD, or missing onmonth, and renders quick-jump Popover for multi-month history in EN and IT', () => {
		const multiMonthRecap = makeRecap({
			month: '2026-09',
			earlier: '2026-08',
			later: null,
			first_month: '2024-09',
			last_month: '2026-09'
		});

		// Single-month history stays plain h2 even with onmonth.
		const singleMonth = render(MonthSection, {
			props: {
				recap: makeRecap({ first_month: '2026-09', last_month: '2026-09' }),
				onmonth: () => {}
			}
		}).body;
		expect(singleMonth).toContain('<h2 id="month-title"');
		expect(singleMonth).toContain('September 2026');
		expect(singleMonth).not.toContain('data-month-jump-trigger');

		// YTD mode stays plain h2 even when history spans multiple months.
		const ytdMode = render(MonthSection, {
			props: {
				recap: { ...multiMonthRecap, ytd: true, months: 9, earlier: null, later: null },
				onmonth: () => {}
			}
		}).body;
		expect(ytdMode).toContain('2026 YTD');
		expect(ytdMode).not.toContain('data-month-jump-trigger');

		const testUrl = new URL('http://scrooge.test/app');

		// Multi-month without onmonth stays non-interactive.
		const withoutCallback = render(MonthSection, {
			props: { recap: multiMonthRecap, url: testUrl }
		}).body;
		expect(withoutCallback).not.toContain('data-month-jump-trigger');

		// Multi-month with onmonth renders interactive Popover trigger inside h2 alongside adjacent arrows.
		const interactiveEn = render(MonthSection, {
			props: { recap: multiMonthRecap, url: testUrl, onmonth: () => {} }
		}).body;
		expect(interactiveEn).toContain('<h2 id="month-title"');
		expect(interactiveEn).toContain('data-month-jump-trigger');
		expect(interactiveEn).toContain('aria-label="Jump to month: September 2026"');
		expect(interactiveEn).toContain('aria-label="Earlier month: August 2026"');
		expect(interactiveEn).toContain('min-h-11');
		expect(interactiveEn).toContain('focus-visible:ring-2 focus-visible:ring-focus');

		setLanguage('it');
		const interactiveIt = render(MonthSection, {
			props: { recap: multiMonthRecap, url: testUrl, onmonth: () => {} }
		}).body;
		expect(interactiveIt).toContain('data-month-jump-trigger');
		expect(interactiveIt).toContain('aria-label="Vai al mese: Settembre 2026"');
		expect(interactiveIt).toContain('aria-label="Mese precedente: Agosto 2026"');

		// Popover constraints and accessibility hygiene in source.
		expect(monthSectionSource).toContain('w-[min(17rem,calc(100vw-2rem))]');
		expect(monthSectionSource).toContain('collisionPadding={12}');
		expect(monthSectionSource).toContain('overscroll-contain');
		expect(monthSectionSource).toContain('onOpenChange=');
	});

	it('renders lazy error alert with optional inline Fetch prices action', () => {
		const withoutAction = render(MonthSection, {
			props: { recap: makeRecap(), error: 'No exchange rate for JPY.' }
		}).body;
		expect(withoutAction).toContain('role="alert"');
		expect(withoutAction).toContain('No exchange rate for JPY.');
		expect(withoutAction).not.toContain('Fetch latest prices');

		const withAction = render(MonthSection, {
			props: {
				recap: makeRecap(),
				error: 'No exchange rate for JPY.',
				errorAction: { label: 'Fetch latest prices', onclick: () => {}, busy: false }
			}
		}).body;
		expect(withAction).toContain('role="alert"');
		expect(withAction).toContain('No exchange rate for JPY.');
		expect(withAction).toContain('Fetch latest prices');
		expect(withAction).toContain('min-h-11');

		const busyAction = render(MonthSection, {
			props: {
				recap: makeRecap(),
				error: 'No exchange rate for JPY.',
				errorAction: { label: 'Fetching prices…', onclick: () => {}, busy: true }
			}
		}).body;
		expect(busyAction).toContain('Fetching prices…');
		expect(busyAction).toContain('aria-busy="true"');
	});
});
