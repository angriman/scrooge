import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { assetName, liquidityName } from '#lib/design/data.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashPart, Part } from '#lib/types.js';
import { ALLOCATION_MODES, allocationChartLabel, isCashPart } from './allocation.js';

const here = dirname(fileURLToPath(import.meta.url));
const allocationSource = readFileSync(resolve(here, 'Allocation.svelte'), 'utf8');

describe('allocationChartLabel', () => {
	const held: Part[] = [
		{ name: 'ETFs', value: '50000', share: '50.0', then: [] },
		{ name: 'Cash', value: '30000', share: '30.0', then: [] },
		{ name: 'Pillar 2', value: '20000', share: '20.0', then: [] }
	];
	const liquidityHeld: Part[] = [
		{ name: 'Liquid', value: '80000', share: '80.0', then: [] },
		{ name: 'Frozen', value: '20000', share: '20.0', then: [] }
	];
	const cashHeld: CashPart[] = [
		{ name: 'CHF', native: '12000', value: '12000', share: '60.0' },
		{ name: 'EUR', native: '8500', value: '8000', share: '40.0' }
	];

	it('names the allocation ring with each held part and share in English', () => {
		expect(allocationChartLabel(held, (part) => assetName(part.name))).toBe(
			'Allocation of what is owned, by type: ETFs 50.0%, Cash 30.0%, Pillar 2 20.0%'
		);
		expect(
			allocationChartLabel(liquidityHeld, (part) => liquidityName(part.name), 'liquidity')
		).toBe('Allocation of what is owned, by liquidity: Liquid 80.0%, Frozen 20.0%');
		expect(allocationChartLabel(cashHeld, (part) => part.name, 'cash')).toBe(
			'Cash allocation by currency: CHF 60.0%, EUR 40.0%'
		);
	});

	it('handles empty held lists and null shares across all modes', () => {
		expect(allocationChartLabel([], (part) => assetName(part.name), 'asset')).toBe(
			'Allocation of what is owned, by type'
		);
		expect(allocationChartLabel([], (part) => liquidityName(part.name), 'liquidity')).toBe(
			'Allocation of what is owned, by liquidity'
		);
		expect(allocationChartLabel([], (part) => part.name, 'cash')).toBe(
			'Cash allocation by currency'
		);
		expect(
			allocationChartLabel([{ name: 'Cash', value: '100', share: null, then: [] }], (part) =>
				assetName(part.name)
			)
		).toBe('Allocation of what is owned, by type: Cash');
	});

	it('localizes the allocation ring label in Italian across all modes', () => {
		setLanguage('it');
		try {
			expect(allocationChartLabel(held, (part) => assetName(part.name), 'asset')).toBe(
				'Allocazione degli attivi per tipo: ETF 50.0%, Liquidità 30.0%, 2º pilastro 20.0%'
			);
			expect(allocationChartLabel([], (part) => assetName(part.name), 'asset')).toBe(
				'Allocazione degli attivi per tipo'
			);
			expect(
				allocationChartLabel(liquidityHeld, (part) => liquidityName(part.name), 'liquidity')
			).toBe('Allocazione degli attivi per liquidità: Liquido 80.0%, Vincolato 20.0%');
			expect(allocationChartLabel([], (part) => liquidityName(part.name), 'liquidity')).toBe(
				'Allocazione degli attivi per liquidità'
			);
			expect(allocationChartLabel(cashHeld, (part) => part.name, 'cash')).toBe(
				'Allocazione della cassa per valuta: CHF 60.0%, EUR 40.0%'
			);
			expect(allocationChartLabel([], (part) => part.name, 'cash')).toBe(
				'Allocazione della cassa per valuta'
			);
		} finally {
			setLanguage('en');
		}
	});
});

describe('allocation helpers and Allocation.svelte structure', () => {
	it('distinguishes CashPart from Part and exposes all three modes', () => {
		expect(ALLOCATION_MODES).toEqual(['asset', 'liquidity', 'cash']);
		expect(isCashPart({ name: 'CHF', native: '100', value: '100', share: '100.0' })).toBe(true);
		expect(isCashPart({ name: 'Cash', value: '100', share: '100.0', then: [] })).toBe(false);
	});

	it('does not couple Allocation.svelte to NetWorth timeframe changes and keeps hover/pop-out intact', () => {
		expect(allocationSource).not.toContain('<Change');
		expect(allocationSource).not.toContain('moved(');
		expect(allocationSource).toContain('<Segmented');
		expect(allocationSource).toContain('liquidityColor');
		expect(allocationSource).toContain('assetColor');
		expect(allocationSource).toContain('outerRadius={active ? -1 : -6}');
		expect(allocationSource).toContain('opacity={dimmed ? 0.35 : 1}');
		expect(allocationSource).toContain('<Amount');
	});
});
