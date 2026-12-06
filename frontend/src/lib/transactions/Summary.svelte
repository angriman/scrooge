<!--
@component
Summary bar for the Transactions page: shows the matching row count and per-currency totals.
When all matching currencies have at most one breakdown part (e.g. one-sided regular flows or
transfer-only results), keeps concise "adds up to" prose; when a single currency has multiple
parts, keeps In / Out / Transfers / Net inline beside the count; when multiple currencies are
shown in detailed mode, stacks one currency per row in an aligned table underneath the count
without zero placeholders.
-->
<script lang="ts">
	import { currencySymbol, money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CurrencyTotal } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { hasNonZero, summarizeTotals } from './summary.js';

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

{#if summary.detailed && summary.items.length > 1}
	<div class="min-w-0 text-small text-ink-secondary" aria-live="polite">
		<p class="font-medium whitespace-nowrap text-ink sm:flex sm:min-h-8 sm:items-center">
			{countLabel}
		</p>
		<div class="mt-1.5 max-w-full overflow-x-auto">
			<table class="border-collapse text-small tabular-nums">
				<thead>
					<tr class="border-b border-line text-caption text-ink-muted">
						<th scope="col" class="pb-1 text-left font-normal">
							<span class="sr-only">{t('transactions.colCurrency')}</span>
						</th>
						<th scope="col" class="pb-1 pl-4 text-right font-normal whitespace-nowrap sm:pl-6">
							{t('transactions.summaryIn')}
						</th>
						<th scope="col" class="pb-1 pl-4 text-right font-normal whitespace-nowrap sm:pl-6">
							{t('transactions.summaryOut')}
						</th>
						{#if summary.hasTransfers}
							<th scope="col" class="pb-1 pl-4 text-right font-normal whitespace-nowrap sm:pl-6">
								{t('transactions.summaryTransfers')}
							</th>
						{/if}
						<th scope="col" class="pb-1 pl-4 text-right font-normal whitespace-nowrap sm:pl-6">
							{t('transactions.summaryNet')}
						</th>
					</tr>
				</thead>
				<tbody>
					{#each summary.items as item, index (item.currency)}
						{@const pad = index === 0 ? 'pt-1.5 pb-0.5' : 'py-0.5'}
						<tr>
							<th
								scope="row"
								class="{pad} text-left text-caption font-medium whitespace-nowrap text-ink-secondary"
							>
								{currencySymbol(item.currency)}
							</th>
							<td class="{pad} pl-4 text-right whitespace-nowrap sm:pl-6">
								{#if item.moneyIn}
									<Amount value={item.moneyIn} class="text-gain" />
								{/if}
							</td>
							<td class="{pad} pl-4 text-right whitespace-nowrap sm:pl-6">
								{#if item.moneyOut}
									<Amount value={item.moneyOut} class="text-ink" />
								{/if}
							</td>
							{#if summary.hasTransfers}
								<td class="{pad} pl-4 text-right whitespace-nowrap sm:pl-6">
									{#if item.transfers !== null}
										<Amount
											value={item.transfers}
											sign={hasNonZero(item.transfers)}
											class="text-ink-secondary"
										/>
									{/if}
								</td>
							{/if}
							<td class="{pad} pl-4 text-right whitespace-nowrap sm:pl-6">
								{#if item.multiPart || (!item.moneyIn && !item.moneyOut && item.transfers === null)}
									<Amount value={item.net} class="text-ink" />
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</div>
{:else if summary.detailed}
	{@const item = summary.items[0]}
	<div
		class="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1.5 text-small text-ink-secondary sm:min-h-8 sm:py-[7px]"
		aria-live="polite"
	>
		<span class="font-medium whitespace-nowrap text-ink">{countLabel}</span>
		{#if item?.multiPart}
			<span class="inline-flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
				{#if item.moneyIn}
					<span class="whitespace-nowrap">
						{t('transactions.summaryIn')}{' '}
						<Amount value={item.moneyIn} currency={item.currency} class="text-gain" />
					</span>
				{/if}
				{#if item.moneyOut}
					{#if item.moneyIn}<span class="text-ink-muted" aria-hidden="true">·</span>{/if}
					<span class="whitespace-nowrap">
						{t('transactions.summaryOut')}{' '}
						<Amount value={item.moneyOut} currency={item.currency} class="text-ink" />
					</span>
				{/if}
				{#if item.transfers !== null}
					{#if item.moneyIn || item.moneyOut}<span class="text-ink-muted" aria-hidden="true">·</span
						>{/if}
					<span class="whitespace-nowrap">
						{t('transactions.summaryTransfers')}{' '}
						<Amount
							value={item.transfers}
							currency={item.currency}
							sign={hasNonZero(item.transfers)}
							class="text-ink-secondary"
						/>
					</span>
				{/if}
				<span class="text-ink-muted" aria-hidden="true">·</span>
				<span class="whitespace-nowrap">
					{t('transactions.summaryNet')}{' '}
					<Amount value={item.net} currency={item.currency} class="text-ink" />
				</span>
			</span>
		{/if}
	</div>
{:else}
	<p class="min-w-0 text-small text-ink-secondary sm:min-h-8 sm:py-[7px]" aria-live="polite">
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
