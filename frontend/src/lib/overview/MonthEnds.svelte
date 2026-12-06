<!--
@component
Net worth at the end of every month, newest first, in several currencies side by side: for each
its total, how it moved since the month before and by how much in percent; for the header's
currency also what came into view, when anything did, and what of it is liquid and what frozen.
What accounts brought when they came into view is left out of a change. On a phone the table
scrolls sideways, the months staying in sight.
-->
<script lang="ts">
	import { day } from '#lib/format/date.js';
	import { currencySymbol } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Day, NetWorthMonths } from '#lib/types.js';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { filterMonthEnds, frozenNote, noteOf, table, type Way } from './monthEnds.js';
	import type { Range } from './range.js';

	interface Props {
		months: Promise<NetWorthMonths>;
		/** The currency of the header: its columns come first. */
		currency: string;
		/** Active range shown on the overview card; defaults to showing all months. */
		range?: Range;
		/** Last day of the net worth series, used as the anchor for `range`. */
		lastDay?: Day | null;
		class?: string;
	}

	let { months, currency, range = 'all', lastDay = null, class: className }: Props = $props();

	const colour: Record<Way, string> = {
		gain: 'text-gain',
		loss: 'text-loss',
		flat: 'text-ink-muted',
		none: 'text-ink'
	};
</script>

<div class={className}>
	{#await months}
		<p class="py-16 text-center text-small text-ink-muted" role="status">
			{t('monthEnds.loading')}
		</p>
	{:then sent}
		{@const filtered = filterMonthEnds(sent, range, lastDay)}
		{@const shown = table(filtered, currency)}
		{#each sent.errors as error, n (n)}
			<p class="px-3 py-2 text-small text-caution" role="status">{error}</p>
		{/each}
		{#if shown.rows.length}
			<div class="max-h-[60dvh] overflow-auto overscroll-contain">
				<table class="w-full min-w-max border-separate border-spacing-0 text-small tabular-nums">
					<thead class="sticky top-0 z-20 bg-panel text-caption text-ink-muted">
						<tr>
							<th
								rowspan="2"
								scope="col"
								class="sticky left-0 z-10 border-b border-line bg-panel py-1.5 pr-4 pl-3 text-left align-bottom font-normal"
							>
								{t('monthEnds.month')}
							</th>
							{#each shown.currencies as code, g (code)}
								<th
									colspan={shown.columns[g].length}
									scope="colgroup"
									class="border-l border-line px-3 pt-1.5 text-left font-medium text-ink-secondary"
								>
									{currencySymbol(code)}
								</th>
							{/each}
						</tr>
						<tr>
							{#each shown.currencies as code, g (code)}
								{#each shown.columns[g] as column, n (column.key)}
									{@const hint = noteOf(column.key)}
									<th
										scope="col"
										class={cn(
											'border-b border-line px-3 py-1.5 text-right font-normal whitespace-nowrap',
											n === 0 && 'border-l'
										)}
									>
										{#if hint}
											<ColumnHint label={column.label} {hint} align="end" />
										{:else}
											{column.label}
										{/if}
									</th>
								{/each}
							{/each}
						</tr>
					</thead>
					<tbody>
						{#each shown.rows as row (row.month)}
							<tr
								class="group hover:bg-sunken [contain-intrinsic-size:auto_2rem] [content-visibility:auto] dark:hover:bg-raised"
							>
								<th
									scope="row"
									class="sticky left-0 z-10 border-b border-line bg-panel py-1.5 pr-4 pl-3 text-left font-normal whitespace-nowrap text-ink-secondary group-hover:bg-sunken dark:group-hover:bg-raised"
								>
									<span class="sm:hidden">{row.short}</span>
									<span class="hidden sm:inline">{row.label}</span>
									{#if row.partial}
										<ColumnHint
											label={t('monthEnds.toDate')}
											hint={t('monthEnds.upTo', { date: day(row.day) })}
											align="start"
											class="ml-1 text-caption text-ink-muted"
										/>
									{/if}
								</th>
								{#each row.groups as group, g (shown.currencies[g])}
									{#each group as cell, n (shown.columns[g][n].key)}
										<td
											class={cn(
												'border-b border-line px-3 py-1.5 text-right whitespace-nowrap',
												n === 0 && 'border-l',
												colour[cell.way]
											)}
										>
											{cell.text}
										</td>
									{/each}
								{/each}
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="px-3 pt-2 text-caption text-ink-muted">{shown.note} {frozenNote()}</p>
		{:else if !sent.errors.length}
			<p class="py-16 text-center text-small text-ink-muted">{t('monthEnds.empty')}</p>
		{/if}
	{:catch}
		<p class="py-16 text-center text-small text-ink-muted" role="status">
			{t('monthEnds.failed')}
		</p>
	{/await}
</div>
