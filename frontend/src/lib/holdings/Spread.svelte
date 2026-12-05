<!--
@component
The allocation of securities, how they are spread: by type, currency, account and (several
people's) person, each a bar of the whole with its parts. It leads with what one bar cannot say:
how much the largest single holding weighs. The overview has the allocation of net worth.
-->
<script lang="ts">
	import { assetColor, assetName, personColorMap, stableColorMap } from '#lib/design/data.js';
	import { approximate, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { HeldInstrument, Portfolio } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { holdingName } from './names.js';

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

	const lenses = $derived(
		[
			{ id: 'asset', title: t('overview.byAsset'), slices: spread.asset, byType: true },
			{ id: 'currency', title: t('holdings.byCurrency'), slices: spread.currency, byType: false },
			{ id: 'account', title: t('holdings.byAccount'), slices: spread.account, byType: false },
			...(people
				? [{ id: 'owner', title: t('overview.byOwner'), slices: spread.owner, byType: false }]
				: [])
		].filter((lens) => lens.slices.length)
	);
	const colorsOf = (lens: (typeof lenses)[number]) => {
		if (lens.byType) {
			return new Map(lens.slices.map((slice) => [slice.name, assetColor(slice.name)]));
		}
		const names = lens.slices.map((slice) => slice.name);
		if (lens.id === 'owner') {
			return personColorMap(peopleOrder, names);
		}
		return stableColorMap(names);
	};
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
			{@const colors = colorsOf(lens)}
			<div>
				<h3 class="mb-2 text-small text-ink-secondary">{lens.title}</h3>
				<div class="flex h-2.5 gap-0.5" aria-hidden="true">
					{#each lens.slices.filter((slice) => approximate(slice.share) > 0) as slice (slice.name)}
						<span
							class="h-full rounded-mark"
							style:width="{approximate(slice.share)}%"
							style:background-color={colors.get(slice.name)}
						></span>
					{/each}
				</div>
				<ul
					class="mt-2 grid grid-cols-[auto_minmax(0,1fr)_auto_3.5rem] items-center gap-x-2 gap-y-1 text-small"
				>
					{#each lens.slices as slice (slice.name)}
						<li class="contents">
							<Swatch color={colors.get(slice.name) ?? 'var(--data-other)'} />
							<span class="truncate text-ink-secondary"
								>{lens.byType ? assetName(slice.name) : slice.name}</span
							>
							<span class="text-right"><Amount value={slice.value} {currency} places={0} /></span>
							<span class="text-right text-ink-muted tabular-nums">{percent(slice.share)}</span>
						</li>
					{/each}
				</ul>
			</div>
		{/each}
	</div>
</Panel>
