import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashFlowCompareReport, CompareYear } from '#lib/types.js';
import CompareChart from './CompareChart.svelte';
import CompareControls from './CompareControls.svelte';
import CompareDeltaCell from './CompareDeltaCell.svelte';
import CompareMatrix from './CompareMatrix.svelte';
import CompareSummary from './CompareSummary.svelte';
import {
	absAmount,
	buildCompareChartModel,
	compareAlignmentSubtitle,
	compareCsv,
	compareDelta,
	compareHeaderState,
	compareMonthHeading,
	comparePointsDelta,
	compareYearContextLabel,
	compareYearSpanNote,
	displayAmount,
	groupCompareIncome,
	hasUnequalPairMonths,
	isMobileVisibleYear,
	isRoundedNegative,
	isRoundedZero,
	niceTicks,
	parseCompareYearParam,
	resolveCashflowView,
	resolveCompareSort,
	resolveCompareUnit,
	resolveFocusBaseline,
	shortYear,
	shouldShowMonthSublabel,
	showAlignSwitcher,
	sortSpendingRows,
	yearColorMap,
	yearVisibility
} from './compare.js';

const pageSource = readFileSync(
	new URL('../../routes/cashflow/+page.svelte', import.meta.url),
	'utf8'
);
const controlsSource = readFileSync(new URL('./CompareControls.svelte', import.meta.url), 'utf8');
const summarySource = readFileSync(new URL('./CompareSummary.svelte', import.meta.url), 'utf8');
const chartSource = readFileSync(new URL('./CompareChart.svelte', import.meta.url), 'utf8');
const matrixSource = readFileSync(new URL('./CompareMatrix.svelte', import.meta.url), 'utf8');
const tableSource = readFileSync(new URL('./CompareTable.svelte', import.meta.url), 'utf8');
const deltaCellSource = readFileSync(new URL('./CompareDeltaCell.svelte', import.meta.url), 'utf8');

function makeYear(year: number, overrides: Partial<CompareYear> = {}): CompareYear {
	return {
		year,
		first: `${year}-01-01`,
		last: `${year}-07-31`,
		months: 7,
		partial: true,
		totals: {
			income: '42000.00',
			spent: '21000.00',
			saved: '21000.00',
			rate: '50.0',
			from_work: '90.0',
			work: '37800.00',
			rate_salary: '55.6'
		},
		paid_back: '0.00',
		income_groups: { Work: '37800.00', Investments: '3200.00', Other: '1000.00' },
		monthly: [
			{
				month: 1,
				income: '6000.00',
				spent: '3000.00',
				saved: '3000.00',
				cum_income: '6000.00',
				cum_spent: '3000.00',
				cum_saved: '3000.00'
			},
			{
				month: 2,
				income: '6000.00',
				spent: '3500.00',
				saved: '2500.00',
				cum_income: '12000.00',
				cum_spent: '6500.00',
				cum_saved: '5500.00'
			}
		],
		...overrides
	};
}

function makeReport(overrides: Partial<CashFlowCompareReport> = {}): CashFlowCompareReport {
	return {
		currency: 'EUR',
		align: 'ytd',
		default_align: 'ytd',
		through: '2026-07-31',
		cutoff: { month: 7, day: 31 },
		years: [
			makeYear(2024, {
				first: '2024-08-01',
				last: '2024-12-31',
				months: 5,
				totals: {
					income: '25000.00',
					spent: '15000.00',
					saved: '10000.00',
					rate: '40.0',
					from_work: '100.0',
					work: '25000.00',
					rate_salary: '40.0'
				},
				income_groups: { Work: '25000.00', Investments: '0.00', Other: '0.00' },
				monthly: [
					{
						month: 8,
						income: '5000.00',
						spent: '3000.00',
						saved: '2000.00',
						cum_income: '5000.00',
						cum_spent: '3000.00',
						cum_saved: '2000.00'
					}
				]
			}),
			makeYear(2025, {
				totals: {
					income: '40000.00',
					spent: '22000.00',
					saved: '18000.00',
					rate: '45.0',
					from_work: '90.0',
					work: '36000.00',
					rate_salary: '50.0'
				},
				income_groups: { Work: '36000.00', Investments: '3000.00', Other: '1000.00' }
			}),
			makeYear(2026)
		],
		income_sources: [
			{
				group: 'Work',
				key: 'salary',
				name: 'Salary',
				years: {
					'2024': { amount: '25000.00', count: 5 },
					'2025': { amount: '36000.00', count: 7 },
					'2026': { amount: '37800.00', count: 7 }
				}
			},
			{
				group: 'Investments',
				key: 'dividends',
				name: 'Dividends',
				years: {
					'2024': { amount: '0.00', count: 0 },
					'2025': { amount: '3000.00', count: 4 },
					'2026': { amount: '3200.00', count: 4 }
				}
			}
		],
		spending_categories: [
			{
				key: 'home',
				name: 'Home',
				years: {
					'2024': { amount: '9000.00', count: 10 },
					'2025': { amount: '13000.00', count: 14 },
					'2026': { amount: '13500.00', count: 14 }
				},
				leaves: [
					{
						key: 'rent',
						name: 'Rent',
						years: {
							'2024': { amount: '8000.00', count: 5 },
							'2025': { amount: '11900.00', count: 7 },
							'2026': { amount: '12250.00', count: 7 }
						}
					},
					{
						key: 'utilities',
						name: 'Utilities',
						years: {
							'2024': { amount: '1000.00', count: 5 },
							'2025': { amount: '1100.00', count: 7 },
							'2026': { amount: '1250.00', count: 7 }
						}
					}
				]
			},
			{
				key: 'travel',
				name: 'Travel',
				years: {
					'2024': { amount: '2000.00', count: 2 },
					'2025': { amount: '5000.00', count: 5 },
					'2026': { amount: '2500.00', count: 3 }
				},
				leaves: [
					{
						key: 'flights',
						name: 'Flights',
						years: {
							'2024': { amount: '2000.00', count: 2 },
							'2025': { amount: '5000.00', count: 5 },
							'2026': { amount: '2500.00', count: 3 }
						}
					}
				]
			},
			{
				key: 'food',
				name: 'Food',
				years: {
					'2024': { amount: '4000.00', count: 20 },
					'2025': { amount: '4000.00', count: 28 },
					'2026': { amount: '5000.00', count: 30 }
				},
				leaves: [
					{
						key: 'groceries',
						name: 'Groceries',
						years: {
							'2024': { amount: '4000.00', count: 20 },
							'2025': { amount: '4000.00', count: 28 },
							'2026': { amount: '5000.00', count: 30 }
						}
					}
				]
			}
		],
		...overrides
	};
}

describe('view and year pair resolution', () => {
	it('resolves cashflow view param strictly', () => {
		expect(resolveCashflowView('compare')).toBe('compare');
		expect(resolveCashflowView('overview')).toBe('overview');
		expect(resolveCashflowView(null)).toBe('overview');
		expect(resolveCashflowView('unknown')).toBe('overview');
	});

	it('resolves focus and baseline years with distinct fallback across 0, 1, 2, and 3+ years', () => {
		expect(resolveFocusBaseline([])).toEqual({ focus: null, baseline: null });
		expect(resolveFocusBaseline([2026])).toEqual({ focus: 2026, baseline: null });
		expect(resolveFocusBaseline([2025, 2026])).toEqual({ focus: 2026, baseline: 2025 });
		expect(resolveFocusBaseline([2024, 2025, 2026])).toEqual({ focus: 2026, baseline: 2025 });
		expect(resolveFocusBaseline([2024, 2025, 2026], 2026, 2024)).toEqual({
			focus: 2026,
			baseline: 2024
		});
		// Switching focus onto baseline automatically picks a distinct baseline.
		expect(resolveFocusBaseline([2024, 2025, 2026], 2025, 2025)).toEqual({
			focus: 2025,
			baseline: 2024
		});
		// Focusing the earliest year falls back to the latest year as baseline.
		expect(resolveFocusBaseline([2024, 2025, 2026], 2024, 2024)).toEqual({
			focus: 2024,
			baseline: 2026
		});
		// Stale years (e.g. 2024 disappeared after switching full -> ytd) reset cleanly.
		expect(resolveFocusBaseline([2025, 2026], 2026, 2024)).toEqual({
			focus: 2026,
			baseline: 2025
		});
	});

	it('resolves URL params, alignment visibility, month sublabels, unequal months, and rounding helpers', () => {
		expect(resolveCompareUnit('monthly')).toBe('monthly');
		expect(resolveCompareUnit('total')).toBe('total');
		expect(resolveCompareUnit(null)).toBe('total');
		expect(resolveCompareSort('increase')).toBe('increase');
		expect(resolveCompareSort('decrease')).toBe('decrease');
		expect(resolveCompareSort('pct')).toBe('pct');
		expect(resolveCompareSort('bad')).toBe('largest');
		expect(parseCompareYearParam('2025')).toBe(2025);
		expect(parseCompareYearParam('25')).toBeNull();
		expect(parseCompareYearParam(null)).toBeNull();

		const ytdReport = makeReport();
		expect(showAlignSwitcher(ytdReport)).toBe(true);
		expect(showAlignSwitcher({ ...ytdReport, default_align: 'full' })).toBe(false);
		expect(showAlignSwitcher({ ...ytdReport, years: [makeYear(2026)] })).toBe(false);

		// YTD with outlier shorter year (5 mo vs 7 mo) flags only the outlier; equal YTD suppresses all.
		expect(shouldShowMonthSublabel(ytdReport.years[0], ytdReport)).toBe(true);
		expect(shouldShowMonthSublabel(ytdReport.years[1], ytdReport)).toBe(false);
		const equalYtd = makeReport({ years: [makeYear(2025), makeYear(2026)] });
		expect(shouldShowMonthSublabel(equalYtd.years[0], equalYtd)).toBe(false);
		expect(shouldShowMonthSublabel(equalYtd.years[1], equalYtd)).toBe(false);
		// Full mode flags partial years only.
		const fullReport = makeReport({
			align: 'full',
			years: [
				makeYear(2025, { months: 12, partial: false }),
				makeYear(2026, { months: 7, partial: true })
			]
		});
		expect(shouldShowMonthSublabel(fullReport.years[0], fullReport)).toBe(false);
		expect(shouldShowMonthSublabel(fullReport.years[1], fullReport)).toBe(true);

		expect(hasUnequalPairMonths('full', 'total', fullReport.years[1], fullReport.years[0])).toBe(
			true
		);
		expect(hasUnequalPairMonths('full', 'monthly', fullReport.years[1], fullReport.years[0])).toBe(
			false
		);
		expect(hasUnequalPairMonths('ytd', 'total', fullReport.years[1], fullReport.years[0])).toBe(
			false
		);

		expect(isRoundedZero('-0.20')).toBe(true);
		expect(isRoundedNegative('-0.20')).toBe(false);
		expect(isRoundedNegative('-1.00')).toBe(true);
		expect(absAmount('-500.00')).toBe('500.00');
		expect(absAmount('500.00')).toBe('500.00');

		expect(isMobileVisibleYear(2024, 2026, 2025)).toBe(false);
		expect(isMobileVisibleYear(2025, 2026, 2025)).toBe(true);
		expect(isMobileVisibleYear(2026, 2026, 2025)).toBe(true);
		expect(isMobileVisibleYear(2026, 2026, null)).toBe(true);
		expect(yearVisibility(2024, 2026, 2025)).toBe('hidden sm:table-cell');
		expect(yearVisibility(2025, 2026, 2025)).toBeUndefined();
		expect(yearVisibility(2026, 2026, null)).toBeUndefined();
		expect(shortYear(2026)).toBe('’26');

		// Shared compareHeaderState across equal-month, unequal-month, single-year, and wide (>6 yrs) reports.
		setLanguage('en');
		const ytdHeader = compareHeaderState(ytdReport, 'total', 2026, 2025);
		expect(ytdHeader.hasPair).toBe(true);
		expect(ytdHeader.unequalMonths).toBe(false);
		expect(ytdHeader.unitLabel).toBe('Totals');
		expect(ytdHeader.changeHint).toContain('2026');
		expect(ytdHeader.changeHint).toContain('2025');
		expect(ytdHeader.tableMinWidth).toBeUndefined();

		const unequalHeader = compareHeaderState(fullReport, 'total', 2026, 2025);
		expect(unequalHeader.unequalMonths).toBe(true);
		expect(unequalHeader.changeHint).toContain('7');
		expect(unequalHeader.changeHint).toContain('12');

		const singleHeader = compareHeaderState(
			makeReport({ years: [makeYear(2026)] }),
			'monthly',
			2026,
			null
		);
		expect(singleHeader.hasPair).toBe(false);
		expect(singleHeader.unitLabel).toBe('Per month');
		expect(singleHeader.changeHint).toBe('');

		const wideReport = makeReport({
			years: [2020, 2021, 2022, 2023, 2024, 2025, 2026].map((y) => makeYear(y))
		});
		expect(compareHeaderState(wideReport, 'total', 2026, 2025).tableMinWidth).toBe('79rem');
		expect(compareHeaderState(wideReport, 'total', 2026, null).tableMinWidth).toBe('70rem');
	});
});

describe('unit normalization and deltas', () => {
	it('normalizes annual amounts per covered month only in monthly mode', () => {
		expect(displayAmount('12000.00', 12, 'monthly')).toBe('1000.00');
		expect(displayAmount('10.00', 3, 'monthly')).toBe('3.33');
		expect(displayAmount('12000.00', 12, 'total')).toBe('12000.00');
	});

	it('computes signed amount/percent and percentage-point deltas with proper polarity', () => {
		// Income up -> gain
		expect(compareDelta('42000.00', '40000.00', 'up')).toEqual({
			delta: '2000.00',
			pct: '5',
			tone: 'text-gain'
		});
		// Spending down -> gain; spending up -> loss
		expect(compareDelta('21000.00', '22000.00', 'down')).toEqual({
			delta: '-1000.00',
			pct: '-5',
			tone: 'text-gain'
		});
		expect(compareDelta('24000.00', '22000.00', 'down')).toEqual({
			delta: '2000.00',
			pct: '9',
			tone: 'text-loss'
		});
		// Baseline <= 0 suppresses pct while keeping signed amount delta
		expect(compareDelta('500.00', '0.00', 'up')).toEqual({
			delta: '500.00',
			pct: null,
			tone: 'text-gain'
		});
		expect(compareDelta('500.00', '-200.00', 'up')).toEqual({
			delta: '700.00',
			pct: null,
			tone: 'text-gain'
		});
		// Tiny rounded-to-zero delta stays neutral
		expect(compareDelta('1000.20', '1000.00', 'up').tone).toBe('text-ink-secondary');

		// Percentage-point deltas
		expect(comparePointsDelta('50.0', '45.0', 'up')).toEqual({
			points: '5.0',
			formatted: '+5.0',
			tone: 'text-gain'
		});
		expect(comparePointsDelta('45.0', '50.0', 'up')).toEqual({
			points: '-5.0',
			formatted: '−5.0',
			tone: 'text-loss'
		});
		expect(comparePointsDelta('50.02', '50.00', 'up')).toEqual({
			points: '0.02',
			formatted: '0.0',
			tone: 'text-ink-secondary'
		});
		expect(comparePointsDelta(null, '45.0', 'up')).toBeNull();
	});
});

describe('sorting, canonical colors, chart model, and CSV export', () => {
	it('assigns canonical design-system tokens for years with warm amber baseline contrast', () => {
		const map = yearColorMap([2024, 2025, 2026], 2026, 2025);
		expect(map.get(2026)).toBe('var(--brand)');
		expect(map.get(2025)).toBe('var(--data-2)');
		expect(map.get(2024)).toBe('var(--data-3)');
		for (const value of map.values()) {
			expect(value.startsWith('var(--')).toBe(true);
		}
	});

	it('groups income sources in canonical order with exact per-year totals', () => {
		const report = makeReport();
		const groups = groupCompareIncome(report.income_sources, report.years);
		expect(groups.map((g) => g.group)).toEqual(['Work', 'Investments']);
		expect(groups[0].totalsByYear['2026']).toBe('37800.00');
		expect(groups[1].totalsByYear['2024']).toBe('0.00');
	});

	it('sorts spending categories by largest, biggest increase, biggest decrease, and % change', () => {
		const report = makeReport();
		const months = new Map(report.years.map((y) => [y.year, y.months]));
		// 2026 vs 2025 (both 7m):
		// Home: 13500 vs 13000 (+500, +3.85%)
		// Travel: 2500 vs 5000 (-2500, -50%)
		// Food: 5000 vs 4000 (+1000, +25%)
		expect(
			sortSpendingRows(report.spending_categories, 2026, 2025, months, 'total', 'largest').map(
				(c) => c.key
			)
		).toEqual(['home', 'food', 'travel']);
		expect(
			sortSpendingRows(report.spending_categories, 2026, 2025, months, 'total', 'increase').map(
				(c) => c.key
			)
		).toEqual(['food', 'home', 'travel']);
		expect(
			sortSpendingRows(report.spending_categories, 2026, 2025, months, 'total', 'decrease').map(
				(c) => c.key
			)
		).toEqual(['travel', 'home', 'food']);
		expect(
			sortSpendingRows(report.spending_categories, 2026, 2025, months, 'total', 'pct').map(
				(c) => c.key
			)
		).toEqual(['travel', 'food', 'home']);
		// Subcategory leaves also respect active Spending sort (Utilities +14% > Rent +3%).
		expect(
			sortSpendingRows(
				report.spending_categories[0].leaves,
				2026,
				2025,
				months,
				'total',
				'pct'
			).map((l) => l.key)
		).toEqual(['utilities', 'rent']);
	});

	it('builds cumulative and monthly chart models including negative values and hidden series', () => {
		const negativeYear = makeYear(2026, {
			monthly: [
				{
					month: 1,
					income: '1000.00',
					spent: '2500.00',
					saved: '-1500.00',
					cum_income: '1000.00',
					cum_spent: '2500.00',
					cum_saved: '-1500.00'
				},
				{
					month: 2,
					income: '2000.00',
					spent: '1000.00',
					saved: '1000.00',
					cum_income: '3000.00',
					cum_spent: '3500.00',
					cum_saved: '-500.00'
				}
			]
		});
		const baseYear = makeYear(2025);
		const colors = yearColorMap([2025, 2026], 2026, 2025);
		const cum = buildCompareChartModel(
			[baseYear, negativeYear],
			'saved',
			'cumulative',
			colors,
			2026,
			2025
		);
		expect(cum.months).toEqual([1, 2]);
		expect(cum.yMin).toBeLessThan(0);
		expect(cum.yMax).toBeGreaterThan(0);
		expect(cum.ticks).toContain(0);
		expect(cum.series[1].rawValues).toEqual(['-1500.00', '-500.00']);

		const monthly = buildCompareChartModel(
			[baseYear, negativeYear],
			'spent',
			'monthly',
			colors,
			2026,
			2025,
			new Set(['2025'])
		);
		expect(monthly.yMin).toBe(0);
		expect(monthly.yMax).toBeLessThanOrEqual(3000);
		expect(niceTicks(0, 0).ticks).toEqual([0, 50, 100]);
	});

	it('formats alignment subtitles, year context labels, and month headings in EN and IT', () => {
		setLanguage('en');
		const report = makeReport();
		expect(compareAlignmentSubtitle(report)).toBe('1 Jan – 31 Jul each year');
		expect(compareAlignmentSubtitle({ ...report, align: 'full' })).toBe(
			'Full calendar years · partial years noted'
		);
		expect(compareYearContextLabel(report.years[0], report.cutoff)).toBe('2024 · Aug–Dec');
		expect(compareYearContextLabel(report.years[2], report.cutoff)).toBe('2026 · 1 Jan – 31 Jul');
		const singleMonthYear = makeYear(2024, {
			first: '2024-07-01',
			last: '2024-07-15',
			months: 1,
			partial: true
		});
		expect(compareYearSpanNote(singleMonthYear)).toBe('Jul');
		expect(compareYearContextLabel(singleMonthYear, null)).toBe('2024 · Jul');
		expect(compareMonthHeading(7, 'cumulative')).toBe('Through July');
		expect(compareMonthHeading(7, 'monthly')).toBe('July');

		setLanguage('it');
		expect(compareAlignmentSubtitle(report)).toBe('1 Gen – 31 Lug di ogni anno');
		expect(compareMonthHeading(7, 'cumulative')).toBe('Fino a Luglio');
		setLanguage('en');
	});

	it('exports RFC 4180 CSV with exact unrounded numbers, subcategories, and Per month scaling', () => {
		setLanguage('en');
		const report = makeReport();
		const csv = compareCsv(report, {
			unit: 'total',
			focusYear: 2026,
			baselineYear: 2025,
			salaryMetrics: true
		});
		expect(csv.endsWith('\r\n')).toBe(true);
		const lines = csv.trim().split('\r\n');
		expect(lines[0]).toBe(
			'Section,Group,Item,Currency,2024,2025,2026,Change (2025 to 2026),% change'
		);
		// Exact unrounded values without thousand separators, matching UI income groups
		expect(
			lines.some((l) => l.startsWith('Summary,,Money in,EUR,25000.00,40000.00,42000.00,2000.00,5'))
		).toBe(true);
		expect(
			lines.some((l) =>
				l.startsWith('Summary,Money in,Work,EUR,25000.00,36000.00,37800.00,1800.00,5')
			)
		).toBe(true);
		expect(lines.some((l) => l.startsWith('Summary,,% of salary,%,40.0,50.0,55.6,5.6,'))).toBe(
			true
		);
		// Home has >1 leaf -> includes Rent and Utilities subcategory rows
		expect(
			lines.some((l) => l.startsWith('Spending,Home,Rent,EUR,8000.00,11900.00,12250.00,350.00,3'))
		).toBe(true);
		expect(
			lines.some((l) =>
				l.startsWith('Spending,Home,Utilities,EUR,1000.00,1100.00,1250.00,150.00,14')
			)
		).toBe(true);
		// Travel has 1 leaf -> no redundant leaf row
		expect(lines.some((l) => l.startsWith('Spending,Travel,Flights,'))).toBe(false);

		// Monthly normalization divides each year by its active months (5, 7, 7)
		const monthlyCsv = compareCsv(report, {
			unit: 'monthly',
			focusYear: 2026,
			baselineYear: 2025,
			salaryMetrics: false
		});
		expect(monthlyCsv).toContain('2024 (Per month)');
		expect(monthlyCsv).toContain('Summary,,Money in,EUR,5000.00,5714.29,6000.00,285.71,5');
		expect(monthlyCsv).not.toContain('% of salary');
	});
});

describe('Compare UI components SSR & Scrooge UI contract', () => {
	it('enforces open-canvas chart, clickable ColumnHint, captions, shared grid, non-nested buttons, and safe direct-load init order', () => {
		for (const src of [
			controlsSource,
			summarySource,
			chartSource,
			matrixSource,
			tableSource,
			deltaCellSource
		]) {
			expect(src).not.toContain('cursor-help');
			expect(src).not.toContain('text-[0.7rem]');
			const buttons = src.match(/<button\b[\s\S]*?<\/button>/g) ?? [];
			for (const chunk of buttons) {
				expect(chunk.match(/<button\b/g)).toHaveLength(1);
				expect(chunk).not.toContain('<ColumnHint');
			}
		}
		expect(summarySource).toContain('<CompareTable');
		expect(summarySource).toContain('<CompareDeltaCell');
		expect(matrixSource).toContain('<CompareTable');
		expect(matrixSource).toContain('<CompareDeltaCell');
		expect(tableSource).toContain('<ColumnHint');
		expect(tableSource).toContain('overflow-x-auto');
		expect(tableSource).toContain('<caption class="sr-only">');
		expect(tableSource).toContain('COMPARE_YEAR_COL_WIDTH');
		expect(chartSource).toContain('aria-live="polite"');
		expect(chartSource).toContain('role="slider"');
		expect(chartSource).toContain('SeriesLegend');
		expect(chartSource).not.toContain('bg-sunken border');
		// Guard against TDZ crash on direct `/cashflow?view=compare` navigation.
		expect(pageSource.indexOf('let returnTarget')).toBeLessThan(
			pageSource.indexOf("if (view !== 'overview')")
		);

		// SSR checks for CompareDeltaCell across positive, rounded-zero, null pct, and null change.
		const pos = render(CompareDeltaCell, {
			props: { change: { delta: '2000.00', pct: '5', tone: 'text-gain' } }
		});
		expect(pos.body).toContain('text-gain');
		expect(pos.body).toContain('+5%');
		const zero = render(CompareDeltaCell, {
			props: { change: { delta: '0.20', pct: '0', tone: 'text-ink-secondary' } }
		});
		expect(zero.body).toContain('0%');
		expect(zero.body).not.toContain('+0');
		const noPct = render(CompareDeltaCell, {
			props: { change: { delta: '500.00', pct: null, tone: 'text-gain' } }
		});
		expect(noPct.body).toContain('–');
		const empty = render(CompareDeltaCell, { props: { change: null } });
		expect(empty.body).toContain('–');
	});

	it('renders multi-year summary, chart, and matrices with Change pair header and controls', () => {
		setLanguage('en');
		const report = makeReport();
		const colors = yearColorMap([2024, 2025, 2026], 2026, 2025);

		const controls = render(CompareControls, {
			props: {
				report,
				unit: 'total',
				focusYear: 2026,
				baselineYear: 2025,
				onalign: () => {},
				onunit: () => {},
				onpair: () => {}
			}
		});
		expect(controls.body).toContain('Same period');
		expect(controls.body).toContain('Full years');
		expect(controls.body).toContain('Totals');
		expect(controls.body).toContain('Per month');
		expect(controls.body).toContain('Compare');

		const summary = render(CompareSummary, {
			props: {
				report,
				unit: 'total',
				focusYear: 2026,
				baselineYear: 2025,
				yearColors: colors,
				salaryMetrics: true,
				onexport: () => {}
			}
		});
		expect(summary.body).toContain('Year-by-year summary');
		expect(summary.body).toContain('1 Jan – 31 Jul each year · EUR');
		expect(summary.body).toContain('Change');
		expect(summary.body).toContain('2026 vs 2025');
		expect(summary.body).toContain('% of salary');
		expect(summary.body).toContain('Download CSV');

		const chart = render(CompareChart, {
			props: {
				report,
				focusYear: 2026,
				baselineYear: 2025,
				yearColors: colors
			}
		});
		expect(chart.body).toContain('Pace across years');
		expect(chart.body).toContain('Cumulative pace · EUR');
		expect(chart.body).toContain('Cumulative');
		expect(chart.body).toContain('Monthly');
		expect(chart.body).toContain('aria-live="polite"');

		const spending = render(CompareMatrix, {
			props: {
				side: 'expenses',
				report,
				unit: 'total',
				focusYear: 2026,
				baselineYear: 2025,
				yearColors: colors,
				onselect: () => {}
			}
		});
		expect(spending.body).toContain('Where the money went');
		expect(spending.body).not.toContain('(by year)');
		expect(spending.body).toContain('Biggest increase');
		expect(spending.body).toContain('Show 2 subcategories of Home');
		expect(spending.body).toContain('Home, 2026');
		expect(spending.body).toContain('2026 vs 2025');

		// Empty income cells render as non-interactive dashes rather than dialog buttons.
		const income = render(CompareMatrix, {
			props: {
				side: 'income',
				report,
				unit: 'total',
				focusYear: 2026,
				baselineYear: 2025,
				yearColors: colors,
				onselect: () => {}
			}
		});
		expect(income.body).not.toContain('Dividends, 2024');
	});

	it('handles Paid back multi-year footnotes with monthly suffix and unsigned Deficit rows', () => {
		setLanguage('en');
		const deficitReport = makeReport({
			years: [
				makeYear(2025, {
					paid_back: '600.00',
					totals: {
						income: '20000.00',
						spent: '25000.00',
						saved: '-5000.00',
						rate: '-25.0',
						from_work: '100.0',
						work: '20000.00',
						rate_salary: '-25.0'
					}
				}),
				makeYear(2026, {
					paid_back: '0.00',
					totals: {
						income: '21000.00',
						spent: '24000.00',
						saved: '-3000.00',
						rate: '-14.3',
						from_work: '100.0',
						work: '21000.00',
						rate_salary: '-14.3'
					}
				})
			]
		});
		const colors = yearColorMap([2025, 2026], 2026, 2025);
		const summary = render(CompareSummary, {
			props: {
				report: deficitReport,
				unit: 'total',
				focusYear: 2026,
				baselineYear: 2025,
				yearColors: colors,
				salaryMetrics: false,
				onexport: () => {}
			}
		});
		expect(summary.body).toContain('Deficit');
		expect(summary.body).not.toContain('−5’000');

		// Even when focus year has 0 paid back, 2025 reimbursement still triggers the gross footnote.
		const spending = render(CompareMatrix, {
			props: {
				side: 'expenses',
				report: deficitReport,
				unit: 'monthly',
				focusYear: 2026,
				baselineYear: 2025,
				yearColors: colors,
				onselect: () => {}
			}
		});
		expect(spending.body).toContain('paid back in 2025');
		expect(spending.body).toContain('/ month');
	});

	it('omits Change column, pair selector, alignment switcher, and sort switcher when only 1 calendar year exists', () => {
		setLanguage('en');
		const singleReport = makeReport({
			years: [makeYear(2026)]
		});
		const colors = yearColorMap([2026], 2026, null);

		const controls = render(CompareControls, {
			props: {
				report: singleReport,
				unit: 'total',
				focusYear: 2026,
				baselineYear: null,
				onalign: () => {},
				onunit: () => {},
				onpair: () => {}
			}
		});
		expect(controls.body).not.toContain('Compare');
		expect(controls.body).not.toContain('Same period');
		expect(controls.body).not.toContain('Full years');

		const summary = render(CompareSummary, {
			props: {
				report: singleReport,
				unit: 'total',
				focusYear: 2026,
				baselineYear: null,
				yearColors: colors,
				salaryMetrics: false,
				onexport: () => {}
			}
		});
		expect(summary.body).not.toContain('>Change<');
		expect(summary.body).not.toContain('% of salary');

		const spending = render(CompareMatrix, {
			props: {
				side: 'expenses',
				report: singleReport,
				unit: 'total',
				focusYear: 2026,
				baselineYear: null,
				yearColors: colors,
				onselect: () => {}
			}
		});
		expect(spending.body).not.toContain('Biggest increase');
	});
});
