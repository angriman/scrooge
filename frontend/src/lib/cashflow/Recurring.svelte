<!--
@component
The payments that come back at a steady pace, subscriptions among them: what the active ones
cost per month, then each, the most a month first, with when it is next due, its cadence chip,
optional converted equivalent when paid in a foreign currency, and whether its price changed.
Those that stopped are folded below. Each opens its transactions, when its name finds them alone.
-->
<script lang="ts">
	import MoreVertical from '@lucide/svelte/icons/more-vertical';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import X from '@lucide/svelte/icons/x';
	import { DropdownMenu } from 'bits-ui';
	import { personColorMap } from '#lib/design/data.js';
	import { day, dayOfYear } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Person, Recurring, RecurringPayment } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import CadenceChip from '#lib/ui/CadenceChip.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { convertedAmount, everyName, isNew, priceChange } from './recurring.js';

	interface Props {
		recurring: Recurring;
		/** The address of the transactions with `changes`. */
		transactions: (changes: Record<string, string>) => string;
		/** The people of the app, in its order: each keeps the same canonical colour. */
		people?: readonly Pick<Person, 'name'>[];
		/** Show per-row owner badges (multi-person Household mode). */
		showOwner?: boolean;
		readOnly?: boolean;
		/** Single-column layout when paired side-by-side with WhoPaid on desktop. */
		compact?: boolean;
		ondismiss?: (id: string) => Promise<void>;
		onrestore?: (id: string) => Promise<void>;
	}

	let {
		recurring,
		transactions,
		people = [],
		showOwner = false,
		readOnly = false,
		compact = false,
		ondismiss,
		onrestore
	}: Props = $props();
	let ended = $state(false);
	let dismissedOpen = $state(false);
	let busyId = $state<string | null>(null);
	let actionError = $state<string | null>(null);

	const FULL_GRID =
		'md:grid-cols-[minmax(0,1fr)_9.5rem_5.5rem_minmax(6rem,9.5rem)_8rem] lg:grid-cols-[minmax(0,1fr)_9.5rem_6rem_minmax(7rem,11rem)_8.5rem]';
	const hasActions = $derived(!readOnly && Boolean(ondismiss));
	const hasFooter = $derived(
		recurring.ended.length > 0 || (!readOnly && recurring.dismissed.length > 0)
	);
	const ownerColors = $derived(
		personColorMap(
			people.map((person) => person.name),
			[
				...people.map((person) => person.name),
				...recurring.active.map((payment) => payment.owner),
				...recurring.ended.map((payment) => payment.owner),
				...recurring.dismissed.map((item) => item.owner)
			]
		)
	);

	$effect.pre(() => {
		void recurring;
		ended = false;
		dismissedOpen = false;
		actionError = null;
	});

	async function handleDismiss(id: string) {
		if (!ondismiss || busyId !== null) return;
		busyId = id;
		actionError = null;
		try {
			await ondismiss(id);
		} catch (err) {
			actionError = err instanceof Error ? err.message : t('api.changeRefused');
		} finally {
			busyId = null;
		}
	}

	async function handleRestore(id: string) {
		if (!onrestore || busyId !== null) return;
		busyId = id;
		actionError = null;
		try {
			await onrestore(id);
		} catch (err) {
			actionError = err instanceof Error ? err.message : t('api.changeRefused');
		} finally {
			busyId = null;
		}
	}
</script>

{#snippet ownerBadge(name: string)}
	{#if showOwner && name}
		<span
			data-recurring-owner={name}
			class="inline-flex shrink-0 items-center gap-1 rounded-full border border-line bg-sunken/70 px-1.5 py-px text-caption text-ink-secondary"
		>
			<span
				class="size-1.5 shrink-0 rounded-full"
				style:background={ownerColors.get(name) ?? 'var(--data-other)'}
				aria-hidden="true"
			></span>
			<span class="max-w-20 truncate">{name}</span>
		</span>
	{/if}
{/snippet}

{#snippet tableHeader()}
	{#if !compact}
		<div class="mb-2 hidden items-center gap-1 border-b border-line pb-1.5 md:flex">
			<div
				class={cn(
					'grid min-w-0 flex-1 items-center gap-x-3 px-1.5 text-caption font-medium text-ink-muted lg:gap-x-4',
					FULL_GRID
				)}
			>
				<span>{t('cashflow.colPayee')}</span>
				<span>{t('cashflow.colNextDue')}</span>
				<span>{t('cashflow.colCadence')}</span>
				<span>{t('cashflow.colCategory')}</span>
				<span class="text-right">{t('transactions.chipAmount')}</span>
			</div>
			{#if hasActions}
				<span class="w-7 shrink-0" aria-hidden="true"></span>
			{/if}
		</div>
	{/if}
{/snippet}

{#snippet line(payment: RecurringPayment, stopped: boolean)}
	{@const change = priceChange(payment)}
	{@const converted = convertedAmount(payment, recurring.currency)}
	<li class="flex items-center gap-1 border-t border-line first:border-t-0">
		<!-- A name other payees of the account share would list their rows too: no link then. -->
		<svelte:element
			this={payment.alone ? 'a' : 'div'}
			href={payment.alone
				? transactions({
						merchant: payment.name,
						account: payment.account,
						owner: payment.owner,
						...(payment.category ? { category: payment.category } : {})
					})
				: undefined}
			class={cn(
				'grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto] items-center gap-y-1 rounded-control px-1.5 py-2.5 transition-colors',
				compact ? 'gap-x-4' : cn('gap-x-3 lg:gap-x-4', FULL_GRID),
				payment.alone && 'hover:bg-sunken dark:hover:bg-raised'
			)}
		>
			{#if compact}
				<span class="flex min-w-0 items-center gap-2 text-body text-ink">
					<span class="truncate">{payment.name}</span>
					{@render ownerBadge(payment.owner)}
					{#if !stopped && isNew(payment, recurring.through)}
						<span class="shrink-0 rounded-control bg-brand-soft px-1.5 text-caption text-brand"
							>{t('cashflow.recurringNew')}</span
						>
					{/if}
				</span>
				<span class="text-right text-body text-ink tabular-nums">
					<Amount value={payment.amount} currency={payment.currency} />
				</span>
				<span
					class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-caption text-ink-muted"
				>
					<span class="inline-block min-w-28 whitespace-nowrap tabular-nums">
						{stopped
							? t('cashflow.lastPaid', { date: day(payment.last) })
							: t('cashflow.nextDue', { date: dayOfYear(payment.next) })}
					</span>
					<span class="inline-flex min-w-18">
						<CadenceChip every={payment.every} />
					</span>
					{#if payment.category}
						<span
							class="inline-flex max-w-full items-center truncate rounded-full border border-line bg-sunken/70 px-2 py-px text-caption text-ink-secondary"
						>
							<span class="truncate">{payment.category}</span>
						</span>
					{/if}
				</span>
				<span
					class="flex flex-wrap items-center justify-end gap-x-2 gap-y-0.5 text-right text-caption whitespace-nowrap text-ink-muted"
				>
					{#if converted !== null}
						<span>
							≈ <Amount value={converted} currency={recurring.currency} />
						</span>
					{/if}
					{#if change && payment.previous !== null}
						<span class={change === 'up' ? 'text-caution' : 'text-gain'}>
							{change === 'up' ? '▲' : '▼'}
							{t('cashflow.fromPrevious')}
							<Amount value={payment.previous} />
						</span>
					{/if}
					{#if converted === null && !(change && payment.previous !== null)}
						{everyName(payment.every)}
					{/if}
				</span>
			{:else}
				<span class="flex min-w-0 items-center gap-2 text-body text-ink">
					<span class="truncate">{payment.name}</span>
					{@render ownerBadge(payment.owner)}
					{#if !stopped && isNew(payment, recurring.through)}
						<span class="shrink-0 rounded-control bg-brand-soft px-1.5 text-caption text-brand"
							>{t('cashflow.recurringNew')}</span
						>
					{/if}
				</span>
				<span
					class="order-3 col-span-2 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 md:contents"
				>
					<span class="text-caption whitespace-nowrap text-ink-muted tabular-nums">
						{stopped
							? t('cashflow.lastPaid', { date: day(payment.last) })
							: t('cashflow.nextDue', { date: dayOfYear(payment.next) })}
					</span>
					<span class="inline-flex items-center">
						<CadenceChip every={payment.every} />
					</span>
					<span class="min-w-0">
						{#if payment.category}
							<span
								class="inline-flex max-w-full items-center truncate rounded-full border border-line bg-sunken/70 px-2 py-px text-caption text-ink-secondary"
							>
								<span class="truncate">{payment.category}</span>
							</span>
						{/if}
					</span>
				</span>
				<span class="order-2 text-right md:order-none">
					<span class="block text-body text-ink tabular-nums">
						<Amount value={payment.amount} currency={payment.currency} />
					</span>
					<span
						class="flex flex-wrap items-center justify-end gap-x-2 gap-y-0.5 text-caption whitespace-nowrap text-ink-muted"
					>
						{#if converted !== null}
							<span>
								≈ <Amount value={converted} currency={recurring.currency} />
							</span>
						{/if}
						{#if change && payment.previous !== null}
							<span class={change === 'up' ? 'text-caution' : 'text-gain'}>
								{change === 'up' ? '▲' : '▼'}
								{t('cashflow.fromPrevious')}
								<Amount value={payment.previous} />
							</span>
						{/if}
						{#if converted === null && !(change && payment.previous !== null)}
							{everyName(payment.every)}
						{/if}
					</span>
				</span>
			{/if}
		</svelte:element>
		{#if !readOnly && ondismiss}
			<DropdownMenu.Root>
				<DropdownMenu.Trigger
					disabled={busyId !== null}
					aria-label={t('cashflow.recurringActionsAria', { name: payment.name })}
					class="inline-flex size-11 shrink-0 items-center justify-center rounded-control text-ink-muted transition-colors hover:bg-sunken hover:text-ink disabled:opacity-50 sm:size-7 dark:hover:bg-raised"
				>
					<MoreVertical class="size-4" aria-hidden="true" />
				</DropdownMenu.Trigger>
				<DropdownMenu.Portal>
					<DropdownMenu.Content
						align="end"
						sideOffset={4}
						class="z-50 min-w-40 rounded-control border border-line bg-raised p-1 shadow-float data-[state=open]:animate-in data-[state=open]:fade-in-0"
					>
						<DropdownMenu.Item
							disabled={busyId !== null}
							onSelect={() => void handleDismiss(payment.id)}
							class="flex min-h-11 cursor-default items-center gap-2 rounded-[calc(var(--radius-control)-2px)] px-2.5 py-2 text-small text-ink outline-none data-highlighted:bg-brand-soft sm:min-h-0 sm:py-1.5"
						>
							<X class="size-3.5 text-ink-muted" aria-hidden="true" />
							{t('cashflow.notRecurring')}
						</DropdownMenu.Item>
					</DropdownMenu.Content>
				</DropdownMenu.Portal>
			</DropdownMenu.Root>
		{/if}
	</li>
{/snippet}

<Panel title={t('cashflow.recurringTitle')} class="flex flex-col">
	{#if recurring.active.length}
		{#if recurring.monthly !== null}
			<p
				class="-mt-2 mb-4 flex items-baseline gap-1.5 text-figure font-medium tracking-tight text-ink tabular-nums"
			>
				<Amount value={recurring.monthly} places={0} currency={recurring.currency} />
				<span class="text-small font-normal tracking-normal text-ink-muted"
					>{t('cashflow.recurringPerMonth')}</span
				>
			</p>
		{:else}
			<p class="-mt-2 mb-4 text-small text-ink-secondary">
				{t('cashflow.recurringMissingRate')}
			</p>
		{/if}
	{/if}

	{#each recurring.errors as error (error)}
		<p class="mb-2 text-small text-caution" role="status">{error}</p>
	{/each}
	{#if actionError}
		<p class="mb-2 text-small text-caution" role="status">{actionError}</p>
	{/if}
	<div class="flex-1">
		{#if recurring.active.length}
			{@render tableHeader()}
			<ul>
				{#each recurring.active as payment (payment.id)}
					{@render line(payment, false)}
				{/each}
			</ul>
		{:else}
			<p class="text-body text-ink-secondary">{t('cashflow.recurringEmpty')}</p>
		{/if}
	</div>
	{#if hasFooter}
		<div class="mt-4 space-y-2 border-t border-line pt-3">
			{#if recurring.ended.length}
				<div>
					<button
						type="button"
						onclick={() => (ended = !ended)}
						aria-expanded={ended}
						class="-my-2 inline-flex min-h-11 items-center text-small text-brand hover:text-brand-hover sm:my-0 sm:min-h-0"
					>
						{t(ended ? 'cashflow.hideStopped' : 'cashflow.showStopped', {
							count: recurring.ended.length
						})}
					</button>
					{#if ended}
						<ul class="mt-2">
							{#each recurring.ended as payment (payment.id)}
								{@render line(payment, true)}
							{/each}
						</ul>
					{/if}
				</div>
			{/if}
			{#if !readOnly && recurring.dismissed.length}
				<div>
					<button
						type="button"
						onclick={() => (dismissedOpen = !dismissedOpen)}
						aria-expanded={dismissedOpen}
						class="-my-2 inline-flex min-h-11 items-center text-small text-brand hover:text-brand-hover sm:my-0 sm:min-h-0"
					>
						{t(dismissedOpen ? 'cashflow.hideDismissed' : 'cashflow.showDismissed', {
							count: recurring.dismissed.length
						})}
					</button>
					{#if dismissedOpen}
						<ul class="mt-2">
							{#each recurring.dismissed as item (item.id)}
								<li
									class="flex items-center justify-between gap-3 border-t border-line px-1.5 py-2.5 first:border-t-0"
								>
									<div class="min-w-0">
										<p class="flex min-w-0 items-center gap-2 text-body text-ink-secondary">
											<span class="truncate">{item.name}</span>
											{@render ownerBadge(item.owner)}
										</p>
										<p
											class="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-caption text-ink-muted"
										>
											<span class="truncate">{item.account}</span>
											<CadenceChip every={item.every} />
										</p>
									</div>
									{#if onrestore}
										<button
											type="button"
											disabled={busyId !== null}
											onclick={() => handleRestore(item.id)}
											aria-label={t('cashflow.restoreRecurringAria', { name: item.name })}
											class="inline-flex min-h-11 shrink-0 items-center gap-1 rounded-control px-2.5 text-small text-brand transition-colors hover:bg-sunken hover:text-brand-hover disabled:opacity-50 sm:min-h-7 dark:hover:bg-raised"
										>
											<RotateCcw class="size-3.5" aria-hidden="true" />
											{t('cashflow.restoreRecurring')}
										</button>
									{/if}
								</li>
							{/each}
						</ul>
					{/if}
				</div>
			{/if}
		</div>
	{/if}
</Panel>
