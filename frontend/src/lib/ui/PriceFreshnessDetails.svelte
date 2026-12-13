<!--
@component
Popover body for market-price freshness details: valuation date, optional statement coverage note,
last checked time, auto-refresh schedule with Settings link, and any last background error.
-->
<script lang="ts">
	import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
	import { day, formatRelativeAge, formatTimestamp } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import { pricesAutoRefreshLabel } from '#lib/prices.js';
	import type { Day, PricesStatusSummary } from '#lib/types.js';

	interface Props {
		latestPriceDate?: Day | null;
		status?: PricesStatusSummary | null;
		statementNote?: string | null;
		settingsHref?: string;
		onnavigate?: () => void;
		now?: Date | number;
		timeZone?: string;
	}

	let {
		latestPriceDate = null,
		status = null,
		statementNote = null,
		settingsHref,
		onnavigate,
		now,
		timeZone
	}: Props = $props();

	const lastCheckedRelative = $derived(
		status?.last_checked_at ? formatRelativeAge(status.last_checked_at, { now, timeZone }) : null
	);
	const lastCheckedExact = $derived(
		status?.last_checked_at ? formatTimestamp(status.last_checked_at, { timeZone }) : undefined
	);
	const autoLabel = $derived(status ? pricesAutoRefreshLabel(status) : null);
</script>

<p class="font-medium text-ink tabular-nums">
	{latestPriceDate
		? t('prices.pricesThrough', { date: day(latestPriceDate) })
		: t('prices.noPricesStored')}
</p>
{#if statementNote}
	<p class="mt-1 text-ink-secondary">{statementNote}</p>
{/if}

<div class="mt-2 space-y-1 border-t border-line pt-2">
	<p class="tabular-nums" title={lastCheckedExact}>
		{lastCheckedRelative
			? t('prices.lastChecked', { time: lastCheckedRelative })
			: t('prices.notCheckedYet')}
	</p>
	{#if autoLabel}
		<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
			<span>{autoLabel}</span>
			{#if settingsHref}
				<a
					href={settingsHref}
					onclick={() => onnavigate?.()}
					class="-my-2 inline-flex min-h-11 items-center gap-0.5 font-medium text-brand transition-colors hover:text-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:min-h-0"
				>
					{t('prices.configureInSettings')}<span aria-hidden="true">→</span>
				</a>
			{/if}
		</div>
	{/if}
</div>

{#if status?.last_error}
	<div
		class="mt-2 flex items-start gap-1.5 rounded-control border border-caution/30 bg-caution-soft px-2.5 py-2 text-ink"
	>
		<TriangleAlert class="mt-0.5 size-3.5 shrink-0 text-caution" aria-hidden="true" />
		<span class="min-w-0 [overflow-wrap:anywhere]">{status.last_error}</span>
	</div>
{/if}
