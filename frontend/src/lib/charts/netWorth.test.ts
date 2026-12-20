import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	bringToFront,
	canHighlightSlices,
	divergingSeriesPaths,
	netWorthChartLabel,
	orderHoverReadoutRows,
	placeHoverReadout,
	pruneSliceKey,
	resolveActiveSlice,
	stackedYDomain,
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

describe('stackedYDomain', () => {
	it('keeps auto-scaling for unsigned Net Worth without overlays unless all values are zero', () => {
		expect(
			stackedYDomain({
				line: [100, 200],
				total: [100, 200],
				parts: [{ values: [40, 80] }, { values: [60, 120] }],
				hasParts: true,
				includeZero: false,
				firstIndex: 0,
				lastIndex: 1
			})
		).toBeUndefined();

		expect(
			stackedYDomain({
				line: [0, 0],
				total: [0, 0],
				parts: [{ values: [0, 0] }],
				hasParts: true,
				includeZero: false,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-1, 1]);

		expect(
			stackedYDomain({
				line: [0, 0],
				total: [0, 0],
				parts: [],
				hasParts: false,
				includeZero: false,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-1, 1]);
	});

	it('includes 0 with symmetric padding for all-positive and all-negative series when includeZero is true', () => {
		expect(
			stackedYDomain({
				line: [100, 200],
				total: [100, 200],
				parts: [{ values: [100, 200] }],
				hasParts: true,
				includeZero: true,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-10, 210]);

		expect(
			stackedYDomain({
				line: [-100, -200],
				total: [-100, -200],
				parts: [{ values: [-100, -200] }],
				hasParts: true,
				includeZero: true,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-210, 10]);
	});

	it('stacks positives and negatives independently and widens for benchmark overlays', () => {
		expect(
			stackedYDomain({
				line: [25, 10],
				total: [25, 10],
				parts: [{ values: [50, 40] }, { values: [25, 30] }, { values: [-50, -60] }],
				hasParts: true,
				includeZero: true,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-66.75, 81.75]);

		expect(
			stackedYDomain({
				line: [10, 20],
				total: [10, 20],
				parts: [{ values: [10, 20] }],
				hasParts: true,
				overlays: [{ numbers: [-40, 160] }],
				includeZero: true,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-50, 170]);

		expect(
			stackedYDomain({
				line: [10, 20],
				total: [10, 20],
				parts: [{ values: [10, 20] }],
				hasParts: true,
				overlays: [{ numbers: [5, 15] }],
				includeZero: false,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([0, 21]);
	});

	it('handles Total mode, hidden-all parts, non-finite values, and index windowing', () => {
		expect(
			stackedYDomain({
				line: [50, 100],
				total: [50, 100],
				parts: [],
				hasParts: false,
				overlays: [{ numbers: [-20, 40] }],
				includeZero: true,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-26, 106]);

		expect(
			stackedYDomain({
				line: [0, 0],
				total: [500, 900],
				parts: [],
				hasParts: true,
				includeZero: true,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-1, 1]);

		expect(
			stackedYDomain({
				line: [0, 0],
				total: [500, 900],
				parts: [],
				hasParts: true,
				includeZero: false,
				firstIndex: 0,
				lastIndex: 1
			})
		).toBeUndefined();

		expect(
			stackedYDomain({
				line: [Number.NaN, 100],
				total: [Number.NaN, 100],
				parts: [{ values: [Number.POSITIVE_INFINITY, 100] }],
				hasParts: true,
				overlays: [{ numbers: [Number.NaN, -100] }],
				includeZero: true,
				firstIndex: 0,
				lastIndex: 1
			})
		).toEqual([-110, 110]);

		expect(
			stackedYDomain({
				line: [1000, 10, 20, -1000],
				total: [1000, 10, 20, -1000],
				parts: [{ values: [1000, 10, 20, -1000] }],
				hasParts: true,
				includeZero: true,
				firstIndex: 1,
				lastIndex: 2
			})
		).toEqual([-1, 21]);

		expect(
			stackedYDomain({
				line: [],
				total: [],
				parts: [],
				hasParts: false,
				includeZero: true,
				firstIndex: 0,
				lastIndex: 0
			})
		).toBeUndefined();

		expect(
			stackedYDomain({
				line: [10, 20],
				total: [10, 20],
				parts: [{ values: [10, 20] }],
				hasParts: true,
				includeZero: true,
				firstIndex: 2,
				lastIndex: 1
			})
		).toBeUndefined();
	});
});

describe('orderHoverReadoutRows', () => {
	const makeItem = (
		key: string,
		numericValue: number,
		plotY: number,
		note?: string
	): HoverReadoutItem => ({
		key,
		label: key,
		color: 'var(--data-1)',
		rawValue: String(numericValue),
		note,
		numericValue,
		plotY
	});

	it('orders visible slices top-to-bottom by plotted Y coordinate and preserves notes', () => {
		const items = [
			makeItem('Cash', 9100, 170, '+1.2 pp'),
			makeItem('Bills', 16800, 82),
			makeItem('Pillar 3a', 1600, 74),
			makeItem('ETFs', 1500, 66, '+3.4 pp'),
			makeItem('Stocks', 1900, 56),
			makeItem('Card', -1400, 212, '−0.4 pp')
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
		expect(ordered.rows.map((r) => r.note)).toEqual([
			undefined,
			'+3.4 pp',
			undefined,
			undefined,
			'+1.2 pp',
			'−0.4 pp'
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

describe('divergingSeriesPaths', () => {
	// Simple linear scale: y = 100 - value (so 0 -> 100, +10 -> 90, -10 -> 110).
	const yOf = (value: number) => 100 - value;

	it('anchors zero points to their stack baseline so mid-series activations never drop to zero', () => {
		const xs = [0, 10, 20, 30];
		const paths = divergingSeriesPaths(
			xs,
			[
				{ key: 'Cash', values: [0, 20, 20, 20] },
				{ key: 'Stocks', values: [0, 0, 10, 15] }
			],
			yOf
		);

		const stocks = paths.get('Stocks')!;
		// On day 1 (x=10), Stocks is 0 but sits on top of Cash=20 (y=80), never y=100 (0).
		expect(stocks.area).toBe('M10,80L20,70L30,65L30,80L20,80L10,80Z');
		// Outer-edge separator tracks y1 (top of positive stack): 80 -> 70 -> 65.
		expect(stocks.line).toBe('M10,80L20,70L30,65');
		expect(stocks.line).not.toContain(',100');
	});

	it('splits positive and negative sign crossings into disjoint subpaths without crossing y = 0', () => {
		const xs = [0, 10, 20, 30];
		const paths = divergingSeriesPaths(
			xs,
			[
				{ key: 'Bills', values: [50, 50, 50, 50] },
				{ key: 'Options', values: [10, 10, -5, -8] }
			],
			yOf
		);

		const options = paths.get('Options')!;
		// Positive layer: days 0..1 pinned down to Bills=50 (y=50) at day 2.
		// Negative layer: days 2..3 pinned up to 0 (y=100) at day 1.
		// Two separate M...Z polygons and two separate M... outer-edge lines (y1 for +, y0 for -).
		expect(options.area.match(/M/g)).toHaveLength(2);
		expect(options.area).toBe(
			'M0,40L10,40L20,50L20,50L10,50L0,50ZM10,100L20,100L30,100L30,108L20,105L10,100Z'
		);
		expect(options.line).toBe('M0,40L10,40L20,50M10,100L20,105L30,108');
	});

	it('handles a 1-day negative dip cleanly on both sides of zero without vertical seams', () => {
		const xs = [0, 10, 20];
		const paths = divergingSeriesPaths(
			xs,
			[
				{ key: 'Cash', values: [20, -5, 10] },
				{ key: 'Bills', values: [30, 30, 30] }
			],
			yOf
		);

		const cash = paths.get('Cash')!;
		// Positive layer has two runs (day 0 pinched to day 1; day 2 pinched from day 1).
		// Negative layer has a 1-day dip on day 1 pinched between days 0 and 2.
		expect(cash.area).toBe(
			'M0,80L10,100L10,100L0,100ZM10,100L20,90L20,100L10,100ZM0,100L10,100L20,100L20,100L10,105L0,100Z'
		);
		expect(cash.line).toBe('M0,80L10,100M10,100L20,90M0,100L10,105L20,100');
	});

	it('returns empty paths for all-zero series, fewer than two days, or non-finite coordinates', () => {
		const zeroOnly = divergingSeriesPaths([0, 10, 20], [{ key: 'Empty', values: [0, 0, 0] }], yOf);
		expect(zeroOnly.get('Empty')).toEqual({ area: '', line: '' });

		const singleDay = divergingSeriesPaths([0], [{ key: 'Cash', values: [100] }], yOf);
		expect(singleDay.get('Cash')).toEqual({ area: '', line: '' });

		const nonFinite = divergingSeriesPaths(
			[0, Number.NaN],
			[{ key: 'Cash', values: [10, 20] }],
			yOf
		);
		expect(nonFinite.get('Cash')).toEqual({ area: '', line: '' });
	});
});

describe('bringToFront', () => {
	const items = [{ key: 'a' }, { key: 'b' }, { key: 'c' }] as const;

	it('returns the original array untouched when activeKey is null or absent', () => {
		expect(bringToFront(items, (item) => item.key, null)).toBe(items);
		expect(bringToFront(items, (item) => item.key, 'missing')).toBe(items);
		const empty: readonly { key: string }[] = [];
		expect(bringToFront(empty, (item) => item.key, 'a')).toBe(empty);
	});

	it('moves matching items to the end while preserving relative order of the rest', () => {
		expect(bringToFront(items, (item) => item.key, 'a').map((item) => item.key)).toEqual([
			'b',
			'c',
			'a'
		]);
		expect(bringToFront(items, (item) => item.key, 'b').map((item) => item.key)).toEqual([
			'a',
			'c',
			'b'
		]);
		expect(bringToFront(items, (item) => item.key, 'c').map((item) => item.key)).toEqual([
			'a',
			'b',
			'c'
		]);
	});
});
