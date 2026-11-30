<!--
@component
The allocation of net worth, switched between asset type, liquidity, and cash by native currency:
a ring of positive slices over a table of every row with its value and share. Hovering a slice or
a sliceable row highlights only that slice and shows its name, share, and absolute value in the
center of the ring. The investments page has the allocation of securities alone.
-->
<script lang="ts">
	import { Arc, PieChart } from 'layerchart';
	import {
		assetColor,
		assetName,
		inOrder,
		liquidityColor,
		liquidityName
	} from '#lib/design/data.js';
	import { approximate, currencySymbol, money, percent, sum } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashPart, Part } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import Share from '#lib/ui/Share.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import {
		allocationChartLabel,
		isCashPart,
		type AllocationMode,
		type AllocationSlice
	} from './allocation.js';

	interface Props {
		/** Every asset type, with its share of net worth: what is owed is negative. */
		assets: Part[];
		/** The asset types above zero, with their shares of what is held. */
		held: Part[];
		/** Liquid and frozen totals, with their share of net worth. */
		liquidity: Part[];
		/** Positive liquidity buckets, with their shares of what is held. */
		liquidityHeld: Part[];
		/** Cash holdings by native currency, with their share of total cash. */
		cash: CashPart[];
		/** Positive cash currencies, with their shares of positive cash. */
		cashHeld: CashPart[];
		currency: string;
	}

	let { assets, held, liquidity, liquidityHeld, cash, cashHeld, currency }: Props = $props();

	let mode = $state<AllocationMode>('asset');
	let hovered = $state<string | null>(null);

	$effect.pre(() => {
		void mode;
		void currency;
		hovered = null;
	});

	const modeOptions = $derived([
		{ value: 'asset' as const, label: t('overview.allocationModeAsset') },
		{ value: 'liquidity' as const, label: t('overview.allocationModeLiquidity') },
		{ value: 'cash' as const, label: t('overview.allocationModeCash') }
	]);

	const note = $derived(
		mode === 'liquidity'
			? t('overview.allocationNoteLiquidity')
			: mode === 'cash'
				? t('overview.allocationNoteCash')
				: t('overview.allocationNote')
	);

	const rows = $derived<readonly AllocationSlice[]>(
		mode === 'liquidity' ? liquidity : mode === 'cash' ? cash : assets
	);
	const currentHeld = $derived<readonly AllocationSlice[]>(
		mode === 'liquidity' ? liquidityHeld : mode === 'cash' ? cashHeld : held
	);

	const cashColors = $derived(inOrder(cash.map((part) => part.name)));
	const colorOf = (name: string) =>
		mode === 'liquidity'
			? liquidityColor(name)
			: mode === 'cash'
				? (cashColors.get(name) ?? 'var(--data-other)')
				: assetColor(name);

	const named = (part: AllocationSlice) => {
		if (mode === 'liquidity') return liquidityName(part.name);
		if (mode === 'cash') return part.name;
		// Cash below zero is a debt (a margin loan): it is called what it is.
		return part.name === 'Cash' && part.value.startsWith('-')
			? t('asset.CashOwed')
			: assetName(part.name);
	};

	const heldTotal = $derived(sum(currentHeld.map((part) => part.value)));
	const heldNames = $derived(new Set(currentHeld.map((part) => part.name)));
	const pointed = $derived(
		hovered === null ? null : (currentHeld.find((part) => part.name === hovered) ?? null)
	);
	const chartLabel = $derived(allocationChartLabel(currentHeld, named, mode));
</script>

<Panel title={t('overview.allocationTitle')} {note}>
	{#snippet actions()}
		<Segmented
			value={mode}
			options={modeOptions}
			label={t('overview.allocationByAria')}
			onchange={(chosen) => (mode = chosen)}
		/>
	{/snippet}

	{#if rows.length === 0}
		<p class="py-8 text-center text-body text-ink-muted">{t('overview.noCash')}</p>
	{:else}
		<div class="grid grid-cols-1 gap-5">
			{#if currentHeld.length > 0}
				<div class="relative mx-auto size-48 overflow-visible">
					<PieChart
						data={currentHeld}
						key="name"
						value={(part: AllocationSlice) => approximate(part.value)}
						c="name"
						cDomain={currentHeld.map((part) => part.name)}
						cRange={currentHeld.map((part) => colorOf(part.name))}
						innerRadius={0.72}
						outerRadius={-6}
						padAngle={currentHeld.length > 1 ? 0.015 : 0}
						cornerRadius={currentHeld.length > 1 ? 2 : 0}
						tooltipContext={false}
						props={{ svg: { 'aria-label': chartLabel, class: 'overflow-visible' } }}
					>
						{#snippet arc({ props: arcProps })}
							{@const slice = arcProps.data as AllocationSlice}
							{@const active = pointed?.name === slice.name}
							{@const dimmed = pointed !== null && !active}
							<Arc
								{...arcProps}
								tooltip={false}
								outerRadius={active ? -1 : -6}
								innerRadius={active ? 0.68 : 0.72}
								opacity={dimmed ? 0.35 : 1}
								class="cursor-pointer transition-opacity duration-150"
								onpointerenter={(event) => {
									if (event.pointerType !== 'touch') hovered = slice.name;
								}}
								onpointerleave={(event) => {
									if (event.pointerType !== 'touch' && hovered === slice.name) hovered = null;
								}}
								onclick={() => {
									hovered = hovered === slice.name ? null : slice.name;
								}}
							/>
						{/snippet}
					</PieChart>
					<div
						class="pointer-events-none absolute inset-0 grid place-content-center px-9 text-center"
					>
						{#if pointed}
							<span class="truncate text-caption text-ink-secondary">{named(pointed)}</span>
							<span class="text-title font-medium text-ink tabular-nums"
								>{pointed.share === null ? '' : percent(pointed.share)}</span
							>
							<Amount
								value={pointed.value}
								{currency}
								places={0}
								class="text-caption font-medium text-ink-secondary"
							/>
						{:else}
							<span class="text-caption text-ink-secondary"
								>{mode === 'cash' ? t('overview.cashHeld') : t('overview.owned')}</span
							>
							<span class="text-title font-medium text-ink tabular-nums">{money(heldTotal, 0)}</span
							>
							<span class="text-caption text-ink-muted">{currencySymbol(currency)}</span>
						{/if}
					</div>
				</div>
			{/if}

			<table class="w-full text-body">
				<thead class="text-caption text-ink-muted">
					<tr>
						<th class="pb-2 pl-2 text-left font-normal"
							><span class="sr-only"
								>{mode === 'cash' ? t('overview.currencySr') : t('overview.typeSr')}</span
							></th
						>
						<th class="pb-2 text-right font-normal"
							><span class="sr-only">{t('overview.valueSr')}</span></th
						>
						<th class="pb-2 pr-2 pl-4 text-right font-normal"
							>{mode === 'cash' ? t('overview.ofCash') : t('overview.ofNetWorth')}</th
						>
					</tr>
				</thead>
				<tbody>
					{#each rows as part (part.name)}
						{@const sliceable = heldNames.has(part.name)}
						{@const active = sliceable && pointed?.name === part.name}
						<tr
							class="border-t border-line transition-colors {sliceable
								? 'cursor-pointer'
								: ''} {active ? 'bg-sunken dark:bg-raised' : ''}"
							onpointerenter={(event) => {
								if (sliceable && event.pointerType !== 'touch') hovered = part.name;
							}}
							onpointerleave={(event) => {
								if (sliceable && event.pointerType !== 'touch' && hovered === part.name)
									hovered = null;
							}}
							onclick={() => {
								if (sliceable) hovered = hovered === part.name ? null : part.name;
							}}
						>
							<td class="py-2.5 pl-2">
								<span class="flex items-center gap-2">
									<Swatch color={colorOf(part.name)} />
									{named(part)}
								</span>
							</td>
							<td class="py-2.5 text-right">
								<div class="flex flex-col items-end">
									<Amount value={part.value} {currency} places={0} />
									{#if isCashPart(part) && part.name !== currency}
										<Amount
											value={part.native}
											currency={part.name}
											places={0}
											class="text-caption text-ink-muted"
										/>
									{/if}
								</div>
							</td>
							<td class="py-2.5 pr-2 pl-4">
								{#if part.share !== null}
									<span class="flex items-center justify-end gap-2">
										<Share
											share={part.share}
											color={colorOf(part.name)}
											class="hidden w-24 sm:block"
										/>
										<span class="w-12 text-right text-small text-ink-secondary tabular-nums"
											>{percent(part.share)}</span
										>
									</span>
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</Panel>
