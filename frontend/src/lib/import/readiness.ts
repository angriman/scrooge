// Live per-file commit readiness and selection synchronization for /app/import.
// Combines server structural reasons and prerequisites with unsaved client category choices.

import type { Sent } from './choices.js';
import type { StagedFile, StagedRow } from '#lib/types.js';

export interface FileReadiness {
	id: number;
	/** True when this file and every staged prerequisite it requires have no structural
	 * blocking reasons (reconciliation or overlap), so they can be committed (filing any
	 * remaining uncategorized rows under the fallback category). */
	committable: boolean;
	/** True when this file and every staged prerequisite it requires are committable and have
	 * zero remaining uncategorized rows. */
	ready: boolean;
	/** Structural blocking reasons (reconciliation or overlap) reported for this file itself. */
	reasons: string[];
	/** Rows in this file still lacking a category after applying unsaved `pending` choices. */
	uncategorized: number;
	/** Direct prerequisite staged files that are currently structurally blocked. */
	waitingOn: StagedFile[];
	/** Direct prerequisite staged file ids. */
	requires: number[];
}

/**
 * Evaluate live per-file readiness by combining server structural `reasons` and `requires`
 * with unsaved client `pending` category selections over `rows`.
 */
export function evaluateReadiness(
	files: readonly StagedFile[],
	rows: readonly StagedRow[],
	pending: readonly Sent[]
): FileReadiness[] {
	const given = new Set(pending.flatMap((choice) => choice.ids));
	const liveUncat = new Map<number, number>();
	for (const row of rows) {
		if (row.statement !== null && row.category === null && !given.has(row.id)) {
			liveUncat.set(row.statement, (liveUncat.get(row.statement) ?? 0) + 1);
		}
	}
	const byId = new Map(files.map((file) => [file.id, file]));
	const committableMemo = new Map<number, boolean>();
	const readyMemo = new Map<number, boolean>();

	const isCommittable = (id: number, visiting = new Set<number>()): boolean => {
		const cached = committableMemo.get(id);
		if (cached !== undefined) return cached;
		const file = byId.get(id);
		if (!file) return true;
		if (file.reasons.length > 0) {
			committableMemo.set(id, false);
			return false;
		}
		visiting.add(id);
		for (const reqId of file.requires) {
			if (!visiting.has(reqId) && !isCommittable(reqId, visiting)) {
				committableMemo.set(id, false);
				return false;
			}
		}
		committableMemo.set(id, true);
		return true;
	};

	const isReady = (id: number, visiting = new Set<number>()): boolean => {
		const cached = readyMemo.get(id);
		if (cached !== undefined) return cached;
		const file = byId.get(id);
		if (!file) return true;
		if (!isCommittable(id) || (liveUncat.get(id) ?? 0) > 0) {
			readyMemo.set(id, false);
			return false;
		}
		visiting.add(id);
		for (const reqId of file.requires) {
			if (!visiting.has(reqId) && !isReady(reqId, visiting)) {
				readyMemo.set(id, false);
				return false;
			}
		}
		readyMemo.set(id, true);
		return true;
	};

	return files.map((file) => {
		const committable = isCommittable(file.id);
		const ready = isReady(file.id);
		const waitingOn = file.requires
			.map((id) => byId.get(id))
			.filter((req): req is StagedFile => req !== undefined && !isCommittable(req.id));
		return {
			id: file.id,
			committable,
			ready,
			reasons: file.reasons,
			uncategorized: liveUncat.get(file.id) ?? 0,
			waitingOn,
			requires: file.requires
		};
	});
}

/**
 * Reconcile checked `selected` file ids when `files` or `readyIds` change.
 * Drops ids no longer staged and auto-selects newly ready files without overriding a ready file
 * the user explicitly unchecked.
 */
export function syncSelection(
	current: readonly number[],
	files: readonly StagedFile[],
	readyIds: readonly number[],
	previousReady: ReadonlySet<number>,
	reset: boolean
): number[] {
	if (reset) return [...readyIds];
	const existing = new Set(files.map((file) => file.id));
	const kept = current.filter((id) => existing.has(id));
	const keptSet = new Set(kept);
	for (const id of readyIds) {
		if (!previousReady.has(id) && !keptSet.has(id)) {
			kept.push(id);
			keptSet.add(id);
		}
	}
	return kept;
}

/** Whether two file-id lists name the exact same set of statements. */
export function sameSelection(a: readonly number[], b: readonly number[]): boolean {
	if (a.length !== b.length) return false;
	const setA = new Set(a);
	return b.every((id) => setA.has(id));
}

/**
 * Toggle selection across all staged files: deselects everything when every staged file is
 * already selected, otherwise selects every staged file id.
 */
export function toggleAllSelection(
	current: readonly number[],
	files: readonly StagedFile[]
): number[] {
	if (files.length === 0) return [];
	const selectedSet = new Set(current);
	const allSelected = files.every((file) => selectedSet.has(file.id));
	return allSelected ? [] : files.map((file) => file.id);
}
