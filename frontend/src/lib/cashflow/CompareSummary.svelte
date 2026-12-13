<!--
@component
Section 1 of Cash Flow Compare: tabular headline comparison across every committed calendar year
for Money in (expandable into Work / Investments / Other), Spent (with optional Paid back row in
single-person mode), Saved / Deficit, Savings rate (% of income), and % of salary (when enabled),
plus a right-aligned Change column between baseline and focus year. Uses the same fixed right-
aligned column grid as `CompareMatrix` so all three tables align vertically down the page.
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Download from '@lucide/svelte/icons/download';
	import { incomeGroupName } from '#lib/design/data.js';
	import { approximate, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Amount, CashFlowCompareReport, CompareYear } from '#lib/types.js';
	import AmountView from '#lib/ui/Amount.svelte';
	import Button from '#lib/ui/Button.svelte';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import { cn } from '#lib/ui/cn.js';
	import CompareDeltaCell from './CompareDeltaCell.svelte';
	import CompareTable from './CompareTable.svelte';
	import {
		absAmount,
		compareAlignmentSubtitle,
		compareDelta,
		compareHeaderState,
		comparePointsDelta,
		displayAmount,
		isRoundedNegative,
		yearVisibility,
		type CompareDelta,
		type ComparePointsDelta,
		type CompareUnit
	} from './compare.js';
	import { GROUPS, incomeColor } from './names.js';

	interface Props {
		report: CashFlowCompareReport;
		unit: CompareUnit;
		focusYear: number | null;
		baselineYear: number | null;
		yearColors: ReadonlyMap<number, string>;
		salaryMetrics: boolean;
		onexport: () => void;
	}

	let { report, unit, focusYear, baselineYear, yearColors, salaryMetrics, onexport }: Props =
		$props();

	let incomeExpanded = $state(false);

	const header = $derived(compareHeaderState(report, unit, focusYear, baselineYear));
	const years = $derived(header.years);
	const focus = $derived(header.focus);
	const baseline = $derived(header.baseline);
	const hasPair = $derived(header.hasPair);

	const subtitle = $derived(
		[
			compareAlignmentSubtitle(report),
			report.currency,
			unit === 'monthly' ? t('cashflow.compareUnitMonthly') : null
		]
			.filter(Boolean)
			.join(' · ')
	);
	const hasPaidBack = $derived(years.some((y) => approximate(y.paid_back) !== 0));
	const hasSalaryRate = $derived(salaryMetrics && years.some((y) => y.totals.rate_salary !== null));
	const anyIncomeGroups = $derived(
		GROUPS.filter((g) => years.some((y) => approximate(y.income_groups[g] ?? '0') !== 0))
	);
	const allDeficit = $derived(
		years.length > 0 && years.every((y) => isRoundedNegative(val(y, y.totals.saved)))
	);

	function val(year: CompareYear, raw: Amount): Amount {
		return displayAmount(raw, year.months, unit);
	}

	function amountChange(
		pick: (y: CompareYear) => Amount,
		favorable: 'up' | 'down'
	): CompareDelta | null {
		if (!focus || !baseline) return null;
		return compareDelta(val(focus, pick(focus)), val(baseline, pick(baseline)), favorable);
	}

	function rateChange(pick: (y: CompareYear) => Amount | null): ComparePointsDelta | null {
		if (!focus || !baseline) return null;
		return comparePointsDelta(pick(focus), pick(baseline), 'up');
	}

	const incomeDelta = $derived(amountChange((y) => y.totals.income, 'up'));
	const spentDelta = $derived(amountChange((y) => y.totals.spent, 'down'));
	const paidBackDelta = $derived(amountChange((y) => y.paid_back, 'up'));
	const savedDelta = $derived(amountChange((y) => y.totals.saved, 'up'));
	const rateDelta = $derived(rateChange((y) => y.totals.rate));
	const salaryRateDelta = $derived(rateChange((y) => y.totals.rate_salary));
</script>

{#snippet pointsCell(change: ComparePointsDelta | null)}
	{#if change}
		<span class={cn('text-small font-medium whitespace-nowrap tabular-nums', change.tone)}>
			{t('cashflow.comparePointsSuffix', { value: change.formatted })}
		</span>
	{:else}
		<span class="text-small text-ink-muted">–</span>
	{/if}
{/snippet}

<CompareTable
	{report}
	{unit}
	{focusYear}
	{baselineYear}
	{yearColors}
	title={t('cashflow.compareSummaryTitle')}
	note={subtitle}
	info={t('cashflow.compareSummaryInfo', { currency: report.currency })}
	infoLabel={t('cashflow.compareSummaryInfoAria')}
	caption={t('cashflow.compareSummaryCaption', {
		currency: report.currency,
		unit: header.unitLabel
	})}
	firstColLabel={t('cashflow.compareColMetric')}
>
	{#snippet actions()}
		<Button
			variant="secondary"
			size="md"
			aria-label={t('cashflow.compareDownloadCsvAria')}
			title={t('cashflow.compareDownloadCsvAria')}
			onclick={onexport}
		>
			<Download class="size-3.5 text-ink-secondary" aria-hidden="true" />
			<span class="hidden sm:inline">{t('ui.downloadCsv')}</span>
			<span class="sm:hidden">CSV</span>
		</Button>
	{/snippet}

	<tbody class="text-small sm:text-body">
		<!-- Money in (expandable by income group) -->
		<tr
			class="transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
		>
			<th
				scope="row"
				class="sticky left-0 z-10 bg-panel py-2.5 pr-1.5 font-medium text-ink sm:pr-3"
			>
				{#if anyIncomeGroups.length > 0}
					<button
						type="button"
						aria-expanded={incomeExpanded}
						aria-label={`${t('cashflow.moneyIn')} — ${t('cashflow.compareIncomeBreakdownToggle')}`}
						onclick={() => (incomeExpanded = !incomeExpanded)}
						class="-my-2 -ml-1 inline-flex min-h-11 max-w-full items-center gap-1 rounded-control px-1 text-left font-medium text-ink transition-colors hover:text-brand focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:my-0 sm:min-h-0"
					>
						<span class="truncate">{t('cashflow.moneyIn')}</span>
						{#if incomeExpanded}
							<ChevronDown class="size-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
						{:else}
							<ChevronRight class="size-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
						{/if}
					</button>
				{:else}
					<span class="block truncate">{t('cashflow.moneyIn')}</span>
				{/if}
			</th>
			{#each years as item (item.year)}
				{@const shown = val(item, item.totals.income)}
				<td
					class={cn(
						'px-1 py-2.5 text-right whitespace-nowrap tabular-nums sm:px-3',
						item.year === focusYear ? 'font-medium text-ink' : 'text-ink-secondary',
						yearVisibility(item.year, focusYear, baselineYear)
					)}
				>
					<AmountView
						value={shown}
						places={0}
						class={isRoundedNegative(shown) ? 'text-loss' : undefined}
					/>
				</td>
			{/each}
			{#if hasPair}
				<td class="py-2.5 pl-1.5 text-right sm:pl-3">
					<CompareDeltaCell change={incomeDelta} />
				</td>
			{/if}
		</tr>

		{#if incomeExpanded}
			{#each anyIncomeGroups as group (group)}
				{@const grpDelta = amountChange((y) => y.income_groups[group] ?? '0', 'up')}
				<tr
					class="border-t border-line bg-panel transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
				>
					<th
						scope="row"
						class="sticky left-0 z-10 bg-panel py-2 pr-1.5 pl-2 text-small font-normal text-ink-secondary sm:pr-3 sm:pl-4"
					>
						<span
							class="inline-flex max-w-full items-center gap-1.5 border-l-2 border-line pl-2 sm:gap-2 sm:pl-2.5"
						>
							<span
								class="size-2 shrink-0 rounded-mark"
								style:background={incomeColor(group)}
								aria-hidden="true"
							></span>
							<span class="truncate">{incomeGroupName(group)}</span>
						</span>
					</th>
					{#each years as item (item.year)}
						{@const shown = val(item, item.income_groups[group] ?? '0')}
						<td
							class={cn(
								'px-1 py-2 text-right text-small whitespace-nowrap text-ink-secondary tabular-nums sm:px-3',
								yearVisibility(item.year, focusYear, baselineYear)
							)}
						>
							<AmountView
								value={shown}
								places={0}
								class={isRoundedNegative(shown) ? 'text-loss' : undefined}
							/>
						</td>
					{/each}
					{#if hasPair}
						<td class="py-2 pl-1.5 text-right sm:pl-3">
							<CompareDeltaCell change={grpDelta} />
						</td>
					{/if}
				</tr>
			{/each}
		{/if}

		<!-- Spent -->
		<tr
			class="border-t border-line transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
		>
			<th
				scope="row"
				class="sticky left-0 z-10 bg-panel py-2.5 pr-1.5 font-medium text-ink sm:pr-3"
			>
				{t('cashflow.spent')}
			</th>
			{#each years as item (item.year)}
				{@const shown = val(item, item.totals.spent)}
				<td
					class={cn(
						'px-1 py-2.5 text-right whitespace-nowrap tabular-nums sm:px-3',
						item.year === focusYear ? 'font-medium text-ink' : 'text-ink-secondary',
						yearVisibility(item.year, focusYear, baselineYear)
					)}
				>
					<AmountView value={shown} places={0} />
				</td>
			{/each}
			{#if hasPair}
				<td class="py-2.5 pl-1.5 text-right sm:pl-3">
					<CompareDeltaCell change={spentDelta} />
				</td>
			{/if}
		</tr>

		<!-- Paid back (only when non-zero in single-person view) -->
		{#if hasPaidBack}
			<tr
				class="border-t border-line bg-panel transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
			>
				<th
					scope="row"
					class="sticky left-0 z-10 bg-panel py-2 pr-1.5 pl-2 text-small font-normal text-ink-secondary sm:pr-3 sm:pl-4"
				>
					<span class="inline-flex items-center border-l-2 border-line pl-2 sm:pl-2.5">
						<ColumnHint
							label={t('cashflow.comparePaidBackRow')}
							hint={t('cashflow.comparePaidBackHint')}
							align="start"
							class="-my-1.5 py-1.5"
						/>
					</span>
				</th>
				{#each years as item (item.year)}
					{@const shown = val(item, item.paid_back)}
					<td
						class={cn(
							'px-1 py-2 text-right text-small whitespace-nowrap text-ink-secondary tabular-nums sm:px-3',
							yearVisibility(item.year, focusYear, baselineYear)
						)}
					>
						{#if approximate(item.paid_back) === 0}
							<span class="text-ink-muted">–</span>
						{:else}
							<AmountView value={shown} places={0} />
						{/if}
					</td>
				{/each}
				{#if hasPair}
					<td class="py-2 pl-1.5 text-right sm:pl-3">
						<CompareDeltaCell change={paidBackDelta} />
					</td>
				{/if}
			</tr>
		{/if}

		<!-- Saved / Deficit -->
		<tr
			class="border-t border-line-strong transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
		>
			<th
				scope="row"
				class="sticky left-0 z-10 bg-panel py-2.5 pr-1.5 font-semibold text-ink sm:pr-3"
			>
				{allDeficit ? t('cashflow.deficit') : t('cashflow.saved')}
			</th>
			{#each years as item (item.year)}
				{@const shown = val(item, item.totals.saved)}
				{@const isNeg = isRoundedNegative(shown)}
				<td
					class={cn(
						'px-1 py-2.5 text-right font-semibold whitespace-nowrap tabular-nums sm:px-3',
						isNeg ? 'text-loss' : item.year === focusYear ? 'text-ink' : 'text-ink-secondary',
						yearVisibility(item.year, focusYear, baselineYear)
					)}
				>
					<AmountView value={allDeficit ? absAmount(shown) : shown} places={0} />
				</td>
			{/each}
			{#if hasPair}
				<td class="py-2.5 pl-1.5 text-right sm:pl-3">
					<CompareDeltaCell change={savedDelta} />
				</td>
			{/if}
		</tr>

		<!-- Savings rate (% of income) -->
		<tr
			class="border-t border-line transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
		>
			<th
				scope="row"
				class="sticky left-0 z-10 bg-panel py-2.5 pr-1.5 text-small font-normal text-ink-secondary sm:pr-3"
			>
				{t('cashflow.savingsRate')}
				<span class="block text-caption text-ink-muted sm:inline">
					({t('cashflow.colPctIncome')})
				</span>
			</th>
			{#each years as item (item.year)}
				<td
					class={cn(
						'px-1 py-2.5 text-right text-small whitespace-nowrap tabular-nums sm:px-3',
						item.totals.rate === null
							? 'text-ink-muted'
							: item.year === focusYear
								? 'font-medium text-ink'
								: 'text-ink-secondary',
						yearVisibility(item.year, focusYear, baselineYear)
					)}
				>
					{item.totals.rate !== null ? percent(item.totals.rate, 1) : '–'}
				</td>
			{/each}
			{#if hasPair}
				<td class="py-2.5 pl-1.5 text-right sm:pl-3">
					{@render pointsCell(rateDelta)}
				</td>
			{/if}
		</tr>

		<!-- % of salary (gated on cashflow_salary_metrics) -->
		{#if hasSalaryRate}
			<tr
				class="border-t border-line transition-colors hover:bg-sunken/50 motion-reduce:transition-none dark:hover:bg-raised/40"
			>
				<th
					scope="row"
					class="sticky left-0 z-10 bg-panel py-2.5 pr-1.5 text-small font-normal text-ink-secondary sm:pr-3"
				>
					<ColumnHint
						label={t('cashflow.colPctSalary')}
						hint={t('cashflow.colPctSalaryTitle')}
						align="start"
						class="-my-2 py-2"
					/>
				</th>
				{#each years as item (item.year)}
					<td
						class={cn(
							'px-1 py-2.5 text-right text-small whitespace-nowrap tabular-nums sm:px-3',
							item.totals.rate_salary === null
								? 'text-ink-muted'
								: item.year === focusYear
									? 'font-medium text-ink'
									: 'text-ink-secondary',
							yearVisibility(item.year, focusYear, baselineYear)
						)}
					>
						{item.totals.rate_salary !== null ? percent(item.totals.rate_salary, 1) : '–'}
					</td>
				{/each}
				{#if hasPair}
					<td class="py-2.5 pl-1.5 text-right sm:pl-3">
						{@render pointsCell(salaryRateDelta)}
					</td>
				{/if}
			</tr>
		{/if}
	</tbody>
</CompareTable>
