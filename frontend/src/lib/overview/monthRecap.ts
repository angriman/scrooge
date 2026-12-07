import { monthName, shortMonth } from '#lib/format/date.js';
import { approximate, percent } from '#lib/format/number.js';
import type { MonthRecap } from '#lib/types.js';

const ISO_MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;

function isIsoMonth(value: string | null | undefined): value is string {
	return typeof value === 'string' && ISO_MONTH.test(value);
}

export interface MonthHistoryBounds {
	/** Earliest selectable `YYYY-MM` month in this scope. */
	first: string;
	/** Latest selectable `YYYY-MM` month in this scope. */
	last: string;
	/** Selectable calendar years in chronological order (`firstYear..lastYear`). */
	years: number[];
	/** Whether more than one month is reachable in this scope. */
	multiMonth: boolean;
}

/** Derive the selectable `YYYY-MM` history window for `MonthSection`'s quick-jump popover,
 * preferring exact `first_month`/`last_month` bounds from `/api/month` and falling back cleanly
 * to `earlier`/`later`/`month` when absent. */
export function monthHistoryBounds(
	recap: Pick<MonthRecap, 'month' | 'earlier' | 'later' | 'first_month' | 'last_month'>
): MonthHistoryBounds {
	const active = isIsoMonth(recap.month) ? recap.month : '2026-01';
	let first = isIsoMonth(recap.first_month)
		? recap.first_month
		: isIsoMonth(recap.earlier)
			? recap.earlier
			: active;
	let last = isIsoMonth(recap.last_month)
		? recap.last_month
		: isIsoMonth(recap.later)
			? recap.later
			: active;
	if (active < first) first = active;
	if (active > last) last = active;
	if (first > last) last = first;
	const firstYear = Number(first.slice(0, 4));
	const lastYear = Number(last.slice(0, 4));
	const years = Array.from({ length: lastYear - firstYear + 1 }, (_, index) => firstYear + index);
	return {
		first,
		last,
		years,
		multiMonth: first < last
	};
}

/** Clamp `year` into `[bounds.years[0], bounds.years[last]]`. */
export function clampPickerYear(year: number, bounds: Pick<MonthHistoryBounds, 'years'>): number {
	const min = bounds.years[0];
	const max = bounds.years[bounds.years.length - 1];
	return Math.min(Math.max(year, min), max);
}

export interface MonthGridCell {
	/** ISO month string (`YYYY-MM`). */
	month: string;
	/** Short localized month name (`Jan` / `Gen`, …). */
	label: string;
	/** Full localized month and year for screen readers (`January 2026` / `Gennaio 2026`). */
	ariaLabel: string;
	/** Whether this cell matches the active recap month. */
	active: boolean;
	/** Whether this cell falls outside `[bounds.first, bounds.last]`. */
	disabled: boolean;
}

/** Build the 12 calendar-month cells for `year`, marking the active month and disabling months
 * outside `[bounds.first, bounds.last]`. */
export function monthGridCells(
	year: number,
	activeMonth: string,
	bounds: Pick<MonthHistoryBounds, 'first' | 'last'>
): MonthGridCell[] {
	const prefix = String(year).padStart(4, '0');
	return Array.from({ length: 12 }, (_, index) => {
		const monthNumber = index + 1;
		const month = `${prefix}-${String(monthNumber).padStart(2, '0')}`;
		return {
			month,
			label: shortMonth(monthNumber),
			ariaLabel: monthName(month),
			active: month === activeMonth,
			disabled: month < bounds.first || month > bounds.last
		};
	});
}

export interface SavingsRateDetails {
	/** Formatted period savings rate (e.g. `37%`). */
	rate: string;
	/** Formatted period savings rate of salary when enabled and available. */
	salaryRate: string | null;
	/** Formatted trailing 12-month savings rate when distinct from the selected period. */
	twelveMonthRate: string | null;
	/** Formatted trailing 12-month savings rate of salary when enabled and available. */
	twelveMonthSalaryRate: string | null;
}

/**
 * Whether the trailing 12-month savings rate adds information beyond the selected period.
 * A completed 12-month YTD period is already a 12-month window, so repeating it is redundant.
 */
export function showTwelveMonthRate(recap: Pick<MonthRecap, 'ytd' | 'months' | 'over'>): boolean {
	return !(recap.ytd && recap.months >= 12 && recap.over);
}

/** Whether newly added accounts contributed a non-zero step to the net-worth bridge. */
export function hasArrivedAccounts(recap: Pick<MonthRecap, 'arrived'>): boolean {
	return approximate(recap.arrived) !== 0;
}

/** Whether the Spending `vs usual` column compares against multiple usual months (YTD > 1 month). */
export function useYtdVsUsualHint(recap: Pick<MonthRecap, 'ytd' | 'months'>): boolean {
	return recap.ytd && recap.months > 1;
}

/**
 * Build the savings-rate popover payload for `MonthSection`.
 * Returns `null` when the period's savings rate is not defined (e.g. income below floor).
 */
export function savingsRateDetails(
	recap: Pick<
		MonthRecap,
		'rate' | 'rate_salary' | 'rate_year' | 'rate_salary_year' | 'ytd' | 'months' | 'over'
	>,
	salaryMetrics = true
): SavingsRateDetails | null {
	if (recap.rate === null) return null;
	const includeTwelveMonth = showTwelveMonthRate(recap) && recap.rate_year !== null;
	return {
		rate: percent(recap.rate, 0),
		salaryRate: salaryMetrics && recap.rate_salary !== null ? percent(recap.rate_salary, 0) : null,
		twelveMonthRate:
			includeTwelveMonth && recap.rate_year !== null ? percent(recap.rate_year, 0) : null,
		twelveMonthSalaryRate:
			includeTwelveMonth && salaryMetrics && recap.rate_salary_year !== null
				? percent(recap.rate_salary_year, 0)
				: null
	};
}
