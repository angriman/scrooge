// Helpers for setting, previewing, and validating manual cost basis entries.

import { money } from '#lib/format/number.js';
import type { MessageKey } from '#lib/i18n/index.svelte.js';
import type {
	Amount,
	CostScope,
	CostSource,
	Day,
	HeldInstrument,
	OptionMetadata,
	Position
} from '#lib/types.js';

export type { CostScope };
export type CostBasisMode = 'total' | 'per_share';

export interface CostBasisHolding {
	symbol: string;
	name: string;
	asset: string;
	type: string;
	currency: string;
	maturity?: Day | null;
	option?: OptionMetadata | null;
}

export interface CostBasisPosition {
	owner: string;
	account: string;
	quantity: Amount | null;
	value_native: Amount | null;
	cost_native: Amount | null;
	cost_source: CostSource;
	cost_scope?: CostScope | null;
	cost_date: Day | null;
	cost_note: string;
	opening_quantity?: Amount | null;
	manual_cost_native?: Amount | null;
	has_trades?: boolean;
}

export interface CostBasisTarget {
	holding: CostBasisHolding;
	position: CostBasisPosition;
}

const DECIMAL_PATTERN = /^-?\d+(?:\.\d+)?$/;
const MAX_DECIMALS = 9;

/** Whether the position has a non-zero pre-history opening share count eligible for `'opening'` scope. */
export function canUseOpeningScope(position: Pick<CostBasisPosition, 'opening_quantity'>): boolean {
	if (position.opening_quantity == null) return false;
	const qty = Number(position.opening_quantity);
	return Number.isFinite(qty) && qty !== 0;
}

/** Initial scope selected when opening `CostBasisDialog`. */
export function defaultCostScope(
	position: Pick<CostBasisPosition, 'cost_scope' | 'opening_quantity'>
): CostScope {
	const allowOpening = canUseOpeningScope(position);
	if (position.cost_scope === 'position') return 'position';
	if (position.cost_scope === 'opening') return allowOpening ? 'opening' : 'position';
	return allowOpening ? 'opening' : 'position';
}

/** Stored manual amount to pre-fill when editing (avoids overwriting opening cost with FIFO totals). */
export function initialCostAmount(
	position: Pick<
		CostBasisPosition,
		'cost_source' | 'cost_scope' | 'cost_native' | 'manual_cost_native'
	>
): string {
	if (position.manual_cost_native != null) return position.manual_cost_native;
	if (position.cost_source === 'manual' && position.cost_native !== null) {
		return position.cost_native;
	}
	return '';
}

/** Share count that total/per-share calculations apply to for the chosen `scope`. */
export function scopeQuantity(
	position: { quantity: Amount | null; opening_quantity?: Amount | null },
	scope: CostScope = 'position'
): Amount | null {
	return scope === 'opening' ? (position.opening_quantity ?? null) : position.quantity;
}

/** Whether average-cost-per-share entry is offered: disabled on options (multiplier ambiguity)
 * and on short, zero, or unknown-quantity positions. */
export function canUsePerShare(
	holding: Pick<CostBasisHolding, 'type'>,
	position: { quantity: Amount | null; opening_quantity?: Amount | null },
	scope: CostScope = 'position'
): boolean {
	const rawQty = scopeQuantity(position, scope);
	if (holding.type === 'option' || rawQty === null) return false;
	const qty = Number(rawQty);
	return Number.isFinite(qty) && qty > 0;
}

/** Resolve the effective cost entry mode for `scope`, falling back to `'total'` when per-share is disallowed. */
export function effectiveCostMode(
	mode: CostBasisMode,
	holding: Pick<CostBasisHolding, 'type'>,
	position: { quantity: Amount | null; opening_quantity?: Amount | null },
	scope: CostScope = 'position'
): CostBasisMode {
	return canUsePerShare(holding, position, scope) ? mode : 'total';
}

/** Whether the targeted share count is short (`quantity < 0`). */
export function isShortPosition(
	position: { quantity: Amount | null; opening_quantity?: Amount | null },
	scope: CostScope = 'position'
): boolean {
	const rawQty = scopeQuantity(position, scope);
	if (rawQty === null) return false;
	const qty = Number(rawQty);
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
	holding: Pick<CostBasisHolding, 'type'>,
	position: { quantity: Amount | null; opening_quantity?: Amount | null },
	scope: CostScope = 'position'
): MessageKey | null {
	const cleaned = raw.trim();
	if (!cleaned) return 'holdings.costBasisErrorRequired';
	const parsed = parseCostInput(cleaned);
	if (parsed === null) return 'holdings.costBasisErrorNumber';
	const fraction = cleaned.includes('.') ? cleaned.split('.')[1] : '';
	if (mode === 'total' && fraction.length > MAX_DECIMALS) {
		return 'holdings.costBasisErrorPrecision';
	}
	if (parsed < 0 && (mode === 'per_share' || !isShortPosition(position, scope))) {
		return 'holdings.costBasisErrorNegative';
	}
	if (mode === 'per_share' && !canUsePerShare(holding, position, scope)) {
		return 'holdings.costBasisErrorNumber';
	}
	return null;
}

/** Live display preview of implied total cost or implied average cost per share while typing.
 * Actual persistence always sends the raw decimal text + mode to the Python backend. */
export function impliedCostPreview(
	raw: string,
	mode: CostBasisMode,
	holding: Pick<CostBasisHolding, 'type'>,
	position: { quantity: Amount | null; opening_quantity?: Amount | null },
	scope: CostScope = 'position'
): { kind: 'total' | 'per_share'; amount: string } | null {
	const rawQty = scopeQuantity(position, scope);
	if (!canUsePerShare(holding, position, scope) || rawQty === null) return null;
	const parsed = parseCostInput(raw);
	if (parsed === null || parsed < 0) return null;
	const qty = Number(rawQty);
	if (!Number.isFinite(qty) || qty <= 0) return null;
	if (mode === 'per_share') {
		return { kind: 'total', amount: money((parsed * qty).toFixed(2)) };
	}
	return { kind: 'per_share', amount: money((parsed / qty).toFixed(2)) };
}

/** Every open position lacking a cost basis, in holding display order. */
export function missingCostPositions(
	holdings: readonly HeldInstrument[]
): { holding: HeldInstrument; position: Position }[] {
	const missing: { holding: HeldInstrument; position: Position }[] = [];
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
export function defaultCostTarget(holding: HeldInstrument): {
	holding: HeldInstrument;
	position: Position;
} {
	const position =
		holding.positions.find((p) => p.cost_source === 'unknown' || p.cost_native === null) ??
		holding.positions.find((p) => p.cost_source === 'manual') ??
		holding.positions[0];
	return { holding, position };
}
