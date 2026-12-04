// Pure exact-decimal calculations for the Cash Flow Overview (Lead) card:
// spent/saved shares of total income and salary, year-over-year point and percent deltas,
// and clamped visual proportion bar widths.

import {
	approximate,
	difference,
	money,
	negate,
	percentOf,
	signed,
	signedPercent
} from '#lib/format/number.js';
import type { Amount, Saved } from '#lib/types.js';
import { against } from './bars.js';

export type DeltaTone = 'text-gain' | 'text-loss' | 'text-ink-secondary';

export interface PointsDelta {
	/** Unrounded percentage-point difference (`now - before`). */
	points: Amount;
	/** Rounded to 1 decimal (`+2.4`, `−1.8`, `0.0`). */
	formatted: string;
	tone: DeltaTone;
}

export interface PercentDelta {
	/** Whole-percent change (`(now - before) / before * 100`). */
	change: Amount;
	/** Formatted whole-percent change (`+5%`, `−3%`, `0%`). */
	formatted: string;
	tone: DeltaTone;
}

export interface LeadSummary {
	deficit: boolean;
	savedMagnitude: Amount;
	hasIncome: boolean;
	hasIncomeRate: boolean;
	hasSalary: boolean;
	incomeBelowSalary: boolean;
	fromWork: Amount | null;
	spentOfIncome: Amount | null;
	savedOfIncome: Amount | null;
	spentOfSalary: Amount | null;
	savedOfSalary: Amount | null;
	spentOfIncomeYoY: PointsDelta | null;
	savedOfIncomeYoY: PointsDelta | null;
	spentOfSalaryYoY: PointsDelta | null;
	savedOfSalaryYoY: PointsDelta | null;
	incomeChange: PercentDelta | null;
	spentChange: PercentDelta | null;
	savedChange: PercentDelta | null;
	hasBar: boolean;
	spentBarPct: number;
	savedBarPct: number;
	overspendBarPct: number;
}

function clamp(value: number, min: number, max: number): number {
	return Math.min(max, Math.max(min, value));
}

function pointsDelta(
	now: Amount | null,
	before: Amount | null,
	favorable: 'up' | 'down'
): PointsDelta | null {
	if (now === null || before === null) return null;
	const points = difference(now, before);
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

function percentDelta(
	now: Amount,
	before: Amount | null,
	favorable: 'up' | 'down'
): PercentDelta | null {
	const change = against(now, before);
	if (change === null) return null;
	const isZero = change === '0';
	const formatted = isZero ? '0%' : signedPercent(change, 0);
	const negative = !isZero && change.startsWith('-');
	const tone: DeltaTone = isZero
		? 'text-ink-secondary'
		: (negative ? favorable === 'down' : favorable === 'up')
			? 'text-gain'
			: 'text-loss';
	return { change, formatted, tone };
}

function barSplit(
	income: number,
	spent: number
): {
	hasBar: boolean;
	spentBarPct: number;
	savedBarPct: number;
	overspendBarPct: number;
} {
	if (income <= 0 && spent <= 0) {
		return { hasBar: false, spentBarPct: 0, savedBarPct: 0, overspendBarPct: 0 };
	}
	if (income <= 0) {
		return { hasBar: true, spentBarPct: 0, savedBarPct: 0, overspendBarPct: 100 };
	}
	if (spent <= 0) {
		return { hasBar: true, spentBarPct: 0, savedBarPct: 100, overspendBarPct: 0 };
	}
	if (spent <= income) {
		const spentBarPct = clamp((spent / income) * 100, 0, 100);
		return {
			hasBar: true,
			spentBarPct,
			savedBarPct: clamp(100 - spentBarPct, 0, 100),
			overspendBarPct: 0
		};
	}
	const spentBarPct = clamp((income / spent) * 100, 0, 100);
	return {
		hasBar: true,
		spentBarPct,
		savedBarPct: 0,
		overspendBarPct: clamp(100 - spentBarPct, 0, 100)
	};
}

/** Derives all headline metrics, ratios, YoY deltas and proportion bar splits for the Cash Flow
 * Lead card without losing decimal precision. */
export function summarizeLead(totals: Saved, yearBefore: Saved | null): LeadSummary {
	const incomeValue = approximate(totals.income);
	const spentValue = approximate(totals.spent);
	const savedValue = approximate(totals.saved);
	const workValue = approximate(totals.work);

	const deficit = savedValue < 0;
	const savedMagnitude = deficit ? negate(totals.saved) : totals.saved;
	const hasIncome = incomeValue > 0;
	const hasIncomeRate = totals.rate !== null && incomeValue > 0;
	const hasSalary = totals.rate_salary !== null && workValue > 0;
	const incomeBelowSalary = hasSalary && difference(totals.income, totals.work).startsWith('-');

	const spentOfIncome = hasIncomeRate ? percentOf(totals.spent, totals.income, 4) : null;
	const savedOfIncome = hasIncomeRate ? totals.rate : null;
	const spentOfSalary = hasSalary ? percentOf(totals.spent, totals.work, 4) : null;
	const savedOfSalary = hasSalary ? totals.rate_salary : null;
	const fromWork = hasSalary && !incomeBelowSalary ? totals.from_work : null;

	const priorHasIncomeRate =
		yearBefore !== null && yearBefore.rate !== null && approximate(yearBefore.income) > 0;
	const priorHasSalary =
		yearBefore !== null && yearBefore.rate_salary !== null && approximate(yearBefore.work) > 0;

	const priorSpentOfIncome = priorHasIncomeRate
		? percentOf(yearBefore.spent, yearBefore.income, 4)
		: null;
	const priorSavedOfIncome = priorHasIncomeRate ? yearBefore.rate : null;
	const priorSpentOfSalary = priorHasSalary
		? percentOf(yearBefore.spent, yearBefore.work, 4)
		: null;
	const priorSavedOfSalary = priorHasSalary ? yearBefore.rate_salary : null;

	const spentOfIncomeYoY = pointsDelta(spentOfIncome, priorSpentOfIncome, 'down');
	const savedOfIncomeYoY = pointsDelta(savedOfIncome, priorSavedOfIncome, 'up');
	const spentOfSalaryYoY = pointsDelta(spentOfSalary, priorSpentOfSalary, 'down');
	const savedOfSalaryYoY = pointsDelta(savedOfSalary, priorSavedOfSalary, 'up');

	const incomeChange = priorHasIncomeRate
		? percentDelta(totals.income, yearBefore.income, 'up')
		: null;
	const spentChange =
		yearBefore !== null && approximate(yearBefore.spent) > 0
			? percentDelta(totals.spent, yearBefore.spent, 'down')
			: null;
	const savedChange =
		priorHasIncomeRate && approximate(yearBefore.saved) > 0
			? percentDelta(totals.saved, yearBefore.saved, 'up')
			: null;

	const bar = barSplit(incomeValue, spentValue);

	return {
		deficit,
		savedMagnitude,
		hasIncome,
		hasIncomeRate,
		hasSalary,
		incomeBelowSalary,
		fromWork,
		spentOfIncome,
		savedOfIncome,
		spentOfSalary,
		savedOfSalary,
		spentOfIncomeYoY,
		savedOfIncomeYoY,
		spentOfSalaryYoY,
		savedOfSalaryYoY,
		incomeChange,
		spentChange,
		savedChange,
		...bar
	};
}
