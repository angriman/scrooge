<!--
@component
The lead of the first page: net worth, how it moved over the range shown, and its chart. The
legend is also a filter: a part clicked away leaves the chart, and the headline and its change
become what the parts still shown add up to. Pointing at a day writes that day's figures in the
headline and the legend. A secondary action opens the month-end data table and CSV export in a
dialog.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import SeriesChart, { type Day } from '#lib/charts/SeriesChart.svelte';
	import SeriesLegend from '#lib/charts/SeriesLegend.svelte';
	import { netWorthChartLabel } from '#lib/charts/netWorth.js';
	import {
		formatFilteredTitle,
		includesBreakdownTitle,
		pruneHidden
	} from '#lib/charts/seriesFilter.js';
	import { downloadCsv } from '#lib/format/csv.js';
	import { addDays, day } from '#lib/format/date.js';
	import { short, sum } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Day as IsoDay, NetWorthMonths, PricesStatusSummary, Series } from '#lib/types.js';
	import HeroHeader from '#lib/ui/HeroHeader.svelte';
	import Notice, { type NoticeAction } from '#lib/ui/Notice.svelte';
	import { pastYears, standardRangeOptions } from '#lib/period.js';
	import PriceFreshnessControl from '#lib/ui/PriceFreshnessControl.svelte';
	import RangePicker from '#lib/ui/RangePicker.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import TableButton from '#lib/ui/TableButton.svelte';
	import TableDialog from '#lib/ui/TableDialog.svelte';
	import { cn } from '#lib/ui/cn.js';
	import MonthEnds from './MonthEnds.svelte';
	import { filterMonthEnds, monthEndsCsv } from './monthEnds.js';
	import {
		arrivedBetween,
		change as moveOf,
		rangeLabel,
		rangePhrase,
		rangeWindow,
		type Range
	} from './range.js';

	interface Props {
		series: Series;
		/** Which breakdown `series` currently represents (may lag behind `by` while loading). */
		seriesBy?: string;
		colors: ReadonlyMap<string, string>;
		nameOf?: (name: string) => string;
		/** What the headline is of: `Net worth`, `Anna’s net worth`. */
		title: string;
		currency: string;
		/** The monthly-statement floor shared with the header (`statementsUpTo`), when the latest
		 * valuation extends beyond it. */
		through: string | null;
		range: Range;
		onrange: (range: Range) => void;
		/** How the chart may be cut, and how it is; nothing to choose when there is one way. */
		breakdowns: readonly { value: string; label: string }[];
		by: string;
		onby: (by: string) => void;
		/** Whether an uncached breakdown is currently being fetched. */
		loading?: boolean;
		/** Inline error message when a lazy breakdown fetch failed. */
		error?: string | null;
		/** Optional inline action shown alongside the lazy breakdown error (e.g. Fetch prices). */
		errorAction?: NoticeAction;
		/** Whether the month-ends table dialog is open. */
		tableOpen: boolean;
		ontableopen: (open: boolean) => void;
		/** The month-ends, asked for once the table dialog is opened. */
		months: Promise<NetWorthMonths> | null;
		/** Latest stored market price/FX date for the freshness popover. */
		latestPriceDate?: IsoDay | null;
		/** Persisted market-data refresh settings and last-check metadata. */
		priceStatus?: PricesStatusSummary | null;
		/** Whether manual price refreshes are allowed (`!read_only && session.prices`). */
		canFetchPrices?: boolean;
		/** True while a manual or background market-data refresh is in flight. */
		refreshingPrices?: boolean;
		/** Link to Settings -> System to change auto-refresh settings. */
		priceSettingsHref?: string;
		/** Triggered when clicking the hero refresh button. */
		onrefreshprices?: () => void;
	}

	let {
		series,
		seriesBy,
		colors,
		nameOf = (name: string) => name,
		title,
		currency,
		through,
		range,
		onrange,
		breakdowns,
		by,
		onby,
		loading = false,
		error = null,
		errorAction,
		tableOpen,
		ontableopen,
		months,
		latestPriceDate,
		priceStatus = null,
		canFetchPrices = false,
		refreshingPrices = false,
		priceSettingsHref,
		onrefreshprices
	}: Props = $props();

	const activeSeriesBy = $derived(seriesBy ?? by);

	let hidden = $state<ReadonlySet<string>>(new Set());
	let hovered = $state<Day | null>(null);
	let pinnedSlice = $state<string | null>(null);
	let activeSlice = $state<string | null>(null);
	let legendHovered = $state<string | null>(null);

	const partKeys = $derived(series.parts.map((part) => part.name));

	$effect.pre(() => {
		void activeSeriesBy;
		hidden = new Set();
		hovered = null;
		pinnedSlice = null;
		activeSlice = null;
		legendHovered = null;
	});

	$effect.pre(() => {
		void range;
		hovered = null;
	});

	$effect.pre(() => {
		const current = untrack(() => hidden);
		const next = pruneHidden(partKeys, current);
		if (next !== current) hidden = next;
	});

	const last = $derived(series.total.length - 1);
	const lastDay = $derived(addDays(series.first!, last));
	const activeWindow = $derived(rangeWindow(range, series.first!, series.total.length));
	const windowEnd = $derived(activeWindow?.end ?? last);
	const lastShownDay = $derived(
		series.first && activeWindow ? addDays(series.first, activeWindow.end) : lastDay
	);
	const parts = $derived(series.parts.filter((part) => !hidden.has(part.name)));

	/** What is shown adds up to this on the `index`th day: net worth, or the parts left in. */
	const shownOn = (index: number) =>
		hidden.size ? sum(parts.map((part) => part.values[index])) : series.total[index];

	const at = $derived(hovered?.index ?? windowEnd);
	const headline = $derived(shownOn(at));
	// What moved over the range, leaving out what accounts brought when they came into view.
	const change = $derived.by(() => {
		if (!activeWindow || activeWindow.base < 0 || activeWindow.end < activeWindow.base) return null;
		const arrivals = hidden.size ? parts.map((part) => part.arrived) : [series.arrived];
		return moveOf(
			shownOn(activeWindow.base),
			shownOn(activeWindow.end),
			arrivedBetween(arrivals, activeWindow.base, activeWindow.end)
		);
	});
	const shownThrough = $derived(through && lastShownDay > through ? through : null);
	const whenText = $derived(
		hovered
			? t('overview.onDay', { date: day(hovered.day) })
			: `${t('overview.asOf', { date: day(lastShownDay) })}${
					shownThrough ? t('overview.statementsUpTo', { date: day(shownThrough) }) : ''
				}`
	);

	const visiblePartKeys = $derived(parts.map((part) => part.name));
	// What the headline adds up: the fewer names, whether those left out or those kept.
	const shownTitle = $derived(formatFilteredTitle(title, visiblePartKeys, hidden, nameOf));
	const firstShownDay = $derived(
		series.first && activeWindow ? addDays(series.first, activeWindow.start) : null
	);
	const chartLabel = $derived(
		netWorthChartLabel(
			shownTitle,
			activeSeriesBy,
			includesBreakdownTitle(visiblePartKeys.length, hidden.size),
			firstShownDay,
			lastShownDay
		)
	);

	const ranges = $derived(standardRangeOptions(series.first, lastDay));
	const years = $derived(pastYears(series.first, lastDay));
	const selectedRange = $derived<Range | ''>(
		ranges.some((option) => option.value === range) || (years as readonly string[]).includes(range)
			? range
			: ''
	);
	const legendItems = $derived(
		series.parts.map((part) => ({
			key: part.name,
			label: nameOf(part.name),
			color: colors.get(part.name) ?? 'var(--data-other)',
			value: short(part.values[at])
		}))
	);

	let tableButton = $state<HTMLButtonElement | null>(null);
	let resolvedMonths = $state.raw<NetWorthMonths | null>(null);
	$effect(() => {
		const pending = months;
		if (!pending) {
			resolvedMonths = null;
			return;
		}
		let cancelled = false;
		resolvedMonths = null;
		pending.then(
			(sent) => {
				if (!cancelled) resolvedMonths = sent;
			},
			() => {
				if (!cancelled) resolvedMonths = null;
			}
		);
		return () => {
			cancelled = true;
		};
	});

	const filteredMonths = $derived(
		resolvedMonths ? filterMonthEnds(resolvedMonths, range, lastDay) : null
	);
	const canDownload = $derived(Boolean(filteredMonths && filteredMonths.months.length > 0));
	const statementCoverageNote = $derived(
		through
			? t('overview.asOfWithStatementsTitle', {
					date: day(lastDay),
					covered: day(through)
				})
			: null
	);
	const freshnessDate = $derived(latestPriceDate !== undefined ? latestPriceDate : lastDay);
</script>

<section class="rounded-lead border border-line bg-panel" aria-labelledby="net-worth">
	<HeroHeader
		id="net-worth"
		headingTag="h2"
		title={shownTitle}
		value={headline}
		{currency}
		live
		amount={change?.amount ?? null}
		percent={change?.percent ?? null}
		suffix={rangePhrase(range, series.first)}
		asideText={whenText}
		fixedHeight
		class="px-5 pt-5"
	>
		{#snippet asideExtra()}
			<PriceFreshnessControl
				latestPriceDate={freshnessDate}
				status={priceStatus}
				canFetch={canFetchPrices}
				refreshing={refreshingPrices}
				statementNote={statementCoverageNote}
				settingsHref={priceSettingsHref}
				onrefresh={onrefreshprices}
			/>
		{/snippet}
	</HeroHeader>

	<div
		class="mt-4 flex flex-col gap-2 px-5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between lg:min-h-9 lg:flex-nowrap"
	>
		{#if breakdowns.length > 1}
			<div class="max-w-full self-start sm:self-auto">
				<Segmented
					label={t('overview.cutChartByAria')}
					value={by}
					options={breakdowns}
					onchange={onby}
				/>
			</div>
		{/if}
		<div
			class="flex max-w-full flex-wrap items-center justify-end gap-2 self-end sm:ml-auto sm:self-auto"
		>
			<RangePicker
				label={t('overview.rangeAria')}
				value={selectedRange}
				presets={ranges}
				{years}
				onchange={onrange}
			/>
			<TableButton
				bind:ref={tableButton}
				label={t('overview.openTableAria')}
				open={tableOpen}
				onclick={() => ontableopen(!tableOpen)}
			/>
		</div>
	</div>

	<div
		aria-busy={loading}
		class={cn('transition-opacity motion-reduce:transition-none', loading && 'opacity-60')}
	>
		<div class="mt-4 px-3 sm:px-5">
			<div class="h-[clamp(220px,38vh,360px)]" data-chart-box>
				{#if error}
					<div class="flex h-full items-center justify-center px-4">
						<Notice
							tone="caution"
							icon={CircleAlert}
							role="alert"
							action={errorAction}
							class="max-w-md"
						>
							{error}
						</Notice>
					</div>
				{:else}
					<SeriesChart
						layout="stacked"
						{series}
						{colors}
						{nameOf}
						window={activeWindow}
						{hidden}
						{currency}
						highlighted={legendHovered}
						bind:pinned={pinnedSlice}
						bind:activeSlice
						label={chartLabel}
						bind:hovered
						class="h-full w-full"
					/>
				{/if}
			</div>
		</div>
		{#if legendItems.length > 0}
			<div class="mt-3 border-t border-line px-5 py-3" data-legend-box>
				<SeriesLegend
					items={legendItems}
					{hidden}
					highlighted={activeSlice}
					pinned={pinnedSlice !== null}
					onhover={(key) => (legendHovered = key)}
					onchange={(next) => (hidden = next)}
					label={t('overview.partsShownAria')}
				/>
			</div>
		{:else}
			<div class="pb-4" data-legend-box></div>
		{/if}
	</div>
</section>

<TableDialog
	open={tableOpen}
	title={t('overview.tableDialogTitle')}
	description={rangeLabel(range, series.first)}
	onclose={() => ontableopen(false)}
	returnFocus={() => tableButton}
	{canDownload}
	ondownload={() => {
		if (!filteredMonths) return;
		downloadCsv(
			`net-worth-${range}-${currency.toLowerCase()}.csv`,
			monthEndsCsv(filteredMonths, currency)
		);
	}}
>
	{#if months}
		<MonthEnds {months} {currency} {range} {lastDay} />
	{/if}
</TableDialog>
