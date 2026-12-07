<!--
@component
Section 3 of Cash Flow Compare: Income sources × year and Spending categories × year matrices.
- Income mode groups rows under Work, Investments, Other with group totals.
- Spending mode offers Largest | Biggest increase | Biggest decrease | % change sorting and
  cleanly expands subcategories (`leaves`) on rows with >1 subcategory (using non-nested sibling
  buttons for expand toggle vs category click-through).
- Clicking any `(category/source/leaf, year)` cell (or clicking a row label, targeting focusYear)
  opens the range-aware SidePanel scoped to that exact category, side, and year's `[first, last]`.
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { incomeGroupName } from '#lib/design/data.js';
	import { approximate, currencySymbol, money, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { DetailSide } from '#lib/transactions/detail.js';
	import type { Amount, CashFlowCompareReport, CompareCell, CompareYear } from '#lib/types.js';
	import AmountView from '#lib/ui/Amount.svelte';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		cellForYear,
		compareDelta,
		displayAmount,
		groupCompareIncome,
		sortSpendingCategories,
		type CompareDelta,
		type CompareSpendingSort,
		type CompareUnit
	} from './compare.js';
	import { incomeColor, partColors } from './names.js';

	interface Props {
		side: DetailSide;
		report: CashFlowCompareReport;
		unit: CompareUnit;
		focusYear: number | null;
		baselineYear: number | null;
		yearColors: ReadonlyMap<number, string>;
		selected?: { name: string; year: number; side: DetailSide | null } | null;
		onselect: (name: string, year: number, side: DetailSide, trigger: HTMLElement) => void;
		class?: string;
	}

	let {
		side,
		report,
		unit,
		focusYear,
		baselineYear,
		yearColors,
		selected = null,
		onselect,
		class: className
	}: Props = $props();

	let sort = $state<CompareSpendingSort>('largest');
	let expanded = $state<ReadonlySet<string>>(new Set());

	const years = $derived(report.years);
	const monthsByYear = $derived(new Map(years.map((y) => [y.year, y.months])));
	const byYear = $derived(new Map(years.map((y) => [y.year, y])));
	const focus = $derived(focusYear !== null ? (byYear.get(focusYear) ?? null) : null);
	const baseline = $derived(baselineYear !== null ? (byYear.get(baselineYear) ?? null) : null);
	const hasPair = $derived(focus !== null && baseline !== null);
	const unitSymbol = $derived(currencySymbol(report.currency));
	const unitLabel = $derived(
		unit === 'monthly' ? t('cashflow.compareUnitMonthly') : t('cashflow.compareUnitTotal')
	);
	const favorable = $derived<'up' | 'down'>(side === 'income' ? 'up' : 'down');

	const incomeGroups = $derived(
		side === 'income' ? groupCompareIncome(report.income_sources, years) : []
	);
	const sortedSpending = $derived(
		side === 'expenses'
			? sortSpendingCategories(
					report.spending_categories,
					focusYear,
					baselineYear,
					monthsByYear,
					unit,
					sort
				)
			: []
	);
	const spendingColors = $derived(
		side === 'expenses' ? partColors(report.spending_categories.map((c) => c.name)) : new Map()
	);
	const hasRows = $derived(side === 'income' ? incomeGroups.length > 0 : sortedSpending.length > 0);

	const sortOptions = $derived([
		{ value: 'largest' as const, label: t('cashflow.compareSortLargest') },
		{ value: 'increase' as const, label: t('cashflow.compareSortIncrease') },
		{ value: 'decrease' as const, label: t('cashflow.compareSortDecrease') },
		{ value: 'pct' as const, label: t('cashflow.compareSortPct') }
	]);

	const title = $derived(
		side === 'income'
			? t('cashflow.compareIncomeMatrixTitle')
			: t('cashflow.compareSpendingMatrixTitle')
	);

	const focusPaidBack = $derived(
		side === 'expenses' && focus && approximate(focus.paid_back) !== 0 ? focus : null
	);

	function norm(raw: Amount, year: CompareYear): Amount {
		return displayAmount(raw, year.months, unit);
	}

	function rowDelta(cells: Readonly<Record<string, CompareCell>>): CompareDelta | null {
		if (!focus || !baseline) return null;
		const f = norm(cellForYear(cells, focus.year).amount, focus);
		const b = norm(cellForYear(cells, baseline.year).amount, baseline);
		return compareDelta(f, b, favorable);
	}

	function groupDelta(totalsByYear: Readonly<Record<string, Amount>>): CompareDelta | null {
		if (!focus || !baseline) return null;
		const f = norm(totalsByYear[String(focus.year)] ?? '0.00', focus);
		const b = norm(totalsByYear[String(baseline.year)] ?? '0.00', baseline);
		return compareDelta(f, b, 'up');
	}

	function isSelectedCell(name: string, year: number): boolean {
		return Boolean(
			selected &&
			selected.name === name &&
			selected.year === year &&
			(selected.side === null || selected.side === side)
		);
	}

	function toggleExpand(key: string) {
		const next = new Set(expanded);
		if (next.has(key)) next.delete(key);
		else next.add(key);
		expanded = next;
	}
</script>

{#snippet deltaCell(change: CompareDelta | null)}
	{#if change}
		{@const isZero = money(change.delta, 0) === '0'}
		<div class="flex flex-col items-end leading-tight tabular-nums">
			<span class={cn('text-small font-medium', change.tone)}>
				{#if isZero}
					<AmountView value="0" currency={report.currency} places={0} />
				{:else}
					<AmountView value={change.delta} currency={report.currency} places={0} sign />
				{/if}
			</span>
			<span class="text-caption text-ink-muted">
				{change.pct !== null ? (change.pct === '0' ? '0%' : signedPercent(change.pct, 0)) : '–'}
			</span>
		</div>
	{:else}
		<span class="text-small text-ink-muted">–</span>
	{/if}
{/snippet}

{#snippet valueCell(name: string, item: CompareYear, cell: CompareCell, mutedRow: boolean)}
	{@const shown = norm(cell.amount, item)}
	{@const active = isSelectedCell(name, item.year)}
	{@const empty = cell.count === 0 && approximate(cell.amount) === 0}
	{@const isNeg = approximate(shown) < 0}
	<td class="px-1 py-1 text-right tabular-nums">
		<button
			type="button"
			aria-haspopup="dialog"
			aria-expanded={active}
			aria-label={t('cashflow.compareCellAria', {
				name,
				year: item.year,
				amount: empty ? '0' : `${money(shown, 0)} ${unitSymbol}`
			})}
			onclick={(event) => onselect(name, item.year, side, event.currentTarget)}
			class={cn(
				'inline-flex min-h-11 w-full items-center justify-end rounded-control px-2 py-1.5 text-right transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-8 sm:py-1',
				mutedRow ? 'text-small' : 'text-body',
				active ? 'bg-brand-soft font-medium text-brand' : 'hover:bg-sunken dark:hover:bg-raised',
				!active &&
					(empty
						? 'text-ink-muted'
						: isNeg
							? 'text-loss'
							: item.year === focusYear && !mutedRow
								? 'font-medium text-ink'
								: 'text-ink-secondary')
			)}
		>
			{#if empty}
				<span>–</span>
			{:else}
				<AmountView value={shown} places={0} />
			{/if}
		</button>
	</td>
{/snippet}

{#snippet sortActions()}
	<Segmented
		label={t('cashflow.compareSortAria')}
		value={sort}
		options={sortOptions}
		onchange={(next) => (sort = next)}
	/>
{/snippet}

<Panel
	{title}
	actions={side === 'expenses' && hasPair && hasRows ? sortActions : undefined}
	class={className}
>
	{#if !hasRows}
		<p class="text-body text-ink-secondary">
			{side === 'income' ? t('cashflow.nothingCameIn') : t('cashflow.nothingSpent')}
		</p>
	{:else}
		<div class="-mx-1 overflow-x-auto px-1">
			<table class="w-full min-w-[20rem] border-collapse text-left">
				<thead>
					<tr class="border-b border-line text-caption font-medium text-ink-muted">
						<th
							scope="col"
							class="sticky left-0 z-10 min-w-[8rem] max-w-[9.5rem] bg-panel py-2 pr-3 font-medium sm:min-w-[10.5rem] sm:max-w-none"
						>
							{side === 'income' ? t('cashflow.colSource') : t('cashflow.colCategory')}
						</th>
						{#each years as item (item.year)}
							{@const isFocus = item.year === focusYear}
							<th
								scope="col"
								class={cn(
									'min-w-[5.75rem] px-3 py-2 text-right align-bottom font-medium tabular-nums',
									isFocus && 'text-ink'
								)}
							>
								<span class="inline-flex items-center justify-end gap-1.5">
									<span
										class="size-2 shrink-0 rounded-full"
										style:background={yearColors.get(item.year) ?? 'var(--data-other)'}
										aria-hidden="true"
									></span>
									<span class={isFocus ? 'font-semibold text-ink' : 'text-ink-secondary'}>
										{item.year}
									</span>
								</span>
								{#if item.partial}
									<span class="block text-[0.7rem] font-normal text-ink-muted">
										{t('cashflow.compareMonthsShort', { months: item.months })}
									</span>
								{/if}
							</th>
						{/each}
						{#if hasPair && focus && baseline}
							<th scope="col" class="min-w-[7rem] py-2 pl-3 text-right align-bottom font-medium">
								<ColumnHint
									label={t('cashflow.compareColChange')}
									hint={t('cashflow.compareColChangeHint', {
										focus: focus.year,
										baseline: baseline.year,
										unit: unitLabel
									})}
								/>
							</th>
						{/if}
					</tr>
				</thead>

				{#if side === 'income'}
					<tbody class="divide-y divide-line">
						{#each incomeGroups as { group, sources, totalsByYear } (group)}
							{@const color = incomeColor(group)}
							{@const gDelta = groupDelta(totalsByYear)}
							<tr class="bg-sunken dark:bg-raised">
								<th
									scope="row"
									class="sticky left-0 z-10 bg-sunken py-1.5 pr-3 pl-2 dark:bg-raised"
								>
									<span class="inline-flex items-center gap-2">
										<span
											class="size-2 shrink-0 rounded-mark"
											style:background={color}
											aria-hidden="true"
										></span>
										<span
											class="text-caption font-semibold tracking-wider text-ink-secondary uppercase"
										>
											{incomeGroupName(group)}
										</span>
									</span>
								</th>
								{#each years as item (item.year)}
									{@const grpVal = norm(totalsByYear[String(item.year)] ?? '0.00', item)}
									<td
										class={cn(
											'px-3 py-1.5 text-right text-small font-semibold tabular-nums',
											grpVal.startsWith('-') ? 'text-loss' : 'text-ink'
										)}
									>
										<AmountView value={grpVal} places={0} />
									</td>
								{/each}
								{#if hasPair}
									<td class="py-1.5 pl-3 text-right">
										{@render deltaCell(gDelta)}
									</td>
								{/if}
							</tr>

							{#each sources as source (source.key)}
								{@const delta = rowDelta(source.years)}
								{@const labelActive = focusYear !== null && isSelectedCell(source.name, focusYear)}
								<tr>
									<th scope="row" class="sticky left-0 z-10 bg-panel py-1 pr-2 pl-4 font-normal">
										{#if focusYear !== null}
											<button
												type="button"
												aria-haspopup="dialog"
												aria-expanded={labelActive}
												aria-label={t('cashflow.compareRowAria', {
													name: source.name,
													year: focusYear
												})}
												onclick={(event) =>
													onselect(source.name, focusYear, 'income', event.currentTarget)}
												class={cn(
													'inline-flex min-h-11 max-w-full items-center rounded-control px-1.5 text-left text-body transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-8',
													labelActive ? 'font-medium text-brand' : 'text-ink hover:text-brand'
												)}
											>
												<span class="truncate">{source.name}</span>
											</button>
										{:else}
											<span class="block truncate px-1.5 text-body text-ink">{source.name}</span>
										{/if}
									</th>
									{#each years as item (item.year)}
										{@render valueCell(
											source.name,
											item,
											cellForYear(source.years, item.year),
											false
										)}
									{/each}
									{#if hasPair}
										<td class="py-1.5 pl-3 text-right">
											{@render deltaCell(delta)}
										</td>
									{/if}
								</tr>
							{/each}
						{/each}
					</tbody>
				{:else}
					<tbody class="divide-y divide-line">
						{#each sortedSpending as category (category.key)}
							{@const canExpand = category.leaves.length > 1}
							{@const isOpen = canExpand && expanded.has(category.key)}
							{@const color = spendingColors.get(category.name) ?? 'var(--data-other)'}
							{@const delta = rowDelta(category.years)}
							{@const labelActive = focusYear !== null && isSelectedCell(category.name, focusYear)}
							<tr>
								<th scope="row" class="sticky left-0 z-10 bg-panel py-1 pr-2 font-normal">
									<div class="flex min-w-0 items-center gap-0.5">
										{#if canExpand}
											<button
												type="button"
												aria-expanded={isOpen}
												aria-label={t(
													isOpen
														? 'cashflow.compareCollapseSubcategories'
														: 'cashflow.compareExpandSubcategories',
													{ category: category.name }
												)}
												onclick={() => toggleExpand(category.key)}
												class="inline-flex size-11 shrink-0 items-center justify-center rounded-control text-ink-muted transition-colors hover:bg-sunken hover:text-ink focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:size-7 dark:hover:bg-raised"
											>
												{#if isOpen}
													<ChevronDown class="size-3.5" aria-hidden="true" />
												{:else}
													<ChevronRight class="size-3.5" aria-hidden="true" />
												{/if}
											</button>
										{:else}
											<span class="inline-block w-11 shrink-0 sm:w-7" aria-hidden="true"></span>
										{/if}
										{#if focusYear !== null}
											<button
												type="button"
												aria-haspopup="dialog"
												aria-expanded={labelActive}
												aria-label={t('cashflow.compareRowAria', {
													name: category.name,
													year: focusYear
												})}
												onclick={(event) =>
													onselect(category.name, focusYear, 'expenses', event.currentTarget)}
												class={cn(
													'inline-flex min-h-11 min-w-0 flex-1 items-center gap-2 rounded-control px-1.5 text-left text-body transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-8',
													labelActive ? 'font-medium text-brand' : 'text-ink hover:text-brand'
												)}
											>
												<span
													class="size-2 shrink-0 rounded-mark"
													style:background={color}
													aria-hidden="true"
												></span>
												<span class="truncate">{category.name}</span>
												{#if canExpand}
													<span class="shrink-0 text-caption text-ink-muted tabular-nums">
														<span aria-hidden="true">{category.leaves.length}</span>
														<span class="sr-only">
															({t('cashflow.compareSubcategoryCount', {
																count: category.leaves.length
															})})
														</span>
													</span>
												{/if}
											</button>
										{:else}
											<span
												class="inline-flex min-w-0 items-center gap-2 px-1.5 text-body text-ink"
											>
												<span
													class="size-2 shrink-0 rounded-mark"
													style:background={color}
													aria-hidden="true"
												></span>
												<span class="truncate">{category.name}</span>
											</span>
										{/if}
									</div>
								</th>
								{#each years as item (item.year)}
									{@render valueCell(
										category.name,
										item,
										cellForYear(category.years, item.year),
										false
									)}
								{/each}
								{#if hasPair}
									<td class="py-1.5 pl-3 text-right">
										{@render deltaCell(delta)}
									</td>
								{/if}
							</tr>

							{#if isOpen}
								{#each category.leaves as leaf (leaf.key)}
									{@const leafDelta = rowDelta(leaf.years)}
									{@const leafActive = focusYear !== null && isSelectedCell(leaf.name, focusYear)}
									<tr class="bg-panel">
										<th
											scope="row"
											class="sticky left-0 z-10 bg-panel py-0.5 pr-2 pl-7 font-normal sm:pl-7"
										>
											<div class="border-l-2 border-line pl-2.5">
												{#if focusYear !== null}
													<button
														type="button"
														aria-haspopup="dialog"
														aria-expanded={leafActive}
														aria-label={t('cashflow.compareRowAria', {
															name: leaf.name,
															year: focusYear
														})}
														onclick={(event) =>
															onselect(leaf.name, focusYear, 'expenses', event.currentTarget)}
														class={cn(
															'inline-flex min-h-11 max-w-full items-center rounded-control px-1.5 text-left text-small transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-7',
															leafActive
																? 'font-medium text-brand'
																: 'text-ink-secondary hover:text-brand'
														)}
													>
														<span class="truncate">{leaf.name}</span>
													</button>
												{:else}
													<span class="block truncate px-1.5 text-small text-ink-secondary">
														{leaf.name}
													</span>
												{/if}
											</div>
										</th>
										{#each years as item (item.year)}
											{@render valueCell(leaf.name, item, cellForYear(leaf.years, item.year), true)}
										{/each}
										{#if hasPair}
											<td class="py-1 pl-3 text-right">
												{@render deltaCell(leafDelta)}
											</td>
										{/if}
									</tr>
								{/each}
							{/if}
						{/each}
					</tbody>
				{/if}
			</table>
		</div>

		{#if focusPaidBack}
			<p class="mt-3 border-t border-line pt-3 text-caption text-ink-muted tabular-nums">
				{t('cashflow.compareGrossNote', {
					amount: `${money(displayAmount(focusPaidBack.paid_back, focusPaidBack.months, unit), 0)} ${unitSymbol}`,
					year: focusPaidBack.year
				})}
			</p>
		{/if}
	{/if}
</Panel>
