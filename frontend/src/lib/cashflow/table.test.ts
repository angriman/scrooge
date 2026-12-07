import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashFlowPeriod, Saved } from '#lib/types.js';
import Table from './Table.svelte';
import { cashflowCsv, periodName, periodRows, totalRow } from './table.js';

const saved = (income: string, work: string, spent: string, saved: string): Saved => ({
	income,
	work,
	spent,
	saved,
	rate: income === '0.00' ? null : '50.000',
	rate_salary: work === '0.00' ? null : '62.500',
	from_work: null
});

const period = (name: string, first: string, totals: Saved): CashFlowPeriod => ({
	...totals,
	name,
	first,
	last: first,
	rate_12: null,
	rate_salary_12: null,
	spent_by: {},
	earned_by: {}
});

describe('the cash flow as a table', () => {
	it('says each period in words', () => {
		expect(periodName('2026-09')).toBe('Sep 2026');
		expect(periodName('2026-Q3')).toBe('Q3 2026');
		expect(periodName('2026')).toBe('2026');
	});

	it('puts the periods oldest first, with both rates', () => {
		const rows = periodRows([
			period('2026-08', '2026-08-01', saved('5000.00', '4000.00', '2500.00', '2500.00')),
			period('2026-07', '2026-07-01', saved('0.00', '0.00', '100.00', '-100.00'))
		]);
		expect(rows.map((row) => row.period)).toEqual(['Jul 2026', 'Aug 2026']);
		expect(rows[1]).toEqual({
			key: '2026-08',
			period: 'Aug 2026',
			income: '5000.00',
			salary: '4000.00',
			spent: '2500.00',
			saved: '2500.00',
			rate: '50.0%',
			rateSalary: '62.5%'
		});
		// Nothing came in: there is nothing to take a part of.
		expect([rows[0].rate, rows[0].rateSalary]).toEqual(['–', '–']);
	});

	it('sums up the range in a last row', () => {
		const total = totalRow(saved('5000.00', '4000.00', '2600.00', '2400.00'));
		expect([total.period, total.salary, total.rate, total.rateSalary]).toEqual([
			'In all',
			'4000.00',
			'50.0%',
			'62.5%'
		]);
	});

	it('leaves the rate on salary open when the range had no salary', () => {
		const total = totalRow(saved('300.00', '0.00', '100.00', '200.00'));
		expect([total.salary, total.rate, total.rateSalary]).toEqual(['0.00', '50.0%', '–']);
	});

	it('localizes the total row label in Italian', () => {
		setLanguage('it');
		try {
			expect(totalRow(saved('5000.00', '4000.00', '2600.00', '2400.00')).period).toBe('Totale');
		} finally {
			setLanguage('en');
		}
	});

	it('exports periods oldest first with exact decimals, null rates empty, and a total row', () => {
		const periods = [
			{
				...period('2026-08', '2026-08-01', saved('5000.25', '4000.00', '2500.75', '2499.50')),
				last: '2026-08-31'
			},
			{
				...period('2026-07', '2026-07-01', saved('0.00', '0.00', '100.50', '-100.50')),
				last: '2026-07-31'
			}
		];
		const totals = saved('5000.25', '4000.00', '2601.25', '2399.00');
		const enCsv = cashflowCsv(periods, totals, 'CHF', {
			first: '2026-07-01',
			last: '2026-08-31'
		});
		expect(enCsv).toBe(
			'Period,From,To,Currency,Came in,Salary,Went out,Saved,% of income,% of salary\r\n' +
				'Jul 2026,2026-07-01,2026-07-31,CHF,0.00,0.00,100.50,-100.50,,\r\n' +
				'Aug 2026,2026-08-01,2026-08-31,CHF,5000.25,4000.00,2500.75,2499.50,50.000,62.500\r\n' +
				'In all,2026-07-01,2026-08-31,CHF,5000.25,4000.00,2601.25,2399.00,50.000,62.500\r\n'
		);

		setLanguage('it');
		try {
			const itCsv = cashflowCsv(periods, totals, 'CHF', {
				first: '2026-07-01',
				last: '2026-08-31'
			});
			const lines = itCsv.trimEnd().split('\r\n');
			expect(lines[0]).toBe(
				'Periodo,Dal,Al,Valuta,Entrate,Stipendio,Spese,Risparmiato,% sulle entrate,% sullo stipendio'
			);
			expect(lines[1]).toContain('Lug 2026,2026-07-01,2026-07-31');
			expect(lines[3]).toContain('Totale,2026-07-01,2026-08-31');
		} finally {
			setLanguage('en');
		}
	});
});

describe('Table.svelte rendering and settings', () => {
	const periods = [
		period('2026-08', '2026-08-01', saved('5000.00', '4000.00', '2500.00', '2500.00'))
	];
	const totals = saved('5000.00', '4000.00', '2500.00', '2500.00');

	it('renders Salary and % of salary with clickable ColumnHint popovers when salaryMetrics is enabled', () => {
		const { body } = render(Table, {
			props: { periods, totals, currency: 'EUR', salaryMetrics: true }
		});
		expect(body).toContain('aria-label="Salary"');
		expect(body).toContain('aria-label="% of salary"');
		expect(body).not.toContain('title="Cash salary');
		expect(body).not.toContain('title="Of cash salary');
		expect(body).toContain('4’000');
		expect(body).toContain('62.5%');
		expect(body).toContain('The Work income group includes both.');
		expect(body).not.toContain('group below');
	});

	it('hides Salary, % of salary, and salary footnote when salaryMetrics is disabled', () => {
		const { body } = render(Table, {
			props: { periods, totals, currency: 'EUR', salaryMetrics: false }
		});
		expect(body).not.toContain('aria-label="Salary"');
		expect(body).not.toContain('aria-label="% of salary"');
		expect(body).not.toContain('4’000');
		expect(body).not.toContain('62.5%');
		expect(body).not.toContain('Salary tracks cash salary');
		expect(body).toContain('Came in');
		expect(body).toContain('% of income');
		expect(body).toContain('50.0%');
	});

	it('wires salaryMetrics and drill-down props from Cash Flow page and uses ColumnHint in Table.svelte', () => {
		const pageSource = readFileSync(
			new URL('../../routes/cashflow/+page.svelte', import.meta.url),
			'utf8'
		);
		const tableSource = readFileSync(new URL('./Table.svelte', import.meta.url), 'utf8');
		expect(pageSource).toContain('<Table');
		expect(pageSource).toContain('salaryMetrics={data.session.ui.cashflow_salary_metrics}');
		expect(pageSource).toContain('onfocusPeriod={focusPeriod}');
		expect(pageSource).toContain('transactionsHref={periodTransactionsHref}');
		expect(tableSource).toContain("import ColumnHint from '#lib/ui/ColumnHint.svelte';");
		expect(tableSource).not.toContain('title={t(');
	});

	it('renders row focus buttons and transactions links with clamped dates, mobile targets, and EN/IT aria labels', () => {
		setLanguage('en');
		const multiPeriods = [
			{
				...period('2026-07', '2026-07-01', saved('4000.00', '3500.00', '2000.00', '2000.00')),
				last: '2026-07-31'
			},
			{
				...period('2026-08', '2026-08-01', saved('5000.00', '4000.00', '2500.00', '2500.00')),
				last: '2026-08-31'
			}
		];
		const multiRender = render(Table, {
			props: {
				periods: multiPeriods,
				totals,
				currency: 'EUR',
				rangeFirst: '2026-07-01',
				rangeLast: null,
				through: '2026-08-15',
				onfocusPeriod: () => {},
				transactionsHref: ({ first, last }) => `/transactions?owner=Lukas&from=${first}&to=${last}`
			}
		});
		expect(multiRender.body).toContain('data-table-focus="2026-07"');
		expect(multiRender.body).toContain('data-table-focus="2026-08"');
		expect(multiRender.body).toContain('aria-label="Jul 2026: focus on Cash flow"');
		expect(multiRender.body).toContain('data-table-transactions="2026-08"');
		expect(multiRender.body).toContain('aria-label="View transactions for Aug 2026"');
		// Aug 2026 is clamped to through=2026-08-15
		expect(multiRender.body).toContain(
			'/transactions?owner=Lukas&amp;from=2026-08-01&amp;to=2026-08-15'
		);
		expect(multiRender.body).toContain('size-11');
		expect(multiRender.body).toContain('min-h-11');
		expect(multiRender.body).toContain('sm:group-hover/row:opacity-100');

		// Single-period scope omits Focus button on the matching row while keeping the transactions link
		const singleRender = render(Table, {
			props: {
				periods: [multiPeriods[1]],
				totals,
				currency: 'EUR',
				rangeFirst: '2026-08-01',
				rangeLast: '2026-08-31',
				through: '2026-08-31',
				onfocusPeriod: () => {},
				transactionsHref: ({ first, last }) => `/transactions?from=${first}&to=${last}`
			}
		});
		expect(singleRender.body).not.toContain('data-table-focus="2026-08"');
		expect(singleRender.body).toContain('data-table-transactions="2026-08"');

		setLanguage('it');
		try {
			const itRender = render(Table, {
				props: {
					periods: multiPeriods,
					totals,
					currency: 'EUR',
					rangeFirst: '2026-07-01',
					rangeLast: '2026-08-31',
					onfocusPeriod: () => {},
					transactionsHref: ({ first, last }) => `/transactions?from=${first}&to=${last}`
				}
			});
			expect(itRender.body).toContain('aria-label="Lug 2026: mostra in Flussi di cassa"');
			expect(itRender.body).toContain('aria-label="Vedi movimenti per Ago 2026"');
		} finally {
			setLanguage('en');
		}
	});
});
