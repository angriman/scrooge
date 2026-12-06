// The pensions as a group of their own, as the holdings view lists them: each account's change
// over the range the page is looked at over, what it says under its name, and what the group
// adds up to.

import { assetName } from '#lib/design/data.js';
import { addDays, day } from '#lib/format/date.js';
import { currencySymbol, difference, money, sum } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import { rangeOptions } from '#lib/overview/range.js';
import { pastYears, type Range, type RangeOption, type YearRange } from '#lib/period.js';
import type { Amount, Pension, PensionChange } from '#lib/types.js';
import { DEFAULT_RANGE, over } from './performance.js';

/** The range the pensions are shown over: the page's, when every pension was measured over it
 * (a calendar year the history does not reach into was not), else the page's default. */
export function shownRange(pensions: readonly Pension[], range: Range): Range {
	return pensions.every((pension) => pension.changes[range]) ? range : DEFAULT_RANGE;
}

/** `pension`'s change over `range`, one `shownRange` gives. */
export function measuredOver(pension: Pension, range: Range): PensionChange {
	return pension.changes[range]!;
}

/** How much `pension` moved over `range`: its worth at the range's end less its worth then;
 * null when nothing was known of it then. */
export function changeOf(pension: Pension, range: Range): Amount | null {
	const { start, end } = measuredOver(pension, range);
	return start === null ? null : difference(end, start);
}

/** What the change over `range` is called after a figure: `this year`, `over the past month`,
 * `in 2025`, or `since` the day the history starts. */
export function overLabel(pension: Pension, range: Range): string {
	const { since, until } = measuredOver(pension, range);
	return over(range, addDays(since, 1), until);
}

/** The ranges the pensions can be looked at over, when nothing else on the page offers them:
 * those of the time picker, `all` when the history reaches before this year. */
export function rangeChoices(pensions: readonly Pension[]): RangeOption[] {
	const all = pensions[0]?.changes.all;
	return all ? rangeOptions(addDays(all.since, 1), all.until) : rangeOptions();
}

/** Past calendar years every pension has measured changes for, newest first. */
export function rangeYears(pensions: readonly Pension[]): YearRange[] {
	const all = pensions[0]?.changes.all;
	if (!all) return [];
	return pastYears(addDays(all.since, 1), all.until).filter((year) =>
		pensions.every((pension) => Boolean(pension.changes[year]))
	);
}

/** What is said under an account's name: whose it is, when both people's are listed; its
 * pillar; and for Pillar 2 the day of the figure it is carried at, for Pillar 3a the cash it
 * holds besides its fund units. */
export function described(pension: Pension, people: boolean, currency?: string): string {
	const parts = [people ? pension.owner : '', assetName(pension.pillar)];
	if (pension.stated) {
		parts.push(
			t(pension.typed ? 'pensions.typedFor' : 'pensions.certificateOf', {
				date: day(pension.stated)
			})
		);
	} else if (pension.cash !== null) {
		const amount = currency
			? `${money(pension.cash, 0)} ${currencySymbol(currency)}`
			: money(pension.cash, 0);
		parts.push(t('pensions.ofItCash', { amount }));
	}
	return parts.filter(Boolean).join(' · ');
}

export interface Totals {
	/** At the end of the range. */
	value: Amount;
	/** Null unless the change of every pension is known. */
	change: Amount | null;
	/** What was paid into those whose money paid in is known; null when none is. */
	paidIn: Amount | null;
	/** Whether some pensions (Pillar 2) are not in `paidIn`. */
	paidInPartly: boolean;
}

/** What the pensions add up to over `range`, one `shownRange` gives: their worth at its end. */
export function totals(pensions: readonly Pension[], range: Range): Totals {
	const changes = pensions.map((pension) => changeOf(pension, range));
	const paid = pensions
		.map((pension) => measuredOver(pension, range).paid_in)
		.filter((amount): amount is Amount => amount !== null);
	return {
		value: sum(pensions.map((pension) => measuredOver(pension, range).end)),
		change: changes.includes(null) ? null : sum(changes as Amount[]),
		paidIn: paid.length ? sum(paid) : null,
		paidInPartly: paid.length > 0 && paid.length < pensions.length
	};
}
