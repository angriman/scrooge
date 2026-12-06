<!--
@component
Shared category/merchant detail SidePanel: fetches `/api/transactions/context` for the active
URL `detail` target (optionally range-scoped via `from`/`to`) with out-of-order response
protection, multi-level breadcrumb drill (`Category -> Subcategory -> Merchant`), Largest | Latest
sorting without focus loss, and a direct link to the matching filtered Transactions view.
-->
<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import Filter from '@lucide/svelte/icons/filter';
	import { untrack } from 'svelte';
	import { get } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { ContextSort, TransactionsContext } from '#lib/types.js';
	import SidePanel from '#lib/ui/SidePanel.svelte';
	import Context from './Context.svelte';
	import { formatContextSpan } from './context.js';
	import {
		drillDown,
		EMPTY_DRILL,
		parseDetail,
		popDrill,
		syncDrillState,
		type DetailKind,
		type DetailSide,
		type DetailTarget,
		type DrillState
	} from './detail.js';

	interface Props {
		/** Raw `detail` URL query parameter (`category:...` or `merchant:...`), or null when closed. */
		raw: string | null;
		/** Active owner filter, or null for the household. */
		owner: string | null;
		/** Whether multiple owners are shown together (append owner to transaction metadata). */
		people?: boolean;
		/** Currency to display context amounts in. */
		currency: string;
		/** Active UI language; changing it triggers a fresh fetch for translated category names. */
		language: string;
		/** Optional side (`expenses` or `income`) for dual-side categories or merchants. */
		side?: DetailSide | null;
		/** Optional range start (`YYYY-MM-DD`, `YYYY-MM`, or `YYYY`) to scope period data. */
		from?: string | null;
		/** Optional range end (`YYYY-MM-DD`, `YYYY-MM`, or `YYYY`) to scope period data. */
		to?: string | null;
		/** Human-readable label for the active period when range-scoped. */
		rangeLabel?: string | null;
		/** Incrementing counter to force a re-fetch after a mutation (e.g. recategorizing a row). */
		revision?: number;
		/** Builds the filtered transactions URL for the currently shown category or merchant. */
		actionHref: (kind: DetailKind, name: string, context: TransactionsContext | null) => string;
		/** Optional label for the action link; defaults to the Transactions filter copy. */
		actionLabel?: (kind: DetailKind) => string;
		/** Icon for the action button: `filter` on Transactions, `link` on Cash Flow. */
		actionIcon?: 'filter' | 'link';
		/** Element to return focus to when the panel closes. */
		returnFocus?: () => HTMLElement | SVGElement | null | undefined;
		/** Called when the panel closes. */
		onclose: () => void;
		/** Called when clicking a top merchant inside category context to switch the panel to it. */
		onmerchant: (name: string, side: DetailSide | null) => void;
		/** Called when clicking a subcategory or the back link to switch the panel to a category. */
		oncategory?: (name: string, side: DetailSide | null) => void;
		/** Bindable resolved canonical/localized name for keeping row highlights synced across
		 * language switches. */
		resolvedName?: string | null;
	}

	let {
		raw,
		owner,
		people = false,
		currency,
		language,
		side = null,
		from = null,
		to = null,
		rangeLabel = null,
		revision = 0,
		actionHref,
		actionLabel,
		actionIcon = 'filter',
		returnFocus,
		onclose,
		onmerchant,
		oncategory,
		resolvedName = $bindable(null)
	}: Props = $props();

	const detail = $derived(parseDetail(raw));
	const isScoped = $derived(Boolean(from || to));
	let drill = $state<DrillState>(EMPTY_DRILL);

	$effect.pre(() => {
		const next = syncDrillState(
			untrack(() => drill),
			raw,
			side
		);
		if (next !== untrack(() => drill)) drill = next;
	});

	const effectiveSide = $derived(
		detail ? (side ?? (raw === drill.targetRaw ? drill.targetSide : null) ?? null) : null
	);
	// Subject key intentionally excludes `sort` so toggling Largest | Latest never resets panel
	// scroll or steals focus from the segmented control.
	const fetchKey = $derived(
		raw ? [raw, effectiveSide ?? '', from ?? '', to ?? ''].join('|') : null
	);

	let sort = $state<ContextSort>('latest');
	let lastSortKey = $state<string | null>(null);
	$effect.pre(() => {
		const key = fetchKey;
		const scoped = isScoped;
		if (key !== untrack(() => lastSortKey)) {
			lastSortKey = key;
			sort = scoped ? 'largest' : 'latest';
		}
	});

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
		const currentFrom = from;
		const currentTo = to;
		const currentSort = sort;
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
		if (currentSide) params.set('side', currentSide);
		if (currentFrom) params.set('from', currentFrom);
		if (currentTo) params.set('to', currentTo);
		if (currentFrom || currentTo) params.set('sort', currentSort);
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
	const panelKindLabel = $derived(
		panelDetail
			? t(
					panelDetail.kind === 'category'
						? 'transactions.kindCategory'
						: 'transactions.kindMerchant'
				)
			: ''
	);
	const panelPeriodMeta = $derived.by(() => {
		if (!isScoped) return t('transactions.lastTwoYears');
		if (rangeLabel) return rangeLabel;
		if (panelContext?.range_first && panelContext?.range_last) {
			return formatContextSpan(panelContext.range_first, panelContext.range_last);
		}
		return t('transactions.lastTwoYears');
	});
	const href = $derived(
		panelDetail && panelTitle ? actionHref(panelDetail.kind, panelTitle, panelContext) : null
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
	const backOrigin = $derived(drill.trail.at(-1) ?? null);

	function activeSide(): DetailSide | null {
		return effectiveSide ?? (panelContext ? (panelContext.earned ? 'income' : 'expenses') : null);
	}

	function handleMerchant(name: string) {
		const nextSide = activeSide();
		if (raw && panelDetail?.kind === 'category' && panelTitle) {
			drill = drillDown(
				drill,
				{ raw, name: panelTitle, side: nextSide },
				'merchant',
				name,
				nextSide
			);
		}
		onmerchant(name, nextSide);
	}

	function handleCategory(name: string) {
		if (!oncategory) return;
		const nextSide = activeSide();
		if (raw && panelDetail?.kind === 'category' && panelTitle) {
			drill = drillDown(
				drill,
				{ raw, name: panelTitle, side: nextSide },
				'category',
				name,
				nextSide
			);
		}
		oncategory(name, nextSide);
	}

	function handleBack() {
		if (!oncategory) return;
		const { origin, next } = popDrill(drill, raw);
		if (!origin) return;
		drill = next;
		oncategory(origin.name, origin.side);
	}

	$effect(() => {
		resolvedName = detail ? (panelContext?.name ?? detail.name) : null;
	});
</script>

<SidePanel open={Boolean(detail)} title={panelTitle} subject={fetchKey} {onclose} {returnFocus}>
	{#snippet meta()}
		{#if panelDetail}
			<span class="flex flex-wrap items-center gap-1.5">
				<span class="text-ink-secondary">{panelKindLabel}</span>
				<span aria-hidden="true">·</span>
				<span>{panelPeriodMeta}</span>
			</span>
		{/if}
	{/snippet}

	{#if backOrigin && oncategory}
		<div class="mb-2">
			<button
				type="button"
				onclick={handleBack}
				class="-ml-1.5 inline-flex min-h-11 max-w-full items-center gap-1.5 rounded-control px-1.5 text-small text-ink-secondary transition-colors hover:bg-sunken hover:text-ink focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:min-h-0 sm:py-1 dark:hover:bg-raised"
			>
				<ArrowLeft class="size-3.5 shrink-0" aria-hidden="true" />
				<span class="truncate">
					{t('transactions.backToCategory', { category: backOrigin.name })}
				</span>
			</button>
		</div>
	{/if}

	{#if href && panelDetail}
		<div class="mb-4">
			<a
				{href}
				class="inline-flex min-h-11 max-w-full items-center gap-1.5 rounded-control border border-line bg-sunken px-3 py-2 text-small text-ink transition-colors hover:border-line-strong hover:bg-raised focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none motion-reduce:transition-none sm:h-8 sm:min-h-0 sm:py-0"
			>
				{#if actionIcon === 'link'}
					<ArrowUpRight class="size-3.5 shrink-0 text-ink-secondary" aria-hidden="true" />
				{:else}
					<Filter class="size-3.5 shrink-0 text-ink-secondary" aria-hidden="true" />
				{/if}
				<span>{label}</span>
			</a>
		</div>
	{/if}

	{#if detailLoading && !panelContext}
		<p class="text-small text-ink-secondary" aria-busy="true">{t('transactions.detailLoading')}</p>
	{:else if detailError}
		<p class="flex items-start gap-2 text-small text-loss" role="alert">
			<CircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
			{detailError}
		</p>
	{:else if panelContext}
		<div
			class={detailLoading
				? 'opacity-60 transition-opacity motion-reduce:transition-none'
				: undefined}
			aria-busy={detailLoading || undefined}
		>
			<Context
				context={panelContext}
				embedded
				{people}
				transactionsHref={href}
				{rangeLabel}
				{sort}
				onsort={isScoped ? (next) => (sort = next) : undefined}
				onmerchant={handleMerchant}
				oncategory={oncategory ? handleCategory : undefined}
			/>
		</div>
	{/if}
</SidePanel>
