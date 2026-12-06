import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { assetName, liquidityName } from '#lib/design/data.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashPart, Part } from '#lib/types.js';
import Allocation from './Allocation.svelte';
import {
	ALLOCATION_MODES,
	allocationChartLabel,
	cashColorMap,
	cashDivergingChartLabel,
	hasNegativeCash,
	isCashPart,
	resolveAllocationSlice,
	sortAllocationSlices,
	toggleAllocationPin,
	visibleCashParts
} from './allocation.js';

const here = dirname(fileURLToPath(import.meta.url));
const allocationSource = readFileSync(resolve(here, 'Allocation.svelte'), 'utf8');

afterEach(() => {
	setLanguage('en');
});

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
	});
});

describe('cash helpers (zero-balance filtering, negative detection, diverging ARIA)', () => {
	it('filters out zero and rounds-to-zero native balances under half-even rounding', () => {
		const parts: CashPart[] = [
			{ name: 'CHF', native: '100.00', value: '100.00', share: '99.0' },
			{ name: 'ZERO', native: '0', value: '0', share: '0.0' },
			{ name: 'ZERO2', native: '0.00', value: '0.00', share: '0.0' },
			{ name: 'NEGZERO', native: '-0.0', value: '-0.0', share: '0.0' },
			{ name: 'DUST1', native: '0.49', value: '0.45', share: '0.0' },
			{ name: 'DUST2', native: '-0.49', value: '-0.45', share: '0.0' },
			{ name: 'TIE1', native: '0.50', value: '0.50', share: '0.0' },
			{ name: 'TIE2', native: '-0.50', value: '-0.50', share: '0.0' },
			{ name: 'EUR', native: '0.51', value: '0.46', share: '0.5' },
			{ name: 'USD', native: '-1.00', value: '-0.80', share: '-0.5' }
		];
		expect(visibleCashParts(parts).map((part) => part.name)).toEqual(['CHF', 'EUR', 'USD']);
	});

	it('detects negative visible cash while ignoring negative balances that round to zero', () => {
		expect(
			hasNegativeCash([
				{ name: 'CHF', native: '1000.00', value: '1000.00', share: '100.0' },
				{ name: 'USD', native: '-0.49', value: '-0.40', share: '0.0' }
			])
		).toBe(false);
		expect(
			hasNegativeCash([
				{ name: 'CHF', native: '1000.00', value: '1000.00', share: '125.0' },
				{ name: 'USD', native: '-250.00', value: '-200.00', share: '-25.0' }
			])
		).toBe(true);
		expect(
			hasNegativeCash([{ name: 'USD', native: '-500.00', value: '-400.00', share: null }])
		).toBe(true);
	});

	it('localizes diverging cash chart ARIA labels in English and Italian', () => {
		const parts: CashPart[] = [
			{ name: 'CHF', native: '1200.00', value: '1200.00', share: '150.0' },
			{ name: 'USD', native: '-500.00', value: '-400.00', share: '-50.0' }
		];
		expect(cashDivergingChartLabel([])).toBe('Cash balances by currency');
		expect(cashDivergingChartLabel(parts)).toBe('Cash balances by currency: CHF 1’200, USD −500');

		setLanguage('it');
		expect(cashDivergingChartLabel([])).toBe('Saldi di cassa per valuta');
		expect(cashDivergingChartLabel(parts)).toBe('Saldi di cassa per valuta: CHF 1’200, USD −500');
	});
});

describe('allocation helpers and Allocation.svelte structure & SSR', () => {
	const assets: Part[] = [
		{ name: 'Cash', value: '10000', share: '50.0', then: [] },
		{ name: 'ETFs', value: '11000', share: '55.0', then: [] },
		{ name: 'Card', value: '-1000', share: '-5.0', then: [] }
	];
	const held: Part[] = [
		{ name: 'Cash', value: '10000', share: '47.6', then: [] },
		{ name: 'ETFs', value: '11000', share: '52.4', then: [] }
	];
	const liquidity: Part[] = [
		{ name: 'Liquid', value: '15000', share: '75.0', then: [] },
		{ name: 'Frozen', value: '5000', share: '25.0', then: [] }
	];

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
		expect(allocationSource).toContain('cashColorMap');
		expect(allocationSource).not.toContain('inOrder(');
		expect(allocationSource).toContain('min-h-11 w-full cursor-pointer');
		expect(allocationSource).toContain('sm:min-h-0');
		expect(allocationSource).toContain('overscroll-contain');
		expect(allocationSource).toContain('motion-reduce:transition-none');
		expect(allocationSource).toContain('aria-pressed={isPinned}');
		expect(allocationSource).toContain(
			'<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />'
		);
	});

	it('assigns canonical rank-independent cash colours and reserves var(--loss) for negative currencies', () => {
		const ownerA: CashPart[] = [
			{ name: 'USD', native: '9000.00', value: '8000.00', share: '80.0' },
			{ name: 'CHF', native: '2000.00', value: '2000.00', share: '20.0' }
		];
		const ownerB: CashPart[] = [
			{ name: 'CHF', native: '9000.00', value: '9000.00', share: '90.0' },
			{ name: 'USD', native: '1000.00', value: '900.00', share: '10.0' }
		];
		const colorsA = cashColorMap(ownerA);
		const colorsB = cashColorMap(ownerB);
		expect(colorsA.get('CHF')).toBe(colorsB.get('CHF'));
		expect(colorsA.get('USD')).toBe(colorsB.get('USD'));
		expect(colorsA.get('CHF')).not.toBe(colorsA.get('USD'));

		// Negative balance uses var(--loss) without consuming a positive palette slot.
		const withNegative: CashPart[] = [
			{ name: 'CHF', native: '5000.00', value: '5000.00', share: '125.0' },
			{ name: 'EUR', native: '-1000.00', value: '-1000.00', share: '-25.0' },
			{ name: 'USD', native: '2000.00', value: '1800.00', share: '45.0' }
		];
		const mixedColors = cashColorMap(withNegative);
		expect(mixedColors.get('EUR')).toBe('var(--loss)');
		expect(mixedColors.get('CHF')).toBe(colorsA.get('CHF'));
		expect(mixedColors.get('USD')).toBe(colorsA.get('USD'));
	});

	it('separates pinned, hovered, and focused slice state so clicking while hovered pins instead of clearing', () => {
		const valid = new Set(['ETFs', 'Cash']);
		expect(resolveAllocationSlice(valid, null, 'Cash', null)).toBe('Cash');
		// Clicking Cash while hovered pins it (stays active with pinned = 'Cash').
		const pinned = toggleAllocationPin(valid, null, 'Cash');
		expect(pinned).toBe('Cash');
		expect(resolveAllocationSlice(valid, pinned, 'ETFs', null)).toBe('Cash');
		expect(resolveAllocationSlice(valid, pinned, null, 'ETFs')).toBe('Cash');
		// Clicking Cash again unpins it; clicking ETFs switches the pin.
		expect(toggleAllocationPin(valid, pinned, 'Cash')).toBeNull();
		expect(toggleAllocationPin(valid, pinned, 'ETFs')).toBe('ETFs');
		expect(toggleAllocationPin(valid, pinned, 'Card')).toBeNull();
		expect(resolveAllocationSlice(valid, 'Card', null, 'ETFs')).toBe('ETFs');

		const hoveredBody = render(Allocation, {
			props: {
				assets,
				held,
				liquidity,
				liquidityHeld: liquidity,
				cash: [],
				cashHeld: [],
				currency: 'EUR',
				hovered: 'Cash'
			}
		}).body;
		expect(hoveredBody).toContain('aria-pressed="false"');
		expect(hoveredBody).toContain('bg-sunken dark:bg-raised');

		const pinnedBody = render(Allocation, {
			props: {
				assets,
				held,
				liquidity,
				liquidityHeld: liquidity,
				cash: [],
				cashHeld: [],
				currency: 'EUR',
				pinned: 'Cash'
			}
		}).body;
		expect(pinnedBody).toContain('aria-pressed="true"');
		expect(pinnedBody).toContain('bg-sunken dark:bg-raised');
	});

	it('sorts allocation slices descending by share with negatives at the bottom and value fallback/tie-break', () => {
		const unsortedAssets: Part[] = [
			{ name: 'Cash', value: '10000', share: '25.0', then: [] },
			{ name: 'Card', value: '-2000', share: '-5.0', then: [] },
			{ name: 'ETFs', value: '20000', share: '50.0', then: [] },
			{ name: 'Options', value: '-800', share: '-2.0', then: [] },
			{ name: 'Bills', value: '12800', share: '32.0', then: [] }
		];
		expect(sortAllocationSlices(unsortedAssets).map((p) => p.name)).toEqual([
			'ETFs',
			'Bills',
			'Cash',
			'Options',
			'Card'
		]);

		// Negative balance rounding to 0.0% still stays below non-negative rows.
		const tinyDebt: Part[] = [
			{ name: 'Card', value: '-5', share: '0.0', then: [] },
			{ name: 'Stocks', value: '4', share: '0.0', then: [] },
			{ name: 'Cash', value: '10000', share: '100.0', then: [] }
		];
		expect(sortAllocationSlices(tinyDebt).map((p) => p.name)).toEqual(['Cash', 'Stocks', 'Card']);

		// Liquidity: Frozen > Liquid sorts descending.
		const frozenFirst: Part[] = [
			{ name: 'Liquid', value: '30000', share: '30.0', then: [] },
			{ name: 'Frozen', value: '70000', share: '70.0', then: [] }
		];
		expect(sortAllocationSlices(frozenFirst).map((p) => p.name)).toEqual(['Frozen', 'Liquid']);

		// Equal rounded shares tie-break on value descending; null shares fall back to value descending.
		const tied: Part[] = [
			{ name: 'Stocks', value: '900', share: '2.9', then: [] },
			{ name: 'ETFs', value: '910', share: '2.9', then: [] }
		];
		expect(sortAllocationSlices(tied).map((p) => p.name)).toEqual(['ETFs', 'Stocks']);

		const nullShares: CashPart[] = [
			{ name: 'USD', native: '-500', value: '-400', share: null },
			{ name: 'EUR', native: '100', value: '90', share: null },
			{ name: 'CHF', native: '200', value: '200', share: null },
			{ name: 'GBP', native: '-50', value: '-55', share: null }
		];
		expect(sortAllocationSlices(nullShares).map((p) => p.name)).toEqual([
			'CHF',
			'EUR',
			'GBP',
			'USD'
		]);
	});

	it('renders dynamic desktop max-height, 4-column desktop grid, and sorted rows across all 3 tabs', () => {
		const rowNames = (html: string) =>
			[...html.matchAll(/data-allocation-row="([^"]+)"/g)].map((m) => m[1]);

		const { body } = render(Allocation, {
			props: {
				assets,
				held,
				liquidity,
				liquidityHeld: liquidity,
				cash: [],
				cashHeld: [],
				currency: 'EUR'
			}
		});
		expect(body).toContain('lg:max-h-160');
		expect(body).not.toContain('lg:h-160');
		expect(body).toContain(
			'sm:grid-cols-[minmax(0,1fr)_minmax(5.5rem,0.85fr)_minmax(5rem,0.65fr)_5.25rem]'
		);
		expect(body).toContain('contents');
		expect(body).toContain('Of net worth');
		expect(rowNames(body)).toEqual(['ETFs', 'Cash', 'Card']);

		const frozenLarger: Part[] = [
			{ name: 'Liquid', value: '5000', share: '25.0', then: [] },
			{ name: 'Frozen', value: '15000', share: '75.0', then: [] }
		];
		const liqBody = render(Allocation, {
			props: {
				assets,
				held,
				liquidity: frozenLarger,
				liquidityHeld: frozenLarger,
				cash: [],
				cashHeld: [],
				currency: 'EUR',
				mode: 'liquidity'
			}
		}).body;
		expect(rowNames(liqBody)).toEqual(['Frozen', 'Liquid']);

		const unsortedCash: CashPart[] = [
			{ name: 'USD', native: '-500.00', value: '-400.00', share: '-50.0' },
			{ name: 'EUR', native: '300.00', value: '300.00', share: '37.5' },
			{ name: 'CHF', native: '900.00', value: '900.00', share: '112.5' }
		];
		const cashBody = render(Allocation, {
			props: {
				assets,
				held,
				liquidity,
				liquidityHeld: liquidity,
				cash: unsortedCash,
				cashHeld: unsortedCash.slice(1),
				currency: 'CHF',
				mode: 'cash'
			}
		}).body;
		expect(rowNames(cashBody)).toEqual(['CHF', 'EUR', 'USD']);
	});

	it('renders Cash with native primary, conditional converted secondary, zero filtering, and donut for all-positive cash', () => {
		const positiveCash: CashPart[] = [
			{ name: 'EUR', native: '4000.00', value: '4000.00', share: '50.0' },
			{ name: 'USD', native: '4500.00', value: '4000.00', share: '50.0' },
			{ name: 'GBP', native: '0.40', value: '0.45', share: '0.0' }
		];
		const { body } = render(Allocation, {
			props: {
				assets,
				held,
				liquidity,
				liquidityHeld: liquidity,
				cash: positiveCash,
				cashHeld: positiveCash,
				currency: 'EUR',
				mode: 'cash',
				hovered: 'USD'
			}
		});
		// Zero-rounding GBP row filtered out
		expect(body).not.toContain('data-allocation-row="GBP"');
		expect(body).toContain('data-allocation-row="EUR"');
		expect(body).toContain('data-allocation-row="USD"');
		// All-positive cash uses donut (no diverging bar markup)
		expect(body).not.toContain('data-cash-bar=');
		// Native primary (4’500 $) and converted secondary (4’000 €) for USD; EUR not duplicated
		expect(body).toContain('4’500');
		expect(body).toContain('$');
		expect(body).toContain('4’000');
		expect(body).toContain('Of cash');
	});

	it('switches Cash to CashDivergingChart with var(--loss) when any currency is negative and shows empty copy when all filter out', () => {
		const mixedCash: CashPart[] = [
			{ name: 'CHF', native: '1200.00', value: '1200.00', share: '150.0' },
			{ name: 'USD', native: '-500.00', value: '-400.00', share: '-50.0' },
			{ name: 'GBP', native: '-0.40', value: '-0.44', share: '0.0' }
		];
		const mixed = render(Allocation, {
			props: {
				assets,
				held,
				liquidity,
				liquidityHeld: liquidity,
				cash: mixedCash,
				cashHeld: [mixedCash[0]],
				currency: 'CHF',
				mode: 'cash'
			}
		}).body;
		expect(mixed).toContain('data-cash-bar="CHF"');
		expect(mixed).toContain('data-cash-bar="USD"');
		expect(mixed).not.toContain('data-cash-bar="GBP"');
		expect(mixed).toContain('fill="var(--loss)"');
		expect(mixed).toContain('background-color: var(--loss)');
		expect(mixed).toContain('Net cash');

		const empty = render(Allocation, {
			props: {
				assets,
				held,
				liquidity,
				liquidityHeld: liquidity,
				cash: [{ name: 'EUR', native: '0.40', value: '0.40', share: '100.0' }],
				cashHeld: [{ name: 'EUR', native: '0.40', value: '0.40', share: '100.0' }],
				currency: 'EUR',
				mode: 'cash'
			}
		}).body;
		expect(empty).toContain('No cash held.');
	});
});
