// Encode and decode the transactions side-panel URL query parameter (`detail`), keeping it
// distinct from the filter fields (`category`, `merchant`).

export type DetailKind = 'category' | 'merchant';
export type DetailSide = 'expenses' | 'income';

export interface DetailTarget {
	kind: DetailKind;
	name: string;
}

export interface DrillOrigin {
	raw: string;
	name: string;
	side: DetailSide | null;
}

export interface DrillState {
	/** Ancestor categories stacked oldest-first so multi-level drill (`Parent -> Leaf -> Merchant`)
	 * steps back cleanly one level at a time. */
	trail: readonly DrillOrigin[];
	/** Raw detail being transitioned away from while async `goto` settles. */
	fromRaw: string | null;
	/** Raw detail we are navigating to or currently viewing. */
	targetRaw: string | null;
	/** Side associated with `targetRaw`. */
	targetSide: DetailSide | null;
	/** True once URL `raw` has caught up to `targetRaw`. */
	entered: boolean;
}

export const EMPTY_DRILL: DrillState = {
	trail: [],
	fromRaw: null,
	targetRaw: null,
	targetSide: null,
	entered: false
};

/** Direction query parameter (`in` | `out`) when opening transactions from a ContextPanel, or
 * `undefined` when the category/merchant is unambiguous without a direction filter. */
export function contextDirectionParam(
	kind: DetailKind,
	ctx: { dual_side?: boolean; earned: boolean } | null | undefined
): 'in' | 'out' | undefined {
	if (!ctx) return undefined;
	if (ctx.dual_side) return ctx.earned ? 'in' : 'out';
	if (kind === 'merchant' && ctx.earned) return 'in';
	return undefined;
}

/** Encode a category or merchant target for the `detail` query parameter. */
export function formatDetail(kind: DetailKind, name: string): string {
	return `${kind}:${name}`;
}

/** Parse a `detail` query parameter into its target, or null when missing or malformed. */
export function parseDetail(raw: string | null): DetailTarget | null {
	if (!raw) return null;
	const sep = raw.indexOf(':');
	if (sep <= 0) return null;
	const kind = raw.slice(0, sep);
	const name = raw.slice(sep + 1);
	if ((kind !== 'category' && kind !== 'merchant') || !name.trim()) return null;
	return { kind, name };
}

/** Push the current category onto the drill stack before switching to a subcategory leaf or
 * top merchant inside the SidePanel. */
export function drillDown(
	state: DrillState,
	origin: DrillOrigin,
	nextKind: DetailKind,
	nextName: string,
	nextSide: DetailSide | null
): DrillState {
	return {
		trail: [...state.trail, origin],
		fromRaw: origin.raw,
		targetRaw: formatDetail(nextKind, nextName),
		targetSide: nextSide,
		entered: false
	};
}

/** Pop one level from the drill stack when returning to the parent category. */
export function popDrill(
	state: DrillState,
	currentRaw: string | null
): { origin: DrillOrigin | null; next: DrillState } {
	if (!state.trail.length) return { origin: null, next: EMPTY_DRILL };
	const origin = state.trail[state.trail.length - 1];
	const remaining = state.trail.slice(0, -1);
	if (!remaining.length) return { origin, next: EMPTY_DRILL };
	return {
		origin,
		next: {
			trail: remaining,
			fromRaw: currentRaw,
			targetRaw: origin.raw,
			targetSide: origin.side,
			entered: false
		}
	};
}

/** Synchronize drill stack with the active `raw` URL parameter and `side`: keeps the stack while
 * navigating to and viewing the drilled target, and clears it on close, side mismatch, or any
 * external open. */
export function syncDrillState(
	state: DrillState,
	raw: string | null,
	side: DetailSide | null
): DrillState {
	if (!state.trail.length || !raw) return EMPTY_DRILL;
	if (raw === state.targetRaw) {
		if (side !== null && state.targetSide !== null && side !== state.targetSide) {
			return EMPTY_DRILL;
		}
		return state.entered ? state : { ...state, fromRaw: null, entered: true };
	}
	if (!state.entered && state.fromRaw !== null && raw === state.fromRaw) return state;
	return EMPTY_DRILL;
}
