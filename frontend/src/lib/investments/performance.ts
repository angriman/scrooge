// What the investments returned, as the investments page hero chart and accounts table show it:
// view resolution, range naming, single-axis chart geometry (TWR % + benchmarks or Absolute
// portfolio value & net invested), keyboard scrubbing, and exact decimal metric helpers.

import {
	addDays,
	day,
	dayOf,
	daysBetween,
	monthOf,
	monthTickOf,
	toDate
} from '#lib/format/date.js';
import {
	MINUS,
	approximate,
	currencySymbol,
	difference,
	money,
	shortTick,
	signedPercent
} from '#lib/format/number.js';
import { joinList, t } from '#lib/i18n/index.svelte.js';
import { daysBack, rangeOptions, rangeYears } from '#lib/overview/range.js';
import { isYearRange, parseRange, type Range } from '#lib/period.js';
import type {
	Amount,
	BenchmarkReturn,
	Day,
	InvestedDay,
	Measured,
	MeasuredAccount
} from '#lib/types.js';
import { baselineLabel } from './baselines.js';

export { rangeOptions, rangeYears, type Range };

export type InvestmentsView = 'holdings' | 'payouts';

/** Resolve `/investments?view=...` to one of the two tabs. Missing, `holdings`, legacy
 * `performance`, or unknown values resolve to `holdings`; `payouts` and legacy `income` resolve
 * to `payouts`. */
export function resolveView(raw: string | null): InvestmentsView {
	return raw === 'payouts' || raw === 'income' ? 'payouts' : 'holdings';
}

/** `performance.DEFAULT_RANGE`: the year to date, unless another range is asked. */
export const DEFAULT_RANGE: Range = 'ytd';

/** The range in an address, `ytd` when it names none offered. */
export function rangeOf(asked: string | null): Range {
	return parseRange(asked, DEFAULT_RANGE);
}

/** What the time-weighted return is called after a figure: `this year`, `over the past month`,
 * `in 2025`; `since 1 Sep 2026` or `from ... to ...` when it counts from a later day (money was
 * first put in later, or the history starts after the range would). */
export function over(range: Range, first: Day, last: Day, since: Day | null = null): string {
	if (isYearRange(range)) {
		const start = since && since > first ? since : first;
		if (start === `${range}-01-01` && last === `${range}-12-31`) {
			return t('investments.inYear', { year: range });
		}
		return t('investments.fromTo', { first: day(start), last: day(last) });
	}
	if (since && since > first) return t('investments.sinceDay', { date: day(since) });
	const back = daysBack(range, last);
	if (back === null || addDays(last, 1 - back) !== first) {
		return t('investments.sinceDay', { date: day(first) });
	}
	switch (range) {
		case '1m':
			return t('investments.overPastMonth');
		case '6m':
			return t('investments.overPast6Months');
		case '1y':
			return t('investments.overPastYear');
		case 'ytd':
			return t('investments.thisYear');
	}
	return t('investments.sinceDay', { date: day(first) });
}

/** Secondary note when the time-weighted return starts counting after the range's first day:
 * names the range's start and explains why the return starts later. Null when they match. */
export function twrSinceNote(first: Day | null, since: Day | null): string | null {
	if (!first || !since || since <= first) return null;
	return t('investments.twrSinceNote', { start: day(first), date: day(since) });
}

/** What is said under an account's name: whose it is, when both people's are listed; the
 * accounts it is made of, when it is several; and the day its time-weighted return counts from,
 * when that is not the one of the whole (`since`). */
export function described(row: MeasuredAccount, people: boolean, since: Day | null = null): string {
	const parts = [
		people ? row.owner : '',
		row.accounts.length > 1 ? row.accounts.join(', ') : '',
		row.twr_since && row.twr_since !== since
			? t('investments.returnFrom', { date: day(row.twr_since) })
			: ''
	];
	return parts.filter(Boolean).join(' · ');
}

/** What the money-weighted return is over: `a year` from a year up, `over the period` below. */
export function mwrPer(measured: Pick<Measured, 'mwr_a_year'>): string {
	return t(measured.mwr_a_year ? 'investments.mwrYear' : 'investments.mwrPeriod');
}

/** Which way a figure went, as its rounding writes it: a change that rounds to nothing is flat. */
export function direction(value: Amount | null, places = 0): 'up' | 'down' | 'flat' {
	if (value === null || !/[1-9]/.test(money(value, places))) return 'flat';
	return value.trim().startsWith('-') ? 'down' : 'up';
}

/** Where the chart draws: its size, and the room left at each side. */
export interface Frame {
	width: number;
	height: number;
	top: number;
	right: number;
	bottom: number;
	left: number;
}

export interface Plot {
	/** The paths of the two lines, in the frame's coordinates. */
	value: string;
	invested: string;
	/** The path of each benchmark's line, in the order of the series' `benchmarks`. */
	benchmarks: string[];
	/** The value line closed down to the bottom of the plot, to fill under it. */
	area: string;
	/** The lowest and highest amounts the plot spans. */
	low: number;
	high: number;
	/** Where each day of the series is across. */
	xs: number[];
	y: (amount: number) => number;
}

/** The lines of `series` in `frame`, across by day (the first, the day before the range, at
 * the left edge) and up by amount, every line on one scale with a little room above and below.
 * Null without two days to draw between. */
export function plot(series: readonly InvestedDay[], frame: Frame): Plot | null {
	if (series.length < 2) return null;
	const values = series.map((point) => approximate(point.value));
	const invested = series.map((point) => approximate(point.invested));
	const benchmarks = series[0].benchmarks.map((_, index) =>
		series.map((point) => approximate(point.benchmarks[index]))
	);
	const every = [...values, ...invested, ...benchmarks.flat()];
	let [low, high] = [Math.min(...every), Math.max(...every)];
	const room = (high - low) * 0.08 || Math.abs(high) * 0.08 || 1;
	[low, high] = [low - room, high + room];
	if (Math.min(...every) >= 0) low = Math.max(0, low);
	const span = daysBetween(series[0].day, series.at(-1)!.day) || 1;
	const across = frame.width - frame.left - frame.right;
	const down = frame.height - frame.top - frame.bottom;
	const xs = series.map(
		(point) => frame.left + (daysBetween(series[0].day, point.day) / span) * across
	);
	const y = (amount: number) => frame.top + ((high - amount) / (high - low)) * down;
	const line = (amounts: number[]) =>
		amounts
			.map((amount, index) => `${index ? 'L' : 'M'}${round(xs[index])},${round(y(amount))}`)
			.join('');
	const bottom = round(frame.top + down);
	const value = line(values);
	return {
		value,
		invested: line(invested),
		benchmarks: benchmarks.map(line),
		area: `${value}L${round(xs.at(-1)!)},${bottom}L${round(xs[0])},${bottom}Z`,
		low,
		high,
		xs,
		y
	};
}

export function compared(
	twr: Amount | null,
	benchmarks: readonly BenchmarkReturn[]
): string | null {
	if (twr === null || !benchmarks.length) return null;
	const each = benchmarks.map(
		(benchmark) => `${baselineLabel(benchmark.symbol)} ${signedPercent(benchmark.return)}`
	);
	return t('investments.benchmarksCompared', { list: each.join(', ') });
}

export function instead(benchmarks: readonly BenchmarkReturn[]): string {
	const symbols = benchmarks.map((benchmark) => baselineLabel(benchmark.symbol));
	if (!symbols.length) return '';
	if (symbols.length === 1) return t('investments.benchmarkSingle', { symbol: symbols[0] });
	const rest = symbols.slice(1).map((symbol) => t('investments.inSymbolPhrase', { symbol }));
	const items = [symbols[0], ...rest];
	return t('investments.benchmarkMulti', {
		first: items.slice(0, -1).join(', '),
		last: items[items.length - 1]
	});
}

export function missingBenchmarksNote(missing: readonly string[]): string | null {
	if (!missing.length) return null;
	return t(
		missing.length === 1 ? 'investments.benchmarksMissingOne' : 'investments.benchmarksMissingMany',
		{ benchmarks: joinList(missing.map(baselineLabel)) }
	);
}

export interface XTick {
	x: number;
	day: Day;
	label: string;
	anchor: 'start' | 'middle' | 'end';
}

export const CHART_MODES = ['twr', 'absolute', 'attribution'] as const;
export type ChartMode = (typeof CHART_MODES)[number];

export interface TwrPlot {
	/** Whether at least one non-null percentage return exists across the series. */
	hasReturns: boolean;
	twr: string;
	/** Contiguous non-null TWR segments closed to the 0% baseline. */
	twrArea: string;
	benchmarkReturns: string[];
	returnLow: number;
	returnHigh: number;
	returnTicks: number[];
	zeroReturnY: number | null;
	yReturn: (pct: number) => number;
	twrYs: (number | null)[];
	benchmarkReturnYs: (number | null)[][];
	xs: number[];
	xTicks: XTick[];
}

export interface AbsolutePlot {
	value: string;
	invested: string;
	area: string;
	valueLow: number;
	valueHigh: number;
	valueTicks: number[];
	zeroValueY: number | null;
	yValue: (amount: number) => number;
	valueYs: number[];
	investedYs: number[];
	xs: number[];
	xTicks: XTick[];
}

/** Cleanly spaced axis ticks spanning `[low, high]`, snapping bounds to nice round steps. */
export function niceTicks(low: number, high: number, count = 4): number[] {
	if (!Number.isFinite(low) || !Number.isFinite(high)) return [];
	if (Math.abs(high - low) < 1e-9) return [low];
	const intervals = Math.max(2, count - 1);
	const rawStep = (high - low) / intervals;
	const magnitude = 10 ** Math.floor(Math.log10(rawStep));
	const normalized = rawStep / magnitude;
	const factor =
		normalized <= 1.2
			? 1
			: normalized <= 2.2
				? 2
				: normalized <= 3.2
					? 2.5
					: normalized <= 6.5
						? 5
						: 10;
	const step = factor * magnitude;
	const niceLow = Math.floor(low / step + 1e-9) * step;
	const niceHigh = Math.ceil(high / step - 1e-9) * step;
	const ticks: number[] = [];
	for (let value = niceLow; value <= niceHigh + step * 1e-6; value += step) {
		const clean = Math.abs(value) < step * 1e-6 ? 0 : Number(value.toPrecision(12));
		ticks.push(clean);
		if (ticks.length > 8) break;
	}
	return ticks.length >= 2 ? ticks : [niceLow, niceHigh];
}

function nullableLine(
	xs: readonly number[],
	ys: readonly (number | null)[],
	yScale: (value: number) => number
): string {
	const segments: string[] = [];
	let open = false;
	for (let index = 0; index < ys.length; index++) {
		const value = ys[index];
		if (value === null) {
			open = false;
			continue;
		}
		segments.push(`${open ? 'L' : 'M'}${round(xs[index])},${round(yScale(value))}`);
		open = true;
	}
	return segments.join('');
}

function nullableArea(
	xs: readonly number[],
	ys: readonly (number | null)[],
	yScale: (value: number) => number,
	baselineY: number
): string {
	const paths: string[] = [];
	const base = round(baselineY);
	let start = -1;
	const flush = (end: number) => {
		if (start === -1 || end <= start) {
			start = -1;
			return;
		}
		const parts: string[] = [];
		for (let i = start; i <= end; i++) {
			const val = ys[i]!;
			parts.push(`${i === start ? 'M' : 'L'}${round(xs[i])},${round(yScale(val))}`);
		}
		parts.push(`L${round(xs[end])},${base}`, `L${round(xs[start])},${base}`, 'Z');
		paths.push(parts.join(''));
		start = -1;
	};
	for (let index = 0; index < ys.length; index++) {
		if (ys[index] === null) {
			flush(index - 1);
		} else if (start === -1) {
			start = index;
		}
	}
	flush(ys.length - 1);
	return paths.join('');
}

function buildXs(series: readonly InvestedDay[], frame: Frame, across: number): number[] {
	const daySpan = daysBetween(series[0].day, series.at(-1)!.day) || 1;
	return series.map(
		(point) => frame.left + (daysBetween(series[0].day, point.day) / daySpan) * across
	);
}

function buildXTicks(
	series: readonly InvestedDay[],
	xs: readonly number[],
	width: number
): XTick[] {
	const lastIndex = series.length - 1;
	const span = daysBetween(series[0].day, series[lastIndex].day);
	const desired = width < 420 ? 3 : width < 640 ? 4 : 5;
	const indices: number[] = [];
	if (series.length <= desired) {
		for (let i = 0; i < series.length; i++) indices.push(i);
	} else {
		for (let i = 0; i < desired; i++) {
			const idx = Math.round((i / (desired - 1)) * lastIndex);
			if (indices[indices.length - 1] !== idx) indices.push(idx);
		}
	}
	return indices.map((index, position) => {
		const iso = series[index].day;
		const parsed = toDate(iso);
		const isFirst = position === 0;
		const isLast = position === indices.length - 1;
		let label: string;
		if (span <= 95) {
			label = dayOf(parsed);
		} else if (isFirst) {
			label = monthOf(parsed);
		} else {
			label = monthTickOf(parsed);
		}
		return {
			x: xs[index],
			day: iso,
			label,
			anchor: isFirst ? 'start' : isLast ? 'end' : 'middle'
		};
	});
}

/** Single-axis TWR % plot geometry: cumulative portfolio TWR % (with area closed to 0%) and
 * selected benchmark % returns on one percentage Y-axis. Null without at least two days or
 * positive drawable area. */
export function twrPlot(series: readonly InvestedDay[], frame: Frame): TwrPlot | null {
	const across = frame.width - frame.left - frame.right;
	const down = frame.height - frame.top - frame.bottom;
	if (series.length < 2 || across <= 0 || down <= 0) return null;

	const twrValues = series.map((point) => (point.twr === null ? null : approximate(point.twr)));
	const benchCount = Math.max(0, ...series.map((point) => point.benchmark_returns.length));
	const benchReturnValues = Array.from({ length: benchCount }, (_, index) =>
		series.map((point) => {
			const raw = point.benchmark_returns[index] ?? null;
			return raw === null ? null : approximate(raw);
		})
	);
	const allReturns = [...twrValues, ...benchReturnValues.flat()].filter(
		(value): value is number => value !== null
	);
	const hasReturns = allReturns.length > 0;
	let returnTicks: number[] = [];
	let returnLow = -1;
	let returnHigh = 1;
	if (hasReturns) {
		const rawRetLow = Math.min(0, ...allReturns);
		const rawRetHigh = Math.max(0, ...allReturns);
		if (Math.abs(rawRetHigh - rawRetLow) < 1e-6) {
			returnTicks = [-1, 0, 1];
		} else {
			returnTicks = niceTicks(rawRetLow, rawRetHigh, 4);
		}
		returnLow = returnTicks[0];
		returnHigh = returnTicks[returnTicks.length - 1];
	}
	const returnSpan = returnHigh - returnLow || 1;
	const yReturn = (pct: number) => frame.top + ((returnHigh - pct) / returnSpan) * down;
	const zeroReturnY = hasReturns && returnLow < 0 && returnHigh > 0 ? yReturn(0) : null;
	const xs = buildXs(series, frame, across);

	return {
		hasReturns,
		twr: hasReturns ? nullableLine(xs, twrValues, yReturn) : '',
		twrArea: hasReturns ? nullableArea(xs, twrValues, yReturn, yReturn(0)) : '',
		benchmarkReturns: benchReturnValues.map((line) =>
			hasReturns ? nullableLine(xs, line, yReturn) : ''
		),
		returnLow,
		returnHigh,
		returnTicks,
		zeroReturnY,
		yReturn,
		twrYs: twrValues.map((value) => (value === null ? null : yReturn(value))),
		benchmarkReturnYs: benchReturnValues.map((line) =>
			line.map((value) => (value === null ? null : yReturn(value)))
		),
		xs,
		xTicks: buildXTicks(series, xs, frame.width)
	};
}

/** Single-axis Absolute currency plot geometry: portfolio value (with area fill) and net invested
 * capital on one currency Y-axis. Null without at least two days or positive drawable area. */
export function absolutePlot(series: readonly InvestedDay[], frame: Frame): AbsolutePlot | null {
	const across = frame.width - frame.left - frame.right;
	const down = frame.height - frame.top - frame.bottom;
	if (series.length < 2 || across <= 0 || down <= 0) return null;

	const values = series.map((point) => approximate(point.value));
	const invested = series.map((point) => approximate(point.invested));
	const everyCurrency = [...values, ...invested];
	let rawValLow = Math.min(...everyCurrency);
	let rawValHigh = Math.max(...everyCurrency);
	if (Math.abs(rawValHigh - rawValLow) < 1e-6) {
		const pad = Math.abs(rawValHigh) * 0.1 || 100;
		rawValLow = rawValLow >= 0 ? Math.max(0, rawValLow - pad) : rawValLow - pad;
		rawValHigh += pad;
	}
	const valueTicks = niceTicks(rawValLow, rawValHigh, 4);
	const valueLow = valueTicks[0];
	const valueHigh = valueTicks[valueTicks.length - 1];
	const valueSpan = valueHigh - valueLow || 1;
	const yValue = (amount: number) => frame.top + ((valueHigh - amount) / valueSpan) * down;
	const zeroValueY = valueLow < 0 && valueHigh > 0 ? yValue(0) : null;

	const xs = buildXs(series, frame, across);
	const lineValue = (amounts: readonly number[]) =>
		amounts
			.map((amount, index) => `${index ? 'L' : 'M'}${round(xs[index])},${round(yValue(amount))}`)
			.join('');
	const bottom = round(frame.top + down);
	const valuePath = lineValue(values);

	return {
		value: valuePath,
		invested: lineValue(invested),
		area: `${valuePath}L${round(xs.at(-1)!)},${bottom}L${round(xs[0])},${bottom}Z`,
		valueLow,
		valueHigh,
		valueTicks,
		zeroValueY,
		yValue,
		valueYs: values.map(yValue),
		investedYs: invested.map(yValue),
		xs,
		xTicks: buildXTicks(series, xs, frame.width)
	};
}

/** Compact currency axis tick: prefixes single-character symbols (`$15k`, `€20k`), keeps
 * multi-character codes (`CHF`) compact with the currency unit displayed in the axis header. */
export function formatCurrencyTick(value: number, currency: string): string {
	const unit = currencySymbol(currency);
	const abs = Math.abs(value);
	const text = shortTick(String(abs >= 10 ? Math.round(abs) : Number(abs.toFixed(2))));
	const sign = value < 0 && text !== '0' ? MINUS : '';
	return unit.length === 1 ? `${sign}${unit}${text}` : `${sign}${text}`;
}

/** Cumulative % return axis tick: `0%`, `+5%`, `−2.5%`. */
export function formatReturnTick(value: number): string {
	if (Math.abs(value) < 1e-9) return '0%';
	const places = Number.isInteger(value) ? 0 : 1;
	return signedPercent(String(value), places);
}

/** Exact cumulative gain on a point: worth minus invested (`start + net_flows`). */
export function cumulativeGain(point: Pick<InvestedDay, 'value' | 'invested'>): Amount {
	return difference(point.value, point.invested);
}

/** Exact net flows from range start through a point: invested minus `start`. */
export function netFlowsToDate(point: Pick<InvestedDay, 'invested'>, start: Amount): Amount {
	return difference(point.invested, start);
}

/** Exact portfolio TWR minus benchmark return in percentage points; null if either is missing. */
export function benchmarkDelta(twr: Amount | null, benchmarkReturn: Amount | null): Amount | null {
	if (twr === null || benchmarkReturn === null) return null;
	return difference(twr, benchmarkReturn);
}

/** Next focused point index for keyboard scrubbing on the portfolio chart. Returns `undefined`
 * for keys the chart does not handle. */
export function resolvePointIndex(
	key: string,
	current: number | null,
	length: number
): number | null | undefined {
	if (length === 0) return undefined;
	switch (key) {
		case 'ArrowLeft':
			return current === null ? length - 1 : Math.max(0, current - 1);
		case 'ArrowRight':
			return current === null ? 0 : Math.min(length - 1, current + 1);
		case 'Home':
			return 0;
		case 'End':
			return length - 1;
		case 'Escape':
			return null;
		default:
			return undefined;
	}
}

/** The day of `xs` nearest `x`: what the pointer is over. */
export function nearest(xs: readonly number[], x: number): number {
	let found = 0;
	for (let index = 1; index < xs.length; index++) {
		if (Math.abs(xs[index] - x) < Math.abs(xs[found] - x)) found = index;
	}
	return found;
}

function round(value: number): number {
	return Math.round(value * 10) / 10;
}
