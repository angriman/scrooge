import { approximate, percent } from '#lib/format/number.js';
import type { MonthRecap } from '#lib/types.js';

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
