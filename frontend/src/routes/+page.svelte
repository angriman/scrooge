<script lang="ts">
	import { untrack } from 'svelte';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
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
	import { t } from '#lib/i18n/index.svelte.js';
	import Allocation from '#lib/overview/Allocation.svelte';
	import Holdings from '#lib/overview/Holdings.svelte';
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
	import type { Month, NetWorth } from '#lib/types.js';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import { here, isTableOpen, oneOf, pick, setTableOpen, show } from '#lib/view.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const figures = $derived(data.shown.overview);
	const currency = $derived(figures?.currency ?? data.session.currency);
	const owner = $derived(page.url.searchParams.get('owner'));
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
	const pageErrors = $derived([
		...new Set([...data.shown.errors, ...activeWorth.errors, ...activeMonth.errors])
	]);
</script>

<svelte:head>
	<title>{t('overview.pageTitle')}</title>
</svelte:head>

<div class="mb-5 flex flex-wrap items-center justify-between gap-3">
	<h1 class="text-heading font-medium text-ink">{t('nav.overview')}</h1>
</div>

<Notices
	attention={data.attention}
	onePerson={single || owner !== null}
	readOnly={data.session.read_only}
/>

{#each pageErrors as error (error)}
	<Notice tone="caution" icon={CircleAlert} role="status" class="mb-4">{error}</Notice>
{/each}

{#if !figures || !figures.day || !series}
	<EmptyState
		level="h2"
		heading={t('overview.emptyHeading')}
		body={t('overview.emptyBody')}
		importCta={!data.session.read_only}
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
			{tableOpen}
			ontableopen={(open: boolean) => void setTableOpen(open)}
			{months}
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
			/>
		</div>

		{#if activeMonth.month}
			<MonthSection
				recap={activeMonth.month}
				mode={recapMode}
				onmode={onrecapMode}
				{onmonth}
				{cashFlowHref}
				loading={monthLoading}
				error={monthError}
			/>
		{/if}
	</div>
{/if}
