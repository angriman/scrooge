// Pure layout math for the Allocation -> Cash diverging horizontal bar chart used whenever
// at least one native cash currency is negative (e.g. a margin loan). Bars are scaled by their
// converted display-currency value so currencies compare honestly across a shared zero axis,
// while labels stay in each currency's native balance.

import { approximate, currencySymbol, money, percent, short } from '#lib/format/number.js';
import type { CashPart } from '#lib/types.js';

export interface DivergingBar {
	part: CashPart;
	name: string;
	negative: boolean;
	color: string;
	rowY: number;
	barX: number;
	barY: number;
	barWidth: number;
	barHeight: number;
	textY: number;
	/** Compact native balance drawn beside the bar tip (e.g. `1.2k`, `−500`). */
	label: string;
	labelX: number;
	labelAnchor: 'start' | 'end';
}

export interface DivergingLayout {
	width: number;
	height: number;
	rowHeight: number;
	plotLeft: number;
	plotRight: number;
	zeroX: number;
	bars: DivergingBar[];
}

const MIN_WIDTH = 180;
const CODE_WIDTH = 40;
const VALUE_PAD = 56;
const EDGE_PAD = 8;
const LABEL_GAP = 6;
const MIN_BAR_WIDTH = 2;
const VERTICAL_PAD = 4;

/** Compute row coordinates, zero-axis x position, and bar geometries for `parts`. */
export function computeDivergingLayout(
	parts: readonly CashPart[],
	rawWidth: number,
	colorOf: (part: CashPart) => string
): DivergingLayout {
	const width = Math.max(MIN_WIDTH, rawWidth);
	const rowHeight = parts.length <= 4 ? 30 : parts.length === 5 ? 26 : 24;
	const barHeight = Math.min(14, rowHeight - 10);
	const height = Math.max(1, parts.length) * rowHeight + VERTICAL_PAD * 2;

	const values = parts.map((part) => approximate(part.value));
	const minVal = Math.min(0, ...values);
	const maxVal = Math.max(0, ...values);
	const hasNegative = minVal < 0;
	const hasPositive = maxVal > 0;
	const span = maxVal - minVal || 1;

	const plotLeft = CODE_WIDTH + (hasNegative ? VALUE_PAD : EDGE_PAD);
	const plotRight = Math.max(plotLeft + 24, width - (hasPositive ? VALUE_PAD : EDGE_PAD));
	const plotWidth = plotRight - plotLeft;
	const zeroX = plotLeft + ((0 - minVal) / span) * plotWidth;

	const bars: DivergingBar[] = parts.map((part, index) => {
		const val = values[index];
		const negative = val < 0 || part.native.trim().startsWith('-');
		const rowY = VERTICAL_PAD + index * rowHeight;
		const barY = rowY + (rowHeight - barHeight) / 2;
		const textY = rowY + rowHeight / 2;

		let barWidth = 0;
		let barX = zeroX;
		let labelX = zeroX + LABEL_GAP;
		let labelAnchor: 'start' | 'end' = 'start';

		if (val > 0) {
			barWidth = Math.max(MIN_BAR_WIDTH, (val / span) * plotWidth);
			barX = zeroX;
			labelX = barX + barWidth + LABEL_GAP;
			labelAnchor = 'start';
		} else if (val < 0) {
			barWidth = Math.max(MIN_BAR_WIDTH, (Math.abs(val) / span) * plotWidth);
			barX = zeroX - barWidth;
			labelX = barX - LABEL_GAP;
			labelAnchor = 'end';
		}

		return {
			part,
			name: part.name,
			negative,
			color: negative ? 'var(--loss)' : colorOf(part),
			rowY,
			barX,
			barY,
			barWidth,
			barHeight,
			textY,
			label: short(part.native),
			labelX,
			labelAnchor
		};
	});

	return {
		width,
		height,
		rowHeight,
		plotLeft,
		plotRight,
		zeroX,
		bars
	};
}

/** Accessible name for one interactive currency bar in the diverging cash chart. */
export function cashDivergingRowLabel(part: CashPart, currency: string): string {
	const native = `${money(part.native, 0)} ${currencySymbol(part.name)}`;
	const converted =
		part.name !== currency ? ` (${money(part.value, 0)} ${currencySymbol(currency)})` : '';
	const share = part.share !== null ? `, ${percent(part.share)}` : '';
	return `${part.name} ${native}${converted}${share}`;
}
