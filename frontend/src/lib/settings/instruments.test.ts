import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	draftFromEntry,
	draftFromKnown,
	emptyInstrumentDraft,
	hasAnyMetadata,
	hasUnpricedConflict,
	instrumentKindName,
	instrumentsCountLabel,
	knownBySymbol,
	toSavePayload,
	unconfiguredKnownInstruments
} from './instruments.js';

describe('settings instruments helpers', () => {
	it('builds and validates drafts and API payloads', () => {
		const empty = emptyInstrumentDraft('WIDG');
		expect(hasAnyMetadata(empty)).toBe(false);
		expect(hasUnpricedConflict(empty)).toBe(false);

		const filled = {
			...empty,
			symbol: ' WIDG ',
			tab: 'ETFs' as const,
			price_symbol: ' WIDG.DE '
		};
		expect(hasAnyMetadata(filled)).toBe(true);
		expect(hasUnpricedConflict(filled)).toBe(false);
		expect(toSavePayload(filled)).toEqual({
			symbol: 'WIDG',
			previous_symbol: null,
			tab: 'ETFs',
			ticker: null,
			maturity: null,
			price_symbol: 'WIDG.DE',
			unpriced: false
		});

		const unpricedOnly = { ...emptyInstrumentDraft('ACME.RTS'), unpriced: true };
		expect(hasAnyMetadata(unpricedOnly)).toBe(true);
		expect(hasUnpricedConflict(unpricedOnly)).toBe(false);
		expect(toSavePayload(unpricedOnly)).toEqual({
			symbol: 'ACME.RTS',
			previous_symbol: null,
			tab: null,
			ticker: null,
			maturity: null,
			price_symbol: null,
			unpriced: true
		});

		expect(hasUnpricedConflict({ ...unpricedOnly, price_symbol: 'ACME.DE' })).toBe(true);

		const fromEntry = draftFromEntry({
			symbol: '912797ZZ1',
			tab: 'Bonds',
			ticker: null,
			maturity: '2026-12-24',
			price_symbol: null,
			unpriced: false
		});
		expect(toSavePayload(fromEntry, '912797ZZ1')).toEqual({
			symbol: '912797ZZ1',
			previous_symbol: '912797ZZ1',
			tab: 'Bonds',
			ticker: null,
			maturity: '2026-12-24',
			price_symbol: null,
			unpriced: false
		});

		const fromUnpriced = draftFromEntry({
			symbol: 'ACME.RTS',
			tab: 'Stocks',
			ticker: null,
			maturity: null,
			price_symbol: null,
			unpriced: true
		});
		expect(fromUnpriced.unpriced).toBe(true);
	});

	it('indexes and filters unconfigured known DB instruments', () => {
		const known = [
			{
				symbol: 'WIDG',
				name: 'Widget ETF',
				kind: 'etf',
				currencies: ['EUR'],
				price_symbol: 'WIDG.DE',
				maturity: null
			},
			{
				symbol: 'ACME',
				name: 'Acme Corp',
				kind: 'stock',
				currencies: ['USD'],
				price_symbol: null,
				maturity: null
			}
		];
		const entries = [
			{
				symbol: 'WIDG',
				tab: 'ETFs' as const,
				ticker: null,
				maturity: null,
				price_symbol: 'WIDG.DE',
				unpriced: false
			}
		];
		expect(knownBySymbol(known).get('WIDG')?.name).toBe('Widget ETF');
		expect(unconfiguredKnownInstruments(known, entries).map((item) => item.symbol)).toEqual([
			'ACME'
		]);
	});

	it('prefills an instrument draft from a known DB security', () => {
		expect(
			draftFromKnown({
				symbol: '912797ZZ1',
				name: 'US Treasury Bill',
				kind: 'bill',
				currencies: ['USD'],
				price_symbol: '912797ZZ1.US',
				maturity: '2026-12-24'
			})
		).toEqual({
			symbol: '912797ZZ1',
			tab: '',
			ticker: '',
			maturity: '2026-12-24',
			price_symbol: '912797ZZ1.US',
			unpriced: false
		});

		expect(
			draftFromKnown({
				symbol: 'ACME',
				name: 'Acme Corp',
				kind: 'stock',
				currencies: ['USD'],
				price_symbol: null,
				maturity: null
			})
		).toEqual({
			symbol: 'ACME',
			tab: '',
			ticker: '',
			maturity: '',
			price_symbol: '',
			unpriced: false
		});
	});

	it('localizes instrument kinds and configured entry counts in EN and IT', () => {
		setLanguage('en');
		expect([
			instrumentKindName('etf'),
			instrumentKindName('stock'),
			instrumentKindName('fund'),
			instrumentKindName('bill'),
			instrumentKindName('bond'),
			instrumentKindName('option'),
			instrumentKindName('STOCK'),
			instrumentKindName('warrant')
		]).toEqual(['ETF', 'Stock', 'Fund', 'Bill', 'Bond', 'Option', 'Stock', 'WARRANT']);
		expect(instrumentsCountLabel(1)).toBe('1 configured');
		expect(instrumentsCountLabel(4)).toBe('4 configured');

		setLanguage('it');
		try {
			expect([
				instrumentKindName('etf'),
				instrumentKindName('stock'),
				instrumentKindName('fund'),
				instrumentKindName('bill'),
				instrumentKindName('bond'),
				instrumentKindName('option'),
				instrumentKindName('warrant')
			]).toEqual([
				'ETF',
				'Azione',
				'Fondo',
				'Buono del Tesoro',
				'Obbligazione',
				'Opzione',
				'WARRANT'
			]);
			expect(instrumentsCountLabel(1)).toBe('1 configurato');
			expect(instrumentsCountLabel(4)).toBe('4 configurati');
		} finally {
			setLanguage('en');
		}
	});
});
