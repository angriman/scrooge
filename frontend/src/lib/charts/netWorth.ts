// Screen-reader name and pure hover/slice interaction helpers for the net worth area chart.

import { day, month } from '#lib/format/date.js';
import { t } from '#lib/i18n/index.svelte.js';

export const MAX_HOVER_READOUT_ROWS = 7;
export const DEFAULT_READOUT_GAP = 12;

export interface HoverReadoutItem {
	key: string;
	label: string;
	color: string;
	rawValue: string;
	rawReturn?: string | null;
	numericValue: number;
	plotY: number;
}

export interface OrderedHoverReadout {
	rows: HoverReadoutItem[];
	hiddenCount: number;
}

export interface HoverReadoutPlacementInput {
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

export interface HoverReadoutPlacement {
	left: number;
	top: number;
	side: 'right' | 'left';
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
