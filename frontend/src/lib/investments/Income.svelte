<!--
@component
What investments paid over the range: what was left after the tax withheld, against the same
months a year before and, for another range, beside what the last twelve months paid; with
dividends, interest, what was paid before tax and the tax withheld in a structured KPI strip;
each month as an interactive stacked column (dividends below interest, before tax) with floating
readout, keyboard/touch support, year-labeled ticks, and series filtering; and each holding,
what paid the most first, opening its transactions.
-->
<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Info from '@lucide/svelte/icons/info';
	import { Popover } from 'bits-ui';
	import { resolve } from '$app/paths';
	import SeriesLegend, { type SeriesLegendItem } from '#lib/charts/SeriesLegend.svelte';
	import { placeHoverReadout } from '#lib/charts/netWorth.js';
	import { assetColor, assetName } from '#lib/design/data.js';
	import { day, month as formatMonth } from '#lib/format/date.js';
	import { approximate, currencySymbol, money, shortTick } from '#lib/format/number.js';
	import LogoBadge from '#lib/holdings/LogoBadge.svelte';
	import { assetOfInstrumentType } from '#lib/holdings/logos.js';
	import { payingName } from '#lib/holdings/names.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { PayoutsReport } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		change,
		DIVIDENDS_COLOR,
		INTEREST_COLOR,
		isTrailing,
		maxGross,
		monthTickLabel,
		net,
		niceCeiling,
		paid,
		resolveMonthIndex,
		stack,
		summarizePayoutChange,
		transactionsOf,
		visibleTickIndices,
		withheld,
		type PayoutChangeTone
	} from './income.js';

	interface Props {
		income: PayoutsReport;
		logos: Record<string, string>;
		/** Concrete active range label for the Hero meta line (e.g. `Past year · 1 Dec 2025 – 30 Nov 2026`). */
		range: string;
		/** Whose figures, for the Hero title and the transactions a holding opens. */
		owner: string | null;
		/** Total number of people in the workspace, for Household / {owner}’s / Investment title framing. */
		peopleCount?: number;
		/** The first day of the earliest month with statements, to detect clamped 12m/YTD views. */
		firstMonth?: string | null;
	}

	let { income, logos, range, owner, peopleCount = 1, firstMonth = null }: Props = $props();

	const uid = $props.id();
	const hintId = `${uid}-months-hint`;

	const currency = $derived(income.currency);
	const unit = $derived(currencySymbol(currency));
	const total = $derived(net(income.totals));
	const beforeTax = $derived(paid(income.totals));
	const moved = $derived(summarizePayoutChange(change(income.totals, income.year_before)));
	const trailing = $derived(isTrailing(income, firstMonth) ? null : income.trailing);

	const heroTitle = $derived(
		peopleCount < 2
			? t('investments.payoutsTitle')
			: owner
				? t('investments.ownerPayoutsTitle', { owner })
				: t('investments.householdPayoutsTitle')
	);

	const pillTone = (tone: PayoutChangeTone) =>
		tone === 'gain'
			? 'bg-gain-soft text-gain'
			: tone === 'loss'
				? 'bg-loss-soft text-loss'
				: 'bg-sunken text-ink-secondary dark:bg-raised';

	let infoOpen = $state(false);
	let yoyInfoOpen = $state(false);
	let rootRef = $state<HTMLDivElement>();
	let svgRef = $state<SVGSVGElement>();
	let width = $state(640);
	let readoutWidth = $state(224);
	let readoutHeight = $state(118);
	let lastPointerType = 'mouse';

	let hiddenSeries = $state<ReadonlySet<string>>(new Set());
	let legendHovered = $state<string | null>(null);
	let shown = $state<number | null>(null);
	let tappedMonth = $state<number | null>(null);
	let focusedMonth = $state<number | null>(null);

	$effect.pre(() => {
		void income.months;
		shown = null;
		tappedMonth = null;
		focusedMonth = null;
		legendHovered = null;
		hiddenSeries = new Set();
	});

	const HEIGHT = 212;
	const TOP = 14;
	const BOTTOM = 26; // room for month + year labels
	const LEFT = 44; // room for y-axis ticks
	const RIGHT = 8;
	const PLOT = HEIGHT - TOP - BOTTOM;

	const hasAnyPayouts = $derived(income.months.length > 0 && maxGross(income.months) > 0);
	const rawMax = $derived(maxGross(income.months, hiddenSeries));
	const top = $derived(niceCeiling(rawMax) || niceCeiling(maxGross(income.months)) || 1);
	const mid = $derived(top / 2);
	const step = $derived(Math.max(0, width - LEFT - RIGHT) / Math.max(1, income.months.length));
	const bar = $derived(Math.max(4, Math.min(34, step * 0.58)));
	const spansYears = $derived(new Set(income.months.map((m) => m.month.slice(0, 4))).size > 1);
	const tickIndices = $derived(visibleTickIndices(income.months, step, spansYears));

	const columns = $derived(
		income.months.map((month, index) => {
			const { dividends, interest } = stack(month, PLOT / top, hiddenSeries);
			const x = LEFT + step * index + (step - bar) / 2;
			const base = TOP + PLOT;
			return { month, x, dividends, interest, base };
		})
	);

	const activeColumn = $derived(shown ?? tappedMonth ?? focusedMonth);
	const keyboardIndex = $derived(focusedMonth ?? Math.max(0, income.months.length - 1));

	const hoverView = $derived.by(() => {
		if (activeColumn === null) return null;
		const column = columns[activeColumn];
		if (!column) return null;
		const placement = placeHoverReadout({
			anchorX: column.x + bar / 2,
			anchorY: TOP + PLOT / 2,
			width: readoutWidth || 224,
			height: readoutHeight || 118,
			plotLeft: LEFT,
			plotRight: Math.max(LEFT, width - RIGHT),
			plotTop: 4,
			plotBottom: HEIGHT - 4,
			containerLeft: 4,
			gap: Math.max(12, Math.ceil(bar / 2) + 8)
		});
		return { month: column.month, placement };
	});

	const legendItems = $derived<SeriesLegendItem[]>([
		{ key: 'dividends', label: t('investments.dividends'), color: DIVIDENDS_COLOR },
		{ key: 'interest', label: t('investments.interest'), color: INTEREST_COLOR }
	]);

	function seriesOpacity(seriesKey: 'dividends' | 'interest', colIndex: number): number {
		const colDim = activeColumn !== null && activeColumn !== colIndex;
		const seriesDim = legendHovered !== null && legendHovered !== seriesKey;
		if (colDim && seriesDim) return 0.25;
		if (colDim || seriesDim) return 0.42;
		return 1;
	}

	function columnAria(month: PayoutsReport['months'][number]): string {
		return t('investments.monthColumnAria', {
			month: formatMonth(`${month.month}-01`),
			dividends: `${money(month.dividends, 0)} ${unit}`,
			interest: `${money(month.interest, 0)} ${unit}`,
			tax: `${money(withheld(month.tax), 0)} ${unit}`
		});
	}

	const liveAnnouncement = $derived.by(() => {
		if (!hoverView) return '';
		const detail = hoverView.month;
		return `${columnAria(detail)}, ${money(net(detail), 0)} ${unit} ${t('investments.netShort')}`;
	});

	function handleColumnClick(index: number) {
		if (lastPointerType === 'touch') {
			tappedMonth = tappedMonth === index ? null : index;
			return;
		}
		tappedMonth = tappedMonth === index ? null : index;
	}

	function handleColumnFocus(index: number, event: FocusEvent) {
		const target = event.currentTarget;
		if (target instanceof Element && target.matches(':focus-visible')) {
			focusedMonth = index;
		}
	}

	function handleColumnKeydown(index: number, event: KeyboardEvent) {
		if (event.key === 'Enter' || event.key === ' ') {
			event.preventDefault();
			tappedMonth = tappedMonth === index ? null : index;
			return;
		}
		const next = resolveMonthIndex(event.key, index, columns.length);
		if (next === undefined) return;
		event.preventDefault();
		if (next === null) {
			tappedMonth = null;
			focusedMonth = null;
			return;
		}
		focusedMonth = next;
		svgRef?.querySelector<SVGRectElement>(`[data-month-hit="${next}"]`)?.focus();
	}

	function handleWindowClick(event: MouseEvent) {
		if (tappedMonth === null) return;
		const target = event.target;
		if (
			target instanceof Element &&
			rootRef?.contains(target) &&
			target.closest('[data-month-hit]')
		) {
			return;
		}
		tappedMonth = null;
	}

	function handleWindowKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape' && (tappedMonth !== null || focusedMonth !== null)) {
			tappedMonth = null;
			focusedMonth = null;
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
		};
		node.addEventListener('pointerdown', trackPointer);
		node.addEventListener('pointerleave', clearHover);
		return () => {
			node.removeEventListener('pointerdown', trackPointer);
			node.removeEventListener('pointerleave', clearHover);
		};
	});

	const emptyMonthsText = $derived(
		income.months.length === 1
			? t('investments.incomeEmptyOneMonth')
			: t('investments.incomeEmptyMonths')
	);

	const holdingsTitle = $derived(
		income.holdings.length === 1
			? t('investments.oneHoldingPaid')
			: t('investments.manyHoldingsPaid', { count: income.holdings.length })
	);

	const HOLDINGS_COLS = 'sm:grid-cols-[minmax(0,1fr)_6.25rem_5.5rem_6rem_6.5rem_6.5rem_1rem]';
	const href = (holding: PayoutsReport['holdings'][number]) =>
		`${resolve('/transactions')}?${transactionsOf(holding, income, owner)}`;
</script>

<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />

{#snippet holdingsActions()}
	<span class="hidden text-caption text-ink-muted sm:inline">
		{t('investments.amountsInCurrency', { currency: unit })}
	</span>
{/snippet}

<section class="rounded-lead border border-line bg-panel px-5 py-5" aria-labelledby="paid">
	<header class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
		<h2 id="paid" class="min-w-0 truncate text-small text-ink-secondary">
			{heroTitle}
		</h2>
		{#if range}
			<p class="text-small text-ink-muted tabular-nums sm:text-right">{range}</p>
		{/if}
	</header>

	<div class="mt-2">
		<div class="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
			<p class="text-hero font-medium tracking-tight text-ink tabular-nums">
				<Amount value={total} {currency} places={0} />
			</p>
			{#if moved !== null}
				{@const yoyLabel = t('common.yoyPct', { pct: moved.formatted })}
				<Popover.Root bind:open={yoyInfoOpen}>
					<Popover.Trigger
						type="button"
						aria-label={`${yoyLabel}: ${t('common.yoyTitle')}`}
						class="-my-2.5 inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center rounded-control focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:min-h-0 sm:min-w-0"
					>
						<span
							class={cn(
								'inline-flex items-center rounded-control px-1.5 py-0.5 text-caption font-medium whitespace-nowrap tabular-nums transition-opacity hover:opacity-85 motion-reduce:transition-none',
								pillTone(moved.tone)
							)}
						>
							{yoyLabel}
						</span>
					</Popover.Trigger>
					<Popover.Portal>
						<Popover.Content
							sideOffset={6}
							align="start"
							class="z-50 max-w-72 rounded-panel border border-line bg-raised p-3 text-caption leading-relaxed text-ink-secondary shadow-float"
						>
							{t('common.yoyTitle')}
						</Popover.Content>
					</Popover.Portal>
				</Popover.Root>
			{/if}
		</div>

		<div class="mt-1.5 flex items-center gap-1 text-small text-ink-secondary">
			<span>{t('investments.afterTaxShort')}</span>
			<Popover.Root bind:open={infoOpen}>
				<Popover.Trigger
					aria-label={t('investments.payoutsInfoAria')}
					title={t('investments.payoutsInfoAria')}
					class="-my-2 inline-flex size-11 shrink-0 items-center justify-center rounded-full text-ink-muted transition-colors hover:bg-sunken hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:size-7"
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
							<p>{t('investments.afterTaxNote')}</p>
							<p>{t('investments.payoutsMarginNote')}</p>
						</div>
					</Popover.Content>
				</Popover.Portal>
			</Popover.Root>
		</div>

		{#if trailing}
			<p class="mt-1.5 max-w-prose text-caption text-ink-muted">
				{t('investments.last12MonthsPaidBefore')}
				<Amount
					value={net(trailing)}
					{currency}
					places={0}
					class="font-medium text-ink"
				/>{#if approximate(trailing.tax) !== 0},
					<Amount value={paid(trailing)} {currency} places={0} class="text-ink-secondary" />
					{t('investments.last12MonthsBeforeTax')}{:else}.{/if}
			</p>
		{/if}
	</div>

	<dl class="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 border-t border-line pt-4 sm:grid-cols-4">
		<div>
			<dt class="text-caption text-ink-secondary">{t('investments.dividends')}</dt>
			<dd class="mt-0.5 text-title font-medium text-ink tabular-nums">
				<Amount value={income.totals.dividends} {currency} places={0} />
			</dd>
		</div>
		<div>
			<dt class="text-caption text-ink-secondary">{t('investments.interest')}</dt>
			<dd class="mt-0.5 text-title font-medium text-ink tabular-nums">
				<Amount value={income.totals.interest} {currency} places={0} />
			</dd>
		</div>
		<div>
			<dt class="text-caption text-ink-secondary">{t('investments.beforeTax')}</dt>
			<dd class="mt-0.5 text-title font-medium text-ink tabular-nums">
				<Amount value={beforeTax} {currency} places={0} />
			</dd>
		</div>
		<div>
			<dt class="text-caption text-ink-secondary">{t('investments.taxWithheld')}</dt>
			<dd class="mt-0.5 text-title font-medium text-ink-secondary tabular-nums">
				<Amount value={withheld(income.totals.tax)} {currency} places={0} />
			</dd>
		</div>
	</dl>
</section>

<Panel class="mt-6" title={t('investments.monthByMonth')} note={t('investments.beforeTax')}>
	{#if !hasAnyPayouts}
		<p class="py-6 text-center text-body text-ink-secondary">{emptyMonthsText}</p>
	{:else}
		<div bind:this={rootRef} bind:clientWidth={width}>
			<span id={hintId} class="sr-only">{t('investments.monthColumnHint')}</span>
			<div class="relative">
				<svg
					bind:this={svgRef}
					viewBox="0 0 {width} {HEIGHT}"
					class="block h-[212px] w-full"
					role="img"
					aria-label={t('investments.incomeChartAria')}
				>
					<line x1={LEFT} x2={width - RIGHT} y1={TOP} y2={TOP} class="stroke-chart-grid" />
					<line
						x1={LEFT}
						x2={width - RIGHT}
						y1={TOP + PLOT / 2}
						y2={TOP + PLOT / 2}
						class="stroke-chart-grid"
					/>
					<text x={LEFT - 8} y={TOP + 4} text-anchor="end" class="fill-ink-muted text-caption"
						>{shortTick(String(top))}</text
					>
					<text
						x={LEFT - 8}
						y={TOP + PLOT / 2 + 4}
						text-anchor="end"
						class="fill-ink-muted text-caption">{shortTick(String(mid))}</text
					>
					<text
						x={LEFT - 8}
						y={TOP + PLOT + 3}
						text-anchor="end"
						class="fill-ink-muted text-caption">0</text
					>

					{#each columns as column, index (column.month.month)}
						{@const isColumnActive = activeColumn === index}
						{@const isJan = spansYears && column.month.month.endsWith('-01')}
						<g
							role="presentation"
							onpointerenter={(event) => {
								if (event.pointerType !== 'touch') shown = index;
							}}
							onpointerleave={(event) => {
								if (event.pointerType !== 'touch' && shown === index) shown = null;
							}}
						>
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
							{#if column.dividends > 0}
								<rect
									x={column.x}
									y={column.base - column.dividends}
									width={bar}
									height={column.dividends}
									rx={column.interest > 0 ? 0 : 2}
									fill={DIVIDENDS_COLOR}
									opacity={seriesOpacity('dividends', index)}
									class="pointer-events-none transition-opacity duration-150 motion-reduce:transition-none"
								/>
							{/if}
							{#if column.interest > 0}
								<rect
									x={column.x}
									y={column.base - column.dividends - column.interest}
									width={bar}
									height={column.interest}
									rx="2"
									fill={INTEREST_COLOR}
									opacity={seriesOpacity('interest', index)}
									class="pointer-events-none transition-opacity duration-150 motion-reduce:transition-none"
								/>
							{/if}
							{#if tickIndices.has(index)}
								<text
									x={column.x + bar / 2}
									y={HEIGHT - 6}
									text-anchor="middle"
									opacity={activeColumn === null || isColumnActive ? 1 : 0.45}
									class={cn(
										'pointer-events-none text-caption transition-opacity duration-150 motion-reduce:transition-none',
										isColumnActive
											? 'fill-ink font-medium'
											: isJan
												? 'fill-ink-secondary font-medium'
												: 'fill-ink-muted'
									)}
								>
									{monthTickLabel(column.month.month, spansYears)}
								</text>
							{/if}
							<rect
								x={LEFT + step * index}
								y={TOP}
								width={step}
								height={PLOT}
								fill="transparent"
								data-month-hit={index}
								role="button"
								tabindex={index === keyboardIndex ? 0 : -1}
								aria-label={columnAria(column.month)}
								aria-describedby={hintId}
								class="cursor-pointer focus:outline-none focus-visible:stroke-focus focus-visible:stroke-2"
								onclick={() => handleColumnClick(index)}
								onfocus={(event) => handleColumnFocus(index, event)}
								onblur={() => {
									if (focusedMonth === index) focusedMonth = null;
								}}
								onkeydown={(event) => handleColumnKeydown(index, event)}
							/>
						</g>
					{/each}
					<line
						x1={LEFT}
						x2={width - RIGHT}
						y1={TOP + PLOT}
						y2={TOP + PLOT}
						class="pointer-events-none stroke-line-strong"
					/>
				</svg>

				{#if hoverView}
					{@const detail = hoverView.month}
					<div
						bind:offsetWidth={readoutWidth}
						bind:offsetHeight={readoutHeight}
						data-chart-readout
						class="pointer-events-none absolute z-20 min-w-52 max-w-[min(18rem,calc(100%-8px))] rounded-panel border border-line bg-raised/95 px-3 py-2.5 text-caption text-ink shadow-float tabular-nums"
						style:left="{hoverView.placement.left}px"
						style:top="{hoverView.placement.top}px"
					>
						<div class="flex items-baseline justify-between gap-3 font-medium text-ink">
							<span>{formatMonth(`${detail.month}-01`)}</span>
							<span>
								<Amount value={net(detail)} {currency} />
								<span class="font-normal text-ink-muted">{t('investments.netShort')}</span>
							</span>
						</div>
						<dl class="mt-2 grid gap-1 border-t border-line pt-2 text-ink-secondary">
							<div class="flex items-center justify-between gap-3">
								<dt class="flex items-center gap-1.5">
									<Swatch color={DIVIDENDS_COLOR} />
									<span>{t('investments.dividends')}</span>
								</dt>
								<dd class="text-ink"><Amount value={detail.dividends} {currency} /></dd>
							</div>
							<div class="flex items-center justify-between gap-3">
								<dt class="flex items-center gap-1.5">
									<Swatch color={INTEREST_COLOR} />
									<span>{t('investments.interest')}</span>
								</dt>
								<dd class="text-ink"><Amount value={detail.interest} {currency} /></dd>
							</div>
							<div class="flex items-center justify-between gap-3">
								<dt>{t('investments.taxWithheld')}</dt>
								<dd class="text-ink-secondary">
									<Amount value={withheld(detail.tax)} {currency} />
								</dd>
							</div>
						</dl>
					</div>
				{/if}
			</div>

			<p class="sr-only" role="status" aria-live="polite">{liveAnnouncement}</p>

			<SeriesLegend
				items={legendItems}
				hidden={hiddenSeries}
				highlighted={legendHovered}
				onhover={(key) => (legendHovered = key)}
				onchange={(next) => (hiddenSeries = next)}
				label={t('chart.legendAria')}
				class="mt-3"
			/>
		</div>
	{/if}
</Panel>

<Panel
	id="paying-title"
	class="mt-6"
	title={holdingsTitle}
	note={t('investments.holdingsPaidSubtitle')}
	actions={income.holdings.length > 0 ? holdingsActions : undefined}
>
	{#if !income.holdings.length}
		<p class="text-body text-ink-secondary">{emptyMonthsText}</p>
	{:else}
		<div
			class={cn(
				'hidden items-center gap-x-4 pb-2 text-caption text-ink-muted sm:grid',
				HOLDINGS_COLS
			)}
			aria-hidden="true"
		>
			<span>{t('investments.colHolding')}</span>
			<span class="text-right">{t('investments.dividends')}</span>
			<span class="text-right">{t('investments.interest')}</span>
			<span class="text-right">{t('investments.taxWithheld')}</span>
			<span class="text-right font-medium text-ink-secondary">{t('investments.netLabel')}</span>
			<span class="text-right">{t('investments.colLastPaid')}</span>
			<span class="size-4"></span>
		</div>
		<ul class="border-t border-line">
			{#each income.holdings as holding (`${holding.key}/${holding.account ?? ''}/${holding.owner ?? ''}`)}
				{@const logo = holding.symbol ? logos[holding.symbol] : undefined}
				{@const title = payingName(holding)}
				{@const asset = assetOfInstrumentType(holding.type, holding.account)}
				{@const secondaryMeta = holding.account
					? t('investments.unnamedPayments')
					: title !== holding.key
						? holding.key
						: null}
				{@const hasTax = approximate(holding.tax) !== 0}
				{@const hasDesktopMeta = Boolean(asset || secondaryMeta)}
				{@const detailCells = [
					{ label: t('investments.dividends'), value: holding.dividends, muted: false },
					{ label: t('investments.interest'), value: holding.interest, muted: false },
					{ label: t('investments.taxWithheld'), value: withheld(holding.tax), muted: true }
				]}
				<li
					class="border-t border-line first:border-t-0 [contain-intrinsic-size:auto_4.5rem] [content-visibility:auto]"
				>
					<a
						href={href(holding)}
						class={cn(
							'-mx-2 grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-x-3 rounded-control px-2 py-3 transition-colors hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:gap-x-4 dark:hover:bg-raised',
							HOLDINGS_COLS
						)}
					>
						<span class="flex min-w-0 items-center gap-3">
							{#if logo}
								<img
									src={logo}
									alt=""
									width="28"
									height="28"
									loading="lazy"
									class="size-7 shrink-0 rounded-control border border-line bg-panel object-contain p-0.5 dark:border-0 dark:bg-ink"
								/>
							{:else}
								<LogoBadge symbol={holding.symbol ?? holding.key} name={title} {asset} />
							{/if}
							<span class="min-w-0">
								<span class="block truncate font-medium text-ink">{title}</span>
								{#if hasDesktopMeta || hasTax}
									<span
										class={cn(
											'flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-small text-ink-muted',
											!hasDesktopMeta && 'sm:hidden'
										)}
									>
										{#if asset}
											<span class="inline-flex items-center gap-1.5 text-ink-secondary">
												<Swatch color={assetColor(asset)} class="size-2 rounded-full" />
												{assetName(asset)}
											</span>
										{/if}
										{#if secondaryMeta}
											{#if asset}
												<span aria-hidden="true">·</span>
											{/if}
											<span class="truncate">{secondaryMeta}</span>
										{/if}
										{#if hasTax}
											{#if hasDesktopMeta}
												<span aria-hidden="true" class="sm:hidden">·</span>
											{/if}
											<span class="shrink-0 sm:hidden"
												>{t('investments.mobileGrossTax', {
													gross: money(paid(holding), 0),
													tax: money(withheld(holding.tax), 0)
												})}</span
											>
										{/if}
									</span>
								{/if}
								<span class="block text-caption text-ink-muted sm:hidden"
									>{t('investments.lastDateShort', { date: day(holding.last) })}</span
								>
							</span>
						</span>
						<span class="text-right font-medium text-ink sm:hidden">
							<span class="sr-only">{`${t('investments.netLabel')}: `}</span><Amount
								value={net(holding)}
								{currency}
							/>
						</span>
						{#each detailCells as cell (cell.label)}
							<span class={cn('hidden text-right sm:block', cell.muted && 'text-ink-secondary')}>
								<span class="sr-only">{`${cell.label}: `}</span
								>{#if approximate(cell.value) === 0}<span class="text-ink-muted">–</span
									>{:else}<Amount value={cell.value} />{/if}
							</span>
						{/each}
						<span class="hidden text-right font-medium text-ink sm:block">
							<span class="sr-only">{`${t('investments.netLabel')}: `}</span><Amount
								value={net(holding)}
								{currency}
							/>
						</span>
						<span class="hidden text-right text-small text-ink-secondary sm:block">
							<span class="sr-only">{`${t('investments.colLastPaid')}: `}</span>{day(holding.last)}
						</span>
						<ChevronRight class="size-4 shrink-0 text-ink-muted" aria-hidden="true" />
					</a>
				</li>
			{/each}
		</ul>
	{/if}
</Panel>
