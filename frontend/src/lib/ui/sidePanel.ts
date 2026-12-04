// Phone behaviour of SidePanel: below Tailwind's `md` breakpoint the panel covers the whole
// screen, so it is modal (focus trapped, page scroll locked); from `md` up it slides in beside
// the list, which stays scrollable and clickable.

/** Viewports where SidePanel covers the whole screen: the exact complement of `md:`. */
export const PHONE_QUERY = 'not all and (min-width: 48rem)';

/** Hide the page's overflow and return a function that puts the previous value back. */
export function lockScroll(style: Pick<CSSStyleDeclaration, 'overflow'>): () => void {
	const previous = style.overflow;
	style.overflow = 'hidden';
	return () => {
		style.overflow = previous;
	};
}
