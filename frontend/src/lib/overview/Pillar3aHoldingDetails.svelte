<!--
@component
Pillar 3a holding summary inside Overview's side panel: total value and share of net worth,
per-account YTD breakdown when pensions are loaded, and a drill-down link to Investments.
-->
<script lang="ts">
	import { currencySymbol, percent, signed, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import {
		changeOf,
		described as describedPension,
		measuredOver,
		shownRange
	} from '#lib/investments/pensions.js';
	import type { Holding, Pension } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { directionTone } from '#lib/ui/tone.js';

	interface Props {
		holding: Holding;
		currency: string;
		pensionCurrency: string;
		accounts: readonly Pension[];
		showPeople: boolean;
		loading: boolean;
		error: string | null;
		investmentsHref: string;
	}

	let {
		holding,
		currency,
		pensionCurrency,
		accounts,
		showPeople,
		loading,
		error,
		investmentsHref
	}: Props = $props();

	const pillar3aRange = $derived(accounts.length ? shownRange(accounts, 'ytd') : ('ytd' as const));
	const hasPillar3aMiddle = $derived(Boolean(loading || error || accounts.length > 0));
</script>

<div class="space-y-5">
	<div class="flex flex-wrap items-baseline justify-between gap-3 border-b border-line pb-4">
		<Amount
			value={holding.value}
			{currency}
			places={0}
			class="text-figure font-medium tracking-tight text-ink"
		/>
		{#if holding.share !== null}
			<span class="text-small text-ink-secondary tabular-nums">
				{t('overview.shareOfNetWorth', { percent: percent(holding.share) })}
			</span>
		{/if}
	</div>

	{#if loading}
		<p class="text-small text-ink-muted">{t('overview.loadingHoldingDetails')}</p>
	{:else if error}
		<p class="text-small text-caution" role="status">{error}</p>
	{:else if accounts.length > 0}
		<div>
			<h3 class="mb-2 text-small font-medium text-ink-secondary">{t('pensions.title')}</h3>
			<ul class="divide-y divide-line border-t border-line">
				{#each accounts as pension (`${pension.owner}|${pension.account}`)}
					{@const measured = measuredOver(pension, pillar3aRange)}
					{@const change = changeOf(pension, pillar3aRange)}
					<li class="flex items-baseline justify-between gap-3 py-2.5 text-small">
						<span class="min-w-0">
							<span class="block truncate font-medium text-ink">{pension.account}</span>
							<span class="block truncate text-caption text-ink-muted">
								{describedPension(pension, showPeople, pensionCurrency)}
							</span>
						</span>
						<span class="shrink-0 text-right tabular-nums">
							<Amount
								value={measured.end}
								currency={pensionCurrency}
								places={0}
								class="block font-medium text-ink"
							/>
							{#if measured.twr !== null || change !== null}
								<span class="block text-caption">
									{#if change !== null}<span class={directionTone(change, 0)}
											>{signed(change, 0)} {currencySymbol(pensionCurrency)}</span
										>{/if}{#if change !== null && measured.twr !== null}<span class="text-ink-muted"
											>{' · '}</span
										>{/if}{#if measured.twr !== null}<span class={directionTone(measured.twr, 1)}
											>{signedPercent(measured.twr)}</span
										>{/if}
									<span class="text-ink-muted">{t('investments.thisYear')}</span>
								</span>
							{/if}
						</span>
					</li>
				{/each}
			</ul>
		</div>
	{/if}

	<div class={hasPillar3aMiddle ? 'border-t border-line pt-4' : undefined}>
		<a
			href={investmentsHref}
			class="inline-flex min-h-11 items-center gap-1 text-small font-medium text-brand hover:text-brand-hover sm:min-h-0"
		>
			{t('overview.seePensionsOnInvestments')}<span aria-hidden="true">→</span>
		</a>
	</div>
</div>
