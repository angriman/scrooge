// Pointer-capability checks so popovers, dialogs, and clear buttons focus inputs on desktop
// (fine pointer) without popping the virtual keyboard on touch devices (coarse pointer).

/** Whether the active primary pointer is coarse (e.g. a touch screen). */
export function isCoarsePointer(): boolean {
	return (
		typeof window !== 'undefined' &&
		typeof window.matchMedia === 'function' &&
		window.matchMedia('(pointer: coarse)').matches
	);
}

/** Focus `el` without scrolling when the primary pointer is not coarse. */
export function focusIfFinePointer(el: HTMLElement | null): void {
	if (!el || isCoarsePointer()) return;
	el.focus({ preventScroll: true });
}

/** The currently focused HTMLElement, or null in SSR or when focus is outside HTML elements. */
export function activeHtmlElement(): HTMLElement | null {
	return typeof document !== 'undefined' && document.activeElement instanceof HTMLElement
		? document.activeElement
		: null;
}

/** The primary `<button>` inside the element with `id`, or null when absent. */
export function rowButtonById(id: string | null | undefined): HTMLElement | null {
	if (!id || typeof document === 'undefined') return null;
	return document.getElementById(id)?.querySelector<HTMLElement>('button') ?? null;
}

/** Choose the best focus-return target for a closing dialog: the triggering element while still
 * connected, otherwise the first matching row button from `fallbackIds`. */
export function resolveReturnFocus(
	preferred: HTMLElement | null,
	fallbackIds: readonly (string | null | undefined)[] = []
): HTMLElement | null {
	if (preferred?.isConnected) return preferred;
	for (const id of fallbackIds) {
		const button = rowButtonById(id);
		if (button) return button;
	}
	return null;
}
