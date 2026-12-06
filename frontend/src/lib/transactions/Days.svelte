<!--
@component
The transactions day by day, newest first: a shared desktop column header bar, then each day's
header with its exact per-currency totals and its compact aligned rows beneath.
-->
<script lang="ts">
	import { weekday } from '#lib/format/date.js';
	import { currencySymbol, signed } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Transaction } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import TransactionRow from './TransactionRow.svelte';
	import type { DetailKind } from './detail.js';
	import { daySelectionState } from './selection.js';
	import { groupByDay, hasWideCurrency, ROW_GRID, SELECTABLE_ROW_GRID } from './summary.js';

	interface Props {
		rows: Transaction[];
		/** Whether the rows are counted by their booking date rather than the day they happened. */
		booking: boolean;
		people: boolean;
		changeable: boolean;
		thisYear: number;
		activeDetail: string | null;
		/** Selected transaction IDs for bulk editing. */
		selected?: ReadonlySet<string>;
		/** Whether selection controls are pinned visible (at least one selected or mobile Select mode). */
		inSelectionMode?: boolean;
		ondetail: (kind: DetailKind, name: string, trigger: HTMLElement) => void;
		onedit: (row: Transaction, trigger: HTMLElement) => void;
		ontoggle?: (id: string, shiftKey: boolean) => void;
		ontoggleday?: (dayRows: Transaction[]) => void;
	}

	const EMPTY_SET: ReadonlySet<string> = new Set();

	let {
		rows,
		booking,
		people,
		changeable,
		thisYear,
		activeDetail,
		selected = EMPTY_SET,
		inSelectionMode = false,
		ondetail,
		onedit,
		ontoggle,
		ontoggleday
	}: Props = $props();

	const days = $derived(groupByDay(rows, booking));
	const wideCurrency = $derived(hasWideCurrency(rows.map((row) => row.currency)));
	const slotWidth = $derived(wideCurrency ? 'w-[3.2ch]' : 'w-[1.5ch]');
	const hasEditable = $derived(changeable && rows.some((row) => row.changeable));
	const hasOriginals = $derived(rows.some((row) => Boolean(row.original)));
</script>

<div class="space-y-3">
	<div
		aria-hidden="true"
		class={cn(
			'hidden items-center gap-x-3 border-b border-line px-3 pb-1.5 text-caption font-medium text-ink-muted md:grid',
			hasEditable ? SELECTABLE_ROW_GRID : ROW_GRID
		)}
	>
		{#if hasEditable}
			<span></span>
		{/if}
		<span>{t('transactions.colDate')}</span>
		<span>{t('transactions.colDescription')}</span>
		<span class={hasEditable ? 'pl-8' : undefined}>{t('transactions.colCategory')}</span>
		<span class={hasOriginals ? 'pl-8' : undefined}>{t('transactions.colAccount')}</span>
		<span class="text-right">{t('transactions.colAmount')}</span>
	</div>

	{#each days as group (group.day)}
		{@const dayHeading = weekday(group.day, thisYear)}
		{@const dayState =
			hasEditable && inSelectionMode ? daySelectionState(group.rows, selected) : null}
		<section
			aria-label={dayHeading}
			style="content-visibility: auto; contain-intrinsic-size: auto 120px;"
		>
			<header class="flex items-center justify-between gap-4 px-3 pb-1">
				<div class="flex min-w-0 items-center gap-2 md:gap-3">
					{#if dayState}
						{#if dayState.selectableCount > 0}
							<label
								class="-my-2.5 -ml-2 inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-control md:my-0 md:ml-0 md:size-6"
								title={t(
									dayState.all ? 'transactions.deselectDayTitle' : 'transactions.selectDayTitle',
									{ day: dayHeading }
								)}
							>
								<input
									type="checkbox"
									checked={dayState.all}
									indeterminate={dayState.some}
									onchange={() => ontoggleday?.(group.rows)}
									aria-label={t(
										dayState.all ? 'transactions.deselectDayAria' : 'transactions.selectDayAria',
										{ day: dayHeading }
									)}
									class="size-4 cursor-pointer rounded-[3px] accent-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-1 focus-visible:ring-offset-page"
								/>
							</label>
						{:else}
							<span class="w-8 shrink-0 md:w-6" aria-hidden="true"></span>
						{/if}
					{/if}
					<h2 class="truncate text-small font-medium text-ink-secondary">{dayHeading}</h2>
				</div>
				<p class="shrink-0 text-right text-caption text-ink-muted tabular-nums">
					{#each group.totals as total, index (total.currency)}{@const last =
							index === group.totals.length - 1}{#if index}, {' '}{/if}<span
							class="whitespace-nowrap"
							>{signed(total.total)}<span
								class={last
									? cn('ml-1.5 inline-block text-left text-[0.6875rem]', slotWidth)
									: 'ml-1 text-[0.6875rem]'}>{currencySymbol(total.currency)}</span
							></span
						>{/each}
				</p>
			</header>
			<ul class="overflow-hidden rounded-panel border border-line bg-panel">
				{#each group.rows as row (row.id)}
					<TransactionRow
						{row}
						{booking}
						{thisYear}
						{people}
						{changeable}
						{hasEditable}
						{hasOriginals}
						{wideCurrency}
						selected={selected.has(row.id)}
						{inSelectionMode}
						{activeDetail}
						{ondetail}
						{onedit}
						{ontoggle}
					/>
				{/each}
			</ul>
		</section>
	{/each}
</div>
