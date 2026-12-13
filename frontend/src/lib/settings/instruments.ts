// Pure helpers for Settings -> Instruments (instruments.yaml and manual cost bases).

import type { CostBasisTarget } from '#lib/holdings/costBasis.js';
import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
import type {
	InstrumentConfigEntry,
	InstrumentTab,
	KnownInstrumentInfo,
	ManualCostEntry
} from '#lib/types.js';

const KIND_TO_ASSET: Record<string, string> = {
	etf: 'ETFs',
	stock: 'Stocks',
	fund: 'Funds',
	bill: 'Bills',
	bond: 'Bonds',
	option: 'Options'
};

const INSTRUMENT_KIND_KEYS: Record<string, MessageKey> = {
	etf: 'settings.instrumentKindEtf',
	stock: 'settings.instrumentKindStock',
	fund: 'settings.instrumentKindFund',
	bill: 'settings.instrumentKindBill',
	bond: 'settings.instrumentKindBond',
	option: 'settings.instrumentKindOption'
};

/** Localized label for a database instrument kind (`etf`, `stock`, `fund`, `bill`, `bond`, `option`). */
export function instrumentKindName(kind: string): string {
	const key = INSTRUMENT_KIND_KEYS[kind.trim().toLowerCase()];
	return key ? t(key) : kind.toUpperCase();
}

/** Singular/plural summary of configured custom instrument entries. */
export function instrumentsCountLabel(count: number): string {
	return count === 1
		? t('settings.instrumentsCountOne')
		: t('settings.instrumentsCount', { count });
}

export interface InstrumentDraft {
	symbol: string;
	tab: '' | InstrumentTab;
	ticker: string;
	maturity: string;
	price_symbol: string;
	unpriced: boolean;
}

export function emptyInstrumentDraft(symbol = ''): InstrumentDraft {
	return {
		symbol,
		tab: '',
		ticker: '',
		maturity: '',
		price_symbol: '',
		unpriced: false
	};
}

export function draftFromEntry(entry: InstrumentConfigEntry): InstrumentDraft {
	return {
		symbol: entry.symbol,
		tab: entry.tab ?? '',
		ticker: entry.ticker ?? '',
		maturity: entry.maturity ?? '',
		price_symbol: entry.price_symbol ?? '',
		unpriced: entry.unpriced
	};
}

export function draftFromKnown(item: KnownInstrumentInfo): InstrumentDraft {
	return {
		symbol: item.symbol,
		tab: '',
		ticker: '',
		maturity: item.maturity ?? '',
		price_symbol: item.price_symbol ?? '',
		unpriced: false
	};
}

export function hasAnyMetadata(draft: InstrumentDraft): boolean {
	return Boolean(
		draft.tab.trim() ||
		draft.ticker.trim() ||
		draft.maturity.trim() ||
		draft.price_symbol.trim() ||
		draft.unpriced
	);
}

export function hasUnpricedConflict(draft: InstrumentDraft): boolean {
	return Boolean(draft.unpriced && draft.price_symbol.trim());
}

export function toSavePayload(
	draft: InstrumentDraft,
	previousSymbol: string | null = null
): {
	symbol: string;
	previous_symbol: string | null;
	tab: string | null;
	ticker: string | null;
	maturity: string | null;
	price_symbol: string | null;
	unpriced: boolean;
} {
	return {
		symbol: draft.symbol.trim(),
		previous_symbol: previousSymbol,
		tab: draft.tab.trim() || null,
		ticker: draft.ticker.trim() || null,
		maturity: draft.maturity.trim() || null,
		price_symbol: draft.price_symbol.trim() || null,
		unpriced: draft.unpriced
	};
}

export function unconfiguredKnownInstruments(
	known: readonly KnownInstrumentInfo[],
	entries: readonly InstrumentConfigEntry[]
): KnownInstrumentInfo[] {
	const configured = new Set(entries.map((entry) => entry.symbol));
	return known.filter((item) => !configured.has(item.symbol));
}

export function knownBySymbol(
	known: readonly KnownInstrumentInfo[]
): Map<string, KnownInstrumentInfo> {
	return new Map(known.map((item) => [item.symbol, item]));
}

/** Singular/plural summary of stored manual cost basis overrides. */
export function manualCostsCountLabel(count: number): string {
	return count === 1
		? t('settings.manualCostsCountOne')
		: t('settings.manualCostsCount', { count });
}

/** Map a Settings manual cost basis row into a `CostBasisDialog` target. */
export function toCostBasisTarget(entry: ManualCostEntry): CostBasisTarget {
	const kind = entry.kind.trim().toLowerCase();
	return {
		holding: {
			symbol: entry.symbol,
			name: entry.name || entry.ticker || '',
			asset: KIND_TO_ASSET[kind] ?? entry.kind,
			type: kind,
			currency: entry.currency
		},
		position: {
			owner: entry.owner,
			account: entry.account,
			quantity: entry.quantity,
			value_native: null,
			cost_native: entry.cost,
			cost_source: 'manual',
			cost_scope: entry.scope ?? 'position',
			cost_date: entry.date,
			cost_note: entry.note,
			opening_quantity: entry.opening_quantity ?? null,
			manual_cost_native: entry.cost,
			has_trades: entry.has_trades ?? false
		}
	};
}
