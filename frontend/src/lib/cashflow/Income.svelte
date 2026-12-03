<!--
@component
Where the money came from: work, investments and the rest, each with its sources, the largest
first: aligned desktop columns for total, per month, usual month, and the same months a year
before, and a tidy stacked layout on mobile. Choosing a source opens its details in the side panel.
-->
<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { incomeGroupName } from '#lib/design/data.js';
	import { approximate, percent, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowReport } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { against, barWidth, changeTone, INSIGHT_GRID } from './bars.js';
	import { summarizeIncomeGroups } from './income.js';
	import { incomeColor } from './names.js';

	interface Props {
		report: CashFlowReport;
		/** The income source currently open in the side panel, if any. */
		selected?: string | null;
		/** Called when a source is clicked to open its details in the side panel. */
		onselect: (name: string, trigger: HTMLElement) => void;
	}

	let { report, selected = null, onselect }: Props = $props();

	const groups = $derived(summarizeIncomeGroups(report.sources));
	const largest = $derived(Math.max(1, ...report.sources.map((s) => approximate(s.total))));
</script>

<Panel title={t('cashflow.incomeTitle')}>
	{#if !groups.length}
		<p class="text-body text-ink-secondary">{t('cashflow.nothingCameIn')}</p>
	{:else}
		<div
			aria-hidden="true"
			class={cn(
				'mb-2 hidden items-center gap-x-3 border-b border-line px-2 pb-1.5 text-caption font-medium text-ink-muted md:grid lg:gap-x-4',
				INSIGHT_GRID
			)}
		>
			<span>{t('cashflow.colSource')}</span>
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

		<div class="space-y-4">
			{#each groups as { group, sources, total, share } (group)}
				{@const color = incomeColor(group)}
				<div>
					<h3
						class={cn(
							'mb-1 flex items-center justify-between gap-2 rounded-control bg-sunken/70 px-2 py-1.5 dark:bg-raised/60 md:grid md:gap-x-3 lg:gap-x-4',
							INSIGHT_GRID
						)}
					>
						<span class="flex min-w-0 items-center gap-2">
							<span class="size-2 shrink-0 rounded-mark" style:background={color} aria-hidden="true"
							></span>
							<span
								class="truncate text-caption font-semibold tracking-wider text-ink-secondary uppercase"
							>
								{incomeGroupName(group)}
							</span>
							{#if share !== null}
								<span class="shrink-0 text-caption font-medium text-ink-muted tabular-nums">
									{percent(share, 0)}
								</span>
							{/if}
						</span>
						<span class="hidden md:block" aria-hidden="true"></span>
						<Amount
							value={total}
							places={0}
							class={cn(
								'shrink-0 text-right text-small font-semibold md:block',
								total.startsWith('-') ? 'text-loss' : 'text-ink'
							)}
						/>
					</h3>
					<ul class="divide-y divide-line">
						{#each sources as source (source.name)}
							{@const usual = against(source.monthly, source.usual)}
							{@const before = against(source.total, source.year_before)}
							{@const width = barWidth(source.total, largest)}
							{@const active = selected === source.name}
							<li>
								<button
									type="button"
									aria-haspopup="dialog"
									aria-expanded={active}
									onclick={(event) => onselect(source.name, event.currentTarget)}
									title={t('transactions.categoryDetailsTitle', { category: source.name })}
									class={cn(
										'group grid min-h-11 w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 rounded-control px-2 py-2.5 text-left transition-colors md:min-h-0 md:gap-y-0 md:py-2 lg:gap-x-4',
										INSIGHT_GRID,
										active ? 'bg-brand-soft' : 'hover:bg-sunken dark:hover:bg-raised'
									)}
								>
									<!-- 1. Source name + count (indented under group header) -->
									<span
										class="flex min-w-0 items-center gap-2 pl-4 text-body md:grid md:grid-cols-[minmax(0,1fr)_auto]"
									>
										<span class={cn('truncate', active ? 'font-medium text-brand' : 'text-ink')}>
											{source.name}
										</span>
										<span class="shrink-0 text-caption text-ink-muted tabular-nums md:text-right">
											{source.count}×
										</span>
									</span>

									<!-- 2. Proportional bar -->
									<span
										class="order-3 col-span-2 self-center pl-4 md:order-none md:col-span-1 md:pl-0"
										aria-hidden="true"
									>
										<span
											class="block h-1.5 w-full rounded-full bg-sunken transition-colors group-hover:bg-line/60"
										>
											{#if width > 0}
												<span
													class="block h-full rounded-full"
													style:width="{width}%"
													style:background={color}
												></span>
											{/if}
										</span>
									</span>

									<!-- 3. Total (plus mobile chevron) -->
									<span
										class="order-2 flex items-center justify-end gap-1 text-right md:order-none md:block"
									>
										<Amount
											value={source.total}
											places={0}
											class={cn(
												'text-body',
												source.total.startsWith('-') ? 'text-loss' : 'text-ink'
											)}
										/>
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
										<Amount
											value={source.monthly}
											places={0}
											class={source.monthly.startsWith('-') ? 'text-loss' : 'text-ink-secondary'}
										/>
									</span>

									<!-- 5. vs usual (desktop) -->
									<span
										class={cn(
											'hidden text-right text-small tabular-nums md:block',
											usual !== null ? changeTone(usual, 'up') : 'text-ink-muted'
										)}
									>
										{usual !== null ? signedPercent(usual, 0) : '–'}
									</span>

									<!-- 6. vs year before (desktop) -->
									<span
										class={cn(
											'hidden text-right text-small tabular-nums md:block',
											before !== null ? changeTone(before, 'up') : 'text-ink-muted'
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
										class="order-4 col-span-2 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 pl-4 text-caption text-ink-muted md:hidden md:pl-0"
									>
										<span>
											<Amount
												value={source.monthly}
												places={0}
												class={source.monthly.startsWith('-') ? 'text-loss' : 'text-ink-secondary'}
											/>
											{t('cashflow.aMonthSuffix')}
										</span>
										{#if usual !== null}
											<span class={changeTone(usual, 'up')}>
												{t('cashflow.usualSuffix', { pct: signedPercent(usual, 0) })}
											</span>
										{/if}
										{#if before !== null}
											<span class={changeTone(before, 'up')}>
												{t('cashflow.yearBeforeSuffix', { pct: signedPercent(before, 0) })}
											</span>
										{/if}
									</span>
								</button>
							</li>
						{/each}
					</ul>
				</div>
			{/each}
		</div>
	{/if}
</Panel>
