import {
	addDays,
	day,
	dayOfYear,
	daysBetween,
	daysInIsoMonth,
	shortMonth
} from '#lib/format/date.js';
import { getLanguage, t, type Language } from '#lib/i18n/index.svelte.js';
import { applyCustomRange, choose, type Preset } from '#lib/period.js';

export type StepMode = 'full' | 'month';
export type StepDirection = -1 | 1;
export type WindowKind = 'all' | 'open' | 'preset' | 'year' | 'months' | 'days';

export interface StepOption {
	value: StepMode;
	label: string;
}

export interface RangeStepperInput {
	offered: readonly Preset[];
	chosen: string;
	rawFrom: string;
	rawTo: string;
	first: string | null;
	last: string | null;
	through: string | null;
	earliest: string | null;
	stepMode: StepMode;
	byDefault?: string;
}

export interface RangeStepperState {
	kind: WindowKind;
	label: string;
	canPrev: boolean;
	canNext: boolean;
	showStepToggle: boolean;
	effectiveStep: StepMode;
	stepOptions: readonly StepOption[];
	prevAriaLabel: string;
	nextAriaLabel: string;
}

const COMPACT_MONTH_BOUND = /^\d{4}(?:-\d{2})?$/;
const YEAR_KEY = /^\d{4}$/;

function ymIndex(isoMonthOrDay: string): number {
	const year = Number(isoMonthOrDay.slice(0, 4));
	const month = Number(isoMonthOrDay.slice(5, 7));
	return year * 12 + (month - 1);
}

function formatYm(index: number): string {
	const year = Math.floor(index / 12);
	const month = (((index % 12) + 12) % 12) + 1;
	return `${String(year).padStart(4, '0')}-${String(month).padStart(2, '0')}`;
}

function monthFirstDay(ym: string): string {
	return `${ym}-01`;
}

function monthLastDay(ym: string): string {
	const year = Number(ym.slice(0, 4));
	const month = Number(ym.slice(5, 7));
	return `${ym}-${String(daysInIsoMonth(year, month)).padStart(2, '0')}`;
}

function shiftIsoDayByMonths(isoDay: string, deltaMonths: number): string {
	const year = Number(isoDay.slice(0, 4));
	const month = Number(isoDay.slice(5, 7));
	const dateNum = Number(isoDay.slice(8, 10));
	const targetYm = formatYm(year * 12 + (month - 1) + deltaMonths);
	const targetYear = Number(targetYm.slice(0, 4));
	const targetMonth = Number(targetYm.slice(5, 7));
	const clampedDay = Math.min(dateNum, daysInIsoMonth(targetYear, targetMonth));
	return `${targetYm}-${String(clampedDay).padStart(2, '0')}`;
}

function isMonthAlignedWindow(
	chosen: string,
	rawFrom: string,
	rawTo: string,
	first: string,
	last: string
): boolean {
	if (chosen !== '') return true;
	const cleanFrom = rawFrom.trim();
	const cleanTo = rawTo.trim();
	if (COMPACT_MONTH_BOUND.test(cleanFrom) && COMPACT_MONTH_BOUND.test(cleanTo)) {
		return true;
	}
	return first === monthFirstDay(first.slice(0, 7)) && last === monthLastDay(last.slice(0, 7));
}

function formatMonthSpanLabel(fromYm: string, toYm: string, language: Language): string {
	const fromYear = fromYm.slice(0, 4);
	const fromMonth = Number(fromYm.slice(5, 7));
	const toYear = toYm.slice(0, 4);
	const toMonth = Number(toYm.slice(5, 7));
	if (fromYm === toYm) {
		return `${shortMonth(fromMonth, language)} ${fromYear}`;
	}
	if (fromYear === toYear) {
		if (fromMonth === 1 && toMonth === 12) return fromYear;
		return `${shortMonth(fromMonth, language)}–${shortMonth(toMonth, language)} ${fromYear}`;
	}
	return `${shortMonth(fromMonth, language)} ${fromYear} – ${shortMonth(toMonth, language)} ${toYear}`;
}

function formatDaySpanLabel(first: string, last: string, language: Language): string {
	if (first === last) return day(first, language);
	if (first.slice(0, 4) === last.slice(0, 4)) {
		return `${dayOfYear(first, language)} – ${day(last, language)}`;
	}
	return `${day(first, language)} – ${day(last, language)}`;
}

interface AnalyzedWindow {
	kind: WindowKind;
	effectiveFirst: string | null;
	effectiveLast: string | null;
	through: string | null;
	earliest: string | null;
	startYm: number;
	endYm: number;
	throughYm: number;
	earliestYm: number | null;
	spanMonths: number;
	spanDays: number;
	yearKey: string | null;
	fullStepLabel: string | null;
	isSingleMonth: boolean;
}

function disabledWindow(kind: WindowKind, label: string): RangeStepperState {
	return {
		kind,
		label,
		canPrev: false,
		canNext: false,
		showStepToggle: false,
		effectiveStep: 'month',
		stepOptions: [],
		prevAriaLabel: t('range.stepPrevAria'),
		nextAriaLabel: t('range.stepNextAria')
	};
}

function analyzeWindow(input: RangeStepperInput): AnalyzedWindow | null {
	const { chosen, rawFrom, rawTo, first, last, through, earliest } = input;
	if (chosen === 'all' || !first || !through) return null;
	if (chosen === '' && (!rawFrom.trim() || !rawTo.trim())) return null;

	const effectiveFirst = first;
	const effectiveLast = last ?? through;
	if (effectiveFirst > effectiveLast) return null;

	const startYm = ymIndex(effectiveFirst);
	const endYm = ymIndex(effectiveLast);
	const throughYm = ymIndex(through);
	const earliestYm = earliest ? ymIndex(earliest) : null;
	const spanMonths = endYm - startYm + 1;
	const spanDays = daysBetween(effectiveFirst, effectiveLast) + 1;
	const monthAligned = isMonthAlignedWindow(chosen, rawFrom, rawTo, effectiveFirst, effectiveLast);

	if (YEAR_KEY.test(chosen)) {
		return {
			kind: 'year',
			effectiveFirst,
			effectiveLast,
			through,
			earliest,
			startYm,
			endYm,
			throughYm,
			earliestYm,
			spanMonths,
			spanDays,
			yearKey: chosen,
			fullStepLabel: t('range.stepYear'),
			isSingleMonth: false
		};
	}

	if (chosen === '1m' || chosen === '6m' || chosen === 'ytd' || chosen === '1y') {
		const isSingleMonth = chosen === '1m';
		const fullStepLabel =
			chosen === '6m'
				? t('range.stepMonths', { count: 6 })
				: chosen === '1y' || chosen === 'ytd'
					? t('range.stepYear')
					: null;
		return {
			kind: 'preset',
			effectiveFirst,
			effectiveLast,
			through,
			earliest,
			startYm,
			endYm,
			throughYm,
			earliestYm,
			spanMonths,
			spanDays,
			yearKey: null,
			fullStepLabel,
			isSingleMonth
		};
	}

	if (monthAligned) {
		const fromYm = formatYm(startYm);
		const toYm = formatYm(endYm);
		if (fromYm.slice(0, 4) === toYm.slice(0, 4) && fromYm.endsWith('-01') && toYm.endsWith('-12')) {
			return {
				kind: 'year',
				effectiveFirst,
				effectiveLast,
				through,
				earliest,
				startYm,
				endYm,
				throughYm,
				earliestYm,
				spanMonths,
				spanDays,
				yearKey: fromYm.slice(0, 4),
				fullStepLabel: t('range.stepYear'),
				isSingleMonth: false
			};
		}
		const isSingleMonth = spanMonths === 1;
		const fullStepLabel = isSingleMonth
			? null
			: spanMonths === 12
				? t('range.stepYear')
				: t('range.stepMonths', { count: spanMonths });
		return {
			kind: 'months',
			effectiveFirst,
			effectiveLast,
			through,
			earliest,
			startYm,
			endYm,
			throughYm,
			earliestYm,
			spanMonths,
			spanDays,
			yearKey: null,
			fullStepLabel,
			isSingleMonth
		};
	}

	return {
		kind: 'days',
		effectiveFirst,
		effectiveLast,
		through,
		earliest,
		startYm,
		endYm,
		throughYm,
		earliestYm,
		spanMonths,
		spanDays,
		yearKey: null,
		fullStepLabel: t('range.stepDays', { count: spanDays }),
		isSingleMonth: false
	};
}

function windowLabel(analyzed: AnalyzedWindow, language: Language): string {
	if (analyzed.kind === 'year' && analyzed.yearKey) return analyzed.yearKey;
	if (analyzed.kind === 'days' && analyzed.effectiveFirst && analyzed.effectiveLast) {
		return formatDaySpanLabel(analyzed.effectiveFirst, analyzed.effectiveLast, language);
	}
	return formatMonthSpanLabel(formatYm(analyzed.startYm), formatYm(analyzed.endYm), language);
}

function openRangeLabel(input: RangeStepperInput, language: Language): string {
	const rawFrom = input.rawFrom.trim();
	const rawTo = input.rawTo.trim();
	if (rawTo && !rawFrom && input.last) {
		return t('range.upToDay', { date: day(input.last, language) });
	}
	if (rawFrom && !rawTo && input.first) {
		return t('range.sinceDay', { date: day(input.first, language) });
	}
	if (input.first && input.last && input.first <= input.last) {
		if (isMonthAlignedWindow(input.chosen, rawFrom, rawTo, input.first, input.last)) {
			return formatMonthSpanLabel(
				formatYm(ymIndex(input.first)),
				formatYm(ymIndex(input.last)),
				language
			);
		}
		return formatDaySpanLabel(input.first, input.last, language);
	}
	if (input.first) return t('range.sinceDay', { date: day(input.first, language) });
	if (input.last) return t('range.upToDay', { date: day(input.last, language) });
	return '';
}

function canMove(
	analyzed: AnalyzedWindow,
	input: RangeStepperInput
): {
	canPrev: boolean;
	canNext: boolean;
} {
	if (
		analyzed.kind === 'days' &&
		analyzed.effectiveFirst &&
		analyzed.effectiveLast &&
		analyzed.through
	) {
		return {
			canPrev: analyzed.earliest === null ? true : analyzed.effectiveFirst > analyzed.earliest,
			canNext: analyzed.effectiveLast < analyzed.through
		};
	}
	if (analyzed.kind === 'preset' && input.chosen === 'ytd') {
		const earliestYear = analyzed.earliest ? Number(analyzed.earliest.slice(0, 4)) : null;
		const throughYear = analyzed.through ? Number(analyzed.through.slice(0, 4)) : null;
		if (input.stepMode === 'full') {
			return {
				canPrev:
					earliestYear !== null && throughYear !== null ? throughYear - 1 >= earliestYear : false,
				canNext: false
			};
		}
		return {
			canPrev: analyzed.earliestYm === null ? true : analyzed.startYm > analyzed.earliestYm,
			canNext: analyzed.endYm < analyzed.throughYm
		};
	}
	if (analyzed.kind === 'year' && analyzed.yearKey && analyzed.through) {
		const currentYear = Number(analyzed.yearKey);
		const earliestYear = analyzed.earliest ? Number(analyzed.earliest.slice(0, 4)) : null;
		const throughYear = Number(analyzed.through.slice(0, 4));
		if (input.stepMode === 'full') {
			return {
				canPrev: earliestYear === null ? true : currentYear - 1 >= earliestYear,
				canNext: currentYear < throughYear
			};
		}
	}
	return {
		canPrev: analyzed.earliestYm === null ? true : analyzed.startYm > analyzed.earliestYm,
		canNext: analyzed.endYm < analyzed.throughYm
	};
}

/** Derive UI state for the optional `RangePicker` stepper control. */
export function resolveRangeStepper(input: RangeStepperInput): RangeStepperState {
	const language = getLanguage();
	if (input.chosen === 'all') {
		return disabledWindow('all', t('range.all'));
	}
	const analyzed = analyzeWindow(input);
	if (!analyzed) {
		return disabledWindow('open', openRangeLabel(input, language));
	}

	const label = windowLabel(analyzed, language);
	const { canPrev, canNext } = canMove(analyzed, input);
	const canToggleMode =
		!analyzed.isSingleMonth && analyzed.fullStepLabel !== null && (canPrev || canNext);
	const effectiveStep: StepMode = analyzed.isSingleMonth ? 'month' : input.stepMode;
	const stepOptions: StepOption[] =
		canToggleMode && analyzed.fullStepLabel
			? [
					{ value: 'full', label: analyzed.fullStepLabel },
					{ value: 'month', label: t('range.stepMonth') }
				]
			: [];
	const activeStepLabel =
		effectiveStep === 'month'
			? t('range.stepMonth')
			: (analyzed.fullStepLabel ?? t('range.stepMonth'));

	return {
		kind: analyzed.kind,
		label,
		canPrev,
		canNext,
		showStepToggle: stepOptions.length === 2,
		effectiveStep,
		stepOptions,
		prevAriaLabel: t('range.stepPrevByAria', { step: activeStepLabel }),
		nextAriaLabel: t('range.stepNextByAria', { step: activeStepLabel })
	};
}

function canonicalizeMonthSpan(
	offered: readonly Preset[],
	through: string,
	fromYm: string,
	toYm: string,
	byDefault: string,
	preferYtd = false
): Record<string, string | null> {
	const throughYm = through.slice(0, 7);
	const throughYear = through.slice(0, 4);
	const matchesRolling = (key: string) =>
		offered.find((one) => one.key === key && one.to === '' && one.from === fromYm);
	const matchesYtd = () =>
		fromYm === `${throughYear}-01` && offered.some((one) => one.key === 'ytd');

	if (toYm === throughYm) {
		if (preferYtd && matchesYtd()) {
			return choose(offered, 'ytd', byDefault);
		}
		for (const key of ['1m', '6m', '1y']) {
			const preset = matchesRolling(key);
			if (preset) return choose(offered, preset.key, byDefault);
		}
		if (matchesYtd()) {
			return choose(offered, 'ytd', byDefault);
		}
	}

	if (fromYm.slice(0, 4) === toYm.slice(0, 4) && fromYm.endsWith('-01') && toYm.endsWith('-12')) {
		const offeredYear = offered.find((one) => one.key === fromYm.slice(0, 4));
		if (offeredYear) return choose(offered, offeredYear.key, byDefault);
	}

	const fullFirst = monthFirstDay(fromYm);
	const fullLast = monthLastDay(toYm);
	const applied = applyCustomRange(offered, fullFirst, fullLast, byDefault);
	if (applied.range !== null || applied.from !== fullFirst || applied.to !== fullLast) {
		return applied;
	}
	return { from: fromYm, to: toYm, range: null };
}

function fullMonthDelta(chosen: string, spanMonths: number): number {
	if (chosen === '1m') return 1;
	if (chosen === '6m') return 6;
	if (chosen === '1y') return 12;
	return spanMonths;
}

function stepYearWindow(
	input: RangeStepperInput,
	analyzed: AnalyzedWindow,
	direction: StepDirection,
	byDefault: string
): Record<string, string | null> | null {
	if (!analyzed.through || !analyzed.yearKey) return null;
	const throughYear = Number(analyzed.through.slice(0, 4));
	const earliestYear = analyzed.earliest ? Number(analyzed.earliest.slice(0, 4)) : null;
	const targetYear = Number(analyzed.yearKey) + direction;
	if (targetYear > throughYear) return null;
	if (earliestYear !== null && targetYear < earliestYear) return null;
	if (targetYear === throughYear) {
		const ytd = input.offered.find((one) => one.key === 'ytd');
		if (ytd) return choose(input.offered, ytd.key, byDefault);
		return { from: `${throughYear}-01`, to: formatYm(analyzed.throughYm), range: null };
	}
	return canonicalizeMonthSpan(
		input.offered,
		analyzed.through,
		`${targetYear}-01`,
		`${targetYear}-12`,
		byDefault
	);
}

function stepDayWindow(
	input: RangeStepperInput,
	analyzed: AnalyzedWindow,
	direction: StepDirection,
	effectiveStep: StepMode,
	byDefault: string
): Record<string, string | null> | null {
	if (!analyzed.effectiveFirst || !analyzed.effectiveLast || !analyzed.through) return null;
	let nextFirst =
		effectiveStep === 'full'
			? addDays(analyzed.effectiveFirst, direction * analyzed.spanDays)
			: shiftIsoDayByMonths(analyzed.effectiveFirst, direction);
	let nextLast =
		effectiveStep === 'full'
			? addDays(analyzed.effectiveLast, direction * analyzed.spanDays)
			: shiftIsoDayByMonths(analyzed.effectiveLast, direction);

	if (analyzed.earliest !== null && nextFirst < analyzed.earliest) {
		nextFirst = analyzed.earliest;
		const candidateEnd = addDays(analyzed.earliest, analyzed.spanDays - 1);
		nextLast = candidateEnd <= analyzed.through ? candidateEnd : analyzed.through;
	}
	if (nextLast > analyzed.through) {
		nextLast = analyzed.through;
		const candidateStart = addDays(analyzed.through, -(analyzed.spanDays - 1));
		nextFirst =
			analyzed.earliest !== null && candidateStart < analyzed.earliest
				? analyzed.earliest
				: candidateStart;
	}
	if (nextFirst === analyzed.effectiveFirst && nextLast === analyzed.effectiveLast) return null;

	if (
		nextFirst === monthFirstDay(nextFirst.slice(0, 7)) &&
		nextLast === monthLastDay(nextLast.slice(0, 7))
	) {
		return canonicalizeMonthSpan(
			input.offered,
			analyzed.through,
			nextFirst.slice(0, 7),
			nextLast.slice(0, 7),
			byDefault
		);
	}
	return applyCustomRange(input.offered, nextFirst, nextLast, byDefault);
}

/** Compute the URL query changes for stepping backward (`-1`) or forward (`1`), or `null` when
 * stepping is disabled or already at the history bound. */
export function stepRangeQuery(
	input: RangeStepperInput,
	direction: StepDirection
): Record<string, string | null> | null {
	const analyzed = analyzeWindow(input);
	if (!analyzed || !analyzed.through) return null;
	const { canPrev, canNext } = canMove(analyzed, input);
	if (direction === -1 && !canPrev) return null;
	if (direction === 1 && !canNext) return null;

	const byDefault = input.byDefault ?? input.offered[0]?.key ?? '';
	const effectiveStep: StepMode = analyzed.isSingleMonth ? 'month' : input.stepMode;

	if (analyzed.kind === 'preset' && input.chosen === 'ytd' && effectiveStep === 'full') {
		if (direction === 1) return null;
		const targetYear = Number(analyzed.through.slice(0, 4)) - 1;
		const earliestYear = analyzed.earliest ? Number(analyzed.earliest.slice(0, 4)) : null;
		if (earliestYear !== null && targetYear < earliestYear) return null;
		return canonicalizeMonthSpan(
			input.offered,
			analyzed.through,
			`${targetYear}-01`,
			`${targetYear}-12`,
			byDefault
		);
	}

	if (analyzed.kind === 'year' && effectiveStep === 'full') {
		return stepYearWindow(input, analyzed, direction, byDefault);
	}

	if (analyzed.kind === 'days') {
		return stepDayWindow(input, analyzed, direction, effectiveStep, byDefault);
	}

	const stepMonths =
		effectiveStep === 'month' ? 1 : fullMonthDelta(input.chosen, analyzed.spanMonths);
	const delta = direction * stepMonths;
	let nextStart = analyzed.startYm + delta;
	let nextEnd = analyzed.endYm + delta;

	if (analyzed.earliestYm !== null && nextStart < analyzed.earliestYm) {
		nextStart = analyzed.earliestYm;
		nextEnd = Math.min(analyzed.throughYm, analyzed.earliestYm + analyzed.spanMonths - 1);
	}
	if (nextEnd > analyzed.throughYm) {
		nextEnd = analyzed.throughYm;
		const candidateStart = analyzed.throughYm - analyzed.spanMonths + 1;
		nextStart =
			analyzed.earliestYm !== null ? Math.max(analyzed.earliestYm, candidateStart) : candidateStart;
	}
	if (nextStart === analyzed.startYm && nextEnd === analyzed.endYm) return null;

	return canonicalizeMonthSpan(
		input.offered,
		analyzed.through,
		formatYm(nextStart),
		formatYm(nextEnd),
		byDefault,
		input.chosen === 'ytd'
	);
}
