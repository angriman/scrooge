// Pure draft and validation helpers for inline import resolution of missing instrument tabs
// and T-bill maturities.

import { isIsoDate } from '#lib/format/date.js';
import type { InstrumentTab, Upload } from '#lib/types.js';

export const RESOLUTION_TABS: readonly InstrumentTab[] = ['Stocks', 'ETFs', 'Bonds'];

export interface ResolveDraft {
	held: string | null;
	tabs: Record<string, InstrumentTab | ''>;
	maturities: Record<string, string>;
}

export interface ResolvePayload {
	held: string;
	instruments: Record<string, InstrumentTab>;
	maturities: Record<string, string>;
}

export type ResolutionValidation =
	| { ok: true; payload: ResolvePayload }
	| { ok: false; missingTabs: string[]; invalidMaturities: string[] };

/** Synchronize inline form draft with the latest upload/lookup/resolve response.
 * Preserves user-entered values when the same held token remains active, and resets
 * cleanly when a new held token arrives or the import clears. */
export function syncResolveDraft(prev: ResolveDraft, answer: Upload): ResolveDraft {
	const held = answer.held ?? null;
	const instruments = answer.instruments ?? [];
	const bills = answer.bills ?? [];
	const sameHeld = held !== null && held === prev.held;

	const tabs: Record<string, InstrumentTab | ''> = {};
	for (const symbol of instruments) {
		tabs[symbol] = sameHeld ? (prev.tabs[symbol] ?? '') : '';
	}

	const maturities: Record<string, string> = {};
	for (const bill of bills) {
		maturities[bill] = sameHeld ? (prev.maturities[bill] ?? '') : '';
	}

	return { held, tabs, maturities };
}

/** Whether inline manual `YYYY-MM-DD` maturity inputs should be shown for unresolved bills.
 * Shown when TreasuryDirect lookup is unavailable (`!answer.undated?.held`) or after a lookup
 * fails or leaves bills unresolved. */
export function showManualMaturities(answer: Upload, lookupFailed: boolean): boolean {
	if (!answer.held || !(answer.bills && answer.bills.length > 0)) return false;
	return lookupFailed || Boolean(answer.lookup_failed) || !answer.undated?.held;
}

/** Validate inline tab selections and (when visible) manual maturity dates, producing the
 * `POST /api/import/resolve` payload when complete and valid. */
export function validateResolution(
	answer: Upload,
	draft: ResolveDraft,
	includeMaturities: boolean
): ResolutionValidation {
	const instrumentsList = answer.instruments ?? [];
	const billsList = includeMaturities ? (answer.bills ?? []) : [];

	const missingTabs: string[] = [];
	const instruments: Record<string, InstrumentTab> = {};
	for (const symbol of instrumentsList) {
		const chosen = draft.tabs[symbol] ?? '';
		if (chosen && RESOLUTION_TABS.includes(chosen)) {
			instruments[symbol] = chosen;
		} else {
			missingTabs.push(symbol);
		}
	}

	const invalidMaturities: string[] = [];
	const maturities: Record<string, string> = {};
	for (const bill of billsList) {
		const raw = (draft.maturities[bill] ?? '').trim();
		if (isIsoDate(raw)) {
			maturities[bill] = raw;
		} else {
			invalidMaturities.push(bill);
		}
	}

	if (!answer.held || missingTabs.length > 0 || invalidMaturities.length > 0) {
		return { ok: false, missingTabs, invalidMaturities };
	}
	return {
		ok: true,
		payload: {
			held: answer.held,
			instruments,
			maturities
		}
	};
}
