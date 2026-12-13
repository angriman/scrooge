import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import {
	CHART_HEIGHT,
	DEFAULT_CHART_WIDTH,
	chartGeometry,
	chartPointIndexAt,
	detailParams,
	holdingTransactionsParams,
	resolveChartWidth
} from './detail.js';

describe('detailParams and holdingTransactionsParams', () => {
	const holding = { symbol: 'ACME', currency: 'USD', asset: 'Stocks' };

	it('builds /api/holdings/detail params with optional owner and limit', () => {
		expect(detailParams(holding, 'CHF', null).toString()).toBe(
			'symbol=ACME&currency=CHF&instrument_currency=USD&asset=Stocks'
		);
		expect(detailParams(holding, 'EUR', 'Lukas', 10).toString()).toBe(
			'symbol=ACME&currency=EUR&instrument_currency=USD&asset=Stocks&owner=Lukas&limit=10'
		);
	});

	it('builds /transactions drill-down params for the holding', () => {
		expect(holdingTransactionsParams(holding, null).toString()).toBe('text=ACME');
		expect(holdingTransactionsParams(holding, 'Anna').toString()).toBe('owner=Anna&text=ACME');
	});
});

describe('resolveChartWidth', () => {
	it('falls back to DEFAULT_CHART_WIDTH for unmeasured or invalid widths', () => {
		expect(DEFAULT_CHART_WIDTH).toBe(420);
		expect(resolveChartWidth(0)).toBe(DEFAULT_CHART_WIDTH);
		expect(resolveChartWidth(-120)).toBe(DEFAULT_CHART_WIDTH);
		expect(resolveChartWidth(Number.NaN)).toBe(DEFAULT_CHART_WIDTH);
		expect(resolveChartWidth(Number.POSITIVE_INFINITY)).toBe(DEFAULT_CHART_WIDTH);
	});

	it('clamps narrow viewports and rounds fractional client widths', () => {
		expect(resolveChartWidth(80)).toBe(160);
		expect(resolveChartWidth(159.4)).toBe(160);
		expect(resolveChartWidth(535.4)).toBe(535);
		expect(resolveChartWidth(350.6)).toBe(351);
	});
});

describe('chartGeometry', () => {
	it('returns null for an empty series', () => {
		expect(chartGeometry([], 400, CHART_HEIGHT)).toBeNull();
	});

	it('centers a single-day holding without NaN coordinates', () => {
		const geom = chartGeometry([{ day: '2026-09-30', value: '500.00' }], 536, CHART_HEIGHT);
		expect(geom).not.toBeNull();
		expect(geom!.points).toHaveLength(1);
		expect(geom!.points[0].x).toBe(268);
		expect(geom!.points[0].y).toBe(56);
		expect(geom!.baselineY).toBe(102);
		expect(geom!.areaPath).toBe('');
	});

	it('handles a flat series without dividing by zero', () => {
		const geom = chartGeometry(
			[
				{ day: '2026-09-01', value: '100.00' },
				{ day: '2026-09-15', value: '100.00' },
				{ day: '2026-09-30', value: '100.00' }
			],
			400,
			CHART_HEIGHT
		);
		expect(geom).not.toBeNull();
		expect(geom!.points.every((p) => p.y === geom!.points[0].y && Number.isFinite(p.y))).toBe(true);
		expect(geom!.linePath).toMatch(/^M.*L.*L/);
		expect(geom!.areaPath).toMatch(/Z$/);
	});

	it('scales varying points monotonically across dynamic desktop and mobile widths', () => {
		const series = [
			{ day: '2026-09-01', value: '100.00' },
			{ day: '2026-09-15', value: '200.00' },
			{ day: '2026-09-30', value: '150.00' }
		];
		const desktop = chartGeometry(series, 536, CHART_HEIGHT)!;
		expect(desktop.min).toBe('100.00');
		expect(desktop.max).toBe('200.00');
		expect(desktop.baselineY).toBe(102);
		expect(desktop.points[0].x).toBe(6);
		expect(desktop.points[2].x).toBe(530);
		// Higher value has smaller SVG y coordinate.
		expect(desktop.points[1].y).toBeLessThan(desktop.points[0].y);
		expect(desktop.points[2].y).toBeGreaterThan(desktop.points[1].y);
		expect(desktop.points[2].y).toBeLessThan(desktop.points[0].y);

		// Resizing from desktop to mobile rescales all points across [6, width - 6].
		const mobile = chartGeometry(series, 350, CHART_HEIGHT)!;
		expect(mobile.points[0].x).toBe(6);
		expect(mobile.points[1].x).toBe(175);
		expect(mobile.points[2].x).toBe(344);
	});
});

describe('chartPointIndexAt', () => {
	const series = Array.from({ length: 11 }, (_, i) => ({
		day: `2026-09-${String(i + 1).padStart(2, '0')}`,
		value: `${100 + i * 10}.00`
	}));

	it('aligns pointer offsets with exact points across desktop and mobile widths', () => {
		for (const width of [536, 350]) {
			const geom = chartGeometry(series, width, CHART_HEIGHT)!;
			expect(chartPointIndexAt(geom.points, 6, width, width)).toBe(0);
			expect(chartPointIndexAt(geom.points, width / 2, width, width)).toBe(5);
			expect(chartPointIndexAt(geom.points, width - 6, width, width)).toBe(10);
			for (let i = 0; i < geom.points.length; i++) {
				expect(chartPointIndexAt(geom.points, geom.points[i].x, width, width)).toBe(i);
			}
		}
	});

	it('handles subpixel bounding rects and out-of-range pointer offsets', () => {
		const chartWidth = resolveChartWidth(535.4);
		const geom = chartGeometry(series, chartWidth, CHART_HEIGHT)!;
		expect(chartPointIndexAt(geom.points, 535.4 - 6, 535.4, chartWidth)).toBe(10);
		expect(chartPointIndexAt(geom.points, -20, 535.4, chartWidth)).toBe(0);
		expect(chartPointIndexAt(geom.points, 600, 535.4, chartWidth)).toBe(10);
	});

	it('returns null when points are empty or inputs are invalid', () => {
		const geom = chartGeometry(series, 536, CHART_HEIGHT)!;
		expect(chartPointIndexAt([], 100, 536, 536)).toBeNull();
		expect(chartPointIndexAt(geom.points, 100, 0, 536)).toBeNull();
		expect(chartPointIndexAt(geom.points, 100, -10, 536)).toBeNull();
		expect(chartPointIndexAt(geom.points, 100, 536, 0)).toBeNull();
		expect(chartPointIndexAt(geom.points, Number.NaN, 536, 536)).toBeNull();
		expect(chartPointIndexAt(geom.points, 100, Number.POSITIVE_INFINITY, 536)).toBeNull();
	});
});

describe('HoldingDetails chart contract', () => {
	it('sizes SVG dynamically to match h-28 container width and keeps hover/keyboard contracts', () => {
		const source = readFileSync(new URL('./HoldingDetails.svelte', import.meta.url), 'utf8');
		expect(CHART_HEIGHT).toBe(112);
		expect(source).toContain('bind:clientWidth={svgWidth}');
		expect(source).toContain('viewBox="0 0 {chartWidth} {CHART_HEIGHT}"');
		expect(source).toContain('h-28 w-full');
		expect(source).toContain('chartPointIndexAt(');
		expect(source).toContain('onpointercancel={() => (hovered = null)}');
		expect(source).toContain('resolveScrubIndex(');
		expect(source).toContain('stroke="var(--surface-panel)"');
		// All three horizontal guide lines span [6, chartWidth - 6] with no hardcoded viewBox width.
		expect(source.match(/x2=\{chartWidth - 6\}/g)).toHaveLength(3);
		expect(source).not.toContain('CHART_W');
		expect(source).not.toContain('CHART_H =');
	});
});
