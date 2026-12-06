<!--
@component
The allocation of net worth, switched between asset type, liquidity, and cash by native currency:
a ring of positive slices (or a diverging horizontal bar chart when cash includes negative
balances) over a grid list of every row with its value and standardized share bar. Hovering a
chart mark or row highlights both in sync and updates the readout. The investments page has the
allocation of securities alone.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import { Arc, PieChart } from 'layerchart';
	import CashDivergingChart from '#lib/charts/CashDivergingChart.svelte';
	import { assetColor, assetName, liquidityColor, liquidityName } from '#lib/design/data.js';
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
		cashColorMap,
		cashDivergingChartLabel,
		hasNegativeCash,
		isCashPart,
		resolveAllocationSlice,
		sortAllocationSlices,
		toggleAllocationPin,
		visibleCashParts,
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
		mode?: AllocationMode;
		hovered?: string | null;
		pinned?: string | null;
	}

	let {
		assets,
		held,
		liquidity,
		liquidityHeld,
		cash,
		cashHeld,
		currency,
		mode = $bindable<AllocationMode>('asset'),
		hovered = $bindable<string | null>(null),
		pinned = $bindable<string | null>(null)
	}: Props = $props();

	let rootRef = $state<HTMLDivElement>();
	let focused = $state<string | null>(null);

	$effect.pre(() => {
		void mode;
		void currency;
		hovered = null;
		pinned = null;
		focused = null;
	});

	const ROW_GRID =
		'grid grid-cols-[minmax(0,1fr)_auto_minmax(4.5rem,auto)] items-center gap-x-3 px-2 sm:grid-cols-[minmax(0,1fr)_minmax(5.5rem,0.85fr)_minmax(5rem,0.65fr)_5.25rem] sm:gap-x-4';

	const modeOptions = $derived([
		{ value: 'asset' as const, label: t('overview.allocationModeAsset') },
		{ value: 'liquidity' as const, label: t('overview.allocationModeLiquidity') },
		{ value: 'cash' as const, label: t('overview.allocationModeCash') }
	]);

	const visibleCash = $derived(sortAllocationSlices(visibleCashParts(cash)));
	const visibleCashHeld = $derived(sortAllocationSlices(visibleCashParts(cashHeld)));
	const isDivergingCash = $derived(mode === 'cash' && hasNegativeCash(visibleCash));

	const rows = $derived<readonly AllocationSlice[]>(
		mode === 'liquidity'
			? sortAllocationSlices(liquidity)
			: mode === 'cash'
				? visibleCash
				: sortAllocationSlices(assets)
	);
	const currentHeld = $derived<readonly AllocationSlice[]>(
		mode === 'liquidity'
			? sortAllocationSlices(liquidityHeld)
			: mode === 'cash'
				? visibleCashHeld
				: sortAllocationSlices(held)
	);

	const cashColors = $derived(cashColorMap(visibleCash));
	const colorOf = (part: AllocationSlice) => {
		if (mode === 'liquidity') return liquidityColor(part.name);
		if (mode === 'cash') {
			return isCashPart(part) && part.native.trim().startsWith('-')
				? 'var(--loss)'
				: (cashColors.get(part.name) ?? 'var(--data-other)');
		}
		return assetColor(part.name);
	};

	const named = (part: AllocationSlice) => {
		if (mode === 'liquidity') return liquidityName(part.name);
		if (mode === 'cash') return part.name;
		// Cash below zero is a debt (a margin loan): it is called what it is.
		return part.name === 'Cash' && part.value.startsWith('-')
			? t('asset.CashOwed')
			: assetName(part.name);
	};

	const heldTotal = $derived(sum(currentHeld.map((part) => part.value)));
	const chartRows = $derived<readonly AllocationSlice[]>(
		isDivergingCash ? visibleCash : currentHeld
	);
	const chartNames = $derived(new Set(chartRows.map((part) => part.name)));

	$effect.pre(() => {
		const valid = chartNames;
		const currentPinned = untrack(() => pinned);
		if (currentPinned !== null && !valid.has(currentPinned)) pinned = null;
		const currentHovered = untrack(() => hovered);
		if (currentHovered !== null && !valid.has(currentHovered)) hovered = null;
		const currentFocused = untrack(() => focused);
		if (currentFocused !== null && !valid.has(currentFocused)) focused = null;
	});

	const activeName = $derived(resolveAllocationSlice(chartNames, pinned, hovered, focused));
	const pointed = $derived(
		activeName === null ? null : (chartRows.find((part) => part.name === activeName) ?? null)
	);
	const chartLabel = $derived(
		isDivergingCash
			? cashDivergingChartLabel(visibleCash)
			: allocationChartLabel(currentHeld, named, mode)
	);

	function togglePin(name: string) {
		pinned = toggleAllocationPin(chartNames, pinned, name);
	}

	function handleRowFocus(name: string, event: FocusEvent) {
		const target = event.currentTarget;
		if (target instanceof Element && target.matches(':focus-visible')) {
			focused = name;
		}
	}

	function handleWindowClick(event: MouseEvent) {
		if (pinned === null) return;
		const target = event.target;
		if (
			target instanceof Element &&
			rootRef?.contains(target) &&
			target.closest('[data-allocation-interactive]')
		) {
			return;
		}
		pinned = null;
	}

	function handleWindowKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape' && (pinned !== null || focused !== null)) {
			pinned = null;
			focused = null;
		}
	}
</script>

<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />

{#snippet rowContent(part: AllocationSlice)}
	<span class="flex min-w-0 items-center gap-2">
		<Swatch color={colorOf(part)} />
		<span class="truncate">{named(part)}</span>
	</span>
	<span class="flex flex-col items-end justify-self-end text-right">
		{#if isCashPart(part)}
			<Amount value={part.native} currency={part.name} places={0} class="font-medium text-ink" />
			{#if part.name !== currency}
				<Amount value={part.value} {currency} places={0} class="text-caption text-ink-muted" />
			{/if}
		{:else}
			<Amount value={part.value} {currency} places={0} />
		{/if}
	</span>
	{#if part.share !== null}
		<Share
			share={part.share}
			color={colorOf(part)}
			showLabel
			class="contents"
			barClass="hidden justify-self-end sm:block"
			labelClass="min-w-0 justify-self-end"
		/>
	{:else}
		<span class="hidden sm:block" aria-hidden="true"></span>
		<span aria-hidden="true"></span>
	{/if}
{/snippet}

<Panel title={t('overview.allocationTitle')} class="flex flex-col lg:max-h-160">
	{#snippet actions()}
		<Segmented
			value={mode}
			options={modeOptions}
			label={t('overview.allocationByAria')}
			onchange={(chosen) => (mode = chosen)}
		/>
	{/snippet}

	{#if rows.length === 0}
		<div class="flex flex-1 items-center justify-center">
			<p class="py-8 text-center text-body text-ink-muted">{t('overview.noCash')}</p>
		</div>
	{:else}
		<div bind:this={rootRef} class="flex min-h-0 flex-1 flex-col gap-4">
			{#if isDivergingCash}
				<CashDivergingChart
					parts={visibleCash}
					{currency}
					{colorOf}
					{hovered}
					onhover={(name) => (hovered = name)}
					{pinned}
					onpin={togglePin}
					{focused}
					onfocuspart={(name) => (focused = name)}
					ariaLabel={chartLabel}
				/>
			{:else if currentHeld.length > 0}
				<div class="relative mx-auto size-48 shrink-0 overflow-visible">
					<PieChart
						data={currentHeld}
						key="name"
						value={(part: AllocationSlice) => approximate(part.value)}
						c="name"
						cDomain={currentHeld.map((part) => part.name)}
						cRange={currentHeld.map((part) => colorOf(part))}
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
								data-allocation-interactive
								outerRadius={active ? -1 : -6}
								innerRadius={active ? 0.68 : 0.72}
								opacity={dimmed ? 0.35 : 1}
								class="cursor-pointer transition-opacity duration-150 motion-reduce:transition-none"
								onpointerenter={(event) => {
									if (event.pointerType !== 'touch') hovered = slice.name;
								}}
								onpointerleave={(event) => {
									if (event.pointerType !== 'touch' && hovered === slice.name) hovered = null;
								}}
								onclick={() => togglePin(slice.name)}
							/>
						{/snippet}
					</PieChart>
					<div
						class="pointer-events-none absolute inset-0 grid place-content-center px-6 text-center"
					>
						{#if pointed}
							<span class="truncate text-caption text-ink-secondary">{named(pointed)}</span>
							{#if isCashPart(pointed)}
								<Amount
									value={pointed.native}
									currency={pointed.name}
									places={0}
									class="text-body font-medium text-ink"
								/>
								{#if pointed.name !== currency}
									<Amount
										value={pointed.value}
										{currency}
										places={0}
										class="text-caption text-ink-muted"
									/>
								{/if}
								{#if pointed.share !== null}
									<span class="text-caption text-ink-secondary tabular-nums"
										>{percent(pointed.share)}</span
									>
								{/if}
							{:else}
								<span class="text-title font-medium text-ink tabular-nums"
									>{pointed.share === null ? '' : percent(pointed.share)}</span
								>
								<Amount
									value={pointed.value}
									{currency}
									places={0}
									class="text-caption font-medium text-ink-secondary"
								/>
							{/if}
						{:else}
							<span class="text-caption text-ink-secondary"
								>{mode === 'cash' ? t('overview.cashHeld') : t('overview.owned')}</span
							>
							<span class="whitespace-nowrap text-title font-medium text-ink tabular-nums"
								>{money(heldTotal, 0)}<span class="ml-1 text-caption font-normal text-ink-muted"
									>{currencySymbol(currency)}</span
								></span
							>
						{/if}
					</div>
				</div>
			{/if}

			<div class="flex min-h-0 flex-1 flex-col">
				<div class="{ROW_GRID} shrink-0 pb-2 text-caption text-ink-muted">
					<span class="text-left"
						><span class="sr-only"
							>{mode === 'cash' ? t('overview.currencySr') : t('overview.typeSr')}</span
						></span
					>
					<span class="text-right"><span class="sr-only">{t('overview.valueSr')}</span></span>
					<span class="hidden sm:block" aria-hidden="true"></span>
					<span class="justify-self-end whitespace-nowrap text-right"
						>{mode === 'cash' ? t('overview.ofCash') : t('overview.ofNetWorth')}</span
					>
				</div>
				<ul
					class="min-h-0 flex-1 divide-y divide-line overflow-y-auto overscroll-contain border-t border-line text-body"
				>
					{#each rows as part (part.name)}
						{@const sliceable = chartNames.has(part.name)}
						{@const active = sliceable && pointed?.name === part.name}
						{@const isPinned = sliceable && pinned === part.name}
						<li data-allocation-row={part.name}>
							{#if sliceable}
								<button
									type="button"
									data-allocation-interactive
									aria-pressed={isPinned}
									class="{ROW_GRID} min-h-11 w-full cursor-pointer py-2 text-left transition-colors motion-reduce:transition-none sm:min-h-0 {active
										? 'bg-sunken dark:bg-raised'
										: 'hover:bg-sunken/60 dark:hover:bg-raised/60'}"
									onpointerenter={(event) => {
										if (event.pointerType !== 'touch') hovered = part.name;
									}}
									onpointerleave={(event) => {
										if (event.pointerType !== 'touch' && hovered === part.name) hovered = null;
									}}
									onfocus={(event) => handleRowFocus(part.name, event)}
									onblur={() => {
										if (focused === part.name) focused = null;
									}}
									onclick={() => togglePin(part.name)}
								>
									{@render rowContent(part)}
								</button>
							{:else}
								<div class="{ROW_GRID} min-h-11 w-full py-2 text-left sm:min-h-0">
									{@render rowContent(part)}
								</div>
							{/if}
						</li>
					{/each}
				</ul>
			</div>
		</div>
	{/if}
</Panel>
