// Pure helpers for the accounts page: stable account identity for the side-panel URL query
// parameter, collision-free timeline axis ticks, and balance-over-time SVG plot geometry.

import { errorMessage, send } from '#lib/api.js';
import {
	addDays,
	day,
	dayOf,
	daysBetween,
	monthOf,
	shortMonthOf,
	toDate
} from '#lib/format/date.js';
import { approximate } from '#lib/format/number.js';
import { getLanguage, t, type Language } from '#lib/i18n/index.svelte.js';
import { isYearRange, type Range } from '#lib/period.js';
import type { Amount, Day, StatementsAccount } from '#lib/types.js';

/** Inclusive `[start, end]` date span for a coverage timeline or balance history range. */
export interface DateSpan {
	start: Day;
	end: Day;
}

/** Inclusive `[start, end]` date span for `range` ending at `today` (or the calendar year end). */
export function coverageRangeSpan(range: Range, today: Day, earliest: Day | null): DateSpan {
	if (range === 'all') return { start: earliest ?? today, end: today };
	if (range === 'ytd') return { start: `${today.slice(0, 4)}-01-01`, end: today };
	if (isYearRange(range)) {
		const yearEnd = `${range}-12-31`;
		return { start: `${range}-01-01`, end: yearEnd > today ? today : yearEnd };
	}
	const days = range === '1m' ? 30 : range === '6m' ? 183 : 365;
	return { start: addDays(today, -days), end: today };
}

/** Filter account month-end balances to those falling within `range`. On `'all'`, keeps every
 * recorded month-end untouched so opening-eve and typed-only history before statement spans stay
 * visible. */
export function filterBalanceMonths<T extends { day: Day }>(
	months: readonly T[],
	range: Range,
	today: Day
): T[] {
	if (range === 'all') return [...months];
	const { start, end } = coverageRangeSpan(range, today, null);
	return months.filter((entry) => entry.day >= start && entry.day <= end);
}

/** Unique key for one listed account across owner and source. */
export function accountKey(
	account: Pick<StatementsAccount, 'owner' | 'account' | 'source'>
): string {
	return `${account.owner}|${account.account}|${account.source ?? ''}`;
}

/** All top-level accounts and their nested per-currency sub-accounts, in display order. */
export function flattenAccounts(accounts: readonly StatementsAccount[]): StatementsAccount[] {
	const flat: StatementsAccount[] = [];
	for (const item of accounts) {
		flat.push(item);
		if (item.sub_accounts?.length) {
			flat.push(...item.sub_accounts);
		}
	}
	return flat;
}

/** Query parameter value for `account`: the bare account name when unique across `accounts`
 * (including nested sub-accounts), falling back to its full key when two people share a name. */
export function accountParam(
	account: StatementsAccount,
	accounts: readonly StatementsAccount[]
): string {
	const all = flattenAccounts(accounts);
	const matches = all.filter((item) => item.account === account.account).length;
	return matches === 1 ? account.account : accountKey(account);
}

/** Find the account named by an `account` query parameter (matching full key first, then bare
 * account name), searching both top-level accounts and nested sub-accounts. */
export function findAccount(
	accounts: readonly StatementsAccount[],
	param: string | null
): StatementsAccount | null {
	if (!param) return null;
	const all = flattenAccounts(accounts);
	return (
		all.find((item) => accountKey(item) === param) ??
		all.find((item) => item.account === param) ??
		null
	);
}

/** Return the `accountKey` of the parent account containing a sub-account with `targetKey`, or
 * `null` when `targetKey` is not a nested sub-account. */
export function findParentKey(
	accounts: readonly StatementsAccount[],
	targetKey: string | null
): string | null {
	if (!targetKey) return null;
	for (const item of accounts) {
		if (item.sub_accounts?.some((sub) => accountKey(sub) === targetKey)) {
			return accountKey(item);
		}
	}
	return null;
}

/** Earliest statement span start day across `accounts`, or `null` when none have spans. */
export function earliestSpanDay(accounts: readonly Pick<StatementsAccount, 'spans'>[]): Day | null {
	let earliest: Day | null = null;
	for (const account of accounts) {
		for (const span of account.spans) {
			if (earliest === null || span.first < earliest) {
				earliest = span.first;
			}
		}
	}
	return earliest;
}

/** Localized one-line statement coverage status for an account row or side-panel header. */
export function accountStatusText(
	account: Pick<StatementsAccount, 'source' | 'behind' | 'committed' | 'staged'>
): string {
	if (!account.source) return t('accounts.typedOnly');
	if (account.behind) {
		return t('accounts.behindEnd', {
			date: account.committed ? day(account.committed) : t('accounts.noDay')
		});
	}
	if (account.committed) {
		const base = t('nav.upTo', { date: day(account.committed) });
		return account.staged
			? `${base}${t('accounts.stagedTo', { date: day(account.staged) })}`
			: base;
	}
	return t('accounts.stagedOnly');
}

/** Where `when` falls along a timeline starting at `start` of `length` days, clamped to 0..100%. */
export function timelinePercent(when: Day, start: Day, length: number): number {
	const safeLength = Math.max(1, length);
	return Math.min(100, Math.max(0, (daysBetween(start, when) / safeLength) * 100));
}

/** Lead summary sentence when listed accounts exist but every one is closed, or `null` when
 * open accounts are present (or no accounts exist at all). */
export function allClosedSummary(openedCount: number, closedCount: number): string | null {
	if (openedCount > 0 || closedCount <= 0) return null;
	return closedCount === 1
		? t('accounts.allClosedOne')
		: t('accounts.allClosedMany', { count: closedCount });
}

/** One tick on the statement-coverage timeline. Every month (or year on long ranges) draws a
 * subtle vertical hairline; `label` is set only where it fits without colliding. */
export interface TimelineTick {
	/** Position along the track, 0..100 (%). */
	left: number;
	/** Text under the track, or null when omitted to prevent overlap. */
	label: string | null;
	/** Alignment of `label` relative to `left`. */
	align: 'left' | 'center' | 'right';
}

const CHAR_PX = 7.2;
const LABEL_PAD_PX = 4;
const LABEL_GAP_PX = 10;

interface Box {
	left: number;
	right: number;
	align: 'left' | 'center' | 'right';
}

function labelBox(x: number, width: number, trackWidth: number): Box | null {
	if (width > trackWidth) return null;
	const half = width / 2;
	if (x - half >= 0 && x + half <= trackWidth) {
		return { left: x - half, right: x + half, align: 'center' };
	}
	if (x - half < 0 && x + width <= trackWidth) {
		return { left: x, right: x + width, align: 'left' };
	}
	if (x + half > trackWidth && x - width >= 0) {
		return { left: x - width, right: x, align: 'right' };
	}
	return null;
}

function collides(candidate: Box, placed: readonly Box[]): boolean {
	return placed.some(
		(other) =>
			candidate.left < other.right + LABEL_GAP_PX && candidate.right + LABEL_GAP_PX > other.left
	);
}

/** Ticks for the statement coverage track from `start` to `today`, fitted into `widthPx`.
 * Very short ranges (<= 45 days, e.g. 1M) tick by day/week; medium ranges (<= 800 days) tick
 * every month using short month names (`Dec`, `Feb`, …) with the year shown on January
 * (`Jan 2026`); long ranges tick every January with the year alone. Anchor ticks are placed
 * first so they win collisions over neighboring ticks. */
export function timelineTicks(
	start: Day,
	today: Day,
	widthPx: number,
	language: Language = getLanguage()
): TimelineTick[] {
	const spanDays = daysBetween(start, today);
	const length = Math.max(1, spanDays);
	const at = (iso: Day) => timelinePercent(iso, start, length);
	const long = length > 800;

	const raw: { left: number; text: string; anchor: boolean }[] = [];
	const first = toDate(start);
	const end = toDate(today);
	if (spanDays <= 45) {
		const step = spanDays <= 14 ? 3 : 7;
		for (let offset = 0; offset <= Math.max(0, spanDays); offset += step) {
			const iso = addDays(start, offset);
			raw.push({
				left: at(iso),
				text: dayOf(toDate(iso), language),
				anchor: offset === 0
			});
		}
		if (spanDays > 0 && spanDays % step !== 0) {
			raw.push({
				left: 100,
				text: dayOf(end, language),
				anchor: true
			});
		}
	} else {
		const startMonth = first.getDate() === 1 ? first.getMonth() : first.getMonth() + 1;
		const cursor = new Date(first.getFullYear(), startMonth, 1);
		while (cursor <= end) {
			const iso = `${cursor.getFullYear()}-${String(cursor.getMonth() + 1).padStart(2, '0')}-01`;
			const january = cursor.getMonth() === 0;
			if (!long || january) {
				raw.push({
					left: at(iso),
					text: long
						? String(cursor.getFullYear())
						: january
							? monthOf(cursor, language)
							: shortMonthOf(cursor, language),
					anchor: long || january
				});
			}
			cursor.setMonth(cursor.getMonth() + 1);
		}
	}

	const result: TimelineTick[] = raw.map((tick) => ({
		left: tick.left,
		label: null,
		align: 'center'
	}));
	if (widthPx <= 0) return result;

	const placed: Box[] = [];
	const place = (indices: number[]) => {
		for (const index of indices) {
			const tick = raw[index];
			const x = (tick.left / 100) * widthPx;
			const estimated = Math.ceil(tick.text.length * CHAR_PX) + LABEL_PAD_PX;
			const box = labelBox(x, estimated, widthPx);
			if (box && !collides(box, placed)) {
				placed.push(box);
				result[index] = { left: tick.left, label: tick.text, align: box.align };
			}
		}
	};

	const anchors: number[] = [];
	const others: number[] = [];
	for (let i = 0; i < raw.length; i++) {
		(raw[i].anchor ? anchors : others).push(i);
	}
	place(anchors);
	place(others);
	return result;
}

/** One month-end plotted on the account balance chart. */
export interface BalancePoint {
	day: Day;
	balance: Amount;
	value: number;
	x: number;
	y: number;
}

/** Geometry of an account's balance-over-time SVG chart; null when fewer than 2 points exist. */
export interface BalancePlot {
	width: number;
	height: number;
	pad: { top: number; right: number; bottom: number; left: number };
	points: BalancePoint[];
	/** SVG polyline `points` attribute. */
	line: string;
	/** SVG path `d` for the shaded area between the line and `baseY`. */
	area: string;
	/** Y coordinate of zero when the series crosses zero (`low < 0 && high > 0`), else null. */
	zeroY: number | null;
	/** Baseline Y coordinate for the area fill. */
	baseY: number;
	low: number;
	high: number;
}

const round2 = (value: number) => Math.round(value * 100) / 100;

/** Plot month-end balances (oldest first) inside `width` x `height`. Returns null when fewer
 * than two points are present. Supports negative, zero-crossing, and flat series. */
export function balancePlot(
	months: readonly { day: Day; balance: Amount }[],
	width: number,
	height: number,
	pad = { top: 10, right: 8, bottom: 10, left: 8 }
): BalancePlot | null {
	if (months.length < 2) return null;
	const values = months.map((m) => approximate(m.balance));
	const low = Math.min(...values);
	const high = Math.max(...values);
	const span = high - low;
	const plotW = Math.max(1, width - pad.left - pad.right);
	const plotH = Math.max(1, height - pad.top - pad.bottom);
	const step = plotW / (months.length - 1);

	const yFor = (value: number) =>
		span === 0 ? pad.top + plotH / 2 : pad.top + (1 - (value - low) / span) * plotH;

	const points: BalancePoint[] = months.map((entry, index) => ({
		day: entry.day,
		balance: entry.balance,
		value: values[index],
		x: round2(pad.left + index * step),
		y: round2(yFor(values[index]))
	}));

	const zeroY = low < 0 && high > 0 ? round2(yFor(0)) : null;
	const baseY = zeroY ?? round2(pad.top + plotH);
	const line = points.map((p) => `${p.x},${p.y}`).join(' ');
	const first = points[0];
	const last = points[points.length - 1];
	const area =
		`M ${first.x} ${baseY} ` +
		points.map((p) => `L ${p.x} ${p.y}`).join(' ') +
		` L ${last.x} ${baseY} Z`;

	return { width, height, pad, points, line, area, zeroY, baseY, low, high };
}

export type CloseResult =
	{ status: 'closed' } | { status: 'dust'; message: string } | { status: 'error'; message: string };

export interface CloseFeedback {
	closing: boolean;
	dustWarning: string | null;
	problem: string | null;
}

export function applyCloseResult(result: CloseResult): CloseFeedback {
	switch (result.status) {
		case 'closed':
			return { closing: false, dustWarning: null, problem: null };
		case 'dust':
			return { closing: true, dustWarning: result.message, problem: null };
		case 'error':
			return { closing: true, dustWarning: null, problem: result.message };
		default: {
			const _exhaustive: never = result;
			return _exhaustive;
		}
	}
}

export async function closeAccount(
	account: Pick<StatementsAccount, 'owner' | 'account'>,
	when: string,
	token: string,
	allowDust = false
): Promise<CloseResult> {
	const done = await send<{ allow_dust?: boolean }>(
		'/api/accounts/close',
		{
			owner: account.owner,
			account: account.account,
			day: when,
			...(allowDust ? { allow_dust: true } : {})
		},
		token
	);
	if (done.ok) return { status: 'closed' };
	const message = errorMessage(done) ?? t('api.changeRefused');
	return done.sent.allow_dust === true ? { status: 'dust', message } : { status: 'error', message };
}
