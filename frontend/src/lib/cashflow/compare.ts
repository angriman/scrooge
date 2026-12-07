// Pure exact-decimal calculations, sorting, colour assignment, chart layout, and CSV export
// for the multi-year Cash Flow Compare view.

import { color, incomeGroupName, type Slot } from '#lib/design/data.js';
import { csvNumber, toCsv, type CsvCell } from '#lib/format/csv.js';
import { dayOfYear, fullMonth, shortMonth } from '#lib/format/date.js';
import { approximate, difference, money, percentOf, signed, sum } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type {
	Amount,
	CashFlowCompareReport,
	CompareAlign,
	CompareCell,
	CompareCutoff,
	CompareIncomeSource,
	CompareMonthPoint,
	CompareSpendingCategory,
	CompareYear
} from '#lib/types.js';
import type { DeltaTone } from './lead.js';
import { GROUPS } from './names.js';

export type CashflowView = 'overview' | 'compare';
export type CompareUnit = 'total' | 'monthly';
export type CompareMetric = 'saved' | 'spent' | 'income';
export type CompareChartMode = 'cumulative' | 'monthly';
export type CompareSpendingSort = 'largest' | 'increase' | 'decrease' | 'pct';

/** Non-focus year colour slots: warm amber for baseline (high complementary contrast against
 * indigo `--brand` in both Night and Alpine), then sky, lime, coral, violet, sand, magenta,
 * slate for older years. */
const COMPARE_YEAR_SLOTS: readonly Slot[] = [2, 3, 4, 8, 5, 6, 1, 7];

/** Shared fixed column classes so all three Compare tables (Summary, Income, Spending) align
 * every year column and Change column on the exact same vertical x-coordinates across desktop
 * and 390px mobile. */
export const COMPARE_YEAR_COL_WIDTH = 'w-[4.125rem] sm:w-32';
export const COMPARE_SINGLE_YEAR_COL_WIDTH = 'w-[5.5rem] sm:w-32';
export const COMPARE_CHANGE_COL_WIDTH = 'w-[4.625rem] sm:w-36';

export interface FocusBaseline {
	focus: number | null;
	baseline: number | null;
}

export interface CompareDelta {
	/** Exact signed difference (`focus - baseline`). */
	delta: Amount;
	/** Whole-percent change (`(focus - baseline) / baseline * 100`), or null when `baseline <= 0`. */
	pct: Amount | null;
	tone: DeltaTone;
}

export interface ComparePointsDelta {
	/** Exact percentage-point difference (`focus - baseline`). */
	points: Amount;
	/** Formatted to 1 decimal (`+2.4`, `−1.8`, `0.0`). */
	formatted: string;
	tone: DeltaTone;
}

export interface CompareChartSeries {
	year: number;
	key: string;
	color: string;
	isFocus: boolean;
	isBaseline: boolean;
	/** Raw exact decimal string per month slot (null when year does not cover that month). */
	rawValues: (Amount | null)[];
	/** Numeric float per month slot for drawing only (null when uncovered). */
	values: (number | null)[];
}

export interface CompareChartModel {
	months: number[];
	series: CompareChartSeries[];
	yMin: number;
	yMax: number;
	ticks: number[];
}

export interface CompareIncomeGroup {
	group: string;
	sources: CompareIncomeSource[];
	totalsByYear: Record<string, Amount>;
}

const DECIMAL_RE = /^([+-]?)(\d*)(?:\.(\d*))?$/;
const ZERO_CELL: CompareCell = { amount: '0.00', count: 0 };

/** Resolve `?view=...` on `/cashflow`: `'compare'` only when explicitly requested, else `'overview'`. */
export function resolveCashflowView(raw: string | null): CashflowView {
	return raw === 'compare' ? 'compare' : 'overview';
}

/** Resolve `?unit=...` on Cash Flow Compare: `'monthly'` only when requested, else `'total'`. */
export function resolveCompareUnit(raw: string | null): CompareUnit {
	return raw === 'monthly' ? 'monthly' : 'total';
}

/** Resolve `?sort=...` on Cash Flow Compare Spending matrix. */
export function resolveCompareSort(raw: string | null): CompareSpendingSort {
	if (raw === 'increase' || raw === 'decrease' || raw === 'pct') return raw;
	return 'largest';
}

/** Parse an integer calendar-year URL parameter, returning `null` if absent or invalid. */
export function parseCompareYearParam(raw: string | null): number | null {
	if (!raw || !/^\d{4}$/.test(raw)) return null;
	return Number(raw);
}

/** Whether the alignment switcher (`Same period` | `Full years`) actually changes anything.
 * Hidden when only 1 year exists or when the latest statement already covers Dec 31 (`full`). */
export function showAlignSwitcher(
	report: Pick<CashFlowCompareReport, 'default_align' | 'years'>
): boolean {
	return report.years.length > 1 && report.default_align === 'ytd';
}

/** Whether a year column header should show its `{months} mo` sublabel.
 * In `full` mode every partial year (`< 12 mo`) shows it; in `ytd` mode all years normally share
 * the same YTD cutoff already stated in the subtitle, so only genuinely shorter outlier years
 * carry a sublabel. */
export function shouldShowMonthSublabel(
	year: CompareYear,
	report: Pick<CashFlowCompareReport, 'align' | 'years'>
): boolean {
	if (report.align === 'full') return year.partial;
	if (report.years.length < 2) return false;
	const maxMonths = Math.max(...report.years.map((y) => y.months));
	return year.months < maxMonths;
}

/** Whether the active comparison compares unequal month counts in `Full years` + `Totals` mode. */
export function hasUnequalPairMonths(
	align: CompareAlign,
	unit: CompareUnit,
	focus: CompareYear | null,
	baseline: CompareYear | null
): boolean {
	return (
		align === 'full' &&
		unit === 'total' &&
		focus !== null &&
		baseline !== null &&
		focus.months !== baseline.months
	);
}

/** True when `value` rounds to zero at whole-currency display precision. */
export function isRoundedZero(value: Amount): boolean {
	return money(value, 0) === '0';
}

/** True when `value` displays as a negative whole-currency number (prevents `-0.20` tinting red). */
export function isRoundedNegative(value: Amount): boolean {
	return !isRoundedZero(value) && value.startsWith('-');
}

/** Magnitude (absolute value) of an exact decimal string for unsigned `Deficit` display. */
export function absAmount(value: Amount): Amount {
	return value.startsWith('-') ? value.slice(1) : value;
}

/** Compact 2-digit year with typographic apostrophe (`’26`) for narrow 390px mobile headers. */
export function shortYear(year: number): string {
	return `’${String(year).slice(-2)}`;
}

/** Whether a year column is part of the active mobile comparison pair (or the sole year). */
export function isMobileVisibleYear(
	year: number,
	focusYear: number | null,
	baselineYear: number | null
): boolean {
	if (baselineYear === null) return year === focusYear;
	return year === focusYear || year === baselineYear;
}

/** Resolve `(focus, baseline)` calendar years from chronological `years`.
 * Defaults to latest year vs previous year, guaranteeing distinct years whenever 2+ exist. */
export function resolveFocusBaseline(
	years: readonly number[],
	askedFocus?: number | null,
	askedBaseline?: number | null
): FocusBaseline {
	if (years.length === 0) return { focus: null, baseline: null };
	if (years.length === 1) return { focus: years[0], baseline: null };

	const focus =
		askedFocus != null && years.includes(askedFocus) ? askedFocus : years[years.length - 1];
	if (askedBaseline != null && askedBaseline !== focus && years.includes(askedBaseline)) {
		return { focus, baseline: askedBaseline };
	}
	const focusIdx = years.indexOf(focus);
	const baseline = focusIdx > 0 ? years[focusIdx - 1] : years[years.length - 1];
	return { focus, baseline };
}

/** Divide exact decimal text `text` by positive integer `divisor`, rounded half-even to `places`
 * decimals using BigInt arithmetic (never floating point). */
export function divideExact(text: Amount, divisor: number, places = 2): Amount {
	const match = DECIMAL_RE.exec(text.trim());
	if (!match || (!match[2] && !match[3])) {
		throw new RangeError(`Not a decimal: ${JSON.stringify(text)}`);
	}
	if (!Number.isInteger(divisor) || divisor <= 0) {
		throw new RangeError(`Divisor must be a positive integer: ${divisor}`);
	}
	const [, sign, whole, fraction = ''] = match;
	const negative = sign === '-';
	const rawUnits = BigInt((whole || '0') + fraction);
	const scale = fraction.length;

	let numerator: bigint;
	let denominator: bigint;
	if (places >= scale) {
		numerator = rawUnits * 10n ** BigInt(places - scale);
		denominator = BigInt(divisor);
	} else {
		numerator = rawUnits;
		denominator = BigInt(divisor) * 10n ** BigInt(scale - places);
	}

	let units = numerator / denominator;
	const twice = (numerator % denominator) * 2n;
	if (twice > denominator || (twice === denominator && units % 2n === 1n)) {
		units += 1n;
	}
	const digits = units.toString().padStart(places + 1, '0');
	const point = digits.length - places;
	const lead = negative && units !== 0n ? '-' : '';
	return `${lead}${digits.slice(0, point)}${places ? `.${digits.slice(point)}` : ''}`;
}

/** Normalize an annual amount by its covered `months` when viewing `Per month`. */
export function displayAmount(amount: Amount, months: number, unit: CompareUnit): Amount {
	return unit === 'monthly' && months > 0 ? divideExact(amount, months, 2) : amount;
}

/** Safely look up a year cell on a category or source row. */
export function cellForYear(
	cells: Readonly<Record<string, CompareCell>>,
	year: number
): CompareCell {
	return cells[String(year)] ?? ZERO_CELL;
}

/** Signed amount delta and whole-percent change (`focus` vs `baseline`). Returns `pct: null` when
 * `baseline <= 0`. */
export function compareDelta(
	focusValue: Amount,
	baselineValue: Amount,
	favorable: 'up' | 'down'
): CompareDelta {
	const delta = difference(focusValue, baselineValue);
	const pct = approximate(baselineValue) > 0 ? percentOf(delta, baselineValue, 0) : null;
	const isZero = money(delta, 0) === '0';
	const negative = !isZero && delta.startsWith('-');
	const tone: DeltaTone = isZero
		? 'text-ink-secondary'
		: (negative ? favorable === 'down' : favorable === 'up')
			? 'text-gain'
			: 'text-loss';
	return { delta, pct, tone };
}

/** Signed percentage-point delta (`focusRate - baselineRate`), rounded to 1 decimal. */
export function comparePointsDelta(
	focusRate: Amount | null,
	baselineRate: Amount | null,
	favorable: 'up' | 'down'
): ComparePointsDelta | null {
	if (focusRate === null || baselineRate === null) return null;
	const points = difference(focusRate, baselineRate);
	const isZero = money(points, 1) === '0.0';
	const formatted = isZero ? '0.0' : signed(points, 1);
	const negative = !isZero && points.startsWith('-');
	const tone: DeltaTone = isZero
		? 'text-ink-secondary'
		: (negative ? favorable === 'down' : favorable === 'up')
			? 'text-gain'
			: 'text-loss';
	return { points, formatted, tone };
}

/** Canonical token colour per calendar year: `focus` wears `var(--brand)` (indigo), `baseline`
 * (when distinct) wears `var(--data-2)` (warm amber for crisp complementary contrast in both
 * Night and Alpine), and earlier years cycle through remaining slots in reverse chronological
 * order. */
export function yearColorMap(
	years: readonly number[],
	focusYear: number | null,
	baselineYear: number | null = null
): Map<number, string> {
	const map = new Map<number, string>();
	if (focusYear !== null && years.includes(focusYear)) {
		map.set(focusYear, 'var(--brand)');
	}
	let slot = 0;
	if (baselineYear !== null && baselineYear !== focusYear && years.includes(baselineYear)) {
		map.set(baselineYear, color(COMPARE_YEAR_SLOTS[slot++ % COMPARE_YEAR_SLOTS.length]));
	}
	const rest = [...years].filter((y) => !map.has(y)).sort((a, b) => b - a);
	for (const y of rest) {
		map.set(y, color(COMPARE_YEAR_SLOTS[slot++ % COMPARE_YEAR_SLOTS.length]));
	}
	return map;
}

/** Group `income_sources` in canonical `GROUPS` order (`Work`, `Investments`, `Other`), summing
 * exact per-year group totals. */
export function groupCompareIncome(
	sources: readonly CompareIncomeSource[],
	years: readonly CompareYear[]
): CompareIncomeGroup[] {
	const byGroup = new Map<string, CompareIncomeSource[]>();
	for (const source of sources) {
		const list = byGroup.get(source.group) ?? [];
		list.push(source);
		byGroup.set(source.group, list);
	}
	const groups: CompareIncomeGroup[] = [];
	for (const group of GROUPS) {
		const list = byGroup.get(group);
		if (!list?.length) continue;
		const totalsByYear: Record<string, Amount> = {};
		for (const y of years) {
			const key = String(y.year);
			totalsByYear[key] = sum(list.map((src) => cellForYear(src.years, y.year).amount));
		}
		groups.push({ group, sources: list, totalsByYear });
	}
	return groups;
}

/** Sort spending categories or subcategory leaves by largest focus amount, biggest increase,
 * biggest decrease, or largest absolute percent change (keeping deterministic tie-breakers). */
export function sortSpendingRows<
	T extends { key: string; years: Readonly<Record<string, CompareCell>> }
>(
	rows: readonly T[],
	focusYear: number | null,
	baselineYear: number | null,
	monthsByYear: ReadonlyMap<number, number>,
	unit: CompareUnit,
	sort: CompareSpendingSort
): T[] {
	if (focusYear === null) return [...rows];
	const focusMonths = monthsByYear.get(focusYear) ?? 1;
	const baseMonths = baselineYear !== null ? (monthsByYear.get(baselineYear) ?? 1) : 1;

	const indexed = rows.map((row, index) => {
		const focusAmt = displayAmount(cellForYear(row.years, focusYear).amount, focusMonths, unit);
		const focusNum = approximate(focusAmt);
		let deltaNum = 0;
		let pctAbs: number | null = null;
		if (baselineYear !== null) {
			const baseAmt = displayAmount(cellForYear(row.years, baselineYear).amount, baseMonths, unit);
			const diff = difference(focusAmt, baseAmt);
			deltaNum = approximate(diff);
			if (approximate(baseAmt) > 0) {
				const pct = percentOf(diff, baseAmt, 2);
				pctAbs = pct !== null ? Math.abs(approximate(pct)) : null;
			}
		}
		return { row, index, focusNum, deltaNum, pctAbs };
	});

	indexed.sort((a, b) => {
		if (sort === 'largest') {
			return b.focusNum - a.focusNum || a.index - b.index;
		}
		if (sort === 'increase') {
			return b.deltaNum - a.deltaNum || b.focusNum - a.focusNum || a.index - b.index;
		}
		if (sort === 'decrease') {
			return a.deltaNum - b.deltaNum || b.focusNum - a.focusNum || a.index - b.index;
		}
		// 'pct': biggest relative movers first; undefined % (baseline <= 0) sorted after defined ones.
		if (a.pctAbs !== null && b.pctAbs !== null) {
			return (
				b.pctAbs - a.pctAbs || Math.abs(b.deltaNum) - Math.abs(a.deltaNum) || a.index - b.index
			);
		}
		if (a.pctAbs !== null) return -1;
		if (b.pctAbs !== null) return 1;
		return Math.abs(b.deltaNum) - Math.abs(a.deltaNum) || a.index - b.index;
	});

	return indexed.map((entry) => entry.row);
}

/** Sort spending categories by largest focus amount, biggest dollar increase, biggest dollar
 * decrease, or largest absolute percent change (keeping deterministic tie-breakers). */
export function sortSpendingCategories(
	categories: readonly CompareSpendingCategory[],
	focusYear: number | null,
	baselineYear: number | null,
	monthsByYear: ReadonlyMap<number, number>,
	unit: CompareUnit,
	sort: CompareSpendingSort
): CompareSpendingCategory[] {
	return sortSpendingRows(categories, focusYear, baselineYear, monthsByYear, unit, sort);
}

/** Pick the exact decimal string from a `CompareMonthPoint` for `(metric, mode)`. */
export function monthPointValue(
	point: CompareMonthPoint,
	metric: CompareMetric,
	mode: CompareChartMode
): Amount {
	if (mode === 'cumulative') {
		if (metric === 'income') return point.cum_income;
		if (metric === 'spent') return point.cum_spent;
		return point.cum_saved;
	}
	if (metric === 'income') return point.income;
	if (metric === 'spent') return point.spent;
	return point.saved;
}

/** Generate 4–5 clean human-readable Y-axis ticks spanning `[min, max]` and always including 0. */
export function niceTicks(
	rawMin: number,
	rawMax: number,
	count = 4
): {
	min: number;
	max: number;
	ticks: number[];
} {
	const lo = Math.min(0, rawMin);
	const hi = Math.max(0, rawMax);
	const span = hi - lo;
	if (span <= 0) {
		return { min: 0, max: 100, ticks: [0, 50, 100] };
	}
	const roughStep = span / Math.max(2, count);
	const magnitude = 10 ** Math.floor(Math.log10(roughStep));
	const residual = roughStep / magnitude;
	const niceFactor =
		residual <= 1 ? 1 : residual <= 2 ? 2 : residual <= 2.5 ? 2.5 : residual <= 5 ? 5 : 10;
	const step = niceFactor * magnitude;
	const min = Math.floor(lo / step) * step;
	const max = Math.ceil(hi / step) * step;
	const ticks: number[] = [];
	const steps = Math.round((max - min) / step);
	for (let i = 0; i <= steps; i += 1) {
		const value = Math.round((min + i * step) * 1e6) / 1e6;
		ticks.push(Object.is(value, -0) ? 0 : value);
	}
	return { min, max, ticks };
}

/** Build the plotted series and Y-axis ticks for `CompareChart`. */
export function buildCompareChartModel(
	years: readonly CompareYear[],
	metric: CompareMetric,
	mode: CompareChartMode,
	colors: ReadonlyMap<number, string>,
	focusYear: number | null,
	baselineYear: number | null,
	hiddenKeys: ReadonlySet<string> = new Set()
): CompareChartModel {
	if (!years.length) {
		return { months: [], series: [], yMin: 0, yMax: 100, ticks: [0, 50, 100] };
	}
	let minMonth = 12;
	let maxMonth = 1;
	for (const y of years) {
		for (const pt of y.monthly) {
			if (pt.month < minMonth) minMonth = pt.month;
			if (pt.month > maxMonth) maxMonth = pt.month;
		}
	}
	if (minMonth > maxMonth) {
		return { months: [], series: [], yMin: 0, yMax: 100, ticks: [0, 50, 100] };
	}
	const months: number[] = [];
	for (let m = minMonth; m <= maxMonth; m += 1) months.push(m);

	const allSeries: CompareChartSeries[] = years.map((y) => {
		const byMonth = new Map<number, CompareMonthPoint>(y.monthly.map((pt) => [pt.month, pt]));
		const rawValues: (Amount | null)[] = [];
		const values: (number | null)[] = [];
		for (const m of months) {
			const pt = byMonth.get(m);
			if (!pt) {
				rawValues.push(null);
				values.push(null);
			} else {
				const raw = monthPointValue(pt, metric, mode);
				rawValues.push(raw);
				values.push(approximate(raw));
			}
		}
		return {
			year: y.year,
			key: String(y.year),
			color: colors.get(y.year) ?? 'var(--data-other)',
			isFocus: y.year === focusYear,
			isBaseline: y.year === baselineYear,
			rawValues,
			values
		};
	});

	let dataMin = 0;
	let dataMax = 0;
	for (const s of allSeries) {
		if (hiddenKeys.has(s.key)) continue;
		for (const v of s.values) {
			if (v === null) continue;
			if (v < dataMin) dataMin = v;
			if (v > dataMax) dataMax = v;
		}
	}
	const axis = niceTicks(dataMin, dataMax, 4);
	return { months, series: allSeries, yMin: axis.min, yMax: axis.max, ticks: axis.ticks };
}

/** Concise localized date-span subtitle for the active alignment (`1 Jan – 31 Jul each year` vs
 * `Full calendar years`). */
export function compareAlignmentSubtitle(
	report: Pick<CashFlowCompareReport, 'align' | 'cutoff' | 'years'>
): string {
	if (report.align === 'ytd' && report.cutoff) {
		const cutoffIso = `2024-${String(report.cutoff.month).padStart(2, '0')}-${String(report.cutoff.day).padStart(2, '0')}`;
		return t('cashflow.compareSpanYtd', {
			from: dayOfYear('2024-01-01'),
			to: dayOfYear(cutoffIso)
		});
	}
	const anyPartial = report.years.some((y) => y.partial);
	return anyPartial ? t('cashflow.compareSpanFullPartial') : t('cashflow.compareSpanFull');
}

/** Short partial-year span label (e.g. `Oct–Dec`, `Jan–Sep`, or `Jul` for a single month), or
 * `undefined` when the year is complete. */
export function compareYearSpanNote(year: CompareYear): string | undefined {
	if (!year.partial) return undefined;
	const startMonth = Number(year.first.slice(5, 7));
	const endMonth = Number(year.last.slice(5, 7));
	return startMonth === endMonth
		? shortMonth(startMonth)
		: `${shortMonth(startMonth)}–${shortMonth(endMonth)}`;
}

/** Short label for a year's covered date span when partial (e.g. `2024 · Aug–Dec`, `2024 · Jul`,
 * `2026 · 1 Jan – 31 Jul`, or `2025`). */
export function compareYearContextLabel(year: CompareYear, cutoff: CompareCutoff | null): string {
	if (!year.partial) return String(year.year);
	const startMonth = Number(year.first.slice(5, 7));
	const endMonth = Number(year.last.slice(5, 7));
	if (startMonth === 1 && cutoff && endMonth === cutoff.month) {
		return `${year.year} · ${dayOfYear(year.first)} – ${dayOfYear(year.last)}`;
	}
	const span = compareYearSpanNote(year);
	return span ? `${year.year} · ${span}` : String(year.year);
}

/** Format a single month label for chart readouts (`July` in monthly mode, `Through July` in
 * cumulative mode). */
export function compareMonthHeading(monthNumber: number, mode: CompareChartMode): string {
	const name = fullMonth(monthNumber);
	return mode === 'cumulative' ? t('cashflow.compareChartThroughMonth', { month: name }) : name;
}

/** Exact unrounded RFC 4180 CSV of the active Cash Flow Compare view (headline summary, income
 * sources, and spending categories with subcategories), respecting alignment, unit, and pair. */
export function compareCsv(
	report: CashFlowCompareReport,
	options: {
		unit: CompareUnit;
		focusYear: number | null;
		baselineYear: number | null;
		salaryMetrics: boolean;
	}
): string {
	const { unit, focusYear, baselineYear, salaryMetrics } = options;
	const hasPair = focusYear !== null && baselineYear !== null;
	const yearList = report.years;
	const monthsByYear = new Map(yearList.map((y) => [y.year, y.months]));
	const byYear = new Map(yearList.map((y) => [y.year, y]));
	const unitSuffix = unit === 'monthly' ? ` (${t('cashflow.compareUnitMonthly')})` : '';

	const headers: string[] = [
		t('cashflow.compareCsvSection'),
		t('cashflow.compareCsvGroup'),
		t('cashflow.compareCsvItem'),
		t('cashflow.csvCurrency'),
		...yearList.map((y) => `${y.year}${unitSuffix}`),
		...(hasPair
			? [
					t('cashflow.compareCsvChange', { baseline: baselineYear, focus: focusYear }),
					t('cashflow.compareCsvChangePct')
				]
			: [])
	];

	const amountRow = (
		section: string,
		group: string,
		item: string,
		getRaw: (year: CompareYear) => Amount
	): CsvCell[] => {
		const normalized = new Map<number, Amount>();
		for (const y of yearList) {
			normalized.set(y.year, displayAmount(getRaw(y), y.months, unit));
		}
		const cells: CsvCell[] = [
			section,
			group,
			item,
			report.currency,
			...yearList.map((y) => csvNumber(normalized.get(y.year)))
		];
		if (hasPair) {
			const f = normalized.get(focusYear)!;
			const b = normalized.get(baselineYear)!;
			const d = compareDelta(f, b, 'up');
			cells.push(csvNumber(d.delta), csvNumber(d.pct));
		}
		return cells;
	};

	const rateRow = (
		section: string,
		item: string,
		getRate: (year: CompareYear) => Amount | null
	): CsvCell[] => {
		const cells: CsvCell[] = [
			section,
			'',
			item,
			'%',
			...yearList.map((y) => csvNumber(getRate(y)))
		];
		if (hasPair) {
			const f = getRate(byYear.get(focusYear)!);
			const b = getRate(byYear.get(baselineYear)!);
			const pts = comparePointsDelta(f, b, 'up');
			cells.push(csvNumber(pts?.points ?? null), null);
		}
		return cells;
	};

	const summarySec = t('cashflow.compareCsvSummary');
	const incomeSec = t('cashflow.compareCsvIncome');
	const spendingSec = t('cashflow.compareCsvSpending');

	const activeIncomeGroups = GROUPS.filter((g) =>
		yearList.some((y) => approximate(y.income_groups[g] ?? '0') !== 0)
	);
	const hasSalaryRate = salaryMetrics && yearList.some((y) => y.totals.rate_salary !== null);

	const rows: CsvCell[][] = [
		amountRow(summarySec, '', t('cashflow.moneyIn'), (y) => y.totals.income),
		...activeIncomeGroups.map((group) =>
			amountRow(
				summarySec,
				t('cashflow.moneyIn'),
				incomeGroupName(group),
				(y) => y.income_groups[group] ?? '0.00'
			)
		),
		amountRow(summarySec, '', t('cashflow.spent'), (y) => y.totals.spent),
		...(yearList.some((y) => approximate(y.paid_back) !== 0)
			? [amountRow(summarySec, '', t('cashflow.comparePaidBackRow'), (y) => y.paid_back)]
			: []),
		amountRow(summarySec, '', t('cashflow.saved'), (y) => y.totals.saved),
		rateRow(summarySec, t('cashflow.colPctIncome'), (y) => y.totals.rate),
		...(hasSalaryRate
			? [rateRow(summarySec, t('cashflow.colPctSalary'), (y) => y.totals.rate_salary)]
			: [])
	];

	for (const source of report.income_sources) {
		rows.push(
			amountRow(
				incomeSec,
				incomeGroupName(source.group),
				source.name,
				(y) => cellForYear(source.years, y.year).amount
			)
		);
	}

	const sortedSpending = sortSpendingCategories(
		report.spending_categories,
		focusYear,
		baselineYear,
		monthsByYear,
		unit,
		'largest'
	);
	for (const category of sortedSpending) {
		rows.push(
			amountRow(
				spendingSec,
				category.name,
				category.name,
				(y) => cellForYear(category.years, y.year).amount
			)
		);
		if (category.leaves.length > 1) {
			for (const leaf of category.leaves) {
				rows.push(
					amountRow(
						spendingSec,
						category.name,
						leaf.name,
						(y) => cellForYear(leaf.years, y.year).amount
					)
				);
			}
		}
	}

	return toCsv(headers, rows);
}
