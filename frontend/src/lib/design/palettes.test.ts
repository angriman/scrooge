import { describe, expect, it } from 'vitest';
import { setLanguage, t } from '#lib/i18n/index.svelte.js';
import {
	applyAssetPalette,
	ASSET_CSS_VAR,
	ASSET_ORDER,
	ASSET_PALETTES,
	DEFAULT_ASSET_PALETTE,
	DEFAULT_ASSET_SLOTS,
	effectiveAssetSlot,
	getActiveAssetColors,
	getActiveAssetPalette,
	isPaletteSlot,
	PALETTE_META,
	PALETTE_SLOTS,
	paletteSlotColor,
	paletteSwatchNameKey,
	parseAssetPalette,
	sharedSlotPeers,
	withAssetSlot
} from './palettes.js';

function fakeRoot() {
	const props = new Map<string, string>();
	const dataset: Record<string, string | undefined> = {};
	return {
		dataset,
		props,
		root: {
			dataset,
			style: {
				setProperty(name: string, value: string) {
					props.set(name, value);
				},
				removeProperty(name: string) {
					props.delete(name);
					return '';
				}
			}
		} as unknown as HTMLElement
	};
}

describe('asset colour palettes and per-asset slot assignments', () => {
	it('covers every palette preset with metadata and defaults', () => {
		expect(PALETTE_META.map((item) => item.id)).toEqual([...ASSET_PALETTES]);
		expect(PALETTE_SLOTS).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
		expect(ASSET_ORDER).toHaveLength(8);
		expect(new Set(Object.values(DEFAULT_ASSET_SLOTS)).size).toBe(8);
	});

	it('parses valid palette ids and falls back to classic for unknown values', () => {
		for (const id of ASSET_PALETTES) {
			expect(parseAssetPalette(id)).toBe(id);
		}
		expect(parseAssetPalette('neon')).toBe(DEFAULT_ASSET_PALETTE);
		expect(parseAssetPalette(null)).toBe(DEFAULT_ASSET_PALETTE);
		expect(parseAssetPalette(undefined)).toBe(DEFAULT_ASSET_PALETTE);
	});

	it('validates palette slots strictly as integers 1-8', () => {
		for (const slot of PALETTE_SLOTS) {
			expect(isPaletteSlot(slot)).toBe(true);
		}
		for (const invalid of [0, 9, 1.5, NaN, '3', true, null, undefined]) {
			expect(isPaletteSlot(invalid)).toBe(false);
		}
	});

	it('resolves effective slots and produces minimal override maps', () => {
		expect(effectiveAssetSlot('ETFs', {})).toBe(5);
		expect(effectiveAssetSlot('ETFs', { ETFs: 3 })).toBe(3);
		expect(effectiveAssetSlot('ETFs', { ETFs: 99 })).toBe(5);

		const step1 = withAssetSlot({}, 'ETFs', 3);
		expect(step1).toEqual({ ETFs: 3 });

		const step2 = withAssetSlot(step1, 'Cash', 7);
		expect(step2).toEqual({ Cash: 7, ETFs: 3 });

		// Assigning an asset back to its default slot removes the override.
		const step3 = withAssetSlot(step2, 'ETFs', 5);
		expect(step3).toEqual({ Cash: 7 });

		const step4 = withAssetSlot(step3, 'Cash', 1);
		expect(step4).toEqual({});
	});

	it('applies data-palette and inline --asset-* overrides on root and clears defaults', () => {
		const { root, dataset, props } = fakeRoot();

		expect(applyAssetPalette('botanical', { ETFs: 3, Cash: 1, Stocks: 2 }, root)).toBe('botanical');
		expect(dataset.palette).toBe('botanical');
		expect(props.get(ASSET_CSS_VAR.ETFs)).toBe(paletteSlotColor(3));
		expect(props.get(ASSET_CSS_VAR.Stocks)).toBe(paletteSlotColor(2));
		expect(props.has(ASSET_CSS_VAR.Cash)).toBe(false);

		// Resetting removes previous inline overrides.
		expect(applyAssetPalette('classic', {}, root)).toBe('classic');
		expect(dataset.palette).toBe('classic');
		expect(props.size).toBe(0);
	});

	it('isolates custom root applications from global active palette state', () => {
		const { root } = fakeRoot();
		applyAssetPalette('classic', {});
		expect(getActiveAssetPalette()).toBe('classic');
		expect(getActiveAssetColors()).toEqual({});

		applyAssetPalette('mineral', { Cash: 4 }, root);
		expect(getActiveAssetPalette()).toBe('classic');
		expect(getActiveAssetColors()).toEqual({});

		try {
			applyAssetPalette('mineral', { Cash: 4, Bills: 2 });
			expect(getActiveAssetPalette()).toBe('mineral');
			expect(getActiveAssetColors()).toEqual({ Cash: 4 });
		} finally {
			applyAssetPalette('classic', {});
		}
	});

	it('detects shared palette slots across two or more assets', () => {
		const none = sharedSlotPeers({});
		for (const asset of ASSET_ORDER) {
			expect(none[asset]).toEqual([]);
		}

		const pair = sharedSlotPeers({ Cash: 2 });
		expect(pair.Cash).toEqual(['Bills']);
		expect(pair.Bills).toEqual(['Cash']);
		expect(pair.ETFs).toEqual([]);

		const triple = sharedSlotPeers({ Cash: 5, Stocks: 5 });
		expect(triple.Cash).toEqual(['ETFs', 'Stocks']);
		expect(triple.ETFs).toEqual(['Cash', 'Stocks']);
		expect(triple.Stocks).toEqual(['Cash', 'ETFs']);
		expect(triple.Bills).toEqual([]);
	});

	it('provides 8 distinct localized swatch names for every preset in EN and IT', () => {
		try {
			for (const lang of ['en', 'it'] as const) {
				setLanguage(lang);
				for (const palette of ASSET_PALETTES) {
					const names = PALETTE_SLOTS.map((slot) => t(paletteSwatchNameKey(palette, slot)));
					for (const name of names) {
						expect(name.trim().length, `${lang} ${palette}`).toBeGreaterThan(0);
					}
					expect(new Set(names).size, `${lang} ${palette} unique swatch names`).toBe(8);
				}
			}
		} finally {
			setLanguage('en');
		}
	});
});
