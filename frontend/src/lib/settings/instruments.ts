// Pure helpers for Settings -> Instruments (instruments.yaml).

import type { InstrumentConfigEntry, InstrumentTab, KnownInstrumentInfo } from '#lib/types.js';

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
