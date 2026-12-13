<!--
@component
Net worth day by day, its parts stacked: what is owned above zero, what is owed below it, and
net worth itself as the line over them. Pointing at a day draws a steady highlight line with dots
and a non-occluding floating readout beside them, while also handing out `hovered` so the page
updates its headline and legend. Hovering or clicking a stacked slice highlights or pins it
together with its legend item.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import { Area, AreaChart, Rule, Spline, type ChartState } from 'layerchart';
	import {
		approximate,
		currencySymbol,
		money,
		short,
		shortSigned,
		shortTick,
		signed,
		sum
	} from '#lib/format/number.js';
	import { addDays, day, dayOf, monthTickOf, toDate } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Series } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import {
		canHighlightSlices,
		divergingSeriesPaths,
		orderHoverReadoutRows,
		placeHoverReadout,
		pruneSliceKey,
		resolveActiveSlice,
		stackEdgeValue,
		togglePinnedSlice,
		type HoverReadoutItem
	} from './netWorth.js';
	import { resolveScrubIndex } from './scrub.js';

	/** One day of the chart: its index in the series, and when it is. */
	export interface Day {
		index: number;
		day: string;
		date: Date;
	}

	export interface Overlay {
		key: string;
		label: string;
		color: string;
		values: readonly string[];
		returns?: readonly (string | null)[];
	}

	interface Props {
		series: Series;
		/** The colour of each part, by name; a series without parts is drawn in `color`. */
		colors: ReadonlyMap<string, string>;
		nameOf?: (name: string) => string;
		color?: string;
		/** How many days before the last are shown; all of them when null. Ignored when `window` is set. */
		back?: number | null;
		/** Optional explicit `[start, end]` inclusive index window to plot (e.g. a calendar year). */
		window?: { start: number; end: number } | null;
		/** Parts left out: the others are drawn, and the line is what they add up to. */
		hidden?: ReadonlySet<string>;
		overlays?: readonly Overlay[];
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
		zeroLine?: boolean;
		signedTicks?: boolean;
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
		hovered = $bindable(null),
		highlighted = null,
		pinned = $bindable(null),
		activeSlice = $bindable(null),
		totalLabel = t('chart.netWorth'),
		currency,
		label = t('chart.netWorth'),
		zeroLine = false,
		signedTicks = false,
		class: className
	}: Props = $props();

	let rootRef = $state<HTMLDivElement>();
	let hoveredSlice = $state<string | null>(null);
	let focusedSlice = $state<string | null>(null);
	let scrubbedIndex = $state<number | null>(null);
	let pinStatusAnnouncement = $state('');
	let readoutWidth = $state(168);
	let readoutHeight = $state(96);

	// Each value read once, as a float to draw: the figures written stay those of the API.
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

	// The line over the parts: net worth, or what the parts shown add up to.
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

	// LayerChart's state: what is under the pointer.
	let context = $state<ChartState<Day>>();

	$effect.pre(() => {
		void days;
		scrubbedIndex = null;
	});

	// Guard against stale tooltip data left behind when the displayed range or series changes.
	const pointerDay = $derived.by((): Day | null => {
		const data = context?.tooltip.data;
		if (!data || !days.length) return null;
		const found = days[data.index - days[0].index];
		return found && found.day === data.day ? found : null;
	});

	const scrubbedDay = $derived(
		scrubbedIndex !== null && scrubbedIndex >= 0 && scrubbedIndex < days.length
			? days[scrubbedIndex]
			: null
	);

	const activeDay = $derived(scrubbedDay ?? pointerDay);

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

	const yDomain = $derived.by((): [number, number] | undefined => {
		if (!series.first || !total.length || lastIndex < firstIndex) return undefined;
		const first = firstIndex;
		const stop = lastIndex + 1;
		if (!overlayLines.length) {
			const visible = parts.length
				? [...line.slice(first, stop), ...parts.flatMap((part) => part.values.slice(first, stop))]
				: total.slice(first, stop);
			return visible.length && visible.every((val) => Math.abs(val) < 1e-6) ? [-1, 1] : undefined;
		}
		let low = zeroLine ? 0 : Infinity;
		let high = zeroLine ? 0 : -Infinity;
		for (let idx = first; idx < stop; ++idx) {
			if (parts.length) {
				let pos = 0;
				let neg = 0;
				for (const part of parts) {
					const val = part.values[idx] ?? 0;
					if (val >= 0) pos += val;
					else neg += val;
				}
				low = Math.min(low, neg, line[idx] ?? 0);
				high = Math.max(high, pos, line[idx] ?? 0);
			} else {
				const val = total[idx] ?? 0;
				low = Math.min(low, val);
				high = Math.max(high, val);
			}
			for (const overlay of overlayLines) {
				const val = overlay.numbers[idx];
				if (val !== undefined) {
					low = Math.min(low, val);
					high = Math.max(high, val);
				}
			}
		}
		if (!Number.isFinite(low) || !Number.isFinite(high)) return undefined;
		if (Math.abs(high - low) < 1e-6 && Math.abs(high) < 1e-6) return [-1, 1];
		const pad = (high - low) * 0.05 || Math.abs(high) * 0.05 || 1;
		return [zeroLine || low < 0 ? low - pad : Math.max(0, low - pad), high + pad];
	});

	const formatY = (value: number) => {
		if (Math.abs(value) < 1e-6) return '0';
		const text = shortTick(String(value));
		return signedTicks && value > 0 ? `+${text}` : text;
	};

	const formatTotalValue = (raw: string) => {
		if (currency) {
			return `${signedTicks ? signed(raw, 0) : money(raw, 0)} ${currencySymbol(currency)}`;
		}
		return signedTicks ? shortSigned(raw) : short(raw);
	};

	const formatSliceValue = (raw: string) => (signedTicks ? shortSigned(raw) : short(raw));

	const hoverView = $derived.by(() => {
		if (!activeDay || !context) return null;
		const x = Number(context.xScale(activeDay.date));
		if (!Number.isFinite(x) || context.width <= 0 || context.height <= 0) return null;

		const index = activeDay.index;
		const partItems: HoverReadoutItem[] = [];
		const dotYs: number[] = [];

		if (parts.length > 0) {
			for (const part of parts) {
				const span = context.series.getStackValue(part.name, activeDay);
				const numericValue = part.values[index] ?? 0;
				const edge = stackEdgeValue(span, numericValue);
				const plotY = Number(context.yScale(edge));
				if (!Number.isFinite(plotY)) continue;
				dotYs.push(plotY);
				partItems.push({
					key: part.name,
					label: nameOf(part.name),
					color: colors.get(part.name) ?? 'var(--data-other)',
					rawValue: part.rawValues[index] ?? '0',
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
				plotY
			});
		}

		// Render dimmed dots first and the active slice dot last so it stays visible in tight clusters.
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

		const midPlotY = dotYs.length
			? (Math.min(...dotYs) + Math.max(...dotYs)) / 2
			: context.height / 2;
		const placement = placeHoverReadout({
			anchorX: context.padding.left + x,
			anchorY: context.padding.top + midPlotY,
			width: readoutWidth || 152,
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
		if (!scrubbedDay || !hoverView) return '';
		const activeRow =
			resolvedSlice !== null
				? hoverView.readoutRows.find((row) => row.key === resolvedSlice)
				: undefined;
		const segments = [hoverView.dateText, `${totalLabel} ${hoverView.totalText}`];
		if (activeRow) {
			segments.push(`${activeRow.label} ${formatSliceValue(activeRow.rawValue)}`);
		}
		return segments.join(', ');
	});

	const liveAnnouncement = $derived(scrubAnnouncement || pinStatusAnnouncement);

	function computeStackPaths(chart: ChartState<Day>) {
		if (days.length < 2 || parts.length === 0 || chart.width <= 0 || chart.height <= 0) {
			return null;
		}
		const xs = days.map((row) => Number(chart.xScale(row.date)));
		const seriesInput = parts.map((part) => ({
			key: part.name,
			values: days.map((row) => part.values[row.index] ?? 0)
		}));
		return divergingSeriesPaths(xs, seriesInput, (value) => Number(chart.yScale(value)));
	}

	function togglePin(key: string) {
		const next = togglePinnedSlice(visibleKeys, pinned, key);
		if (next === pinned) return;
		pinned = next;
		pinStatusAnnouncement =
			next !== null
				? t('chart.slicePinnedStatus', { name: nameOf(next) })
				: t('chart.sliceUnpinnedStatus');
	}

	function handleScrubKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape' && scrubbedIndex === null) return;
		const next = resolveScrubIndex(event.key, scrubbedIndex, days.length);
		if (next === undefined) return;
		event.preventDefault();
		if (event.key === 'Escape') {
			event.stopPropagation();
		}
		scrubbedIndex = next;
		if (next !== null) {
			pinStatusAnnouncement = '';
			context?.tooltip.hide();
		}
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
		pinStatusAnnouncement = t('chart.sliceUnpinnedStatus');
	}

	function handleWindowKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape' && (pinned !== null || focusedSlice !== null)) {
			const hadPin = pinned !== null;
			pinned = null;
			focusedSlice = null;
			if (hadPin) pinStatusAnnouncement = t('chart.sliceUnpinnedStatus');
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
		node.addEventListener('pointerdown', clearScrub);
		return () => {
			node.removeEventListener('pointerleave', clearHover);
			node.removeEventListener('pointermove', clearScrub);
			node.removeEventListener('pointerdown', clearScrub);
		};
	});
</script>

<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />

<div bind:this={rootRef} class={cn('relative', className)}>
	<span class="sr-only" role="status" aria-live="polite">{liveAnnouncement}</span>
	{#if days.length > 0}
		<div
			role="slider"
			tabindex="0"
			data-chart-scrub
			aria-label={label}
			aria-valuemin={0}
			aria-valuemax={days.length - 1}
			aria-valuenow={scrubbedIndex ?? days.length - 1}
			aria-valuetext={scrubAnnouncement || undefined}
			onkeydown={handleScrubKeydown}
			onblur={() => {
				scrubbedIndex = null;
			}}
			class="pointer-events-none absolute inset-0 rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
		></div>
	{/if}
	<AreaChart
		bind:context
		data={days}
		x="date"
		series={drawn}
		seriesLayout="stackDiverging"
		tooltipContext={{ mode: 'bisect-x' }}
		{yDomain}
		padding={{ left: 28, right: 60, bottom: 24, top: 8 }}
		motion="none"
		grid={{ x: false, y: true }}
		rule={false}
		props={{
			svg: { 'aria-label': label },
			// A few months or less: its ticks are days, which a month's name would repeat.
			xAxis: {
				format: days.length <= 100 ? dayOf : monthTickOf,
				tickLength: 0,
				ticks: 6,
				// With no tick marks (`tickLength: 0`), keep 12px labels clear of the plot edge.
				tickLabelProps: { dy: 6 }
			},
			yAxis: {
				placement: 'right',
				format: formatY,
				tickLength: 0,
				// Right-aligned along one edge inside the fixed right padding, flush with the
				// card's `px-5` margin (`60 - 48 = 12px` plus the chart's `px-2` = `20px`).
				tickLabelProps: { textAnchor: 'end', dx: 48 }
			},
			grid: { class: '[&_line]:stroke-chart-grid' }
		}}
	>
		{#snippet marks({ context: chart })}
			{@const stackPaths = parts.length > 0 ? computeStackPaths(chart) : null}
			{#each chart.series.visibleSeries as s (s.key)}
				{@const interactive = sliceHighlightEnabled && parts.length > 0}
				{@const isPinned = interactive && pinned === s.key}
				{@const isDimmed = interactive && resolvedSlice !== null && resolvedSlice !== s.key}
				{#if parts.length > 0}
					{@const paths = stackPaths?.get(s.key)}
					<Area
						seriesKey={s.key}
						pathData={paths?.area ?? ''}
						line={false}
						fillOpacity={0.62}
						opacity={isDimmed ? 0.28 : 1}
						data-chart-slice={interactive ? s.key : undefined}
						role={interactive ? 'button' : undefined}
						tabindex={interactive ? 0 : undefined}
						aria-pressed={interactive ? isPinned : undefined}
						aria-label={interactive
							? isPinned
								? t('chart.sliceUnpin', { name: nameOf(s.key) })
								: t('chart.slicePin', { name: nameOf(s.key) })
							: undefined}
						class={cn(
							'transition-opacity duration-150 motion-reduce:transition-none',
							interactive &&
								'cursor-pointer focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus'
						)}
						onpointerenter={interactive ? () => (hoveredSlice = s.key) : undefined}
						onpointerleave={interactive
							? () => {
									if (hoveredSlice === s.key) hoveredSlice = null;
								}
							: undefined}
						onclick={interactive ? () => togglePin(s.key) : undefined}
						onfocus={interactive
							? (event: FocusEvent) => handleSliceFocus(s.key, event)
							: undefined}
						onblur={interactive
							? () => {
									if (focusedSlice === s.key) focusedSlice = null;
								}
							: undefined}
						onkeydown={interactive
							? (event: KeyboardEvent) => handleSliceKeydown(s.key, event)
							: undefined}
					/>
					{#if paths?.line}
						<path
							d={paths.line}
							fill="none"
							stroke-width={1.25}
							opacity={isDimmed ? 0.28 : 1}
							class="stroke-panel pointer-events-none transition-opacity duration-150 motion-reduce:transition-none"
						/>
					{/if}
				{:else}
					<Area
						seriesKey={s.key}
						y0={() => 0}
						y1={(row: Day) => total[row.index]}
						line={false}
						fillOpacity={0.18}
						class="transition-opacity duration-150 motion-reduce:transition-none"
					/>
				{/if}
			{/each}
		{/snippet}
		{#snippet aboveMarks()}
			{#if zeroLine}
				<Rule y={0} class="pointer-events-none stroke-line-strong [stroke-dasharray:3_3]" />
			{/if}
			{#if parts.length}
				<Spline
					y={(row: Day) => line[row.index]}
					class="pointer-events-none fill-none stroke-ink/80 stroke-[1.5]"
				/>
			{:else if series.parts.length === 0 && days.length > 0}
				<Spline
					y={(row: Day) => total[row.index]}
					stroke={color}
					class="pointer-events-none fill-none stroke-[1.75]"
				/>
			{/if}
			{#each overlayLines as overlay (overlay.key)}
				<Spline
					y={(row: Day) => overlay.numbers[row.index]}
					stroke={overlay.color}
					class="pointer-events-none fill-none stroke-[1.75] [stroke-dasharray:6_3]"
				/>
			{/each}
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
								opacity={isDimmed ? 0.35 : 1}
								class="lc-highlight-point stroke-panel stroke-2"
							/>
						{/each}
						{#if hoverView.hasTotalDot}
							<circle
								cx={hoverView.x}
								cy={hoverView.totalPlotY}
								r={3}
								opacity={resolvedSlice !== null ? 0.55 : 1}
								class="lc-highlight-point fill-ink stroke-panel stroke-2"
							/>
						{/if}
					{:else if series.parts.length === 0 && hoverView.hasTotalDot}
						<circle
							cx={hoverView.x}
							cy={hoverView.totalPlotY}
							r={3}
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
							opacity={resolvedSlice !== null ? 0.45 : 1}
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
					class="lc-tooltip-root pointer-events-none absolute z-20 min-w-32 max-w-52 rounded-panel border border-line bg-raised/95 px-2 py-1.5 text-caption text-ink shadow-float tabular-nums sm:min-w-36 sm:px-2.5 sm:py-2"
					style:left="{hoverView.placement.left}px"
					style:top="{hoverView.placement.top}px"
				>
					<div class="flex items-baseline justify-between gap-3">
						<span class="text-ink-muted">{hoverView.dateText}</span>
						{#if hoverView.readoutRows.length === 0 && hoverView.overlayItems.length === 0}
							<span class="font-medium text-ink">{hoverView.totalText}</span>
						{/if}
					</div>
					{#if hoverView.readoutRows.length > 0 || hoverView.overlayItems.length > 0}
						<div class="mt-1 flex items-baseline justify-between gap-3 border-b border-line pb-1">
							<span class="truncate font-medium text-ink">{totalLabel}</span>
							<span class="shrink-0 font-medium text-ink">{hoverView.totalText}</span>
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
											class="inline-block size-2 shrink-0 rounded-mark"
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
									<span class={cn('shrink-0', isActive ? 'font-medium text-ink' : 'text-ink')}>
										{formatSliceValue(row.rawValue)}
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
									<span class="shrink-0 text-ink">{formatSliceValue(overlay.rawValue)}</span>
								</li>
							{/each}
						</ul>
					{/if}
				</div>
			{/if}
		{/snippet}
	</AreaChart>
</div>
