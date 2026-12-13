<!--
@component
Shared Panel + fixed-column table chrome (`<colgroup>`, year headers with color dots & month
sublabels, and right-aligned Change header with `ColumnHint`) for `CompareSummary` and
`CompareMatrix`, ensuring all three Compare tables align vertically down the page.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowCompareReport } from '#lib/types.js';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		COMPARE_CHANGE_COL_WIDTH,
		COMPARE_SINGLE_YEAR_COL_WIDTH,
		COMPARE_YEAR_COL_WIDTH,
		compareHeaderState,
		isMobileVisibleYear,
		shortYear,
		shouldShowMonthSublabel,
		yearVisibility,
		type CompareUnit
	} from './compare.js';

	interface Props {
		report: CashFlowCompareReport;
		unit: CompareUnit;
		focusYear: number | null;
		baselineYear: number | null;
		yearColors: ReadonlyMap<number, string>;
		title: string;
		note?: string;
		info?: string;
		infoLabel?: string;
		caption: string;
		firstColLabel: string;
		actions?: Snippet;
		empty?: Snippet;
		footer?: Snippet;
		class?: string;
		children: Snippet;
	}

	let {
		report,
		unit,
		focusYear,
		baselineYear,
		yearColors,
		title,
		note,
		info,
		infoLabel,
		caption,
		firstColLabel,
		actions,
		empty,
		footer,
		class: className,
		children
	}: Props = $props();

	const header = $derived(compareHeaderState(report, unit, focusYear, baselineYear));
</script>

<Panel {title} {note} {info} {infoLabel} {actions} class={className}>
	{#if empty}
		{@render empty()}
	{:else}
		<div class="overflow-x-auto">
			<table
				class="w-full table-fixed border-collapse text-left"
				style:min-width={header.tableMinWidth}
			>
				<caption class="sr-only">{caption}</caption>
				<colgroup>
					<col />
					{#each header.years as item (item.year)}
						{@const mobileVisible = isMobileVisibleYear(item.year, focusYear, baselineYear)}
						<col
							class={cn(
								header.hasPair ? COMPARE_YEAR_COL_WIDTH : COMPARE_SINGLE_YEAR_COL_WIDTH,
								!mobileVisible && 'hidden sm:table-column'
							)}
						/>
					{/each}
					{#if header.hasPair}
						<col class={COMPARE_CHANGE_COL_WIDTH} />
					{/if}
				</colgroup>
				<thead>
					<tr class="border-b border-line text-caption font-medium text-ink-muted">
						<th
							scope="col"
							class="sticky left-0 z-10 bg-panel py-2 pr-1.5 align-top font-medium sm:pr-3"
						>
							{firstColLabel}
						</th>
						{#each header.years as item (item.year)}
							{@const isFocus = item.year === focusYear}
							{@const isBaseline = item.year === baselineYear}
							<th
								scope="col"
								class={cn(
									header.hasPair ? COMPARE_YEAR_COL_WIDTH : COMPARE_SINGLE_YEAR_COL_WIDTH,
									'px-1 py-2 text-right align-top font-medium tabular-nums sm:px-3',
									yearVisibility(item.year, focusYear, baselineYear)
								)}
							>
								<span class="inline-flex items-center justify-end gap-1.5 whitespace-nowrap">
									<span
										class="size-2 shrink-0 rounded-full"
										style:background={yearColors.get(item.year) ?? 'var(--data-other)'}
										aria-hidden="true"
									></span>
									<span
										class={isFocus
											? 'font-semibold text-ink'
											: isBaseline
												? 'font-medium text-ink-secondary'
												: 'font-normal text-ink-muted'}
									>
										{item.year}
									</span>
								</span>
								{#if shouldShowMonthSublabel(item, report)}
									<span
										class="mt-0.5 block text-caption font-normal whitespace-nowrap text-ink-muted"
									>
										{t('cashflow.compareMonthsShort', { months: item.months })}
									</span>
								{/if}
							</th>
						{/each}
						{#if header.hasPair && header.focus && header.baseline}
							<th
								scope="col"
								class={cn(
									COMPARE_CHANGE_COL_WIDTH,
									'py-2 pl-1.5 text-right align-top font-medium sm:pl-3'
								)}
							>
								<ColumnHint
									label={t('cashflow.compareColChange')}
									hint={header.changeHint}
									class="-mt-2 -mb-5 items-start pt-2 pb-1 sm:my-0 sm:items-center sm:py-0"
								/>
								<span
									class="mt-0.5 block text-caption font-normal whitespace-nowrap text-ink-muted tabular-nums"
								>
									<span class="hidden sm:inline">
										{t('cashflow.compareColChangePair', {
											focus: header.focus.year,
											baseline: header.baseline.year
										})}
									</span>
									<span class="sm:hidden">
										{t('cashflow.compareColChangePair', {
											focus: shortYear(header.focus.year),
											baseline: shortYear(header.baseline.year)
										})}
									</span>
								</span>
							</th>
						{/if}
					</tr>
				</thead>
				{@render children()}
			</table>
		</div>
		{#if footer}
			{@render footer()}
		{/if}
	{/if}
</Panel>
