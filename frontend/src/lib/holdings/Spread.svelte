<!--
@component
The allocation of securities, how they are spread: by type (semantic asset-class stacked bar),
by currency and account (per-row brand-tone Share bars so neither borrows an asset class's
colour), and (several people's) by person (canonical person colours matching Overview and Cash
Flow). It leads with what one bar cannot say: how much the largest single holding weighs. The
overview has the allocation of net worth.
-->
<script lang="ts">
	import { assetName } from '#lib/design/data.js';
	import { approximate, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { HeldInstrument, Portfolio } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Share from '#lib/ui/Share.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { holdingName } from './names.js';
	import { buildSpreadLenses, SPREAD_BAR_COLOR } from './spread.js';

	interface Props {
		spread: Portfolio['spread'];
		largest: HeldInstrument | undefined;
		currency: string;
		/** Whether several people's securities are shown: then they are cut by person too. */
		people: boolean;
		/** Canonical household member order so person colours match Overview and Cash Flow. */
		peopleOrder?: readonly string[];
	}

	let { spread, largest, currency, people, peopleOrder = [] }: Props = $props();

	const lenses = $derived(buildSpreadLenses(spread, people, peopleOrder));
</script>

<Panel title={t('holdings.spreadTitle')}>
	{#if largest}
		<p class="mb-4 text-body text-ink-secondary">
			{t('holdings.largestBefore')}
			<span class="text-ink">{holdingName(largest)}</span>{t('holdings.largestMiddle')}
			<span class={approximate(largest.share) >= 25 ? 'text-caution' : 'text-ink'}
				>{percent(largest.share)}</span
			>
			{t('holdings.largestAfter')}
		</p>
	{/if}
	<div class="grid gap-5">
		{#each lenses as lens (lens.id)}
			<div>
				<h3 class="mb-2 text-small text-ink-secondary">{lens.title}</h3>
				{#if lens.display === 'stacked'}
					<div class="flex h-2.5 gap-0.5" aria-hidden="true">
						{#each lens.slices.filter((slice) => approximate(slice.share) > 0) as slice (slice.name)}
							<span
								class="h-full rounded-mark"
								style:width="{approximate(slice.share)}%"
								style:background-color={lens.colors?.get(slice.name) ?? 'var(--data-other)'}
							></span>
						{/each}
					</div>
					<ul
						class="mt-2 grid grid-cols-[auto_minmax(0,1fr)_auto_3.5rem] items-center gap-x-2 gap-y-1 text-small"
					>
						{#each lens.slices as slice (slice.name)}
							<li class="contents">
								<Swatch color={lens.colors?.get(slice.name) ?? 'var(--data-other)'} />
								<span class="truncate text-ink-secondary"
									>{lens.id === 'asset' ? assetName(slice.name) : slice.name}</span
								>
								<span class="text-right"><Amount value={slice.value} {currency} places={0} /></span>
								<span
									class={cn(
										'text-right tabular-nums',
										approximate(slice.share) < 0 ? 'text-loss' : 'text-ink-muted'
									)}>{percent(slice.share)}</span
								>
							</li>
						{/each}
					</ul>
				{:else}
					<ul class="divide-y divide-line/60 text-small">
						{#each lens.slices as slice (slice.name)}
							<li
								class="grid grid-cols-[minmax(0,1fr)_auto_3.5rem] items-center gap-x-2.5 py-1.5 sm:grid-cols-[minmax(0,1fr)_auto_auto_3.5rem]"
							>
								<span class="truncate text-ink-secondary">{slice.name}</span>
								<span class="text-right"><Amount value={slice.value} {currency} places={0} /></span>
								<Share
									share={slice.share}
									color={SPREAD_BAR_COLOR}
									showLabel
									class="contents"
									barClass="hidden justify-self-end sm:block"
									labelClass={cn(
										'min-w-0 justify-self-end',
										!(approximate(slice.share) < 0) && 'text-ink-muted'
									)}
								/>
							</li>
						{/each}
					</ul>
				{/if}
			</div>
		{/each}
	</div>
</Panel>
