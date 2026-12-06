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

/** Localized swatch names for every preset and slot (`1`–`8`), used as accessible labels and
 * tooltips in Settings -> Appearance. */
export const PALETTE_SWATCH_NAME_KEYS: Readonly<
	Record<AssetPalette, Readonly<Record<PaletteSlot, MessageKey>>>
> = {
	classic: {
		1: 'settings.swatchClassic1',
		2: 'settings.swatchClassic2',
		3: 'settings.swatchClassic3',
		4: 'settings.swatchClassic4',
		5: 'settings.swatchClassic5',
		6: 'settings.swatchClassic6',
		7: 'settings.swatchClassic7',
		8: 'settings.swatchClassic8'
	},
	botanical: {
		1: 'settings.swatchBotanical1',
		2: 'settings.swatchBotanical2',
		3: 'settings.swatchBotanical3',
		4: 'settings.swatchBotanical4',
		5: 'settings.swatchBotanical5',
		6: 'settings.swatchBotanical6',
		7: 'settings.swatchBotanical7',
		8: 'settings.swatchBotanical8'
	},
	nordic: {
		1: 'settings.swatchNordic1',
		2: 'settings.swatchNordic2',
		3: 'settings.swatchNordic3',
		4: 'settings.swatchNordic4',
		5: 'settings.swatchNordic5',
		6: 'settings.swatchNordic6',
		7: 'settings.swatchNordic7',
		8: 'settings.swatchNordic8'
	},
	mineral: {
		1: 'settings.swatchMineral1',
		2: 'settings.swatchMineral2',
		3: 'settings.swatchMineral3',
		4: 'settings.swatchMineral4',
		5: 'settings.swatchMineral5',
		6: 'settings.swatchMineral6',
		7: 'settings.swatchMineral7',
		8: 'settings.swatchMineral8'
	},
	colorblind: {
		1: 'settings.swatchColorblind1',
		2: 'settings.swatchColorblind2',
		3: 'settings.swatchColorblind3',
		4: 'settings.swatchColorblind4',
		5: 'settings.swatchColorblind5',
		6: 'settings.swatchColorblind6',
		7: 'settings.swatchColorblind7',
		8: 'settings.swatchColorblind8'
	},
	quiet: {
		1: 'settings.swatchQuiet1',
		2: 'settings.swatchQuiet2',
		3: 'settings.swatchQuiet3',
		4: 'settings.swatchQuiet4',
		5: 'settings.swatchQuiet5',
		6: 'settings.swatchQuiet6',
		7: 'settings.swatchQuiet7',
		8: 'settings.swatchQuiet8'
	}
};

export function paletteSwatchNameKey(palette: AssetPalette, slot: PaletteSlot): MessageKey {
	return PALETTE_SWATCH_NAME_KEYS[palette][slot];
}

export type LiquidityToken = '--liquidity-liquid' | '--liquidity-frozen';

/** Palette slots (`1`–`8`) whose resolved hue matches a categorical `--data-*` slot in either
 * Night or Alpine for each preset. Verified against `tokens/palettes.css` by `tokens.test.ts`. */
export const PALETTE_SLOT_DATA_COLLISIONS: Readonly<
	Record<AssetPalette, Readonly<Partial<Record<PaletteSlot, PaletteSlot>>>>
> = {
	classic: { 1: 3, 3: 2, 8: 8 },
	botanical: {},
	nordic: {},
	mineral: { 8: 4 },
	colorblind: {},
	quiet: {}
};

/** Liquidity tokens whose resolved hue matches a categorical `--data-*` slot in either Night or
 * Alpine for each preset. Verified against `tokens/palettes.css` by `tokens.test.ts`. */
export const LIQUIDITY_DATA_COLLISIONS: Readonly<
	Record<AssetPalette, Readonly<Partial<Record<LiquidityToken, PaletteSlot>>>>
> = {
	classic: { '--liquidity-frozen': 7 },
	botanical: {},
	nordic: { '--liquidity-frozen': 7 },
	mineral: { '--liquidity-frozen': 7 },
	colorblind: {},
	quiet: {}
};

const PALETTE_SET = new Set<string>(ASSET_PALETTES);

let activePalette: AssetPalette = DEFAULT_ASSET_PALETTE;
let activeAssetColors: Readonly<Record<string, PaletteSlot>> = {};

export function getActiveAssetPalette(): AssetPalette {
	return activePalette;
}

export function getActiveAssetColors(): Readonly<Record<string, PaletteSlot>> {
	return activeAssetColors;
}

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

/** For every assignable asset, list any sibling assets currently sharing the same palette slot. */
export function sharedSlotPeers(
	overrides: Readonly<Record<string, number>> | null | undefined
): Record<AssignableAsset, AssignableAsset[]> {
	const bySlot = new Map<PaletteSlot, AssignableAsset[]>();
	for (const asset of ASSET_ORDER) {
		const slot = effectiveAssetSlot(asset, overrides);
		const group = bySlot.get(slot);
		if (group) {
			group.push(asset);
		} else {
			bySlot.set(slot, [asset]);
		}
	}
	const peers = {} as Record<AssignableAsset, AssignableAsset[]>;
	for (const asset of ASSET_ORDER) {
		const group = bySlot.get(effectiveAssetSlot(asset, overrides)) ?? [];
		peers[asset] = group.filter((other) => other !== asset);
	}
	return peers;
}

/** CSS value for swatch slot `slot` in the active palette. */
export function paletteSlotColor(slot: PaletteSlot): string {
	return `var(--palette-${slot})`;
}

function defaultRoot(): HTMLElement | null {
	return typeof document !== 'undefined' ? document.documentElement : null;
}

/** Apply `palette` and per-asset slot overrides to `root` (`<html>` by default). When targeting
 * the default document root (`root === undefined`), also updates the active palette state read
 * by `data.ts` for palette-aware colour collision avoidance. */
export function applyAssetPalette(
	palette: string | null | undefined,
	overrides: Readonly<Record<string, number>> | null | undefined,
	root?: HTMLElement | null
): AssetPalette {
	const resolved = parseAssetPalette(palette);
	const normalized: Record<string, PaletteSlot> = {};
	for (const asset of ASSET_ORDER) {
		const slot = effectiveAssetSlot(asset, overrides);
		if (slot !== DEFAULT_ASSET_SLOTS[asset]) {
			normalized[asset] = slot;
		}
	}
	const useDefaultRoot = root === undefined;
	if (useDefaultRoot) {
		activePalette = resolved;
		activeAssetColors = normalized;
	}
	const target = useDefaultRoot ? defaultRoot() : root;
	if (!target) return resolved;
	target.dataset.palette = resolved;
	for (const asset of ASSET_ORDER) {
		const cssVar = ASSET_CSS_VAR[asset];
		const slot = normalized[asset];
		if (slot !== undefined) {
			target.style.setProperty(cssVar, paletteSlotColor(slot));
		} else {
			target.style.removeProperty(cssVar);
		}
	}
	return resolved;
}
