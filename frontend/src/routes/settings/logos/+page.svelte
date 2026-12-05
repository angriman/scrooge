<script lang="ts">
	import { invalidate } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { assetColor, assetName } from '#lib/design/data.js';
	import LogoBadge from '#lib/holdings/LogoBadge.svelte';
	import LogoControl from '#lib/holdings/LogoControl.svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { LogosFetched } from '#lib/types.js';
	import Panel from '#lib/ui/Panel.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const listed = $derived(data.logos);
	const withLogo = $derived(
		listed.instruments.filter((instrument) => Boolean(listed.logos[instrument.symbol])).length
	);
	const missingCount = $derived(listed.instruments.length - withLogo);

	let fetching = $state(false);
	let fetchStatus = $state<string | null>(null);
	let fetchErrors = $state<string[]>([]);

	async function fetchMissing() {
		if (!listed.editable || fetching) return;
		fetching = true;
		fetchStatus = null;
		fetchErrors = [];
		try {
			const done = await send<LogosFetched>('/api/logos/fetch', {}, data.session.token);
			const problem = errorMessage(done);
			if (problem !== null) {
				fetchErrors = [problem];
				return;
			}
			const { fetched, not_found: notFound, errors } = done.sent;
			fetchErrors = errors;
			if (fetched.length > 0 && notFound.length > 0) {
				fetchStatus = t('settings.logosFetchedPartial', {
					fetched: fetched.length,
					notFound: notFound.length
				});
			} else if (fetched.length > 0) {
				fetchStatus =
					fetched.length === 1
						? t('settings.logosFetchedOne')
						: t('settings.logosFetchedMany', { count: fetched.length });
			} else if (notFound.length > 0) {
				fetchStatus = t('settings.logosFetchedNone', { notFound: notFound.length });
			}
			if (fetched.length > 0) {
				await invalidate('api:settings:logos');
			}
		} finally {
			fetching = false;
		}
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionLogos') })}</title>
</svelte:head>

<Panel title={t('settings.logosTitle')} note={t('settings.logosNote')}>
	{#snippet actions()}
		{#if listed.instruments.length}
			<span class="text-caption text-ink-muted tabular-nums">
				{t('settings.logosSummary', { withLogo, total: listed.instruments.length })}
			</span>
		{/if}
		{#if listed.editable && missingCount > 0}
			<button
				type="button"
				class="inline-flex h-11 items-center rounded-control border border-line bg-raised px-3 text-small font-medium text-ink hover:border-line-strong hover:bg-sunken disabled:opacity-60 sm:h-8"
				disabled={fetching}
				onclick={fetchMissing}
			>
				{fetching ? t('settings.logosFetching') : t('settings.logosFetchMissing')}
			</button>
		{/if}
	{/snippet}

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
		<ul class="divide-y divide-line">
			{#each listed.instruments as instrument (instrument.symbol)}
				{@const logoUrl = listed.logos[instrument.symbol]}
				{@const color = assetColor(instrument.asset)}
				<li class="py-3 first:pt-0 last:pb-0">
					<div class="flex flex-wrap items-center justify-between gap-3">
						<div class="flex min-w-0 items-center gap-3">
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
							<div class="min-w-0">
								<p class="truncate font-medium text-ink">
									{instrument.name || instrument.symbol}
								</p>
								<p class="flex flex-wrap items-center gap-1.5 text-caption text-ink-muted">
									<Swatch {color} class="size-2 rounded-full" />
									<span class="text-ink-secondary">{assetName(instrument.asset)}</span>
									<span>{instrument.symbol}</span>
									{#if instrument.currencies.length}
										<span>· {instrument.currencies.join(', ')}</span>
									{/if}
								</p>
							</div>
						</div>

						{#if !listed.editable}
							<span class="text-caption text-ink-muted">
								{logoUrl ? t('settings.logosHasLogo') : t('settings.logosNoLogo')}
							</span>
						{/if}
					</div>

					{#if listed.editable}
						<LogoControl
							symbol={instrument.symbol}
							has={Boolean(logoUrl)}
							token={data.session.token}
							onchange={() => invalidate('api:settings:logos')}
						/>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}

	{#if !listed.editable}
		<p class="mt-4 text-caption text-ink-muted">{t('settings.logosReadOnlyHint')}</p>
	{/if}
</Panel>
