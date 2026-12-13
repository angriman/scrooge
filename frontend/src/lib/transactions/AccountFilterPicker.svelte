<!--
@component
Searchable account picker for the Transactions Account filter chip: preserves the collapsible
multi-currency tree when the search input is empty (auto-expanding the parent group when a currency
sub-account is active), and switches to flat relevance-ranked hits across parent groups and currency
sub-accounts while typing. Arrow keys move through items, Enter picks the highlighted item.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Search from '@lucide/svelte/icons/search';
	import X from '@lucide/svelte/icons/x';
	import { Command } from 'bits-ui';
	import { tick, untrack } from 'svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { AccountGroup } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import { focusIfFinePointer } from '#lib/ui/focus.js';
	import {
		ACCOUNT_VALUE_SEP,
		accountParentValue,
		accountPartValue,
		buildAccountFilterEntries,
		findActiveAccountValue,
		firstAccountValue,
		initialExpandedAccountGroups,
		isActiveAccount,
		parentGroupForAccount,
		searchAccountFilter,
		subAccountsFor
	} from './accountFilter.js';

	interface Props {
		/** The account the transactions are filtered to; empty when none. */
		current: string;
		/** Grouped account choices (multi-currency parent -> parts). */
		groups: readonly AccountGroup[];
		onpick: (name: string) => void;
	}

	let { current, groups, onpick }: Props = $props();

	let typed = $state('');
	let searchInputRef = $state<HTMLInputElement | null>(null);
	let listRef = $state<HTMLDivElement | null>(null);

	const entries = $derived(buildAccountFilterEntries(groups));
	const trimmedQuery = $derived(typed.trim());
	const isSearching = $derived(trimmedQuery.length > 0);
	const hits = $derived(isSearching ? searchAccountFilter(entries, trimmedQuery) : []);
	const activeParent = $derived(parentGroupForAccount(groups, current));
	const activeItemValue = $derived(findActiveAccountValue(groups, current));
	const firstItemValue = $derived(firstAccountValue(groups));

	let expanded = $state<Record<string, boolean>>(
		untrack(() => initialExpandedAccountGroups(groups, current))
	);
	let lastAutoParent = untrack(() => activeParent);
	$effect(() => {
		const parent = activeParent;
		if (parent === lastAutoParent) return;
		lastAutoParent = parent;
		if (parent) expanded[parent] = true;
	});

	let highlighted = $state(untrack(() => activeItemValue || firstItemValue));

	function scrollSelectedIntoList(list: HTMLElement | null) {
		if (!list) return;
		const selected = list.querySelector<HTMLElement>('[data-command-item][data-selected]');
		if (!selected) return;
		const listRect = list.getBoundingClientRect();
		const itemRect = selected.getBoundingClientRect();
		if (itemRect.top < listRect.top) {
			list.scrollTop -= listRect.top - itemRect.top;
		} else if (itemRect.bottom > listRect.bottom) {
			list.scrollTop += itemRect.bottom - listRect.bottom;
		}
	}

	$effect(() => {
		// Track raw `typed` so clearing whitespace-only input also restores `activeItemValue`
		// after Bits UI's `CommandInputState` runs `#selectFirstItem()`.
		void typed;
		if (isSearching) {
			highlighted = hits[0]?.value ?? '';
			return;
		}
		const target = activeItemValue || firstItemValue;
		highlighted = target;
		let cancelled = false;
		let frame = 0;
		void tick()
			.then(() => tick())
			.then(() => {
				if (cancelled) return;
				highlighted = target;
				if (!activeItemValue || typeof requestAnimationFrame !== 'function') return;
				return tick().then(() => {
					if (cancelled) return;
					frame = requestAnimationFrame(() => {
						if (!cancelled) scrollSelectedIntoList(listRef);
					});
				});
			});
		return () => {
			cancelled = true;
			if (frame && typeof cancelAnimationFrame === 'function') cancelAnimationFrame(frame);
		};
	});

	function toggleGroup(groupName: string) {
		const next = !expanded[groupName];
		expanded[groupName] = next;
		const prefix = `part${ACCOUNT_VALUE_SEP}${groupName}${ACCOUNT_VALUE_SEP}`;
		if (!next && highlighted.startsWith(prefix)) {
			highlighted = accountParentValue(groupName);
		}
	}

	function clearSearch() {
		typed = '';
		focusIfFinePointer(searchInputRef);
	}

	const item =
		'flex min-h-11 w-full cursor-default items-center justify-between gap-2 rounded-control px-2 py-2.5 text-left text-small text-ink transition-colors motion-reduce:transition-none data-selected:bg-brand-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:py-1.5';
</script>

<Command.Root
	shouldFilter={false}
	loop
	bind:value={highlighted}
	label={t('transactions.accountPickerSearchAria')}
	class="flex min-h-0 flex-1 flex-col"
>
	<div class="relative shrink-0">
		<Search
			class="pointer-events-none absolute top-1/2 left-2 size-4 -translate-y-1/2 text-ink-muted"
			aria-hidden="true"
		/>
		<Command.Input
			bind:ref={searchInputRef}
			bind:value={typed}
			placeholder={t('transactions.accountPickerSearchPlaceholder')}
			aria-label={t('transactions.accountPickerSearchAria')}
			autocomplete="off"
			spellcheck="false"
			class={cn(
				'h-11 w-full rounded-control border border-line bg-sunken pl-8 text-small text-ink transition-colors motion-reduce:transition-none placeholder:text-ink-muted hover:border-line-strong focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8',
				typed ? 'pr-11 sm:pr-8' : 'pr-2'
			)}
		/>
		{#if typed}
			<button
				type="button"
				onclick={clearSearch}
				onkeydown={(event) => {
					if (event.key === 'Enter') event.stopPropagation();
				}}
				aria-label={t('transactions.pickerClearSearch')}
				class="absolute top-1/2 right-0 inline-flex size-11 -translate-y-1/2 items-center justify-center rounded-control text-ink-muted transition-colors motion-reduce:transition-none hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:right-0.5 sm:size-7"
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		{/if}
	</div>

	<Command.List
		bind:ref={listRef}
		aria-label={t('transactions.accountPickerListAria')}
		class={cn(
			'max-h-[min(18rem,calc(var(--bits-popover-content-available-height,22.5rem)-4.5rem))] min-h-0 flex-1 overflow-y-auto overscroll-contain',
			(!isSearching || hits.length > 0) && 'mt-1'
		)}
	>
		<Command.Viewport>
			{#if isSearching}
				{#each hits as hit (hit.value)}
					{@const active = isActiveAccount(hit.name, current)}
					<Command.Item value={hit.value} onSelect={() => onpick(hit.name)} class={item}>
						<span class="min-w-0 flex-1 truncate">{hit.name}</span>
						{#if hit.parentName || hit.currencyCount > 1 || active}
							<span class="flex shrink-0 items-center gap-1.5">
								{#if hit.parentName}
									<span class="max-w-28 truncate text-caption text-ink-muted">
										{hit.parentName}
									</span>
								{:else if hit.currencyCount > 1}
									<span class="text-caption text-ink-muted tabular-nums">
										{t('accounts.currenciesCount', { count: hit.currencyCount })}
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
			{:else}
				{#each groups as group (group.name)}
					{@const subs = subAccountsFor(group)}
					{@const hasSubs = subs.length > 0}
					{@const parentActive = isActiveAccount(group.name, current)}
					{#if hasSubs}
						{@const isExpanded = Boolean(expanded[group.name])}
						<div class="flex items-center gap-0.5">
							<button
								type="button"
								aria-expanded={isExpanded}
								aria-label={t(
									isExpanded ? 'accounts.collapseSubAccounts' : 'accounts.expandSubAccounts',
									{ account: group.name }
								)}
								onclick={() => toggleGroup(group.name)}
								onkeydown={(event) => {
									if (event.key === 'Enter') event.stopPropagation();
								}}
								class="grid min-h-11 min-w-11 shrink-0 place-items-center rounded-control text-ink-muted transition-colors motion-reduce:transition-none hover:bg-brand-soft hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:size-7 sm:min-h-0 sm:min-w-7"
							>
								<ChevronDown
									class={cn(
										'size-3.5 transition-transform motion-reduce:transition-none',
										!isExpanded && '-rotate-90'
									)}
									aria-hidden="true"
								/>
							</button>
							<Command.Item
								value={accountParentValue(group.name)}
								onSelect={() => onpick(group.name)}
								class={cn(item, 'min-w-0 flex-1')}
							>
								<span class="min-w-0 flex-1 truncate">{group.name}</span>
								{#if subs.length > 1 || parentActive}
									<span class="flex shrink-0 items-center gap-1.5">
										{#if subs.length > 1}
											<span class="text-caption text-ink-muted tabular-nums">
												{t('accounts.currenciesCount', { count: subs.length })}
											</span>
										{/if}
										{#if parentActive}
											<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
											<span class="sr-only">{t('transactions.chosenSr')}</span>
										{/if}
									</span>
								{/if}
							</Command.Item>
						</div>
						{#if isExpanded}
							<div class="ml-3.5 border-l border-line pl-2">
								{#each subs as part (part)}
									{@const partActive = isActiveAccount(part, current)}
									<Command.Item
										value={accountPartValue(group.name, part)}
										onSelect={() => onpick(part)}
										class={item}
									>
										<span class="min-w-0 flex-1 truncate">{part}</span>
										{#if partActive}
											<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
											<span class="sr-only">{t('transactions.chosenSr')}</span>
										{/if}
									</Command.Item>
								{/each}
							</div>
						{/if}
					{:else}
						<Command.Item
							value={accountParentValue(group.name)}
							onSelect={() => onpick(group.name)}
							class={item}
						>
							<span class="min-w-0 flex-1 truncate">{group.name}</span>
							{#if parentActive}
								<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
								<span class="sr-only">{t('transactions.chosenSr')}</span>
							{/if}
						</Command.Item>
					{/if}
				{/each}
			{/if}
		</Command.Viewport>
	</Command.List>

	{#if isSearching && hits.length === 0}
		<p class="shrink-0 px-2 py-2.5 text-caption text-ink-muted" role="status">
			{t('transactions.accountPickerNoMatches')}
		</p>
	{/if}
</Command.Root>
