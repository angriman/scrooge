import type { SourceGroup } from '#lib/types.js';
import { en, type MessageKey } from './en.js';
import { t } from './index.svelte.js';

/** Canonical extractor source identifiers (`src/scrooge/router.py` `LABELS`) mapped to i18n keys. */
export const SOURCE_KEYS: Record<string, MessageKey> = {
	ibkr: 'sources.ibkr',
	migros: 'sources.migros',
	revolut: 'sources.revolut',
	revolut_savings: 'sources.revolut_savings',
	wise: 'sources.wise',
	mt940: 'sources.mt940',
	camt053: 'sources.camt053',
	swisscard: 'sources.swisscard',
	finpension: 'sources.finpension',
	tastytrade: 'sources.tastytrade',
	schwab: 'sources.schwab',
	morganstanley: 'sources.morganstanley',
	axa: 'sources.axa',
	servisa: 'sources.servisa'
};

/** Display group keys (`src/scrooge/extractors/source.py` `GROUPS`) mapped to i18n keys. */
export const SOURCE_GROUP_KEYS: Record<SourceGroup, MessageKey> = {
	bank: 'import.sourcesGroupBank',
	broker: 'import.sourcesGroupBroker',
	pension: 'import.sourcesGroupPension'
};

/** Optional caveat note keys declared by extractors (`Source.note_key`) mapped to i18n keys. */
export const SOURCE_NOTE_KEYS: Record<string, MessageKey> = {
	camt053: 'import.sourceNote.camt053',
	mt940: 'import.sourceNote.mt940',
	swisscard: 'import.sourceNote.swisscard',
	tastytrade: 'import.sourceNote.tastytrade',
	schwab: 'import.sourceNote.schwab',
	ocr: 'import.sourceNote.ocr'
};

const KEY_BY_ENGLISH_LABEL = new Map<string, MessageKey>(
	Object.values(SOURCE_KEYS).map((key) => [en[key], key])
);

/** Localized extractor source label when `source` (or, when omitted, the canonical English
 * `fallback`) is recognized; returns `fallback` unchanged for unknown or future extractors. */
export function sourceLabel(source: string | null | undefined, fallback: string): string {
	if (source) {
		return Object.hasOwn(SOURCE_KEYS, source) ? t(SOURCE_KEYS[source]) : fallback;
	}
	const key = KEY_BY_ENGLISH_LABEL.get(fallback);
	return key ? t(key) : fallback;
}

/** Localized display title for a source catalog group (`bank`, `broker`, `pension`). */
export function sourceGroupLabel(group: SourceGroup): string {
	return Object.hasOwn(SOURCE_GROUP_KEYS, group) ? t(SOURCE_GROUP_KEYS[group]) : group;
}

/** Localized caveat note for a source's `note_key`, or `null` when omitted or unrecognized. */
export function sourceNote(noteKey: string | null | undefined): string | null {
	if (!noteKey || !Object.hasOwn(SOURCE_NOTE_KEYS, noteKey)) return null;
	return t(SOURCE_NOTE_KEYS[noteKey]);
}
