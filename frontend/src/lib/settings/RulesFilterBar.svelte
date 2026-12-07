<!--
@component
Search input and multi-facet filter bar for Settings → Rules: accent-insensitive client-side
search across pattern/category/account, searchable category popover, direction segmented control,
conditional rules-list filter, match summary, and clear/reorder-paused status strip.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Search from '@lucide/svelte/icons/search';
	import X from '@lucide/svelte/icons/x';
	import { Popover } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';
	import {
		fileTitle,
		filterCategoryOptions,
		isRuleFilterActive,
		rulesMatchSummary,
		type FileRules,
		type RuleCategoryOption,
		type RuleDirectionFilter,
		type RuleFilters
	} from './rules.js';

	interface Props {
		filters: RuleFilters;
		groups: readonly FileRules[];
		categories: readonly RuleCategoryOption[];
		shownCount: number;
		totalCount: number;
		editable: boolean;
		onclear: () => void;
		searchRef?: HTMLInputElement | null;
		clearRef?: HTMLButtonElement | null;
	}

	let {
		filters = $bindable(),
		groups,
		categories,
		shownCount,
		totalCount,
		editable,
		onclear,
		searchRef = $bindable(null),
		clearRef = $bindable(null)
	}: Props = $props();

	let categoryOpen = $state(false);
	let categoryQuery = $state('');
	let categorySearchRef = $state<HTMLInputElement | null>(null);

	const hasActiveFilter = $derived(isRuleFilterActive(filters));
	const filteredCategories = $derived(filterCategoryOptions(categories, categoryQuery));
	const directionOptions = $derived<{ value: RuleDirectionFilter; label: string }[]>([
		{ value: 'all', label: t('settings.rulesDirectionAll') },
		{ value: 'out', label: t('settings.rulesDirectionOut') },
		{ value: 'in', label: t('settings.rulesDirectionIn') },
		{ value: 'both', label: t('settings.rulesDirectionBoth') }
	]);

	$effect(() => {
		if (!categoryOpen) categoryQuery = '';
	});

	function isCoarsePointer(): boolean {
		return (
			typeof window !== 'undefined' &&
			typeof window.matchMedia === 'function' &&
			window.matchMedia('(pointer: coarse)').matches
		);
	}

	function focusIfFinePointer(el: HTMLElement | null) {
		if (!el || isCoarsePointer()) return;
		el.focus({ preventScroll: true });
	}

	function clearSearch() {
		filters = { ...filters, query: '' };
		focusIfFinePointer(searchRef);
	}

	function handleSearchKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape' && filters.query) {
			event.preventDefault();
			filters = { ...filters, query: '' };
		}
	}

	function handlePopoverOpenAutoFocus(event: Event) {
		event.preventDefault();
		focusIfFinePointer(categorySearchRef);
	}

	function pickCategory(name: string) {
		filters = { ...filters, category: name };
		categoryOpen = false;
	}

	function handleCategorySearchKeydown(event: KeyboardEvent) {
		if (event.key === 'Enter' && filteredCategories.length > 0) {
			event.preventDefault();
			pickCategory(filteredCategories[0].name);
			return;
		}
		if (event.key === 'Escape' && categoryQuery) {
			event.preventDefault();
			event.stopPropagation();
			categoryQuery = '';
		}
	}
</script>

<div class="mb-4 flex flex-col gap-2.5">
	<div class="relative">
		<Search
			class="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-muted"
			aria-hidden="true"
		/>
		<input
			bind:this={searchRef}
			type="text"
			role="searchbox"
			value={filters.query}
			oninput={(event) => (filters = { ...filters, query: event.currentTarget.value })}
			onkeydown={handleSearchKeydown}
			autocomplete="off"
			spellcheck="false"
			placeholder={t('settings.rulesSearchPlaceholder')}
			aria-label={t('settings.rulesSearchAria')}
			class={controlClass({ className: 'w-full pl-9 pr-11 motion-reduce:transition-none sm:pr-8' })}
		/>
		{#if filters.query}
			<button
				type="button"
				onclick={clearSearch}
				aria-label={t('settings.rulesClearSearchAria')}
				class="absolute top-1/2 right-0 inline-flex size-11 -translate-y-1/2 items-center justify-center rounded-control text-ink-muted transition-colors motion-reduce:transition-none hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:right-0.5 sm:size-7"
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		{/if}
	</div>

	<div
		role="group"
		aria-label={t('settings.rulesFiltersAria')}
		class="flex flex-wrap items-center gap-2"
	>
		<span
			class={cn(
				'inline-flex h-11 max-w-full items-center rounded-control border text-small transition-colors motion-reduce:transition-none sm:h-8',
				filters.category
					? 'border-brand/40 bg-brand-soft text-ink'
					: 'border-line bg-raised text-ink-secondary hover:border-line-strong hover:text-ink'
			)}
		>
			<Popover.Root bind:open={categoryOpen}>
				<Popover.Trigger
					class={cn(
						'inline-flex h-full min-w-0 items-center gap-1.5 rounded-control pl-2.5 text-small focus:outline-none focus-visible:ring-2 focus-visible:ring-focus',
						filters.category ? 'pr-1.5 text-ink' : 'pr-2.5 text-ink-secondary hover:text-ink'
					)}
				>
					{#if filters.category}
						<span class="sr-only">{t('transactions.chipCategory')}:</span>
						<span class="max-w-44 truncate font-medium">{filters.category}</span>
					{:else}
						<span class="truncate">{t('transactions.chipCategory')}</span>
						<ChevronDown class="size-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
					{/if}
				</Popover.Trigger>
				<Popover.Portal>
					<Popover.Content
						sideOffset={6}
						align="start"
						onOpenAutoFocus={handlePopoverOpenAutoFocus}
						class="z-50 flex w-[min(18rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-panel border border-line bg-raised shadow-float"
					>
						<div class="border-b border-line p-2">
							<div class="relative">
								<Search
									class="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-muted"
									aria-hidden="true"
								/>
								<input
									bind:this={categorySearchRef}
									bind:value={categoryQuery}
									type="text"
									role="searchbox"
									autocomplete="off"
									spellcheck="false"
									placeholder={t('settings.rulesCategorySearchPlaceholder')}
									aria-label={t('settings.rulesCategorySearchAria')}
									onkeydown={handleCategorySearchKeydown}
									class={controlClass({
										className: 'w-full bg-sunken pl-8 pr-11 motion-reduce:transition-none sm:pr-8'
									})}
								/>
								{#if categoryQuery}
									<button
										type="button"
										onclick={() => {
											categoryQuery = '';
											focusIfFinePointer(categorySearchRef);
										}}
										aria-label={t('settings.rulesClearSearchAria')}
										class="absolute top-1/2 right-0 inline-flex size-11 -translate-y-1/2 items-center justify-center rounded-control text-ink-muted transition-colors motion-reduce:transition-none hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:right-0.5 sm:size-7"
									>
										<X class="size-3.5" aria-hidden="true" />
									</button>
								{/if}
							</div>
						</div>
						<div
							role="listbox"
							aria-label={t('transactions.chipCategory')}
							class="max-h-60 overflow-y-auto overscroll-contain p-1.5"
						>
							{#if !categoryQuery.trim()}
								<button
									type="button"
									role="option"
									aria-selected={filters.category === ''}
									onclick={() => pickCategory('')}
									class={cn(
										'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-left text-small transition-colors motion-reduce:transition-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8',
										filters.category === ''
											? 'bg-brand-soft font-medium text-brand'
											: 'text-ink hover:bg-sunken dark:hover:bg-panel'
									)}
								>
									<span class="min-w-0 truncate">{t('settings.rulesFilterAllCategories')}</span>
									{#if filters.category === ''}
										<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
									{/if}
								</button>
							{/if}
							{#if filteredCategories.length === 0}
								<p class="px-2.5 py-4 text-center text-caption text-ink-muted">
									{t('transactions.pickerNoMatches')}
								</p>
							{:else}
								{#each filteredCategories as option (option.name)}
									{@const selected = filters.category === option.name}
									<button
										type="button"
										role="option"
										aria-selected={selected}
										onclick={() => pickCategory(option.name)}
										class={cn(
											'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-left text-small transition-colors motion-reduce:transition-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8',
											selected
												? 'bg-brand-soft font-medium text-brand'
												: 'text-ink hover:bg-sunken dark:hover:bg-panel'
										)}
									>
										<span class="min-w-0 truncate">{option.name}</span>
										<span class="flex shrink-0 items-center gap-1.5">
											<span class="text-caption text-ink-muted tabular-nums">{option.count}</span>
											{#if selected}
												<Check class="size-3.5 text-brand" aria-hidden="true" />
											{/if}
										</span>
									</button>
								{/each}
							{/if}
						</div>
					</Popover.Content>
				</Popover.Portal>
			</Popover.Root>
			{#if filters.category}
				<button
					type="button"
					onclick={() => (filters = { ...filters, category: '' })}
					aria-label={t('transactions.clearFilterAria', {
						label: t('transactions.chipCategory').toLowerCase()
					})}
					class="-my-px inline-flex size-11 shrink-0 items-center justify-center rounded-control text-ink-secondary transition-colors motion-reduce:transition-none hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:size-7"
				>
					<X class="size-3.5" aria-hidden="true" />
				</button>
			{/if}
		</span>

		{#if groups.length > 1}
			<select
				value={filters.file}
				onchange={(event) => (filters = { ...filters, file: event.currentTarget.value })}
				aria-label={t('settings.rulesFilterFileAria')}
				class={controlClass({
					className: cn(
						'max-w-full motion-reduce:transition-none',
						filters.file && 'border-brand/40 bg-brand-soft text-ink'
					)
				})}
			>
				<option value="">{t('settings.rulesFilterAllFiles')}</option>
				{#each groups as group (group.file.key)}
					<option value={group.file.key}>{fileTitle(group.file)}</option>
				{/each}
			</select>
		{/if}

		<Segmented
			value={filters.direction}
			options={directionOptions}
			label={t('settings.rulesFilterDirectionAria')}
			onchange={(direction) => (filters = { ...filters, direction })}
		/>
	</div>

	{#if hasActiveFilter}
		<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-caption">
			<div class="flex flex-wrap items-center gap-x-3 gap-y-1">
				<p class="text-ink-secondary tabular-nums" aria-live="polite">
					{rulesMatchSummary(shownCount, totalCount)}
				</p>
				<button
					bind:this={clearRef}
					type="button"
					onclick={onclear}
					class="-my-2 inline-flex min-h-11 items-center rounded-mark text-caption font-medium text-brand transition-colors motion-reduce:transition-none hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:min-h-0"
				>
					{t('transactions.clearFilters')}
				</button>
			</div>
			{#if editable && shownCount > 0}
				<p class="text-ink-muted">{t('settings.rulesReorderDisabledHint')}</p>
			{/if}
		</div>
	{/if}
</div>
