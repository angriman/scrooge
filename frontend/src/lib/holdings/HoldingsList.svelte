<!--
@component
Every instrument held, every account together: its value and share of securities, and what it
gained since it was bought. Sorted by value, by gain, by return or by the return over the past
year. Choosing a row opens its details in the side panel.
-->
<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { assetColor, assetName } from '#lib/design/data.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { HeldInstrument, Position } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Change from '#lib/ui/Change.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import Share from '#lib/ui/Share.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cn } from '#lib/ui/cn.js';
	import LogoBadge from './LogoBadge.svelte';
	import { defaultCostTarget } from './costBasis.js';
	import {
		holdingDue,
		holdingName,
		optionDirection,
		optionExpiry,
		optionMultiplier
	} from './names.js';
	import {
		HOLDINGS_GRID,
		holdingKey,
		returnHeaderKey,
		sortHoldings,
		sortOptions,
		yearOf,
		type Sort
	} from './returns.js';

	interface Props {
		holdings: HeldInstrument[];
		logos: Record<string, string>;
		currency: string;
		/** Key of the holding currently shown in the side panel, if any. */
		selected?: string | null;
		/** When embedded inside the Securities card, omit outer card chrome and section heading. */
		embedded?: boolean;
		/** Called when a holding row is chosen. */
		onchoose: (holding: HeldInstrument) => void;
		/** Called when the user clicks "Set cost basis" on a missing-cost holding; null in read-only mode. */
		oneditcost?: ((holding: HeldInstrument, position: Position) => void) | null;
	}

	let {
		holdings,
		logos,
		currency,
		selected = null,
		embedded = false,
		onchoose,
		oneditcost = null
	}: Props = $props();

	let sort = $state<Sort>('value');

	const sorted = $derived(sortHoldings(holdings, sort));
	const withLogos = $derived(holdings.some((holding) => logos[holding.symbol]));
	const sorts = $derived(sortOptions());
</script>

<section
	class={embedded ? 'mt-5 border-t border-line pt-4' : 'mt-10'}
	aria-labelledby="holdings-title"
>
	{#if embedded}
		<header class="mb-3 flex flex-wrap items-center justify-between gap-3">
			<h3 id="holdings-title" class="text-small font-medium text-ink-secondary">
				{holdings.length === 1
					? t('holdings.countOne')
					: t('holdings.countMany', { count: holdings.length })}
			</h3>
			<Segmented
				label={t('holdings.sortByAria')}
				value={sort}
				options={sorts}
				onchange={(chosen) => (sort = chosen)}
			/>
		</header>
	{:else}
		<header
			class="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3"
		>
			<h2 id="holdings-title" class="text-heading font-medium text-ink">
				{holdings.length === 1
					? t('holdings.countOne')
					: t('holdings.countMany', { count: holdings.length })}
			</h2>
			<Segmented
				label={t('holdings.sortByAria')}
				value={sort}
				options={sorts}
				onchange={(chosen) => (sort = chosen)}
			/>
		</header>
	{/if}

	<div
		class={cn(
			'hidden items-center gap-x-4 pb-2 text-caption text-ink-muted sm:grid',
			embedded ? 'px-2' : 'px-4',
			HOLDINGS_GRID
		)}
		aria-hidden="true"
	>
		<span>{t('investments.colHolding')}</span>
		<span class="text-right">{t('holdings.colShare')}</span>
		<span class="text-right">{t('holdings.colValue')}</span>
		<span class="text-right">{t(returnHeaderKey(sort))}</span>
		<span class="size-4"></span>
	</div>

	<ul
		class={embedded
			? 'border-t border-line'
			: 'overflow-hidden rounded-panel border border-line bg-panel'}
	>
		{#each sorted as holding (holdingKey(holding))}
			{@const key = holdingKey(holding)}
			{@const active = selected === key}
			{@const color = assetColor(holding.asset)}
			{@const display = holdingName(holding)}
			{@const due = holdingDue(holding)}
			{@const optDir = optionDirection(holding)}
			{@const optExp = optionExpiry(holding)}
			{@const optMult = optionMultiplier(holding)}
			<li id="holding-{key}" class="scroll-mt-20 border-t border-line first:border-t-0">
				<button
					type="button"
					aria-haspopup="dialog"
					aria-expanded={active}
					onclick={() => onchoose(holding)}
					class={cn(
						'grid w-full grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-x-4 py-3 text-left transition-colors',
						embedded ? 'rounded-control px-2' : 'px-4',
						HOLDINGS_GRID,
						active ? 'bg-brand-soft' : 'hover:bg-sunken dark:hover:bg-raised'
					)}
				>
					<span class="flex min-w-0 items-center gap-3">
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
								<LogoBadge symbol={holding.symbol} name={display} asset={holding.asset} />
							{/if}
						{/if}
						<span class="min-w-0">
							<span class="block truncate font-medium text-ink">{display}</span>
							<span
								class="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-small text-ink-muted"
							>
								<Swatch {color} class="size-2 rounded-full" />
								<span class="text-ink-secondary">{assetName(holding.asset)}</span>
								{#if optDir}<span
										class="shrink-0 rounded-mark bg-sunken px-1.5 py-0.25 text-caption text-ink-secondary"
										>{optDir}</span
									>{/if}
								{#if optExp}<span class="shrink-0 text-ink-secondary">{optExp}</span>{/if}
								{#if optMult}<span class="shrink-0 tabular-nums">{optMult}</span>{/if}
								{#if due}<span class="shrink-0 text-ink-secondary">{due}</span>{/if}
								{#if display !== holding.symbol && !holding.option}<span class="truncate"
										>{holding.symbol}</span
									>{/if}
								{#if holding.positions.length > 1}<span class="shrink-0"
										>{t('holdings.inAccounts', { count: holding.positions.length })}</span
									>{/if}
								{#if holding.price_is_trade}<span
										class="shrink-0 rounded-mark bg-sunken px-1.5 py-0.25 text-caption text-ink-secondary"
										title={t('holdings.lastTradePriceTitle')}
										>{t('holdings.lastTradePriceBadge')}</span
									>{/if}
								{#if holding.cost_source === 'unknown'}<span
										class="shrink-0 rounded-mark bg-caution-soft px-1.5 py-0.25 text-caption text-caution"
										title={t('holdings.missingCostTitle')}>{t('holdings.missingCostBadge')}</span
									>{:else if holding.cost_source === 'manual' || holding.cost_source === 'mixed'}<span
										class="shrink-0 rounded-mark bg-sunken px-1.5 py-0.25 text-caption text-ink-secondary"
										title={t('holdings.manualCostTitle')}>{t('holdings.manualCostBadge')}</span
									>{/if}
							</span>
						</span>
					</span>
					<Share
						share={holding.share}
						{color}
						showLabel
						class="hidden justify-end sm:inline-flex"
					/>
					<span class="flex items-center justify-end text-right">
						<Amount value={holding.value} {currency} places={0} />
					</span>
					<span class="hidden items-center justify-end text-right text-small leading-tight sm:flex">
						{#if sort === 'year'}
							{@const year = yearOf(holding.returns)}
							{#if year === null}
								<span class="text-ink-muted">{t('holdings.notHeldAllYear')}</span>
							{:else}
								<Change amount={year.amount} percent={year.percent} label={t('range.1y')} />
							{/if}
						{:else if holding.gain === null}
							<span class="text-ink-muted">{t('holdings.costNotKnown')}</span>
						{:else}
							<Change amount={holding.gain} percent={holding.return_percent} />
						{/if}
					</span>
					<ChevronRight
						class={cn('size-4', active ? 'text-brand' : 'text-ink-muted')}
						aria-hidden="true"
					/>
				</button>
				{#if holding.cost_source === 'unknown' && oneditcost}
					<div
						class="flex flex-wrap items-center justify-between gap-2 border-t border-line/60 bg-caution-soft/50 px-4 py-1.5 text-caption"
					>
						<span class="text-ink-secondary">{t('holdings.missingCostRowHint')}</span>
						<button
							type="button"
							onclick={() => {
								const target = defaultCostTarget(holding);
								oneditcost(target.holding, target.position);
							}}
							class="font-medium text-brand hover:text-brand-hover"
						>
							{t('holdings.setCostBasis')}
						</button>
					</div>
				{/if}
			</li>
		{/each}
	</ul>
</section>
