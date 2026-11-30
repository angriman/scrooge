// Pure series-filtering, axis-scaling, and detail-readout derivations for Cash Flow OverTime.

import { approximate, difference, sum } from '#lib/format/number.js';
import type { Amount, CashFlowPeriod } from '#lib/types.js';

export const INCOME_PREFIX = 'income:';
export const SPENDING_PREFIX = 'spending:';
export const RATE_KEY = 'rate';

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
	hidden: ReadonlySet<string>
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
		return {
			name: period.name,
			income: period.income,
			spent: period.spent,
			saved: period.saved,
			rate: showRate ? period.rate : null,
			rate_salary: showRate ? period.rate_salary : null,
			rate_12: showRate ? period.rate_12 : null,
			rate_salary_12: showRate ? period.rate_salary_12 : null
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

	return {
		name: period.name,
		income,
		spent,
		saved,
		rate: showRates ? period.rate : null,
		rate_salary: showRates ? period.rate_salary : null,
		rate_12: showRates ? period.rate_12 : null,
		rate_salary_12: showRates ? period.rate_salary_12 : null
	};
}
