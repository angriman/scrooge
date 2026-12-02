<!--
@component
Portfolio Performance & Value hero card: merges headline portfolio value, cumulative TWR %,
MWR %, gain, net flows, and benchmark return comparisons into a single-axis chart with a
segmented toggle between TWR % (default, cumulative portfolio TWR % + selected benchmark %
returns) and Absolute (portfolio value vs net invested in display currency). Supports pointer
hover and keyboard scrubbing.
-->
<script lang="ts">
	import { errorMessage, send } from '#lib/api.js';
	import { placeHoverReadout } from '#lib/charts/netWorth.js';
	import { benchmarkColor } from '#lib/design/data.js';
	import { day, daysBetween } from '#lib/format/date.js';
	import { currencySymbol, signedPercent } from '#lib/format/number.js';
	import { joinList, t } from '#lib/i18n/index.svelte.js';
	import type { PerformanceReport, PricesFetched } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import BaselinePicker from './BaselinePicker.svelte';
	import { baselineLabel } from './baselines.js';
	import {
		absolutePlot,
		benchmarkDelta,
		cumulativeGain,
		direction,
		formatCurrencyTick,
		formatReturnTick,
		missingBenchmarksNote,
		mwrPer,
		nearest,
		netFlowsToDate,
		over,
		resolvePointIndex,
		twrPlot,
		twrSinceNote,
		type ChartMode,
		type Range
	} from './performance.js';

	interface Props {
		performance: PerformanceReport;
		range: Range;
		ranges: readonly { value: string; label: string }[];
		selectedRange: string;
		compareSelected: readonly string[];
		owner: string | null;
		peopleCount: number;
		/** Session token when prices can be fetched from the server; null in read-only mode. */
		token?: string | null;
		onrange: (value: string) => void;
		oncompare: (next: string | null) => void;
		/** Called after prices are fetched so the page reloads its figures. */
		onfetched?: () => Promise<void> | void;
	}

	let {
		performance,
		range,
		ranges,
		selectedRange,
		compareSelected,
		owner,
		peopleCount,
		token = null,
		onrange,
		oncompare,
		onfetched
	}: Props = $props();

	let mode = $state<ChartMode>('twr');
	const modeOptions = $derived([
		{ value: 'twr' as const, label: t('investments.chartModeTwr') },
		{ value: 'absolute' as const, label: t('investments.chartModeAbsolute') }
	]);

	const currency = $derived(performance.currency);
	const unit = $derived(currencySymbol(currency));
	const totals = $derived(performance.totals);
	const heroTitle = $derived(
		peopleCount < 2
			? t('investments.portfolioTitle')
			: owner
				? t('investments.ownerPortfolioTitle', { owner })
				: t('investments.householdPortfolioTitle')
	);
	const span = $derived(
		totals && performance.first && performance.last
			? over(range, performance.first, performance.last, totals.twr_since)
			: ''
	);
	const sinceNote = $derived(totals ? twrSinceNote(performance.first, totals.twr_since) : null);
	const missingNote = $derived(missingBenchmarksNote(performance.missing_benchmarks));

	let fetching = $state(false);
	let fetchErrors = $state<string[]>([]);
	$effect.pre(() => {
		void range;
		void compareSelected;
		fetchErrors = [];
	});

	async function fetchPrices() {
		if (!token || fetching) return;
		fetching = true;
		fetchErrors = [];
		try {
			const payload = performance.missing_benchmarks.length
				? { compare: performance.missing_benchmarks }
				: {};
			const answer = await send<PricesFetched>('/api/prices', payload, token);
			const problem = errorMessage(answer);
			if (problem !== null) {
				fetchErrors = [problem];
				return;
			}
			fetchErrors = [...new Set(answer.sent.errors ?? [])];
			await onfetched?.();
		} finally {
			fetching = false;
		}
	}

	let width = $state(640);
	let readoutWidth = $state(184);
	let readoutHeight = $state(124);
	const HEIGHT = 264;
	const frame = $derived({
		width,
		height: HEIGHT,
		top: 12,
		right: 12,
		bottom: 26,
		left: width < 480 ? 48 : 56
	});
	const twrDrawn = $derived(mode === 'twr' ? twrPlot(performance.series, frame) : null);
	const absDrawn = $derived(mode === 'absolute' ? absolutePlot(performance.series, frame) : null);
	const activeXs = $derived(
		mode === 'twr' ? (twrDrawn?.hasReturns ? twrDrawn.xs : null) : (absDrawn?.xs ?? null)
	);

	let pointed = $state<number | null>(null);
	$effect.pre(() => {
		void performance.series;
		void mode;
		pointed = null;
	});

	const active = $derived(
		performance.series.length > 0
			? performance.series[pointed ?? performance.series.length - 1]
			: null
	);
	const hovering = $derived(pointed !== null && active !== null);

	const activeValue = $derived(hovering && active ? active.value : (totals?.end ?? '0'));
	const activeTwr = $derived(hovering && active ? active.twr : (totals?.twr ?? null));
	const activeGain = $derived(hovering && active ? cumulativeGain(active) : (totals?.gain ?? '0'));
	const activeNetFlows = $derived(
		hovering && active && totals ? netFlowsToDate(active, totals.start) : (totals?.net_flows ?? '0')
	);

	const weekly = $derived(
		performance.series.length > 2 &&
			daysBetween(performance.series[1].day, performance.series[2].day) > 1
	);

	const readoutPlacement = $derived.by(() => {
		const idx = pointed;
		if (idx === null) return null;
		const midY = frame.top + (HEIGHT - frame.top - frame.bottom) / 2;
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
					benchYs.length > 0 ? benchYs.reduce((sum, y) => sum + y, 0) / benchYs.length : midY;
			}
		} else {
			if (!absDrawn) return null;
			anchorX = absDrawn.xs[idx];
			const candidates = [absDrawn.valueYs[idx], absDrawn.investedYs[idx]].filter((y) =>
				Number.isFinite(y)
			);
			anchorY =
				candidates.length > 0
					? candidates.reduce((sum, y) => sum + y, 0) / candidates.length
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
			plotBottom: HEIGHT - frame.bottom,
			containerLeft: 4
		});
	});

	function point(event: PointerEvent) {
		if (!activeXs) return;
		const box = (event.currentTarget as SVGElement).getBoundingClientRect();
		if (box.width <= 0) return;
		pointed = nearest(activeXs, ((event.clientX - box.left) / box.width) * width);
	}

	function handleKey(event: KeyboardEvent) {
		if (!activeXs) return;
		const next = resolvePointIndex(event.key, pointed, performance.series.length);
		if (next === undefined) return;
		event.preventDefault();
		pointed = next;
	}

	const tone = (value: string | null, places = 1) =>
		({ up: 'text-gain', down: 'text-loss', flat: 'text-ink-secondary' })[direction(value, places)];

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
			for (let i = 0; i < performance.benchmarks.length; i++) {
				const br = active.benchmark_returns[i] ?? null;
				if (br !== null) {
					parts.push(`${baselineLabel(performance.benchmarks[i].symbol)} ${signedPercent(br)}`);
				}
			}
			parts.push(
				`${t('investments.worthLegend')} ${active.value} ${unit}`,
				`${t('overview.gain')} ${cumulativeGain(active)} ${unit}`
			);
			return parts.filter(Boolean).join(', ');
		}
		return [
			day(active.day),
			`${t('investments.portfolioValueLegend')} ${active.value} ${unit}`,
			`${t('investments.netInvestedLegend')} ${active.invested} ${unit}`,
			`${t('overview.gain')} ${cumulativeGain(active)} ${unit}`
		].join(', ');
	});
</script>

<section
	class="rounded-lead border border-line bg-panel px-5 py-5"
	aria-labelledby="portfolio-performance"
	data-chart-mode={mode}
>
	<header class="flex flex-wrap items-center justify-between gap-3">
		<h1 id="portfolio-performance" class="text-small font-medium text-ink-secondary">
			{heroTitle}
		</h1>
		<div class="flex flex-wrap items-center gap-2">
			<Segmented
				label={t('investments.chartModeAria')}
				value={mode}
				options={modeOptions}
				onchange={(next) => (mode = next)}
			/>
			<BaselinePicker
				options={performance.available_baselines}
				selected={compareSelected}
				disabled={mode === 'absolute'}
				disabledTitle={t('investments.benchmarksDisabledHint')}
				onchange={oncompare}
			/>
			{#if ranges.length > 0}
				<Segmented
					label={t('overview.rangeAria')}
					value={selectedRange}
					options={ranges}
					onchange={onrange}
				/>
			{/if}
		</div>
	</header>

	{#if !totals}
		<div class="mt-5 rounded-panel border border-line bg-sunken/60 px-4 py-8 text-center">
			<p class="text-title font-medium text-ink">{t('investments.noRangeDataHeading')}</p>
			<p class="mt-1 text-body text-ink-secondary">{t('investments.noRangeDataBody')}</p>
		</div>
	{:else}
		<!-- Merged headline summary: portfolio value + TWR % return -->
		<div class="mt-3">
			<div class="flex flex-wrap items-baseline gap-x-4 gap-y-1">
				<p class="text-hero font-medium tracking-tight text-ink tabular-nums">
					<Amount value={activeValue} {currency} places={0} />
				</p>
				{#if activeTwr !== null}
					<p class={cn('text-figure font-medium tracking-tight tabular-nums', tone(activeTwr, 1))}>
						{signedPercent(activeTwr)}
					</p>
				{:else if !hovering}
					<p class="text-body text-ink-muted">{t('investments.notInvested')}</p>
				{:else}
					<p class="text-figure text-ink-muted tabular-nums">–</p>
				{/if}
			</div>
			<p class="mt-1 text-small text-ink-muted">
				{#if hovering && active}
					<span class="font-medium text-ink-secondary">
						{t('investments.asOfDate', { date: day(active.day) })}
					</span>
				{:else}
					{t('overview.twrSpan', { span })}
					{#if sinceNote}
						· {sinceNote}
					{/if}
				{/if}
			</p>
		</div>

		<!-- KPI strip: Gain, Net flows, MWR, At the start / Invested -->
		<dl class="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 border-t border-line pt-4 sm:grid-cols-4">
			<div>
				<dt class="text-caption text-ink-secondary">{t('overview.gain')}</dt>
				<dd class={cn('mt-0.5 text-title font-medium tabular-nums', tone(activeGain, 0))}>
					<Amount value={activeGain} {currency} places={0} sign />
				</dd>
			</div>
			<div>
				<dt class="text-caption text-ink-secondary">{t('investments.netFlows')}</dt>
				<dd class="mt-0.5 text-title font-medium text-ink tabular-nums">
					<Amount value={activeNetFlows} {currency} places={0} sign />
				</dd>
			</div>
			<div>
				<dt class="text-caption text-ink-secondary">{t('investments.colMwr')}</dt>
				<dd class="mt-0.5 flex flex-wrap items-baseline gap-x-1.5">
					<span class={cn('text-title font-medium tabular-nums', tone(totals.mwr, 1))}>
						{totals.mwr === null ? '–' : signedPercent(totals.mwr)}
					</span>
					{#if totals.mwr !== null}
						<span class="text-caption text-ink-muted">{mwrPer(totals)}</span>
					{/if}
				</dd>
			</div>
			<div>
				<dt class="text-caption text-ink-secondary">
					{hovering ? t('investments.investedLabel') : t('investments.atTheStart')}
				</dt>
				<dd class="mt-0.5 text-title font-medium text-ink tabular-nums">
					<Amount
						value={hovering && active ? active.invested : totals.start}
						{currency}
						places={0}
					/>
				</dd>
			</div>
		</dl>

		<!-- Selected benchmark returns & deltas (TWR % mode) or subtle saved indicator (Absolute mode) -->
		{#if mode === 'twr'}
			{#if performance.benchmarks.length > 0 || missingNote || fetchErrors.length > 0}
				<div class="mt-3 flex flex-col gap-1.5 border-t border-line pt-3">
					{#if performance.benchmarks.length > 0}
						<ul class="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-small">
							{#each performance.benchmarks as bench, index (bench.symbol)}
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
									<span class="text-ink-secondary">{baselineLabel(bench.symbol)}</span>
									<span class="font-medium text-ink tabular-nums">
										{benchRet === null ? '–' : signedPercent(benchRet)}
									</span>
									{#if deltaText}
										<span class={cn('text-caption tabular-nums', tone(delta, 1))}>
											({deltaText})
										</span>
									{/if}
								</li>
							{/each}
						</ul>
					{/if}

					{#if missingNote}
						<p class="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-caption text-ink-muted">
							<span>{missingNote}</span>
							{#if token}
								<button
									type="button"
									class="font-medium text-brand hover:text-brand-hover disabled:opacity-50"
									disabled={fetching}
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
								<p>{problem}</p>
							{/each}
						</div>
					{/if}
				</div>
			{/if}
		{:else if compareSelected.length > 0}
			<div
				class="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-caption text-ink-muted"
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
					class="font-medium text-brand hover:text-brand-hover"
					onclick={() => (mode = 'twr')}
				>
					{t('investments.switchToTwr')}
				</button>
			</div>
		{/if}

		<!-- Single-axis chart -->
		{#if mode === 'twr' && twrDrawn}
			<div class="mt-4 border-t border-line pt-4">
				{#if !twrDrawn.hasReturns}
					<div class="rounded-panel border border-line bg-sunken/60 px-4 py-8 text-center">
						<p class="text-body font-medium text-ink">{t('investments.noTwrReturnsHeading')}</p>
						<p class="mt-1 text-small text-ink-secondary">{t('investments.noTwrReturnsBody')}</p>
						<button
							type="button"
							class="mt-3 inline-flex items-center rounded-control border border-line bg-raised px-3 py-1.5 text-small font-medium text-brand transition-colors hover:border-line-strong hover:text-brand-hover"
							onclick={() => (mode = 'absolute')}
						>
							{t('investments.switchToAbsolute')}
						</button>
					</div>
				{:else}
					<div class="mb-1 flex items-center justify-between text-caption text-ink-muted">
						<span>{t('investments.returnAxisLabel')}</span>
					</div>

					<div class="relative" bind:clientWidth={width}>
						<svg
							viewBox="0 0 {width} {HEIGHT}"
							class="block h-[264px] w-full touch-pan-y select-none rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
							role="slider"
							tabindex="0"
							aria-label={t('investments.twrChartAria')}
							aria-valuemin={0}
							aria-valuemax={Math.max(0, performance.series.length - 1)}
							aria-valuenow={pointed ?? Math.max(0, performance.series.length - 1)}
							aria-valuetext={liveAnnouncement || undefined}
							onpointermove={point}
							onpointerdown={point}
							onpointerleave={() => (pointed = null)}
							onkeydown={handleKey}
							onblur={() => (pointed = null)}
						>
							<!-- Horizontal gridlines & left % Y-axis ticks -->
							{#each twrDrawn.returnTicks as tick (tick)}
								<line
									x1={frame.left}
									x2={width - frame.right}
									y1={twrDrawn.yReturn(tick)}
									y2={twrDrawn.yReturn(tick)}
									class="stroke-chart-grid"
								/>
								<text
									x={frame.left - 8}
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
							{#each twrDrawn.benchmarkReturns as line, index (performance.benchmarks[index]?.symbol ?? index)}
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
									y2={HEIGHT - frame.bottom}
									class="stroke-ink-muted"
									stroke-dasharray="2 2"
								/>
								{#each twrDrawn.benchmarkReturnYs as ys, index (performance.benchmarks[index]?.symbol ?? index)}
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
									y={HEIGHT - 6}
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
										<span class={cn('font-medium', tone(active.twr, 1))}>
											{active.twr === null ? '–' : signedPercent(active.twr)}
										</span>
									</li>
									{#each performance.benchmarks as bench, index (bench.symbol)}
										{@const benchRet = active.benchmark_returns[index] ?? null}
										<li class="flex items-center justify-between gap-3">
											<span class="flex min-w-0 items-center gap-1.5 text-ink-secondary">
												<span
													class="h-0 w-2.5 shrink-0 border-t-[1.5px] border-dashed"
													style:border-color={benchmarkColor(index)}
													aria-hidden="true"
												></span>
												<span class="truncate">{baselineLabel(bench.symbol)}</span>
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
											class={cn('font-medium', tone(cumulativeGain(active), 0))}
										/>
									</li>
								</ul>
							</div>
						{/if}
					</div>

					<p class="sr-only" aria-live="polite">{liveAnnouncement}</p>

					<!-- Legend & caption -->
					<div
						class="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-ink-secondary"
					>
						<span class="flex items-center gap-1.5">
							<span class="h-0.5 w-3 bg-brand" aria-hidden="true"></span>
							{t('investments.returnLegend')}
						</span>
						{#each performance.benchmarks as bench, index (bench.symbol)}
							<span class="flex items-center gap-1.5">
								<span
									class="h-0 w-3 border-t-[1.5px] border-dashed"
									style:border-color={benchmarkColor(index)}
									aria-hidden="true"
								></span>
								{baselineLabel(bench.symbol)}
							</span>
						{/each}
					</div>

					<p class="mt-1.5 text-caption text-ink-muted">
						{t('investments.twrChartNote', {
							weekly: weekly ? t('investments.weeklyNote') : ''
						})}
						{#if performance.benchmarks.length > 0}
							{' '}{t('investments.benchmarkPriceNote', { currency: unit })}
						{/if}
					</p>
				{/if}
			</div>
		{:else if mode === 'absolute' && absDrawn}
			<div class="mt-4 border-t border-line pt-4">
				<div class="mb-1 flex items-center justify-between text-caption text-ink-muted">
					<span>{t('investments.valueAxisLabel', { currency: unit })}</span>
				</div>

				<div class="relative" bind:clientWidth={width}>
					<svg
						viewBox="0 0 {width} {HEIGHT}"
						class="block h-[264px] w-full touch-pan-y select-none rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
						role="slider"
						tabindex="0"
						aria-label={t('investments.absoluteChartAria', { currency: unit })}
						aria-valuemin={0}
						aria-valuemax={Math.max(0, performance.series.length - 1)}
						aria-valuenow={pointed ?? Math.max(0, performance.series.length - 1)}
						aria-valuetext={liveAnnouncement || undefined}
						onpointermove={point}
						onpointerdown={point}
						onpointerleave={() => (pointed = null)}
						onkeydown={handleKey}
						onblur={() => (pointed = null)}
					>
						<!-- Horizontal gridlines & left currency Y-axis ticks -->
						{#each absDrawn.valueTicks as tick (tick)}
							<line
								x1={frame.left}
								x2={width - frame.right}
								y1={absDrawn.yValue(tick)}
								y2={absDrawn.yValue(tick)}
								class="stroke-chart-grid"
							/>
							<text
								x={frame.left - 8}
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
								y2={HEIGHT - frame.bottom}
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
								y={HEIGHT - 6}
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
									<Amount value={active.value} {currency} places={0} class="font-medium text-ink" />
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
										class={cn('font-medium', tone(cumulativeGain(active), 0))}
									/>
								</li>
								{#if active.twr !== null}
									<li class="flex items-center justify-between gap-3">
										<span class="text-ink-secondary">{t('investments.returnLegend')}</span>
										<span class={cn('font-medium', tone(active.twr, 1))}>
											{signedPercent(active.twr)}
										</span>
									</li>
								{/if}
							</ul>
						</div>
					{/if}
				</div>

				<p class="sr-only" aria-live="polite">{liveAnnouncement}</p>

				<!-- Legend & caption -->
				<div
					class="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-ink-secondary"
				>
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
			</div>
		{/if}
	{/if}
</section>
