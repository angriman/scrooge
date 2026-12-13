<script lang="ts">
	import { untrack } from 'svelte';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import { invalidateAll } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { coveredUpTo } from '#lib/coverage/covered.js';
	import {
		assetColor,
		assetName,
		liquidityColor,
		liquidityName,
		personColorMap
	} from '#lib/design/data.js';
	import { addDays } from '#lib/format/date.js';
	import { currencySymbol, percent, signed, signedPercent } from '#lib/format/number.js';
	import CostBasisDialog from '#lib/holdings/CostBasisDialog.svelte';
	import HoldingDetails from '#lib/holdings/HoldingDetails.svelte';
	import HoldingSidePanel from '#lib/holdings/HoldingSidePanel.svelte';
	import type { CostBasisTarget } from '#lib/holdings/costBasis.js';
	import { findHolding, holdingKey } from '#lib/holdings/returns.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import {
		changeOf,
		described as describedPension,
		measuredOver,
		shownRange
	} from '#lib/investments/pensions.js';
	import { direction } from '#lib/investments/performance.js';
	import Allocation from '#lib/overview/Allocation.svelte';
	import Holdings from '#lib/overview/Holdings.svelte';
	import { holdingHref } from '#lib/overview/holdings.js';
	import {
		BREAKDOWNS,
		createLatestRunner,
		recapQueryParam,
		resolveRecapMode,
		YTD_KEY,
		type Breakdown,
		type LatestRunner,
		type MonthLoader,
		type RecapMode,
		type WorthLoader
	} from '#lib/overview/lazy.js';
	import MonthSection from '#lib/overview/MonthSection.svelte';
	import NetWorthCard from '#lib/overview/NetWorthCard.svelte';
	import Notices from '#lib/overview/Notices.svelte';
	import { statementsUpTo } from '#lib/overview/through.js';
	import { DEFAULT_RANGE, rangeOptions, type Range } from '#lib/overview/range.js';
	import { parseRange, resolveRange } from '#lib/period.js';
	import {
		fetchLatestPrices,
		overviewErrorAlerts,
		priceFetchFeedback,
		type PriceFeedback
	} from '#lib/prices.js';
	import { getPriceSync } from '#lib/priceSync.svelte.js';
	import type {
		HeldInstrument,
		Holding,
		Holdings as HoldingsResponse,
		InvestmentPensions,
		Month,
		NetWorth,
		Position
	} from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Notice, { type NoticeAction } from '#lib/ui/Notice.svelte';
	import PriceFeedbackNotice from '#lib/ui/PriceFeedbackNotice.svelte';
	import PriceUpdatedCaption from '#lib/ui/PriceUpdatedCaption.svelte';
	import {
		detailOf,
		here,
		isTableOpen,
		oneOf,
		pick,
		setDetail,
		setTableOpen,
		show
	} from '#lib/view.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const figures = $derived(data.shown.overview);
	const currency = $derived(figures?.currency ?? data.session.currency);
	const owner = $derived(page.url.searchParams.get('owner'));
	const importHref = $derived(
		owner ? `${resolve('/import')}?owner=${encodeURIComponent(owner)}` : undefined
	);
	// The header's monthly-statement floor for whose figures are shown, shared with the hero card.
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

	// The breakdown and month live in the address via shallow updates: switching them fetches
	// only the slice needed and caches it for the current `(owner, currency)` load.
	const askedBy = $derived(oneOf(here(), 'by', BREAKDOWNS, 'asset'));
	const by = $derived<Breakdown>(askedBy === 'owner' && !data.people ? 'asset' : askedBy);
	const monthParam = $derived((here().searchParams.get('month') ?? '').trim());
	const recapMode = $derived<RecapMode>(resolveRecapMode(here()));
	const recapKey = $derived(recapMode === 'ytd' ? YTD_KEY : monthParam);

	// `$state.raw` keeps `loader` unproxied so `=== data.worthLoader` / `=== data.monthLoader`
	// identity checks match.
	let worthOverride = $state.raw<{
		loader: WorthLoader;
		by: Breakdown;
		worth: NetWorth;
		loading: boolean;
		error: string | null;
		missingRates: boolean;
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
	const worthMissingRates = $derived(
		worthOverride?.loader === data.worthLoader ? worthOverride.missingRates : false
	);
	const series = $derived(activeWorth.series);

	let monthOverride = $state.raw<{
		loader: MonthLoader;
		month: Month;
		loading: boolean;
		error: string | null;
		missingRates: boolean;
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
	const monthMissingRates = $derived(
		monthOverride?.loader === data.monthLoader ? monthOverride.missingRates : false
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
				worthOverride = {
					loader,
					by: chosen,
					worth: sent,
					loading: false,
					error: null,
					missingRates: false
				};
			},
			onLoading() {
				worthOverride = {
					loader,
					...currentWorth(),
					loading: true,
					error: null,
					missingRates: false
				};
			},
			onSuccess(chosen, sent) {
				if (sent.series) {
					worthOverride = {
						loader,
						by: chosen,
						worth: sent,
						loading: false,
						error: null,
						missingRates: false
					};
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
							}),
						missingRates: Boolean(sent.missing_rates)
					};
				}
			},
			onError(_chosen, message) {
				worthOverride = {
					loader,
					...currentWorth(),
					loading: false,
					error: message,
					missingRates: false
				};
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
				monthOverride = { loader, month: sent, loading: false, error: null, missingRates: false };
			},
			onLoading() {
				monthOverride = {
					loader,
					month: currentMonth(),
					loading: true,
					error: null,
					missingRates: false
				};
			},
			onSuccess(chosen, sent) {
				if (sent.month) {
					monthOverride = { loader, month: sent, loading: false, error: null, missingRates: false };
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
							}),
						missingRates: Boolean(sent.missing_rates)
					};
				}
			},
			onError(_chosen, message) {
				monthOverride = {
					loader,
					month: currentMonth(),
					loading: false,
					error: message,
					missingRates: false
				};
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
		void show(here(), { recap: recapQueryParam(chosen, monthParam) }, { shallow: true });
	}

	// The range only changes the address: the page has every day already.
	const lastDay = $derived(series?.first ? addDays(series.first, series.total.length - 1) : null);
	const availableRanges = $derived(rangeOptions(series?.first ?? null, lastDay));
	const askedRange = $derived(parseRange(here().searchParams.get('range'), DEFAULT_RANGE));
	const range = $derived<Range>(
		resolveRange(askedRange, availableRanges, DEFAULT_RANGE, series?.first ?? null, lastDay)
	);
	const tableOpen = $derived(isTableOpen(here()));
	const months = $derived(tableOpen ? data.monthEnds() : null);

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
		if (seriesBy === 'owner')
			return personColorMap(data.session.people.map((person) => person.name));
		const of = seriesBy === 'liquidity' ? liquidityColor : assetColor;
		return new Map((series?.parts ?? []).map((part) => [part.name, of(part.name)]));
	});
	const cashFlowHref = $derived.by(() => {
		const query = pick(here(), ['owner', 'currency']).toString();
		return `${resolve('/cashflow')}${query ? `?${query}` : ''}`;
	});
	const pageErrors = $derived(overviewErrorAlerts(data.shown, activeWorth, activeMonth));

	// In-place Holding SidePanel: clicking a holding in Largest holdings opens its details right
	// on Overview without navigating away to Investments.
	const holdingQuery = $derived(detailOf(here(), 'holding'));
	const chosenSummary = $derived(
		holdingQuery && figures
			? (figures.top.find((item) => holdingKey(item) === holdingQuery) ?? null)
			: null
	);
	const isPillar3a = $derived(chosenSummary?.asset === 'Pillar 3a');

	let heldState = $state.raw<{
		loader: typeof data.loadHoldings;
		value: HoldingsResponse | null;
		loading: boolean;
		error: string | null;
	} | null>(null);
	let pensionsState = $state.raw<{
		loader: typeof data.loadPensions;
		value: InvestmentPensions | null;
		loading: boolean;
		error: string | null;
	} | null>(null);

	$effect(() => {
		if (!holdingQuery || isPillar3a) return;
		const loader = data.loadHoldings;
		const current = untrack(() => heldState);
		if (current?.loader === loader && current.value !== null) return;
		let cancelled = false;
		heldState = { loader, value: null, loading: true, error: null };
		loader().then(
			(sent) => {
				if (!cancelled) heldState = { loader, value: sent, loading: false, error: null };
			},
			() => {
				if (!cancelled) {
					heldState = { loader, value: null, loading: false, error: t('api.unreachable') };
				}
			}
		);
		return () => {
			cancelled = true;
		};
	});

	$effect(() => {
		if (!holdingQuery || !isPillar3a) return;
		const loader = data.loadPensions;
		const current = untrack(() => pensionsState);
		if (current?.loader === loader && current.value !== null) return;
		let cancelled = false;
		pensionsState = { loader, value: null, loading: true, error: null };
		loader().then(
			(sent) => {
				if (!cancelled) pensionsState = { loader, value: sent, loading: false, error: null };
			},
			() => {
				if (!cancelled) {
					pensionsState = { loader, value: null, loading: false, error: t('api.unreachable') };
				}
			}
		);
		return () => {
			cancelled = true;
		};
	});

	const resolvedHeld = $derived(heldState?.loader === data.loadHoldings ? heldState : null);
	const heldReport = $derived(resolvedHeld?.value?.holdings ?? null);
	const heldLogos = $derived(resolvedHeld?.value?.logos ?? data.shown.logos);
	const chosenHeld = $derived(
		holdingQuery && !isPillar3a && heldReport
			? findHolding(heldReport.holdings, holdingQuery)
			: null
	);
	const resolvedPensions = $derived(
		pensionsState?.loader === data.loadPensions ? pensionsState : null
	);
	const pillar3aAccounts = $derived(
		resolvedPensions?.value?.pensions?.pensions.filter((p) => p.pillar === 'Pillar 3a') ?? []
	);
	const pillar3aRange = $derived(
		pillar3aAccounts.length ? shownRange(pillar3aAccounts, 'ytd') : ('ytd' as const)
	);

	const holdingPanelOpen = $derived(Boolean(holdingQuery && (chosenSummary || chosenHeld)));
	const chosenHoldingKey = $derived(
		chosenHeld ? holdingKey(chosenHeld) : chosenSummary ? holdingKey(chosenSummary) : null
	);

	let lastHoldingKey = $state<string | null>(null);
	let displayedSummary = $state<Holding | null>(null);
	let displayedHeld = $state<HeldInstrument | null>(null);
	$effect(() => {
		if (chosenHoldingKey) lastHoldingKey = chosenHoldingKey;
		if (chosenSummary) displayedSummary = chosenSummary;
		if (chosenHeld) displayedHeld = chosenHeld;
		else if (chosenSummary) displayedHeld = null;
	});
	const panelSummary = $derived(chosenSummary ?? displayedSummary);
	const panelHeld = $derived(chosenHeld ?? (chosenSummary ? null : displayedHeld));
	const panelHolding = $derived(panelHeld ?? panelSummary);
	const panelLogoUrl = $derived(panelHolding ? heldLogos[panelHolding.symbol] : undefined);
	const editToken = $derived(data.session.read_only ? null : data.session.token);
	const showPeople = $derived(!single && !owner);
	const tone = (value: string | null, places = 0) =>
		({ up: 'text-gain', down: 'text-loss', flat: 'text-ink-secondary' })[direction(value, places)];

	let costTarget = $state<CostBasisTarget | null>(null);
	let costReturnTarget: HTMLElement | null = null;
	let costReturnKey: string | null = null;

	function chooseHolding(holding: Holding) {
		const key = holdingKey(holding);
		void setDetail('holding', chosenHoldingKey === key ? null : key);
	}

	function closeHolding() {
		void setDetail('holding', null);
	}

	function returnHoldingFocus(): HTMLElement | null {
		if (!lastHoldingKey) return null;
		return (
			document
				.getElementById(`overview-holding-${lastHoldingKey}`)
				?.querySelector<HTMLElement>('button') ?? null
		);
	}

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
				.getElementById(`overview-holding-${costReturnKey}`)
				?.querySelector<HTMLElement>('button');
			if (rowButton) return rowButton;
		}
		return returnHoldingFocus();
	}

	async function handleHoldingMutated() {
		heldState = null;
		await invalidateAll();
	}

	const priceSync = getPriceSync();
	const canFetchPrices = $derived(data.session.prices && !data.session.read_only);
	let fetchingPrices = $state(false);
	let priceFeedback = $state<PriceFeedback | null>(null);
	let priceFetchScope = 0;

	const pricesBusy = $derived(fetchingPrices || Boolean(priceSync?.refreshing));
	const priceStatus = $derived(priceSync?.status ?? data.session.prices_status ?? null);
	const latestPriceDate = $derived(
		priceSync?.latestDay ?? data.session.price_freshness?.latest_price_date ?? null
	);
	const settingsSystemHref = $derived.by(() => {
		const query = pick(here(), ['currency', 'range']).toString();
		return `${resolve('/settings/system')}${query ? `?${query}` : ''}`;
	});

	$effect(() =>
		priceSync?.onBackgroundData(() => {
			heldState = null;
			pensionsState = null;
			worthOverride = null;
			monthOverride = null;
		})
	);

	const priceScopeKey = $derived(
		`${owner ?? ''}|${page.url.searchParams.get('currency') ?? data.session.currency}`
	);
	$effect.pre(() => {
		void priceScopeKey;
		untrack(() => {
			priceFetchScope += 1;
			fetchingPrices = false;
			priceFeedback = null;
		});
	});

	async function handleFetchPrices() {
		if (pricesBusy || !canFetchPrices) return;
		const scope = ++priceFetchScope;
		fetchingPrices = true;
		priceFeedback = null;
		priceSync?.markManualRefresh(true);
		try {
			const result = await fetchLatestPrices(data.session.token);
			if (scope !== priceFetchScope) return;
			priceFeedback = priceFetchFeedback(result);
			if (result.ok) {
				heldState = null;
				pensionsState = null;
				worthOverride = null;
				monthOverride = null;
				await invalidateAll();
			}
		} finally {
			priceSync?.markManualRefresh(false);
			if (scope === priceFetchScope) fetchingPrices = false;
		}
	}

	const fetchPricesAction = $derived<NoticeAction | undefined>(
		canFetchPrices
			? {
					label: t(pricesBusy ? 'prices.fetching' : 'prices.fetchLatest'),
					onclick: handleFetchPrices,
					busy: pricesBusy
				}
			: undefined
	);
</script>

<svelte:head>
	<title>{t('overview.pageTitle')}</title>
</svelte:head>

<h1 class="sr-only">{t('nav.overview')}</h1>

<Notices
	attention={data.attention}
	onePerson={single || owner !== null}
	readOnly={data.session.read_only}
	priceFreshness={data.session.price_freshness}
	{canFetchPrices}
	fetchingPrices={pricesBusy}
	onfetchprices={handleFetchPrices}
/>

{#if priceFeedback}
	<PriceFeedbackNotice feedback={priceFeedback} class="mb-4" />
{:else if priceSync?.updatedNotice}
	<PriceUpdatedCaption ondismiss={() => priceSync.dismissUpdatedNotice()} class="mb-4" />
{/if}

{#each pageErrors as item (item.message)}
	{@const action = item.missingRates ? fetchPricesAction : undefined}
	<Notice tone="caution" icon={CircleAlert} role="alert" {action} class="mb-4">
		{item.message}
	</Notice>
{/each}

{#if !figures || !figures.day || !series}
	<EmptyState
		level="h2"
		heading={t('overview.emptyHeading')}
		body={t('overview.emptyBody')}
		importCta={!data.session.read_only}
		{importHref}
		secondaryHref={!data.session.read_only ? resolve('/welcome') : undefined}
		secondaryLabel={!data.session.read_only ? t('overview.openSetupGuide') : undefined}
	/>
{:else}
	<div class="grid grid-cols-1 gap-5">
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
			errorAction={worthMissingRates ? fetchPricesAction : undefined}
			{tableOpen}
			ontableopen={(open: boolean) => void setTableOpen(open)}
			{months}
			{latestPriceDate}
			{priceStatus}
			{canFetchPrices}
			refreshingPrices={pricesBusy}
			priceSettingsHref={settingsSystemHref}
			onrefreshprices={handleFetchPrices}
		/>

		<div class="grid grid-cols-1 gap-4 lg:grid-cols-2">
			<Allocation
				assets={figures.assets}
				held={figures.held}
				liquidity={figures.liquidity}
				liquidityHeld={figures.liquidity_held}
				cash={figures.cash}
				cashHeld={figures.cash_held}
				{currency}
			/>
			<Holdings
				top={figures.top}
				rest={figures.rest}
				logos={data.shown.logos}
				{currency}
				url={here()}
				selected={chosenHoldingKey}
				onchoose={chooseHolding}
			/>
		</div>

		{#if activeMonth.month}
			<MonthSection
				recap={activeMonth.month}
				mode={recapMode}
				onmode={onrecapMode}
				{onmonth}
				{cashFlowHref}
				salaryMetrics={data.session.ui.cashflow_salary_metrics}
				loading={monthLoading}
				error={monthError}
				errorAction={monthMissingRates ? fetchPricesAction : undefined}
			/>
		{/if}
	</div>

	<HoldingSidePanel
		open={holdingPanelOpen}
		holding={panelHolding}
		logos={heldLogos}
		subject={chosenHoldingKey}
		onclose={closeHolding}
		returnFocus={returnHoldingFocus}
	>
		{#if panelHeld && heldReport?.day}
			<HoldingDetails
				holding={panelHeld}
				hasLogo={Boolean(panelLogoUrl)}
				currency={heldReport.currency}
				lastDay={heldReport.day}
				people={showPeople}
				{owner}
				token={editToken}
				onlogo={handleHoldingMutated}
				oneditcost={editToken ? openCostBasis : null}
			/>
		{:else if panelSummary && panelSummary.asset === 'Pillar 3a'}
			{@const pensionCurrency = resolvedPensions?.value?.pensions.currency ?? currency}
			{@const hasPillar3aMiddle = Boolean(
				resolvedPensions?.loading || resolvedPensions?.error || pillar3aAccounts.length > 0
			)}
			<div class="space-y-5">
				<div class="flex flex-wrap items-baseline justify-between gap-3 border-b border-line pb-4">
					<Amount
						value={panelSummary.value}
						{currency}
						places={0}
						class="text-figure font-medium tracking-tight text-ink"
					/>
					{#if panelSummary.share !== null}
						<span class="text-small text-ink-secondary tabular-nums">
							{t('overview.shareOfNetWorth', { percent: percent(panelSummary.share) })}
						</span>
					{/if}
				</div>

				{#if resolvedPensions?.loading}
					<p class="text-small text-ink-muted">{t('overview.loadingHoldingDetails')}</p>
				{:else if resolvedPensions?.error}
					<p class="text-small text-caution" role="status">{resolvedPensions.error}</p>
				{:else if pillar3aAccounts.length > 0}
					<div>
						<h3 class="mb-2 text-small font-medium text-ink-secondary">{t('pensions.title')}</h3>
						<ul class="divide-y divide-line border-t border-line">
							{#each pillar3aAccounts as pension (`${pension.owner}|${pension.account}`)}
								{@const measured = measuredOver(pension, pillar3aRange)}
								{@const change = changeOf(pension, pillar3aRange)}
								<li class="flex items-baseline justify-between gap-3 py-2.5 text-small">
									<span class="min-w-0">
										<span class="block truncate font-medium text-ink">{pension.account}</span>
										<span class="block truncate text-caption text-ink-muted">
											{describedPension(pension, showPeople, pensionCurrency)}
										</span>
									</span>
									<span class="shrink-0 text-right tabular-nums">
										<Amount
											value={measured.end}
											currency={pensionCurrency}
											places={0}
											class="block font-medium text-ink"
										/>
										{#if measured.twr !== null || change !== null}
											<span class="block text-caption">
												{#if change !== null}<span class={tone(change, 0)}
														>{signed(change, 0)} {currencySymbol(pensionCurrency)}</span
													>{/if}{#if change !== null && measured.twr !== null}<span
														class="text-ink-muted">{' · '}</span
													>{/if}{#if measured.twr !== null}<span class={tone(measured.twr, 1)}
														>{signedPercent(measured.twr)}</span
													>{/if}
												<span class="text-ink-muted">{t('investments.thisYear')}</span>
											</span>
										{/if}
									</span>
								</li>
							{/each}
						</ul>
					</div>
				{/if}

				<div class={hasPillar3aMiddle ? 'border-t border-line pt-4' : undefined}>
					<a
						href={holdingHref(resolve('/investments'), here(), panelSummary)}
						class="inline-flex min-h-11 items-center gap-1 text-small font-medium text-brand hover:text-brand-hover sm:min-h-0"
					>
						{t('overview.seePensionsOnInvestments')}<span aria-hidden="true">→</span>
					</a>
				</div>
			</div>
		{:else if resolvedHeld?.loading}
			<p class="py-6 text-small text-ink-muted">{t('overview.loadingHoldingDetails')}</p>
		{:else if resolvedHeld?.error}
			<p class="py-4 text-small text-caution" role="status">{resolvedHeld.error}</p>
		{:else if panelSummary}
			<div class="space-y-4">
				<p class="text-figure font-medium tracking-tight text-ink">
					<Amount value={panelSummary.value} {currency} places={0} />
				</p>
				<a
					href={holdingHref(resolve('/investments'), here(), panelSummary)}
					class="inline-flex min-h-11 items-center gap-1 text-small font-medium text-brand hover:text-brand-hover sm:min-h-0"
				>
					{t('overview.allHoldingsLink')}<span aria-hidden="true">→</span>
				</a>
			</div>
		{/if}
	</HoldingSidePanel>

	<CostBasisDialog
		target={costTarget}
		token={editToken}
		people={showPeople}
		returnFocus={returnCostFocus}
		onclose={() => (costTarget = null)}
		onsaved={handleHoldingMutated}
	/>
{/if}
