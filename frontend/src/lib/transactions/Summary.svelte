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
	function gridListClass(total: number): string {
		if (total === 2) {
			return 'grid grid-cols-1 divide-y divide-line md:grid-cols-2 md:divide-x md:divide-y-0';
		}
		if (total === 3) {
			return 'grid grid-cols-1 divide-y divide-line md:grid-cols-3 md:divide-x md:divide-y-0';
		}
		if (total === 4) {
			return 'grid grid-cols-1 divide-y divide-line sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4';
		}
		return 'grid grid-cols-1 gap-2.5 p-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4';
	}

	function gridItemClass(total: number, index: number): string {
		if (total <= 3) return 'px-4 py-3';
		if (total === 4) {
			if (index === 0) return 'px-4 py-3 sm:border-r sm:border-line';
			if (index === 1) return 'px-4 py-3 lg:border-r lg:border-line';
			if (index === 2) return 'px-4 py-3 sm:border-t sm:border-r sm:border-line lg:border-t-0';
			return 'px-4 py-3 sm:border-t sm:border-line lg:border-t-0';
		}
		return 'rounded-control border border-line bg-sunken/50 px-3.5 py-2.5 dark:bg-page/60';
	}
</script>

<div class="overflow-hidden rounded-panel border border-line bg-panel" aria-live="polite">
	<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 py-3">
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
		<ul class="border-t border-line {gridListClass(view.items.length)}">
			{#each view.items as item, index (item.currency)}
				<li class={gridItemClass(view.items.length, index)}>
					<div class="flex items-center justify-between gap-2">
						<span
							class="inline-flex min-w-6 items-center justify-center rounded-control bg-sunken px-1.5 py-0.5 text-caption font-semibold text-ink dark:bg-raised"
						>
							{currencySymbol(item.currency)}
						</span>
						<span class="inline-flex items-baseline gap-1.5 whitespace-nowrap tabular-nums">
							<span class="text-caption text-ink-muted">{t('transactions.summaryNet')}</span>
							<Amount value={item.net} class="text-body font-medium text-ink" />
						</span>
					</div>
					{#if item.moneyIn || item.moneyOut || item.transfers !== null}
						<dl class="mt-2.5 space-y-1 text-caption tabular-nums">
							{#if item.moneyIn}
								<div class="flex items-baseline justify-between gap-3">
									<dt class="text-ink-muted">{t('transactions.summaryIn')}</dt>
									<dd class="whitespace-nowrap">
										<Amount value={item.moneyIn} class="text-gain" />
									</dd>
								</div>
							{/if}
							{#if item.moneyOut}
								<div class="flex items-baseline justify-between gap-3">
									<dt class="text-ink-muted">{t('transactions.summaryOut')}</dt>
									<dd class="whitespace-nowrap">
										<Amount value={item.moneyOut} class="text-ink" />
									</dd>
								</div>
							{/if}
							{#if item.transfers !== null}
								<div class="flex items-baseline justify-between gap-3">
									<dt class="text-ink-muted">{t('transactions.summaryTransfers')}</dt>
									<dd class="whitespace-nowrap">
										<Amount
											value={item.transfers}
											sign={hasNonZero(item.transfers)}
											class="text-ink-secondary"
										/>
									</dd>
								</div>
							{/if}
						</dl>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}
</div>
