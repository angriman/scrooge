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
	import { day, dayOfYear } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Recurring, RecurringPayment } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import CadenceChip from '#lib/ui/CadenceChip.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { convertedAmount, everyName, isNew, priceChange } from './recurring.js';

	interface Props {
		recurring: Recurring;
		/** The address of the transactions with `changes`. */
		transactions: (changes: Record<string, string>) => string;
		readOnly?: boolean;
		/** Single-column layout when paired side-by-side with WhoPaid on desktop. */
		compact?: boolean;
		ondismiss?: (id: string) => Promise<void>;
		onrestore?: (id: string) => Promise<void>;
	}

	let {
		recurring,
		transactions,
		readOnly = false,
		compact = false,
		ondismiss,
		onrestore
	}: Props = $props();
	let ended = $state(false);
	let dismissedOpen = $state(false);
	let busyId = $state<string | null>(null);
	let actionError = $state<string | null>(null);

	const listClass = $derived(cn('grid grid-cols-1', !compact && 'lg:grid-cols-2 lg:gap-x-8'));
	const itemClass = $derived(
		cn('border-t border-line first:border-t-0', !compact && 'lg:[&:nth-child(2)]:border-t-0')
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

{#snippet line(payment: RecurringPayment, stopped: boolean)}
	{@const change = priceChange(payment)}
	{@const converted = convertedAmount(payment, recurring.currency)}
	<li class={cn('flex items-center gap-1', itemClass)}>
		<!-- A name other payees of the account share would list their rows too: no link then. -->
		<svelte:element
			this={payment.alone ? 'a' : 'div'}
			href={payment.alone
				? transactions({ merchant: payment.name, account: payment.account, owner: payment.owner })
				: undefined}
			class={cn(
				'grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 rounded-control px-1.5 py-2.5 transition-colors',
				payment.alone && 'hover:bg-sunken dark:hover:bg-raised'
			)}
		>
			<span class="flex min-w-0 items-center gap-2 text-body text-ink">
				<span class="truncate">{payment.name}</span>
				{#if !stopped && isNew(payment, recurring.through)}
					<span class="shrink-0 rounded-control bg-brand-soft px-1.5 text-caption text-brand"
						>{t('cashflow.recurringNew')}</span
					>
				{/if}
			</span>
			<span class="text-right text-body text-ink">
				<Amount value={payment.amount} currency={payment.currency} />
			</span>
			<span
				class="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1 text-caption text-ink-muted"
			>
				<span class="whitespace-nowrap">
					{stopped
						? t('cashflow.lastPaid', { date: day(payment.last) })
						: t('cashflow.nextDue', { date: dayOfYear(payment.next) })}
				</span>
				<CadenceChip every={payment.every} />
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

<Panel title={t('cashflow.recurringTitle')}>
	{#each recurring.errors as error (error)}
		<p class="mb-2 text-small text-caution" role="status">{error}</p>
	{/each}
	{#if actionError}
		<p class="mb-2 text-small text-caution" role="status">{actionError}</p>
	{/if}
	{#if recurring.active.length}
		<p class="mb-3 text-body text-ink-secondary">
			{#if recurring.monthly !== null}
				<Amount
					value={recurring.monthly}
					places={0}
					currency={recurring.currency}
					class="text-title font-medium text-ink"
				/>
				{t('cashflow.recurringPerMonth')}
			{:else}
				{t('cashflow.recurringMissingRate')}
			{/if}
		</p>
		<ul class={listClass}>
			{#each recurring.active as payment (payment.id)}
				{@render line(payment, false)}
			{/each}
		</ul>
	{:else}
		<p class="text-body text-ink-secondary">{t('cashflow.recurringEmpty')}</p>
	{/if}
	{#if recurring.ended.length}
		<div>
			<button
				type="button"
				onclick={() => (ended = !ended)}
				aria-expanded={ended}
				class="mt-1 inline-flex min-h-11 items-center text-small text-brand hover:text-brand-hover sm:mt-3 sm:min-h-0"
			>
				{t(ended ? 'cashflow.hideStopped' : 'cashflow.showStopped', {
					count: recurring.ended.length
				})}
			</button>
			{#if ended}
				<ul class={cn('mt-2', listClass)}>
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
				class="mt-1 inline-flex min-h-11 items-center text-small text-brand hover:text-brand-hover sm:mt-3 sm:min-h-0"
			>
				{t(dismissedOpen ? 'cashflow.hideDismissed' : 'cashflow.showDismissed', {
					count: recurring.dismissed.length
				})}
			</button>
			{#if dismissedOpen}
				<ul class={cn('mt-2', listClass)}>
					{#each recurring.dismissed as item (item.id)}
						<li class={cn('flex items-center justify-between gap-3 px-1.5 py-2.5', itemClass)}>
							<div class="min-w-0">
								<p class="truncate text-body text-ink-secondary">{item.name}</p>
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
</Panel>
