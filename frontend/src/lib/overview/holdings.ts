// Pure helpers for the Overview's Largest holdings card: drill-down links to the Investments
// holdings view (including Pillar 3a pensions) and localized summary copy for the remaining
// holdings beyond the top list.

import { currencySymbol, money, percent } from '#lib/format/number.js';
import { holdingKey } from '#lib/holdings/returns.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { Holding, HoldingsRest } from '#lib/types.js';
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

/** Localized footer sentence summarizing the holdings beyond the largest list. */
export function restSummary(rest: HoldingsRest, currency: string): string {
	const amount = money(rest.value, 0);
	const unit = currencySymbol(currency);
	if (rest.count === 1) {
		return rest.share === null
			? t('overview.holdingsRestOne', { amount, currency: unit })
			: t('overview.holdingsRestOneShare', {
					amount,
					currency: unit,
					share: percent(rest.share)
				});
	}
	return rest.share === null
		? t('overview.holdingsRestMany', { count: rest.count, amount, currency: unit })
		: t('overview.holdingsRestManyShare', {
				count: rest.count,
				amount,
				currency: unit,
				share: percent(rest.share)
			});
}
