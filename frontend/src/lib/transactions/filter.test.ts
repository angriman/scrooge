import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import Filters from './Filters.svelte';
import {
	FIELDS,
	accountsName,
	activePeriodPreset,
	dimension,
	directionName,
	directionOptions,
	filtered,
	hydratePeriodBounds,
	isFlagEnabled,
	kindName,
	matchesPeriodPreset,
	periodName,
	periods,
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
});
