<script lang="ts">
	import { untrack } from 'svelte';
	import { isRedirect } from '@sveltejs/kit';
	import { invalidateAll } from '$app/navigation';
	import { resolve } from '$app/paths';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import { page } from '$app/state';
	import { coveredUpTo } from '#lib/coverage/covered.js';
	import {
		assetColor,
		assetName,
		inOrder,
		liquidityColor,
		liquidityName
	} from '#lib/design/data.js';
	import { addDays } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import { parseCompareParam, sanitizeCompareParam } from '#lib/investments/baselines.js';
	import Allocation from '#lib/overview/Allocation.svelte';
	import Investments from '#lib/overview/Investments.svelte';
	import { incomeQuery, returnsQuery } from '#lib/overview/investments.js';
	import {
		BREAKDOWNS,
		createLatestRunner,
		RECAP_MODES,
		YTD_KEY,
		type Breakdown,
		type LatestRunner,
		type MonthLoader,
		type RecapMode,
		type WorthLoader
	} from '#lib/overview/lazy.js';
	import type { Day as ChartDay } from '#lib/charts/NetWorthChart.svelte';
	import MonthSection from '#lib/overview/MonthSection.svelte';
	import NetWorthCard, { VIEWS, type View } from '#lib/overview/NetWorthCard.svelte';
	import Notices from '#lib/overview/Notices.svelte';
	import PortfolioPerformanceCard from '#lib/overview/PortfolioPerformanceCard.svelte';
	import {
		DEFAULT_PERF_BREAKDOWN,
		parseTop,
		PERF_BREAKDOWNS,
		perfCacheKey,
		sanitizeAccountsParam,
		topParam,
		type PerfBreakdown,
		type PortfolioPerfLoader
	} from '#lib/overview/portfolioPerformance.js';
	import { statementsUpTo } from '#lib/overview/through.js';
	import { DEFAULT_RANGE, rangeOptions, type Range } from '#lib/overview/range.js';
	import { parseRange } from '#lib/period.js';
	import type { Month, NetWorth, PortfolioPerformanceResponse } from '#lib/types.js';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import { here, isTableOpen, oneOf, setTableOpen, show } from '#lib/view.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const figures = $derived(data.shown.overview);
	const currency = $derived(figures?.currency ?? data.session.currency);
	const owner = $derived(page.url.searchParams.get('owner'));
	// The header's day for whose figures are shown: the card does not name a later one.
	const covered = $derived(coveredUpTo(data.session.people, owner ?? ''));
	// One person alone: nothing on the page is about whose it is.
	const single = $derived(data.session.people.length < 2);
	const title = $derived(
		single
			? t('overview.title')
			: owner
				? t('overview.ownerTitle', { owner })
				: t('overview.householdTitle')
	);
	const perfTitle = $derived(
		single
			? t('overview.perfTitle')
			: owner
				? t('overview.perfOwnerTitle', { owner })
				: t('overview.perfHouseholdTitle')
	);

	// The breakdown and month live in the address via shallow updates: switching them fetches
	// only the slice needed and caches it for the current `(owner, currency)` load.
	const askedBy = $derived(oneOf(here(), 'by', BREAKDOWNS, 'asset'));
	const by = $derived<Breakdown>(askedBy === 'owner' && !data.people ? 'asset' : askedBy);
	const monthParam = $derived(here().searchParams.get('month') ?? '');
	const recapMode = $derived<RecapMode>(oneOf(here(), 'recap', RECAP_MODES, 'month'));
	const recapKey = $derived(recapMode === 'ytd' ? YTD_KEY : monthParam);

	// `$state.raw` keeps `loader` unproxied so `=== data.worthLoader` / `=== data.monthLoader`
	// identity checks match.
	let worthOverride = $state.raw<{
		loader: WorthLoader;
		by: Breakdown;
		worth: NetWorth;
		loading: boolean;
		error: string | null;
	} | null>(null);

	const activeWorth = $derived(
		worthOverride?.loader === data.worthLoader ? worthOverride.worth : data.worth
	);
	const seriesBy = $derived(
		worthOverride?.loader === data.worthLoader ? worthOverride.by : data.by
	);
	const worthLoading = $derived(
		worthOverride?.loader === data.worthLoader ? worthOverride.loading : false
	);
	const worthError = $derived(
		worthOverride?.loader === data.worthLoader ? worthOverride.error : null
	);
	const series = $derived(activeWorth.series);

	let monthOverride = $state.raw<{
		loader: MonthLoader;
		month: Month;
		loading: boolean;
		error: string | null;
	} | null>(null);

	const activeMonth = $derived(
		monthOverride?.loader === data.monthLoader ? monthOverride.month : data.month
	);
	const monthLoading = $derived(
		monthOverride?.loader === data.monthLoader ? monthOverride.loading : false
	);
	const monthError = $derived(
		monthOverride?.loader === data.monthLoader ? monthOverride.error : null
	);

	let worthRunner: LatestRunner<Breakdown> | null = null;
	$effect(() => {
		const loader = data.worthLoader;
		const fallbackBy = data.by;
		const fallbackWorth = data.worth;
		const currentWorth = () =>
			worthOverride?.loader === loader
				? { by: worthOverride.by, worth: worthOverride.worth }
				: { by: fallbackBy, worth: fallbackWorth };
		const runner = createLatestRunner<Breakdown, NetWorth>(loader, {
			subject: () => t('overview.worthSubject'),
			onImmediate(chosen, sent) {
				worthOverride = { loader, by: chosen, worth: sent, loading: false, error: null };
			},
			onLoading() {
				worthOverride = { loader, ...currentWorth(), loading: true, error: null };
			},
			onSuccess(chosen, sent) {
				if (sent.series) {
					worthOverride = { loader, by: chosen, worth: sent, loading: false, error: null };
				} else {
					worthOverride = {
						loader,
						...currentWorth(),
						loading: false,
						error:
							sent.errors.join(' ') ||
							t('overview.notKnownWhy', {
								what: t('overview.worthSubject'),
								why: t('api.unreachable')
							})
					};
				}
			},
			onError(_chosen, message) {
				worthOverride = { loader, ...currentWorth(), loading: false, error: message };
			},
			onRedirect(target) {
				location.assign(target);
			}
		});
		worthRunner = runner;
		return () => {
			runner.dispose();
			if (worthRunner === runner) worthRunner = null;
		};
	});

	$effect(() => {
		const loader = data.worthLoader;
		const chosen = by;
		const initialBy = data.by;
		const hasAssets = data.assets.series !== null;
		untrack(() => {
			if (!hasAssets) return;
			if (worthOverride?.loader !== loader && chosen === initialBy) return;
			worthRunner?.run(chosen);
		});
	});

	let monthRunner: LatestRunner<string> | null = null;
	$effect(() => {
		const loader = data.monthLoader;
		const fallbackMonth = data.month;
		const currentMonth = () =>
			monthOverride?.loader === loader ? monthOverride.month : fallbackMonth;
		const runner = createLatestRunner<string, Month>(loader, {
			subject: () =>
				recapMode === 'ytd' ? t('monthSection.ytdSubject') : t('monthSection.monthSubject'),
			onImmediate(_chosen, sent) {
				monthOverride = { loader, month: sent, loading: false, error: null };
			},
			onLoading() {
				monthOverride = { loader, month: currentMonth(), loading: true, error: null };
			},
			onSuccess(chosen, sent) {
				if (sent.month) {
					monthOverride = { loader, month: sent, loading: false, error: null };
				} else {
					monthOverride = {
						loader,
						month: currentMonth(),
						loading: false,
						error:
							sent.errors.join(' ') ||
							t('overview.notKnownWhy', {
								what:
									chosen === YTD_KEY
										? t('monthSection.ytdSubject')
										: t('monthSection.monthSubject'),
								why: t('api.unreachable')
							})
					};
				}
			},
			onError(_chosen, message) {
				monthOverride = { loader, month: currentMonth(), loading: false, error: message };
			},
			onRedirect(target) {
				location.assign(target);
			}
		});
		monthRunner = runner;
		return () => {
			runner.dispose();
			if (monthRunner === runner) monthRunner = null;
		};
	});

	$effect(() => {
		const loader = data.monthLoader;
		const chosen = recapKey;
		const initialKey = data.recapKey;
		untrack(() => {
			if (monthOverride?.loader !== loader && chosen === initialKey) return;
			monthRunner?.run(chosen);
		});
	});

	function onmonth(chosen: string) {
		if (recapMode === 'month' && chosen === monthParam) {
			monthRunner?.run(chosen);
			return;
		}
		void show(here(), { month: chosen, recap: null }, { shallow: true });
	}

	function onrecapMode(chosen: RecapMode) {
		if (chosen === recapMode) {
			monthRunner?.run(recapKey);
			return;
		}
		void show(here(), { recap: chosen === 'month' ? null : chosen }, { shallow: true });
	}

	// The range only changes the address: the page has every day already.
	const lastDay = $derived(series?.first ? addDays(series.first, series.total.length - 1) : null);
	const availableRanges = $derived(rangeOptions(series?.first ?? null, lastDay));
	const askedRange = $derived(parseRange(here().searchParams.get('range'), DEFAULT_RANGE));
	const range = $derived<Range>(
		availableRanges.some((option) => option.value === askedRange) ? askedRange : DEFAULT_RANGE
	);
	// Net worth or portfolio performance chart: a shallow view of the page. Legacy `?view=table`
	// falls back to `'chart'` underneath while opening the month-ends table dialog.
	const view = $derived(
		oneOf(
			here(),
			'view',
			VIEWS.map((option) => option.value),
			'chart'
		)
	);
	const tableOpen = $derived(isTableOpen(here()));
	const perfBy = $derived(oneOf(here(), 'perf_by', PERF_BREAKDOWNS, DEFAULT_PERF_BREAKDOWN));
	const perfTop = $derived(parseTop(here().searchParams.get('top')));
	const perfAccounts = $derived(sanitizeAccountsParam(here().searchParams.get('accounts'), owner));
	const perfCompareSelected = $derived(parseCompareParam(here().searchParams.get('compare')));
	const perfCompareParam = $derived(sanitizeCompareParam(here().searchParams.get('compare')));
	const currentPerfKey = $derived(perfCacheKey(range, perfAccounts, perfCompareParam));

	let perfOverride = $state.raw<{
		loader: PortfolioPerfLoader;
		key: string;
		response: PortfolioPerformanceResponse | null;
		loading: boolean;
		error: string | null;
	} | null>(null);

	const activePerfResponse = $derived(
		perfOverride?.loader === data.perfLoader ? perfOverride.response : data.initialPerf
	);
	const perfLoading = $derived(
		perfOverride?.loader === data.perfLoader ? perfOverride.loading : false
	);
	const perfErrors = $derived.by(() => {
		const inlineError = perfOverride?.loader === data.perfLoader ? perfOverride.error : null;
		return [
			...new Set([...(activePerfResponse?.errors ?? []), ...(inlineError ? [inlineError] : [])])
		];
	});

	let perfRunner: LatestRunner<string> | null = null;
	$effect(() => {
		const loader = data.perfLoader;
		const fallbackKey = data.initialPerfKey;
		const fallbackResponse = data.initialPerf;
		const currentPerf = () =>
			perfOverride?.loader === loader
				? { key: perfOverride.key, response: perfOverride.response }
				: { key: fallbackKey, response: fallbackResponse };
		const runner = createLatestRunner<string, PortfolioPerformanceResponse>(loader, {
			subject: () => t('overview.perfSubject'),
			onImmediate(chosenKey, sent) {
				perfOverride = { loader, key: chosenKey, response: sent, loading: false, error: null };
			},
			onLoading() {
				perfOverride = { loader, ...currentPerf(), loading: true, error: null };
			},
			onSuccess(chosenKey, sent) {
				perfOverride = { loader, key: chosenKey, response: sent, loading: false, error: null };
			},
			onError(_chosenKey, message) {
				perfOverride = { loader, ...currentPerf(), loading: false, error: message };
			},
			onRedirect(target) {
				location.assign(target);
			}
		});
		perfRunner = runner;
		return () => {
			runner.dispose();
			if (perfRunner === runner) perfRunner = null;
		};
	});

	$effect(() => {
		const loader = data.perfLoader;
		const activeView = view;
		const key = currentPerfKey;
		const initialKey = data.initialPerfKey;
		const initialResponse = data.initialPerf;
		untrack(() => {
			if (activeView !== 'performance') return;
			if (perfOverride?.loader !== loader && initialResponse !== null && key === initialKey) return;
			perfRunner?.run(key);
		});
	});

	const months = $derived(tableOpen ? data.monthEnds() : null);

	let perfHidden = $state<ReadonlySet<string>>(new Set());
	let perfHovered = $state<ChartDay | null>(null);
	$effect.pre(() => {
		void perfBy;
		void perfTop;
		void activePerfResponse;
		void view;
		perfHidden = new Set();
		perfHovered = null;
	});

	// The investments card follows the range: each is asked once, when first chosen. Signed out
	// meanwhile, the card says so and the page goes to sign in, as a load of the page would.
	const returned = $derived(data.returnsOver(range));
	$effect(() => {
		returned.catch((failure) => {
			if (isRedirect(failure)) location.assign(failure.location);
		});
	});
	const investments = (query: URLSearchParams) =>
		resolve('/investments') + (query.size ? `?${query}` : '');
	const returnsHref = $derived(investments(returnsQuery(here(), range)));
	const incomeHref = $derived(investments(incomeQuery(here())));

	const breakdowns = $derived([
		{ value: 'asset', label: t('overview.byAsset') },
		...(data.people ? [{ value: 'owner', label: t('overview.byOwner') }] : []),
		{ value: 'liquidity', label: t('overview.byLiquidity') },
		{ value: 'total', label: t('overview.total') }
	]);
	const nameOf = $derived(
		seriesBy === 'owner'
			? (name: string) => name
			: seriesBy === 'liquidity'
				? liquidityName
				: assetName
	);
	const colors = $derived.by(() => {
		if (seriesBy === 'owner') return inOrder(data.session.people.map((person) => person.name));
		const of = seriesBy === 'liquidity' ? liquidityColor : assetColor;
		return new Map((series?.parts ?? []).map((part) => [part.name, of(part.name)]));
	});
	const pageErrors = $derived([
		...new Set([...data.shown.errors, ...activeWorth.errors, ...activeMonth.errors])
	]);
</script>

<svelte:head>
	<title>{t('overview.pageTitle')}</title>
</svelte:head>

<Notices
	attention={data.attention}
	onePerson={single || owner !== null}
	readOnly={data.session.read_only}
/>

{#each pageErrors as error (error)}
	<p
		class="mb-4 flex items-start gap-2 rounded-panel border border-caution/40 bg-caution-soft px-4 py-3 text-body text-ink"
		role="status"
	>
		<CircleAlert class="mt-0.5 size-4 shrink-0 text-caution" aria-hidden="true" />
		{error}
	</p>
{/each}

{#if !figures || !figures.day || !series}
	<EmptyState
		heading={t('overview.emptyHeading')}
		body={t('overview.emptyBody')}
		importCta={!data.session.read_only}
	/>
{:else}
	<div class="grid grid-cols-1 gap-4">
		<NetWorthCard
			{series}
			{seriesBy}
			{colors}
			{nameOf}
			{title}
			{currency}
			through={statementsUpTo(figures.through, figures.day, covered)}
			{range}
			onrange={(chosen: Range) => show(here(), { range: chosen }, { shallow: true })}
			{breakdowns}
			{by}
			onby={(chosen) => show(here(), { by: chosen === 'asset' ? null : chosen }, { shallow: true })}
			loading={worthLoading}
			error={worthError}
			{view}
			onview={(chosen: View) =>
				show(here(), { view: chosen === 'chart' ? null : chosen }, { shallow: true })}
			{tableOpen}
			ontableopen={(open: boolean) => void setTableOpen(open)}
			{months}
		>
			{#snippet performanceHeader()}
				<PortfolioPerformanceCard
					part="header"
					report={activePerfResponse?.performance ?? null}
					title={perfTitle}
					{currency}
					through={statementsUpTo(
						activePerfResponse?.performance.through ?? figures.through,
						(activePerfResponse?.performance.last ?? figures.day)!,
						covered
					)}
					multiplePeople={Boolean(data.people)}
					{range}
					by={perfBy}
					onby={(chosen: PerfBreakdown) =>
						show(
							here(),
							{ perf_by: chosen === DEFAULT_PERF_BREAKDOWN ? null : chosen },
							{ shallow: true }
						)}
					top={perfTop}
					ontop={(chosen: number) => show(here(), { top: topParam(chosen) }, { shallow: true })}
					onaccounts={(chosen: string | null) =>
						show(here(), { accounts: chosen }, { shallow: true })}
					hidden={perfHidden}
					onhidden={(next) => (perfHidden = next)}
					hovered={perfHovered}
					onhover={(next) => (perfHovered = next)}
					loading={perfLoading}
					errors={perfErrors}
				/>
			{/snippet}
			{#snippet performanceBreakdown()}
				<PortfolioPerformanceCard
					part="breakdown"
					report={activePerfResponse?.performance ?? null}
					title={perfTitle}
					{currency}
					through={null}
					multiplePeople={Boolean(data.people)}
					{range}
					by={perfBy}
					onby={(chosen: PerfBreakdown) =>
						show(
							here(),
							{ perf_by: chosen === DEFAULT_PERF_BREAKDOWN ? null : chosen },
							{ shallow: true }
						)}
					top={perfTop}
					ontop={(chosen: number) => show(here(), { top: topParam(chosen) }, { shallow: true })}
					onaccounts={(chosen: string | null) =>
						show(here(), { accounts: chosen }, { shallow: true })}
					hidden={perfHidden}
					onhidden={(next) => (perfHidden = next)}
					hovered={perfHovered}
					onhover={(next) => (perfHovered = next)}
					loading={perfLoading}
					errors={perfErrors}
				/>
			{/snippet}
			{#snippet performanceControls()}
				<PortfolioPerformanceCard
					part="controls"
					report={activePerfResponse?.performance ?? null}
					title={perfTitle}
					{currency}
					through={null}
					multiplePeople={Boolean(data.people)}
					{range}
					by={perfBy}
					onby={(chosen: PerfBreakdown) =>
						show(
							here(),
							{ perf_by: chosen === DEFAULT_PERF_BREAKDOWN ? null : chosen },
							{ shallow: true }
						)}
					top={perfTop}
					ontop={(chosen: number) => show(here(), { top: topParam(chosen) }, { shallow: true })}
					onaccounts={(chosen: string | null) =>
						show(here(), { accounts: chosen }, { shallow: true })}
					compare={perfCompareSelected}
					oncompare={(chosen: string | null) =>
						show(here(), { compare: chosen }, { shallow: true })}
					hidden={perfHidden}
					onhidden={(next) => (perfHidden = next)}
					hovered={perfHovered}
					onhover={(next) => (perfHovered = next)}
					loading={perfLoading}
					errors={perfErrors}
				/>
			{/snippet}
			{#snippet performanceBody()}
				<PortfolioPerformanceCard
					part="body"
					report={activePerfResponse?.performance ?? null}
					title={perfTitle}
					{currency}
					through={null}
					multiplePeople={Boolean(data.people)}
					{range}
					by={perfBy}
					onby={(chosen: PerfBreakdown) =>
						show(
							here(),
							{ perf_by: chosen === DEFAULT_PERF_BREAKDOWN ? null : chosen },
							{ shallow: true }
						)}
					top={perfTop}
					ontop={(chosen: number) => show(here(), { top: topParam(chosen) }, { shallow: true })}
					onaccounts={(chosen: string | null) =>
						show(here(), { accounts: chosen }, { shallow: true })}
					compare={perfCompareSelected}
					oncompare={(chosen: string | null) =>
						show(here(), { compare: chosen }, { shallow: true })}
					token={data.session.prices ? data.session.token : null}
					onfetched={async () => {
						data.perfLoader.clear();
						const current = here();
						if (current !== page.url) {
							await show(current, {}, { replace: true });
						}
						await invalidateAll();
					}}
					hidden={perfHidden}
					onhidden={(next) => (perfHidden = next)}
					hovered={perfHovered}
					onhover={(next) => (perfHovered = next)}
					loading={perfLoading}
					errors={perfErrors}
				/>
			{/snippet}
		</NetWorthCard>

		<div class="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
			<Allocation
				assets={figures.assets}
				held={figures.held}
				liquidity={figures.liquidity}
				liquidityHeld={figures.liquidity_held}
				cash={figures.cash}
				cashHeld={figures.cash_held}
				{currency}
			/>
			<Investments {returned} paid={data.paid} {range} {returnsHref} {incomeHref} />
		</div>

		{#if activeMonth.month}
			<MonthSection
				recap={activeMonth.month}
				mode={recapMode}
				onmode={onrecapMode}
				{onmonth}
				loading={monthLoading}
				error={monthError}
			/>
		{/if}
	</div>
{/if}
