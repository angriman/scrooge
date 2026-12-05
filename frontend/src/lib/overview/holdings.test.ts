import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Holding } from '#lib/types.js';
import Holdings from './Holdings.svelte';
import { allHoldingsHref, holdingHref, isHeadedTo, visibleHoldings } from './holdings.js';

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

describe('visibleHoldings', () => {
	const make = (symbol: string, share: string | null, value = '100.00'): Holding => ({
		symbol,
		name: symbol,
		asset: 'Stocks',
		type: 'stock',
		currency: 'USD',
		maturity: null,
		value,
		share
	});

	it('hides holdings with abs(share) < 1 while keeping >= 1%, <= -1%, and null shares', () => {
		const items = [
			make('BIG', '11.0', '1100.00'),
			make('EDGE_POS', '1.0', '100.00'),
			make('TINY_POS', '0.9', '90.00'),
			make('TINY_NEG', '-0.9', '-90.00'),
			make('EDGE_NEG', '-1.0', '-100.00'),
			make('NULL_SHARE', null, '50.00')
		];
		expect(visibleHoldings(items).map((h) => h.symbol)).toEqual([
			'BIG',
			'EDGE_POS',
			'EDGE_NEG',
			'NULL_SHARE'
		]);
	});

	it('falls back to all holdings when every holding is below 1%', () => {
		const tiny = [make('A', '0.6', '60.00'), make('B', '-0.3', '-30.00')];
		expect(visibleHoldings(tiny).map((h) => h.symbol)).toEqual(['A', 'B']);
		expect(visibleHoldings([])).toEqual([]);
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

	it('omits the restSummary footer when rest is present while keeping title, count, Share bar, and lg:max-h-160', () => {
		const { body } = render(Holdings, {
			props: {
				top,
				rest: { count: 1, value: '-685.00', share: '-1.9' },
				logos: {},
				currency: 'EUR',
				url: address()
			}
		});
		expect(body).toContain('lg:max-h-160');
		expect(body).not.toContain('lg:h-160');
		expect(body).toContain('Largest holdings');
		expect(body).toContain('2 of 3');
		expect(body).toContain('All holdings');
		expect(body).toContain('11.0%');
		expect(body).toContain('−1.0%');
		expect(body).toContain('w-20');
		expect(body).toContain('bg-loss');
		expect(body).not.toContain('The other');
		expect(body).not.toContain('−685');
		expect(body).not.toContain('−1.9%');
	});

	it('hides sub-1% rows while keeping the shown-of-total count even when rest is null', () => {
		const withTiny: Holding[] = [
			...top,
			{
				symbol: 'DUST',
				name: 'Tiny Position',
				asset: 'Stocks',
				type: 'stock',
				currency: 'USD',
				maturity: null,
				value: '120.00',
				share: '0.4'
			}
		];
		const { body } = render(Holdings, {
			props: {
				top: withTiny,
				rest: null,
				logos: {},
				currency: 'EUR',
				url: address()
			}
		});
		expect(body).toContain('Largest holdings');
		expect(body).toContain('2 of 3');
		expect(body).toContain('Acme Corp');
		expect(body).toContain('Short Option');
		expect(body).not.toContain('Tiny Position');
		expect(body).toContain('All holdings');
	});

	it('falls back to showing holdings when all are below 1%', () => {
		const allTiny: Holding[] = [
			{
				symbol: 'DUST',
				name: 'Tiny Position',
				asset: 'Stocks',
				type: 'stock',
				currency: 'USD',
				maturity: null,
				value: '120.00',
				share: '0.4'
			}
		];
		const { body } = render(Holdings, {
			props: {
				top: allTiny,
				rest: null,
				logos: {},
				currency: 'EUR',
				url: address()
			}
		});
		expect(body).toContain('Holdings');
		expect(body).toContain('Tiny Position');
		expect(body).not.toContain('No securities held.');
	});

	it('preloads each row and the All holdings link on hover, and shows none busy at rest', () => {
		const { body } = render(Holdings, {
			props: { top, rest: null, logos: {}, currency: 'EUR', url: address('?owner=Anna') }
		});
		const links = body.match(/<a [^>]*>/g) ?? [];
		expect(links).toHaveLength(3);
		for (const link of links) {
			expect(link).toContain('data-sveltekit-preload-data="hover"');
		}
		expect(body).toContain('href="/app/investments?view=holdings&amp;owner=Anna"');
		expect(body).toContain(
			'href="/app/investments?view=holdings&amp;owner=Anna&amp;holding=ACME%7CUSD%7CStocks"'
		);
		expect(body).not.toContain('aria-busy');
		expect(body).not.toContain('animate-spin');
	});

	it('renders interactive dialog buttons instead of links when onchoose is provided, keeping All holdings in the footer', () => {
		const { body } = render(Holdings, {
			props: {
				top,
				rest: { count: 1, value: '100.00', share: '1.0' },
				logos: {},
				currency: 'EUR',
				url: address('?owner=Anna'),
				selected: 'ACME|USD|Stocks',
				onchoose: () => {}
			}
		});
		const buttons = body.match(/<button [^>]*>/g) ?? [];
		expect(buttons).toHaveLength(2);
		expect(buttons[0]).toContain('aria-haspopup="dialog"');
		expect(buttons[0]).toContain('aria-expanded="true"');
		expect(buttons[1]).toContain('aria-expanded="false"');
		// Only the footer "All holdings" link remains as an <a>.
		const links = body.match(/<a [^>]*>/g) ?? [];
		expect(links).toHaveLength(1);
		expect(links[0]).toContain('href="/app/investments?view=holdings&amp;owner=Anna"');
	});
});

describe('isHeadedTo', () => {
	const to = (href: string) => ({ url: new URL(href, 'http://127.0.0.1') });
	const acme = '/app/investments?view=holdings&holding=ACME%7CUSD%7CStocks';

	it('is false when nothing is navigating', () => {
		expect(isHeadedTo(null, acme)).toBe(false);
		expect(isHeadedTo(undefined, acme)).toBe(false);
	});

	it('matches the link being followed, and only it', () => {
		expect(isHeadedTo(to(acme), acme)).toBe(true);
		expect(
			isHeadedTo(to(acme), '/app/investments?view=holdings&holding=OPT1%7CUSD%7COptions')
		).toBe(false);
		expect(isHeadedTo(to(acme), '/app/investments?view=holdings')).toBe(false);
		expect(isHeadedTo(to('/app/investments?view=holdings'), acme)).toBe(false);
		expect(isHeadedTo(to('/app/holdings?view=holdings&holding=ACME%7CUSD%7CStocks'), acme)).toBe(
			false
		);
	});

	it('tells the Pensions anchor apart from the plain holdings view', () => {
		const pensions = '/app/investments?view=holdings#pensions';
		expect(isHeadedTo(to(pensions), pensions)).toBe(true);
		expect(isHeadedTo(to('/app/investments?view=holdings'), pensions)).toBe(false);
		expect(isHeadedTo(to(pensions), '/app/investments?view=holdings')).toBe(false);
	});

	it('works on the links the card builds, owner and currency included', () => {
		const url = address('?owner=Lukas&currency=EUR&range=1y');
		const stock = { symbol: 'ACME', currency: 'USD', asset: 'Stocks' };
		const href = holdingHref('/app/investments', url, stock);
		expect(isHeadedTo(to(href), href)).toBe(true);
		expect(isHeadedTo(to(href), allHoldingsHref('/app/investments', url))).toBe(false);
	});

	it('never matches another origin', () => {
		expect(isHeadedTo(to(acme), `http://elsewhere.invalid${acme}`)).toBe(false);
	});
});
