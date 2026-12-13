// Shared list reordering and post-move focus restoration helpers for Settings lists.

import { tick } from 'svelte';

/** Move the item at `index` one slot up (-1) or down (+1), returning a new array without
 * mutating `items`. Out-of-bounds moves return a shallow copy unchanged. */
export function moveListItem<T>(items: readonly T[], index: number, delta: -1 | 1): T[] {
	const target = index + delta;
	if (index < 0 || index >= items.length || target < 0 || target >= items.length) {
		return [...items];
	}
	const next = [...items];
	[next[index], next[target]] = [next[target], next[index]];
	return next;
}

function escapeAttrValue(value: string): string {
	return typeof CSS !== 'undefined' && typeof CSS.escape === 'function'
		? CSS.escape(value)
		: value.replace(/["\\]/g, '\\$&');
}

/** After a list item finishes moving, wait for the DOM to settle and return keyboard focus to
 * its same-direction move button, falling back to the opposite direction when reaching an edge. */
export async function restoreMoveFocus(attr: string, id: string, delta: -1 | 1): Promise<void> {
	await tick();
	if (typeof document === 'undefined') return;
	const preferred = delta === -1 ? 'up' : 'down';
	const fallback = delta === -1 ? 'down' : 'up';
	const escaped = escapeAttrValue(id);
	const nextBtn =
		document.querySelector<HTMLButtonElement>(
			`button[${attr}="${escaped}"][data-move="${preferred}"]:not(:disabled)`
		) ??
		document.querySelector<HTMLButtonElement>(
			`button[${attr}="${escaped}"][data-move="${fallback}"]:not(:disabled)`
		);
	nextBtn?.focus();
}
