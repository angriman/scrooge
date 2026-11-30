// Helpers for the overview allocation card: breakdown modes and screen-reader labels.

import { percent } from '#lib/format/number.js';
import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
import type { CashPart, Part } from '#lib/types.js';

export const ALLOCATION_MODES = ['asset', 'liquidity', 'cash'] as const;
export type AllocationMode = (typeof ALLOCATION_MODES)[number];
export type AllocationSlice = Part | CashPart;

const CHART_ARIA: Record<AllocationMode, { empty: MessageKey; parts: MessageKey }> = {
	asset: {
		empty: 'overview.allocationChartAria',
		parts: 'overview.allocationChartWithPartsAria'
	},
	liquidity: {
		empty: 'overview.allocationLiquidityChartAria',
		parts: 'overview.allocationLiquidityChartWithPartsAria'
	},
	cash: {
		empty: 'overview.allocationCashChartAria',
		parts: 'overview.allocationCashChartWithPartsAria'
	}
};

/** Screen-reader label for the allocation ring drawn from `held` in `mode`. */
export function allocationChartLabel(
	held: readonly AllocationSlice[],
	nameOf: (part: AllocationSlice) => string,
	mode: AllocationMode = 'asset'
): string {
	const keys = CHART_ARIA[mode];
	if (!held.length) return t(keys.empty);
	const parts = held
		.map((part) => (part.share === null ? nameOf(part) : `${nameOf(part)} ${percent(part.share)}`))
		.join(', ');
	return t(keys.parts, { parts });
}

/** Whether `part` is a native-currency cash row rather than a net-worth `Part`. */
export function isCashPart(part: AllocationSlice): part is CashPart {
	return 'native' in part;
}
