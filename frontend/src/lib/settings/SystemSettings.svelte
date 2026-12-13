<!--
@component
Settings -> System view: setup health checks (`scrooge doctor`) and verified SQLite backups
(`scrooge backup`). Purely presentational so routes and SSR tests share one implementation.
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import Database from '@lucide/svelte/icons/database';
	import DatabaseBackup from '@lucide/svelte/icons/database-backup';
	import Download from '@lucide/svelte/icons/download';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { PriceFeedback } from '#lib/prices.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import {
		backupDownloadUrl,
		backupsSummary,
		checkBadgeLabel,
		checkStatus,
		checkTitle,
		formatBackupTimestamp,
		formatBytes,
		marketDataRefreshDetails,
		marketDataSummary,
		systemHealthSummary,
		type SystemFeedback
	} from '#lib/settings/system.js';
	import type {
		MarketDataSettingsPatch,
		RefreshInterval,
		SettingsSystem,
		SystemCheck
	} from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import PriceFeedbackNotice from '#lib/ui/PriceFeedbackNotice.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';

	interface Props {
		system: SettingsSystem;
		rechecking?: boolean;
		fetchingPrices?: boolean;
		savingMarketData?: boolean;
		backingUp?: boolean;
		recheckError?: string | null;
		priceFeedback?: PriceFeedback | null;
		marketDataError?: string | null;
		backupFeedback?: SystemFeedback | null;
		onrecheck?: () => void;
		onfetchprices?: () => void;
		onupdatemarketdata?: (patch: MarketDataSettingsPatch) => void;
		onbackup?: () => void;
		/** Deterministic clock/timeZone overrides for SSR tests. */
		now?: Date | number;
		timeZone?: string;
	}

	let {
		system,
		rechecking = false,
		fetchingPrices = false,
		savingMarketData = false,
		backingUp = false,
		recheckError = null,
		priceFeedback = null,
		marketDataError = null,
		backupFeedback = null,
		onrecheck,
		onfetchprices,
		onupdatemarketdata,
		onbackup,
		now,
		timeZone
	}: Props = $props();

	let toggledChecks = $state<Record<string, boolean>>({});

	const healthSummary = $derived(systemHealthSummary(system.checks));
	const market = $derived(marketDataSummary(system));
	const marketData = $derived(system.market_data);
	const pricesBusy = $derived(fetchingPrices || Boolean(marketData.refreshing));
	const refreshDetails = $derived(marketDataRefreshDetails(marketData, { now, timeZone }));
	const backupListSummary = $derived(backupsSummary(system.backups));

	const toggleOptions = $derived([
		{ value: 'off' as const, label: t('settings.prefOff') },
		{ value: 'on' as const, label: t('settings.prefOn') }
	]);

	const intervalOptions = $derived([
		{ value: '6h' as const, label: t('settings.systemPricesInterval6h') },
		{ value: '12h' as const, label: t('settings.systemPricesInterval12h') },
		{ value: '24h' as const, label: t('settings.systemPricesInterval24h') }
	]);

	function isExpanded(check: SystemCheck): boolean {
		return toggledChecks[check.name] ?? check.problems.length > 0;
	}

	function toggleCheck(check: SystemCheck) {
		toggledChecks = { ...toggledChecks, [check.name]: !isExpanded(check) };
	}

	function handleRecheck() {
		if (rechecking) return;
		onrecheck?.();
	}

	function handleFetchPrices() {
		if (pricesBusy || !system.prices.can_fetch) return;
		onfetchprices?.();
	}

	function handleAutoRefreshChange(chosen: 'on' | 'off') {
		if (!marketData.editable) return;
		const next = chosen === 'on';
		if (next === marketData.auto_refresh) return;
		onupdatemarketdata?.({ auto_refresh: next });
	}

	function handleIntervalChange(chosen: RefreshInterval) {
		if (!marketData.editable || chosen === marketData.refresh_interval) return;
		onupdatemarketdata?.({ refresh_interval: chosen });
	}

	function handleAutoLogosChange(chosen: 'on' | 'off') {
		if (!marketData.editable) return;
		const next = chosen === 'on';
		if (next === marketData.auto_logos) return;
		onupdatemarketdata?.({ auto_logos: next });
	}

	function handleBackup() {
		if (backingUp || !system.can_backup) return;
		onbackup?.();
	}
</script>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.systemHealthTitle')} note={healthSummary}>
		{#snippet actions()}
			<Button variant="secondary" aria-busy={rechecking || undefined} onclick={handleRecheck}>
				<RefreshCw
					class={cn('size-3.5', rechecking && 'animate-spin motion-reduce:animate-none')}
					aria-hidden="true"
				/>
				{rechecking ? t('settings.systemRechecking') : t('settings.systemRecheck')}
			</Button>
		{/snippet}

		{#if recheckError}
			<Notice tone="loss" icon={CircleAlert} role="alert" class="mb-4">
				{recheckError}
			</Notice>
		{/if}
		{#each system.errors as error, idx (`${idx}:${error}`)}
			<Notice tone="loss" icon={CircleAlert} role="alert" class="mb-4">
				<span class="[overflow-wrap:anywhere]">{error}</span>
			</Notice>
		{/each}

		<SettingsList>
			{#each system.checks as check (check.name)}
				{@const status = checkStatus(check)}
				{@const title = checkTitle(check.name)}
				{@const hasDetails = check.problems.length > 0 || Boolean(check.advice)}
				{@const expanded = isExpanded(check)}
				{@const detailsId = `system-check-${check.name}`}
				<SettingsRow align="center" stackActions={hasDetails}>
					{#snippet leading()}
						<div
							class={cn(
								'flex size-7 items-center justify-center rounded-full',
								status === 'ok' && 'bg-gain-soft text-gain',
								status === 'warning' && 'bg-caution-soft text-caution',
								status === 'error' && 'bg-loss-soft text-loss'
							)}
						>
							{#if status === 'ok'}
								<CircleCheck class="size-4" aria-hidden="true" />
							{:else if status === 'warning'}
								<TriangleAlert class="size-4" aria-hidden="true" />
							{:else}
								<CircleAlert class="size-4" aria-hidden="true" />
							{/if}
						</div>
					{/snippet}

					<p class="font-medium text-ink">{title}</p>
					<p class="text-small text-ink-secondary [overflow-wrap:anywhere]">{check.said}</p>

					{#snippet actions()}
						<span
							class={cn(
								'inline-flex items-center rounded-full px-2 py-0.5 text-caption font-medium whitespace-nowrap tabular-nums',
								status === 'ok' && 'bg-gain-soft text-gain',
								status === 'warning' && 'bg-caution-soft text-caution',
								status === 'error' && 'bg-loss-soft text-loss'
							)}
						>
							{checkBadgeLabel(check)}
						</span>
						{#if hasDetails}
							<Button
								variant="ghost"
								size="sm"
								aria-expanded={expanded}
								aria-controls={detailsId}
								aria-label={expanded
									? t('settings.systemDetailsHideAria', { name: title })
									: t('settings.systemDetailsShowAria', { name: title })}
								onclick={() => toggleCheck(check)}
							>
								{expanded ? t('settings.systemDetailsHide') : t('settings.systemDetailsShow')}
								<ChevronDown
									class={cn(
										'size-3.5 transition-transform motion-reduce:transition-none',
										expanded && 'rotate-180'
									)}
									aria-hidden="true"
								/>
							</Button>
						{/if}
					{/snippet}

					{#snippet footer()}
						{#if hasDetails && expanded}
							<div id={detailsId} class="mt-2.5 space-y-2 border-t border-line pt-2.5 sm:ml-10">
								{#if check.problems.length > 0}
									<ul class="space-y-1 text-caption text-ink-secondary">
										{#each check.problems as problem, idx (`${idx}:${problem}`)}
											<li class="flex items-start gap-2">
												<span
													class={cn(
														'mt-1.5 size-1.5 shrink-0 rounded-full',
														status === 'error' ? 'bg-loss' : 'bg-caution'
													)}
													aria-hidden="true"
												></span>
												<span class="min-w-0 [overflow-wrap:anywhere]">{problem}</span>
											</li>
										{/each}
									</ul>
								{/if}
								{#if check.advice}
									<p class="text-caption text-ink-muted [overflow-wrap:anywhere]">
										<span class="font-medium text-ink-secondary">
											{t('settings.systemAdviceLabel')}:
										</span>
										{' '}{check.advice}
									</p>
								{/if}
							</div>
						{/if}
					{/snippet}
				</SettingsRow>
			{/each}
		</SettingsList>
	</Panel>

	<Panel title={t('settings.systemPricesTitle')} note={t('settings.systemPricesNote')}>
		{#snippet actions()}
			{#if system.prices.can_fetch}
				<Button
					variant={system.prices.stale ? 'primary' : 'secondary'}
					aria-busy={pricesBusy || undefined}
					onclick={handleFetchPrices}
				>
					<RefreshCw
						class={cn('size-3.5', pricesBusy && 'animate-spin motion-reduce:animate-none')}
						aria-hidden="true"
					/>
					{pricesBusy ? t('prices.fetching') : t('prices.fetchLatest')}
				</Button>
			{/if}
		{/snippet}

		{#if priceFeedback}
			<PriceFeedbackNotice feedback={priceFeedback} class="mb-4" />
		{/if}

		{#if marketDataError}
			<Notice tone="loss" icon={CircleAlert} role="alert" class="mb-4">
				<span class="[overflow-wrap:anywhere]">{marketDataError}</span>
			</Notice>
		{/if}

		{#if !market.skipped && refreshDetails.lastError}
			<Notice tone="caution" icon={TriangleAlert} role="status" class="mb-4 items-start">
				<span class="block font-medium text-ink">{t('settings.systemPricesLastErrorLabel')}</span>
				<span class="mt-0.5 block text-caption text-ink-secondary [overflow-wrap:anywhere]">
					{refreshDetails.lastError}
				</span>
			</Notice>
		{/if}

		<div aria-busy={savingMarketData || undefined}>
			<SettingsList>
				<SettingsRow align="center">
					{#snippet leading()}
						<div
							class={cn(
								'flex size-7 items-center justify-center rounded-full',
								market.status === 'ok' ? 'bg-gain-soft text-gain' : 'bg-caution-soft text-caution'
							)}
						>
							{#if market.status === 'ok'}
								<CircleCheck class="size-4" aria-hidden="true" />
							{:else}
								<TriangleAlert class="size-4" aria-hidden="true" />
							{/if}
						</div>
					{/snippet}

					<p class="font-medium text-ink tabular-nums">{market.primary}</p>
					<p class="text-small text-ink-secondary [overflow-wrap:anywhere]">{market.secondary}</p>
					{#if !market.skipped}
						<p
							class="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-caption text-ink-muted tabular-nums"
						>
							<span title={refreshDetails.lastCheckedTitle}>{refreshDetails.lastChecked}</span>
							{#if refreshDetails.lastUpdated}
								<span aria-hidden="true">·</span>
								<span>{refreshDetails.lastUpdated}</span>
							{/if}
						</p>
					{/if}

					{#snippet actions()}
						<span
							class={cn(
								'inline-flex items-center rounded-full px-2 py-0.5 text-caption font-medium whitespace-nowrap tabular-nums',
								market.status === 'ok' ? 'bg-gain-soft text-gain' : 'bg-caution-soft text-caution'
							)}
						>
							{market.badge}
						</span>
					{/snippet}
				</SettingsRow>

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
							value={marketData.auto_refresh ? 'on' : 'off'}
							options={toggleOptions}
							disabled={!marketData.editable}
							onchange={handleAutoRefreshChange}
						/>
					{/snippet}
				</SettingsRow>

				{#if marketData.auto_refresh}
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
								value={marketData.refresh_interval}
								options={intervalOptions}
								disabled={!marketData.editable}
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
							value={marketData.auto_logos ? 'on' : 'off'}
							options={toggleOptions}
							disabled={!marketData.editable}
							onchange={handleAutoLogosChange}
						/>
					{/snippet}
				</SettingsRow>
			</SettingsList>
		</div>

		{#if !system.prices.can_fetch && !market.skipped}
			<p class="mt-4 text-caption text-ink-muted">
				{system.read_only
					? t('settings.systemPricesReadOnlyHint')
					: t('settings.systemPricesUnavailableHint')}
			</p>
		{/if}
		{#if !marketData.editable && !system.read_only}
			<p class="mt-2 text-caption text-ink-muted">
				{t('settings.systemPricesNoConfigHint')}
			</p>
		{/if}
	</Panel>

	<Panel
		title={t('settings.systemBackupsTitle')}
		note={t('settings.systemBackupsNote', {
			daily: system.retention.daily,
			weekly: system.retention.weekly,
			monthly: system.retention.monthly
		})}
	>
		{#snippet actions()}
			{#if system.can_backup}
				<Button variant="primary" aria-busy={backingUp || undefined} onclick={handleBackup}>
					<DatabaseBackup class="size-3.5" aria-hidden="true" />
					{backingUp ? t('settings.systemBackingUp') : t('settings.systemBackupNow')}
				</Button>
			{/if}
		{/snippet}

		{#if backupFeedback}
			<Notice
				tone={backupFeedback.tone}
				icon={backupFeedback.tone === 'gain' ? CircleCheck : CircleAlert}
				role={backupFeedback.tone === 'gain' ? 'status' : 'alert'}
				class="mb-4 items-start"
			>
				<span class="block [overflow-wrap:anywhere]">{backupFeedback.message}</span>
				{#if backupFeedback.details?.length}
					<ul class="mt-1.5 space-y-1 text-caption text-ink-secondary">
						{#each backupFeedback.details as detail, idx (`${idx}:${detail}`)}
							<li class="[overflow-wrap:anywhere]">{detail}</li>
						{/each}
					</ul>
				{/if}
			</Notice>
		{/if}

		{#if system.backups.length === 0}
			<EmptyState
				variant="inline"
				level="h3"
				heading={t('settings.systemBackupsEmptyTitle')}
				body={system.read_only
					? t('settings.systemBackupsEmptyReadOnly')
					: t('settings.systemBackupsEmptyBody')}
			/>
		{:else}
			{#if backupListSummary}
				<p class="mb-3 text-caption text-ink-secondary tabular-nums">{backupListSummary}</p>
			{/if}
			<SettingsList>
				{#each system.backups as entry, index (entry.filename)}
					<SettingsRow
						align="center"
						stackActions={system.can_download}
						class="[content-visibility:auto] [contain-intrinsic-size:auto_3.75rem]"
					>
						{#snippet leading()}
							<div
								class="flex size-7 items-center justify-center rounded-full bg-sunken text-ink-secondary"
							>
								<Database class="size-3.5" aria-hidden="true" />
							</div>
						{/snippet}

						<div class="flex flex-wrap items-center gap-x-2 gap-y-0.5">
							<p class="font-medium text-ink tabular-nums">
								{formatBackupTimestamp(entry.created_at)}
							</p>
							{#if index === 0}
								<span
									class="inline-flex items-center rounded-full bg-brand-soft px-2 py-0.5 text-caption font-medium text-brand"
								>
									{t('settings.systemBackupLatestBadge')}
								</span>
							{/if}
						</div>
						<p class="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-caption text-ink-muted">
							<span class="tabular-nums">{formatBytes(entry.size_bytes)}</span>
							<span aria-hidden="true">·</span>
							<span class="font-mono break-all">{entry.filename}</span>
						</p>

						{#snippet actions()}
							{#if system.can_download}
								<a
									href={backupDownloadUrl(entry.filename)}
									download={entry.filename}
									data-sveltekit-reload
									aria-label={t('settings.systemDownloadAria', { filename: entry.filename })}
									class="inline-flex h-11 items-center justify-center gap-1.5 rounded-control border border-line bg-sunken px-2.5 text-caption font-medium whitespace-nowrap text-ink transition-colors hover:border-line-strong hover:bg-raised focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:h-7"
								>
									<Download class="size-3.5" aria-hidden="true" />
									{t('settings.systemDownload')}
								</a>
							{/if}
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		{/if}

		{#if system.read_only && system.backups.length > 0}
			<p class="mt-4 text-caption text-ink-muted">
				{t('settings.systemBackupsReadOnlyHint')}
			</p>
		{/if}
	</Panel>
</div>
