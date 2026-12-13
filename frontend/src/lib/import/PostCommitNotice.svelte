<!--
@component
Post-commit confirmation banner for `/import`: announces how many statements were committed,
links cleanly to Overview and Transactions (preserving owner/currency scope), and offers an
inline on-demand Fetch prices action when market prices are enabled and the app is writable.
-->
<script lang="ts">
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { PriceFeedback } from '#lib/prices.js';
	import Button from '#lib/ui/Button.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import PriceFeedbackNotice from '#lib/ui/PriceFeedbackNotice.svelte';
	import { cn } from '#lib/ui/cn.js';

	interface Props {
		/** Number of statements just committed (0 shows the nothing-staged message only). */
		committed: number;
		/** Scoped link to Overview (`/app`, preserving non-empty owner/currency). */
		overviewHref: string;
		/** Scoped link to Transactions (`/app/transactions`, preserving non-empty owner/currency). */
		transactionsHref: string;
		/** Whether the app can fetch market prices (writable + price source configured). */
		canFetchPrices: boolean;
		/** Whether an on-demand price fetch is currently in flight. */
		fetchingPrices: boolean;
		/** Result summary or error from the latest price fetch in this post-commit flow. */
		priceFeedback: PriceFeedback | null;
		/** Triggered when clicking the inline Fetch prices button. */
		onfetchprices: () => void;
		class?: string;
	}

	let {
		committed,
		overviewHref,
		transactionsHref,
		canFetchPrices,
		fetchingPrices,
		priceFeedback,
		onfetchprices,
		class: className
	}: Props = $props();

	function handleFetchClick() {
		if (fetchingPrices) return;
		onfetchprices();
	}
</script>

<div class={cn('space-y-2', className)}>
	<Notice tone="gain" icon={CircleCheck} role="status" class="items-start sm:items-center">
		<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
			<span class="min-w-0 text-body">
				{committed > 0
					? t(committed === 1 ? 'import.oneCommitted' : 'import.manyCommitted', {
							count: committed
						})
					: t('import.nothingStagedToCommit')}
			</span>
			{#if committed > 0}
				<div class="flex flex-wrap items-center gap-x-4 gap-y-1">
					{#if canFetchPrices}
						<Button
							variant="secondary"
							size="sm"
							aria-busy={fetchingPrices || undefined}
							aria-disabled={fetchingPrices || undefined}
							onclick={handleFetchClick}
							class={cn(
								'focus:outline-none focus-visible:ring-2 focus-visible:ring-focus',
								fetchingPrices ? 'cursor-wait opacity-70' : 'cursor-pointer'
							)}
						>
							<RefreshCw
								class={cn(
									'size-3.5 shrink-0',
									fetchingPrices && 'animate-spin motion-reduce:animate-none'
								)}
								aria-hidden="true"
							/>
							{fetchingPrices ? t('prices.fetching') : t('prices.fetchLatest')}
						</Button>
					{/if}
					<a
						href={overviewHref}
						class="inline-flex min-h-11 items-center rounded-control text-small font-medium whitespace-nowrap text-brand transition-colors hover:text-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:min-h-0"
					>
						{t('import.seeOverview')}
					</a>
					<a
						href={transactionsHref}
						class="inline-flex min-h-11 items-center rounded-control text-small font-medium whitespace-nowrap text-brand transition-colors hover:text-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:min-h-0"
					>
						{t('import.seeTransactions')}
					</a>
				</div>
			{/if}
		</div>
	</Notice>

	{#if committed > 0 && priceFeedback}
		<PriceFeedbackNotice feedback={priceFeedback} />
	{/if}
</div>
