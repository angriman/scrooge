<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import Info from '@lucide/svelte/icons/info';
	import Minus from '@lucide/svelte/icons/minus';
	import Plus from '@lucide/svelte/icons/plus';
	import { Popover } from 'bits-ui';
	import { errorMessage, send } from '#lib/api.js';
	import type { Day } from '#lib/charts/NetWorthChart.svelte';
	import PerformanceChart from '#lib/charts/PerformanceChart.svelte';
	import SeriesLegend from '#lib/charts/SeriesLegend.svelte';
	import { netWorthChartLabel } from '#lib/charts/netWorth.js';
	import { benchmarkColor } from '#lib/design/data.js';
	import { day } from '#lib/format/date.js';
	import { currencySymbol, money, shortSigned, signedPercent, sum } from '#lib/format/number.js';
	import { joinList, t } from '#lib/i18n/index.svelte.js';
	import BaselinePicker from '#lib/investments/BaselinePicker.svelte';
	import { baselineLabel } from '#lib/investments/baselines.js';
	import { direction, missingBenchmarksNote, twrSinceNote } from '#lib/investments/performance.js';
	import type {
		PortfolioAccountChoice,
		PortfolioPerformanceReport,
		PricesFetched
	} from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		accountKindLabel,
		accountsButtonLabel,
		accountsParamFor,
		choiceState,
		clampTop,
		isAllSelection,
		isDefaultSelection,
		MAX_TOP,
		MIN_TOP,
		parseTop,
		selectedLeafKeys,
		shownTwr,
		sliceColors,
		sliceLabel,
		toChartSeries,
		TOP_PRESETS,
		type PerfBreakdown
	} from './portfolioPerformance.js';
	import { rangeLabel, type Range } from './range.js';

	interface Props {
		part: 'header' | 'breakdown' | 'controls' | 'body';
		report: PortfolioPerformanceReport | null;
		title: string;
		currency: string;
		through: string | null;
		multiplePeople: boolean;
		range: Range;
		by: PerfBreakdown;
		onby: (by: PerfBreakdown) => void;
		top: number;
		ontop: (top: number) => void;
		onaccounts: (accountsParam: string | null) => void;
		compare?: readonly string[];
		oncompare?: (compareParam: string | null) => void;
		token?: string | null;
		onfetched?: () => Promise<void> | void;
		hidden: ReadonlySet<string>;
		onhidden: (hidden: ReadonlySet<string>) => void;
		hovered: Day | null;
		onhover: (hovered: Day | null) => void;
		loading?: boolean;
		errors?: readonly string[];
	}

	let {
		part,
		report,
		title,
		currency,
		through,
		multiplePeople,
		range,
		by,
		onby,
		top,
		ontop,
		onaccounts,
		compare = [],
		oncompare,
		token = null,
		onfetched,
		hidden,
		onhidden,
		hovered,
		onhover,
		loading = false,
		errors = []
	}: Props = $props();

	let accountsOpen = $state(false);
	let topOpen = $state(false);
	let notesOpen = $state(false);

	const breakdowns = $derived([
		{ value: 'holding' as const, label: t('overview.perfByHolding') },
		{ value: 'account' as const, label: t('overview.perfByAccount') },
		{ value: 'total' as const, label: t('overview.total') }
	]);

	const chartData = $derived(report ? toChartSeries(report, by, top) : null);
	const slices = $derived(chartData?.slices ?? []);
	const series = $derived(chartData?.series ?? null);
	const colors = $derived(sliceColors(slices));
	const byKey = $derived(new Map(slices.map((slice) => [slice.key, slice])));
	const nameOf = $derived((key: string) => {
		const found = byKey.get(key);
		return found ? sliceLabel(found, slices, multiplePeople) : key;
	});

	const visibleSlices = $derived(slices.filter((slice) => !hidden.has(slice.key)));
	const lastIndex = $derived(series ? Math.max(0, series.total.length - 1) : 0);
	const at = $derived(hovered?.index ?? lastIndex);

	const headlineGain = $derived.by(() => {
		if (!series || !series.total.length) return null;
		if (!hidden.size) return series.total[at];
		return sum(visibleSlices.map((slice) => slice.values[at]));
	});

	const activeReturn = $derived(
		report ? shownTwr(report, slices, hidden) : { twr: null, twrSince: null }
	);
	const sinceNote = $derived(report ? twrSinceNote(report.first, activeReturn.twrSince) : null);

	const shownTitle = $derived(
		hidden.size === 0
			? title
			: hidden.size <= visibleSlices.length
				? t('overview.without', { title, excluded: joinList([...hidden].map(nameOf)) })
				: joinList(visibleSlices.map((slice) => nameOf(slice.key)))
	);

	const chartLabel = $derived(
		netWorthChartLabel(
			shownTitle,
			by,
			visibleSlices.length > 0 && hidden.size <= visibleSlices.length,
			report?.first ?? null,
			report?.last ?? null
		)
	);

	const choices = $derived(report?.accounts ?? []);
	const accountsLabel = $derived(accountsButtonLabel(choices, multiplePeople));
	const isDefaultAccounts = $derived(isDefaultSelection(choices));
	const isAllAccounts = $derived(isAllSelection(choices));
	let expandedAccounts = $state<Record<string, boolean>>({});
	$effect(() => {
		for (const choice of choices) {
			if (choiceState(choice) === 'mixed' && !expandedAccounts[choice.key]) {
				expandedAccounts[choice.key] = true;
			}
		}
	});

	const whenText = $derived(
		hovered
			? t('overview.onDay', { date: day(hovered.day) })
			: report?.first && report?.last
				? `${t('overview.perfSpanFromTo', {
						from: day(report.first),
						to: day(report.last)
					})}${through ? t('overview.statementsUpTo', { date: day(through) }) : ''}`
				: loading
					? t('overview.perfLoading')
					: ''
	);
	const arrivedText = $derived(
		sinceNote ??
			(report?.totals && !hidden.size
				? t('overview.perfWorthNow', {
						amount: money(report.totals.end, 0),
						currency: currencySymbol(currency)
					})
				: null)
	);

	const gainWay = $derived(direction(headlineGain, 2));
	const twrWay = $derived(direction(activeReturn.twr, 1));
	const baselines = $derived(report?.baselines ?? []);
	const overlays = $derived(
		baselines.map((baseline, index) => ({
			key: baseline.key,
			label: baselineLabel(baseline.key),
			color: benchmarkColor(index),
			values: baseline.values
		}))
	);
	const missingNote = $derived(missingBenchmarksNote(report?.missing_baselines ?? []));

	let fetching = $state(false);
	let fetchErrors = $state<string[]>([]);
	$effect.pre(() => {
		void range;
		void compare;
		fetchErrors = [];
	});

	async function fetchPrices() {
		if (!token || fetching) return;
		fetching = true;
		fetchErrors = [];
		try {
			const missing = report?.missing_baselines ?? [];
			const payload = missing.length ? { compare: missing } : {};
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

	let localHovered = $state<Day | null>(null);
	let pinnedSlice = $state<string | null>(null);
	let activeSlice = $state<string | null>(null);
	let legendHovered = $state<string | null>(null);
	$effect.pre(() => {
		void by;
		void top;
		void report;
		void range;
		pinnedSlice = null;
		activeSlice = null;
		legendHovered = null;
	});
	$effect(() => {
		if (part === 'body') onhover(localHovered);
	});
	$effect(() => {
		if (part === 'body' && hovered === null && localHovered !== null) {
			localHovered = null;
		}
	});

	const legendItems = $derived(
		slices.map((slice) => ({
			key: slice.key,
			label: nameOf(slice.key),
			color: colors.get(slice.key) ?? 'var(--data-other)',
			value: shortSigned(slice.values[at]),
			kind: 'line' as const
		}))
	);

	function toggleAccount(target: PortfolioAccountChoice) {
		const next = selectedLeafKeys(choices);
		const subs = target.sub_accounts;
		if (subs && subs.length > 1) {
			const allSelected = subs.every((sub) => next.has(sub.key));
			for (const sub of subs) {
				if (allSelected) next.delete(sub.key);
				else next.add(sub.key);
			}
		} else if (next.has(target.key)) {
			next.delete(target.key);
		} else {
			next.add(target.key);
		}
		onaccounts(accountsParamFor(choices, next));
	}

	function toggleSubAccount(subKey: string) {
		const next = selectedLeafKeys(choices);
		if (next.has(subKey)) next.delete(subKey);
		else next.add(subKey);
		onaccounts(accountsParamFor(choices, next));
	}

	function selectOnlyAccount(target: PortfolioAccountChoice) {
		const keys =
			target.sub_accounts && target.sub_accounts.length > 1
				? target.sub_accounts.map((sub) => sub.key)
				: [target.key];
		onaccounts(accountsParamFor(choices, new Set(keys)));
		accountsOpen = false;
	}

	function selectOnlySubAccount(subKey: string) {
		onaccounts(accountsParamFor(choices, new Set([subKey])));
		accountsOpen = false;
	}

	function selectDefaultAccounts() {
		onaccounts(null);
		accountsOpen = false;
	}

	function selectAllAccounts() {
		onaccounts(accountsParamFor(choices, new Set(choices.map((c) => c.key))));
		accountsOpen = false;
	}
</script>

{#if part === 'header'}
	<div
		class="grid grid-cols-1 gap-x-10 px-5 pt-5 [grid-template-areas:'title'_'figure'_'when'_'span'_'moved'_'arrived'] sm:grid-cols-[minmax(0,1fr)_auto] sm:items-baseline sm:[grid-template-areas:'title_span'_'figure_moved'_'when_arrived']"
	>
		<h1 id="portfolio-performance" class="truncate text-small text-ink-secondary [grid-area:title]">
			{shownTitle}
		</h1>
		<p
			class={cn(
				'mt-1 text-hero font-medium tracking-tight [grid-area:figure]',
				headlineGain === null
					? 'text-ink-muted'
					: gainWay === 'up'
						? 'text-gain'
						: gainWay === 'down'
							? 'text-loss'
							: 'text-ink'
			)}
			aria-live="polite"
		>
			{#if headlineGain === null}
				–
			{:else}
				<Amount value={headlineGain} {currency} sign />
			{/if}
		</p>
		{#if whenText}
			<p class="mt-1 text-small text-ink-muted [grid-area:when] sm:truncate" title={whenText}>
				{whenText}
			</p>
		{:else}
			<p class="mt-1 text-small text-ink-muted [grid-area:when]" aria-hidden="true">&nbsp;</p>
		{/if}
		<p class="mt-4 text-small text-ink-secondary [grid-area:span] sm:mt-0 sm:text-right">
			{rangeLabel(range, report?.first ?? null)}
		</p>
		<p
			class="mt-1 flex min-h-9 flex-wrap items-baseline gap-x-3 gap-y-1 [grid-area:moved] sm:min-h-0 sm:justify-end sm:text-right"
		>
			{#if activeReturn.twr !== null}
				<span
					class={cn(
						'rounded-control px-2 py-0.5 text-figure font-medium tracking-tight tabular-nums',
						twrWay === 'up' && 'bg-gain-soft text-gain',
						twrWay === 'down' && 'bg-loss-soft text-loss',
						twrWay === 'flat' && 'bg-sunken text-ink-secondary dark:bg-raised'
					)}
				>
					{signedPercent(activeReturn.twr)}
				</span>
			{:else if report?.totals && !hidden.size}
				<span class="text-body text-ink-muted">{t('overview.nothingInvested')}</span>
			{/if}
		</p>
		{#if arrivedText}
			<p
				class={cn(
					'mt-1 text-small text-ink-muted [grid-area:arrived] sm:max-w-64 sm:justify-self-end sm:truncate sm:text-right md:max-w-88 lg:max-w-lg',
					!sinceNote && 'tabular-nums'
				)}
				title={arrivedText}
			>
				{arrivedText}
			</p>
		{:else}
			<p
				class="mt-1 text-small text-ink-muted [grid-area:arrived] sm:text-right"
				aria-hidden="true"
			>
				&nbsp;
			</p>
		{/if}
	</div>
{:else if part === 'breakdown'}
	<Segmented label={t('overview.cutChartByAria')} value={by} options={breakdowns} onchange={onby} />
{:else if part === 'controls'}
	{#if choices.length > 0}
		<Popover.Root bind:open={accountsOpen}>
			<Popover.Trigger
				aria-label={t('overview.perfAccountsAria')}
				title={accountsLabel}
				class={cn(
					'inline-flex h-11 items-center gap-1 rounded-control border px-2 text-small transition-colors sm:h-8',
					isDefaultAccounts
						? 'border-line bg-sunken text-ink hover:border-line-strong'
						: 'border-brand/40 bg-brand-soft text-ink'
				)}
			>
				<span class="max-w-28 truncate xl:max-w-36">{accountsLabel}</span>
				<ChevronDown class="size-3.5 shrink-0 text-ink-secondary" aria-hidden="true" />
			</Popover.Trigger>
			<Popover.Portal>
				<Popover.Content
					sideOffset={6}
					align="end"
					class="z-50 max-h-[min(26rem,var(--bits-popover-content-available-height))] w-72 overflow-y-auto rounded-panel border border-line bg-raised p-2 shadow-float"
				>
					<ul class="grid gap-0.5" aria-label={t('overview.perfAccountsAria')}>
						{#each choices as choice (choice.key)}
							{@const displayName = multiplePeople
								? `${choice.name} (${choice.owner})`
								: choice.name}
							{@const state = choiceState(choice)}
							{@const subs = choice.sub_accounts ?? []}
							{@const hasSubs = subs.length > 1}
							{@const isExpanded = hasSubs && Boolean(expandedAccounts[choice.key])}
							<li>
								<div
									class="flex items-center justify-between gap-1 rounded-control px-2 py-1.5 hover:bg-sunken dark:hover:bg-panel"
								>
									{#if hasSubs}
										<button
											type="button"
											aria-expanded={isExpanded}
											aria-label={t(
												isExpanded ? 'accounts.collapseSubAccounts' : 'accounts.expandSubAccounts',
												{ account: displayName }
											)}
											onclick={() => (expandedAccounts[choice.key] = !isExpanded)}
											class="-ml-1 grid min-h-9 min-w-7 shrink-0 place-items-center rounded-control text-ink-muted hover:text-ink sm:size-6 sm:min-h-0 sm:min-w-0"
										>
											<ChevronDown
												class={cn('size-3.5 transition-transform', !isExpanded && '-rotate-90')}
												aria-hidden="true"
											/>
										</button>
									{/if}
									<button
										type="button"
										role="checkbox"
										aria-checked={state === 'mixed' ? 'mixed' : state === 'checked'}
										onclick={() => toggleAccount(choice)}
										class="flex min-h-9 min-w-0 flex-1 items-center gap-2.5 text-left text-small sm:min-h-0"
									>
										<span
											class={cn(
												'grid size-4 shrink-0 place-items-center rounded-[4px] border transition-colors',
												state !== 'unchecked'
													? 'border-brand bg-brand text-on-brand'
													: 'border-line-strong bg-panel'
											)}
											aria-hidden="true"
										>
											{#if state === 'checked'}
												<Check class="size-3 stroke-[2.5]" />
											{:else if state === 'mixed'}
												<Minus class="size-3 stroke-[2.5]" />
											{/if}
										</span>
										<span class="min-w-0 flex-1">
											<span class="block truncate text-ink">{displayName}</span>
											<span class="block text-caption text-ink-muted">
												{accountKindLabel(choice.kind)}{#if hasSubs}
													· {t('accounts.currenciesCount', { count: subs.length })}{/if}
											</span>
										</span>
									</button>
									<button
										type="button"
										onclick={() => selectOnlyAccount(choice)}
										class="shrink-0 rounded-control px-2 py-1 text-caption font-medium text-brand hover:bg-brand-soft hover:text-brand-hover"
									>
										{t('overview.perfAccountOnly')}
									</button>
								</div>
								{#if isExpanded}
									<ul class="mt-0.5 ml-5 grid gap-0.5 border-l border-line pl-2">
										{#each subs as sub (sub.key)}
											<li
												class="flex items-center justify-between gap-2 rounded-control px-2 py-1 hover:bg-sunken dark:hover:bg-panel"
											>
												<button
													type="button"
													role="checkbox"
													aria-checked={sub.included}
													onclick={() => toggleSubAccount(sub.key)}
													class="flex min-h-9 min-w-0 flex-1 items-center gap-2 text-left text-small sm:min-h-0"
												>
													<span
														class={cn(
															'grid size-3.5 shrink-0 place-items-center rounded-[4px] border transition-colors',
															sub.included
																? 'border-brand bg-brand text-on-brand'
																: 'border-line-strong bg-panel'
														)}
														aria-hidden="true"
													>
														{#if sub.included}
															<Check class="size-2.5 stroke-[2.5]" />
														{/if}
													</span>
													<span class="truncate text-ink">{sub.name}</span>
												</button>
												<button
													type="button"
													onclick={() => selectOnlySubAccount(sub.key)}
													class="shrink-0 rounded-control px-2 py-1 text-caption font-medium text-brand hover:bg-brand-soft hover:text-brand-hover"
												>
													{t('overview.perfAccountOnly')}
												</button>
											</li>
										{/each}
									</ul>
								{/if}
							</li>
						{/each}
					</ul>
					<div
						class="mt-2 flex items-center justify-between border-t border-line px-2 pt-2 text-small"
					>
						<button
							type="button"
							disabled={isDefaultAccounts}
							onclick={selectDefaultAccounts}
							class="font-medium text-brand hover:text-brand-hover disabled:text-ink-muted"
						>
							{t('overview.perfAccountsDefault')}
						</button>
						<button
							type="button"
							disabled={isAllAccounts}
							onclick={selectAllAccounts}
							class="font-medium text-brand hover:text-brand-hover disabled:text-ink-muted"
						>
							{t('overview.perfAccountsAll')}
						</button>
					</div>
				</Popover.Content>
			</Popover.Portal>
		</Popover.Root>
	{/if}

	<BaselinePicker
		options={report?.available_baselines ?? []}
		selected={compare}
		onchange={(next) => oncompare?.(next)}
	/>
{:else}
	{#each errors as problem (problem)}
		<p
			class="mx-5 mt-3 flex items-start gap-2 rounded-panel border border-caution/40 bg-caution-soft px-3 py-2 text-small text-ink"
			role="alert"
		>
			<CircleAlert class="mt-0.5 size-4 shrink-0 text-caution" aria-hidden="true" />
			{problem}
		</p>
	{/each}

	<div aria-busy={loading} class={cn('transition-opacity', loading && 'opacity-60')}>
		{#if series && series.total.length >= 2}
			<PerformanceChart
				{series}
				{colors}
				{nameOf}
				back={null}
				{hidden}
				{overlays}
				{currency}
				totalLabel={t('overview.viewPerformance')}
				highlighted={legendHovered}
				bind:pinned={pinnedSlice}
				bind:activeSlice
				label={chartLabel}
				bind:hovered={localHovered}
				class="h-[clamp(220px,38vh,380px)] px-2 pt-2 pb-1"
			/>
			<div class="min-h-17 px-5 pb-3">
				<div class="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
					<div class="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1">
						<SeriesLegend
							items={legendItems}
							{hidden}
							highlighted={activeSlice}
							pinned={pinnedSlice !== null}
							onhover={(key) => (legendHovered = key)}
							onchange={onhidden}
							label={t('overview.partsShownAria')}
						/>
						{#if baselines.length}
							<ul
								class="flex flex-wrap items-center gap-x-3 gap-y-1 text-small"
								aria-label={t('baselines.legendAria')}
							>
								{#each baselines as baseline, index (baseline.key)}
									<li class="flex items-center gap-1.5 py-1">
										<span
											class="h-0 w-3.5 shrink-0 border-t-[1.75px] border-dashed"
											style:border-color={benchmarkColor(index)}
											aria-hidden="true"
										></span>
										<span
											class="max-w-36 truncate text-ink-secondary"
											title={baselineLabel(baseline.key)}
										>
											{baselineLabel(baseline.key)}
										</span>
										<span class="text-ink tabular-nums">
											{shortSigned(baseline.values[at] ?? baseline.gain)}
										</span>
										{#if !hovered}
											<span class="text-caption text-ink-muted tabular-nums">
												({signedPercent(baseline.return)})
											</span>
										{/if}
									</li>
								{/each}
							</ul>
						{/if}
					</div>
					{#if by !== 'total' || report?.notes.length}
						<div class="flex shrink-0 items-center gap-1.5">
							{#if report?.notes.length}
								<Popover.Root bind:open={notesOpen}>
									<Popover.Trigger
										aria-label={t('overview.perfNotesAria')}
										title={t('overview.perfNotesAria')}
										class="inline-flex size-9 items-center justify-center rounded-control border border-line bg-sunken text-ink-secondary transition-colors hover:border-line-strong hover:text-ink sm:size-7"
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
												{#each report.notes as note (note)}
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
										aria-label={t('overview.perfTopAria')}
										class="inline-flex h-9 items-center gap-1 rounded-control border border-line bg-sunken px-2 text-small text-ink hover:border-line-strong sm:h-7"
									>
										<span class="tabular-nums">{t('overview.perfTopButton', { count: top })}</span>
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
															'min-h-9 rounded-control text-small font-medium tabular-nums transition-colors sm:min-h-7',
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
													{t('overview.perfTopCustomLabel')}
												</label>
												<div
													class="inline-flex items-center rounded-control border border-line bg-sunken"
												>
													<button
														type="button"
														aria-label={t('overview.perfDecreaseTopAria')}
														disabled={top <= MIN_TOP}
														onclick={() => ontop(clampTop(top - 1))}
														class="grid size-9 place-items-center text-ink-secondary hover:text-ink disabled:opacity-40 sm:size-7"
													>
														<Minus class="size-3.5" aria-hidden="true" />
													</button>
													<input
														id="perf-top-custom"
														type="number"
														min={MIN_TOP}
														max={MAX_TOP}
														value={top}
														onchange={(event) =>
															ontop(parseTop((event.currentTarget as HTMLInputElement).value))}
														class="w-10 bg-transparent text-center text-small text-ink tabular-nums focus:outline-none"
													/>
													<button
														type="button"
														aria-label={t('overview.perfIncreaseTopAria')}
														disabled={top >= MAX_TOP}
														onclick={() => ontop(clampTop(top + 1))}
														class="grid size-9 place-items-center text-ink-secondary hover:text-ink disabled:opacity-40 sm:size-7"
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
					{/if}
				</div>
				{#if missingNote}
					<p class="mt-1 flex flex-wrap items-baseline gap-x-2 gap-y-1 text-caption text-ink-muted">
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
				{#if fetchErrors.length}
					<div class="mt-1 grid gap-0.5 text-caption text-loss" role="alert">
						{#each fetchErrors as problem (problem)}
							<p>{problem}</p>
						{/each}
					</div>
				{/if}
			</div>
		{:else if report && !report.totals}
			<div
				class="flex h-[clamp(220px,38vh,380px)] flex-col items-center justify-center gap-3 px-5 text-center"
			>
				<p class="max-w-md text-body text-ink-muted">
					{choices.some((c) => c.included)
						? t('investments.noAccountsBody')
						: t('overview.perfNoAccountsSelected')}
				</p>
				{#if choices.length > 0 && !isDefaultAccounts}
					<button
						type="button"
						onclick={selectDefaultAccounts}
						class="rounded-control bg-brand px-3 py-1.5 text-small font-medium text-on-brand hover:bg-brand-hover"
					>
						{t('overview.perfUseDefaultAccounts')}
					</button>
				{/if}
			</div>
			<div class="min-h-17 px-5 pb-3"></div>
		{:else}
			<div class="flex h-[clamp(220px,38vh,380px)] items-center justify-center px-5">
				<p class="text-body text-ink-muted">{t('overview.perfLoading')}</p>
			</div>
			<div class="min-h-17 px-5 pb-3"></div>
		{/if}
	</div>
{/if}
