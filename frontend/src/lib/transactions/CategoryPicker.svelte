<!--
@component
Searchable two-pane category picker (tree rail on desktop, single-column drill-down on mobile)
with optional inline category creation via `/api/settings/categories/add`.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Plus from '@lucide/svelte/icons/plus';
	import Search from '@lucide/svelte/icons/search';
	import X from '@lucide/svelte/icons/x';
	import { tick } from 'svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CategorySide, Headed } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';
	import {
		buildPickerTree,
		createCategory,
		findSelectionGroupId,
		groupIdFor,
		hasExactMatch,
		mergeExpenseGroups,
		mergeLeaves,
		pickInitialGroupId,
		searchPickerTree,
		type AddedCategory,
		type PickerGroup
	} from './categoryPicker.js';

	interface Props {
		id?: string;
		value: string;
		leaves: Headed[];
		groups?: string[];
		currentParent?: string | null;
		defaultSide?: 'expenses' | 'income';
		editable?: boolean;
		token?: string;
		disabled?: boolean;
		/** Changes whenever the parent dialog opens or switches rows, resetting transient state. */
		resetKey?: string | number | boolean;
		onchange?: (value: string) => void;
		oncategoryadded?: (name: string) => void | Promise<void>;
		class?: string;
	}

	let {
		id,
		value = $bindable(),
		leaves,
		groups,
		currentParent = null,
		defaultSide = 'expenses',
		editable = false,
		token = '',
		disabled = false,
		resetKey = '',
		onchange,
		oncategoryadded,
		class: className
	}: Props = $props();

	let optimisticAdded = $state<AddedCategory[]>([]);
	let searchQuery = $state('');
	let activeGroupId = $state<string | null>(null);
	let selectedGroupHint = $state<string | null>(null);
	let mobilePane = $state<'groups' | 'leaves'>('groups');

	// Inline category creation state (never a nested <form> or nested <Dialog>).
	let creating = $state(false);
	let createName = $state('');
	let createSide = $state<CategorySide>('expenses');
	let createGroup = $state('');
	let createSaving = $state(false);
	let createError = $state<string | null>(null);

	let searchInputRef = $state<HTMLInputElement | null>(null);
	let createInputRef = $state<HTMLInputElement | null>(null);
	let lastResetKey = $state<string | number | boolean | undefined>(undefined);

	$effect(() => {
		if (resetKey !== lastResetKey) {
			lastResetKey = resetKey;
			searchQuery = '';
			activeGroupId = null;
			selectedGroupHint = null;
			mobilePane = 'groups';
			creating = false;
			createName = '';
			createError = null;
			createSaving = false;
		}
	});

	const mergedLeaves = $derived(mergeLeaves(leaves, optimisticAdded));
	const expenseGroupOptions = $derived(mergeExpenseGroups(groups, leaves, optimisticAdded));
	const tree = $derived(
		buildPickerTree(mergedLeaves, {
			income: t('settings.sideIncome'),
			transfer: t('settings.sideTransfer')
		})
	);
	const initialGroupId = $derived(pickInitialGroupId(tree, value, currentParent, defaultSide));
	const resolvedGroupId = $derived(
		activeGroupId && tree.allGroups.some((g) => g.id === activeGroupId)
			? activeGroupId
			: initialGroupId
	);
	const activeGroup = $derived<PickerGroup | null>(
		tree.allGroups.find((g) => g.id === resolvedGroupId) ?? tree.allGroups[0] ?? null
	);
	const selectedGroupId = $derived(
		selectedGroupHint &&
			tree.allGroups.some((g) => g.id === selectedGroupHint && g.names.includes(value))
			? selectedGroupHint
			: findSelectionGroupId(tree, value, currentParent, defaultSide)
	);
	const trimmedQuery = $derived(searchQuery.trim());
	const isSearching = $derived(trimmedQuery.length > 0);
	const searchHits = $derived(isSearching ? searchPickerTree(tree, trimmedQuery) : []);
	const exactSearchMatch = $derived(hasExactMatch(searchHits, trimmedQuery));

	function focusIfFinePointer(el: HTMLElement | null) {
		if (!el) return;
		if (
			typeof window !== 'undefined' &&
			typeof window.matchMedia === 'function' &&
			window.matchMedia('(pointer: coarse)').matches
		) {
			return;
		}
		el.focus({ preventScroll: true });
	}

	function selectLeaf(name: string, groupId: string) {
		if (disabled) return;
		value = name;
		activeGroupId = groupId;
		selectedGroupHint = groupId;
		searchQuery = '';
		onchange?.(name);
	}

	function selectGroup(group: PickerGroup) {
		if (disabled) return;
		activeGroupId = group.id;
		mobilePane = 'leaves';
	}

	async function openCreate(prefill: { name: string; side: CategorySide; group: string }) {
		if (!editable || disabled) return;
		createName = prefill.name;
		createSide = prefill.side;
		createGroup = prefill.side === 'expenses' ? prefill.group : '';
		createError = null;
		creating = true;
		await tick();
		focusIfFinePointer(createInputRef);
	}

	function openCreateInActiveGroup() {
		const side = activeGroup?.side ?? defaultSide;
		const group = side === 'expenses' && activeGroup ? activeGroup.heading : '';
		void openCreate({ name: '', side, group });
	}

	function openCreateNewGroup() {
		void openCreate({ name: '', side: 'expenses', group: '' });
	}

	function openCreateFromSearch() {
		const side: CategorySide = defaultSide;
		const group =
			side === 'expenses' && activeGroup?.side === 'expenses' ? activeGroup.heading : '';
		void openCreate({ name: trimmedQuery, side, group });
	}

	async function cancelCreate() {
		if (createSaving) return;
		creating = false;
		createError = null;
		await tick();
		focusIfFinePointer(searchInputRef);
	}

	async function submitCreate() {
		if (!editable || disabled || createSaving) return;
		createSaving = true;
		createError = null;
		try {
			const result = await createCategory(
				{
					name: createName,
					side: createSide,
					group: createSide === 'expenses' ? createGroup : ''
				},
				token
			);
			if (!result.ok || !result.added) {
				createError = result.error ?? t('api.changeRefused');
				return;
			}
			const added = result.added;
			optimisticAdded = [...optimisticAdded, added];
			const targetHeading = added.side === 'expenses' ? added.group || added.name : added.side;
			const targetGroupId = groupIdFor(added.side, targetHeading);
			value = added.name;
			activeGroupId = targetGroupId;
			selectedGroupHint = targetGroupId;
			searchQuery = '';
			creating = false;
			mobilePane = 'leaves';
			onchange?.(added.name);
			void oncategoryadded?.(added.name);
		} finally {
			createSaving = false;
		}
	}

	function handleSearchKeydown(event: KeyboardEvent) {
		if (event.key === 'Enter') {
			event.preventDefault();
			if (searchHits.length > 0) {
				selectLeaf(searchHits[0].name, searchHits[0].groupId);
			} else if (editable && trimmedQuery) {
				openCreateFromSearch();
			}
			return;
		}
		if (event.key === 'Escape' && searchQuery) {
			event.preventDefault();
			event.stopPropagation();
			searchQuery = '';
		}
	}

	function handleCreateKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape') {
			event.preventDefault();
			event.stopPropagation();
			void cancelCreate();
		}
	}

	function handleCreateInputKeydown(event: KeyboardEvent) {
		if (event.key === 'Enter') {
			event.preventDefault();
			void submitCreate();
		}
	}
</script>

<div class={cn('space-y-2', className)}>
	<div class="relative">
		<Search
			class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted"
			aria-hidden="true"
		/>
		<input
			{id}
			bind:this={searchInputRef}
			bind:value={searchQuery}
			type="text"
			role="searchbox"
			autocomplete="off"
			spellcheck="false"
			disabled={disabled || creating}
			placeholder={t('transactions.pickerSearchPlaceholder')}
			aria-label={t('transactions.pickerSearchAria')}
			onkeydown={handleSearchKeydown}
			class={controlClass({ className: 'w-full pl-9 pr-11 sm:pr-8' })}
		/>
		{#if searchQuery && !creating}
			<button
				type="button"
				onclick={() => {
					searchQuery = '';
					focusIfFinePointer(searchInputRef);
				}}
				aria-label={t('transactions.pickerClearSearch')}
				class="absolute top-1/2 right-0 inline-flex size-11 -translate-y-1/2 items-center justify-center rounded-control text-ink-muted hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:right-0.5 sm:size-7"
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		{/if}
	</div>

	<div class="overflow-hidden rounded-control border border-line bg-panel">
		{#if creating}
			<!-- svelte-ignore a11y_no_static_element_interactions -->
			<div class="space-y-3 p-3.5" onkeydown={handleCreateKeydown}>
				<div class="flex items-center justify-between gap-2">
					<h3 class="text-small font-medium text-ink">{t('transactions.pickerCreateHeading')}</h3>
					<button
						type="button"
						onclick={() => void cancelCreate()}
						disabled={createSaving}
						aria-label={t('accounts.cancel')}
						class="-mr-1.5 inline-flex size-11 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink disabled:opacity-40 sm:mr-0 sm:size-7 dark:hover:bg-raised"
					>
						<X class="size-4" aria-hidden="true" />
					</button>
				</div>

				<div class="space-y-3">
					<label class="block space-y-1">
						<span class="block text-caption text-ink-secondary">
							{t('import.categoryNameLabel')}
						</span>
						<input
							bind:this={createInputRef}
							bind:value={createName}
							type="text"
							maxlength="60"
							disabled={createSaving}
							placeholder={t('transactions.pickerCreateNamePlaceholder')}
							onkeydown={handleCreateInputKeydown}
							class={controlClass({ invalid: Boolean(createError), className: 'w-full' })}
						/>
					</label>

					<div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
						<label class="block space-y-1">
							<span class="block text-caption text-ink-secondary">
								{t('import.categoryTypeLabel')}
							</span>
							<select
								bind:value={createSide}
								disabled={createSaving}
								class={controlClass({ className: 'w-full' })}
							>
								<option value="expenses">{t('settings.sideExpenses')}</option>
								<option value="income">{t('settings.sideIncome')}</option>
								<option value="transfer">{t('settings.sideTransfer')}</option>
							</select>
						</label>

						{#if createSide === 'expenses'}
							<label class="block space-y-1">
								<span class="block text-caption text-ink-secondary">
									{t('import.categoryGroupLabel')}
								</span>
								<select
									bind:value={createGroup}
									disabled={createSaving}
									class={controlClass({ className: 'w-full' })}
								>
									<option value="">{t('import.ownGroupOption')}</option>
									{#each expenseGroupOptions as each (each)}
										<option value={each}>{each}</option>
									{/each}
								</select>
							</label>
						{/if}
					</div>
				</div>

				{#if createError}
					<p class="text-small text-loss" role="alert">{createError}</p>
				{/if}

				<div class="flex justify-end gap-2 pt-0.5">
					<Button
						type="button"
						variant="ghost"
						onclick={() => void cancelCreate()}
						disabled={createSaving}
					>
						{t('accounts.cancel')}
					</Button>
					<Button
						type="button"
						variant="primary"
						onclick={() => void submitCreate()}
						disabled={createSaving || !createName.trim()}
					>
						{t(createSaving ? 'import.adding' : 'import.addCategoryButton')}
					</Button>
				</div>
			</div>
		{:else if isSearching}
			<div
				role="listbox"
				aria-label={t('transactions.pickerSearchResultsAria')}
				class="max-h-72 overflow-y-auto overscroll-contain p-1.5"
			>
				{#if searchHits.length === 0}
					<p class="px-2.5 py-6 text-center text-small text-ink-muted">
						{t('transactions.pickerNoMatches')}
					</p>
				{:else}
					<div class="space-y-0.5">
						{#each searchHits as hit (hit.key)}
							{@const isSelected = value === hit.name && selectedGroupId === hit.groupId}
							<button
								type="button"
								role="option"
								aria-selected={isSelected}
								{disabled}
								onclick={() => selectLeaf(hit.name, hit.groupId)}
								class={cn(
									'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-left transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8',
									isSelected
										? 'bg-brand-soft font-medium text-brand'
										: 'text-ink hover:bg-sunken dark:hover:bg-raised'
								)}
							>
								<span class="min-w-0 flex-1 truncate text-small">
									<span class={isSelected ? 'text-brand/80' : 'text-ink-muted'}>
										{hit.groupLabel}
									</span>
									<span class="mx-1.5 text-ink-muted" aria-hidden="true">›</span>
									<span class={isSelected ? 'font-medium text-brand' : 'font-medium text-ink'}>
										{hit.name}
									</span>
								</span>
								{#if isSelected}
									<Check class="size-4 shrink-0 text-brand" aria-hidden="true" />
								{/if}
							</button>
						{/each}
					</div>
				{/if}

				{#if editable && !exactSearchMatch}
					<div class={searchHits.length > 0 ? 'mt-1.5 border-t border-line pt-1.5' : ''}>
						<button
							type="button"
							{disabled}
							onclick={openCreateFromSearch}
							class="flex min-h-11 w-full items-center gap-2 rounded-control px-2.5 py-1.5 text-left text-small font-medium text-brand transition-colors hover:bg-brand-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8"
						>
							<Plus class="size-4 shrink-0" aria-hidden="true" />
							<span class="min-w-0 truncate">
								{t('transactions.pickerCreateQuery', { name: trimmedQuery })}
							</span>
						</button>
					</div>
				{/if}
			</div>
		{:else}
			<div
				class="sm:grid sm:h-72 sm:grid-cols-[minmax(11rem,13.5rem)_1fr] sm:divide-x sm:divide-line"
			>
				<!-- Left rail: Expenses groups, Income, Transfer -->
				<div
					role="navigation"
					aria-label={t('transactions.pickerGroupsAria')}
					class={cn(
						'max-h-72 flex-col overflow-y-auto overscroll-contain bg-sunken/40 p-1.5 sm:flex sm:h-full sm:max-h-none',
						mobilePane === 'leaves' ? 'hidden' : 'flex'
					)}
				>
					{#if tree.expenseGroups.length > 0 || editable}
						<p
							class="px-2.5 pt-1 pb-1 text-micro font-medium tracking-wider text-ink-muted uppercase"
						>
							{t('settings.sideExpenses')}
						</p>
						<div class="space-y-0.5">
							{#each tree.expenseGroups as group (group.id)}
								{@const isActive = activeGroup?.id === group.id}
								{@const hasSelected = selectedGroupId === group.id}
								<button
									type="button"
									{disabled}
									aria-current={isActive ? 'true' : undefined}
									onclick={() => selectGroup(group)}
									class={cn(
										'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-left text-small transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8',
										isActive
											? 'sm:bg-brand-soft sm:font-medium sm:text-brand'
											: 'text-ink hover:bg-sunken dark:hover:bg-raised'
									)}
								>
									<span class="flex min-w-0 flex-1 items-center gap-2">
										{#if hasSelected}
											<span class="size-1.5 shrink-0 rounded-full bg-brand" aria-hidden="true"
											></span>
										{/if}
										<span class="min-w-0 truncate">{group.label}</span>
									</span>
									<span class="flex shrink-0 items-center gap-1">
										<span
											class={cn(
												'text-micro tabular-nums',
												isActive ? 'sm:text-brand/80' : 'text-ink-muted'
											)}
										>
											{group.names.length}
										</span>
										<ChevronRight class="size-3.5 text-ink-muted sm:hidden" aria-hidden="true" />
									</span>
								</button>
							{/each}

							{#if editable}
								<button
									type="button"
									{disabled}
									onclick={openCreateNewGroup}
									class="flex min-h-11 w-full items-center gap-1.5 rounded-control px-2.5 py-1.5 text-left text-caption font-medium text-brand transition-colors hover:bg-brand-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8"
								>
									<Plus class="size-3.5 shrink-0" aria-hidden="true" />
									<span class="min-w-0 truncate">{t('transactions.pickerNewGroup')}</span>
								</button>
							{/if}
						</div>
					{/if}

					{#if tree.incomeGroup || tree.transferGroup}
						<div class="my-1.5 border-t border-line"></div>
						<div class="space-y-0.5">
							{#each [tree.incomeGroup, tree.transferGroup].filter( (g): g is PickerGroup => Boolean(g) ) as group (group.id)}
								{@const isActive = activeGroup?.id === group.id}
								{@const hasSelected = selectedGroupId === group.id}
								<button
									type="button"
									{disabled}
									aria-current={isActive ? 'true' : undefined}
									onclick={() => selectGroup(group)}
									class={cn(
										'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-left text-small transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8',
										isActive
											? 'sm:bg-brand-soft sm:font-medium sm:text-brand'
											: 'text-ink hover:bg-sunken dark:hover:bg-raised'
									)}
								>
									<span class="flex min-w-0 flex-1 items-center gap-2">
										{#if hasSelected}
											<span class="size-1.5 shrink-0 rounded-full bg-brand" aria-hidden="true"
											></span>
										{/if}
										<span class="min-w-0 truncate">{group.label}</span>
									</span>
									<span class="flex shrink-0 items-center gap-1">
										<span
											class={cn(
												'text-micro tabular-nums',
												isActive ? 'sm:text-brand/80' : 'text-ink-muted'
											)}
										>
											{group.names.length}
										</span>
										<ChevronRight class="size-3.5 text-ink-muted sm:hidden" aria-hidden="true" />
									</span>
								</button>
							{/each}
						</div>
					{/if}
				</div>

				<!-- Right pane: leaves for the active group/side -->
				<div
					class={cn(
						'max-h-72 flex-col sm:flex sm:h-full sm:max-h-none',
						mobilePane === 'groups' ? 'hidden' : 'flex'
					)}
				>
					{#if activeGroup}
						<div
							class="flex shrink-0 items-center gap-2 border-b border-line px-1.5 py-1 sm:hidden"
						>
							<button
								type="button"
								onclick={() => {
									mobilePane = 'groups';
								}}
								class="inline-flex min-h-11 shrink-0 items-center gap-1 rounded-control px-2 text-small font-medium text-brand hover:bg-brand-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
							>
								<ChevronLeft class="size-4 shrink-0" aria-hidden="true" />
								{t('transactions.pickerBackToGroups')}
							</button>
							<span
								class="min-w-0 flex-1 truncate pr-2 text-right text-caption font-medium text-ink-secondary"
							>
								{activeGroup.label}
							</span>
						</div>

						<div
							class="hidden shrink-0 items-center justify-between border-b border-line/70 px-3 py-1.5 sm:flex"
						>
							<span class="min-w-0 truncate text-caption font-medium text-ink-secondary">
								{activeGroup.label}
							</span>
							<span class="shrink-0 text-micro text-ink-muted tabular-nums">
								{activeGroup.names.length}
							</span>
						</div>

						<div
							role="listbox"
							aria-label={t('transactions.pickerLeavesAria', { group: activeGroup.label })}
							class="min-h-0 flex-1 space-y-0.5 overflow-y-auto overscroll-contain p-1.5"
						>
							{#each activeGroup.names as name (`${activeGroup.side}:${activeGroup.heading}:${name}`)}
								{@const isSelected = value === name && selectedGroupId === activeGroup.id}
								<button
									type="button"
									role="option"
									aria-selected={isSelected}
									{disabled}
									onclick={() => selectLeaf(name, activeGroup.id)}
									class={cn(
										'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-left text-small transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8',
										isSelected
											? 'bg-brand-soft font-medium text-brand'
											: 'text-ink hover:bg-sunken dark:hover:bg-raised'
									)}
								>
									<span class="min-w-0 truncate">{name}</span>
									{#if isSelected}
										<Check class="size-4 shrink-0 text-brand" aria-hidden="true" />
									{/if}
								</button>
							{/each}
						</div>

						{#if editable}
							<div class="shrink-0 border-t border-line/70 p-1.5">
								<button
									type="button"
									{disabled}
									onclick={openCreateInActiveGroup}
									class="flex min-h-11 w-full items-center gap-1.5 rounded-control px-2.5 py-1.5 text-left text-caption font-medium text-brand transition-colors hover:bg-brand-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8"
								>
									<Plus class="size-3.5 shrink-0" aria-hidden="true" />
									<span class="min-w-0 truncate">
										{activeGroup.side === 'expenses'
											? t('transactions.pickerNewInGroup', { group: activeGroup.label })
											: t('transactions.pickerNewCategory')}
									</span>
								</button>
							</div>
						{/if}
					{/if}
				</div>
			</div>
		{/if}
	</div>
</div>
