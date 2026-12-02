// Pure helpers for the Overview's Largest holdings card: drill-down links to the Investments
// holdings view (including Pillar 3a pensions).

import { holdingKey } from '#lib/holdings/returns.js';
import type { Holding } from '#lib/types.js';
import { pick, type Address } from '#lib/view.js';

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
