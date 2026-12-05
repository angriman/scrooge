// Asset colour palette presets (`ui.asset_palette`) and per-asset slot assignments
// (`ui.asset_colors`) persisted in `scrooge.yaml`. Applying them sets `data-palette` and any
// `--asset-*` overrides on `<html>`, so every chart, treemap, donut, and swatch updates live
// across both Night and Alpine themes.

import type { MessageKey } from '#lib/i18n/index.svelte.js';

export type AssetPalette = 'classic' | 'botanical' | 'nordic' | 'mineral' | 'colorblind' | 'quiet';
export type PaletteSlot = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8;

export const ASSET_PALETTES: readonly AssetPalette[] = [
	'classic',
	'botanical',
	'nordic',
	'mineral',
	'colorblind',
	'quiet'
];

export const DEFAULT_ASSET_PALETTE: AssetPalette = 'classic';
export const PALETTE_SLOTS: readonly PaletteSlot[] = [1, 2, 3, 4, 5, 6, 7, 8];

export const ASSET_ORDER = [
	'Cash',
	'Bills',
	'Pillar 3a',
	'Pillar 2',
	'ETFs',
	'Funds',
	'Stocks',
	'Options'
] as const;

export type AssignableAsset = (typeof ASSET_ORDER)[number];

export const ASSET_CSS_VAR: Readonly<Record<AssignableAsset, string>> = {
	Cash: '--asset-cash',
	Bills: '--asset-bills',
	'Pillar 3a': '--asset-pillar-3a',
	'Pillar 2': '--asset-pillar-2',
	ETFs: '--asset-etfs',
	Funds: '--asset-funds',
	Stocks: '--asset-stocks',
	Options: '--asset-options'
};

export const DEFAULT_ASSET_SLOTS: Readonly<Record<AssignableAsset, PaletteSlot>> = {
	Cash: 1,
	Bills: 2,
	'Pillar 3a': 3,
	'Pillar 2': 4,
	ETFs: 5,
	Funds: 6,
	Stocks: 7,
	Options: 8
};

export interface PaletteMeta {
	id: AssetPalette;
	nameKey: MessageKey;
	noteKey: MessageKey;
}

export const PALETTE_META: readonly PaletteMeta[] = [
	{ id: 'classic', nameKey: 'settings.paletteClassic', noteKey: 'settings.paletteClassicNote' },
	{
		id: 'botanical',
		nameKey: 'settings.paletteBotanical',
		noteKey: 'settings.paletteBotanicalNote'
	},
	{ id: 'nordic', nameKey: 'settings.paletteNordic', noteKey: 'settings.paletteNordicNote' },
	{ id: 'mineral', nameKey: 'settings.paletteMineral', noteKey: 'settings.paletteMineralNote' },
	{
		id: 'colorblind',
		nameKey: 'settings.paletteColorblind',
		noteKey: 'settings.paletteColorblindNote'
	},
	{ id: 'quiet', nameKey: 'settings.paletteQuiet', noteKey: 'settings.paletteQuietNote' }
];

const PALETTE_SET = new Set<string>(ASSET_PALETTES);

export function parseAssetPalette(value: string | null | undefined): AssetPalette {
	return value && PALETTE_SET.has(value) ? (value as AssetPalette) : DEFAULT_ASSET_PALETTE;
}

export function isPaletteSlot(value: unknown): value is PaletteSlot {
	return typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 8;
}

/** Resolve the effective swatch slot (`1`–`8`) for `asset`, falling back to its default slot. */
export function effectiveAssetSlot(
	asset: AssignableAsset,
	overrides: Readonly<Record<string, number>> | null | undefined
): PaletteSlot {
	const chosen = overrides?.[asset];
	return isPaletteSlot(chosen) ? chosen : DEFAULT_ASSET_SLOTS[asset];
}

/** Return a new `asset_colors` override map with `asset` assigned to `slot` (dropping entries
 * that match their default slot so `scrooge.yaml` stays minimal). */
export function withAssetSlot(
	overrides: Readonly<Record<string, number>> | null | undefined,
	asset: AssignableAsset,
	slot: PaletteSlot
): Record<string, PaletteSlot> {
	const next: Record<string, PaletteSlot> = {};
	for (const name of ASSET_ORDER) {
		const chosen = name === asset ? slot : effectiveAssetSlot(name, overrides);
		if (chosen !== DEFAULT_ASSET_SLOTS[name]) {
			next[name] = chosen;
		}
	}
	return next;
}

/** CSS value for swatch slot `slot` in the active palette. */
export function paletteSlotColor(slot: PaletteSlot): string {
	return `var(--palette-${slot})`;
}

function defaultRoot(): HTMLElement | null {
	return typeof document !== 'undefined' ? document.documentElement : null;
}

/** Apply `palette` and per-asset slot overrides to `root` (`<html>` by default). */
export function applyAssetPalette(
	palette: string | null | undefined,
	overrides: Readonly<Record<string, number>> | null | undefined,
	root: HTMLElement | null | undefined = defaultRoot()
): AssetPalette {
	const resolved = parseAssetPalette(palette);
	if (!root) return resolved;
	root.dataset.palette = resolved;
	for (const asset of ASSET_ORDER) {
		const cssVar = ASSET_CSS_VAR[asset];
		const slot = effectiveAssetSlot(asset, overrides);
		if (slot !== DEFAULT_ASSET_SLOTS[asset]) {
			root.style.setProperty(cssVar, paletteSlotColor(slot));
		} else {
			root.style.removeProperty(cssVar);
		}
	}
	return resolved;
}
