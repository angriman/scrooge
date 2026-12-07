<!--
@component
Section 2 of Cash Flow Compare: open-canvas multi-year pace & monthly comparison chart.
Supports Saved | Spent | Income metrics, Cumulative | Monthly modes, pointer & keyboard scrubbing
with an `aria-live="polite"` status announcement comparing every visible year at that month plus
the focus-vs-baseline delta, and a hairline-divided `SeriesLegend` for toggling/isolating years.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import SeriesLegend, { type SeriesLegendItem } from '#lib/charts/SeriesLegend.svelte';
	import { placeHoverReadout, resolveScrubIndex } from '#lib/charts/netWorth.js';
	import { pruneHidden } from '#lib/charts/seriesFilter.js';
	import { shortMonth } from '#lib/format/date.js';
	import {
		currencySymbol,
		money,
		short,
		shortTick,
		signed,
		signedPercent
	} from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowCompareReport } from '#lib/types.js';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		buildCompareChartModel,
		compareDelta,
		compareMonthHeading,
		displayAmount,
		type CompareChartMode,
		type CompareChartSeries,
		type CompareMetric
	} from './compare.js';

	interface Props {
		report: CashFlowCompareReport;
		focusYear: number | null;
		baselineYear: number | null;
		yearColors: ReadonlyMap<number, string>;
		class?: string;
	}

	let { report, focusYear, baselineYear, yearColors, class: className }: Props = $props();

	let metric = $state<CompareMetric>('saved');
	let mode = $state<CompareChartMode>('cumulative');
	let hidden = $state<ReadonlySet<string>>(new Set());
	let hoveredLegend = $state<string | null>(null);
	let pointerMonthIdx = $state<number | null>(null);
	let scrubbedIdx = $state<number | null>(null);

	let chartWidth = $state(640);
	let readoutWidth = $state(210);
	let readoutHeight = $state(120);

	const HEIGHT = 248;
	const TOP = 12;
	const BOTTOM = 26;
	const LEFT = 10;
	const RIGHT = 56;
	const PLOT_H = HEIGHT - TOP - BOTTOM;

	const yearKeys = $derived(report.years.map((y) => String(y.year)));
	$effect.pre(() => {
		const current = untrack(() => hidden);
		const next = pruneHidden(yearKeys, current);
		if (next !== current) hidden = next;
	});
	$effect.pre(() => {
		void report;
		pointerMonthIdx = null;
		scrubbedIdx = null;
	});

	const model = $derived(
		buildCompareChartModel(report.years, metric, mode, yearColors, focusYear, baselineYear, hidden)
	);
	const visibleSeries = $derived(model.series.filter((s) => !hidden.has(s.key)));
	const plotWidth = $derived(Math.max(80, chartWidth - LEFT - RIGHT));
	const monthCount = $derived(model.months.length);

	function xForMonth(index: number): number {
		if (monthCount <= 1) return LEFT + plotWidth / 2;
		if (mode === 'monthly') {
			const step = plotWidth / monthCount;
			return LEFT + step * index + step / 2;
		}
		return LEFT + (plotWidth * index) / (monthCount - 1);
	}

	function yForValue(value: number): number {
		const span = model.yMax - model.yMin;
		if (span <= 0) return TOP + PLOT_H / 2;
		return TOP + ((model.yMax - value) / span) * PLOT_H;
	}

	const zeroY = $derived(yForValue(0));
	const hasNegative = $derived(model.yMin < 0);

	function linePath(series: CompareChartSeries): string {
		let d = '';
		let open = false;
		for (let i = 0; i < series.values.length; i += 1) {
			const v = series.values[i];
			if (v === null) {
				open = false;
				continue;
			}
			const x = Math.round(xForMonth(i) * 100) / 100;
			const y = Math.round(yForValue(v) * 100) / 100;
			d += `${open ? 'L' : 'M'}${x},${y}`;
			open = true;
		}
		return d;
	}

	function lastDefinedIndex(series: CompareChartSeries): number {
		for (let i = series.values.length - 1; i >= 0; i -= 1) {
			if (series.values[i] !== null) return i;
		}
		return -1;
	}

	const orderedLines = $derived(
		[...visibleSeries].sort((a, b) => {
			if (a.key === hoveredLegend) return 1;
			if (b.key === hoveredLegend) return -1;
			if (a.isFocus) return 1;
			if (b.isFocus) return -1;
			return a.year - b.year;
		})
	);

	// Grouped bar layout in Monthly mode.
	const barLayout = $derived.by(() => {
		const count = Math.max(1, visibleSeries.length);
		const slotStep = monthCount > 0 ? plotWidth / monthCount : plotWidth;
		const groupWidth = Math.min(slotStep * 0.72, count * 22);
		const gap = count > 1 ? Math.min(3, groupWidth * 0.08) : 0;
		const barWidth = Math.max(3, (groupWidth - gap * (count - 1)) / count);
		return { slotStep, groupWidth, gap, barWidth };
	});

	const activeIndex = $derived(pointerMonthIdx ?? scrubbedIdx);
	const unit = $derived(currencySymbol(report.currency));
	const metricLabel = $derived(
		metric === 'saved'
			? t('cashflow.saved')
			: metric === 'spent'
				? t('cashflow.spent')
				: t('cashflow.moneyIn')
	);
	const modeLabel = $derived(
		mode === 'cumulative' ? t('cashflow.compareChartCumulative') : t('cashflow.compareChartMonthly')
	);
	const favorable = $derived<'up' | 'down'>(metric === 'spent' ? 'down' : 'up');

	const readout = $derived.by(() => {
		if (activeIndex === null || activeIndex < 0 || activeIndex >= monthCount) return null;
		const monthNumber = model.months[activeIndex];
		const rows = [...visibleSeries]
			.sort((a, b) => b.year - a.year)
			.map((s) => ({
				year: s.year,
				key: s.key,
				color: s.color,
				isFocus: s.isFocus,
				raw: s.rawValues[activeIndex],
				val: s.values[activeIndex]
			}))
			.filter((row) => row.raw !== null && row.val !== null);

		const focusRow = rows.find((r) => r.year === focusYear);
		const baseRow = rows.find((r) => r.year === baselineYear);
		const delta =
			focusRow?.raw && baseRow?.raw ? compareDelta(focusRow.raw, baseRow.raw, favorable) : null;

		const anchorX = xForMonth(activeIndex);
		const dotYs = rows.map((r) => yForValue(r.val!));
		const anchorY = dotYs.length ? (Math.min(...dotYs) + Math.max(...dotYs)) / 2 : TOP + PLOT_H / 2;

		const placement = placeHoverReadout({
			anchorX,
			anchorY,
			width: readoutWidth || 210,
			height: readoutHeight || 120,
			plotLeft: LEFT,
			plotRight: LEFT + plotWidth,
			plotTop: 4,
			plotBottom: HEIGHT - 4,
			containerLeft: 4
		});

		return {
			index: activeIndex,
			monthNumber,
			heading: compareMonthHeading(monthNumber, mode),
			anchorX,
			rows,
			delta,
			placement
		};
	});

	const liveAnnouncement = $derived.by(() => {
		if (!readout) return '';
		const parts = readout.rows.map((r) => `${r.year}: ${money(r.raw!, 0)} ${unit}`);
		if (readout.delta && focusYear !== null && baselineYear !== null) {
			const rounded = money(readout.delta.delta, 0);
			const amtText = rounded === '0' ? `0 ${unit}` : `${signed(readout.delta.delta, 0)} ${unit}`;
			const pctText =
				readout.delta.pct !== null
					? ` (${readout.delta.pct === '0' ? '0%' : signedPercent(readout.delta.pct, 0)})`
					: '';
			parts.push(`${focusYear} vs ${baselineYear}: ${amtText}${pctText}`);
		}
		return `${readout.heading}. ${parts.join(', ')}.`;
	});

	const yearByNum = $derived(new Map(report.years.map((y) => [y.year, y])));
	const legendItems = $derived<SeriesLegendItem[]>(
		[...model.series].reverse().map((s) => {
			const endIdx = lastDefinedIndex(s);
			const endRaw = endIdx >= 0 ? s.rawValues[endIdx] : null;
			const yearInfo = yearByNum.get(s.year);
			let value: string | undefined;
			if (mode === 'monthly' && yearInfo) {
				const totalRaw =
					metric === 'income'
						? yearInfo.totals.income
						: metric === 'spent'
							? yearInfo.totals.spent
							: yearInfo.totals.saved;
				const avg = displayAmount(totalRaw, yearInfo.months, 'monthly');
				value = `${short(avg)} ${unit} ${t('cashflow.recurringPerMonth')}`;
			} else if (endRaw !== null) {
				value = `${short(endRaw)} ${unit}`;
			}
			return {
				key: s.key,
				label: String(s.year),
				color: s.color,
				kind: mode === 'cumulative' ? 'line' : 'swatch',
				value
			};
		})
	);

	const metricOptions = $derived([
		{ value: 'saved' as const, label: t('cashflow.saved') },
		{ value: 'spent' as const, label: t('cashflow.spent') },
		{ value: 'income' as const, label: t('cashflow.moneyIn') }
	]);

	const modeOptions = $derived([
		{ value: 'cumulative' as const, label: t('cashflow.compareChartCumulative') },
		{ value: 'monthly' as const, label: t('cashflow.compareChartMonthly') }
	]);

	function monthIndexFromPointer(event: PointerEvent): number | null {
		const target = event.currentTarget;
		if (!(target instanceof Element) || monthCount === 0) return null;
		const rect = target.getBoundingClientRect();
		const relX = event.clientX - rect.left - LEFT;
		if (monthCount === 1) return 0;
		const ratio = Math.max(0, Math.min(1, relX / Math.max(1, plotWidth)));
		return mode === 'monthly'
			? Math.min(monthCount - 1, Math.floor(ratio * monthCount))
			: Math.round(ratio * (monthCount - 1));
	}

	function handlePointerMove(event: PointerEvent) {
		if (event.pointerType === 'touch') return;
		scrubbedIdx = null;
		pointerMonthIdx = monthIndexFromPointer(event);
	}

	function handlePointerDown(event: PointerEvent) {
		const idx = monthIndexFromPointer(event);
		if (idx !== null) {
			scrubbedIdx = null;
			pointerMonthIdx = idx;
		}
	}

	function handlePointerLeave() {
		pointerMonthIdx = null;
	}

	function handleScrubKeydown(event: KeyboardEvent) {
		if (monthCount === 0) return;
		const next = resolveScrubIndex(event.key, scrubbedIdx, monthCount);
		if (next === undefined) return;
		event.preventDefault();
		pointerMonthIdx = null;
		scrubbedIdx = next;
	}

	function strokeWidthFor(series: CompareChartSeries): number {
		if (hoveredLegend === series.key) return 3;
		if (series.isFocus) return 2.5;
		if (series.isBaseline) return 2;
		return 1.5;
	}

	function opacityFor(series: CompareChartSeries): number {
		if (hoveredLegend !== null) return hoveredLegend === series.key ? 1 : 0.25;
		if (series.isFocus) return 1;
		if (series.isBaseline) return 0.9;
		return 0.65;
	}
</script>

<Panel title={t('cashflow.compareChartTitle')} class={className}>
	{#snippet actions()}
		<Segmented
			label={t('cashflow.compareChartMetricAria')}
			value={metric}
			options={metricOptions}
			onchange={(next) => (metric = next)}
		/>
		<Segmented
			label={t('cashflow.compareChartModeAria')}
			value={mode}
			options={modeOptions}
			onchange={(next) => (mode = next)}
		/>
	{/snippet}

	<div bind:clientWidth={chartWidth}>
		<span class="sr-only" role="status" aria-live="polite">{liveAnnouncement}</span>

		<div
			class="relative touch-pan-y select-none"
			onpointermove={handlePointerMove}
			onpointerdown={handlePointerDown}
			onpointerleave={handlePointerLeave}
		>
			{#if monthCount > 0}
				<div
					role="slider"
					tabindex="0"
					aria-label={t('cashflow.compareChartAria', {
						metric: metricLabel,
						mode: modeLabel,
						currency: report.currency
					})}
					aria-valuemin={0}
					aria-valuemax={monthCount - 1}
					aria-valuenow={activeIndex ?? monthCount - 1}
					aria-valuetext={liveAnnouncement || undefined}
					onkeydown={handleScrubKeydown}
					onblur={() => (scrubbedIdx = null)}
					class="pointer-events-none absolute inset-0 z-10 rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
				></div>
			{/if}

			<svg viewBox="0 0 {chartWidth} {HEIGHT}" class="block h-[248px] w-full" aria-hidden="true">
				<!-- Horizontal gridlines & right Y-axis labels -->
				{#each model.ticks as tick (tick)}
					{@const y = yForValue(tick)}
					{@const isZero = tick === 0}
					<line
						x1={LEFT}
						x2={LEFT + plotWidth}
						y1={y}
						y2={y}
						class={cn(
							isZero && hasNegative
								? 'stroke-line-strong [stroke-dasharray:3_3]'
								: isZero
									? 'stroke-line-strong'
									: 'stroke-chart-grid'
						)}
					/>
					<text
						x={chartWidth - 2}
						y={y + 3.5}
						text-anchor="end"
						class="fill-ink-muted text-caption tabular-nums"
					>
						{tick === 0 ? '0' : shortTick(String(tick))}
					</text>
				{/each}

				<!-- Active month highlight -->
				{#if readout}
					{#if mode === 'monthly'}
						<rect
							x={LEFT + barLayout.slotStep * readout.index + 2}
							y={TOP}
							width={Math.max(0, barLayout.slotStep - 4)}
							height={PLOT_H}
							rx="4"
							class="fill-ink/[0.04] dark:fill-ink/[0.06]"
						/>
					{:else}
						<line
							x1={readout.anchorX}
							x2={readout.anchorX}
							y1={TOP}
							y2={TOP + PLOT_H}
							class="stroke-ink-muted stroke-1 [stroke-dasharray:3_3]"
						/>
					{/if}
				{/if}

				{#if mode === 'cumulative'}
					<!-- Cumulative lines -->
					{#each orderedLines as s (s.key)}
						{@const d = linePath(s)}
						{@const endIdx = lastDefinedIndex(s)}
						{#if d}
							<path
								{d}
								fill="none"
								stroke={s.color}
								stroke-width={strokeWidthFor(s)}
								stroke-linecap="round"
								stroke-linejoin="round"
								opacity={opacityFor(s)}
								class="transition-opacity duration-150 motion-reduce:transition-none"
							/>
						{/if}
						{#if endIdx >= 0 && s.values[endIdx] !== null}
							<circle
								cx={xForMonth(endIdx)}
								cy={yForValue(s.values[endIdx]!)}
								r={s.isFocus ? 3.5 : 2.5}
								fill={s.color}
								opacity={opacityFor(s)}
								class="stroke-panel stroke-[1.5]"
							/>
						{/if}
					{/each}

					<!-- Active scrub dots -->
					{#if readout}
						{#each readout.rows as row (row.key)}
							<circle
								cx={readout.anchorX}
								cy={yForValue(row.val!)}
								r={row.isFocus ? 4.5 : 3.5}
								fill={row.color}
								class="stroke-panel stroke-2"
							/>
						{/each}
					{/if}
				{:else}
					<!-- Grouped monthly bars -->
					{#each model.months as m, mIdx (m)}
						{@const cx = xForMonth(mIdx)}
						{@const startX = cx - barLayout.groupWidth / 2}
						{#each visibleSeries as s, sIdx (s.key)}
							{@const v = s.values[mIdx]}
							{#if v !== null}
								{@const yVal = yForValue(v)}
								{@const barTop = Math.min(zeroY, yVal)}
								{@const barH = Math.max(1, Math.abs(yVal - zeroY))}
								<rect
									x={startX + sIdx * (barLayout.barWidth + barLayout.gap)}
									y={barTop}
									width={barLayout.barWidth}
									height={barH}
									rx="1.5"
									fill={s.color}
									opacity={opacityFor(s)}
									class="transition-opacity duration-150 motion-reduce:transition-none"
								/>
							{/if}
						{/each}
					{/each}
				{/if}

				<!-- X-axis month labels -->
				{#each model.months as m, index (m)}
					{@const isActive = activeIndex === index}
					<text
						x={xForMonth(index)}
						y={HEIGHT - 6}
						text-anchor="middle"
						class={cn(
							'text-caption transition-colors motion-reduce:transition-none',
							isActive ? 'fill-ink font-medium' : 'fill-ink-muted'
						)}
					>
						{shortMonth(m)}
					</text>
				{/each}
			</svg>

			<!-- Floating hover/keyboard readout -->
			{#if readout && readout.rows.length > 0}
				<div
					bind:offsetWidth={readoutWidth}
					bind:offsetHeight={readoutHeight}
					data-chart-readout
					class="pointer-events-none absolute z-20 min-w-44 max-w-64 rounded-panel border border-line bg-raised/95 px-3 py-2 text-caption text-ink shadow-float tabular-nums"
					style:left="{readout.placement.left}px"
					style:top="{readout.placement.top}px"
				>
					<div class="mb-1 flex items-center justify-between gap-2 text-ink-muted">
						<span class="font-medium text-ink">{readout.heading}</span>
						<span>{metricLabel}</span>
					</div>
					<ul class="space-y-0.5">
						{#each readout.rows as row (row.key)}
							<li class="flex items-center justify-between gap-3">
								<span class="flex items-center gap-1.5">
									<span
										class={mode === 'cumulative'
											? 'inline-block h-0.5 w-2.5 shrink-0 rounded'
											: 'inline-block size-2 shrink-0 rounded-mark'}
										style:background={row.color}
										aria-hidden="true"
									></span>
									<span class={row.isFocus ? 'font-medium text-ink' : 'text-ink-secondary'}>
										{row.year}
									</span>
								</span>
								<span class={row.isFocus ? 'font-medium text-ink' : 'text-ink-secondary'}>
									{money(row.raw!, 0)}
									{unit}
								</span>
							</li>
						{/each}
					</ul>
					{#if readout.delta && focusYear !== null && baselineYear !== null}
						{@const isZero = money(readout.delta.delta, 0) === '0'}
						<div class="mt-1.5 flex items-center justify-between gap-2 border-t border-line pt-1.5">
							<span class="text-ink-muted">
								{t('cashflow.compareChartDeltaLabel', {
									focus: focusYear,
									baseline: baselineYear
								})}
							</span>
							<span class={cn('font-medium', readout.delta.tone)}>
								{isZero ? `0 ${unit}` : `${signed(readout.delta.delta, 0)} ${unit}`}
								{#if readout.delta.pct !== null}
									<span class="font-normal">
										({readout.delta.pct === '0' ? '0%' : signedPercent(readout.delta.pct, 0)})
									</span>
								{/if}
							</span>
						</div>
					{/if}
				</div>
			{/if}
		</div>

		<div class="mt-3 border-t border-line pt-3">
			<SeriesLegend
				items={legendItems}
				{hidden}
				highlighted={hoveredLegend}
				onhover={(key) => (hoveredLegend = key)}
				onchange={(next) => (hidden = next)}
				label={t('chart.legendAria')}
			/>
		</div>
	</div>
</Panel>
