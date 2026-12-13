<script lang="ts">
	import UserRound from '@lucide/svelte/icons/user-round';
	import { untrack } from 'svelte';
	import { beforeNavigate, goto, invalidate, invalidateAll } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import AddCategory from '#lib/import/AddCategory.svelte';
	import DropZone from '#lib/import/DropZone.svelte';
	import PostCommitNotice from '#lib/import/PostCommitNotice.svelte';
	import RuleOffers from '#lib/import/RuleOffers.svelte';
	import StagedFiles from '#lib/import/StagedFiles.svelte';
	import StagedRows from '#lib/import/StagedRows.svelte';
	import SupportedSources from '#lib/import/SupportedSources.svelte';
	import UploadResult from '#lib/import/UploadResult.svelte';
	import Waiting from '#lib/import/Waiting.svelte';
	import { fresh, toSend, type GroupChoice } from '#lib/import/choices.js';
	import type { ResolvePayload } from '#lib/import/resolve.js';
	import {
		evaluateReadiness,
		sameSelection,
		syncSelection,
		toggleAllSelection
	} from '#lib/import/readiness.js';
	import {
		fetchLatestPrices,
		priceFetchFeedback,
		scopedPath,
		type PriceFeedback
	} from '#lib/prices.js';
	import type {
		CategorizeResult,
		DiscardResult,
		RuleSuggestion,
		StagedFile,
		Upload
	} from '#lib/types.js';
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
	const rows = $derived(new Map(staged.rows.map((row) => [row.id, row])));

	// What is chosen and not yet saved: kept while the draft changes under it, dropped for rows
	// that are no longer staged.
	let chosen = $state<Record<string, GroupChoice>>({});
	let own = $state<Record<string, string>>({});
	$effect.pre(() => {
		const [groups, rules, ids] = [staged.groups, staged.rules, rows];
		untrack(() => {
			chosen = fresh(groups, rules, chosen);
			own = Object.fromEntries(Object.entries(own).filter(([id]) => ids.has(id)));
		});
	});
	const pending = $derived(toSend(staged.groups, chosen, own, rows));
	// Live per-file readiness, counting unsaved categories chosen here, which the commit saves first.
	const readiness = $derived(evaluateReadiness(staged.files, staged.rows, pending));
	const committableIds = $derived(
		readiness.filter((item) => item.committable).map((item) => item.id)
	);
	const readyIds = $derived(readiness.filter((item) => item.ready).map((item) => item.id));

	let selectedOwner = '';
	let prevCommittable = new Set<number>();
	let selected = $state<number[]>([]);
	$effect.pre(() => {
		const [who, files, committable] = [staged.owner, staged.files, committableIds];
		untrack(() => {
			const reset = who !== selectedOwner;
			selected = syncSelection(selected, files, committable, prevCommittable, reset);
			selectedOwner = who;
			prevCommittable = new Set(committable);
		});
	});
	const selectedSet = $derived(new Set(selected));
	const selectedUncategorized = $derived(
		readiness
			.filter((item) => selectedSet.has(item.id))
			.reduce((sum, item) => sum + item.uncategorized, 0)
	);

	function toggleFile(id: number) {
		selected = selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id];
	}

	function toggleAll() {
		selected = toggleAllSelection(selected, staged.files);
	}

	let answer = $state<Upload | null>(null);
	let uploading = $state(false);
	let looking = $state(false);
	let resolving = $state(false);
	let lookupFailed = $state(false);
	let resolveError = $state<string | null>(null);
	let removing = $state<number | 'selected' | 'all' | null>(null);
	let saving = $state<'save' | 'commit-selected' | 'commit-ready' | null>(null);
	let problems = $state<string[]>([]);
	let confirmError = $state<string | null>(null);
	let committed = $state<number | null>(null);
	let fetchingPrices = $state(false);
	let priceFeedback = $state<PriceFeedback | null>(null);
	let fetchScope = 0;
	const canFetchPrices = $derived(data.session.prices && !data.session.read_only);
	let offers = $state<RuleSuggestion[]>([]);
	let unoffered = $state<string | null>(null);
	let adding = $state<string | null>(null);
	let added = $state<Record<string, boolean>>({});
	let offerErrors = $state<Record<string, string>>({});
	const busy = $derived(removing !== null || saving !== null || uploading || looking || resolving);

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

	function clearOffers() {
		offers = [];
		unoffered = null;
		adding = null;
		added = {};
		offerErrors = {};
	}

	// What was just done is said for the person it was done for: a name, which changes only
	// when another person is chosen, not each time the draft is loaded again.
	const owner = $derived(staged.owner);
	$effect.pre(() => {
		void owner;
		untrack(() => {
			answer = null;
			lookupFailed = false;
			resolveError = null;
			committed = null;
			resetPriceFetch();
			problems = [];
			confirmError = null;
			clearOffers();
		});
	});

	async function upload(files: File[]) {
		const form = new FormData();
		form.set('owner', staged.owner);
		for (const file of files) form.append('file', file);
		uploading = true;
		lookupFailed = false;
		resolveError = null;
		committed = null;
		resetPriceFetch();
		clearOffers();
		try {
			answer = (await send<Upload>('/api/import', form, token)).sent;
			await invalidate('api:import');
		} finally {
			uploading = false;
		}
	}

	async function lookUp(held: string) {
		looking = true;
		resolveError = null;
		try {
			const done = await send<Upload>('/api/import/maturities', { held }, token);
			if (!done.ok && done.sent.held === undefined && !done.sent.undated && answer?.held) {
				lookupFailed = true;
				resolveError = (done.sent.errors ?? []).join(' ') || t('api.changeRefused');
				return;
			}
			answer = done.sent;
			lookupFailed = Boolean(done.sent.lookup_failed);
			await invalidate('api:import');
		} finally {
			looking = false;
		}
	}

	async function resolveMetadata(payload: ResolvePayload) {
		resolving = true;
		resolveError = null;
		try {
			const done = await send<Upload>('/api/import/resolve', payload, token);
			if (!done.ok) {
				if (done.sent.held === null) {
					answer = done.sent;
					lookupFailed = false;
				} else if (done.sent.held && done.sent.held !== payload.held) {
					answer = done.sent;
					lookupFailed = Boolean(done.sent.lookup_failed);
				} else if (done.sent.held) {
					answer = done.sent;
					if (done.sent.lookup_failed) lookupFailed = true;
				} else {
					resolveError = (done.sent.errors ?? []).join(' ') || t('api.changeRefused');
				}
				await invalidate('api:import');
				return;
			}
			answer = done.sent;
			lookupFailed = false;
			await invalidate('api:import');
		} finally {
			resolving = false;
		}
	}

	type ImportConfirm =
		| { kind: 'remove-file'; file: StagedFile; message: string }
		| { kind: 'discard-many'; mode: 'selected' | 'all'; targets: StagedFile[]; message: string }
		| { kind: 'leave'; targetUrl: URL };

	let confirmModal = $state<ImportConfirm | null>(null);
	let allowLeave = false;

	beforeNavigate((navigation) => {
		if (allowLeave || pending.length === 0) return;
		if (!navigation.to?.route.id) return;
		navigation.cancel();
		confirmError = null;
		confirmModal = { kind: 'leave', targetUrl: navigation.to.url };
	});

	function handleBeforeUnload(event: BeforeUnloadEvent) {
		if (pending.length === 0) return;
		event.preventDefault();
		event.returnValue = '';
	}

	function remove(file: StagedFile) {
		const message = t(
			file.transactions === 1 ? 'accounts.confirmDiscardOne' : 'accounts.confirmDiscardMany',
			{ filename: file.filename, count: file.transactions }
		);
		confirmError = null;
		confirmModal = { kind: 'remove-file', file, message };
	}

	function discardMany(mode: 'selected' | 'all') {
		const selectedSet = new Set(selected);
		const targets =
			mode === 'all' ? staged.files : staged.files.filter((file) => selectedSet.has(file.id));
		if (targets.length === 0) return;
		const totalRows = targets.reduce((sum, file) => sum + file.transactions, 0);
		const rowsText =
			totalRows === 1 ? t('accounts.rowsOne') : t('accounts.rowsMany', { count: totalRows });
		const message =
			mode === 'all'
				? t('import.confirmDiscardAll', { count: targets.length, rows: rowsText })
				: t(
						targets.length === 1
							? 'import.confirmDiscardSelectedOne'
							: 'import.confirmDiscardSelectedMany',
						{ count: targets.length, rows: rowsText }
					);
		confirmError = null;
		confirmModal = { kind: 'discard-many', mode, targets, message };
	}

	async function executeConfirm() {
		const modal = confirmModal;
		if (!modal) return;
		if (modal.kind === 'leave') {
			const destination = modal.targetUrl;
			confirmError = null;
			confirmModal = null;
			allowLeave = true;
			try {
				await goto(destination);
			} finally {
				allowLeave = false;
			}
			return;
		}
		if (modal.kind === 'remove-file') {
			removing = modal.file.id;
			problems = [];
			confirmError = null;
			try {
				const done = await send(`/api/statements/${modal.file.id}/discard`, {}, token);
				if (!done.ok) {
					confirmError = errorMessage(done);
					return;
				}
				confirmModal = null;
				await invalidate('api:import');
			} finally {
				removing = null;
			}
			return;
		}
		removing = modal.mode;
		problems = [];
		confirmError = null;
		const payload =
			modal.mode === 'all'
				? { owner: staged.owner, all: true }
				: { owner: staged.owner, ids: modal.targets.map((file) => file.id) };
		try {
			const done = await send<DiscardResult>('/api/import/discard', payload, token);
			if (!done.ok) {
				confirmError = errorMessage(done);
				return;
			}
			if (modal.targets.length === staged.files.length) {
				answer = null;
			}
			confirmModal = null;
			await invalidate('api:import');
		} finally {
			removing = null;
		}
	}

	async function save(mode: 'save' | 'commit-selected' | 'commit-ready') {
		const commit = mode !== 'save';
		const fileIds =
			mode === 'commit-selected' ? selected : mode === 'commit-ready' ? readyIds : undefined;
		const allowUncategorized = mode === 'commit-selected' && selectedUncategorized > 0;
		saving = mode;
		problems = [];
		if (commit) resetPriceFetch();
		clearOffers();
		const payload: Record<string, unknown> = { owner: staged.owner, choices: pending, commit };
		if (fileIds !== undefined) payload.file_ids = fileIds;
		if (allowUncategorized) payload.allow_uncategorized = true;
		try {
			const done = await send<CategorizeResult>('/api/import/categories', payload, token);
			if (done.ok) {
				own = {};
				chosen = {};
				committed = done.sent.committed;
				offers = done.sent.suggestions ?? [];
				unoffered = done.sent.unoffered ?? null;
				if (committed) answer = null;
			} else {
				problems = done.sent.errors ?? [];
			}
			if (done.ok && committed) {
				await invalidateAll();
			} else {
				await invalidate('api:import');
			}
		} finally {
			saving = null;
		}
	}

	async function addRule(offer: RuleSuggestion) {
		adding = offer.id;
		offerErrors = { ...offerErrors, [offer.id]: '' };
		const done = await send<{ rule?: RuleSuggestion }>(
			'/api/import/rules',
			{ owner: staged.owner, id: offer.id },
			token
		);
		adding = null;
		if (done.ok) {
			added = { ...added, [offer.id]: true };
		} else {
			offerErrors = {
				...offerErrors,
				[offer.id]: (done.sent.errors ?? []).join(' ') || t('import.noRuleAdded')
			};
		}
	}

	async function addCategory(name: string, side: string, group: string, newGroup?: string) {
		const payload = {
			name,
			side,
			group,
			...(newGroup !== undefined ? { new_group: newGroup } : {})
		};
		const done = await send('/api/import/category', payload, token);
		if (!done.ok) return errorMessage(done);
		await invalidate('api:import');
		return null;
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

	{#if offers.length || unoffered}
		<div class="mb-4">
			<RuleOffers {offers} {unoffered} {adding} {added} errors={offerErrors} onadd={addRule} />
		</div>
	{/if}

	<DropZone
		owner={staged.owners.length > 1 ? staged.owner : null}
		busy={uploading}
		compact={staged.files.length > 0}
		onfiles={upload}
	/>

	{#if answer}
		<div class="mt-4">
			<UploadResult
				{answer}
				owner={staged.owner}
				{looking}
				{resolving}
				{lookupFailed}
				{resolveError}
				onlookup={lookUp}
				onresolve={resolveMetadata}
			/>
		</div>
	{/if}

	{#if !staged.files.length}
		<p class="mt-8 text-center text-body text-ink-secondary">
			{t('import.noneStagedFor', { owner: staged.owner })}
		</p>
	{:else}
		<div
			class="mt-6 grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_24rem]"
		>
			<div class="space-y-6">
				{#if staged.groups.length}
					<Waiting
						groups={staged.groups}
						{rows}
						leaves={staged.choices.leaves}
						rules={staged.rules}
						bind:chosen
					/>
				{/if}

				<details
					class="rounded-panel border border-line bg-panel p-4 sm:p-5"
					open={!staged.groups.length}
				>
					<summary
						class="-my-3 min-h-11 cursor-pointer py-3 text-title font-medium text-ink sm:my-0 sm:min-h-0 sm:py-0"
					>
						<h2 class="inline text-title font-medium text-ink">{t('import.everyStagedRow')}</h2>
						<span class="ml-1 text-body font-normal text-ink-muted">{staged.rows.length}</span>
					</summary>
					<p class="mt-1 mb-2 text-small text-ink-secondary">
						{t('import.everyStagedRowNote')}
					</p>
					<StagedRows rows={staged.rows} leaves={staged.choices.leaves} bind:own />
				</details>

				{#if staged.rules}
					<AddCategory under={staged.under} onadd={addCategory} />
				{/if}
			</div>
			<div class="space-y-6 lg:sticky lg:top-20">
				<StagedFiles
					files={staged.files}
					{readiness}
					{selected}
					{busy}
					{removing}
					ontoggle={toggleFile}
					ontoggleall={toggleAll}
					onremove={remove}
					ondiscardselected={() => discardMany('selected')}
					ondiscardall={() => discardMany('all')}
				/>

				<div class="space-y-2">
					{#each problems as problem (problem)}
						<p class="text-small text-loss" role="alert">{problem}</p>
					{/each}
					<button
						type="button"
						onclick={() => save('commit-selected')}
						disabled={busy || selected.length === 0}
						class="min-h-11 w-full rounded-control bg-brand px-4 py-2 text-body font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:min-h-10"
					>
						{saving === 'commit-selected'
							? t('import.committing')
							: selectedUncategorized > 0
								? t('import.commitSelectedUncategorizedCta', {
										count: selected.length,
										uncategorized: selectedUncategorized
									})
								: t('import.commitSelectedCta', { count: selected.length })}
					</button>
					{#if readyIds.length > 0 && (readyIds.length < staged.files.length || !sameSelection(selected, readyIds))}
						<button
							type="button"
							onclick={() => save('commit-ready')}
							disabled={busy}
							class="min-h-11 w-full rounded-control border border-line px-4 py-2 text-body font-medium text-ink hover:border-line-strong disabled:opacity-60 sm:min-h-10"
						>
							{saving === 'commit-ready'
								? t('import.committing')
								: t('import.commitAllReadyCta', { count: readyIds.length })}
						</button>
					{/if}
					{#if pending.length}
						<button
							type="button"
							onclick={() => save('save')}
							disabled={busy}
							class="min-h-11 w-full rounded-control border border-line px-4 py-2 text-body text-ink hover:border-line-strong disabled:opacity-60 sm:min-h-9"
						>
							{t(saving === 'save' ? 'import.savingCategories' : 'import.saveCategoriesCta')}
						</button>
					{/if}
					<p class="text-caption text-ink-muted">
						{selectedUncategorized > 0
							? t('import.commitUncategorizedHint', { category: staged.unmatched })
							: t('import.commitHint')}
					</p>
				</div>

				<Panel title={t('import.onceCommittedTitle')} note={t('import.onceCommittedNote')}>
					<ul class="space-y-1">
						{#each staged.totals as line (`${line.side}:${line.category}:${line.currency}`)}
							<li class="flex items-baseline justify-between gap-3 text-small">
								<span class="min-w-0 truncate {line.category ? 'text-ink' : 'text-caution'}">
									{line.category ??
										t('import.waitingForCategory')}{#if line.side === 'transfer'}<span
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
			</div>
		</div>
	{/if}
{/if}

<SupportedSources
	sources={staged.sources}
	ocrAvailable={staged.ocr_available}
	defaultOpen={sourcesDefaultOpen}
	{accountsHref}
	class="mt-6"
/>

<ConfirmDialog
	open={confirmModal !== null}
	title={confirmModal?.kind === 'leave' ? t('import.leaveTitle') : t('import.confirmDiscardTitle')}
	message={confirmModal?.kind === 'leave'
		? t('import.leaveMessage')
		: (confirmModal?.message ?? '')}
	confirmLabel={confirmModal?.kind === 'leave'
		? t('import.leaveConfirm')
		: t('import.confirmDiscardButton')}
	tone="danger"
	busy={removing !== null}
	busyLabel={t('import.discarding')}
	error={confirmError}
	onconfirm={executeConfirm}
	oncancel={() => {
		if (removing === null) {
			confirmModal = null;
			confirmError = null;
		}
	}}
/>
