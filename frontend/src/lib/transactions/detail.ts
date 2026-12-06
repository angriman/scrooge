// Encode and decode the transactions side-panel URL query parameter (`detail`), keeping it
// distinct from the filter fields (`category`, `merchant`).

export type DetailKind = 'category' | 'merchant';
export type DetailSide = 'expenses' | 'income';

export interface DetailTarget {
	kind: DetailKind;
	name: string;
}

export interface OriginCategory {
	raw: string;
	name: string;
	side: DetailSide | null;
}

export interface DrillState {
	origin: OriginCategory | null;
	merchantRaw: string | null;
	entered: boolean;
}

export const EMPTY_DRILL: DrillState = { origin: null, merchantRaw: null, entered: false };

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

/** Record the originating category when drilling from a Category SidePanel into one of its top
 * merchants so the panel can offer a one-click back link. */
export function drillIntoMerchant(
	categoryRaw: string,
	categoryName: string,
	merchantName: string,
	side: DetailSide | null
): DrillState {
	return {
		origin: { raw: categoryRaw, name: categoryName, side },
		merchantRaw: formatDetail('merchant', merchantName),
		entered: false
	};
}

/** Synchronize drill-down origin with the active `raw` URL parameter and `side`: keeps the origin
 * while navigating into and viewing the drilled merchant, and clears it on close or any external
 * switch. */
export function syncDrillState(
	state: DrillState,
	raw: string | null,
	side: DetailSide | null
): DrillState {
	if (!state.origin || !raw) return EMPTY_DRILL;
	if (raw === state.merchantRaw) {
		if (side !== null && state.origin.side !== null && side !== state.origin.side) {
			return EMPTY_DRILL;
		}
		return state.entered ? state : { ...state, entered: true };
	}
	if (!state.entered && raw === state.origin.raw) return state;
	return EMPTY_DRILL;
}
