<!--
@component
Each period of the range as a column: what came in stacked above the line, by where it came
from, and what went out below it, by category; the savings rate of each period runs across as
a line. Pointing at or focusing a period shows a floating category breakdown beside the column;
hovering a legend item or segment highlights that category across all periods, clicking a segment
pins the highlight, and clicking the legend filters series (single click toggles, double click
isolates).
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
	import { approximate, percent, short } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowPeriod } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { periodName } from './table.js';
	import { GROUPS, incomeColor, PAID_BACK, spendingPartName } from './names.js';
	import {
		INCOME_PREFIX,
		incomeKey,
		overTimeBreakdown,
		overTimeDetail,
		overTimeKeys,
		overTimeRateOpacity,
		overTimeScale,
		overTimeSegmentOpacity,
		RATE_KEY,
		SPENDING_PREFIX,
		spendingKey
	} from './overTime.js';

	interface Props {
		periods: CashFlowPeriod[];
		/** The categories stacked below the line, and their colours. */
		colors: Map<string, string>;
		currency: string;
	}

	let { periods, colors, currency }: Props = $props();

	const uid = $props.id();
	const hintId = `${uid}-columns-hint`;

	let rootRef = $state<HTMLDivElement>();
	let svgRef = $state<SVGSVGElement>();
	let width = $state(640);
	let readoutWidth = $state(200);
	let readoutHeight = $state(160);
	let lastPointerType = 'mouse';

	const HEIGHT = 240;
	const TOP = 12;
	const BOTTOM = 22; // room for the names of the periods
	const LEFT = 44; // room for the amounts
	const RIGHT = 36; // room for the rate
	const PLOT = HEIGHT - TOP - BOTTOM;

	const parts = $derived([...colors.keys()].filter((name) => name !== PAID_BACK));
	const legendKeys = $derived(overTimeKeys(GROUPS, parts));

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
	let tappedPeriod = $state<number | null>(null);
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
		tappedPeriod = null;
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
	const activeColumn = $derived(shown ?? tappedPeriod ?? focusedPeriod);
	const keyboardIndex = $derived(focusedPeriod ?? Math.max(0, periods.length - 1));
	const activePeriod = $derived(periods[activeColumn ?? periods.length - 1] ?? periods.at(-1));
	const detail = $derived(
		activePeriod ? overTimeDetail(activePeriod, GROUPS, parts, hidden) : null
	);

	const hoverView = $derived.by(() => {
		if (activeColumn === null) return null;
		const column = columns[activeColumn];
		if (!column) return null;
		const period = column.period;
		const periodDetail = overTimeDetail(period, GROUPS, parts, hidden);
		const breakdown = overTimeBreakdown(period, GROUPS, parts, hidden, resolvedSeries);
		const placement = placeHoverReadout({
			anchorX: column.x + bar / 2,
			anchorY: TOP + PLOT / 2,
			width: readoutWidth || 200,
			height: readoutHeight || 160,
			plotLeft: LEFT,
			plotRight: Math.max(LEFT, width - RIGHT),
			plotTop: 4,
			plotBottom: HEIGHT - 4,
			containerLeft: 4,
			gap: Math.max(12, Math.ceil(bar / 2) + 8)
		});
		return { period, detail: periodDetail, breakdown, placement };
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

	function handleColumnClick(index: number) {
		if (lastPointerType === 'touch') {
			tappedPeriod = tappedPeriod === index ? null : index;
			return;
		}
		if (pinnedSeries !== null) {
			pinnedSeries = null;
			statusAnnouncement = t('chart.sliceUnpinnedStatus');
		}
	}

	function handleColumnFocus(index: number, event: FocusEvent) {
		const target = event.currentTarget;
		if (target instanceof Element && target.matches(':focus-visible')) {
			focusedPeriod = index;
		}
	}

	function handleColumnKeydown(index: number, event: KeyboardEvent) {
		if (event.key === 'ArrowLeft') {
			event.preventDefault();
			const next = Math.max(0, index - 1);
			focusedPeriod = next;
			svgRef?.querySelector<SVGRectElement>(`[data-period-hit="${next}"]`)?.focus();
		} else if (event.key === 'ArrowRight') {
			event.preventDefault();
			const next = Math.min(columns.length - 1, index + 1);
			focusedPeriod = next;
			svgRef?.querySelector<SVGRectElement>(`[data-period-hit="${next}"]`)?.focus();
		} else if (event.key === 'Home') {
			event.preventDefault();
			focusedPeriod = 0;
			svgRef?.querySelector<SVGRectElement>('[data-period-hit="0"]')?.focus();
		} else if (event.key === 'End') {
			event.preventDefault();
			const next = Math.max(0, columns.length - 1);
			focusedPeriod = next;
			svgRef?.querySelector<SVGRectElement>(`[data-period-hit="${next}"]`)?.focus();
		} else if (event.key === 'Enter' || event.key === ' ') {
			event.preventDefault();
			tappedPeriod = tappedPeriod === index ? null : index;
		}
	}

	function handleSegmentClick(key: string, index: number) {
		if (lastPointerType === 'touch') {
			tappedPeriod = tappedPeriod === index ? null : index;
			return;
		}
		togglePin(key);
	}

	function handleSegmentKeydown(key: string, event: KeyboardEvent) {
		if (event.key !== 'Enter' && event.key !== ' ') return;
		event.preventDefault();
		togglePin(key);
	}

	function handleWindowClick(event: MouseEvent) {
		if (pinnedSeries === null && tappedPeriod === null) return;
		const target = event.target;
		if (
			target instanceof Element &&
			rootRef?.contains(target) &&
			target.closest('[data-chart-slice], [data-period]')
		) {
			return;
		}
		const hadPin = pinnedSeries !== null;
		pinnedSeries = null;
		tappedPeriod = null;
		if (hadPin) statusAnnouncement = t('chart.sliceUnpinnedStatus');
	}

	function handleWindowKeydown(event: KeyboardEvent) {
		if (
			event.key === 'Escape' &&
			(pinnedSeries !== null || tappedPeriod !== null || focusedPeriod !== null)
		) {
			const hadPin = pinnedSeries !== null;
			pinnedSeries = null;
			tappedPeriod = null;
			focusedPeriod = null;
			if (hadPin) statusAnnouncement = t('chart.sliceUnpinnedStatus');
		}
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
			role="img"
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
						height={PLOT}
						fill="transparent"
						data-period={column.period.name}
						data-period-hit={index}
						role="button"
						tabindex={index === keyboardIndex ? 0 : -1}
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
							class="pointer-events-none fill-ink/[0.04] dark:fill-ink/[0.06]"
						/>
					{/if}
					{#each column.above as piece (piece.name)}
						{#if piece.height > 0}
							{@const key = incomeKey(piece.name)}
							{@const isActive = resolvedSeries === key}
							{@const isPinned = sliceHighlightEnabled && pinnedSeries === key}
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
									role="button"
									tabindex={-1}
									aria-pressed={isPinned}
									aria-label={isPinned
										? t('chart.sliceUnpin', { name: incomeGroupName(piece.name) })
										: t('chart.slicePin', { name: incomeGroupName(piece.name) })}
									class={cn(
										'cursor-pointer transition-opacity duration-150 focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus motion-reduce:transition-none',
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
									onkeydown={(event) => handleSegmentKeydown(key, event)}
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
							{@const isPinned = sliceHighlightEnabled && pinnedSeries === key}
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
									role="button"
									tabindex={-1}
									aria-pressed={isPinned}
									aria-label={isPinned
										? t('chart.sliceUnpin', { name: spendingPartName(piece.name) })
										: t('chart.slicePin', { name: spendingPartName(piece.name) })}
									class={cn(
										'cursor-pointer transition-opacity duration-150 focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus motion-reduce:transition-none',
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
									onkeydown={(event) => handleSegmentKeydown(key, event)}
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
								isColumnActive ? 'fill-ink font-medium' : 'fill-ink-muted'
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
				bind:offsetWidth={readoutWidth}
				bind:offsetHeight={readoutHeight}
				data-chart-readout
				class="pointer-events-none absolute z-20 min-w-44 max-w-[min(16rem,calc(100%-8px))] rounded-panel border border-line bg-raised/95 px-2.5 py-2 text-caption text-ink shadow-float tabular-nums sm:min-w-52 sm:max-w-72"
				style:left="{hoverView.placement.left}px"
				style:top="{hoverView.placement.top}px"
			>
				<div class="flex items-baseline justify-between gap-3">
					<span class="font-medium text-ink">{periodName(hoverView.period.name)}</span>
					{#if hoverView.detail.rate !== null}
						<span
							class={cn(
								'shrink-0 font-medium text-brand',
								resolvedSeries !== null && resolvedSeries !== RATE_KEY && 'opacity-55'
							)}
						>
							{percent(hoverView.detail.rate, 0)}
						</span>
					{/if}
				</div>
				{#if hoverView.detail.saved !== null}
					<div class="mt-0.5 flex items-baseline justify-between gap-3 text-ink-secondary">
						<span>{t('cashflow.savedShort')}</span>
						<Amount value={hoverView.detail.saved} {currency} places={0} class="text-ink" />
					</div>
				{/if}

				{#if hoverView.breakdown.empty && hoverView.detail.rate === null}
					<p class="mt-1.5 border-t border-line pt-1.5 text-ink-muted">
						{t('cashflow.overTimeEmptyPeriod')}
					</p>
				{/if}

				{#if hoverView.breakdown.income.length > 0}
					<div class="mt-1.5 border-t border-line pt-1.5">
						<div class="mb-0.5 flex items-baseline justify-between gap-3">
							<span class="font-medium text-ink-muted">{t('cashflow.cameIn')}</span>
							{#if hoverView.breakdown.incomeTotal !== null}
								<Amount
									value={hoverView.breakdown.incomeTotal}
									{currency}
									places={0}
									class="font-medium text-gain"
								/>
							{/if}
						</div>
						<ul class="grid gap-0.5">
							{#each hoverView.breakdown.income as row (row.key)}
								{@const isActive = resolvedSeries === row.key}
								{@const isDimmed = resolvedSeries !== null && !isActive}
								<li
									data-breakdown-key={row.key}
									data-highlighted={isActive ? 'true' : undefined}
									class={cn(
										'flex items-center justify-between gap-2 transition-opacity duration-150 motion-reduce:transition-none',
										isDimmed && 'opacity-45'
									)}
								>
									<span class="flex min-w-0 items-center gap-1.5">
										<span
											class="inline-block size-2 shrink-0 rounded-mark"
											style:background-color={incomeColor(row.name)}
											aria-hidden="true"
										></span>
										<span
											class={cn(
												'truncate',
												isActive ? 'font-medium text-ink' : 'text-ink-secondary'
											)}
										>
											{incomeGroupName(row.name)}
										</span>
									</span>
									<span class="flex shrink-0 items-baseline gap-1.5">
										<Amount
											value={row.amount}
											places={0}
											class={isActive ? 'font-medium text-ink' : 'text-ink'}
										/>
										<span class="min-w-11 text-right text-ink-muted">
											{row.share !== null ? percent(row.share, 1) : '—'}
										</span>
									</span>
								</li>
							{/each}
						</ul>
					</div>
				{/if}

				{#if hoverView.breakdown.spending.length > 0 || hoverView.breakdown.paidBack !== null}
					<div class="mt-1.5 border-t border-line pt-1.5">
						<div class="mb-0.5 flex items-baseline justify-between gap-3">
							<span class="font-medium text-ink-muted">{t('cashflow.wentOut')}</span>
							{#if hoverView.breakdown.spendingTotal !== null}
								<Amount
									value={hoverView.breakdown.spendingTotal}
									{currency}
									places={0}
									class="font-medium text-ink"
								/>
							{/if}
						</div>
						{#if hoverView.breakdown.spending.length > 0}
							<ul class="grid gap-0.5">
								{#each hoverView.breakdown.spending as row (row.key)}
									{@const isActive = resolvedSeries === row.key}
									{@const isDimmed = resolvedSeries !== null && !isActive}
									<li
										data-breakdown-key={row.key}
										data-highlighted={isActive ? 'true' : undefined}
										class={cn(
											'flex items-center justify-between gap-2 transition-opacity duration-150 motion-reduce:transition-none',
											isDimmed && 'opacity-45'
										)}
									>
										<span class="flex min-w-0 items-center gap-1.5">
											<span
												class="inline-block size-2 shrink-0 rounded-mark opacity-85"
												style:background-color={colors.get(row.name) ?? 'var(--data-other)'}
												aria-hidden="true"
											></span>
											<span
												class={cn(
													'truncate',
													isActive ? 'font-medium text-ink' : 'text-ink-secondary'
												)}
											>
												{spendingPartName(row.name)}
											</span>
										</span>
										<span class="flex shrink-0 items-baseline gap-1.5">
											<Amount
												value={row.amount}
												places={0}
												class={isActive ? 'font-medium text-ink' : 'text-ink'}
											/>
											<span class="min-w-11 text-right text-ink-muted">
												{row.share !== null ? percent(row.share, 1) : '—'}
											</span>
										</span>
									</li>
								{/each}
								{#if hoverView.breakdown.hiddenSpendingCount > 0}
									<li class="pt-0.5 text-ink-muted">
										{t('chart.moreSeries', { count: hoverView.breakdown.hiddenSpendingCount })}
									</li>
								{/if}
							</ul>
						{/if}
						{#if hoverView.breakdown.paidBack !== null}
							<div class="mt-0.5 flex items-baseline justify-between gap-2 text-ink-muted">
								<span class="truncate">{spendingPartName(PAID_BACK)}</span>
								<span class="flex shrink-0 items-baseline gap-1.5">
									<Amount
										value={hoverView.breakdown.paidBack}
										places={0}
										class="text-ink-secondary"
									/>
									<span class="min-w-11" aria-hidden="true"></span>
								</span>
							</div>
						{/if}
					</div>
				{/if}
			</div>
		{/if}
	</div>

	{#if detail}
		<p
			class="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-small text-ink-secondary"
			aria-live="polite"
		>
			<span class="font-medium text-ink">{periodName(detail.name)}</span>
			{#if detail.income !== null}
				<span
					>{t('cashflow.inShort')}
					<Amount value={detail.income} {currency} places={0} class="text-gain" /></span
				>
			{/if}
			{#if detail.spent !== null}
				<span
					>{t('cashflow.outShort')}
					<Amount value={detail.spent} {currency} places={0} class="text-ink" /></span
				>
			{/if}
			{#if detail.saved !== null}
				<span
					>{t('cashflow.savedShort')}
					<Amount value={detail.saved} {currency} places={0} class="text-ink" /></span
				>
			{/if}
			{#if detail.rate !== null}<span
					>{t('cashflow.rateShort')} <span class="text-brand">{percent(detail.rate, 0)}</span></span
				>{/if}
			{#if detail.rate_salary !== null}<span
					>{t('cashflow.onSalaryShort')}
					<span class="text-brand">{percent(detail.rate_salary, 0)}</span></span
				>{/if}
			{#if detail.rate_12 !== null}<span
					>{t('cashflow.twelveMonthRate')}
					<span class="text-brand">{percent(detail.rate_12, 0)}</span></span
				>{/if}
			{#if detail.rate_salary_12 !== null}<span
					>{t('cashflow.twelveMonthOnSalary')}
					<span class="text-brand">{percent(detail.rate_salary_12, 0)}</span></span
				>{/if}
		</p>
	{/if}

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
