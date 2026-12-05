import { describe, expect, it } from 'vitest';
import {
	ASSET_COLORS,
	LIQUIDITY_COLORS,
	assetColor,
	liquidityColor,
	personColorMap,
	stableColorMap
} from './data.js';

describe('shared semantic asset class colour map', () => {
	it('assigns one unique --asset-* token per non-card asset type', () => {
		const types = ['Cash', 'Bills', 'ETFs', 'Funds', 'Stocks', 'Pillar 3a', 'Pillar 2'];
		const colors = types.map((type) => assetColor(type));
		expect(new Set(colors).size).toBe(types.length);
		for (const type of types) {
			const value = assetColor(type);
			expect(value).toBe(ASSET_COLORS[type]);
			expect(value).toMatch(/^var\(--asset-[a-z0-9-]+\)$/);
			expect(value).not.toBe('var(--data-other)');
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
});
