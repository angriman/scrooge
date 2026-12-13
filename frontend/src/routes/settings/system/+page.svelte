<script lang="ts">
	import { untrack } from 'svelte';
	import { invalidate, invalidateAll } from '$app/navigation';
	import { clearGetCache, errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import {
		fetchLatestPrices,
		priceFetchFeedback,
		updateMarketDataSettings,
		type PriceFeedback
	} from '#lib/prices.js';
	import { getPriceSync } from '#lib/priceSync.svelte.js';
	import SystemSettings from '#lib/settings/SystemSettings.svelte';
	import {
		backupSuccessSummary,
		mergeMarketData,
		type SystemFeedback
	} from '#lib/settings/system.js';
	import type { MarketDataSettingsPatch, PricesStatus, SystemBackupResult } from '#lib/types.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const priceSync = getPriceSync();

	let rechecking = $state(false);
	let fetchingPrices = $state(false);
	let savingMarketData = $state(false);
	let backingUp = $state(false);
	let recheckError = $state<string | null>(null);
	let priceFeedback = $state<PriceFeedback | null>(null);
	let marketDataError = $state<string | null>(null);
	let backupFeedback = $state<SystemFeedback | null>(null);

	let pendingMarketPatch = $state<MarketDataSettingsPatch>({});
	let queuedMarketPatch: MarketDataSettingsPatch | null = null;

	const effectiveMarketData = $derived<PricesStatus>(
		mergeMarketData(
			data.system.market_data,
			priceSync
				? {
						status: priceSync.status,
						lastUpdated: priceSync.lastUpdated,
						refreshing: priceSync.refreshing
					}
				: null,
			pendingMarketPatch
		)
	);

	const effectiveSystem = $derived({
		...data.system,
		market_data: effectiveMarketData
	});

	// If `/api/session` came from the 60s GET cache with `refreshing: false` while `/api/settings/system`
	// reports a live background refresh, sync into `priceSync` once per fresh load to start polling.
	$effect(() => {
		const marketData = data.system.market_data;
		untrack(() => {
			if (marketData.refreshing && priceSync && !priceSync.refreshing) {
				priceSync.syncFromStatus(marketData);
			}
		});
	});

	$effect(() =>
		priceSync?.onBackgroundComplete(async (addedData) => {
			// When `addedData` is true, `createPriceSync` already cleared `getCache` and ran `invalidateAll()`.
			if (addedData) return;
			clearGetCache();
			await invalidate('api:settings:system');
		})
	);

	async function handleRecheck() {
		if (rechecking) return;
		rechecking = true;
		recheckError = null;
		try {
			clearGetCache();
			await invalidate('api:settings:system');
			if (priceSync && !priceSync.refreshing) {
				priceSync.syncFromStatus(data.system.market_data);
			}
		} catch {
			recheckError = t('settings.systemRecheckError');
		} finally {
			rechecking = false;
		}
	}

	async function handleFetchPrices() {
		if (fetchingPrices || effectiveMarketData.refreshing || !data.system.prices.can_fetch) return;
		fetchingPrices = true;
		priceFeedback = null;
		priceSync?.markManualRefresh(true);
		try {
			const result = await fetchLatestPrices(data.session.token);
			priceFeedback = priceFetchFeedback(result);
			if (result.ok) {
				await invalidateAll();
			}
		} finally {
			priceSync?.markManualRefresh(false);
			fetchingPrices = false;
		}
	}

	async function flushMarketDataSettings() {
		savingMarketData = true;
		marketDataError = null;
		let synced: PricesStatus = data.system.market_data;
		let dirtyServer = false;
		try {
			while (queuedMarketPatch) {
				let wokeAutoRefresh = false;
				while (queuedMarketPatch) {
					const batch = queuedMarketPatch;
					queuedMarketPatch = null;
					const wasOff = !synced.auto_refresh;
					const result = await updateMarketDataSettings(batch, data.session.token);
					if (!result.ok || !result.sent) {
						queuedMarketPatch = null;
						marketDataError = result.errors[0] ?? t('api.changeRefused');
						if (dirtyServer) {
							pendingMarketPatch = {
								auto_refresh: synced.auto_refresh,
								refresh_interval: synced.refresh_interval,
								auto_logos: synced.auto_logos
							};
							await invalidateAll();
						}
						pendingMarketPatch = {};
						return;
					}
					synced = result.sent.market_data;
					if (wasOff && synced.auto_refresh) wokeAutoRefresh = true;
					dirtyServer = true;
				}
				if (dirtyServer) {
					priceSync?.syncFromStatus(synced, {
						checkAfterMs: wokeAutoRefresh ? 350 : undefined
					});
					await invalidateAll();
					dirtyServer = false;
				}
			}
			pendingMarketPatch = {};
		} finally {
			savingMarketData = false;
		}
	}

	function handleUpdateMarketData(patch: MarketDataSettingsPatch) {
		if (!effectiveMarketData.editable) return;
		pendingMarketPatch = { ...pendingMarketPatch, ...patch };
		queuedMarketPatch = queuedMarketPatch ? { ...queuedMarketPatch, ...patch } : { ...patch };
		if (savingMarketData) return;
		void flushMarketDataSettings();
	}

	async function handleBackup() {
		if (backingUp || !data.system.can_backup) return;
		backingUp = true;
		backupFeedback = null;
		try {
			const done = await send<SystemBackupResult>(
				'/api/settings/system/backup',
				{},
				data.session.token
			);
			const problem = errorMessage(done);
			if (problem !== null) {
				backupFeedback = { tone: 'loss', message: problem };
				return;
			}
			backupFeedback = backupSuccessSummary(done.sent);
			await invalidate('api:settings:system');
		} finally {
			backingUp = false;
		}
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionSystem') })}</title>
</svelte:head>

<SystemSettings
	system={effectiveSystem}
	{rechecking}
	{fetchingPrices}
	{savingMarketData}
	{backingUp}
	{recheckError}
	{priceFeedback}
	{marketDataError}
	{backupFeedback}
	onrecheck={handleRecheck}
	onfetchprices={handleFetchPrices}
	onupdatemarketdata={handleUpdateMarketData}
	onbackup={handleBackup}
/>
