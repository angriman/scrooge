import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const source = readFileSync(new URL('./NetWorthCard.svelte', import.meta.url), 'utf8');
const perfSource = readFileSync(
	new URL('./PortfolioPerformanceCard.svelte', import.meta.url),
	'utf8'
);
const chartSource = readFileSync(
	new URL('../charts/NetWorthChart.svelte', import.meta.url),
	'utf8'
);
const perfChartSource = readFileSync(
	new URL('../charts/PerformanceChart.svelte', import.meta.url),
	'utf8'
);
const legendSource = readFileSync(
	new URL('../charts/SeriesLegend.svelte', import.meta.url),
	'utf8'
);
const baselinePickerSource = readFileSync(
	new URL('../investments/BaselinePicker.svelte', import.meta.url),
	'utf8'
);

describe('NetWorthCard layout stability', () => {
	it('places the arrival note in row 3 beside the date on sm: and after moved on mobile', () => {
		expect(source).toContain(
			"[grid-template-areas:'title'_'figure'_'when'_'span'_'moved'_'arrived']"
		);
		expect(source).toContain("sm:[grid-template-areas:'title_span'_'figure_moved'_'when_arrived']");
		expect(source).not.toContain("'when_.'");
	});

	it('renders leftOut in [grid-area:arrived] outside [grid-area:moved]', () => {
		expect(source).toMatch(
			/<Performance[\s\S]*?\[grid-area:moved\][\s\S]*?sm:justify-end[\s\S]*?sm:text-right/
		);
		expect(source).toMatch(
			/\{#if leftOut\}\s*<p[^>]*\[grid-area:arrived\][^>]*sm:text-right[^>]*>/
		);
		expect(source).not.toMatch(/<div[^>]*\[grid-area:moved\]/);
	});

	it('reserves 2-row legend height and aligns the Show all button box with legend pills', () => {
		expect(source).toContain('min-h-17 px-5 pb-3');
		expect(source).not.toContain('min-h-10');
		expect(source).toContain('<SeriesLegend');
		expect(legendSource).toMatch(
			/onclick=\{\(\) => interaction\.reset\(\)\}\s*class="[^"]*\bflex\b[^"]*\bitems-center\b[^"]*"/
		);
	});

	it('tucks the month-ends table and CSV export behind TableButton and TableDialog rather than VIEWS', () => {
		expect(source).not.toContain("value: 'table'");
		expect(source).toContain('<TableButton');
		expect(source).toContain('<TableDialog');
		expect(source).toContain('monthEndsCsv(');
		expect(source).toContain('<MonthEnds');
	});
});

describe('NetWorthChart hover, readout, and slice highlight contracts', () => {
	it('uses bisect-x and a custom non-animated pointer-events-none highlight layer', () => {
		expect(chartSource).toContain("tooltipContext={{ mode: 'bisect-x' }}");
		expect(chartSource).toContain('{#snippet highlight({ context: chart })}');
		expect(chartSource).toContain('<g class="pointer-events-none">');
		expect(chartSource).toContain('data-chart-readout');
		expect(chartSource).toContain('pointer-events-none absolute');
	});

	it('wires interactive slice pinning, Escape/outside dismissal, and keyboard attributes', () => {
		expect(chartSource).toContain('data-chart-slice={interactive ? s.key : undefined}');
		expect(chartSource).toContain("role={interactive ? 'button' : undefined}");
		expect(chartSource).toContain('aria-pressed={interactive ? isPinned : undefined}');
		expect(chartSource).toContain(
			'<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />'
		);
		expect(chartSource).toContain("event.key === 'Escape'");
	});

	it('synchronizes slice hover and pinning with SeriesLegend in both Overview cards', () => {
		expect(source).toContain('bind:pinned={pinnedSlice}');
		expect(source).toContain('bind:activeSlice');
		expect(source).toContain('highlighted={activeSlice}');
		expect(perfSource).toContain('bind:pinned={pinnedSlice}');
		expect(perfSource).toContain('bind:activeSlice');
		expect(perfSource).toContain('highlighted={activeSlice}');
		expect(legendSource).toContain('bg-brand-soft ring-1 ring-brand/40');
		expect(legendSource).toContain('data-highlighted');
	});
});

describe('Overview vertical jump stability and PerformanceChart contracts', () => {
	it('always reserves the [grid-area:arrived] row and groups controls consistently across views', () => {
		expect(source).toContain('aria-hidden="true"');
		expect(source).toContain('lg:contents');
		expect(perfSource).toContain('aria-hidden="true"');
		expect(perfSource).toContain('min-h-17 px-5 pb-3');
		expect(perfSource).toContain("part === 'breakdown'");
		expect(perfSource).toContain("kind: 'line'");
		expect(perfSource).not.toContain('baselines.rebalanceNote');
		expect(baselinePickerSource).toContain('baselines.rebalanceNote');
		expect(legendSource).toContain('max-w-44 truncate');
	});

	it('renders PortfolioPerformanceCard with unstacked PerformanceChart and two-pass total line', () => {
		expect(perfSource).toContain('<PerformanceChart');
		expect(perfSource).not.toContain('<NetWorthChart');
		expect(perfChartSource).toContain('<LineChart');
		expect(perfChartSource).not.toContain('stackDiverging');
		expect(perfChartSource).toContain('stroke-panel stroke-[5]');
		expect(perfChartSource).toContain('stroke-ink stroke-[2.5]');
		expect(perfChartSource).toContain('<Rule y={0}');
		expect(perfChartSource).toContain('y0={() => 0}');
		expect(perfChartSource).toContain('strokeWidth={14}');
		expect(perfChartSource).toContain('data-chart-slice={s.key}');
		expect(perfChartSource).toContain("event.key === 'Escape'");
		expect(perfChartSource).toContain("event.key !== 'Enter' && event.key !== ' '");
	});

	it('constrains tooltip lists to minmax(0,1fr) so long holding names truncate without horizontal overflow', () => {
		expect(perfChartSource).toContain('grid-cols-[minmax(0,1fr)]');
		expect(chartSource).toContain('grid-cols-[minmax(0,1fr)]');
	});
});
