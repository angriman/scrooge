// The period a page is looked at over, by the same names on every page (`range` in the
// address: 1m, 6m, 1y, ytd, <year>, all). Overview, Investments Performance, Accounts,
// Cash Flow, and Payouts all share this ordered preset set, omitting past calendar years
// and All when the active history does not reach before the current year.

import { t } from './i18n/index.svelte.js';
import type { Day, OfferedRange } from './types.js';

export const BASE_RANGES = ['1m', '6m', '1y', 'ytd', 'all'] as const;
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

/** Whether `value` is a named preset (`1m`, `6m`, `1y`, `ytd`, `all`) or a calendar year. */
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
		case '1y':
			return t('range.1y');
		case 'ytd':
			return t('range.ytd');
		case 'all':
			return t('range.all');
		default:
			return range;
	}
}

/** Standardized ordered range presets for a scope whose history spans `earliest..last`:
 * `1M`, `6M`, `1Y`, `YTD`, up to two prior calendar years reached by history, and `All`
 * when history starts before `last`'s calendar year. */
export function standardRangeOptions(earliest: Day | null, last: Day | null): RangeOption[] {
	const options: RangeOption[] = [
		{ value: '1m', label: t('range.1m') },
		{ value: '6m', label: t('range.6m') },
		{ value: '1y', label: t('range.1y') },
		{ value: 'ytd', label: t('range.ytd') }
	];
	if (!earliest || !last) return options;
	const startYear = Number(earliest.slice(0, 4));
	const lastYear = Number(last.slice(0, 4));
	if (startYear < lastYear) {
		const oldest = Math.max(startYear, lastYear - 2);
		for (let year = lastYear - 1; year >= oldest; year--) {
			const text = String(year) as YearRange;
			options.push({ value: text, label: text });
		}
		options.push({ value: 'all', label: t('range.all') });
	}
	return options;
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
