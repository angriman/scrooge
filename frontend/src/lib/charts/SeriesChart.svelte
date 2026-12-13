<!--
@component
Daily series chart supporting two layouts:
- `'stacked'`: diverging stacked areas (positive above zero, negative below) with a total line over
  them (Net Worth).
- `'lines'`: unstacked gain lines on a shared Y axis around zero with a two-pass haloed total line
  in breakdown mode and a soft filled area in Total mode (Portfolio Attribution).

Both layouts share pointer bisect-x crosshair, keyboard scrubbing, floating non-occluding readout,
slice hover/pinning synced with SeriesLegend, and optional dashed benchmark overlays.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import { Area, AreaChart, LineChart, Rule, Spline, type ChartState } from 'layerchart';
	import {
		approximate,
		currencySymbol,
		money,
		short,
		shortSigned,
		shortTick,
		signed,
		signedPercent,
		sum
	} from '#lib/format/number.js';
	import { addDays, day, dayOf, monthTickOf, toDate } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Series } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import {
		bringToFront,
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
	import { performanceYDomain } from './performanceChart.js';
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
		layout: 'stacked' | 'lines';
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
		/** Daily cumulative TWR % series for the total (or isolated slice) in `'lines'` layout. */
		totalReturns?: readonly (string | null)[];
		/** Daily cumulative TWR % series per slice key in `'lines'` layout, when available. */
		sliceReturns?: ReadonlyMap<string, readonly (string | null)[]>;
		/** The day under the pointer or keyboard scrub, null when there is none. */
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
		/** Draw a dashed zero rule in `'stacked'` layout (always on in `'lines'` layout). */
		zeroLine?: boolean;
		/** Prefix positive ticks/values with `+` in `'stacked'` layout (always on in `'lines'` layout). */
		signedTicks?: boolean;
		class?: string;
	}

	let {
		layout,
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
		totalLabel,
		currency,
		label,
		zeroLine = false,
		signedTicks = false,
		class: className
	}: Props = $props();

	const isLines = $derived(layout === 'lines');
	const isSigned = $derived(isLines || signedTicks);
	const showZeroLine = $derived(isLines || zeroLine);
	const resolvedTotalLabel = $derived(
		totalLabel ?? (isLines ? t('investments.viewPerformance') : t('chart.netWorth'))
	);
	const resolvedLabel = $derived(
		label ?? (isLines ? t('investments.viewPerformance') : t('chart.netWorth'))
	);

	let rootRef = $state<HTMLDivElement>();
	let hoveredSlice = $state<string | null>(null);
	let focusedSlice = $state<string | null>(null);
	let scrubbedIndex = $state<number | null>(null);
	let statusAnnouncement = $state('');
	let readoutWidth = $state(168);
	let readoutHeight = $state(96);

	// Parse decimal strings once per `series` change so legend toggles only filter already-parsed parts.
	const total = $derived(series.total.map(approximate));
	const parsedParts = $derived(
		series.parts.map((part) => ({
			name: part.name,
			rawValues: part.values,
			values: part.values.map(approximate)
		}))
	);
	const parts = $derived(parsedParts.filter((part) => !hidden.has(part.name)));
	const visibleKeys = $derived(parts.map((part) => part.name));
	const sliceHighlightEnabled = $derived(canHighlightSlices(visibleKeys));

	// The line over the parts: total, or what the visible parts add up to.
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
							label: resolvedTotalLabel,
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
		if (isLines) {
			return performanceYDomain({
				line,
				parts,
				overlays: overlayLines,
				firstIndex,
				lastIndex
			});
		}
		const first = firstIndex;
		const stop = lastIndex + 1;
		if (!overlayLines.length) {
			const visible = parts.length
				? [...line.slice(first, stop), ...parts.flatMap((part) => part.values.slice(first, stop))]
				: total.slice(first, stop);
			return visible.length && visible.every((val) => Math.abs(val) < 1e-6) ? [-1, 1] : undefined;
		}
		let low = showZeroLine ? 0 : Infinity;
		let high = showZeroLine ? 0 : -Infinity;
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
		return [showZeroLine || low < 0 ? low - pad : Math.max(0, low - pad), high + pad];
	});

	const unit = $derived(currency ? currencySymbol(currency) : '');

	const formatY = (value: number) => {
		if (Math.abs(value) < 1e-6) return '0';
		const text = shortTick(String(value));
		return isSigned && value > 0 ? `+${text}` : text;
	};

	const formatTotalValue = (raw: string) => {
		if (unit) {
			return `${isSigned ? signed(raw, 0) : money(raw, 0)} ${unit}`;
		}
		return isSigned ? shortSigned(raw) : short(raw);
	};

	const formatSliceValue = (raw: string) => {
		if (isLines && unit) return `${shortSigned(raw)} ${unit}`;
		return isSigned ? shortSigned(raw) : short(raw);
	};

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
				const yValue = isLines
					? numericValue
					: stackEdgeValue(context.series.getStackValue(part.name, activeDay), numericValue);
				const plotY = Number(context.yScale(yValue));
				if (!Number.isFinite(plotY)) continue;
				dotYs.push(plotY);
				partItems.push({
					key: part.name,
					label: nameOf(part.name),
					color: colors.get(part.name) ?? 'var(--data-other)',
					rawValue: part.rawValues[index] ?? '0',
					rawReturn: isLines ? (sliceReturns?.get(part.name)?.[index] ?? null) : null,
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

		// Render dimmed dots first and the active slice dot last so it stays visible in tight clusters.
		const renderedPartDots = bringToFront(partItems, (item) => item.key, resolvedSlice);
		const orderedReadout = orderHoverReadoutRows(partItems, resolvedSlice);
		const totalRaw = hidden.size
			? sum(parts.map((part) => part.rawValues[index] ?? '0'))
			: (series.total[index] ?? '0');
		const totalReturn = isLines ? (totalReturns[index] ?? null) : null;

		const midPlotY = dotYs.length
			? (Math.min(...dotYs) + Math.max(...dotYs)) / 2
			: context.height / 2;
		const placement = placeHoverReadout({
			anchorX: context.padding.left + x,
			anchorY: context.padding.top + midPlotY,
			width: readoutWidth || (isLines ? 184 : 152),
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
		if (!scrubbedDay) return '';
		const index = scrubbedDay.index;
		const totalRaw = hidden.size
			? sum(parts.map((part) => part.rawValues[index] ?? '0'))
			: (series.total[index] ?? '0');
		const totalReturn = isLines ? (totalReturns[index] ?? null) : null;
		const segments = [
			day(scrubbedDay.day),
			`${resolvedTotalLabel} ${formatTotalValue(totalRaw)}${totalReturn !== null ? ` (${signedPercent(totalReturn)})` : ''}`
		];
		if (resolvedSlice !== null) {
			const part = parts.find((item) => item.name === resolvedSlice);
			if (part) {
				const raw = part.rawValues[index] ?? '0';
				const ret = isLines ? (sliceReturns?.get(part.name)?.[index] ?? null) : null;
				const valueText = isLines ? formatTotalValue(raw) : formatSliceValue(raw);
				segments.push(
					`${nameOf(part.name)} ${valueText}${ret !== null ? ` (${signedPercent(ret)})` : ''}`
				);
			}
		}
		return segments.join(', ');
	});

	const liveAnnouncement = $derived(scrubAnnouncement || statusAnnouncement);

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
		statusAnnouncement =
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
			statusAnnouncement = '';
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
		node.addEventListener('pointerdown', clearScrub);
		return () => {
			node.removeEventListener('pointerleave', clearHover);
			node.removeEventListener('pointermove', clearScrub);
			node.removeEventListener('pointerdown', clearScrub);
		};
	});
</script>

<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />

{#snippet aboveMarks()}
	{#if showZeroLine}
		<Rule y={0} class="pointer-events-none stroke-line-strong [stroke-dasharray:3_3]" />
	{/if}
	{#if isLines}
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
	{:else}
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
	{/if}
{/snippet}

{#snippet highlight({ context: chart }: { context: ChartState<Day> })}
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
						opacity={isDimmed ? (isLines ? 0.3 : 0.35) : 1}
						class="lc-highlight-point stroke-panel stroke-2"
					/>
				{/each}
				{#if hoverView.hasTotalDot}
					<circle
						cx={hoverView.x}
						cy={hoverView.totalPlotY}
						r={isLines ? 3.5 : 3}
						opacity={resolvedSlice !== null ? (isLines ? 0.5 : 0.55) : 1}
						class="lc-highlight-point fill-ink stroke-panel stroke-2"
					/>
				{/if}
			{:else if series.parts.length === 0 && hoverView.hasTotalDot}
				<circle
					cx={hoverView.x}
					cy={hoverView.totalPlotY}
					r={isLines ? 3.5 : 3}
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
					opacity={resolvedSlice !== null ? (isLines ? 0.4 : 0.45) : 1}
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
			class={cn(
				'lc-tooltip-root pointer-events-none absolute z-20 rounded-panel border border-line bg-raised/95 px-2 py-1.5 text-caption text-ink shadow-float tabular-nums sm:px-2.5 sm:py-2',
				isLines ? 'min-w-36 max-w-64 sm:min-w-40' : 'min-w-32 max-w-52 sm:min-w-36'
			)}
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
						{#if isLines && parts.length > 0}
							<span class="inline-block h-0.5 w-2.5 shrink-0 rounded bg-ink" aria-hidden="true"
							></span>
						{/if}
						<span class="truncate font-medium text-ink">{resolvedTotalLabel}</span>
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
									class={cn(
										'inline-block shrink-0',
										isLines ? 'h-0.5 w-2.5 rounded' : 'size-2 rounded-mark'
									)}
									style:background-color={row.color}
									aria-hidden="true"
								></span>
								<span
									class={cn('truncate', isActive ? 'font-medium text-ink' : 'text-ink-secondary')}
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

<div bind:this={rootRef} class={cn('relative', className)}>
	<span class="sr-only" role="status" aria-live="polite">{liveAnnouncement}</span>
	{#if days.length > 0}
		<div
			role="slider"
			tabindex="0"
			data-chart-scrub
			aria-label={resolvedLabel}
			aria-valuemin={0}
			aria-valuemax={days.length - 1}
			aria-valuenow={scrubbedIndex ?? days.length - 1}
			aria-valuetext={scrubAnnouncement || undefined}
			onkeydown={handleScrubKeydown}
			onblur={() => {
				scrubbedIndex = null;
			}}
			class="pointer-events-none absolute inset-0 z-10 rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
		></div>
	{/if}
	{#if isLines}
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
			{aboveMarks}
			{highlight}
			{tooltip}
			props={{
				svg: { 'aria-label': resolvedLabel },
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
					{@const orderedSeries = bringToFront(
						chart.series.visibleSeries,
						(s) => s.key,
						resolvedSlice
					)}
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
		</LineChart>
	{:else}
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
			{aboveMarks}
			{highlight}
			{tooltip}
			props={{
				svg: { 'aria-label': resolvedLabel },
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
		</AreaChart>
	{/if}
</div>
