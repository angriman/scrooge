<!--
@component
Per-account investment performance breakdown: each broker or stock plan (combining multi-currency
sub-accounts of one broker) with current value, net flows, gain, TWR, and MWR over the active range.
-->
<script lang="ts">
	import { signed, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Day, MeasuredAccount } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { described, direction } from './performance.js';

	interface Props {
		accounts: readonly MeasuredAccount[];
		currency: string;
		/** Whether both people's accounts are listed: each is then named with its owner. */
		people: boolean;
		/** The day the whole portfolio's TWR counts from, to omit redundant per-account notes. */
		since: Day | null;
	}

	let { accounts, currency, people, since }: Props = $props();

	const tone = (value: string | null) =>
		({ up: 'text-gain', down: 'text-loss', flat: 'text-ink-secondary' })[direction(value, 1)];
</script>

{#if accounts.length > 0}
	<Panel
		id="accounts-title"
		class="mt-6"
		title={accounts.length === 1
			? t('accounts.countOne')
			: t('accounts.countMany', { count: accounts.length })}
		info={t('investments.brokersSubtitle')}
	>
		<div
			class="hidden grid-cols-[minmax(0,1fr)_8rem_7rem_7rem_6rem_6rem] gap-x-4 px-1 pb-2 text-caption text-ink-muted sm:grid"
			aria-hidden="true"
		>
			<span>{t('investments.colAccount')}</span>
			<span class="text-right">{t('investments.now')}</span>
			<span class="text-right">{t('investments.putIn')}</span>
			<span class="text-right">{t('overview.gain')}</span>
			<span class="text-right">{t('investments.colTwr')}</span>
			<span class="text-right">{t('investments.colMwr')}</span>
		</div>
		<ul>
			{#each accounts as row (`${row.owner}|${row.name}`)}
				{@const about = described(row, people, since)}
				<li
					class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 border-t border-line px-1 py-3 sm:grid-cols-[minmax(0,1fr)_8rem_7rem_7rem_6rem_6rem]"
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
						<span class={cn('block font-medium tabular-nums', tone(row.twr))}>
							{row.twr === null ? '–' : signedPercent(row.twr)}
						</span>
						<Amount value={row.end} {currency} places={0} class="text-small text-ink-secondary" />
					</span>
					<span class="hidden text-right sm:block">
						<Amount value={row.end} {currency} places={0} />
					</span>
					<span class="hidden text-right text-ink-secondary sm:block">
						{signed(row.net_flows, 0)}
					</span>
					<span class={cn('hidden text-right tabular-nums sm:block', tone(row.gain))}>
						{signed(row.gain, 0)}
					</span>
					<span class={cn('hidden text-right tabular-nums sm:block', tone(row.twr))}>
						{row.twr === null ? '–' : signedPercent(row.twr)}
					</span>
					<span class="hidden text-right text-ink-secondary tabular-nums sm:block">
						{row.mwr === null ? '–' : signedPercent(row.mwr)}
					</span>
				</li>
			{/each}
		</ul>
	</Panel>
{/if}
