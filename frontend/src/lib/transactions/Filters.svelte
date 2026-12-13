<!--
@component
What the transactions are cut to: a search of their counterparty and description, and a chip
for each other field. Every change goes in the address, so a filter can be kept as a link.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import Search from '@lucide/svelte/icons/search';
	import X from '@lucide/svelte/icons/x';
	import { untrack } from 'svelte';
	import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
	import type { AccountGroup, Headed, KnownMerchants } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import { focusIfFinePointer } from '#lib/ui/focus.js';
	import AccountFilterPicker from './AccountFilterPicker.svelte';
	import CategoryFilterPicker from './CategoryFilterPicker.svelte';
	import FilterChip from './FilterChip.svelte';
	import KindPicker from './KindPicker.svelte';
	import MerchantPicker from './MerchantPicker.svelte';
	import PeriodPicker from './PeriodPicker.svelte';
	import {
		accountKindOptions,
		accountsName,
		directionName,
		directionOptions,
		isFlagEnabled,
		kindName,
		periodName,
		validateAmountDraft,
		type AmountValidationError
	} from './filter.js';

	type Changes = Record<string, string | null>;

	interface Props {
		/** The fields as the address has them; an empty one is not set. */
		values: Record<string, string>;
		accounts: string[];
		/** Grouped account choices (multi-currency parent -> parts); falls back to flat `accounts`. */
		accountGroups?: AccountGroup[];
		categories: Headed[];
		kinds: string[];
		today: string;
		/** The merchants the Merchant chip offers, loaded as it opens. */
		merchants: () => Promise<KnownMerchants>;
		/** Link to clear all active filters, shown inline at the end of the chip bar when set. */
		clearHref?: string | null;
		/** `typing`: the search changed as it is typed, and the address need not keep each step. */
		onchange: (changes: Changes, typing?: boolean) => void;
	}

	let {
		values,
		accounts,
		accountGroups,
		categories,
		kinds,
		today,
		merchants,
		clearHref = null,
		onchange
	}: Props = $props();

	const resolvedAccountGroups = $derived<AccountGroup[]>(
		accountGroups && accountGroups.length
			? accountGroups
			: accounts.map((name) => ({ name, parts: [name] }))
	);

	// The search as it is typed: the address follows once typing stops for a moment.
	let searchInputRef = $state<HTMLInputElement | null>(null);
	let text = $state(untrack(() => values.text ?? ''));
	let lastSyncedText = untrack(() => values.text ?? '');
	let waiting: ReturnType<typeof setTimeout> | undefined;
	$effect.pre(() => {
		const incoming = values.text ?? '';
		if (incoming !== lastSyncedText) {
			lastSyncedText = incoming;
			if (document.activeElement !== searchInputRef) text = incoming;
		}
	});
	$effect(() => () => clearTimeout(waiting));
	function typed() {
		clearTimeout(waiting);
		waiting = setTimeout(() => onchange({ text: text.trim() || null }, true), 250);
	}
	function clearSearch() {
		clearTimeout(waiting);
		text = '';
		if (values.text) onchange({ text: null });
		focusIfFinePointer(searchInputRef);
	}

	// What the Amount chip is set to, until it is applied.
	const uid = $props.id();
	const amountErrorId = `${uid}-amount-error`;
	const AMOUNT_ERROR_KEYS: Record<AmountValidationError, MessageKey> = {
		invalidAmount: 'transactions.badAmountError',
		invertedRange: 'transactions.invertedAmountError'
	};
	let least = $state('');
	let most = $state('');
	let amountOpen = $state(false);
	let amountError = $state<AmountValidationError | null>(null);
	let minInvalid = $state(false);
	let maxInvalid = $state(false);
	function clearAmountError() {
		amountError = null;
		minInvalid = false;
		maxInvalid = false;
	}
	$effect(() => {
		if (amountOpen) {
			[least, most] = [values.min ?? '', values.max ?? ''];
			clearAmountError();
		}
	});

	const period = $derived(periodName(values.from ?? '', values.to ?? '', today));
	const kindValue = $derived(values.kind ? kindName(values.kind) || null : null);
	const amount = $derived.by(() => {
		const [low, high] = [values.min, values.max];
		if (low && high) return t('transactions.amountBetween', { low, high });
		if (low) return t('transactions.amountAtLeast', { low });
		return high ? t('transactions.amountUpTo', { high }) : null;
	});
	const accountKinds = $derived(accountKindOptions());
	const directions = $derived(directionOptions());
	const excludeTransfers = $derived(isFlagEnabled(values.exclude_transfers));

	const option =
		'flex min-h-11 w-full items-center justify-between gap-3 rounded-control px-2 py-2.5 text-left text-small text-ink transition-colors motion-reduce:transition-none hover:bg-brand-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:py-1.5';
	const field =
		'mt-1 h-11 w-full rounded-control border bg-sunken px-2 text-small text-ink tabular-nums placeholder:text-ink-muted transition-colors motion-reduce:transition-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8';
	const apply =
		'h-11 rounded-control bg-brand px-3 text-small font-medium text-on-brand transition-colors motion-reduce:transition-none hover:bg-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8';
</script>

{#snippet list(
	names: readonly { value: string; label: string }[],
	current: string | undefined,
	name: string,
	close: () => void
)}
	{#each names as item (item.value)}
		<button
			type="button"
			class={option}
			aria-pressed={current === item.value}
			onclick={() => {
				onchange({ [name]: item.value });
				close();
			}}
		>
			{item.label}
			{#if current === item.value}<Check class="size-3.5 text-brand" aria-hidden="true" />{/if}
		</button>
	{/each}
{/snippet}

<div class="space-y-3">
	<div class="relative">
		<label for="search" class="sr-only">{t('transactions.searchSr')}</label>
		<Search
			class="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-ink-muted"
			aria-hidden="true"
		/>
		<input
			id="search"
			name="search"
			type="text"
			role="searchbox"
			bind:this={searchInputRef}
			bind:value={text}
			oninput={typed}
			onkeydown={(event) => {
				if (event.key === 'Enter') {
					clearTimeout(waiting);
					onchange({ text: text.trim() || null });
				} else if (event.key === 'Escape' && text) {
					event.preventDefault();
					event.stopPropagation();
					clearSearch();
				}
			}}
			placeholder={t('transactions.searchPlaceholder')}
			autocomplete="off"
			spellcheck="false"
			class={cn(
				'h-11 w-full rounded-control border border-line bg-panel pl-10 text-body text-ink transition-colors motion-reduce:transition-none placeholder:text-ink-muted hover:border-line-strong focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-9',
				text ? 'pr-11 sm:pr-9' : 'pr-3.5'
			)}
		/>
		{#if text}
			<button
				type="button"
				onclick={clearSearch}
				aria-label={t('transactions.pickerClearSearch')}
				class="absolute top-1/2 right-0 inline-flex size-11 -translate-y-1/2 items-center justify-center rounded-control text-ink-muted transition-colors motion-reduce:transition-none hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:right-1 sm:size-7"
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		{/if}
	</div>

	<div
		class="flex flex-wrap items-center gap-2"
		role="group"
		aria-label={t('transactions.filtersAria')}
	>
		<FilterChip
			label={t('transactions.chipPeriod')}
			value={period &&
				(values.booking ? t('transactions.byBookingDateSuffix', { period }) : period)}
			onclear={() => onchange({ from: null, to: null, booking: null })}
			contentClass="w-[min(22rem,calc(100vw-2rem))] p-0 sm:w-auto sm:max-w-[calc(100vw-2rem)]"
		>
			{#snippet children(close)}
				<PeriodPicker
					from={values.from ?? ''}
					to={values.to ?? ''}
					booking={Boolean(values.booking)}
					{today}
					onapply={(changes) => {
						onchange(changes);
						close();
					}}
					onbooking={(checked) => onchange({ booking: checked ? '1' : null })}
				/>
			{/snippet}
		</FilterChip>

		{#if accounts.length > 1}
			<FilterChip
				label={t('transactions.chipAccount')}
				value={values.account || null}
				onclear={() => onchange({ account: null })}
				contentClass="flex flex-col overflow-hidden"
			>
				{#snippet children(close)}
					<AccountFilterPicker
						current={values.account ?? ''}
						groups={resolvedAccountGroups}
						onpick={(name) => {
							onchange({ account: name });
							close();
						}}
					/>
				{/snippet}
			</FilterChip>
		{/if}

		<FilterChip
			label={t('transactions.chipAccountKind')}
			value={values.accounts ? accountsName(values.accounts) : null}
			onclear={() => onchange({ accounts: null })}
		>
			{#snippet children(close)}
				{@render list(accountKinds, values.accounts, 'accounts', close)}
			{/snippet}
		</FilterChip>

		<FilterChip
			label={t('transactions.chipCategory')}
			value={values.category || null}
			onclear={() => onchange({ category: null })}
			contentClass="flex flex-col overflow-hidden"
		>
			{#snippet children(close)}
				<CategoryFilterPicker
					current={values.category ?? ''}
					{categories}
					onpick={(name) => {
						onchange({ category: name });
						close();
					}}
				/>
			{/snippet}
		</FilterChip>

		<FilterChip
			label={t('transactions.chipMerchant')}
			value={values.merchant || null}
			onclear={() => onchange({ merchant: null })}
			contentClass="flex flex-col overflow-hidden"
		>
			{#snippet children(close)}
				<MerchantPicker
					current={values.merchant ?? ''}
					load={merchants}
					onpick={(name) => {
						onchange({ merchant: name });
						close();
					}}
				/>
			{/snippet}
		</FilterChip>

		<FilterChip
			label={t('transactions.chipKind')}
			value={kindValue}
			onclear={() => onchange({ kind: null })}
			contentClass="flex w-[min(20rem,calc(100vw-2rem))] flex-col overflow-hidden"
		>
			{#snippet children(close)}
				<KindPicker
					current={values.kind ?? ''}
					{kinds}
					onchange={(kind) => onchange({ kind })}
					onclose={close}
				/>
			{/snippet}
		</FilterChip>

		<FilterChip
			label={t('transactions.chipDirection')}
			value={values.direction ? directionName(values.direction) : null}
			onclear={() => onchange({ direction: null })}
		>
			{#snippet children(close)}
				{@render list(directions, values.direction?.toLowerCase(), 'direction', close)}
			{/snippet}
		</FilterChip>

		<FilterChip
			label={t('transactions.chipAmount')}
			value={amount}
			onclear={() => onchange({ min: null, max: null })}
			bind:open={amountOpen}
		>
			{#snippet children(close)}
				<form
					class="space-y-2 p-1"
					novalidate
					onsubmit={(event) => {
						event.preventDefault();
						const result = validateAmountDraft(least, most);
						if (!result.ok) {
							amountError = result.error;
							minInvalid = result.minInvalid;
							maxInvalid = result.maxInvalid;
							return;
						}
						clearAmountError();
						onchange({ min: result.min || null, max: result.max || null });
						close();
					}}
				>
					<p class="text-caption text-ink-secondary">{t('transactions.amountSignNote')}</p>
					<div class="grid grid-cols-2 gap-2">
						<label class="text-caption text-ink-secondary">
							{t('transactions.minAmountLabel')}
							<input
								inputmode="decimal"
								bind:value={least}
								oninput={clearAmountError}
								placeholder="0"
								aria-invalid={minInvalid ? 'true' : undefined}
								aria-describedby={minInvalid && amountError ? amountErrorId : undefined}
								class={cn(
									field,
									minInvalid
										? 'border-loss ring-1 ring-loss/40 focus:border-loss'
										: 'border-line hover:border-line-strong focus:border-brand'
								)}
							/>
						</label>
						<label class="text-caption text-ink-secondary">
							{t('transactions.maxAmountLabel')}
							<input
								inputmode="decimal"
								bind:value={most}
								oninput={clearAmountError}
								placeholder={t('transactions.anyAmountPlaceholder')}
								aria-invalid={maxInvalid ? 'true' : undefined}
								aria-describedby={maxInvalid && amountError ? amountErrorId : undefined}
								class={cn(
									field,
									maxInvalid
										? 'border-loss ring-1 ring-loss/40 focus:border-loss'
										: 'border-line hover:border-line-strong focus:border-brand'
								)}
							/>
						</label>
					</div>
					{#if amountError}
						<p id={amountErrorId} class="text-caption text-loss" role="alert">
							{t(AMOUNT_ERROR_KEYS[amountError])}
						</p>
					{/if}
					<button type="submit" class={apply}>{t('transactions.applyAmount')}</button>
				</form>
			{/snippet}
		</FilterChip>

		<button
			type="button"
			aria-pressed={excludeTransfers}
			onclick={() => onchange({ exclude_transfers: excludeTransfers ? null : '1' })}
			class={cn(
				'inline-flex h-11 items-center gap-1.5 rounded-full border px-3 text-small whitespace-nowrap transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8',
				excludeTransfers
					? 'border-brand/40 bg-brand-soft text-ink'
					: 'border-line bg-sunken text-ink-secondary hover:border-line-strong hover:text-ink'
			)}
		>
			{#if excludeTransfers}
				<Check class="size-3.5 text-brand" aria-hidden="true" />
			{/if}
			{t('transactions.excludeTransfers')}
		</button>

		{#if clearHref}
			<a
				href={clearHref}
				class="inline-flex min-h-11 items-center rounded-control px-2 text-small font-medium text-brand transition-colors motion-reduce:transition-none hover:text-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8"
			>
				{t('transactions.clearFilters')}
			</a>
		{/if}
	</div>
</div>
