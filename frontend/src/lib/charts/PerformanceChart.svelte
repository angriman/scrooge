<!--
@component
Portfolio performance day by day as unstacked gain lines: in breakdown mode, each holding or
account is plotted on the same Y axis around zero with a two-pass total portfolio line (panel halo
plus bold ink stroke) on top; in Total mode, the cumulative gain is drawn as a softly filled brand
area and line matching the Investments performance chart. Hovering or clicking a line highlights or
pins it together with its legend item.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import { Area, LineChart, Rule, Spline, type ChartState } from 'layerchart';
	import {
		approximate,
		currencySymbol,
		shortSigned,
		shortTick,
		signed,
		signedPercent,
		sum
	} from '#lib/format/number.js';
	import { addDays, day, dayOf, monthTickOf, toDate } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import { resolvePointIndex } from '#lib/investments/performance.js';
	import type { Series } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import type { Day, Overlay } from './NetWorthChart.svelte';
	import {
		canHighlightSlices,
		orderHoverReadoutRows,
		placeHoverReadout,
		pruneSliceKey,
		resolveActiveSlice,
		togglePinnedSlice,
		type HoverReadoutItem
	} from './netWorth.js';
	import { performanceYDomain } from './performanceChart.js';

	interface Props {
		series: Series;
		/** The colour of each part, by name; Total mode (no parts) is drawn in `color`. */
		colors: ReadonlyMap<string, string>;
		nameOf?: (name: string) => string;
		color?: string;
		/** How many days before the last are shown; all of them when null. Ignored when `window` is set. */
		back?: number | null;
		/** Optional explicit `[start, end]` inclusive index window to plot. */
		window?: { start: number; end: number } | null;
		/** Parts left out: the others are drawn, and the total line is what they add up to. */
		hidden?: ReadonlySet<string>;
		overlays?: readonly Overlay[];
		/** Daily cumulative TWR % series for the portfolio total (or isolated slice). */
		totalReturns?: readonly (string | null)[];
		/** Daily cumulative TWR % series per slice key, when available. */
		sliceReturns?: ReadonlyMap<string, readonly (string | null)[]>;
		/** The day under the pointer, null when there is none. */
		hovered?: Day | null;
		/** Externally highlighted slice (for example from hovering a legend item). */
		highlighted?: string | null;
		/** Slice locked in a highlighted state via click or keyboard activation. */
		pinned?: string | null;
		/** Resolved active slice (pinned, hovered, or focused), synced out to the legend. */
		activeSlice?: string | null;
		/** Label for the total row in the floating hover readout. */
		totalLabel?: string;
		/** Currency code or symbol shown beside the readout total when provided. */
		currency?: string;
		/** Screen-reader name for the chart figure. */
		label?: string;
		class?: string;
	}

	let {
		series,
		colors,
		nameOf = (name: string) => name,
		color = 'var(--brand)',
		back = null,
		window = null,
		hidden = new Set(),
		overlays = [],
		totalReturns = [],
		sliceReturns,
		hovered = $bindable(null),
		highlighted = null,
		pinned = $bindable(null),
		activeSlice = $bindable(null),
		totalLabel = t('investments.viewPerformance'),
		currency,
		label = t('investments.viewPerformance'),
		class: className
	}: Props = $props();

	let rootRef = $state<HTMLDivElement>();
	let hoveredSlice = $state<string | null>(null);
	let focusedSlice = $state<string | null>(null);
	let scrubbedIndex = $state<number | null>(null);
	let statusAnnouncement = $state('');
	let readoutWidth = $state(168);
	let readoutHeight = $state(96);

	const total = $derived(series.total.map(approximate));
	const parts = $derived(
		series.parts
			.filter((part) => !hidden.has(part.name))
			.map((part) => ({
				name: part.name,
				rawValues: part.values,
				values: part.values.map(approximate)
			}))
	);
	const visibleKeys = $derived(parts.map((part) => part.name));
	const sliceHighlightEnabled = $derived(canHighlightSlices(visibleKeys));

	const line = $derived(
		hidden.size
			? total.map((_, index) => parts.reduce((added, part) => added + part.values[index], 0))
			: total
	);

	const firstIndex = $derived(
		window ? Math.max(0, window.start) : back === null ? 0 : Math.max(0, total.length - 1 - back)
	);
	const lastIndex = $derived(window ? Math.min(total.length - 1, window.end) : total.length - 1);

	const days = $derived.by((): Day[] => {
		if (!series.first || lastIndex < firstIndex) return [];
		return total.slice(firstIndex, lastIndex + 1).map((_, offset) => {
			const index = firstIndex + offset;
			const iso = addDays(series.first!, index);
			return { index, day: iso, date: toDate(iso) };
		});
	});

	const drawn = $derived(
		parts.length
			? parts.map((part) => ({
					key: part.name,
					label: nameOf(part.name),
					value: (row: Day) => part.values[row.index],
					color: colors.get(part.name) ?? 'var(--data-other)'
				}))
			: series.parts.length
				? []
				: [
						{
							key: 'total',
							label: totalLabel,
							value: (row: Day) => total[row.index],
							color
						}
					]
	);

	let context = $state<ChartState<Day>>();

	$effect.pre(() => {
		void series;
		void firstIndex;
		void lastIndex;
		scrubbedIndex = null;
	});

	const pointerDay = $derived.by((): Day | null => {
		const data = context?.tooltip.data;
		if (!data || !days.length) return null;
		const found = days[data.index - days[0].index];
		return found && found.day === data.day ? found : null;
	});

	const scrubDay = $derived(
		scrubbedIndex !== null && scrubbedIndex >= 0 && scrubbedIndex < days.length
			? days[scrubbedIndex]
			: null
	);

	const activeDay = $derived(pointerDay ?? scrubDay);

	$effect(() => {
		hovered = activeDay;
	});

	$effect.pre(() => {
		const keys = visibleKeys;
		const currentPinned = untrack(() => pinned);
		const nextPinned = pruneSliceKey(keys, currentPinned);
		if (nextPinned !== currentPinned) pinned = nextPinned;

		const currentHovered = untrack(() => hoveredSlice);
		const nextHovered = pruneSliceKey(keys, currentHovered);
		if (nextHovered !== currentHovered) hoveredSlice = nextHovered;

		const currentFocused = untrack(() => focusedSlice);
		const nextFocused = pruneSliceKey(keys, currentFocused);
		if (nextFocused !== currentFocused) focusedSlice = nextFocused;
	});

	const resolvedSlice = $derived(
		resolveActiveSlice(visibleKeys, pinned, hoveredSlice ?? highlighted, focusedSlice)
	);

	$effect(() => {
		activeSlice = resolvedSlice;
	});

	const overlayLines = $derived(
		overlays.map((overlay) => ({ ...overlay, numbers: overlay.values.map(approximate) }))
	);

	const yDomain = $derived(
		series.first
			? performanceYDomain({
					line,
					parts,
					overlays: overlayLines,
					firstIndex,
					lastIndex
				})
			: undefined
	);

	const formatY = (value: number) => {
		if (Math.abs(value) < 1e-6) return '0';
		const text = shortTick(String(value));
		return value > 0 ? `+${text}` : text;
	};

	const unit = $derived(currency ? currencySymbol(currency) : '');

	const formatTotalValue = (raw: string) => (unit ? `${signed(raw, 0)} ${unit}` : shortSigned(raw));

	const formatSliceValue = (raw: string) =>
		unit ? `${shortSigned(raw)} ${unit}` : shortSigned(raw);

	const hoverView = $derived.by(() => {
		if (!activeDay || !context) return null;
		const x = Number(context.xScale(activeDay.date));
		if (!Number.isFinite(x) || context.width <= 0 || context.height <= 0) return null;

		const index = activeDay.index;
		const partItems: HoverReadoutItem[] = [];
		const dotYs: number[] = [];

		if (parts.length > 0) {
			for (const part of parts) {
				const numericValue = part.values[index] ?? 0;
				const plotY = Number(context.yScale(numericValue));
				if (!Number.isFinite(plotY)) continue;
				dotYs.push(plotY);
				partItems.push({
					key: part.name,
					label: nameOf(part.name),
					color: colors.get(part.name) ?? 'var(--data-other)',
					rawValue: part.rawValues[index] ?? '0',
					rawReturn: sliceReturns?.get(part.name)?.[index] ?? null,
					numericValue,
					plotY
				});
			}
		}

		const totalNumeric = parts.length > 0 ? (line[index] ?? 0) : (total[index] ?? 0);
		const totalPlotY = Number(context.yScale(totalNumeric));
		const hasTotalDot = Number.isFinite(totalPlotY);
		if (hasTotalDot) dotYs.push(totalPlotY);

		const overlayItems: {
			key: string;
			label: string;
			color: string;
			rawValue: string;
			rawReturn: string | null;
			hasReturns: boolean;
			plotY: number;
		}[] = [];
		for (const overlay of overlayLines) {
			const rawValue = overlay.values[index];
			const numericValue = overlay.numbers[index];
			if (rawValue === undefined || numericValue === undefined || !Number.isFinite(numericValue)) {
				continue;
			}
			const plotY = Number(context.yScale(numericValue));
			if (!Number.isFinite(plotY)) continue;
			overlayItems.push({
				key: overlay.key,
				label: overlay.label,
				color: overlay.color,
				rawValue,
				rawReturn: overlay.returns?.[index] ?? null,
				hasReturns: overlay.returns !== undefined,
				plotY
			});
		}

		const renderedPartDots =
			resolvedSlice === null
				? partItems
				: [
						...partItems.filter((item) => item.key !== resolvedSlice),
						...partItems.filter((item) => item.key === resolvedSlice)
					];

		const orderedReadout = orderHoverReadoutRows(partItems, resolvedSlice);
		const totalRaw = hidden.size
			? sum(parts.map((part) => part.rawValues[index] ?? '0'))
			: (series.total[index] ?? '0');
		const totalReturn = totalReturns[index] ?? null;

		const midPlotY = dotYs.length
			? (Math.min(...dotYs) + Math.max(...dotYs)) / 2
			: context.height / 2;
		const placement = placeHoverReadout({
			anchorX: context.padding.left + x,
			anchorY: context.padding.top + midPlotY,
			width: readoutWidth || 184,
			height: readoutHeight || 96,
			plotLeft: context.padding.left,
			plotRight: context.containerWidth - context.padding.right,
			plotTop: context.padding.top,
			plotBottom: context.containerHeight - context.padding.bottom,
			containerLeft: 4
		});

		return {
			x,
			dateText: day(activeDay.day),
			totalText: formatTotalValue(totalRaw),
			totalReturnText: totalReturn !== null ? signedPercent(totalReturn) : null,
			renderedPartDots,
			hasTotalDot,
			totalPlotY,
			overlayItems,
			readoutRows: orderedReadout.rows,
			hiddenCount: orderedReadout.hiddenCount,
			placement
		};
	});

	const scrubAnnouncement = $derived.by(() => {
		if (!scrubDay) return '';
		const index = scrubDay.index;
		const totalRaw = hidden.size
			? sum(parts.map((part) => part.rawValues[index] ?? '0'))
			: (series.total[index] ?? '0');
		const totalReturn = totalReturns[index] ?? null;
		const pieces = [
			day(scrubDay.day),
			`${totalLabel} ${formatTotalValue(totalRaw)}${totalReturn !== null ? ` (${signedPercent(totalReturn)})` : ''}`
		];
		if (resolvedSlice) {
			const part = parts.find((item) => item.name === resolvedSlice);
			if (part) {
				const raw = part.rawValues[index] ?? '0';
				const ret = sliceReturns?.get(part.name)?.[index] ?? null;
				pieces.push(
					`${nameOf(part.name)} ${formatTotalValue(raw)}${ret !== null ? ` (${signedPercent(ret)})` : ''}`
				);
			}
		}
		return pieces.join(', ');
	});

	const liveStatus = $derived(statusAnnouncement || scrubAnnouncement);

	function handleScrubKeydown(event: KeyboardEvent) {
		if (days.length <= 1) return;
		const next = resolvePointIndex(event.key, scrubbedIndex, days.length);
		if (next === undefined) return;
		event.preventDefault();
		statusAnnouncement = '';
		scrubbedIndex = next;
	}

	function togglePin(key: string) {
		const next = togglePinnedSlice(visibleKeys, pinned, key);
		if (next === pinned) return;
		pinned = next;
		statusAnnouncement =
			next !== null
				? t('chart.slicePinnedStatus', { name: nameOf(next) })
				: t('chart.sliceUnpinnedStatus');
	}

	function handleSliceKeydown(key: string, event: KeyboardEvent) {
		if (event.key !== 'Enter' && event.key !== ' ') return;
		event.preventDefault();
		togglePin(key);
	}

	function handleWindowClick(event: MouseEvent) {
		if (pinned === null) return;
		const target = event.target;
		if (
			target instanceof Element &&
			rootRef?.contains(target) &&
			target.closest('[data-chart-slice]')
		) {
			return;
		}
		pinned = null;
		statusAnnouncement = t('chart.sliceUnpinnedStatus');
	}

	function handleWindowKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape') {
			if (scrubbedIndex !== null) scrubbedIndex = null;
			if (pinned !== null || focusedSlice !== null) {
				const hadPin = pinned !== null;
				pinned = null;
				focusedSlice = null;
				if (hadPin) statusAnnouncement = t('chart.sliceUnpinnedStatus');
			}
		}
	}

	function handleSliceFocus(key: string, event: FocusEvent) {
		const target = event.currentTarget;
		if (target instanceof Element && target.matches(':focus-visible')) {
			focusedSlice = key;
		}
	}

	$effect(() => {
		const node = rootRef;
		if (!node) return;
		const clearHover = () => {
			hoveredSlice = null;
		};
		const clearScrub = () => {
			if (scrubbedIndex !== null) scrubbedIndex = null;
		};
		node.addEventListener('pointerleave', clearHover);
		node.addEventListener('pointermove', clearScrub);
		return () => {
			node.removeEventListener('pointerleave', clearHover);
			node.removeEventListener('pointermove', clearScrub);
		};
	});
</script>

<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />

<div bind:this={rootRef} class={cn('relative', className)}>
	<span class="sr-only" role="status" aria-live="polite">{liveStatus}</span>
	{#if days.length > 1}
		<div
			role="slider"
			tabindex="0"
			aria-label={label}
			aria-valuemin={0}
			aria-valuemax={days.length - 1}
			aria-valuenow={scrubbedIndex ?? days.length - 1}
			aria-valuetext={scrubAnnouncement || undefined}
			onkeydown={handleScrubKeydown}
			onblur={() => (scrubbedIndex = null)}
			class="pointer-events-none absolute inset-0 z-10 rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
		></div>
	{/if}
	<LineChart
		bind:context
		data={days}
		x="date"
		series={drawn}
		tooltipContext={{ mode: 'bisect-x' }}
		{yDomain}
		padding={{ left: 28, right: 64, bottom: 24, top: 8 }}
		motion="none"
		grid={{ x: false, y: true }}
		rule={false}
		props={{
			svg: { 'aria-label': label },
			xAxis: {
				format: days.length <= 100 ? dayOf : monthTickOf,
				tickLength: 0,
				ticks: 6,
				tickLabelProps: { dy: 6 }
			},
			yAxis: {
				placement: 'right',
				format: formatY,
				tickLength: 0,
				tickLabelProps: { textAnchor: 'end', dx: 56 }
			},
			grid: { class: '[&_line]:stroke-chart-grid' }
		}}
	>
		{#snippet marks({ context: chart })}
			{#if parts.length > 0}
				{@const orderedSeries =
					resolvedSlice === null
						? chart.series.visibleSeries
						: [
								...chart.series.visibleSeries.filter((s) => s.key !== resolvedSlice),
								...chart.series.visibleSeries.filter((s) => s.key === resolvedSlice)
							]}
				{#each orderedSeries as s (s.key)}
					{@const interactive = sliceHighlightEnabled}
					{@const isPinned = interactive && pinned === s.key}
					{@const isActive = interactive && resolvedSlice === s.key}
					{@const isDimmed = interactive && resolvedSlice !== null && !isActive}
					<Spline
						seriesKey={s.key}
						stroke={s.color}
						strokeWidth={isActive ? 2.5 : 1.75}
						stroke-linecap="round"
						stroke-linejoin="round"
						opacity={isDimmed ? 0.25 : 0.92}
						class="pointer-events-none fill-none transition-opacity duration-150 motion-reduce:transition-none"
					/>
					{#if interactive}
						<Spline
							seriesKey={s.key}
							stroke="transparent"
							strokeWidth={14}
							fill="none"
							data-chart-slice={s.key}
							role="button"
							tabindex={0}
							aria-pressed={isPinned}
							aria-label={isPinned
								? t('chart.sliceUnpin', { name: nameOf(s.key) })
								: t('chart.slicePin', { name: nameOf(s.key) })}
							class="cursor-pointer fill-none focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
							onpointerenter={() => (hoveredSlice = s.key)}
							onpointerleave={() => {
								if (hoveredSlice === s.key) hoveredSlice = null;
							}}
							onclick={() => togglePin(s.key)}
							onfocus={(event: FocusEvent) => handleSliceFocus(s.key, event)}
							onblur={() => {
								if (focusedSlice === s.key) focusedSlice = null;
							}}
							onkeydown={(event: KeyboardEvent) => handleSliceKeydown(s.key, event)}
						/>
					{/if}
				{/each}
			{:else if series.parts.length === 0}
				<Area
					y0={() => 0}
					y1={(row: Day) => total[row.index]}
					fill="var(--brand-soft)"
					class="pointer-events-none"
				/>
				<Spline
					y={(row: Day) => total[row.index]}
					stroke={color}
					strokeWidth={2.25}
					stroke-linecap="round"
					stroke-linejoin="round"
					class="pointer-events-none fill-none"
				/>
			{/if}
		{/snippet}
		{#snippet aboveMarks()}
			<Rule y={0} class="pointer-events-none stroke-line-strong [stroke-dasharray:3_3]" />
			{#each overlayLines as overlay (overlay.key)}
				<Spline
					y={(row: Day) => overlay.numbers[row.index]}
					stroke={overlay.color}
					stroke-linecap="round"
					stroke-linejoin="round"
					opacity={resolvedSlice !== null ? 0.35 : 0.9}
					class="pointer-events-none fill-none stroke-[1.75] [stroke-dasharray:6_3] transition-opacity duration-150 motion-reduce:transition-none"
				/>
			{/each}
			{#if parts.length > 0}
				<Spline
					y={(row: Day) => line[row.index]}
					stroke-linecap="round"
					stroke-linejoin="round"
					opacity={resolvedSlice !== null ? 0.45 : 1}
					class="pointer-events-none fill-none stroke-panel stroke-[5] transition-opacity duration-150 motion-reduce:transition-none"
				/>
				<Spline
					y={(row: Day) => line[row.index]}
					stroke-linecap="round"
					stroke-linejoin="round"
					opacity={resolvedSlice !== null ? 0.45 : 1}
					class="pointer-events-none fill-none stroke-ink stroke-[2.5] transition-opacity duration-150 motion-reduce:transition-none"
				/>
			{/if}
		{/snippet}
		{#snippet highlight({ context: chart })}
			{#if hoverView}
				<g class="pointer-events-none">
					<line
						x1={hoverView.x}
						y1={0}
						x2={hoverView.x}
						y2={chart.height}
						class="lc-highlight-line stroke-ink-muted stroke-1 [stroke-dasharray:3_3]"
					/>
					{#if parts.length > 0}
						{#each hoverView.renderedPartDots as dot (dot.key)}
							{@const isActive = resolvedSlice === dot.key}
							{@const isDimmed = resolvedSlice !== null && !isActive}
							<circle
								cx={hoverView.x}
								cy={dot.plotY}
								r={isActive ? 4 : 3}
								fill={dot.color}
								opacity={isDimmed ? 0.3 : 1}
								class="lc-highlight-point stroke-panel stroke-2"
							/>
						{/each}
						{#if hoverView.hasTotalDot}
							<circle
								cx={hoverView.x}
								cy={hoverView.totalPlotY}
								r={3.5}
								opacity={resolvedSlice !== null ? 0.5 : 1}
								class="lc-highlight-point fill-ink stroke-panel stroke-2"
							/>
						{/if}
					{:else if series.parts.length === 0 && hoverView.hasTotalDot}
						<circle
							cx={hoverView.x}
							cy={hoverView.totalPlotY}
							r={3.5}
							fill={color}
							class="lc-highlight-point stroke-panel stroke-2"
						/>
					{/if}
					{#each hoverView.overlayItems as overlay (overlay.key)}
						<circle
							cx={hoverView.x}
							cy={overlay.plotY}
							r={3}
							fill={overlay.color}
							opacity={resolvedSlice !== null ? 0.4 : 1}
							class="lc-highlight-point stroke-panel stroke-2"
						/>
					{/each}
				</g>
			{/if}
		{/snippet}
		{#snippet tooltip()}
			{#if hoverView}
				<div
					bind:offsetWidth={readoutWidth}
					bind:offsetHeight={readoutHeight}
					data-chart-readout
					class="lc-tooltip-root pointer-events-none absolute z-20 min-w-36 max-w-64 rounded-panel border border-line bg-raised/95 px-2 py-1.5 text-caption text-ink shadow-float tabular-nums sm:min-w-40 sm:px-2.5 sm:py-2"
					style:left="{hoverView.placement.left}px"
					style:top="{hoverView.placement.top}px"
				>
					<div class="flex items-baseline justify-between gap-3">
						<span class="text-ink-muted">{hoverView.dateText}</span>
						{#if hoverView.readoutRows.length === 0 && hoverView.overlayItems.length === 0}
							<span class="flex shrink-0 items-baseline gap-1.5 font-medium text-ink">
								{#if hoverView.totalReturnText}
									<span>{hoverView.totalReturnText}</span>
									<span class="font-normal text-ink-secondary">{hoverView.totalText}</span>
								{:else}
									<span>{hoverView.totalText}</span>
								{/if}
							</span>
						{/if}
					</div>
					{#if hoverView.readoutRows.length > 0 || hoverView.overlayItems.length > 0}
						<div class="mt-1 flex items-center justify-between gap-3 border-b border-line pb-1">
							<span class="flex min-w-0 items-center gap-1.5">
								{#if parts.length > 0}
									<span class="inline-block h-0.5 w-2.5 shrink-0 rounded bg-ink" aria-hidden="true"
									></span>
								{/if}
								<span class="truncate font-medium text-ink">{totalLabel}</span>
							</span>
							<span class="flex shrink-0 items-baseline gap-1.5">
								{#if hoverView.totalReturnText}
									<span class="font-medium text-ink">{hoverView.totalReturnText}</span>
									<span class="text-ink-secondary">{hoverView.totalText}</span>
								{:else}
									<span class="font-medium text-ink">{hoverView.totalText}</span>
								{/if}
							</span>
						</div>
					{/if}
					{#if hoverView.readoutRows.length > 0}
						<ul class="mt-1 grid grid-cols-[minmax(0,1fr)] gap-0.5">
							{#each hoverView.readoutRows as row (row.key)}
								{@const isActive = resolvedSlice === row.key}
								{@const isDimmed = resolvedSlice !== null && !isActive}
								<li
									class={cn(
										'flex min-w-0 items-center justify-between gap-2.5 transition-opacity duration-150 motion-reduce:transition-none',
										isDimmed && 'opacity-45'
									)}
								>
									<span class="flex min-w-0 items-center gap-1.5">
										<span
											class="inline-block h-0.5 w-2.5 shrink-0 rounded"
											style:background-color={row.color}
											aria-hidden="true"
										></span>
										<span
											class={cn(
												'truncate',
												isActive ? 'font-medium text-ink' : 'text-ink-secondary'
											)}
										>
											{row.label}
										</span>
									</span>
									<span class="flex shrink-0 items-baseline gap-1.5">
										{#if row.rawReturn !== null && row.rawReturn !== undefined}
											<span class={cn(isActive ? 'font-medium text-ink' : 'text-ink')}>
												{signedPercent(row.rawReturn)}
											</span>
											<span class="text-ink-secondary">{formatSliceValue(row.rawValue)}</span>
										{:else}
											<span class={cn(isActive ? 'font-medium text-ink' : 'text-ink')}>
												{formatSliceValue(row.rawValue)}
											</span>
										{/if}
									</span>
								</li>
							{/each}
							{#if hoverView.hiddenCount > 0}
								<li class="pt-0.5 text-ink-muted">
									{t('chart.moreSeries', { count: hoverView.hiddenCount })}
								</li>
							{/if}
						</ul>
					{/if}
					{#if hoverView.overlayItems.length > 0}
						<ul
							class={cn(
								'grid grid-cols-[minmax(0,1fr)] gap-0.5',
								hoverView.readoutRows.length > 0 ? 'mt-1 border-t border-line/60 pt-1' : 'mt-1'
							)}
						>
							{#each hoverView.overlayItems as overlay (overlay.key)}
								<li
									class={cn(
										'flex min-w-0 items-center justify-between gap-2.5',
										resolvedSlice !== null && 'opacity-55'
									)}
								>
									<span class="flex min-w-0 items-center gap-1.5">
										<span
											class="inline-block h-0 w-2.5 shrink-0 border-t-[1.75px] border-dashed"
											style:border-color={overlay.color}
											aria-hidden="true"
										></span>
										<span class="truncate text-ink-secondary">{overlay.label}</span>
									</span>
									<span class="shrink-0 text-ink">
										{#if overlay.hasReturns}
											{overlay.rawReturn !== null ? signedPercent(overlay.rawReturn) : '–'}
										{:else}
											{formatSliceValue(overlay.rawValue)}
										{/if}
									</span>
								</li>
							{/each}
						</ul>
					{/if}
				</div>
			{/if}
		{/snippet}
	</LineChart>
</div>
