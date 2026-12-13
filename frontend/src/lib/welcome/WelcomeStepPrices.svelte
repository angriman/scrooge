<!--
@component
Step 3 of `/welcome`: surface default-on automatic market-data and logo update controls with
instant opt-out (`POST /api/settings/system/market-data`), keep an explicit one-click fetch
(`POST /api/prices`), summarize what’s ready, and finish onboarding.
-->
<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { day } from '#lib/format/date.js';
	import { getLanguage, t } from '#lib/i18n/index.svelte.js';
	import { fetchLatestPrices, priceFetchFeedback, type PriceFeedback } from '#lib/prices.js';
	import { getPriceSync } from '#lib/priceSync.svelte.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import type {
		MarketDataSettingsPatch,
		RefreshInterval,
		Session,
		SettingsCategories,
		SettingsCurrencies,
		SettingsPeople
	} from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import PriceFeedbackNotice from '#lib/ui/PriceFeedbackNotice.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { resolveWelcomeMarketData, type WelcomeMarketData } from '#lib/welcome/onboarding.js';

	interface Props {
		session: Session;
		currencies: SettingsCurrencies;
		people: SettingsPeople;
		categories: SettingsCategories;
		committedCount: number;
		manualAdded: boolean;
		marketData?: WelcomeMarketData;
		savingMarketData?: boolean;
		marketDataError?: string | null;
		pricesFetchedNow?: boolean;
		finishing: boolean;
		finishError: string | null;
		onback: () => void;
		onupdatemarketdata?: (patch: MarketDataSettingsPatch) => void;
		onpricesfetched: (updated: boolean) => Promise<void>;
		onfinish: () => void | Promise<void>;
	}

	let {
		session,
		currencies,
		people,
		categories,
		committedCount,
		manualAdded,
		marketData,
		savingMarketData = false,
		marketDataError = null,
		pricesFetchedNow,
		finishing,
		finishError,
		onback,
		onupdatemarketdata,
		onpricesfetched,
		onfinish
	}: Props = $props();

	const priceSync = getPriceSync();

	let fetching = $state(false);
	let feedback = $state<PriceFeedback | null>(null);
	let localFetchedNow = $state(false);

	const resolvedMarketData = $derived(marketData ?? resolveWelcomeMarketData(session));
	const isFetchedNow = $derived(pricesFetchedNow ?? localFetchedNow);
	const canFetch = $derived(session.prices && !session.read_only);
	const hasAnyData = $derived(session.has_data || committedCount > 0 || manualAdded);

	const toggleOptions = $derived([
		{ value: 'off' as const, label: t('settings.prefOff') },
		{ value: 'on' as const, label: t('settings.prefOn') }
	]);

	const intervalOptions = $derived([
		{ value: '6h' as const, label: t('settings.systemPricesInterval6h') },
		{ value: '12h' as const, label: t('settings.systemPricesInterval12h') },
		{ value: '24h' as const, label: t('settings.systemPricesInterval24h') }
	]);

	const modeLabel = $derived(
		categories.unmatched !== null ? t('welcome.modeNetWorthTitle') : t('welcome.modeExpensesTitle')
	);
	const peopleSummary = $derived.by(() => {
		const count = people.people.length;
		if (count === 1) return t('welcome.readyPeopleOne', { name: people.people[0].name });
		if (count > 1) return t('welcome.readyPeopleMany', { count });
		return null;
	});
	const dataSummary = $derived.by(() => {
		if (committedCount > 0) {
			return committedCount === 1
				? t('welcome.dataReadyOne')
				: t('welcome.dataReadyMany', { count: committedCount });
		}
		if (manualAdded) return t('welcome.dataReadyManual');
		if (session.has_data) return t('welcome.readyDataPresent');
		return t('welcome.readyDataEmpty');
	});
	const pricesSummary = $derived.by(() => {
		if (isFetchedNow) return t('welcome.readyPricesFetched');
		const latest = session.price_freshness?.latest_price_date;
		if (latest) return t('welcome.readyPricesStored', { date: day(latest, getLanguage()) });
		if (canFetch && resolvedMarketData.auto_refresh) {
			return hasAnyData ? t('welcome.readyPricesAuto') : t('welcome.readyPricesAutoNoData');
		}
		if (canFetch && !resolvedMarketData.auto_refresh) {
			return t('welcome.readyPricesManual');
		}
		return t('welcome.readyPricesEmpty');
	});

	function handleAutoRefreshChange(chosen: 'on' | 'off') {
		if (!resolvedMarketData.editable) return;
		const next = chosen === 'on';
		if (next === resolvedMarketData.auto_refresh) return;
		onupdatemarketdata?.({ auto_refresh: next });
	}

	function handleIntervalChange(chosen: RefreshInterval) {
		if (!resolvedMarketData.editable || chosen === resolvedMarketData.refresh_interval) return;
		onupdatemarketdata?.({ refresh_interval: chosen });
	}

	function handleAutoLogosChange(chosen: 'on' | 'off') {
		if (!resolvedMarketData.editable) return;
		const next = chosen === 'on';
		if (next === resolvedMarketData.auto_logos) return;
		onupdatemarketdata?.({ auto_logos: next });
	}

	async function handleFetchPrices() {
		if (fetching || !canFetch) return;
		fetching = true;
		priceSync?.markManualRefresh(true);
		try {
			const result = await fetchLatestPrices(session.token);
			const nextFeedback = priceFetchFeedback(result);
			feedback = nextFeedback;
			if (result.ok) {
				const succeeded = nextFeedback.tone !== 'loss';
				if (succeeded) localFetchedNow = true;
				await onpricesfetched(succeeded);
			}
		} finally {
			priceSync?.markManualRefresh(false);
			fetching = false;
		}
	}
</script>

<div class="flex flex-col gap-5">
	<Panel title={t('welcome.pricesTitle')} note={t('welcome.pricesNote')}>
		{#if marketDataError}
			<Notice tone="loss" icon={CircleAlert} role="alert" class="mb-4">
				<span class="[overflow-wrap:anywhere]">{marketDataError}</span>
			</Notice>
		{/if}

		<div aria-busy={savingMarketData || undefined}>
			<SettingsList>
				<SettingsRow align="center" stackActions>
					<p class="text-body font-medium text-ink">
						{t('settings.systemPricesAutoRefreshLabel')}
					</p>
					<p class="mt-0.5 text-caption text-ink-muted">
						{t('settings.systemPricesAutoRefreshHint')}
					</p>

					{#snippet actions()}
						<Segmented
							label={t('settings.systemPricesAutoRefreshLabel')}
							value={resolvedMarketData.auto_refresh ? 'on' : 'off'}
							options={toggleOptions}
							disabled={!resolvedMarketData.editable}
							onchange={handleAutoRefreshChange}
						/>
					{/snippet}
				</SettingsRow>

				{#if resolvedMarketData.auto_refresh}
					<SettingsRow align="center" stackActions>
						<p class="text-body font-medium text-ink">
							{t('settings.systemPricesIntervalLabel')}
						</p>
						<p class="mt-0.5 text-caption text-ink-muted">
							{t('settings.systemPricesIntervalHint')}
						</p>

						{#snippet actions()}
							<Segmented
								label={t('settings.systemPricesIntervalLabel')}
								value={resolvedMarketData.refresh_interval}
								options={intervalOptions}
								disabled={!resolvedMarketData.editable}
								onchange={handleIntervalChange}
							/>
						{/snippet}
					</SettingsRow>
				{/if}

				<SettingsRow align="center" stackActions>
					<p class="text-body font-medium text-ink">
						{t('settings.systemPricesAutoLogosLabel')}
					</p>
					<p class="mt-0.5 text-caption text-ink-muted">
						{t('settings.systemPricesAutoLogosHint')}
					</p>

					{#snippet actions()}
						<Segmented
							label={t('settings.systemPricesAutoLogosLabel')}
							value={resolvedMarketData.auto_logos ? 'on' : 'off'}
							options={toggleOptions}
							disabled={!resolvedMarketData.editable}
							onchange={handleAutoLogosChange}
						/>
					{/snippet}
				</SettingsRow>
			</SettingsList>
		</div>

		{#if !resolvedMarketData.editable && !session.read_only}
			<p class="mt-3 text-caption text-ink-muted">
				{t('settings.systemPricesNoConfigHint')}
			</p>
		{/if}

		<div class="mt-4 border-t border-line pt-4">
			{#if canFetch}
				<div class="flex flex-wrap items-center justify-between gap-3">
					<p class="max-w-prose text-small text-ink-secondary">
						{t('welcome.fetchNowHint')}
					</p>
					<Button
						variant="secondary"
						aria-busy={fetching || undefined}
						onclick={handleFetchPrices}
						class="shrink-0"
					>
						<RefreshCw
							class={cn('size-4', fetching && 'animate-spin motion-reduce:animate-none')}
							aria-hidden="true"
						/>
						{fetching ? t('welcome.fetchingPrices') : t('welcome.fetchPricesButton')}
					</Button>
				</div>

				{#if feedback}
					<PriceFeedbackNotice {feedback} class="mt-4" />
				{/if}
			{:else}
				<p class="text-small text-ink-secondary">
					{session.read_only ? t('welcome.pricesReadOnly') : t('welcome.pricesUnavailable')}
				</p>
			{/if}
		</div>
	</Panel>

	<Panel title={t('welcome.readyTitle')}>
		<SettingsList>
			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('welcome.readySetupLabel')}</p>
				<p class="mt-0.5 text-small text-ink-secondary">
					{t('welcome.readySetupValue', {
						currency: currencies.currency,
						mode: modeLabel
					})}{#if peopleSummary}{' · '}{peopleSummary}{/if}
				</p>
			</SettingsRow>

			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('welcome.readyDataLabel')}</p>
				<p class="mt-0.5 text-small text-ink-secondary">{dataSummary}</p>
			</SettingsRow>

			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('welcome.readyPricesLabel')}</p>
				<p class="mt-0.5 text-small text-ink-secondary tabular-nums">{pricesSummary}</p>
			</SettingsRow>
		</SettingsList>
	</Panel>

	{#if finishError}
		<Notice tone="loss" icon={CircleAlert} role="alert">{finishError}</Notice>
	{/if}

	<div class="flex flex-wrap items-center justify-between gap-3 pt-1">
		<Button variant="secondary" onclick={onback}>
			<ArrowLeft class="size-4" aria-hidden="true" />
			{t('welcome.back')}
		</Button>
		<div class="flex flex-wrap items-center gap-2">
			{#if canFetch && !isFetchedNow}
				<Button variant="ghost" aria-busy={finishing || undefined} onclick={onfinish}>
					{t('welcome.skipForNow')}
				</Button>
			{/if}
			<Button variant="primary" aria-busy={finishing || undefined} onclick={onfinish}>
				{finishing ? t('welcome.finishing') : t('welcome.goToOverview')}
				<ArrowRight class="size-4" aria-hidden="true" />
			</Button>
		</div>
	</div>
</div>
