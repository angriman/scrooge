import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { ManualCostEntry, Session, SettingsInstruments } from '#lib/types.js';
import SettingsInstrumentsPage from '../../routes/settings/instruments/+page.svelte';
import {
	draftFromEntry,
	draftFromKnown,
	emptyInstrumentDraft,
	hasAnyMetadata,
	hasUnpricedConflict,
	instrumentKindName,
	instrumentsCountLabel,
	knownBySymbol,
	manualCostsCountLabel,
	toCostBasisTarget,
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

	it('localizes manual cost basis counts and builds CostBasisTarget from ManualCostEntry', () => {
		setLanguage('en');
		expect(manualCostsCountLabel(1)).toBe('1 override');
		expect(manualCostsCountLabel(3)).toBe('3 overrides');

		const held: ManualCostEntry = {
			owner: 'Lukas',
			account: 'Broker EUR',
			symbol: 'IE00B4L5Y983',
			name: 'Core World ETF',
			ticker: 'IWDA',
			kind: 'etf',
			currency: 'EUR',
			cost: '900',
			date: '2025-04-01',
			note: 'opening lot',
			status: 'held',
			quantity: '10',
			scope: 'opening',
			opening_quantity: '6',
			has_trades: true
		};
		expect(toCostBasisTarget(held)).toEqual({
			holding: {
				symbol: 'IE00B4L5Y983',
				name: 'Core World ETF',
				asset: 'ETFs',
				type: 'etf',
				currency: 'EUR'
			},
			position: {
				owner: 'Lukas',
				account: 'Broker EUR',
				quantity: '10',
				value_native: null,
				cost_native: '900',
				cost_source: 'manual',
				cost_scope: 'opening',
				cost_date: '2025-04-01',
				cost_note: 'opening lot',
				opening_quantity: '6',
				manual_cost_native: '900',
				has_trades: true
			}
		});

		const unnamedBill: ManualCostEntry = {
			owner: 'Lukas',
			account: 'IBKR USD',
			symbol: '912797ZZ1',
			name: '',
			ticker: null,
			kind: 'bill',
			currency: 'USD',
			cost: '9800',
			date: null,
			note: '',
			status: 'closed',
			quantity: '0'
		};
		expect(toCostBasisTarget(unnamedBill).holding).toMatchObject({
			symbol: '912797ZZ1',
			name: '',
			asset: 'Bills',
			type: 'bill'
		});

		setLanguage('it');
		try {
			expect(manualCostsCountLabel(1)).toBe('1 costo manuale');
			expect(manualCostsCountLabel(3)).toBe('3 costi manuali');
		} finally {
			setLanguage('en');
		}
	});
});

const BASE_SESSION: Session = {
	people: [
		{
			name: 'Lukas',
			committed: 1,
			first: '2026-01-01',
			last: '2026-09-30',
			staged: 0,
			transactions: 10,
			covered: '2026-09-30'
		},
		{
			name: 'Anna',
			committed: 1,
			first: '2026-01-01',
			last: '2026-09-30',
			staged: 0,
			transactions: 10,
			covered: '2026-09-30'
		}
	],
	has_data: true,
	currencies: ['CHF', 'EUR', 'USD'],
	currency: 'CHF',
	table_currencies: ['CHF', 'EUR'],
	default_owner: 'Lukas',
	languages: ['en', 'it'],
	language: 'en',
	read_only: false,
	signing: false,
	rules: true,
	prices: true,
	typing: ['Lukas', 'Anna'],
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

function instrumentsPageProps(
	instruments: Partial<SettingsInstruments> = {},
	session: Partial<Session> = {}
) {
	return {
		data: {
			session: { ...BASE_SESSION, ...session },
			instruments: {
				entries: [],
				known: [],
				costs: [],
				tabs: ['ETFs', 'Stocks', 'Bonds'],
				editable: true,
				errors: [],
				...instruments
			}
		},
		params: {}
	} as unknown as Parameters<typeof SettingsInstrumentsPage>[1];
}

describe('Settings -> Instruments Manual cost bases panel SSR', () => {
	const sampleCosts: ManualCostEntry[] = [
		{
			owner: 'Lukas',
			account: 'Broker EUR',
			symbol: 'IE00B4L5Y983',
			name: 'Core World ETF',
			ticker: 'IWDA',
			kind: 'etf',
			currency: 'EUR',
			cost: '900',
			date: '2025-04-01',
			note: 'opening lot',
			status: 'held',
			quantity: '10',
			scope: 'opening',
			opening_quantity: '6',
			has_trades: true
		},
		{
			owner: 'Anna',
			account: 'Broker USD',
			symbol: 'SOLD',
			name: 'Sold Equity',
			ticker: null,
			kind: 'stock',
			currency: 'USD',
			cost: '250.5',
			date: null,
			note: '',
			status: 'closed',
			quantity: '0'
		},
		{
			owner: 'Lukas',
			account: 'IBKR USD',
			symbol: 'NQ 16OCT26 21500 P',
			name: '',
			ticker: null,
			kind: 'option',
			currency: 'USD',
			cost: '-910',
			date: null,
			note: '',
			status: 'hidden',
			quantity: '-1'
		}
	];

	it('renders embedded borderless EmptyState when no manual cost bases exist', () => {
		setLanguage('en');
		const { body } = render(SettingsInstrumentsPage, { props: instrumentsPageProps() });
		expect(body).toContain('Manual cost bases');
		expect(body).toContain('No manual cost bases');
		expect(body).not.toContain('rounded-lead border border-line bg-panel px-6 py-16');
		// Only one <h2> per Panel (Instruments + Manual cost bases = 2, no duplicate <h2> inside EmptyState)
		expect(body.match(/<h2\b/g)).toHaveLength(2);
	});

	it('renders multi-person vs single-person metadata, status badges, visible notes, and editability boundaries', () => {
		setLanguage('en');
		const multi = render(SettingsInstrumentsPage, {
			props: instrumentsPageProps({ costs: sampleCosts })
		}).body;
		expect(multi).toContain('3 overrides');
		expect(multi).toContain('IE00B4L5Y983');
		expect(multi).toContain('IWDA');
		expect(multi).toContain('Core World ETF');
		expect(multi).toContain('900.00');
		expect(multi).toContain('Broker EUR');
		expect(multi).toContain('>Lukas<');
		expect(multi).toContain('>Anna<');
		expect(multi).toContain('1 Apr 2025');
		expect(multi).toContain('>opening lot<');
		expect(multi).not.toContain('title="opening lot"');
		expect(multi).toContain('>Opening · 6<');
		expect(multi).toContain('>Closed<');
		expect(multi).toContain('>Hidden (options)<');
		expect(multi).toContain('Edit cost basis for IE00B4L5Y983 in Broker EUR');
		expect(multi).toContain('Clear cost basis for SOLD in Broker USD');
		expect(multi).toContain('size-11');

		// Single-person mode hides owner names
		const single = render(SettingsInstrumentsPage, {
			props: instrumentsPageProps({ costs: [sampleCosts[0]] }, { people: [BASE_SESSION.people[0]] })
		}).body;
		expect(single).toContain('1 override');
		expect(single).toContain('Broker EUR');
		expect(single).not.toContain('>Lukas<');

		// Unconfigured instruments.yaml (editable=false) still allows editing/clearing DB cost bases when writable
		const noYaml = render(SettingsInstrumentsPage, {
			props: instrumentsPageProps({ costs: [sampleCosts[0]], editable: false })
		}).body;
		expect(noYaml).toContain('Edit cost basis for IE00B4L5Y983 in Broker EUR');
		expect(noYaml).toContain('Clear cost basis for IE00B4L5Y983 in Broker EUR');

		// Read-only mode hides Edit and Clear actions
		const readOnly = render(SettingsInstrumentsPage, {
			props: instrumentsPageProps({ costs: [sampleCosts[0]], editable: false }, { read_only: true })
		}).body;
		expect(readOnly).not.toContain('Edit cost basis for IE00B4L5Y983 in Broker EUR');
		expect(readOnly).not.toContain('Clear cost basis for IE00B4L5Y983 in Broker EUR');
	});

	it('localizes Manual cost bases panel and status badges in Italian', () => {
		setLanguage('it');
		try {
			const emptyIt = render(SettingsInstrumentsPage, { props: instrumentsPageProps() }).body;
			expect(emptyIt).toContain('Costi di carico manuali');
			expect(emptyIt).toContain('Nessun costo di carico manuale');

			const filledIt = render(SettingsInstrumentsPage, {
				props: instrumentsPageProps({ costs: sampleCosts })
			}).body;
			expect(filledIt).toContain('3 costi manuali');
			expect(filledIt).toContain('>Iniziale · 6<');
			expect(filledIt).toContain('>Chiusa<');
			expect(filledIt).toContain('>Nascosta (opzioni)<');
			expect(filledIt).toContain('Modifica costo di carico per IE00B4L5Y983 in Broker EUR');
			expect(filledIt).toContain('Rimuovi costo di carico per SOLD in Broker USD');
		} finally {
			setLanguage('en');
		}
	});
});
