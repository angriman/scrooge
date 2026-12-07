// What investments paid, as the income view of the investments page shows it: the figures the
// API sends added up, the columns of the chart, and the transactions behind a holding.

import { month as monthOf, monthTickOf, toDate } from '#lib/format/date.js';
import {
	approximate,
	difference,
	negate,
	percent,
	percentOf,
	signedPercent,
	sum
} from '#lib/format/number.js';
import type { Amount, PayingHolding, Payout, PayoutsReport, Person } from '#lib/types.js';

/** The colour of dividends (gain teal) and of interest (sky blue, high-contrast `--data-3` in
 * both Night and Alpine themes so stacked segments and legend swatches stay clearly distinct). */
export const DIVIDENDS_COLOR = 'var(--gain)';
export const INTEREST_COLOR = 'var(--data-3)';

export const PAYOUT_SERIES = ['dividends', 'interest'] as const;
export type PayoutSeries = (typeof PAYOUT_SERIES)[number];

/** Dividends and interest, before tax. */
export function paid(payout: Payout): string {
	return sum([payout.dividends, payout.interest]);
}

/** What was paid, after the tax withheld: the headline figure of both the overview card and
 * the income view. Uses the API's `net` when sent, else `dividends + interest + tax`. */
export function net(payout: Payout & { net?: Amount }): Amount {
	return payout.net ?? sum([payout.dividends, payout.interest, payout.tax]);
}

/** What was withheld, as a positive amount: the API sends tax as it is stored, negative. */
export function withheld(tax: string): string {
	return sum([negate(tax)]);
}

/** How much more (or less, below zero) was paid, after tax, than in the same months a year
 * before, in percent; null when there is nothing to compare with, or nothing was left after
 * tax then. */
export function change(
	now: Payout & { net?: Amount },
	before: (Payout & { net?: Amount }) | null
): string | null {
	if (!before) return null;
	const then = net(before);
	return percentOf(difference(net(now), then), then, 1);
}

export type PayoutChangeTone = 'gain' | 'loss' | 'neutral';

export interface PayoutChange {
	/** Formatted percent change (`+28.6%`, `−17.6%`, `0.0%`). */
	formatted: string;
	tone: PayoutChangeTone;
}

/** Formats a year-over-year payout percent change with its semantic tone. */
export function summarizePayoutChange(moved: string | null): PayoutChange | null {
	if (moved === null) return null;
	if (percent(moved, 1) === '0.0%') return { formatted: '0.0%', tone: 'neutral' };
	return {
		formatted: signedPercent(moved),
		tone: moved.startsWith('-') ? 'loss' : 'gain'
	};
}

/** What a column of the chart is called: `Mar`, of `2026-03`. */
export function monthLabel(name: string): string {
	return monthOf(`${name}-01`).slice(0, 3);
}

/** X-axis tick label for a `YYYY-MM` column: includes the year on January when the range spans
 * multiple calendar years (`Jan 2026` / `Gen 2026`), else the short 3-letter month name. */
export function monthTickLabel(name: string, spansYears: boolean): string {
	return spansYears ? monthTickOf(toDate(`${name}-01`)) : monthLabel(name);
}

/** Choose non-overlapping x-axis tick indices for `months`, prioritizing January year markers
 * when `spansYears` is true and stepping back from the most recent month otherwise. */
export function visibleTickIndices(
	months: readonly { month: string }[],
	step: number,
	spansYears: boolean
): ReadonlySet<number> {
	const count = months.length;
	const shown = new Set<number>();
	if (!count) return shown;
	const colWidth = Math.max(1, step);
	const gapFor = (index: number) => (spansYears && months[index].month.endsWith('-01') ? 56 : 38);
	const fits = (candidate: number) => {
		const need = gapFor(candidate);
		for (const existing of shown) {
			const minDist = (need + gapFor(existing)) / 2;
			if (Math.abs(candidate - existing) * colWidth < minDist) return false;
		}
		return true;
	};
	if (spansYears) {
		for (let i = 0; i < count; i++) {
			if (months[i].month.endsWith('-01') && fits(i)) shown.add(i);
		}
	}
	const every = Math.max(1, Math.ceil(38 / colWidth));
	for (let i = count - 1; i >= 0; i -= every) {
		if (fits(i)) shown.add(i);
	}
	if (!shown.size) shown.add(count - 1);
	return shown;
}

/** The heights of a month's column, dividends below interest, of `scale` per unit of money.
 * What was charged (interest below zero) draws nothing, and hidden series draw nothing. */
export function stack(
	payout: Payout,
	scale: number,
	hidden?: ReadonlySet<string>
): { dividends: number; interest: number } {
	const showDiv = !hidden?.has('dividends');
	const showInt = !hidden?.has('interest');
	return {
		dividends: showDiv ? Math.max(0, approximate(payout.dividends)) * scale : 0,
		interest: showInt ? Math.max(0, approximate(payout.interest)) * scale : 0
	};
}

/** The largest positive stacked total across `months` for visible series; 0 when nothing was paid. */
export function maxGross(months: readonly Payout[], hidden?: ReadonlySet<string>): number {
	const showDiv = !hidden?.has('dividends');
	const showInt = !hidden?.has('interest');
	return Math.max(
		0,
		...months.map(
			(month) =>
				(showDiv ? Math.max(0, approximate(month.dividends)) : 0) +
				(showInt ? Math.max(0, approximate(month.interest)) : 0)
		)
	);
}

/** Clean rounded ceiling above `maxVal` for chart y-axis ticks and gridlines; 0 when `maxVal <= 0`. */
export function niceCeiling(maxVal: number): number {
	if (!Number.isFinite(maxVal) || maxVal <= 0) return 0;
	const mag = 10 ** Math.floor(Math.log10(maxVal));
	const norm = maxVal / mag;
	const nice =
		norm <= 1
			? 1
			: norm <= 1.2
				? 1.2
				: norm <= 1.5
					? 1.5
					: norm <= 2
						? 2
						: norm <= 2.5
							? 2.5
							: norm <= 3
								? 3
								: norm <= 4
									? 4
									: norm <= 5
										? 5
										: norm <= 6
											? 6
											: norm <= 8
												? 8
												: 10;
	return Math.ceil(nice * mag);
}

/** The highest column of `months`; 1 when nothing was paid, so that nothing is divided by 0. */
export function highest(months: readonly Payout[]): number {
	return Math.max(1, maxGross(months));
}

/** Next focused month index for keyboard navigation on the Month-by-month chart. Returns
 * `undefined` when `key` is unhandled, `null` on Escape, or the target index. */
export function resolveMonthIndex(
	key: string,
	current: number | null,
	length: number
): number | null | undefined {
	if (length <= 0) return undefined;
	if (key === 'Escape') return null;
	if (key === 'Home') return 0;
	if (key === 'End') return length - 1;
	if (key === 'ArrowLeft') return Math.max(0, (current ?? length - 1) - 1);
	if (key === 'ArrowRight') return Math.min(length - 1, (current ?? length - 1) + 1);
	return undefined;
}

/** The kinds of rows a holding has: dividends, interest and tax withheld, those it has
 * anything of; all three when everything adds up to nothing. */
export function kindsOf(holding: PayingHolding): ('dividend' | 'interest' | 'tax')[] {
	const all = [
		['dividend', holding.dividends],
		['interest', holding.interest],
		['tax', holding.tax]
	] as const;
	const kinds = all.filter(([, amount]) => approximate(amount) !== 0).map(([kind]) => kind);
	return kinds.length ? kinds : all.map(([kind]) => kind);
}

const CATEGORY_OF: Record<'dividend' | 'interest' | 'tax', string> = {
	dividend: 'dividends',
	interest: 'interest',
	tax: 'withholding_tax'
};

/** The filter of the transactions behind a holding over the range. When a holding only has one
 * kind of payout (dividends, interest, or withholding tax), filter by its category instead of
 * `kind` so bank-account payouts/reclaims (`kind=income`, e.g. savings interest or DA-1 tax
 * reclaims) match too and `interest` excludes margin debit interest (`interest_charged`).
 * Multi-kind holdings filter by comma-separated `kind` so dividends and their withheld tax show
 * together. An account two people each have one of is named after its owner, and opens that
 * person's rows; any other keeps the person shown, since `owner` chooses whose figures every
 * page shows. */
export function transactionsOf(
	holding: PayingHolding,
	range: { first: string | null; last: string | null },
	owner: string | null
): URLSearchParams {
	const query = new URLSearchParams();
	const whose = holding.owner ?? owner;
	if (whose) query.set('owner', whose);
	if (range.first) query.set('from', range.first);
	if (range.last) query.set('to', range.last);
	const kinds = kindsOf(holding);
	if (kinds.length === 1) {
		query.set('category', CATEGORY_OF[kinds[0]]);
	} else {
		query.set('kind', kinds.join(','));
	}
	if (holding.account) query.set('account', holding.account);
	else query.set('text', holding.key);
	return query;
}

/** The first day of the twelve months that end with the month of `through`. */
export function trailingFrom(through: string): string {
	const [year, month] = through.split('-').map(Number);
	const index = year * 12 + month - 12;
	return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}-01`;
}

/** The first day of the earliest month with statements for `owner`, or for everyone. */
export function firstStatementMonth(
	people: readonly Pick<Person, 'name' | 'first'>[],
	owner: string | null
): string | null {
	const firsts = people
		.filter((person) => person.first !== null && (owner === null || person.name === owner))
		.map((person) => `${person.first!.slice(0, 7)}-01`);
	if (!firsts.length) return null;
	return firsts.reduce((earliest, month) => (month < earliest ? month : earliest));
}

/** Whether the range shown is the twelve months up to the last day committed (clamped to the
 * first month with statements, when known), the figures of `trailing`. */
export function isTrailing(
	income: Pick<PayoutsReport, 'first' | 'last' | 'through'>,
	firstMonth: string | null = null
): boolean {
	if (income.through === null || income.last !== income.through) return false;
	const nominal = trailingFrom(income.through);
	const expected = firstMonth && firstMonth > nominal ? firstMonth : nominal;
	return income.first === expected;
}

/** The range shown when none is asked for (`lib/period.ts` picks the one asked). */
export const DEFAULT_RANGE = '1y';
