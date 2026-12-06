<!--
@component
What the transactions are cut to: a search of their counterparty and description, and a chip
for each other field. Every change goes in the address, so a filter can be kept as a link.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Search from '@lucide/svelte/icons/search';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { AccountGroup, Headed, KnownMerchants } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import FilterChip from './FilterChip.svelte';
	import MerchantPicker from './MerchantPicker.svelte';
	import {
		accountKindOptions,
		accountsName,
		directionName,
		directionOptions,
		isFlagEnabled,
		kindName,
		periodName,
		periods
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
		/** `typing`: the search changed as it is typed, and the address need not keep each step. */
		onchange: (changes: Changes, typing?: boolean) => void;
	}

	let { values, accounts, accountGroups, categories, kinds, today, merchants, onchange }: Props =
		$props();

	const resolvedAccountGroups = $derived<AccountGroup[]>(
		accountGroups && accountGroups.length
			? accountGroups
			: accounts.map((name) => ({ name, parts: [name] }))
	);
	let accountOpen = $state(false);
	let expandedAccountGroups = $state<Record<string, boolean>>({});
	$effect(() => {
		const active = values.account;
		if (!active) return;
		for (const group of resolvedAccountGroups) {
			if (group.parts.length > 1 && group.name !== active && group.parts.includes(active)) {
				if (!expandedAccountGroups[group.name]) expandedAccountGroups[group.name] = true;
			}
		}
	});

	// The search as it is typed: the address follows once typing stops for a moment.
	let text = $state('');
	let waiting: ReturnType<typeof setTimeout> | undefined;
	$effect.pre(() => {
		if (document.activeElement?.id !== 'search') text = values.text ?? '';
	});
	$effect(() => () => clearTimeout(waiting));
	function typed() {
		clearTimeout(waiting);
		waiting = setTimeout(() => onchange({ text: text.trim() || null }, true), 250);
	}

	// What a chip is set to, until it is applied: a period of its own, the bounds of an amount.
	let from = $state('');
	let to = $state('');
	let least = $state('');
	let most = $state('');
	let periodOpen = $state(false);
	let amountOpen = $state(false);
	let unreadable = $state(false);
	// An amount as the API reads it: digits, a point for the cents, apostrophes or commas between
	// thousands.
	const readable = (text: string) => !text || /^\d[\d'’,]*(\.\d+)?$/.test(text);
	$effect(() => {
		if (periodOpen) [from, to] = [values.from ?? '', values.to ?? ''];
	});
	$effect(() => {
		if (amountOpen) {
			[least, most] = [values.min ?? '', values.max ?? ''];
			unreadable = false;
		}
	});

	const period = $derived(periodName(values.from ?? '', values.to ?? '', today));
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
		'flex min-h-11 w-full items-center justify-between gap-3 rounded-control px-2 py-2.5 text-left text-small text-ink hover:bg-brand-soft sm:min-h-0 sm:py-1.5';
	const field =
		'h-11 w-full rounded-control border border-line bg-sunken px-2 text-small text-ink placeholder:text-ink-muted focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8';
	const apply =
		'h-11 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover sm:h-8';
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
	<label class="relative block">
		<span class="sr-only">{t('transactions.searchSr')}</span>
		<Search
			class="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-ink-muted"
			aria-hidden="true"
		/>
		<input
			id="search"
			name="search"
			type="search"
			bind:value={text}
			oninput={typed}
			onkeydown={(event) => {
				if (event.key === 'Enter') {
					clearTimeout(waiting);
					onchange({ text: text.trim() || null });
				}
			}}
			placeholder={t('transactions.searchPlaceholder')}
			autocomplete="off"
			spellcheck="false"
			class="h-11 w-full rounded-control border border-line bg-panel pr-3.5 pl-10 text-body text-ink transition-colors placeholder:text-ink-muted hover:border-line-strong focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-9"
		/>
	</label>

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
			bind:open={periodOpen}
		>
			{#snippet children(close)}
				{#each periods(today) as offered (offered.label)}
					{@const chosen = values.from === offered.from && values.to === offered.to}
					<button
						type="button"
						class={option}
						aria-pressed={chosen}
						onclick={() => {
							onchange({ from: offered.from, to: offered.to });
							close();
						}}
					>
						{offered.label}
						{#if chosen}<Check class="size-3.5 text-brand" aria-hidden="true" />{/if}
					</button>
				{/each}
				<form
					class="mt-2 space-y-2 border-t border-line px-2 pt-3 pb-1"
					onsubmit={(event) => {
						event.preventDefault();
						onchange({ from: from || null, to: to || null });
						close();
					}}
				>
					<div class="grid grid-cols-2 gap-2">
						<label class="text-caption text-ink-secondary">
							{t('transactions.fromDateLabel')}
							<input
								type="date"
								bind:value={from}
								max={to || undefined}
								class={cn(field, 'mt-1')}
							/>
						</label>
						<label class="text-caption text-ink-secondary">
							{t('transactions.toDateLabel')}
							<input
								type="date"
								bind:value={to}
								min={from || undefined}
								class={cn(field, 'mt-1')}
							/>
						</label>
					</div>
					<label
						class="flex min-h-11 items-center gap-2 py-2 text-small text-ink sm:min-h-0 sm:py-1"
					>
						<input
							type="checkbox"
							checked={Boolean(values.booking)}
							onchange={(event) => onchange({ booking: event.currentTarget.checked ? '1' : null })}
							class="size-4 accent-brand"
						/>
						{t('transactions.byBookingDateCheckbox')}
					</label>
					<button type="submit" class={apply}>{t('transactions.applyPeriod')}</button>
				</form>
			{/snippet}
		</FilterChip>

		{#if accounts.length > 1}
			<FilterChip
				label={t('transactions.chipAccount')}
				value={values.account || null}
				onclear={() => onchange({ account: null })}
				bind:open={accountOpen}
			>
				{#snippet children(close)}
					{#each resolvedAccountGroups as group (group.name)}
						{#if group.parts.length > 1}
							{@const isExpanded = Boolean(expandedAccountGroups[group.name])}
							<div class="flex items-center gap-0.5">
								<button
									type="button"
									aria-expanded={isExpanded}
									aria-label={t(
										isExpanded ? 'accounts.collapseSubAccounts' : 'accounts.expandSubAccounts',
										{ account: group.name }
									)}
									onclick={() => (expandedAccountGroups[group.name] = !isExpanded)}
									class="grid min-h-11 min-w-11 shrink-0 place-items-center rounded-control text-ink-muted hover:bg-brand-soft hover:text-ink sm:size-7 sm:min-h-0 sm:min-w-7"
								>
									<ChevronDown
										class={cn(
											'size-3.5 transition-transform motion-reduce:transition-none',
											!isExpanded && '-rotate-90'
										)}
										aria-hidden="true"
									/>
								</button>
								<button
									type="button"
									class={cn(option, 'min-w-0 flex-1')}
									aria-pressed={values.account === group.name}
									onclick={() => {
										onchange({ account: group.name });
										close();
									}}
								>
									<span class="truncate">{group.name}</span>
									{#if values.account === group.name}
										<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
									{/if}
								</button>
							</div>
							{#if isExpanded}
								<div class="ml-3.5 border-l border-line pl-2">
									{#each group.parts as part (part)}
										<button
											type="button"
											class={option}
											aria-pressed={values.account === part}
											onclick={() => {
												onchange({ account: part });
												close();
											}}
										>
											<span class="truncate">{part}</span>
											{#if values.account === part}
												<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
											{/if}
										</button>
									{/each}
								</div>
							{/if}
						{:else}
							<button
								type="button"
								class={option}
								aria-pressed={values.account === group.name}
								onclick={() => {
									onchange({ account: group.name });
									close();
								}}
							>
								<span class="truncate">{group.name}</span>
								{#if values.account === group.name}
									<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
								{/if}
							</button>
						{/if}
					{/each}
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
		>
			{#snippet children(close)}
				{#each categories as group (group.heading)}
					<p class="px-2 pt-2 pb-1 text-caption text-ink-muted">{group.heading}</p>
					{@render list(
						group.names.map((name) => ({ value: name, label: name })),
						values.category,
						'category',
						close
					)}
				{/each}
			{/snippet}
		</FilterChip>

		<FilterChip
			label={t('transactions.chipMerchant')}
			value={values.merchant || null}
			onclear={() => onchange({ merchant: null })}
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
			value={values.kind ? kindName(values.kind) : null}
			onclear={() => onchange({ kind: null })}
		>
			{#snippet children(close)}
				{@render list(
					kinds.map((kind) => ({ value: kind, label: kindName(kind) })),
					values.kind,
					'kind',
					close
				)}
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
					onsubmit={(event) => {
						event.preventDefault();
						const [low, high] = [
							least.trim().replaceAll('’', "'"),
							most.trim().replaceAll('’', "'")
						];
						unreadable = !readable(low) || !readable(high);
						if (unreadable) return;
						onchange({ min: low || null, max: high || null });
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
								placeholder="0"
								class={cn(field, 'mt-1 tabular-nums')}
							/>
						</label>
						<label class="text-caption text-ink-secondary">
							{t('transactions.maxAmountLabel')}
							<input
								inputmode="decimal"
								bind:value={most}
								placeholder={t('transactions.anyAmountPlaceholder')}
								class={cn(field, 'mt-1 tabular-nums')}
							/>
						</label>
					</div>
					{#if unreadable}
						<p class="text-caption text-loss" role="alert">{t('transactions.badAmountError')}</p>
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
	</div>
</div>
