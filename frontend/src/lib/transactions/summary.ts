// Pure helpers for the transactions list: shared column grid and day grouping with exact
// BigInt currency totals.

import { currencySymbol, sum } from '#lib/format/number.js';
import type { Amount, Transaction } from '#lib/types.js';

/** Fixed-width desktop grid shared by the column header and every transaction row:
 * date · description · category · account · amount. */
export const ROW_GRID =
	'md:grid-cols-[5rem_minmax(0,1fr)_10.5rem_9rem_8rem] lg:grid-cols-[5.75rem_minmax(0,1fr)_13rem_11rem_10rem]';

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
