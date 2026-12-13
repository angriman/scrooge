// Pure ISO calendar-day helpers shared by DateRangePicker and the Period filter: strict parsing,
// compact URL bound hydration (`YYYY`, `YYYY-MM` -> `YYYY-MM-DD`), and Bits UI RangeCalendar
// conversion.

import { CalendarDate, type DateValue } from '@internationalized/date';
import type { DateRange } from 'bits-ui';
import { daysInIsoMonth } from '#lib/format/date.js';

const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})$/;
const ISO_MONTH = /^(\d{4})-(\d{2})$/;
const ISO_YEAR = /^(\d{4})$/;

const pad2 = (n: number) => String(n).padStart(2, '0');

/** Parse a strict calendar `YYYY-MM-DD` day (rejects impossible dates like `2026-02-30`). */
export function parseIsoDay(text: string): CalendarDate | null {
	const found = ISO_DAY.exec(text.trim());
	if (!found) return null;
	const year = Number(found[1]);
	const month = Number(found[2]);
	const day = Number(found[3]);
	if (year < 1 || day < 1 || day > daysInIsoMonth(year, month)) return null;
	return new CalendarDate(year, month, day);
}

/** Format a `@internationalized/date` value as strict `YYYY-MM-DD`. */
export function formatIsoDay(date: DateValue): string {
	return `${String(date.year).padStart(4, '0')}-${pad2(date.month)}-${pad2(date.day)}`;
}

/** Expand a URL period bound (`YYYY`, `YYYY-MM`, or `YYYY-MM-DD`) to its concrete ISO day.
 * Returns `''` when blank or invalid so inputs never hold broken values. */
export function expandBound(raw: string, edge: 'start' | 'end'): string {
	const trimmed = raw.trim();
	if (!trimmed) return '';
	const yearOnly = ISO_YEAR.exec(trimmed);
	if (yearOnly) {
		const year = Number(yearOnly[1]);
		if (year < 1) return '';
		return edge === 'start' ? `${yearOnly[1]}-01-01` : `${yearOnly[1]}-12-31`;
	}
	const yearMonth = ISO_MONTH.exec(trimmed);
	if (yearMonth) {
		const year = Number(yearMonth[1]);
		const month = Number(yearMonth[2]);
		const lastDay = daysInIsoMonth(year, month);
		if (year < 1 || !lastDay) return '';
		return edge === 'start'
			? `${yearMonth[1]}-${yearMonth[2]}-01`
			: `${yearMonth[1]}-${yearMonth[2]}-${pad2(lastDay)}`;
	}
	const parsed = parseIsoDay(trimmed);
	return parsed ? formatIsoDay(parsed) : '';
}

/** Convert ISO `from`/`to` strings into a Bits UI `DateRange`.
 *
 * Bits UI's `RangeCalendar` ignores `{ start: undefined, end }` and auto-swaps inverted ranges.
 * For `to`-only or inverted drafts we return an empty range and anchor the visible month via
 * `placeholder` instead.
 */
export function toCalendarRange(from: string, to: string): DateRange {
	const start = parseIsoDay(from);
	const end = parseIsoDay(to);
	if (start && end) {
		return start.compare(end) <= 0 ? { start, end } : { start: undefined, end: undefined };
	}
	if (start && !end) return { start, end: undefined };
	return { start: undefined, end: undefined };
}

/** Convert a Bits UI `DateRange` back into ISO `YYYY-MM-DD` strings (`''` when unset). */
export function fromCalendarRange(range: DateRange | undefined): { from: string; to: string } {
	return {
		from: range?.start ? formatIsoDay(range.start) : '',
		to: range?.end ? formatIsoDay(range.end) : ''
	};
}

/** Chronological year list for the calendar dropdown (`refYear - 20 .. refYear + 1`), expanded
 * so any active `from`, `to`, or `placeholder` year is always selectable. */
export function calendarYears(
	refYear: number,
	...extraYears: (number | null | undefined)[]
): number[] {
	let minYear = refYear - 20;
	let maxYear = refYear + 1;
	for (const year of extraYears) {
		if (typeof year === 'number' && Number.isInteger(year) && year >= 1) {
			if (year < minYear) minYear = year;
			if (year > maxYear) maxYear = year;
		}
	}
	return Array.from({ length: maxYear - minYear + 1 }, (_, i) => minYear + i);
}

/** Expand URL period bounds (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`) to concrete ISO days for the
 * calendar and text fields while preserving open-ended empty bounds. */
export function hydratePeriodBounds(from: string, to: string): { from: string; to: string } {
	return {
		from: expandBound(from, 'start'),
		to: expandBound(to, 'end')
	};
}

export type PeriodValidationError = 'invalidFrom' | 'invalidTo' | 'invertedRange';

export interface PeriodDraftValidation {
	ok: boolean;
	from: string;
	to: string;
	fromInvalid: boolean;
	toInvalid: boolean;
	error: PeriodValidationError | null;
}

/** Validate manual `From` / `To` ISO-day draft inputs: empty bounds are allowed (open-ended),
 * impossible calendar dates (e.g. `2026-02-30`) and `From > To` are rejected. */
export function validatePeriodDraft(from: string, to: string): PeriodDraftValidation {
	const cleanFrom = from.trim();
	const cleanTo = to.trim();
	const parsedFrom = cleanFrom ? parseIsoDay(cleanFrom) : null;
	const parsedTo = cleanTo ? parseIsoDay(cleanTo) : null;
	const fromInvalid = Boolean(cleanFrom && !parsedFrom);
	const toInvalid = Boolean(cleanTo && !parsedTo);

	if (fromInvalid) {
		return {
			ok: false,
			from: cleanFrom,
			to: cleanTo,
			fromInvalid: true,
			toInvalid,
			error: 'invalidFrom'
		};
	}
	if (toInvalid) {
		return {
			ok: false,
			from: cleanFrom,
			to: cleanTo,
			fromInvalid: false,
			toInvalid: true,
			error: 'invalidTo'
		};
	}
	if (parsedFrom && parsedTo && parsedFrom.compare(parsedTo) > 0) {
		return {
			ok: false,
			from: cleanFrom,
			to: cleanTo,
			fromInvalid: true,
			toInvalid: true,
			error: 'invertedRange'
		};
	}
	return {
		ok: true,
		from: cleanFrom,
		to: cleanTo,
		fromInvalid: false,
		toInvalid: false,
		error: null
	};
}
