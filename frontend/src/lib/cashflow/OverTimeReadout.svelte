<!--
@component
Inner content of the floating hover/pinned readout card (`data-chart-readout`) on the Cash Flow
Over Time chart: renders the period name, Saved amount, savings-rate metrics (`Rate`,
`12-month rate`, plus salary-based rates when enabled via `cashflow_salary_metrics`), and per-period
income and spending category breakdowns. When pinned, named spending categories open the
period-scoped detail panel and a footer exposes `Focus {period}` and `View transactions` actions.
-->
<script lang="ts">
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import X from '@lucide/svelte/icons/x';
	import { incomeGroupName } from '#lib/design/data.js';
	import { approximate, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { incomeColor, OTHERS, PAID_BACK, spendingPartName } from './names.js';
	import { RATE_KEY, type OverTimeBreakdown, type OverTimeDetail } from './overTime.js';

	interface Props {
		periodName: string;
		detail: OverTimeDetail;
		breakdown: OverTimeBreakdown;
		colors: Map<string, string>;
		currency: string;
		activeSeries: string | null;
		/** Whether this readout is pinned open as an interactive popover. */
		pinned?: boolean;
		/** Spending category currently open in the period-scoped SidePanel for this period, if any. */
		selectedCategory?: string | null;
		/** Whether to show the `Focus {period}` button (omitted when already scoped to this period). */
		canFocus?: boolean;
		/** Link to `/transactions` scoped to this period's exact bounds. */
		transactionsHref?: string | null;
		/** Focus Cash Flow on this period. */
		onfocus?: () => void;
		/** Open period-scoped category details in the SidePanel. */
		onselectCategory?: (category: string, trigger: HTMLElement) => void;
		/** Dismiss the pinned readout. */
		onclose?: () => void;
	}

	let {
		periodName,
		detail,
		breakdown,
		colors,
		currency,
		activeSeries,
		pinned = false,
		selectedCategory = null,
		canFocus = false,
		transactionsHref = null,
		onfocus,
		onselectCategory,
		onclose
	}: Props = $props();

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
	const hasClickableSpending = $derived(
		pinned &&
			Boolean(onselectCategory) &&
			breakdown.spending.some((row) => row.name !== OTHERS && row.name !== PAID_BACK)
	);
	const showFocus = $derived(pinned && canFocus && Boolean(onfocus));
	const showTransactions = $derived(pinned && Boolean(transactionsHref));
</script>

{#if pinned}
	<div class="flex shrink-0 items-center justify-between gap-2">
		<div class="font-medium text-ink">{periodName}</div>
		{#if onclose}
			<button
				type="button"
				onclick={onclose}
				aria-label={t('ui.close')}
				title={t('ui.close')}
				class="-my-2 -mr-1.5 inline-flex size-11 shrink-0 items-center justify-center rounded-control text-ink-muted transition-colors hover:bg-sunken hover:text-ink focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:m-0 sm:size-6 dark:hover:bg-panel"
			>
				<X class="size-3.5" aria-hidden="true" />
			</button>
		{/if}
	</div>
{:else}
	<div class="font-medium text-ink">{periodName}</div>
{/if}

<div class={cn(pinned && 'min-h-0 flex-1 overflow-y-auto overscroll-contain')}>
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
					<Amount
						value={breakdown.incomeTotal}
						{currency}
						places={0}
						class="font-medium text-gain"
					/>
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
							<span
								class={cn('truncate', isActive ? 'font-medium text-ink' : 'text-ink-secondary')}
							>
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
				<ul class={cn('grid', hasClickableSpending ? 'gap-0.5' : 'gap-1')}>
					{#each breakdown.spending as row (row.key)}
						{@const isActive = activeSeries === row.key}
						{@const isDimmed = activeSeries !== null && !isActive}
						{@const canDrill =
							pinned && Boolean(onselectCategory) && row.name !== OTHERS && row.name !== PAID_BACK}
						{@const isSelected = pinned && selectedCategory === row.name}
						{#if canDrill}
							<li
								data-breakdown-key={row.key}
								data-highlighted={isActive ? 'true' : undefined}
								class={cn(
									'transition-opacity duration-150 motion-reduce:transition-none',
									isDimmed && 'opacity-45'
								)}
							>
								<button
									type="button"
									aria-haspopup="dialog"
									aria-expanded={isSelected}
									data-sidepanel-trigger="true"
									data-breakdown-action={row.name}
									onclick={(event) => onselectCategory?.(row.name, event.currentTarget)}
									aria-label={t('cashflow.overTimeCategoryAria', {
										category: spendingPartName(row.name),
										period: periodName
									})}
									class={cn(
										'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-1.5 py-1 text-left transition-colors focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-0 sm:py-0.5',
										isSelected ? 'bg-brand-soft text-brand' : 'hover:bg-sunken dark:hover:bg-panel'
									)}
								>
									<span class="flex min-w-0 items-center gap-1.5">
										<span
											class="inline-block size-2 shrink-0 rounded-mark opacity-85"
											style:background-color={colors.get(row.name) ?? 'var(--data-other)'}
											aria-hidden="true"
										></span>
										<span
											class={cn(
												'truncate',
												isSelected
													? 'font-medium text-brand'
													: isActive
														? 'font-medium text-ink'
														: 'text-ink-secondary'
											)}
										>
											{spendingPartName(row.name)}
										</span>
									</span>
									<span class="flex shrink-0 items-center gap-1.5">
										<Amount
											value={row.amount}
											places={0}
											class={isSelected
												? 'font-medium text-brand'
												: isActive
													? 'font-medium text-ink'
													: 'text-ink'}
										/>
										<span class="min-w-11 text-right text-ink-muted">
											{row.share !== null ? percent(row.share, 1) : '—'}
										</span>
										<ChevronRight
											class={cn('size-3 shrink-0', isSelected ? 'text-brand' : 'text-ink-muted')}
											aria-hidden="true"
										/>
									</span>
								</button>
							</li>
						{:else}
							<li
								data-breakdown-key={row.key}
								data-highlighted={isActive ? 'true' : undefined}
								class={cn(
									'flex items-center justify-between transition-opacity duration-150 motion-reduce:transition-none',
									hasClickableSpending ? 'gap-2 px-1.5 py-0.5' : 'gap-3',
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
								<span
									class={cn(
										'flex shrink-0 items-center',
										hasClickableSpending ? 'gap-1.5' : 'gap-2'
									)}
								>
									<Amount
										value={row.amount}
										places={0}
										class={isActive ? 'font-medium text-ink' : 'text-ink'}
									/>
									<span class="min-w-11 text-right text-ink-muted">
										{row.share !== null ? percent(row.share, 1) : '—'}
									</span>
									{#if hasClickableSpending}
										<span class="size-3 shrink-0" aria-hidden="true"></span>
									{/if}
								</span>
							</li>
						{/if}
					{/each}
					{#if breakdown.hiddenSpendingCount > 0}
						<li class={cn('pt-0.5 text-ink-muted', hasClickableSpending && 'px-1.5')}>
							{t('chart.moreSeries', { count: breakdown.hiddenSpendingCount })}
						</li>
					{/if}
				</ul>
			{/if}
			{#if breakdown.paidBack !== null}
				<div
					class={cn(
						'mt-1 flex items-center justify-between text-ink-muted',
						hasClickableSpending ? 'gap-2 px-1.5' : 'gap-3'
					)}
				>
					<span class="truncate">{spendingPartName(PAID_BACK)}</span>
					<span
						class={cn('flex shrink-0 items-center', hasClickableSpending ? 'gap-1.5' : 'gap-2')}
					>
						<Amount value={breakdown.paidBack} places={0} class="text-ink-secondary" />
						<span class="min-w-11" aria-hidden="true"></span>
						{#if hasClickableSpending}
							<span class="size-3 shrink-0" aria-hidden="true"></span>
						{/if}
					</span>
				</div>
			{/if}
		</div>
	{/if}
</div>

{#if showFocus || showTransactions}
	<div
		data-readout-actions
		class="mt-2 flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-line pt-2"
	>
		{#if showFocus && onfocus}
			<button
				type="button"
				data-readout-focus
				onclick={onfocus}
				class="inline-flex min-h-11 items-center rounded-control border border-brand/35 bg-brand-soft px-2.5 py-1 text-caption font-medium text-ink transition-colors hover:border-brand/60 hover:text-brand focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-0"
			>
				{t('cashflow.overTimeFocusPeriod', { period: periodName })}
			</button>
		{/if}
		{#if showTransactions && transactionsHref}
			<a
				href={transactionsHref}
				data-readout-transactions
				class="inline-flex min-h-11 items-center gap-1 rounded-control px-1.5 py-1 text-caption font-medium text-brand transition-colors hover:text-brand-hover hover:underline focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-0 sm:px-1"
			>
				<span>{t('cashflow.overTimeViewTransactions')}</span>
				<ArrowRight class="size-3.5 shrink-0" aria-hidden="true" />
			</a>
		{/if}
	</div>
{/if}
