<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import { tick } from 'svelte';
	import { invalidate, invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import CategorySelect from '#lib/import/CategorySelect.svelte';
	import CategoryRow from '#lib/settings/CategoryRow.svelte';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import {
		NEW_GROUP_OPTION,
		OWN_GROUP_OPTION,
		buildCategoryEditPayload,
		categoryDialogMeta,
		categoryKey,
		editableSections,
		groupDialogMeta,
		groupMergeChoices,
		groupMergeConfirmMessage,
		initialEditGroup,
		isCategoryEditValid,
		isEditableGroup,
		mergeConfirmMessage,
		mergeInto,
		mergeable,
		otherExpenseGroups,
		removeBlockReason,
		renamable,
		reorderableCategories,
		resolveGroupInput,
		sections,
		unmatchedOptions,
		type Section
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
	const groupedSections = $derived(sections(listed.categories));
	const editableGroupKeys = $derived(
		editableSections(groupedSections, listed.system_groups).map((section) => section.key)
	);

	let selectedUnmatched = $state('');
	let savingUnmatched = $state(false);
	let unmatchedProblem = $state<string | null>(null);
	let reordering = $state(false);
	let reorderProblem = $state<string | null>(null);

	$effect(() => {
		selectedUnmatched = listed.unmatched ?? '';
	});

	// Dialog state (at most one active dialog at a time — never stacked portals).
	type CategoryModal =
		| { kind: 'add' }
		| { kind: 'edit'; category: ListedCategory }
		| { kind: 'confirm-merge'; category: ListedCategory; target: string }
		| { kind: 'confirm-remove'; category: ListedCategory }
		| { kind: 'edit-group'; group: string; count: number }
		| { kind: 'confirm-merge-group'; group: string; count: number; target: string };

	let modal = $state<CategoryModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let addButtonRef = $state<HTMLButtonElement | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);

	// Form drafts
	let addName = $state('');
	let addSide = $state<ListedCategory['side']>('expenses');
	let addGroup = $state(OWN_GROUP_OPTION);
	let addNewGroup = $state('');

	let editName = $state('');
	let editGroup = $state(OWN_GROUP_OPTION);
	let editNewGroup = $state('');
	let mergeTarget = $state('');

	let editGroupName = $state('');
	let mergeGroupTarget = $state('');

	const returnFocus = () => (triggerRef?.isConnected ? triggerRef : addButtonRef);

	const addValid = $derived(
		Boolean(addName.trim()) &&
			(addSide !== 'expenses' || addGroup !== NEW_GROUP_OPTION || Boolean(addNewGroup.trim()))
	);

	const editCanRename = $derived(
		modal?.kind === 'edit' ? renamable(modal.category, listed.unmatched) : false
	);
	const editCanMerge = $derived(
		modal?.kind === 'edit' ? mergeable(modal.category, listed.unmatched) : false
	);
	const editGroups = $derived(
		modal?.kind === 'edit' ? otherExpenseGroups(listed.groups, modal.category) : []
	);
	const mergeChoices = $derived(
		modal?.kind === 'edit' && editCanMerge ? mergeInto(listed.categories, modal.category) : []
	);
	const editRemoveBlock = $derived(
		modal?.kind === 'edit' ? removeBlockReason(modal.category, listed.unmatched) : null
	);
	const editValid = $derived(
		modal?.kind === 'edit'
			? isCategoryEditValid(
					modal.category,
					{ name: editName, group: editGroup, newGroup: editNewGroup },
					listed.unmatched
				)
			: false
	);

	const editGroupValid = $derived(
		modal?.kind === 'edit-group' ? Boolean(editGroupName.trim()) : false
	);
	const editGroupMergeChoices = $derived(
		modal?.kind === 'edit-group' ? groupMergeChoices(listed.groups, modal.group) : []
	);

	function openAdd() {
		if (reordering || busy) return;
		triggerRef = addButtonRef;
		addName = '';
		addSide = 'expenses';
		addGroup = OWN_GROUP_OPTION;
		addNewGroup = '';
		problem = null;
		reorderProblem = null;
		modal = { kind: 'add' };
	}

	function openAddForSection(section: Section, trigger: HTMLElement | null) {
		if (reordering || busy) return;
		triggerRef = trigger;
		addName = '';
		addSide = section.side;
		addGroup = section.isGroup ? section.heading : OWN_GROUP_OPTION;
		addNewGroup = '';
		problem = null;
		reorderProblem = null;
		modal = { kind: 'add' };
	}

	function openEdit(category: ListedCategory, trigger: HTMLElement | null) {
		if (reordering || busy) return;
		triggerRef = trigger;
		editName = category.name;
		editGroup = initialEditGroup(category);
		editNewGroup = '';
		mergeTarget = '';
		problem = null;
		reorderProblem = null;
		modal = { kind: 'edit', category };
	}

	function openEditGroup(section: Section, trigger: HTMLElement | null) {
		if (reordering || busy) return;
		triggerRef = trigger;
		editGroupName = section.heading;
		mergeGroupTarget = '';
		problem = null;
		reorderProblem = null;
		modal = { kind: 'edit-group', group: section.heading, count: section.categories.length };
	}

	function restoreMoveFocus(attr: 'data-group-key' | 'data-category-key', id: string, by: -1 | 1) {
		const preferred = by === -1 ? 'up' : 'down';
		const fallback = by === -1 ? 'down' : 'up';
		const escaped = CSS.escape(id);
		const nextBtn =
			document.querySelector<HTMLButtonElement>(
				`button[${attr}="${escaped}"][data-move="${preferred}"]:not(:disabled)`
			) ??
			document.querySelector<HTMLButtonElement>(
				`button[${attr}="${escaped}"][data-move="${fallback}"]:not(:disabled)`
			);
		nextBtn?.focus();
	}

	async function moveGroup(section: Section, by: -1 | 1, trigger: HTMLButtonElement | null) {
		if (!listed.editable || reordering || busy) return;
		const wasFocused = trigger !== null && document.activeElement === trigger;
		reordering = true;
		reorderProblem = null;
		try {
			const done = await send(
				'/api/settings/categories/groups/reorder',
				{ name: section.heading, by },
				token
			);
			if (!done.ok) {
				reorderProblem = errorMessage(done);
				return;
			}
			await invalidate('api:settings:categories');
			if (wasFocused) {
				await tick();
				restoreMoveFocus('data-group-key', section.key, by);
			}
		} finally {
			reordering = false;
		}
	}

	async function moveCategory(
		category: ListedCategory,
		by: -1 | 1,
		trigger: HTMLButtonElement | null
	) {
		if (!listed.editable || reordering || busy) return;
		const wasFocused = trigger !== null && document.activeElement === trigger;
		const key = categoryKey(category);
		reordering = true;
		reorderProblem = null;
		try {
			const done = await send(
				'/api/settings/categories/reorder',
				{ name: category.name, side: category.side, by },
				token
			);
			if (!done.ok) {
				reorderProblem = errorMessage(done);
				return;
			}
			await invalidate('api:settings:categories');
			if (wasFocused) {
				await tick();
				restoreMoveFocus('data-category-key', key, by);
			}
		} finally {
			reordering = false;
		}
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
		if (!addValid || busy) return;
		const group = addSide === 'expenses' ? resolveGroupInput(addGroup, addNewGroup, '') : '';
		if (group === null) return;
		await runChange('categories/add', {
			name: addName,
			side: addSide,
			group
		});
	}

	async function submitEdit(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'edit' || busy || !editValid) return;
		const payload = buildCategoryEditPayload(
			modal.category,
			{ name: editName, group: editGroup, newGroup: editNewGroup },
			listed.unmatched
		);
		if (payload === null) {
			closeModal();
			return;
		}
		await runChange('categories/edit', payload);
	}

	async function submitRenameGroup(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'edit-group' || busy || !editGroupValid) return;
		const nextName = editGroupName.trim();
		if (nextName === modal.group) {
			closeModal();
			return;
		}
		await runChange('categories/groups/rename', { name: modal.group, to: nextName });
	}

	function continueMerge(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'edit' || !mergeTarget || busy) return;
		problem = null;
		modal = { kind: 'confirm-merge', category: modal.category, target: mergeTarget };
	}

	function continueMergeGroup(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'edit-group' || !mergeGroupTarget || busy) return;
		problem = null;
		modal = {
			kind: 'confirm-merge-group',
			group: modal.group,
			count: modal.count,
			target: mergeGroupTarget
		};
	}

	function continueRemove() {
		if (modal?.kind !== 'edit' || editRemoveBlock !== null || busy) return;
		problem = null;
		modal = { kind: 'confirm-remove', category: modal.category };
	}

	async function confirmMerge() {
		if (modal?.kind !== 'confirm-merge' || busy) return;
		await runChange('categories/merge', { name: modal.category.name, into: modal.target });
	}

	async function confirmMergeGroup() {
		if (modal?.kind !== 'confirm-merge-group' || busy) return;
		await runChange('categories/groups/merge', { name: modal.group, into: modal.target });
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
				clearable
				selectEmptyOnUnset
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
		{#if reorderProblem}
			<p class="mb-3 text-small text-loss" role="alert">{reorderProblem}</p>
		{/if}

		<div class="flex flex-col gap-4">
			{#each groupedSections as section (section.key)}
				{@const canEditGroup = listed.editable && isEditableGroup(section, listed.system_groups)}
				{@const groupIdx = editableGroupKeys.indexOf(section.key)}
				{@const movableCategories = reorderableCategories(section)}
				<section>
					<div class="group/section mb-1.5 flex items-center justify-between gap-2">
						<h3 class="min-w-0 truncate text-caption font-medium text-ink-secondary">
							{section.heading}
						</h3>
						{#if listed.editable}
							<div class="flex shrink-0 items-center gap-0.5">
								{#if canEditGroup}
									<Button
										variant="ghost"
										size="icon"
										data-group-key={section.key}
										data-move="up"
										aria-label={t('settings.moveGroupUpAria', { name: section.heading })}
										title={t('settings.moveUpTitle')}
										disabled={groupIdx <= 0}
										aria-busy={reordering || undefined}
										class="transition-[color,background-color,opacity] motion-reduce:transition-none enabled:md:opacity-65 enabled:md:group-focus-within/section:opacity-100 enabled:md:group-hover/section:opacity-100 disabled:md:opacity-25 disabled:md:group-focus-within/section:opacity-45 disabled:md:group-hover/section:opacity-45"
										onclick={(event) => void moveGroup(section, -1, event.currentTarget)}
									>
										<ArrowUp class="size-4" aria-hidden="true" />
									</Button>
									<Button
										variant="ghost"
										size="icon"
										data-group-key={section.key}
										data-move="down"
										aria-label={t('settings.moveGroupDownAria', { name: section.heading })}
										title={t('settings.moveDownTitle')}
										disabled={groupIdx === -1 || groupIdx === editableGroupKeys.length - 1}
										aria-busy={reordering || undefined}
										class="transition-[color,background-color,opacity] motion-reduce:transition-none enabled:md:opacity-65 enabled:md:group-focus-within/section:opacity-100 enabled:md:group-hover/section:opacity-100 disabled:md:opacity-25 disabled:md:group-focus-within/section:opacity-45 disabled:md:group-hover/section:opacity-45"
										onclick={(event) => void moveGroup(section, 1, event.currentTarget)}
									>
										<ArrowDown class="size-4" aria-hidden="true" />
									</Button>
									<Button
										variant="ghost"
										size="icon"
										aria-label={t('settings.editGroupAria', { name: section.heading })}
										title={t('settings.editGroupTitle')}
										aria-busy={reordering || undefined}
										onclick={(event) => openEditGroup(section, event.currentTarget)}
									>
										<Pencil class="size-4" aria-hidden="true" />
									</Button>
								{/if}
								<Button
									variant="ghost"
									size="icon"
									aria-label={t('settings.quickAddCategoryAria', {
										section: section.heading
									})}
									title={t('settings.addCategoryButton')}
									aria-busy={reordering || undefined}
									onclick={(event) => openAddForSection(section, event.currentTarget)}
								>
									<Plus class="size-4" aria-hidden="true" />
								</Button>
							</div>
						{/if}
					</div>
					<SettingsList>
						{#each section.categories as category (categoryKey(category))}
							{@const catKey = categoryKey(category)}
							{@const catIdx = movableCategories.findIndex((item) => categoryKey(item) === catKey)}
							<CategoryRow
								{category}
								unmatched={listed.unmatched}
								editable={listed.editable}
								first={catIdx <= 0}
								last={catIdx === -1 || catIdx === movableCategories.length - 1}
								moving={reordering}
								onmove={(by, el) => void moveCategory(category, by, el)}
								onedit={(el) => openEdit(category, el)}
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
						<option value={OWN_GROUP_OPTION}>{t('import.ownGroupOption')}</option>
						{#each listed.groups as each (each)}
							<option value={each}>{each}</option>
						{/each}
						<option value={NEW_GROUP_OPTION}>{t('settings.newGroupOption')}</option>
					</select>
				</Field>
				{#if addGroup === NEW_GROUP_OPTION}
					<Field label={t('settings.newGroupNameLabel')}>
						<input
							bind:value={addNewGroup}
							required
							maxlength="60"
							placeholder={t('settings.newGroupPlaceholder')}
							disabled={busy}
							class={controlClass({ className: 'w-full' })}
						/>
					</Field>
				{/if}
			{/if}
			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}
			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !addValid}>
					{busy ? t('import.adding') : t('import.addCategoryButton')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'edit'}
	title={t('settings.editCategoryTitle')}
	description={modal?.kind === 'edit' ? categoryDialogMeta(modal.category) : undefined}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'edit'}
		<form onsubmit={submitEdit} class="flex flex-col gap-4">
			<Field
				label={t('import.categoryNameLabel')}
				hint={!editCanRename ? t('settings.unmatchedRenameHint') : undefined}
			>
				<input
					bind:value={editName}
					required
					maxlength="60"
					disabled={busy || !editCanRename}
					class={controlClass({ className: 'w-full' })}
				/>
			</Field>
			{#if modal.category.side === 'expenses'}
				<Field label={t('import.categoryGroupLabel')}>
					<select
						bind:value={editGroup}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value={OWN_GROUP_OPTION}>{t('settings.ownGroup')}</option>
						{#each editGroups as group (group)}
							<option value={group}>{group}</option>
						{/each}
						<option value={NEW_GROUP_OPTION}>{t('settings.newGroupOption')}</option>
					</select>
				</Field>
				{#if editGroup === NEW_GROUP_OPTION}
					<Field label={t('settings.newGroupNameLabel')}>
						<input
							bind:value={editNewGroup}
							required
							maxlength="60"
							placeholder={t('settings.newGroupPlaceholder')}
							disabled={busy}
							class={controlClass({ className: 'w-full' })}
						/>
					</Field>
				{/if}
			{/if}
			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}
			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !editValid}>
					{busy ? t('settings.saving') : t('settings.save')}
				</Button>
			</div>
		</form>

		<div class="mt-5 flex flex-col gap-5 border-t border-line pt-5">
			{#if editCanMerge && mergeChoices.length > 0}
				<form onsubmit={continueMerge} class="flex flex-col gap-2">
					<label
						for="edit-category-merge-target"
						class="text-caption font-medium text-ink-secondary"
					>
						{t('settings.mergeCategorySectionTitle')}
					</label>
					<div class="flex flex-col gap-2 sm:flex-row sm:items-center">
						<CategorySelect
							id="edit-category-merge-target"
							bind:value={mergeTarget}
							leaves={mergeChoices}
							label={t('settings.categoryMergeTargetLabel')}
							disabled={busy}
							class="w-full sm:flex-1"
						/>
						<Button type="submit" variant="secondary" disabled={busy || !mergeTarget}>
							{t('settings.merge')}
						</Button>
					</div>
				</form>
			{/if}

			<div class="flex flex-wrap items-center justify-between gap-2">
				<div class="min-w-0 flex-1">
					<p class="text-caption font-medium text-ink-secondary">
						{t('settings.removeCategorySectionTitle')}
					</p>
					<p class="mt-0.5 text-caption text-ink-muted">
						{editRemoveBlock ?? t('settings.removeCategoryHint')}
					</p>
				</div>
				<Button
					variant="danger"
					disabled={busy || editRemoveBlock !== null}
					onclick={continueRemove}
				>
					{t('accounts.remove')}
				</Button>
			</div>
		</div>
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

<Dialog
	open={modal?.kind === 'edit-group'}
	title={t('settings.editGroupTitle')}
	description={modal?.kind === 'edit-group' ? groupDialogMeta(modal.count) : undefined}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'edit-group'}
		<form onsubmit={submitRenameGroup} class="flex flex-col gap-4">
			<Field label={t('settings.groupNameLabel')}>
				<input
					bind:value={editGroupName}
					required
					maxlength="60"
					disabled={busy}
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
				<Button type="submit" variant="primary" disabled={busy || !editGroupValid}>
					{busy ? t('settings.saving') : t('settings.save')}
				</Button>
			</div>
		</form>

		<div class="mt-5 flex flex-col gap-4 border-t border-line pt-5">
			{#if editGroupMergeChoices.length > 0}
				<form onsubmit={continueMergeGroup} class="flex flex-col gap-2">
					<label for="edit-group-merge-target" class="text-caption font-medium text-ink-secondary">
						{t('settings.mergeGroupSectionTitle')}
					</label>
					<div class="flex flex-col gap-2 sm:flex-row sm:items-center">
						<select
							id="edit-group-merge-target"
							bind:value={mergeGroupTarget}
							disabled={busy}
							class={controlClass({ className: 'w-full sm:flex-1' })}
						>
							<option value="">{t('settings.chooseGroupPlaceholder')}</option>
							{#each editGroupMergeChoices as group (group)}
								<option value={group}>{group}</option>
							{/each}
						</select>
						<Button type="submit" variant="secondary" disabled={busy || !mergeGroupTarget}>
							{t('settings.merge')}
						</Button>
					</div>
				</form>
			{/if}

			<p class="text-caption text-ink-muted">
				{t('settings.groupAutoRemoveNote')}
			</p>
		</div>
	{/if}
</Dialog>

<ConfirmDialog
	open={modal?.kind === 'confirm-merge-group'}
	title={modal?.kind === 'confirm-merge-group'
		? t('settings.confirmMergeGroupTitle', { name: modal.group })
		: ''}
	message={modal?.kind === 'confirm-merge-group'
		? groupMergeConfirmMessage(modal.group, modal.count, modal.target)
		: ''}
	confirmLabel={t('settings.merge')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmMergeGroup}
	oncancel={closeModal}
/>
