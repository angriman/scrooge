// The names the cash flow is cut by, as the API sends them and as the page says them.

import { stableColorMap } from '#lib/design/data.js';
import { day, dayOfYear, monthStartBack } from '#lib/format/date.js';
import { t, type MessageKey } from '#lib/i18n/index.svelte.js';

/** The income groups of `income.GROUPS`, in the order they are stacked. */
export const GROUPS = ['Work', 'Investments', 'Other'] as const;

/** The colour of an income group: shades of the colour of a gain, so that what came in never
 * wears the colour of a category of spending. */
export function incomeColor(group: string): string {
	const strength = { Work: 100, Investments: 65, Other: 35 }[group] ?? 35;
	return `color-mix(in srgb, var(--gain) ${strength}%, var(--surface-panel))`;
}

/** `spending.OTHERS` and `spending.PAID_BACK`: the rest of the categories, and what the other
 * person paid back. */
export const OTHERS = 'Others';
export const PAID_BACK = 'Paid back';

/** Canonical, rank-independent colour for each spending part in `parts`, preserving `parts`
 * order (largest first) for stacked charts and legends while keeping category colours stable
 * across date ranges. */
export function partColors(parts: readonly string[]): Map<string, string> {
	const named = parts.filter((name) => name !== OTHERS && name !== PAID_BACK);
	const stable = stableColorMap(named);
	const colors = new Map<string, string>();
	for (const name of named) {
		colors.set(name, stable.get(name) ?? 'var(--data-other)');
	}
	if (parts.includes(OTHERS)) colors.set(OTHERS, 'var(--data-other)');
	return colors;
}

/** Display label of a spending slice (`Others`, `Paid back`, or a category name). */
export function spendingPartName(name: string): string {
	if (name === OTHERS) return t('cashflow.others');
	if (name === PAID_BACK) return t('cashflow.paidBack');
	return name;
}

type PresetKey = '1m' | '6m' | '1y' | 'ytd' | 'all';

interface RangePreset {
	readonly pillKey: MessageKey;
	readonly sentenceKey: MessageKey;
	readonly leadKey: MessageKey;
	readonly nominalStart: (first: string | null, through: string | null) => string | null;
}

const RANGE_PRESET_ALIASES: Readonly<Record<string, PresetKey>> = {
	'1m': '1m',
	'6m': '6m',
	'1y': '1y',
	'12m': '1y',
	'Last 12 months': '1y',
	ytd: 'ytd',
	'Year to date': 'ytd',
	all: 'all',
	All: 'all'
};

const RANGE_PRESETS: Readonly<Record<PresetKey, RangePreset>> = {
	'1m': {
		pillKey: 'range.1m',
		sentenceKey: 'cashflow.inLastMonth',
		leadKey: 'range.pastMonth',
		nominalStart: (_first, through) => (through ? monthStartBack(through, 0) : null)
	},
	'6m': {
		pillKey: 'range.6m',
		sentenceKey: 'cashflow.inLast6m',
		leadKey: 'range.past6Months',
		nominalStart: (_first, through) => (through ? monthStartBack(through, 5) : null)
	},
	'1y': {
		pillKey: 'range.1y',
		sentenceKey: 'cashflow.inLast12m',
		leadKey: 'range.pastYear',
		nominalStart: (_first, through) => (through ? monthStartBack(through, 11) : null)
	},
	ytd: {
		pillKey: 'range.ytd',
		sentenceKey: 'cashflow.inThisYear',
		leadKey: 'range.yearToDate',
		nominalStart: (first, through) => {
			const year = (through ?? first)?.slice(0, 4);
			return year ? `${year}-01-01` : null;
		}
	},
	all: {
		pillKey: 'range.all',
		sentenceKey: 'cashflow.inAll',
		leadKey: 'range.all',
		nominalStart: () => null
	}
};

function matchRangePreset(id: string | null | undefined): RangePreset | null {
	if (!id) return null;
	const key = Object.hasOwn(RANGE_PRESET_ALIASES, id) ? RANGE_PRESET_ALIASES[id] : undefined;
	return key ? RANGE_PRESETS[key] : null;
}

/** Clamp an optional `last` ISO date against the report's `through` watermark. */
export function effectiveRangeLast(
	last: string | null | undefined,
	through: string | null | undefined
): string | null {
	if (last && through) return last > through ? through : last;
	return last ?? through ?? null;
}

/** Label for an API-offered range pill (`{ key, label }`). */
export function rangePillLabel(range: { key?: string; label: string }): string {
	const preset = matchRangePreset(range.key ?? range.label);
	return preset ? t(preset.pillKey) : range.label;
}

/** The range as the lead says it: `this year so far`, `over the last 12 months`, `in 2025`; falls
 * back to `since ...` / `from ... to ...` when a preset or year starts after its nominal start. */
export function rangeName(
	label: string | null,
	first: string | null,
	last: string | null,
	through: string | null = null
): string {
	const clamped = (nominal: string | null) => Boolean(first && nominal && first > nominal);
	const preset = matchRangePreset(label);
	if (preset) {
		if (!clamped(preset.nominalStart(first, through))) return t(preset.sentenceKey);
	} else if (label) {
		if (!clamped(/^\d{4}$/.test(label) ? `${label}-01-01` : null)) {
			return t('cashflow.inYear', { label });
		}
	}
	if (first && last && last !== through) {
		return t('cashflow.fromTo', { first: day(first), last: day(last) });
	}
	return first ? t('cashflow.sinceDay', { date: day(first) }) : t('cashflow.overMonths');
}

function formatDateSpan(first: string, last: string): string {
	if (first === last) return day(first);
	const from = first.slice(0, 4) === last.slice(0, 4) ? dayOfYear(first) : day(first);
	return t('cashflow.dateSpan', { from, to: day(last) });
}

/** Right-aligned period and concrete date span for the Cash Flow Lead card header.
 * Makes overlapping spans (such as `YTD` and `1Y` in December) self-evident while avoiding
 * redundant date repetition on full calendar years or clamped/custom spans. */
export function leadRangeLabel(
	label: string | null,
	first: string | null,
	last: string | null,
	through: string | null = null
): string {
	const effectiveLast = effectiveRangeLast(last, through);
	const span =
		first && effectiveLast && first <= effectiveLast ? formatDateSpan(first, effectiveLast) : null;

	if (label && /^\d{4}$/.test(label)) {
		if (first === `${label}-01-01` && effectiveLast === `${label}-12-31`) return label;
		return span ?? label;
	}

	const preset = matchRangePreset(label);
	if (preset) {
		const period = t(preset.leadKey);
		const nominal = preset.nominalStart(first, through);
		const clamped = Boolean(first && nominal && first > nominal);
		if (!clamped) {
			return span ? t('cashflow.rangeWithDates', { period, dates: span }) : period;
		}
		if (span) return span;
		return first ? t('range.sinceDay', { date: day(first) }) : period;
	}

	if (span) return span;
	if (first) return t('range.sinceDay', { date: day(first) });
	return label || t('cashflow.overMonths');
}
