<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import Info from '@lucide/svelte/icons/info';
	import { untrack } from 'svelte';
	import { invalidate } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { post } from '#lib/api.js';
	import CompareChart from '#lib/cashflow/CompareChart.svelte';
	import CompareControls from '#lib/cashflow/CompareControls.svelte';
	import CompareMatrix from '#lib/cashflow/CompareMatrix.svelte';
	import CompareSummary from '#lib/cashflow/CompareSummary.svelte';
	import {
		compareCsv,
		compareYearContextLabel,
		hasUnequalPairMonths,
		parseCompareYearParam,
		resolveCashflowView,
		resolveCompareSort,
		resolveCompareUnit,
		resolveFocusBaseline,
		yearColorMap,
		type CompareSpendingSort,
		type CompareUnit
	} from '#lib/cashflow/compare.js';
	import Flow from '#lib/cashflow/Flow.svelte';
	import { flowRangeSlug } from '#lib/cashflow/flowExport.js';
	import Income from '#lib/cashflow/Income.svelte';
	import Lead from '#lib/cashflow/Lead.svelte';
	import OverTime from '#lib/cashflow/OverTime.svelte';
	import {
		customSubRangeLabel,
		periodContextLabel,
		periodDateBounds,
		periodFocusQuery,
		resolveCustomReturnTarget,
		type PeriodBounds,
		type RememberedRange
	} from '#lib/cashflow/overTime.js';
	import Recurring from '#lib/cashflow/Recurring.svelte';
	import Spending from '#lib/cashflow/Spending.svelte';
	import Table from '#lib/cashflow/Table.svelte';
	import WhoPaid from '#lib/cashflow/WhoPaid.svelte';
	import { leadRangeLabel, partColors, rangeName } from '#lib/cashflow/names.js';
	import { anyRecurring, merchantRecurrences } from '#lib/cashflow/recurring.js';
	import { cashflowCsv } from '#lib/cashflow/table.js';
	import { downloadCsv } from '#lib/format/csv.js';
	import { todayIso } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import ContextPanel from '#lib/transactions/ContextPanel.svelte';
	import {
		formatDetail,
		parseDetail,
		type DetailKind,
		type DetailSide
	} from '#lib/transactions/detail.js';
	import type { CashFlowPeriod } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import RangePicker from '#lib/ui/RangePicker.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import TableButton from '#lib/ui/TableButton.svelte';
	import TableDialog from '#lib/ui/TableDialog.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		applyCustomRange,
		choose,
		chosen as presetOf,
		isCustomRangeActive,
		splitOfferedRanges
	} from '#lib/period.js';
	import { detailOf, here, isTableOpen, oneOf, setDetail, setTableOpen, show } from '#lib/view.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const view = $derived(resolveCashflowView(page.url.searchParams.get('view')));
	const viewOptions = $derived([
		{ value: 'overview' as const, label: t('cashflow.viewOverview') },
		{ value: 'compare' as const, label: t('cashflow.viewCompare') }
	]);
	const pageTitle = $derived(
		view === 'compare' ? t('cashflow.pageTitleCompare') : t('cashflow.pageTitle')
	);

	const flow = $derived(data.flow);
	const report = $derived(flow?.report ?? null);
	const compareData = $derived(data.compare);
	const compareReport = $derived(compareData?.compare ?? null);
	const colors = $derived(partColors(report?.parts ?? []));
	const owner = $derived(page.url.searchParams.get('owner'));
	const importHref = $derived(
		owner ? `${resolve('/import')}?owner=${encodeURIComponent(owner)}` : undefined
	);
	const detailCurrency = $derived(
		(view === 'compare' ? compareReport?.currency : report?.currency) ??
			here().searchParams.get('currency') ??
			data.session.currency
	);
	const recurrences = $derived(data.recurring ? merchantRecurrences(data.recurring) : new Map());

	// Compare view controls state, persisted in shallow URL params so reloads and Back navigation
	// preserve the chosen unit, year pair, spending sort, and open detail year.
	const compareUnit = $derived<CompareUnit>(resolveCompareUnit(here().searchParams.get('unit')));
	const compareSort = $derived<CompareSpendingSort>(
		resolveCompareSort(here().searchParams.get('sort'))
	);
	const urlFocusYear = $derived(parseCompareYearParam(here().searchParams.get('focus')));
	const urlBaselineYear = $derived(parseCompareYearParam(here().searchParams.get('baseline')));

	const compareYearNumbers = $derived(compareReport?.years.map((y) => y.year) ?? []);
	const defaultComparePair = $derived(resolveFocusBaseline(compareYearNumbers));
	const comparePair = $derived(
		resolveFocusBaseline(compareYearNumbers, urlFocusYear, urlBaselineYear)
	);
	const compareYearColors = $derived(
		yearColorMap(compareYearNumbers, comparePair.focus, comparePair.baseline)
	);
	const compareFocusYear = $derived(
		compareReport?.years.find((y) => y.year === comparePair.focus) ?? null
	);
	const compareBaselineYear = $derived(
		compareReport?.years.find((y) => y.year === comparePair.baseline) ?? null
	);
	const unequalCompareMonths = $derived(
		compareReport
			? hasUnequalPairMonths(
					compareReport.align,
					compareUnit,
					compareFocusYear,
					compareBaselineYear
				)
			: false
	);

	function setCompareUnit(next: CompareUnit) {
		void show(here(), { unit: next === 'total' ? null : next }, { shallow: true, replace: true });
	}

	function setComparePair(nextFocus: number, nextBaseline: number) {
		const isDefault =
			nextFocus === defaultComparePair.focus && nextBaseline === defaultComparePair.baseline;
		void show(
			here(),
			{
				focus: isDefault ? null : String(nextFocus),
				baseline: isDefault ? null : String(nextBaseline)
			},
			{ shallow: true, replace: true }
		);
	}

	function setCompareSort(next: CompareSpendingSort) {
		void show(here(), { sort: next === 'largest' ? null : next }, { shallow: true, replace: true });
	}

	// SidePanel state for category and merchant details, backed by URL query params (`detail`, plus
	// `year` and `side` in Compare mode). Declare `returnTarget` before `$effect.pre` so direct
	// navigation to `?view=compare` never hits a temporal dead zone.
	const rawDetail = $derived(detailOf(here(), 'detail'));
	const detail = $derived(parseDetail(rawDetail));
	const urlDetailYear = $derived(parseCompareYearParam(here().searchParams.get('year')));
	const urlDetailSide = $derived<DetailSide | null>(
		here().searchParams.get('side') === 'income'
			? 'income'
			: here().searchParams.get('side') === 'expenses'
				? 'expenses'
				: null
	);
	let detailSide = $state<DetailSide | null>(null);
	let detailYear = $state<number | null>(null);
	let detailPeriod = $state<{ name: string; first: string; last: string } | null>(null);
	let returnTarget = $state<RememberedRange | null>(null);
	let lastDetailTrigger = $state<HTMLElement | SVGElement | null>(null);
	let resolvedDetailName = $state<string | null>(null);

	$effect.pre(() => {
		if (!detail) {
			detailSide = null;
			detailYear = null;
			detailPeriod = null;
		}
	});

	$effect.pre(() => {
		if (view !== 'overview') {
			detailPeriod = null;
			returnTarget = null;
		}
	});

	const activeDetailName = $derived(resolvedDetailName ?? detail?.name ?? null);
	const effectiveCompareSide = $derived<DetailSide | null>(urlDetailSide ?? detailSide);
	const selectedFlowCategory = $derived(
		detailPeriod === null && detail?.kind === 'category' && activeDetailName
			? { category: activeDetailName, side: detailSide }
			: null
	);
	const selectedIncome = $derived(
		detailPeriod === null && detail?.kind === 'category' && detailSide !== 'expenses'
			? activeDetailName
			: null
	);
	const selectedSpendingCategory = $derived(
		detailPeriod === null && detail?.kind === 'category' && detailSide !== 'income'
			? activeDetailName
			: null
	);
	const selectedMerchant = $derived(
		detailPeriod === null && detail?.kind === 'merchant' ? activeDetailName : null
	);
	const selectedOverTimeCategory = $derived(
		detailPeriod !== null &&
			detail?.kind === 'category' &&
			detailSide !== 'income' &&
			activeDetailName
			? { category: activeDetailName, period: detailPeriod.name }
			: null
	);

	const activeCompareYear = $derived.by(() => {
		if (!compareReport?.years.length) return null;
		const wanted = urlDetailYear ?? detailYear ?? comparePair.focus;
		return (
			compareReport.years.find((y) => y.year === wanted) ??
			compareReport.years[compareReport.years.length - 1]
		);
	});
	const selectedCompareCell = $derived(
		detail?.kind === 'category' && activeDetailName && activeCompareYear
			? { name: activeDetailName, year: activeCompareYear.year, side: effectiveCompareSide }
			: null
	);

	function openDetail(
		kind: DetailKind,
		name: string,
		trigger?: HTMLElement | SVGElement | null,
		side: DetailSide | null = null
	) {
		if (trigger) lastDetailTrigger = trigger;
		const encoded = formatDetail(kind, name);
		const sameTarget =
			rawDetail === encoded || (detail?.kind === kind && activeDetailName === name);
		if (sameTarget && detailSide === side && detailPeriod === null) {
			detailSide = null;
			void setDetail('detail', null);
			return;
		}
		detailPeriod = null;
		detailSide = side;
		void setDetail('detail', encoded);
	}

	function openPeriodDetail(category: string, period: CashFlowPeriod, trigger: HTMLElement) {
		lastDetailTrigger = trigger;
		const bounds = periodDateBounds(period, activeRange);
		const encoded = formatDetail('category', category);
		const sameTarget =
			rawDetail === encoded || (detail?.kind === 'category' && activeDetailName === category);
		if (
			sameTarget &&
			detailSide === 'expenses' &&
			detailPeriod?.name === period.name &&
			detailPeriod.first === bounds.first &&
			detailPeriod.last === bounds.last
		) {
			detailSide = null;
			detailPeriod = null;
			void setDetail('detail', null);
			return;
		}
		detailPeriod = { name: period.name, first: bounds.first, last: bounds.last };
		detailSide = 'expenses';
		void setDetail('detail', encoded);
	}

	function drillDetail(kind: DetailKind, name: string, side: DetailSide | null = null) {
		const encoded = formatDetail(kind, name);
		detailSide = side;
		void setDetail('detail', encoded);
	}

	function openCompareDetail(
		kind: DetailKind,
		name: string,
		year: number,
		side: DetailSide | null,
		trigger?: HTMLElement | null
	) {
		if (trigger) lastDetailTrigger = trigger;
		const encoded = formatDetail(kind, name);
		const sameTarget =
			rawDetail === encoded || (detail?.kind === kind && activeDetailName === name);
		const currentYear = activeCompareYear?.year ?? detailYear;
		if (sameTarget && effectiveCompareSide === side && currentYear === year) {
			detailSide = null;
			detailYear = null;
			void show(here(), { detail: null, year: null, side: null }, { shallow: true });
			return;
		}
		const replace = rawDetail !== null;
		detailSide = side;
		detailYear = year;
		void show(
			here(),
			{ detail: encoded, year: String(year), side: side ?? null },
			{ shallow: true, replace }
		);
	}

	function closeDetail() {
		detailSide = null;
		detailYear = null;
		detailPeriod = null;
		if (view === 'compare') {
			void show(here(), { detail: null, year: null, side: null }, { shallow: true });
			return;
		}
		void setDetail('detail', null);
	}

	// Overview range controls.
	const chosen = $derived(flow ? presetOf(flow.ranges, page.url, 'ytd') : 'ytd');
	const isCustom = $derived(flow ? isCustomRangeActive(flow.ranges, page.url, 'ytd') : false);
	const byOptions = $derived([
		{ value: 'month' as const, label: t('cashflow.byMonth') },
		{ value: 'quarter' as const, label: t('cashflow.byQuarter') },
		{ value: 'year' as const, label: t('cashflow.byYear') }
	]);
	const by = $derived(oneOf(page.url, 'by', ['month', 'quarter', 'year'], 'month'));
	const byLabel = $derived(byOptions.find((option) => option.value === by)?.label ?? by);
	const tableOpen = $derived(isTableOpen(here()));
	let tableButton = $state<HTMLButtonElement | null>(null);

	const activeRange = $derived({
		first: flow?.first ?? null,
		last: flow?.last ?? null,
		through: report?.through ?? null
	});
	let previousChosen = $state<string | null>(null);
	$effect.pre(() => {
		const current = chosen;
		const prev = untrack(() => previousChosen);
		if (prev !== null && current !== '' && current !== prev) {
			returnTarget = null;
		}
		previousChosen = current;
	});
	const customRangeText = $derived(
		view === 'overview' && flow && isCustom
			? customSubRangeLabel(flow.first, flow.last, report?.through ?? null)
			: null
	);
	const customReturn = $derived(
		view === 'overview' && flow && isCustom && returnTarget !== null
			? resolveCustomReturnTarget(
					flow.ranges,
					returnTarget,
					flow.first,
					flow.last ?? report?.through ?? null
				)
			: null
	);

	function focusPeriod(period: CashFlowPeriod) {
		if (chosen !== '') {
			returnTarget = { key: chosen, by };
		}
		detailPeriod = null;
		const changes = periodFocusQuery(period, activeRange);
		if (here().searchParams.get('view') === 'table') {
			changes.view = null;
		}
		void show(here(), changes);
	}

	const transactions = (
		changes: Record<string, string>,
		bounds?: { first: string | null; last: string | null }
	) => {
		const query = new URLSearchParams();
		for (const name of ['owner', 'currency']) {
			const value = page.url.searchParams.get(name);
			if (value) query.set(name, value);
		}
		const first = bounds ? bounds.first : (flow?.first ?? null);
		const last = bounds ? bounds.last : (flow?.last ?? null);
		if (first) query.set('from', first);
		if (last) query.set('to', last);
		for (const [name, value] of Object.entries(changes)) query.set(name, value);
		return `${resolve('/transactions')}?${query}`;
	};
	const periodTransactionsHref = (bounds: PeriodBounds) => transactions({}, bounds);
	const allTransactions = (changes: Record<string, string>) => {
		const query = new URLSearchParams(changes);
		for (const name of ['owner', 'currency']) {
			const value = page.url.searchParams.get(name);
			if (value && !query.has(name)) query.set(name, value);
		}
		return `${resolve('/transactions')}?${query}`;
	};

	const dismissRecurring = async (id: string) => {
		await post('/api/recurring/dismiss', { id }, data.session.token);
		await invalidate('api:recurring');
	};
	const restoreRecurring = async (id: string) => {
		await post('/api/recurring/restore', { id }, data.session.token);
		await invalidate('api:recurring');
	};

	function exportCompareCsv() {
		if (!compareReport) return;
		const csv = compareCsv(compareReport, {
			unit: compareUnit,
			focusYear: comparePair.focus,
			baselineYear: comparePair.baseline,
			salaryMetrics: data.session.ui.cashflow_salary_metrics
		});
		const unitSlug = compareUnit === 'monthly' ? 'monthly' : 'total';
		downloadCsv(
			`cashflow-compare-${compareReport.align}-${unitSlug}-${compareReport.currency.toLowerCase()}.csv`,
			csv
		);
	}
</script>

<svelte:head>
	<title>{pageTitle}</title>
</svelte:head>

<h1 class="sr-only">{t('cashflow.title')}</h1>

<div class="mb-4 flex flex-wrap items-center justify-between gap-3">
	<Segmented
		label={t('cashflow.viewSwitcherAria')}
		value={view}
		options={viewOptions}
		onchange={(next) =>
			show(
				here(),
				next === 'overview'
					? {
							view: null,
							align: null,
							unit: null,
							focus: null,
							baseline: null,
							sort: null,
							year: null,
							side: null,
							detail: null
						}
					: {
							view: 'compare',
							from: null,
							to: null,
							by: null,
							range: null,
							table: null,
							detail: null
						}
			)}
	/>
	{#if view === 'overview' && flow && flow.ranges.length}
		{@const flowRanges = splitOfferedRanges(flow.ranges)}
		<div class="flex max-w-full flex-wrap items-center justify-start gap-2 sm:justify-end">
			{#if customReturn}
				<div data-custom-range-bar class="flex max-w-full flex-wrap items-center gap-1.5">
					<Button
						variant="secondary"
						size="md"
						data-custom-range-back
						onclick={() => {
							const target = customReturn;
							returnTarget = null;
							detailPeriod = null;
							void show(here(), {
								...choose(flow.ranges, target.key, 'ytd'),
								by: target.by,
								detail: null,
								table: null
							});
						}}
					>
						<ArrowLeft class="size-3.5 shrink-0 text-ink-secondary" aria-hidden="true" />
						<span>{t('cashflow.customRangeBack', { range: customReturn.label })}</span>
					</Button>
				</div>
			{/if}
			<RangePicker
				label={t('overview.rangeAria')}
				value={chosen}
				presets={flowRanges.presets}
				years={flowRanges.years}
				class="justify-start sm:justify-end"
				onchange={(key) => {
					returnTarget = null;
					detailPeriod = null;
					void show(here(), choose(flow.ranges, key, 'ytd'));
				}}
				custom={{
					active: isCustom,
					from: page.url.searchParams.get('from') ?? '',
					to: page.url.searchParams.get('to') ?? '',
					today: report?.through ?? todayIso(),
					label: customRangeText,
					onapply: ({ from, to }) => {
						returnTarget = null;
						detailPeriod = null;
						void show(here(), {
							...applyCustomRange(flow.ranges, from, to, 'ytd'),
							detail: null,
							table: null
						});
					},
					onreset: () => {
						returnTarget = null;
						detailPeriod = null;
						void show(here(), { from: null, to: null, range: null, detail: null, table: null });
					}
				}}
			/>
		</div>
	{:else if view === 'compare' && compareReport && compareReport.years.length > 0}
		<CompareControls
			report={compareReport}
			unit={compareUnit}
			focusYear={comparePair.focus}
			baselineYear={comparePair.baseline}
			onalign={(next) =>
				show(here(), {
					align: next === compareReport.default_align ? null : next,
					focus: null,
					baseline: null,
					year: null,
					side: null,
					detail: null
				})}
			onunit={setCompareUnit}
			onpair={setComparePair}
		/>
	{/if}
</div>

{#if view === 'compare'}
	{#each compareData?.errors ?? [] as error (error)}
		<Notice tone="caution" icon={CircleAlert} role="status" class="mb-4">{error}</Notice>
	{/each}

	{#if !compareReport || compareReport.years.length === 0}
		{#if !(compareData?.errors.length ?? 0)}
			<EmptyState
				level="h2"
				heading={t('cashflow.emptyHeading')}
				body={t('cashflow.emptyBody')}
				importCta={!data.session.read_only}
				{importHref}
			/>
		{/if}
	{:else}
		{#if compareReport.years.length === 1}
			<Notice tone="waiting" icon={Info} role="status" class="mb-4">
				{t('cashflow.compareSingleYearNotice', { year: compareReport.years[0].year })}
			</Notice>
		{:else if unequalCompareMonths && compareFocusYear && compareBaselineYear}
			<Notice tone="waiting" icon={Info} role="status" class="mb-4">
				<div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
					<span>
						{t('cashflow.compareUnequalMonthsNotice', {
							focus: compareFocusYear.year,
							focusMonths: compareFocusYear.months,
							baseline: compareBaselineYear.year,
							baselineMonths: compareBaselineYear.months
						})}
					</span>
					<Button variant="secondary" size="sm" onclick={() => setCompareUnit('monthly')}>
						{t('cashflow.compareSwitchMonthly')}
					</Button>
				</div>
			</Notice>
		{/if}

		<CompareSummary
			report={compareReport}
			unit={compareUnit}
			focusYear={comparePair.focus}
			baselineYear={comparePair.baseline}
			yearColors={compareYearColors}
			salaryMetrics={data.session.ui.cashflow_salary_metrics}
			onexport={exportCompareCsv}
		/>

		<CompareChart
			report={compareReport}
			focusYear={comparePair.focus}
			baselineYear={comparePair.baseline}
			yearColors={compareYearColors}
			class="mt-6"
		/>

		<CompareMatrix
			side="income"
			report={compareReport}
			unit={compareUnit}
			focusYear={comparePair.focus}
			baselineYear={comparePair.baseline}
			yearColors={compareYearColors}
			selected={selectedCompareCell}
			onselect={(name, year, side, trigger) =>
				openCompareDetail('category', name, year, side, trigger)}
			class="mt-6"
		/>

		<CompareMatrix
			side="expenses"
			report={compareReport}
			unit={compareUnit}
			focusYear={comparePair.focus}
			baselineYear={comparePair.baseline}
			yearColors={compareYearColors}
			sort={compareSort}
			onsort={setCompareSort}
			selected={selectedCompareCell}
			onselect={(name, year, side, trigger) =>
				openCompareDetail('category', name, year, side, trigger)}
			class="mt-6"
		/>

		<ContextPanel
			raw={rawDetail}
			{owner}
			people={data.session.people.length > 1 && !owner}
			currency={detailCurrency}
			language={data.session.language}
			side={effectiveCompareSide}
			from={activeCompareYear?.first ?? null}
			to={activeCompareYear?.last ?? null}
			rangeLabel={activeCompareYear
				? compareYearContextLabel(activeCompareYear, compareReport.cutoff)
				: null}
			bind:resolvedName={resolvedDetailName}
			actionHref={(kind, name, ctx) => {
				const changes: Record<string, string> =
					kind === 'category' ? { category: name } : { merchant: name };
				if (ctx) {
					if (ctx.dual_side) changes.direction = ctx.earned ? 'in' : 'out';
					else if (kind === 'merchant' && ctx.earned) changes.direction = 'in';
				}
				return transactions(changes, {
					first: activeCompareYear?.first ?? null,
					last: activeCompareYear?.last ?? null
				});
			}}
			actionLabel={(kind) =>
				t(
					kind === 'category'
						? 'cashflow.viewCategoryTransactions'
						: 'cashflow.viewMerchantTransactions'
				)}
			actionIcon="link"
			returnFocus={() => lastDetailTrigger}
			onclose={closeDetail}
			onmerchant={(name, side) => {
				if (activeCompareYear) {
					openCompareDetail('merchant', name, activeCompareYear.year, side);
				}
			}}
			oncategory={(name, side) => {
				if (activeCompareYear) {
					openCompareDetail('category', name, activeCompareYear.year, side);
				}
			}}
		/>
	{/if}
{:else if flow}
	{#each flow.errors as error (error)}
		<Notice tone="caution" icon={CircleAlert} role="status" class="mb-4">{error}</Notice>
	{/each}

	{#if !report?.totals}
		<EmptyState
			level="h2"
			heading={t('cashflow.emptyHeading')}
			body={t('cashflow.emptyBody')}
			importCta={!data.session.read_only}
			{importHref}
		/>
	{:else}
		{@const rangeText = rangeName(chosen || null, flow.first, flow.last, report.through)}
		{@const leadRange = leadRangeLabel(chosen || null, flow.first, flow.last, report.through)}
		<Lead
			totals={report.totals}
			yearBefore={report.year_before}
			currency={report.currency}
			range={leadRange}
			first={flow.first}
			last={flow.last}
			through={report.through}
			paidBack={report.paid_back}
			salaryMetrics={data.session.ui.cashflow_salary_metrics}
		/>

		<Flow
			{report}
			{colors}
			rangeSlug={flowRangeSlug(chosen || null, flow.first, flow.last)}
			selected={selectedFlowCategory}
			onselect={(category, side, trigger) => openDetail('category', category, trigger, side)}
			class="mt-6"
		/>

		<Panel class="mt-6" title={t('cashflow.viewTime')}>
			{#snippet actions()}
				<Segmented
					label={t('cashflow.eachColumnAria')}
					value={by}
					options={byOptions}
					onchange={(value) => show(here(), { by: value === 'month' ? null : value })}
				/>
				<TableButton
					bind:ref={tableButton}
					label={t('cashflow.openTableAria')}
					open={tableOpen}
					onclick={() => void setTableOpen(!tableOpen)}
				/>
			{/snippet}
			<OverTime
				periods={report.periods}
				{colors}
				currency={report.currency}
				salaryMetrics={data.session.ui.cashflow_salary_metrics}
				rangeFirst={flow.first}
				rangeLast={flow.last}
				through={report.through}
				selectedCategory={selectedOverTimeCategory}
				onfocusPeriod={focusPeriod}
				onselectCategory={openPeriodDetail}
				transactionsHref={periodTransactionsHref}
			/>
		</Panel>

		<TableDialog
			open={tableOpen}
			title={t('cashflow.tableDialogTitle')}
			description={t('cashflow.tableDialogMeta', {
				currency: report.currency,
				by: byLabel,
				range: rangeText
			})}
			onclose={() => void setTableOpen(false)}
			returnFocus={() => tableButton}
			canDownload={report.periods.length > 0}
			ondownload={() => {
				const span = flow.first && flow.last ? `${flow.first}-to-${flow.last}` : chosen || 'range';
				downloadCsv(
					`cashflow-${by}-${span}-${report.currency.toLowerCase()}.csv`,
					cashflowCsv(report.periods, report.totals!, report.currency, {
						first: flow.first,
						last: flow.last
					})
				);
			}}
		>
			<Table
				periods={report.periods}
				totals={report.totals}
				currency={report.currency}
				salaryMetrics={data.session.ui.cashflow_salary_metrics}
				rangeFirst={flow.first}
				rangeLast={flow.last}
				through={report.through}
				onfocusPeriod={focusPeriod}
				transactionsHref={periodTransactionsHref}
			/>
		</TableDialog>

		<div class="mt-6">
			<Income
				{report}
				selected={selectedIncome}
				onselect={(name, trigger) => openDetail('category', name, trigger, 'income')}
			/>
		</div>

		<div class="mt-6">
			<Spending
				{report}
				{colors}
				{recurrences}
				selectedCategory={selectedSpendingCategory}
				{selectedMerchant}
				onselectCategory={(name, trigger) => openDetail('category', name, trigger, 'expenses')}
				onselectMerchant={(name, trigger) => openDetail('merchant', name, trigger, 'expenses')}
			/>
		</div>

		{#if data.recurring}
			{@const showRecurring = anyRecurring(data.recurring, data.session.read_only)}
			{@const showWhoPaid = Boolean(report.paid_by)}
			{#if showRecurring || showWhoPaid}
				<div
					class={cn(
						'mt-6 grid grid-cols-1 gap-6',
						showRecurring && showWhoPaid && 'lg:grid-cols-2'
					)}
				>
					{#if showRecurring}
						<Recurring
							recurring={data.recurring}
							transactions={allTransactions}
							people={data.session.people}
							showOwner={data.session.people.length > 1 && !owner}
							readOnly={data.session.read_only}
							compact={showWhoPaid}
							ondismiss={dismissRecurring}
							onrestore={restoreRecurring}
						/>
					{/if}

					{#if report.paid_by}
						<WhoPaid
							paidBy={report.paid_by}
							currency={report.currency}
							people={data.session.people}
						/>
					{/if}
				</div>
			{/if}
		{/if}

		<ContextPanel
			raw={rawDetail}
			{owner}
			people={data.session.people.length > 1 && !owner}
			currency={detailCurrency}
			language={data.session.language}
			side={detailSide}
			from={detailPeriod?.first ?? flow.first}
			to={detailPeriod?.last ?? flow.last}
			rangeLabel={detailPeriod ? periodContextLabel(detailPeriod, activeRange) : leadRange}
			bind:resolvedName={resolvedDetailName}
			actionHref={(kind, name, ctx) => {
				const changes: Record<string, string> =
					kind === 'category' ? { category: name } : { merchant: name };
				if (ctx) {
					if (ctx.dual_side) changes.direction = ctx.earned ? 'in' : 'out';
					else if (kind === 'merchant' && ctx.earned) changes.direction = 'in';
				}
				return detailPeriod
					? transactions(changes, { first: detailPeriod.first, last: detailPeriod.last })
					: transactions(changes);
			}}
			actionLabel={(kind) =>
				t(
					kind === 'category'
						? 'cashflow.viewCategoryTransactions'
						: 'cashflow.viewMerchantTransactions'
				)}
			actionIcon="link"
			returnFocus={() => lastDetailTrigger}
			onclose={closeDetail}
			onmerchant={(name, side) => drillDetail('merchant', name, side)}
			oncategory={(name, side) => drillDetail('category', name, side)}
		/>
	{/if}
{/if}
