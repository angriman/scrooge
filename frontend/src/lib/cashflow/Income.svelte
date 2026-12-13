<!--
@component
Where the money came from: work, investments and the rest, each with its sources, the largest
first: aligned desktop columns for total, per month, usual month, and the same months a year
before, and a tidy stacked layout on mobile. Choosing a source opens its details in the side panel.
-->
<script lang="ts">
	import { incomeGroupName } from '#lib/design/data.js';
	import { approximate, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowReport } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import InsightHeader from './InsightHeader.svelte';
	import InsightRow from './InsightRow.svelte';
	import { INSIGHT_GRID } from './bars.js';
	import { summarizeIncomeGroups } from './income.js';
	import { incomeColor } from './names.js';

	interface Props {
		report: CashFlowReport;
		/** The income source currently open in the side panel, if any. */
		selected?: string | null;
		/** Called when a source is clicked to open its details in the side panel. */
		onselect: (name: string, trigger: HTMLElement) => void;
	}

	let { report, selected = null, onselect }: Props = $props();

	const groups = $derived(summarizeIncomeGroups(report.sources));
	const largest = $derived(Math.max(1, ...report.sources.map((s) => approximate(s.total))));
</script>

<Panel title={t('cashflow.incomeTitle')}>
	{#if !groups.length}
		<p class="text-body text-ink-secondary">{t('cashflow.nothingCameIn')}</p>
	{:else}
		<InsightHeader label={t('cashflow.colSource')} />

		<div class="space-y-4">
			{#each groups as { group, sources, total, share } (group)}
				{@const color = incomeColor(group)}
				<div>
					<h3
						class={cn(
							'mb-1 flex items-center justify-between gap-2 rounded-control bg-sunken/70 px-2 py-1.5 dark:bg-raised/60 md:grid md:gap-x-3 lg:gap-x-4',
							INSIGHT_GRID
						)}
					>
						<span class="flex min-w-0 items-center gap-2">
							<span class="size-2 shrink-0 rounded-mark" style:background={color} aria-hidden="true"
							></span>
							<span
								class="truncate text-caption font-semibold tracking-wider text-ink-secondary uppercase"
							>
								{incomeGroupName(group)}
							</span>
							{#if share !== null}
								<span class="shrink-0 text-caption font-medium text-ink-muted tabular-nums">
									{percent(share, 0)}
								</span>
							{/if}
						</span>
						<span class="hidden md:block" aria-hidden="true"></span>
						<Amount
							value={total}
							places={0}
							class={cn(
								'shrink-0 text-right text-small font-semibold md:block',
								total.startsWith('-') ? 'text-loss' : 'text-ink'
							)}
						/>
					</h3>
					<ul class="divide-y divide-line">
						{#each sources as source (source.name)}
							<InsightRow
								label={source.name}
								count={source.count}
								total={source.total}
								monthly={source.monthly}
								usual={source.usual}
								yearBefore={source.year_before}
								{largest}
								{color}
								favorable="up"
								active={selected === source.name}
								tintNegative
								onselect={(trigger) => onselect(source.name, trigger)}
							/>
						{/each}
					</ul>
				</div>
			{/each}
		</div>
	{/if}
</Panel>
