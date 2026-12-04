<!--
@component
Inner content of the floating hover/tap readout card (`data-chart-readout`) on the Cash Flow
Over Time chart: renders the period name, Saved amount, savings-rate metrics (`Rate`,
`12-month rate`, plus salary-based rates when enabled via `cashflow_salary_metrics`), and per-period
income and spending category breakdowns.
-->
<script lang="ts">
	import { incomeGroupName } from '#lib/design/data.js';
	import { approximate, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { incomeColor, PAID_BACK, spendingPartName } from './names.js';
	import { RATE_KEY, type OverTimeBreakdown, type OverTimeDetail } from './overTime.js';

	interface Props {
		periodName: string;
		detail: OverTimeDetail;
		breakdown: OverTimeBreakdown;
		colors: Map<string, string>;
		currency: string;
		activeSeries: string | null;
	}

	let { periodName, detail, breakdown, colors, currency, activeSeries }: Props = $props();

	const rateRows = $derived.by(() => {
		const rows: { key: string; label: string; value: string }[] = [];
		if (detail.rate !== null) {
			rows.push({ key: 'rate', label: t('cashflow.rateShort'), value: detail.rate });
		}
		if (detail.rate_12 !== null) {
			rows.push({ key: 'rate_12', label: t('cashflow.twelveMonthRate'), value: detail.rate_12 });
		}
		if (detail.rate_salary !== null) {
			rows.push({
				key: 'rate_salary',
				label: t('cashflow.onSalaryShort'),
				value: detail.rate_salary
			});
		}
		if (detail.rate_salary_12 !== null) {
			rows.push({
				key: 'rate_salary_12',
				label: t('cashflow.twelveMonthOnSalary'),
				value: detail.rate_salary_12
			});
		}
		return rows;
	});

	const ratesDimmed = $derived(activeSeries !== null && activeSeries !== RATE_KEY);
	const savedNegative = $derived(detail.saved !== null && approximate(detail.saved) < 0);
</script>

<div class="font-medium text-ink">{periodName}</div>

{#if detail.saved !== null}
	<div class="mt-1 flex items-baseline justify-between gap-4 text-ink-secondary">
		<span>{t('cashflow.savedShort')}</span>
		<Amount
			value={detail.saved}
			{currency}
			places={0}
			class={cn('font-medium', savedNegative ? 'text-loss' : 'text-ink')}
		/>
	</div>
{/if}

{#if rateRows.length > 0}
	<dl
		class={cn(
			'mt-2 grid gap-1 border-t border-line pt-2 transition-opacity duration-150 motion-reduce:transition-none',
			ratesDimmed && 'opacity-55'
		)}
	>
		{#each rateRows as row (row.key)}
			<div class="flex items-baseline justify-between gap-4" data-rate-metric={row.key}>
				<dt class="text-ink-secondary">{row.label}</dt>
				<dd class="shrink-0 font-medium text-brand">{percent(row.value, 0)}</dd>
			</div>
		{/each}
	</dl>
{/if}

{#if breakdown.empty && rateRows.length === 0}
	<p class="mt-2 border-t border-line pt-2 text-ink-muted">
		{t('cashflow.overTimeEmptyPeriod')}
	</p>
{/if}

{#if breakdown.income.length > 0}
	<div class="mt-2 border-t border-line pt-2">
		<div class="mb-1 flex items-baseline justify-between gap-4">
			<span class="font-medium text-ink-muted">{t('cashflow.cameIn')}</span>
			{#if breakdown.incomeTotal !== null}
				<Amount value={breakdown.incomeTotal} {currency} places={0} class="font-medium text-gain" />
			{/if}
		</div>
		<ul class="grid gap-1">
			{#each breakdown.income as row (row.key)}
				{@const isActive = activeSeries === row.key}
				{@const isDimmed = activeSeries !== null && !isActive}
				<li
					data-breakdown-key={row.key}
					data-highlighted={isActive ? 'true' : undefined}
					class={cn(
						'flex items-center justify-between gap-3 transition-opacity duration-150 motion-reduce:transition-none',
						isDimmed && 'opacity-45'
					)}
				>
					<span class="flex min-w-0 items-center gap-1.5">
						<span
							class="inline-block size-2 shrink-0 rounded-mark"
							style:background-color={incomeColor(row.name)}
							aria-hidden="true"
						></span>
						<span class={cn('truncate', isActive ? 'font-medium text-ink' : 'text-ink-secondary')}>
							{incomeGroupName(row.name)}
						</span>
					</span>
					<span class="flex shrink-0 items-baseline gap-2">
						<Amount
							value={row.amount}
							places={0}
							class={isActive ? 'font-medium text-ink' : 'text-ink'}
						/>
						<span class="min-w-11 text-right text-ink-muted">
							{row.share !== null ? percent(row.share, 1) : '—'}
						</span>
					</span>
				</li>
			{/each}
		</ul>
	</div>
{/if}

{#if breakdown.spending.length > 0 || breakdown.paidBack !== null}
	<div class="mt-2 border-t border-line pt-2">
		<div class="mb-1 flex items-baseline justify-between gap-4">
			<span class="font-medium text-ink-muted">{t('cashflow.wentOut')}</span>
			{#if breakdown.spendingTotal !== null}
				<Amount
					value={breakdown.spendingTotal}
					{currency}
					places={0}
					class="font-medium text-ink"
				/>
			{/if}
		</div>
		{#if breakdown.spending.length > 0}
			<ul class="grid gap-1">
				{#each breakdown.spending as row (row.key)}
					{@const isActive = activeSeries === row.key}
					{@const isDimmed = activeSeries !== null && !isActive}
					<li
						data-breakdown-key={row.key}
						data-highlighted={isActive ? 'true' : undefined}
						class={cn(
							'flex items-center justify-between gap-3 transition-opacity duration-150 motion-reduce:transition-none',
							isDimmed && 'opacity-45'
						)}
					>
						<span class="flex min-w-0 items-center gap-1.5">
							<span
								class="inline-block size-2 shrink-0 rounded-mark opacity-85"
								style:background-color={colors.get(row.name) ?? 'var(--data-other)'}
								aria-hidden="true"
							></span>
							<span
								class={cn('truncate', isActive ? 'font-medium text-ink' : 'text-ink-secondary')}
							>
								{spendingPartName(row.name)}
							</span>
						</span>
						<span class="flex shrink-0 items-baseline gap-2">
							<Amount
								value={row.amount}
								places={0}
								class={isActive ? 'font-medium text-ink' : 'text-ink'}
							/>
							<span class="min-w-11 text-right text-ink-muted">
								{row.share !== null ? percent(row.share, 1) : '—'}
							</span>
						</span>
					</li>
				{/each}
				{#if breakdown.hiddenSpendingCount > 0}
					<li class="pt-0.5 text-ink-muted">
						{t('chart.moreSeries', { count: breakdown.hiddenSpendingCount })}
					</li>
				{/if}
			</ul>
		{/if}
		{#if breakdown.paidBack !== null}
			<div class="mt-1 flex items-baseline justify-between gap-3 text-ink-muted">
				<span class="truncate">{spendingPartName(PAID_BACK)}</span>
				<span class="flex shrink-0 items-baseline gap-2">
					<Amount value={breakdown.paidBack} places={0} class="text-ink-secondary" />
					<span class="min-w-11" aria-hidden="true"></span>
				</span>
			</div>
		{/if}
	</div>
{/if}
