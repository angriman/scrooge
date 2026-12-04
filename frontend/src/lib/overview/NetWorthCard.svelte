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
	import NetWorthChart, { type Day } from '#lib/charts/NetWorthChart.svelte';
	import SeriesLegend from '#lib/charts/SeriesLegend.svelte';
	import { netWorthChartLabel } from '#lib/charts/netWorth.js';
	import { pruneHidden } from '#lib/charts/seriesFilter.js';
	import { downloadCsv } from '#lib/format/csv.js';
	import { addDays, day } from '#lib/format/date.js';
	import { short, sum } from '#lib/format/number.js';
	import { joinList, t } from '#lib/i18n/index.svelte.js';
	import type { NetWorthMonths, Series } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Performance from '#lib/ui/Performance.svelte';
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
		rangeOptions,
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
		/** Whether the month-ends table dialog is open. */
		tableOpen: boolean;
		ontableopen: (open: boolean) => void;
		/** The month-ends, asked for once the table dialog is opened. */
		months: Promise<NetWorthMonths> | null;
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
		tableOpen,
		ontableopen,
		months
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
		const current = untrack(() => hidden);
		const next = pruneHidden(partKeys, current);
		if (next !== current) hidden = next;
	});

	const last = $derived(series.total.length - 1);
	const lastDay = $derived(addDays(series.first!, last));
	const activeWindow = $derived(rangeWindow(range, series.first!, series.total.length));
	const parts = $derived(series.parts.filter((part) => !hidden.has(part.name)));

	/** What is shown adds up to this on the `index`th day: net worth, or the parts left in. */
	const shownOn = (index: number) =>
		hidden.size ? sum(parts.map((part) => part.values[index])) : series.total[index];

	const at = $derived(hovered?.index ?? last);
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
	const whenText = $derived(
		hovered
			? t('overview.onDay', { date: day(hovered.day) })
			: `${t('overview.asOf', { date: day(lastDay) })}${
					through ? t('overview.statementsUpTo', { date: day(through) }) : ''
				}`
	);
	const whenTitle = $derived(
		!hovered && through
			? t('overview.asOfWithStatementsTitle', { date: day(lastDay), covered: day(through) })
			: whenText
	);

	// What the headline adds up: the fewer names, whether those left out or those kept.
	const shownTitle = $derived(
		hidden.size === 0
			? title
			: hidden.size <= parts.length
				? t('overview.without', { title, excluded: joinList([...hidden].map(nameOf)) })
				: joinList(parts.map((part) => nameOf(part.name)))
	);
	const firstShownDay = $derived(
		series.first && activeWindow ? addDays(series.first, activeWindow.start) : null
	);
	const lastShownDay = $derived(
		series.first && activeWindow ? addDays(series.first, activeWindow.end) : lastDay
	);
	const chartLabel = $derived(
		netWorthChartLabel(
			shownTitle,
			activeSeriesBy,
			parts.length > 0 && hidden.size <= parts.length,
			firstShownDay,
			lastShownDay
		)
	);

	const ranges = $derived(rangeOptions(series.first, lastDay));
	const selectedRange = $derived<Range | ''>(
		ranges.some((option) => option.value === range) ? range : ''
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
</script>

<section class="rounded-lead border border-line bg-panel" aria-labelledby="net-worth">
	<div
		class="grid grid-cols-1 content-start gap-x-6 px-5 pt-5 [grid-template-areas:'title'_'figure'_'moved'_'when'] sm:h-[7.75rem] sm:grid-cols-[minmax(0,1fr)_auto] sm:items-baseline sm:[grid-template-areas:'title_when'_'figure_figure'_'moved_moved']"
		data-hero-header
	>
		<h1 id="net-worth" class="truncate text-small text-ink-secondary [grid-area:title]">
			{shownTitle}
		</h1>
		<p
			class="mt-1 text-hero font-medium tracking-tight text-ink [grid-area:figure]"
			aria-live="polite"
		>
			<Amount value={headline} {currency} />
		</p>
		<Performance
			amount={change?.amount ?? null}
			percent={change?.percent ?? null}
			size="compact"
			suffix={rangePhrase(range, series.first)}
			class="mt-1.5 min-h-6 [grid-area:moved]"
		/>
		<p
			class="mt-1 text-small text-ink-muted [grid-area:when] sm:mt-0 sm:truncate sm:text-right"
			title={whenTitle}
		>
			{whenText}
		</p>
	</div>

	<div
		class="mt-4 flex flex-col gap-2 px-5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between lg:h-9 lg:flex-nowrap"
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
		<div class="flex max-w-full items-center gap-2 self-end sm:ml-auto sm:self-auto">
			<Segmented
				label={t('overview.rangeAria')}
				value={selectedRange}
				options={ranges}
				onchange={(chosen) => {
					if (chosen) onrange(chosen);
				}}
			/>
			<TableButton
				bind:ref={tableButton}
				label={t('overview.openTableAria')}
				open={tableOpen}
				onclick={() => ontableopen(!tableOpen)}
			/>
		</div>
	</div>

	<div aria-busy={loading} class={cn('transition-opacity', loading && 'opacity-60')}>
		<div class="mt-4 px-5">
			<div
				class="h-[clamp(220px,38vh,380px)] rounded-panel border border-line bg-sunken/25 p-2"
				data-chart-box
			>
				{#if error}
					<div class="flex h-full items-center justify-center px-4">
						<p
							class="flex max-w-md items-start gap-2 rounded-panel border border-caution/40 bg-caution-soft px-3 py-2 text-small text-ink"
							role="alert"
						>
							<CircleAlert class="mt-0.5 size-4 shrink-0 text-caution" aria-hidden="true" />
							{error}
						</p>
					</div>
				{:else}
					<NetWorthChart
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
		<!-- Reserve a fixed 2-row legend slot with clear spacing below the graph frame so switching breakdowns or toggling pills never shifts card height. -->
		<div class="mt-3 h-20 overflow-y-auto px-5 pt-1 pb-4" data-legend-box>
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
