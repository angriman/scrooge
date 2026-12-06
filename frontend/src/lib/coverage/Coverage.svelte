<!--
@component
Every account, one row each (multi-currency services like brokers or Revolut aggregated into one
parent row with an expandable dropdown for each currency sub-account): its name and status, the
days its statements cover on a line of time (committed solid, staged hatched, a gap left open),
and what it holds now. Choosing a parent or sub-account row opens its details in the side panel.
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import type { Snippet } from 'svelte';
	import { addDays, day, daysBetween } from '#lib/format/date.js';
	import { getLanguage, t } from '#lib/i18n/index.svelte.js';
	import {
		isYearRange,
		parseRange,
		pastYears,
		resolveRange,
		standardRangeOptions,
		type Range
	} from '#lib/period.js';
	import type { StatementsAccount } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import RangePicker from '#lib/ui/RangePicker.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { here, show } from '#lib/view.js';
	import { accountKey, findParentKey, timelineTicks } from './accounts.js';

	interface Props {
		accounts: StatementsAccount[];
		currency: string;
		/** The last day of the line: today. */
		today: string;
		/** Earliest statement day across the active scope (e.g. opened + closed accounts), so all
		 * sections offer identical calendar-year / All presets. */
		earliest?: string | null;
		/** Whether several people's accounts are listed: they are then grouped by person. */
		people: boolean;
		/** Key of the account currently shown in the side panel, if any. */
		selected?: string | null;
		/** Called when an account row is chosen. */
		onchoose: (account: StatementsAccount) => void;
		/** Registers each row's button element so closing the panel returns focus cleanly. */
		registerRow?: (key: string, el: HTMLButtonElement | null) => void;
		/** What the list is called; how many accounts it has unless given. */
		title?: string;
		/** Optional action rendered in the section header beside the timeline controls. */
		headerAction?: Snippet;
	}

	let {
		accounts,
		currency,
		today,
		earliest: scopeEarliest = null,
		people,
		selected = null,
		onchoose,
		registerRow,
		title,
		headerAction
	}: Props = $props();
	const titleId = $props.id();

	const hasAnySubs = $derived(accounts.some((account) => (account.sub_accounts?.length ?? 0) > 1));
	const rowColumns = $derived(
		hasAnySubs
			? 'md:grid-cols-[14.25rem_minmax(0,1fr)_9rem_1rem]'
			: 'md:grid-cols-[16rem_minmax(0,1fr)_9rem_1rem]'
	);

	let expanded = $state<Record<string, boolean>>({});
	$effect(() => {
		const parent = findParentKey(accounts, selected);
		if (parent && !expanded[parent]) {
			expanded[parent] = true;
		}
	});

	function toggleExpanded(key: string) {
		expanded[key] = !expanded[key];
	}

	function nativeCash(
		account: StatementsAccount
	): { currency: string; amount: string; converted: string } | null {
		if (!account.holds || account.holds.securities !== null || account.holds.cash.length !== 1) {
			return null;
		}
		return account.holds.cash[0];
	}

	const localEarliest = $derived(
		accounts
			.flatMap((account) => account.spans.map((span) => span.first))
			.reduce<string | null>((first, each) => (first === null || each < first ? each : first), null)
	);
	const earliest = $derived(scopeEarliest ?? localEarliest);
	const ranges = $derived(standardRangeOptions(earliest, today));
	const years = $derived(pastYears(earliest, today));
	const askedRange = $derived(parseRange(here().searchParams.get('range'), '1y'));
	const range = $derived<Range>(resolveRange(askedRange, ranges, '1y', earliest, today));
	const selectedRange = $derived<Range | ''>(
		ranges.some((option) => option.value === range) || (years as readonly string[]).includes(range)
			? range
			: ''
	);

	const span = $derived.by((): { start: string; end: string } => {
		if (range === 'all') return { start: earliest ?? today, end: today };
		if (range === 'ytd') return { start: `${today.slice(0, 4)}-01-01`, end: today };
		if (isYearRange(range)) {
			const yearEnd = `${range}-12-31`;
			return { start: `${range}-01-01`, end: yearEnd > today ? today : yearEnd };
		}
		const days = range === '1m' ? 30 : range === '6m' ? 183 : 365;
		return { start: addDays(today, -days), end: today };
	});
	const start = $derived(span.start);
	const end = $derived(span.end);
	const length = $derived(Math.max(1, daysBetween(start, end)));
	/** Where `when` falls on the line, in percent, kept on it. */
	const at = (when: string) =>
		Math.min(100, Math.max(0, (daysBetween(start, when) / length) * 100));

	let trackWidth = $state(0);
	const ticks = $derived(timelineTicks(start, end, trackWidth, getLanguage()));

	const groups = $derived(
		people
			? [...new Set(accounts.map((a) => a.owner))].map((owner) => ({
					owner,
					accounts: accounts.filter((a) => a.owner === owner)
				}))
			: [{ owner: null, accounts }]
	);

	function trackButton(node: HTMLButtonElement, key: string) {
		registerRow?.(key, node);
		return {
			update(nextKey: string) {
				if (nextKey !== key) {
					registerRow?.(key, null);
					key = nextKey;
					registerRow?.(key, node);
				}
			},
			destroy() {
				registerRow?.(key, null);
			}
		};
	}
</script>

{#snippet timelineBar(account: StatementsAccount)}
	<!-- The line of the account's days: hidden on a phone, where the words say it. -->
	<span class="relative hidden h-5 md:block" aria-hidden="true">
		<span class="absolute inset-x-0 top-1/2 h-px bg-line"></span>
		{#each ticks as tick, index (index)}
			<span class="absolute top-0 h-full w-px bg-line/60" style:left="{tick.left}%"></span>
		{/each}
		{#each account.spans as run, index (index)}
			{#if run.last >= start && run.first <= end}
				<span
					class={cn('absolute top-1 h-3 rounded-mark', run.committed ? 'bg-data-7' : 'staged')}
					style:left="{at(run.first)}%"
					style:width="max(3px, {at(run.last) - at(run.first)}%)"
				></span>
			{/if}
		{/each}
	</span>
{/snippet}

{#snippet statusLine(account: StatementsAccount)}
	<span class={cn('block truncate text-small', account.behind ? 'text-caution' : 'text-ink-muted')}>
		{#if !account.source}
			{t('accounts.typedOnly')}
		{:else if account.behind}
			{t('accounts.behindEnd', {
				date: account.committed ? day(account.committed) : t('accounts.noDay')
			})}
		{:else if account.committed}
			{t('nav.upTo', { date: day(account.committed) })}{#if account.staged}{t('accounts.stagedTo', {
					date: day(account.staged)
				})}{/if}
		{:else}
			{t('accounts.stagedOnly')}
		{/if}
	</span>
{/snippet}

<Panel
	id={titleId}
	class="mt-6"
	title={title ??
		(accounts.length === 1
			? t('accounts.countOne')
			: t('accounts.countMany', { count: accounts.length }))}
>
	{#snippet actions()}
		<span class="hidden items-center gap-3 text-caption text-ink-muted md:flex" aria-hidden="true">
			<span class="flex items-center gap-1.5"
				><span class="h-2 w-4 rounded-mark bg-data-7"></span>{t('accounts.legendCommitted')}</span
			>
			<span class="flex items-center gap-1.5"
				><span class="staged h-2 w-4 rounded-mark"></span>{t('accounts.legendStaged')}</span
			>
		</span>
		<RangePicker
			class="hidden md:flex"
			label={t('accounts.timelineAria')}
			value={selectedRange}
			presets={ranges}
			{years}
			onchange={(chosen) => show(here(), { range: chosen }, { shallow: true })}
		/>
		{#if headerAction}
			{@render headerAction()}
		{/if}
	{/snippet}

	<div class="-mx-4 sm:-mx-5">
		<!-- Column headers: desktop only, aligned with the row and timeline axis grid. -->
		<div
			class="hidden items-center border-y border-line px-4 py-2 text-caption text-ink-muted sm:px-5 md:flex"
			aria-hidden="true"
		>
			{#if hasAnySubs}
				<span class="w-7 shrink-0"></span>
			{/if}
			<div class={cn('grid min-w-0 flex-1 items-center gap-x-4', rowColumns)}>
				<span>{t('accounts.colAccount')}</span>
				<span>{t('accounts.colStatements')}</span>
				<span class="text-right">{t('accounts.colBalance')}</span>
				<span></span>
			</div>
		</div>

		{#each groups as group (group.owner)}
			{#if group.owner}
				<h3 class="border-b border-line px-4 pt-4 pb-2 text-small text-ink-secondary sm:px-5">
					{group.owner}
				</h3>
			{/if}
			<ul>
				{#each group.accounts as account (accountKey(account))}
					{@const key = accountKey(account)}
					{@const active = selected === key}
					{@const subs = account.sub_accounts ?? []}
					{@const hasSubs = subs.length > 1}
					{@const isExpanded = hasSubs && Boolean(expanded[key])}
					<li class="border-b border-line last:border-b-0">
						<div
							class={cn(
								'flex items-center px-4 sm:px-5',
								active ? 'bg-brand-soft' : 'hover:bg-sunken dark:hover:bg-raised'
							)}
						>
							{#if hasAnySubs}
								<span class="flex w-9 shrink-0 items-center justify-start sm:w-7">
									{#if hasSubs}
										<button
											type="button"
											aria-expanded={isExpanded}
											aria-label={t(
												isExpanded ? 'accounts.collapseSubAccounts' : 'accounts.expandSubAccounts',
												{ account: account.account }
											)}
											onclick={() => toggleExpanded(key)}
											class="-ml-2 grid min-h-11 min-w-11 place-items-center rounded-control text-ink-muted hover:text-ink sm:size-7 sm:min-h-0 sm:min-w-0"
										>
											<ChevronDown
												class={cn(
													'size-4 transition-transform motion-reduce:transition-none',
													!isExpanded && '-rotate-90'
												)}
												aria-hidden="true"
											/>
										</button>
									{/if}
								</span>
							{/if}
							<button
								type="button"
								use:trackButton={key}
								aria-haspopup="dialog"
								aria-expanded={active}
								onclick={() => onchoose(account)}
								class={cn(
									'grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto_1rem] items-center gap-x-4 gap-y-2 py-3 text-left',
									rowColumns
								)}
							>
								<span class="min-w-0">
									<span class="flex items-baseline gap-2">
										<span class="truncate font-medium text-ink">{account.account}</span>
										{#if hasSubs}
											<span class="shrink-0 text-caption text-ink-muted">
												{t('accounts.currenciesCount', { count: subs.length })}
											</span>
										{/if}
									</span>
									{@render statusLine(account)}
								</span>
								{@render timelineBar(account)}
								<!-- What it holds: the balance figure alone. -->
								<span class="text-right">
									{#if account.balance !== null}
										<Amount
											value={account.balance}
											{currency}
											places={0}
											class="text-title font-medium text-ink"
										/>
									{:else}
										<span class="text-small text-ink-muted">{t('accounts.notKnown')}</span>
									{/if}
								</span>
								<ChevronRight
									class={cn('size-4', active ? 'text-brand' : 'text-ink-muted')}
									aria-hidden="true"
								/>
							</button>
						</div>

						{#if isExpanded}
							<ul class="border-t border-line/60 bg-sunken/40 dark:bg-raised/30">
								{#each subs as sub (accountKey(sub))}
									{@const subKey = accountKey(sub)}
									{@const subActive = selected === subKey}
									{@const cash = nativeCash(sub)}
									<li class="border-t border-line/50 first:border-t-0">
										<div
											class={cn(
												'flex items-center px-4 sm:px-5',
												subActive ? 'bg-brand-soft' : 'hover:bg-sunken dark:hover:bg-raised'
											)}
										>
											<span class="w-9 shrink-0 sm:w-7" aria-hidden="true"></span>
											<button
												type="button"
												use:trackButton={subKey}
												aria-haspopup="dialog"
												aria-expanded={subActive}
												onclick={() => onchoose(sub)}
												class={cn(
													'grid min-h-11 min-w-0 flex-1 grid-cols-[minmax(0,1fr)_auto_1rem] items-center gap-x-4 gap-y-1.5 py-2.5 text-left sm:min-h-0',
													rowColumns
												)}
											>
												<span class="min-w-0 border-l-2 border-line pl-3">
													<span class="flex items-center gap-2">
														<span class="truncate text-small font-medium text-ink"
															>{sub.account}</span
														>
														{#if sub.closed}
															<span
																class="shrink-0 rounded-control bg-sunken px-1.5 py-0.5 text-caption text-ink-muted dark:bg-panel"
															>
																{t('accounts.subClosedBadge')}
															</span>
														{/if}
													</span>
													{@render statusLine(sub)}
												</span>
												{@render timelineBar(sub)}
												<span class="text-right">
													{#if cash !== null}
														<Amount
															value={cash.amount}
															currency={cash.currency}
															places={0}
															class="text-small font-medium text-ink"
														/>
														{#if cash.currency !== currency && sub.balance !== null}
															<Amount
																value={sub.balance}
																{currency}
																places={0}
																class="block text-caption text-ink-muted"
															/>
														{/if}
													{:else if sub.balance !== null}
														<Amount
															value={sub.balance}
															{currency}
															places={0}
															class="text-small font-medium text-ink"
														/>
													{:else}
														<span class="text-caption text-ink-muted">{t('accounts.notKnown')}</span
														>
													{/if}
												</span>
												<ChevronRight
													class={cn('size-3.5', subActive ? 'text-brand' : 'text-ink-muted')}
													aria-hidden="true"
												/>
											</button>
										</div>
									</li>
								{/each}
							</ul>
						{/if}
					</li>
				{/each}
			</ul>
		{/each}

		<!-- The months of the line, under the rows, sharing the exact same column grid. -->
		<div
			class="hidden items-center border-t border-line px-4 pt-1 sm:px-5 md:flex"
			aria-hidden="true"
		>
			{#if hasAnySubs}
				<span class="w-7 shrink-0"></span>
			{/if}
			<div class={cn('grid min-w-0 flex-1 items-center gap-x-4', rowColumns)}>
				<span></span>
				<div class="relative h-6" bind:clientWidth={trackWidth}>
					{#each ticks as tick, index (index)}
						{#if tick.label}
							<span
								class={cn(
									'absolute top-1 text-caption whitespace-nowrap text-ink-muted',
									tick.align === 'center' && '-translate-x-1/2',
									tick.align === 'right' && '-translate-x-full'
								)}
								style:left="{tick.left}%"
							>
								{tick.label}
							</span>
						{/if}
					{/each}
				</div>
				<span></span>
				<span></span>
			</div>
		</div>
	</div>
</Panel>

<style>
	/* Staged days: hatched, waiting to be committed. */
	.staged {
		background: repeating-linear-gradient(135deg, var(--caution) 0 3px, transparent 3px 6px);
	}
</style>
