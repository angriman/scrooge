<script lang="ts">
	import UserRound from '@lucide/svelte/icons/user-round';
	import { untrack } from 'svelte';
	import { beforeNavigate, goto, invalidate, invalidateAll } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { t } from '#lib/i18n/index.svelte.js';
	import PostCommitNotice from '#lib/import/PostCommitNotice.svelte';
	import StagedImportWorkspace from '#lib/import/StagedImportWorkspace.svelte';
	import SupportedSources from '#lib/import/SupportedSources.svelte';
	import {
		fetchLatestPrices,
		priceFetchFeedback,
		scopedPath,
		type PriceFeedback
	} from '#lib/prices.js';
	import Amount from '#lib/ui/Amount.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { here, show } from '#lib/view.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const staged = $derived(data.staged);
	// The header's person picker says whose statements these are; on Household with several
	// people, the page asks for one instead of guessing.
	const whose = $derived(data.whose);
	const token = $derived(data.session.token);

	let pendingCount = $state(0);
	let committed = $state<number | null>(null);
	let fetchingPrices = $state(false);
	let priceFeedback = $state<PriceFeedback | null>(null);
	let fetchScope = 0;
	const canFetchPrices = $derived(data.session.prices && !data.session.read_only);

	let leaveTarget = $state<URL | null>(null);
	let allowLeave = false;

	function resetPriceFetch() {
		fetchScope += 1;
		fetchingPrices = false;
		priceFeedback = null;
	}

	async function handleFetchPrices() {
		if (fetchingPrices || !canFetchPrices) return;
		const scope = ++fetchScope;
		fetchingPrices = true;
		priceFeedback = null;
		try {
			const result = await fetchLatestPrices(token);
			if (scope !== fetchScope) return;
			priceFeedback = priceFetchFeedback(result);
			if (result.ok) {
				await invalidateAll();
			}
		} finally {
			if (scope === fetchScope) fetchingPrices = false;
		}
	}

	// What was just done is said for the person it was done for: a name, which changes only
	// when another person is chosen, not each time the draft is loaded again.
	const owner = $derived(staged.owner);
	$effect.pre(() => {
		void owner;
		untrack(() => {
			committed = null;
			resetPriceFetch();
		});
	});

	beforeNavigate((navigation) => {
		if (allowLeave || pendingCount === 0) return;
		if (!navigation.to?.route.id) return;
		navigation.cancel();
		leaveTarget = navigation.to.url;
	});

	function handleBeforeUnload(event: BeforeUnloadEvent) {
		if (pendingCount === 0) return;
		event.preventDefault();
		event.returnValue = '';
	}

	async function confirmLeave() {
		const destination = leaveTarget;
		if (!destination) return;
		leaveTarget = null;
		allowLeave = true;
		try {
			await goto(destination);
		} finally {
			allowLeave = false;
		}
	}

	const overviewHref = $derived(scopedPath(resolve('/'), here()));
	const transactions = $derived(scopedPath(resolve('/transactions'), here()));
	const accountsHref = $derived(
		resolve('/accounts') +
			(page.url.searchParams.get('owner') ? `?owner=${encodeURIComponent(staged.owner)}` : '')
	);
	const sourcesDefaultOpen = $derived(staged.committed === 0 && staged.files.length === 0);
</script>

<svelte:window onbeforeunload={handleBeforeUnload} />

<svelte:head>
	<title>{t('import.pageTitle')}</title>
</svelte:head>

<header class="mb-5">
	<h1 class="text-heading font-medium text-ink">{t('import.heading')}</h1>
</header>

{#if whose === null}
	<section
		aria-labelledby="pick-person"
		class="flex flex-col items-center gap-3 rounded-lead border-2 border-dashed border-line-strong bg-panel px-6 py-10 text-center"
	>
		<UserRound class="size-8 text-ink-muted" aria-hidden="true" />
		<h2 id="pick-person" class="text-title text-ink">{t('import.pickPersonTitle')}</h2>
		<p class="max-w-prose text-small text-ink-secondary">{t('import.pickPersonNote')}</p>
		<div
			role="group"
			aria-label={t('import.pickPersonAria')}
			class="mt-1 flex flex-wrap justify-center gap-2"
		>
			{#each staged.owners as name (name)}
				<button
					type="button"
					onclick={() => show(here(), { owner: name })}
					class="h-11 rounded-control border border-line px-4 text-body text-ink hover:border-line-strong sm:h-9"
				>
					{name}
				</button>
			{/each}
		</div>
	</section>
{:else}
	{#if committed !== null}
		<PostCommitNotice
			{committed}
			{overviewHref}
			transactionsHref={transactions}
			{canFetchPrices}
			{fetchingPrices}
			{priceFeedback}
			onfetchprices={handleFetchPrices}
			class="mb-4"
		/>
	{/if}

	<StagedImportWorkspace
		{staged}
		{token}
		onrefresh={(didCommit) => (didCommit ? invalidateAll() : invalidate('api:import'))}
		onuploadstart={() => {
			committed = null;
			resetPriceFetch();
		}}
		oncommitstart={resetPriceFetch}
		onsaved={(count) => {
			committed = count;
		}}
		onpendingchange={(count) => {
			pendingCount = count;
		}}
	>
		{#snippet sidebarFooter()}
			<Panel title={t('import.onceCommittedTitle')} note={t('import.onceCommittedNote')}>
				<ul class="space-y-1">
					{#each staged.totals as line (`${line.side}:${line.category}:${line.currency}`)}
						<li class="flex items-baseline justify-between gap-3 text-small">
							<span class="min-w-0 truncate {line.category ? 'text-ink' : 'text-caution'}">
								{line.category ?? t('import.waitingForCategory')}{#if line.side === 'transfer'}<span
										class="text-ink-muted">{' · '}{t('import.transferTag')}</span
									>{/if}
							</span>
							<span class="shrink-0 text-ink-secondary">
								<Amount value={line.total} currency={line.currency} class="text-ink" />
								<span class="ml-1 text-caption text-ink-muted">{line.count}</span>
							</span>
						</li>
					{/each}
				</ul>
			</Panel>
		{/snippet}
	</StagedImportWorkspace>
{/if}

<SupportedSources
	sources={staged.sources}
	ocrAvailable={staged.ocr_available}
	defaultOpen={sourcesDefaultOpen}
	{accountsHref}
	class="mt-6"
/>

<ConfirmDialog
	open={leaveTarget !== null}
	title={t('import.leaveTitle')}
	message={t('import.leaveMessage')}
	confirmLabel={t('import.leaveConfirm')}
	tone="danger"
	onconfirm={confirmLeave}
	oncancel={() => (leaveTarget = null)}
/>
