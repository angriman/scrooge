// The filter of the transactions page, as its address has it: the fields `/api/transactions`
// reads, what each is called on a chip, and the periods a chip offers.

import { addDays, day, month } from '#lib/format/date.js';
import { difference } from '#lib/format/number.js';
import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
import { expandBound, parseIsoDay } from '#lib/ui/dateRange.js';
import type { Address } from '#lib/view.js';

/** The fields of the address the API filters by (`owner` is the header's). */
export const FIELDS = [
	'text',
	'from',
	'to',
	'booking',
	'account',
	'accounts',
	'category',
	'merchant',
	'kind',
	'direction',
	'min',
	'max',
	'exclude_transfers'
] as const;

const FALSY_FLAGS = new Set(['0', 'false', 'no', 'off']);

/** Whether a boolean URL query flag (`exclude_transfers`) is enabled: absent, blank, or
 * explicitly falsy (`0`, `false`, `no`, `off`) is false; any other non-empty value is true. */
export function isFlagEnabled(value: string | null | undefined): boolean {
	const trimmed = value?.trim();
	return Boolean(trimmed) && !FALSY_FLAGS.has(trimmed!.toLowerCase());
}

/** What a kind of row is called where it is chosen. */
const KIND_KEYS: Readonly<Record<string, MessageKey>> = {
	expense: 'transactions.kindExpense',
	income: 'transactions.kindIncome',
	transfer: 'transactions.kindTransfer',
	internal: 'transactions.kindInternal',
	fx: 'transactions.kindFx',
	trading: 'transactions.kindTrading',
	security_trade: 'transactions.kindSecurityTrade',
	commission: 'transactions.kindCommission',
	interest: 'transactions.kindInterest',
	dividend: 'transactions.kindDividends',
	tax: 'transactions.kindTax'
};

/** Split a comma-separated `kind` query param into unique, non-empty kind tokens in order. */
export function parseKinds(raw: string | null | undefined): string[] {
	if (!raw) return [];
	const seen = new Set<string>();
	const out: string[] = [];
	for (const part of raw.split(',')) {
		const clean = part.trim();
		if (!clean || seen.has(clean)) continue;
		seen.add(clean);
		out.push(clean);
	}
	return out;
}

/** Serialize selected kinds into a comma-separated query param ordered by canonical `kinds`
 * (preserving any trailing unknown values), or `null` when empty. */
export function serializeKinds(
	selected: Iterable<string>,
	kinds: readonly string[]
): string | null {
	const remaining = new Set<string>();
	for (const item of selected) {
		const clean = item.trim();
		if (clean) remaining.add(clean);
	}
	if (remaining.size === 0) return null;
	const ordered: string[] = [];
	for (const kind of kinds) {
		if (!remaining.has(kind)) continue;
		ordered.push(kind);
		remaining.delete(kind);
	}
	for (const extra of remaining) ordered.push(extra);
	return ordered.join(',');
}

/** Toggle `target` in the active comma-separated `kind` filter, returning the serialized param
 * (ordered by `kinds`) or `null` when none remain selected. */
export function toggleKind(
	current: string | null | undefined,
	target: string,
	kinds: readonly string[]
): string | null {
	const next = new Set(parseKinds(current));
	const cleanTarget = target.trim();
	if (!cleanTarget) return serializeKinds(next, kinds);
	if (next.has(cleanTarget)) next.delete(cleanTarget);
	else next.add(cleanTarget);
	return serializeKinds(next, kinds);
}

function singleKindName(kind: string): string {
	return kind in KIND_KEYS
		? t(KIND_KEYS[kind])
		: kind.charAt(0).toUpperCase() + kind.slice(1).replaceAll('_', ' ');
}

export function kindName(kind: string): string {
	if (kind.includes(',')) return parseKinds(kind).map(singleKindName).join(', ');
	const clean = kind.trim();
	return clean ? singleKindName(clean) : '';
}

/** The kinds of account the rows can be cut to (`accounts`), as the API names them
 * (`query.ACCOUNTS`), and what each is called on its chip. */
export const ACCOUNT_KINDS = [
	{ value: 'broker', label: 'Broker accounts' },
	{ value: 'bank', label: 'Bank accounts' },
	{ value: 'card', label: 'Cards' }
] as const;

const ACCOUNT_KIND_KEYS: Readonly<Record<(typeof ACCOUNT_KINDS)[number]['value'], MessageKey>> = {
	broker: 'transactions.accountsBroker',
	bank: 'transactions.accountsBank',
	card: 'transactions.accountsCard'
};

/** The account kind filter choices in the active language. */
export function accountKindOptions(): { value: string; label: string }[] {
	return ACCOUNT_KINDS.map((kind) => ({
		value: kind.value,
		label: t(ACCOUNT_KIND_KEYS[kind.value])
	}));
}

export function accountsName(value: string): string {
	return value in ACCOUNT_KIND_KEYS
		? t(ACCOUNT_KIND_KEYS[value as keyof typeof ACCOUNT_KIND_KEYS])
		: value;
}

/** Money direction choices (`direction`), as `/api/transactions` reads them. */
export const DIRECTIONS = [
	{ value: 'in', label: 'Money in' },
	{ value: 'out', label: 'Money out' }
] as const;

const DIRECTION_KEYS: Readonly<Record<(typeof DIRECTIONS)[number]['value'], MessageKey>> = {
	in: 'transactions.directionIn',
	out: 'transactions.directionOut'
};

/** The direction filter choices in the active language. */
export function directionOptions(): { value: string; label: string }[] {
	return DIRECTIONS.map((dir) => ({
		value: dir.value,
		label: t(DIRECTION_KEYS[dir.value])
	}));
}

export function directionName(value: string): string {
	const key = value.toLowerCase();
	return key in DIRECTION_KEYS ? t(DIRECTION_KEYS[key as keyof typeof DIRECTION_KEYS]) : value;
}

/** What the transactions can be cut to that a context is shown for, above the list. */
export const DIMENSIONS = ['category', 'merchant', 'account'] as const;

/** The one dimension the filter cuts the transactions to, with its value; null when it cuts
 * them to none of them, or to more than one. */
export function dimension(
	url: Address
): { name: (typeof DIMENSIONS)[number]; value: string } | null {
	const set = DIMENSIONS.filter((name) => url.searchParams.get(name));
	return set.length === 1 ? { name: set[0], value: url.searchParams.get(set[0]) ?? '' } : null;
}

/** Whether any of the filter's fields is set: the page shows everything otherwise. */
export function filtered(url: Address): boolean {
	return FIELDS.some((name) => {
		const value = url.searchParams.get(name);
		return name === 'exclude_transfers' ? isFlagEnabled(value) : Boolean(value);
	});
}

export interface Period {
	label: string;
	from: string;
	to: string;
}

const pad = (n: number) => String(n).padStart(2, '0');

/** The periods offered, counted from `today` (ISO): its month, the one before, rolling 30/90-day
 * spans, the trailing 12 months, its year, and the one before. `from` and `to` are written as
 * the API reads them: a month, a year, or an ISO day. */
export function periods(today: string): Period[] {
	const year = Number(today.slice(0, 4));
	const at = Number(today.slice(5, 7));
	const thisMonth = today.slice(0, 7);
	const before = at === 1 ? `${year - 1}-12` : `${year}-${pad(at - 1)}`;
	const twelve = at === 12 ? `${year}-01` : `${year - 1}-${pad(at + 1)}`;
	return [
		{ label: t('transactions.periodThisMonth'), from: thisMonth, to: thisMonth },
		{ label: t('transactions.periodLastMonth'), from: before, to: before },
		{ label: t('transactions.periodLast30d'), from: addDays(today, -29), to: today },
		{ label: t('transactions.periodLast90d'), from: addDays(today, -89), to: today },
		{ label: t('transactions.periodLast12m'), from: twelve, to: thisMonth },
		{ label: t('transactions.periodThisYear'), from: String(year), to: String(year) },
		{ label: t('transactions.periodLastYear'), from: String(year - 1), to: String(year - 1) }
	];
}

/** Expand URL period bounds (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`) to concrete ISO days for the
 * calendar and text fields while preserving open-ended empty bounds. */
export function hydratePeriodBounds(from: string, to: string): { from: string; to: string } {
	return {
		from: expandBound(from, 'start'),
		to: expandBound(to, 'end')
	};
}

/** Whether active URL bounds match an offered preset — either literally (`2026` / `2026`) or
 * after expanding compact bounds into full ISO days (`2026-01-01` / `2026-12-31`). */
export function matchesPeriodPreset(offered: Period, from: string, to: string): boolean {
	if (from === offered.from && to === offered.to) return true;
	const active = hydratePeriodBounds(from, to);
	const preset = hydratePeriodBounds(offered.from, offered.to);
	return (
		Boolean(active.from && active.to) && active.from === preset.from && active.to === preset.to
	);
}

/** Pick at most one active preset for the current URL bounds, preferring an exact match so
 * overlapping presets (e.g. *Last 12 months* and *This year* in December) never both highlight. */
export function activePeriodPreset(
	offered: readonly Period[],
	from: string,
	to: string
): Period | null {
	return (
		offered.find((preset) => preset.from === from && preset.to === to) ??
		offered.find((preset) => matchesPeriodPreset(preset, from, to)) ??
		null
	);
}

export type PeriodValidationError = 'invalidFrom' | 'invalidTo' | 'invertedRange';

export interface PeriodDraftValidation {
	ok: boolean;
	from: string;
	to: string;
	fromInvalid: boolean;
	toInvalid: boolean;
	error: PeriodValidationError | null;
}

/** Validate manual `From` / `To` ISO-day draft inputs: empty bounds are allowed (open-ended),
 * impossible calendar dates (e.g. `2026-02-30`) and `From > To` are rejected. */
export function validatePeriodDraft(from: string, to: string): PeriodDraftValidation {
	const cleanFrom = from.trim();
	const cleanTo = to.trim();
	const parsedFrom = cleanFrom ? parseIsoDay(cleanFrom) : null;
	const parsedTo = cleanTo ? parseIsoDay(cleanTo) : null;
	const fromInvalid = Boolean(cleanFrom && !parsedFrom);
	const toInvalid = Boolean(cleanTo && !parsedTo);

	if (fromInvalid) {
		return {
			ok: false,
			from: cleanFrom,
			to: cleanTo,
			fromInvalid: true,
			toInvalid,
			error: 'invalidFrom'
		};
	}
	if (toInvalid) {
		return {
			ok: false,
			from: cleanFrom,
			to: cleanTo,
			fromInvalid: false,
			toInvalid: true,
			error: 'invalidTo'
		};
	}
	if (parsedFrom && parsedTo && parsedFrom.compare(parsedTo) > 0) {
		return {
			ok: false,
			from: cleanFrom,
			to: cleanTo,
			fromInvalid: true,
			toInvalid: true,
			error: 'invertedRange'
		};
	}
	return {
		ok: true,
		from: cleanFrom,
		to: cleanTo,
		fromInvalid: false,
		toInvalid: false,
		error: null
	};
}

/** `2026-09` as `Sep 2026`, `2026` as itself, a day as `15 Sep 2026`. */
function written(text: string): string {
	if (/^\d{4}$/.test(text)) return text;
	if (/^\d{4}-\d{2}$/.test(text)) return month(`${text}-01`);
	return parseIsoDay(text) ? day(text) : text;
}

/** What the period chip says: a period it offers by its name, any other by its ends. */
export function periodName(from: string, to: string, today: string): string | null {
	if (!from && !to) return null;
	const offered = periods(today).find((period) => period.from === from && period.to === to);
	if (offered) return offered.label;
	if (from === to) return written(from);
	if (!to) return t('transactions.periodSince', { date: written(from) });
	if (!from) return t('transactions.periodUpTo', { date: written(to) });
	return t('transactions.periodFromTo', { from: written(from), to: written(to) });
}

export type AmountValidationError = 'invalidAmount' | 'invertedRange';

export interface AmountDraftValidation {
	ok: boolean;
	min: string;
	max: string;
	minInvalid: boolean;
	maxInvalid: boolean;
	error: AmountValidationError | null;
}

// An amount as the API reads it: digits, optional decimal fraction, apostrophes or commas
// between thousands.
const AMOUNT_PATTERN = /^\d[\d',]*(\.\d+)?$/;

const normalizeAmount = (text: string) => text.trim().replaceAll('’', "'");
const stripGrouping = (text: string) => text.replaceAll("'", '').replaceAll(',', '');

/** Validate manual `At least` / `Up to` amount filter bounds: empty bounds are allowed
 * (open-ended); malformed inputs and `At least > Up to` are rejected without float precision
 * loss. */
export function validateAmountDraft(least: string, most: string): AmountDraftValidation {
	const min = normalizeAmount(least);
	const max = normalizeAmount(most);
	const minInvalid = Boolean(min && !AMOUNT_PATTERN.test(min));
	const maxInvalid = Boolean(max && !AMOUNT_PATTERN.test(max));

	if (minInvalid || maxInvalid) {
		return { ok: false, min, max, minInvalid, maxInvalid, error: 'invalidAmount' };
	}
	if (min && max && difference(stripGrouping(max), stripGrouping(min)).startsWith('-')) {
		return { ok: false, min, max, minInvalid: true, maxInvalid: true, error: 'invertedRange' };
	}
	return { ok: true, min, max, minInvalid: false, maxInvalid: false, error: null };
}

/** Focus `el` on non-coarse-pointer devices (desktop/trackpad) so clearing a search box lets
 * keyboard users keep typing without forcing the mobile soft keyboard back open. */
export function focusIfFinePointer(el: HTMLElement | null): void {
	if (!el) return;
	if (
		typeof window !== 'undefined' &&
		typeof window.matchMedia === 'function' &&
		window.matchMedia('(pointer: coarse)').matches
	) {
		return;
	}
	el.focus({ preventScroll: true });
}

/** What the API sums the rows without a category as (`query.TRANSFERS`): money between one's
 * own accounts, which is neither spent nor earned. */
export const TRANSFERS = 'Transfers';
