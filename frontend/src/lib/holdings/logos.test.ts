import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Session, SettingsLogos } from '#lib/types.js';
import SettingsLogosPage from '../../routes/settings/logos/+page.svelte';
import Logo from './Logo.svelte';
import LogoBadge from './LogoBadge.svelte';
import LogoControl from './LogoControl.svelte';
import { assetOfInstrumentType, logoMonogram } from './logos.js';

const SESSION: Session = {
	people: [],
	has_data: true,
	currencies: ['CHF', 'EUR', 'USD'],
	currency: 'CHF',
	table_currencies: ['CHF', 'EUR'],
	default_owner: null,
	languages: ['en', 'it'],
	language: 'en',
	read_only: false,
	signing: false,
	rules: true,
	prices: true,
	typing: [],
	token: 'test-token',
	build: { version: '1.0.0', sha: 'abc1234', date: '2026-10-01' },
	ui: {
		currency_display: 'symbol',
		top_bar_selectors: false,
		cashflow_salary_metrics: true,
		securities_show_options: true,
		investments_compare: [],
		asset_palette: 'classic',
		asset_colors: {},
		onboarding_completed: false,
		editable: true
	}
};

describe('logoMonogram and assetOfInstrumentType', () => {
	it('derives ticker monograms and strips exchange suffixes', () => {
		expect(logoMonogram('WIDG')).toBe('WI');
		expect(logoMonogram('NESN.SW')).toBe('NE');
		expect(logoMonogram('BRK.B')).toBe('BR');
		expect(logoMonogram('O')).toBe('O');
	});

	it('uses readable name initials for ISIN and CUSIP symbols', () => {
		expect(logoMonogram('CH0000000001', 'Finpension Global 100')).toBe('FG');
		expect(logoMonogram('IE00B4L5Y983', 'iShares Core MSCI World')).toBe('IC');
		expect(logoMonogram('912797XX3', 'US Treasury Bill')).toBe('UT');
		expect(logoMonogram('CH0000000002', 'UBS')).toBe('UB');
		expect(logoMonogram('CH0000000003', '')).toBe('CH');
		expect(logoMonogram('', 'Vanguard World')).toBe('VW');
		expect(logoMonogram('---', '')).toBe('?');
	});

	it('maps instrument types and unnamed accounts to asset-color keys', () => {
		expect(assetOfInstrumentType('etf')).toBe('ETFs');
		expect(assetOfInstrumentType('stock')).toBe('Stocks');
		expect(assetOfInstrumentType('fund')).toBe('Funds');
		expect(assetOfInstrumentType('bill')).toBe('Bills');
		expect(assetOfInstrumentType('bond')).toBe('Bills');
		expect(assetOfInstrumentType('option')).toBe('Options');
		expect(assetOfInstrumentType(null, 'IBKR USD')).toBe('Cash');
		expect(assetOfInstrumentType(null, null)).toBe('');
		expect(assetOfInstrumentType('unknown')).toBe('');
	});
});

describe('Logo, LogoBadge and LogoControl SSR rendering', () => {
	it('renders a full-bleed Logo with a hairline border and falls back to LogoBadge when absent', () => {
		const sm = render(Logo, {
			props: { src: '/logos/WIDG?v=abc123', symbol: 'WIDG', name: 'Widget AG', asset: 'Stocks' }
		}).body;
		expect(sm).toContain('src="/logos/WIDG?v=abc123"');
		expect(sm).toContain('width="28"');
		expect(sm).toContain('height="28"');
		expect(sm).toContain('loading="lazy"');
		expect(sm).toContain('size-7');
		expect(sm).toContain('rounded-control');
		expect(sm).toContain('border-line');
		expect(sm).not.toContain('p-0.5');
		expect(sm).not.toContain('dark:bg-ink');

		const md = render(Logo, {
			props: { src: '/logos/WIDG?v=abc123', size: 'md', class: 'ring-1' }
		}).body;
		expect(md).toContain('width="32"');
		expect(md).toContain('height="32"');
		expect(md).toContain('size-8');
		expect(md).toContain('ring-1');

		const fallback = render(Logo, {
			props: { src: null, symbol: 'WIDG', name: 'Widget AG', asset: 'Stocks', size: 'md' }
		}).body;
		expect(fallback).toContain('size-8');
		expect(fallback).toContain('var(--asset-stocks)');
		expect(fallback).toContain('>WI<');
	});

	it('renders an asset-tinted monogram badge in sm and md sizes', () => {
		const sm = render(LogoBadge, {
			props: { symbol: 'WIDG', name: 'Widget AG', asset: 'Stocks' }
		}).body;
		expect(sm).toContain('size-7');
		expect(sm).toContain('var(--asset-stocks)');
		expect(sm).toContain('color-mix(in srgb, var(--asset-stocks) 15%, var(--surface-panel))');
		expect(sm).toContain('>WI<');

		const md = render(LogoBadge, {
			props: {
				symbol: 'CH0000000001',
				name: 'Finpension Global',
				asset: 'Funds',
				size: 'md'
			}
		}).body;
		expect(md).toContain('size-8');
		expect(md).toContain('var(--asset-funds)');
		expect(md).toContain('>FG<');
	});

	it('renders Fetch alongside Add/Replace/Remove in English and Italian', () => {
		setLanguage('en');
		const addBody = render(LogoControl, {
			props: { symbol: 'WIDG', has: false, token: 'tok', onchange: () => {} }
		}).body;
		expect(addBody).toContain('Add');
		expect(addBody).toContain('Fetch');
		expect(addBody).not.toContain('Remove');

		const replaceBody = render(LogoControl, {
			props: { symbol: 'WIDG', has: true, token: 'tok', onchange: () => {} }
		}).body;
		expect(replaceBody).toContain('Replace');
		expect(replaceBody).toContain('Fetch');
		expect(replaceBody).toContain('Remove');

		setLanguage('it');
		try {
			const itBody = render(LogoControl, {
				props: { symbol: 'WIDG', has: false, token: 'tok', onchange: () => {} }
			}).body;
			expect(itBody).toContain('Aggiungi');
			expect(itBody).toContain('Scarica');
		} finally {
			setLanguage('en');
		}
	});
});

describe('Settings -> Logos page SSR rendering', () => {
	function pageProps(logos: SettingsLogos) {
		return {
			data: {
				session: { ...SESSION, read_only: !logos.editable },
				logos
			},
			params: {}
		} as unknown as Parameters<typeof SettingsLogosPage>[1];
	}

	it('shows Fetch missing button and tinted LogoBadge when editable and logos are missing', () => {
		const listed: SettingsLogos = {
			instruments: [
				{ symbol: 'WIDG', name: 'Widget ETF', asset: 'ETFs', currencies: ['USD'] },
				{ symbol: 'GADG', name: 'Gadget Corp', asset: 'Stocks', currencies: ['USD'] }
			],
			logos: { WIDG: '/logos/WIDG?v=abc123' },
			editable: true,
			errors: []
		};
		const { body } = render(SettingsLogosPage, { props: pageProps(listed) });
		expect(body).toContain('Fetch missing');
		expect(body).toContain('var(--asset-stocks)');
		expect(body).toContain('>GA<');
		expect(body).toContain('/logos/WIDG?v=abc123');
		expect(body).toContain('Replace');
		expect(body).toContain('Add');
		expect(body).toContain('Remove logo for WIDG');
		expect(body).not.toContain('Remove logo for GADG');
		expect(body).toContain('PNG or SVG, up to 256 KiB');
	});

	it('hides Fetch missing when all instruments already have logos or in read-only mode', () => {
		const complete: SettingsLogos = {
			instruments: [{ symbol: 'WIDG', name: 'Widget ETF', asset: 'ETFs', currencies: ['USD'] }],
			logos: { WIDG: '/logos/WIDG?v=abc123' },
			editable: true,
			errors: []
		};
		expect(render(SettingsLogosPage, { props: pageProps(complete) }).body).not.toContain(
			'Fetch missing'
		);

		const readOnly: SettingsLogos = {
			instruments: [
				{ symbol: 'WIDG', name: 'Widget ETF', asset: 'ETFs', currencies: ['USD'] },
				{ symbol: 'GADG', name: 'Gadget Corp', asset: 'Stocks', currencies: ['USD'] }
			],
			logos: { WIDG: '/logos/WIDG?v=abc123' },
			editable: false,
			errors: []
		};
		const roBody = render(SettingsLogosPage, { props: pageProps(readOnly) }).body;
		expect(roBody).not.toContain('Fetch missing');
		expect(roBody).not.toContain('>Fetch<');
		expect(roBody).not.toContain('Remove logo for WIDG');
		expect(roBody).toContain('Logo set');
		expect(roBody).toContain('No logo');
		expect(roBody).toContain('var(--asset-stocks)');
	});

	it('localizes Settings -> Logos fetch button in Italian', () => {
		setLanguage('it');
		try {
			const listed: SettingsLogos = {
				instruments: [
					{ symbol: 'GADG', name: 'Gadget Corp', asset: 'Stocks', currencies: ['USD'] }
				],
				logos: {},
				editable: true,
				errors: []
			};
			expect(render(SettingsLogosPage, { props: pageProps(listed) }).body).toContain(
				'Scarica mancanti'
			);
		} finally {
			setLanguage('en');
		}
	});
});
