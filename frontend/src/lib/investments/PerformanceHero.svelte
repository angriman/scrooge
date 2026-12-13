<!--
@component
Portfolio Performance & Value hero card: merges headline portfolio value, cumulative TWR %,
MWR %, gain, net flows, account filtering, and benchmark comparisons into one fixed-height card
with a segmented toggle between:
- TWR % (default): cumulative portfolio TWR % + selected benchmark % returns
- Absolute: portfolio value vs net invested in display currency
- Attribution: cumulative gain attribution by holding, by account, or total, with Top N and
  interactive legend filters
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Info from '@lucide/svelte/icons/info';
	import Minus from '@lucide/svelte/icons/minus';
	import Plus from '@lucide/svelte/icons/plus';
	import { Popover } from 'bits-ui';
	import type { Day as ChartDay } from '#lib/charts/NetWorthChart.svelte';
	import PerformanceChart from '#lib/charts/PerformanceChart.svelte';
	import SeriesLegend from '#lib/charts/SeriesLegend.svelte';
	import { netWorthChartLabel, placeHoverReadout } from '#lib/charts/netWorth.js';
	import { nearestXIndex, resolveScrubIndex } from '#lib/charts/scrub.js';
	import { benchmarkColor } from '#lib/design/data.js';
	import { day, daysBetween } from '#lib/format/date.js';
	import {
		currencySymbol,
		direction,
		money,
		shortSigned,
		signed,
		signedPercent,
		sum
	} from '#lib/format/number.js';
	import { joinList, t } from '#lib/i18n/index.svelte.js';
	import { fetchLatestPrices } from '#lib/prices.js';
	import type { Day, PortfolioPerformanceReport, PricesStatusSummary } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import HeroHeader from '#lib/ui/HeroHeader.svelte';
	import PriceFreshnessControl from '#lib/ui/PriceFreshnessControl.svelte';
	import RangePicker from '#lib/ui/RangePicker.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { directionTone } from '#lib/ui/tone.js';
	import AccountsPicker from './AccountsPicker.svelte';
	import BaselinePicker from './BaselinePicker.svelte';
	import { baselineLabel } from './baselines.js';
	import {
		absolutePlot,
		benchmarkDelta,
		cumulativeGain,
		formatCurrencyTick,
		formatReturnTick,
		missingBenchmarksNote,
		mwrPer,
		over,
		twrPlot,
		twrSinceNote,
		type ChartMode,
		type Range
	} from './performance.js';
	import {
		attributionOverlayColors,
		clampTop,
		contributionAt,
		isDefaultSelection,
		MAX_TOP,
		MIN_TOP,
		parseTop,
		shownTwrAt,
		sliceColors,
		sliceLabel,
		toChartSeries,
		TOP_PRESETS,
		type PerfBreakdown
	} from './portfolioPerformance.js';

	interface Props {
		report: PortfolioPerformanceReport;
		range: Range;
		ranges: readonly { value: string; label: string }[];
		years?: readonly string[];
		selectedRange: string;
		showRangePicker?: boolean;
		mode: ChartMode;
		onmode: (mode: ChartMode) => void;
		by: PerfBreakdown;
		onby: (by: PerfBreakdown) => void;
		top: number;
		ontop: (top: number) => void;
		onaccounts: (accountsParam: string | null) => void;
		compareSelected: readonly string[];
		owner: string | null;
		peopleCount: number;
		/** Session token when prices can be fetched from the server; null in read-only mode. */
		token?: string | null;
		onrange: (value: string) => void;
		oncompare: (next: string | null) => void;
		/** Called after prices are fetched so the page reloads its figures. */
		onfetched?: () => Promise<void> | void;
		loading?: boolean;
		/** Latest stored market price/FX date for the freshness popover. */
		latestPriceDate?: Day | null;
		/** Persisted market-data refresh settings and last-check metadata. */
		priceStatus?: PricesStatusSummary | null;
		/** Whether manual price refreshes are allowed (`!read_only && session.prices`). */
		canFetchPrices?: boolean;
		/** True while a manual or background market-data refresh is in flight. */
		refreshingPrices?: boolean;
		/** Link to Settings -> System to change auto-refresh settings. */
		priceSettingsHref?: string;
		/** Triggered when clicking the hero refresh icon button. */
		onrefreshprices?: () => void;
	}

	let {
		report,
		range,
		ranges,
		years = [],
		selectedRange,
		showRangePicker = true,
		mode,
		onmode,
		by,
		onby,
		top,
		ontop,
		onaccounts,
		compareSelected,
		owner,
		peopleCount,
		token = null,
		onrange,
		oncompare,
		onfetched,
		loading = false,
		latestPriceDate,
		priceStatus = null,
		canFetchPrices,
		refreshingPrices = false,
		priceSettingsHref,
		onrefreshprices
	}: Props = $props();

	const modeOptions = $derived([
		{ value: 'twr' as const, label: t('investments.chartModeTwr') },
		{ value: 'absolute' as const, label: t('investments.chartModeAbsolute') },
		{ value: 'attribution' as const, label: t('investments.chartModeAttribution') }
	]);

	const attrBreakdowns = $derived([
		{ value: 'holding' as const, label: t('investments.perfByHolding') },
		{ value: 'account' as const, label: t('investments.perfByAccount') },
		{ value: 'total' as const, label: t('overview.total') }
	]);

	const currency = $derived(report.currency);
	const unit = $derived(currencySymbol(currency));
	const totals = $derived(report.totals);
	const choices = $derived(report.accounts);
	const multiplePeople = $derived(peopleCount > 1 && !owner);
	const hasIncludedAccounts = $derived(choices.some((choice) => choice.included));
	const isDefaultAccounts = $derived(isDefaultSelection(choices));
	const series = $derived(report.series);
	const baselines = $derived(report.baselines);

	const heroTitle = $derived(
		peopleCount < 2
			? t('investments.portfolioTitle')
			: owner
				? t('investments.ownerPortfolioTitle', { owner })
				: t('investments.householdPortfolioTitle')
	);

	// Attribution mode state & derived series
	let attrHidden = $state<ReadonlySet<string>>(new Set());
	let attrHovered = $state<ChartDay | null>(null);
	let pinnedSlice = $state<string | null>(null);
	let activeSlice = $state<string | null>(null);
	let legendHovered = $state<string | null>(null);
	let topOpen = $state(false);
	let notesOpen = $state(false);
	let twrInfoOpen = $state(false);

	$effect.pre(() => {
		void by;
		void top;
		void report;
		void range;
		void mode;
		attrHidden = new Set();
		attrHovered = null;
		pinnedSlice = null;
		activeSlice = null;
		legendHovered = null;
	});

	const attrData = $derived(toChartSeries(report, by, top));
	const attrSlices = $derived(attrData.slices);
	const attrSeries = $derived(attrData.series);
	const attrColors = $derived(sliceColors(attrSlices));
	const attrByKey = $derived(new Map(attrSlices.map((slice) => [slice.key, slice])));
	const attrNameOf = $derived((key: string) => {
		const found = attrByKey.get(key);
		return found ? sliceLabel(found, attrSlices, multiplePeople) : key;
	});
	const attrVisibleSlices = $derived(attrSlices.filter((slice) => !attrHidden.has(slice.key)));
	const attrLastIndex = $derived(Math.max(0, attrSeries.total.length - 1));
	const attrAt = $derived(attrHovered?.index ?? attrLastIndex);
	const attrHeadlineGain = $derived.by(() => {
		if (!attrSeries.total.length) return null;
		if (!attrHidden.size) return attrSeries.total[attrAt];
		return sum(attrVisibleSlices.map((slice) => slice.values[attrAt]));
	});
	const attrActiveReturn = $derived(
		shownTwrAt(report, attrSlices, attrHidden, attrHovered ? attrHovered.index : null)
	);
	const attrActiveTotalReturns = $derived.by((): readonly (string | null)[] => {
		if (attrHidden.size === 0) return report.returns;
		if (attrVisibleSlices.length === 1) return attrVisibleSlices[0].returns;
		return [];
	});
	const attrSliceReturns = $derived(new Map(attrSlices.map((slice) => [slice.key, slice.returns])));
	const attrOverlayColors = $derived(attributionOverlayColors(baselines, attrColors));
	const attrOverlays = $derived(
		baselines.map((baseline, index) => ({
			key: baseline.key,
			label: baselineLabel(baseline.key),
			color: attrOverlayColors.get(baseline.key) ?? benchmarkColor(index),
			values: baseline.values,
			returns: baseline.returns
		}))
	);
	const attrLegendItems = $derived(
		attrSlices.map((slice) => ({
			key: slice.key,
			label: attrNameOf(slice.key),
			color: attrColors.get(slice.key) ?? 'var(--data-other)',
			value: shortSigned(slice.values[attrAt]),
			note: contributionAt(report, slice, attrAt),
			kind: 'line' as const
		}))
	);

	const shownTitle = $derived(
		mode === 'attribution' && attrHidden.size > 0
			? attrHidden.size <= attrVisibleSlices.length
				? t('overview.without', {
						title: heroTitle,
						excluded: joinList([...attrHidden].map(attrNameOf))
					})
				: joinList(attrVisibleSlices.map((slice) => attrNameOf(slice.key)))
			: heroTitle
	);

	const attrChartLabel = $derived(
		netWorthChartLabel(
			shownTitle,
			by,
			attrVisibleSlices.length > 0 && attrHidden.size <= attrVisibleSlices.length,
			report.first,
			report.last
		)
	);

	const activeSince = $derived(
		mode === 'attribution' ? attrActiveReturn.twrSince : (totals?.twr_since ?? null)
	);
	const span = $derived(
		totals && report.first && report.last ? over(range, report.first, report.last, activeSince) : ''
	);
	const sinceNote = $derived(totals ? twrSinceNote(report.first, activeSince) : null);
	const infoNotes = $derived([...(sinceNote ? [sinceNote] : []), ...report.notes]);
	const missingNote = $derived(missingBenchmarksNote(report.missing_baselines));

	let fetching = $state(false);
	let fetchErrors = $state<string[]>([]);
	$effect.pre(() => {
		void range;
		void compareSelected;
		fetchErrors = [];
	});

	const canRefreshHero = $derived(canFetchPrices ?? Boolean(token));
	const heroRefreshing = $derived(fetching || refreshingPrices);
	const freshnessDate = $derived(latestPriceDate !== undefined ? latestPriceDate : report.last);

	function handleHeroRefresh() {
		if (onrefreshprices) {
			onrefreshprices();
			return;
		}
		void fetchPrices();
	}

	async function fetchPrices() {
		if (!token || fetching) return;
		fetching = true;
		fetchErrors = [];
		try {
			const result = await fetchLatestPrices(token, { compare: report.missing_baselines });
			fetchErrors = result.errors;
			if (result.ok) {
				await onfetched?.();
			}
		} finally {
			fetching = false;
		}
	}

	let width = $state(640);
	let chartHeight = $state(280);
	let readoutWidth = $state(184);
	let readoutHeight = $state(124);
	const height = $derived(Math.max(180, chartHeight));
	const frame = $derived({
		width,
		height,
		top: 12,
		right: 64,
		bottom: 26,
		left: 12
	});
	const twrDrawn = $derived(mode === 'twr' ? twrPlot(series, frame) : null);
	const absDrawn = $derived(mode === 'absolute' ? absolutePlot(series, frame) : null);
	const activeXs = $derived(
		mode === 'twr'
			? twrDrawn?.hasReturns
				? twrDrawn.xs
				: null
			: mode === 'absolute'
				? (absDrawn?.xs ?? null)
				: null
	);

	let pointed = $state<number | null>(null);
	$effect.pre(() => {
		void series;
		void mode;
		pointed = null;
	});

	const active = $derived(series.length > 0 ? series[pointed ?? series.length - 1] : null);
	const hovering = $derived(mode !== 'attribution' && pointed !== null && active !== null);
	const attrHovering = $derived(mode === 'attribution' && attrHovered !== null);
	const anyHovering = $derived(hovering || attrHovering);
	const seriesByDay = $derived(new Map(series.map((item) => [item.day, item])));
	const attrDayPoint = $derived(
		attrHovering && attrHovered && attrHidden.size === 0
			? (seriesByDay.get(attrHovered.day) ?? null)
			: null
	);

	const activeValue = $derived(
		hovering && active ? active.value : attrDayPoint ? attrDayPoint.value : (totals?.end ?? null)
	);
	const activeTwr = $derived(
		mode === 'attribution'
			? attrActiveReturn.twr
			: hovering && active
				? active.twr
				: (totals?.twr ?? null)
	);
	const activeGain = $derived(
		mode === 'attribution'
			? attrHeadlineGain
			: hovering && active
				? cumulativeGain(active)
				: (totals?.gain ?? null)
	);
	const hoveredDay = $derived(
		hovering && active ? active.day : attrHovering && attrHovered ? attrHovered.day : null
	);
	const whenText = $derived(
		hoveredDay
			? t('overview.onDay', { date: day(hoveredDay) })
			: report.last
				? t('overview.asOf', { date: day(report.last) })
				: undefined
	);
	const isPartialAttribution = $derived(
		mode === 'attribution' && attrHidden.size > 0 && activeTwr === null
	);
	const isNotInvested = $derived(
		Boolean(totals) &&
			!anyHovering &&
			activeTwr === null &&
			(mode !== 'attribution' || attrHidden.size === 0)
	);
	const deltaAmount = $derived(totals === null || isNotInvested ? null : activeGain);
	const deltaPercent = $derived(totals === null || isNotInvested ? null : activeTwr);
	const deltaEmptyText = $derived(totals === null ? '–' : t('investments.notInvested'));
	const deltaSuffix = $derived(
		totals && span ? (activeTwr !== null ? t('overview.twrSpan', { span }) : span) : undefined
	);
	const showTwrInfo = $derived(Boolean(totals) && !isPartialAttribution);

	const weekly = $derived(series.length > 2 && daysBetween(series[1].day, series[2].day) > 1);

	const readoutPlacement = $derived.by(() => {
		const idx = pointed;
		if (idx === null || mode === 'attribution') return null;
		const midY = frame.top + (height - frame.top - frame.bottom) / 2;
		let anchorX: number;
		let anchorY: number;
		if (mode === 'twr') {
			if (!twrDrawn || !twrDrawn.hasReturns) return null;
			anchorX = twrDrawn.xs[idx];
			const twrY = twrDrawn.twrYs[idx];
			if (twrY !== null && Number.isFinite(twrY)) {
				anchorY = twrY;
			} else {
				const benchYs = twrDrawn.benchmarkReturnYs
					.map((ys) => ys[idx])
					.filter((y): y is number => y !== null && Number.isFinite(y));
				anchorY =
					benchYs.length > 0 ? benchYs.reduce((acc, y) => acc + y, 0) / benchYs.length : midY;
			}
		} else {
			if (!absDrawn) return null;
			anchorX = absDrawn.xs[idx];
			const candidates = [absDrawn.valueYs[idx], absDrawn.investedYs[idx]].filter((y) =>
				Number.isFinite(y)
			);
			anchorY =
				candidates.length > 0
					? candidates.reduce((acc, y) => acc + y, 0) / candidates.length
					: midY;
		}
		return placeHoverReadout({
			anchorX,
			anchorY,
			width: readoutWidth,
			height: readoutHeight,
			plotLeft: frame.left,
			plotRight: width - frame.right,
			plotTop: frame.top,
			plotBottom: height - frame.bottom,
			containerLeft: 4
		});
	});

	function point(event: PointerEvent) {
		if (!activeXs) return;
		const box = (event.currentTarget as SVGElement).getBoundingClientRect();
		if (box.width <= 0) return;
		pointed = nearestXIndex(activeXs, ((event.clientX - box.left) / box.width) * width);
	}

	function handleKey(event: KeyboardEvent) {
		if (!activeXs) return;
		const next = resolveScrubIndex(event.key, pointed, series.length);
		if (next === undefined) return;
		event.preventDefault();
		pointed = next;
	}

	function deltaLabel(delta: string | null): string | null {
		if (delta === null) return null;
		const dir = direction(delta, 1);
		if (dir === 'up') return t('investments.benchmarkOutperform', { delta: signedPercent(delta) });
		if (dir === 'down')
			return t('investments.benchmarkUnderperform', { delta: signedPercent(delta) });
		return t('investments.benchmarkEven');
	}

	const liveAnnouncement = $derived.by(() => {
		if (!hovering || !active) return '';
		if (mode === 'twr') {
			const parts = [
				day(active.day),
				active.twr !== null ? `${t('investments.returnLegend')} ${signedPercent(active.twr)}` : ''
			];
			for (let i = 0; i < baselines.length; i++) {
				const br = active.benchmark_returns[i] ?? null;
				if (br !== null) {
					parts.push(`${baselineLabel(baselines[i].key)} ${signedPercent(br)}`);
				}
			}
			parts.push(
				`${t('investments.worthLegend')} ${money(active.value, 0)} ${unit}`,
				`${t('overview.gain')} ${signed(cumulativeGain(active), 0)} ${unit}`
			);
			return parts.filter(Boolean).join(', ');
		}
		return [
			day(active.day),
			`${t('investments.portfolioValueLegend')} ${money(active.value, 0)} ${unit}`,
			`${t('investments.netInvestedLegend')} ${money(active.invested, 0)} ${unit}`,
			`${t('overview.gain')} ${signed(cumulativeGain(active), 0)} ${unit}`
		].join(', ');
	});
	const hasToolbarContent = $derived(
		mode === 'attribution' ||
			(mode === 'twr' && Boolean(totals && baselines.length > 0)) ||
			(mode === 'absolute' && compareSelected.length > 0) ||
			Boolean(missingNote) ||
			fetchErrors.length > 0
	);
	const hasLegend = $derived(
		Boolean(
			totals &&
			((mode === 'twr' && twrDrawn?.hasReturns) ||
				(mode === 'absolute' && absDrawn) ||
				(mode === 'attribution' && attrSeries.total.length >= 2))
		)
	);
</script>

{#snippet missingBaselinePrompt()}
	{#if missingNote}
		<p class="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-caption text-ink-muted">
			<span>{missingNote}</span>
			{#if token}
				<button
					type="button"
					aria-busy={fetching || undefined}
					class={cn(
						'-my-2 inline-flex min-h-11 items-center rounded-control font-medium text-brand transition-colors hover:text-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:min-h-0',
						fetching && 'cursor-wait opacity-50'
					)}
					onclick={fetchPrices}
				>
					{t(fetching ? 'investments.fetchingPrices' : 'investments.fetchPricesNow')}
				</button>
			{/if}
		</p>
	{/if}
	{#if fetchErrors.length > 0}
		<div class="grid gap-0.5 text-caption text-loss" role="alert">
			{#each fetchErrors as problem (problem)}
				<p class="[overflow-wrap:anywhere]">{problem}</p>
			{/each}
		</div>
	{/if}
{/snippet}

<section
	class="rounded-lead border border-line bg-panel"
	aria-labelledby="portfolio-performance"
	data-chart-mode={mode}
>
	<!-- Hero balance + top-right date aligned 1:1 with Overview's NetWorthCard -->
	<HeroHeader
		id="portfolio-performance"
		headingTag="h2"
		title={shownTitle}
		value={activeValue}
		{currency}
		places={0}
		busy={loading}
		amount={deltaAmount}
		percent={deltaPercent}
		emptyText={deltaEmptyText}
		asideText={whenText}
		fixedHeight
		class="px-5 pt-5"
	>
		{#snippet asideExtra()}
			{#if whenText}
				<PriceFreshnessControl
					latestPriceDate={freshnessDate}
					status={priceStatus}
					canFetch={canRefreshHero}
					refreshing={heroRefreshing}
					settingsHref={priceSettingsHref}
					onrefresh={handleHeroRefresh}
				/>
			{/if}
		{/snippet}
		{#snippet deltaExtra()}
			{#if deltaSuffix || showTwrInfo}
				<span class="inline-flex max-w-full items-center text-small text-ink-muted">
					{#if deltaSuffix}
						<span class="min-w-0">{deltaAmount === null ? `· ${deltaSuffix}` : deltaSuffix}</span>
					{/if}
					{#if showTwrInfo}
						<Popover.Root bind:open={twrInfoOpen}>
							<Popover.Trigger
								aria-label={t('investments.twrInfoAria')}
								title={t('investments.twrInfoAria')}
								class="-my-2 -mr-3 -ml-1.5 inline-flex size-11 shrink-0 items-center justify-center rounded-full text-ink-muted transition-colors motion-reduce:transition-none hover:bg-sunken hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:mr-0 sm:ml-1 sm:size-6"
							>
								<Info class="size-3.5" aria-hidden="true" />
							</Popover.Trigger>
							<Popover.Portal>
								<Popover.Content
									sideOffset={6}
									align="start"
									class="z-50 max-w-80 rounded-panel border border-line bg-raised p-3 shadow-float"
								>
									<div class="grid gap-1.5 text-caption text-ink-secondary">
										<p>
											{t('investments.twrChartNote', {
												weekly: weekly ? t('investments.weeklyNote') : ''
											})}
										</p>
										{#if baselines.length > 0}
											<p>{t('investments.benchmarkPriceNote', { currency: unit })}</p>
										{/if}
										{#if sinceNote}
											<p>{sinceNote}</p>
										{/if}
										{#if totals}
											<dl class="mt-1 grid gap-1 border-t border-line pt-2 tabular-nums">
												<div class="flex items-baseline justify-between gap-4">
													<dt class="text-ink-muted">{t('investments.atTheStart')}</dt>
													<dd class="font-medium text-ink">
														<Amount value={totals.start} {currency} places={0} />
													</dd>
												</div>
												<div class="flex items-baseline justify-between gap-4">
													<dt class="text-ink-muted">{t('investments.netFlows')}</dt>
													<dd class="font-medium text-ink">
														<Amount value={totals.net_flows} {currency} places={0} sign />
													</dd>
												</div>
												{#if totals.mwr != null}
													<div class="flex items-baseline justify-between gap-4">
														<dt class="text-ink-muted">
															{t('investments.colMwr')} ({mwrPer(totals)})
														</dt>
														<dd class={cn('font-medium', directionTone(totals.mwr, 1))}>
															{signedPercent(totals.mwr)}
														</dd>
													</div>
												{/if}
											</dl>
										{/if}
									</div>
								</Popover.Content>
							</Popover.Portal>
						</Popover.Root>
					{/if}
				</span>
			{/if}
		{/snippet}
	</HeroHeader>

	<!-- Primary chart controls row: aligned 1:1 with Overview's NetWorthCard -->
	<div
		class="mt-4 flex flex-col gap-2 px-5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between lg:min-h-9"
	>
		<div class="max-w-full self-start sm:self-auto">
			<Segmented
				label={t('investments.chartModeAria')}
				value={mode}
				options={modeOptions}
				onchange={onmode}
			/>
		</div>
		<div
			class="flex max-w-full flex-wrap items-center justify-end gap-2 self-end sm:ml-auto sm:self-auto"
		>
			<AccountsPicker {choices} {multiplePeople} onchange={onaccounts} />
			<BaselinePicker
				options={report.available_baselines}
				selected={compareSelected}
				disabled={mode === 'absolute'}
				disabledTitle={t('investments.benchmarksDisabledHint')}
				onchange={oncompare}
			/>
			{#if showRangePicker && ranges.length > 0}
				<RangePicker
					label={t('overview.rangeAria')}
					value={selectedRange}
					presets={ranges}
					{years}
					onchange={onrange}
				/>
			{/if}
		</div>
	</div>

	<div
		aria-busy={loading}
		class={cn('transition-opacity motion-reduce:transition-none', loading && 'opacity-60')}
	>
		<!-- Contextual secondary toolbar: renders only when populated -->
		{#if hasToolbarContent}
			<div class="mt-3 flex flex-col gap-1.5 border-t border-line px-5 pt-3" data-hero-toolbar>
				{#if mode === 'twr'}
					{#if totals && baselines.length > 0}
						<ul class="flex flex-wrap items-center gap-x-5 gap-y-1 text-small">
							{#each baselines as bench, index (bench.key)}
								{@const benchRet =
									hovering && active ? (active.benchmark_returns[index] ?? null) : bench.return}
								{@const delta = benchmarkDelta(activeTwr, benchRet)}
								{@const deltaText = deltaLabel(delta)}
								<li class="flex flex-wrap items-baseline gap-x-1.5">
									<span
										class="inline-block h-0 w-3 shrink-0 self-center border-t-2 border-dashed"
										style:border-color={benchmarkColor(index)}
										aria-hidden="true"
									></span>
									<span class="text-ink-secondary">{baselineLabel(bench.key)}</span>
									<span class="font-medium text-ink tabular-nums">
										{benchRet === null ? '–' : signedPercent(benchRet)}
									</span>
									{#if deltaText}
										<span class={cn('text-caption tabular-nums', directionTone(delta, 1))}>
											({deltaText})
										</span>
									{/if}
								</li>
							{/each}
						</ul>
					{/if}
					{@render missingBaselinePrompt()}
				{:else if mode === 'absolute'}
					{#if compareSelected.length > 0}
						<div
							class="flex flex-wrap items-center justify-between gap-2 text-caption text-ink-muted"
							data-saved-benchmarks-notice
						>
							<span>
								{t(
									compareSelected.length === 1
										? 'investments.benchmarksSavedOne'
										: 'investments.benchmarksSavedMany',
									{ benchmarks: joinList(compareSelected.map(baselineLabel)) }
								)}
							</span>
							<button
								type="button"
								class="-my-2 inline-flex min-h-11 items-center font-medium text-brand hover:text-brand-hover sm:my-0 sm:min-h-0"
								onclick={() => onmode('twr')}
							>
								{t('investments.switchToTwr')}
							</button>
						</div>
					{/if}
				{:else}
					<div class="flex flex-wrap items-center justify-between gap-2">
						<Segmented
							label={t('overview.cutChartByAria')}
							value={by}
							options={attrBreakdowns}
							onchange={onby}
						/>
						<div class="flex shrink-0 items-center gap-1.5">
							{#if infoNotes.length > 0}
								<Popover.Root bind:open={notesOpen}>
									<Popover.Trigger
										aria-label={t('investments.perfNotesAria')}
										title={t('investments.perfNotesAria')}
										class="inline-flex size-11 items-center justify-center rounded-control border border-line bg-sunken text-ink-secondary transition-colors motion-reduce:transition-none hover:border-line-strong hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:size-7"
									>
										<Info class="size-3.5" aria-hidden="true" />
									</Popover.Trigger>
									<Popover.Portal>
										<Popover.Content
											sideOffset={6}
											align="end"
											class="z-50 max-w-80 rounded-panel border border-line bg-raised p-3 shadow-float"
										>
											<div class="grid gap-1.5 text-caption text-ink-secondary">
												{#each infoNotes as note (note)}
													<p>{note}</p>
												{/each}
											</div>
										</Popover.Content>
									</Popover.Portal>
								</Popover.Root>
							{/if}
							{#if by !== 'total'}
								<Popover.Root bind:open={topOpen}>
									<Popover.Trigger
										aria-label={t('investments.perfTopAria')}
										class="inline-flex h-11 items-center gap-1 rounded-control border border-line bg-sunken px-2.5 text-small text-ink hover:border-line-strong sm:h-7 sm:px-2"
									>
										<span class="tabular-nums"
											>{t('investments.perfTopButton', { count: top })}</span
										>
										<ChevronDown class="size-3.5 text-ink-secondary" aria-hidden="true" />
									</Popover.Trigger>
									<Popover.Portal>
										<Popover.Content
											sideOffset={6}
											align="end"
											class="z-50 w-56 rounded-panel border border-line bg-raised p-3 shadow-float"
										>
											<div class="grid grid-cols-4 gap-1">
												{#each TOP_PRESETS as preset (preset)}
													<button
														type="button"
														onclick={() => {
															ontop(preset);
															topOpen = false;
														}}
														class={cn(
															'min-h-11 rounded-control text-small font-medium tabular-nums transition-colors motion-reduce:transition-none sm:min-h-7',
															top === preset
																? 'bg-brand text-on-brand'
																: 'bg-sunken text-ink-secondary hover:text-ink'
														)}
													>
														{preset}
													</button>
												{/each}
											</div>
											<div
												class="mt-3 flex items-center justify-between gap-2 border-t border-line pt-3"
											>
												<label for="perf-top-custom" class="text-small text-ink-secondary">
													{t('investments.perfTopCustomLabel')}
												</label>
												<div
													class="inline-flex items-center rounded-control border border-line bg-sunken focus-within:border-brand focus-within:ring-2 focus-within:ring-focus"
												>
													<button
														type="button"
														aria-label={t('investments.perfDecreaseTopAria')}
														disabled={top <= MIN_TOP}
														onclick={() => ontop(clampTop(top - 1))}
														class="grid size-11 place-items-center text-ink-secondary hover:text-ink disabled:opacity-40 sm:size-7"
													>
														<Minus class="size-3.5" aria-hidden="true" />
													</button>
													<input
														id="perf-top-custom"
														name="perf-top"
														type="number"
														inputmode="numeric"
														autocomplete="off"
														min={MIN_TOP}
														max={MAX_TOP}
														value={top}
														onchange={(event) =>
															ontop(parseTop((event.currentTarget as HTMLInputElement).value))}
														class="w-10 bg-transparent text-center text-small text-ink tabular-nums focus:outline-none"
													/>
													<button
														type="button"
														aria-label={t('investments.perfIncreaseTopAria')}
														disabled={top >= MAX_TOP}
														onclick={() => ontop(clampTop(top + 1))}
														class="grid size-11 place-items-center text-ink-secondary hover:text-ink disabled:opacity-40 sm:size-7"
													>
														<Plus class="size-3.5" aria-hidden="true" />
													</button>
												</div>
											</div>
										</Popover.Content>
									</Popover.Portal>
								</Popover.Root>
							{/if}
						</div>
					</div>
					{@render missingBaselinePrompt()}
				{/if}
			</div>
		{/if}

		<!-- Open-canvas graph area matching Overview's NetWorthCard proportions -->
		<div class="mt-4 px-3 sm:px-5">
			<div
				class="h-[clamp(220px,38vh,360px)]"
				data-chart-box
				bind:clientWidth={width}
				bind:clientHeight={chartHeight}
			>
				{#if !totals}
					<div class="flex h-full flex-col items-center justify-center gap-2 px-4 text-center">
						{#if !hasIncludedAccounts}
							<p class="max-w-md text-body text-ink-muted">
								{t('investments.perfNoAccountsSelected')}
							</p>
							{#if choices.length > 0 && !isDefaultAccounts}
								<button
									type="button"
									onclick={() => onaccounts(null)}
									class="mt-1 inline-flex min-h-11 items-center rounded-control bg-brand px-3 py-1.5 text-small font-medium text-on-brand hover:bg-brand-hover sm:min-h-0"
								>
									{t('investments.perfUseDefaultAccounts')}
								</button>
							{/if}
						{:else}
							<p class="text-title font-medium text-ink">{t('investments.noRangeDataHeading')}</p>
							<p class="max-w-md text-body text-ink-secondary">
								{t('investments.noRangeDataBody')}
							</p>
							{#if range !== 'all' && ranges.some((option) => option.value === 'all')}
								<button
									type="button"
									onclick={() => onrange('all')}
									class="mt-2 inline-flex h-11 items-center rounded-control border border-line bg-sunken px-3 text-small font-medium text-ink transition-colors motion-reduce:transition-none hover:border-line-strong hover:bg-raised sm:h-8"
								>
									{t('range.all')}
								</button>
							{/if}
						{/if}
					</div>
				{:else if mode === 'twr' && twrDrawn}
					{#if !twrDrawn.hasReturns}
						<div class="flex h-full flex-col items-center justify-center gap-2 px-4 text-center">
							<p class="text-body font-medium text-ink">{t('investments.noTwrReturnsHeading')}</p>
							<p class="max-w-md text-small text-ink-secondary">
								{t('investments.noTwrReturnsBody')}
							</p>
							<button
								type="button"
								class="mt-2 inline-flex min-h-11 items-center rounded-control border border-line bg-raised px-3 py-1.5 text-small font-medium text-brand transition-colors motion-reduce:transition-none hover:border-line-strong hover:text-brand-hover sm:min-h-0"
								onclick={() => onmode('absolute')}
							>
								{t('investments.switchToAbsolute')}
							</button>
						</div>
					{:else}
						<div class="relative h-full w-full">
							<svg
								viewBox="0 0 {width} {height}"
								class="block h-full w-full touch-pan-y select-none rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
								role="slider"
								tabindex="0"
								aria-label={t('investments.twrChartAria')}
								aria-valuemin={0}
								aria-valuemax={Math.max(0, series.length - 1)}
								aria-valuenow={pointed ?? Math.max(0, series.length - 1)}
								aria-valuetext={liveAnnouncement || undefined}
								onpointermove={point}
								onpointerdown={point}
								onpointerleave={() => (pointed = null)}
								onkeydown={handleKey}
								onblur={() => (pointed = null)}
							>
								<!-- Horizontal gridlines & right % Y-axis ticks -->
								{#each twrDrawn.returnTicks as tick (tick)}
									<line
										x1={frame.left}
										x2={width - frame.right}
										y1={twrDrawn.yReturn(tick)}
										y2={twrDrawn.yReturn(tick)}
										class="stroke-chart-grid"
									/>
									<text
										x={width - 8}
										y={twrDrawn.yReturn(tick) + 4}
										text-anchor="end"
										class="fill-ink-muted text-caption"
									>
										{formatReturnTick(tick)}
									</text>
								{/each}

								<!-- 0% reference rule when returns cross zero -->
								{#if twrDrawn.zeroReturnY !== null}
									<line
										x1={frame.left}
										x2={width - frame.right}
										y1={twrDrawn.zeroReturnY}
										y2={twrDrawn.zeroReturnY}
										class="stroke-line-strong"
										stroke-dasharray="3 3"
									/>
								{/if}

								<!-- Soft brand fill closed to 0%, dashed benchmark % lines, primary TWR % line -->
								{#if twrDrawn.twrArea}
									<path d={twrDrawn.twrArea} style:fill="var(--brand-soft)" />
								{/if}
								{#each twrDrawn.benchmarkReturns as line, index (baselines[index]?.key ?? index)}
									{#if line}
										<path
											d={line}
											class="fill-none"
											style:stroke={benchmarkColor(index)}
											stroke-width="1.5"
											stroke-dasharray="6 3"
										/>
									{/if}
								{/each}
								{#if twrDrawn.twr}
									<path d={twrDrawn.twr} class="fill-none stroke-brand" stroke-width="2.25" />
								{/if}

								<!-- Hover / keyboard scrub crosshair & synchronized dots -->
								{#if pointed !== null}
									<line
										x1={twrDrawn.xs[pointed]}
										x2={twrDrawn.xs[pointed]}
										y1={frame.top}
										y2={height - frame.bottom}
										class="stroke-ink-muted"
										stroke-dasharray="2 2"
									/>
									{#each twrDrawn.benchmarkReturnYs as ys, index (baselines[index]?.key ?? index)}
										{#if ys[pointed] !== null}
											<circle
												cx={twrDrawn.xs[pointed]}
												cy={ys[pointed]}
												r="3"
												style:fill={benchmarkColor(index)}
												class="stroke-panel stroke-2"
											/>
										{/if}
									{/each}
									{#if twrDrawn.twrYs[pointed] !== null}
										<circle
											cx={twrDrawn.xs[pointed]}
											cy={twrDrawn.twrYs[pointed]}
											r="4"
											class="fill-brand stroke-panel stroke-2"
										/>
									{/if}
								{/if}

								<!-- X-axis date labels -->
								{#each twrDrawn.xTicks as tick (tick.day)}
									<text
										x={tick.x}
										y={height - 6}
										text-anchor={tick.anchor}
										class="fill-ink-muted text-caption"
									>
										{tick.label}
									</text>
								{/each}
							</svg>

							<!-- Floating hover readout: TWR % & benchmarks + currency context -->
							{#if hovering && active && readoutPlacement}
								<div
									bind:offsetWidth={readoutWidth}
									bind:offsetHeight={readoutHeight}
									data-chart-readout
									class="pointer-events-none absolute z-20 min-w-44 max-w-60 rounded-panel border border-line bg-raised/95 px-2.5 py-2 text-caption text-ink shadow-float tabular-nums"
									style:left="{readoutPlacement.left}px"
									style:top="{readoutPlacement.top}px"
								>
									<p class="border-b border-line pb-1 font-medium text-ink">{day(active.day)}</p>
									<ul class="mt-1 grid gap-0.5">
										<li class="flex items-center justify-between gap-3">
											<span class="flex items-center gap-1.5 text-ink-secondary">
												<span class="h-0.5 w-2.5 shrink-0 bg-brand" aria-hidden="true"></span>
												{t('investments.returnLegend')}
											</span>
											<span class={cn('font-medium', directionTone(active.twr, 1))}>
												{active.twr === null ? '–' : signedPercent(active.twr)}
											</span>
										</li>
										{#each baselines as bench, index (bench.key)}
											{@const benchRet = active.benchmark_returns[index] ?? null}
											<li class="flex items-center justify-between gap-3">
												<span class="flex min-w-0 items-center gap-1.5 text-ink-secondary">
													<span
														class="h-0 w-2.5 shrink-0 border-t-[1.5px] border-dashed"
														style:border-color={benchmarkColor(index)}
														aria-hidden="true"
													></span>
													<span class="truncate">{baselineLabel(bench.key)}</span>
												</span>
												<span class="shrink-0 text-ink">
													{benchRet === null ? '–' : signedPercent(benchRet)}
												</span>
											</li>
										{/each}
									</ul>
									<ul class="mt-1 grid gap-0.5 border-t border-line/60 pt-1">
										<li class="flex items-center justify-between gap-3">
											<span class="text-ink-secondary">{t('investments.worthLegend')}</span>
											<Amount
												value={active.value}
												{currency}
												places={0}
												class="font-medium text-ink"
											/>
										</li>
										<li class="flex items-center justify-between gap-3">
											<span class="text-ink-secondary">{t('overview.gain')}</span>
											<Amount
												value={cumulativeGain(active)}
												{currency}
												places={0}
												sign
												class={cn('font-medium', directionTone(cumulativeGain(active), 0))}
											/>
										</li>
									</ul>
								</div>
							{/if}
						</div>
					{/if}
				{:else if mode === 'absolute' && absDrawn}
					<div class="relative h-full w-full">
						<svg
							viewBox="0 0 {width} {height}"
							class="block h-full w-full touch-pan-y select-none rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
							role="slider"
							tabindex="0"
							aria-label={t('investments.absoluteChartAria', { currency: unit })}
							aria-valuemin={0}
							aria-valuemax={Math.max(0, series.length - 1)}
							aria-valuenow={pointed ?? Math.max(0, series.length - 1)}
							aria-valuetext={liveAnnouncement || undefined}
							onpointermove={point}
							onpointerdown={point}
							onpointerleave={() => (pointed = null)}
							onkeydown={handleKey}
							onblur={() => (pointed = null)}
						>
							<!-- Horizontal gridlines & right currency Y-axis ticks -->
							{#each absDrawn.valueTicks as tick (tick)}
								<line
									x1={frame.left}
									x2={width - frame.right}
									y1={absDrawn.yValue(tick)}
									y2={absDrawn.yValue(tick)}
									class="stroke-chart-grid"
								/>
								<text
									x={width - 8}
									y={absDrawn.yValue(tick) + 4}
									text-anchor="end"
									class="fill-ink-muted text-caption"
								>
									{formatCurrencyTick(tick, currency)}
								</text>
							{/each}

							<!-- 0 reference rule if values cross zero -->
							{#if absDrawn.zeroValueY !== null}
								<line
									x1={frame.left}
									x2={width - frame.right}
									y1={absDrawn.zeroValueY}
									y2={absDrawn.zeroValueY}
									class="stroke-line-strong"
									stroke-dasharray="3 3"
								/>
							{/if}

							<!-- Soft brand fill under Portfolio Value, dashed Net Invested, solid Portfolio Value -->
							<path d={absDrawn.area} style:fill="var(--brand-soft)" />
							<path
								d={absDrawn.invested}
								class="fill-none stroke-ink-secondary"
								stroke-width="1.5"
								stroke-dasharray="4 3"
							/>
							<path d={absDrawn.value} class="fill-none stroke-brand" stroke-width="2.25" />

							<!-- Hover / keyboard scrub crosshair & synchronized dots -->
							{#if pointed !== null}
								<line
									x1={absDrawn.xs[pointed]}
									x2={absDrawn.xs[pointed]}
									y1={frame.top}
									y2={height - frame.bottom}
									class="stroke-ink-muted"
									stroke-dasharray="2 2"
								/>
								<circle
									cx={absDrawn.xs[pointed]}
									cy={absDrawn.investedYs[pointed]}
									r="3"
									class="fill-ink-secondary stroke-panel stroke-2"
								/>
								<circle
									cx={absDrawn.xs[pointed]}
									cy={absDrawn.valueYs[pointed]}
									r="4"
									class="fill-brand stroke-panel stroke-2"
								/>
							{/if}

							<!-- X-axis date labels -->
							{#each absDrawn.xTicks as tick (tick.day)}
								<text
									x={tick.x}
									y={height - 6}
									text-anchor={tick.anchor}
									class="fill-ink-muted text-caption"
								>
									{tick.label}
								</text>
							{/each}
						</svg>

						<!-- Floating hover readout: Portfolio value, Net invested, Gain (+ TWR context) -->
						{#if hovering && active && readoutPlacement}
							<div
								bind:offsetWidth={readoutWidth}
								bind:offsetHeight={readoutHeight}
								data-chart-readout
								class="pointer-events-none absolute z-20 min-w-44 max-w-60 rounded-panel border border-line bg-raised/95 px-2.5 py-2 text-caption text-ink shadow-float tabular-nums"
								style:left="{readoutPlacement.left}px"
								style:top="{readoutPlacement.top}px"
							>
								<p class="border-b border-line pb-1 font-medium text-ink">{day(active.day)}</p>
								<ul class="mt-1 grid gap-0.5">
									<li class="flex items-center justify-between gap-3">
										<span class="flex items-center gap-1.5 text-ink-secondary">
											<span class="h-0.5 w-2.5 shrink-0 bg-brand" aria-hidden="true"></span>
											{t('investments.portfolioValueLegend')}
										</span>
										<Amount
											value={active.value}
											{currency}
											places={0}
											class="font-medium text-ink"
										/>
									</li>
									<li class="flex items-center justify-between gap-3">
										<span class="flex items-center gap-1.5 text-ink-secondary">
											<span
												class="h-0 w-2.5 shrink-0 border-t-[1.5px] border-dashed border-ink-secondary"
												aria-hidden="true"
											></span>
											{t('investments.netInvestedLegend')}
										</span>
										<Amount value={active.invested} {currency} places={0} class="text-ink" />
									</li>
								</ul>
								<ul class="mt-1 grid gap-0.5 border-t border-line/60 pt-1">
									<li class="flex items-center justify-between gap-3">
										<span class="text-ink-secondary">{t('overview.gain')}</span>
										<Amount
											value={cumulativeGain(active)}
											{currency}
											places={0}
											sign
											class={cn('font-medium', directionTone(cumulativeGain(active), 0))}
										/>
									</li>
									{#if active.twr !== null}
										<li class="flex items-center justify-between gap-3">
											<span class="text-ink-secondary">{t('investments.returnLegend')}</span>
											<span class={cn('font-medium', directionTone(active.twr, 1))}>
												{signedPercent(active.twr)}
											</span>
										</li>
									{/if}
								</ul>
							</div>
						{/if}
					</div>
				{:else if mode === 'attribution' && attrSeries.total.length >= 2}
					<PerformanceChart
						series={attrSeries}
						colors={attrColors}
						nameOf={attrNameOf}
						back={null}
						hidden={attrHidden}
						overlays={attrOverlays}
						totalReturns={attrActiveTotalReturns}
						sliceReturns={attrSliceReturns}
						{currency}
						totalLabel={t('investments.viewPerformance')}
						highlighted={legendHovered}
						bind:pinned={pinnedSlice}
						bind:activeSlice
						label={attrChartLabel}
						bind:hovered={attrHovered}
						class="h-full w-full"
					/>
				{:else}
					<div class="flex h-full items-center justify-center px-4 text-center">
						<p class="text-body text-ink-muted">{t('investments.perfLoading')}</p>
					</div>
				{/if}
			</div>
			{#if mode !== 'attribution'}
				<p class="sr-only" aria-live="polite">{liveAnnouncement}</p>
			{/if}
		</div>

		<!-- Edge-to-edge legend footer matching Overview's NetWorthCard -->
		{#if hasLegend}
			<div class="mt-3 border-t border-line px-5 py-3" data-legend-box>
				{#if totals && mode === 'twr' && twrDrawn?.hasReturns}
					<div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-ink-secondary">
						<span class="flex items-center gap-1.5">
							<span class="h-0.5 w-3 bg-brand" aria-hidden="true"></span>
							{t('investments.returnLegend')}
						</span>
						{#each baselines as bench, index (bench.key)}
							<span class="flex items-center gap-1.5">
								<span
									class="h-0 w-3 border-t-[1.5px] border-dashed"
									style:border-color={benchmarkColor(index)}
									aria-hidden="true"
								></span>
								{baselineLabel(bench.key)}
							</span>
						{/each}
					</div>
				{:else if totals && mode === 'absolute' && absDrawn}
					<div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-ink-secondary">
						<span class="flex items-center gap-1.5">
							<span class="h-0.5 w-3 bg-brand" aria-hidden="true"></span>
							{t('investments.portfolioValueLegend')}
						</span>
						<span class="flex items-center gap-1.5">
							<span
								class="h-0 w-3 border-t-[1.5px] border-dashed border-ink-secondary"
								aria-hidden="true"
							></span>
							{t('investments.netInvestedLegend')}
						</span>
					</div>
					<p class="mt-1.5 text-caption text-ink-muted">
						{t('investments.absoluteChartNote', {
							weekly: weekly ? t('investments.weeklyNote') : ''
						})}
					</p>
				{:else if totals && mode === 'attribution' && attrSeries.total.length >= 2}
					<div class="flex flex-wrap items-center gap-x-4 gap-y-1.5">
						<span class="flex items-center gap-1.5 text-small text-ink">
							<span class="h-0.5 w-3.5 shrink-0 bg-ink" aria-hidden="true"></span>
							{t('investments.viewPerformance')}
						</span>
						<SeriesLegend
							items={attrLegendItems}
							hidden={attrHidden}
							highlighted={activeSlice}
							pinned={pinnedSlice !== null}
							onhover={(key) => (legendHovered = key)}
							onchange={(next) => (attrHidden = next)}
							label={t('overview.partsShownAria')}
						/>
						{#if baselines.length > 0}
							<ul
								class="flex flex-wrap items-center gap-x-3 gap-y-1 text-small"
								aria-label={t('baselines.legendAria')}
							>
								{#each baselines as baseline, index (baseline.key)}
									{@const baselineReturn = attrHovering
										? (baseline.returns[attrAt] ?? null)
										: baseline.return}
									<li class="flex items-center gap-1.5 py-1">
										<span
											class="h-0 w-3.5 shrink-0 border-t-[1.75px] border-dashed"
											style:border-color={attrOverlayColors.get(baseline.key) ??
												benchmarkColor(index)}
											aria-hidden="true"
										></span>
										<span
											class="max-w-36 truncate text-ink-secondary"
											title={baselineLabel(baseline.key)}
										>
											{baselineLabel(baseline.key)}
										</span>
										<span class="text-ink tabular-nums">
											{shortSigned(baseline.values[attrAt] ?? baseline.gain)}
										</span>
										{#if baselineReturn !== null}
											<span class="text-caption text-ink-muted tabular-nums">
												({signedPercent(baselineReturn)})
											</span>
										{/if}
									</li>
								{/each}
							</ul>
						{/if}
					</div>
				{/if}
			</div>
		{:else}
			<div class="pb-4" data-legend-box></div>
		{/if}
	</div>
</section>
