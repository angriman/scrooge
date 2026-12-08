import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from './index.svelte.js';
import {
	SOURCE_GROUP_KEYS,
	SOURCE_KEYS,
	SOURCE_NOTE_KEYS,
	sourceGroupLabel,
	sourceLabel,
	sourceNote
} from './sources.js';

afterEach(() => {
	setLanguage('en');
});

const EXPECTED: Record<string, { en: string; it: string }> = {
	ibkr: { en: 'IBKR activity statement', it: 'Rendiconto attività IBKR' },
	migros: { en: 'Migros Bank account statement', it: 'Estratto conto Banca Migros' },
	revolut: { en: 'Revolut account statement', it: 'Estratto conto Revolut' },
	revolut_savings: { en: 'Revolut Savings statement', it: 'Estratto Revolut Savings' },
	wise: { en: 'Wise account statement', it: 'Estratto conto Wise' },
	camt053: { en: 'camt.053 bank statement (XML)', it: 'Estratto conto bancario camt.053 (XML)' },
	mt940: { en: 'MT940 bank statement', it: 'Estratto conto MT940' },
	swisscard: { en: 'Swisscard statement', it: 'Estratto Swisscard' },
	finpension: { en: 'finpension pillar 3a transactions', it: 'Movimenti finpension pilastro 3a' },
	tastytrade: { en: 'Tastytrade transactions', it: 'Movimenti Tastytrade' },
	schwab: { en: 'Schwab Equity Awards transactions', it: 'Movimenti Schwab Equity Awards' },
	morganstanley: {
		en: 'Morgan Stanley stock plan statement',
		it: 'Estratto piano azionario Morgan Stanley'
	},
	axa: { en: 'AXA pension certificate', it: 'Certificato previdenziale AXA' },
	servisa: { en: 'Servisa pension certificate', it: 'Certificato previdenziale Servisa' }
};

describe('sourceLabel', () => {
	it('resolves all 14 canonical extractor sources in English and Italian', () => {
		expect(Object.keys(SOURCE_KEYS).sort()).toEqual(Object.keys(EXPECTED).sort());

		setLanguage('en');
		for (const [source, labels] of Object.entries(EXPECTED)) {
			expect(sourceLabel(source, 'fallback')).toBe(labels.en);
		}

		setLanguage('it');
		for (const [source, labels] of Object.entries(EXPECTED)) {
			expect(sourceLabel(source, 'fallback')).toBe(labels.it);
		}
	});

	it('localizes canonical English backend labels when source is omitted', () => {
		setLanguage('it');
		for (const labels of Object.values(EXPECTED)) {
			expect(sourceLabel(undefined, labels.en)).toBe(labels.it);
			expect(sourceLabel(null, labels.en)).toBe(labels.it);
			expect(sourceLabel('', labels.en)).toBe(labels.it);
		}
	});

	it('falls back safely for unknown, future, empty, and prototype-chain sources', () => {
		setLanguage('it');
		expect(sourceLabel('future_bank', 'Future Bank statement')).toBe('Future Bank statement');
		// An explicit unknown source must not be overwritten even if fallback matches another label.
		expect(sourceLabel('future_bank', 'IBKR activity statement')).toBe('IBKR activity statement');
		expect(sourceLabel('toString', 'Custom label')).toBe('Custom label');
		expect(sourceLabel('constructor', 'Custom label')).toBe('Custom label');
		expect(sourceLabel('__proto__', 'Custom label')).toBe('Custom label');
		expect(sourceLabel(null, '')).toBe('');
		expect(sourceLabel(undefined, 'not a statement')).toBe('not a statement');
		expect(sourceLabel(undefined, 'Unknown export')).toBe('Unknown export');
	});
});

describe('sourceGroupLabel and sourceNote', () => {
	it('localizes all source groups in English and Italian', () => {
		expect(Object.keys(SOURCE_GROUP_KEYS).sort()).toEqual(['bank', 'broker', 'pension']);

		setLanguage('en');
		expect(sourceGroupLabel('bank')).toBe('Banks & cards');
		expect(sourceGroupLabel('broker')).toBe('Brokers & stock plans');
		expect(sourceGroupLabel('pension')).toBe('Pensions');

		setLanguage('it');
		expect(sourceGroupLabel('bank')).toBe('Banche e carte');
		expect(sourceGroupLabel('broker')).toBe('Broker e piani azionari');
		expect(sourceGroupLabel('pension')).toBe('Previdenza');
	});

	it('resolves all known source caveat notes in EN and IT and ignores unknown or prototype keys', () => {
		const keys = Object.keys(SOURCE_NOTE_KEYS);
		expect(keys.sort()).toEqual(['camt053', 'mt940', 'ocr', 'schwab', 'swisscard', 'tastytrade']);

		for (const lang of ['en', 'it'] as const) {
			setLanguage(lang);
			for (const key of keys) {
				const note = sourceNote(key);
				expect(note, `${lang}:${key}`).toBeTruthy();
			}
			expect(sourceNote(null)).toBeNull();
			expect(sourceNote(undefined)).toBeNull();
			expect(sourceNote('')).toBeNull();
			expect(sourceNote('future_note')).toBeNull();
			expect(sourceNote('toString')).toBeNull();
			expect(sourceNote('constructor')).toBeNull();
			expect(sourceNote('__proto__')).toBeNull();
		}
	});
});
