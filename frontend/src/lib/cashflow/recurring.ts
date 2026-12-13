import { daysInIsoMonth } from '#lib/format/date.js';
import { difference } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { Amount, Recurring, RecurringPayment } from '#lib/types.js';

/** Whether there is anything to list, active, stopped, or (when writable) dismissed: the panel
 * is left out otherwise. */
export function anyRecurring(recurring: Recurring, readOnly = false): boolean {
	if (recurring.through === null) return false;
	return (
		recurring.active.length + recurring.ended.length > 0 ||
		(!readOnly && recurring.dismissed.length > 0)
	);
}

/** Whether the price went up or down since the amount paid before; null when it did not
 * change. */
export function priceChange(payment: RecurringPayment): 'up' | 'down' | null {
	if (payment.previous === null) return null;
	const moved = difference(payment.amount, payment.previous);
	if (/^-?0*\.?0*$/.test(moved)) return null;
	return moved.startsWith('-') ? 'down' : 'up';
}

/** Whether the first payment came in the three months up to `through`, the last day of the
 * statements: a subscription taken out lately. */
export function isNew(payment: RecurringPayment, through: string | null): boolean {
	if (through === null) return false;
	return payment.first > monthsBefore(through, 3);
}

/** The same day `months` months before `day` (`2026-05-31`), or the last of that month when
 * it is shorter, as the server counts months back. */
export function monthsBefore(day: string, months: number): string {
	const [year, month, date] = day.split('-').map(Number);
	const index = year * 12 + month - 1 - months;
	const [y, m] = [Math.floor(index / 12), (index % 12) + 1];
	const last = daysInIsoMonth(y, m);
	const pad = (n: number) => String(n).padStart(2, '0');
	return `${y}-${pad(m)}-${pad(Math.min(date, last))}`;
}

/** `a month` or `a year`, as the pace reads after an amount. */
export function everyName(every: RecurringPayment['every']): string {
	return every === 'monthly' ? t('recurring.aMonth') : t('recurring.aYear');
}

/** The latest payment converted into `displayCurrency` when the payment's native currency differs;
 * null when currencies match or the exchange rate is unavailable. */
export function convertedAmount(payment: RecurringPayment, displayCurrency: string): Amount | null {
	if (payment.currency.trim().toUpperCase() === displayCurrency.trim().toUpperCase()) {
		return null;
	}
	if (payment.converted !== undefined) return payment.converted;
	return payment.every === 'monthly' ? payment.monthly : null;
}

/** Case-insensitive lookup key for matching a merchant across spending and recurring lists. */
export function merchantKey(name: string): string {
	return name.trim().toLowerCase();
}

/** Normalized merchant name -> recurring cadence (`monthly` | `yearly`), preferring active
 * payments over ended ones and `monthly` over `yearly` when multiple accounts share a merchant
 * name. Dismissed payments are excluded. */
export function merchantRecurrences(recurring: Recurring): Map<string, RecurringPayment['every']> {
	const map = new Map<string, RecurringPayment['every']>();
	for (const payment of recurring.active) {
		const key = merchantKey(payment.name);
		if (!key) continue;
		const existing = map.get(key);
		if (!existing || (existing === 'yearly' && payment.every === 'monthly')) {
			map.set(key, payment.every);
		}
	}
	const activeKeys = new Set(map.keys());
	for (const payment of recurring.ended) {
		const key = merchantKey(payment.name);
		if (!key || activeKeys.has(key)) continue;
		const existing = map.get(key);
		if (!existing || (existing === 'yearly' && payment.every === 'monthly')) {
			map.set(key, payment.every);
		}
	}
	return map;
}
