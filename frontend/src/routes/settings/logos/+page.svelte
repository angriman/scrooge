<script lang="ts">
	import Download from '@lucide/svelte/icons/download';
	import Trash from '@lucide/svelte/icons/trash-2';
	import Upload from '@lucide/svelte/icons/upload';
	import { invalidate } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { assetColor, assetName } from '#lib/design/data.js';
	import LogoBadge from '#lib/holdings/LogoBadge.svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import { logosFetchStatus } from '#lib/settings/logos.js';
	import type { LogosFetched } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const listed = $derived(data.logos);
	const token = $derived(data.session.token);
	const withLogo = $derived(
		listed.instruments.filter((instrument) => Boolean(listed.logos[instrument.symbol])).length
	);
	const missingCount = $derived(listed.instruments.length - withLogo);

	let fetching = $state(false);
	let fetchStatus = $state<string | null>(null);
	let fetchErrors = $state<string[]>([]);

	let busySymbol = $state<string | null>(null);
	let busyAction = $state<'upload' | 'fetch' | 'remove' | null>(null);
	let rowFeedback = $state<Record<string, { note?: string; error?: string }>>({});

	let fileInput = $state<HTMLInputElement>();
	let uploadTarget = $state<string | null>(null);

	let confirmRemoveSymbol = $state<string | null>(null);
	let removeTriggerRef = $state<HTMLElement | null>(null);
	let removeProblem = $state<string | null>(null);

	const working = $derived(fetching || busySymbol !== null);
	const removing = $derived(busyAction === 'remove');
	const returnFocus = () => removeTriggerRef;

	function setFeedback(symbol: string, next: { note?: string; error?: string } | null) {
		const updated = { ...rowFeedback };
		if (next) updated[symbol] = next;
		else delete updated[symbol];
		rowFeedback = updated;
	}

	async function fetchMissing() {
		if (!listed.editable || working) return;
		fetching = true;
		fetchStatus = null;
		fetchErrors = [];
		try {
			const done = await send<LogosFetched>('/api/logos/fetch', {}, token);
			const problem = errorMessage(done);
			if (problem !== null) {
				fetchErrors = [problem];
				return;
			}
			const { fetched, not_found: notFound, errors } = done.sent;
			fetchErrors = errors;
			fetchStatus = logosFetchStatus(fetched.length, notFound.length);
			if (fetched.length > 0) {
				await invalidate('api:settings:logos');
			}
		} finally {
			fetching = false;
		}
	}

	function triggerUpload(symbol: string) {
		if (!listed.editable || working) return;
		uploadTarget = symbol;
		fileInput?.click();
	}

	async function handleFileChosen() {
		const symbol = uploadTarget;
		const file = fileInput?.files?.[0];
		if (!symbol || !file || !listed.editable || working) {
			if (fileInput) fileInput.value = '';
			return;
		}
		busySymbol = symbol;
		busyAction = 'upload';
		setFeedback(symbol, null);
		try {
			const form = new FormData();
			form.append('symbol', symbol);
			form.append('file', file);
			const done = await send<{ logos: Record<string, string> }>('/api/logos', form, token);
			if (!done.ok) {
				setFeedback(symbol, { error: errorMessage(done) ?? undefined });
				return;
			}
			await invalidate('api:settings:logos');
		} finally {
			if (fileInput) fileInput.value = '';
			uploadTarget = null;
			busySymbol = null;
			busyAction = null;
		}
	}

	async function fetchOne(symbol: string) {
		if (!listed.editable || working) return;
		busySymbol = symbol;
		busyAction = 'fetch';
		setFeedback(symbol, null);
		try {
			const done = await send<LogosFetched>('/api/logos/fetch', { symbol }, token);
			if (!done.ok) {
				setFeedback(symbol, { error: errorMessage(done) ?? undefined });
				return;
			}
			if (done.sent.errors.length > 0) {
				setFeedback(symbol, { error: done.sent.errors[0] });
				return;
			}
			if (done.sent.fetched.length > 0) {
				await invalidate('api:settings:logos');
				return;
			}
			setFeedback(symbol, { note: t('holdings.logoNotFound', { symbol }) });
		} finally {
			busySymbol = null;
			busyAction = null;
		}
	}

	function openRemove(symbol: string, trigger: HTMLElement | null) {
		if (!listed.editable || working) return;
		removeTriggerRef = trigger;
		removeProblem = null;
		confirmRemoveSymbol = symbol;
	}

	function closeRemove() {
		if (removing) return;
		confirmRemoveSymbol = null;
		removeProblem = null;
	}

	async function confirmRemove() {
		const symbol = confirmRemoveSymbol;
		if (!symbol || !listed.editable || working) return;
		busySymbol = symbol;
		busyAction = 'remove';
		removeProblem = null;
		setFeedback(symbol, null);
		try {
			const done = await send<{ logos: Record<string, string> }>(
				'/api/logos/remove',
				{ symbol },
				token
			);
			if (!done.ok) {
				removeProblem = errorMessage(done);
				return;
			}
			confirmRemoveSymbol = null;
			await invalidate('api:settings:logos');
		} finally {
			busySymbol = null;
			busyAction = null;
		}
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionLogos') })}</title>
</svelte:head>

<Panel title={t('settings.logosTitle')} note={t('settings.logosNote')}>
	{#snippet actions()}
		{#if listed.editable && missingCount > 0}
			<Button variant="secondary" aria-busy={fetching || undefined} onclick={fetchMissing}>
				<Download class="size-3.5" aria-hidden="true" />
				{fetching ? t('settings.logosFetching') : t('settings.logosFetchMissing')}
			</Button>
		{/if}
	{/snippet}

	{#if listed.editable}
		<input
			bind:this={fileInput}
			type="file"
			accept="image/png,image/svg+xml,.png,.svg"
			tabindex="-1"
			aria-hidden="true"
			class="sr-only"
			onchange={handleFileChosen}
		/>
	{/if}

	{#if fetchStatus}
		<p class="mb-2 text-small text-ink-secondary" role="status">{fetchStatus}</p>
	{/if}
	{#each fetchErrors as error (error)}
		<p class="mb-2 text-small text-loss" role="alert">{error}</p>
	{/each}
	{#each listed.errors as error (error)}
		<p class="mb-2 text-small text-caution" role="status">{error}</p>
	{/each}

	{#if !listed.instruments.length}
		<p class="text-body text-ink-secondary">{t('settings.logosEmpty')}</p>
	{:else}
		<p class="mb-3 text-caption text-ink-secondary tabular-nums">
			{t('settings.logosSummary', { withLogo, total: listed.instruments.length })}
		</p>
		<SettingsList>
			{#each listed.instruments as instrument (instrument.symbol)}
				{@const logoUrl = listed.logos[instrument.symbol]}
				{@const color = assetColor(instrument.asset)}
				{@const feedback = rowFeedback[instrument.symbol]}
				<SettingsRow
					align="center"
					class="[content-visibility:auto] [contain-intrinsic-size:auto_3.75rem]"
				>
					{#snippet leading()}
						{#if logoUrl}
							<img
								src={logoUrl}
								alt=""
								width="32"
								height="32"
								loading="lazy"
								class="size-8 shrink-0 rounded-control border border-line bg-panel object-contain p-0.5 dark:border-0 dark:bg-ink"
							/>
						{:else}
							<LogoBadge
								symbol={instrument.symbol}
								name={instrument.name}
								asset={instrument.asset}
								size="md"
							/>
						{/if}
					{/snippet}

					<p class="truncate font-medium text-ink">
						{instrument.name || instrument.symbol}
					</p>
					<p class="flex flex-wrap items-center gap-1.5 text-caption text-ink-muted">
						<Swatch {color} class="size-2 rounded-full" />
						<span class="text-ink-secondary">{assetName(instrument.asset)}</span>
						<span aria-hidden="true">·</span>
						<span>{instrument.symbol}</span>
						{#if instrument.currencies.length}
							<span aria-hidden="true">·</span>
							<span>{instrument.currencies.join(', ')}</span>
						{/if}
					</p>

					{#snippet actions()}
						{#if listed.editable}
							<Button
								variant="secondary"
								size="sm"
								aria-busy={(busySymbol === instrument.symbol && busyAction === 'upload') ||
									undefined}
								aria-label={logoUrl
									? t('settings.logosReplaceAria', { symbol: instrument.symbol })
									: t('settings.logosAddAria', { symbol: instrument.symbol })}
								onclick={() => triggerUpload(instrument.symbol)}
							>
								<Upload class="size-3.5" aria-hidden="true" />
								{busySymbol === instrument.symbol && busyAction === 'upload'
									? t('settings.saving')
									: logoUrl
										? t('holdings.logoReplace')
										: t('holdings.logoAdd')}
							</Button>
							<Button
								variant="secondary"
								size="sm"
								aria-busy={(busySymbol === instrument.symbol && busyAction === 'fetch') ||
									undefined}
								aria-label={t('settings.logosFetchAria', { symbol: instrument.symbol })}
								onclick={() => fetchOne(instrument.symbol)}
							>
								{busySymbol === instrument.symbol && busyAction === 'fetch'
									? t('holdings.logoFetching')
									: t('holdings.logoFetch')}
							</Button>
							{#if logoUrl}
								<Button
									variant="danger-ghost"
									size="icon"
									aria-busy={(busySymbol === instrument.symbol && busyAction === 'remove') ||
										undefined}
									aria-label={t('settings.logosRemoveAria', { symbol: instrument.symbol })}
									title={t('accounts.remove')}
									onclick={(event) => openRemove(instrument.symbol, event.currentTarget)}
								>
									<Trash class="size-4" aria-hidden="true" />
								</Button>
							{/if}
						{:else}
							<span class="text-caption text-ink-muted">
								{logoUrl ? t('settings.logosHasLogo') : t('settings.logosNoLogo')}
							</span>
						{/if}
					{/snippet}

					{#snippet footer()}
						{#if feedback?.note}
							<p class="mt-1.5 text-small text-ink-muted" role="status">{feedback.note}</p>
						{/if}
						{#if feedback?.error}
							<p class="mt-1.5 text-small text-loss" role="alert">{feedback.error}</p>
						{/if}
					{/snippet}
				</SettingsRow>
			{/each}
		</SettingsList>
	{/if}

	<p class="mt-4 text-caption text-ink-muted">
		{#if listed.editable}
			{t('holdings.logoHint')}
		{:else}
			{t('settings.logosReadOnlyHint')}
		{/if}
	</p>
</Panel>

<ConfirmDialog
	open={confirmRemoveSymbol !== null}
	title={confirmRemoveSymbol
		? t('settings.logosConfirmRemoveTitle', { symbol: confirmRemoveSymbol })
		: ''}
	message={confirmRemoveSymbol
		? t('holdings.logoConfirmRemove', { symbol: confirmRemoveSymbol })
		: ''}
	confirmLabel={t('accounts.remove')}
	tone="danger"
	busy={removing}
	error={removeProblem}
	{returnFocus}
	onconfirm={confirmRemove}
	oncancel={closeRemove}
/>
