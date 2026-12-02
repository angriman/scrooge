<!--
@component
Cash Flow overview card: prominently surfaces Money in, Spent, and Saved (or Deficit) across a
3-column KPI grid, with % of salary spent (when work income is present, with a subtle toggle),
% of total income, year-over-year comparisons, and a horizontal split bar.
-->
<script lang="ts">
	import { approximate, currencySymbol, money, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Saved } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { summarizeLead } from './lead.js';

	interface Props {
		totals: Saved;
		yearBefore: Saved | null;
		currency: string;
		/** What the range is called, for the heading: `this year so far`, `2025`. */
		range: string;
		paidBack: string;
		/** Whether `% of salary` lines and the salary toggle are enabled (from `scrooge.yaml`). */
		salaryMetrics?: boolean;
	}

	let { totals, yearBefore, currency, range, paidBack, salaryMetrics = true }: Props = $props();

	let showSalary = $state(true);

	const summary = $derived(summarizeLead(totals, yearBefore));
	const salaryEnabled = $derived(salaryMetrics && summary.hasSalary);
	const showSalaryLines = $derived(salaryEnabled && showSalary);
	const hasPaidBack = $derived(approximate(paidBack) > 0);
	const unit = $derived(currencySymbol(currency));
	const formatMoney = (value: string) => `${money(value, 0)} ${unit}`;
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

<section
	class="rounded-lead border border-line bg-panel px-5 py-5"
	aria-labelledby="cashflow-overview"
>
	<div class="flex flex-wrap items-center justify-between gap-3">
		<h2 id="cashflow-overview" class="text-small font-medium text-ink-secondary">
			{t('cashflow.overviewTitle', { range })}
		</h2>
		{#if salaryEnabled}
			<button
				type="button"
				aria-pressed={showSalary}
				title={t('cashflow.salaryToggleTitle')}
				onclick={() => (showSalary = !showSalary)}
				class={cn(
					'inline-flex min-h-11 items-center gap-1.5 rounded-control border px-2.5 py-1 text-caption font-medium transition-colors sm:min-h-0',
					showSalary
						? 'border-brand/30 bg-brand-soft text-brand'
						: 'border-line bg-sunken text-ink-secondary hover:text-ink'
				)}
			>
				<span
					class={cn('size-1.5 rounded-full', showSalary ? 'bg-brand' : 'bg-ink-muted')}
					aria-hidden="true"
				></span>
				{t('cashflow.salaryToggle')}
			</button>
		{/if}
	</div>

	<div class="mt-4 grid grid-cols-1 divide-y divide-line md:grid-cols-3 md:divide-x md:divide-y-0">
		<div class="pb-4 md:pr-5 md:pb-0">
			<p class="text-small text-ink-secondary">{t('cashflow.moneyIn')}</p>
			<p class="mt-1 text-figure font-medium tracking-tight text-ink tabular-nums">
				<Amount value={totals.income} {currency} places={0} />
			</p>
			<div class="mt-2 space-y-1 text-small text-ink-secondary">
				{#if showSalaryLines}
					<p class="flex flex-wrap items-baseline gap-x-1.5">
						<span title={t('cashflow.salaryTitle')}>{t('cashflow.salary')}</span>
						<Amount value={totals.work} {currency} places={0} class="font-medium text-ink" />
						{#if summary.fromWork !== null}
							<span class="text-caption text-ink-muted tabular-nums">
								({percent(summary.fromWork, 0)})
							</span>
						{/if}
					</p>
				{/if}
				{#if summary.incomeChange !== null}
					<p class={cn('text-caption tabular-nums', summary.incomeChange.tone)}>
						{t('cashflow.pctVsYearBefore', { pct: summary.incomeChange.formatted })}
					</p>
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
			<p class="mt-1 text-figure font-medium tracking-tight text-ink tabular-nums">
				<Amount value={totals.spent} {currency} places={0} />
			</p>
			<div class="mt-2 space-y-1 text-small text-ink-secondary">
				{#if showSalaryLines && summary.spentOfSalary !== null}
					<p class="flex flex-wrap items-baseline gap-x-1.5">
						<span class="font-medium text-brand tabular-nums">
							{percent(summary.spentOfSalary)}
						</span>
						<span>{t('cashflow.ofSalarySpent')}</span>
						{#if summary.spentOfSalaryYoY !== null}
							<span class={cn('text-caption tabular-nums', summary.spentOfSalaryYoY.tone)}>
								({t('cashflow.pointsVsYearBefore', {
									points: summary.spentOfSalaryYoY.formatted
								})})
							</span>
						{/if}
					</p>
				{/if}
				{#if summary.hasIncomeRate && summary.spentOfIncome !== null}
					<p class="flex flex-wrap items-baseline gap-x-1.5">
						<span class="font-medium text-ink tabular-nums">
							{percent(summary.spentOfIncome)}
						</span>
						<span>{t('cashflow.ofTotalIncome')}</span>
						{#if summary.spentOfIncomeYoY !== null}
							<span class={cn('text-caption tabular-nums', summary.spentOfIncomeYoY.tone)}>
								({t('cashflow.pointsVsYearBefore', {
									points: summary.spentOfIncomeYoY.formatted
								})})
							</span>
						{/if}
					</p>
				{/if}
				{#if summary.spentChange !== null}
					<p class={cn('text-caption tabular-nums', summary.spentChange.tone)}>
						{t('cashflow.pctVsYearBefore', { pct: summary.spentChange.formatted })}
					</p>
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
			<p
				class={cn(
					'mt-1 text-figure font-medium tracking-tight tabular-nums',
					summary.deficit ? 'text-loss' : 'text-ink'
				)}
			>
				<Amount value={summary.savedMagnitude} {currency} places={0} />
			</p>
			<div class="mt-2 space-y-1 text-small text-ink-secondary">
				{#if summary.hasIncomeRate && summary.savedOfIncome !== null}
					<p class="flex flex-wrap items-baseline gap-x-1.5">
						<span
							class={cn('font-medium tabular-nums', summary.deficit ? 'text-loss' : 'text-brand')}
						>
							{percent(summary.savedOfIncome)}
						</span>
						<span>{t('cashflow.ofTotalIncome')}</span>
						{#if summary.savedOfIncomeYoY !== null}
							<span class={cn('text-caption tabular-nums', summary.savedOfIncomeYoY.tone)}>
								({t('cashflow.pointsVsYearBefore', {
									points: summary.savedOfIncomeYoY.formatted
								})})
							</span>
						{/if}
					</p>
				{/if}
				{#if showSalaryLines && summary.savedOfSalary !== null}
					<p class="flex flex-wrap items-baseline gap-x-1.5">
						<span
							class={cn('font-medium tabular-nums', summary.deficit ? 'text-loss' : 'text-ink')}
						>
							{percent(summary.savedOfSalary)}
						</span>
						<span>{t('cashflow.ofSalaryAfter')}</span>
						{#if summary.savedOfSalaryYoY !== null}
							<span class={cn('text-caption tabular-nums', summary.savedOfSalaryYoY.tone)}>
								({t('cashflow.pointsVsYearBefore', {
									points: summary.savedOfSalaryYoY.formatted
								})})
							</span>
						{/if}
					</p>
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
