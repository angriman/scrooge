import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { MeasuredAccount, Pension, PensionChange, PensionsReport } from '#lib/types.js';
import AccountsBreakdown from './AccountsBreakdown.svelte';
import {
	changeOf,
	described,
	overLabel,
	rangeChoices,
	rangeYears,
	shownRange,
	totals
} from './pensions.js';

const NOTHING: PensionChange = {
	since: '2025-09-30',
	until: '2026-09-30',
	start: null,
	end: '43000.00',
	paid_in: null,
	twr: null,
	mwr: null,
	mwr_a_year: false,
	twr_since: null
};
const THREE_A: Pension = {
	owner: 'Lukas',
	account: 'Finpension 3a',
	pillar: 'Pillar 3a',
	value: '2345.00',
	cash: '145.00',
	stated: null,
	typed: false,
	changes: {
		'1y': {
			...NOTHING,
			start: '1000.00',
			end: '2345.00',
			paid_in: '1000.00',
			twr: '22.83',
			mwr_a_year: true
		},
		ytd: {
			...NOTHING,
			since: '2025-12-31',
			start: '1100.00',
			end: '2345.00',
			paid_in: '1000.00',
			twr: '11.67'
		},
		all: { ...NOTHING, since: '2025-08-30', start: '0.00', end: '2345.00', paid_in: '2000.00' },
		'2025': {
			...NOTHING,
			since: '2025-08-30',
			until: '2025-12-31',
			start: '0.00',
			end: '1100.00',
			paid_in: '1000.00',
			twr: '10.00'
		}
	}
};
const FUND: Pension = {
	owner: 'Anna',
	account: 'Pillar 2 AXA',
	pillar: 'Pillar 2',
	value: '43000.00',
	cash: null,
	stated: '2026-06-30',
	typed: false,
	changes: {
		'1y': NOTHING,
		ytd: { ...NOTHING, since: '2025-12-31', start: '40000.00' },
		all: { ...NOTHING, since: '2025-08-30' },
		'2025': { ...NOTHING, since: '2025-08-30', until: '2025-12-31', end: '40000.00' }
	}
};

describe('the range', () => {
	it('is the page’s, when every pension was measured over it', () => {
		expect(shownRange([FUND, THREE_A], '1y')).toBe('1y');
		expect(shownRange([FUND, THREE_A], '2025')).toBe('2025');
	});

	it('is the page’s default when one was not', () => {
		expect(shownRange([FUND, THREE_A], '2019')).toBe('ytd');
		expect(shownRange([FUND, THREE_A], '6m')).toBe('ytd');
	});

	it('is named after a figure as the performance view names it', () => {
		expect(overLabel(THREE_A, '1y')).toBe('over the past year');
		expect(overLabel(THREE_A, 'ytd')).toBe('this year');
		expect(overLabel(THREE_A, '2025')).toBe('from 31 Aug 2025 to 31 Dec 2025');
		expect(overLabel(THREE_A, 'all')).toBe('since 31 Aug 2025');
	});

	it('is offered as the time picker offers it, over the history the pensions have', () => {
		expect(rangeChoices([THREE_A]).map((o) => o.value)).toEqual(['1m', '6m', 'ytd', '1y', 'all']);
		expect(rangeChoices([]).map((o) => o.value)).toEqual(['1m', '6m', 'ytd', '1y']);
		expect(rangeYears([THREE_A, FUND])).toEqual(['2025']);
		expect(rangeYears([])).toEqual([]);
		// Omits years missing from any pension's measured changes map.
		const multiYear: Pension = {
			...THREE_A,
			changes: {
				...THREE_A.changes,
				all: { ...NOTHING, since: '2022-12-31', until: '2026-09-30' },
				'2024': THREE_A.changes['2025'],
				'2023': THREE_A.changes['2025']
			}
		};
		expect(rangeYears([multiYear])).toEqual(['2025', '2024', '2023']);
		expect(rangeYears([multiYear, FUND])).toEqual(['2025']);
	});
});

describe('a pension', () => {
	it('moved by what it is worth now less what it was worth then', () => {
		expect(changeOf(THREE_A, '1y')).toBe('1345.00');
		expect(changeOf(FUND, 'ytd')).toBe('3000.00');
	});

	it('moved over a past year up to that year’s end', () => {
		expect(changeOf(THREE_A, '2025')).toBe('1100.00');
	});

	it('has no change over a period that starts before anything was known of it', () => {
		expect(changeOf(FUND, '1y')).toBeNull();
	});

	it('says whose it is, its pillar, and its certificate or its cash', () => {
		expect(described(FUND, true)).toBe('Anna · Pillar 2 · certificate of 30 Jun 2026');
		expect(described({ ...FUND, stated: '2026-09-20', typed: true }, false)).toBe(
			'Pillar 2 · typed for 20 Sep 2026'
		);
		expect(described(THREE_A, false)).toBe('Pillar 3a · 145 of it cash');
		expect(described(THREE_A, false, 'CHF')).toBe('Pillar 3a · 145 Fr. of it cash');
		expect(described(THREE_A, true, 'EUR')).toBe('Lukas · Pillar 3a · 145 € of it cash');
		try {
			setCurrencyDisplay('code');
			expect(described(THREE_A, false, 'CHF')).toBe('Pillar 3a · 145 CHF of it cash');
		} finally {
			setCurrencyDisplay('symbol');
		}
	});
});

describe('the group', () => {
	it('adds up the pensions and the money paid into those that say it', () => {
		expect(totals([FUND, THREE_A], 'ytd')).toEqual({
			value: '45345.00',
			change: '4245.00',
			paidIn: '1000.00',
			paidInPartly: true
		});
		expect(totals([THREE_A], 'ytd').paidInPartly).toBe(false);
	});

	it('is worth what they were at the end of a past year', () => {
		expect(totals([FUND, THREE_A], '2025').value).toBe('41100.00');
	});

	it('has no change unless every pension’s is known', () => {
		expect(totals([FUND, THREE_A], '1y').change).toBeNull();
		expect(totals([FUND], '1y')).toEqual({
			value: '43000.00',
			change: null,
			paidIn: null,
			paidInPartly: false
		});
	});

	it('localizes pension descriptions in Italian', () => {
		setLanguage('it');
		try {
			expect(described(FUND, true)).toBe('Anna · 2º pilastro · certificato del 30 Giu 2026');
			expect(described(THREE_A, false)).toBe('Pilastro 3a · di cui 145 in liquidità');
			expect(described(THREE_A, false, 'CHF')).toBe('Pilastro 3a · di cui 145 Fr. in liquidità');
		} finally {
			setLanguage('en');
		}
	});

	it('renders AccountsBreakdown with aligned mobile pension rows, currency on cash, text-caption headings, and sr-only labels', () => {
		const broker: MeasuredAccount = {
			owner: 'Lukas',
			name: 'IBKR',
			accounts: ['IBKR USD'],
			start: '10000.00',
			end: '12500.00',
			net_flows: '1000.00',
			gain: '1500.00',
			twr: '14.50',
			mwr: null,
			mwr_a_year: false,
			twr_since: null
		};
		const pensionsReport: PensionsReport = {
			currency: 'CHF',
			day: '2026-09-30',
			pensions: [THREE_A]
		};
		const { body } = render(AccountsBreakdown, {
			props: {
				accounts: [broker],
				currency: 'CHF',
				people: true,
				since: null,
				pensions: pensionsReport,
				range: 'ytd'
			}
		});

		expect(body).toContain('Lukas · Pillar 3a · 145 Fr. of it cash');
		expect(body).not.toContain('text-[11px]');
		expect(body).toContain('motion-reduce:transition-none');
		expect(body).toContain('<span class="sr-only">Now: </span>');
		expect(body).toContain('<span class="sr-only">Put in: </span>');
		expect(body).toContain('<span class="sr-only">Gain: </span>');
		expect(body).toContain('<span class="sr-only">Time-weighted: </span>');
		// Mobile pension row stacks colored return % over balance instead of repeating returnInline in prose.
		expect(body).not.toContain('return +11.7%');
		expect(body).toMatch(/text-right sm:hidden[\s\S]*?\+11\.7%[\s\S]*?2’345/);

		// Pension-only card with picker=true renders RangePicker with past calendar years and handles Pillar 2 before its first certificate.
		const pensionOnly = render(AccountsBreakdown, {
			props: {
				accounts: [],
				currency: 'CHF',
				people: true,
				since: null,
				pensions: { currency: 'CHF', day: '2026-09-30', pensions: [THREE_A, FUND] },
				range: '2025',
				picker: true,
				onrange: () => {}
			}
		}).body;
		expect(pensionOnly).toContain('aria-label="Calendar year: 2025"');
		expect(pensionOnly).toContain('border-brand/40 bg-brand-soft font-medium text-ink');
		expect(pensionOnly).toContain('change not known');
	});
});
