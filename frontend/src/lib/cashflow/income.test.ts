import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { summarizeIncomeGroups, type IncomeSource } from './income.js';

const incomeSource = readFileSync(new URL('./Income.svelte', import.meta.url), 'utf8');
const spendingSource = readFileSync(new URL('./Spending.svelte', import.meta.url), 'utf8');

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
		const buttonMatch = incomeSource.match(/<button[\s\S]*?<\/button>/);
		expect(buttonMatch).not.toBeNull();
		const button = buttonMatch![0];

		expect(button).toContain('aria-haspopup="dialog"');
		expect(button).toContain('aria-expanded={active}');
		expect(button).toContain('min-h-11');
		expect(button).toContain('INSIGHT_GRID');
		expect(button).toContain('pl-4');
		expect(button).not.toContain('rounded-mark');
		expect(button).not.toContain('rounded-[2px]');
	});

	it('wires cashflow.spendingNote and shared comparison header tooltips in both Income.svelte and Spending.svelte', () => {
		for (const svelte of [incomeSource, spendingSource]) {
			expect(svelte).toContain("t('cashflow.spendingNote')");
			expect(svelte).toContain("title={t('cashflow.colPerMonthTitle')}");
			expect(svelte).toContain("title={t('common.vsUsualTitle')}");
			expect(svelte).toContain("t('common.vsUsual')");
			expect(svelte).toContain("title={t('common.yoyTitle')}");
			expect(svelte).toContain("t('common.yoy')");
			expect(svelte).toContain("t('common.yoyPct'");
		}
	});
});
