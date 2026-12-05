// Margin debt & interest paid helpers for `MarginDebt.svelte`: chart geometry, hover readout
// lookup, display formatting, and `/transactions` drill-down query builders.

import { dayOfYear, month as formatMonth } from '#lib/format/date.js';
import { approximate, money, percent, shortTick } from '#lib/format/number.js';
import type { DebtDailyPoint, DebtMonthlyInterest, DebtReport } from '#lib/types.js';
import { INTEREST_CHARGED } from './costs.js';

export const DEBT_COLOR = 'var(--loss)';
export const DEBT_FILL = 'var(--loss-soft)';
export const INTEREST_COLOR = 'var(--caution)';

export function formatLeverage(value: string | null): string {
	return value === null ? '–' : `${money(value, 2)}×`;
}

export function formatApr(value: string | null): string {
	return value === null ? '–' : percent(value, 2);
}

export function formatLtv(value: string | null): string {
	return value === null ? '–' : percent(value, 1);
}

/** Format an axis ceiling tick cleanly, keeping decimals for sub-10 amounts (e.g. small monthly
 * interest charges) and compacting larger values (`10k`, `1.2M`). */
export function formatAxisTick(value: number, ceiling: number): string {
	if (value === 0) return '0';
	if (ceiling < 2) return money(value.toFixed(2), 2);
	if (ceiling < 10) return money(value.toFixed(1), 1);
	return shortTick(String(Math.round(value)));
}

/** Round `maxVal` up to a clean 1 / 2 / 2.5 / 5 / 10 multiple for chart axis ceilings. */
export function niceCeiling(maxVal: number): number {
	if (!Number.isFinite(maxVal) || maxVal <= 0) return 1;
	const magnitude = 10 ** Math.floor(Math.log10(maxVal));
	const normalized = maxVal / magnitude;
	const step =
		normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 2.5 ? 2.5 : normalized <= 5 ? 5 : 10;
	return Number((step * magnitude).toPrecision(6));
}

/** Build `/transactions` query params for gross broker debit interest over the active range,
 * either across all broker accounts or scoped to one `(owner, account)` sub-account. */
export function interestTransactions(
	report: Pick<DebtReport, 'first' | 'last'>,
	owner: string | null,
	account?: { owner: string; account: string }
): URLSearchParams {
	const query = new URLSearchParams();
	if (account) {
		query.set('owner', account.owner);
		query.set('account', account.account);
		query.set('category', INTEREST_CHARGED);
	} else {
		if (owner) query.set('owner', owner);
		query.set('category', INTEREST_CHARGED);
		query.set('accounts', 'broker');
	}
	if (report.first) query.set('from', report.first);
	if (report.last) query.set('to', report.last);
	return query;
}

export interface ChartPoint {
	day: string;
	debt: string;
	x: number;
	y: number;
}

export interface InterestBar {
	month: string;
	interest: string;
	x: number;
	y: number;
	width: number;
	height: number;
}

export interface AxisTick {
	x: number;
	label: string;
	anchor: 'start' | 'middle' | 'end';
}

export interface DebtChartGeometry {
	plotLeft: number;
	plotRight: number;
	plotTop: number;
	plotBottom: number;
	plotWidth: number;
	plotHeight: number;
	debtMax: number;
	interestMax: number;
	hasDebt: boolean;
	hasInterest: boolean;
	points: ChartPoint[];
	linePath: string;
	areaPath: string;
	bars: InterestBar[];
	xTicks: AxisTick[];
}

export function debtChartGeometry(
	daily: readonly DebtDailyPoint[],
	months: readonly DebtMonthlyInterest[],
	width: number,
	height = 200
): DebtChartGeometry {
	const safeWidth = Math.max(240, width);
	const debtValues = daily.map((point) => approximate(point.debt));
	const interestValues = months.map((item) => approximate(item.interest));
	const rawDebtMax = debtValues.reduce((a, b) => Math.max(a, b), 0);
	const rawInterestMax = interestValues.reduce((a, b) => Math.max(a, b), 0);
	const hasDebt = rawDebtMax > 0;
	const hasInterest = rawInterestMax > 0;
	const debtMax = niceCeiling(rawDebtMax);
	const interestMax = niceCeiling(rawInterestMax);

	const plotLeft = 48;
	const plotRight = safeWidth - (hasInterest ? 46 : 12);
	const plotTop = 14;
	const plotBottom = height - 24;
	const plotWidth = Math.max(1, plotRight - plotLeft);
	const plotHeight = Math.max(1, plotBottom - plotTop);

	const n = daily.length;
	const xAt = (index: number) =>
		n <= 1 ? plotLeft + plotWidth / 2 : plotLeft + (index / (n - 1)) * plotWidth;
	const yDebt = (val: number) => plotBottom - (hasDebt ? (val / debtMax) * plotHeight : 0);

	const points: ChartPoint[] = daily.map((point, index) => ({
		day: point.day,
		debt: point.debt,
		x: xAt(index),
		y: yDebt(debtValues[index])
	}));

	const linePath =
		hasDebt && points.length > 0
			? points.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')
			: '';
	const areaPath =
		hasDebt && points.length > 1
			? `${linePath} L${points[points.length - 1].x.toFixed(1)},${plotBottom.toFixed(1)} L${points[0].x.toFixed(1)},${plotBottom.toFixed(1)} Z`
			: '';

	const bars: InterestBar[] = [];
	if (hasInterest && points.length > 0) {
		for (let mIdx = 0; mIdx < months.length; mIdx++) {
			const val = interestValues[mIdx];
			if (val <= 0) continue;
			const monthKey = months[mIdx].month;
			let firstIdx = -1;
			let lastIdx = -1;
			for (let i = 0; i < daily.length; i++) {
				if (daily[i].day.startsWith(monthKey)) {
					if (firstIdx < 0) firstIdx = i;
					lastIdx = i;
				}
			}
			if (firstIdx < 0) continue;
			const xStart = points[firstIdx].x;
			const xEnd = points[lastIdx].x;
			const span = Math.max(10, xEnd - xStart);
			const barWidth = Math.max(6, Math.min(36, span * 0.55));
			const center = (xStart + xEnd) / 2;
			const x = Math.max(plotLeft, Math.min(plotRight - barWidth, center - barWidth / 2));
			const barHeight = Math.max(2, (val / interestMax) * plotHeight);
			bars.push({
				month: monthKey,
				interest: months[mIdx].interest,
				x,
				y: plotBottom - barHeight,
				width: barWidth,
				height: barHeight
			});
		}
	}

	const xTicks: AxisTick[] = [];
	if (points.length > 0) {
		const maxTicks = Math.max(2, Math.min(6, Math.floor(plotWidth / 92)));
		const shortSpan = points.length <= 95;
		const labelOf = (iso: string) => (shortSpan ? dayOfYear(iso) : formatMonth(iso));
		const indices = new Set<number>([0, points.length - 1]);
		if (points.length > 2 && maxTicks > 2) {
			const slots = maxTicks - 1;
			for (let s = 1; s < slots; s++) {
				indices.add(Math.round((s / slots) * (points.length - 1)));
			}
		}
		const sorted = [...indices].sort((a, b) => a - b);
		for (let i = 0; i < sorted.length; i++) {
			const idx = sorted[i];
			const anchor: AxisTick['anchor'] =
				i === 0 ? 'start' : i === sorted.length - 1 ? 'end' : 'middle';
			xTicks.push({ x: points[idx].x, label: labelOf(points[idx].day), anchor });
		}
	}

	return {
		plotLeft,
		plotRight,
		plotTop,
		plotBottom,
		plotWidth,
		plotHeight,
		debtMax,
		interestMax,
		hasDebt,
		hasInterest,
		points,
		linePath,
		areaPath,
		bars,
		xTicks
	};
}

/** Find the index of the daily point closest to `x` inside the SVG coordinate space. */
export function nearestDayIndex(points: readonly ChartPoint[], x: number): number | null {
	if (!points.length) return null;
	if (points.length === 1) return 0;
	const first = points[0].x;
	const last = points[points.length - 1].x;
	const span = last - first;
	if (span <= 0) return 0;
	const ratio = Math.max(0, Math.min(1, (x - first) / span));
	return Math.round(ratio * (points.length - 1));
}

/** Return the gross interest paid in the calendar month containing `dayIso`, or `'0.00'`. */
export function monthInterestForDay(
	months: readonly DebtMonthlyInterest[],
	dayIso: string
): string {
	const key = dayIso.slice(0, 7);
	return months.find((item) => item.month === key)?.interest ?? '0.00';
}

/** Quiet 2-line subtitle for a broker sub-account row: includes owner (in household view) and
 * currency only when the account name does not already end with or contain that currency code. */
export function debtAccountSubtitle(
	row: Pick<DebtReport['accounts'][number], 'owner' | 'account' | 'currency'>,
	people: boolean
): string {
	const parts: string[] = [];
	if (people) parts.push(row.owner);
	const hasCode = new RegExp(`\\b${row.currency}\\b`, 'i').test(row.account);
	if (!hasCode) parts.push(row.currency);
	return parts.join(' · ');
}
