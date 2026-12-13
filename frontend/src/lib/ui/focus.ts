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
