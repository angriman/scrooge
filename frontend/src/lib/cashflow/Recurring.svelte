<!--
@component
The payments that come back at a steady pace, subscriptions among them: what the active ones
cost a month together, then each, the most a month first, with when it is next due and whether
its price changed. Those that stopped are folded below. Each opens its transactions, when its
name finds them alone.
-->
<script lang="ts">
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import X from '@lucide/svelte/icons/x';
	import { dayOfYear, day } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Recurring, RecurringPayment } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { everyName, isNew, priceChange } from './recurring.js';

	interface Props {
		recurring: Recurring;
		/** The address of the transactions with `changes`. */
		transactions: (changes: Record<string, string>) => string;
		readOnly?: boolean;
		ondismiss?: (id: string) => Promise<void>;
		onrestore?: (id: string) => Promise<void>;
	}

	let { recurring, transactions, readOnly = false, ondismiss, onrestore }: Props = $props();
	let ended = $state(false);
	let dismissedOpen = $state(false);
	let busyId = $state<string | null>(null);
	let actionError = $state<string | null>(null);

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
	<li class="flex items-center gap-2">
		<!-- A name other payees of the account share would list their rows too: no link then. -->
		<svelte:element
			this={payment.alone ? 'a' : 'div'}
			href={payment.alone
				? transactions({ merchant: payment.name, account: payment.account, owner: payment.owner })
				: undefined}
			class={[
				'grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-0.5 rounded-control px-1 py-2',
				payment.alone && 'hover:bg-sunken'
			]}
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
				class="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-caption text-ink-muted"
			>
				{#if payment.category}
					<span
						class="inline-flex max-w-full items-center truncate rounded-full bg-sunken px-2 py-px text-ink-secondary"
					>
						{payment.category}
					</span>
				{/if}
				<span class="truncate">
					{t(
						payment.every === 'monthly' ? 'cashflow.recurringMonthly' : 'cashflow.recurringYearly'
					)}
					·
					{stopped
						? t('cashflow.lastPaid', { date: day(payment.last) })
						: t('cashflow.nextDue', { date: dayOfYear(payment.next) })}
				</span>
			</span>
			<span class="text-right text-caption whitespace-nowrap text-ink-muted">
				{#if change && payment.previous !== null}
					<span class={change === 'up' ? 'text-caution' : 'text-gain'}>
						{change === 'up' ? '▲' : '▼'}
						{t('cashflow.fromPrevious')}
						<Amount value={payment.previous} />
					</span>
				{:else}
					{everyName(payment.every)}
				{/if}
			</span>
		</svelte:element>
		{#if !readOnly && ondismiss}
			<button
				type="button"
				disabled={busyId !== null}
				onclick={() => handleDismiss(payment.id)}
				title={t('cashflow.dismissRecurringTitle', { name: payment.name })}
				aria-label={t('cashflow.dismissRecurringAria', { name: payment.name })}
				class="inline-flex min-h-11 shrink-0 items-center gap-1 rounded-control px-2 text-caption text-ink-muted transition-colors hover:bg-sunken hover:text-ink disabled:opacity-50 sm:min-h-7"
			>
				<X class="size-3.5" aria-hidden="true" />
				<span class="hidden sm:inline">{t('cashflow.notRecurring')}</span>
			</button>
		{/if}
	</li>
{/snippet}

<Panel title={t('cashflow.recurringTitle')} note={t('cashflow.recurringNote')}>
	{#each recurring.errors as error (error)}
		<p class="mb-2 text-small text-caution" role="status">{error}</p>
	{/each}
	{#if actionError}
		<p class="mb-2 text-small text-caution" role="status">{actionError}</p>
	{/if}
	{#if recurring.active.length}
		<p class="mb-2 text-body text-ink-secondary">
			{#if recurring.monthly !== null}
				<Amount
					value={recurring.monthly}
					places={0}
					currency={recurring.currency}
					class="text-title font-medium text-ink"
				/>
				{t('cashflow.aMonthTogether')}
			{:else}
				{t('cashflow.recurringMissingRate')}
			{/if}
		</p>
		<ul class="divide-y divide-line">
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
				<ul class="mt-2 divide-y divide-line">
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
				<ul class="mt-2 divide-y divide-line">
					{#each recurring.dismissed as item (item.id)}
						<li class="flex items-center justify-between gap-3 py-2">
							<div class="min-w-0">
								<p class="truncate text-body text-ink-secondary">{item.name}</p>
								<p class="truncate text-caption text-ink-muted">
									{t(
										item.every === 'monthly'
											? 'cashflow.recurringMonthly'
											: 'cashflow.recurringYearly'
									)} · {item.account}
								</p>
							</div>
							{#if onrestore}
								<button
									type="button"
									disabled={busyId !== null}
									onclick={() => handleRestore(item.id)}
									aria-label={t('cashflow.restoreRecurringAria', { name: item.name })}
									class="inline-flex min-h-11 shrink-0 items-center gap-1 rounded-control px-2.5 text-small text-brand transition-colors hover:bg-sunken hover:text-brand-hover disabled:opacity-50 sm:min-h-7"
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
