import { describe, expect, it } from 'vitest';
import { addCurrency, availableCurrencies, removeCurrency } from './currencies.js';

describe('currencies settings helpers', () => {
	it('refuses removing the last remaining currency', () => {
		expect(removeCurrency(['EUR'], 'EUR')).toEqual(['EUR']);
		expect(removeCurrency(['EUR', 'CHF'], 'EUR')).toEqual(['CHF']);
	});

	it('adds normalized currencies without duplicates and lists remaining codes', () => {
		expect(addCurrency(['CHF', 'EUR'], ' usd ')).toEqual(['CHF', 'EUR', 'USD']);
		expect(addCurrency(['CHF', 'EUR'], 'eur')).toEqual(['CHF', 'EUR']);
		expect(addCurrency(['CHF'], '   ')).toEqual(['CHF']);
		expect(availableCurrencies(['EUR', 'CHF', 'USD', 'GBP', 'JPY'], ['CHF', 'USD'])).toEqual([
			'EUR',
			'GBP',
			'JPY'
		]);
	});
});
