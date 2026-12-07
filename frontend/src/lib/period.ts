// The period a page is looked at over, by the same names on every page (`range` in the
// address: 1m, 6m, ytd, 1y, <year>, all). Primary views offer the base presets (1M, 6M,
// YTD, 1Y, and All when history reaches before the current year) alongside a Year selector
// unlocking every earlier calendar year in reverse chronological order.

import { t } from './i18n/index.svelte.js';
import type { Day, OfferedRange } from './types.js';

export const BASE_RANGES = ['1m', '6m', 'ytd', '1y', 'all'] as const;
export type BaseRange = (typeof BASE_RANGES)[number];
export type YearRange = `${number}`;
export type Range = BaseRange | YearRange;

export interface RangeOption {
	value: Range;
	label: string;
}

/** Whether `value` is a four-digit calendar year like `'2025'`. */
export function isYearRange(value: string): value is YearRange {
	return /^\d{4}$/.test(value) && Number(value) >= 1000;
}

/** Whether `value` is a named preset (`1m`, `6m`, `ytd`, `1y`, `all`) or a calendar year. */
export function isRange(value: string): value is Range {
	return (BASE_RANGES as readonly string[]).includes(value) || isYearRange(value);
}

/** Parse a `range` query parameter (case-insensitive), falling back to `fallback`. */
export function parseRange(asked: string | null | undefined, fallback: Range): Range {
	const value = asked?.trim().toLowerCase() ?? '';
	return isRange(value) ? value : fallback;
}

/** Localized pill label for a standardized range preset. */
export function rangePillText(range: Range): string {
	switch (range) {
		case '1m':
			return t('range.1m');
		case '6m':
			return t('range.6m');
		case 'ytd':
			return t('range.ytd');
		case '1y':
			return t('range.1y');
		case 'all':
			return t('range.all');
		default:
			return range;
	}
}

/** Standardized ordered range presets for a scope whose history spans `earliest..last`:
 * `1M`, `6M`, `YTD`, `1Y`, and `All` when history starts before `last`'s calendar year. */
export function standardRangeOptions(earliest: Day | null, last: Day | null): RangeOption[] {
	const options: RangeOption[] = [
		{ value: '1m', label: t('range.1m') },
		{ value: '6m', label: t('range.6m') },
		{ value: 'ytd', label: t('range.ytd') },
		{ value: '1y', label: t('range.1y') }
	];
	if (!earliest || !last) return options;
	const startYear = Number(earliest.slice(0, 4));
	const lastYear = Number(last.slice(0, 4));
	if (startYear < lastYear) {
		options.push({ value: 'all', label: t('range.all') });
	}
	return options;
}

/** Past calendar years covered by `earliest..last` in reverse chronological order
 * (`lastYear - 1` down to `startYear`); empty when history fits inside a single year or
 * bounds are missing. */
export function pastYears(earliest: Day | null, last: Day | null): YearRange[] {
	if (!earliest || !last) return [];
	const startYear = Number(earliest.slice(0, 4));
	const lastYear = Number(last.slice(0, 4));
	if (!Number.isFinite(startYear) || !Number.isFinite(lastYear) || startYear >= lastYear) {
		return [];
	}
	const years: YearRange[] = [];
	for (let year = lastYear - 1; year >= startYear; year--) {
		years.push(`${year}` as YearRange);
	}
	return years;
}

export interface SplitOfferedRanges {
	presets: { value: string; label: string }[];
	years: YearRange[];
}

/** Split API-offered ranges into localized preset pills (`1M`, `6M`, `YTD`, `1Y`, `All`) and
 * reverse-chronological past calendar years for `RangePicker`. */
export function splitOfferedRanges(ranges: readonly OfferedRange[]): SplitOfferedRanges {
	const presets: { value: string; label: string }[] = [];
	const years: YearRange[] = [];
	for (const item of ranges) {
		if (isYearRange(item.key)) {
			years.push(item.key);
			continue;
		}
		const normalized = item.key.trim().toLowerCase();
		const label = isRange(normalized) ? rangePillText(normalized) : item.label;
		presets.push({ value: item.key, label });
	}
	years.sort((a, b) => Number(b) - Number(a));
	return { presets, years };
}

/** Resolve an asked range against the offered presets and active history `earliest..last`:
 * accepts any preset in `offered`, or a four-digit calendar year overlapping `earliest..last`
 * (keeping `?range=2025` deep links working even on views without year pills), falling back
 * to `fallback` otherwise. */
export function resolveRange(
	asked: Range,
	offered: readonly RangeOption[],
	fallback: Range,
	earliest: Day | null,
	last: Day | null
): Range {
	if (offered.some((option) => option.value === asked)) return asked;
	if (
		isYearRange(asked) &&
		earliest !== null &&
		last !== null &&
		asked >= earliest.slice(0, 4) &&
		asked <= last.slice(0, 4)
	) {
		return asked;
	}
	return fallback;
}

/** What of an address is read: SvelteKit's `page.url` as much as a `URL`. */
export interface Address {
	searchParams: { get(name: string): string | null };
}

/** A range a page offers, as the API sends it, by its key. */
export type Preset = Pick<OfferedRange, 'key' | 'from' | 'to' | 'range'>;

/** The key of the one of `offered` the address asks for: by its ends when it gives them, else by its
 * period, else `byDefault` (what the page shows when nothing is asked; the first one offered
 * unless said). Empty when nothing is offered or the address asks for something none of them is. */
export function chosen(
	offered: readonly Preset[],
	url: Address,
	byDefault: string = offered[0]?.key ?? ''
): string {
	if (!offered.length) return '';
	const from = url.searchParams.get('from') ?? '';
	const to = url.searchParams.get('to') ?? '';
	if (from || to) return offered.find((one) => one.from === from && one.to === to)?.key ?? '';
	const period = url.searchParams.get('range')?.trim().toLowerCase();
	if (period) return offered.find((one) => one.range === period)?.key ?? '';
	return offered.some((one) => one.key === byDefault) ? byDefault : (offered[0]?.key ?? '');
}

/** What choosing the one keyed `key` of `offered` changes in the address: the period for one that is a
 * period, even the page's own default, so that it goes along to pages whose default differs;
 * nothing for `byDefault` (the first one offered unless said) when it is no period; the ends
 * for a year of its own without a period. */
export function choose(
	offered: readonly Preset[],
	key: string,
	byDefault: string = offered[0]?.key ?? ''
): Record<string, string | null> {
	const one = offered.find((each) => each.key === key);
	if (one?.range) return { from: null, to: null, range: one.range };
	if (!one || one.key === byDefault) return { from: null, to: null, range: null };
	return { from: one.from, to: one.to || null, range: null };
}

const FULL_YEAR_START = /^(\d{4})-01-01$/;

/** Whether the address carries an explicit custom `from`/`to` span that does not match any
 * offered preset or calendar year (distinct from unrecognized `?range=` values). */
export function isCustomRangeActive(
	offered: readonly Preset[],
	url: Address,
	byDefault: string = offered[0]?.key ?? ''
): boolean {
	const from = (url.searchParams.get('from') ?? '').trim();
	const to = (url.searchParams.get('to') ?? '').trim();
	if (!from && !to) return false;
	return chosen(offered, url, byDefault) === '';
}

/** URL query changes for submitting custom `from`/`to` bounds: resets to the page default when
 * both bounds are empty, canonicalizes exact offered presets or closed offered calendar years
 * (`YYYY-01-01..YYYY-12-31`) back to `?range=YYYY`, and preserves partial/current-year/open-ended
 * spans as `from`/`to`. */
export function applyCustomRange(
	offered: readonly Preset[],
	from: string | null,
	to: string | null,
	byDefault: string = offered[0]?.key ?? ''
): Record<string, string | null> {
	const cleanFrom = from?.trim() || null;
	const cleanTo = to?.trim() || null;
	if (!cleanFrom && !cleanTo) {
		return { from: null, to: null, range: null };
	}
	const literal = offered.find(
		(one) => one.from === (cleanFrom ?? '') && one.to === (cleanTo ?? '')
	);
	if (literal) {
		return choose(offered, literal.key, byDefault);
	}
	if (cleanFrom && cleanTo) {
		const yearMatch = FULL_YEAR_START.exec(cleanFrom);
		if (yearMatch && cleanTo === `${yearMatch[1]}-12-31`) {
			const offeredYear = offered.find((one) => one.key === yearMatch[1]);
			if (offeredYear) {
				return choose(offered, offeredYear.key, byDefault);
			}
		}
	}
	return { from: cleanFrom, to: cleanTo, range: null };
}
