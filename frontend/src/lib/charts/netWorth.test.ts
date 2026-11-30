import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	canHighlightSlices,
	netWorthChartLabel,
	orderHoverReadoutRows,
	placeHoverReadout,
	pruneSliceKey,
	resolveActiveSlice,
	stackEdgeValue,
	togglePinnedSlice,
	type HoverReadoutItem
} from './netWorth.js';

describe('netWorthChartLabel', () => {
	it('names the breakdown and month span in English', () => {
		expect(netWorthChartLabel('Net worth', 'asset', true, '2026-08-01', '2026-11-30')).toBe(
			'Net worth by type, Aug 2026 to Nov 2026'
		);
		expect(
			netWorthChartLabel('Household net worth', 'owner', true, '2025-11-30', '2026-11-30')
		).toBe('Household net worth by person, Nov 2025 to Nov 2026');
		expect(netWorthChartLabel('Net worth', 'liquidity', true, '2026-08-01', '2026-11-30')).toBe(
			'Net worth by liquidity, Aug 2026 to Nov 2026'
		);
	});

	it('omits the breakdown when total or not cut by a lens', () => {
		expect(netWorthChartLabel('Net worth', 'total', true, '2026-08-01', '2026-11-30')).toBe(
			'Net worth, Aug 2026 to Nov 2026'
		);
		expect(netWorthChartLabel('ETFs', 'asset', false, '2026-08-01', '2026-11-30')).toBe(
			'ETFs, Aug 2026 to Nov 2026'
		);
	});

	it('uses exact days for a same-month span, a single day, or no dates', () => {
		expect(netWorthChartLabel('Net worth', 'asset', true, '2026-11-01', '2026-11-25')).toBe(
			'Net worth by type, 1 Nov 2026 to 25 Nov 2026'
		);
		expect(netWorthChartLabel('Net worth', 'asset', true, '2026-11-25', '2026-11-25')).toBe(
			'Net worth by type, 25 Nov 2026'
		);
		expect(netWorthChartLabel('Net worth', 'asset', true, null, null)).toBe('Net worth by type');
	});

	it('localizes breakdown and spans in Italian', () => {
		setLanguage('it');
		try {
			expect(
				netWorthChartLabel('Patrimonio netto', 'asset', true, '2026-08-01', '2026-11-30')
			).toBe('Patrimonio netto per tipo, da Ago 2026 a Nov 2026');
			expect(
				netWorthChartLabel('Patrimonio netto familiare', 'owner', true, '2026-08-01', '2026-11-30')
			).toBe('Patrimonio netto familiare per persona, da Ago 2026 a Nov 2026');
			expect(
				netWorthChartLabel('Patrimonio netto', 'liquidity', true, '2026-11-01', '2026-11-25')
			).toBe('Patrimonio netto per liquidità, dal 1 Nov 2026 al 25 Nov 2026');
			expect(
				netWorthChartLabel('Patrimonio netto', 'asset', true, '2026-11-25', '2026-11-25')
			).toBe('Patrimonio netto per tipo, 25 Nov 2026');
		} finally {
			setLanguage('en');
		}
	});
});

describe('stackEdgeValue', () => {
	it('picks the outer edge for positive and negative stackDiverging spans', () => {
		expect(stackEdgeValue([0, 9100], 9100)).toBe(9100);
		expect(stackEdgeValue([9100, 25900], 16800)).toBe(25900);
		expect(stackEdgeValue([-1400, 0], -1400)).toBe(-1400);
		expect(stackEdgeValue([-2200, -1400], -800)).toBe(-2200);
		expect(stackEdgeValue([0, 0], 0)).toBe(0);
		expect(stackEdgeValue(null, 500)).toBe(500);
	});
});

describe('orderHoverReadoutRows', () => {
	const makeItem = (key: string, numericValue: number, plotY: number): HoverReadoutItem => ({
		key,
		label: key,
		color: 'var(--data-1)',
		rawValue: String(numericValue),
		numericValue,
		plotY
	});

	it('orders visible slices top-to-bottom by plotted Y coordinate', () => {
		const items = [
			makeItem('Cash', 9100, 170),
			makeItem('Bills', 16800, 82),
			makeItem('Pillar 3a', 1600, 74),
			makeItem('ETFs', 1500, 66),
			makeItem('Stocks', 1900, 56),
			makeItem('Card', -1400, 212)
		];
		const ordered = orderHoverReadoutRows(items);
		expect(ordered.hiddenCount).toBe(0);
		expect(ordered.rows.map((r) => r.key)).toEqual([
			'Stocks',
			'ETFs',
			'Pillar 3a',
			'Bills',
			'Cash',
			'Card'
		]);
	});

	it('caps readout rows at 7 by magnitude while always retaining the active slice', () => {
		const items = Array.from({ length: 10 }, (_, idx) =>
			makeItem(`S${idx + 1}`, (idx + 1) * 100 * (idx === 0 ? -1 : 1), 200 - idx * 15)
		);
		// S1 has smallest magnitude (100), S10 largest (1000). Pinning S1 keeps it in the top 7.
		const ordered = orderHoverReadoutRows(items, 'S1');
		expect(ordered.rows).toHaveLength(7);
		expect(ordered.hiddenCount).toBe(3);
		expect(ordered.rows.map((r) => r.key)).toContain('S1');
		// Still sorted top-to-bottom by plotY ascending.
		const ys = ordered.rows.map((r) => r.plotY);
		expect(ys).toEqual([...ys].sort((a, b) => a - b));
	});
});

describe('placeHoverReadout', () => {
	const bounds = {
		plotLeft: 28,
		plotRight: 800,
		plotTop: 8,
		plotBottom: 280
	};

	it('anchors to the right of the vertical line when there is room', () => {
		const placed = placeHoverReadout({
			...bounds,
			anchorX: 300,
			anchorY: 120,
			width: 170,
			height: 120
		});
		expect(placed.side).toBe('right');
		expect(placed.left).toBe(312);
		expect(placed.top).toBe(60);
	});

	it('flips to the left before reaching the right Y-axis edge', () => {
		const placed = placeHoverReadout({
			...bounds,
			anchorX: 720,
			anchorY: 120,
			width: 170,
			height: 120
		});
		expect(placed.side).toBe('left');
		expect(placed.left).toBe(538);
	});

	it('clamps vertically inside top and bottom plot bounds', () => {
		const topClamped = placeHoverReadout({
			...bounds,
			anchorX: 300,
			anchorY: 10,
			width: 170,
			height: 140
		});
		expect(topClamped.top).toBe(8);

		const bottomClamped = placeHoverReadout({
			...bounds,
			anchorX: 300,
			anchorY: 270,
			width: 170,
			height: 140
		});
		expect(bottomClamped.top).toBe(140);
	});

	it('uses blank left container margin on narrow viewports to avoid overlapping the highlight line', () => {
		const narrow = placeHoverReadout({
			plotLeft: 28,
			plotRight: 265,
			plotTop: 8,
			plotBottom: 220,
			containerLeft: 4,
			anchorX: 158,
			anchorY: 100,
			width: 138,
			height: 120
		});
		expect(narrow.side).toBe('left');
		expect(narrow.left).toBe(8);
		expect(narrow.left + 138).toBeLessThanOrEqual(158 - 12);
	});

	it('falls back cleanly inside narrow mobile plot bounds', () => {
		const narrow = placeHoverReadout({
			plotLeft: 28,
			plotRight: 310,
			plotTop: 8,
			plotBottom: 220,
			anchorX: 165,
			anchorY: 100,
			width: 168,
			height: 120
		});
		expect(narrow.left).toBeGreaterThanOrEqual(28);
		expect(narrow.left + 168).toBeLessThanOrEqual(310);
	});
});

describe('slice highlight and pin state helpers', () => {
	const visible = ['Cash', 'Bills', 'ETFs'];

	it('disables slice highlighting when fewer than two slices are visible', () => {
		expect(canHighlightSlices([])).toBe(false);
		expect(canHighlightSlices(['Cash'])).toBe(false);
		expect(canHighlightSlices(['Cash', 'Bills'])).toBe(true);
		expect(resolveActiveSlice(['Cash'], 'Cash', 'Cash', 'Cash')).toBeNull();
		expect(togglePinnedSlice(['Cash'], null, 'Cash')).toBeNull();
	});

	it('gives pinned slice precedence over hovered and keyboard-focused slices', () => {
		expect(resolveActiveSlice(visible, 'Bills', 'Cash', 'ETFs')).toBe('Bills');
		expect(resolveActiveSlice(visible, null, 'Cash', 'ETFs')).toBe('Cash');
		expect(resolveActiveSlice(visible, null, null, 'ETFs')).toBe('ETFs');
		expect(resolveActiveSlice(visible, 'Hidden', 'Cash', null)).toBe('Cash');
	});

	it('toggles, switches, and prunes pinned slice keys cleanly', () => {
		expect(togglePinnedSlice(visible, null, 'Bills')).toBe('Bills');
		expect(togglePinnedSlice(visible, 'Bills', 'Bills')).toBeNull();
		expect(togglePinnedSlice(visible, 'Bills', 'ETFs')).toBe('ETFs');
		expect(togglePinnedSlice(visible, 'Bills', 'Missing')).toBeNull();
		expect(pruneSliceKey(visible, 'Bills')).toBe('Bills');
		expect(pruneSliceKey(['Cash', 'ETFs'], 'Bills')).toBeNull();
		expect(pruneSliceKey(['Bills'], 'Bills')).toBeNull();
	});
});
