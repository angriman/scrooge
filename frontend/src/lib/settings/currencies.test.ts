import { describe, expect, it } from 'vitest';
import { addCurrency, availableCurrencies, moveCurrency, removeCurrency } from './currencies.js';

describe('currencies settings helpers', () => {
	it('reorders currencies without mutating the input list', () => {
		const original = ['CHF', 'USD', 'EUR'];
		expect(moveCurrency(original, 1, -1)).toEqual(['USD', 'CHF', 'EUR']);
		expect(moveCurrency(original, 1, 1)).toEqual(['CHF', 'EUR', 'USD']);
		expect(moveCurrency(original, 0, -1)).toEqual(['CHF', 'USD', 'EUR']);
		expect(moveCurrency(original, 2, 1)).toEqual(['CHF', 'USD', 'EUR']);
		expect(original).toEqual(['CHF', 'USD', 'EUR']);
	});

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
