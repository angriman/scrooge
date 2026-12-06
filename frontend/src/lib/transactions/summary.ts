// Pure helpers for the transactions list: shared column grid, day grouping with exact
// BigInt currency totals, and per-currency In / Out / Net summary breakdown.

import { currencySymbol, negate, sum } from '#lib/format/number.js';
import type { Amount, CurrencyTotal, Transaction } from '#lib/types.js';

/** Fixed-width desktop grid shared by the column header and every transaction row:
 * date · description · category · account · amount. */
export const ROW_GRID =
	'md:grid-cols-[5rem_minmax(0,1fr)_10.5rem_9rem_8rem] lg:grid-cols-[5.75rem_minmax(0,1fr)_13rem_11rem_10rem]';

/** Desktop grid with a leading selection checkbox column when rows are writable and editable:
 * select · date · description · category · account · amount. */
export const SELECTABLE_ROW_GRID =
	'md:grid-cols-[1.5rem_5rem_minmax(0,1fr)_10.5rem_9rem_8rem] lg:grid-cols-[1.5rem_5.75rem_minmax(0,1fr)_13rem_11rem_10rem]';

/** Whether any currency renders wider than a single-character symbol (e.g. `CHF`, `CAD`, `JPY`),
 * so aligned currency slots should keep room for 3-letter ISO codes. */
export function hasWideCurrency(currencies: readonly string[]): boolean {
	return currencies.some((currency) => currencySymbol(currency).length > 1);
}

export interface DayTotal {
	currency: string;
	total: Amount;
}

export interface DayGroup {
	day: string;
	rows: Transaction[];
	totals: DayTotal[];
}

/** Group `rows` by `date` (or `booking_date` when `booking` is set), preserving row order,
 * with exact per-currency totals for each day's header. */
export function groupByDay(rows: readonly Transaction[], booking: boolean): DayGroup[] {
	const groups: { day: string; rows: Transaction[] }[] = [];
	for (const row of rows) {
		const day = booking ? row.booking_date : row.date;
		const last = groups.at(-1);
		if (last?.day === day) last.rows.push(row);
		else groups.push({ day, rows: [row] });
	}
	return groups.map((group) => {
		const currencies = [...new Set(group.rows.map((row) => row.currency))];
		const totals = currencies.map((currency) => ({
			currency,
			total: sum(group.rows.filter((row) => row.currency === currency).map((row) => row.amount))
		}));
		return { ...group, totals };
	});
}

export interface CurrencySummary {
	currency: string;
	/** Non-zero positive inflow sum (`> 0`), or null when there are no inflows. */
	moneyIn: Amount | null;
	/** Unsigned magnitude of non-zero outflow sum (`> 0`), or null when there are no outflows. */
	moneyOut: Amount | null;
	/** Net total (`money_in + money_out`), signed as sent by the API. */
	net: Amount;
	/** True when this currency has both inflows and outflows. */
	twoSided: boolean;
}

export interface TotalsSummary {
	/** True when at least one currency has both inflows and outflows. */
	detailed: boolean;
	items: CurrencySummary[];
}

/** Whether a decimal text string (`Amount`) has a non-zero value, without using floats. */
export function hasNonZero(value: Amount): boolean {
	return /[1-9]/.test(value);
}

/** Compute per-currency In / Out / Net presentation state from API `totals`. */
export function summarizeTotals(totals: readonly CurrencyTotal[]): TotalsSummary {
	const items: CurrencySummary[] = totals.map((item) => {
		const hasIn = hasNonZero(item.money_in);
		const hasOut = hasNonZero(item.money_out);
		const trimmedOut = item.money_out.trim();
		return {
			currency: item.currency,
			moneyIn: hasIn ? item.money_in : null,
			moneyOut: hasOut ? (trimmedOut.startsWith('-') ? negate(trimmedOut) : trimmedOut) : null,
			net: item.total,
			twoSided: hasIn && hasOut
		};
	});
	return {
		detailed: items.some((item) => item.twoSided),
		items
	};
}
