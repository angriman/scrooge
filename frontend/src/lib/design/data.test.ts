import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	ASSET_COLORS,
	LIQUIDITY_COLORS,
	assetColor,
	assetName,
	liquidityColor,
	personColorMap,
	semanticSlotCollisions,
	stableColorMap
} from './data.js';
import { applyAssetPalette } from './palettes.js';

describe('shared semantic asset class colour map', () => {
	it('assigns one unique --asset-* token per non-card asset type', () => {
		const types = ['Cash', 'Bills', 'ETFs', 'Funds', 'Stocks', 'Options', 'Pillar 3a', 'Pillar 2'];
		const colors = types.map((type) => assetColor(type));
		expect(new Set(colors).size).toBe(types.length);
		for (const type of types) {
			const value = assetColor(type);
			expect(value).toBe(ASSET_COLORS[type]);
			expect(value).toMatch(/^var\(--asset-[a-z0-9-]+\)$/);
			expect(value).not.toBe('var(--data-other)');
		}
	});

	it('maps Bonds to the Bills asset token and localizes its label in EN and IT', () => {
		expect(assetColor('Bonds')).toBe('var(--asset-bills)');
		expect(ASSET_COLORS.Bonds).toBe('var(--asset-bills)');
		try {
			setLanguage('en');
			expect(assetName('Bonds')).toBe('Bonds');
			setLanguage('it');
			expect(assetName('Bonds')).toBe('Obbligazioni');
		} finally {
			setLanguage('en');
		}
	});

	it('uses loss token for Card and fallback token for unknown types', () => {
		expect(assetColor('Card')).toBe('var(--loss)');
		expect(assetColor('Unknown')).toBe('var(--data-other)');
	});
});

describe('shared semantic liquidity colour map', () => {
	it('assigns distinct --liquidity-* tokens for Liquid and Frozen, distinct from all assets', () => {
		const liquid = liquidityColor('Liquid');
		const frozen = liquidityColor('Frozen');
		expect(liquid).toBe(LIQUIDITY_COLORS.Liquid);
		expect(frozen).toBe(LIQUIDITY_COLORS.Frozen);
		expect(liquid).toMatch(/^var\(--liquidity-[a-z0-9-]+\)$/);
		expect(frozen).toMatch(/^var\(--liquidity-[a-z0-9-]+\)$/);
		expect(liquid).not.toBe(frozen);
		expect(Object.values(ASSET_COLORS)).not.toContain(liquid);
		expect(Object.values(ASSET_COLORS)).not.toContain(frozen);
		expect(liquid).not.toBe(assetColor('Card'));
		expect(frozen).not.toBe(assetColor('Card'));
	});

	it('uses fallback token for unknown liquidity buckets', () => {
		expect(liquidityColor('Unknown')).toBe('var(--data-other)');
	});
});

describe('canonical person and stable entity colour maps', () => {
	it('anchors each person to their position in the household list', () => {
		const map = personColorMap(['Anna', 'Lukas'], ['Lukas']);
		expect(map.get('Lukas')).toBe('var(--data-2)');
		const both = personColorMap(['Anna', 'Lukas']);
		expect(both.get('Anna')).toBe('var(--data-1)');
		expect(both.get('Lukas')).toBe('var(--data-2)');
	});

	it('assigns deterministic rank-independent colours and honours unique semantic preferences', () => {
		const prefs = new Map([
			['WIDG', assetColor('ETFs')],
			['ACME', assetColor('Stocks')],
			['VELO', assetColor('Stocks')]
		]);
		const first = stableColorMap(['WIDG', 'ACME', 'VELO'], prefs);
		const reordered = stableColorMap(['VELO', 'WIDG', 'ACME'], prefs);
		expect(first).toEqual(reordered);
		expect(first.get('WIDG')).toBe('var(--asset-etfs)');
		expect(first.get('ACME')).toBe('var(--asset-stocks)');
		expect(first.get('VELO')).not.toBe('var(--asset-stocks)');
		expect(first.get('VELO')).toMatch(/^var\(--data-\d+\)$/);
	});

	it('reserves colliding --data-* slots when semantic tokens are claimed in Pass 1', () => {
		const extras = ['Alpha', 'Beta', 'Delta', 'Epsilon', 'Gamma', 'Zeta'];
		const prefs = new Map([
			['Pillar 3a', assetColor('Pillar 3a')],
			['Cash', assetColor('Cash')],
			['Options', assetColor('Options')]
		]);
		const colors = stableColorMap(['Pillar 3a', 'Cash', 'Options', ...extras], prefs);

		expect(colors.get('Pillar 3a')).toBe('var(--asset-pillar-3a)');
		expect(colors.get('Cash')).toBe('var(--asset-cash)');
		expect(colors.get('Options')).toBe('var(--asset-options)');

		const extraColors = extras.map((key) => colors.get(key));
		expect(extraColors).not.toContain('var(--data-2)');
		expect(extraColors).not.toContain('var(--data-3)');
		expect(extraColors).not.toContain('var(--data-8)');
		expect(extraColors).toEqual([
			'var(--data-1)',
			'var(--data-4)',
			'var(--data-5)',
			'var(--data-6)',
			'var(--data-7)',
			'var(--data-other)'
		]);

		const withFrozen = stableColorMap(
			['Frozen', 'A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7'],
			new Map([['Frozen', liquidityColor('Frozen')]])
		);
		expect(withFrozen.get('Frozen')).toBe('var(--liquidity-frozen)');
		expect([...withFrozen.values()]).not.toContain('var(--data-7)');
	});

	it('adapts semantic slot collisions to the active palette and custom asset_colors overrides', () => {
		// Warm Mineral: Options (slot 8) shares --data-4 (lime), freeing --data-8, --data-2, --data-3.
		expect(semanticSlotCollisions('mineral', {})).toEqual({
			'var(--asset-options)': 4,
			'var(--liquidity-frozen)': 7
		});
		const mineralExtras = ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7'];
		const mineralColors = stableColorMap(
			['Options', ...mineralExtras],
			new Map([['Options', assetColor('Options')]]),
			{ palette: 'mineral', assetColors: {} }
		);
		expect(mineralColors.get('Options')).toBe('var(--asset-options)');
		const mineralAssigned = mineralExtras.map((key) => mineralColors.get(key));
		expect(mineralAssigned).not.toContain('var(--data-4)');
		expect(mineralAssigned).toContain('var(--data-2)');
		expect(mineralAssigned).toContain('var(--data-3)');
		expect(mineralAssigned).toContain('var(--data-8)');

		// Classic with custom overrides: Cash -> slot 2 (no --data-* collision), ETFs -> slot 1 (--data-3).
		expect(semanticSlotCollisions('classic', { Cash: 2, ETFs: 1 })).toEqual({
			'var(--asset-etfs)': 3,
			'var(--asset-pillar-3a)': 2,
			'var(--asset-options)': 8,
			'var(--liquidity-frozen)': 7
		});
		const overrideColors = stableColorMap(
			['Cash', 'ETFs', 'X1', 'X2', 'X3'],
			new Map([
				['Cash', assetColor('Cash')],
				['ETFs', assetColor('ETFs')]
			]),
			{ palette: 'classic', assetColors: { Cash: 2, ETFs: 1 } }
		);
		expect(overrideColors.get('Cash')).toBe('var(--asset-cash)');
		expect(overrideColors.get('ETFs')).toBe('var(--asset-etfs)');
		expect([overrideColors.get('X1'), overrideColors.get('X2'), overrideColors.get('X3')]).toEqual([
			'var(--data-1)',
			'var(--data-2)',
			'var(--data-4)'
		]);

		// Two assets overridden onto the same non-colliding slot do not both keep that hue in Pass 1.
		const duplicateSlotColors = stableColorMap(
			['Bills', 'Cash'],
			new Map([
				['Bills', assetColor('Bills')],
				['Cash', assetColor('Cash')]
			]),
			{ palette: 'classic', assetColors: { Cash: 2 } }
		);
		expect(duplicateSlotColors.get('Bills')).toBe('var(--asset-bills)');
		expect(duplicateSlotColors.get('Cash')).toBe('var(--data-1)');

		// Non-colliding palettes (Swiss Ledger, High-Contrast, Quiet Focus) reserve no --data-* slots.
		for (const palette of ['botanical', 'colorblind', 'quiet'] as const) {
			expect(semanticSlotCollisions(palette, {})).toEqual({});
		}
		const botanical = stableColorMap(
			['Cash', 'A1', 'A2', 'A3'],
			new Map([['Cash', assetColor('Cash')]]),
			{ palette: 'botanical', assetColors: {} }
		);
		expect([botanical.get('A1'), botanical.get('A2'), botanical.get('A3')]).toEqual([
			'var(--data-1)',
			'var(--data-2)',
			'var(--data-3)'
		]);

		// applyAssetPalette updates default collision avoidance for callers without explicit context.
		try {
			applyAssetPalette('mineral', {});
			const liveMineral = stableColorMap(
				['Options', 'A1', 'A2', 'A3', 'A4'],
				new Map([['Options', assetColor('Options')]])
			);
			expect([
				liveMineral.get('A1'),
				liveMineral.get('A2'),
				liveMineral.get('A3'),
				liveMineral.get('A4')
			]).toEqual(['var(--data-1)', 'var(--data-2)', 'var(--data-3)', 'var(--data-5)']);
		} finally {
			applyAssetPalette('classic', {});
		}
	});
});
