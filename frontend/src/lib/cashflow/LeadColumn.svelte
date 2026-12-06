<!--
@component
Single KPI column inside the Cash Flow Lead card: renders a label, headline figure with optional
year-over-year percentage pill, uniform secondary metric rows (share or amount + right-aligned
pill), and optional explanatory footnotes.
-->
<script module lang="ts">
	import type { PointsDelta } from './lead.js';

	export interface LeadShareRow {
		kind: 'share';
		value: string;
		label: string;
		valueClass?: string;
		yoy: PointsDelta | null;
	}

	export interface LeadAmountRow {
		kind: 'amount';
		label: string;
		labelTitle?: string;
		value: string;
		badge: string | null;
	}

	export type LeadMetricRow = LeadShareRow | LeadAmountRow;
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';
	import { percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import Amount from '#lib/ui/Amount.svelte';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		yoyPercentSummary,
		yoyPointsSummary,
		type DeltaTone,
		type PercentDelta
	} from './lead.js';

	interface Props {
		label: string;
		value: string;
		currency: string;
		/** Concrete prior-year prefix for YoY popovers (`2025`, `2024–2025`, or `Year earlier`). */
		priorLabel?: string;
		valueClass?: string;
		change?: PercentDelta | null;
		rows?: LeadMetricRow[];
		notes?: Snippet;
	}

	let {
		label,
		value,
		currency,
		priorLabel,
		valueClass = 'text-ink',
		change = null,
		rows = [],
		notes
	}: Props = $props();

	const resolvedPriorLabel = $derived(priorLabel ?? t('cashflow.priorYearLabel'));

	const headlinePillTone = (tone: DeltaTone) =>
		tone === 'text-gain'
			? 'hover:text-gain [&>span]:bg-gain-soft [&>span]:text-gain'
			: tone === 'text-loss'
				? 'hover:text-loss [&>span]:bg-loss-soft [&>span]:text-loss'
				: '[&>span]:bg-sunken [&>span]:text-ink-secondary dark:[&>span]:bg-raised';

	const sharePillTone = (tone: DeltaTone) =>
		tone === 'text-gain'
			? 'hover:text-gain [&>span]:text-gain'
			: tone === 'text-loss'
				? 'hover:text-loss [&>span]:text-loss'
				: '[&>span]:text-ink-secondary';
</script>

<div class="py-4 first:pt-0 last:pb-0 md:px-5 md:py-0 md:first:pl-0 md:last:pr-0">
	<p class="text-small text-ink-secondary">{label}</p>
	<div class="mt-1 flex flex-wrap items-baseline justify-between gap-x-2.5 gap-y-1">
		<p class={cn('text-figure font-medium tracking-tight tabular-nums', valueClass)}>
			<Amount {value} {currency} places={0} />
		</p>
		{#if change !== null}
			<ColumnHint
				label={t('common.yoyPct', { pct: change.formatted })}
				summary={yoyPercentSummary(change, currency, resolvedPriorLabel)}
				hint={t('common.yoyTitle')}
				align="end"
				class={cn(
					'text-caption font-medium whitespace-nowrap tabular-nums [&>span]:inline-flex [&>span]:items-center [&>span]:rounded-control [&>span]:px-1.5 [&>span]:py-0.5 [&>span]:no-underline',
					headlinePillTone(change.tone)
				)}
			/>
		{/if}
	</div>
	{#if rows.length > 0 || notes}
		<div class="mt-2.5 space-y-1.5 text-small text-ink-secondary">
			{#each rows as row, index (index)}
				<div class="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
					{#if row.kind === 'share'}
						<span class="inline-flex items-baseline gap-1.5">
							<span class={cn('font-medium tabular-nums', row.valueClass ?? 'text-ink')}>
								{percent(row.value)}
							</span>
							<span>{row.label}</span>
						</span>
						{#if row.yoy !== null}
							<ColumnHint
								label={t('common.yoyPoints', { points: row.yoy.formatted })}
								summary={yoyPointsSummary(row.yoy, resolvedPriorLabel)}
								hint={t('common.yoyTitle')}
								align="end"
								class={cn(
									'text-caption font-medium whitespace-nowrap tabular-nums [&>span]:inline-flex [&>span]:items-center [&>span]:rounded-control [&>span]:bg-sunken [&>span]:px-1.5 [&>span]:py-0.5 [&>span]:no-underline dark:[&>span]:bg-raised',
									sharePillTone(row.yoy.tone)
								)}
							/>
						{/if}
					{:else}
						<span class="inline-flex items-baseline gap-1.5">
							{#if row.labelTitle}
								<ColumnHint
									label={row.label}
									hint={row.labelTitle}
									align="start"
									class="text-small text-ink-secondary"
								/>
							{:else}
								<span>{row.label}</span>
							{/if}
							<Amount value={row.value} {currency} places={0} class="font-medium text-ink" />
						</span>
						{#if row.badge !== null}
							<span
								class="inline-flex items-center rounded-control bg-sunken px-1.5 py-0.5 text-caption font-medium whitespace-nowrap text-ink-muted tabular-nums dark:bg-raised"
							>
								{row.badge}
							</span>
						{/if}
					{/if}
				</div>
			{/each}
			{#if notes}
				{@render notes()}
			{/if}
		</div>
	{/if}
</div>
