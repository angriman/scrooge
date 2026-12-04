// Pure helpers for the Overview's Largest holdings card: drill-down links to the Investments
// holdings view (including Pillar 3a pensions).

import { approximate } from '#lib/format/number.js';
import { holdingKey } from '#lib/holdings/returns.js';
import type { Holding } from '#lib/types.js';
import { pick, type Address } from '#lib/view.js';

const MIN_HOLDING_SHARE = 1;

/** Filter out holdings below 1% of net worth (`abs(share) < 1`), falling back to `top` when all
 * listed holdings are below 1% (or when shares are `null`, e.g. net worth <= 0). */
export function visibleHoldings(top: readonly Holding[]): Holding[] {
	const significant = top.filter(
		(holding) => holding.share === null || Math.abs(approximate(holding.share)) >= MIN_HOLDING_SHARE
	);
	return significant.length > 0 ? significant : [...top];
}

/** Link to the Investments holdings view, preserving the active owner and currency. */
export function allHoldingsHref(base: string, url: Address): string {
	const query = new URLSearchParams([['view', 'holdings'], ...pick(url, ['owner', 'currency'])]);
	return `${base}?${query}`;
}

/** Link from one Overview holding row to its detail on the Investments page: Pillar 3a holdings
 * live in the Pensions section (excluded from `/api/holdings`), while every other holding opens
 * its side panel via `holding=<symbol|currency|asset>`. */
export function holdingHref(
	base: string,
	url: Address,
	holding: Pick<Holding, 'symbol' | 'currency' | 'asset'>
): string {
	const query = new URLSearchParams([['view', 'holdings'], ...pick(url, ['owner', 'currency'])]);
	if (holding.asset === 'Pillar 3a') {
		return `${base}?${query}#pensions`;
	}
	query.set('holding', holdingKey(holding));
	return `${base}?${query}`;
}

/** Whether the navigation under way (`navigating.to` of `$app/state`) is headed to `href`, so the
 * link that was followed can show it is opening while the Investments page loads. */
export function isHeadedTo(to: { url: URL } | null | undefined, href: string): boolean {
	if (!to) return false;
	const target = new URL(href, to.url);
	return (
		target.origin === to.url.origin &&
		target.pathname === to.url.pathname &&
		target.search === to.url.search &&
		target.hash === to.url.hash
	);
}
