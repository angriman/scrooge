// The small chart above the transactions cut to one category, merchant or account: a bar for
// each month, and where its usual month runs across them. Only what is drawn is worked out
// here, and how an account's net flow is said; the amounts written beside it are the API's.

import { against, changeTone } from '#lib/cashflow/bars.js';
import { day, dayOfYear, monthName } from '#lib/format/date.js';
import {
	approximate,
	currencySymbol,
	difference,
	money,
	negate,
	signed,
	signedPercent
} from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { Amount } from '#lib/types.js';

export interface Bar {
	month: string;
	amount: Amount;
	x: number;
	y: number;
	width: number;
	height: number;
	/** The last month, not over in the statements committed. */
	partial: boolean;
	/** Below nothing: drawn down from the line of nothing. */
	negative: boolean;
	/** Inside the active range when range-scoped; always true when unscoped. */
	inRange: boolean;
}

export interface Drawn {
	bars: Bar[];
	/** Where the usual month runs across; null when it is not known. */
	usual: number | null;
	/** What the top of the chart stands for. */
	top: number;
	/** Where the line of nothing runs across: the bottom, unless a month is below nothing. */
	zero: number;
}

export interface PeriodComparison {
	priorLabel: string;
	priorAmount: Amount;
	delta: Amount;
	/** Whether the rounded whole-unit delta is non-zero and should carry a leading `+`/`−` sign. */
	signed: boolean;
	/** Formatted signed currency delta (`+1’200 Fr.`, `−450 Fr.`, or `0 Fr.`). */
	deltaText: string;
	/** Formatted whole-percent change (`+7%`, `−5%`, `0%`), or null when `yearBefore <= 0`. */
	percentText: string | null;
	/** Semantic colour class (`text-gain`, `text-caution`, `text-ink-secondary`). */
	tone: string;
}

/** The bars of `months` in a chart `width` by `height`, the largest month (or the usual one,
 * when larger) reaching the top. Unless `signed`, a month below nothing (more came back than
 * went out) is drawn as nothing; `signed` (a net flow) draws it down from the line of nothing,
 * the smallest month (or the usual one) reaching the bottom. A month other than nothing is
 * never thinner than a line, so it shows. When `range` is given, bars outside `[first, last]`
 * are marked `inRange: false` so the active period stands out. */
export function draw(
	months: readonly { month: string; amount: Amount }[],
	usual: Amount | null,
	partial: boolean,
	width: number,
	height: number,
	signed = false,
	range: { first: string; last: string } | null = null
): Drawn {
	const clamp = (value: number) => (signed ? value : Math.max(0, value));
	const values = months.map((month) => clamp(approximate(month.amount)));
	const typical = usual === null ? null : clamp(approximate(usual));
	const bottom = Math.min(0, ...values, typical ?? 0);
	// Nothing at all is drawn as at the bottom of a chart that reaches one.
	const top = Math.max(0, ...values, typical ?? 0) || (bottom < 0 ? 0 : 1);
	const rangeSpan = top - bottom;
	const at = (value: number) => ((top - value) / rangeSpan) * height;
	const zero = at(0);
	const step = width / Math.max(1, months.length);
	const bar = Math.max(2, step * 0.7);
	const firstMonth = range ? range.first.slice(0, 7) : null;
	const lastMonth = range ? range.last.slice(0, 7) : null;
	const bars = months.map((month, index) => {
		const value = values[index];
		const size = value === 0 ? 0 : Math.max(1, (Math.abs(value) / rangeSpan) * height);
		const inRange =
			firstMonth === null || lastMonth === null
				? true
				: month.month >= firstMonth && month.month <= lastMonth;
		return {
			month: month.month,
			amount: month.amount,
			x: step * index + (step - bar) / 2,
			y: value < 0 ? zero : zero - size,
			width: bar,
			height: size,
			partial: partial && index === months.length - 1,
			negative: value < 0,
			inRange
		};
	});
	return { bars, usual: typical === null ? null : at(typical), top, zero };
}

/** Concrete prior-year comparison for a range-scoped SidePanel KPI strip: prior amount, signed
 * currency delta, optional `%` change (omitted when prior is zero or negative), and semantic
 * tone (`up` favorable for income, `down` favorable for expenses). */
export function periodComparison(
	total: Amount,
	yearBefore: Amount | null,
	earned: boolean,
	currency: string,
	priorLabel: string
): PeriodComparison | null {
	if (yearBefore === null) return null;
	const delta = difference(total, yearBefore);
	const unit = currencySymbol(currency);
	const roundedDelta = money(delta, 0);
	const nonZeroDelta = roundedDelta !== '0';
	const deltaText = nonZeroDelta ? `${signed(delta, 0)} ${unit}` : `0 ${unit}`;
	const pct = against(total, yearBefore);
	const percentText = pct === null ? null : pct === '0' ? '0%' : signedPercent(pct, 0);
	const favorable: 'up' | 'down' = earned ? 'up' : 'down';
	let tone: string;
	if (pct !== null) {
		tone = changeTone(pct, favorable);
	} else if (!nonZeroDelta) {
		tone = 'text-ink-secondary';
	} else {
		const negative = delta.startsWith('-');
		tone = (negative ? favorable === 'down' : favorable === 'up') ? 'text-gain' : 'text-caution';
	}
	return {
		priorLabel,
		priorAmount: yearBefore,
		delta,
		signed: nonZeroDelta,
		deltaText,
		percentText,
		tone
	};
}

/** Concise display span for resolved ISO dates (`2025`, `1 Jan – 20 Aug 2026`, or `15 May 2025`)
 * used as fallback when no preset range label is provided. */
export function formatContextSpan(first: string, last: string): string {
	if (first === last) return day(first);
	if (first.slice(0, 4) === last.slice(0, 4)) {
		if (first.endsWith('-01-01') && last.endsWith('-12-31')) return first.slice(0, 4);
		return t('cashflow.dateSpan', { from: dayOfYear(first), to: day(last) });
	}
	return t('cashflow.dateSpan', { from: day(first), to: day(last) });
}

/** Shorten a composite range label (`Year to date · 1 Jan – 20 Aug 2026`) to its lead period
 * (`Year to date`) for compact section headings inside the SidePanel. */
export function shortPeriodLabel(rangeLabel: string | null | undefined): string | null {
	const trimmed = rangeLabel?.trim();
	if (!trimmed) return null;
	return trimmed.split(' · ')[0] || trimmed;
}

/** An account's net flow in a month, as it is said: money put aside when more came in than
 * went out, money taken out otherwise; `amount` is how much, without its sign. */
export function flow(amount: Amount): { said: string; amount: Amount } {
	return amount.startsWith('-')
		? { said: t('transactions.contextTakenOut'), amount: negate(amount) }
		: { said: t('transactions.contextPutAside'), amount };
}

/** Index of the bar under horizontal offset `x` in a chart of `width` with `count` bars, clamped
 * to `[0, count - 1]`, or null when there are no bars or no measurable width. */
export function barIndexAt(x: number, width: number, count: number): number | null {
	if (count <= 0 || width <= 0 || !Number.isFinite(x)) return null;
	const index = Math.floor((x / width) * count);
	return Math.max(0, Math.min(count - 1, index));
}

/** Accessible `aria-valuetext` for one month bar on the context chart, matching the rounded whole
 * amount and currency unit shown beneath the chart. */
export function contextValueText(monthKey: string, amount: Amount, currency: string): string {
	return `${monthName(monthKey)}: ${money(amount, 0)} ${currencySymbol(currency)}`;
}
