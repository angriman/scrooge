<script lang="ts">
	import type { Snippet } from 'svelte';
	import { currencySymbol, money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CurrencyTotal } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { hasNonZero, summarizeTotals, summaryView } from './summary.js';

	interface Props {
		count: number;
		totals: readonly CurrencyTotal[];
		actions?: Snippet;
	}

	let { count, totals, actions }: Props = $props();

	const view = $derived(summaryView(summarizeTotals(totals)));
	const countLabel = $derived(
		count === 1
			? t('transactions.countOne')
			: t('transactions.countMany', { count: money(String(count), 0) })
	);
</script>

<div class="rounded-panel border border-line bg-panel px-4 py-3" aria-live="polite">
	<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
		{#if view.mode === 'grid'}
			<p class="text-small font-medium whitespace-nowrap text-ink">{countLabel}</p>
		{:else if view.mode === 'inline'}
			{@const item = view.item}
			<div
				class="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1 text-small text-ink-secondary"
			>
				<span class="font-medium whitespace-nowrap text-ink">{countLabel}</span>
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
						{#if item.moneyIn || item.moneyOut}<span class="text-ink-muted" aria-hidden="true"
								>·</span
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
			</div>
		{:else}
			<p class="min-w-0 text-small text-ink-secondary">
				<span class="font-medium text-ink">{countLabel}</span>
				{#if view.items.length}
					<span class="ml-1"
						>{t(count === 1 ? 'transactions.addUpToOne' : 'transactions.addUpTo')}</span
					>
					{#each view.items as item, index (item.currency)}
						{#if index === 0}{' '}{:else if index === view.items.length - 1}{' '}
							{t('common.andWord')}{' '}{:else},{' '}
						{/if}<Amount value={item.net} currency={item.currency} class="text-ink" />
					{/each}
				{/if}
			</p>
		{/if}

		{#if actions}
			<div class="flex flex-wrap items-center gap-2 sm:shrink-0">
				{@render actions()}
			</div>
		{/if}
	</div>

	{#if view.mode === 'grid'}
		{@const listClass =
			view.items.length === 2
				? 'grid grid-cols-1 divide-y divide-line md:grid-cols-2 md:divide-x md:divide-y-0'
				: view.items.length === 3
					? 'grid grid-cols-1 divide-y divide-line md:grid-cols-3 md:divide-x md:divide-y-0'
					: 'grid grid-cols-1 divide-y divide-line md:grid-cols-2 md:gap-x-6 md:gap-y-3 md:divide-y-0 lg:grid-cols-3'}
		{@const itemClass =
			view.items.length <= 3
				? 'py-2.5 first:pt-0 last:pb-0 md:px-4 md:py-0 md:first:pl-0 md:last:pr-0'
				: 'py-2.5 first:pt-0 last:pb-0 md:py-0'}
		<ul class="mt-3 border-t border-line pt-3 {listClass}">
			{#each view.items as item (item.currency)}
				<li class={itemClass}>
					<div class="flex items-baseline justify-between gap-2">
						<span class="text-caption font-medium text-ink-secondary"
							>{currencySymbol(item.currency)}</span
						>
						<span class="inline-flex items-baseline gap-1.5 whitespace-nowrap">
							<span class="text-caption text-ink-muted">{t('transactions.summaryNet')}</span>
							<Amount value={item.net} class="text-body font-medium text-ink" />
						</span>
					</div>
					{#if item.moneyIn || item.moneyOut || item.transfers !== null}
						<div
							class="mt-1.5 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-caption text-ink-secondary tabular-nums"
						>
							{#if item.moneyIn}
								<span class="whitespace-nowrap">
									<span class="text-ink-muted">{t('transactions.summaryIn')}</span>{' '}
									<Amount value={item.moneyIn} class="text-gain" />
								</span>
							{/if}
							{#if item.moneyOut}
								<span class="whitespace-nowrap">
									<span class="text-ink-muted">{t('transactions.summaryOut')}</span>{' '}
									<Amount value={item.moneyOut} class="text-ink" />
								</span>
							{/if}
							{#if item.transfers !== null}
								<span class="whitespace-nowrap">
									<span class="text-ink-muted">{t('transactions.summaryTransfers')}</span>{' '}
									<Amount
										value={item.transfers}
										sign={hasNonZero(item.transfers)}
										class="text-ink-secondary"
									/>
								</span>
							{/if}
						</div>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}
</div>
