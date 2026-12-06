// Pure helpers for multi-transaction selection on the Transactions page: Shift+Click range
// selection over changeable rows, per-day toggle state, pruning after refresh, and summary.

import type { Transaction } from '#lib/types.js';

export interface SelectionState {
	/** Selected transaction IDs (always a subset of loaded changeable rows). */
	selected: ReadonlySet<string>;
	/** Last directly toggled changeable row ID, used as the anchor for Shift+Click ranges. */
	anchorId: string | null;
}

export interface DaySelectionState {
	selectableCount: number;
	selectedCount: number;
	all: boolean;
	some: boolean;
}

export interface SelectionSummary {
	count: number;
	owners: string[];
	accountCount: number;
	items: { owner: string; id: string }[];
}

export const EMPTY_SELECTION: SelectionState = {
	selected: new Set<string>(),
	anchorId: null
};

/** Ordered IDs of rows whose category can be changed. */
export function selectableIds(rows: readonly Transaction[]): string[] {
	return rows.filter((row) => row.changeable).map((row) => row.id);
}

/** Toggle one changeable row, or extend/clear the contiguous changeable range from `anchorId`
 * when `shiftKey` is held. Non-changeable rows between the anchor and `id` are skipped. */
export function toggleRowSelection(
	state: SelectionState,
	id: string,
	order: readonly string[],
	shiftKey: boolean
): SelectionState {
	const targetIdx = order.indexOf(id);
	if (targetIdx === -1) return state;

	const next = new Set(state.selected);
	if (shiftKey && state.anchorId !== null) {
		const anchorIdx = order.indexOf(state.anchorId);
		if (anchorIdx !== -1) {
			const shouldSelect = state.selected.has(state.anchorId);
			const [start, end] = anchorIdx <= targetIdx ? [anchorIdx, targetIdx] : [targetIdx, anchorIdx];
			for (let idx = start; idx <= end; idx += 1) {
				if (shouldSelect) next.add(order[idx]);
				else next.delete(order[idx]);
			}
			return { selected: next, anchorId: next.size > 0 ? state.anchorId : null };
		}
	}

	if (next.has(id)) next.delete(id);
	else next.add(id);
	return { selected: next, anchorId: id };
}

/** Selection state for a single day's rows (used by the per-day select-all checkbox). */
export function daySelectionState(
	dayRows: readonly Transaction[],
	selected: ReadonlySet<string>
): DaySelectionState {
	let selectableCount = 0;
	let selectedCount = 0;
	for (const row of dayRows) {
		if (!row.changeable) continue;
		selectableCount += 1;
		if (selected.has(row.id)) selectedCount += 1;
	}
	return {
		selectableCount,
		selectedCount,
		all: selectableCount > 0 && selectedCount === selectableCount,
		some: selectedCount > 0 && selectedCount < selectableCount
	};
}

/** Select every changeable row in `dayRows`, or clear them all when every one is already picked. */
export function toggleDaySelection(
	state: SelectionState,
	dayRows: readonly Transaction[]
): SelectionState {
	const ids = selectableIds(dayRows);
	if (!ids.length) return state;
	const next = new Set(state.selected);
	const allSelected = ids.every((id) => next.has(id));
	for (const id of ids) {
		if (allSelected) next.delete(id);
		else next.add(id);
	}
	const anchorId = allSelected
		? state.anchorId && next.has(state.anchorId)
			? state.anchorId
			: null
		: (ids.at(-1) ?? null);
	return { selected: next, anchorId };
}

/** Select all loaded changeable rows. */
export function selectAllLoaded(rows: readonly Transaction[]): SelectionState {
	const ids = selectableIds(rows);
	return { selected: new Set(ids), anchorId: ids.at(-1) ?? null };
}

/** Drop any selected or anchored IDs that are no longer among the loaded changeable rows. */
export function pruneSelection(
	state: SelectionState,
	rows: readonly Transaction[]
): SelectionState {
	if (!state.selected.size && state.anchorId === null) return state;
	const allowed = new Set(selectableIds(rows));
	const next = new Set([...state.selected].filter((id) => allowed.has(id)));
	const anchorId = state.anchorId && allowed.has(state.anchorId) ? state.anchorId : null;
	if (next.size === state.selected.size && anchorId === state.anchorId) return state;
	return { selected: next, anchorId };
}

/** Summarize the current selection for the sticky action bar, bulk dialog, and API payload. */
export function summarizeSelection(
	rows: readonly Transaction[],
	selected: ReadonlySet<string>
): SelectionSummary {
	const owners = new Set<string>();
	const accounts = new Set<string>();
	const items: { owner: string; id: string }[] = [];
	for (const row of rows) {
		if (!row.changeable || !selected.has(row.id)) continue;
		owners.add(row.owner);
		accounts.add(`${row.owner}\0${row.account}`);
		items.push({ owner: row.owner, id: row.id });
	}
	return {
		count: items.length,
		owners: [...owners],
		accountCount: accounts.size,
		items
	};
}
