import { afterEach, describe, expect, it } from 'vitest';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import { allHoldingsHref, holdingHref, restSummary } from './holdings.js';

const address = (search = '') => new URL(`http://127.0.0.1/app${search}`);

afterEach(() => {
	setLanguage('en');
	setCurrencyDisplay('symbol');
});

describe('allHoldingsHref', () => {
	it('links to the Investments holdings view and forwards owner and currency', () => {
		expect(allHoldingsHref('/app/investments', address())).toBe('/app/investments?view=holdings');
		expect(
			allHoldingsHref('/app/investments', address('?owner=Anna&currency=USD&range=1y&by=liquidity'))
		).toBe('/app/investments?view=holdings&owner=Anna&currency=USD');
	});
});

describe('holdingHref', () => {
	it('encodes the full symbol|currency|asset key and preserves owner and currency', () => {
		const stock = { symbol: 'ACME', currency: 'USD', asset: 'Stocks' };
		expect(holdingHref('/app/investments', address(), stock)).toBe(
			'/app/investments?view=holdings&holding=ACME%7CUSD%7CStocks'
		);
		expect(holdingHref('/app/investments', address('?owner=Lukas&currency=EUR'), stock)).toBe(
			'/app/investments?view=holdings&owner=Lukas&currency=EUR&holding=ACME%7CUSD%7CStocks'
		);
	});

	it('distinguishes dual-currency holdings sharing a symbol', () => {
		const usd = { symbol: 'ACME', currency: 'USD', asset: 'ETFs' };
		const eur = { symbol: 'ACME', currency: 'EUR', asset: 'ETFs' };
		expect(holdingHref('/app/investments', address(), usd)).toBe(
			'/app/investments?view=holdings&holding=ACME%7CUSD%7CETFs'
		);
		expect(holdingHref('/app/investments', address(), eur)).toBe(
			'/app/investments?view=holdings&holding=ACME%7CEUR%7CETFs'
		);
	});

	it('routes Pillar 3a holdings to the Pensions section anchor instead of ?holding=', () => {
		const pension = { symbol: 'CH0000000011', currency: 'CHF', asset: 'Pillar 3a' };
		expect(holdingHref('/app/investments', address(), pension)).toBe(
			'/app/investments?view=holdings#pensions'
		);
		expect(holdingHref('/app/investments', address('?owner=Anna&currency=USD'), pension)).toBe(
			'/app/investments?view=holdings&owner=Anna&currency=USD#pensions'
		);
	});
});

describe('restSummary', () => {
	it('formats singular and plural rest copy with currency symbols in English', () => {
		setLanguage('en');
		expect(restSummary({ count: 1, value: '1800.40', share: '5.8' }, 'USD')).toBe(
			'The other one is worth 1’800 $, 5.8% of net worth'
		);
		expect(restSummary({ count: 4, value: '12345.00', share: '12.3' }, 'EUR')).toBe(
			'The other 4 are worth 12’345 €, 12.3% of net worth'
		);
		expect(restSummary({ count: 2, value: '500.00', share: '1.2' }, 'CHF')).toBe(
			'The other 2 are worth 500 Fr., 1.2% of net worth'
		);
	});

	it('formats ISO codes when code display mode is active', () => {
		setLanguage('en');
		setCurrencyDisplay('code');
		expect(restSummary({ count: 1, value: '1800.40', share: '5.8' }, 'USD')).toBe(
			'The other one is worth 1’800 USD, 5.8% of net worth'
		);
		expect(restSummary({ count: 2, value: '500.00', share: '1.2' }, 'CHF')).toBe(
			'The other 2 are worth 500 CHF, 1.2% of net worth'
		);
	});

	it('omits the net-worth share suffix when share is null', () => {
		setLanguage('en');
		expect(restSummary({ count: 1, value: '100.00', share: null }, 'USD')).toBe(
			'The other one is worth 100 $'
		);
		expect(restSummary({ count: 3, value: '950.00', share: null }, 'CHF')).toBe(
			'The other 3 are worth 950 Fr.'
		);
	});

	it('formats singular and plural rest copy in Italian with and without share', () => {
		setLanguage('it');
		expect(restSummary({ count: 1, value: '1800.00', share: '5.8' }, 'EUR')).toBe(
			'L’altra posizione vale 1’800 €, 5.8% del patrimonio netto'
		);
		expect(restSummary({ count: 1, value: '1800.00', share: null }, 'USD')).toBe(
			'L’altra posizione vale 1’800 $'
		);
		expect(restSummary({ count: 4, value: '12345.00', share: '12.3' }, 'CHF')).toBe(
			'Le altre 4 posizioni valgono 12’345 Fr., 12.3% del patrimonio netto'
		);
		expect(restSummary({ count: 4, value: '12345.00', share: null }, 'GBP')).toBe(
			'Le altre 4 posizioni valgono 12’345 £'
		);
	});
});
