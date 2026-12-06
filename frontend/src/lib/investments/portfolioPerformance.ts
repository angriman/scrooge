import {
	assetColor,
	BENCHMARK_SLOTS,
	benchmarkColor,
	color,
	stableColorMap,
	type Slot
} from '#lib/design/data.js';
import { signed, sum } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import { createLazyCache, type LazyResult } from '#lib/overview/lazy.js';
import type { Range } from '#lib/period.js';
import type {
	Amount,
	Day,
	PortfolioAccountChoice,
	PortfolioAccountKind,
	PortfolioBaseline,
	PortfolioPerformanceReport,
	PortfolioPerformanceResponse,
	PortfolioSlice,
	Series
} from '#lib/types.js';

export const PERF_BREAKDOWNS = ['holding', 'account', 'total'] as const;
export type PerfBreakdown = (typeof PERF_BREAKDOWNS)[number];
export const DEFAULT_PERF_BREAKDOWN: PerfBreakdown = 'holding';

export const DEFAULT_TOP = 5;
export const MIN_TOP = 1;
export const MAX_TOP = 50;
export const TOP_PRESETS = [3, 5, 8, 10] as const;

const ISIN = /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/;

export function clampTop(value: number): number {
	if (!Number.isFinite(value)) return DEFAULT_TOP;
	return Math.min(MAX_TOP, Math.max(MIN_TOP, Math.trunc(value)));
}

export function parseTop(raw: string | null): number {
	if (!raw || !/^\d+$/.test(raw.trim())) return DEFAULT_TOP;
	return clampTop(Number(raw.trim()));
}

export function topParam(top: number): string | null {
	const clamped = clampTop(top);
	return clamped === DEFAULT_TOP ? null : String(clamped);
}

export function sanitizeAccountsParam(raw: string | null, owner: string | null): string | null {
	const trimmed = raw?.trim() ?? '';
	if (!trimmed) return null;
	if (trimmed === '*' || trimmed === 'none') return trimmed;
	const tokens = trimmed
		.split('|')
		.map((part) => part.trim())
		.filter(Boolean);
	if (!tokens.length) return null;
	if (!owner) return tokens.join('|');
	const kept = tokens.filter((token) => !token.includes(':') || token.startsWith(`${owner}:`));
	return kept.length ? kept.join('|') : null;
}

export type ChoiceState = 'checked' | 'mixed' | 'unchecked';

export function choiceState(choice: PortfolioAccountChoice): ChoiceState {
	const subs = choice.sub_accounts;
	if (subs && subs.length > 1) {
		const count = subs.filter((sub) => sub.included).length;
		if (count === 0) return 'unchecked';
		if (count === subs.length) return 'checked';
		return 'mixed';
	}
	return choice.included ? 'checked' : 'unchecked';
}

export function selectedLeafKeys(choices: readonly PortfolioAccountChoice[]): Set<string> {
	const keys = new Set<string>();
	for (const choice of choices) {
		const subs = choice.sub_accounts;
		if (subs && subs.length > 1) {
			for (const sub of subs) {
				if (sub.included) keys.add(sub.key);
			}
		} else if (choice.included) {
			keys.add(choice.key);
		}
	}
	return keys;
}

export function isDefaultSelection(choices: readonly PortfolioAccountChoice[]): boolean {
	return choices.every(
		(choice) => choiceState(choice) === (choice.default_included ? 'checked' : 'unchecked')
	);
}

export function isAllSelection(choices: readonly PortfolioAccountChoice[]): boolean {
	return choices.length > 0 && choices.every((choice) => choiceState(choice) === 'checked');
}

export function accountsParamFor(
	choices: readonly PortfolioAccountChoice[],
	selected: ReadonlySet<string>
): string | null {
	if (!choices.length) return null;
	const tokens: string[] = [];
	let allSelected = true;
	let noneSelected = true;
	let matchesDefault = true;

	for (const choice of choices) {
		const subs = choice.sub_accounts;
		if (subs && subs.length > 1) {
			const picked = selected.has(choice.key) ? subs : subs.filter((sub) => selected.has(sub.key));
			const full = picked.length === subs.length;
			const empty = picked.length === 0;
			if (!full) allSelected = false;
			if (!empty) noneSelected = false;
			if ((choice.default_included && !full) || (!choice.default_included && !empty)) {
				matchesDefault = false;
			}
			if (full) tokens.push(choice.key);
			else tokens.push(...picked.map((sub) => sub.key));
		} else {
			const active = selected.has(choice.key);
			if (!active) allSelected = false;
			if (active) noneSelected = false;
			if (active !== choice.default_included) matchesDefault = false;
			if (active) tokens.push(choice.key);
		}
	}

	if (matchesDefault) return null;
	if (noneSelected) return 'none';
	if (allSelected) return '*';
	return tokens.join('|');
}

export function accountsButtonLabel(
	choices: readonly PortfolioAccountChoice[],
	multiplePeople: boolean
): string {
	if (!choices.length) return t('investments.perfAccountsButton');
	if (isDefaultSelection(choices)) return t('investments.perfAccountsButton');
	const active = choices.filter((choice) => choiceState(choice) !== 'unchecked');
	if (active.length === 0) return t('investments.perfAccountsNone');
	if (active.length === 1) {
		const only = active[0];
		const subs = only.sub_accounts;
		if (subs && subs.length > 1) {
			const picked = subs.filter((sub) => sub.included);
			if (picked.length === 1) {
				return multiplePeople ? `${picked[0].name} (${only.owner})` : picked[0].name;
			}
			if (picked.length < subs.length) {
				const parentLabel = multiplePeople ? `${only.name} (${only.owner})` : only.name;
				return t('investments.perfAccountPartial', {
					name: parentLabel,
					selected: picked.length,
					total: subs.length
				});
			}
		}
		return multiplePeople ? `${only.name} (${only.owner})` : only.name;
	}
	return t('investments.perfAccountsCount', { selected: active.length, total: choices.length });
}

export function accountKindLabel(kind: PortfolioAccountKind): string {
	switch (kind) {
		case 'investment':
			return t('investments.perfKindInvestment');
		case 'pillar3a':
			return t('investments.perfKindPillar3a');
		case 'bank':
			return t('investments.perfKindBank');
		case 'pillar2':
			return t('investments.perfKindPillar2');
		case 'card':
			return t('investments.perfKindCard');
	}
}

export function topSlices(slices: readonly PortfolioSlice[], top: number): PortfolioSlice[] {
	const limit = clampTop(top);
	if (slices.length <= limit) return [...slices];
	const kept = slices.slice(0, limit);
	const rest = slices.slice(limit);
	const length = rest[0]?.values.length ?? 0;
	const values: Amount[] = [];
	const contributions: Amount[] = [];
	for (let idx = 0; idx < length; idx++) {
		values.push(sum(rest.map((item) => item.values[idx])));
		contributions.push(sum(rest.map((item) => item.contributions[idx] ?? '0')));
	}
	const others: PortfolioSlice = {
		key: 'others',
		kind: 'others',
		name: 'Others',
		symbol: null,
		asset: null,
		currency: null,
		owner: null,
		gain: values.at(-1) ?? '0.00',
		twr: null,
		twr_since: null,
		values,
		returns: [],
		contributions
	};
	return [...kept, others];
}

const COMPACT_ISIN_MAX = 22;

/** Append a disambiguating ISIN tail (`(…1234)`), shortening a long prefix first so `SeriesLegend`’s
 * `max-w-44` truncation never clips the distinguishing suffix. */
export function compactIsinLabel(base: string, isin: string, maxLength = COMPACT_ISIN_MAX): string {
	const suffix = ` (…${isin.slice(-4)})`;
	if (base.length + suffix.length <= maxLength) return `${base}${suffix}`;
	const headLength = Math.max(1, maxLength - suffix.length - 1);
	return `${base.slice(0, headLength).trimEnd()}…${suffix}`;
}

function baseHoldingLabel(slice: PortfolioSlice): string {
	// Every option on one underlying is a single slice, kept apart from its shares.
	if (slice.asset === 'Options' && slice.symbol) {
		return t('investments.perfOptionsOf', { symbol: slice.symbol });
	}
	if (slice.symbol && ISIN.test(slice.symbol) && slice.name) return slice.name;
	return slice.symbol ?? slice.name;
}

export function sliceLabel(
	slice: PortfolioSlice,
	allSlices: readonly PortfolioSlice[],
	multiplePeople: boolean
): string {
	switch (slice.kind) {
		case 'bills':
			return t('asset.Bills');
		case 'trading':
			return t('investments.perfTrading');
		case 'interest':
			return t('investments.perfInterest');
		case 'fees':
			return t('investments.perfFees');
		case 'cash':
			return t('investments.perfCash');
		case 'others':
			return t('cashflow.others');
		case 'account': {
			const duplicateName =
				allSlices.filter((other) => other.kind === 'account' && other.name === slice.name).length >
				1;
			return (multiplePeople || duplicateName) && slice.owner
				? `${slice.name} (${slice.owner})`
				: slice.name;
		}
		case 'holding': {
			const base = baseHoldingLabel(slice);
			const sameBase = allSlices.filter(
				(other) => other.kind === 'holding' && baseHoldingLabel(other) === base
			);
			if (sameBase.length > 1) {
				const sameCurrency = sameBase.filter((other) => other.currency === slice.currency);
				if (sameCurrency.length === 1 && slice.currency) return `${base} (${slice.currency})`;
				if (slice.symbol && ISIN.test(slice.symbol)) {
					return compactIsinLabel(base, slice.symbol);
				}
				return slice.currency ? `${base} (${slice.currency})` : base;
			}
			// Two long fund names sharing the same 20+ character prefix truncate identically in
			// compact legends; shorten the prefix before appending the distinguishing ISIN tail.
			if (base.length > 26 && slice.symbol && ISIN.test(slice.symbol)) {
				const prefix = base.slice(0, 22);
				const colliding = allSlices.some(
					(other) =>
						other.kind === 'holding' &&
						other.key !== slice.key &&
						baseHoldingLabel(other).startsWith(prefix)
				);
				if (colliding) {
					return compactIsinLabel(base, slice.symbol);
				}
			}
			return base;
		}
	}
}

export function sliceColors(slices: readonly PortfolioSlice[]): Map<string, string> {
	const preferred = new Map<string, string>();
	const namedKeys: string[] = [];
	for (const slice of slices) {
		if (slice.kind === 'others') continue;
		namedKeys.push(slice.key);
		if (slice.kind === 'cash') {
			preferred.set(slice.key, assetColor('Cash'));
		} else if (slice.asset) {
			preferred.set(slice.key, assetColor(slice.asset));
		}
	}
	const assigned = stableColorMap(namedKeys, preferred);
	for (const slice of slices) {
		if (slice.kind === 'others') assigned.set(slice.key, 'var(--data-other)');
	}
	return assigned;
}

/** Semantic tokens that share a palette hue with a categorical `--data-*` slot in both themes. */
const SEMANTIC_COLLISIONS: Readonly<Record<string, Slot>> = {
	'var(--asset-pillar-3a)': 2,
	'var(--asset-cash)': 3,
	'var(--liquidity-frozen)': 7,
	'var(--asset-options)': 8
};

/** Assign dashed benchmark overlay colours in Attribution mode without colliding with any slice’s
 * colour (including semantic `--asset-*` / `--liquidity-*` tokens that share a `--data-*` hue). */
export function attributionOverlayColors(
	baselines: readonly Pick<PortfolioBaseline, 'key'>[],
	usedSliceColors: ReadonlyMap<string, string>
): Map<string, string> {
	const reserved = new Set<string>();
	for (const token of usedSliceColors.values()) {
		if (token === 'var(--data-other)') continue;
		reserved.add(token);
		const colliding = SEMANTIC_COLLISIONS[token];
		if (colliding) reserved.add(color(colliding));
	}

	const candidates: readonly Slot[] = [...BENCHMARK_SLOTS, 1];
	const assigned = new Map<string, string>();
	baselines.forEach((baseline, index) => {
		const preferred = benchmarkColor(index);
		if (!reserved.has(preferred)) {
			assigned.set(baseline.key, preferred);
			reserved.add(preferred);
			return;
		}
		const free = candidates.map((slot) => color(slot)).find((token) => !reserved.has(token));
		const chosen = free ?? preferred;
		assigned.set(baseline.key, chosen);
		reserved.add(chosen);
	});
	return assigned;
}

export function toChartSeries(
	report: PortfolioPerformanceReport,
	by: PerfBreakdown,
	top: number
): { series: Series; slices: PortfolioSlice[] } {
	const rawSlices = by === 'total' ? [] : by === 'account' ? report.by_account : report.by_holding;
	const slices = by === 'total' ? [] : topSlices(rawSlices, top);
	return {
		slices,
		series: {
			currency: report.currency,
			first: report.base,
			total: report.values,
			arrived: {},
			parts: slices.map((slice) => ({
				name: slice.key,
				values: slice.values,
				arrived: {}
			})),
			notes: report.notes
		}
	};
}

export function shownTwrAt(
	report: PortfolioPerformanceReport,
	slices: readonly PortfolioSlice[],
	hidden: ReadonlySet<string>,
	index: number | null
): { twr: Amount | null; twrSince: Day | null } {
	if (hidden.size === 0) {
		return {
			twr: index === null ? (report.totals?.twr ?? null) : (report.returns[index] ?? null),
			twrSince: report.totals?.twr_since ?? null
		};
	}
	const visible = slices.filter((slice) => !hidden.has(slice.key));
	if (visible.length === 1) {
		const only = visible[0];
		return {
			twr: index === null ? only.twr : (only.returns[index] ?? null),
			twrSince: only.twr_since
		};
	}
	return { twr: null, twrSince: null };
}

/** `+3.2 pp`: what `slice` added to the portfolio's return by day `index`, or undefined on a
 * day the portfolio has no return. */
export function contributionAt(
	report: PortfolioPerformanceReport,
	slice: PortfolioSlice,
	index: number
): string | undefined {
	const points = slice.contributions[index];
	if (points === undefined || (report.returns[index] ?? null) === null) return undefined;
	return t('investments.points', { value: signed(points, 1) });
}

export function shownTwr(
	report: PortfolioPerformanceReport,
	slices: readonly PortfolioSlice[],
	hidden: ReadonlySet<string>
): { twr: Amount | null; twrSince: Day | null } {
	return shownTwrAt(report, slices, hidden, null);
}

export function perfCacheKey(
	range: Range,
	accounts: string | null,
	compare: string | null = null
): string {
	return `${range}\n${accounts ?? ''}\n${compare ?? ''}`;
}

export interface PortfolioPerfLoader {
	peek(key: string): PortfolioPerformanceResponse | undefined;
	load(key: string): LazyResult<PortfolioPerformanceResponse>;
	/** Keep a response asked for elsewhere (the page's streamed first one) under `key`. */
	seed(key: string, response: PortfolioPerformanceResponse): void;
	clear(): void;
}

export function createPortfolioPerfLoader(
	fetchPerf: (
		range: Range,
		accounts: string | null,
		compare: string | null
	) => Promise<PortfolioPerformanceResponse>,
	initial?: { key: string; response: PortfolioPerformanceResponse }
): PortfolioPerfLoader {
	const cache = createLazyCache<string, PortfolioPerformanceResponse>((key) => {
		const [rawRange = '', rawAccounts = '', rawCompare = ''] = key.split('\n');
		return fetchPerf(rawRange as Range, rawAccounts || null, rawCompare || null);
	});
	if (initial) {
		cache.seed(initial.key, initial.response);
	}
	return {
		peek: cache.peek,
		load: cache.load,
		seed: (key, response) => cache.seed(key, response),
		clear: cache.clear
	};
}
