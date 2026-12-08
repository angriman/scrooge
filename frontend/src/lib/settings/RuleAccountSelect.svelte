<!--
@component
Searchable account scope combobox popover (Bits UI Popover + Command): offers an `Any account`
reset row, accent-insensitive search over known accounts, and custom pre-import account entry.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Search from '@lucide/svelte/icons/search';
	import X from '@lucide/svelte/icons/x';
	import { Command, Popover } from 'bits-ui';
	import { tick } from 'svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import { focusIfFinePointer } from '#lib/transactions/filter.js';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';
	import { customAccountOption, filterAccountOptions } from './rules.js';

	interface Props {
		id?: string;
		value: string;
		accounts: readonly string[];
		label: string;
		placeholder?: string;
		disabled?: boolean;
		describedBy?: string;
		onchange?: (value: string) => void;
		class?: string;
	}

	let {
		id,
		value = $bindable(''),
		accounts,
		label,
		placeholder = t('settings.anyAccount'),
		disabled = false,
		describedBy,
		onchange,
		class: className
	}: Props = $props();

	const ANY_ACCOUNT_VALUE = '^@any';
	const CUSTOM_ACCOUNT_VALUE = '^@custom';
	const itemValue = (name: string) => `^@acct:${name}`;

	let open = $state(false);
	let typed = $state('');
	let triggerRef = $state<HTMLButtonElement | null>(null);
	let contentRef = $state<HTMLDivElement | null>(null);
	let searchInputRef = $state<HTMLInputElement | null>(null);
	let restoreTriggerFocus = false;

	const currentValue = $derived(value.trim());
	const allOptions = $derived.by(() => {
		if (!currentValue || accounts.includes(currentValue)) return [...accounts];
		return [currentValue, ...accounts];
	});
	const trimmedQuery = $derived(typed.trim());
	const isSearching = $derived(trimmedQuery.length > 0);
	const filteredAccounts = $derived(filterAccountOptions(allOptions, trimmedQuery));
	const customName = $derived(customAccountOption(allOptions, trimmedQuery));

	let highlighted = $state(ANY_ACCOUNT_VALUE);

	$effect(() => {
		if (disabled && open) open = false;
	});

	$effect(() => {
		if (!open) typed = '';
	});

	$effect(() => {
		void typed;
		if (!open) return;
		if (isSearching) {
			highlighted =
				filteredAccounts.length > 0
					? itemValue(filteredAccounts[0])
					: customName !== null
						? CUSTOM_ACCOUNT_VALUE
						: '';
			return;
		}
		const target = currentValue ? itemValue(currentValue) : ANY_ACCOUNT_VALUE;
		highlighted = target;
		let cancelled = false;
		void tick()
			.then(() => tick())
			.then(() => {
				if (!cancelled) highlighted = target;
			});
		return () => {
			cancelled = true;
		};
	});

	function isCoarsePointer(): boolean {
		return (
			typeof window !== 'undefined' &&
			typeof window.matchMedia === 'function' &&
			window.matchMedia('(pointer: coarse)').matches
		);
	}

	function handleTriggerKeydown(event: KeyboardEvent) {
		if (disabled || open) return;
		if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
			event.preventDefault();
			open = true;
		}
	}

	function handleOpenAutoFocus(event: Event) {
		if (isCoarsePointer()) {
			event.preventDefault();
			contentRef?.focus({ preventScroll: true });
			return;
		}
		if (searchInputRef) {
			event.preventDefault();
			searchInputRef.focus({ preventScroll: true });
		}
	}

	function handleCloseAutoFocus(event: Event) {
		if (!restoreTriggerFocus) return;
		restoreTriggerFocus = false;
		if (triggerRef && triggerRef.isConnected) {
			event.preventDefault();
			triggerRef.focus({ preventScroll: true });
		}
	}

	function handleEscapeKeydown() {
		restoreTriggerFocus = true;
	}

	function handleInteractOutside(event: Event) {
		if (!triggerRef || !(event.target instanceof Element)) return;
		const enclosingLabel = event.target.closest('label');
		if (enclosingLabel && enclosingLabel.control === triggerRef) {
			event.preventDefault();
		}
	}

	function clearSearch() {
		typed = '';
		focusIfFinePointer(searchInputRef);
	}

	function pick(next: string) {
		const cleaned = next.trim();
		const changed = cleaned !== currentValue;
		value = cleaned;
		restoreTriggerFocus = true;
		open = false;
		if (changed) onchange?.(cleaned);
	}

	const itemClass =
		'flex min-h-11 w-full cursor-default items-center justify-between gap-2 rounded-control px-2 py-2.5 text-left text-small text-ink outline-none transition-colors motion-reduce:transition-none data-selected:bg-brand-soft sm:min-h-0 sm:py-1.5';
</script>

<Popover.Root bind:open>
	<Popover.Trigger
		{id}
		bind:ref={triggerRef}
		type="button"
		{disabled}
		aria-label={label}
		aria-describedby={describedBy}
		onkeydown={handleTriggerKeydown}
		class={cn(
			controlClass(),
			'inline-flex max-w-full min-w-0 items-center justify-between gap-2 text-left font-normal motion-reduce:transition-none',
			currentValue ? 'border-brand/50 text-ink' : 'text-ink-secondary',
			!disabled && 'hover:border-line-strong',
			open && 'border-brand',
			className
		)}
	>
		<span class="min-w-0 flex-1 truncate">{currentValue || placeholder}</span>
		<ChevronDown
			class={cn(
				'size-3.5 shrink-0 text-ink-muted transition-transform motion-reduce:transition-none',
				open && 'rotate-180'
			)}
			aria-hidden="true"
		/>
	</Popover.Trigger>
	<Popover.Portal>
		<Popover.Content
			bind:ref={contentRef}
			sideOffset={6}
			collisionPadding={12}
			align="start"
			onOpenAutoFocus={handleOpenAutoFocus}
			onCloseAutoFocus={handleCloseAutoFocus}
			onEscapeKeydown={handleEscapeKeydown}
			onInteractOutside={handleInteractOutside}
			class="z-[60] flex max-h-[min(24rem,var(--bits-popover-content-available-height))] w-[max(16rem,var(--bits-popover-anchor-width))] max-w-[calc(100vw-1.5rem)] flex-col overflow-hidden rounded-panel border border-line bg-raised p-2 shadow-float outline-none"
		>
			<Command.Root
				shouldFilter={false}
				loop
				bind:value={highlighted}
				label={t('settings.ruleAccountSearchAria')}
				class="flex min-h-0 flex-col"
			>
				<div class="relative shrink-0">
					<Search
						class="pointer-events-none absolute top-1/2 left-2 size-4 -translate-y-1/2 text-ink-muted"
						aria-hidden="true"
					/>
					<Command.Input
						bind:ref={searchInputRef}
						bind:value={typed}
						placeholder={t('settings.ruleAccountSearchPlaceholder')}
						aria-label={t('settings.ruleAccountSearchAria')}
						autocomplete="off"
						spellcheck="false"
						class={cn(
							'h-11 w-full rounded-control border border-line bg-sunken pl-8 text-small text-ink transition-colors motion-reduce:transition-none placeholder:text-ink-muted focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8',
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
					aria-label={t('settings.ruleAccountListAria')}
					class="mt-1 max-h-[min(16rem,calc(var(--bits-popover-content-available-height,22rem)-4.5rem))] min-h-0 overflow-y-auto overscroll-contain"
				>
					<Command.Viewport>
						{#if !isSearching}
							<Command.Item
								value={ANY_ACCOUNT_VALUE}
								onSelect={() => pick('')}
								class={cn(itemClass, currentValue && 'text-ink-secondary')}
							>
								<span class="min-w-0 flex-1 truncate">{placeholder}</span>
								{#if !currentValue}
									<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
									<span class="sr-only">{t('transactions.chosenSr')}</span>
								{/if}
							</Command.Item>
							{#if allOptions.length > 0}
								<Command.Separator class="my-1 h-px bg-line" />
							{/if}
						{/if}

						{#each filteredAccounts as account (account)}
							{@const active = account === currentValue}
							<Command.Item
								value={itemValue(account)}
								onSelect={() => pick(account)}
								class={itemClass}
							>
								<span class="min-w-0 flex-1 truncate">{account}</span>
								{#if active}
									<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
									<span class="sr-only">{t('transactions.chosenSr')}</span>
								{/if}
							</Command.Item>
						{/each}

						{#if customName !== null}
							<Command.Item
								value={CUSTOM_ACCOUNT_VALUE}
								onSelect={() => pick(customName)}
								class={itemClass}
							>
								<span class="min-w-0 flex-1 truncate">
									{t('settings.useCustomAccount', { account: customName })}
								</span>
								<span class="shrink-0 text-caption text-ink-muted">
									{t('settings.customAccountHint')}
								</span>
							</Command.Item>
						{/if}
					</Command.Viewport>
				</Command.List>

				{#if !isSearching && allOptions.length === 0}
					<p class="mt-1 border-t border-line px-2 pt-2 text-caption text-ink-muted">
						{t('settings.ruleAccountEmptyHint')}
					</p>
				{/if}
			</Command.Root>
		</Popover.Content>
	</Popover.Portal>
</Popover.Root>
