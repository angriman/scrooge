<!--
@component
Cash Flow overview card: prominently surfaces Money in, Spent, and Saved (or Deficit) across a
3-column KPI grid, with unified `% of total income` / `% of salary` breakdowns (controlled via
Appearance settings), structured year-over-year comparisons, and a horizontal split bar.
-->
<script lang="ts">
	import { approximate, currencySymbol, money, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Saved } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { summarizeLead, type DeltaTone, type PointsDelta } from './lead.js';

	interface Props {
		totals: Saved;
		yearBefore: Saved | null;
		currency: string;
		/** What the range is called, for the heading: `this year so far`, `2025`. */
		range: string;
		paidBack: string;
		/** Whether `% of salary` metrics are enabled (from `scrooge.yaml`). */
		salaryMetrics?: boolean;
	}

	let { totals, yearBefore, currency, range, paidBack, salaryMetrics = true }: Props = $props();

	const summary = $derived(summarizeLead(totals, yearBefore));
	const showSalary = $derived(salaryMetrics && summary.hasSalary);
	const hasPaidBack = $derived(approximate(paidBack) > 0);
	const unit = $derived(currencySymbol(currency));
	const formatMoney = (value: string) => `${money(value, 0)} ${unit}`;
	const headlinePillTone = (tone: DeltaTone) =>
		tone === 'text-gain'
			? 'bg-gain-soft text-gain'
			: tone === 'text-loss'
				? 'bg-loss-soft text-loss'
				: 'bg-sunken text-ink-secondary dark:bg-raised';
	const barLabel = $derived(
		summary.deficit
			? t('cashflow.barDeficitAria', {
					spent: formatMoney(totals.spent),
					income: formatMoney(totals.income),
					deficit: formatMoney(summary.savedMagnitude)
				})
			: t('cashflow.barAria', {
					spent: formatMoney(totals.spent),
					saved: formatMoney(summary.savedMagnitude),
					income: formatMoney(totals.income)
				})
	);
</script>

{#snippet shareRow(value: string, label: string, valueClass: string, yoy: PointsDelta | null)}
	<div class="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
		<span class="inline-flex items-baseline gap-1.5">
			<span class={cn('font-medium tabular-nums', valueClass)}>{percent(value)}</span>
			<span>{label}</span>
		</span>
		{#if yoy !== null}
			<span
				class={cn(
					'inline-flex items-center rounded-control bg-sunken px-1.5 py-0.5 text-caption font-medium whitespace-nowrap tabular-nums dark:bg-raised',
					yoy.tone
				)}
				title={t('cashflow.colVsYearBeforeTitle')}
			>
				{t('cashflow.pointsVsYearBefore', { points: yoy.formatted })}
			</span>
		{/if}
	</div>
{/snippet}

<section
	class="rounded-lead border border-line bg-panel px-5 py-5"
	aria-labelledby="cashflow-overview"
>
	<h2 id="cashflow-overview" class="text-small font-medium text-ink-secondary">
		{t('cashflow.overviewTitle', { range })}
	</h2>

	<div class="mt-4 grid grid-cols-1 divide-y divide-line md:grid-cols-3 md:divide-x md:divide-y-0">
		<div class="pb-4 md:pr-5 md:pb-0">
			<p class="text-small text-ink-secondary">{t('cashflow.moneyIn')}</p>
			<div class="mt-1 flex flex-wrap items-baseline justify-between gap-x-2.5 gap-y-1">
				<p class="text-figure font-medium tracking-tight text-ink tabular-nums">
					<Amount value={totals.income} {currency} places={0} />
				</p>
				{#if summary.incomeChange !== null}
					<span
						class={cn(
							'inline-flex items-center rounded-control px-1.5 py-0.5 text-caption font-medium whitespace-nowrap tabular-nums',
							headlinePillTone(summary.incomeChange.tone)
						)}
						title={t('cashflow.colVsYearBeforeTitle')}
					>
						{t('cashflow.pctVsYearBefore', { pct: summary.incomeChange.formatted })}
					</span>
				{/if}
			</div>
			<div class="mt-2.5 space-y-1.5 text-small text-ink-secondary">
				{#if showSalary}
					<div class="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
						<span class="inline-flex items-baseline gap-1.5">
							<span title={t('cashflow.salaryTitle')}>{t('cashflow.salary')}</span>
							<Amount value={totals.work} {currency} places={0} class="font-medium text-ink" />
						</span>
						{#if summary.fromWork !== null}
							<span
								class="rounded-control bg-sunken px-1.5 py-0.5 text-caption text-ink-muted tabular-nums dark:bg-raised"
							>
								{percent(summary.fromWork, 0)}
							</span>
						{/if}
					</div>
					{#if summary.incomeBelowSalary}
						<p class="text-caption text-ink-muted">{t('cashflow.incomeBelowSalaryNote')}</p>
					{/if}
				{/if}
				{#if !summary.hasIncomeRate}
					<p class="text-caption text-ink-muted">
						{t(summary.hasIncome ? 'cashflow.littleCameIn' : 'cashflow.nothingCameIn')}
					</p>
				{/if}
			</div>
		</div>

		<div class="py-4 md:px-5 md:py-0">
			<p class="text-small text-ink-secondary">{t('cashflow.spent')}</p>
			<div class="mt-1 flex flex-wrap items-baseline justify-between gap-x-2.5 gap-y-1">
				<p class="text-figure font-medium tracking-tight text-ink tabular-nums">
					<Amount value={totals.spent} {currency} places={0} />
				</p>
				{#if summary.spentChange !== null}
					<span
						class={cn(
							'inline-flex items-center rounded-control px-1.5 py-0.5 text-caption font-medium whitespace-nowrap tabular-nums',
							headlinePillTone(summary.spentChange.tone)
						)}
						title={t('cashflow.colVsYearBeforeTitle')}
					>
						{t('cashflow.pctVsYearBefore', { pct: summary.spentChange.formatted })}
					</span>
				{/if}
			</div>
			<div class="mt-2.5 space-y-1.5 text-small text-ink-secondary">
				{#if summary.hasIncomeRate && summary.spentOfIncome !== null}
					{@render shareRow(
						summary.spentOfIncome,
						t('cashflow.ofTotalIncome'),
						'text-ink',
						summary.spentOfIncomeYoY
					)}
				{/if}
				{#if showSalary && summary.spentOfSalary !== null}
					{@render shareRow(
						summary.spentOfSalary,
						t('cashflow.ofSalarySpent'),
						'text-ink',
						summary.spentOfSalaryYoY
					)}
				{/if}
				{#if hasPaidBack}
					<p class="text-caption text-ink-muted">
						{t('cashflow.afterPaidBackBefore')}
						<Amount value={paidBack} {currency} places={0} class="text-ink-secondary" />
						{t('cashflow.afterPaidBackAfter')}
					</p>
				{/if}
			</div>
		</div>

		<div class="pt-4 md:pt-0 md:pl-5">
			<p class="text-small text-ink-secondary">
				{t(summary.deficit ? 'cashflow.deficit' : 'cashflow.saved')}
			</p>
			<div class="mt-1 flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
				<p
					class={cn(
						'text-figure font-medium tracking-tight tabular-nums',
						summary.deficit ? 'text-loss' : 'text-ink'
					)}
				>
					<Amount value={summary.savedMagnitude} {currency} places={0} />
				</p>
			</div>
			<div class="mt-2.5 space-y-1.5 text-small text-ink-secondary">
				{#if summary.hasIncomeRate && summary.savedOfIncome !== null}
					{@render shareRow(
						summary.savedOfIncome,
						t('cashflow.ofTotalIncome'),
						summary.deficit ? 'text-loss' : 'text-brand',
						summary.savedOfIncomeYoY
					)}
				{/if}
				{#if showSalary && summary.savedOfSalary !== null}
					{@render shareRow(
						summary.savedOfSalary,
						t('cashflow.ofSalaryAfter'),
						summary.deficit ? 'text-loss' : 'text-ink',
						summary.savedOfSalaryYoY
					)}
				{/if}
				{#if summary.deficit}
					<p class="text-caption text-ink-muted">{t('cashflow.shortfallNote')}</p>
				{/if}
			</div>
		</div>
	</div>

	{#if summary.hasBar}
		<div class="mt-5 border-t border-line pt-4">
			<div
				class="flex h-2 w-full overflow-hidden rounded-full bg-sunken"
				role="img"
				aria-label={barLabel}
				title={barLabel}
			>
				{#if summary.spentBarPct > 0}
					<span class="block h-full bg-ink-muted/50" style:width="{summary.spentBarPct}%"></span>
				{/if}
				{#if summary.savedBarPct > 0}
					<span class="block h-full bg-brand" style:width="{summary.savedBarPct}%"></span>
				{/if}
				{#if summary.overspendBarPct > 0}
					<span class="block h-full bg-loss" style:width="{summary.overspendBarPct}%"></span>
				{/if}
			</div>
			<div class="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-ink-secondary">
				{#if summary.spentBarPct > 0}
					<span class="inline-flex items-center gap-1.5">
						<span class="size-2 rounded-mark bg-ink-muted/50" aria-hidden="true"></span>
						<span>{t('cashflow.spent')}</span>
						{#if summary.hasIncomeRate && summary.spentOfIncome !== null}
							<span class="text-ink-muted tabular-nums">{percent(summary.spentOfIncome)}</span>
						{/if}
					</span>
				{/if}
				{#if summary.savedBarPct > 0}
					<span class="inline-flex items-center gap-1.5">
						<span class="size-2 rounded-mark bg-brand" aria-hidden="true"></span>
						<span>{t('cashflow.saved')}</span>
						{#if summary.hasIncomeRate && summary.savedOfIncome !== null}
							<span class="text-ink-muted tabular-nums">{percent(summary.savedOfIncome)}</span>
						{/if}
					</span>
				{/if}
				{#if summary.overspendBarPct > 0}
					<span class="inline-flex items-center gap-1.5">
						<span class="size-2 rounded-mark bg-loss" aria-hidden="true"></span>
						<span>{t('cashflow.deficit')}</span>
					</span>
				{/if}
			</div>
		</div>
	{/if}
</section>
