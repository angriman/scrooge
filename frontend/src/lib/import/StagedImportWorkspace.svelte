<!--
@component
Shared staged-import workspace used by `/import` and Step 2 of `/welcome`: upload dropzone,
maturity/metadata resolution, category review, rule offers, staged file selection/discard, and
save/commit actions.
-->
<script lang="ts">
	import { untrack, type Snippet } from 'svelte';
	import { errorMessage } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import {
		addSuggestedRule,
		createImportCategory,
		discardManyStatements,
		discardStatement,
		lookUpMaturities,
		resolveImportMetadata,
		saveOrCommitStaged,
		uploadStatements,
		type SaveOrCommitPayload
	} from '#lib/import/actions.js';
	import AddCategory from '#lib/import/AddCategory.svelte';
	import DropZone from '#lib/import/DropZone.svelte';
	import RuleOffers from '#lib/import/RuleOffers.svelte';
	import StagedFiles from '#lib/import/StagedFiles.svelte';
	import StagedRows from '#lib/import/StagedRows.svelte';
	import UploadResult from '#lib/import/UploadResult.svelte';
	import Waiting from '#lib/import/Waiting.svelte';
	import { fresh, toSend, type GroupChoice } from '#lib/import/choices.js';
	import {
		evaluateReadiness,
		sameSelection,
		syncSelection,
		toggleAllSelection
	} from '#lib/import/readiness.js';
	import type { ResolvePayload } from '#lib/import/resolve.js';
	import type { RuleSuggestion, Staged, StagedFile, Upload } from '#lib/types.js';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import { cn } from '#lib/ui/cn.js';

	interface Props {
		staged: Staged;
		token: string;
		showEmptyMessage?: boolean;
		deferBackground?: boolean;
		onrefresh: (committed: boolean) => Promise<void>;
		onuploadstart?: () => void;
		oncommitstart?: () => void;
		onsaved?: (committed: number | null) => void;
		onpendingchange?: (count: number) => void;
		uploadSection?: Snippet<[Snippet]>;
		sidebarFooter?: Snippet;
	}

	let {
		staged,
		token,
		showEmptyMessage = true,
		deferBackground = false,
		onrefresh,
		onuploadstart,
		oncommitstart,
		onsaved,
		onpendingchange,
		uploadSection,
		sidebarFooter
	}: Props = $props();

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
	$effect(() => {
		onpendingchange?.(pending.length);
	});
	$effect(() => {
		return () => {
			onpendingchange?.(0);
		};
	});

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
	let offers = $state<RuleSuggestion[]>([]);
	let unoffered = $state<string | null>(null);
	let adding = $state<string | null>(null);
	let added = $state<Record<string, boolean>>({});
	let offerErrors = $state<Record<string, string>>({});
	const busy = $derived(removing !== null || saving !== null || uploading || looking || resolving);

	type DiscardConfirm =
		| { kind: 'remove-file'; file: StagedFile; message: string }
		| { kind: 'discard-many'; mode: 'selected' | 'all'; targets: StagedFile[]; message: string };

	let confirmModal = $state<DiscardConfirm | null>(null);

	function clearOffers() {
		offers = [];
		unoffered = null;
		adding = null;
		added = {};
		offerErrors = {};
	}

	export function clearPending() {
		own = {};
		chosen = {};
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
			problems = [];
			confirmError = null;
			clearOffers();
		});
	});

	function toggleFile(id: number) {
		selected = selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id];
	}

	function toggleAll() {
		selected = toggleAllSelection(selected, staged.files);
	}

	async function upload(files: File[]) {
		uploading = true;
		lookupFailed = false;
		resolveError = null;
		clearOffers();
		onuploadstart?.();
		try {
			answer = (await uploadStatements(staged.owner, files, token)).sent;
			await onrefresh(false);
		} finally {
			uploading = false;
		}
	}

	async function lookUp(held: string) {
		looking = true;
		resolveError = null;
		try {
			const done = await lookUpMaturities(held, token);
			if (!done.ok && done.sent.held === undefined && !done.sent.undated && answer?.held) {
				lookupFailed = true;
				resolveError = (done.sent.errors ?? []).join(' ') || t('api.changeRefused');
				return;
			}
			answer = done.sent;
			lookupFailed = Boolean(done.sent.lookup_failed);
			await onrefresh(false);
		} finally {
			looking = false;
		}
	}

	async function resolveMetadata(payload: ResolvePayload) {
		resolving = true;
		resolveError = null;
		try {
			const done = await resolveImportMetadata(payload, token);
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
				await onrefresh(false);
				return;
			}
			answer = done.sent;
			lookupFailed = false;
			await onrefresh(false);
		} finally {
			resolving = false;
		}
	}

	function removeFile(file: StagedFile) {
		const message = t(
			file.transactions === 1 ? 'accounts.confirmDiscardOne' : 'accounts.confirmDiscardMany',
			{ filename: file.filename, count: file.transactions }
		);
		confirmError = null;
		confirmModal = { kind: 'remove-file', file, message };
	}

	function discardMany(mode: 'selected' | 'all') {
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
		if (modal.kind === 'remove-file') {
			removing = modal.file.id;
			problems = [];
			confirmError = null;
			try {
				const done = await discardStatement(modal.file.id, token);
				if (!done.ok) {
					confirmError = errorMessage(done);
					return;
				}
				confirmModal = null;
				await onrefresh(false);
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
				? ({ owner: staged.owner, all: true } as const)
				: { owner: staged.owner, ids: modal.targets.map((file) => file.id) };
		try {
			const done = await discardManyStatements(payload, token);
			if (!done.ok) {
				confirmError = errorMessage(done);
				return;
			}
			if (modal.targets.length === staged.files.length) {
				answer = null;
			}
			confirmModal = null;
			await onrefresh(false);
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
		if (commit) oncommitstart?.();
		clearOffers();
		const payload: SaveOrCommitPayload = { owner: staged.owner, choices: pending, commit };
		if (fileIds !== undefined) payload.file_ids = fileIds;
		if (allowUncategorized) payload.allow_uncategorized = true;
		let committedCount: number | null = null;
		try {
			const done = await saveOrCommitStaged(
				payload,
				token,
				deferBackground ? { deferBackground: true } : undefined
			);
			if (done.ok) {
				own = {};
				chosen = {};
				committedCount = done.sent.committed;
				offers = done.sent.suggestions ?? [];
				unoffered = done.sent.unoffered ?? null;
				if (committedCount) answer = null;
				onsaved?.(committedCount);
			} else {
				problems = done.sent.errors ?? [];
			}
			await onrefresh(Boolean(done.ok && committedCount));
		} finally {
			saving = null;
		}
	}

	async function addRule(offer: RuleSuggestion) {
		adding = offer.id;
		offerErrors = { ...offerErrors, [offer.id]: '' };
		const done = await addSuggestedRule(staged.owner, offer.id, token);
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
		const done = await createImportCategory(name, side, group, newGroup, token);
		if (!done.ok) return errorMessage(done);
		await onrefresh(false);
		return null;
	}
</script>

{#snippet dropZone()}
	<DropZone
		owner={staged.owners.length > 1 ? staged.owner : null}
		busy={uploading}
		compact={staged.files.length > 0}
		onfiles={upload}
	/>
{/snippet}

{#if uploadSection}
	{@render uploadSection(dropZone)}

	{#if offers.length || unoffered}
		<RuleOffers {offers} {unoffered} {adding} {added} errors={offerErrors} onadd={addRule} />
	{/if}

	{#if answer}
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
	{/if}
{:else}
	{#if offers.length || unoffered}
		<div class="mb-4">
			<RuleOffers {offers} {unoffered} {adding} {added} errors={offerErrors} onadd={addRule} />
		</div>
	{/if}

	{@render dropZone()}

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
{/if}

{#if !staged.files.length}
	{#if showEmptyMessage}
		<p class="mt-8 text-center text-body text-ink-secondary">
			{t('import.noneStagedFor', { owner: staged.owner })}
		</p>
	{/if}
{:else}
	<div
		class={cn(
			'grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_24rem]',
			!uploadSection && 'mt-6'
		)}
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
					class="-my-3 min-h-11 cursor-pointer py-3 text-title font-medium text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:min-h-0 sm:py-0"
				>
					<h2 class="inline text-title font-medium text-ink">{t('import.everyStagedRow')}</h2>
					<span class="ml-1 text-body font-normal text-ink-muted tabular-nums">
						{staged.rows.length}
					</span>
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
				onremove={removeFile}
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
					class="min-h-11 w-full rounded-control bg-brand px-4 py-2 text-body font-medium text-on-brand transition-colors hover:bg-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 motion-reduce:transition-none sm:min-h-10"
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
						class="min-h-11 w-full rounded-control border border-line px-4 py-2 text-body font-medium text-ink transition-colors hover:border-line-strong focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 motion-reduce:transition-none sm:min-h-10"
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
						class="min-h-11 w-full rounded-control border border-line px-4 py-2 text-body text-ink transition-colors hover:border-line-strong focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 motion-reduce:transition-none sm:min-h-9"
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

			{#if sidebarFooter}
				{@render sidebarFooter()}
			{/if}
		</div>
	</div>
{/if}

<ConfirmDialog
	open={confirmModal !== null}
	title={t('import.confirmDiscardTitle')}
	message={confirmModal?.message ?? ''}
	confirmLabel={t('import.confirmDiscardButton')}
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
