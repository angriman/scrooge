import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import Filters from './Filters.svelte';
import {
	FIELDS,
	accountsName,
	dimension,
	directionName,
	directionOptions,
	filtered,
	kindName,
	periodName,
	periods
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
			['2025-02', '2026-01'],
			['2026', '2026'],
			['2025', '2025']
		]);
	});

	it('names a period it offers by its name and any other by its ends', () => {
		expect(periodName('2026-10', '2026-10', '2026-11-23')).toBe('Last month');
		expect(periodName('2024', '2024', '2026-11-23')).toBe('2024');
		expect(periodName('2026-03', '2026-05', '2026-11-23')).toBe('Mar 2026 to May 2026');
		expect(periodName('2026-03-02', '', '2026-11-23')).toBe('Since 2 Mar 2026');
		expect(periodName('', '', '2026-11-23')).toBeNull();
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
});
