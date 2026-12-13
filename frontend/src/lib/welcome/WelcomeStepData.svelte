<!--
@component
Step 2 of `/welcome`: bring in first data via inline statement upload/staging/commit,
inline manual balance/position dialog, and the expanded SupportedSources export guide.
-->
<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import PenLine from '@lucide/svelte/icons/pen-line';
	import { untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { errorMessage } from '#lib/api.js';
	import TypedFigure from '#lib/coverage/TypedFigure.svelte';
	import { todayIso } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import {
		addSuggestedRule,
		createImportCategory,
		discardManyStatements,
		discardStatement,
		lookUpMaturities,
		resolveImportMetadata,
		saveOrCommitStaged,
		uploadStatements
	} from '#lib/import/actions.js';
	import AddCategory from '#lib/import/AddCategory.svelte';
	import DropZone from '#lib/import/DropZone.svelte';
	import RuleOffers from '#lib/import/RuleOffers.svelte';
	import StagedFiles from '#lib/import/StagedFiles.svelte';
	import StagedRows from '#lib/import/StagedRows.svelte';
	import SupportedSources from '#lib/import/SupportedSources.svelte';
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
	import type {
		RuleSuggestion,
		Session,
		Staged,
		StagedFile,
		SupportedSource,
		Upload
	} from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { controlClass } from '#lib/ui/field.js';

	interface Props {
		session: Session;
		sources: SupportedSource[];
		ocrAvailable: boolean;
		staged: Staged | null;
		selectedOwner: string | null;
		defaultCurrency: string;
		committedCount: number;
		manualAdded: boolean;
		onselectowner: (owner: string) => void | Promise<void>;
		onrefresh: () => Promise<void>;
		oncommitted: (count: number) => void;
		onmanualdone: () => Promise<void>;
		onpendingchange: (count: number) => void;
		onback: () => void;
		oncontinue: () => void;
	}

	let {
		session,
		sources,
		ocrAvailable,
		staged,
		selectedOwner,
		defaultCurrency,
		committedCount,
		manualAdded,
		onselectowner,
		onrefresh,
		oncommitted,
		onmanualdone,
		onpendingchange,
		onback,
		oncontinue
	}: Props = $props();

	const token = $derived(session.token);
	const canImport = $derived(!session.read_only && session.typing.length > 0 && staged !== null);
	const canType = $derived(!session.read_only && session.typing.length > 0);
	const activeOwner = $derived(staged?.owner ?? selectedOwner ?? session.typing[0] ?? null);
	const ownerOptions = $derived(session.typing.map((name) => ({ value: name, label: name })));
	const hasAnyData = $derived(session.has_data || committedCount > 0 || manualAdded);

	const rows = $derived(new Map((staged?.rows ?? []).map((row) => [row.id, row])));
	let chosen = $state<Record<string, GroupChoice>>({});
	let own = $state<Record<string, string>>({});
	$effect.pre(() => {
		const groups = staged?.groups ?? [];
		const rules = staged?.rules ?? false;
		const ids = rows;
		untrack(() => {
			chosen = fresh(groups, rules, chosen);
			own = Object.fromEntries(Object.entries(own).filter(([id]) => ids.has(id)));
		});
	});
	const pending = $derived(staged ? toSend(staged.groups, chosen, own, rows) : []);
	$effect(() => {
		onpendingchange(pending.length);
	});

	const readiness = $derived(staged ? evaluateReadiness(staged.files, staged.rows, pending) : []);
	const committableIds = $derived(
		readiness.filter((item) => item.committable).map((item) => item.id)
	);
	const readyIds = $derived(readiness.filter((item) => item.ready).map((item) => item.id));

	let trackedOwner = '';
	let prevCommittable = new Set<number>();
	let selected = $state<number[]>([]);
	$effect.pre(() => {
		const who = staged?.owner ?? '';
		const files = staged?.files ?? [];
		const committable = committableIds;
		untrack(() => {
			const reset = who !== trackedOwner;
			selected = syncSelection(selected, files, committable, prevCommittable, reset);
			trackedOwner = who;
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

	let typingOpen = $state(false);
	let typingBusy = $state(false);
	let manualButtonRef = $state<HTMLButtonElement | null>(null);
	const today = $derived(todayIso());

	type Step2Confirm =
		| { kind: 'remove-file'; file: StagedFile; message: string }
		| { kind: 'discard-many'; mode: 'selected' | 'all'; targets: StagedFile[]; message: string }
		| { kind: 'switch-owner'; nextOwner: string };

	let confirmModal = $state<Step2Confirm | null>(null);

	function clearOffers() {
		offers = [];
		unoffered = null;
		adding = null;
		added = {};
		offerErrors = {};
	}

	const ownerKey = $derived(staged?.owner ?? '');
	$effect.pre(() => {
		void ownerKey;
		untrack(() => {
			answer = null;
			lookupFailed = false;
			resolveError = null;
			problems = [];
			confirmError = null;
			clearOffers();
		});
	});

	function requestOwnerChange(nextOwner: string) {
		if (!nextOwner || nextOwner === activeOwner) return;
		if (pending.length > 0) {
			confirmError = null;
			confirmModal = { kind: 'switch-owner', nextOwner };
			return;
		}
		void onselectowner(nextOwner);
	}

	function toggleFile(id: number) {
		selected = selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id];
	}

	function toggleAll() {
		if (!staged) return;
		selected = toggleAllSelection(selected, staged.files);
	}

	async function upload(files: File[]) {
		if (!staged) return;
		uploading = true;
		lookupFailed = false;
		resolveError = null;
		clearOffers();
		try {
			answer = (await uploadStatements(staged.owner, files, token)).sent;
			await onrefresh();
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
			await onrefresh();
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
				await onrefresh();
				return;
			}
			answer = done.sent;
			lookupFailed = false;
			await onrefresh();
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
		if (!staged) return;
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
		if (modal.kind === 'switch-owner') {
			const nextOwner = modal.nextOwner;
			confirmModal = null;
			confirmError = null;
			own = {};
			chosen = {};
			await onselectowner(nextOwner);
			return;
		}
		if (!staged) return;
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
				await onrefresh();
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
			await onrefresh();
		} finally {
			removing = null;
		}
	}

	async function save(mode: 'save' | 'commit-selected' | 'commit-ready') {
		if (!staged) return;
		const commit = mode !== 'save';
		const fileIds =
			mode === 'commit-selected' ? selected : mode === 'commit-ready' ? readyIds : undefined;
		const allowUncategorized = mode === 'commit-selected' && selectedUncategorized > 0;
		saving = mode;
		problems = [];
		clearOffers();
		const payload: Record<string, unknown> = { owner: staged.owner, choices: pending, commit };
		if (fileIds !== undefined) payload.file_ids = fileIds;
		if (allowUncategorized) payload.allow_uncategorized = true;
		try {
			const done = await saveOrCommitStaged(payload, token);
			if (done.ok) {
				own = {};
				chosen = {};
				offers = done.sent.suggestions ?? [];
				unoffered = done.sent.unoffered ?? null;
				if (done.sent.committed) {
					answer = null;
					oncommitted(done.sent.committed);
				}
			} else {
				problems = done.sent.errors ?? [];
			}
			await onrefresh();
		} finally {
			saving = null;
		}
	}

	async function addRule(offer: RuleSuggestion) {
		if (!staged) return;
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
		await onrefresh();
		return null;
	}

	async function handleManualDone() {
		typingOpen = false;
		await onmanualdone();
	}

	const confirmationText = $derived.by(() => {
		if (committedCount > 0) {
			return committedCount === 1
				? t('welcome.dataReadyOne')
				: t('welcome.dataReadyMany', { count: committedCount });
		}
		if (manualAdded) return t('welcome.dataReadyManual');
		if (session.has_data) return t('welcome.dataReadyExisting');
		return null;
	});

	const accountsHref = $derived(
		resolve('/accounts') + (activeOwner ? `?owner=${encodeURIComponent(activeOwner)}` : '')
	);
</script>

<div class="flex flex-col gap-5">
	{#if confirmationText}
		<Notice tone="gain" icon={CircleCheck}>{confirmationText}</Notice>
	{/if}

	<Panel title={t('welcome.dataTitle')} note={t('welcome.dataNote')}>
		{#if session.read_only}
			<p class="text-small text-ink-secondary">{t('welcome.dataReadOnlyHint')}</p>
		{:else if !canImport}
			<p class="text-small text-ink-secondary">{t('welcome.dataNoConfigHint')}</p>
		{:else if staged}
			<div class="flex flex-col gap-4">
				{#if session.typing.length > 1}
					<div class="flex flex-wrap items-center justify-between gap-2">
						<span class="text-small font-medium text-ink-secondary">
							{t('welcome.ownerLabel')}
						</span>
						{#if session.typing.length <= 4}
							<Segmented
								label={t('welcome.ownerLabel')}
								value={staged.owner}
								options={ownerOptions}
								onchange={requestOwnerChange}
							/>
						{:else}
							<select
								value={staged.owner}
								aria-label={t('welcome.ownerLabel')}
								onchange={(event) => requestOwnerChange(event.currentTarget.value)}
								class={controlClass()}
							>
								{#each session.typing as name (name)}
									<option value={name}>{name}</option>
								{/each}
							</select>
						{/if}
					</div>
				{/if}

				{#if offers.length || unoffered}
					<RuleOffers {offers} {unoffered} {adding} {added} errors={offerErrors} onadd={addRule} />
				{/if}

				<DropZone
					owner={staged.owners.length > 1 ? staged.owner : null}
					busy={uploading}
					compact={staged.files.length > 0}
					onfiles={upload}
				/>

				{#if canType}
					<div class="flex flex-wrap items-center justify-center">
						<Button
							bind:ref={manualButtonRef}
							variant="secondary"
							onclick={() => (typingOpen = true)}
						>
							<PenLine class="size-4" aria-hidden="true" />
							{t('welcome.orRecordBalance')}
						</Button>
					</div>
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

				{#if staged.files.length > 0}
					<div
						class="grid grid-cols-[minmax(0,1fr)] items-start gap-5 border-t border-line pt-5 lg:grid-cols-[minmax(0,1fr)_22rem]"
					>
						<div class="space-y-5">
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
									<h3 class="inline text-title font-medium text-ink">
										{t('import.everyStagedRow')}
									</h3>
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

						<div class="space-y-5">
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
						</div>
					</div>
				{/if}
			</div>
		{/if}
	</Panel>

	<SupportedSources {sources} {ocrAvailable} defaultOpen={true} {accountsHref} />

	<div class="flex flex-wrap items-center justify-between gap-3 pt-1">
		<Button variant="secondary" onclick={onback}>
			<ArrowLeft class="size-4" aria-hidden="true" />
			{t('welcome.back')}
		</Button>
		<Button variant={hasAnyData ? 'primary' : 'secondary'} onclick={oncontinue}>
			{hasAnyData ? t('welcome.continue') : t('welcome.skipForNow')}
			<ArrowRight class="size-4" aria-hidden="true" />
		</Button>
	</div>
</div>

{#if canType}
	<Dialog
		bind:open={typingOpen}
		title={t('typed.title')}
		description={t('typed.note')}
		dismissible={!typingBusy}
		returnFocus={() => manualButtonRef}
	>
		<TypedFigure
			owners={session.typing}
			owner={activeOwner}
			accounts={[]}
			currencies={session.currencies}
			{defaultCurrency}
			{today}
			{token}
			showRemove={false}
			ondone={handleManualDone}
			onbusy={(state) => (typingBusy = state)}
		/>
	</Dialog>
{/if}

<ConfirmDialog
	open={confirmModal !== null}
	title={confirmModal?.kind === 'switch-owner'
		? t('welcome.switchOwnerTitle')
		: t('import.confirmDiscardTitle')}
	message={confirmModal?.kind === 'switch-owner'
		? t('welcome.switchOwnerMessage', { owner: staged?.owner ?? '' })
		: (confirmModal?.message ?? '')}
	confirmLabel={confirmModal?.kind === 'switch-owner'
		? t('welcome.switchOwnerConfirm')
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
