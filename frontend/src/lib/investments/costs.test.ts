import { error } from '@sveltejs/kit';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setLanguage, t } from '#lib/i18n/index.svelte.js';
import type { CostsReport, CostYear } from '#lib/types.js';
import Costs from './Costs.svelte';
import {
	costsAnything,
	costsOf,
	hasInterest,
	INTEREST_CHARGED,
	newestFirst,
	parts,
	whyNot
} from './costs.js';

const YEAR: CostYear = {
	year: 2025,
	commissions: '1.60',
	tax: '0.00',
	interest: '0.00',
	total: '1.60',
	paid: '80.00',
	tax_share: '0.000',
	last: '2025-12-31',
	whole: true
};
const SO_FAR: CostYear = {
	...YEAR,
	year: 2026,
	commissions: '11.80',
	tax: '15.25',
	interest: '0.00',
	total: '27.05',
	last: '2026-08-31',
	whole: false
};

describe('what investing costs', () => {
	it('lists the years newest first, leaving those it was given as they were', () => {
		const years = [YEAR, SO_FAR];
		expect(newestFirst(years).map((year) => year.year)).toEqual([2026, 2025]);
		expect(years[0]).toBe(YEAR);
	});

	it('says what an account cost is made of', () => {
		expect(parts({ commissions: '3.40', tax: '13.50' })).toBe('commissions 3, tax withheld 14');
		expect(parts({ commissions: '0.00', tax: '1.75' })).toBe('tax withheld 2');
		expect(parts({ commissions: '3.40', tax: '13.50', interest: '9.00' })).toBe(
			'commissions 3, tax withheld 14, interest charged 9'
		);
		expect(parts({ commissions: '8.93', tax: '0.00', interest: '0.14' })).toBe(
			'commissions 9, interest charged 0.14'
		);
	});

	it('detects whether any year has non-zero debit interest', () => {
		expect(hasInterest({ years: [YEAR, SO_FAR] })).toBe(false);
		expect(hasInterest({ years: [YEAR, { ...SO_FAR, interest: '9.00' }] })).toBe(true);
	});

	it('says an account was refunded more commissions than it was charged', () => {
		expect(parts({ commissions: '-2.00', tax: '0.00' })).toBe('commissions refunded 2');
	});

	it('says whether anything cost something', () => {
		expect(costsAnything({ years: [YEAR, SO_FAR] })).toBe(true);
		expect(costsAnything({ years: [{ ...YEAR, total: '0.00' }] })).toBe(false);
		expect(costsAnything({ years: [] })).toBe(false);
	});

	it('says why the costs could not be loaded', () => {
		let failed: unknown;
		try {
			error(400, "No owner named 'Nobody'.");
		} catch (thrown) {
			failed = thrown;
		}
		expect(whyNot(failed)).toBe("No owner named 'Nobody'.");
		expect(whyNot(new TypeError('Failed to fetch'))).toBe('Failed to fetch.');
		expect(whyNot('?')).toBe('');
	});

	it('opens the commissions of a year on broker accounts alone, for the person shown', () => {
		expect(costsOf({ category: 'fees', year: 2026 }, 'Lukas').toString()).toBe(
			'owner=Lukas&category=fees&accounts=broker&from=2026&to=2026'
		);
		expect(costsOf({ category: 'fees' }, null).toString()).toBe('category=fees&accounts=broker');
	});

	it('opens the tax withheld of a year wherever it was withheld', () => {
		expect(costsOf({ category: 'withholding_tax', year: 2026 }, null).toString()).toBe(
			'category=withholding_tax&from=2026&to=2026'
		);
	});

	it('opens the commissions and tax of a broker account, of its owner', () => {
		expect(costsOf({ account: 'IBKR USD', owner: 'Anna', broker: true }, null).toString()).toBe(
			'owner=Anna&account=IBKR+USD&kind=commission%2Ctax'
		);
		expect(
			costsOf(
				{ account: 'IBKR USD', owner: 'Anna', broker: true, hasInterest: true },
				null
			).toString()
		).toBe('owner=Anna&account=IBKR+USD&kind=commission%2Ctax%2Cinterest');
		expect(
			costsOf(
				{
					account: 'IBKR CHF',
					owner: 'Lukas',
					broker: true,
					hasInterest: true,
					onlyInterest: true
				},
				null
			).toString()
		).toBe('owner=Lukas&account=IBKR+CHF&category=interest_charged');
	});

	it('opens broker debit interest for a year or every year', () => {
		expect(costsOf({ category: INTEREST_CHARGED, year: 2026 }, 'Lukas').toString()).toBe(
			'owner=Lukas&category=interest_charged&accounts=broker&from=2026&to=2026'
		);
		expect(costsOf({ category: INTEREST_CHARGED }, null).toString()).toBe(
			'category=interest_charged&accounts=broker'
		);
	});

	it('opens only the tax withheld of another account: its fees are no cost of investing', () => {
		// A bank account listed for 1.75 of tax withheld, whose fee of 5 the panel does not count.
		expect(costsOf({ account: 'Migros', owner: 'Lukas', broker: false }, 'Lukas').toString()).toBe(
			'owner=Lukas&account=Migros&category=withholding_tax'
		);
	});

	it('localizes cost parts into Italian', () => {
		setLanguage('it');
		try {
			expect(parts({ commissions: '3.40', tax: '13.50' })).toBe('commissioni 3, ritenute 14');
			expect(parts({ commissions: '3.40', tax: '0.00', interest: '9.00' })).toBe(
				'commissioni 3, interessi passivi 9'
			);
			expect(parts({ commissions: '-2.00', tax: '0.00' })).toBe('commissioni rimborsate 2');
		} finally {
			setLanguage('en');
		}
	});

	it('names the tax share column clearly and leaves layout out of the footnote', () => {
		setLanguage('en');
		expect(t('costs.colTaxOfWhatPaid')).toBe('Tax, of what was paid');
		expect(t('costs.footnote')).not.toMatch(/tablet|width/i);

		setLanguage('it');
		try {
			expect(t('costs.colTaxOfWhatPaid')).toBe('Ritenute sui proventi');
			expect(t('costs.footnote')).not.toMatch(/tablet|schermo/i);
		} finally {
			setLanguage('en');
		}
	});

	it('includes currency symbols in account parts when a currency is provided', () => {
		setLanguage('en');
		expect(parts({ commissions: '3.40', tax: '13.50', interest: '0.14' }, 'EUR')).toBe(
			'commissions 3 €, tax withheld 14 €, interest charged 0.14 €'
		);
	});

	it('renders the concise currency note, All years scope badge, overflow-x-auto table wrapper, nowrap year cells, debit interest column, and mobile tax share', () => {
		setLanguage('en');
		const report: CostsReport = {
			currency: 'EUR',
			through: '2026-08-31',
			years: [YEAR, { ...SO_FAR, interest: '9.00', total: '36.05' }],
			totals: {
				commissions: '13.40',
				tax: '15.25',
				interest: '9.00',
				total: '37.65',
				paid: '160.00',
				tax_share: '9.5'
			},
			accounts: [
				{
					owner: 'Anna',
					account: 'IBKR EUR',
					name: 'IBKR EUR',
					commissions: '13.40',
					tax: '15.25',
					interest: '9.00',
					total: '37.65',
					broker: true
				}
			]
		};
		const { body } = render(Costs, { props: { costs: report, owner: null } });
		expect(body).toContain('Amounts in €');
		expect(body).not.toContain('What investing cost each year');
		expect(body).toContain('All years');
		expect(body).toContain('aria-label="About investment costs"');
		expect(body).toMatch(/<div[^>]*overflow-x-auto[^>]*>\s*<table/);
		expect(body).toMatch(/<th scope="row"[^>]*whitespace-nowrap[^>]*>[\s\S]*?2026[\s\S]*?so far/);
		expect(body).toMatch(/<th scope="row"[^>]*whitespace-nowrap[^>]*>[\s\S]*?All years/);
		expect(body).toContain('Interest');
		expect(body).toContain('9.5% of gross');
		expect(body).toContain('title="Exact: 37.65 €"');
		expect(body).toContain('commissions 13 €, tax withheld 15 €, interest charged 9 €');
		expect(body).toContain('decoration-line-strong');

		setLanguage('it');
		try {
			const itRender = render(Costs, { props: { costs: report, owner: null } });
			expect(itRender.body).toContain('Importi in €');
			expect(itRender.body).toContain('Tutti gli anni');
			expect(itRender.body).toContain('9.5% sul lordo');
			expect(itRender.body).toMatch(/<div[^>]*overflow-x-auto[^>]*>\s*<table/);
		} finally {
			setLanguage('en');
		}

		const unavailableRender = render(Costs, {
			props: { costs: null, unavailable: 'offline', owner: null }
		});
		expect(unavailableRender.body).toContain('offline');
		expect(unavailableRender.body).not.toContain('Amounts in');
		expect(unavailableRender.body).not.toContain('All years');
	});
});
