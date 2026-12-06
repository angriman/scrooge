import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { CashPart } from '#lib/types.js';
import CashDivergingChart from './CashDivergingChart.svelte';
import { cashDivergingRowLabel, computeDivergingLayout } from './cashDiverging.js';

const slotColor = (part: CashPart) => (part.name === 'CHF' ? 'var(--data-1)' : 'var(--data-2)');

describe('computeDivergingLayout', () => {
	it('positions positive bars right and negative bars left around the shared zero axis', () => {
		const parts: CashPart[] = [
			{ name: 'CHF', native: '1000.00', value: '1000.00', share: '125.0' },
			{ name: 'USD', native: '-250.00', value: '-200.00', share: '-25.0' }
		];
		const layout = computeDivergingLayout(parts, 400, slotColor);
		expect(layout.zeroX).toBeGreaterThan(layout.plotLeft);
		expect(layout.zeroX).toBeLessThan(layout.plotRight);

		const [chf, usd] = layout.bars;
		expect(chf.negative).toBe(false);
		expect(chf.color).toBe('var(--data-1)');
		expect(chf.barX).toBeCloseTo(layout.zeroX);
		expect(chf.barX + chf.barWidth).toBeCloseTo(layout.plotRight);
		expect(chf.label).toBe('1.0k');
		expect(chf.labelAnchor).toBe('start');
		expect(chf.labelX).toBeGreaterThan(chf.barX + chf.barWidth);

		expect(usd.negative).toBe(true);
		expect(usd.color).toBe('var(--loss)');
		expect(usd.barX).toBeCloseTo(layout.plotLeft);
		expect(usd.barX + usd.barWidth).toBeCloseTo(layout.zeroX);
		expect(usd.label).toBe('−250');
		expect(usd.labelAnchor).toBe('end');
		expect(usd.labelX).toBeLessThan(usd.barX);
	});

	it('anchors the zero axis at the right edge when all cash currencies are negative', () => {
		const parts: CashPart[] = [
			{ name: 'EUR', native: '-50.00', value: '-45.00', share: null },
			{ name: 'USD', native: '-200.00', value: '-160.00', share: null }
		];
		const layout = computeDivergingLayout(parts, 360, slotColor);
		expect(layout.zeroX).toBeCloseTo(layout.plotRight);

		const [eur, usd] = layout.bars;
		expect(eur.negative).toBe(true);
		expect(usd.negative).toBe(true);
		expect(eur.color).toBe('var(--loss)');
		expect(usd.color).toBe('var(--loss)');
		expect(eur.barX + eur.barWidth).toBeCloseTo(layout.zeroX);
		expect(usd.barX + usd.barWidth).toBeCloseTo(layout.zeroX);
		expect(usd.barWidth).toBeGreaterThan(eur.barWidth);
		expect(usd.barX).toBeCloseTo(layout.plotLeft);
	});

	it('enforces a minimum 2px bar width for tiny nonzero currencies next to a dominant one', () => {
		const parts: CashPart[] = [
			{ name: 'CHF', native: '100000.00', value: '100000.00', share: '100.0' },
			{ name: 'USD', native: '-1.00', value: '-0.80', share: '0.0' }
		];
		const layout = computeDivergingLayout(parts, 360, slotColor);
		const [, usd] = layout.bars;
		expect(usd.barWidth).toBe(2);
		expect(usd.barX).toBeCloseTo(layout.zeroX - 2);
		expect(usd.label).toBe('−1');
	});
});

describe('cashDivergingRowLabel & CashDivergingChart rendering', () => {
	const mixed: CashPart[] = [
		{ name: 'CHF', native: '1200.00', value: '1200.00', share: '150.0' },
		{ name: 'USD', native: '-500.00', value: '-400.00', share: '-50.0' }
	];

	it('formats accessible row labels with native primary and conditional converted value', () => {
		expect(cashDivergingRowLabel(mixed[0], 'CHF')).toBe('CHF 1’200 Fr., 150.0%');
		expect(cashDivergingRowLabel(mixed[1], 'CHF')).toBe('USD −500 $ (−400 Fr.), −50.0%');
		expect(
			cashDivergingRowLabel({ name: 'EUR', native: '-50.00', value: '-45.00', share: null }, 'EUR')
		).toBe('EUR −50 €');
	});

	it('renders idle Net cash total and switches to native-primary hover readout with dimming', () => {
		const idle = render(CashDivergingChart, {
			props: {
				parts: mixed,
				currency: 'CHF',
				colorOf: slotColor,
				hovered: null,
				onhover: () => {},
				ariaLabel: 'Cash balances by currency: CHF 1’200, USD −500'
			}
		}).body;
		expect(idle).toContain('h-48');
		expect(idle).toContain('overscroll-contain');
		expect(idle).toContain('Net cash');
		expect(idle).toContain('800');
		expect(idle).toContain('data-cash-bar="CHF"');
		expect(idle).toContain('data-cash-bar="USD"');
		expect(idle).toContain('fill="var(--loss)"');

		const hoveredUsd = render(CashDivergingChart, {
			props: {
				parts: mixed,
				currency: 'CHF',
				colorOf: slotColor,
				hovered: 'USD',
				onhover: () => {},
				ariaLabel: 'Cash balances by currency: CHF 1’200, USD −500'
			}
		}).body;
		expect(hoveredUsd).not.toContain('Net cash');
		expect(hoveredUsd).toContain('−500');
		expect(hoveredUsd).toContain('−400');
		expect(hoveredUsd).toContain('text-caption text-ink-muted');
		expect(hoveredUsd).toContain('−50.0%');
		expect(hoveredUsd).toContain('opacity="0.35"');

		const hoveredChf = render(CashDivergingChart, {
			props: {
				parts: mixed,
				currency: 'CHF',
				colorOf: slotColor,
				hovered: 'CHF',
				onhover: () => {},
				ariaLabel: 'Cash balances by currency: CHF 1’200, USD −500'
			}
		}).body;
		// CHF equals display currency CHF, so converted secondary Amount is omitted.
		expect(hoveredChf).toContain('1’200');
		expect(hoveredChf).not.toContain('text-caption text-ink-muted');
	});
});
