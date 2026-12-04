import { describe, expect, it as test } from 'vitest';
import { en } from './en.js';
import { it } from './it.js';
import { getLanguage, setLanguage, t } from './index.svelte.js';

describe('i18n', () => {
	test('switches between English and Italian and formats placeholders', () => {
		setLanguage('en');
		expect(getLanguage()).toBe('en');
		expect(t('nav.overview')).toBe('Home');
		expect(t('overview.pageTitle')).toBe('Home · scrooge');
		expect(t('nav.cashflow')).toBe('Cash flow');
		expect(t('cashflow.overviewHeading')).toBe('Cash flow overview');
		expect(t('cashflow.ofSalary')).toBe('of salary');
		expect(
			t('cashflow.rangeWithDates', { period: 'Year to date', dates: '1 Jan – 31 Dec 2026' })
		).toBe('Year to date · 1 Jan – 31 Dec 2026');
		expect(t('nav.statementsUpTo', { date: '30 Sep 2026' })).toBe('Statements up to 30 Sep 2026');
		expect(t('nav.statementsCompleteTitle')).toContain('market valuations');
		expect(t('overview.statementsUpTo', { date: '30 Sep 2026' })).toBe(
			' · statements up to 30 Sep 2026'
		);
		expect(t('monthSection.twelveMonthRateTitle')).toContain('12-month');

		setLanguage('it');
		expect(getLanguage()).toBe('it');
		expect(t('nav.overview')).toBe('Home');
		expect(t('overview.pageTitle')).toBe('Home · scrooge');
		expect(t('nav.cashflow')).toBe('Flussi di cassa');
		expect(t('cashflow.overviewHeading')).toBe('Panoramica flussi di cassa');
		expect(t('cashflow.ofSalary')).toBe('dello stipendio');
		expect(
			t('cashflow.rangeWithDates', { period: 'Da inizio anno', dates: '1 Gen – 31 Dic 2026' })
		).toBe('Da inizio anno · 1 Gen – 31 Dic 2026');
		expect(t('nav.statementsUpTo', { date: '30 Set 2026' })).toBe('Estratti fino al 30 Set 2026');
		expect(t('nav.statementsCompleteTitle')).toContain('valutazioni di mercato');
		expect(t('overview.statementsUpTo', { date: '30 Set 2026' })).toBe(
			' · estratti fino al 30 Set 2026'
		);
		expect(t('monthSection.twelveMonthRateTitle')).toContain('12 mesi');

		setLanguage('en');
	});

	test('uses Payouts in English and Proventi in Italian for investments payouts', () => {
		setLanguage('en');
		expect(t('overview.incomeLink')).toBe('Payouts');
		expect(t('investments.viewIncome')).toBe('Payouts');
		expect(t('investments.pageTitlePayouts')).toBe('Payouts · scrooge');

		setLanguage('it');
		expect(t('overview.incomeLink')).toBe('Proventi');
		expect(t('investments.viewIncome')).toBe('Proventi');
		expect(t('investments.pageTitlePayouts')).toBe('Proventi · scrooge');

		setLanguage('en');
	});

	test('uses clear manual balance copy in English and Italian', () => {
		setLanguage('en');
		expect(t('typed.button')).toBe('Record balance');
		expect(t('typed.title')).toBe('Record balance or position');
		expect(t('accounts.typedHeading')).toBe('Manual balances');
		expect(t('typed.note')).toContain('accounts without statements');

		setLanguage('it');
		expect(t('typed.button')).toBe('Registra saldo');
		expect(t('typed.title')).toBe('Registra saldo o posizione');
		expect(t('accounts.typedHeading')).toBe('Saldi manuali');
		expect(t('typed.note')).toContain('conti senza estratti');

		setLanguage('en');
	});

	test('clarifies cash flow per-month, usual-month, year-before, and top payees copy in English and Italian', () => {
		setLanguage('en');
		expect(t('cashflow.colPerMonth')).toBe('Per month');
		expect(t('common.vsUsual')).toBe('vs usual');
		expect(t('common.yoy')).toBe('YoY');
		expect(t('common.yoyPct', { pct: '+12%' })).toBe('+12% YoY');
		expect(t('common.yoyPoints', { points: '+2.5' })).toBe('+2.5 pts YoY');
		expect(t('cashflow.usualSuffix', { pct: '+12%' })).toBe('+12% usual');
		expect(t('cashflow.colPerMonthTitle')).toContain('selected period');
		expect(t('common.vsUsualTitle')).toBe(
			'Compared with the usual month (median of the 12 preceding months)'
		);
		expect(t('common.yoyTitle')).toBe('Compared with the same dates a year earlier');
		expect(t('cashflow.tabTopPayees')).toBe('Top payees');
		expect(t('cashflow.colPayee')).toBe('Payee');
		expect(t('cashflow.viewMerchantTransactions')).toBe('See transactions for this payee');

		setLanguage('it');
		expect(t('cashflow.colPerMonth')).toBe('Al mese');
		expect(t('common.vsUsual')).toBe('vs abituale');
		expect(t('common.yoy')).toBe('a/a');
		expect(t('common.yoyPct', { pct: '+12%' })).toBe('+12% a/a');
		expect(t('common.yoyPoints', { points: '+2.5' })).toBe('+2.5 pt a/a');
		expect(t('cashflow.usualSuffix', { pct: '+12%' })).toBe('+12% abituale');
		expect(t('cashflow.colPerMonthTitle')).toContain('periodo selezionato');
		expect(t('common.vsUsualTitle')).toBe(
			'Rispetto al mese abituale (mediana dei 12 mesi precedenti)'
		);
		expect(t('common.yoyTitle')).toBe('Rispetto alle stesse date un anno prima');
		expect(t('cashflow.tabTopPayees')).toBe('Principali beneficiari');
		expect(t('cashflow.colPayee')).toBe('Beneficiario');
		expect(t('cashflow.viewMerchantTransactions')).toBe('Vedi movimenti di questo beneficiario');

		setLanguage('en');
	});

	test('clarifies cash salary vs RSU copy in English and Italian', () => {
		setLanguage('en');
		expect(t('cashflow.salaryTitle')).toContain('Cash salary');
		expect(t('cashflow.salaryTitle')).toContain('RSU');
		expect(t('cashflow.salaryTitle')).not.toContain('RSU / Stock vesting');
		expect(t('cashflow.colPctSalaryTitle')).toContain('cash salary');
		expect(t('cashflow.colPctSalaryTitle')).toContain('RSU');
		expect(t('cashflow.colPctSalaryTitle')).not.toContain('RSU / Stock vesting');
		expect(t('cashflow.tableNote')).toContain('cash salary');
		expect(t('cashflow.tableNote')).toContain('RSU');
		expect(t('cashflow.tableNote')).toContain('Work');
		expect(t('cashflow.tableNote')).not.toContain('RSU / Stock vesting');
		expect(t('settings.cashflowSalaryHint')).toContain('cash salary');
		expect(t('settings.cashflowSalaryHint')).toContain('RSU');
		expect(t('settings.cashflowSalaryHint')).not.toContain('RSU / Stock vesting');

		setLanguage('it');
		expect(t('cashflow.salaryTitle')).toContain('Stipendio in contanti');
		expect(t('cashflow.salaryTitle')).toContain('RSU');
		expect(t('cashflow.salaryTitle')).not.toContain('Vesting RSU / azioni');
		expect(t('cashflow.colPctSalaryTitle')).toContain('stipendio in contanti');
		expect(t('cashflow.colPctSalaryTitle')).toContain('RSU');
		expect(t('cashflow.colPctSalaryTitle')).not.toContain('Vesting RSU / azioni');
		expect(t('cashflow.tableNote')).toContain('stipendio in contanti');
		expect(t('cashflow.tableNote')).toContain('RSU');
		expect(t('cashflow.tableNote')).toContain('Lavoro');
		expect(t('cashflow.tableNote')).not.toContain('Vesting RSU / azioni');
		expect(t('settings.cashflowSalaryHint')).toContain('stipendio in contanti');
		expect(t('settings.cashflowSalaryHint')).toContain('RSU');
		expect(t('settings.cashflowSalaryHint')).not.toContain('Vesting RSU / azioni');

		setLanguage('en');
	});

	test('keeps English and Italian message keys and placeholders in sync', () => {
		expect(Object.keys(it).sort()).toEqual(Object.keys(en).sort());
		const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
		for (const key of Object.keys(en) as (keyof typeof en)[]) {
			expect(placeholders(it[key])).toEqual(placeholders(en[key]));
		}
	});
});
