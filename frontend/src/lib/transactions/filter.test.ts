import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { AccountGroup } from '#lib/types.js';
import AccountFilterPicker from './AccountFilterPicker.svelte';
import Filters from './Filters.svelte';
import KindPicker from './KindPicker.svelte';
import {
	ACCOUNT_VALUE_SEP,
	accountParentValue,
	accountPartValue,
	buildAccountFilterEntries,
	findActiveAccountValue,
	firstAccountValue,
	initialExpandedAccountGroups,
	isActiveAccount,
	parentGroupForAccount,
	searchAccountFilter,
	subAccountsFor
} from './accountFilter.js';
import {
	FIELDS,
	accountsName,
	activePeriodPreset,
	dimension,
	directionName,
	directionOptions,
	filtered,
	focusIfFinePointer,
	hydratePeriodBounds,
	isFlagEnabled,
	kindName,
	matchesPeriodPreset,
	parseKinds,
	periodName,
	periods,
	serializeKinds,
	toggleKind,
	validateAmountDraft,
	validatePeriodDraft
} from './filter.js';

afterEach(() => {
	setLanguage('en');
});

const at = (search: string) => {
	const url = new URL(`http://x/transactions${search}`);
	return {
		pathname: url.pathname,
		search: url.search,
		searchParams: url.searchParams
	};
};

describe('the filter of the transactions page', () => {
	it('is set by any of its fields, not by whose figures they are', () => {
		expect(filtered(at(''))).toBe(false);
		expect(filtered(at('?owner=Anna'))).toBe(false);
		expect(filtered(at('?text=rent'))).toBe(true);
		expect(filtered(at('?merchant=Coop'))).toBe(true);
		expect(FIELDS).toContain('merchant');
	});

	it('has a context only when it cuts to exactly one category, merchant or account', () => {
		expect(dimension(at('?category=Home&text=rent&from=2026'))).toEqual({
			name: 'category',
			value: 'Home'
		});
		expect(dimension(at('?merchant=Coop%20Bern&owner=Anna'))).toEqual({
			name: 'merchant',
			value: 'Coop Bern'
		});
		expect(dimension(at('?account=Migros&kind=expense'))).toEqual({
			name: 'account',
			value: 'Migros'
		});
		expect(dimension(at('?category=Home&account=Migros'))).toBeNull();
		expect(dimension(at('?text=rent&category='))).toBeNull();
	});

	it('offers periods counted from today, across the turn of a year', () => {
		const offered = periods('2026-01-12');
		expect(offered.map((period) => [period.from, period.to])).toEqual([
			['2026-01', '2026-01'],
			['2025-12', '2025-12'],
			['2025-12-14', '2026-01-12'],
			['2025-10-15', '2026-01-12'],
			['2025-02', '2026-01'],
			['2026', '2026'],
			['2025', '2025']
		]);
	});

	it('names a period it offers by its name and any other by its ends', () => {
		expect(periodName('2026-10', '2026-10', '2026-11-23')).toBe('Last month');
		expect(periodName('2026-10-25', '2026-11-23', '2026-11-23')).toBe('Last 30 days');
		expect(periodName('2026-08-26', '2026-11-23', '2026-11-23')).toBe('Last 90 days');
		expect(periodName('2024', '2024', '2026-11-23')).toBe('2024');
		expect(periodName('2026-03', '2026-05', '2026-11-23')).toBe('Mar 2026 to May 2026');
		expect(periodName('2026-03-02', '', '2026-11-23')).toBe('Since 2 Mar 2026');
		expect(periodName('', '', '2026-11-23')).toBeNull();
	});

	it('hydrates URL bounds, matches presets across compact/expanded forms, and validates drafts', () => {
		expect(hydratePeriodBounds('2026', '2026')).toEqual({
			from: '2026-01-01',
			to: '2026-12-31'
		});
		expect(hydratePeriodBounds('2026-03', '2026-05-15')).toEqual({
			from: '2026-03-01',
			to: '2026-05-15'
		});
		expect(hydratePeriodBounds('2026-09-01', '')).toEqual({ from: '2026-09-01', to: '' });
		expect(hydratePeriodBounds('', '2024-02')).toEqual({ from: '', to: '2024-02-29' });
		expect(hydratePeriodBounds('invalid', '2026-02-30')).toEqual({ from: '', to: '' });

		const offered = periods('2026-11-23');
		const thisYear = offered.find((p) => p.from === '2026' && p.to === '2026')!;
		expect(matchesPeriodPreset(thisYear, '2026', '2026')).toBe(true);
		expect(matchesPeriodPreset(thisYear, '2026-01-01', '2026-12-31')).toBe(true);
		expect(matchesPeriodPreset(thisYear, '2026-01-01', '2026-12-30')).toBe(false);
		expect(matchesPeriodPreset(thisYear, '2026', '')).toBe(false);

		// In December, Last 12 months (`2026-01..2026-12`) and This year (`2026..2026`) share
		// hydrated bounds; activePeriodPreset prefers the exact match so only one preset lights up.
		const decOffered = periods('2026-12-07');
		expect(activePeriodPreset(decOffered, '2026', '2026')?.label).toBe('This year');
		expect(activePeriodPreset(decOffered, '2026-01', '2026-12')?.label).toBe('Last 12 months');
		expect(activePeriodPreset(decOffered, '2026-09-01', '2026-09-15')).toBeNull();

		expect(validatePeriodDraft('', '')).toEqual({
			ok: true,
			from: '',
			to: '',
			fromInvalid: false,
			toInvalid: false,
			error: null
		});
		expect(validatePeriodDraft('2026-09-01', '')).toMatchObject({ ok: true, error: null });
		expect(validatePeriodDraft('', '2026-09-30')).toMatchObject({ ok: true, error: null });
		expect(validatePeriodDraft('2026-09-12', '2026-09-12')).toMatchObject({
			ok: true,
			error: null
		});
		expect(validatePeriodDraft('2026-02-30', '2026-03-01')).toMatchObject({
			ok: false,
			fromInvalid: true,
			toInvalid: false,
			error: 'invalidFrom'
		});
		expect(validatePeriodDraft('2026-02-01', '2025-02-29')).toMatchObject({
			ok: false,
			fromInvalid: false,
			toInvalid: true,
			error: 'invalidTo'
		});
		expect(validatePeriodDraft('2026-10-15', '2026-10-01')).toMatchObject({
			ok: false,
			fromInvalid: true,
			toInvalid: true,
			error: 'invertedRange'
		});
	});

	it('names every kind of row in words', () => {
		expect(kindName('internal')).toBe('Between own accounts');
		expect(kindName('something_new')).toBe('Something new');
		expect(kindName('dividend,interest,tax')).toBe('Dividends, Interest, Taxes');
	});

	it('names a kind of account as its chip says it, and filters by it', () => {
		expect(accountsName('broker')).toBe('Broker accounts');
		expect(accountsName('something')).toBe('something');
		expect(filtered(at('?accounts=broker'))).toBe(true);
	});

	it('translates period, kind and account labels into Italian', () => {
		setLanguage('it');
		expect(periodName('2026-10', '2026-10', '2026-11-23')).toBe('Mese scorso');
		expect(periodName('2026-10-25', '2026-11-23', '2026-11-23')).toBe('Ultimi 30 giorni');
		expect(periodName('2026-08-26', '2026-11-23', '2026-11-23')).toBe('Ultimi 90 giorni');
		expect(kindName('internal')).toBe('Tra propri conti');
		expect(kindName('dividend,interest,tax')).toBe('Dividendi, Interessi, Ritenute');
		expect(accountsName('broker')).toBe('Conti broker');
	});

	it('includes direction in FIELDS, filtered(), options, and localized chip rendering', () => {
		expect(FIELDS).toContain('direction');
		expect(filtered(at('?direction=in'))).toBe(true);
		expect(filtered(at('?direction=out'))).toBe(true);
		// Dimension context stays intact when direction is combined with an account filter.
		expect(dimension(at('?account=Swisscard&direction=out'))).toEqual({
			name: 'account',
			value: 'Swisscard'
		});

		expect(directionOptions()).toEqual([
			{ value: 'in', label: 'Money in' },
			{ value: 'out', label: 'Money out' }
		]);
		expect(directionName('in')).toBe('Money in');
		expect(directionName('OUT')).toBe('Money out');
		expect(directionName('other')).toBe('other');

		const baseProps = {
			accounts: ['Swisscard'],
			categories: [],
			kinds: ['expense', 'income'],
			today: '2026-11-23',
			merchants: async () => ({
				currency: 'CHF',
				since: null,
				through: null,
				merchants: [],
				others: [],
				errors: []
			}),
			onchange: () => {}
		};

		// Unset chip renders Money even in single-account workspaces (where Account chip hides).
		const unsetEn = render(Filters, { props: { ...baseProps, values: {} } }).body;
		expect(unsetEn).toContain('Money');
		expect(unsetEn).not.toContain('>Account<');

		const activeEn = render(Filters, {
			props: { ...baseProps, values: { direction: 'out' } }
		}).body;
		expect(activeEn).toContain('Money out');
		expect(activeEn).toContain('Clear money');

		setLanguage('it');
		expect(directionOptions()).toEqual([
			{ value: 'in', label: 'In entrata' },
			{ value: 'out', label: 'In uscita' }
		]);
		expect(directionName('in')).toBe('In entrata');
		expect(directionName('out')).toBe('In uscita');

		const unsetIt = render(Filters, { props: { ...baseProps, values: {} } }).body;
		expect(unsetIt).toContain('Direzione');

		const activeIt = render(Filters, {
			props: { ...baseProps, values: { direction: 'in' } }
		}).body;
		expect(activeIt).toContain('In entrata');
		expect(activeIt).toContain('Cancella filtro direzione');
	});

	it('includes exclude_transfers in FIELDS, filtered(), flag parsing, and localized toggle chip', () => {
		expect(FIELDS).toContain('exclude_transfers');
		expect(isFlagEnabled('1')).toBe(true);
		expect(isFlagEnabled('true')).toBe(true);
		expect(isFlagEnabled(' TRUE ')).toBe(true);
		expect(isFlagEnabled('0')).toBe(false);
		expect(isFlagEnabled('false')).toBe(false);
		expect(isFlagEnabled('no')).toBe(false);
		expect(isFlagEnabled('off')).toBe(false);
		expect(isFlagEnabled('')).toBe(false);
		expect(isFlagEnabled(null)).toBe(false);

		expect(filtered(at('?exclude_transfers=1'))).toBe(true);
		expect(filtered(at('?exclude_transfers=true'))).toBe(true);
		expect(filtered(at('?exclude_transfers=0'))).toBe(false);
		expect(filtered(at('?exclude_transfers=false'))).toBe(false);
		expect(filtered(at('?exclude_transfers='))).toBe(false);

		// Account dimension context stays intact when exclude_transfers is enabled.
		expect(dimension(at('?account=Migros&exclude_transfers=1'))).toEqual({
			name: 'account',
			value: 'Migros'
		});

		const baseProps = {
			accounts: ['Migros', 'Revolut'],
			categories: [],
			kinds: ['expense', 'income', 'transfer'],
			today: '2026-11-23',
			merchants: async () => ({
				currency: 'CHF',
				since: null,
				through: null,
				merchants: [],
				others: [],
				errors: []
			}),
			onchange: () => {}
		};

		const inactiveEn = render(Filters, { props: { ...baseProps, values: {} } }).body;
		const inactiveBtn =
			inactiveEn.match(/<button[^>]*>[\s\S]*?Exclude transfers[\s\S]*?<\/button>/)?.[0] ?? '';
		expect(inactiveBtn).toContain('aria-pressed="false"');
		expect(inactiveBtn).toContain('h-11');
		expect(inactiveBtn).toContain('sm:h-8');
		expect(inactiveBtn).toContain('focus-visible:ring-2');
		expect(inactiveBtn).not.toContain('bg-brand-soft');

		const activeEn = render(Filters, {
			props: { ...baseProps, values: { exclude_transfers: '1' } }
		}).body;
		const activeBtn =
			activeEn.match(/<button[^>]*>[\s\S]*?Exclude transfers[\s\S]*?<\/button>/)?.[0] ?? '';
		expect(activeBtn).toContain('aria-pressed="true"');
		expect(activeBtn).toContain('bg-brand-soft');

		const falsyEn = render(Filters, {
			props: { ...baseProps, values: { exclude_transfers: '0' } }
		}).body;
		const falsyBtn =
			falsyEn.match(/<button[^>]*>[\s\S]*?Exclude transfers[\s\S]*?<\/button>/)?.[0] ?? '';
		expect(falsyBtn).toContain('aria-pressed="false"');

		setLanguage('it');
		const activeIt = render(Filters, {
			props: { ...baseProps, values: { exclude_transfers: '1' } }
		}).body;
		const itBtn =
			activeIt.match(/<button[^>]*>[\s\S]*?Escludi trasferimenti[\s\S]*?<\/button>/)?.[0] ?? '';
		expect(itBtn).toContain('aria-pressed="true"');
		expect(itBtn).toContain('bg-brand-soft');
	});

	it('wires searchable CategoryFilterPicker into the Category chip with localized active/clear labels', () => {
		const filtersSource = readFileSync(new URL('./Filters.svelte', import.meta.url), 'utf8');
		expect(filtersSource).toContain('<CategoryFilterPicker');
		expect(filtersSource).toContain('contentClass="flex flex-col overflow-hidden"');
		expect(filtersSource).toContain('<PeriodPicker');

		const baseProps = {
			accounts: ['Migros', 'Revolut'],
			categories: [
				{ heading: 'Food', names: ['Food', 'Groceries'] },
				{ heading: 'Income', names: ['Salary'] }
			],
			kinds: ['expense', 'income'],
			today: '2026-11-23',
			merchants: async () => ({
				currency: 'CHF',
				since: null,
				through: null,
				merchants: [],
				others: [],
				errors: []
			}),
			onchange: () => {}
		};

		const activeEn = render(Filters, {
			props: { ...baseProps, values: { category: 'Groceries' } }
		}).body;
		expect(activeEn).toContain('Groceries');
		expect(activeEn).toContain('Clear category');

		setLanguage('it');
		const activeIt = render(Filters, {
			props: { ...baseProps, values: { category: 'Spesa' } }
		}).body;
		expect(activeIt).toContain('Spesa');
		expect(activeIt).toContain('Cancella filtro categoria');
	});

	it('parses, serializes, orders, and toggles multi-select kinds cleanly', () => {
		const canonical = ['expense', 'income', 'interest', 'dividend', 'tax'];

		expect(parseKinds(null)).toEqual([]);
		expect(parseKinds(undefined)).toEqual([]);
		expect(parseKinds('')).toEqual([]);
		expect(parseKinds('   ')).toEqual([]);
		expect(parseKinds(',,,')).toEqual([]);
		expect(parseKinds('dividend,interest,tax')).toEqual(['dividend', 'interest', 'tax']);
		expect(parseKinds(' dividend , , dividend , tax ')).toEqual(['dividend', 'tax']);

		expect(kindName('dividend, ,dividend,tax')).toBe('Dividends, Taxes');
		expect(kindName(',,,')).toBe('');
		expect(kindName('   ')).toBe('');

		expect(serializeKinds([], canonical)).toBeNull();
		expect(serializeKinds([' ', ''], canonical)).toBeNull();
		expect(serializeKinds(['tax', 'dividend', 'interest'], canonical)).toBe(
			'interest,dividend,tax'
		);
		expect(serializeKinds(['tax', 'dividend', 'custom_kind'], ['expense', 'dividend'])).toBe(
			'dividend,tax,custom_kind'
		);

		expect(toggleKind(undefined, 'dividend', canonical)).toBe('dividend');
		expect(toggleKind('dividend,interest,tax', 'dividend', canonical)).toBe('interest,tax');
		expect(toggleKind('tax', 'interest', canonical)).toBe('interest,tax');
		expect(toggleKind('dividend', 'dividend', canonical)).toBeNull();
		expect(toggleKind('dividend', '   ', canonical)).toBe('dividend');
		expect(toggleKind('', '   ', canonical)).toBeNull();

		setLanguage('it');
		expect(kindName('dividend, ,dividend,tax')).toBe('Dividendi, Ritenute');
	});

	it('validates amount draft bounds with decimal precision and rejects inverted or malformed inputs', () => {
		expect(validateAmountDraft('', '')).toEqual({
			ok: true,
			min: '',
			max: '',
			minInvalid: false,
			maxInvalid: false,
			error: null
		});
		expect(validateAmountDraft('250', '')).toEqual({
			ok: true,
			min: '250',
			max: '',
			minInvalid: false,
			maxInvalid: false,
			error: null
		});
		expect(validateAmountDraft('', '500')).toEqual({
			ok: true,
			min: '',
			max: '500',
			minInvalid: false,
			maxInvalid: false,
			error: null
		});
		expect(validateAmountDraft('100', '100')).toMatchObject({ ok: true, error: null });
		expect(validateAmountDraft('100.00', '100')).toMatchObject({ ok: true, error: null });
		expect(validateAmountDraft('0', '0')).toMatchObject({ ok: true, error: null });
		expect(validateAmountDraft(' 1’250.50 ', ' 2,000 ')).toEqual({
			ok: true,
			min: "1'250.50",
			max: '2,000',
			minInvalid: false,
			maxInvalid: false,
			error: null
		});

		// Inverted bounds (including grouped thousands and > 53-bit precision decimals).
		expect(validateAmountDraft('500', '100')).toEqual({
			ok: false,
			min: '500',
			max: '100',
			minInvalid: true,
			maxInvalid: true,
			error: 'invertedRange'
		});
		expect(validateAmountDraft('1’500', '900')).toEqual({
			ok: false,
			min: "1'500",
			max: '900',
			minInvalid: true,
			maxInvalid: true,
			error: 'invertedRange'
		});
		expect(validateAmountDraft('0.01', '0')).toMatchObject({
			ok: false,
			minInvalid: true,
			maxInvalid: true,
			error: 'invertedRange'
		});
		expect(validateAmountDraft('10000000000000000.01', '10000000000000000.00')).toMatchObject({
			ok: false,
			minInvalid: true,
			maxInvalid: true,
			error: 'invertedRange'
		});
		expect(validateAmountDraft('10000000000000000.00', '10000000000000000.01')).toMatchObject({
			ok: true,
			error: null
		});

		// Malformed inputs flag only the invalid bound(s) with invalidAmount.
		expect(validateAmountDraft('abc', '100')).toEqual({
			ok: false,
			min: 'abc',
			max: '100',
			minInvalid: true,
			maxInvalid: false,
			error: 'invalidAmount'
		});
		expect(validateAmountDraft('100', '-50')).toEqual({
			ok: false,
			min: '100',
			max: '-50',
			minInvalid: false,
			maxInvalid: true,
			error: 'invalidAmount'
		});
		expect(validateAmountDraft('12.', '.50')).toEqual({
			ok: false,
			min: '12.',
			max: '.50',
			minInvalid: true,
			maxInvalid: true,
			error: 'invalidAmount'
		});
	});

	it('renders KindPicker checkboxes, Only actions, and Clear footer in EN and IT', () => {
		const kinds = ['expense', 'income', 'interest', 'dividend', 'tax'];

		const multiEn = render(KindPicker, {
			props: {
				current: 'dividend,interest,tax',
				kinds,
				onchange: () => {},
				onclose: () => {}
			}
		}).body;
		expect(multiEn).toContain('aria-label="Transaction kinds"');
		expect(multiEn.match(/role="checkbox"[^>]*aria-checked="true"/g)).toHaveLength(3);
		expect(multiEn.match(/role="checkbox"[^>]*aria-checked="false"/g)).toHaveLength(2);
		expect(multiEn).toContain('aria-label="Show only Dividends"');
		expect(multiEn).toContain('>Only<');
		expect(multiEn).toContain('3 selected');
		expect(multiEn).toContain('>Clear<');

		const singleEn = render(KindPicker, {
			props: { current: 'dividend', kinds, onchange: () => {}, onclose: () => {} }
		}).body;
		expect(singleEn.match(/role="checkbox"[^>]*aria-checked="true"/g)).toHaveLength(1);
		expect(singleEn).toContain('1 selected');
		expect(singleEn).toContain('>Clear<');

		for (const emptyCurrent of ['', ',,,']) {
			const emptyEn = render(KindPicker, {
				props: { current: emptyCurrent, kinds, onchange: () => {}, onclose: () => {} }
			}).body;
			expect(emptyEn.match(/role="checkbox"[^>]*aria-checked="true"/g)).toBeNull();
			expect(emptyEn.match(/role="checkbox"[^>]*aria-checked="false"/g)).toHaveLength(5);
			expect(emptyEn).not.toContain('>Clear<');
			expect(emptyEn).not.toContain('selected');
		}

		setLanguage('it');
		const multiIt = render(KindPicker, {
			props: {
				current: 'dividend,interest,tax',
				kinds,
				onchange: () => {},
				onclose: () => {}
			}
		}).body;
		expect(multiIt).toContain('aria-label="Tipi di movimento"');
		expect(multiIt.match(/role="checkbox"[^>]*aria-checked="true"/g)).toHaveLength(3);
		expect(multiIt).toContain('aria-label="Mostra solo Dividendi"');
		expect(multiIt).toContain('>Solo<');
		expect(multiIt).toContain('3 selezionati');
		expect(multiIt).toContain('>Cancella<');

		const singleIt = render(KindPicker, {
			props: { current: 'dividend', kinds, onchange: () => {}, onclose: () => {} }
		}).body;
		expect(singleIt).toContain('1 selezionato');
	});

	it('wires KindPicker, amount range validation, and scrooge-ui accessibility into Filters', () => {
		const pickerSource = readFileSync(new URL('./KindPicker.svelte', import.meta.url), 'utf8');
		const filtersSource = readFileSync(new URL('./Filters.svelte', import.meta.url), 'utf8');

		expect(pickerSource).toContain('role="checkbox"');
		expect(pickerSource).toContain('aria-checked={active}');
		expect(pickerSource).toContain('min-h-11');
		expect(pickerSource).toContain('min-w-11');
		expect(pickerSource).toContain('focus:outline-none');
		expect(pickerSource).toContain('focus-visible:ring-2');
		expect(pickerSource).toContain('focus-visible:ring-focus');
		expect(pickerSource).toContain('motion-reduce:transition-none');
		expect(pickerSource).toContain('overscroll-contain');

		expect(filtersSource).toContain('<KindPicker');
		expect(filtersSource).toContain('validateAmountDraft');
		expect(filtersSource).toContain('novalidate');
		expect(filtersSource).toContain('role="alert"');
		expect(filtersSource).toContain('aria-invalid={minInvalid');
		expect(filtersSource).toContain('aria-invalid={maxInvalid');
		expect(filtersSource).toContain('aria-describedby=');
		expect(filtersSource).toContain('border-loss ring-1 ring-loss/40');

		const baseProps = {
			accounts: ['Migros', 'Revolut'],
			categories: [],
			kinds: ['expense', 'income', 'interest', 'dividend', 'tax'],
			today: '2026-11-23',
			merchants: async () => ({
				currency: 'CHF',
				since: null,
				through: null,
				merchants: [],
				others: [],
				errors: []
			}),
			onchange: () => {}
		};

		const multiKindEn = render(Filters, {
			props: { ...baseProps, values: { kind: 'dividend,interest,tax' } }
		}).body;
		expect(multiKindEn).toContain('Dividends, Interest, Taxes');
		expect(multiKindEn).toContain('Clear kind');

		const blankKindEn = render(Filters, {
			props: { ...baseProps, values: { kind: ',,,' } }
		}).body;
		expect(blankKindEn).not.toContain('Clear kind');

		setLanguage('it');
		const multiKindIt = render(Filters, {
			props: { ...baseProps, values: { kind: 'dividend,interest,tax' } }
		}).body;
		expect(multiKindIt).toContain('Dividendi, Interessi, Ritenute');
		expect(multiKindIt).toContain('Cancella filtro tipo');
	});

	it('normalizes multi-currency account groups, detects active sub-accounts, and ranks search hits', () => {
		const groups: AccountGroup[] = [
			{ name: 'IBKR', parts: ['IBKR CHF', 'IBKR EUR', 'IBKR USD'] },
			{ name: 'Migros', parts: ['Migros'] },
			{ name: 'Revolut', parts: ['Revolut CHF', 'Revolut EUR', 'Revolut USD'] },
			{ name: 'Wise', parts: ['Wise', 'Wise CHF', 'Wise EUR', 'Wise USD', 'Wise EUR'] },
			{ name: 'Crédit Agricole', parts: ['Crédit Agricole'] },
			{ name: 'Post-Finance', parts: [] },
			{ name: 'Broker', parts: ['Broker CHF', 'EUR Margin'] }
		];

		expect(subAccountsFor(groups[0])).toEqual(['IBKR CHF', 'IBKR EUR', 'IBKR USD']);
		expect(subAccountsFor(groups[1])).toEqual([]);
		expect(subAccountsFor(groups[3])).toEqual(['Wise CHF', 'Wise EUR', 'Wise USD']);
		expect(subAccountsFor(groups[5])).toEqual([]);

		const entries = buildAccountFilterEntries(groups);
		const values = entries.map((e) => e.value);
		expect(new Set(values).size).toBe(values.length);
		expect(values.every((v) => !v.includes('\u0000'))).toBe(true);
		expect(accountParentValue('Wise')).toBe(`group${ACCOUNT_VALUE_SEP}Wise`);
		expect(accountPartValue('Wise', 'Wise EUR')).toBe(
			`part${ACCOUNT_VALUE_SEP}Wise${ACCOUNT_VALUE_SEP}Wise EUR`
		);
		expect(entries.find((e) => e.name === 'Wise')).toMatchObject({
			parentName: null,
			currencyCount: 3,
			isSubAccount: false
		});
		expect(entries.find((e) => e.name === 'Migros')).toMatchObject({
			parentName: null,
			currencyCount: 0,
			isSubAccount: false
		});
		expect(entries.find((e) => e.name === 'Wise EUR')).toMatchObject({
			parentName: 'Wise',
			currencyCount: 0,
			isSubAccount: true
		});

		expect(firstAccountValue(groups)).toBe('group^@IBKR');
		expect(firstAccountValue([])).toBe('');
		expect(isActiveAccount('Wise EUR', ' wise eur ')).toBe(true);
		expect(isActiveAccount('Wise', '')).toBe(false);
		expect(parentGroupForAccount(groups, 'Wise EUR')).toBe('Wise');
		expect(parentGroupForAccount(groups, 'Wise')).toBeNull();
		expect(parentGroupForAccount(groups, 'Migros')).toBeNull();
		expect(initialExpandedAccountGroups(groups, 'Wise EUR')).toEqual({ Wise: true });
		expect(initialExpandedAccountGroups(groups, 'Wise')).toEqual({});
		expect(findActiveAccountValue(groups, 'Wise EUR')).toBe('part^@Wise^@Wise EUR');
		expect(findActiveAccountValue(groups, 'wise')).toBe('group^@Wise');
		expect(findActiveAccountValue(groups, 'unknown')).toBe('');

		// Exact parent ("Wise") ranks ahead of its prefix sub-accounts.
		expect(searchAccountFilter(entries, 'Wise').map((h) => h.name)).toEqual([
			'Wise',
			'Wise CHF',
			'Wise EUR',
			'Wise USD'
		]);

		// Currency query ("EUR") matches currency sub-accounts directly without picking parent groups.
		expect(searchAccountFilter(entries, 'EUR').map((h) => h.name)).toEqual([
			'EUR Margin',
			'IBKR EUR',
			'Revolut EUR',
			'Wise EUR'
		]);

		// Multi-word and reversed-order queries narrow to the exact sub-account and rank prefix over substring.
		expect(searchAccountFilter(entries, 'wise eur').map((h) => h.name)).toEqual(['Wise EUR']);
		expect(searchAccountFilter(entries, 'eur wise').map((h) => h.name)).toEqual(['Wise EUR']);
		expect(searchAccountFilter(entries, 'ibkr u').map((h) => h.name)).toEqual([
			'IBKR USD',
			'IBKR EUR'
		]);
		expect(searchAccountFilter(entries, 'ibkr us').map((h) => h.name)).toEqual(['IBKR USD']);

		// Name substring matches group and sub-accounts in group order.
		expect(searchAccountFilter(entries, 'vol').map((h) => h.name)).toEqual([
			'Revolut',
			'Revolut CHF',
			'Revolut EUR',
			'Revolut USD'
		]);

		// Cross-field (part + parentName) and parent-only hits surface sub-accounts automatically.
		expect(searchAccountFilter(entries, 'broker margin').map((h) => h.name)).toEqual([
			'EUR Margin'
		]);
		expect(searchAccountFilter(entries, 'broker').map((h) => h.name)).toEqual([
			'Broker',
			'Broker CHF',
			'EUR Margin'
		]);

		// Accent-insensitive matching, punctuation fallback, and empty/unmatched queries.
		expect(searchAccountFilter(entries, 'credit').map((h) => h.name)).toEqual(['Crédit Agricole']);
		expect(searchAccountFilter(entries, '-').map((h) => h.name)).toEqual(['Post-Finance']);
		expect(searchAccountFilter(entries, '')).toEqual([]);
		expect(searchAccountFilter(entries, '   ')).toEqual([]);
		expect(searchAccountFilter(entries, 'zzzz')).toEqual([]);
	});

	it('focusIfFinePointer focuses on fine pointers and skips on coarse pointers or null', () => {
		const focus = vi.fn();
		const el = { focus } as unknown as HTMLElement;
		const originalWindow = globalThis.window;

		try {
			focusIfFinePointer(null);
			expect(focus).not.toHaveBeenCalled();

			Object.defineProperty(globalThis, 'window', {
				configurable: true,
				value: { matchMedia: () => ({ matches: true }) }
			});
			focusIfFinePointer(el);
			expect(focus).not.toHaveBeenCalled();

			Object.defineProperty(globalThis, 'window', {
				configurable: true,
				value: { matchMedia: () => ({ matches: false }) }
			});
			focusIfFinePointer(el);
			expect(focus).toHaveBeenCalledTimes(1);
			expect(focus).toHaveBeenCalledWith({ preventScroll: true });
		} finally {
			Object.defineProperty(globalThis, 'window', {
				configurable: true,
				value: originalWindow
			});
		}
	});

	it('renders AccountFilterPicker collapsible tree, active sub-account expansion, and a11y invariants in EN and IT', () => {
		const groups: AccountGroup[] = [
			{ name: 'IBKR', parts: ['IBKR CHF', 'IBKR EUR', 'IBKR USD'] },
			{ name: 'Migros', parts: ['Migros'] },
			{ name: 'Wise', parts: ['Wise CHF', 'Wise EUR'] }
		];

		const idleEn = render(AccountFilterPicker, {
			props: { current: '', groups, onpick: () => {} }
		}).body;
		expect(idleEn).toContain('placeholder="Search accounts…"');
		expect(idleEn).toContain('aria-label="Accounts"');
		expect(idleEn).toContain('3 currencies');
		expect(idleEn).toContain('aria-expanded="false"');
		expect(idleEn).not.toContain('Wise EUR');

		const activeSubEn = render(AccountFilterPicker, {
			props: { current: 'Wise EUR', groups, onpick: () => {} }
		}).body;
		expect(activeSubEn).toContain('aria-expanded="true"');
		expect(activeSubEn).toContain('Wise CHF');
		expect(activeSubEn).toContain('Wise EUR');
		const wiseEurItem =
			activeSubEn.match(
				/<div[^>]*data-value="part\^@Wise\^@Wise EUR"[^>]*role="option"[\s\S]*?<\/div>/
			)?.[0] ??
			activeSubEn.match(
				/<div[^>]*role="option"[^>]*data-value="part\^@Wise\^@Wise EUR"[\s\S]*?<\/div>/
			)?.[0] ??
			'';
		expect(wiseEurItem).toContain('aria-selected="true"');
		expect(wiseEurItem).toContain('(chosen)');

		setLanguage('it');
		const activeSubIt = render(AccountFilterPicker, {
			props: { current: 'Wise EUR', groups, onpick: () => {} }
		}).body;
		expect(activeSubIt).toContain('placeholder="Cerca conti…"');
		expect(activeSubIt).toContain('aria-label="Conti"');
		expect(activeSubIt).toContain('3 valute');
		expect(activeSubIt).toContain('(selezionato)');

		const pickerSource = readFileSync(
			new URL('./AccountFilterPicker.svelte', import.meta.url),
			'utf8'
		);
		const pickerMarkup = pickerSource.slice(pickerSource.indexOf('</script>'));
		expect(pickerSource).toContain('shouldFilter={false}');
		expect(pickerSource).toContain('loop');
		expect(pickerSource).toContain('--bits-popover-content-available-height');
		expect(pickerSource).toContain('overscroll-contain');
		expect(pickerSource).toContain('min-h-11');
		expect(pickerSource).toContain('size-11');
		expect(pickerSource).toContain('sm:size-7');
		expect(pickerSource).toContain('focus-visible:ring-2');
		expect(pickerSource).toContain('focus-visible:ring-focus');
		expect(pickerSource).toContain('motion-reduce:transition-none');
		expect(pickerSource).toContain('role="status"');
		expect(pickerSource).toContain("t('transactions.accountPickerNoMatches')");
		expect(pickerSource).toContain("event.key === 'Enter'");
		expect(pickerSource).toContain('event.stopPropagation()');
		expect(pickerMarkup).not.toMatch(/<label[\s>]/);
	});

	it('wires AccountFilterPicker, main search clear button, and focus-visible polish into Filters', () => {
		const filtersSource = readFileSync(new URL('./Filters.svelte', import.meta.url), 'utf8');
		expect(filtersSource).toContain('<AccountFilterPicker');
		expect(filtersSource).toContain('role="searchbox"');
		expect(filtersSource).not.toContain('type="search"');
		expect(filtersSource).toContain('focusIfFinePointer');
		expect(filtersSource.match(/contentClass="flex flex-col overflow-hidden"/g)?.length).toBe(3);
		expect(filtersSource).toMatch(
			/const option =\s*'[^']*motion-reduce:transition-none[^']*focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus/
		);

		const baseProps = {
			accounts: ['Migros', 'Wise CHF', 'Wise EUR'],
			accountGroups: [
				{ name: 'Migros', parts: ['Migros'] },
				{ name: 'Wise', parts: ['Wise CHF', 'Wise EUR'] }
			],
			categories: [],
			kinds: ['expense', 'income'],
			today: '2026-11-23',
			merchants: async () => ({
				currency: 'CHF',
				since: null,
				through: null,
				merchants: [],
				others: [],
				errors: []
			}),
			onchange: () => {}
		};

		const emptySearchEn = render(Filters, { props: { ...baseProps, values: {} } }).body;
		expect(emptySearchEn).toContain('type="text"');
		expect(emptySearchEn).toContain('role="searchbox"');
		expect(emptySearchEn).not.toContain('aria-label="Clear search"');

		const filledSearchEn = render(Filters, {
			props: { ...baseProps, values: { text: 'Coop', account: 'Wise EUR' } }
		}).body;
		const clearSearchBtn =
			filledSearchEn.match(/<button[^>]*aria-label="Clear search"[^>]*>[\s\S]*?<\/button>/)?.[0] ??
			'';
		expect(clearSearchBtn).toContain('size-11');
		expect(clearSearchBtn).toContain('sm:size-7');
		expect(clearSearchBtn).toContain('focus-visible:ring-2');
		expect(clearSearchBtn).toContain('focus-visible:ring-focus');
		expect(clearSearchBtn).toContain('motion-reduce:transition-none');
		expect(filledSearchEn).toContain('Wise EUR');
		expect(filledSearchEn).toContain('Clear account');

		setLanguage('it');
		const filledSearchIt = render(Filters, {
			props: { ...baseProps, values: { text: 'Coop' } }
		}).body;
		expect(filledSearchIt).toContain('aria-label="Cancella ricerca"');
	});

	it('renders an inline Clear filters link inside the filter chips group only when clearHref is set', () => {
		const baseProps = {
			accounts: ['Migros', 'Revolut'],
			categories: [],
			kinds: ['expense', 'income'],
			today: '2026-11-23',
			merchants: async () => ({
				currency: 'CHF',
				since: null,
				through: null,
				merchants: [],
				others: [],
				errors: []
			}),
			onchange: () => {}
		};

		const omitted = render(Filters, { props: { ...baseProps, values: {} } }).body;
		expect(omitted).not.toContain('Clear filters');

		const nulled = render(Filters, {
			props: { ...baseProps, values: { text: 'Coop' }, clearHref: null }
		}).body;
		expect(nulled).not.toContain('Clear filters');

		const shownEn = render(Filters, {
			props: { ...baseProps, values: { text: 'Coop' }, clearHref: '/transactions?owner=Anna' }
		}).body;
		const chipGroup =
			shownEn.match(/<div[^>]*role="group"[^>]*aria-label="Filters"[^>]*>[\s\S]*?<\/div>/)?.[0] ??
			'';
		const clearLink =
			chipGroup.match(/<a[^>]*href="\/transactions\?owner=Anna"[^>]*>[\s\S]*?<\/a>/)?.[0] ?? '';
		expect(clearLink).toContain('Clear filters');
		expect(clearLink).toContain('min-h-11');
		expect(clearLink).toContain('sm:min-h-8');
		expect(clearLink).toContain('focus-visible:ring-2');
		expect(clearLink).toContain('focus-visible:ring-focus');
		expect(clearLink).toContain('motion-reduce:transition-none');

		setLanguage('it');
		const shownIt = render(Filters, {
			props: { ...baseProps, values: { text: 'Coop' }, clearHref: '/transactions' }
		}).body;
		expect(shownIt).toContain('Azzera filtri');
	});
});
