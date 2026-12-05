// Main header navigation pages, in the order both desktop and mobile headers render them.

import type { MessageKey } from '#lib/i18n/index.svelte.js';
import type { Address } from '#lib/view.js';

export type NavPageKey = 'overview' | 'investments' | 'cashflow' | 'transactions' | 'accounts';

export type NavPagePath = '/' | '/investments' | '/cashflow' | '/transactions' | '/accounts';

export interface NavPage {
	readonly key: NavPageKey;
	readonly path: NavPagePath;
	readonly labelKey: MessageKey;
	/** Compact label for the 5-column mobile bottom navigation bar. */
	readonly mobileLabelKey: MessageKey;
}

export const NAV_PAGES: readonly NavPage[] = [
	{ key: 'overview', path: '/', labelKey: 'nav.overview', mobileLabelKey: 'nav.overview' },
	{
		key: 'investments',
		path: '/investments',
		labelKey: 'nav.investments',
		mobileLabelKey: 'nav.investments'
	},
	{
		key: 'cashflow',
		path: '/cashflow',
		labelKey: 'nav.cashflow',
		mobileLabelKey: 'nav.cashflowShort'
	},
	{
		key: 'transactions',
		path: '/transactions',
		labelKey: 'nav.transactions',
		mobileLabelKey: 'nav.transactions'
	},
	{ key: 'accounts', path: '/accounts', labelKey: 'nav.accounts', mobileLabelKey: 'nav.accounts' }
];

// Between pages, whose figures, their currency and the period go along (`lib/period.ts`);
// a page's own view does not.
export const PRESERVED_NAV_PARAMS = ['owner', 'currency', 'range'] as const;

/** Query string (`?owner=...&currency=...&range=...`) carried across header navigation links,
 * or `''` when none of the preserved parameters are set. */
export function preservedNavQuery(url: Pick<Address, 'searchParams'>): string {
	const picked = new URLSearchParams();
	for (const name of PRESERVED_NAV_PARAMS) {
		const value = url.searchParams.get(name);
		if (value) picked.set(name, value);
	}
	const query = picked.toString();
	return query ? `?${query}` : '';
}

/** Whether `pathname` matches `resolvedPath`, ignoring a trailing slash. */
export function isCurrentNavPath(pathname: string, resolvedPath: string): boolean {
	return pathname.replace(/\/$/, '') === resolvedPath.replace(/\/$/, '');
}
