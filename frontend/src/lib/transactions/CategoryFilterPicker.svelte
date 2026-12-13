<!--
@component
Searchable category picker for the Transactions Category filter chip: grouped taxonomy browse view
when the search input is empty (with localized Income/Transfer headings and a subtle Group hint on
multi-leaf parent groups), switching to flat relevance-ranked hits while typing. Arrow keys move
through items, Enter picks the highlighted item.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import { Command } from 'bits-ui';
	import { untrack } from 'svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Headed } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import CommandSearchInput from './CommandSearchInput.svelte';
	import {
		EMPTY_CATEGORY_VALUE,
		buildCategoryFilterGroups,
		findActiveCategoryValue,
		firstCategoryValue,
		isActiveCategory,
		searchCategoryFilter
	} from './categoryFilter.js';
	import { scheduleCommandHighlightRestore } from './filter.js';

	interface Props {
		/** The active category; empty when none. */
		current: string;
		/** Grouped category choices as returned by `/api/transactions` or `/api/settings/*`. */
		categories: Headed[];
		/** Show subtle "Group"/"Gruppo" hints on multi-leaf expense parent rows (filter view). */
		markParentGroups?: boolean;
		/** Optional clear/reset row at the top of the Browse list that emits `''` when picked. */
		emptyLabel?: string;
		/** Optional muted trailing hint beside `emptyLabel` (e.g. `Default` / `Predefinita`). */
		emptyHint?: string;
		/** Mark `emptyLabel` as the active chosen row when `current` is empty. */
		selectEmptyOnUnset?: boolean;
		/** Bindable reference to the search `<input>` for parent popover focus management. */
		inputRef?: HTMLInputElement | null;
		onpick: (name: string) => void;
	}

	let {
		current,
		categories,
		markParentGroups = true,
		emptyLabel,
		emptyHint,
		selectEmptyOnUnset = false,
		inputRef = $bindable<HTMLInputElement | null>(null),
		onpick
	}: Props = $props();

	let typed = $state('');
	let listRef = $state<HTMLDivElement | null>(null);

	const groups = $derived(
		buildCategoryFilterGroups(
			categories,
			{
				income: t('settings.sideIncome'),
				transfer: t('settings.sideTransfer')
			},
			{ markParentGroups }
		)
	);
	const hasEmptyOption = $derived(Boolean(emptyLabel));
	const emptyActive = $derived(hasEmptyOption && selectEmptyOnUnset && !current.trim());
	const trimmedQuery = $derived(typed.trim());
	const isSearching = $derived(trimmedQuery.length > 0);
	const hits = $derived(isSearching ? searchCategoryFilter(groups, trimmedQuery) : []);
	const activeItemValue = $derived(
		emptyActive ? EMPTY_CATEGORY_VALUE : findActiveCategoryValue(groups, current)
	);
	const firstItemValue = $derived(
		hasEmptyOption ? EMPTY_CATEGORY_VALUE : firstCategoryValue(groups)
	);

	// Highlight the active category on open (or first item when none is active), and highlight the
	// top match while typing so Enter picks immediately.
	let highlighted = $state(untrack(() => activeItemValue || firstItemValue));

	$effect(() => {
		// Track raw `typed` so clearing whitespace-only input also restores `activeItemValue`
		// after Bits UI's `CommandInputState` runs `#selectFirstItem()`.
		void typed;
		if (isSearching) {
			highlighted = hits[0]?.value ?? '';
			return;
		}
		return scheduleCommandHighlightRestore(
			activeItemValue || firstItemValue,
			Boolean(activeItemValue),
			(value) => (highlighted = value),
			() => listRef
		);
	});

	const item =
		'flex min-h-11 w-full cursor-default items-center justify-between gap-2 rounded-control px-2 py-2.5 text-left text-small text-ink outline-none transition-colors motion-reduce:transition-none data-selected:bg-brand-soft sm:min-h-0 sm:py-1.5';
</script>

<Command.Root
	shouldFilter={false}
	loop
	bind:value={highlighted}
	label={t('transactions.pickerSearchAria')}
	class="flex min-h-0 flex-col"
>
	<CommandSearchInput
		bind:value={typed}
		bind:inputRef
		placeholder={t('transactions.pickerSearchPlaceholder')}
		ariaLabel={t('transactions.pickerSearchAria')}
	/>

	<Command.List
		bind:ref={listRef}
		aria-label={t('transactions.categoryFilterListAria')}
		class={cn(
			'max-h-[min(18rem,calc(var(--bits-popover-content-available-height,22.5rem)-4.5rem))] min-h-0 overflow-y-auto overscroll-contain',
			(!isSearching || hits.length > 0) && 'mt-1'
		)}
	>
		<Command.Viewport>
			{#if isSearching}
				{#each hits as hit (hit.value)}
					{@const active = isActiveCategory(hit.name, current)}
					<Command.Item value={hit.value} onSelect={() => onpick(hit.name)} class={item}>
						<span class="min-w-0 flex-1 truncate">{hit.name}</span>
						<span class="flex shrink-0 items-center gap-1.5">
							<span class="max-w-28 truncate text-caption text-ink-muted">
								{hit.isGroup ? t('transactions.categoryFilterGroupHint') : hit.groupLabel}
							</span>
							{#if active}
								<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
								<span class="sr-only">{t('transactions.chosenSr')}</span>
							{/if}
						</span>
					</Command.Item>
				{/each}
			{:else}
				{#if hasEmptyOption}
					<Command.Item
						value={EMPTY_CATEGORY_VALUE}
						onSelect={() => onpick('')}
						class={cn(item, !emptyActive && 'text-ink-secondary')}
					>
						<span class="min-w-0 flex-1 truncate">{emptyLabel}</span>
						{#if emptyHint || emptyActive}
							<span class="flex shrink-0 items-center gap-1.5">
								{#if emptyHint}
									<span class="text-caption text-ink-muted">{emptyHint}</span>
								{/if}
								{#if emptyActive}
									<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
									<span class="sr-only">{t('transactions.chosenSr')}</span>
								{/if}
							</span>
						{/if}
					</Command.Item>
					{#if groups.length > 0}
						<Command.Separator class="my-1 h-px bg-line" />
					{/if}
				{/if}
				{#each groups as group, index (group.id)}
					<Command.Group value={group.id}>
						<Command.GroupHeading
							class={cn('px-2 pb-1 text-caption text-ink-muted', index === 0 ? 'pt-1' : 'pt-2.5')}
						>
							{group.label}
						</Command.GroupHeading>
						<Command.GroupItems>
							{#each group.entries as entry (entry.value)}
								{@const active = isActiveCategory(entry.name, current)}
								<Command.Item value={entry.value} onSelect={() => onpick(entry.name)} class={item}>
									<span class="min-w-0 flex-1 truncate">{entry.name}</span>
									{#if entry.isGroup || active}
										<span class="flex shrink-0 items-center gap-1.5">
											{#if entry.isGroup}
												<span class="text-caption text-ink-muted">
													{t('transactions.categoryFilterGroupHint')}
												</span>
											{/if}
											{#if active}
												<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
												<span class="sr-only">{t('transactions.chosenSr')}</span>
											{/if}
										</span>
									{/if}
								</Command.Item>
							{/each}
						</Command.GroupItems>
					</Command.Group>
				{/each}
			{/if}
		</Command.Viewport>
	</Command.List>

	{#if isSearching && hits.length === 0}
		<p class="px-2 py-2.5 text-caption text-ink-muted" role="status">
			{t('transactions.pickerNoMatches')}
		</p>
	{/if}
</Command.Root>
