<script lang="ts">
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import Download from '@lucide/svelte/icons/download';
	import { goto, invalidate } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { get, post } from '#lib/api.js';
	import { todayIso } from '#lib/format/date.js';
	import { money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import BulkCategoryDialog from '#lib/transactions/BulkCategoryDialog.svelte';
	import CategoryDialog from '#lib/transactions/CategoryDialog.svelte';
	import Context from '#lib/transactions/Context.svelte';
	import ContextPanel from '#lib/transactions/ContextPanel.svelte';
	import Days from '#lib/transactions/Days.svelte';
	import Filters from '#lib/transactions/Filters.svelte';
	import SelectionBar from '#lib/transactions/SelectionBar.svelte';
	import Summary from '#lib/transactions/Summary.svelte';
	import { amountDirection } from '#lib/transactions/categoryDialog.js';
	import {
		formatDetail,
		parseDetail,
		type DetailKind,
		type DetailSide
	} from '#lib/transactions/detail.js';
	import { FIELDS, filtered, periodName } from '#lib/transactions/filter.js';
	import {
		EMPTY_SELECTION,
		pruneSelection,
		selectAllLoaded,
		selectableIds,
		summarizeSelection,
		toggleDaySelection,
		toggleRowSelection,
		type SelectionState
	} from '#lib/transactions/selection.js';
	import type {
		CategoryChangeRequest,
		KnownMerchants,
		Transaction,
		Transactions
	} from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import { detailOf, here, pick, setDetail, withQuery } from '#lib/view.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const listed = $derived(data.listed);
	const context = $derived(data.context);
	const session = $derived(data.session);
	const owner = $derived(page.url.searchParams.get('owner'));
	const importHref = $derived(
		owner ? `${resolve('/import')}?owner=${encodeURIComponent(owner)}` : undefined
	);
	const headerCurrency = $derived(here().searchParams.get('currency') ?? session.currency);
	const people = $derived(session.people.length > 1 && !owner);
	const values = $derived(
		Object.fromEntries(FIELDS.map((name) => [name, page.url.searchParams.get(name) ?? '']))
	);
	const cut = $derived(filtered(page.url));
	const today = todayIso();

	function change(changes: Record<string, string | null>, typing = false) {
		return goto(withQuery(here(), { ...changes, view: null }), { reset: false, replace: typing });
	}

	// The rows after the first page, fetched as they are asked for; key on the filter params only
	// so opening the side panel never resets loaded pagination.
	const PAGE = 100; // as the API sends at once
	const MOST = 500; // the most it sends at once
	const filterKey = $derived(pick(page.url, ['owner', ...FIELDS]).toString());
	let more = $state<Transaction[]>([]);
	let fetching = $state(false);
	let shownFor = '';
	let selection = $state<SelectionState>(EMPTY_SELECTION);
	let selectionMode = $state(false);
	let bulkOpen = $state(false);
	let bulkNotice = $state<string | null>(null);
	let bulkTrigger = $state<HTMLButtonElement | null>(null);
	$effect.pre(() => {
		if (filterKey !== shownFor) {
			shownFor = filterKey;
			more = [];
			selection = EMPTY_SELECTION;
			selectionMode = false;
			bulkOpen = false;
			bulkNotice = null;
		}
	});
	const rows = $derived([...listed.rows, ...more]);
	const selectableOrder = $derived(session.read_only ? [] : selectableIds(rows));
	const hasSelectable = $derived(selectableOrder.length > 0);
	const selectedCount = $derived(session.read_only ? 0 : selection.selected.size);
	const inSelectionMode = $derived(hasSelectable && (selectionMode || selectedCount > 0));
	const selectionSummary = $derived(summarizeSelection(rows, selection.selected));
	const categoriesEditable = $derived(session.rules && !session.read_only);
	const bulkDefaultSide = $derived.by<'expenses' | 'income'>(() => {
		let hasIn = false;
		let hasOut = false;
		for (const row of rows) {
			if (!selection.selected.has(row.id)) continue;
			if (amountDirection(row.amount) === 'in') hasIn = true;
			else hasOut = true;
		}
		return hasIn && !hasOut ? 'income' : 'expenses';
	});

	let unloaded = $state<string | null>(null);

	/** Fetch `limit` rows after the first page and those already shown; an answer for a filter
	 * the reader has since left is dropped. */
	async function fetchMore(limit: number) {
		const asked = filterKey;
		const params = pick(page.url, ['owner', ...FIELDS]);
		params.set('offset', String(listed.rows.length + more.length));
		params.set('limit', String(limit));
		fetching = true;
		unloaded = null;
		try {
			const next = await get<Transactions>(fetch, '/api/transactions', params);
			if (filterKey === asked) more = [...more, ...next.rows];
		} catch {
			unloaded = t('transactions.loadMoreError');
		} finally {
			fetching = false;
		}
	}
	const showMore = () => fetchMore(PAGE);

	// Lifted CategoryDialog state: a single modal dialog for editing any row's category.
	let editingRow = $state<Transaction | null>(null);
	let lastEditTrigger = $state<HTMLElement | null>(null);

	function openEdit(row: Transaction, trigger: HTMLElement) {
		lastEditTrigger = trigger;
		editingRow = row;
	}

	function closeEdit() {
		editingRow = null;
	}

	// SidePanel state for category and merchant details, backed by URL query param `detail`.
	const rawDetail = $derived(detailOf(here(), 'detail'));
	const detail = $derived(parseDetail(rawDetail));
	let detailSide = $state<DetailSide | null>(null);
	let lastDetailTrigger = $state<HTMLElement | null>(null);
	let detailRevision = $state(0);
	let resolvedDetailName = $state<string | null>(null);

	$effect.pre(() => {
		if (!detail) detailSide = null;
	});

	const activeDetail = $derived(
		detail ? formatDetail(detail.kind, resolvedDetailName ?? detail.name) : null
	);

	function openDetail(
		kind: DetailKind,
		name: string,
		trigger?: HTMLElement | null,
		side: DetailSide | null = null
	) {
		if (trigger) lastDetailTrigger = trigger;
		const encoded = formatDetail(kind, name);
		const sameTarget = rawDetail === encoded || activeDetail === encoded;
		if (sameTarget && detailSide === side) {
			detailSide = null;
			void setDetail('detail', null);
			return;
		}
		detailSide = side;
		void setDetail('detail', encoded);
	}

	function closeDetail() {
		detailSide = null;
		void setDetail('detail', null);
	}

	async function refreshTransactions() {
		// A row may now fall out of the filter, which moves every page after it: the rows shown
		// after the first page are fetched again, as many as there were.
		const shown = more.length;
		await invalidate('api:transactions');
		detailRevision += 1;
		more = [];
		if (shown) await fetchMore(Math.min(shown, MOST));
	}

	function recategorizeNotice(action: CategoryChangeRequest['rule_action'], changed: number) {
		if (action === 'update') {
			if (changed === 0) return t('transactions.ruleUpdatedNoticeNone');
			return changed === 1
				? t('transactions.ruleUpdatedNoticeOne')
				: t('transactions.ruleUpdatedNoticeMany', { count: changed });
		}
		if (action === 'add') {
			if (changed === 0) return t('transactions.ruleAddedNoticeNone');
			return changed === 1
				? t('transactions.ruleAddedNoticeOne')
				: t('transactions.ruleAddedNoticeMany', { count: changed });
		}
		return changed > 1 ? t('transactions.bulkUpdatedMany', { count: changed }) : null;
	}

	async function recategorize(row: Transaction, request: CategoryChangeRequest) {
		bulkNotice = null;
		const payload: Record<string, unknown> = {
			owner: row.owner,
			ids: [row.id],
			category: request.category,
			rule_action: request.rule_action,
			apply_matching: request.apply_matching
		};
		if (request.direction !== undefined) payload.direction = request.direction;
		if (request.rule) payload.rule = request.rule;
		const result = await post<{ changed: number }>(
			'/api/transactions/category',
			payload,
			session.token
		);
		await refreshTransactions();
		selection = pruneSelection(selection, rows);
		bulkNotice = recategorizeNotice(request.rule_action, result.changed);
	}

	function toggleRow(id: string, shiftKey: boolean) {
		bulkNotice = null;
		selection = toggleRowSelection(selection, id, selectableOrder, shiftKey);
	}

	function toggleDay(dayRows: Transaction[]) {
		bulkNotice = null;
		selection = toggleDaySelection(selection, dayRows);
	}

	function selectAll() {
		bulkNotice = null;
		selection = selectAllLoaded(rows);
	}

	function clearSelection() {
		selection = EMPTY_SELECTION;
	}

	function toggleMobileSelect() {
		bulkNotice = null;
		if (inSelectionMode) {
			selectionMode = false;
			selection = EMPTY_SELECTION;
			bulkOpen = false;
		} else {
			selectionMode = true;
		}
	}

	async function bulkRecategorize(category: string) {
		const items = selectionSummary.items;
		if (!items.length) return;
		const result = await post<{ changed: number }>(
			'/api/transactions/category',
			{ items, category, remember: false },
			session.token
		);
		selection = EMPTY_SELECTION;
		selectionMode = false;
		await refreshTransactions();
		bulkNotice =
			result.changed === 1
				? t('transactions.bulkUpdatedOne')
				: t('transactions.bulkUpdatedMany', { count: result.changed });
	}

	// The merchants the Merchant chip offers: asked for once per owner and currency, and again
	// only when that failed.
	const merchantLists = new Map<string, Promise<KnownMerchants>>();
	function merchantsShown(): Promise<KnownMerchants> {
		const params = pick(page.url, ['owner', 'currency']);
		const key = params.toString();
		let list = merchantLists.get(key);
		if (!list) {
			list = get<KnownMerchants>(fetch, '/api/transactions/merchants', params);
			list.catch(() => merchantLists.delete(key));
			merchantLists.set(key, list);
		}
		return list;
	}

	const csv = $derived.by(() => {
		const query = pick(page.url, ['owner', ...FIELDS]).toString();
		return `/transactions.csv${query ? `?${query}` : ''}`;
	});
</script>

<svelte:head>
	<title>{t('transactions.pageTitle')}</title>
</svelte:head>

<h1 class="sr-only">{t('transactions.heading')}</h1>

{#if !listed.count && !cut}
	<EmptyState
		level="h2"
		heading={t('transactions.emptyHeading')}
		body={t('transactions.emptyBody')}
		importCta={!session.read_only}
		{importHref}
	/>
{:else}
	{@const clearHref = withQuery(here(), {
		...Object.fromEntries(FIELDS.map((name) => [name, null])),
		view: null
	})}
	<Filters
		{values}
		accounts={listed.choices.accounts}
		accountGroups={listed.choices.account_groups}
		categories={listed.choices.categories}
		kinds={listed.kinds}
		{today}
		merchants={merchantsShown}
		clearHref={cut ? clearHref : null}
		onchange={change}
	/>

	{#if listed.count > 0}
		<div class="mt-4">
			<Summary count={listed.count} totals={listed.totals}>
				{#snippet actions()}
					{#if hasSelectable}
						<Button
							variant={inSelectionMode ? 'primary' : 'secondary'}
							onclick={toggleMobileSelect}
							aria-pressed={inSelectionMode}
							class="md:hidden"
						>
							{t(inSelectionMode ? 'transactions.doneSelecting' : 'transactions.select')}
						</Button>
					{/if}
					<a
						href={csv}
						data-sveltekit-reload
						class="inline-flex h-11 items-center gap-1.5 rounded-control border border-line bg-sunken px-3 text-small text-ink transition-colors motion-reduce:transition-none hover:border-line-strong hover:bg-raised focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8"
					>
						<Download class="size-3.5 text-ink-secondary" aria-hidden="true" />
						{t('transactions.downloadCsv')}
					</a>
				{/snippet}
			</Summary>
		</div>
	{:else}
		<p class="sr-only" aria-live="polite">{t('transactions.countMany', { count: '0' })}</p>
	{/if}

	{#if context}
		<div class="mt-4">
			<Context
				{context}
				merchant={(name) =>
					withQuery(page.url, {
						merchant: name,
						category: null,
						account: null,
						view: null,
						currency: context.currency
					})}
			/>
		</div>
	{/if}

	{#if bulkNotice}
		<Notice tone="gain" icon={CircleCheck} role="status" class="mt-4">{bulkNotice}</Notice>
	{/if}

	{#if !listed.count}
		<section class="mt-4 rounded-panel border border-line bg-panel px-6 py-12 text-center">
			<h2 class="text-title font-medium text-ink">{t('transactions.noMatchHeading')}</h2>
			<p class="mt-1 text-body text-ink-secondary">{t('transactions.noMatchBody')}</p>
			{#if cut}
				<a
					href={clearHref}
					class="mt-4 inline-flex h-11 items-center justify-center rounded-control border border-line bg-sunken px-3.5 text-small font-medium text-ink transition-colors motion-reduce:transition-none hover:border-line-strong hover:bg-raised focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8"
				>
					{t('transactions.clearFilters')}
				</a>
			{/if}
		</section>
	{:else}
		<div class="mt-4">
			<Days
				{rows}
				booking={Boolean(values.booking)}
				{people}
				changeable={!session.read_only}
				thisYear={Number(today.slice(0, 4))}
				{activeDetail}
				selected={selection.selected}
				{inSelectionMode}
				ondetail={openDetail}
				onedit={openEdit}
				ontoggle={toggleRow}
				ontoggleday={toggleDay}
			/>
			{#if rows.length < listed.count}
				<div class="mt-4 flex items-center justify-center gap-3 text-small text-ink-secondary">
					<span
						>{t('transactions.pageOf', {
							shown: money(String(rows.length), 0),
							total: money(String(listed.count), 0)
						})}</span
					>
					<Button variant="secondary" onclick={showMore} disabled={fetching}>
						{t(fetching ? 'transactions.loadingMore' : 'transactions.showMore')}
					</Button>
				</div>
				{#if unloaded}
					<p class="mt-2 text-center text-small text-loss" role="alert">{unloaded}</p>
				{/if}
			{/if}
			{#if !session.read_only}
				<SelectionBar
					{selectedCount}
					selectableCount={selectableOrder.length}
					bind:changeTrigger={bulkTrigger}
					onselectall={selectAll}
					onclear={clearSelection}
					onopen={() => {
						bulkOpen = true;
					}}
				/>
			{/if}
		</div>
	{/if}

	<ContextPanel
		raw={rawDetail}
		{owner}
		{people}
		currency={headerCurrency}
		language={session.language}
		side={detailSide}
		from={values.from || null}
		to={values.to || null}
		rangeLabel={periodName(values.from, values.to, today)}
		revision={detailRevision}
		bind:resolvedName={resolvedDetailName}
		actionHref={(kind, name, ctx) => {
			const changes: Record<string, string | null> =
				kind === 'category'
					? { category: name, merchant: null, account: null, view: null, detail: null }
					: { merchant: name, category: null, account: null, view: null, detail: null };
			if (ctx) {
				if (ctx.dual_side) changes.direction = ctx.earned ? 'in' : 'out';
				else if (kind === 'merchant' && ctx.earned) changes.direction = 'in';
			}
			return withQuery(here(), changes);
		}}
		returnFocus={() => lastDetailTrigger}
		onclose={closeDetail}
		onmerchant={(name, side) => openDetail('merchant', name, null, side)}
		oncategory={(name, side) => openDetail('category', name, null, side)}
	/>

	<CategoryDialog
		row={session.read_only ? null : editingRow}
		leaves={listed.choices.leaves}
		groups={listed.choices.groups}
		rules={session.rules}
		editable={categoriesEditable}
		token={session.token}
		returnFocus={() => lastEditTrigger}
		onclose={closeEdit}
		onsave={recategorize}
		oncategoryadded={() => void invalidate('api:transactions')}
	/>

	<BulkCategoryDialog
		open={!session.read_only && bulkOpen && selectedCount > 0}
		summary={selectionSummary}
		leaves={listed.choices.leaves}
		groups={listed.choices.groups}
		defaultSide={bulkDefaultSide}
		editable={categoriesEditable}
		token={session.token}
		returnFocus={() => bulkTrigger}
		onclose={() => {
			bulkOpen = false;
		}}
		onsave={bulkRecategorize}
		oncategoryadded={() => void invalidate('api:transactions')}
	/>
{/if}
