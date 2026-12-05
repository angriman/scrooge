<!--
@component
The pensions as a group of their own: one line per pension account with what it is worth, how
it moved over the range the page is looked at over, what was paid into it and what it returned
where that can be known, and what the group adds up to. A 3a portfolio is one figure here, its
cash included. Over a past year each is what it was worth at that year's end.
-->
<script lang="ts">
	import { day } from '#lib/format/date.js';
	import { signed, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Amount as Figure, PensionsReport } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { direction } from './performance.js';
	import type { Range } from '#lib/period.js';
	import {
		changeOf,
		described,
		measuredOver,
		overLabel,
		rangeChoices,
		shownRange,
		totals
	} from './pensions.js';

	interface Props {
		report: PensionsReport;
		/** The range the page is looked at over, as its time picker has it. */
		range: Range;
		/** Whether both people's pensions are listed: each is then named with its owner. */
		people: boolean;
		/** Whether the card offers the ranges itself: when no time picker above it does. */
		picker: boolean;
		onrange: (range: Range) => void;
	}

	let { report, range, people, picker, onrange }: Props = $props();

	const currency = $derived(report.currency);
	const shown = $derived(shownRange(report.pensions, range));
	const all = $derived(totals(report.pensions, shown));
	const label = $derived(overLabel(report.pensions[0], shown));
	const ranges = $derived(rangeChoices(report.pensions));
	// The day the worth column is at: today's figures, or a past year's New Year's Eve.
	const until = $derived(measuredOver(report.pensions[0], shown).until);
	const worthHeading = $derived(until === report.day ? t('investments.now') : day(until));
	const withFund = $derived(report.pensions.some((pension) => pension.pillar === 'Pillar 2'));

	const pensionInfo = $derived(
		withFund
			? `${t('pensions.footnote3a')} ${t('pensions.footnoteFund', {
					partlyNote: all.paidInPartly ? t('pensions.partlyNote') : ''
				})}`
			: t('pensions.footnote3a')
	);

	const tone = (value: Figure | null) =>
		({ up: 'text-gain', down: 'text-loss', flat: 'text-ink-secondary' })[direction(value, 0)];
	const COLUMNS = 'sm:grid-cols-[minmax(0,1fr)_8rem_7rem_7rem_6rem]';
</script>

<Panel id="pensions" class="mt-6 scroll-mt-20" title={t('pensions.title')} info={pensionInfo}>
	{#snippet actions()}
		{#if picker}
			<Segmented
				label={t('pensions.changeOverAria')}
				value={shown}
				options={ranges}
				onchange={onrange}
			/>
		{:else if report.day}
			<span class="text-small text-ink-muted tabular-nums">
				{t('investments.asOfDate', { date: day(report.day) })}
			</span>
		{/if}
	{/snippet}
	<div
		class={cn('hidden gap-x-4 px-1 pb-2 text-caption text-ink-muted sm:grid', COLUMNS)}
		aria-hidden="true"
	>
		<span>{t('investments.colAccount')}</span>
		<span class="text-right">{worthHeading}</span>
		<span class="text-right">{t('monthEnds.colChange')}</span>
		<span class="text-right">{t('pensions.colPaidIn')}</span>
		<span class="text-right">{t('pensions.colReturn')}</span>
	</div>
	<ul>
		{#each report.pensions as pension (`${pension.owner}|${pension.account}`)}
			{@const change = changeOf(pension, shown)}
			{@const measured = measuredOver(pension, shown)}
			<li
				class={cn(
					'grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 border-t border-line px-1 py-3 first:border-t-0',
					COLUMNS
				)}
			>
				<span class="min-w-0">
					<span class="block truncate font-medium text-ink">{pension.account}</span>
					<span class="block truncate text-small text-ink-muted">{described(pension, people)}</span>
					<span class="block text-small text-ink-muted sm:hidden">
						{change === null
							? t('pensions.changeNotKnown')
							: `${signed(change, 0)} ${label}`}{measured.paid_in !== null
							? ` · ${t('pensions.paidInInline', { amount: signed(measured.paid_in, 0) })}`
							: ''}{measured.twr !== null
							? ` · ${t('pensions.returnInline', { pct: signedPercent(measured.twr) })}`
							: ''}
					</span>
				</span>
				<span class="text-right"
					><Amount value={measured.end} {currency} places={0} class="sm:hidden" /><Amount
						value={measured.end}
						places={0}
						class="hidden sm:inline"
					/></span
				>
				<span class={cn('hidden text-right tabular-nums sm:block', tone(change))}>
					{change === null ? '–' : signed(change, 0)}
				</span>
				<span class="hidden text-right text-ink-secondary tabular-nums sm:block">
					{measured.paid_in === null ? '–' : signed(measured.paid_in, 0)}
				</span>
				<span class={cn('hidden text-right tabular-nums sm:block', tone(measured.twr))}>
					{measured.twr === null ? '–' : signedPercent(measured.twr)}
				</span>
			</li>
		{/each}
		{#if report.pensions.length > 1}
			<li
				class={cn(
					'grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 border-t border-line-strong px-1 py-3',
					COLUMNS
				)}
			>
				<span class="min-w-0">
					<span class="block font-medium text-ink">{t('pensions.allPensions')}</span>
					<span class="block text-small text-ink-muted sm:hidden">
						{all.change === null
							? t('pensions.changeNotKnown')
							: `${signed(all.change, 0)} ${label}`}{all.paidIn !== null
							? ` · ${t('pensions.paidInInline', { amount: signed(all.paidIn, 0) })}`
							: ''}
					</span>
				</span>
				<span class="text-right font-medium">
					<Amount value={all.value} {currency} places={0} />
				</span>
				<span class={cn('hidden text-right tabular-nums sm:block', tone(all.change))}>
					{all.change === null ? '–' : signed(all.change, 0)}
				</span>
				<span class="hidden text-right text-ink-secondary tabular-nums sm:block">
					{all.paidIn === null ? '–' : signed(all.paidIn, 0)}{all.paidInPartly ? ' *' : ''}
				</span>
				<span class="hidden sm:block"></span>
			</li>
		{/if}
	</ul>
</Panel>
