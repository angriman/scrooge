<!--
@component
Compact contextual market-price freshness `(i)` popover and optional manual `RefreshCw` icon
button rendered beside "As of <date>" in Overview and Investments hero headers.
-->
<script lang="ts">
	import Info from '@lucide/svelte/icons/info';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import { Popover } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Day, PricesStatusSummary } from '#lib/types.js';
	import PriceFreshnessDetails from './PriceFreshnessDetails.svelte';
	import { cn } from './cn.js';

	interface Props {
		/** Latest stored market close or FX rate date (`null` when no prices are stored yet). */
		latestPriceDate?: Day | null;
		/** Persisted market-data refresh settings and last-check timestamps. */
		status?: PricesStatusSummary | null;
		/** Whether manual price refreshes are allowed (`!read_only && session.prices`). */
		canFetch?: boolean;
		/** True while either a manual or background market refresh is in flight. */
		refreshing?: boolean;
		/** Optional extra explanation shown under the valuation date (e.g. Overview statement floor). */
		statementNote?: string | null;
		/** Link to Settings -> System to adjust automatic market-data updates. */
		settingsHref?: string;
		/** Triggered when clicking the manual refresh icon button. */
		onrefresh?: () => void;
		/** Optional deterministic clock override for relative-age formatting in tests. */
		now?: Date | number;
		/** Optional deterministic time zone override for timestamp formatting in tests. */
		timeZone?: string;
	}

	let {
		latestPriceDate = null,
		status = null,
		canFetch = false,
		refreshing = false,
		statementNote = null,
		settingsHref,
		onrefresh,
		now,
		timeZone
	}: Props = $props();

	let open = $state(false);

	function handleRefresh() {
		if (refreshing || !canFetch) return;
		onrefresh?.();
	}
</script>

<Popover.Root bind:open>
	<Popover.Trigger
		type="button"
		aria-label={t('prices.freshnessInfoAria')}
		class="-my-2 inline-flex size-11 shrink-0 items-center justify-center rounded-full text-ink-muted transition-colors hover:bg-sunken hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:size-6"
	>
		<Info class="size-3.5" aria-hidden="true" />
	</Popover.Trigger>
	<Popover.Portal>
		<Popover.Content
			sideOffset={6}
			collisionPadding={12}
			align="end"
			class="z-50 w-72 max-w-[calc(100vw-1.5rem)] rounded-panel border border-line bg-raised p-3 text-left text-caption leading-relaxed text-ink-secondary shadow-float"
		>
			<PriceFreshnessDetails
				{latestPriceDate}
				{status}
				{statementNote}
				{settingsHref}
				onnavigate={() => (open = false)}
				{now}
				{timeZone}
			/>
		</Popover.Content>
	</Popover.Portal>
</Popover.Root>

{#if canFetch}
	<button
		type="button"
		aria-label={refreshing ? t('prices.refreshingAria') : t('prices.refreshNowAria')}
		title={refreshing ? t('prices.refreshingAria') : t('prices.refreshNowAria')}
		aria-busy={refreshing || undefined}
		onclick={handleRefresh}
		class={cn(
			'-my-2 inline-flex size-11 shrink-0 items-center justify-center rounded-full text-ink-muted transition-colors hover:bg-sunken hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:size-6',
			refreshing && 'cursor-wait text-brand'
		)}
	>
		<RefreshCw
			class={cn('size-3.5', refreshing && 'animate-spin motion-reduce:animate-none')}
			aria-hidden="true"
		/>
	</button>
{/if}
