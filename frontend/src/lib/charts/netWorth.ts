// Screen-reader name and pure hover/slice interaction helpers for the net worth area chart.

import { day, month } from '#lib/format/date.js';
import { t } from '#lib/i18n/index.svelte.js';

const MAX_HOVER_READOUT_ROWS = 7;
const DEFAULT_READOUT_GAP = 12;

export interface HoverReadoutItem {
	key: string;
	label: string;
	color: string;
	rawValue: string;
	note?: string;
	numericValue: number;
	plotY: number;
}

interface OrderedHoverReadout {
	rows: HoverReadoutItem[];
	hiddenCount: number;
}

interface HoverReadoutPlacementInput {
	/** X coordinate of the hovered day relative to the container (`xScale(date) + padding.left`). */
	anchorX: number;
	/** Y coordinate to center the readout around relative to the container. */
	anchorY: number;
	/** Measured readout width in px. */
	width: number;
	/** Measured readout height in px. */
	height: number;
	/** Plot area bounds inside the container. */
	plotLeft: number;
	plotRight: number;
	plotTop: number;
	plotBottom: number;
	/** Minimum left coordinate allowed inside the chart container (defaults to `plotLeft`). */
	containerLeft?: number;
	/** Horizontal gap between the highlight line and the readout card. */
	gap?: number;
}

interface HoverReadoutPlacement {
	left: number;
	top: number;
	side: 'right' | 'left';
}

interface DivergingSeriesInput {
	key: string;
	values: readonly number[];
}

interface DivergingSeriesPath {
	area: string;
	line: string;
}

interface StackedYDomainInput {
	line: readonly number[];
	total: readonly number[];
	parts: readonly { values: readonly number[] }[];
	hasParts: boolean;
	overlays?: readonly { numbers: readonly number[] }[];
	includeZero: boolean;
	firstIndex: number;
	lastIndex: number;
}

function roundCoord(value: number): number {
	return Math.round(value * 100) / 100;
}

function buildLayerPaths(
	xs: readonly number[],
	active: readonly boolean[],
	y0s: readonly number[],
	y1s: readonly number[],
	outers: readonly number[],
	yOf: (value: number) => number
): DivergingSeriesPath {
	const count = xs.length;
	const areaSegments: string[] = [];
	const lineSegments: string[] = [];

	let cursor = 0;
	while (cursor < count) {
		if (!active[cursor]) {
			cursor += 1;
			continue;
		}
		const start = cursor;
		while (cursor + 1 < count && active[cursor + 1]) {
			cursor += 1;
		}
		const end = cursor;
		cursor += 1;

		const from = Math.max(0, start - 1);
		const to = Math.min(count - 1, end + 1);
		if (to <= from) continue;

		const topPoints: string[] = [];
		const bottomPoints: string[] = [];
		const outerPoints: string[] = [];
		let valid = true;

		for (let i = from; i <= to; i += 1) {
			const x = xs[i];
			const yTop = yOf(y1s[i]);
			const yBot = yOf(y0s[i]);
			const yOuter = yOf(outers[i]);
			if (
				!Number.isFinite(x) ||
				!Number.isFinite(yTop) ||
				!Number.isFinite(yBot) ||
				!Number.isFinite(yOuter)
			) {
				valid = false;
				break;
			}
			const rx = roundCoord(x);
			topPoints.push(`${rx},${roundCoord(yTop)}`);
			bottomPoints.push(`${rx},${roundCoord(yBot)}`);
			outerPoints.push(`${rx},${roundCoord(yOuter)}`);
		}
		if (!valid || topPoints.length < 2) continue;

		const forward = topPoints.map((pt, idx) => `${idx === 0 ? 'M' : 'L'}${pt}`).join('');
		const backward = [...bottomPoints]
			.reverse()
			.map((pt) => `L${pt}`)
			.join('');
		areaSegments.push(`${forward}${backward}Z`);
		lineSegments.push(outerPoints.map((pt, idx) => `${idx === 0 ? 'M' : 'L'}${pt}`).join(''));
	}

	return {
		area: areaSegments.join(''),
		line: lineSegments.join('')
	};
}

/**
 * Compute per-series SVG area and outer-edge separator paths for a stacked diverging chart.
 * Positive values (`> 0`) and negative values (`< 0`) are stacked on independent monotonic layers
 * so zero points stay anchored to their stack baseline (never jumping to `[0, 0]`) and sign
 * crossings never draw vertical seam lines or wedges across the stack.
 */
export function divergingSeriesPaths(
	xs: readonly number[],
	series: readonly DivergingSeriesInput[],
	yOf: (value: number) => number
): Map<string, DivergingSeriesPath> {
	const result = new Map<string, DivergingSeriesPath>();
	const count = xs.length;
	if (count < 2 || series.length === 0) {
		for (const item of series) result.set(item.key, { area: '', line: '' });
		return result;
	}

	const layerCount = series.length;
	const posY0 = Array.from({ length: layerCount }, () => new Array<number>(count));
	const posY1 = Array.from({ length: layerCount }, () => new Array<number>(count));
	const posActive = Array.from({ length: layerCount }, () => new Array<boolean>(count));
	const negY0 = Array.from({ length: layerCount }, () => new Array<number>(count));
	const negY1 = Array.from({ length: layerCount }, () => new Array<number>(count));
	const negActive = Array.from({ length: layerCount }, () => new Array<boolean>(count));

	for (let i = 0; i < count; i += 1) {
		let pos = 0;
		let neg = 0;
		for (let p = 0; p < layerCount; p += 1) {
			const raw = series[p].values[i] ?? 0;
			const val = Number.isFinite(raw) ? raw : 0;

			posY0[p][i] = pos;
			if (val > 0) {
				pos += val;
				posActive[p][i] = true;
			} else {
				posActive[p][i] = false;
			}
			posY1[p][i] = pos;

			negY1[p][i] = neg;
			if (val < 0) {
				neg += val;
				negActive[p][i] = true;
			} else {
				negActive[p][i] = false;
			}
			negY0[p][i] = neg;
		}
	}

	for (let p = 0; p < layerCount; p += 1) {
		const posPaths = buildLayerPaths(xs, posActive[p], posY0[p], posY1[p], posY1[p], yOf);
		const negPaths = buildLayerPaths(xs, negActive[p], negY0[p], negY1[p], negY0[p], yOf);
		result.set(series[p].key, {
			area: posPaths.area + negPaths.area,
			line: posPaths.line + negPaths.line
		});
	}

	return result;
}

/** Screen-reader label for the net worth area chart over `first`..`last`. */
export function netWorthChartLabel(
	title: string,
	by: string,
	cut: boolean,
	first: string | null,
	last: string | null
): string {
	let subject = title;
	if (cut) {
		if (by === 'asset') subject = t('overview.chartByAsset', { title });
		else if (by === 'owner') subject = t('overview.chartByOwner', { title });
		else if (by === 'liquidity') subject = t('overview.chartByLiquidity', { title });
		else if (by === 'holding') subject = t('overview.chartByHolding', { title });
		else if (by === 'account') subject = t('overview.chartByAccount', { title });
	}
	if (!first || !last) return subject;
	if (first === last) return t('overview.chartDay', { subject, date: day(first) });
	if (first.slice(0, 7) === last.slice(0, 7)) {
		return t('overview.chartDaysSpan', { subject, from: day(first), to: day(last) });
	}
	return t('overview.chartMonthsSpan', { subject, from: month(first), to: month(last) });
}

/** Outer value edge of a `stackDiverging` `[y0, y1]` span: `y0` for negative slices, `y1` for positive. */
export function stackEdgeValue(span: readonly [number, number] | null, fallback: number): number {
	if (!span) return fallback;
	return span[1] <= 0 ? span[0] : span[1];
}

export function stackedYDomain({
	line,
	total,
	parts,
	hasParts,
	overlays = [],
	includeZero,
	firstIndex,
	lastIndex
}: StackedYDomainInput): [number, number] | undefined {
	if (!total.length || lastIndex < firstIndex) return undefined;

	const start = Math.max(0, firstIndex);
	const end = Math.min(total.length - 1, lastIndex);
	if (end < start) return undefined;

	if (!includeZero && overlays.length === 0) {
		let allZero = true;
		let hasFinite = false;
		const check = (value: number | undefined) => {
			if (value === undefined || !Number.isFinite(value)) return;
			hasFinite = true;
			if (Math.abs(value) >= 1e-6) allZero = false;
		};
		for (let idx = start; idx <= end; ++idx) {
			if (parts.length > 0) {
				check(line[idx]);
				for (const part of parts) check(part.values[idx]);
			} else if (!hasParts) {
				check(total[idx]);
			}
		}
		return hasFinite && allZero ? [-1, 1] : undefined;
	}

	let low = includeZero ? 0 : Infinity;
	let high = includeZero ? 0 : -Infinity;

	const include = (value: number | undefined) => {
		if (value === undefined || !Number.isFinite(value)) return;
		if (value < low) low = value;
		if (value > high) high = value;
	};

	for (let idx = start; idx <= end; ++idx) {
		if (parts.length > 0) {
			let pos = 0;
			let neg = 0;
			let hasPartValue = false;
			for (const part of parts) {
				const value = part.values[idx];
				if (value === undefined || !Number.isFinite(value)) continue;
				hasPartValue = true;
				if (value >= 0) pos += value;
				else neg += value;
			}
			if (hasPartValue) {
				include(neg);
				include(pos);
			}
			include(line[idx]);
		} else if (!hasParts) {
			include(total[idx]);
		}
		for (const overlay of overlays) {
			include(overlay.numbers[idx]);
		}
	}

	if (!Number.isFinite(low) || !Number.isFinite(high)) return undefined;
	if (Math.abs(high - low) < 1e-6 && Math.abs(high) < 1e-6) return [-1, 1];
	const pad = (high - low) * 0.05 || Math.abs(high) * 0.05 || 1;
	return [includeZero || low < 0 ? low - pad : Math.max(0, low - pad), high + pad];
}

/**
 * Order visible slice rows top-to-bottom by their plotted Y coordinate to match the hover dots.
 * When more than `maxRows` slices are visible, keep the top `maxRows` by absolute value while
 * always retaining `activeKey`, then sort the retained rows top-to-bottom.
 */
export function orderHoverReadoutRows(
	items: readonly HoverReadoutItem[],
	activeKey: string | null = null,
	maxRows = MAX_HOVER_READOUT_ROWS
): OrderedHoverReadout {
	const indexed = items.map((item, stackIndex) => ({ item, stackIndex }));
	const byVisualTop = (
		a: { item: HoverReadoutItem; stackIndex: number },
		b: { item: HoverReadoutItem; stackIndex: number }
	) => a.item.plotY - b.item.plotY || b.stackIndex - a.stackIndex;

	if (indexed.length <= maxRows) {
		return {
			rows: [...indexed].sort(byVisualTop).map((entry) => entry.item),
			hiddenCount: 0
		};
	}

	const byMagnitude = [...indexed].sort(
		(a, b) =>
			Math.abs(b.item.numericValue) - Math.abs(a.item.numericValue) || a.stackIndex - b.stackIndex
	);
	const selected = byMagnitude.slice(0, maxRows);
	if (activeKey !== null && !selected.some((entry) => entry.item.key === activeKey)) {
		const activeEntry = indexed.find((entry) => entry.item.key === activeKey);
		if (activeEntry && selected.length > 0) {
			selected[selected.length - 1] = activeEntry;
		}
	}

	selected.sort(byVisualTop);
	return {
		rows: selected.map((entry) => entry.item),
		hiddenCount: indexed.length - selected.length
	};
}

/**
 * Anchor the hover readout beside the vertical highlight line without covering the line, dots, or
 * right Y-axis ticks. Flips to the left near the right plot boundary and clamps inside plot bounds.
 */
export function placeHoverReadout({
	anchorX,
	anchorY,
	width,
	height,
	plotLeft,
	plotRight,
	plotTop,
	plotBottom,
	containerLeft,
	gap = DEFAULT_READOUT_GAP
}: HoverReadoutPlacementInput): HoverReadoutPlacement {
	const minLeft = Math.min(plotLeft, containerLeft ?? plotLeft);
	const maxLeft = Math.max(minLeft, plotRight - width);
	const rightLeft = anchorX + gap;
	const leftLeft = anchorX - gap - width;

	let side: 'right' | 'left';
	let left: number;

	if (rightLeft + width <= plotRight) {
		side = 'right';
		left = Math.max(plotLeft, rightLeft);
	} else if (leftLeft >= plotLeft) {
		side = 'left';
		left = Math.min(maxLeft, leftLeft);
	} else if (leftLeft >= minLeft) {
		side = 'left';
		left = leftLeft;
	} else {
		const spaceRight = plotRight - anchorX;
		const spaceLeft = anchorX - minLeft;
		if (spaceRight >= spaceLeft) {
			side = 'right';
			left = Math.max(minLeft, Math.min(maxLeft, rightLeft));
		} else {
			side = 'left';
			left = Math.max(minLeft, Math.min(maxLeft, leftLeft));
		}
	}

	const maxTop = Math.max(plotTop, plotBottom - height);
	const top = Math.max(plotTop, Math.min(maxTop, anchorY - height / 2));

	return {
		left: Math.round(left),
		top: Math.round(top),
		side
	};
}

/** Slice hover and click-to-pin highlighting only applies when at least two slices are visible. */
export function canHighlightSlices(visibleKeys: readonly string[]): boolean {
	return visibleKeys.length > 1;
}

/** Resolve which slice is highlighted: pinned takes precedence over hovered and keyboard focus. */
export function resolveActiveSlice(
	visibleKeys: readonly string[],
	pinned: string | null,
	hovered: string | null,
	focused: string | null
): string | null {
	if (!canHighlightSlices(visibleKeys)) return null;
	if (pinned !== null && visibleKeys.includes(pinned)) return pinned;
	if (hovered !== null && visibleKeys.includes(hovered)) return hovered;
	if (focused !== null && visibleKeys.includes(focused)) return focused;
	return null;
}

/** Toggle pinning a slice key; returns null when highlighting is disabled or the key is already pinned. */
export function togglePinnedSlice(
	visibleKeys: readonly string[],
	current: string | null,
	key: string
): string | null {
	if (!canHighlightSlices(visibleKeys) || !visibleKeys.includes(key)) return null;
	return current === key ? null : key;
}

/** Drop a slice key once it is hidden/removed or only one visible slice remains. */
export function pruneSliceKey(
	visibleKeys: readonly string[],
	current: string | null
): string | null {
	if (current === null) return null;
	if (!canHighlightSlices(visibleKeys) || !visibleKeys.includes(current)) return null;
	return current;
}

/** Return `items` with entries matching `activeKey` moved to the end so they render on top. */
export function bringToFront<T>(
	items: readonly T[],
	keyOf: (item: T) => string,
	activeKey: string | null
): readonly T[] {
	if (activeKey === null) return items;
	const rest: T[] = [];
	const front: T[] = [];
	for (const item of items) {
		if (keyOf(item) === activeKey) front.push(item);
		else rest.push(item);
	}
	return front.length > 0 ? [...rest, ...front] : items;
}
