<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import { tick, untrack } from 'svelte';
	import { invalidateAll } from '$app/navigation';
	import { page } from '$app/state';
	import { errorMessage, send } from '#lib/api.js';
	import { rangeName, rangePillLabel } from '#lib/cashflow/names.js';
	import { assetColor, assetName } from '#lib/design/data.js';
	import { day } from '#lib/format/date.js';
	import { percent, percentOf, sum } from '#lib/format/number.js';
	import Bills from '#lib/holdings/Bills.svelte';
	import HoldingDetails from '#lib/holdings/HoldingDetails.svelte';
	import HoldingsList from '#lib/holdings/HoldingsList.svelte';
	import HoldingsMap from '#lib/holdings/HoldingsMap.svelte';
	import Spread from '#lib/holdings/Spread.svelte';
	import {
		holdingDue,
		holdingName,
		optionDirection,
		optionExpiry,
		optionMultiplier
	} from '#lib/holdings/names.js';
	import { findHolding, holdingKey, holdingParam } from '#lib/holdings/returns.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import AccountsBreakdown from '#lib/investments/AccountsBreakdown.svelte';
	import { parseCompareParam, writeStoredCompare } from '#lib/investments/baselines.js';
	import Costs from '#lib/investments/Costs.svelte';
	import Income from '#lib/investments/Income.svelte';
	import { DEFAULT_RANGE, firstStatementMonth } from '#lib/investments/income.js';
	import Pensions from '#lib/investments/Pensions.svelte';
	import { DEFAULT_PERIOD, periodOf } from '#lib/investments/pensions.js';
	import PerformanceHero from '#lib/investments/PerformanceHero.svelte';
	import * as returns from '#lib/investments/performance.js';
	import {
		DEFAULT_PERF_BREAKDOWN,
		parseTop,
		PERF_BREAKDOWNS,
		perfCacheKey,
		sanitizeAccountsParam,
		topParam,
		type PerfBreakdown,
		type PortfolioPerfLoader
	} from '#lib/investments/portfolioPerformance.js';
	import { createLatestRunner, type LatestRunner } from '#lib/overview/lazy.js';
	import { choose as choosePreset, chosen as presetOf } from '#lib/period.js';
	import type { HeldInstrument, PortfolioPerformanceResponse, UIPreferences } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Performance from '#lib/ui/Performance.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import SidePanel from '#lib/ui/SidePanel.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { detailOf, here, oneOf, setDetail, show } from '#lib/view.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const held = $derived(data.held?.holdings ?? null);
	const pensions = $derived(data.pensions?.pensions ?? null);
	const perfReport = $derived(data.performance?.performance ?? null);
	let pendingCompare = $state<string[] | null>(null);
	let compareError = $state<string | null>(null);
	let compareSaveInFlight = false;
	let queuedCompare: string[] | null = null;
	let compareGeneration = 0;

	$effect.pre(() => {
		void page.url.search;
		if (!compareSaveInFlight && queuedCompare === null) {
			pendingCompare = null;
			compareError = null;
		}
	});

	// The period the pensions' change is over: only the address changes, the figures of both
	// are there.
	const period = $derived(periodOf(here().searchParams.get('pension')));
	const owner = $derived(page.url.searchParams.get('owner'));
	const people = $derived(data.session.people.length > 1 && !owner);
	const title = $derived(
		data.session.people.length < 2
			? t('investments.securitiesTitle')
			: owner
				? t('investments.ownerSecuritiesTitle', { owner })
				: t('investments.householdSecuritiesTitle')
	);

	// What the gain since bought is of, when some costs are not known: it would read as the
	// whole otherwise. It adds up the positions whose cost is known, as the gain does, so a
	// holding whose cost is known in one account only counts with that account's part.
	const costed = $derived.by(() => {
		if (!held) return null;
		const known = held.holdings.map((holding) =>
			holding.positions.filter((position) => position.cost_native !== null)
		);
		const share = percentOf(sum(known.flat().map((position) => position.value)), held.total, 0);
		const count = known.filter((positions) => positions.length).length;
		return share === null ? null : { count, share };
	});

	// Two views: Holdings (default, folding in the Performance hero & accounts breakdown; legacy
	// `view=performance` resolves here too) and Payouts (`view=payouts` or legacy `view=income`).
	const views = $derived([
		{ value: 'holdings' as const, label: t('investments.viewHoldings') },
		{ value: 'payouts' as const, label: t('investments.viewIncome') }
	]);
	const view = $derived(returns.resolveView(page.url.searchParams.get('view')));
	const pageTitle = $derived(
		view === 'payouts' ? t('investments.pageTitlePayouts') : t('investments.pageTitleHoldings')
	);

	const range = $derived(returns.rangeOf(here().searchParams.get('range')));
	const compareSelected = $derived(pendingCompare ?? data.compareSelected);
	const effectiveCompareParam = $derived(compareSelected.length ? compareSelected.join('|') : null);

	// Hero shallow URL state: mode, Attribution breakdown, Top N, and Accounts filter.
	const heroMode = $derived(oneOf(here(), 'mode', returns.CHART_MODES, 'twr'));
	const perfBy = $derived(oneOf(here(), 'perf_by', PERF_BREAKDOWNS, DEFAULT_PERF_BREAKDOWN));
	const perfTop = $derived(parseTop(here().searchParams.get('top')));
	const perfAccounts = $derived(sanitizeAccountsParam(here().searchParams.get('accounts'), owner));
	const currentPortfolioPerfKey = $derived(
		perfCacheKey(range, perfAccounts, effectiveCompareParam)
	);

	let portfolioPerfOverride = $state.raw<{
		loader: PortfolioPerfLoader;
		key: string;
		response: PortfolioPerformanceResponse | null;
		loading: boolean;
		error: string | null;
	} | null>(null);

	const activePortfolioPerf = $derived(
		portfolioPerfOverride?.loader === data.portfolioPerfLoader
			? portfolioPerfOverride.response
			: data.portfolioPerf
	);
	const portfolioPerfLoading = $derived(
		portfolioPerfOverride?.loader === data.portfolioPerfLoader
			? portfolioPerfOverride.loading
			: false
	);
	const portfolioPerfInlineError = $derived(
		portfolioPerfOverride?.loader === data.portfolioPerfLoader ? portfolioPerfOverride.error : null
	);
	const portfolioReport = $derived(activePortfolioPerf?.performance ?? null);

	let portfolioPerfRunner: LatestRunner<string> | null = null;
	$effect(() => {
		const loader = data.portfolioPerfLoader;
		if (!loader) {
			portfolioPerfRunner = null;
			return;
		}
		const fallbackKey = data.initialPortfolioPerfKey;
		const fallbackResponse = data.portfolioPerf;
		const currentPerf = () =>
			portfolioPerfOverride?.loader === loader
				? { key: portfolioPerfOverride.key, response: portfolioPerfOverride.response }
				: { key: fallbackKey, response: fallbackResponse };
		const runner = createLatestRunner<string, PortfolioPerformanceResponse>(loader, {
			subject: () => t('investments.perfSubject'),
			onImmediate(chosenKey, sent) {
				portfolioPerfOverride = {
					loader,
					key: chosenKey,
					response: sent,
					loading: false,
					error: null
				};
			},
			onLoading() {
				portfolioPerfOverride = { loader, ...currentPerf(), loading: true, error: null };
			},
			onSuccess(chosenKey, sent) {
				portfolioPerfOverride = {
					loader,
					key: chosenKey,
					response: sent,
					loading: false,
					error: null
				};
			},
			onError(_chosenKey, message) {
				portfolioPerfOverride = { loader, ...currentPerf(), loading: false, error: message };
			},
			onRedirect(target) {
				location.assign(target);
			}
		});
		portfolioPerfRunner = runner;
		return () => {
			runner.dispose();
			if (portfolioPerfRunner === runner) portfolioPerfRunner = null;
		};
	});

	$effect(() => {
		const loader = data.portfolioPerfLoader;
		const key = currentPortfolioPerfKey;
		const initialKey = data.initialPortfolioPerfKey;
		const initialResponse = data.portfolioPerf;
		untrack(() => {
			if (!loader || view === 'payouts') return;
			if (
				portfolioPerfOverride?.loader !== loader &&
				initialResponse !== null &&
				key === initialKey
			) {
				return;
			}
			portfolioPerfRunner?.run(key);
		});
	});

	const errors = $derived([
		...new Set([
			...(data.held?.errors ?? []),
			...(data.pensions?.errors ?? []),
			...(data.performance?.errors ?? []),
			...(activePortfolioPerf?.errors ?? []),
			...(portfolioPerfInlineError ? [portfolioPerfInlineError] : []),
			...(data.income?.errors ?? []),
			...(data.costs?.sent?.errors ?? []),
			...(compareError ? [compareError] : [])
		])
	]);

	const perfRanges = $derived(
		returns.rangeOptions(
			portfolioReport?.history_first ?? perfReport?.history_first ?? null,
			portfolioReport?.history_last ?? perfReport?.history_last ?? null
		)
	);
	const perfSelectedRange = $derived(
		perfRanges.some((option) => option.value === range) ? range : ''
	);

	function handleCompare(next: string | null) {
		const nextList = parseCompareParam(next);
		pendingCompare = nextList;
		compareError = null;
		queuedCompare = nextList;
		if (!compareSaveInFlight) {
			void flushCompareQueue();
		}
	}

	async function flushCompareQueue() {
		compareSaveInFlight = true;
		const generation = ++compareGeneration;
		try {
			while (queuedCompare !== null) {
				const target = queuedCompare;
				queuedCompare = null;
				if (data.session.ui.editable) {
					const done = await send<{ ui: UIPreferences }>(
						'/api/settings/preferences',
						{ investments_compare: target },
						data.session.token
					);
					if (!done.ok) {
						compareError = errorMessage(done);
						pendingCompare = null;
						queuedCompare = null;
						return;
					}
				} else {
					writeStoredCompare(target);
				}
			}
			if (generation !== compareGeneration) return;
			if (here().searchParams.get('compare') !== null) {
				await show(here(), { compare: null }, { replace: true });
			}
			data.portfolioPerfLoader?.clear();
			await invalidateAll();
			if (queuedCompare === null) {
				pendingCompare = null;
			}
		} finally {
			compareSaveInFlight = false;
			if (queuedCompare !== null) {
				void flushCompareQueue();
			}
		}
	}

	const ranges = $derived(data.income?.ranges ?? []);
	const chosen = $derived(presetOf(ranges, page.url, DEFAULT_RANGE));
	const showHero = $derived(
		Boolean(
			portfolioReport &&
			(portfolioReport.totals ||
				portfolioReport.history_first ||
				portfolioReport.accounts.length > 0)
		)
	);
	const hasSecurities = $derived(Boolean(held && held.day && held.holdings.length > 0));
	const hasPensions = $derived(Boolean(pensions?.day && pensions.pensions.length > 0));
	const showBills = $derived(Boolean(held && held.ladder.length >= 2 && held.ladder_day));

	const holdingQuery = $derived(detailOf(here(), 'holding'));
	const chosenHolding = $derived(held ? findHolding(held.holdings, holdingQuery) : null);
	const chosenKey = $derived(chosenHolding ? holdingKey(chosenHolding) : null);

	// Remember the last shown holding so focus returns to its row on close and its body stays
	// populated during the closing animation.
	let lastKey = $state<string | null>(null);
	let displayedHolding = $state<HeldInstrument | null>(null);
	$effect(() => {
		if (chosenHolding && chosenKey) {
			lastKey = chosenKey;
			displayedHolding = chosenHolding;
		}
	});
	const panelHolding = $derived(chosenHolding ?? displayedHolding);

	function chooseFromList(holding: HeldInstrument) {
		if (!held) return;
		const key = holdingKey(holding);
		void setDetail('holding', chosenKey === key ? null : holdingParam(holding, held.holdings));
	}

	/** Open `holding` in the side panel, and keep its row in view. */
	async function chooseFromMap(holding: HeldInstrument) {
		if (!held) return;
		const key = holdingKey(holding);
		await setDetail('holding', holdingParam(holding, held.holdings));
		await tick();
		document.getElementById(`holding-${key}`)?.scrollIntoView({ block: 'nearest' });
	}

	function closeHolding() {
		void setDetail('holding', null);
	}

	function returnHoldingFocus(): HTMLElement | null {
		if (!lastKey) return null;
		return (
			document.getElementById(`holding-${lastKey}`)?.querySelector<HTMLElement>('button') ?? null
		);
	}
</script>

<svelte:head>
	<title>{pageTitle}</title>
</svelte:head>

<div class="mb-4 flex flex-wrap items-center justify-between gap-3">
	<Segmented
		label={t('overview.showAria')}
		value={view}
		options={views}
		onchange={(value) =>
			show(
				here(),
				value === 'holdings'
					? { view: null, from: null, to: null }
					: {
							view: 'payouts',
							pension: null,
							holding: null,
							mode: null,
							perf_by: null,
							top: null,
							accounts: null
						}
			)}
	/>
	{#if view === 'payouts' && ranges.length}
		<Segmented
			label={t('overview.rangeAria')}
			value={chosen}
			options={ranges.map((item) => ({ value: item.key, label: rangePillLabel(item) }))}
			onchange={(key) => show(here(), choosePreset(ranges, key, DEFAULT_RANGE))}
		/>
	{/if}
</div>

{#each errors as error (error)}
	<p
		class="mb-4 flex items-start gap-2 rounded-panel border border-caution/40 bg-caution-soft px-4 py-3 text-body text-ink"
		role="status"
	>
		<CircleAlert class="mt-0.5 size-4 shrink-0 text-caution" aria-hidden="true" />
		{error}
	</p>
{/each}

{#if data.income}
	{#if !data.income.income?.through}
		{#if !errors.length}
			<EmptyState heading={t('overview.emptyHeading')} body={t('investments.incomeEmptyBody')} />
		{:else}
			<h1 class="sr-only">{t('nav.investments')}</h1>
		{/if}
	{:else}
		<Income
			income={data.income.income}
			logos={data.income.logos}
			range={rangeName(
				chosen || null,
				data.income.income.first,
				data.income.income.last,
				data.income.income.through
			)}
			{owner}
			firstMonth={firstStatementMonth(data.session.people, owner)}
		/>
		{#if data.costs}
			<Costs costs={data.costs.sent?.costs ?? null} unavailable={data.costs.unavailable} {owner} />
		{/if}
	{/if}
{:else if !showHero && !hasSecurities && !hasPensions}
	{#if !errors.length}
		{#if held && held.day}
			<EmptyState
				heading={t('investments.noSecuritiesHeading')}
				body={t('investments.noSecuritiesBody')}
			/>
		{:else}
			<EmptyState heading={t('overview.emptyHeading')} body={t('investments.holdingsEmptyBody')} />
		{/if}
	{:else}
		<h1 class="sr-only">{t('nav.investments')}</h1>
	{/if}
{:else}
	<!-- 1. Unified Performance & Value hero card (TWR % | Absolute | Attribution) -->
	{#if showHero && portfolioReport}
		<PerformanceHero
			report={portfolioReport}
			{range}
			ranges={perfRanges}
			selectedRange={perfSelectedRange}
			mode={heroMode}
			onmode={(chosenMode) =>
				show(here(), { mode: chosenMode === 'twr' ? null : chosenMode }, { shallow: true })}
			by={perfBy}
			onby={(chosenBy: PerfBreakdown) =>
				show(
					here(),
					{ perf_by: chosenBy === DEFAULT_PERF_BREAKDOWN ? null : chosenBy },
					{ shallow: true }
				)}
			top={perfTop}
			ontop={(chosenTop: number) => show(here(), { top: topParam(chosenTop) }, { shallow: true })}
			onaccounts={(chosenAccounts: string | null) =>
				show(here(), { accounts: chosenAccounts }, { shallow: true })}
			{compareSelected}
			{owner}
			peopleCount={data.session.people.length}
			token={data.session.prices ? data.session.token : null}
			onrange={(value) => show(here(), { range: value })}
			oncompare={handleCompare}
			onfetched={async () => {
				data.portfolioPerfLoader?.clear();
				const current = here();
				if (current !== page.url) {
					await show(current, {}, { replace: true });
				}
				await invalidateAll();
			}}
			loading={portfolioPerfLoading}
		/>
	{/if}

	<!-- 2. Holdings Map (treemap) & 3. Holdings List + SidePanel -->
	{#if hasSecurities && held}
		<section
			class={cn(
				showHero ? 'mt-6 rounded-panel' : 'rounded-lead',
				'border border-line bg-panel px-5 pt-5 pb-4'
			)}
			aria-labelledby="securities"
		>
			<div
				class="grid grid-cols-1 gap-x-10 [grid-template-areas:'title'_'figure'_'when'_'span'_'moved'] sm:grid-cols-[minmax(0,1fr)_auto] sm:items-baseline sm:[grid-template-areas:'title_span'_'figure_moved'_'when_note']"
			>
				<svelte:element
					this={showHero ? 'h2' : 'h1'}
					id="securities"
					class="text-small text-ink-secondary [grid-area:title]"
				>
					{title}
				</svelte:element>
				<p
					class={cn(
						'mt-1 font-medium tracking-tight text-ink [grid-area:figure]',
						showHero ? 'text-figure' : 'text-hero'
					)}
				>
					<Amount value={held.total} currency={held.currency} />
				</p>
				<p class="mt-1 text-small text-ink-muted [grid-area:when]">
					{t(
						held.accounts === 1
							? 'investments.holdingsSummaryOneAccount'
							: 'investments.holdingsSummaryManyAccounts',
						{
							holdings: held.holdings.length,
							accounts: held.accounts,
							date: day(held.day!)
						}
					)}
				</p>
				<p class="mt-4 text-small text-ink-secondary [grid-area:span] sm:mt-0 sm:text-right">
					{t('investments.sinceBought')}
				</p>
				<Performance
					amount={held.cost === '0' && held.unknown_cost ? null : held.gain}
					percent={held.return_percent}
					class="mt-1 [grid-area:moved] sm:justify-end"
				/>
				{#if held.unknown_cost && costed}
					<p class="mt-1 text-small text-ink-muted [grid-area:note] sm:text-right">
						{t(costed.count === 1 ? 'investments.unknownCostOne' : 'investments.unknownCostMany', {
							count: costed.count,
							share: percent(costed.share, 0)
						})}
					</p>
				{/if}
			</div>
			<div class="mt-5">
				<HoldingsMap holdings={held.holdings} currency={held.currency} onchoose={chooseFromMap} />
			</div>
		</section>

		<HoldingsList
			holdings={held.holdings}
			logos={data.held?.logos ?? {}}
			currency={held.currency}
			selected={chosenKey}
			onchoose={chooseFromList}
		/>

		<SidePanel
			open={Boolean(chosenHolding)}
			title={panelHolding ? holdingName(panelHolding) : ''}
			subject={chosenKey}
			onclose={closeHolding}
			returnFocus={returnHoldingFocus}
		>
			{#snippet leading()}
				{#if panelHolding && data.held?.logos?.[panelHolding.symbol]}
					<img
						src={data.held.logos[panelHolding.symbol]}
						alt=""
						class="size-8 shrink-0 rounded-control border border-line bg-panel object-contain p-0.5 dark:border-0 dark:bg-ink"
					/>
				{/if}
			{/snippet}
			{#snippet meta()}
				{#if panelHolding}
					{@const display = holdingName(panelHolding)}
					{@const due = holdingDue(panelHolding)}
					{@const optDir = optionDirection(panelHolding)}
					{@const optExp = optionExpiry(panelHolding)}
					{@const optMult = optionMultiplier(panelHolding)}
					<span class="flex flex-wrap items-center gap-1.5">
						<Swatch color={assetColor(panelHolding.asset)} class="size-2 rounded-full" />
						<span class="text-ink-secondary">{assetName(panelHolding.asset)}</span>
						{#if optDir}<span
								class="rounded-mark bg-sunken px-1.5 py-0.25 text-caption text-ink-secondary"
								>{optDir}</span
							>{/if}
						{#if optExp}<span class="text-ink-secondary">{optExp}</span>{/if}
						{#if optMult}<span class="tabular-nums">{optMult}</span>{/if}
						{#if due}<span class="text-ink-secondary">{due}</span>{/if}
						{#if display !== panelHolding.symbol}<span>{panelHolding.symbol}</span>{/if}
						{#if panelHolding.positions.length > 1}
							<span>{t('holdings.inAccounts', { count: panelHolding.positions.length })}</span>
						{/if}
					</span>
				{/if}
			{/snippet}
			{#if panelHolding}
				<HoldingDetails
					holding={panelHolding}
					hasLogo={Boolean(data.held?.logos?.[panelHolding.symbol])}
					currency={held.currency}
					lastDay={held.day!}
					{people}
					{owner}
					token={data.session.read_only ? null : data.session.token}
					onlogo={() => invalidateAll()}
				/>
			{/if}
		</SidePanel>
	{:else if held && held.day}
		{#if showHero}
			<section class="mt-6 rounded-panel border border-line bg-panel px-5 py-6 text-center">
				<h2 class="text-title font-medium text-ink">{t('investments.noSecuritiesHeading')}</h2>
				<p class="mt-1 text-body text-ink-secondary">{t('investments.noSecuritiesBody')}</p>
			</section>
		{:else}
			<EmptyState
				heading={t('investments.noSecuritiesHeading')}
				body={t('investments.noSecuritiesBody')}
			/>
		{/if}
	{/if}

	<!-- 4. Asset allocation (Spread) & T-bills ladder -->
	{#if hasSecurities && held}
		<div class={cn('mt-10 grid grid-cols-1 gap-4', showBills && 'lg:grid-cols-2')}>
			<Spread spread={held.spread} largest={held.holdings[0]} currency={held.currency} {people} />
			{#if showBills && held.ladder_day}
				<Bills ladder={held.ladder} from={held.ladder_day} {people} />
			{/if}
		</div>
	{/if}

	<!-- 5. Accounts performance breakdown table -->
	{#if perfReport?.totals && perfReport.accounts.length > 0}
		<AccountsBreakdown
			accounts={perfReport.accounts}
			currency={perfReport.currency}
			{people}
			since={perfReport.totals.twr_since ?? perfReport.first}
		/>
	{/if}

	<!-- 6. Pensions -->
	{@render pensionGroup()}

	{#if hasSecurities && held && held.notes.length}
		<div class="mt-8 grid gap-1 text-small text-ink-muted">
			{#each held.notes as note (note)}<p>{note}</p>{/each}
		</div>
	{/if}
{/if}

{#snippet pensionGroup()}
	{#if hasPensions && pensions}
		<Pensions
			report={pensions}
			{period}
			{people}
			onperiod={(value) =>
				show(here(), { pension: value === DEFAULT_PERIOD ? null : value }, { shallow: true })}
		/>
	{/if}
{/snippet}
