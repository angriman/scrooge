<!--
@component
Cash Flow summary card: prominently surfaces Money in, Spent, and Saved (or Deficit) across a
unified 3-column KPI grid (`LeadColumn`), with a right-aligned active period/date-range header,
unified `% of total income` / `% of salary` breakdowns (controlled via Appearance settings),
structured year-over-year comparisons, and a horizontal split bar.
-->
<script lang="ts">
	import { approximate, currencySymbol, money, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Saved } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import LeadColumn, { type LeadMetricRow } from './LeadColumn.svelte';
	import { priorPeriodLabel, summarizeLead } from './lead.js';

	interface Props {
		totals: Saved;
		yearBefore: Saved | null;
		currency: string;
		/** Active period and concrete date span for the right-aligned header. */
		range: string;
		/** Optional date bounds so YoY popovers show the concrete prior-year span (`2025` / `2024–2025`). */
		first?: string | null;
		last?: string | null;
		through?: string | null;
		paidBack: string;
		/** Whether `% of salary` metrics are enabled (from `scrooge.yaml`). */
		salaryMetrics?: boolean;
	}

	let {
		totals,
		yearBefore,
		currency,
		range,
		first = null,
		last = null,
		through = null,
		paidBack,
		salaryMetrics = true
	}: Props = $props();

	const summary = $derived(summarizeLead(totals, yearBefore));
	const priorLabel = $derived(priorPeriodLabel(first, last, through));
	const showSalary = $derived(salaryMetrics && summary.hasSalary);
	const hasPaidBack = $derived(approximate(paidBack) > 0);
	const unit = $derived(currencySymbol(currency));
	const formatMoney = (value: string) => `${money(value, 0)} ${unit}`;

	const incomeRows = $derived.by<LeadMetricRow[]>(() =>
		showSalary
			? [
					{
						kind: 'amount',
						label: t('cashflow.salary'),
						labelTitle: t('cashflow.salaryTitle'),
						value: totals.work,
						badge: summary.fromWork !== null ? percent(summary.fromWork, 0) : null
					}
				]
			: []
	);

	const spentRows = $derived.by<LeadMetricRow[]>(() => {
		const rows: LeadMetricRow[] = [];
		if (summary.hasIncomeRate && summary.spentOfIncome !== null) {
			rows.push({
				kind: 'share',
				value: summary.spentOfIncome,
				label: t('cashflow.ofTotalIncome'),
				valueClass: 'text-ink',
				yoy: summary.spentOfIncomeYoY
			});
		}
		if (showSalary && summary.spentOfSalary !== null) {
			rows.push({
				kind: 'share',
				value: summary.spentOfSalary,
				label: t('cashflow.ofSalary'),
				valueClass: 'text-ink',
				yoy: summary.spentOfSalaryYoY
			});
		}
		return rows;
	});

	const savedRows = $derived.by<LeadMetricRow[]>(() => {
		const rows: LeadMetricRow[] = [];
		if (summary.hasIncomeRate && summary.savedOfIncome !== null) {
			rows.push({
				kind: 'share',
				value: summary.savedOfIncome,
				label: t('cashflow.ofTotalIncome'),
				valueClass: summary.deficit ? 'text-loss' : 'text-gain',
				yoy: summary.savedOfIncomeYoY
			});
		}
		if (showSalary && summary.savedOfSalary !== null) {
			rows.push({
				kind: 'share',
				value: summary.savedOfSalary,
				label: t('cashflow.ofSalary'),
				valueClass: summary.deficit ? 'text-loss' : 'text-ink',
				yoy: summary.savedOfSalaryYoY
			});
		}
		return rows;
	});

	const hasIncomeNotes = $derived(
		(showSalary && summary.incomeBelowSalary) || !summary.hasIncomeRate
	);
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

{#snippet incomeNotes()}
	{#if showSalary && summary.incomeBelowSalary}
		<p class="text-caption text-ink-muted">{t('cashflow.incomeBelowSalaryNote')}</p>
	{/if}
	{#if !summary.hasIncomeRate}
		<p class="text-caption text-ink-muted">
			{t(summary.hasIncome ? 'cashflow.littleCameIn' : 'cashflow.nothingCameIn')}
		</p>
	{/if}
{/snippet}

{#snippet spentNotes()}
	<p class="text-caption text-ink-muted">
		{t('cashflow.afterPaidBackBefore')}
		<Amount value={paidBack} {currency} places={0} class="text-ink-secondary" />
		{t('cashflow.afterPaidBackAfter')}
	</p>
{/snippet}

{#snippet savedNotes()}
	<p class="text-caption text-ink-muted">{t('cashflow.shortfallNote')}</p>
{/snippet}

<section
	class="rounded-lead border border-line bg-panel px-5 py-5"
	aria-labelledby="cashflow-overview"
>
	<header class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
		<h2 id="cashflow-overview" class="text-title font-medium text-ink">
			{t('cashflow.overviewHeading')}
		</h2>
		<p class="text-right text-small text-ink-muted tabular-nums">{range}</p>
	</header>

	<div class="mt-3 grid grid-cols-1 divide-y divide-line md:grid-cols-3 md:divide-x md:divide-y-0">
		<LeadColumn
			label={t('cashflow.moneyIn')}
			value={totals.income}
			{currency}
			{priorLabel}
			change={summary.incomeChange}
			rows={incomeRows}
			notes={hasIncomeNotes ? incomeNotes : undefined}
		/>

		<LeadColumn
			label={t('cashflow.spent')}
			value={totals.spent}
			{currency}
			{priorLabel}
			change={summary.spentChange}
			rows={spentRows}
			notes={hasPaidBack ? spentNotes : undefined}
		/>

		<LeadColumn
			label={t(summary.deficit ? 'cashflow.deficit' : 'cashflow.saved')}
			value={summary.savedMagnitude}
			{currency}
			{priorLabel}
			valueClass={summary.deficit ? 'text-loss' : 'text-ink'}
			change={summary.savedChange}
			rows={savedRows}
			notes={summary.deficit ? savedNotes : undefined}
		/>
	</div>

	{#if summary.hasBar}
		<div class="mt-5 border-t border-line pt-4">
			<div
				class="flex h-2 w-full gap-0.5 overflow-hidden rounded-full bg-sunken"
				role="img"
				aria-label={barLabel}
				title={barLabel}
			>
				{#if summary.spentBarPct > 0}
					<span class="block h-full bg-ink-muted" style:width="{summary.spentBarPct}%"></span>
				{/if}
				{#if summary.savedBarPct > 0}
					<span class="block h-full bg-gain" style:width="{summary.savedBarPct}%"></span>
				{/if}
				{#if summary.overspendBarPct > 0}
					<span class="block h-full bg-loss" style:width="{summary.overspendBarPct}%"></span>
				{/if}
			</div>
			<div class="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-caption text-ink-secondary">
				{#if summary.spentBarPct > 0}
					<span class="inline-flex items-center gap-1.5">
						<span class="size-2 rounded-mark bg-ink-muted" aria-hidden="true"></span>
						<span>{t('cashflow.spent')}</span>
						{#if summary.hasIncomeRate && summary.spentOfIncome !== null}
							<span class="text-ink-muted tabular-nums">{percent(summary.spentOfIncome)}</span>
						{/if}
					</span>
				{/if}
				{#if summary.savedBarPct > 0}
					<span class="inline-flex items-center gap-1.5">
						<span class="size-2 rounded-mark bg-gain" aria-hidden="true"></span>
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
