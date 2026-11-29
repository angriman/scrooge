import { color, type Slot } from '#lib/design/data.js';
import { sum } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type {
	Amount,
	Day,
	PortfolioAccountChoice,
	PortfolioAccountKind,
	PortfolioPerformanceReport,
	PortfolioPerformanceResponse,
	PortfolioSlice,
	Series
} from '#lib/types.js';
import { createLazyCache, type LazyResult } from './lazy.js';
import type { Range } from './range.js';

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

export function accountsParamFor(
	choices: readonly PortfolioAccountChoice[],
	selected: ReadonlySet<string>
): string | null {
	if (!choices.length) return null;
	const isDefault = choices.every((choice) => selected.has(choice.key) === choice.default_included);
	if (isDefault) return null;
	if (selected.size === 0) return 'none';
	if (selected.size === choices.length) return '*';
	return choices
		.filter((choice) => selected.has(choice.key))
		.map((choice) => choice.key)
		.join('|');
}

export function accountsButtonLabel(
	choices: readonly PortfolioAccountChoice[],
	multiplePeople: boolean
): string {
	if (!choices.length) return t('overview.perfAccountsButton');
	const active = choices.filter((choice) => choice.included);
	const isDefault = choices.every((choice) => choice.included === choice.default_included);
	if (isDefault) return t('overview.perfAccountsButton');
	if (active.length === 0) return t('overview.perfAccountsNone');
	if (active.length === 1) {
		const only = active[0];
		return multiplePeople ? `${only.name} (${only.owner})` : only.name;
	}
	return t('overview.perfAccountsCount', { selected: active.length, total: choices.length });
}

export function accountKindLabel(kind: PortfolioAccountKind): string {
	switch (kind) {
		case 'investment':
			return t('overview.perfKindInvestment');
		case 'pillar3a':
			return t('overview.perfKindPillar3a');
		case 'bank':
			return t('overview.perfKindBank');
		case 'pillar2':
			return t('overview.perfKindPillar2');
		case 'card':
			return t('overview.perfKindCard');
	}
}

export function topSlices(slices: readonly PortfolioSlice[], top: number): PortfolioSlice[] {
	const limit = clampTop(top);
	if (slices.length <= limit) return [...slices];
	const kept = slices.slice(0, limit);
	const rest = slices.slice(limit);
	const length = rest[0]?.values.length ?? 0;
	const values: Amount[] = [];
	for (let idx = 0; idx < length; idx++) {
		values.push(sum(rest.map((item) => item.values[idx])));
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
		values
	};
	return [...kept, others];
}

function baseHoldingLabel(slice: PortfolioSlice): string {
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
			return t('overview.perfTrading');
		case 'cash':
			return t('overview.perfCash');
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
			const duplicateBase =
				allSlices.filter((other) => other.kind === 'holding' && baseHoldingLabel(other) === base)
					.length > 1;
			return duplicateBase && slice.currency ? `${base} (${slice.currency})` : base;
		}
	}
}

export function sliceColors(slices: readonly PortfolioSlice[]): Map<string, string> {
	const assigned = new Map<string, string>();
	let slotIndex = 0;
	for (const slice of slices) {
		if (slice.kind === 'others') {
			assigned.set(slice.key, 'var(--data-other)');
		} else {
			assigned.set(slice.key, color(slotIndex < 8 ? ((slotIndex + 1) as Slot) : null));
			slotIndex += 1;
		}
	}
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

export function shownTwr(
	report: PortfolioPerformanceReport,
	slices: readonly PortfolioSlice[],
	hidden: ReadonlySet<string>
): { twr: Amount | null; twrSince: Day | null } {
	if (hidden.size === 0) {
		return {
			twr: report.totals?.twr ?? null,
			twrSince: report.totals?.twr_since ?? null
		};
	}
	const visible = slices.filter((slice) => !hidden.has(slice.key));
	if (visible.length === 1) {
		return {
			twr: visible[0].twr,
			twrSince: visible[0].twr_since
		};
	}
	return { twr: null, twrSince: null };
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
	return { peek: cache.peek, load: cache.load, clear: cache.clear };
}
