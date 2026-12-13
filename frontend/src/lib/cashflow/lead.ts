// Pure exact-decimal calculations for the Cash Flow Overview (Lead) card:
// spent/saved shares of total income and salary, year-over-year point and percent deltas,
// and clamped visual proportion bar widths.

import {
	approximate,
	currencySymbol,
	difference,
	money,
	negate,
	percent,
	percentOf,
	signed,
	signedPercent
} from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { Amount, Saved } from '#lib/types.js';
import { against } from './bars.js';
import { effectiveRangeLast } from './names.js';

export type DeltaTone = 'text-gain' | 'text-loss' | 'text-ink-secondary';

export interface PointsDelta {
	/** Unrounded percentage-point difference (`now - before`). */
	points: Amount;
	/** Prior-year percentage share (in percent, e.g. `'65.0000'`). */
	prior: Amount;
	/** Rounded to 1 decimal (`+2.4`, `−1.8`, `0.0`). */
	formatted: string;
	tone: DeltaTone;
}

export interface PercentDelta {
	/** Whole-percent change (`(now - before) / before * 100`). */
	change: Amount;
	/** Prior-year amount (`before`). */
	prior: Amount;
	/** Exact signed currency difference (`now - before`). */
	delta: Amount;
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

/** Semantic text tone for a signed delta given whether higher or lower values are favorable. */
export function deltaTone(value: Amount, isZero: boolean, favorable: 'up' | 'down'): DeltaTone {
	if (isZero) return 'text-ink-secondary';
	const negative = value.startsWith('-');
	return (negative ? favorable === 'down' : favorable === 'up') ? 'text-gain' : 'text-loss';
}

/** Signed percentage-point delta (`now - before`), rounded to 1 decimal with polarity tone. */
export function pointsDelta(
	now: Amount | null,
	before: Amount | null,
	favorable: 'up' | 'down'
): PointsDelta | null {
	if (now === null || before === null) return null;
	const points = difference(now, before);
	const isZero = money(points, 1) === '0.0';
	const formatted = isZero ? '0.0' : signed(points, 1);
	return { points, prior: before, formatted, tone: deltaTone(points, isZero, favorable) };
}

function percentDelta(
	now: Amount,
	before: Amount | null,
	favorable: 'up' | 'down'
): PercentDelta | null {
	const change = against(now, before);
	if (change === null || before === null) return null;
	const delta = difference(now, before);
	const isZero = change === '0';
	const formatted = isZero ? '0%' : signedPercent(change, 0);
	return { change, prior: before, delta, formatted, tone: deltaTone(change, isZero, favorable) };
}

/** Concise label for the comparison period one year before `first..last` (`2025`, `2024–2025`,
 * or localized `Year earlier` when date bounds are absent). */
export function priorPeriodLabel(
	first?: string | null,
	last?: string | null,
	through?: string | null
): string {
	const effectiveLast = effectiveRangeLast(last, through);
	if (first && effectiveLast && first <= effectiveLast) {
		const startYear = Number(first.slice(0, 4)) - 1;
		const endYear = Number(effectiveLast.slice(0, 4)) - 1;
		if (
			Number.isFinite(startYear) &&
			Number.isFinite(endYear) &&
			startYear >= 1000 &&
			endYear >= startYear
		) {
			return startYear === endYear ? String(startYear) : `${startYear}–${endYear}`;
		}
	}
	return t('cashflow.priorYearLabel');
}

/** Concrete prior-year figure and signed absolute delta for a headline YoY % popover:
 * e.g. `2025: 82’400 Fr. · +4’120 Fr.` (writing `0 Fr.` when the rounded delta is zero). */
export function yoyPercentSummary(
	change: Pick<PercentDelta, 'prior' | 'delta'>,
	currency: string,
	priorLabel: string
): string {
	const unit = currencySymbol(currency);
	const priorText = `${money(change.prior, 0)} ${unit}`;
	const roundedDelta = money(change.delta, 0);
	const deltaText = roundedDelta === '0' ? `0 ${unit}` : `${signed(change.delta, 0)} ${unit}`;
	return `${priorLabel}: ${priorText} · ${deltaText}`;
}

/** Concrete prior-year percentage share for a share `pts YoY` popover: e.g. `2025: 65.0%`. */
export function yoyPointsSummary(yoy: Pick<PointsDelta, 'prior'>, priorLabel: string): string {
	return `${priorLabel}: ${percent(yoy.prior)}`;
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
