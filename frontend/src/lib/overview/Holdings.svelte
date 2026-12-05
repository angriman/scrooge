<!--
@component
The largest holdings, every account together: each by its readable name (and maturity for bills),
with its semantic asset colour and share of net worth, linking directly to the holding's detail
panel on the Investments page (or the Pensions section for Pillar 3a holdings).
-->
<script lang="ts">
	import LoaderCircle from '@lucide/svelte/icons/loader-circle';
	import { resolve } from '$app/paths';
	import { navigating } from '$app/state';
	import { assetColor, assetName } from '#lib/design/data.js';
	import { holdingDue, holdingName } from '#lib/holdings/names.js';
	import { holdingKey } from '#lib/holdings/returns.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Holding, HoldingsRest } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Share from '#lib/ui/Share.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { computeShareMetrics } from '#lib/ui/share.js';
	import type { Address } from '#lib/view.js';
	import { allHoldingsHref, holdingHref, isHeadedTo, visibleHoldings } from './holdings.js';

	interface Props {
		top: Holding[];
		rest: HoldingsRest | null;
		logos: Record<string, string>;
		currency: string;
		url: Address;
		/** Key of the holding currently open in the side panel, if any. */
		selected?: string | null;
		/** When supplied, clicking a row opens its details in-place instead of navigating away. */
		onchoose?: (holding: Holding) => void;
	}

	let { top, rest, logos, currency, url, selected = null, onchoose }: Props = $props();

	const investmentsBase = resolve('/investments');
	const allHref = $derived(allHoldingsHref(investmentsBase, url));
	const allBusy = $derived(isHeadedTo(navigating.to, allHref));
	const shown = $derived(visibleHoldings(top));
	const totalCount = $derived(top.length + (rest?.count ?? 0));
	const hasHidden = $derived(shown.length < totalCount);
	// A logo is worth a column only once one is kept; letters would repeat the name beside them.
	const withLogos = $derived(shown.some((holding) => logos[holding.symbol]));
</script>

{#snippet rowContent(holding: Holding, busy: boolean)}
	{@const color = assetColor(holding.asset)}
	{@const display = holdingName(holding)}
	{@const due = holdingDue(holding)}
	{@const shareMetrics = computeShareMetrics(holding.share)}
	{#if withLogos}
		{#if logos[holding.symbol]}
			<img
				src={logos[holding.symbol]}
				alt=""
				width="28"
				height="28"
				loading="lazy"
				class="size-7 shrink-0 rounded-control border border-line bg-panel object-contain p-0.5 dark:border-0 dark:bg-ink"
			/>
		{:else}
			<span class="size-7 shrink-0" aria-hidden="true"></span>
		{/if}
	{/if}
	<span class="min-w-0 flex-1">
		<span class="block truncate font-medium text-ink" title={display}>
			{display}
		</span>
		<span class="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-small text-ink-muted">
			<Swatch {color} class="size-2 rounded-full" />
			<span class="shrink-0 text-ink-secondary">{assetName(holding.asset)}</span>
			{#if due}<span class="shrink-0 text-ink-secondary">{due}</span>{/if}
			{#if display !== holding.symbol}<span class="truncate">{holding.symbol}</span>{/if}
		</span>
	</span>
	{#if busy}
		<LoaderCircle
			class="size-4 shrink-0 animate-spin text-ink-muted motion-reduce:animate-none"
			aria-hidden="true"
		/>
	{/if}
	{#if holding.share !== null}
		<Share share={holding.share} {color} showLabel class="hidden shrink-0 sm:inline-flex" />
	{/if}
	<span class="min-w-24 shrink-0 text-right">
		<Amount value={holding.value} {currency} places={0} />
		{#if shareMetrics.label !== null}
			<span
				class={cn(
					'block text-caption tabular-nums sm:hidden',
					shareMetrics.negative ? 'text-loss' : 'text-ink-muted'
				)}
			>
				{shareMetrics.label}
			</span>
		{/if}
	</span>
{/snippet}

<Panel
	title={hasHidden ? t('overview.largestHoldingsTitle') : t('overview.holdingsTitle')}
	class="flex flex-col lg:max-h-160"
>
	{#if shown.length === 0}
		<div class="flex flex-1 items-center justify-center">
			<p class="py-8 text-center text-body text-ink-muted">{t('overview.noHoldings')}</p>
		</div>
	{:else}
		<ul class="-mx-2 min-h-0 flex-1 overflow-y-auto px-2">
			{#each shown as holding (holdingKey(holding))}
				{@const key = holdingKey(holding)}
				{@const active = selected === key}
				{@const href = holdingHref(investmentsBase, url, holding)}
				{@const busy = !onchoose && isHeadedTo(navigating.to, href)}
				<li id="overview-holding-{key}" class="border-t border-line first:border-t-0">
					{#if onchoose}
						<button
							type="button"
							aria-haspopup="dialog"
							aria-expanded={active}
							onclick={() => onchoose(holding)}
							class={cn(
								'flex w-full items-center gap-3 rounded-control px-2 py-2 text-left transition-colors',
								active ? 'bg-brand-soft' : 'hover:bg-sunken dark:hover:bg-raised'
							)}
						>
							{@render rowContent(holding, false)}
						</button>
					{:else}
						<a
							{href}
							data-sveltekit-preload-data="hover"
							aria-busy={busy || undefined}
							class={cn(
								'flex items-center gap-3 rounded-control px-2 py-2 transition-colors hover:bg-sunken dark:hover:bg-raised',
								busy && 'cursor-progress bg-sunken dark:bg-raised'
							)}
						>
							{@render rowContent(holding, busy)}
						</a>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}

	<div
		class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3 text-small"
	>
		{#if hasHidden}
			<span class="text-ink-secondary">
				{t('overview.holdingsCount', { shown: shown.length, total: totalCount })}
			</span>
		{:else}
			<span></span>
		{/if}
		<a
			href={allHref}
			data-sveltekit-preload-data="hover"
			aria-busy={allBusy || undefined}
			class="-my-2 inline-flex min-h-11 items-center gap-1 whitespace-nowrap font-medium text-brand hover:text-brand-hover sm:my-0 sm:min-h-0"
		>
			{t('overview.allHoldingsLink')}{#if allBusy}<LoaderCircle
					class="size-3.5 animate-spin motion-reduce:animate-none"
					aria-hidden="true"
				/>{:else}<span aria-hidden="true">→</span>{/if}
		</a>
	</div>
</Panel>
