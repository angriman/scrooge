<!--
@component
Step 3 of `/welcome`: explain offline-by-default market pricing, offer an explicit one-click
Yahoo Finance fetch (`POST /api/prices`), summarize what's ready, and finish onboarding.
-->
<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
	import { day } from '#lib/format/date.js';
	import { getLanguage, t } from '#lib/i18n/index.svelte.js';
	import { fetchLatestPrices, priceFetchFeedback, type PriceFeedback } from '#lib/prices.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import type {
		Session,
		SettingsCategories,
		SettingsCurrencies,
		SettingsPeople
	} from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';

	interface Props {
		session: Session;
		currencies: SettingsCurrencies;
		people: SettingsPeople;
		categories: SettingsCategories;
		committedCount: number;
		manualAdded: boolean;
		finishing: boolean;
		finishError: string | null;
		onback: () => void;
		onpricesfetched: () => Promise<void>;
		onfinish: () => void | Promise<void>;
	}

	let {
		session,
		currencies,
		people,
		categories,
		committedCount,
		manualAdded,
		finishing,
		finishError,
		onback,
		onpricesfetched,
		onfinish
	}: Props = $props();

	let fetching = $state(false);
	let feedback = $state<PriceFeedback | null>(null);
	let fetchedNow = $state(false);

	const canFetch = $derived(session.prices && !session.read_only);
	const modeLabel = $derived(
		categories.unmatched !== null ? t('welcome.modeNetWorthTitle') : t('welcome.modeExpensesTitle')
	);
	const peopleSummary = $derived.by(() => {
		const count = people.people.length;
		if (count === 1) return t('welcome.readyPeopleOne', { name: people.people[0].name });
		if (count > 1) return t('welcome.readyPeopleMany', { count });
		return null;
	});
	const dataSummary = $derived.by(() => {
		if (committedCount > 0) {
			return committedCount === 1
				? t('welcome.dataReadyOne')
				: t('welcome.dataReadyMany', { count: committedCount });
		}
		if (manualAdded) return t('welcome.dataReadyManual');
		if (session.has_data) return t('welcome.readyDataPresent');
		return t('welcome.readyDataEmpty');
	});
	const pricesSummary = $derived.by(() => {
		if (fetchedNow) return t('welcome.readyPricesFetched');
		const latest = session.price_freshness?.latest_price_date;
		if (latest) return t('welcome.readyPricesStored', { date: day(latest, getLanguage()) });
		return t('welcome.readyPricesEmpty');
	});

	async function handleFetchPrices() {
		if (fetching || !canFetch) return;
		fetching = true;
		try {
			const result = await fetchLatestPrices(session.token);
			feedback = priceFetchFeedback(result);
			if (result.ok) {
				fetchedNow = true;
				await onpricesfetched();
			}
		} finally {
			fetching = false;
		}
	}
</script>

<div class="flex flex-col gap-5">
	<Panel title={t('welcome.pricesTitle')} note={t('welcome.pricesNote')}>
		{#if canFetch}
			<div class="flex flex-wrap items-center gap-3">
				<Button variant="primary" aria-busy={fetching || undefined} onclick={handleFetchPrices}>
					<RefreshCw
						class={cn('size-4', fetching && 'animate-spin motion-reduce:animate-none')}
						aria-hidden="true"
					/>
					{fetching ? t('welcome.fetchingPrices') : t('welcome.fetchPricesButton')}
				</Button>
			</div>

			{#if feedback}
				<Notice
					tone={feedback.tone}
					icon={feedback.tone === 'gain'
						? CircleCheck
						: feedback.tone === 'caution'
							? TriangleAlert
							: CircleAlert}
					role={feedback.tone === 'loss' ? 'alert' : 'status'}
					class="mt-4"
				>
					<div class="min-w-0">
						<p class="text-body [overflow-wrap:anywhere]">{feedback.message}</p>
						{#if feedback.details?.length}
							<ul class="mt-2 list-disc space-y-1 pl-4 text-small">
								{#each feedback.details as detail, idx (`${idx}:${detail}`)}
									<li class="[overflow-wrap:anywhere]">{detail}</li>
								{/each}
							</ul>
						{/if}
					</div>
				</Notice>
			{/if}
		{:else}
			<p class="text-small text-ink-secondary">
				{session.read_only ? t('welcome.pricesReadOnly') : t('welcome.pricesUnavailable')}
			</p>
		{/if}
	</Panel>

	<Panel title={t('welcome.readyTitle')}>
		<SettingsList>
			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('welcome.readySetupLabel')}</p>
				<p class="mt-0.5 text-small text-ink-secondary">
					{t('welcome.readySetupValue', {
						currency: currencies.currency,
						mode: modeLabel
					})}{#if peopleSummary}{' · '}{peopleSummary}{/if}
				</p>
			</SettingsRow>

			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('welcome.readyDataLabel')}</p>
				<p class="mt-0.5 text-small text-ink-secondary">{dataSummary}</p>
			</SettingsRow>

			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('welcome.readyPricesLabel')}</p>
				<p class="mt-0.5 text-small text-ink-secondary tabular-nums">{pricesSummary}</p>
			</SettingsRow>
		</SettingsList>
	</Panel>

	{#if finishError}
		<Notice tone="loss" icon={CircleAlert} role="alert">{finishError}</Notice>
	{/if}

	<div class="flex flex-wrap items-center justify-between gap-3 pt-1">
		<Button variant="secondary" onclick={onback}>
			<ArrowLeft class="size-4" aria-hidden="true" />
			{t('welcome.back')}
		</Button>
		<div class="flex flex-wrap items-center gap-2">
			{#if canFetch && !fetchedNow}
				<Button variant="ghost" aria-busy={finishing || undefined} onclick={onfinish}>
					{t('welcome.skipForNow')}
				</Button>
			{/if}
			<Button variant="primary" aria-busy={finishing || undefined} onclick={onfinish}>
				{finishing ? t('welcome.finishing') : t('welcome.goToOverview')}
				<ArrowRight class="size-4" aria-hidden="true" />
			</Button>
		</div>
	</div>
</div>
