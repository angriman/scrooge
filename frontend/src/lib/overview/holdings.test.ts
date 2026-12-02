import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Holding } from '#lib/types.js';
import Holdings from './Holdings.svelte';
import { allHoldingsHref, holdingHref } from './holdings.js';

const address = (search = '') => new URL(`http://127.0.0.1/app${search}`);

afterEach(() => {
	setLanguage('en');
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

describe('Holdings.svelte rendering', () => {
	const top: Holding[] = [
		{
			symbol: 'ACME',
			name: 'Acme Corp',
			asset: 'Stocks',
			type: 'stock',
			currency: 'USD',
			maturity: null,
			value: '3888.00',
			share: '11.0'
		},
		{
			symbol: 'OPT1',
			name: 'Short Option',
			asset: 'Options',
			type: 'option',
			currency: 'USD',
			maturity: null,
			value: '-360.00',
			share: '-1.0'
		}
	];

	it('omits the restSummary footer when rest is present while keeping title, count, Share bar, and lg:h-160', () => {
		const { body } = render(Holdings, {
			props: {
				top,
				rest: { count: 1, value: '-685.00', share: '-1.9' },
				logos: {},
				currency: 'EUR',
				url: address()
			}
		});
		expect(body).toContain('lg:h-160');
		expect(body).toContain('Largest holdings');
		expect(body).toContain('2 of 3');
		expect(body).toContain('11.0%');
		expect(body).toContain('−1.0%');
		expect(body).toContain('w-20');
		expect(body).toContain('bg-loss');
		expect(body).not.toContain('The other');
		expect(body).not.toContain('−685');
		expect(body).not.toContain('−1.9%');
	});
});
