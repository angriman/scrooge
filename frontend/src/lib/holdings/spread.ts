// How the securities Allocation card (`Spread.svelte`) presents each breakdown lens:
// - By type wears the semantic asset-class palette (`--asset-*`) in a stacked bar, matching the
//   Holdings Map, Holdings List, Bills ladder, and Overview.
// - By currency and By account drop multi-hue categorical slots and instead render aligned
//   per-row `Share` bars in `--brand`, so neither borrows an asset class's hue or repeats the
//   other's swatches.
// - By person (household view) uses `personColorMap` in canonical app order, matching Overview
//   and Cash Flow.

import { assetColor, personColorMap } from '#lib/design/data.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { Portfolio, SpreadSlice } from '#lib/types.js';

export type SpreadLensId = 'asset' | 'currency' | 'account' | 'owner';
export type SpreadDisplay = 'stacked' | 'bars';

export interface SpreadLens {
	id: SpreadLensId;
	title: string;
	slices: SpreadSlice[];
	display: SpreadDisplay;
	/** Per-slice colours for `'stacked'` lenses; `null` for `'bars'` lenses (which draw in
	 * `SPREAD_BAR_COLOR`). */
	colors: ReadonlyMap<string, string> | null;
}

/** Single-tone brand colour used for per-row proportional share bars on non-type lenses. */
export const SPREAD_BAR_COLOR = 'var(--brand)';

/** Build the visible Allocation lenses and their display encoding. */
export function buildSpreadLenses(
	spread: Portfolio['spread'],
	people: boolean,
	peopleOrder: readonly string[] = []
): SpreadLens[] {
	const raw: SpreadLens[] = [
		{
			id: 'asset',
			title: t('overview.byAsset'),
			slices: spread.asset,
			display: 'stacked',
			colors: new Map(spread.asset.map((slice) => [slice.name, assetColor(slice.name)]))
		},
		{
			id: 'currency',
			title: t('holdings.byCurrency'),
			slices: spread.currency,
			display: 'bars',
			colors: null
		},
		{
			id: 'account',
			title: t('holdings.byAccount'),
			slices: spread.account,
			display: 'bars',
			colors: null
		},
		...(people
			? [
					{
						id: 'owner' as const,
						title: t('overview.byOwner'),
						slices: spread.owner,
						display: 'stacked' as const,
						colors: personColorMap(
							peopleOrder,
							spread.owner.map((slice) => slice.name)
						)
					}
				]
			: [])
	];
	return raw.filter((lens) => lens.slices.length > 0);
}
