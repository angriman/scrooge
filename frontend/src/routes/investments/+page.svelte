<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { Popover } from 'bits-ui';
	import { tick, untrack } from 'svelte';
	import { invalidateAll } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { errorMessage, send } from '#lib/api.js';
	import { leadRangeLabel } from '#lib/cashflow/names.js';
	import { customSubRangeLabel } from '#lib/cashflow/overTime.js';
	import { todayIso } from '#lib/format/date.js';
	import Bills from '#lib/holdings/Bills.svelte';
	import CostBasisDialog from '#lib/holdings/CostBasisDialog.svelte';
	import HoldingDetails from '#lib/holdings/HoldingDetails.svelte';
	import HoldingSidePanel from '#lib/holdings/HoldingSidePanel.svelte';
	import HoldingsList from '#lib/holdings/HoldingsList.svelte';
	import HoldingsMap from '#lib/holdings/HoldingsMap.svelte';
	import Spread from '#lib/holdings/Spread.svelte';
	import { missingCostPositions, type CostBasisTarget } from '#lib/holdings/costBasis.js';
	import {
		findHolding,
		holdingKey,
		holdingParam,
		visibleSecurities
	} from '#lib/holdings/returns.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import AccountsBreakdown from '#lib/investments/AccountsBreakdown.svelte';
	import { parseCompareParam, writeStoredCompare } from '#lib/investments/baselines.js';
	import Costs from '#lib/investments/Costs.svelte';
	import Income from '#lib/investments/Income.svelte';
	import { DEFAULT_RANGE, firstStatementMonth } from '#lib/investments/income.js';
	import MarginDebt from '#lib/investments/MarginDebt.svelte';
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
	import PerformancePending from '#lib/investments/PerformancePending.svelte';
	import { follow, type FirstPortfolioPerf, type Settled } from '#lib/investments/streamed.js';
	import { createLatestRunner, type LatestRunner } from '#lib/overview/lazy.js';
	import {
		applyCustomRange,
		choose as choosePreset,
		chosen as presetOf,
		isCustomRangeActive,
		pastYears,
		splitOfferedRanges,
		standardRangeOptions
	} from '#lib/period.js';
	import {
		fetchLatestPrices,
		priceFetchFeedback,
		stalePricesNoticeText,
		type PriceFeedback
	} from '#lib/prices.js';
	import { getPriceSync } from '#lib/priceSync.svelte.js';
	import type {
		HeldInstrument,
		InvestmentPerformance,
		PortfolioPerformanceResponse,
		Position,
		UIPreferences
	} from '#lib/types.js';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import HeroHeader from '#lib/ui/HeroHeader.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import PriceFeedbackNotice from '#lib/ui/PriceFeedbackNotice.svelte';
	import PriceUpdatedCaption from '#lib/ui/PriceUpdatedCaption.svelte';
	import RangePicker from '#lib/ui/RangePicker.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { detailOf, here, oneOf, pick, setDetail, show } from '#lib/view.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const held = $derived(data.held?.holdings ?? null);
	const shownHeld = $derived(
		held ? visibleSecurities(held, data.session.ui.securities_show_options) : null
	);
	const pensions = $derived(data.pensions?.pensions ?? null);
	const debtReport = $derived(data.debt?.debt ?? null);

	// Performance by account and the first portfolio performance stream in after the page opens.
	// Until the current load's answer lands, the last one shown stays (dimmed), or a placeholder
	// takes its place on a first visit; a refusal is said in the errors above.
	let perfSettled = $state.raw<Settled<InvestmentPerformance> | null>(null);
	let firstPerfSettled = $state.raw<Settled<FirstPortfolioPerf> | null>(null);
	$effect(() => {
		const source = data.performance;
		if (!source) return;
		return follow(
			source,
			() => t('investments.accountsPerfSubject'),
			(settled) => (perfSettled = settled),
			(target) => location.assign(target)
		);
	});
	$effect(() => {
		const source = data.portfolioPerf;
		if (!source) return;
		return follow(
			source,
			() => t('investments.perfSubject'),
			(settled) => {
				// What an earlier load's loader fetched was only kept to show while this streamed in.
				if (portfolioPerfOverride && portfolioPerfOverride.loader !== data.portfolioPerfLoader) {
					portfolioPerfOverride = null;
				}
				firstPerfSettled = settled;
			},
			(target) => location.assign(target)
		);
	});
	const perfNow = $derived(perfSettled?.source === data.performance ? perfSettled : null);
	const perfPending = $derived(data.performance !== null && perfNow === null);
	const perfReport = $derived(
		(perfPending ? perfSettled?.value : perfNow?.value)?.performance ?? null
	);
	const firstPerf = $derived(
		firstPerfSettled?.source === data.portfolioPerf ? firstPerfSettled : null
	);
	const firstPerfPending = $derived(data.portfolioPerf !== null && firstPerf === null);
	const firstPerfKey = $derived(firstPerf?.value?.key ?? data.initialPortfolioPerfKey);
	const firstPerfResponse = $derived(firstPerf?.value?.response ?? null);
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

	const owner = $derived(page.url.searchParams.get('owner'));
	const importHref = $derived(
		owner ? `${resolve('/import')}?owner=${encodeURIComponent(owner)}` : undefined
	);
	const people = $derived(data.session.people.length > 1 && !owner);
	const title = $derived(
		data.session.people.length < 2
			? t('investments.securitiesTitle')
			: owner
				? t('investments.ownerSecuritiesTitle', { owner })
				: t('investments.householdSecuritiesTitle')
	);

	const securitiesSummary = $derived(
		shownHeld && shownHeld.holdings.length > 0
			? t(
					shownHeld.accounts === 1
						? 'investments.holdingsSummaryOneAccount'
						: 'investments.holdingsSummaryManyAccounts',
					{
						holdings: shownHeld.holdings.length,
						accounts: shownHeld.accounts
					}
				)
			: ''
	);

	// Coverage badge when only part of securities have a known cost basis.
	const totalPositions = $derived(
		shownHeld
			? shownHeld.holdings.reduce((total, holding) => total + holding.positions.length, 0)
			: 0
	);
	const knownPositions = $derived(
		shownHeld ? Math.max(0, totalPositions - shownHeld.unknown_cost) : 0
	);
	const allCostUnknown = $derived(
		Boolean(
			shownHeld && shownHeld.unknown_cost > 0 && (shownHeld.cost === '0' || knownPositions === 0)
		)
	);
	const coverageLabel = $derived.by(() => {
		if (!shownHeld || shownHeld.unknown_cost === 0 || allCostUnknown) return null;
		const knownHoldings = shownHeld.holdings.filter((holding) =>
			holding.positions.every((position) => position.cost_native !== null)
		).length;
		const hasSplitHolding = shownHeld.holdings.some(
			(holding) =>
				holding.positions.some((position) => position.cost_native !== null) &&
				holding.positions.some((position) => position.cost_native === null)
		);
		if (hasSplitHolding || knownHoldings === shownHeld.holdings.length) {
			return t('investments.gainCoveragePositions', {
				known: knownPositions,
				total: totalPositions
			});
		}
		return t('investments.gainCoverage', {
			known: knownHoldings,
			total: shownHeld.holdings.length
		});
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
	const compareSelected = $derived(
		pendingCompare ?? firstPerf?.value?.compareSelected ?? data.compareSelected
	);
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

	const ownPerfOverride = $derived(
		portfolioPerfOverride?.loader === data.portfolioPerfLoader ? portfolioPerfOverride : null
	);
	// While the first response streams in, what was shown before (an earlier load's) stays.
	const activePortfolioPerf = $derived(
		ownPerfOverride
			? ownPerfOverride.response
			: firstPerfPending
				? (portfolioPerfOverride?.response ?? firstPerfSettled?.value?.response ?? null)
				: firstPerfResponse
	);
	const portfolioPerfLoading = $derived(
		ownPerfOverride ? ownPerfOverride.loading : firstPerfPending
	);
	const portfolioPerfInlineError = $derived(
		ownPerfOverride ? ownPerfOverride.error : (firstPerf?.error ?? null)
	);
	const portfolioReport = $derived(activePortfolioPerf?.performance ?? null);

	let portfolioPerfRunner: LatestRunner<string> | null = null;
	$effect(() => {
		const loader = data.portfolioPerfLoader;
		if (!loader) {
			portfolioPerfRunner = null;
			return;
		}
		const fallbackKey = firstPerfKey;
		const fallbackResponse = firstPerfResponse;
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
		const initialKey = firstPerfKey;
		const initialPending = firstPerfPending;
		untrack(() => {
			if (!loader || view === 'payouts') return;
			// The streamed first response answers its own key, however it settles.
			if (portfolioPerfOverride?.loader !== loader && (initialPending || key === initialKey)) {
				return;
			}
			portfolioPerfRunner?.run(key);
		});
	});

	const errors = $derived([
		...new Set([
			...(data.held?.errors ?? []),
			...(data.pensions?.errors ?? []),
			...(data.debt?.errors ?? []),
			...(perfNow?.value?.errors ?? []),
			...(perfNow?.error ? [perfNow.error] : []),
			...(activePortfolioPerf?.errors ?? []),
			...(portfolioPerfInlineError ? [portfolioPerfInlineError] : []),
			...(data.income?.errors ?? []),
			...(data.costs?.sent?.errors ?? []),
			...(compareError ? [compareError] : [])
		])
	]);

	const perfHistoryFirst = $derived(
		portfolioReport?.history_first ?? perfReport?.history_first ?? null
	);
	const perfHistoryLast = $derived(
		portfolioReport?.history_last ?? perfReport?.history_last ?? null
	);
	const perfRanges = $derived(standardRangeOptions(perfHistoryFirst, perfHistoryLast));
	const perfYears = $derived(pastYears(perfHistoryFirst, perfHistoryLast));
	const perfSelectedRange = $derived(
		perfRanges.some((option) => option.value === range) ||
			(perfYears as readonly string[]).includes(range)
			? range
			: ''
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
	const incomeRanges = $derived(splitOfferedRanges(ranges));
	const chosen = $derived(presetOf(ranges, page.url, DEFAULT_RANGE));
	const isCustomIncome = $derived(
		view === 'payouts' && isCustomRangeActive(ranges, page.url, DEFAULT_RANGE)
	);
	const customIncomeLabel = $derived(
		isCustomIncome && data.income?.income
			? customSubRangeLabel(
					data.income.income.first,
					data.income.income.last,
					data.income.income.through
				)
			: null
	);
	const showHero = $derived(
		Boolean(
			portfolioReport &&
			(portfolioReport.totals ||
				portfolioReport.history_first ||
				portfolioReport.accounts.length > 0)
		)
	);
	// The hero's place is kept while its first response streams in, so nothing below jumps.
	const heroPlaceholder = $derived(!showHero && firstPerfPending);
	const heroShown = $derived(showHero || heroPlaceholder);
	const hasSecurities = $derived(Boolean(held && held.day && held.holdings.length > 0));
	const hasPensions = $derived(Boolean(pensions?.day && pensions.pensions.length > 0));
	const hasDebt = $derived(Boolean(debtReport?.active));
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

	const editToken = $derived(data.session.read_only ? null : data.session.token);
	const missingCosts = $derived(shownHeld ? missingCostPositions(shownHeld.holdings) : []);
	let costTarget = $state<CostBasisTarget | null>(null);
	let costReturnTarget: HTMLElement | null = null;
	let costReturnKey: string | null = null;

	function openCostBasis(holding: HeldInstrument, position: Position) {
		if (!editToken) return;
		costReturnTarget =
			typeof document !== 'undefined' && document.activeElement instanceof HTMLElement
				? document.activeElement
				: null;
		costReturnKey = holdingKey(holding);
		costTarget = { holding, position };
	}

	function returnCostFocus(): HTMLElement | null {
		if (costReturnTarget?.isConnected) return costReturnTarget;
		if (costReturnKey) {
			const rowButton = document
				.getElementById(`holding-${costReturnKey}`)
				?.querySelector<HTMLElement>('button');
			if (rowButton) return rowButton;
		}
		return returnHoldingFocus();
	}

	async function handleCostSaved() {
		data.portfolioPerfLoader?.clear();
		await invalidateAll();
	}

	function returnHoldingFocus(): HTMLElement | null {
		if (!lastKey) return null;
		return (
			document.getElementById(`holding-${lastKey}`)?.querySelector<HTMLElement>('button') ?? null
		);
	}

	const priceSync = getPriceSync();
	const canFetchPrices = $derived(!data.session.read_only && data.session.prices);
	let fetchingPrices = $state(false);
	let priceFeedback = $state<PriceFeedback | null>(null);
	const pricesBusy = $derived(fetchingPrices || Boolean(priceSync?.refreshing));
	const priceStatus = $derived(priceSync?.status ?? data.session.prices_status ?? null);
	const latestPriceDate = $derived(
		priceSync?.latestDay ?? data.session.price_freshness?.latest_price_date ?? null
	);
	const settingsSystemHref = $derived.by(() => {
		const query = pick(here(), ['currency', 'range']).toString();
		return `${resolve('/settings/system')}${query ? `?${query}` : ''}`;
	});
	const stalePrices = $derived(
		!data.session.read_only && data.session.prices && data.session.price_freshness?.stale
			? data.session.price_freshness
			: null
	);

	$effect(() =>
		priceSync?.onBackgroundData(() => {
			data.portfolioPerfLoader?.clear();
		})
	);

	async function reloadAfterPriceFetch() {
		data.portfolioPerfLoader?.clear();
		const current = here();
		if (current !== page.url) {
			await show(current, {}, { replace: true });
		}
		await invalidateAll();
	}

	async function handleFetchPrices() {
		if (pricesBusy || !canFetchPrices) return;
		fetchingPrices = true;
		priceFeedback = null;
		priceSync?.markManualRefresh(true);
		try {
			const result = await fetchLatestPrices(data.session.token);
			priceFeedback = priceFetchFeedback(result);
			if (result.ok) {
				await reloadAfterPriceFetch();
			}
		} finally {
			priceSync?.markManualRefresh(false);
			fetchingPrices = false;
		}
	}
</script>

<svelte:head>
	<title>{pageTitle}</title>
</svelte:head>

<h1 class="sr-only">{t('nav.investments')}</h1>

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
							holding: null,
							mode: null,
							perf_by: null,
							top: null,
							accounts: null
						}
			)}
	/>
	{#if view === 'payouts' && ranges.length}
		<RangePicker
			label={t('overview.rangeAria')}
			value={chosen}
			presets={incomeRanges.presets}
			years={incomeRanges.years}
			class="justify-start sm:justify-end"
			onchange={(key) => show(here(), choosePreset(ranges, key, DEFAULT_RANGE))}
			custom={{
				active: isCustomIncome,
				from: page.url.searchParams.get('from') ?? '',
				to: page.url.searchParams.get('to') ?? '',
				today: data.income?.income?.through ?? todayIso(),
				label: customIncomeLabel,
				onapply: ({ from, to }) => show(here(), applyCustomRange(ranges, from, to, DEFAULT_RANGE)),
				onreset: () => show(here(), { from: null, to: null, range: null })
			}}
		/>
	{/if}
</div>

{#if stalePrices}
	<Notice
		tone="caution"
		icon={RefreshCw}
		role="status"
		action={{
			label: t(pricesBusy ? 'prices.fetching' : 'prices.fetchLatest'),
			onclick: handleFetchPrices,
			busy: pricesBusy
		}}
		class="mb-4"
	>
		{stalePricesNoticeText(stalePrices)}
	</Notice>
{/if}

{#if priceFeedback}
	<PriceFeedbackNotice feedback={priceFeedback} class="mb-4" />
{:else if priceSync?.updatedNotice}
	<PriceUpdatedCaption ondismiss={() => priceSync.dismissUpdatedNotice()} class="mb-4" />
{/if}

{#each errors as error (error)}
	<Notice tone="caution" icon={CircleAlert} role="alert" class="mb-4">{error}</Notice>
{/each}

{#if data.income}
	{#if !data.income.income?.through}
		{#if !errors.length}
			<EmptyState
				level="h2"
				heading={t('overview.emptyHeading')}
				body={t('investments.incomeEmptyBody')}
				importCta={!data.session.read_only}
				{importHref}
			/>
		{/if}
	{:else}
		<Income
			income={data.income.income}
			logos={data.income.logos}
			range={leadRangeLabel(
				chosen || null,
				data.income.income.first,
				data.income.income.last,
				data.income.income.through
			)}
			{owner}
			peopleCount={data.session.people.length}
			firstMonth={firstStatementMonth(data.session.people, owner)}
		/>
		{#if data.costs}
			<Costs costs={data.costs.sent?.costs ?? null} unavailable={data.costs.unavailable} {owner} />
		{/if}
	{/if}
{:else if !heroShown && !hasSecurities && !hasPensions && !hasDebt}
	{#if !errors.length}
		{#if held && held.day}
			<EmptyState
				level="h2"
				heading={t('investments.noSecuritiesHeading')}
				body={t('investments.noSecuritiesBody')}
				importCta={!data.session.read_only}
				{importHref}
			/>
		{:else}
			<EmptyState
				level="h2"
				heading={t('overview.emptyHeading')}
				body={t('investments.holdingsEmptyBody')}
				importCta={!data.session.read_only}
				{importHref}
			/>
		{/if}
	{/if}
{:else}
	<!-- 1. Unified Performance & Value hero card (TWR % | Absolute | Attribution) -->
	{#if showHero && portfolioReport}
		<PerformanceHero
			report={portfolioReport}
			{range}
			ranges={perfRanges}
			years={perfYears}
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
			onfetched={reloadAfterPriceFetch}
			loading={portfolioPerfLoading}
			{latestPriceDate}
			{priceStatus}
			{canFetchPrices}
			refreshingPrices={pricesBusy}
			priceSettingsHref={settingsSystemHref}
			onrefreshprices={handleFetchPrices}
		/>
	{:else if heroPlaceholder}
		<PerformancePending kind="hero" />
	{/if}

	<!-- 2. Holdings Map (treemap) & 3. Holdings List + SidePanel -->
	{#if hasSecurities && held && shownHeld}
		<section
			class={cn(
				heroShown ? 'mt-6 rounded-panel p-4 sm:p-5' : 'rounded-lead px-5 pt-5 pb-4',
				'border border-line bg-panel'
			)}
			aria-labelledby="securities"
		>
			<HeroHeader
				id="securities"
				headingTag="h2"
				prominence={heroShown ? 'section' : 'hero'}
				{title}
				value={shownHeld.total}
				currency={shownHeld.currency}
				amount={allCostUnknown || shownHeld.holdings.length === 0 ? null : shownHeld.gain}
				percent={allCostUnknown || shownHeld.holdings.length === 0
					? null
					: shownHeld.return_percent}
				suffix={allCostUnknown || shownHeld.holdings.length === 0
					? undefined
					: t('holdings.sinceBoughtLower')}
				emptyText={shownHeld.holdings.length === 0 ? '–' : t('holdings.costNotKnown')}
				asideText={securitiesSummary || undefined}
			>
				{#snippet deltaExtra()}
					{#if coverageLabel}
						<Popover.Root>
							<Popover.Trigger
								type="button"
								class="-my-2 inline-flex min-h-11 cursor-pointer items-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:min-h-0"
							>
								<span
									class="rounded-mark bg-sunken px-1.5 py-0.5 text-caption text-ink-muted underline decoration-line-strong decoration-dotted underline-offset-2 transition-colors motion-reduce:transition-none hover:text-ink"
								>
									{coverageLabel}<span class="sr-only">: {t('investments.gainCoverageTitle')}</span>
								</span>
							</Popover.Trigger>
							<Popover.Portal>
								<Popover.Content
									sideOffset={6}
									align="start"
									class="z-50 max-w-72 rounded-panel border border-line bg-raised p-3 text-left text-caption leading-relaxed font-normal text-ink-secondary shadow-float"
								>
									{t('investments.gainCoverageTitle')}
								</Popover.Content>
							</Popover.Portal>
						</Popover.Root>
					{/if}
				{/snippet}
			</HeroHeader>
			{#if shownHeld.holdings.length === 0}
				<p class="mt-4 border-t border-line pt-4 text-small text-ink-muted">
					{t('investments.optionsHiddenOnly')}
				</p>
			{:else}
				<div class="mt-5">
					<HoldingsMap
						holdings={shownHeld.holdings}
						currency={shownHeld.currency}
						onchoose={chooseFromMap}
					/>
				</div>

				{#if shownHeld.unknown_cost > 0}
					<div
						class="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-control border border-caution/30 bg-caution-soft px-3.5 py-2.5 text-small text-ink"
						role="status"
					>
						<span class="flex min-w-0 flex-1 items-start gap-2.5">
							<CircleAlert class="mt-0.5 size-4 shrink-0 text-caution" aria-hidden="true" />
							<span>
								{t(
									shownHeld.unknown_cost === 1
										? 'holdings.missingCostBannerOne'
										: 'holdings.missingCostBannerMany',
									{ count: shownHeld.unknown_cost }
								)}
							</span>
						</span>
						{#if editToken && missingCosts.length}
							<button
								type="button"
								onclick={() => openCostBasis(missingCosts[0].holding, missingCosts[0].position)}
								class="-my-2 inline-flex min-h-11 shrink-0 items-center text-small font-medium text-brand hover:text-brand-hover sm:my-0 sm:min-h-0"
							>
								{t('holdings.setCostBasis')}
							</button>
						{/if}
					</div>
				{/if}

				<HoldingsList
					embedded
					holdings={shownHeld.holdings}
					logos={data.held?.logos ?? {}}
					currency={shownHeld.currency}
					selected={chosenKey}
					onchoose={chooseFromList}
					oneditcost={editToken ? openCostBasis : null}
				/>
			{/if}
		</section>

		<HoldingSidePanel
			open={Boolean(chosenHolding)}
			holding={panelHolding}
			logos={data.held?.logos ?? {}}
			subject={chosenKey}
			onclose={closeHolding}
			returnFocus={returnHoldingFocus}
		>
			{#if panelHolding}
				<HoldingDetails
					holding={panelHolding}
					hasLogo={Boolean(data.held?.logos?.[panelHolding.symbol])}
					currency={held.currency}
					lastDay={held.day!}
					{people}
					{owner}
					token={editToken}
					onlogo={() => invalidateAll()}
					oneditcost={editToken ? openCostBasis : null}
				/>
			{/if}
		</HoldingSidePanel>

		<CostBasisDialog
			target={costTarget}
			token={editToken}
			{people}
			returnFocus={returnCostFocus}
			onclose={() => (costTarget = null)}
			onsaved={handleCostSaved}
		/>
	{:else if held && held.day}
		{#if heroShown}
			<section class="mt-6 rounded-panel border border-line bg-panel px-5 py-6 text-center">
				<h2 class="text-title font-medium text-ink">{t('investments.noSecuritiesHeading')}</h2>
				<p class="mt-1 text-body text-ink-secondary">{t('investments.noSecuritiesBody')}</p>
			</section>
		{:else}
			<EmptyState
				level="h2"
				heading={t('investments.noSecuritiesHeading')}
				body={t('investments.noSecuritiesBody')}
			/>
		{/if}
	{/if}

	<!-- 4. Asset allocation (Spread) & T-bills ladder -->
	{#if hasSecurities && held}
		<div class={cn('mt-6 grid grid-cols-1 gap-4', showBills && 'lg:grid-cols-2')}>
			<Spread
				spread={held.spread}
				largest={held.holdings[0]}
				currency={held.currency}
				{people}
				peopleOrder={data.session.people.map((person) => person.name)}
			/>
			{#if showBills && held.ladder_day}
				<Bills ladder={held.ladder} from={held.ladder_day} {people} />
			{/if}
		</div>
	{/if}

	<!-- 4b. Margin & Debt (hidden automatically when unused) -->
	{#if hasDebt && debtReport}
		<MarginDebt report={debtReport} {owner} {people} />
	{/if}

	<!-- 5. Unified Accounts & Pensions breakdown -->
	{#if (perfReport?.totals && perfReport.accounts.length > 0) || hasPensions}
		<AccountsBreakdown
			accounts={perfReport?.totals ? perfReport.accounts : []}
			currency={perfReport?.currency ?? pensions?.currency ?? data.session.currency}
			{people}
			since={perfReport?.totals?.twr_since ?? perfReport?.first ?? null}
			pensions={hasPensions ? pensions : null}
			{range}
			picker={!heroShown}
			onrange={(value) => show(here(), { range: value })}
			loading={perfPending}
		/>
	{:else if perfPending}
		<PerformancePending kind="accounts" />
	{/if}
{/if}
