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
