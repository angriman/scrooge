<!--
@component
What investing cost each calendar year, newest first: the brokers' commissions, the tax withheld
from what investments paid, debit interest on broker margin loans (when present), all together,
and the tax as a part of what was paid; every year together; and each account, what cost the most
first. Each figure opens its transactions. When the costs could not be loaded, the panel says why
in their place.
-->
<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { resolve } from '$app/paths';
	import { approximate, currencySymbol, money, percent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CostsReport } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import {
		COMMISSIONS,
		type CostFigure,
		costsAnything,
		costsOf,
		hasInterest,
		INTEREST_CHARGED,
		newestFirst,
		parts,
		TAX
	} from './costs.js';

	interface Props {
		/** Null when they could not be loaded: `unavailable` says why. */
		costs: CostsReport | null;
		unavailable?: string;
		/** Whose figures, for the transactions a figure opens. */
		owner: string | null;
	}

	let { costs, unavailable = '', owner }: Props = $props();

	const years = $derived(costs ? newestFirst(costs.years) : []);
	const showInterest = $derived(costs ? hasInterest(costs) : false);
	const unit = $derived(costs ? currencySymbol(costs.currency) : '');
	const href = (what: CostFigure) => `${resolve('/transactions')}?${costsOf(what, owner)}`;
	const exactTitle = (value: string) =>
		t('costs.exactTooltip', { amount: `${money(value, 2)} ${unit}` });
</script>

{#snippet figure(value: string, what: CostFigure)}
	{#if approximate(value) === 0}
		<span class="text-ink-muted">–</span>
	{:else}
		<a
			href={href(what)}
			title={exactTitle(value)}
			class="-my-3 inline-flex min-h-11 min-w-10 items-center justify-end rounded-mark underline decoration-line-strong underline-offset-4 transition-colors hover:text-brand hover:decoration-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:inline sm:min-h-0 sm:min-w-0"
			><Amount {value} places={Math.abs(approximate(value)) < 1 ? 2 : 0} /></a
		>
	{/if}
{/snippet}

{#snippet allYearsBadge()}
	<span
		class="inline-flex shrink-0 items-center rounded-control border border-line bg-sunken px-2 py-0.5 text-caption font-medium whitespace-nowrap text-ink-secondary"
		title={t('costs.allYearsScopeTitle')}
	>
		{t('costs.allYears')}
	</span>
{/snippet}

<Panel
	class="mt-6"
	title={t('costs.title')}
	note={costs ? t('investments.amountsInCurrency', { currency: unit }) : undefined}
	info={costs && costsAnything(costs)
		? t(showInterest ? 'costs.footnoteWithInterest' : 'costs.footnote')
		: undefined}
	infoLabel={t('costs.infoAria')}
	actions={costs ? allYearsBadge : undefined}
>
	{#if !costs}
		<p class="text-body text-ink-secondary" role="status">
			{t('costs.unavailablePrefix', { why: unavailable || t('costs.unavailableDefault') })}
		</p>
	{:else if !costsAnything(costs)}
		<p class="text-body text-ink-secondary">{t('costs.empty')}</p>
	{:else}
		<div class="-mx-1 -my-1 overflow-x-auto px-1 py-1">
			<table class="w-full text-small tabular-nums">
				<thead class="text-caption text-ink-muted">
					<tr>
						<th scope="col" class="w-full pr-2 pb-2 text-left font-normal whitespace-nowrap sm:pr-3"
							>{t('costs.colYear')}</th
						>
						<th
							scope="col"
							class="w-[1%] pb-2 pl-2 text-right font-normal whitespace-nowrap sm:pl-8"
							>{t('costs.colCommissions')}</th
						>
						<th
							scope="col"
							class="w-[1%] pb-2 pl-2 text-right font-normal whitespace-nowrap sm:pl-8"
							>{t('costs.colTaxWithheld')}</th
						>
						{#if showInterest}
							<th
								scope="col"
								class="w-[1%] pb-2 pl-2 text-right font-normal whitespace-nowrap sm:pl-8"
								>{t('costs.colInterest')}</th
							>
						{/if}
						<th
							scope="col"
							class="w-[1%] pb-2 pl-2 text-right font-normal whitespace-nowrap sm:pl-8"
							>{t('overview.total')}</th
						>
						<th
							scope="col"
							class="hidden w-[1%] pb-2 pl-8 text-right font-normal whitespace-nowrap sm:table-cell"
							>{t('costs.colTaxOfWhatPaid')}</th
						>
					</tr>
				</thead>
				<tbody>
					{#each years as year (year.year)}
						<tr class="border-t border-line">
							<th
								scope="row"
								class="py-3 pr-2 text-left font-normal whitespace-nowrap text-ink sm:py-2 sm:pr-3"
							>
								<span class="block">
									{year.year}{#if !year.whole}<span class="ml-1 text-ink-muted"
											>{t('costs.soFar')}</span
										>{/if}
								</span>
								{#if year.tax_share !== null}
									<span class="block text-caption whitespace-nowrap text-ink-muted sm:hidden">
										{t('costs.taxOfGrossInline', { pct: percent(year.tax_share) })}
									</span>
								{/if}
							</th>
							<td class="py-3 pl-2 text-right whitespace-nowrap sm:py-2 sm:pl-8">
								{@render figure(year.commissions, { category: COMMISSIONS, year: year.year })}
							</td>
							<td class="py-3 pl-2 text-right whitespace-nowrap sm:py-2 sm:pl-8">
								{@render figure(year.tax, { category: TAX, year: year.year })}
							</td>
							{#if showInterest}
								<td class="py-3 pl-2 text-right whitespace-nowrap sm:py-2 sm:pl-8">
									{@render figure(year.interest, { category: INTEREST_CHARGED, year: year.year })}
								</td>
							{/if}
							<td
								class="py-3 pl-2 text-right whitespace-nowrap text-ink sm:py-2 sm:pl-8"
								title={exactTitle(year.total)}
							>
								<Amount value={year.total} places={0} />
							</td>
							<td
								class="hidden py-2 pl-8 text-right whitespace-nowrap text-ink-secondary sm:table-cell"
							>
								{year.tax_share === null ? '–' : percent(year.tax_share)}
							</td>
						</tr>
					{/each}
				</tbody>
				{#if years.length > 1}
					<tfoot>
						<tr class="border-t border-line-strong font-medium">
							<th
								scope="row"
								class="py-3 pr-2 text-left whitespace-nowrap text-ink sm:py-2 sm:pr-3"
							>
								<span class="block">{t('costs.allYears')}</span>
								{#if costs.totals.tax_share !== null}
									<span
										class="block text-caption font-normal whitespace-nowrap text-ink-muted sm:hidden"
									>
										{t('costs.taxOfGrossInline', { pct: percent(costs.totals.tax_share) })}
									</span>
								{/if}
							</th>
							<td class="py-3 pl-2 text-right whitespace-nowrap sm:py-2 sm:pl-8"
								>{@render figure(costs.totals.commissions, { category: COMMISSIONS })}</td
							>
							<td class="py-3 pl-2 text-right whitespace-nowrap sm:py-2 sm:pl-8"
								>{@render figure(costs.totals.tax, { category: TAX })}</td
							>
							{#if showInterest}
								<td class="py-3 pl-2 text-right whitespace-nowrap sm:py-2 sm:pl-8"
									>{@render figure(costs.totals.interest, { category: INTEREST_CHARGED })}</td
								>
							{/if}
							<td
								class="py-3 pl-2 text-right whitespace-nowrap text-ink sm:py-2 sm:pl-8"
								title={exactTitle(costs.totals.total)}
							>
								<Amount value={costs.totals.total} places={0} />
							</td>
							<td
								class="hidden py-2 pl-8 text-right whitespace-nowrap text-ink-secondary sm:table-cell"
							>
								{costs.totals.tax_share === null ? '–' : percent(costs.totals.tax_share)}
							</td>
						</tr>
					</tfoot>
				{/if}
			</table>
		</div>

		{#if costs.accounts.length}
			<h3 class="mt-6 mb-1.5 text-small font-medium text-ink">{t('costs.byAccountEveryYear')}</h3>
			<ul>
				{#each costs.accounts as each (`${each.owner}/${each.account}`)}
					{@const acctHasInterest = approximate(each.interest) !== 0}
					{@const acctOnlyInterest =
						acctHasInterest && approximate(each.commissions) === 0 && approximate(each.tax) === 0}
					<li class="border-t border-line first:border-t-0">
						<a
							href={href({
								account: each.account,
								owner: each.owner,
								broker: each.broker,
								hasInterest: acctHasInterest,
								onlyInterest: acctOnlyInterest
							})}
							class="-mx-2 grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-x-3 rounded-control px-2 py-2.5 text-small hover:bg-sunken dark:hover:bg-raised"
						>
							<span class="min-w-0">
								<span class="block truncate text-ink">{each.name}</span>
								<span class="block truncate text-ink-muted">{parts(each, costs.currency)}</span>
							</span>
							<span title={exactTitle(each.total)}>
								<Amount value={each.total} currency={costs.currency} places={0} class="text-ink" />
							</span>
							<ChevronRight class="size-4 shrink-0 text-ink-muted" aria-hidden="true" />
						</a>
					</li>
				{/each}
			</ul>
		{/if}
	{/if}
</Panel>
