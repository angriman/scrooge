// The ranges net worth is looked at over, and how much it moved over one. Rolling ranges end on
// the last day of the history and start some days before it (1M = 30d, 6M = 183d, 1Y = 365d,
// YTD = New Year's Eve); calendar-year ranges span Jan 1 through Dec 31 of that year.

import { addDays, day, daysBetween } from '#lib/format/date.js';
import { difference, percentOf, sum } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import {
	isYearRange,
	pastYears,
	standardRangeOptions,
	type Range,
	type RangeOption,
	type YearRange
} from '#lib/period.js';
import type { Amount, Arrived, Day } from '#lib/types.js';

export { type Range, type RangeOption, type YearRange };
export const DEFAULT_RANGE: Range = '1y';

/** The range choices in the current language for history `earliest..last`. */
export function rangeOptions(earliest: Day | null = null, last: Day | null = null): RangeOption[] {
	return standardRangeOptions(earliest, last);
}

/** Past calendar years in reverse chronological order for history `earliest..last`. */
export function rangeYears(earliest: Day | null = null, last: Day | null = null): YearRange[] {
	return pastYears(earliest, last);
}

const BACK: Record<'1m' | '6m' | '1y', number> = {
	'1m': 30,
	'6m': 183,
	'1y': 365
};

/** How many days before `last` a rolling range starts; null for `all` or calendar years. */
export function daysBack(range: Range, last: Day): number | null {
	if (range === 'all' || isYearRange(range)) return null;
	if (range === 'ytd') return daysBetween(`${Number(last.slice(0, 4)) - 1}-12-31`, last);
	return BACK[range];
}

/** Index bounds of `range` within a daily series starting on `first` of length `length`. */
export interface RangeWindow {
	/** First index to plot on the chart (clamped to `0..end`). */
	start: number;
	/** Last index (inclusive) to plot and measure to. */
	end: number;
	/** Exact base index for change calculation; negative when history starts after the range's
	 * nominal start (change is then unknown / null). */
	base: number;
}

/** The `[start, end]` indices of `range` within a daily series of `length` days starting on
 * `first`; null when the series is empty or a calendar year does not overlap the series. */
export function rangeWindow(range: Range, first: Day, length: number): RangeWindow | null {
	if (length <= 0) return null;
	const last = length - 1;
	const lastDay = addDays(first, last);
	if (range === 'all') return { start: 0, end: last, base: 0 };
	if (isYearRange(range)) {
		const year = Number(range);
		const end = Math.min(last, daysBetween(first, `${year}-12-31`));
		const jan1 = daysBetween(first, `${year}-01-01`);
		if (end < 0 || jan1 > last) return null;
		const base = daysBetween(first, `${year - 1}-12-31`);
		return { start: Math.max(0, base), end, base };
	}
	const back = daysBack(range, lastDay);
	const base = back === null ? 0 : last - back;
	return { start: Math.max(0, base), end: last, base };
}

/** What the change over the range is called: `Past month`, `Past 6 months`, `2025`, `Since 1 Aug 2026`. */
export function rangeLabel(range: Range, first: Day | null): string {
	switch (range) {
		case '1m':
			return t('range.pastMonth');
		case '6m':
			return t('range.past6Months');
		case '1y':
			return t('range.pastYear');
		case 'ytd':
			return t('range.yearToDate');
		case 'all':
			return first ? t('range.sinceDay', { date: day(first) }) : t('range.sinceStart');
		default:
			return range;
	}
}

/** Inline lowercase timeframe phrasing shown directly after a delta or gain:
 * `past month`, `past 6 months`, `this year`, `past year`, `in 2025`, `since 1 Aug 2026`. */
export function rangePhrase(range: Range, first: Day | null): string {
	switch (range) {
		case '1m':
			return t('range.phrasePastMonth');
		case '6m':
			return t('range.phrasePast6Months');
		case '1y':
			return t('range.phrasePastYear');
		case 'ytd':
			return t('range.phraseThisYear');
		case 'all':
			return first ? t('range.phraseSinceDay', { date: day(first) }) : t('range.phraseSinceStart');
		default:
			return isYearRange(range) ? t('range.phraseInYear', { year: range }) : range;
	}
}

export interface Moved {
	before: Amount;
	/** How much moved, less what came into view within the range. */
	amount: Amount;
	/** In percent of `before` and what came in; null unless that is above zero. */
	percent: Amount | null;
	/** What accounts brought when they first counted within the range. */
	arrived: Amount;
}

/** What came into view after the `start`th day, up to the `end`th, of each of `arrivals`. */
export function arrivedBetween(arrivals: readonly Arrived[], start: number, end: number): Amount {
	return sum(
		arrivals.flatMap((arrived) =>
			Object.entries(arrived)
				.filter(([index]) => Number(index) > start && Number(index) <= end)
				.map(([, amount]) => amount)
		)
	);
}

/** How much moved from `before` to `after`, leaving out what `arrived` meanwhile: an account
 * that comes into view brings what it holds, and that is neither earned nor made. */
export function change(before: Amount, after: Amount, arrived: Amount): Moved {
	const amount = difference(difference(after, before), arrived);
	return { before, amount, percent: percentOf(amount, sum([before, arrived])), arrived };
}

/** How much `values` moved across `window`, leaving out what `arrived` meanwhile. Null when
 * `window` is null or its base falls before the start of `values`. */
export function movedBetween(
	values: readonly Amount[],
	window: RangeWindow | null,
	arrived: Arrived = {}
): Moved | null {
	if (!values.length || !window || window.base < 0 || window.end >= values.length) return null;
	if (window.end < window.base) return null;
	return change(
		values[window.base],
		values[window.end],
		arrivedBetween([arrived], window.base, window.end)
	);
}

/** How much `values`, one a day, moved from `back` days before their last day to it, exactly,
 * leaving out what `arrived` meanwhile; from their first day when `back` is null. Null when
 * the history is shorter than the range. */
export function moved(
	values: readonly Amount[],
	back: number | null,
	arrived: Arrived = {}
): Moved | null {
	if (!values.length) return null;
	const last = values.length - 1;
	const base = back === null ? 0 : last - back;
	return movedBetween(values, { start: Math.max(0, base), end: last, base }, arrived);
}
