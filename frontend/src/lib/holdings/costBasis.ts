// Helpers for setting, previewing, and validating manual cost basis entries.

import { money } from '#lib/format/number.js';
import type { MessageKey } from '#lib/i18n/index.svelte.js';
import type { HeldInstrument, Position } from '#lib/types.js';

export type CostBasisMode = 'total' | 'per_share';

export interface CostBasisTarget {
	holding: HeldInstrument;
	position: Position;
}

const DECIMAL_PATTERN = /^-?\d+(?:\.\d+)?$/;
const MAX_DECIMALS = 9;

/** Whether average-cost-per-share entry is offered: disabled on options (multiplier ambiguity)
 * and on short / zero positions. */
export function canUsePerShare(
	holding: Pick<HeldInstrument, 'type'>,
	position: Pick<Position, 'quantity'>
): boolean {
	if (holding.type === 'option') return false;
	const qty = Number(position.quantity);
	return Number.isFinite(qty) && qty > 0;
}

/** Whether the position is short (`quantity < 0`). */
export function isShortPosition(position: Pick<Position, 'quantity'>): boolean {
	const qty = Number(position.quantity);
	return Number.isFinite(qty) && qty < 0;
}

/** Parse a user-typed decimal amount string; null when blank or malformed. */
export function parseCostInput(raw: string): number | null {
	const cleaned = raw.trim();
	if (!DECIMAL_PATTERN.test(cleaned)) return null;
	const parsed = Number(cleaned);
	return Number.isFinite(parsed) ? parsed : null;
}

/** Validate the typed cost string before submitting; returns an i18n key on error or null. */
export function validateCostInput(
	raw: string,
	mode: CostBasisMode,
	holding: Pick<HeldInstrument, 'type'>,
	position: Pick<Position, 'quantity'>
): MessageKey | null {
	const cleaned = raw.trim();
	if (!cleaned) return 'holdings.costBasisErrorRequired';
	const parsed = parseCostInput(cleaned);
	if (parsed === null) return 'holdings.costBasisErrorNumber';
	const fraction = cleaned.includes('.') ? cleaned.split('.')[1] : '';
	if (mode === 'total' && fraction.length > MAX_DECIMALS) {
		return 'holdings.costBasisErrorPrecision';
	}
	if (parsed < 0 && (mode === 'per_share' || !isShortPosition(position))) {
		return 'holdings.costBasisErrorNegative';
	}
	if (mode === 'per_share' && !canUsePerShare(holding, position)) {
		return 'holdings.costBasisErrorNumber';
	}
	return null;
}

/** Live display preview of implied total cost or implied average cost per share while typing.
 * Actual persistence always sends the raw decimal text + mode to the Python backend. */
export function impliedCostPreview(
	raw: string,
	mode: CostBasisMode,
	holding: Pick<HeldInstrument, 'type'>,
	position: Pick<Position, 'quantity'>
): { kind: 'total' | 'per_share'; amount: string } | null {
	if (!canUsePerShare(holding, position)) return null;
	const parsed = parseCostInput(raw);
	if (parsed === null || parsed < 0) return null;
	const qty = Number(position.quantity);
	if (!Number.isFinite(qty) || qty <= 0) return null;
	if (mode === 'per_share') {
		return { kind: 'total', amount: money((parsed * qty).toFixed(2)) };
	}
	return { kind: 'per_share', amount: money((parsed / qty).toFixed(2)) };
}

/** Every open position lacking a cost basis, in holding display order. */
export function missingCostPositions(holdings: readonly HeldInstrument[]): CostBasisTarget[] {
	const missing: CostBasisTarget[] = [];
	for (const holding of holdings) {
		for (const position of holding.positions) {
			if (position.cost_source === 'unknown' || position.cost_native === null) {
				missing.push({ holding, position });
			}
		}
	}
	return missing;
}

/** Best default position to edit when invoking the dialog from a holding row. */
export function defaultCostTarget(holding: HeldInstrument): CostBasisTarget {
	const position =
		holding.positions.find((p) => p.cost_source === 'unknown' || p.cost_native === null) ??
		holding.positions.find((p) => p.cost_source === 'manual') ??
		holding.positions[0];
	return { holding, position };
}

/** Today's local calendar date as ISO `YYYY-MM-DD`, for `<input type="date" max={today}>`. */
export function todayIso(now: Date = new Date()): string {
	const y = now.getFullYear();
	const m = String(now.getMonth() + 1).padStart(2, '0');
	const d = String(now.getDate()).padStart(2, '0');
	return `${y}-${m}-${d}`;
}
