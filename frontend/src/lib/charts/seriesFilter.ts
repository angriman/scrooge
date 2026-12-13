// Shared state and interaction helpers for filterable chart legends.
// Single click (or Enter/Space) toggles one series; double click (or Shift+Click /
// Shift+Enter / Shift+Space) isolates a series, or restores all when already isolated.

import { joinList, t } from '#lib/i18n/index.svelte.js';

const DEFAULT_DOUBLE_CLICK_MS = 600;

interface LegendClickEvent {
	detail: number;
	shiftKey: boolean;
}

interface LegendKeyEvent {
	key: string;
	shiftKey: boolean;
	ctrlKey?: boolean;
	metaKey?: boolean;
	altKey?: boolean;
	preventDefault(): void;
}

interface LegendInteractionOptions {
	getKeys: () => readonly string[];
	getHidden: () => ReadonlySet<string>;
	onchange: (hidden: ReadonlySet<string>) => void;
	doubleClickMs?: number;
	now?: () => number;
}

interface LegendInteraction {
	onclick: (key: string, event: LegendClickEvent) => void;
	ondblclick: (key: string) => void;
	onkeydown: (key: string, event: LegendKeyEvent) => void;
	reset: () => void;
	clear: () => void;
}

/** Drop hidden keys that are no longer in `keys`, and reset if every active key would be hidden. */
export function pruneHidden(
	keys: readonly string[],
	hidden: ReadonlySet<string>
): ReadonlySet<string> {
	if (hidden.size === 0) return hidden;
	const allowed = new Set(keys);
	let changed = false;
	const kept = new Set<string>();
	for (const key of hidden) {
		if (allowed.has(key)) kept.add(key);
		else changed = true;
	}
	if (kept.size >= allowed.size) return new Set();
	return changed ? kept : hidden;
}

/** Whether at least one active key in `keys` is currently hidden. */
export function hasHiddenSeries(keys: readonly string[], hidden: ReadonlySet<string>): boolean {
	if (hidden.size === 0) return false;
	return keys.some((key) => hidden.has(key));
}

/** True iff `key` is the sole visible series among more than one series in `keys`. */
export function isSeriesIsolated(
	keys: readonly string[],
	hidden: ReadonlySet<string>,
	key: string
): boolean {
	const unique = new Set(keys);
	if (unique.size <= 1 || !unique.has(key) || hidden.has(key)) return false;
	for (const other of unique) {
		if (other !== key && !hidden.has(other)) return false;
	}
	return true;
}

/** Toggle `key` in or out of `hidden`; hiding the last visible series restores all series. */
export function toggleSeries(
	keys: readonly string[],
	hidden: ReadonlySet<string>,
	key: string
): ReadonlySet<string> {
	const unique = new Set(keys);
	const next = new Set<string>();
	for (const item of hidden) {
		if (unique.has(item)) next.add(item);
	}
	if (unique.size <= 1 || !unique.has(key)) {
		return next.size >= unique.size ? new Set() : next;
	}
	if (next.has(key)) next.delete(key);
	else next.add(key);
	return next.size >= unique.size ? new Set() : next;
}

/** Isolate `key` (hide all other series in `keys`), or restore all if `key` is already isolated. */
export function isolateSeries(
	keys: readonly string[],
	hidden: ReadonlySet<string>,
	key: string
): ReadonlySet<string> {
	const unique = new Set(keys);
	if (unique.size <= 1 || !unique.has(key)) return new Set();
	if (isSeriesIsolated(keys, hidden, key)) return new Set();
	const next = new Set<string>();
	for (const other of unique) {
		if (other !== key) next.add(other);
	}
	return next;
}

/**
 * Format a filtered series title using whichever name list is shorter:
 * all visible -> `title`; fewer or equal hidden than visible -> `"{title} without {hidden}"`;
 * fewer visible than hidden -> `"{visible}"`.
 */
export function formatFilteredTitle(
	title: string,
	visibleKeys: readonly string[],
	hidden: ReadonlySet<string>,
	nameOf: (key: string) => string = (key) => key
): string {
	if (hidden.size === 0) return title;
	if (hidden.size <= visibleKeys.length) {
		return t('overview.without', { title, excluded: joinList([...hidden].map(nameOf)) });
	}
	return joinList(visibleKeys.map(nameOf));
}

/** Whether a breakdown suffix (e.g. "by asset", "by holding") still applies to a filtered title. */
export function includesBreakdownTitle(visibleCount: number, hiddenCount: number): boolean {
	return visibleCount > 0 && hiddenCount <= visibleCount;
}

/**
 * Disambiguate click, dblclick, Shift+Click, and Shift+Enter/Shift+Space for a legend.
 *
 * Browsers fire `click` (detail 1) before `dblclick`, so we snapshot the pre-click `hidden` set
 * and apply single-click toggle immediately (zero lag). If `dblclick` follows within the window
 * on the same key, `isolateSeries` resolves against the pre-click snapshot so double-clicking an
 * already-isolated series restores all series instead of re-isolating it.
 */
export function createLegendInteraction({
	getKeys,
	getHidden,
	onchange,
	doubleClickMs = DEFAULT_DOUBLE_CLICK_MS,
	now = Date.now
}: LegendInteractionOptions): LegendInteraction {
	let pending: { key: string; prevHidden: ReadonlySet<string>; at: number } | null = null;

	return {
		onclick(key, event) {
			if (event.detail >= 2) return;
			const keys = getKeys();
			const hidden = getHidden();
			if (event.shiftKey) {
				pending = null;
				onchange(isolateSeries(keys, hidden, key));
				return;
			}
			if (event.detail === 1) {
				pending = { key, prevHidden: new Set(hidden), at: now() };
			} else {
				pending = null;
			}
			onchange(toggleSeries(keys, hidden, key));
		},
		ondblclick(key) {
			const keys = getKeys();
			const base =
				pending && pending.key === key && now() - pending.at <= doubleClickMs
					? pending.prevHidden
					: getHidden();
			pending = null;
			onchange(isolateSeries(keys, base, key));
		},
		onkeydown(key, event) {
			const isActivate = event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar';
			if (!isActivate || !event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) {
				return;
			}
			event.preventDefault();
			pending = null;
			onchange(isolateSeries(getKeys(), getHidden(), key));
		},
		reset() {
			pending = null;
			onchange(new Set());
		},
		clear() {
			pending = null;
		}
	};
}
