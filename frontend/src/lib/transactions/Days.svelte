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
	import { groupByDay, hasWideCurrency, ROW_GRID } from './summary.js';

	interface Props {
		rows: Transaction[];
		/** Whether the rows are counted by their booking date rather than the day they happened. */
		booking: boolean;
		people: boolean;
		changeable: boolean;
		thisYear: number;
		activeDetail: string | null;
		ondetail: (kind: DetailKind, name: string, trigger: HTMLElement) => void;
		onedit: (row: Transaction, trigger: HTMLElement) => void;
	}

	let { rows, booking, people, changeable, thisYear, activeDetail, ondetail, onedit }: Props =
		$props();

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
			ROW_GRID
		)}
	>
		<span>{t('transactions.colDate')}</span>
		<span>{t('transactions.colDescription')}</span>
		<span class={hasEditable ? 'pl-8' : undefined}>{t('transactions.colCategory')}</span>
		<span class={hasOriginals ? 'pl-8' : undefined}>{t('transactions.colAccount')}</span>
		<span class="text-right">{t('transactions.colAmount')}</span>
	</div>

	{#each days as group (group.day)}
		<section
			aria-label={weekday(group.day, thisYear)}
			style="content-visibility: auto; contain-intrinsic-size: auto 120px;"
		>
			<header class="flex items-baseline justify-between gap-4 px-3 pb-1">
				<h2 class="text-small font-medium text-ink-secondary">{weekday(group.day, thisYear)}</h2>
				<p class="text-right text-caption text-ink-muted tabular-nums">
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
						{activeDetail}
						{ondetail}
						{onedit}
					/>
				{/each}
			</ul>
		</section>
	{/each}
</div>
