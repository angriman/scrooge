<!--
@component
Unified Investments accounts breakdown: investment accounts (brokers & stock plans) and pensions
(Pillar 3a & Pillar 2) consolidated into one card with aligned columns (Now, Put in, Gain, Return).
When both groups are present, subtle group headings separate them while keeping `#pensions` as a
direct scroll anchor.
-->
<script lang="ts">
	import { day } from '#lib/format/date.js';
	import { signed, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Range } from '#lib/period.js';
	import type { Day, MeasuredAccount, PensionsReport } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import RangePicker from '#lib/ui/RangePicker.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { directionTone } from '#lib/ui/tone.js';
	import {
		changeOf,
		described as describedPension,
		measuredOver,
		overLabel,
		rangeChoices,
		rangeYears,
		shownRange,
		totals as pensionTotals
	} from './pensions.js';
	import { DEFAULT_RANGE, described } from './performance.js';

	interface Props {
		accounts: readonly MeasuredAccount[];
		currency: string;
		/** Whether both people's accounts are listed: each is then named with its owner. */
		people: boolean;
		/** The day the whole portfolio's TWR counts from, to omit redundant per-account notes. */
		since: Day | null;
		/** Optional pensions report consolidated into the same card. */
		pensions?: PensionsReport | null;
		/** Active page range (used for pension period measurements). */
		range?: Range;
		/** Offer a range picker inside the card when no hero/top picker exists. */
		picker?: boolean;
		onrange?: (range: Range) => void;
		/** Dim broker rows while account performance streams in. */
		loading?: boolean;
	}

	let {
		accounts,
		currency,
		people,
		since,
		pensions = null,
		range = DEFAULT_RANGE,
		picker = false,
		onrange,
		loading = false
	}: Props = $props();

	const pensionRows = $derived(pensions?.day ? pensions.pensions : []);
	const hasBrokers = $derived(accounts.length > 0);
	const hasPensions = $derived(pensionRows.length > 0);
	const totalAccounts = $derived(accounts.length + pensionRows.length);

	const shownPensionRange = $derived(hasPensions ? shownRange(pensionRows, range) : DEFAULT_RANGE);
	const allPensions = $derived(hasPensions ? pensionTotals(pensionRows, shownPensionRange) : null);
	const pensionOverLabel = $derived(
		hasPensions ? overLabel(pensionRows[0], shownPensionRange) : ''
	);
	const pensionRanges = $derived(hasPensions ? rangeChoices(pensionRows) : []);
	const pensionYears = $derived(hasPensions ? rangeYears(pensionRows) : []);
	const pensionUntil = $derived(
		hasPensions ? measuredOver(pensionRows[0], shownPensionRange).until : null
	);
	const worthHeading = $derived(
		!hasBrokers && pensions?.day && pensionUntil && pensionUntil !== pensions.day
			? day(pensionUntil)
			: t('investments.now')
	);
	const putInHeading = $derived(hasBrokers ? t('investments.putIn') : t('pensions.colPaidIn'));
	const gainHeading = $derived(hasBrokers ? t('overview.gain') : t('monthEnds.colChange'));
	const withFund = $derived(pensionRows.some((pension) => pension.pillar === 'Pillar 2'));

	const panelTitle = $derived(
		!hasBrokers && hasPensions
			? t('pensions.title')
			: totalAccounts === 1
				? t('accounts.countOne')
				: t('accounts.countMany', { count: totalAccounts })
	);

	const panelInfo = $derived.by(() => {
		const parts: string[] = [];
		if (hasBrokers) parts.push(t('investments.brokersSubtitle'));
		if (hasPensions) {
			parts.push(t('pensions.footnote3a'));
			if (withFund && allPensions) {
				parts.push(
					t('pensions.footnoteFund', {
						partlyNote: allPensions.paidInPartly ? t('pensions.partlyNote') : ''
					})
				);
			}
		}
		return parts.length ? parts.join(' ') : undefined;
	});

	const COLUMNS = 'sm:grid-cols-[minmax(0,1fr)_8rem_7rem_7rem_6rem]';
</script>

{#if hasBrokers || hasPensions}
	<Panel
		id={hasBrokers ? 'accounts-title' : 'pensions'}
		class="mt-6 scroll-mt-20"
		title={panelTitle}
		info={panelInfo}
	>
		{#snippet actions()}
			{#if picker && hasPensions && onrange}
				<RangePicker
					label={t('pensions.changeOverAria')}
					value={shownPensionRange}
					presets={pensionRanges}
					years={pensionYears}
					onchange={onrange}
				/>
			{:else if !hasBrokers && pensions?.day}
				<span class="text-small text-ink-muted tabular-nums">
					{t('investments.asOfDate', { date: day(pensions.day) })}
				</span>
			{/if}
		{/snippet}

		<div
			class={cn('hidden gap-x-4 px-1 pb-2 text-caption text-ink-muted sm:grid', COLUMNS)}
			aria-hidden="true"
		>
			<span>{t('investments.colAccount')}</span>
			<span class="text-right">{worthHeading}</span>
			<span class="text-right">{putInHeading}</span>
			<span class="text-right">{gainHeading}</span>
			<span class="text-right">{t('investments.colTwr')}</span>
		</div>

		{#if hasBrokers}
			<div
				aria-busy={loading}
				class={cn('transition-opacity motion-reduce:transition-none', loading && 'opacity-60')}
			>
				{#if hasPensions}
					<h3
						class="border-t border-line px-1 pt-3 pb-1 text-caption font-medium tracking-wider text-ink-muted uppercase"
					>
						{t('investments.investmentAccountsGroup')}
					</h3>
				{/if}
				<ul>
					{#each accounts as row (`${row.owner}|${row.name}`)}
						{@const about = described(row, people, since)}
						<li
							class={cn(
								'grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 border-t border-line px-1 py-3',
								hasPensions && 'first:border-t-0',
								COLUMNS
							)}
						>
							<span class="min-w-0">
								<span class="block truncate font-medium text-ink">{row.name}</span>
								<span class="block truncate text-small text-ink-muted">
									<span class="hidden sm:inline">{about}</span>
									<span class="sm:hidden"
										>{about ? `${about} · ` : ''}{t('investments.mobileGain', {
											amount: signed(row.gain, 0)
										})}</span
									>
								</span>
							</span>
							<span class="text-right sm:hidden">
								<span class={cn('block font-medium tabular-nums', directionTone(row.twr, 1))}>
									<span class="sr-only">{t('investments.colTwr')}:{' '}</span>{row.twr === null
										? '–'
										: signedPercent(row.twr)}
								</span>
								<span class="block">
									<span class="sr-only">{worthHeading}:{' '}</span><Amount
										value={row.end}
										{currency}
										places={0}
										class="text-small text-ink-secondary"
									/>
								</span>
							</span>
							<span class="hidden text-right sm:block">
								<span class="sr-only">{worthHeading}:{' '}</span><Amount
									value={row.end}
									{currency}
									places={0}
								/>
							</span>
							<span class="hidden text-right text-ink-secondary tabular-nums sm:block">
								<span class="sr-only">{putInHeading}:{' '}</span>{signed(row.net_flows, 0)}
							</span>
							<span
								class={cn('hidden text-right tabular-nums sm:block', directionTone(row.gain, 1))}
							>
								<span class="sr-only">{gainHeading}:{' '}</span>{signed(row.gain, 0)}
							</span>
							<span
								class={cn('hidden text-right tabular-nums sm:block', directionTone(row.twr, 1))}
							>
								<span class="sr-only">{t('investments.colTwr')}:{' '}</span>{row.twr === null
									? '–'
									: signedPercent(row.twr)}
							</span>
						</li>
					{/each}
				</ul>
			</div>
		{/if}

		{#if hasPensions && pensions && allPensions}
			<div id={hasBrokers ? 'pensions' : undefined} class={cn(hasBrokers && 'scroll-mt-20')}>
				{#if hasBrokers}
					<h3
						class="border-t border-line px-1 pt-4 pb-1 text-caption font-medium tracking-wider text-ink-muted uppercase"
					>
						{t('pensions.title')}
					</h3>
				{/if}
				<ul>
					{#each pensionRows as pension (`${pension.owner}|${pension.account}`)}
						{@const change = changeOf(pension, shownPensionRange)}
						{@const measured = measuredOver(pension, shownPensionRange)}
						<li
							class={cn(
								'grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 border-t border-line px-1 py-3',
								hasBrokers && 'first:border-t-0',
								COLUMNS
							)}
						>
							<span class="min-w-0">
								<span class="block truncate font-medium text-ink">{pension.account}</span>
								<span class="block truncate text-small text-ink-muted"
									>{describedPension(pension, people, pensions.currency)}</span
								>
								<span class="block text-caption text-ink-muted sm:hidden">
									{change === null
										? t('pensions.changeNotKnown')
										: `${signed(change, 0)} ${pensionOverLabel}`}{measured.paid_in !== null
										? ` · ${t('pensions.paidInInline', { amount: signed(measured.paid_in, 0) })}`
										: ''}
								</span>
							</span>
							<span class="text-right sm:hidden">
								<span class={cn('block font-medium tabular-nums', directionTone(measured.twr, 1))}>
									<span class="sr-only">{t('investments.colTwr')}:{' '}</span>{measured.twr === null
										? '–'
										: signedPercent(measured.twr)}
								</span>
								<span class="block">
									<span class="sr-only">{worthHeading}:{' '}</span><Amount
										value={measured.end}
										currency={pensions.currency}
										places={0}
										class="text-small text-ink-secondary"
									/>
								</span>
							</span>
							<span class="hidden text-right sm:block">
								<span class="sr-only">{worthHeading}:{' '}</span><Amount
									value={measured.end}
									currency={pensions.currency}
									places={0}
								/>
							</span>
							<span class="hidden text-right text-ink-secondary tabular-nums sm:block">
								<span class="sr-only">{putInHeading}:{' '}</span>{measured.paid_in === null
									? '–'
									: signed(measured.paid_in, 0)}
							</span>
							<span class={cn('hidden text-right tabular-nums sm:block', directionTone(change, 0))}>
								<span class="sr-only">{gainHeading}:{' '}</span>{change === null
									? '–'
									: signed(change, 0)}
							</span>
							<span
								class={cn(
									'hidden text-right tabular-nums sm:block',
									directionTone(measured.twr, 1)
								)}
							>
								<span class="sr-only">{t('investments.colTwr')}:{' '}</span>{measured.twr === null
									? '–'
									: signedPercent(measured.twr)}
							</span>
						</li>
					{/each}
					{#if pensionRows.length > 1}
						<li
							class={cn(
								'grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 border-t border-line-strong px-1 py-3',
								COLUMNS
							)}
						>
							<span class="min-w-0">
								<span class="block font-medium text-ink">{t('pensions.allPensions')}</span>
								<span class="block text-small text-ink-muted sm:hidden">
									{allPensions.change === null
										? t('pensions.changeNotKnown')
										: `${signed(allPensions.change, 0)} ${pensionOverLabel}`}{allPensions.paidIn !==
									null
										? ` · ${t('pensions.paidInInline', { amount: signed(allPensions.paidIn, 0) })}`
										: ''}
								</span>
							</span>
							<span class="text-right font-medium">
								<span class="sr-only">{worthHeading}:{' '}</span><Amount
									value={allPensions.value}
									currency={pensions.currency}
									places={0}
								/>
							</span>
							<span class="hidden text-right text-ink-secondary tabular-nums sm:block">
								<span class="sr-only">{putInHeading}:{' '}</span>{allPensions.paidIn === null
									? '–'
									: signed(allPensions.paidIn, 0)}{allPensions.paidInPartly ? ' *' : ''}
							</span>
							<span
								class={cn(
									'hidden text-right tabular-nums sm:block',
									directionTone(allPensions.change, 0)
								)}
							>
								<span class="sr-only">{gainHeading}:{' '}</span>{allPensions.change === null
									? '–'
									: signed(allPensions.change, 0)}
							</span>
							<span class="hidden sm:block"></span>
						</li>
					{/if}
				</ul>
			</div>
		{/if}
	</Panel>
{/if}
