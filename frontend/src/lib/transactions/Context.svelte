<!--
@component
What the transactions are cut to (or shown in the side panel), over time: one category, merchant
or account, a bar for each month against its usual month (the dashed line), the last month lighter
while it is not over. When range-scoped inside a SidePanel, leads with a period KPI strip (total,
count, monthly average, and concrete prior-year comparison), emphasizes active-range bars on the
trend chart, breaks parent categories down by subcategory, lists period payees, and shows
period-scoped transactions with a Largest | Latest switcher.
-->
<script lang="ts">
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import FileText from '@lucide/svelte/icons/file-text';
	import { against, barWidth, changeTone } from '#lib/cashflow/bars.js';
	import { priorPeriodLabel } from '#lib/cashflow/lead.js';
	import { day, month, monthName } from '#lib/format/date.js';
	import { approximate, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { ContextSort, Transaction, TransactionsContext } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		barIndexAt,
		contextValueText,
		draw,
		flow,
		formatContextSpan,
		periodComparison,
		shortPeriodLabel
	} from './context.js';
	import { kindName } from './filter.js';

	interface Props {
		context: TransactionsContext;
		/** The address of the transactions of a merchant (used when `onmerchant` is not given). */
		merchant?: (name: string) => string;
		/** Called when a top merchant is clicked (e.g. to switch the side panel to it). */
		onmerchant?: (name: string) => void;
		/** Called when a subcategory leaf is clicked inside a parent category side panel. */
		oncategory?: (name: string) => void;
		/** Rendered inside a SidePanel: omit the outer card chrome and duplicate heading. */
		embedded?: boolean;
		/** Whether multiple owners are shown together (append owner to transaction metadata). */
		people?: boolean;
		/** Filtered transactions URL for the "See all transactions" link. */
		transactionsHref?: string | null;
		/** Human-readable active period label when range-scoped. */
		rangeLabel?: string | null;
		/** Active transaction ordering (`largest` or `latest`) when range-scoped. */
		sort?: ContextSort;
		/** Called when switching between `Largest` and `Latest` in range-scoped view. */
		onsort?: (sort: ContextSort) => void;
	}

	let {
		context,
		merchant,
		onmerchant,
		oncategory,
		embedded = false,
		people = false,
		transactionsHref = null,
		rangeLabel = null,
		sort = 'latest',
		onsort
	}: Props = $props();

	const KINDS = $derived({
		category: t('transactions.kindCategory'),
		merchant: t('transactions.kindMerchant'),
		account: t('transactions.kindAccount')
	});
	const sortOptions = $derived([
		{ value: 'largest' as const, label: t('transactions.sortLargest') },
		{ value: 'latest' as const, label: t('transactions.sortLatest') }
	]);
	const chartHeight = $derived(embedded ? 96 : 64);

	let width = $state(480);
	let svgEl = $state<SVGSVGElement | null>(null);
	const activeRange = $derived(
		context.range_first && context.range_last
			? { first: context.range_first, last: context.range_last }
			: null
	);
	const drawn = $derived(
		draw(
			context.months,
			context.usual,
			context.partial,
			width,
			chartHeight,
			context.net,
			activeRange
		)
	);
	const first = $derived(context.months[0]);
	const last = $derived(context.months.at(-1));
	const defaultIndex = $derived.by(() => {
		if (!activeRange) return Math.max(0, context.months.length - 1);
		for (let i = drawn.bars.length - 1; i >= 0; i -= 1) {
			if (drawn.bars[i].inRange) return i;
		}
		return Math.max(0, context.months.length - 1);
	});
	const verb = $derived(
		t(
			context.net
				? 'transactions.verbNetFlow'
				: context.earned
					? 'transactions.verbEarned'
					: 'transactions.verbSpent'
		)
	);
	const said = $derived(
		t(context.net ? 'transactions.lastTwoYearsNet' : 'transactions.lastTwoYears')
	);

	const period = $derived(embedded ? (context.period ?? null) : null);
	const favorable = $derived<'up' | 'down'>(context.earned ? 'up' : 'down');
	const periodUsualPct = $derived(period ? against(period.monthly, period.usual) : null);
	const comparison = $derived.by(() => {
		if (!period || period.year_before === null) return null;
		const priorLabel = priorPeriodLabel(period.first, period.last, context.through);
		return periodComparison(
			period.total,
			period.year_before,
			context.earned,
			context.currency,
			priorLabel
		);
	});
	const largestLeaf = $derived(
		context.leaves?.length
			? Math.max(1, ...context.leaves.map((leaf) => approximate(leaf.amount)))
			: 1
	);
	const periodHeading = $derived(
		shortPeriodLabel(rangeLabel) ??
			(context.range_first && context.range_last
				? formatContextSpan(context.range_first, context.range_last)
				: null)
	);
	const transactionsTitle = $derived(
		period
			? periodHeading
				? t('transactions.periodTransactionsTitle', { period: periodHeading })
				: t('transactions.periodTransactionsFallback')
			: t('transactions.latestTitle')
	);

	/** The colour of a bar: of a net flow, money put aside is a gain and money taken out a
	 * loss; the last month is lighter while it is not over. */
	function fill(negative: boolean, partial: boolean): string {
		if (negative) return partial ? 'fill-loss/35 stroke-loss' : 'fill-loss';
		if (context.net) return partial ? 'fill-gain/35 stroke-gain' : 'fill-gain';
		return partial ? 'fill-brand/35 stroke-brand' : 'fill-brand';
	}

	function barOpacity(index: number, inRange: boolean): number {
		if (shown !== null) {
			if (shown === index) return 1;
			return inRange ? 0.45 : 0.22;
		}
		return inRange ? 1 : 0.3;
	}

	let shown = $state<number | null>(null);
	$effect.pre(() => {
		void context;
		shown = null;
	});
	const pointed = $derived(shown === null ? null : context.months[shown]);

	function inspect(event: PointerEvent) {
		if (!svgEl || drawn.bars.length === 0) return;
		const rect = svgEl.getBoundingClientRect();
		shown = barIndexAt(event.clientX - rect.left, rect.width, drawn.bars.length);
	}

	const amountTone = (row: Transaction) =>
		row.kind === 'internal' || row.kind === 'transfer'
			? 'text-ink-secondary'
			: row.amount.startsWith('-')
				? 'text-ink'
				: 'text-gain';

	function handleChartKey(event: KeyboardEvent) {
		const count = drawn.bars.length;
		if (count <= 1) return;
		const lastIdx = count - 1;
		const current = shown ?? defaultIndex;
		if (event.key === 'ArrowLeft') {
			event.preventDefault();
			shown = Math.max(0, current - 1);
		} else if (event.key === 'ArrowRight') {
			event.preventDefault();
			shown = Math.min(lastIdx, current + 1);
		} else if (event.key === 'Home') {
			event.preventDefault();
			shown = 0;
		} else if (event.key === 'End') {
			event.preventDefault();
			shown = lastIdx;
		} else if (event.key === 'Escape') {
			shown = null;
		}
	}
</script>

{#snippet body()}
	{#each context.errors as error (error)}
		<p class="mb-3 flex items-start gap-2 text-small text-ink" role="status">
			<CircleAlert class="mt-0.5 size-4 shrink-0 text-caution" aria-hidden="true" />
			{error}
		</p>
	{/each}

	{#if period}
		<div
			class="mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2 border-b border-line pb-4"
			data-context-period-kpi
		>
			<div class="min-w-0">
				<p
					class={cn(
						'text-figure font-medium tracking-tight tabular-nums',
						context.earned && period.total.startsWith('-') ? 'text-loss' : 'text-ink'
					)}
				>
					<Amount value={period.total} currency={context.currency} places={0} />
				</p>
				<p
					class="mt-1 flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5 text-small text-ink-secondary tabular-nums"
				>
					<span>
						{period.count === 1
							? t('transactions.countOne')
							: t('transactions.countMany', { count: period.count })}
					</span>
					<span class="text-ink-muted" aria-hidden="true">·</span>
					<span>
						<Amount
							value={period.monthly}
							currency={context.currency}
							places={0}
							class="text-ink-secondary"
						/>
						{t('cashflow.aMonthSuffix')}
					</span>
					{#if periodUsualPct !== null}
						<span class="text-ink-muted" aria-hidden="true">·</span>
						<span class={changeTone(periodUsualPct, favorable)}>
							{t('cashflow.usualSuffix', {
								pct: periodUsualPct === '0' ? '0%' : signedPercent(periodUsualPct, 0)
							})}
						</span>
					{/if}
				</p>
			</div>

			{#if comparison}
				<div class="text-left tabular-nums sm:text-right">
					<p class="text-caption text-ink-muted">
						{comparison.priorLabel}:
						<Amount
							value={comparison.priorAmount}
							currency={context.currency}
							places={0}
							class="text-ink-secondary"
						/>
					</p>
					<p class={cn('mt-0.5 text-small font-medium', comparison.tone)}>
						<Amount
							value={comparison.delta}
							currency={context.currency}
							places={0}
							sign={comparison.signed}
						/>{#if comparison.percentText}{' '}({comparison.percentText}){/if}
					</p>
				</div>
			{/if}
		</div>
	{/if}

	{#if first && last}
		{@const told = pointed ?? context.months[defaultIndex] ?? last}
		{@const sofar = context.partial && told === last ? t('transactions.contextSoFarSuffix') : ''}
		<div class={embedded ? 'space-y-5' : 'grid gap-x-6 gap-y-4 md:grid-cols-[minmax(0,1fr)_16rem]'}>
			<div class="min-w-0">
				<div bind:clientWidth={width}>
					<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
					<svg
						bind:this={svgEl}
						viewBox="0 0 {width} {chartHeight}"
						class="block {embedded
							? 'h-24'
							: 'h-16'} w-full touch-pan-y overflow-visible rounded-control select-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
						role={drawn.bars.length > 1 ? 'slider' : 'img'}
						tabindex={drawn.bars.length > 1 ? 0 : undefined}
						aria-label={t('transactions.contextChartAria', {
							verb,
							first: month(`${first.month}-01`),
							last: month(`${last.month}-01`),
							against: context.usual === null ? '' : t('transactions.contextAgainstUsualAria')
						})}
						aria-valuemin={drawn.bars.length > 1 ? 0 : undefined}
						aria-valuemax={drawn.bars.length > 1 ? drawn.bars.length - 1 : undefined}
						aria-valuenow={drawn.bars.length > 1 ? (shown ?? defaultIndex) : undefined}
						aria-valuetext={drawn.bars.length > 1 && told
							? contextValueText(told.month, told.amount, context.currency)
							: undefined}
						onpointerdown={inspect}
						onpointermove={inspect}
						onpointerleave={() => (shown = null)}
						onpointercancel={() => (shown = null)}
						onkeydown={handleChartKey}
						onblur={() => (shown = null)}
					>
						{#each drawn.bars as bar, index (bar.month)}
							<g
								opacity={barOpacity(index, bar.inRange)}
								data-in-range={bar.inRange ? 'true' : 'false'}
							>
								{#if bar.height > 0}
									<rect
										x={bar.x}
										y={bar.y}
										width={bar.width}
										height={bar.height}
										rx="1"
										class={fill(bar.negative, bar.partial)}
										stroke-dasharray={bar.partial ? '2 2' : undefined}
										stroke-width={bar.partial ? 1 : 0}
									/>
								{/if}
							</g>
						{/each}
						<line
							x1="0"
							x2={width}
							y1={Math.min(drawn.zero, chartHeight - 0.5)}
							y2={Math.min(drawn.zero, chartHeight - 0.5)}
							class="stroke-line"
						/>
						{#if drawn.usual !== null}
							<line
								x1="0"
								x2={width}
								y1={drawn.usual}
								y2={drawn.usual}
								class="stroke-ink-secondary"
								stroke-dasharray="4 3"
								pointer-events="none"
							/>
						{/if}
					</svg>
				</div>
				<div class="mt-1 flex justify-between text-caption text-ink-muted">
					<span>{month(`${first.month}-01`)}</span>
					<span
						>{month(`${last.month}-01`)}{context.partial
							? t('transactions.contextCommaSoFar')
							: ''}</span
					>
				</div>

				<p
					class="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-small text-ink-secondary"
					aria-live="polite"
				>
					<span>
						{#if context.net}
							{@const moved = flow(told.amount)}
							{t('transactions.contextInMonth', {
								verb: moved.said,
								month: monthName(told.month),
								sofar
							})}
							<Amount
								value={moved.amount}
								currency={context.currency}
								places={0}
								class="text-body text-ink"
							/>
						{:else}
							{t('transactions.contextInMonth', {
								verb,
								month: monthName(told.month),
								sofar
							})}
							<Amount
								value={told.amount}
								currency={context.currency}
								places={0}
								class="text-body text-ink"
							/>
						{/if}
					</span>
					<span class="inline-flex items-center gap-1.5">
						<span
							class="inline-block w-3 shrink-0 border-t border-dashed border-ink-secondary"
							aria-hidden="true"
						></span>
						<span>
							{#if context.usual === null}
								{t('transactions.contextUsualUnknown')}
							{:else if context.net}
								{@const usual = flow(context.usual)}
								{@const usualLower = t(
									context.usual.startsWith('-')
										? 'transactions.contextTakenOutLower'
										: 'transactions.contextPutAsideLower'
								)}
								{t('transactions.contextUsualNet', { flow: usualLower })}
								<Amount
									value={usual.amount}
									currency={context.currency}
									places={0}
									class="text-body text-ink"
								/>
							{:else}
								{t('transactions.contextUsual')}
								<Amount
									value={context.usual}
									currency={context.currency}
									places={0}
									class="text-body text-ink"
								/>
							{/if}
						</span>
					</span>
				</p>
			</div>

			{#if embedded && context.leaves?.length}
				<section class="border-t border-line pt-4" data-context-leaves>
					<h3 class="text-small font-medium text-ink-secondary">
						{t('transactions.subcategoriesTitle')}
					</h3>
					<ul class="mt-1 divide-y divide-line">
						{#each context.leaves as leaf (leaf.key)}
							{@const clickable = Boolean(oncategory && leaf.key !== context.key)}
							{@const pct = barWidth(leaf.amount, largestLeaf)}
							{@const barFill = context.earned ? 'bg-gain' : 'bg-brand'}
							<li>
								{#if clickable}
									<button
										type="button"
										onclick={() => oncategory?.(leaf.name)}
										class="group -mx-1.5 flex min-h-11 w-[calc(100%+0.75rem)] flex-col justify-center gap-1 rounded-control px-1.5 py-2 text-left transition-colors hover:bg-sunken focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-0 sm:py-1.5 dark:hover:bg-raised"
									>
										<span class="flex w-full items-baseline gap-2.5">
											<span class="min-w-0 flex-1 truncate text-body text-ink">{leaf.name}</span>
											<span class="shrink-0 text-caption text-ink-muted tabular-nums"
												>{leaf.count}×</span
											>
											<Amount
												value={leaf.amount}
												currency={context.currency}
												places={0}
												class="shrink-0 text-body text-ink"
											/>
											<ChevronRight
												class="size-3.5 shrink-0 self-center text-ink-muted transition-colors group-hover:text-ink motion-reduce:transition-none"
												aria-hidden="true"
											/>
										</span>
										<span
											class="block h-1 w-full rounded-full bg-sunken transition-colors group-hover:bg-line/60 motion-reduce:transition-none"
											aria-hidden="true"
										>
											{#if pct > 0}
												<span class={cn('block h-full rounded-full', barFill)} style:width="{pct}%"
												></span>
											{/if}
										</span>
									</button>
								{:else}
									<div class="flex flex-col gap-1 py-2 sm:py-1.5">
										<div class="flex w-full items-baseline gap-2.5">
											<span class="min-w-0 flex-1 truncate text-body text-ink">{leaf.name}</span>
											<span class="shrink-0 text-caption text-ink-muted tabular-nums"
												>{leaf.count}×</span
											>
											<Amount
												value={leaf.amount}
												currency={context.currency}
												places={0}
												class="shrink-0 text-body text-ink"
											/>
										</div>
										<div class="h-1 w-full rounded-full bg-sunken" aria-hidden="true">
											{#if pct > 0}
												<span class={cn('block h-full rounded-full', barFill)} style:width="{pct}%"
												></span>
											{/if}
										</div>
									</div>
								{/if}
							</li>
						{/each}
					</ul>
				</section>
			{/if}

			{#if context.merchants?.length}
				<div class={embedded ? 'border-t border-line pt-4' : undefined}>
					<h3 class="text-small font-medium text-ink-secondary">
						{t(context.earned ? 'transactions.mostCameFrom' : 'transactions.mostSpentAt')}
					</h3>
					<ul class="mt-1 divide-y divide-line">
						{#each context.merchants as payee (payee.name)}
							<li>
								{#if onmerchant}
									<button
										type="button"
										onclick={() => onmerchant(payee.name)}
										class="group -mx-1.5 flex min-h-11 w-[calc(100%+0.75rem)] items-center gap-3 rounded-control px-1.5 py-2 text-left transition-colors hover:bg-sunken focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-0 sm:items-baseline sm:py-1.5 dark:hover:bg-raised"
									>
										<span class="min-w-0 flex-1 truncate text-body text-ink">{payee.name}</span>
										<span class="text-caption text-ink-muted tabular-nums">{payee.count}×</span>
										<Amount
											value={payee.amount}
											currency={context.currency}
											places={0}
											class="text-body text-ink"
										/>
										{#if embedded}
											<ChevronRight
												class="size-3.5 shrink-0 self-center text-ink-muted transition-colors group-hover:text-ink motion-reduce:transition-none"
												aria-hidden="true"
											/>
										{/if}
									</button>
								{:else}
									<a
										href={merchant?.(payee.name)}
										class="-mx-1.5 flex min-h-11 items-center gap-3 rounded-control px-1.5 py-2 transition-colors hover:bg-sunken focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-0 sm:items-baseline sm:py-1.5 dark:hover:bg-raised"
									>
										<span class="min-w-0 flex-1 truncate text-body text-ink">{payee.name}</span>
										<span class="text-caption text-ink-muted tabular-nums">{payee.count}×</span>
										<Amount
											value={payee.amount}
											currency={context.currency}
											places={0}
											class="text-body text-ink"
										/>
									</a>
								{/if}
							</li>
						{/each}
					</ul>
				</div>
			{/if}

			{#if embedded && context.transactions}
				{@const totalTransactions = context.total_transactions ?? context.transactions.length}
				<section class="border-t border-line pt-4" data-context-transactions>
					<div class="mb-2 flex flex-wrap items-center justify-between gap-2">
						<h3 class="text-small font-medium text-ink-secondary">
							{transactionsTitle}
						</h3>
						{#if period && onsort && context.transactions.length > 1}
							<Segmented
								label={t('transactions.sortAria')}
								value={sort}
								options={sortOptions}
								onchange={onsort}
							/>
						{:else if !period && transactionsHref && totalTransactions > 0}
							<a
								href={transactionsHref}
								class="-my-2 inline-flex min-h-11 items-center text-caption font-medium text-brand hover:text-brand-hover focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none sm:my-0 sm:min-h-0"
							>
								{totalTransactions > context.transactions.length
									? t('transactions.latestAllCount', { count: totalTransactions })
									: t('transactions.latestAll')}
							</a>
						{/if}
					</div>
					{#if !context.transactions.length}
						<p class="text-small text-ink-muted">
							{t(period ? 'transactions.periodTransactionsEmpty' : 'transactions.latestEmpty')}
						</p>
					{:else}
						<ul class="divide-y divide-line">
							{#each context.transactions as row (row.id)}
								<li class="flex items-start justify-between gap-3 py-2 text-small">
									<div class="min-w-0">
										<p class="truncate text-ink">{row.counterparty || row.description}</p>
										<p class="truncate text-caption text-ink-muted">
											{day(row.date)} · {row.category ?? kindName(row.kind)} · {row.account}{#if people},
												{row.owner}{/if}
										</p>
									</div>
									<div class="flex shrink-0 items-center gap-1.5 text-right">
										<span class={cn('whitespace-nowrap', amountTone(row))}>
											<Amount value={row.amount} currency={row.currency} />
										</span>
										{#if row.original}
											<a
												href={row.original}
												data-sveltekit-reload
												class="-my-2 -mr-3.5 inline-flex min-h-11 min-w-11 items-center justify-center rounded-control text-ink-muted hover:text-brand focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none sm:my-0 sm:mr-0 sm:min-h-0 sm:min-w-0"
												title={t('transactions.statementFileTitle')}
												aria-label={t('transactions.statementFileAria', { account: row.account })}
											>
												<FileText class="size-3.5" aria-hidden="true" />
											</a>
										{/if}
									</div>
								</li>
							{/each}
						</ul>
						{#if period && transactionsHref && totalTransactions > 0}
							<div class="mt-2 border-t border-line pt-2.5">
								<a
									href={transactionsHref}
									class="-my-2 inline-flex min-h-11 items-center gap-1 text-caption font-medium text-brand hover:text-brand-hover focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none sm:my-0 sm:min-h-0"
								>
									<span>
										{totalTransactions > context.transactions.length
											? t('transactions.seeAllInTransactionsCount', { count: totalTransactions })
											: t('transactions.seeAllInTransactions')}
									</span>
									<ArrowRight class="size-3.5 shrink-0" aria-hidden="true" />
								</a>
							</div>
						{/if}
					{/if}
				</section>
			{/if}
		</div>
	{:else if !context.errors.length}
		<p class="text-small text-ink-secondary">{t('transactions.contextEmpty')}</p>
	{/if}
{/snippet}

{#if embedded}
	<div>
		{@render body()}
	</div>
{:else}
	<section
		class="rounded-panel border border-line bg-panel p-4 sm:p-5"
		aria-label={t('transactions.contextSectionAria', { name: context.name })}
	>
		<header class="mb-4 min-w-0">
			<h2 class="truncate text-title font-medium text-ink">{context.name}</h2>
			<p class="mt-0.5 text-caption text-ink-muted">{KINDS[context.kind]}, {said}</p>
			{#if context.balance !== null}
				{@const after = t('transactions.holdsNowAfter')}
				<p class="mt-1.5 text-small text-ink-secondary">
					{t('transactions.holdsNowBefore')}
					<Amount
						value={context.balance}
						currency={context.currency}
						class="text-body text-ink"
					/>{#if after}{' '}{after}{/if}
				</p>
			{/if}
		</header>
		{@render body()}
	</section>
{/if}
