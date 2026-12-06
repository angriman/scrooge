<!--
@component
One month of the first page: how net worth moved over it and why, and what was spent in it
against the usual month. Its heading names the month and steps to the ones either side, and
says whether every account's statements cover it, so that a month still missing one is not
read as complete.
-->
<script lang="ts">
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import CircleDashed from '@lucide/svelte/icons/circle-dashed';
	import { Popover } from 'bits-ui';
	import { resolve } from '$app/paths';
	import MonthBridge from '#lib/charts/MonthBridge.svelte';
	import { addDays, dayOfYear, monthName } from '#lib/format/date.js';
	import { approximate, difference, percentOf, signedPercent, sum } from '#lib/format/number.js';
	import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
	import type { RecapMode } from '#lib/overview/lazy.js';
	import {
		hasArrivedAccounts,
		savingsRateDetails,
		useYtdVsUsualHint
	} from '#lib/overview/monthRecap.js';
	import type { MonthCategory, MonthRecap } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import ColumnHint from '#lib/ui/ColumnHint.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { here, withQuery } from '#lib/view.js';

	interface Props {
		recap: MonthRecap;
		/** Active recap mode (`month` or `ytd`). */
		mode?: RecapMode;
		/** Shallowly switch between single-month and year-to-date recap. */
		onmode?: (mode: RecapMode) => void;
		/** Shallowly switch to an adjacent month on unmodified primary click. */
		onmonth?: (month: string) => void;
		/** Link target for the Spending card footer CTA (preserves owner/currency when supplied). */
		cashFlowHref?: string;
		/** Whether `% of salary` metrics are enabled (from `scrooge.yaml`). */
		salaryMetrics?: boolean;
		/** Whether an uncached month or YTD recap is currently being fetched. */
		loading?: boolean;
		/** Inline error message when a lazy recap fetch failed. */
		error?: string | null;
	}

	let {
		recap,
		mode,
		onmode,
		onmonth,
		cashFlowHref = resolve('/cashflow'),
		salaryMetrics = true,
		loading = false,
		error = null
	}: Props = $props();

	const SHOWN = 5; // categories listed on their own; the rest are one line
	// A category within this many percent of its usual month spent as usual.
	const AS_USUAL = 5;

	const activeMode = $derived<RecapMode>(mode ?? (recap.ytd ? 'ytd' : 'month'));

	const startDay = $derived(recap.before_day ?? addDays(recap.first, -1));
	const listed = $derived(recap.categories.slice(0, SHOWN));
	const rest = $derived(
		recap.categories.length > SHOWN
			? difference(recap.spent, sum(listed.map((category) => category.spent)))
			: null
	);
	const widest = $derived(Math.max(1, ...listed.map((category) => approximate(category.spent))));
	const modes = $derived([
		{ value: 'month' as const, label: t('monthSection.modeMonth') },
		{ value: 'ytd' as const, label: t('monthSection.modeYtd') }
	]);
	const heading = $derived(
		recap.ytd
			? t('monthSection.ytdTitle', { year: recap.first.slice(0, 4) })
			: monthName(recap.month)
	);
	const rateDetails = $derived(savingsRateDetails(recap, salaryMetrics));
	const hasArrived = $derived(hasArrivedAccounts(recap));
	const vsUsualTitle = $derived(
		useYtdVsUsualHint(recap)
			? t('monthSection.vsUsualYtdTitle', { months: recap.months })
			: t('common.vsUsualTitle')
	);
	const movedAmount = $derived(recap.moved === null ? null : approximate(recap.moved));
	const movedTone = $derived(
		movedAmount === null || movedAmount === 0
			? 'text-ink-secondary'
			: movedAmount > 0
				? 'text-gain'
				: 'text-loss'
	);

	const step = (month: string | null, key: MessageKey) =>
		month
			? {
					month,
					href: withQuery(here(), { month, recap: null }),
					label: t(key, { month: monthName(month) })
				}
			: null;
	const earlier = $derived(step(recap.earlier, 'monthSection.earlierMonth'));
	const later = $derived(step(recap.later, 'monthSection.laterMonth'));

	function chooseMonth(event: MouseEvent, month: string) {
		if (
			!onmonth ||
			event.defaultPrevented ||
			event.button !== 0 ||
			event.metaKey ||
			event.ctrlKey ||
			event.shiftKey ||
			event.altKey
		) {
			return;
		}
		event.preventDefault();
		onmonth(month);
	}

	const missingNames = $derived(recap.missing.map((account) => account.account));
	/** `2.5×` the usual month, for what was more than double it: a percent that large says less. */
	const times = (category: MonthCategory) => {
		const percent = category.usual === null ? null : percentOf(category.spent, category.usual, 0);
		return percent === null ? '' : `${(Number(percent) / 100).toFixed(1)}×`;
	};
</script>

<section aria-labelledby="month-title">
	<header
		class="mb-4 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b border-line pb-3"
	>
		<div class="flex min-h-11 items-center gap-1 sm:min-h-8">
			{#if recap.ytd}
				<h2 id="month-title" class="px-1 text-heading font-medium text-ink">
					{heading}
				</h2>
			{:else}
				{#each [earlier, null, later] as link, index (index)}
					{#if index === 1}
						<h2 id="month-title" class="px-1 text-heading font-medium text-ink">
							{heading}
						</h2>
					{:else if link}
						<a
							href={link.href}
							aria-label={link.label}
							data-sveltekit-reset="false"
							onclick={(event) => chooseMonth(event, link.month)}
							class="grid size-11 place-items-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink sm:size-8 dark:hover:bg-raised"
						>
							{#if index === 0}<ChevronLeft class="size-4" aria-hidden="true" />{:else}<ChevronRight
									class="size-4"
									aria-hidden="true"
								/>{/if}
						</a>
					{:else}
						<span
							class="grid size-11 place-items-center text-ink-muted/40 sm:size-8"
							aria-hidden="true"
						>
							{#if index === 0}<ChevronLeft class="size-4" aria-hidden="true" />{:else}<ChevronRight
									class="size-4"
									aria-hidden="true"
								/>{/if}
						</span>
					{/if}
				{/each}
			{/if}
		</div>
		<div class="flex flex-wrap items-center gap-x-4 gap-y-2">
			<p class="flex items-center gap-1.5 text-small text-ink-secondary">
				{#if !recap.over}
					<CircleDashed class="size-4 text-ink-muted" aria-hidden="true" />
					{t('monthSection.soFar', { date: dayOfYear(recap.last) })}
				{:else if recap.missing.length}
					<CircleAlert class="size-4 text-caution" aria-hidden="true" />
					{missingNames.length === 1
						? t('monthSection.oneMissing', { account: missingNames[0] })
						: t('monthSection.manyMissing', { count: missingNames.length })}
				{:else}
					<CircleCheck class="size-4 text-gain" aria-hidden="true" />
					{t('monthSection.allIn')}
				{/if}
			</p>
			{#if onmode}
				<Segmented
					value={activeMode}
					options={modes}
					label={t('monthSection.modeAria')}
					onchange={onmode}
				/>
			{/if}
		</div>
	</header>

	{#if error}
		<p
			class="mb-4 flex items-start gap-2 rounded-panel border border-caution/40 bg-caution-soft px-4 py-3 text-small text-ink"
			role="alert"
		>
			<CircleAlert class="mt-0.5 size-4 shrink-0 text-caution" aria-hidden="true" />
			{error}
		</p>
	{/if}

	<div
		aria-busy={loading}
		class={cn(
			'grid grid-cols-1 gap-4 transition-opacity motion-reduce:transition-none lg:grid-cols-2',
			loading && 'opacity-60'
		)}
	>
		<Panel title={t('monthSection.movedTitle')} class="flex flex-col">
			{#if recap.moved !== null}
				<p class={cn('-mt-2 mb-4 text-figure font-medium tracking-tight tabular-nums', movedTone)}>
					<Amount value={recap.moved} currency={recap.currency} places={0} sign />
				</p>
			{/if}
			<div class="flex flex-1 flex-col justify-center">
				{#if recap.before !== null && recap.other !== null}
					<MonthBridge
						before={recap.before}
						income={recap.income}
						spent={recap.spent}
						arrived={recap.arrived}
						other={recap.other}
						after={recap.after}
						from={dayOfYear(startDay)}
						to={dayOfYear(recap.last)}
					/>
				{:else}
					<p class="py-6 text-body text-ink-secondary">
						{recap.ytd ? t('monthSection.historyStartsYear') : t('monthSection.historyStarts')}
					</p>
				{/if}
			</div>
			<div
				class="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-line pt-3 text-small"
			>
				<span class="inline-flex flex-wrap items-center gap-x-1 text-ink-secondary">
					<span>
						{t('monthSection.saved')}:
						<Amount
							value={recap.saved}
							currency={recap.currency}
							places={0}
							sign
							class="ml-1 text-ink"
						/>
					</span>
					{#if rateDetails}
						<Popover.Root>
							<Popover.Trigger
								type="button"
								aria-label={t('monthSection.savingsRateDetailsAria', { rate: rateDetails.rate })}
								class="-mx-1.5 -my-2 inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center rounded-mark px-1.5 text-ink-secondary tabular-nums underline decoration-line-strong decoration-dotted underline-offset-4 transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:mx-0 sm:my-0 sm:min-h-0 sm:min-w-0 sm:px-0.5"
							>
								({rateDetails.rate})
							</Popover.Trigger>
							<Popover.Portal>
								<Popover.Content
									sideOffset={6}
									collisionPadding={12}
									align="start"
									class="z-50 min-w-56 max-w-80 rounded-panel border border-line bg-raised p-3 shadow-float"
								>
									<dl class="grid gap-2 text-caption tabular-nums">
										<div class="flex items-baseline justify-between gap-4">
											<dt class="text-ink-muted">{t('monthSection.savingsRate')}</dt>
											<dd class="text-right">
												<span class="font-medium text-ink">{rateDetails.rate}</span>
												{#if rateDetails.salaryRate !== null}
													<span class="block text-ink-secondary">
														{t('monthSection.ofSalary', { rate: rateDetails.salaryRate })}
													</span>
												{/if}
											</dd>
										</div>
										{#if rateDetails.twelveMonthRate !== null}
											<div
												class="flex items-baseline justify-between gap-4 border-t border-line pt-2"
											>
												<dt class="text-ink-muted">{t('monthSection.twelveMonthRate')}</dt>
												<dd class="text-right">
													<span class="font-medium text-ink">{rateDetails.twelveMonthRate}</span>
													{#if rateDetails.twelveMonthSalaryRate !== null}
														<span class="block text-ink-secondary">
															{t('monthSection.ofSalaryYear', {
																rate: rateDetails.twelveMonthSalaryRate
															})}
														</span>
													{/if}
												</dd>
											</div>
										{/if}
									</dl>
									{#if rateDetails.twelveMonthRate !== null}
										<p
											class="mt-2 border-t border-line pt-2 text-caption leading-relaxed text-ink-muted"
										>
											{t('monthSection.twelveMonthRateTitle')}
										</p>
									{/if}
								</Popover.Content>
							</Popover.Portal>
						</Popover.Root>
					{/if}
				</span>
				{#if hasArrived || recap.other !== null}
					<span class="inline-flex flex-wrap items-center gap-x-4 gap-y-1 text-ink-secondary">
						{#if hasArrived}
							<span>
								{t('bridge.newAccounts')}:
								<Amount
									value={recap.arrived}
									currency={recap.currency}
									places={0}
									sign
									class="ml-1 text-ink"
								/>
							</span>
						{/if}
						{#if recap.other !== null}
							<span>
								{t('bridge.marketsAndOther')}:
								<Amount
									value={recap.other}
									currency={recap.currency}
									places={0}
									sign
									class="ml-1 text-ink"
								/>
							</span>
						{/if}
					</span>
				{/if}
			</div>
		</Panel>

		<Panel title={t('monthSection.spendingTitle')} class="flex flex-col">
			<p class="-mt-2 mb-4 text-figure font-medium tracking-tight text-ink tabular-nums">
				<Amount value={recap.spent} currency={recap.currency} places={0} />
			</p>
			<div class="flex-1">
				{#if listed.length}
					<div
						class="mb-2 grid grid-cols-[minmax(0,auto)_1fr_auto_minmax(4.5rem,auto)] items-center gap-x-3 border-b border-line pb-1.5 text-caption font-medium text-ink-muted"
					>
						<span></span>
						<span></span>
						<span></span>
						<ColumnHint
							label={t('common.vsUsual')}
							hint={vsUsualTitle}
							class="justify-self-end text-right whitespace-nowrap"
						/>
					</div>
					<ul
						class="grid grid-cols-[minmax(0,auto)_1fr_auto_minmax(4.5rem,auto)] items-center gap-x-3 gap-y-2.5"
					>
						{#each listed as category (category.name)}
							{@const against =
								category.against_usual === null ? null : approximate(category.against_usual)}
							<li class="contents">
								<span class="truncate text-body text-ink">{category.name}</span>
								<span class="block h-1.5 rounded-mark bg-sunken" aria-hidden="true">
									<span
										class="block h-full rounded-mark bg-ink-muted"
										style:width="{(Math.max(0, approximate(category.spent)) / widest) * 100}%"
									></span>
								</span>
								<span class="text-right"><Amount value={category.spent} places={0} /></span>
								<span
									class={cn(
										'text-right text-small whitespace-nowrap',
										against === null || Math.abs(against) < AS_USUAL
											? 'text-ink-muted'
											: against > 0
												? 'text-loss'
												: 'text-gain'
									)}
								>
									{#if category.against_usual === null}{t(
											'monthSection.new'
										)}{:else if against !== null && Math.abs(against) < AS_USUAL}{t(
											'monthSection.asUsual'
										)}{:else if against !== null && against >= 100}{times(
											category
										)}{:else}{signedPercent(category.against_usual, 0)}{/if}
								</span>
							</li>
						{/each}
					</ul>
				{:else}
					<p class="py-6 text-body text-ink-secondary">
						{recap.ytd ? t('monthSection.nothingSpentYtd') : t('monthSection.nothingSpent')}
					</p>
				{/if}
			</div>
			<div
				class="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3 text-small"
			>
				{#if rest !== null}
					<span class="text-ink-secondary">
						{t('monthSection.otherCategories')}:
						<Amount value={rest} currency={recap.currency} places={0} class="ml-1 text-ink" />
					</span>
				{:else}
					<span></span>
				{/if}
				<a
					href={cashFlowHref}
					class="-my-2 inline-flex min-h-11 items-center gap-1 font-medium text-brand hover:text-brand-hover sm:my-0 sm:min-h-0"
				>
					{t('monthSection.seeCashFlow')}<span aria-hidden="true">→</span>
				</a>
			</div>
		</Panel>
	</div>
</section>
