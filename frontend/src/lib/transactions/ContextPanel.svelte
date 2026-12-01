<!--
@component
Shared category/merchant detail SidePanel: fetches `/api/transactions/context` for the active
URL `detail` target with out-of-order response protection, re-fetches on owner/currency/language/
side/revision changes, and links straight to the matching filtered Transactions view.
-->
<script lang="ts">
	import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import Filter from '@lucide/svelte/icons/filter';
	import { get } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { TransactionsContext } from '#lib/types.js';
	import SidePanel from '#lib/ui/SidePanel.svelte';
	import Context from './Context.svelte';
	import { parseDetail, type DetailKind, type DetailTarget } from './detail.js';

	interface Props {
		/** Raw `detail` URL query parameter (`category:...` or `merchant:...`), or null when closed. */
		raw: string | null;
		/** Active owner filter, or null for the household. */
		owner: string | null;
		/** Currency to display context amounts in. */
		currency: string;
		/** Active UI language; changing it triggers a fresh fetch for translated category names. */
		language: string;
		/** Optional category side (`expenses` or `income`) for dual-side categories. */
		side?: 'expenses' | 'income' | null;
		/** Incrementing counter to force a re-fetch after a mutation (e.g. recategorizing a row). */
		revision?: number;
		/** Builds the filtered transactions URL for the currently shown category or merchant. */
		actionHref: (kind: DetailKind, name: string) => string;
		/** Optional label for the action link; defaults to the Transactions filter copy. */
		actionLabel?: (kind: DetailKind) => string;
		/** Icon for the action button: `filter` on Transactions, `link` on Cash Flow. */
		actionIcon?: 'filter' | 'link';
		/** Element to return focus to when the panel closes. */
		returnFocus?: () => HTMLElement | null | undefined;
		/** Called when the panel closes. */
		onclose: () => void;
		/** Called when clicking a top merchant inside category context to switch the panel to it. */
		onmerchant: (name: string) => void;
		/** Bindable resolved canonical/localized name for keeping row highlights synced across
		 * language switches. */
		resolvedName?: string | null;
	}

	let {
		raw,
		owner,
		currency,
		language,
		side = null,
		revision = 0,
		actionHref,
		actionLabel,
		actionIcon = 'filter',
		returnFocus,
		onclose,
		onmerchant,
		resolvedName = $bindable(null)
	}: Props = $props();

	const detail = $derived(parseDetail(raw));
	const effectiveSide = $derived(detail?.kind === 'category' ? side : null);
	const fetchKey = $derived(raw ? (effectiveSide ? `${raw}|${effectiveSide}` : raw) : null);

	let detailContext = $state<TransactionsContext | null>(null);
	let loadedKey = $state<string | null>(null);
	let detailLoading = $state(false);
	let detailError = $state<string | null>(null);
	let displayedDetail = $state<DetailTarget | null>(null);
	let detailSeq = 0;

	$effect(() => {
		if (!detail) {
			detailSeq += 1;
			detailLoading = false;
			return;
		}
		const target = detail;
		const key = fetchKey;
		const currentOwner = owner;
		const currentCurrency = currency;
		const currentSide = effectiveSide;
		// Re-fetch open panel context when language or data revision changes.
		void language;
		void revision;
		displayedDetail = target;
		detailError = null;
		detailLoading = true;
		const seq = ++detailSeq;
		const params = new URLSearchParams();
		if (currentOwner) params.set('owner', currentOwner);
		params.set('currency', currentCurrency);
		params.set(target.kind, target.name);
		if (target.kind === 'category' && currentSide) params.set('side', currentSide);
		get<TransactionsContext>(fetch, '/api/transactions/context', params)
			.then((sent) => {
				if (seq !== detailSeq) return;
				detailContext = sent;
				loadedKey = key;
				detailLoading = false;
			})
			.catch((error) => {
				if (seq !== detailSeq) return;
				detailContext = null;
				loadedKey = null;
				detailError = error instanceof Error ? error.message : t('transactions.detailLoadError');
				detailLoading = false;
			});
	});

	const panelDetail = $derived(detail ?? displayedDetail);
	const panelContextMatches = $derived(
		Boolean(
			detailContext &&
			panelDetail &&
			detailContext.kind === panelDetail.kind &&
			(detail === null || loadedKey === fetchKey)
		)
	);
	const panelContext = $derived(panelContextMatches ? detailContext : null);
	const panelTitle = $derived(panelContext?.name ?? panelDetail?.name ?? '');
	const panelDescription = $derived.by(() => {
		if (!panelDetail) return undefined;
		const kindLabel =
			panelDetail.kind === 'category'
				? t('transactions.kindCategory')
				: t('transactions.kindMerchant');
		return `${kindLabel}, ${t('transactions.lastTwoYears')}`;
	});
	const href = $derived(
		panelDetail && panelTitle ? actionHref(panelDetail.kind, panelTitle) : null
	);
	const label = $derived.by(() => {
		if (!panelDetail) return '';
		if (actionLabel) return actionLabel(panelDetail.kind);
		return t(
			panelDetail.kind === 'category'
				? 'transactions.filterByCategory'
				: 'transactions.filterByMerchant'
		);
	});

	$effect(() => {
		resolvedName = detail ? (panelContext?.name ?? detail.name) : null;
	});
</script>

<SidePanel
	open={Boolean(detail)}
	title={panelTitle}
	description={panelDescription}
	subject={fetchKey}
	{onclose}
	{returnFocus}
>
	{#if href && panelDetail}
		<div class="mb-4">
			<a
				{href}
				class="inline-flex h-11 items-center gap-1.5 rounded-control border border-line bg-raised px-3 text-small text-ink hover:border-line-strong sm:h-8"
			>
				{#if actionIcon === 'link'}
					<ArrowUpRight class="size-3.5 text-ink-secondary" aria-hidden="true" />
				{:else}
					<Filter class="size-3.5 text-ink-secondary" aria-hidden="true" />
				{/if}
				{label}
			</a>
		</div>
	{/if}

	{#if detailLoading && !panelContext}
		<p class="text-small text-ink-secondary">{t('transactions.detailLoading')}</p>
	{:else if detailError}
		<p class="flex items-start gap-2 text-small text-loss" role="alert">
			<CircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
			{detailError}
		</p>
	{:else if panelContext}
		<div class={detailLoading ? 'opacity-60 transition-opacity' : undefined}>
			<Context context={panelContext} embedded {onmerchant} />
		</div>
	{/if}
</SidePanel>
