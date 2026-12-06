// Pure series-filtering, axis-scaling, breakdown, opacity, and detail-readout derivations for Cash Flow OverTime.

import {
	approximate,
	currencySymbol,
	difference,
	money,
	percent,
	percentOf,
	sum
} from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { Amount, CashFlowPeriod } from '#lib/types.js';
import { PAID_BACK } from './names.js';
import { periodName } from './table.js';

export const INCOME_PREFIX = 'income:';
export const SPENDING_PREFIX = 'spending:';
export const RATE_KEY = 'rate';
export const MAX_BREAKDOWN_ROWS = 7;

export function incomeKey(group: string): string {
	return `${INCOME_PREFIX}${group}`;
}

export function spendingKey(name: string): string {
	return `${SPENDING_PREFIX}${name}`;
}

export function overTimeKeys(groups: readonly string[], parts: readonly string[]): string[] {
	return [...groups.map(incomeKey), ...parts.map(spendingKey), RATE_KEY];
}

export interface OverTimeFrame {
	top: number;
	bottom: number;
	height: number;
}

export interface OverTimeScale {
	visibleGroups: string[];
	visibleParts: string[];
	showRate: boolean;
	highest: number;
	lowest: number;
	showHighestTick: boolean;
	showLowestTick: boolean;
	zero: number;
	scale: number;
}

export interface OverTimeDetail {
	name: string;
	income: Amount | null;
	spent: Amount | null;
	saved: Amount | null;
	rate: Amount | null;
	rate_salary: Amount | null;
	rate_12: Amount | null;
	rate_salary_12: Amount | null;
}

/** Compute visible series and dynamic Y-axis scale/baseline for OverTime. */
export function overTimeScale(
	periods: readonly CashFlowPeriod[],
	groups: readonly string[],
	parts: readonly string[],
	hidden: ReadonlySet<string>,
	frame: OverTimeFrame
): OverTimeScale {
	const plot = frame.height - frame.top - frame.bottom;
	const visibleGroups = groups.filter((group) => !hidden.has(incomeKey(group)));
	const visibleParts = parts.filter((name) => !hidden.has(spendingKey(name)));
	const showRate = !hidden.has(RATE_KEY);
	const hasIncome = visibleGroups.length > 0;
	const hasSpending = visibleParts.length > 0;
	const allIncomeVisible = visibleGroups.length === groups.length;
	const allSpendingVisible = visibleParts.length === parts.length;

	let rawHighest = 0;
	if (hasIncome) {
		for (const period of periods) {
			const stacked = visibleGroups.reduce(
				(added, group) => added + Math.max(0, approximate(period.earned_by[group] ?? '0')),
				0
			);
			const value = allIncomeVisible
				? Math.max(stacked, Math.max(0, approximate(period.income)))
				: stacked;
			if (value > rawHighest) rawHighest = value;
		}
	}

	let rawLowest = 0;
	if (hasSpending) {
		for (const period of periods) {
			const stacked = visibleParts.reduce(
				(added, name) => added + Math.max(0, approximate(period.spent_by[name] ?? '0')),
				0
			);
			const value = allSpendingVisible
				? Math.max(stacked, Math.max(0, approximate(period.spent)))
				: stacked;
			if (value > rawLowest) rawLowest = value;
		}
	}

	if (hasIncome && hasSpending) {
		const highest = Math.max(1, rawHighest);
		const lowest = Math.max(1, rawLowest);
		const zero = frame.top + (plot * highest) / (highest + lowest);
		const scale = plot / (highest + lowest);
		return {
			visibleGroups,
			visibleParts,
			showRate,
			highest,
			lowest,
			showHighestTick: true,
			showLowestTick: true,
			zero,
			scale
		};
	}

	if (hasIncome) {
		const highest = Math.max(1, rawHighest);
		const zero = frame.height - frame.bottom;
		const scale = plot / highest;
		return {
			visibleGroups,
			visibleParts,
			showRate,
			highest,
			lowest: 0,
			showHighestTick: true,
			showLowestTick: false,
			zero,
			scale
		};
	}

	if (hasSpending) {
		const lowest = Math.max(1, rawLowest);
		const zero = showRate ? frame.top + plot * 0.5 : frame.top;
		const spendingPlot = frame.height - frame.bottom - zero;
		const scale = spendingPlot / lowest;
		return {
			visibleGroups,
			visibleParts,
			showRate,
			highest: 0,
			lowest,
			showHighestTick: false,
			showLowestTick: true,
			zero,
			scale
		};
	}

	return {
		visibleGroups,
		visibleParts,
		showRate,
		highest: 0,
		lowest: 0,
		showHighestTick: false,
		showLowestTick: false,
		zero: frame.height - frame.bottom,
		scale: 0
	};
}

/** Compute the period detail readout using exact decimal arithmetic for any active series filter. */
export function overTimeDetail(
	period: CashFlowPeriod,
	groups: readonly string[],
	parts: readonly string[],
	hidden: ReadonlySet<string>,
	salaryMetrics = true
): OverTimeDetail {
	const visibleGroups = groups.filter((group) => !hidden.has(incomeKey(group)));
	const visibleParts = parts.filter((name) => !hidden.has(spendingKey(name)));
	const showRate = !hidden.has(RATE_KEY);

	const hasIncome = visibleGroups.length > 0;
	const hasSpending = visibleParts.length > 0;
	const allIncomeVisible = visibleGroups.length === groups.length;
	const allSpendingVisible = visibleParts.length === parts.length;
	const barsUnfiltered = allIncomeVisible && allSpendingVisible;

	if (barsUnfiltered) {
		const showSalaryRates = showRate && salaryMetrics;
		return {
			name: period.name,
			income: period.income,
			spent: period.spent,
			saved: period.saved,
			rate: showRate ? period.rate : null,
			rate_salary: showSalaryRates ? period.rate_salary : null,
			rate_12: showRate ? period.rate_12 : null,
			rate_salary_12: showSalaryRates ? period.rate_salary_12 : null
		};
	}

	const income = !hasIncome
		? null
		: allIncomeVisible
			? period.income
			: sum(visibleGroups.map((group) => period.earned_by[group] ?? '0'));

	const spent = !hasSpending
		? null
		: allSpendingVisible
			? period.spent
			: sum(visibleParts.map((name) => period.spent_by[name] ?? '0'));

	const saved = income !== null && spent !== null ? difference(income, spent) : null;
	const showRates = showRate && !hasIncome && !hasSpending;
	const showSalaryRates = showRates && salaryMetrics;

	return {
		name: period.name,
		income,
		spent,
		saved,
		rate: showRates ? period.rate : null,
		rate_salary: showSalaryRates ? period.rate_salary : null,
		rate_12: showRates ? period.rate_12 : null,
		rate_salary_12: showSalaryRates ? period.rate_salary_12 : null
	};
}

export interface BreakdownRow {
	key: string;
	name: string;
	amount: Amount;
	/** Exact 1-decimal share of gross positive visible income/spending, or null for non-positive rows. */
	share: Amount | null;
}

export interface OverTimeBreakdown {
	income: BreakdownRow[];
	incomeTotal: Amount | null;
	spending: BreakdownRow[];
	spendingTotal: Amount | null;
	hiddenSpendingCount: number;
	/** Non-zero Paid back adjustment when spending is unfiltered (typically negative). */
	paidBack: Amount | null;
	empty: boolean;
}

interface RawBreakdownEntry {
	key: string;
	name: string;
	amount: Amount;
	numeric: number;
	order: number;
}

function buildBreakdownRows(
	names: readonly string[],
	values: Readonly<Record<string, Amount>>,
	keyOf: (name: string) => string
): BreakdownRow[] {
	const entries: RawBreakdownEntry[] = [];
	const positiveAmounts: Amount[] = [];

	names.forEach((name, order) => {
		const amount = values[name] ?? '0';
		const numeric = approximate(amount);
		if (numeric === 0) return;
		entries.push({ key: keyOf(name), name, amount, numeric, order });
		if (numeric > 0) positiveAmounts.push(amount);
	});

	if (entries.length === 0) return [];

	const positiveTotal = positiveAmounts.length > 0 ? sum(positiveAmounts) : '0';
	entries.sort((a, b) => Math.abs(b.numeric) - Math.abs(a.numeric) || a.order - b.order);

	return entries.map((entry) => ({
		key: entry.key,
		name: entry.name,
		amount: entry.amount,
		share: entry.numeric > 0 ? percentOf(entry.amount, positiveTotal, 1) : null
	}));
}

/**
 * Compute per-period income and spending category breakdowns using exact decimal arithmetic.
 * Shares are computed over gross positive visible totals so refunds or Paid back never push
 * positive category percentages above 100%.
 */
export function overTimeBreakdown(
	period: CashFlowPeriod,
	groups: readonly string[],
	parts: readonly string[],
	hidden: ReadonlySet<string>,
	activeKey: string | null = null,
	maxSpendingRows = MAX_BREAKDOWN_ROWS
): OverTimeBreakdown {
	const visibleGroups = groups.filter((group) => !hidden.has(incomeKey(group)));
	const visibleParts = parts.filter((name) => !hidden.has(spendingKey(name)));
	const allIncomeVisible = visibleGroups.length === groups.length;
	const allSpendingVisible = visibleParts.length === parts.length;

	const income = buildBreakdownRows(visibleGroups, period.earned_by, incomeKey);
	const incomeTotal =
		visibleGroups.length === 0
			? null
			: allIncomeVisible
				? period.income
				: sum(visibleGroups.map((group) => period.earned_by[group] ?? '0'));

	const allSpending = buildBreakdownRows(visibleParts, period.spent_by, spendingKey);
	let spending = allSpending;
	let hiddenSpendingCount = 0;
	if (allSpending.length > maxSpendingRows && maxSpendingRows > 0) {
		const selected = allSpending.slice(0, maxSpendingRows);
		if (activeKey !== null && !selected.some((row) => row.key === activeKey)) {
			const activeRow = allSpending.find((row) => row.key === activeKey);
			if (activeRow) selected[selected.length - 1] = activeRow;
		}
		spending = selected;
		hiddenSpendingCount = allSpending.length - selected.length;
	}

	const spendingTotal =
		visibleParts.length === 0
			? null
			: allSpendingVisible
				? period.spent
				: sum(visibleParts.map((name) => period.spent_by[name] ?? '0'));

	const rawPaidBack = allSpendingVisible ? period.spent_by[PAID_BACK] : undefined;
	const paidBack = rawPaidBack !== undefined && approximate(rawPaidBack) !== 0 ? rawPaidBack : null;

	return {
		income,
		incomeTotal,
		spending,
		spendingTotal,
		hiddenSpendingCount,
		paidBack,
		empty: income.length === 0 && spending.length === 0 && paidBack === null
	};
}

/** Per-segment opacity across idle, column-hovered, series-highlighted, and combined states. */
export function overTimeSegmentOpacity(
	seriesKey: string,
	columnIndex: number,
	activeColumn: number | null,
	activeSeries: string | null,
	baseOpacity = 1
): number {
	if (activeSeries !== null) {
		const isSeries = seriesKey === activeSeries;
		if (activeColumn === null) return isSeries ? 1 : 0.2;
		const isColumn = columnIndex === activeColumn;
		if (isSeries) return isColumn ? 1 : 0.78;
		return isColumn ? 0.28 : 0.15;
	}
	if (activeColumn !== null) {
		return columnIndex === activeColumn ? baseOpacity : baseOpacity * 0.45;
	}
	return baseOpacity;
}

/** Savings-rate line and dot opacity for the active column and series highlight state. */
export function overTimeRateOpacity(
	activeColumn: number | null,
	activeSeries: string | null
): number {
	void activeColumn;
	if (activeSeries === null || activeSeries === RATE_KEY) return 1;
	return 0.25;
}

/** Format an aria-live announcement when keyboard-scrubbing a period on OverTime. */
export function overTimePeriodStatus(
	period: CashFlowPeriod,
	groups: readonly string[],
	parts: readonly string[],
	hidden: ReadonlySet<string>,
	currency: string,
	salaryMetrics = true
): string {
	const name = periodName(period.name);
	const detail = overTimeDetail(period, groups, parts, hidden, salaryMetrics);
	const breakdown = overTimeBreakdown(period, groups, parts, hidden);
	const hasAnyRate =
		detail.rate !== null ||
		detail.rate_salary !== null ||
		detail.rate_12 !== null ||
		detail.rate_salary_12 !== null;
	if (breakdown.empty && !hasAnyRate) {
		return `${name}: ${t('cashflow.overTimeEmptyPeriod')}`;
	}
	const unit = currencySymbol(currency);
	const formatAmount = (value: Amount) => `${money(value, 0)} ${unit}`;
	const segments: string[] = [];
	if (detail.income !== null) {
		segments.push(`${t('cashflow.cameIn')} ${formatAmount(detail.income)}`);
	}
	if (detail.spent !== null) {
		segments.push(`${t('cashflow.wentOut')} ${formatAmount(detail.spent)}`);
	}
	if (detail.saved !== null) {
		segments.push(`${t('cashflow.savedShort')} ${formatAmount(detail.saved)}`);
	}
	if (detail.rate !== null) {
		segments.push(`${t('cashflow.savingsRate')} ${percent(detail.rate, 0)}`);
	} else if (detail.rate_12 !== null) {
		segments.push(`${t('cashflow.twelveMonthRate')} ${percent(detail.rate_12, 0)}`);
	}
	if (detail.rate_salary !== null) {
		segments.push(`${t('cashflow.onSalaryShort')} ${percent(detail.rate_salary, 0)}`);
	}
	return `${name}: ${segments.join(', ')}`;
}
