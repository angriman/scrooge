<!--
@component
Section 3 of Cash Flow Compare: Income sources × year and Spending categories × year matrices.
- Shares the exact fixed right-aligned column grid of `CompareSummary` so all three tables align
  vertically on both desktop and 390px mobile (showing Baseline | Focus | Change on mobile).
- Income mode groups rows under Work, Investments, Other with group totals.
- Spending mode offers Largest | Biggest increase | Biggest decrease | % change sorting (Segmented
  on desktop, Choice dropdown on mobile), omits redundant category swatches so colours stay
  reserved for years + gain/loss, and expands subcategories (`leaves`, sorted by active sort) via
  a non-nested sibling button carrying the subcategory count.
- Clicking any non-empty `(category/source/leaf, year)` cell (or clicking a row label, targeting
  focusYear) opens the range-aware SidePanel scoped to that exact category, side, and year span.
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
	import Choice from '#lib/ui/Choice.svelte';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		COMPARE_CHANGE_COL_WIDTH,
		COMPARE_SINGLE_YEAR_COL_WIDTH,
		COMPARE_YEAR_COL_WIDTH,
		cellForYear,
		compareDelta,
		displayAmount,
		groupCompareIncome,
		hasUnequalPairMonths,
		isMobileVisibleYear,
		isRoundedNegative,
		isRoundedZero,
		shortYear,
		shouldShowMonthSublabel,
		sortSpendingCategories,
		sortSpendingRows,
		type CompareDelta,
		type CompareSpendingSort,
		type CompareUnit
	} from './compare.js';
	import { incomeColor } from './names.js';

	interface Props {
		side: DetailSide;
		report: CashFlowCompareReport;
		unit: CompareUnit;
		focusYear: number | null;
		baselineYear: number | null;
		yearColors: ReadonlyMap<number, string>;
		sort?: CompareSpendingSort;
		onsort?: (sort: CompareSpendingSort) => void;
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
		sort = 'largest',
		onsort,
		selected = null,
		onselect,
		class: className
	}: Props = $props();

	let localSort = $state<CompareSpendingSort>('largest');
	let expanded = $state<ReadonlySet<string>>(new Set());

	const activeSort = $derived(onsort ? sort : localSort);
	function setSort(next: CompareSpendingSort) {
		if (onsort) onsort(next);
		else localSort = next;
	}

	const years = $derived(report.years);
	const monthsByYear = $derived(new Map(years.map((y) => [y.year, y.months])));
	const byYear = $derived(new Map(years.map((y) => [y.year, y])));
	const focus = $derived(focusYear !== null ? (byYear.get(focusYear) ?? null) : null);
	const baseline = $derived(baselineYear !== null ? (byYear.get(baselineYear) ?? null) : null);
	const hasPair = $derived(focus !== null && baseline !== null);
	const unequalMonths = $derived(hasUnequalPairMonths(report.align, unit, focus, baseline));
	const unitSymbol = $derived(currencySymbol(report.currency));
	const unitLabel = $derived(
		unit === 'monthly' ? t('cashflow.compareUnitMonthly') : t('cashflow.compareUnitTotal')
	);
	const subtitle = $derived(
		unit === 'monthly'
			? `${report.currency} · ${t('cashflow.compareUnitMonthly')}`
			: report.currency
	);
	const changeHint = $derived.by(() => {
		if (!focus || !baseline) return '';
		if (unequalMonths) {
			return t('cashflow.compareColChangeHintUnequal', {
				focus: focus.year,
				focusMonths: focus.months,
				baseline: baseline.year,
				baselineMonths: baseline.months
			});
		}
		return t('cashflow.compareColChangeHint', {
			focus: focus.year,
			baseline: baseline.year,
			unit: unitLabel
		});
	});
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
					activeSort
				)
			: []
	);
	const hasRows = $derived(side === 'income' ? incomeGroups.length > 0 : sortedSpending.length > 0);
	const tableMinWidth = $derived(
		years.length > 6 ? `${14 + years.length * 8 + (hasPair ? 9 : 0)}rem` : undefined
	);

	const sortOptions = $derived([
		{ value: 'largest' as const, label: t('cashflow.compareSortLargest') },
		{ value: 'increase' as const, label: t('cashflow.compareSortIncrease') },
		{ value: 'decrease' as const, label: t('cashflow.compareSortDecrease') },
		{ value: 'pct' as const, label: t('cashflow.compareSortPct') }
	]);
	const sortLabels = $derived(sortOptions.map((option) => option.label));
	const activeSortLabel = $derived(
		sortOptions.find((option) => option.value === activeSort)?.label ?? sortOptions[0].label
	);

	const title = $derived(
		side === 'income'
			? t('cashflow.compareIncomeMatrixTitle')
			: t('cashflow.compareSpendingMatrixTitle')
	);
	const caption = $derived(
		side === 'income'
			? t('cashflow.compareIncomeCaption', { currency: report.currency, unit: unitLabel })
			: t('cashflow.compareSpendingCaption', { currency: report.currency, unit: unitLabel })
	);

	const paidBackNote = $derived.by(() => {
		if (side !== 'expenses') return null;
		const withReimbursements = years.filter((y) => approximate(y.paid_back) !== 0);
		if (withReimbursements.length === 0) return null;
		const fmt = (y: CompareYear) => {
			const amt = `${money(displayAmount(y.paid_back, y.months, unit), 0)} ${unitSymbol}`;
			return unit === 'monthly' ? `${amt} ${t('cashflow.recurringPerMonth')}` : amt;
		};
		if (withReimbursements.length === 1) {
			const only = withReimbursements[0];
			return t('cashflow.compareGrossNote', { amount: fmt(only), year: only.year });
		}
		const details = withReimbursements.map((y) => `${y.year}: ${fmt(y)}`).join(', ');
		return t('cashflow.compareGrossNoteMulti', { details });
	});

	function norm(raw: Amount, year: CompareYear): Amount {
		return displayAmount(raw, year.months, unit);
	}

	function isEmptyCell(cell: CompareCell): boolean {
		return cell.count === 0 && approximate(cell.amount) === 0;
	}

	function rowDelta(cells: Readonly<Record<string, CompareCell>>): CompareDelta | null {
		if (!focus || !baseline) return null;
		const fCell = cellForYear(cells, focus.year);
		const bCell = cellForYear(cells, baseline.year);
		if (isEmptyCell(fCell) && isEmptyCell(bCell)) return null;
		const f = norm(fCell.amount, focus);
		const b = norm(bCell.amount, baseline);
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

	function yearVisibility(year: number): string | undefined {
		return isMobileVisibleYear(year, focusYear, baselineYear) ? undefined : 'hidden sm:table-cell';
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
		{@const isZero = isRoundedZero(change.delta)}
		<div class="flex flex-col items-end leading-tight tabular-nums">
			<span class={cn('text-small font-medium whitespace-nowrap', change.tone)}>
				{#if isZero}
					<AmountView value="0" places={0} />
				{:else}
					<AmountView value={change.delta} places={0} sign />
				{/if}
			</span>
			<span class="text-caption whitespace-nowrap text-ink-muted">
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
	{@const empty = isEmptyCell(cell)}
	{@const isNeg = isRoundedNegative(shown)}
	<td class={cn('px-0.5 py-1 text-right tabular-nums sm:px-1', yearVisibility(item.year))}>
		{#if empty}
			<span
				class={cn(
					'inline-flex min-h-11 w-full items-center justify-end px-0.5 text-ink-muted sm:min-h-8 sm:px-2',
					mutedRow ? 'text-small' : 'text-small sm:text-body'
				)}
			>
				–
			</span>
		{:else}
			<button
				type="button"
				aria-haspopup="dialog"
				aria-expanded={active}
				aria-label={t(
					unit === 'monthly' ? 'cashflow.compareCellAriaMonthly' : 'cashflow.compareCellAria',
					{
						name,
						year: item.year,
						amount: `${money(shown, 0)} ${unitSymbol}`
					}
				)}
				onclick={(event) => onselect(name, item.year, side, event.currentTarget)}
				class={cn(
					'inline-flex min-h-11 w-full cursor-pointer items-center justify-end rounded-control px-0.5 py-1.5 text-right whitespace-nowrap transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-8 sm:px-2 sm:py-1',
					mutedRow ? 'text-small' : 'text-small sm:text-body',
					active
						? 'bg-brand-soft font-medium text-brand'
						: 'hover:bg-sunken hover:text-ink dark:hover:bg-line/70 dark:hover:text-ink',
					!active &&
						(isNeg
							? 'text-loss'
							: item.year === focusYear && !mutedRow
								? 'font-medium text-ink'
								: 'text-ink-secondary')
				)}
			>
				<AmountView value={shown} places={0} />
			</button>
		{/if}
	</td>
{/snippet}

{#snippet sortActions()}
	<Segmented
		label={t('cashflow.compareSortAria')}
		value={activeSort}
		options={sortOptions}
		onchange={setSort}
		class="hidden sm:inline-flex"
	/>
	<Choice
		label={t('cashflow.compareSortAria')}
		value={activeSortLabel}
		options={sortLabels}
		onchange={(label) => {
			const match = sortOptions.find((option) => option.label === label);
			if (match) setSort(match.value);
		}}
		class="sm:hidden"
	/>
{/snippet}

<Panel
	{title}
	note={hasRows ? subtitle : undefined}
	actions={side === 'expenses' && hasPair && hasRows ? sortActions : undefined}
	class={className}
>
	{#if !hasRows}
		<p class="text-body text-ink-secondary">
			{side === 'income' ? t('cashflow.nothingCameIn') : t('cashflow.nothingSpent')}
		</p>
	{:else}
		<div class="overflow-x-auto">
			<table class="w-full table-fixed border-collapse text-left" style:min-width={tableMinWidth}>
				<caption class="sr-only">{caption}</caption>
				<colgroup>
					<col />
					{#each years as item (item.year)}
						{@const mobileVisible = isMobileVisibleYear(item.year, focusYear, baselineYear)}
						<col
							class={cn(
								hasPair ? COMPARE_YEAR_COL_WIDTH : COMPARE_SINGLE_YEAR_COL_WIDTH,
								!mobileVisible && 'hidden sm:table-column'
							)}
						/>
					{/each}
					{#if hasPair}
						<col class={COMPARE_CHANGE_COL_WIDTH} />
					{/if}
				</colgroup>
				<thead>
					<tr class="border-b border-line text-caption font-medium text-ink-muted">
						<th
							scope="col"
							class="sticky left-0 z-10 bg-panel py-2 pr-1.5 align-top font-medium sm:pr-3"
						>
							{side === 'income' ? t('cashflow.colSource') : t('cashflow.colCategory')}
						</th>
						{#each years as item (item.year)}
							{@const isFocus = item.year === focusYear}
							{@const isBaseline = item.year === baselineYear}
							<th
								scope="col"
								class={cn(
									hasPair ? COMPARE_YEAR_COL_WIDTH : COMPARE_SINGLE_YEAR_COL_WIDTH,
									'px-1 py-2 text-right align-top font-medium tabular-nums sm:px-3',
									yearVisibility(item.year)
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
						{#if hasPair && focus && baseline}
							<th
								scope="col"
								class={cn(
									COMPARE_CHANGE_COL_WIDTH,
									'py-2 pl-1.5 text-right align-top font-medium sm:pl-3'
								)}
							>
								<ColumnHint
									label={t('cashflow.compareColChange')}
									hint={changeHint}
									class="-mt-2 -mb-5 items-start pt-2 pb-1 sm:my-0 sm:items-center sm:py-0"
								/>
								<span
									class="mt-0.5 block text-caption font-normal whitespace-nowrap text-ink-muted tabular-nums"
								>
									<span class="hidden sm:inline">
										{t('cashflow.compareColChangePair', {
											focus: focus.year,
											baseline: baseline.year
										})}
									</span>
									<span class="sm:hidden">
										{t('cashflow.compareColChangePair', {
											focus: shortYear(focus.year),
											baseline: shortYear(baseline.year)
										})}
									</span>
								</span>
							</th>
						{/if}
					</tr>
				</thead>

				{#if side === 'income'}
					<tbody>
						{#each incomeGroups as { group, sources, totalsByYear }, groupIndex (group)}
							{@const color = incomeColor(group)}
							{@const gDelta = groupDelta(totalsByYear)}
							<tr class={cn('bg-sunken dark:bg-raised', groupIndex > 0 && 'border-t border-line')}>
								<th
									scope="row"
									class="sticky left-0 z-10 bg-sunken py-1.5 pr-1.5 pl-1.5 sm:pr-3 sm:pl-2 dark:bg-raised"
								>
									<span class="inline-flex max-w-full items-center gap-1.5 sm:gap-2">
										<span
											class="size-2 shrink-0 rounded-mark"
											style:background={color}
											aria-hidden="true"
										></span>
										<span
											class="truncate text-caption font-semibold text-ink-secondary uppercase sm:tracking-wider"
										>
											{incomeGroupName(group)}
										</span>
									</span>
								</th>
								{#each years as item (item.year)}
									{@const grpVal = norm(totalsByYear[String(item.year)] ?? '0.00', item)}
									<td
										class={cn(
											'px-1 py-1.5 text-right text-small font-semibold whitespace-nowrap tabular-nums sm:px-3',
											isRoundedNegative(grpVal) ? 'text-loss' : 'text-ink',
											yearVisibility(item.year)
										)}
									>
										<AmountView value={grpVal} places={0} />
									</td>
								{/each}
								{#if hasPair}
									<td class="py-1.5 pl-1.5 text-right sm:pl-3">
										{@render deltaCell(gDelta)}
									</td>
								{/if}
							</tr>

							{#each sources as source (source.key)}
								{@const delta = rowDelta(source.years)}
								{@const labelActive = focusYear !== null && isSelectedCell(source.name, focusYear)}
								<tr
									class="border-t border-line transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
								>
									<th
										scope="row"
										class="sticky left-0 z-10 bg-panel py-1 pr-1.5 pl-2 font-normal sm:pr-2 sm:pl-4"
									>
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
													'inline-flex min-h-11 min-w-11 max-w-full cursor-pointer items-center rounded-control px-1 text-left text-small transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-8 sm:min-w-0 sm:px-1.5 sm:text-body',
													labelActive ? 'font-medium text-brand' : 'text-ink hover:text-brand'
												)}
											>
												<span class="truncate">{source.name}</span>
											</button>
										{:else}
											<span class="block truncate px-1 text-small text-ink sm:px-1.5 sm:text-body">
												{source.name}
											</span>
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
										<td class="py-1.5 pl-1.5 text-right sm:pl-3">
											{@render deltaCell(delta)}
										</td>
									{/if}
								</tr>
							{/each}
						{/each}
					</tbody>
				{:else}
					<tbody>
						{#each sortedSpending as category, catIndex (category.key)}
							{@const canExpand = category.leaves.length > 1}
							{@const isOpen = canExpand && expanded.has(category.key)}
							{@const delta = rowDelta(category.years)}
							{@const labelActive = focusYear !== null && isSelectedCell(category.name, focusYear)}
							{@const sortedLeaves = isOpen
								? sortSpendingRows(
										category.leaves,
										focusYear,
										baselineYear,
										monthsByYear,
										unit,
										activeSort
									)
								: []}
							<tr
								class={cn(
									'transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40',
									catIndex > 0 && 'border-t border-line'
								)}
							>
								<th scope="row" class="sticky left-0 z-10 bg-panel py-1 pr-1.5 font-normal sm:pr-2">
									<div class="flex min-w-0 items-center gap-0.5 sm:gap-1">
										{#if canExpand}
											<button
												type="button"
												data-sidepanel-trigger
												aria-expanded={isOpen}
												aria-label={t(
													isOpen
														? 'cashflow.compareCollapseSubcategories'
														: 'cashflow.compareExpandSubcategories',
													{ category: category.name, count: category.leaves.length }
												)}
												onclick={() => toggleExpand(category.key)}
												class="-ml-2.5 inline-flex size-11 shrink-0 cursor-pointer items-center justify-center gap-0.5 rounded-control text-ink-muted transition-colors hover:bg-sunken hover:text-ink focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:ml-0 sm:h-7 sm:w-10 sm:justify-start sm:px-1.5 dark:hover:bg-line/70"
											>
												{#if isOpen}
													<ChevronDown class="size-3.5 shrink-0" aria-hidden="true" />
												{:else}
													<ChevronRight class="size-3.5 shrink-0" aria-hidden="true" />
												{/if}
												<span class="hidden text-caption tabular-nums sm:inline" aria-hidden="true">
													{category.leaves.length}
												</span>
											</button>
										{:else}
											<span class="inline-block w-[2.125rem] shrink-0 sm:w-10" aria-hidden="true"
											></span>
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
													'inline-flex min-h-11 min-w-11 max-w-full cursor-pointer items-center rounded-control px-1 text-left text-small transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-8 sm:min-w-0 sm:px-1.5 sm:text-body',
													labelActive ? 'font-medium text-brand' : 'text-ink hover:text-brand'
												)}
											>
												<span class="truncate">{category.name}</span>
											</button>
										{:else}
											<span
												class="block min-w-0 truncate px-1 text-small text-ink sm:px-1.5 sm:text-body"
											>
												{category.name}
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
									<td class="py-1.5 pl-1.5 text-right sm:pl-3">
										{@render deltaCell(delta)}
									</td>
								{/if}
							</tr>

							{#if isOpen}
								{#each sortedLeaves as leaf (leaf.key)}
									{@const leafDelta = rowDelta(leaf.years)}
									{@const leafActive = focusYear !== null && isSelectedCell(leaf.name, focusYear)}
									<tr
										class="border-t border-line bg-panel transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
									>
										<th
											scope="row"
											class="sticky left-0 z-10 bg-panel py-0.5 pr-1.5 pl-4 font-normal sm:pr-2 sm:pl-10"
										>
											<div class="border-l-2 border-line pl-2 sm:pl-2.5">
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
															'inline-flex min-h-11 min-w-11 max-w-full cursor-pointer items-center rounded-control px-1 text-left text-small transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-7 sm:min-w-0 sm:px-1.5',
															leafActive
																? 'font-medium text-brand'
																: 'text-ink-secondary hover:text-brand'
														)}
													>
														<span class="truncate">{leaf.name}</span>
													</button>
												{:else}
													<span class="block truncate px-1 text-small text-ink-secondary sm:px-1.5">
														{leaf.name}
													</span>
												{/if}
											</div>
										</th>
										{#each years as item (item.year)}
											{@render valueCell(leaf.name, item, cellForYear(leaf.years, item.year), true)}
										{/each}
										{#if hasPair}
											<td class="py-1 pl-1.5 text-right sm:pl-3">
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

		{#if paidBackNote}
			<p class="mt-3 border-t border-line pt-3 text-caption text-ink-muted tabular-nums">
				{paidBackNote}
			</p>
		{/if}
	{/if}
</Panel>
