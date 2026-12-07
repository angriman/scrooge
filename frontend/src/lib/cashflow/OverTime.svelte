<!--
@component
Each period of the range as a column: what came in stacked above the line, by where it came
from, and what went out below it, by category; the savings rate of each period runs across as
a line. Hovering or arrow-focusing a period shows a floating category breakdown beside the column;
clicking, tapping, or pressing Enter/Space on a column pins the readout as an interactive popover
with period focus, transaction links, and clickable spending categories; hovering a legend item or
segment highlights that category across all periods, clicking a segment pins the highlight, and
clicking the legend filters series (single click toggles, double click isolates).
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import SeriesLegend, { type SeriesLegendItem } from '#lib/charts/SeriesLegend.svelte';
	import {
		canHighlightSlices,
		placeHoverReadout,
		pruneSliceKey,
		resolveActiveSlice,
		togglePinnedSlice
	} from '#lib/charts/netWorth.js';
	import { pruneHidden } from '#lib/charts/seriesFilter.js';
	import { incomeGroupName } from '#lib/design/data.js';
	import { month as monthName } from '#lib/format/date.js';
	import { approximate, short } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowPeriod } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import OverTimeReadout from './OverTimeReadout.svelte';
	import { periodName } from './table.js';
	import { GROUPS, incomeColor, PAID_BACK, spendingPartName } from './names.js';
	import {
		canFocusPeriod,
		INCOME_PREFIX,
		incomeKey,
		overTimeBreakdown,
		overTimeDetail,
		overTimeKeys,
		overTimePeriodStatus,
		overTimeRateOpacity,
		overTimeScale,
		overTimeSegmentOpacity,
		periodDateBounds,
		RATE_KEY,
		SPENDING_PREFIX,
		spendingKey,
		type PeriodBounds
	} from './overTime.js';

	interface Props {
		periods: CashFlowPeriod[];
		/** The categories stacked below the line, and their colours. */
		colors: Map<string, string>;
		currency: string;
		/** Whether salary-based savings rates are enabled (from `scrooge.yaml`). */
		salaryMetrics?: boolean;
		/** Active Cash Flow range bounds used to clamp partial periods and suppress no-op Focus actions. */
		rangeFirst?: string | null;
		rangeLast?: string | null;
		through?: string | null;
		/** Spending category currently open in the period-scoped SidePanel, if any. */
		selectedCategory?: { category: string; period: string } | null;
		/** Focus Cash Flow on a specific period column. */
		onfocusPeriod?: (period: CashFlowPeriod) => void;
		/** Open period-scoped category details in the SidePanel. */
		onselectCategory?: (category: string, period: CashFlowPeriod, trigger: HTMLElement) => void;
		/** Build the `/transactions` link scoped to a period's exact bounds. */
		transactionsHref?: (bounds: PeriodBounds) => string;
	}

	let {
		periods,
		colors,
		currency,
		salaryMetrics = true,
		rangeFirst = null,
		rangeLast = null,
		through = null,
		selectedCategory = null,
		onfocusPeriod,
		onselectCategory,
		transactionsHref
	}: Props = $props();

	const uid = $props.id();
	const hintId = `${uid}-columns-hint`;
	const OVERLAY_SELECTOR =
		'[role="dialog"]:not([data-state="closed"]), [role="alertdialog"]:not([data-state="closed"]), [data-popover-content]:not([data-state="closed"]), [data-select-content]:not([data-state="closed"])';

	let rootRef = $state<HTMLDivElement>();
	let svgRef = $state<SVGSVGElement>();
	let readoutRef = $state<HTMLDivElement>();
	let width = $state(640);
	let readoutWidth = $state(256);
	let readoutHeight = $state(220);
	let lastPointerType = 'mouse';
	let suppressNextColumnFocus = false;

	const HEIGHT = 240;
	const TOP = 12;
	const BOTTOM = 22; // room for the names of the periods
	const LEFT = 44; // room for the amounts
	const RIGHT = 36; // room for the rate
	const PLOT = HEIGHT - TOP - BOTTOM;

	const parts = $derived([...colors.keys()].filter((name) => name !== PAID_BACK));
	const legendKeys = $derived(overTimeKeys(GROUPS, parts));
	const activeRange = $derived({ first: rangeFirst, last: rangeLast, through });

	let hidden = $state<ReadonlySet<string>>(new Set());
	$effect.pre(() => {
		const current = untrack(() => hidden);
		const next = pruneHidden(legendKeys, current);
		if (next !== current) hidden = next;
	});

	const layout = $derived(
		overTimeScale(periods, GROUPS, parts, hidden, { top: TOP, bottom: BOTTOM, height: HEIGHT })
	);
	const visibleSeriesKeys = $derived([
		...layout.visibleGroups.map(incomeKey),
		...layout.visibleParts.map(spendingKey),
		...(layout.showRate ? [RATE_KEY] : [])
	]);
	const sliceHighlightEnabled = $derived(canHighlightSlices(visibleSeriesKeys));

	const step = $derived(Math.max(0, width - LEFT - RIGHT) / Math.max(1, periods.length));
	const bar = $derived(Math.max(3, Math.min(36, step * 0.6)));

	const columns = $derived(
		periods.map((period, index) => {
			const x = LEFT + step * index + (step - bar) / 2;
			let up = layout.zero;
			const above = layout.visibleGroups.map((group) => {
				const height = Math.max(0, approximate(period.earned_by[group] ?? '0')) * layout.scale;
				up -= height;
				return { name: group, y: up, height, fill: incomeColor(group) };
			});
			let down = layout.zero;
			const below = layout.visibleParts.map((name) => {
				const height = Math.max(0, approximate(period.spent_by[name] ?? '0')) * layout.scale;
				const y = down;
				down += height;
				return { name, y, height, fill: colors.get(name) ?? 'var(--data-other)' };
			});
			return { period, x, above, below };
		})
	);
	// The rate of each period, from no saving (the line) to all of it saved (the top).
	const rate = $derived(
		layout.showRate
			? periods.map((period, index) => {
					const value =
						period.rate === null ? null : Math.min(100, Math.max(0, approximate(period.rate)));
					return value === null
						? null
						: {
								x: LEFT + step * index + step / 2,
								y: layout.zero - ((layout.zero - TOP) * value) / 100
							};
				})
			: []
	);
	const path = $derived(
		rate
			.map((point, index) => (point ? `${rate[index - 1] ? 'L' : 'M'}${point.x},${point.y}` : ''))
			.join('')
	);
	const label = (name: string) =>
		/^\d{4}-\d{2}$/.test(name)
			? monthName(`${name}-01`).replace(/ \d{4}$/, '')
			: name.replace(/^\d{4}-/, '');
	// Names every few columns when they would crowd.
	const every = $derived(Math.ceil(42 / Math.max(1, step)));

	let shown = $state<number | null>(null);
	let pinnedPeriod = $state<number | null>(null);
	let focusedPeriod = $state<number | null>(null);
	let hoveredSeries = $state<string | null>(null);
	let legendHovered = $state<string | null>(null);
	let pinnedSeries = $state<string | null>(null);
	let statusAnnouncement = $state('');

	$effect.pre(() => {
		void periods;
		void colors;
		void currency;
		shown = null;
		pinnedPeriod = null;
		focusedPeriod = null;
		hoveredSeries = null;
		pinnedSeries = null;
		legendHovered = null;
		statusAnnouncement = '';
	});

	$effect.pre(() => {
		const keys = visibleSeriesKeys;
		const currentPinned = untrack(() => pinnedSeries);
		const nextPinned = pruneSliceKey(keys, currentPinned);
		if (nextPinned !== currentPinned) pinnedSeries = nextPinned;

		const currentHovered = untrack(() => hoveredSeries);
		const nextHovered = pruneSliceKey(keys, currentHovered);
		if (nextHovered !== currentHovered) hoveredSeries = nextHovered;

		const currentLegend = untrack(() => legendHovered);
		const nextLegend = pruneSliceKey(keys, currentLegend);
		if (nextLegend !== currentLegend) legendHovered = nextLegend;
	});

	const resolvedSeries = $derived(
		resolveActiveSlice(visibleSeriesKeys, pinnedSeries, hoveredSeries ?? legendHovered, null)
	);
	const isPinned = $derived(pinnedPeriod !== null);
	// Keep the pinned readout anchored while moving the pointer across neighboring bars into it.
	const activeColumn = $derived(pinnedPeriod ?? shown ?? focusedPeriod);
	const keyboardIndex = $derived(focusedPeriod ?? pinnedPeriod ?? Math.max(0, periods.length - 1));

	const hoverView = $derived.by(() => {
		if (activeColumn === null) return null;
		const column = columns[activeColumn];
		if (!column) return null;
		const period = column.period;
		const periodDetail = overTimeDetail(period, GROUPS, parts, hidden, salaryMetrics);
		const breakdown = overTimeBreakdown(period, GROUPS, parts, hidden, resolvedSeries);
		const bounds = periodDateBounds(period, activeRange);
		const canFocus = Boolean(onfocusPeriod && canFocusPeriod(period, activeRange));
		const txHref = transactionsHref ? transactionsHref(bounds) : null;
		const placement = placeHoverReadout({
			anchorX: column.x + bar / 2,
			anchorY: TOP + PLOT / 2,
			width: readoutWidth || 256,
			height: readoutHeight || 220,
			plotLeft: LEFT,
			plotRight: Math.max(LEFT, width - RIGHT),
			plotTop: 4,
			plotBottom: HEIGHT - 4,
			containerLeft: 4,
			gap: Math.max(12, Math.ceil(bar / 2) + 8)
		});
		return { period, detail: periodDetail, breakdown, canFocus, txHref, placement };
	});

	const legendItems = $derived<SeriesLegendItem[]>([
		...GROUPS.map((group) => ({
			key: incomeKey(group),
			label: incomeGroupName(group),
			color: incomeColor(group)
		})),
		...parts.map((name) => ({
			key: spendingKey(name),
			label: spendingPartName(name),
			color: colors.get(name) ?? 'var(--data-other)',
			swatchClass: 'opacity-85'
		})),
		{
			key: RATE_KEY,
			label: t('cashflow.savingsRate'),
			color: 'var(--brand)',
			kind: 'line'
		}
	]);

	function seriesLabel(key: string): string {
		if (key === RATE_KEY) return t('cashflow.savingsRate');
		if (key.startsWith(INCOME_PREFIX)) return incomeGroupName(key.slice(INCOME_PREFIX.length));
		if (key.startsWith(SPENDING_PREFIX)) return spendingPartName(key.slice(SPENDING_PREFIX.length));
		return key;
	}

	function togglePin(key: string) {
		const next = togglePinnedSlice(visibleSeriesKeys, pinnedSeries, key);
		if (next === pinnedSeries) return;
		pinnedSeries = next;
		statusAnnouncement =
			next !== null
				? t('chart.slicePinnedStatus', { name: seriesLabel(next) })
				: t('chart.sliceUnpinnedStatus');
	}

	function focusColumnSilently(index: number) {
		suppressNextColumnFocus = true;
		svgRef?.querySelector<SVGRectElement>(`[data-period-hit="${index}"]`)?.focus();
		suppressNextColumnFocus = false;
	}

	function togglePinPeriod(index: number) {
		if (pinnedPeriod === index) {
			pinnedPeriod = null;
			return;
		}
		pinnedPeriod = index;
		const period = periods[index];
		if (period) {
			statusAnnouncement = t('cashflow.overTimePinnedStatus', {
				period: periodName(period.name)
			});
		}
	}

	function closePinnedReadout() {
		const index = pinnedPeriod;
		pinnedPeriod = null;
		focusedPeriod = null;
		shown = null;
		if (index !== null) focusColumnSilently(index);
	}

	function handleColumnClick(index: number) {
		if (lastPointerType === 'touch') {
			togglePinPeriod(index);
			return;
		}
		if (pinnedSeries !== null) {
			pinnedSeries = null;
			statusAnnouncement = t('chart.sliceUnpinnedStatus');
			return;
		}
		togglePinPeriod(index);
	}

	function announcePeriod(index: number) {
		const period = periods[index];
		if (!period) return;
		statusAnnouncement = overTimePeriodStatus(
			period,
			GROUPS,
			parts,
			hidden,
			currency,
			salaryMetrics
		);
	}

	function handleColumnFocus(index: number, event: FocusEvent) {
		if (suppressNextColumnFocus) return;
		const target = event.currentTarget;
		if (target instanceof Element && target.matches(':focus-visible')) {
			focusedPeriod = index;
			announcePeriod(index);
		}
	}

	function handleColumnKeydown(index: number, event: KeyboardEvent) {
		if (event.key === 'ArrowLeft') {
			event.preventDefault();
			pinnedPeriod = null;
			const next = Math.max(0, index - 1);
			focusedPeriod = next;
			announcePeriod(next);
			svgRef?.querySelector<SVGRectElement>(`[data-period-hit="${next}"]`)?.focus();
		} else if (event.key === 'ArrowRight') {
			event.preventDefault();
			pinnedPeriod = null;
			const next = Math.min(columns.length - 1, index + 1);
			focusedPeriod = next;
			announcePeriod(next);
			svgRef?.querySelector<SVGRectElement>(`[data-period-hit="${next}"]`)?.focus();
		} else if (event.key === 'Home') {
			event.preventDefault();
			pinnedPeriod = null;
			focusedPeriod = 0;
			announcePeriod(0);
			svgRef?.querySelector<SVGRectElement>('[data-period-hit="0"]')?.focus();
		} else if (event.key === 'End') {
			event.preventDefault();
			pinnedPeriod = null;
			const next = Math.max(0, columns.length - 1);
			focusedPeriod = next;
			announcePeriod(next);
			svgRef?.querySelector<SVGRectElement>(`[data-period-hit="${next}"]`)?.focus();
		} else if (event.key === 'Enter' || event.key === ' ') {
			event.preventDefault();
			togglePinPeriod(index);
		}
	}

	function handleSegmentClick(key: string, index: number) {
		if (lastPointerType === 'touch') {
			togglePinPeriod(index);
			return;
		}
		togglePin(key);
	}

	function handleWindowClick(event: MouseEvent) {
		if (pinnedSeries === null && pinnedPeriod === null) return;
		const target = event.target;
		if (target instanceof Element) {
			if (
				rootRef?.contains(target) &&
				target.closest('[data-chart-slice], [data-period], [data-chart-readout]')
			) {
				return;
			}
			if (target.closest(OVERLAY_SELECTOR)) {
				return;
			}
		}
		const hadPin = pinnedSeries !== null;
		pinnedSeries = null;
		pinnedPeriod = null;
		if (hadPin) statusAnnouncement = t('chart.sliceUnpinnedStatus');
	}

	function handleWindowKeydown(event: KeyboardEvent) {
		if (event.key !== 'Escape' || event.defaultPrevented) return;
		if (pinnedSeries === null && pinnedPeriod === null && focusedPeriod === null) return;
		if (typeof document !== 'undefined' && document.querySelector(OVERLAY_SELECTOR)) return;

		const restoreIndex =
			pinnedPeriod !== null &&
			typeof document !== 'undefined' &&
			document.activeElement instanceof Element &&
			readoutRef?.contains(document.activeElement)
				? pinnedPeriod
				: null;
		const hadPin = pinnedSeries !== null;
		pinnedSeries = null;
		pinnedPeriod = null;
		focusedPeriod = null;
		shown = null;
		statusAnnouncement = hadPin ? t('chart.sliceUnpinnedStatus') : '';
		if (restoreIndex !== null) focusColumnSilently(restoreIndex);
	}

	$effect(() => {
		const node = rootRef;
		if (!node) return;
		const trackPointer = (event: PointerEvent) => {
			lastPointerType = event.pointerType;
		};
		const clearHover = () => {
			shown = null;
			hoveredSeries = null;
		};
		node.addEventListener('pointerdown', trackPointer);
		node.addEventListener('pointerleave', clearHover);
		return () => {
			node.removeEventListener('pointerdown', trackPointer);
			node.removeEventListener('pointerleave', clearHover);
		};
	});
</script>

<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />

<div bind:this={rootRef} bind:clientWidth={width}>
	<span class="sr-only" role="status" aria-live="polite">{statusAnnouncement}</span>
	<span id={hintId} class="sr-only">{t('cashflow.overTimeColumnHint')}</span>

	<div class="relative">
		<svg
			bind:this={svgRef}
			viewBox="0 0 {width} {HEIGHT}"
			class="block h-[240px] w-full"
			role="group"
			aria-label={t('cashflow.overTimeAria')}
		>
			{#if layout.showHighestTick}
				<text x={LEFT - 6} y={TOP + 4} text-anchor="end" class="fill-ink-muted text-caption"
					>{short(String(layout.highest))}</text
				>
			{/if}
			{#if layout.showLowestTick}
				<text x={LEFT - 6} y={HEIGHT - BOTTOM} text-anchor="end" class="fill-ink-muted text-caption"
					>−{short(String(layout.lowest))}</text
				>
			{/if}
			{#if layout.showRate}
				<text
					x={width - RIGHT + 6}
					y={TOP + 4}
					opacity={overTimeRateOpacity(activeColumn, resolvedSeries)}
					class="fill-brand text-caption transition-opacity duration-150 motion-reduce:transition-none"
					>100%</text
				>
			{/if}
			{#each columns as column, index (column.period.name)}
				{@const isColumnActive = activeColumn === index}
				{@const isColumnPinned = pinnedPeriod === index}
				<g
					role="presentation"
					onpointerenter={(event) => {
						if (event.pointerType !== 'touch') shown = index;
					}}
					onpointerleave={(event) => {
						if (event.pointerType !== 'touch' && shown === index) shown = null;
					}}
				>
					<rect
						x={LEFT + step * index}
						y={TOP}
						width={step}
						height={PLOT + BOTTOM}
						fill="transparent"
						data-period={column.period.name}
						data-period-hit={index}
						role="button"
						tabindex={index === keyboardIndex ? 0 : -1}
						aria-expanded={isColumnPinned}
						aria-label={t('cashflow.overTimeColumnAria', {
							period: periodName(column.period.name)
						})}
						aria-describedby={hintId}
						class="cursor-pointer focus:outline-none focus-visible:stroke-focus focus-visible:stroke-2"
						onclick={() => handleColumnClick(index)}
						onfocus={(event) => handleColumnFocus(index, event)}
						onblur={() => {
							if (focusedPeriod === index) focusedPeriod = null;
						}}
						onkeydown={(event) => handleColumnKeydown(index, event)}
					/>
					{#if isColumnActive}
						<rect
							x={LEFT + step * index + 1}
							y={TOP}
							width={Math.max(0, step - 2)}
							height={PLOT}
							rx="3"
							class={cn(
								'pointer-events-none',
								isColumnPinned
									? 'fill-brand/[0.08] stroke-brand/35 stroke-1'
									: 'fill-ink/[0.04] dark:fill-ink/[0.06]'
							)}
						/>
					{/if}
					{#each column.above as piece (piece.name)}
						{#if piece.height > 0}
							{@const key = incomeKey(piece.name)}
							{@const isActive = resolvedSeries === key}
							{@const showStroke = isActive && (activeColumn === null || isColumnActive)}
							{#if sliceHighlightEnabled}
								<rect
									x={column.x}
									y={piece.y}
									width={bar}
									height={piece.height}
									fill={piece.fill}
									opacity={overTimeSegmentOpacity(key, index, activeColumn, resolvedSeries, 1)}
									data-chart-slice={key}
									data-period={column.period.name}
									role="presentation"
									class={cn(
										'cursor-pointer transition-opacity duration-150 motion-reduce:transition-none',
										showStroke && 'stroke-ink stroke-[1.25]'
									)}
									onpointerenter={(event) => {
										if (event.pointerType !== 'touch') hoveredSeries = key;
									}}
									onpointerleave={(event) => {
										if (event.pointerType !== 'touch' && hoveredSeries === key) {
											hoveredSeries = null;
										}
									}}
									onclick={() => handleSegmentClick(key, index)}
								/>
							{:else}
								<rect
									x={column.x}
									y={piece.y}
									width={bar}
									height={piece.height}
									fill={piece.fill}
									opacity={overTimeSegmentOpacity(key, index, activeColumn, resolvedSeries, 1)}
									class="pointer-events-none transition-opacity duration-150 motion-reduce:transition-none"
								/>
							{/if}
						{/if}
					{/each}
					{#each column.below as piece (piece.name)}
						{#if piece.height > 0}
							{@const key = spendingKey(piece.name)}
							{@const isActive = resolvedSeries === key}
							{@const showStroke = isActive && (activeColumn === null || isColumnActive)}
							{#if sliceHighlightEnabled}
								<rect
									x={column.x}
									y={piece.y}
									width={bar}
									height={piece.height}
									fill={piece.fill}
									opacity={overTimeSegmentOpacity(key, index, activeColumn, resolvedSeries, 0.85)}
									data-chart-slice={key}
									data-period={column.period.name}
									role="presentation"
									class={cn(
										'cursor-pointer transition-opacity duration-150 motion-reduce:transition-none',
										showStroke && 'stroke-ink stroke-[1.25]'
									)}
									onpointerenter={(event) => {
										if (event.pointerType !== 'touch') hoveredSeries = key;
									}}
									onpointerleave={(event) => {
										if (event.pointerType !== 'touch' && hoveredSeries === key) {
											hoveredSeries = null;
										}
									}}
									onclick={() => handleSegmentClick(key, index)}
								/>
							{:else}
								<rect
									x={column.x}
									y={piece.y}
									width={bar}
									height={piece.height}
									fill={piece.fill}
									opacity={overTimeSegmentOpacity(key, index, activeColumn, resolvedSeries, 0.85)}
									class="pointer-events-none transition-opacity duration-150 motion-reduce:transition-none"
								/>
							{/if}
						{/if}
					{/each}
					{#if index % every === 0 || index === columns.length - 1}
						<text
							x={column.x + bar / 2}
							y={HEIGHT - 6}
							text-anchor="middle"
							opacity={activeColumn === null || isColumnActive ? 1 : 0.45}
							class={cn(
								'pointer-events-none text-caption transition-opacity duration-150 motion-reduce:transition-none',
								isColumnPinned
									? 'fill-brand font-medium'
									: isColumnActive
										? 'fill-ink font-medium'
										: 'fill-ink-muted'
							)}
						>
							{label(column.period.name)}
						</text>
					{/if}
				</g>
			{/each}
			<line
				x1={LEFT}
				x2={width - RIGHT}
				y1={layout.zero}
				y2={layout.zero}
				class="pointer-events-none stroke-line-strong"
			/>
			{#if layout.showRate}
				<path
					d={path}
					fill="none"
					class="pointer-events-none stroke-brand transition-opacity duration-150 motion-reduce:transition-none"
					stroke-width={resolvedSeries === RATE_KEY ? 2.75 : 2}
					stroke-linejoin="round"
					opacity={overTimeRateOpacity(activeColumn, resolvedSeries)}
				/>
				{#each rate as point, index (index)}
					{#if point}
						<circle
							cx={point.x}
							cy={point.y}
							r={activeColumn === index || resolvedSeries === RATE_KEY ? 4 : 2.5}
							opacity={overTimeRateOpacity(activeColumn, resolvedSeries)}
							class="pointer-events-none fill-brand transition-opacity duration-150 motion-reduce:transition-none"
						/>
					{/if}
				{/each}
			{/if}
		</svg>

		{#if hoverView}
			<div
				bind:this={readoutRef}
				bind:offsetWidth={readoutWidth}
				bind:offsetHeight={readoutHeight}
				data-chart-readout
				data-pinned={isPinned ? 'true' : undefined}
				role={isPinned ? 'region' : undefined}
				aria-label={isPinned
					? t('cashflow.overTimePinnedAria', { period: periodName(hoverView.period.name) })
					: undefined}
				class={cn(
					'absolute z-20 min-w-52 max-w-[min(19rem,calc(100%-8px))] rounded-panel border bg-raised/95 px-3 py-2.5 text-caption text-ink shadow-float tabular-nums sm:min-w-64 sm:max-w-80',
					isPinned
						? 'pointer-events-auto flex max-h-[min(28rem,70dvh)] flex-col overflow-hidden border-line-strong'
						: 'pointer-events-none border-line'
				)}
				style:left="{hoverView.placement.left}px"
				style:top="{hoverView.placement.top}px"
			>
				<OverTimeReadout
					periodName={periodName(hoverView.period.name)}
					detail={hoverView.detail}
					breakdown={hoverView.breakdown}
					{colors}
					{currency}
					activeSeries={resolvedSeries}
					pinned={isPinned}
					selectedCategory={selectedCategory && selectedCategory.period === hoverView.period.name
						? selectedCategory.category
						: null}
					canFocus={hoverView.canFocus}
					transactionsHref={hoverView.txHref}
					onfocus={onfocusPeriod
						? () => {
								const target = hoverView.period;
								pinnedPeriod = null;
								shown = null;
								onfocusPeriod(target);
							}
						: undefined}
					onselectCategory={onselectCategory
						? (category, trigger) => onselectCategory(category, hoverView.period, trigger)
						: undefined}
					onclose={closePinnedReadout}
				/>
			</div>
		{/if}
	</div>

	<SeriesLegend
		items={legendItems}
		{hidden}
		highlighted={resolvedSeries}
		pinned={pinnedSeries !== null}
		onhover={(key) => (legendHovered = key)}
		onchange={(next) => (hidden = next)}
		label={t('chart.legendAria')}
		class="mt-3"
	/>
</div>
