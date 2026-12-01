import { describe, expect, it } from 'vitest';
import {
	draftFromEntry,
	emptyInstrumentDraft,
	hasAnyMetadata,
	knownBySymbol,
	toSavePayload,
	unconfiguredKnownInstruments
} from './instruments.js';

describe('settings instruments helpers', () => {
	it('builds and validates drafts and API payloads', () => {
		const empty = emptyInstrumentDraft('WIDG');
		expect(hasAnyMetadata(empty)).toBe(false);

		const filled = {
			...empty,
			symbol: ' WIDG ',
			tab: 'ETFs' as const,
			price_symbol: ' WIDG.DE '
		};
		expect(hasAnyMetadata(filled)).toBe(true);
		expect(toSavePayload(filled)).toEqual({
			symbol: 'WIDG',
			previous_symbol: null,
			tab: 'ETFs',
			ticker: null,
			maturity: null,
			price_symbol: 'WIDG.DE'
		});

		const fromEntry = draftFromEntry({
			symbol: '912797ZZ1',
			tab: 'Bonds',
			ticker: null,
			maturity: '2026-12-24',
			price_symbol: null
		});
		expect(toSavePayload(fromEntry, '912797ZZ1')).toEqual({
			symbol: '912797ZZ1',
			previous_symbol: '912797ZZ1',
			tab: 'Bonds',
			ticker: null,
			maturity: '2026-12-24',
			price_symbol: null
		});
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
				price_symbol: 'WIDG.DE'
			}
		];
		expect(knownBySymbol(known).get('WIDG')?.name).toBe('Widget ETF');
		expect(unconfiguredKnownInstruments(known, entries).map((item) => item.symbol)).toEqual([
			'ACME'
		]);
	});
});
