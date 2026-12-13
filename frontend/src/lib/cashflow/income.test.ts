import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashFlowReport } from '#lib/types.js';
import Income from './Income.svelte';
import Spending from './Spending.svelte';
import { summarizeIncomeGroups, type IncomeSource } from './income.js';
import { partColors } from './names.js';

afterEach(() => {
	setLanguage('en');
});

const incomeSource = readFileSync(new URL('./Income.svelte', import.meta.url), 'utf8');
const spendingSource = readFileSync(new URL('./Spending.svelte', import.meta.url), 'utf8');
const insightHeaderSource = readFileSync(
	new URL('./InsightHeader.svelte', import.meta.url),
	'utf8'
);
const insightRowSource = readFileSync(new URL('./InsightRow.svelte', import.meta.url), 'utf8');

function makeReport(): CashFlowReport {
	return {
		currency: 'CHF',
		totals: {
			income: '8000.00',
			spent: '3000.00',
			saved: '5000.00',
			rate: '62.500',
			from_work: '75.000',
			work: '6000.00',
			rate_salary: '83.333'
		},
		year_before: null,
		periods: [],
		parts: ['Home', 'Food'],
		months: 3,
		paid_back: '0.00',
		categories: [
			{
				name: 'Home',
				count: 3,
				spent: '2100.00',
				share: '70.0',
				monthly: '700.00',
				usual: '700.00',
				year_before: '2050.00',
				leaves: []
			},
			{
				name: 'Food',
				count: 120,
				spent: '900.00',
				share: '30.0',
				monthly: '300.00',
				usual: '280.00',
				year_before: '850.00',
				leaves: []
			}
		],
		merchants: [
			{
				name: 'Landlord AG',
				category: 'Home',
				count: 3,
				spent: '2100.00',
				first: '2026-07-01',
				last: '2026-09-01'
			},
			{
				name: 'Migros',
				category: 'Food',
				count: 24,
				spent: '900.00',
				first: '2026-07-03',
				last: '2026-09-28'
			}
		],
		other_merchants: { count: 0, spent: '0.00' },
		sources: [
			{
				group: 'Work',
				name: 'Salary',
				count: 3,
				total: '6000.00',
				monthly: '2000.00',
				usual: '2000.00',
				year_before: '5800.00'
			},
			{
				group: 'Work',
				name: 'RSU',
				count: 1,
				total: '2000.00',
				monthly: '666.67',
				usual: null,
				year_before: null
			}
		],
		through: '2026-09-30',
		paid_by: null
	};
}

function makeSource(overrides: Partial<IncomeSource> = {}): IncomeSource {
	return {
		group: 'Work',
		name: 'Salary',
		count: 1,
		total: '5000.00',
		monthly: '5000.00',
		usual: '5000.00',
		year_before: '4800.00',
		...overrides
	};
}

describe('summarizeIncomeGroups', () => {
	it('orders groups as Work -> Investments -> Other, omits empty groups, and computes exact totals and whole-percent shares', () => {
		const sources: IncomeSource[] = [
			makeSource({ group: 'Other', name: 'Refunds', total: '250.10' }),
			makeSource({ group: 'Investments', name: 'Dividends', total: '1200.40' }),
			makeSource({ group: 'Investments', name: 'Interest', total: '549.50' }),
			makeSource({ group: 'Work', name: 'Salary', total: '8000.00' })
		];

		const groups = summarizeIncomeGroups(sources);

		expect(groups.map((g) => g.group)).toEqual(['Work', 'Investments', 'Other']);
		expect(groups[0]).toMatchObject({
			group: 'Work',
			total: '8000.00',
			share: '80'
		});
		expect(groups[1]).toMatchObject({
			group: 'Investments',
			total: '1749.90',
			share: '17'
		});
		expect(groups[1].sources.map((s) => s.name)).toEqual(['Dividends', 'Interest']);
		expect(groups[2]).toMatchObject({
			group: 'Other',
			total: '250.10',
			share: '3'
		});
	});

	it('omits groups that have no sources and returns an empty list for empty input', () => {
		expect(summarizeIncomeGroups([])).toEqual([]);

		const single = summarizeIncomeGroups([
			makeSource({ group: 'Investments', name: 'Dividends', total: '420.00' })
		]);
		expect(single.map((g) => g.group)).toEqual(['Investments']);
		expect(single[0].total).toBe('420.00');
		expect(single[0].share).toBe('100');
	});

	it('preserves negative Investments totals (trading losses) with exact decimal arithmetic', () => {
		const groups = summarizeIncomeGroups([
			makeSource({ group: 'Work', name: 'Salary', total: '10000.00' }),
			makeSource({ group: 'Investments', name: 'Dividends', total: '300.00' }),
			makeSource({ group: 'Investments', name: 'Trading', total: '-800.00' })
		]);

		expect(groups[0]).toMatchObject({ group: 'Work', total: '10000.00', share: '105' });
		expect(groups[1]).toMatchObject({ group: 'Investments', total: '-500.00', share: '-5' });
	});

	it('returns null shares when aggregate income is zero or negative', () => {
		const negative = summarizeIncomeGroups([
			makeSource({ group: 'Investments', name: 'Trading', total: '-500.00' })
		]);
		expect(negative[0]).toMatchObject({ group: 'Investments', total: '-500.00', share: null });

		const zero = summarizeIncomeGroups([
			makeSource({ group: 'Work', name: 'Salary', count: 0, total: '0.00', monthly: '0.00' })
		]);
		expect(zero[0]).toMatchObject({ group: 'Work', total: '0.00', share: null });
	});
});

describe('Income.svelte & Spending.svelte contract', () => {
	it('renders distinct muted group header strips aligned to INSIGHT_GRID with swatch, uppercase label, share, and semibold total', () => {
		const headingMatch = incomeSource.match(/<h3[\s\S]*?<\/h3>/);
		expect(headingMatch).not.toBeNull();
		const heading = headingMatch![0];

		expect(heading).toContain('bg-sunken/70');
		expect(heading).toContain('dark:bg-raised/60');
		expect(heading).toContain('rounded-control');
		expect(heading).toContain('INSIGHT_GRID');
		expect(heading).toContain('size-2 shrink-0 rounded-mark');
		expect(heading).toContain('tracking-wider');
		expect(heading).toContain('uppercase');
		expect(heading).toContain('font-semibold');
		expect(heading).toContain("total.startsWith('-') ? 'text-loss' : 'text-ink'");
	});

	it('indents child source rows without duplicating the square color swatch and preserves side-panel accessibility', () => {
		const buttonMatch = insightRowSource.match(/<button[\s\S]*?<\/button>/);
		expect(buttonMatch).not.toBeNull();
		const button = buttonMatch![0];

		expect(button).toContain('aria-haspopup="dialog"');
		expect(button).toContain('aria-expanded={active}');
		expect(button).toContain('min-h-11');
		expect(button).toContain('INSIGHT_GRID');
		expect(button).toContain('pl-4');
		expect(button).not.toContain('rounded-[2px]');
		expect(incomeSource).toContain('<InsightRow');
		expect(incomeSource).not.toContain('swatch');
		expect(spendingSource).toContain('<InsightRow');
		expect(spendingSource).toContain('swatch');
	});

	it('replaces panel notes with clickable ColumnHint popovers in shared InsightHeader and InsightRow', () => {
		for (const svelte of [incomeSource, spendingSource]) {
			expect(svelte).not.toContain("t('cashflow.spendingNote')");
			expect(svelte).not.toContain("t('cashflow.topPlacesNote')");
			expect(svelte).toContain('<InsightHeader');
			expect(svelte).not.toContain('cursor-help');
		}
		expect(insightHeaderSource).toContain("import ColumnHint from '#lib/ui/ColumnHint.svelte';");
		expect(insightHeaderSource).toContain("hint={t('cashflow.colPerMonthTitle')}");
		expect(insightHeaderSource).toContain("hint={t('common.vsUsualTitle')}");
		expect(insightHeaderSource).toContain("t('common.vsUsual')");
		expect(insightHeaderSource).toContain("hint={t('common.yoyTitle')}");
		expect(insightHeaderSource).toContain("t('common.yoy')");
		expect(insightHeaderSource).toContain('justify-self-end');
		expect(insightHeaderSource).not.toContain('cursor-help');
		expect(insightRowSource).toContain("t('common.yoyPct'");
	});

	it('wires Top payees naming, header switcher, PAYEES_GRID, footer divider, and aligned spacing in Spending.svelte', () => {
		expect(spendingSource).toContain("import CadenceChip from '#lib/ui/CadenceChip.svelte';");
		expect(spendingSource).toContain('PAYEES_GRID');
		expect(spendingSource).not.toContain('PLACES_GRID');
		expect(spendingSource).toContain("t('cashflow.tabTopPayees')");
		expect(spendingSource).toContain("t('cashflow.colPayee')");
		expect(spendingSource).not.toContain("t('cashflow.tabTopPlaces')");
		expect(spendingSource).not.toContain("t('cashflow.colPlace')");
		expect(spendingSource).toContain('actions={hasPayees ? tabSwitcher : undefined}');
		expect(spendingSource).not.toContain('fullWidth');
		expect(spendingSource).toContain('border-t border-line px-2 pt-3');
		expect(spendingSource).toContain('mb-2 hidden items-center');
		expect(insightHeaderSource).toContain('mb-2 hidden items-center');
		expect(spendingSource).toContain('md:grid-cols-[minmax(0,1fr)_minmax(5.5rem,auto)]');
		expect(spendingSource).toContain('<CadenceChip {every} class="md:justify-self-start" />');
	});

	it('renders aligned count sub-columns, tooltips, and Top payees tabs in EN and IT', () => {
		const report = makeReport();
		const colors = partColors(report.parts);

		const incomeHtml = render(Income, {
			props: { report, onselect: () => {} }
		}).body;
		expect(incomeHtml).toContain('md:grid md:grid-cols-[minmax(0,1fr)_auto]');
		expect(incomeHtml).toContain('md:text-right');
		expect(incomeHtml).toContain('RSU');
		expect(incomeHtml).toContain('3×');
		expect(incomeHtml).toContain('1×');
		expect(incomeHtml).toContain('aria-label="Per month"');
		expect(incomeHtml).toContain('aria-label="vs usual"');
		expect(incomeHtml).toContain('aria-label="YoY"');
		expect(incomeHtml).not.toContain('Monthly average over the selected period');
		expect(incomeHtml).not.toContain(
			'Compared with the usual month (median of the 12 preceding months)'
		);
		expect(incomeHtml).not.toContain('Compared with the same dates a year earlier');
		expect(incomeHtml).not.toContain('Per month is the monthly average over the selected period');

		const spendingEn = render(Spending, {
			props: {
				report,
				colors,
				recurrences: new Map<string, 'monthly' | 'yearly'>([['landlord ag', 'monthly']]),
				onselectCategory: () => {},
				onselectMerchant: () => {}
			}
		}).body;
		expect(spendingEn).toContain('md:grid md:grid-cols-[auto_minmax(0,1fr)_auto]');
		expect(spendingEn).toContain('md:text-right');
		expect(spendingEn).toContain('120×');
		expect(spendingEn).toContain('Top payees');
		expect(spendingEn).not.toContain('Top places');
		expect(spendingEn).not.toContain('The places most was spent at over these months.');
		expect(spendingEn).not.toContain('Per month is the monthly average over the selected period');

		setLanguage('it');
		const spendingIt = render(Spending, {
			props: {
				report,
				colors,
				onselectCategory: () => {},
				onselectMerchant: () => {}
			}
		}).body;
		expect(spendingIt).toContain('Beneficiari');
		expect(spendingIt).not.toContain('Principali beneficiari');
		expect(spendingIt).toContain('aria-label="Al mese"');
		expect(spendingIt).toContain('aria-label="vs abituale"');
		expect(spendingIt).toContain('aria-label="a/a"');
		expect(spendingIt).not.toContain('Media mensile nel periodo selezionato');
	});
});
