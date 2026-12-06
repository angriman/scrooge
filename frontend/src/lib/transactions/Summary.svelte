<!--
@component
Summary bar for the Transactions page: shows the matching row count and per-currency totals.
When all matching currencies are one-sided (or a single row), keeps concise "adds up to" prose;
when any currency has both inflows and outflows, displays per-currency In, Out, and Net totals
without redundant zero placeholders.
-->
<script lang="ts">
	import { money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CurrencyTotal } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { summarizeTotals } from './summary.js';

	interface Props {
		count: number;
		totals: readonly CurrencyTotal[];
	}

	let { count, totals }: Props = $props();

	const summary = $derived(summarizeTotals(totals));
	const countLabel = $derived(
		count === 1
			? t('transactions.countOne')
			: t('transactions.countMany', { count: money(String(count), 0) })
	);
</script>

{#if summary.detailed}
	<div
		class="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1.5 text-small text-ink-secondary"
		aria-live="polite"
	>
		<span class="font-medium whitespace-nowrap text-ink">{countLabel}</span>
		<div class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
			{#each summary.items as item (item.currency)}
				<span
					class={cn(
						'inline-flex flex-wrap items-baseline gap-x-2 gap-y-0.5',
						summary.items.length > 1 && 'rounded-control border border-line bg-sunken px-2 py-0.5'
					)}
				>
					{#if item.twoSided && item.moneyIn && item.moneyOut}
						<span class="whitespace-nowrap">
							{t('transactions.summaryIn')}{' '}
							<Amount value={item.moneyIn} currency={item.currency} class="text-gain" />
						</span>
						<span class="text-ink-muted" aria-hidden="true">·</span>
						<span class="whitespace-nowrap">
							{t('transactions.summaryOut')}{' '}
							<Amount value={item.moneyOut} currency={item.currency} class="text-ink" />
						</span>
						<span class="text-ink-muted" aria-hidden="true">·</span>
						<span class="whitespace-nowrap">
							{t('transactions.summaryNet')}{' '}
							<Amount value={item.net} currency={item.currency} class="text-ink" />
						</span>
					{:else if item.moneyIn}
						<span class="whitespace-nowrap">
							{t('transactions.summaryIn')}{' '}
							<Amount value={item.moneyIn} currency={item.currency} class="text-gain" />
						</span>
					{:else if item.moneyOut}
						<span class="whitespace-nowrap">
							{t('transactions.summaryOut')}{' '}
							<Amount value={item.moneyOut} currency={item.currency} class="text-ink" />
						</span>
					{:else}
						<span class="whitespace-nowrap">
							{t('transactions.summaryNet')}{' '}
							<Amount value={item.net} currency={item.currency} class="text-ink" />
						</span>
					{/if}
				</span>
			{/each}
		</div>
	</div>
{:else}
	<p class="min-w-0 text-small text-ink-secondary" aria-live="polite">
		<span class="font-medium text-ink">{countLabel}</span>
		{#if totals.length}
			<span class="ml-1">{t(count === 1 ? 'transactions.addUpToOne' : 'transactions.addUpTo')}</span
			>
			{#each totals as total, index (total.currency)}
				{#if index === 0}{' '}{:else if index === totals.length - 1}{' '}
					{t('common.andWord')}{' '}{:else},{' '}
				{/if}<Amount value={total.total} currency={total.currency} class="text-ink" />
			{/each}
		{/if}
	</p>
{/if}
