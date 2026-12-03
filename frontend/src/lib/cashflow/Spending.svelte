<!--
@component
Where the money went: full-width Categories | Top payees tabs. Categories show aligned desktop
columns (name + count, bar, total, / month, vs usual, vs year before); Top payees show each
payee with its category, visit count, recurring Monthly/Yearly badge when applicable, and total
spent. Choosing a category or payee opens its details in the side panel.
-->
<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { approximate, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowReport, RecurringPayment } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import CadenceChip from '#lib/ui/CadenceChip.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { against, barWidth, changeTone, INSIGHT_GRID, PAYEES_GRID } from './bars.js';
	import { spendingPartName } from './names.js';
	import { merchantKey } from './recurring.js';

	interface Props {
		report: CashFlowReport;
		colors: Map<string, string>;
		/** Normalized merchant name -> recurring cadence (`monthly` | `yearly`). */
		recurrences?: ReadonlyMap<string, RecurringPayment['every']>;
		/** The spending category currently open in the side panel, if any. */
		selectedCategory?: string | null;
		/** The merchant currently open in the side panel, if any. */
		selectedMerchant?: string | null;
		/** Called when a category is clicked to open its details in the side panel. */
		onselectCategory: (name: string, trigger: HTMLElement) => void;
		/** Called when a merchant is clicked to open its details in the side panel. */
		onselectMerchant: (name: string, trigger: HTMLElement) => void;
	}

	let {
		report,
		colors,
		recurrences,
		selectedCategory = null,
		selectedMerchant = null,
		onselectCategory,
		onselectMerchant
	}: Props = $props();

	const largest = $derived(Math.max(1, ...report.categories.map((c) => approximate(c.spent))));
	let tab = $state<'categories' | 'payees'>('categories');
	$effect.pre(() => {
		void report;
		tab = 'categories';
	});

	const hasPayees = $derived(report.merchants.length > 0);
	const activeTab = $derived(tab === 'payees' && hasPayees ? 'payees' : 'categories');
	const hasRecurrence = $derived(
		Boolean(recurrences && report.merchants.some((m) => recurrences.has(merchantKey(m.name))))
	);
	const tabOptions = $derived([
		{ value: 'categories' as const, label: t('cashflow.tabCategories') },
		{ value: 'payees' as const, label: t('cashflow.tabTopPayees') }
	]);
</script>

<Panel title={t('cashflow.spendingTitle')}>
	{#if hasPayees}
		<div class="mb-4">
			<Segmented
				fullWidth
				label={t('cashflow.spendingTabAria')}
				value={activeTab}
				options={tabOptions}
				onchange={(next) => (tab = next)}
			/>
		</div>
	{/if}

	{#if activeTab === 'categories'}
		{#if !report.categories.length}
			<p class="text-body text-ink-secondary">{t('cashflow.nothingSpent')}</p>
		{:else}
			<div
				aria-hidden="true"
				class={cn(
					'mb-1 hidden items-center gap-x-3 border-b border-line px-2 pb-1.5 text-caption font-medium text-ink-muted md:grid lg:gap-x-4',
					INSIGHT_GRID
				)}
			>
				<span>{t('cashflow.colCategory')}</span>
				<span></span>
				<span class="text-right">{t('cashflow.colTotal')}</span>
				<span
					class="cursor-help justify-self-end text-right underline decoration-line-strong decoration-dotted underline-offset-4"
					title={t('cashflow.colPerMonthTitle')}
				>
					{t('cashflow.colPerMonth')}
				</span>
				<span
					class="cursor-help justify-self-end text-right underline decoration-line-strong decoration-dotted underline-offset-4"
					title={t('cashflow.colVsUsualTitle')}
				>
					{t('cashflow.colVsUsual')}
				</span>
				<span
					class="cursor-help justify-self-end text-right underline decoration-line-strong decoration-dotted underline-offset-4"
					title={t('cashflow.colVsYearBeforeTitle')}
				>
					{t('cashflow.colVsYearBefore')}
				</span>
				<span></span>
			</div>

			<ul class="divide-y divide-line">
				{#each report.categories as category (category.name)}
					{@const usual = against(category.monthly, category.usual)}
					{@const before = against(category.spent, category.year_before)}
					{@const width = barWidth(category.spent, largest)}
					{@const color = colors.get(category.name) ?? 'var(--data-other)'}
					{@const label = spendingPartName(category.name)}
					{@const active = selectedCategory === category.name}
					<li>
						<button
							type="button"
							aria-haspopup="dialog"
							aria-expanded={active}
							onclick={(event) => onselectCategory(category.name, event.currentTarget)}
							title={t('transactions.categoryDetailsTitle', { category: label })}
							class={cn(
								'group grid min-h-11 w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 rounded-control px-2 py-2.5 text-left transition-colors md:min-h-0 md:gap-y-0 md:py-2 lg:gap-x-4',
								INSIGHT_GRID,
								active ? 'bg-brand-soft' : 'hover:bg-sunken dark:hover:bg-raised'
							)}
						>
							<!-- 1. Category swatch + name + count -->
							<span
								class="flex min-w-0 items-center gap-2 text-body md:grid md:grid-cols-[auto_minmax(0,1fr)_auto]"
							>
								<span
									class="size-2 shrink-0 rounded-[2px]"
									style:background={color}
									aria-hidden="true"
								></span>
								<span class={cn('truncate', active ? 'font-medium text-brand' : 'text-ink')}>
									{label}
								</span>
								<span class="shrink-0 text-caption text-ink-muted tabular-nums md:text-right">
									{category.count}×
								</span>
							</span>

							<!-- 2. Proportional bar -->
							<span
								class="order-3 col-span-2 h-1.5 w-full self-center rounded-full bg-sunken transition-colors group-hover:bg-line/60 md:order-none md:col-span-1"
								aria-hidden="true"
							>
								{#if width > 0}
									<span
										class="block h-full rounded-full"
										style:width="{width}%"
										style:background={color}
									></span>
								{/if}
							</span>

							<!-- 3. Total (plus mobile chevron) -->
							<span
								class="order-2 flex items-center justify-end gap-1 text-right md:order-none md:block"
							>
								<Amount value={category.spent} places={0} class="text-body text-ink" />
								<ChevronRight
									class={cn(
										'size-3.5 shrink-0 md:hidden',
										active ? 'text-brand' : 'text-ink-muted'
									)}
									aria-hidden="true"
								/>
							</span>

							<!-- 4. Per month (desktop) -->
							<span class="hidden text-right text-small tabular-nums md:block">
								<Amount value={category.monthly} places={0} class="text-ink-secondary" />
							</span>

							<!-- 5. vs usual (desktop) -->
							<span
								class={cn(
									'hidden text-right text-small tabular-nums md:block',
									usual !== null ? changeTone(usual, 'down') : 'text-ink-muted'
								)}
							>
								{usual !== null ? signedPercent(usual, 0) : '–'}
							</span>

							<!-- 6. vs year before (desktop) -->
							<span
								class={cn(
									'hidden text-right text-small tabular-nums md:block',
									before !== null ? changeTone(before, 'down') : 'text-ink-muted'
								)}
							>
								{before !== null ? signedPercent(before, 0) : '–'}
							</span>

							<!-- 7. Chevron (desktop) -->
							<ChevronRight
								class={cn(
									'hidden size-3.5 justify-self-end md:block',
									active ? 'text-brand' : 'text-ink-muted'
								)}
								aria-hidden="true"
							/>

							<!-- Mobile insight line -->
							<span
								class="order-4 col-span-2 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-caption text-ink-muted md:hidden"
							>
								<span>
									<Amount value={category.monthly} places={0} class="text-ink-secondary" />
									{t('cashflow.aMonthSuffix')}
								</span>
								{#if usual !== null}
									<span class={changeTone(usual, 'down')}>
										{t('cashflow.usualSuffix', { pct: signedPercent(usual, 0) })}
									</span>
								{/if}
								{#if before !== null}
									<span class={changeTone(before, 'down')}>
										{t('cashflow.yearBeforeSuffix', { pct: signedPercent(before, 0) })}
									</span>
								{/if}
							</span>
						</button>
					</li>
				{/each}
			</ul>
		{/if}
	{:else}
		<div
			aria-hidden="true"
			class={cn(
				'mb-1 hidden items-center gap-x-3 border-b border-line px-2 pb-1.5 text-caption font-medium text-ink-muted md:grid lg:gap-x-4',
				PAYEES_GRID
			)}
		>
			<span>{t('cashflow.colPayee')}</span>
			<span>{t('cashflow.colCategory')}</span>
			<span class="text-right">{t('cashflow.colVisits')}</span>
			<span class="text-right">{t('cashflow.colTotal')}</span>
			<span></span>
		</div>

		<ul class="divide-y divide-line">
			{#each report.merchants as merchant (merchant.name)}
				{@const every = recurrences?.get(merchantKey(merchant.name)) ?? null}
				{@const active = selectedMerchant === merchant.name}
				<li>
					<button
						type="button"
						aria-haspopup="dialog"
						aria-expanded={active}
						onclick={(event) => onselectMerchant(merchant.name, event.currentTarget)}
						title={t('transactions.merchantDetailsTitle', { merchant: merchant.name })}
						class={cn(
							'group grid min-h-11 w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 rounded-control px-2 py-2.5 text-left transition-colors md:min-h-0 md:gap-y-0 md:py-2 lg:gap-x-4',
							PAYEES_GRID,
							active ? 'bg-brand-soft' : 'hover:bg-sunken dark:hover:bg-raised'
						)}
					>
						<!-- 1. Payee name + aligned recurring chip -->
						<span
							class={cn(
								'flex min-w-0 items-center gap-2 text-body',
								hasRecurrence && 'md:grid md:grid-cols-[minmax(0,1fr)_minmax(5.5rem,auto)]'
							)}
						>
							<span class={cn('truncate', active ? 'font-medium text-brand' : 'text-ink')}>
								{merchant.name}
							</span>
							{#if every}
								<CadenceChip {every} class="md:justify-self-start" />
							{/if}
						</span>

						<!-- 2. Category (desktop) -->
						<span class="hidden min-w-0 items-center md:flex">
							<span
								class="inline-flex max-w-full items-center truncate rounded-full border border-line bg-sunken/70 px-2 py-px text-caption text-ink-secondary"
							>
								<span class="truncate">{merchant.category}</span>
							</span>
						</span>

						<!-- 3. Visits (desktop) -->
						<span class="hidden text-right text-caption text-ink-muted tabular-nums md:block">
							{merchant.count}×
						</span>

						<!-- 4. Total (plus mobile chevron) -->
						<span
							class="order-2 flex items-center justify-end gap-1 text-right md:order-none md:block"
						>
							<Amount value={merchant.spent} places={0} class="text-body text-ink" />
							<ChevronRight
								class={cn('size-3.5 shrink-0 md:hidden', active ? 'text-brand' : 'text-ink-muted')}
								aria-hidden="true"
							/>
						</span>

						<!-- 5. Chevron (desktop) -->
						<ChevronRight
							class={cn(
								'hidden size-3.5 justify-self-end md:block',
								active ? 'text-brand' : 'text-ink-muted'
							)}
							aria-hidden="true"
						/>

						<!-- Mobile second line: category + visits -->
						<span
							class="order-3 col-span-2 flex items-center gap-2 text-caption text-ink-muted md:hidden"
						>
							<span
								class="inline-flex max-w-full items-center truncate rounded-full border border-line bg-sunken/70 px-2 py-px text-ink-secondary"
							>
								<span class="truncate">{merchant.category}</span>
							</span>
							<span class="shrink-0 tabular-nums">{merchant.count}×</span>
						</span>
					</button>
				</li>
			{/each}
		</ul>

		{#if report.other_merchants.count}
			<p class="mt-3 px-2 text-caption text-ink-muted">
				{t('cashflow.morePlacesBefore', { count: report.other_merchants.count })}
				<Amount value={report.other_merchants.spent} places={0} />
				{t('cashflow.morePlacesAfter')}
			</p>
		{/if}
	{/if}
</Panel>
