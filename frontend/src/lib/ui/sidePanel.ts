// Phone behaviour of SidePanel: below Tailwind's `md` breakpoint the panel covers the whole
// screen, so it is modal (focus trapped, page scroll locked); from `md` up it slides in beside
// the list, which stays scrollable and clickable.

/** Viewports where SidePanel covers the whole screen: the exact complement of `md:`. */
export const PHONE_QUERY = 'not all and (min-width: 48rem)';

const KEEP_OPEN_SELECTOR =
	'[aria-haspopup="dialog"], [data-sidepanel-trigger], [role="dialog"], [role="alertdialog"], [data-popover-content], [data-dialog-content], [data-dialog-overlay], [data-alert-dialog-overlay], [data-select-content], [data-dropdown-menu-content]';

/** Whether an outside click should keep `SidePanel` open: clicking another side-panel trigger
 * switches straight to that item, and clicking inside a portaled dialog/popover/menu or a nested
 * modal backdrop opened from within the panel must not dismiss the underlying panel. */
export function shouldKeepSidePanelOpen(target: EventTarget | null): boolean {
	if (!target || typeof (target as { closest?: unknown }).closest !== 'function') return false;
	return Boolean((target as Element).closest(KEEP_OPEN_SELECTOR));
}

/** Hide the page's overflow and return a function that puts the previous value back. */
export function lockScroll(style: Pick<CSSStyleDeclaration, 'overflow'>): () => void {
	const previous = style.overflow;
	style.overflow = 'hidden';
	return () => {
		style.overflow = previous;
	};
}
