<!--
@component
The periods of the range as a table, oldest first: what came in, the salary within it, what
went out, what was kept, and what was kept as a part of income and of salary; the whole range
in the last row. On a narrow screen what went out is left out, as it is what came in less what
was kept: each rate keeps the amount it is a part of. Should the rest still not fit, the table
scrolls sideways, the page does not.
-->
<script lang="ts">
	import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowPeriod, Saved } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { canFocusPeriod, periodDateBounds, type PeriodBounds } from './overTime.js';
	import { periodRows, totalRow } from './table.js';

	interface Props {
		periods: CashFlowPeriod[];
		totals: Saved;
		currency: string;
		/** Whether salary and `% of salary` columns are enabled (from `scrooge.yaml`). */
		salaryMetrics?: boolean;
		/** Active Cash Flow range bounds used to clamp partial periods and suppress no-op Focus actions. */
		rangeFirst?: string | null;
		rangeLast?: string | null;
		through?: string | null;
		/** Focus Cash Flow on the chosen period row. */
		onfocusPeriod?: (period: CashFlowPeriod) => void;
		/** Build the `/transactions` link scoped to a period's exact bounds. */
		transactionsHref?: (bounds: PeriodBounds) => string;
	}

	let {
		periods,
		totals,
		currency,
		salaryMetrics = true,
		rangeFirst = null,
		rangeLast = null,
		through = null,
		onfocusPeriod,
		transactionsHref
	}: Props = $props();

	const rows = $derived(periodRows(periods));
	const total = $derived(totalRow(totals));
	const periodByKey = $derived(new Map(periods.map((period) => [period.name, period])));
	const activeRange = $derived({ first: rangeFirst, last: rangeLast, through });
	const amountFields = $derived(
		salaryMetrics
			? (['income', 'salary', 'spent', 'saved'] as const)
			: (['income', 'spent', 'saved'] as const)
	);
	// Every column after the first, with less room between them on a narrow screen.
	const CELL = 'pl-3 text-right sm:pl-4';
	// What went out, which a narrow screen leaves out.
	const amount = (field: string, cell: string) =>
		cn(cell, CELL, field === 'spent' && 'hidden sm:table-cell');
</script>

<div class="-mx-4 overflow-x-auto px-4">
	<table class="w-full text-small">
		<caption class="sr-only">{t('cashflow.tableCaption', { currency })}</caption>
		<thead class="text-caption text-ink-muted">
			<tr>
				<th class="pb-2 text-left font-normal">{t('cashflow.colPeriod')}</th>
				<th class={amount('income', 'pb-2 font-normal')}>{t('cashflow.cameIn')}</th>
				{#if salaryMetrics}
					<th class={amount('salary', 'pb-2 font-normal')}>
						<ColumnHint
							label={t('cashflow.salary')}
							hint={t('cashflow.salaryTitle')}
							class="whitespace-nowrap"
						/>
					</th>
				{/if}
				<th class={amount('spent', 'pb-2 font-normal')}>{t('cashflow.wentOut')}</th>
				<th class={amount('saved', 'pb-2 font-normal')}>{t('cashflow.saved')}</th>
				<th class={cn('pb-2 font-normal', CELL)}>{t('cashflow.colPctIncome')}</th>
				{#if salaryMetrics}
					<th class={cn('pb-2 font-normal', CELL)}>
						<ColumnHint
							label={t('cashflow.colPctSalary')}
							hint={t('cashflow.colPctSalaryTitle')}
							class="whitespace-nowrap"
						/>
					</th>
				{/if}
			</tr>
		</thead>
		<tbody>
			{#each rows as row (row.key)}
				{@const period = periodByKey.get(row.key)}
				{@const canFocus = Boolean(period && onfocusPeriod && canFocusPeriod(period, activeRange))}
				{@const txHref =
					period && transactionsHref
						? transactionsHref(periodDateBounds(period, activeRange))
						: null}
				<tr class="group/row border-t border-line">
					<th
						scope="row"
						class={cn(
							'text-left font-normal whitespace-nowrap text-ink-secondary',
							canFocus || txHref ? 'py-1 sm:py-2' : 'py-2'
						)}
					>
						{#if canFocus || txHref}
							<div class="inline-flex items-center gap-1">
								{#if canFocus && period && onfocusPeriod}
									<button
										type="button"
										data-table-focus={row.key}
										onclick={() => onfocusPeriod(period)}
										aria-label={t('cashflow.tableFocusPeriodAria', { period: row.period })}
										class="-ml-2 inline-flex min-h-11 min-w-11 items-center rounded-control px-2 text-left font-medium text-ink transition-colors hover:bg-sunken hover:text-brand focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:-ml-1.5 sm:min-h-0 sm:min-w-0 sm:px-1.5 sm:py-0.5 dark:hover:bg-raised"
									>
										{row.period}
									</button>
								{:else}
									<span>{row.period}</span>
								{/if}
								{#if txHref}
									<a
										href={txHref}
										data-table-transactions={row.key}
										aria-label={t('cashflow.tableViewTransactionsAria', { period: row.period })}
										class="inline-flex size-11 shrink-0 items-center justify-center rounded-control text-ink-muted transition-[opacity,color,background-color] hover:bg-sunken hover:text-brand focus-visible:opacity-100 focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:size-7 sm:opacity-0 sm:group-hover/row:opacity-100 sm:group-focus-within/row:opacity-100 dark:hover:bg-raised"
									>
										<ArrowUpRight class="size-3.5" aria-hidden="true" />
									</a>
								{/if}
							</div>
						{:else}
							{row.period}
						{/if}
					</th>
					{#each amountFields as field (field)}
						<td class={amount(field, 'py-2')}>
							<Amount
								value={row[field]}
								places={0}
								class={cn(field === 'saved' && row.saved.startsWith('-') && 'text-loss')}
							/>
						</td>
					{/each}
					<td class={cn('py-2 tabular-nums text-ink', CELL)}>{row.rate}</td>
					{#if salaryMetrics}
						<td class={cn('py-2 tabular-nums text-ink', CELL)}>{row.rateSalary}</td>
					{/if}
				</tr>
			{/each}
		</tbody>
		<tfoot class="font-medium text-ink">
			<tr class="border-t border-line-strong">
				<th scope="row" class="py-2 text-left font-medium whitespace-nowrap">{total.period}</th>
				{#each amountFields as field (field)}
					<td class={amount(field, 'py-2')}>
						<Amount
							value={total[field]}
							places={0}
							class={cn(field === 'saved' && total.saved.startsWith('-') && 'text-loss')}
						/>
					</td>
				{/each}
				<td class={cn('py-2 tabular-nums text-brand', CELL)}>{total.rate}</td>
				{#if salaryMetrics}
					<td class={cn('py-2 tabular-nums text-brand', CELL)}>{total.rateSalary}</td>
				{/if}
			</tr>
		</tfoot>
	</table>
</div>
{#if salaryMetrics}
	<p class="mt-2 text-caption text-ink-muted">{t('cashflow.tableNote')}</p>
{/if}
