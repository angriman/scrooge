// The names the cash flow is cut by, as the API sends them and as the page says them.

import { stableColorMap } from '#lib/design/data.js';
import { day, dayOfYear } from '#lib/format/date.js';
import { t } from '#lib/i18n/index.svelte.js';
import { trailingFrom } from '#lib/investments/income.js';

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

/** Label for an API-offered range pill (`{ key, label }`). */
export function rangePillLabel(range: { key?: string; label: string }): string {
	const id = range.key ?? range.label;
	if (id === '1m') return t('range.1m');
	if (id === '6m') return t('range.6m');
	if (id === '1y' || id === '12m' || id === 'Last 12 months') return t('range.1y');
	if (id === 'ytd' || id === 'Year to date') return t('range.ytd');
	if (id === 'all' || id === 'All') return t('range.all');
	return range.label;
}

function monthsBackFrom(through: string, back: number): string {
	const [year, month] = through.split('-').map(Number);
	const index = year * 12 + (month - 1) - back;
	return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, '0')}-01`;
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
	if (label === '1m') {
		if (!clamped(through ? monthsBackFrom(through, 0) : null)) return t('cashflow.inLastMonth');
	} else if (label === '6m') {
		if (!clamped(through ? monthsBackFrom(through, 5) : null)) return t('cashflow.inLast6m');
	} else if (label === '1y' || label === '12m' || label === 'Last 12 months') {
		if (!clamped(through ? trailingFrom(through) : null)) return t('cashflow.inLast12m');
	} else if (label === 'ytd' || label === 'Year to date') {
		const year = (through ?? first)?.slice(0, 4);
		if (!clamped(year ? `${year}-01-01` : null)) return t('cashflow.inThisYear');
	} else if (label === 'all' || label === 'All') {
		return t('cashflow.inAll');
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

function presetForLead(
	label: string | null,
	first: string | null,
	through: string | null
): { nominal: string | null; period: string } | null {
	if (label === '1m') {
		return { nominal: through ? monthsBackFrom(through, 0) : null, period: t('range.pastMonth') };
	}
	if (label === '6m') {
		return { nominal: through ? monthsBackFrom(through, 5) : null, period: t('range.past6Months') };
	}
	if (label === '1y' || label === '12m' || label === 'Last 12 months') {
		return { nominal: through ? trailingFrom(through) : null, period: t('range.pastYear') };
	}
	if (label === 'ytd' || label === 'Year to date') {
		const year = (through ?? first)?.slice(0, 4);
		return { nominal: year ? `${year}-01-01` : null, period: t('range.yearToDate') };
	}
	if (label === 'all' || label === 'All') {
		return { nominal: null, period: t('range.all') };
	}
	return null;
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
	const effectiveLast = last && through ? (last > through ? through : last) : (last ?? through);
	const span =
		first && effectiveLast && first <= effectiveLast ? formatDateSpan(first, effectiveLast) : null;

	if (label && /^\d{4}$/.test(label)) {
		if (first === `${label}-01-01` && effectiveLast === `${label}-12-31`) return label;
		return span ?? label;
	}

	const preset = presetForLead(label, first, through);
	if (preset) {
		const clamped = Boolean(first && preset.nominal && first > preset.nominal);
		if (!clamped) {
			return span
				? t('cashflow.rangeWithDates', { period: preset.period, dates: span })
				: preset.period;
		}
		if (span) return span;
		return first ? t('range.sinceDay', { date: day(first) }) : preset.period;
	}

	if (span) return span;
	if (first) return t('range.sinceDay', { date: day(first) });
	return label || t('cashflow.overMonths');
}
