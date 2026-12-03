// Shared layout grids, bar width, baseline comparison and colour tone for cash flow lists.

import { approximate, difference, percentOf } from '#lib/format/number.js';
import type { Amount } from '#lib/types.js';

/** Fixed-width desktop grid shared by the column header and every row in Income & Spending:
 * name+count · bar · total · / month · vs usual · vs year before · chevron. */
export const INSIGHT_GRID =
	'md:grid-cols-[minmax(9.5rem,1.25fr)_minmax(4.5rem,1fr)_5.75rem_5.5rem_4.75rem_6rem_1rem] lg:grid-cols-[minmax(12rem,1.3fr)_minmax(8rem,1fr)_6.75rem_6.5rem_5.5rem_6.75rem_1rem]';

/** Fixed-width desktop grid shared by the column header and every row in Top payees:
 * payee (+ recurring chip) · category · visits · total · chevron. */
export const PAYEES_GRID = 'md:grid-cols-[minmax(12rem,1.6fr)_minmax(8rem,1fr)_5rem_6.75rem_1rem]';

/** Bar width in percent of `largest`: 0 for zero or negative amounts, otherwise at least 1.5%
 * so a small positive slice stays visible. */
export function barWidth(value: Amount, largest: number): number {
	const amount = approximate(value);
	if (amount <= 0 || largest <= 0) return 0;
	return Math.min(100, Math.max(1.5, (amount / largest) * 100));
}

/** How far `now` is from `then`, in whole percent of `then`; null when `then` is unknown or not
 * above zero. */
export function against(now: Amount, then: Amount | null): Amount | null {
	if (then === null || approximate(then) <= 0) return null;
	return percentOf(difference(now, then), then, 0);
}

/** Colour class for a percent change: more than 10% in the `favorable` direction is gain, more
 * than 10% the other way is caution, within 10% is secondary, and null has no class. */
export function changeTone(change: Amount | null, favorable: 'up' | 'down'): string {
	if (change === null) return '';
	const pct = approximate(change);
	if (pct > 10) return favorable === 'up' ? 'text-gain' : 'text-caution';
	if (pct < -10) return favorable === 'up' ? 'text-caution' : 'text-gain';
	return 'text-ink-secondary';
}
