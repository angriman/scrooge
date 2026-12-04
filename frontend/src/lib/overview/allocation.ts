// Helpers for the overview allocation card: breakdown modes, zero-balance cash filtering,
// negative-cash detection, and screen-reader labels.

import { approximate, money, percent } from '#lib/format/number.js';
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

/** Screen-reader label for the diverging horizontal cash bar chart (including negative balances). */
export function cashDivergingChartLabel(parts: readonly CashPart[]): string {
	if (!parts.length) return t('overview.allocationCashDivergingAria');
	const items = parts.map((part) => `${part.name} ${money(part.native, 0)}`).join(', ');
	return t('overview.allocationCashDivergingWithPartsAria', { parts: items });
}

/** Whether `part` is a native-currency cash row rather than a net-worth `Part`. */
export function isCashPart(part: AllocationSlice): part is CashPart {
	return 'native' in part;
}

/** Filter out cash currencies whose native balance rounds to zero at display precision (`places=0`). */
export function visibleCashParts(parts: readonly CashPart[]): CashPart[] {
	return parts.filter((part) => money(part.native, 0) !== '0');
}

/** Whether any visible cash currency has a negative native balance. */
export function hasNegativeCash(parts: readonly CashPart[]): boolean {
	return visibleCashParts(parts).some((part) => part.native.trim().startsWith('-'));
}

/** Sort allocation slices by share descending, keeping negative balances/debts at the bottom.
 * Falls back to (and tie-breaks on) converted `value` descending when shares are `null` or equal. */
export function sortAllocationSlices<T extends AllocationSlice>(slices: readonly T[]): T[] {
	return [...slices].sort((a, b) => {
		const aNeg = approximate(a.value) < 0;
		const bNeg = approximate(b.value) < 0;
		if (aNeg !== bNeg) return aNeg ? 1 : -1;
		if (a.share !== null && b.share !== null) {
			const byShare = approximate(b.share) - approximate(a.share);
			if (byShare !== 0) return byShare;
		}
		return approximate(b.value) - approximate(a.value);
	});
}
