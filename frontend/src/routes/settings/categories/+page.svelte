<script lang="ts">
	import Plus from '@lucide/svelte/icons/plus';
	import { tick } from 'svelte';
	import { invalidate, invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import CategorySelect from '#lib/import/CategorySelect.svelte';
	import CategoryRow from '#lib/settings/CategoryRow.svelte';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import {
		categoryKey,
		mergeConfirmMessage,
		mergeInto,
		sections,
		unmatchedOptions
	} from '#lib/settings/categories.js';
	import type { ListedCategory } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const token = $derived(data.session.token);
	const listed = $derived(data.categories);
	const fallbackChoices = $derived(unmatchedOptions(listed.categories));

	let selectedUnmatched = $state('');
	let savingUnmatched = $state(false);
	let unmatchedProblem = $state<string | null>(null);

	$effect(() => {
		selectedUnmatched = listed.unmatched ?? '';
	});

	// Dialog state (at most one active dialog at a time — never stacked portals).
	type CategoryModal =
		| { kind: 'add' }
		| { kind: 'rename'; category: ListedCategory }
		| { kind: 'move'; category: ListedCategory }
		| { kind: 'merge'; category: ListedCategory }
		| { kind: 'confirm-merge'; category: ListedCategory; target: string }
		| { kind: 'confirm-remove'; category: ListedCategory };

	let modal = $state<CategoryModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let addButtonRef = $state<HTMLButtonElement | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);

	// Form drafts
	let addName = $state('');
	let addSide = $state<ListedCategory['side']>('expenses');
	let addGroup = $state('');
	let renameTo = $state('');
	let moveUnder = $state('');
	let mergeTarget = $state('');

	const returnFocus = () => triggerRef;

	const moveGroups = $derived.by(() => {
		if (modal?.kind !== 'move') return [];
		const parent = modal.category.parent;
		return listed.groups.filter((group) => group !== parent);
	});
	const mergeChoices = $derived(
		modal?.kind === 'merge' ? mergeInto(listed.categories, modal.category) : []
	);

	function openAdd() {
		triggerRef = addButtonRef;
		addName = '';
		addSide = 'expenses';
		addGroup = '';
		problem = null;
		modal = { kind: 'add' };
	}

	function openRename(category: ListedCategory, trigger: HTMLElement | null) {
		triggerRef = trigger;
		renameTo = category.name;
		problem = null;
		modal = { kind: 'rename', category };
	}

	function openMove(category: ListedCategory, trigger: HTMLElement | null) {
		triggerRef = trigger;
		moveUnder = '';
		problem = null;
		modal = { kind: 'move', category };
	}

	function openMerge(category: ListedCategory, trigger: HTMLElement | null) {
		triggerRef = trigger;
		mergeTarget = '';
		problem = null;
		modal = { kind: 'merge', category };
	}

	function openRemove(category: ListedCategory, trigger: HTMLElement | null) {
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-remove', category };
	}

	function closeModal() {
		if (busy) return;
		modal = null;
		problem = null;
	}

	async function updateUnmatched(next: string, fromClear = false) {
		if (!listed.unmatched_editable || savingUnmatched) {
			selectedUnmatched = listed.unmatched ?? '';
			return;
		}
		const wanted = next || null;
		if (wanted === listed.unmatched) return;
		savingUnmatched = true;
		unmatchedProblem = null;
		try {
			const done = await send('/api/settings/categories/unmatched', { unmatched: wanted }, token);
			if (!done.ok) {
				unmatchedProblem = errorMessage(done);
				selectedUnmatched = listed.unmatched ?? '';
				return;
			}
			await invalidateAll();
			if (fromClear) {
				await tick();
				document.getElementById('unmatched-category-select')?.focus();
			}
		} finally {
			savingUnmatched = false;
		}
	}

	async function runChange(path: string, body: unknown) {
		busy = true;
		problem = null;
		try {
			const done = await send(`/api/settings/${path}`, body, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			modal = null;
			await invalidate('api:settings:categories');
		} finally {
			busy = false;
		}
	}

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		if (!addName.trim() || busy) return;
		await runChange('categories/add', {
			name: addName,
			side: addSide,
			group: addSide === 'expenses' ? addGroup : ''
		});
	}

	async function submitRename(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'rename' || busy) return;
		if (renameTo.trim() === modal.category.name) {
			modal = null;
			return;
		}
		await runChange('categories/rename', { name: modal.category.name, to: renameTo });
	}

	async function submitMove(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'move' || !moveUnder || busy) return;
		await runChange('categories/move', { name: modal.category.name, under: moveUnder });
	}

	function continueMerge(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'merge' || !mergeTarget || busy) return;
		problem = null;
		modal = { kind: 'confirm-merge', category: modal.category, target: mergeTarget };
	}

	async function confirmMerge() {
		if (modal?.kind !== 'confirm-merge' || busy) return;
		await runChange('categories/merge', { name: modal.category.name, into: modal.target });
	}

	async function confirmRemove() {
		if (modal?.kind !== 'confirm-remove' || busy) return;
		await runChange('categories/remove', { name: modal.category.name });
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionCategories') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.unmatchedTitle')} note={t('settings.unmatchedNote')}>
		<div class="flex flex-wrap items-center gap-2" aria-busy={savingUnmatched || undefined}>
			<CategorySelect
				id="unmatched-category-select"
				bind:value={selectedUnmatched}
				leaves={fallbackChoices}
				label={t('settings.unmatchedLabel')}
				placeholder={t('settings.unmatchedNoneOption')}
				disabled={!listed.unmatched_editable}
				onchange={(value) => void updateUnmatched(value)}
			/>
			{#if listed.unmatched_editable && listed.unmatched !== null}
				<Button
					variant="secondary"
					aria-busy={savingUnmatched || undefined}
					onclick={() => void updateUnmatched('', true)}
				>
					{t('settings.unmatchedClear')}
				</Button>
			{/if}
		</div>
		{#if unmatchedProblem}
			<p class="mt-2 text-small text-loss" role="alert">{unmatchedProblem}</p>
		{/if}
		{#if !listed.unmatched_editable}
			<p class="mt-4 text-caption text-ink-muted">
				{#if data.session.read_only}
					{t('settings.unmatchedReadOnlyHint')}
				{:else}
					{t('settings.unmatchedNoConfigHint')}
				{/if}
			</p>
		{/if}
	</Panel>

	<Panel title={t('settings.categoriesTitle')} note={t('settings.categoriesNote')}>
		{#snippet actions()}
			{#if listed.editable}
				<Button bind:ref={addButtonRef} variant="primary" onclick={openAdd}>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.addCategoryButton')}
				</Button>
			{/if}
		{/snippet}

		{#each listed.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		<div class="flex flex-col gap-4">
			{#each sections(listed.categories) as section (section.heading)}
				<section>
					<h3 class="mb-1.5 text-caption font-medium text-ink-secondary">{section.heading}</h3>
					<SettingsList>
						{#each section.categories as category (categoryKey(category))}
							<CategoryRow
								{category}
								canMerge={mergeInto(listed.categories, category).length > 0}
								unmatched={listed.unmatched}
								editable={listed.editable}
								onrename={(el) => openRename(category, el)}
								onmove={(el) => openMove(category, el)}
								onmerge={(el) => openMerge(category, el)}
								onremove={(el) => openRemove(category, el)}
							/>
						{/each}
					</SettingsList>
				</section>
			{/each}
		</div>

		{#if !listed.editable && !data.session.read_only}
			<p class="mt-4 text-caption text-ink-muted">{t('settings.categoriesNoConfigHint')}</p>
		{/if}
	</Panel>
</div>

<Dialog
	open={modal?.kind === 'add'}
	title={t('settings.addCategoryDialogTitle')}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'add'}
		<form onsubmit={submitAdd} class="flex flex-col gap-4">
			<Field label={t('import.categoryNameLabel')}>
				<input
					bind:value={addName}
					required
					maxlength="60"
					disabled={busy}
					class={controlClass({ className: 'w-full' })}
				/>
			</Field>
			<Field label={t('import.categoryTypeLabel')}>
				<select bind:value={addSide} disabled={busy} class={controlClass({ className: 'w-full' })}>
					<option value="expenses">{t('settings.sideExpenses')}</option>
					<option value="income">{t('settings.sideIncome')}</option>
					<option value="transfer">{t('settings.sideTransfer')}</option>
				</select>
			</Field>
			{#if addSide === 'expenses'}
				<Field label={t('import.categoryGroupLabel')}>
					<select
						bind:value={addGroup}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('import.ownGroupOption')}</option>
						{#each listed.groups as each (each)}
							<option value={each}>{each}</option>
						{/each}
					</select>
				</Field>
			{/if}
			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}
			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !addName.trim()}>
					{busy ? t('import.adding') : t('import.addCategoryButton')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'rename'}
	title={t('settings.renameCategoryTitle')}
	description={modal?.kind === 'rename' ? modal.category.name : undefined}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'rename'}
		<form onsubmit={submitRename} class="flex flex-col gap-4">
			<Field label={t('settings.categoryNewNameLabel')}>
				<input
					bind:value={renameTo}
					required
					maxlength="60"
					disabled={busy}
					aria-label={t('settings.newNameAria', { name: modal.category.name })}
					class={controlClass({ className: 'w-full' })}
				/>
			</Field>
			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}
			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !renameTo.trim()}>
					{busy ? t('settings.saving') : t('settings.rename')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'move'}
	title={t('settings.moveCategoryTitle')}
	description={modal?.kind === 'move'
		? t('settings.putUnder', { name: modal.category.name })
		: undefined}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'move'}
		<form onsubmit={submitMove} class="flex flex-col gap-4">
			<Field label={t('settings.categoryParentLabel')}>
				<select
					bind:value={moveUnder}
					disabled={busy}
					class={controlClass({ className: 'w-full' })}
				>
					<option value="">{t('settings.chooseGroup')}</option>
					{#if modal.category.parent !== modal.category.name}
						<option value={modal.category.name}>{t('settings.ownGroup')}</option>
					{/if}
					{#each moveGroups as group (group)}
						{#if group !== modal.category.name}
							<option value={group}>{group}</option>
						{/if}
					{/each}
				</select>
			</Field>
			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}
			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !moveUnder}>
					{busy ? t('settings.saving') : t('settings.move')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'merge'}
	title={t('settings.mergeCategoryTitle')}
	description={modal?.kind === 'merge'
		? t('settings.mergeInto', { name: modal.category.name })
		: undefined}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'merge'}
		<form onsubmit={continueMerge} class="flex flex-col gap-4">
			<Field label={t('settings.categoryMergeTargetLabel')}>
				<CategorySelect
					bind:value={mergeTarget}
					leaves={mergeChoices}
					label={t('settings.categoryMergeTargetLabel')}
					disabled={busy}
					class="w-full"
				/>
			</Field>
			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !mergeTarget}>
					{t('settings.mergeContinue')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<ConfirmDialog
	open={modal?.kind === 'confirm-merge'}
	title={modal?.kind === 'confirm-merge'
		? t('settings.confirmMergeTitle', { name: modal.category.name })
		: ''}
	message={modal?.kind === 'confirm-merge'
		? mergeConfirmMessage(modal.category.name, modal.category.rows, modal.target)
		: ''}
	confirmLabel={t('settings.merge')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmMerge}
	oncancel={closeModal}
/>

<ConfirmDialog
	open={modal?.kind === 'confirm-remove'}
	title={modal?.kind === 'confirm-remove'
		? t('settings.confirmRemoveCategoryTitle', { name: modal.category.name })
		: ''}
	message={modal?.kind === 'confirm-remove'
		? t('settings.confirmRemoveCategory', { name: modal.category.name })
		: ''}
	confirmLabel={t('accounts.remove')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmRemove}
	oncancel={closeModal}
/>
