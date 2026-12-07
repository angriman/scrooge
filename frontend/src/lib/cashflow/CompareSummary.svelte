<!--
@component
Section 1 of Cash Flow Compare: tabular headline comparison across every committed calendar year
for Money in (expandable into Work / Investments / Other), Spent (with optional Paid back row in
single-person mode), Saved / Deficit, Savings rate (% of income), and % of salary (when enabled),
plus a right-aligned Change column between baseline and focus year.
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Download from '@lucide/svelte/icons/download';
	import { incomeGroupName } from '#lib/design/data.js';
	import { approximate, money, percent, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Amount, CashFlowCompareReport, CompareYear } from '#lib/types.js';
	import AmountView from '#lib/ui/Amount.svelte';
	import Button from '#lib/ui/Button.svelte';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		compareAlignmentSubtitle,
		compareDelta,
		comparePointsDelta,
		displayAmount,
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

	const years = $derived(report.years);
	const byYear = $derived(new Map(years.map((y) => [y.year, y])));
	const focus = $derived(focusYear !== null ? (byYear.get(focusYear) ?? null) : null);
	const baseline = $derived(baselineYear !== null ? (byYear.get(baselineYear) ?? null) : null);
	const hasPair = $derived(focus !== null && baseline !== null);

	const subtitle = $derived(compareAlignmentSubtitle(report));
	const unitLabel = $derived(
		unit === 'monthly' ? t('cashflow.compareUnitMonthly') : t('cashflow.compareUnitTotal')
	);
	const hasPaidBack = $derived(years.some((y) => approximate(y.paid_back) !== 0));
	const hasSalaryRate = $derived(salaryMetrics && years.some((y) => y.totals.rate_salary !== null));
	const anyIncomeGroups = $derived(
		GROUPS.filter((g) => years.some((y) => approximate(y.income_groups[g] ?? '0') !== 0))
	);
	const allDeficit = $derived(
		years.length > 0 && years.every((y) => approximate(y.totals.saved) < 0)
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

{#snippet pointsCell(change: ComparePointsDelta | null)}
	{#if change}
		<span class={cn('text-small font-medium tabular-nums', change.tone)}>
			{t('cashflow.comparePointsSuffix', { value: change.formatted })}
		</span>
	{:else}
		<span class="text-small text-ink-muted">–</span>
	{/if}
{/snippet}

<Panel
	title={t('cashflow.compareSummaryTitle')}
	note={subtitle}
	info={t('cashflow.compareSummaryInfo', { currency: report.currency })}
	infoLabel={t('cashflow.compareSummaryInfoAria')}
>
	{#snippet actions()}
		<Button variant="secondary" size="md" onclick={onexport}>
			<Download class="size-3.5 text-ink-secondary" aria-hidden="true" />
			<span>{t('cashflow.compareExportCsv')}</span>
		</Button>
	{/snippet}

	<div class="-mx-1 overflow-x-auto px-1">
		<table class="w-full min-w-[20rem] border-collapse text-left">
			<thead>
				<tr class="border-b border-line text-caption font-medium text-ink-muted">
					<th
						scope="col"
						class="sticky left-0 z-10 min-w-[7.5rem] bg-panel py-2 pr-3 font-medium sm:min-w-[9.5rem]"
					>
						{t('cashflow.compareColMetric')}
					</th>
					{#each years as item (item.year)}
						{@const isFocus = item.year === focusYear}
						<th
							scope="col"
							class={cn(
								'min-w-[6.25rem] px-2.5 py-2 text-right align-bottom font-medium tabular-nums',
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
						<th scope="col" class="min-w-[7.25rem] py-2 pl-3 text-right align-bottom font-medium">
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
			<tbody class="divide-y divide-line text-body">
				<!-- Money in (expandable by income group) -->
				<tr>
					<th scope="row" class="sticky left-0 z-10 bg-panel py-2.5 pr-3 font-medium text-ink">
						{#if anyIncomeGroups.length > 0}
							<button
								type="button"
								aria-expanded={incomeExpanded}
								aria-label={`${t('cashflow.moneyIn')} — ${t('cashflow.compareIncomeBreakdownToggle')}`}
								onclick={() => (incomeExpanded = !incomeExpanded)}
								class="-ml-1 inline-flex min-h-11 items-center gap-1.5 rounded-control px-1 text-left font-medium text-ink transition-colors hover:text-brand focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-0"
							>
								{#if incomeExpanded}
									<ChevronDown class="size-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
								{:else}
									<ChevronRight class="size-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
								{/if}
								<span>{t('cashflow.moneyIn')}</span>
							</button>
						{:else}
							{t('cashflow.moneyIn')}
						{/if}
					</th>
					{#each years as item (item.year)}
						{@const shown = val(item, item.totals.income)}
						<td
							class={cn(
								'px-2.5 py-2.5 text-right tabular-nums',
								item.year === focusYear ? 'font-medium text-ink' : 'text-ink-secondary'
							)}
						>
							<AmountView
								value={shown}
								currency={report.currency}
								places={0}
								class={shown.startsWith('-') ? 'text-loss' : undefined}
							/>
						</td>
					{/each}
					{#if hasPair}
						<td class="py-2.5 pl-3 text-right">
							{@render deltaCell(incomeDelta)}
						</td>
					{/if}
				</tr>

				{#if incomeExpanded}
					{#each anyIncomeGroups as group (group)}
						{@const grpDelta = amountChange((y) => y.income_groups[group] ?? '0', 'up')}
						<tr class="bg-panel">
							<th
								scope="row"
								class="sticky left-0 z-10 bg-panel py-2 pr-3 pl-4 text-small font-normal text-ink-secondary"
							>
								<span class="inline-flex items-center gap-2 border-l-2 border-line pl-2.5">
									<span
										class="size-2 shrink-0 rounded-mark"
										style:background={incomeColor(group)}
										aria-hidden="true"
									></span>
									<span>{incomeGroupName(group)}</span>
								</span>
							</th>
							{#each years as item (item.year)}
								{@const shown = val(item, item.income_groups[group] ?? '0')}
								<td class="px-2.5 py-2 text-right text-small text-ink-secondary tabular-nums">
									<AmountView
										value={shown}
										currency={report.currency}
										places={0}
										class={shown.startsWith('-') ? 'text-loss' : undefined}
									/>
								</td>
							{/each}
							{#if hasPair}
								<td class="py-2 pl-3 text-right">
									{@render deltaCell(grpDelta)}
								</td>
							{/if}
						</tr>
					{/each}
				{/if}

				<!-- Spent -->
				<tr>
					<th scope="row" class="sticky left-0 z-10 bg-panel py-2.5 pr-3 font-medium text-ink">
						{t('cashflow.spent')}
					</th>
					{#each years as item (item.year)}
						{@const shown = val(item, item.totals.spent)}
						<td
							class={cn(
								'px-2.5 py-2.5 text-right tabular-nums',
								item.year === focusYear ? 'font-medium text-ink' : 'text-ink-secondary'
							)}
						>
							<AmountView value={shown} currency={report.currency} places={0} />
						</td>
					{/each}
					{#if hasPair}
						<td class="py-2.5 pl-3 text-right">
							{@render deltaCell(spentDelta)}
						</td>
					{/if}
				</tr>

				<!-- Paid back (only when non-zero in single-person view) -->
				{#if hasPaidBack}
					<tr class="bg-panel">
						<th
							scope="row"
							class="sticky left-0 z-10 bg-panel py-2 pr-3 pl-4 text-small font-normal text-ink-secondary"
						>
							<span class="inline-flex items-center border-l-2 border-line pl-2.5">
								<ColumnHint
									label={t('cashflow.comparePaidBackRow')}
									hint={t('cashflow.comparePaidBackHint')}
									align="start"
								/>
							</span>
						</th>
						{#each years as item (item.year)}
							{@const shown = val(item, item.paid_back)}
							<td class="px-2.5 py-2 text-right text-small text-ink-secondary tabular-nums">
								{#if approximate(item.paid_back) === 0}
									<span class="text-ink-muted">–</span>
								{:else}
									<AmountView value={shown} currency={report.currency} places={0} />
								{/if}
							</td>
						{/each}
						{#if hasPair}
							<td class="py-2 pl-3 text-right">
								{@render deltaCell(paidBackDelta)}
							</td>
						{/if}
					</tr>
				{/if}

				<!-- Saved / Deficit -->
				<tr class="border-t border-line-strong">
					<th scope="row" class="sticky left-0 z-10 bg-panel py-2.5 pr-3 font-semibold text-ink">
						{allDeficit ? t('cashflow.deficit') : t('cashflow.saved')}
					</th>
					{#each years as item (item.year)}
						{@const shown = val(item, item.totals.saved)}
						{@const isNeg = approximate(shown) < 0}
						<td
							class={cn(
								'px-2.5 py-2.5 text-right font-semibold tabular-nums',
								isNeg ? 'text-loss' : item.year === focusYear ? 'text-gain' : 'text-ink'
							)}
						>
							<AmountView value={shown} currency={report.currency} places={0} />
						</td>
					{/each}
					{#if hasPair}
						<td class="py-2.5 pl-3 text-right">
							{@render deltaCell(savedDelta)}
						</td>
					{/if}
				</tr>

				<!-- Savings rate (% of income) -->
				<tr>
					<th
						scope="row"
						class="sticky left-0 z-10 bg-panel py-2.5 pr-3 text-small font-normal text-ink-secondary"
					>
						{t('cashflow.savingsRate')}
						<span class="text-caption text-ink-muted">({t('cashflow.colPctIncome')})</span>
					</th>
					{#each years as item (item.year)}
						<td
							class={cn(
								'px-2.5 py-2.5 text-right text-small tabular-nums',
								item.totals.rate === null
									? 'text-ink-muted'
									: item.year === focusYear
										? 'font-medium text-ink'
										: 'text-ink-secondary'
							)}
						>
							{item.totals.rate !== null ? percent(item.totals.rate, 1) : '–'}
						</td>
					{/each}
					{#if hasPair}
						<td class="py-2.5 pl-3 text-right">
							{@render pointsCell(rateDelta)}
						</td>
					{/if}
				</tr>

				<!-- % of salary (gated on cashflow_salary_metrics) -->
				{#if hasSalaryRate}
					<tr>
						<th
							scope="row"
							class="sticky left-0 z-10 bg-panel py-2.5 pr-3 text-small font-normal text-ink-secondary"
						>
							<ColumnHint
								label={t('cashflow.colPctSalary')}
								hint={t('cashflow.colPctSalaryTitle')}
								align="start"
							/>
						</th>
						{#each years as item (item.year)}
							<td
								class={cn(
									'px-2.5 py-2.5 text-right text-small tabular-nums',
									item.totals.rate_salary === null
										? 'text-ink-muted'
										: item.year === focusYear
											? 'font-medium text-ink'
											: 'text-ink-secondary'
								)}
							>
								{item.totals.rate_salary !== null ? percent(item.totals.rate_salary, 1) : '–'}
							</td>
						{/each}
						{#if hasPair}
							<td class="py-2.5 pl-3 text-right">
								{@render pointsCell(salaryRateDelta)}
							</td>
						{/if}
					</tr>
				{/if}
			</tbody>
		</table>
	</div>
</Panel>
