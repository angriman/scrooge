import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Saved } from '#lib/types.js';
import Lead from './Lead.svelte';
import {
	deltaTone,
	pointsDelta,
	priorPeriodLabel,
	summarizeLead,
	yoyPercentSummary,
	yoyPointsSummary
} from './lead.js';

const source = readFileSync(new URL('./Lead.svelte', import.meta.url), 'utf8');
const columnSource = readFileSync(new URL('./LeadColumn.svelte', import.meta.url), 'utf8');
const insightRowSource = readFileSync(new URL('./InsightRow.svelte', import.meta.url), 'utf8');
const spendingSource = readFileSync(new URL('./Spending.svelte', import.meta.url), 'utf8');
const cashflowPageSource = readFileSync(
	new URL('../../routes/cashflow/+page.svelte', import.meta.url),
	'utf8'
);

function makeSaved(overrides: Partial<Saved> = {}): Saved {
	return {
		income: '10000.00',
		spent: '4000.00',
		saved: '6000.00',
		rate: '60.0',
		from_work: '80.0',
		work: '8000.00',
		rate_salary: '75.0',
		...overrides
	};
}

describe('deltaTone and pointsDelta', () => {
	it('maps signed values and favorable direction to gain, loss, or neutral tone', () => {
		expect(deltaTone('10.00', false, 'up')).toBe('text-gain');
		expect(deltaTone('-10.00', false, 'up')).toBe('text-loss');
		expect(deltaTone('-10.00', false, 'down')).toBe('text-gain');
		expect(deltaTone('10.00', false, 'down')).toBe('text-loss');
		expect(deltaTone('-0.01', true, 'down')).toBe('text-ink-secondary');
		expect(deltaTone('0.00', true, 'up')).toBe('text-ink-secondary');
	});

	it('computes percentage-point deltas and handles null inputs', () => {
		expect(pointsDelta('55.0', '50.0', 'up')).toEqual({
			points: '5.0',
			prior: '50.0',
			formatted: '+5.0',
			tone: 'text-gain'
		});
		expect(pointsDelta('55.0', '50.0', 'down')?.tone).toBe('text-loss');
		expect(pointsDelta('50.02', '50.00', 'up')?.formatted).toBe('0.0');
		expect(pointsDelta(null, '50.0', 'up')).toBeNull();
		expect(pointsDelta('50.0', null, 'up')).toBeNull();
	});
});

describe('summarizeLead', () => {
	it('computes spentOfSalary directly from spent/work on mixed income (not 100 - rate_salary)', () => {
		const totals = makeSaved({
			income: '10000.00',
			spent: '4000.00',
			saved: '6000.00',
			rate: '60.0',
			work: '8000.00',
			from_work: '80.0',
			rate_salary: '75.0'
		});
		const summary = summarizeLead(totals, null);

		expect(summary.deficit).toBe(false);
		expect(summary.savedMagnitude).toBe('6000.00');
		expect(summary.hasIncome).toBe(true);
		expect(summary.hasIncomeRate).toBe(true);
		expect(summary.hasSalary).toBe(true);
		expect(summary.incomeBelowSalary).toBe(false);
		expect(summary.fromWork).toBe('80.0');
		expect(summary.spentOfIncome).toBe('40.0000');
		expect(summary.savedOfIncome).toBe('60.0');
		// 4000 / 8000 = 50%, whereas 100 - rate_salary (75%) would wrongly give 25%
		expect(summary.spentOfSalary).toBe('50.0000');
		expect(summary.savedOfSalary).toBe('75.0');
		expect(summary.hasBar).toBe(true);
		expect(summary.spentBarPct).toBeCloseTo(40, 6);
		expect(summary.savedBarPct).toBeCloseTo(60, 6);
		expect(summary.overspendBarPct).toBe(0);
	});

	it('handles salary-only income where work equals total income', () => {
		const totals = makeSaved({
			income: '8000.00',
			spent: '5200.00',
			saved: '2800.00',
			rate: '35.0',
			work: '8000.00',
			from_work: '100.0',
			rate_salary: '35.0'
		});
		const summary = summarizeLead(totals, null);

		expect(summary.hasSalary).toBe(true);
		expect(summary.incomeBelowSalary).toBe(false);
		expect(summary.spentOfIncome).toBe('65.0000');
		expect(summary.spentOfSalary).toBe('65.0000');
		expect(summary.savedOfIncome).toBe('35.0');
		expect(summary.savedOfSalary).toBe('35.0');
		expect(summary.fromWork).toBe('100.0');
	});

	it('flags incomeBelowSalary and suppresses fromWork when net income is lower than salary', () => {
		const slightLoss = summarizeLead(
			makeSaved({
				income: '9196.79',
				spent: '3094.00',
				saved: '6102.79',
				rate: '66.4',
				work: '9220.49',
				from_work: '100.3',
				rate_salary: '66.2'
			}),
			null
		);
		expect(slightLoss.hasSalary).toBe(true);
		expect(slightLoss.incomeBelowSalary).toBe(true);
		expect(slightLoss.fromWork).toBeNull();
		expect(slightLoss.spentOfSalary).toBe('33.5557');
		expect(slightLoss.savedOfSalary).toBe('66.2');

		const negativeIncomeWithSalary = summarizeLead(
			makeSaved({
				income: '-500.00',
				spent: '2000.00',
				saved: '-2500.00',
				rate: null,
				work: '8000.00',
				from_work: null,
				rate_salary: '-31.3'
			}),
			null
		);
		expect(negativeIncomeWithSalary.hasIncome).toBe(false);
		expect(negativeIncomeWithSalary.hasIncomeRate).toBe(false);
		expect(negativeIncomeWithSalary.hasSalary).toBe(true);
		expect(negativeIncomeWithSalary.incomeBelowSalary).toBe(true);
		expect(negativeIncomeWithSalary.fromWork).toBeNull();

		const negativeIncomeWithoutSalary = summarizeLead(
			makeSaved({
				income: '-500.00',
				spent: '2000.00',
				saved: '-2500.00',
				rate: null,
				work: '0.00',
				from_work: null,
				rate_salary: null
			}),
			null
		);
		expect(negativeIncomeWithoutSalary.hasSalary).toBe(false);
		expect(negativeIncomeWithoutSalary.incomeBelowSalary).toBe(false);
		expect(negativeIncomeWithoutSalary.fromWork).toBeNull();
	});

	it('hides salary metrics when work income is zero or below the savings floor', () => {
		const noSalary = summarizeLead(
			makeSaved({
				income: '3000.00',
				spent: '1800.00',
				saved: '1200.00',
				rate: '40.0',
				work: '0.00',
				from_work: '0.0',
				rate_salary: null
			}),
			makeSaved()
		);
		expect(noSalary.hasSalary).toBe(false);
		expect(noSalary.spentOfSalary).toBeNull();
		expect(noSalary.savedOfSalary).toBeNull();
		expect(noSalary.fromWork).toBeNull();
		expect(noSalary.spentOfSalaryYoY).toBeNull();
		expect(noSalary.savedOfSalaryYoY).toBeNull();
		expect(noSalary.spentOfIncome).toBe('60.0000');

		const subFloorSalary = summarizeLead(
			makeSaved({
				income: '3000.00',
				spent: '1800.00',
				saved: '1200.00',
				rate: '40.0',
				work: '45.00',
				from_work: '1.5',
				rate_salary: null
			}),
			null
		);
		expect(subFloorSalary.hasSalary).toBe(false);
		expect(subFloorSalary.spentOfSalary).toBeNull();
		expect(subFloorSalary.savedOfSalary).toBeNull();
	});

	it('omits income ratios when total income is zero or below the savings floor', () => {
		const nothing = summarizeLead(
			makeSaved({
				income: '0.00',
				spent: '0.00',
				saved: '0.00',
				rate: null,
				work: '0.00',
				from_work: null,
				rate_salary: null
			}),
			null
		);
		expect(nothing.hasIncome).toBe(false);
		expect(nothing.hasIncomeRate).toBe(false);
		expect(nothing.spentOfIncome).toBeNull();
		expect(nothing.savedOfIncome).toBeNull();
		expect(nothing.hasBar).toBe(false);

		const little = summarizeLead(
			makeSaved({
				income: '45.00',
				spent: '18.00',
				saved: '27.00',
				rate: null,
				work: '0.00',
				from_work: '0.0',
				rate_salary: null
			}),
			null
		);
		expect(little.hasIncome).toBe(true);
		expect(little.hasIncomeRate).toBe(false);
		expect(little.spentOfIncome).toBeNull();
		expect(little.savedOfIncome).toBeNull();
		expect(little.hasBar).toBe(true);
		expect(little.spentBarPct).toBeCloseTo(40, 6);
		expect(little.savedBarPct).toBeCloseTo(60, 6);
	});

	it('handles deficit above and below the income floor with overspend bar segment', () => {
		const deficitWithIncome = summarizeLead(
			makeSaved({
				income: '4000.00',
				spent: '5000.00',
				saved: '-1000.00',
				rate: '-25.0',
				work: '4000.00',
				from_work: '100.0',
				rate_salary: '-25.0'
			}),
			null
		);
		expect(deficitWithIncome.deficit).toBe(true);
		expect(deficitWithIncome.savedMagnitude).toBe('1000.00');
		expect(deficitWithIncome.spentOfIncome).toBe('125.0000');
		expect(deficitWithIncome.savedOfIncome).toBe('-25.0');
		expect(deficitWithIncome.spentOfSalary).toBe('125.0000');
		expect(deficitWithIncome.spentBarPct).toBeCloseTo(80, 6);
		expect(deficitWithIncome.savedBarPct).toBe(0);
		expect(deficitWithIncome.overspendBarPct).toBeCloseTo(20, 6);

		const deficitNoIncome = summarizeLead(
			makeSaved({
				income: '0.00',
				spent: '950.00',
				saved: '-950.00',
				rate: null,
				work: '0.00',
				from_work: null,
				rate_salary: null
			}),
			null
		);
		expect(deficitNoIncome.deficit).toBe(true);
		expect(deficitNoIncome.savedMagnitude).toBe('950.00');
		expect(deficitNoIncome.hasIncomeRate).toBe(false);
		expect(deficitNoIncome.hasSalary).toBe(false);
		expect(deficitNoIncome.hasBar).toBe(true);
		expect(deficitNoIncome.spentBarPct).toBe(0);
		expect(deficitNoIncome.savedBarPct).toBe(0);
		expect(deficitNoIncome.overspendBarPct).toBe(100);
	});

	it('keeps negative net spent percentages accurate while clamping visual bar width to 0', () => {
		const summary = summarizeLead(
			makeSaved({
				income: '5000.00',
				spent: '-500.00',
				saved: '5500.00',
				rate: '110.0',
				work: '5000.00',
				from_work: '100.0',
				rate_salary: '110.0'
			}),
			null
		);
		expect(summary.deficit).toBe(false);
		expect(summary.spentOfIncome).toBe('-10.0000');
		expect(summary.spentOfSalary).toBe('-10.0000');
		expect(summary.spentBarPct).toBe(0);
		expect(summary.savedBarPct).toBe(100);
		expect(summary.overspendBarPct).toBe(0);
	});

	it('computes YoY point and percent deltas with inverted polarity on spending shares', () => {
		const now = makeSaved({
			income: '12000.00',
			spent: '6000.00',
			saved: '6000.00',
			rate: '50.0',
			work: '10000.00',
			from_work: '83.3',
			rate_salary: '60.0'
		});
		const before = makeSaved({
			income: '10000.00',
			spent: '6500.00',
			saved: '3500.00',
			rate: '35.0',
			work: '8000.00',
			from_work: '80.0',
			rate_salary: '43.75'
		});
		const improved = summarizeLead(now, before);

		// Spent fell from 65% to 50% of income (-15.0 pts -> gain)
		expect(improved.spentOfIncomeYoY).toEqual({
			points: '-15.0000',
			prior: '65.0000',
			formatted: '−15.0',
			tone: 'text-gain'
		});
		// Saved rose from 35% to 50% of income (+15.0 pts -> gain)
		expect(improved.savedOfIncomeYoY).toEqual({
			points: '15.0',
			prior: '35.0',
			formatted: '+15.0',
			tone: 'text-gain'
		});
		// Spent fell from 81.25% to 60% of salary (-21.25 -> -21.2 half-even -> gain)
		expect(improved.spentOfSalaryYoY).toEqual({
			points: '-21.2500',
			prior: '81.2500',
			formatted: '−21.2',
			tone: 'text-gain'
		});
		// Saved rose from 43.75% to 60% of salary (+16.25 -> +16.2 half-even -> gain)
		expect(improved.savedOfSalaryYoY).toEqual({
			points: '16.25',
			prior: '43.75',
			formatted: '+16.2',
			tone: 'text-gain'
		});
		// Income +20% (gain), Spent -8% (gain), Saved +71% (gain)
		expect(improved.incomeChange).toEqual({
			change: '20',
			prior: '10000.00',
			delta: '2000.00',
			formatted: '+20%',
			tone: 'text-gain'
		});
		expect(improved.spentChange).toEqual({
			change: '-8',
			prior: '6500.00',
			delta: '-500.00',
			formatted: '−8%',
			tone: 'text-gain'
		});
		expect(improved.savedChange).toEqual({
			change: '71',
			prior: '3500.00',
			delta: '2500.00',
			formatted: '+71%',
			tone: 'text-gain'
		});

		// Reverse comparison: higher spent share & lower saved share should be text-loss
		const worsened = summarizeLead(before, now);
		expect(worsened.spentOfIncomeYoY?.tone).toBe('text-loss');
		expect(worsened.savedOfIncomeYoY?.tone).toBe('text-loss');
		expect(worsened.spentOfSalaryYoY?.tone).toBe('text-loss');
		expect(worsened.savedOfSalaryYoY?.tone).toBe('text-loss');
		expect(worsened.incomeChange?.tone).toBe('text-loss');
		expect(worsened.spentChange?.tone).toBe('text-loss');
		expect(worsened.savedChange).toEqual({
			change: '-42',
			prior: '6000.00',
			delta: '-2500.00',
			formatted: '−42%',
			tone: 'text-loss'
		});
	});

	it('guards savedChange when prior savings were non-positive or below the income floor, and handles current deficit', () => {
		const now = makeSaved({ income: '10000.00', spent: '4000.00', saved: '6000.00' });
		const priorDeficit = makeSaved({
			income: '5000.00',
			spent: '6000.00',
			saved: '-1000.00',
			rate: '-20.0'
		});
		expect(summarizeLead(now, priorDeficit).savedChange).toBeNull();

		const priorZeroSaved = makeSaved({
			income: '5000.00',
			spent: '5000.00',
			saved: '0.00',
			rate: '0.0'
		});
		expect(summarizeLead(now, priorZeroSaved).savedChange).toBeNull();

		const priorSubFloor = makeSaved({
			income: '45.00',
			spent: '10.00',
			saved: '35.00',
			rate: null
		});
		expect(summarizeLead(now, priorSubFloor).savedChange).toBeNull();

		const currentDeficit = makeSaved({
			income: '4000.00',
			spent: '5000.00',
			saved: '-1000.00',
			rate: '-25.0'
		});
		const priorSurplus = makeSaved({
			income: '6000.00',
			spent: '4000.00',
			saved: '2000.00',
			rate: '33.3'
		});
		expect(summarizeLead(currentDeficit, priorSurplus).savedChange).toEqual({
			change: '-150',
			prior: '2000.00',
			delta: '-3000.00',
			formatted: '−150%',
			tone: 'text-loss'
		});
	});

	it('omits salary YoY when prior period had no salary, and omits all YoY when yearBefore is null', () => {
		const now = makeSaved();
		const priorNoSalary = makeSaved({
			work: '0.00',
			from_work: '0.0',
			rate_salary: null
		});
		const partial = summarizeLead(now, priorNoSalary);
		expect(partial.spentOfIncomeYoY).not.toBeNull();
		expect(partial.savedOfIncomeYoY).not.toBeNull();
		expect(partial.spentOfSalaryYoY).toBeNull();
		expect(partial.savedOfSalaryYoY).toBeNull();

		const none = summarizeLead(now, null);
		expect(none.spentOfIncomeYoY).toBeNull();
		expect(none.savedOfIncomeYoY).toBeNull();
		expect(none.spentOfSalaryYoY).toBeNull();
		expect(none.savedOfSalaryYoY).toBeNull();
		expect(none.incomeChange).toBeNull();
		expect(none.spentChange).toBeNull();
		expect(none.savedChange).toBeNull();
	});

	it('guards 0.0 rounded point deltas and 0% changes to neutral text-ink-secondary', () => {
		// 4000 / 10000 = 40.0000% vs 4002 / 10000 = 40.0200% -> -0.0200 pts -> rounds to 0.0
		const now = makeSaved({
			income: '10000.00',
			spent: '4000.00',
			saved: '6000.00',
			rate: '60.00',
			work: '10000.00',
			from_work: '100.0',
			rate_salary: '60.00'
		});
		const before = makeSaved({
			income: '10000.00',
			spent: '4002.00',
			saved: '5998.00',
			rate: '59.98',
			work: '10000.00',
			from_work: '100.0',
			rate_salary: '59.98'
		});
		const summary = summarizeLead(now, before);

		expect(summary.spentOfIncomeYoY).toEqual({
			points: '-0.0200',
			prior: '40.0200',
			formatted: '0.0',
			tone: 'text-ink-secondary'
		});
		expect(summary.savedOfIncomeYoY).toEqual({
			points: '0.02',
			prior: '59.98',
			formatted: '0.0',
			tone: 'text-ink-secondary'
		});
		expect(summary.spentOfSalaryYoY).toEqual({
			points: '-0.0200',
			prior: '40.0200',
			formatted: '0.0',
			tone: 'text-ink-secondary'
		});
		expect(summary.incomeChange).toEqual({
			change: '0',
			prior: '10000.00',
			delta: '0.00',
			formatted: '0%',
			tone: 'text-ink-secondary'
		});
		expect(summary.spentChange).toEqual({
			change: '0',
			prior: '4002.00',
			delta: '-2.00',
			formatted: '0%',
			tone: 'text-ink-secondary'
		});
		expect(summary.savedChange).toEqual({
			change: '0',
			prior: '5998.00',
			delta: '2.00',
			formatted: '0%',
			tone: 'text-ink-secondary'
		});
	});
});

describe('YoY popover concrete prior-year formatting', () => {
	it('labels prior-year ranges cleanly across single-year, rolling two-year, clamped, and fallback spans', () => {
		setLanguage('en');
		expect(priorPeriodLabel('2026-01-01', null, '2026-09-30')).toBe('2025');
		expect(priorPeriodLabel('2025-01-01', '2025-12-31', '2026-09-30')).toBe('2024');
		expect(priorPeriodLabel('2025-10-01', null, '2026-09-30')).toBe('2024–2025');
		// Clamps last > through to through
		expect(priorPeriodLabel('2026-01-01', '2026-12-31', '2026-09-30')).toBe('2025');
		expect(priorPeriodLabel(null, null, null)).toBe('Year earlier');
		expect(priorPeriodLabel('2026-10-01', '2026-09-01', null)).toBe('Year earlier');

		setLanguage('it');
		try {
			expect(priorPeriodLabel(null, null, null)).toBe('Anno prima');
			expect(priorPeriodLabel('2026-01-01', null, '2026-09-30')).toBe('2025');
		} finally {
			setLanguage('en');
		}
	});

	it('formats headline YoY prior amounts and signed currency deltas without +0, and share prior percentages', () => {
		expect(yoyPercentSummary({ prior: '82400.00', delta: '4120.00' }, 'CHF', '2025')).toBe(
			'2025: 82’400 Fr. · +4’120 Fr.'
		);
		expect(yoyPercentSummary({ prior: '2000.00', delta: '-3000.00' }, 'EUR', '2025')).toBe(
			'2025: 2’000 € · −3’000 €'
		);
		expect(yoyPercentSummary({ prior: '10000.00', delta: '0.00' }, 'EUR', '2025')).toBe(
			'2025: 10’000 € · 0 €'
		);
		expect(yoyPercentSummary({ prior: '10000.00', delta: '0.20' }, 'EUR', '2025')).toBe(
			'2025: 10’000 € · 0 €'
		);
		expect(yoyPercentSummary({ prior: '10000.00', delta: '-0.20' }, 'EUR', '2025')).toBe(
			'2025: 10’000 € · 0 €'
		);
		try {
			setCurrencyDisplay('code');
			expect(yoyPercentSummary({ prior: '82400.00', delta: '4120.00' }, 'CHF', '2024–2025')).toBe(
				'2024–2025: 82’400 CHF · +4’120 CHF'
			);
		} finally {
			setCurrencyDisplay('symbol');
		}

		expect(yoyPointsSummary({ prior: '65.0000' }, '2025')).toBe('2025: 65.0%');
		expect(yoyPointsSummary({ prior: '43.75' }, '2024–2025')).toBe('2024–2025: 43.8%');
		expect(yoyPointsSummary({ prior: '35.0' }, 'Anno prima')).toBe('Anno prima: 35.0%');
	});
});

describe('Lead.svelte contract', () => {
	it('renders all 3 columns through the shared LeadColumn component with currency passed to Amount', () => {
		const columnMatches = source.match(/<LeadColumn\b/g) ?? [];
		expect(columnMatches).toHaveLength(3);
		expect(columnSource).toContain('<Amount {value} {currency} places={0} />');
		expect(columnSource).toContain(
			'<Amount value={row.value} {currency} places={0} class="font-medium text-ink" />'
		);
	});

	it('renders visible Overview title, right-aligns range header, and gates salary rows on salaryMetrics', () => {
		expect(source).toContain('grid-cols-1');
		expect(source).toContain('md:grid-cols-3');
		expect(source).toContain('salaryMetrics = true');
		expect(source).toContain('const showSalary = $derived(salaryMetrics && summary.hasSalary)');
		expect(source).toContain('<h2 id="cashflow-overview" class="text-title font-medium text-ink">');
		expect(source).toContain('text-right text-small text-ink-muted tabular-nums');
		expect(source).not.toContain('overviewTitle');
		expect(source).not.toContain('aria-pressed');
		expect(source).not.toContain('salaryToggle');
	});

	it('orders % of total income before unified % of salary in both Spent and Saved', () => {
		const spentRowsStart = source.indexOf('const spentRows =');
		const savedRowsStart = source.indexOf('const savedRows =');
		expect(spentRowsStart).toBeGreaterThan(-1);
		expect(savedRowsStart).toBeGreaterThan(spentRowsStart);

		const spentSection = source.slice(spentRowsStart, savedRowsStart);
		expect(spentSection.indexOf("t('cashflow.ofTotalIncome')")).toBeLessThan(
			spentSection.indexOf("t('cashflow.ofSalary')")
		);

		const savedSection = source.slice(savedRowsStart);
		expect(savedSection.indexOf("t('cashflow.ofTotalIncome')")).toBeLessThan(
			savedSection.indexOf("t('cashflow.ofSalary')")
		);
		expect(source).not.toContain('ofSalarySpent');
		expect(source).not.toContain('ofSalaryAfter');
	});

	it('uses solid semantic bar tokens (bg-ink-muted, bg-gain, bg-loss) and clickable ColumnHint popovers', () => {
		expect(columnSource).toContain(
			'mt-1 flex flex-wrap items-baseline justify-between gap-x-2.5 gap-y-1'
		);
		expect(columnSource).toContain("import ColumnHint from '#lib/ui/ColumnHint.svelte';");
		const hintMatches = columnSource.match(/hint=\{t\('common\.yoyTitle'\)\}/g) ?? [];
		expect(hintMatches).toHaveLength(2);
		expect(columnSource).toContain('hint={row.labelTitle}');
		expect(columnSource).toContain(
			'summary={yoyPercentSummary(change, currency, resolvedPriorLabel)}'
		);
		expect(columnSource).toContain('summary={yoyPointsSummary(row.yoy, resolvedPriorLabel)}');
		expect(columnSource).not.toContain('title=');

		// Cash Flow page adopts RangePicker and passes concrete date bounds into Lead.
		expect(cashflowPageSource).toContain('<RangePicker');
		expect(cashflowPageSource).toContain('splitOfferedRanges(flow.ranges)');
		expect(cashflowPageSource).toContain('first={flow.first}');
		expect(cashflowPageSource).toContain('last={flow.last}');
		expect(cashflowPageSource).toContain('through={report.through}');

		// InsightRow and Spending keep valid non-nested row <button> markup.
		for (const listSource of [insightRowSource, spendingSource]) {
			const rowButtons = listSource.match(/<button\b[\s\S]*?<\/button>/g) ?? [];
			expect(rowButtons.length).toBeGreaterThan(0);
			for (const chunk of rowButtons) {
				expect(chunk.match(/<button\b/g)).toHaveLength(1);
				expect(chunk).not.toContain('<ColumnHint');
			}
		}

		expect(source).toContain('bg-ink-muted');
		expect(source).toContain('bg-gain');
		expect(source).toContain('bg-loss');
		expect(source).not.toContain('bg-ink-muted/50');
		expect(source).not.toContain('bg-brand');
	});
});

describe('Lead.svelte rendering', () => {
	it('renders right-aligned range without visible Overview heading, unified labels, 3 headline YoY ColumnHint pills, and semantic bar colors', () => {
		setLanguage('en');
		const totals = makeSaved({
			income: '12000.00',
			spent: '6000.00',
			saved: '6000.00',
			rate: '50.0',
			work: '10000.00',
			from_work: '83.3',
			rate_salary: '60.0'
		});
		const yearBefore = makeSaved({
			income: '10000.00',
			spent: '6500.00',
			saved: '3500.00',
			rate: '35.0',
			work: '8000.00',
			from_work: '80.0',
			rate_salary: '43.75'
		});
		const { body } = render(Lead, {
			props: {
				totals,
				yearBefore,
				currency: 'EUR',
				range: 'Year to date · 1 Jan – 31 Dec 2026',
				paidBack: '0.00',
				salaryMetrics: true
			}
		});

		expect(body).toContain('Year to date · 1 Jan – 31 Dec 2026');
		expect(body).not.toContain('Overview,');
		expect(body).not.toContain('aria-pressed');
		expect(body).toContain('Salary');
		expect(body).toContain('83%');
		expect(body).not.toContain('Lower than salary');
		expect(body).toContain('+20% YoY');
		expect(body).toContain('−8% YoY');
		expect(body).toContain('+71% YoY');
		expect(body).toContain('−15.0 pts YoY');
		expect(body).toContain('−21.2 pts YoY');
		expect(body).toContain('+15.0 pts YoY');
		expect(body).toContain('+16.2 pts YoY');
		// Clickable ColumnHint popovers (3 headline YoY + 4 share YoY + 1 Salary label = 8 triggers) with no hover-only title attrs.
		expect(body).toContain('aria-label="Salary"');
		expect(body).toContain('aria-label="+20% YoY"');
		expect(body).toContain('aria-label="−15.0 pts YoY"');
		expect(body).not.toContain('title="Compared with the same dates a year earlier"');
		expect(body).not.toContain('title="Cash salary');

		// Unified label and order: % of total income before % of salary in both Spent and Saved
		const spentIdx = body.indexOf('>Spent<');
		const savedIdx = body.indexOf('>Saved<');
		const spentChunk = body.slice(spentIdx, savedIdx);
		const savedChunk = body.slice(savedIdx);
		expect(spentChunk).not.toContain('of salary spent');
		expect(spentChunk.indexOf('of total income')).toBeLessThan(spentChunk.indexOf('of salary'));
		expect(savedChunk.indexOf('of total income')).toBeLessThan(savedChunk.indexOf('of salary'));

		// Semantic bar classes: solid slate for Spent, teal gain for Saved
		expect(body).toContain('bg-ink-muted');
		expect(body).toContain('bg-gain');
		expect(body).not.toContain('bg-ink-muted/50');
		expect(body).not.toContain('bg-brand');
	});

	it('suppresses the salary share pill and explains when Money in < Salary', () => {
		setLanguage('en');
		const totals = makeSaved({
			income: '9196.79',
			spent: '3094.00',
			saved: '6102.79',
			rate: '66.4',
			work: '9220.49',
			from_work: '100.3',
			rate_salary: '66.2'
		});
		const { body } = render(Lead, {
			props: {
				totals,
				yearBefore: null,
				currency: 'EUR',
				range: 'since 1 Jul 2026',
				paidBack: '0.00',
				salaryMetrics: true
			}
		});

		expect(body).toContain('Salary');
		expect(body).not.toContain('100%');
		expect(body).toContain('Lower than salary after net negative investment or other income.');
		expect(body).not.toContain('YoY');
		expect(body).not.toContain('Compared with the same dates a year earlier');

		// When salaryMetrics is disabled in Settings, salary row and mismatch note both stay hidden.
		const hidden = render(Lead, {
			props: {
				totals,
				yearBefore: null,
				currency: 'EUR',
				range: 'since 1 Jul 2026',
				paidBack: '0.00',
				salaryMetrics: false
			}
		});
		expect(hidden.body).not.toContain('Salary');
		expect(hidden.body).not.toContain('of salary');
		expect(hidden.body).not.toContain('Lower than salary');
		expect(hidden.body).toContain('of total income');
	});

	it('localizes the Money in < Salary note and YoY labels in Italian', () => {
		setLanguage('it');
		const totals = makeSaved({
			income: '9196.79',
			spent: '3094.00',
			saved: '6102.79',
			rate: '66.4',
			work: '9220.49',
			from_work: '100.3',
			rate_salary: '66.2'
		});
		const yearBefore = makeSaved({
			income: '10000.00',
			spent: '4000.00',
			saved: '6000.00',
			rate: '60.0',
			work: '9000.00',
			from_work: '90.0',
			rate_salary: '66.7'
		});
		const { body } = render(Lead, {
			props: {
				totals,
				yearBefore,
				currency: 'EUR',
				range: 'dal 1 Lug 2026',
				paidBack: '0.00',
				salaryMetrics: true
			}
		});

		expect(body).toContain(
			'Inferiore allo stipendio per investimenti o altre entrate in negativo.'
		);
		expect(body).not.toContain('dello stipendio speso');
		expect(body.match(/dello stipendio/g)).toHaveLength(2);
		expect(body).toContain('−8% a/a');
		expect(body).toContain('−23% a/a');
		expect(body).toContain('+2% a/a');
		expect(body).toContain('−6.4 pt a/a');
		expect(body).toContain('+6.4 pt a/a');
		expect(body).toContain('−10.9 pt a/a');
		expect(body).toContain('−0.5 pt a/a');
		expect(body).toContain('aria-label="Stipendio"');
		expect(body).toContain('aria-label="−8% a/a"');
		expect(body).not.toContain('title="Rispetto alle stesse date un anno prima"');
		setLanguage('en');
	});

	it('hides salary lines when work income is zero and keeps 100% share when income equals salary', () => {
		setLanguage('en');
		const noSalary = render(Lead, {
			props: {
				totals: makeSaved({
					income: '3000.00',
					spent: '1800.00',
					saved: '1200.00',
					rate: '40.0',
					work: '0.00',
					from_work: '0.0',
					rate_salary: null
				}),
				yearBefore: null,
				currency: 'EUR',
				range: 'this year so far',
				paidBack: '0.00',
				salaryMetrics: true
			}
		});
		expect(noSalary.body).not.toContain('Salary');
		expect(noSalary.body).not.toContain('of salary');
		expect(noSalary.body).not.toContain('Lower than salary');
		expect(noSalary.body).toContain('of total income');

		const exactSalary = render(Lead, {
			props: {
				totals: makeSaved({
					income: '8000.00',
					spent: '5200.00',
					saved: '2800.00',
					rate: '35.0',
					work: '8000.00',
					from_work: '100.0',
					rate_salary: '35.0'
				}),
				yearBefore: null,
				currency: 'EUR',
				range: 'this year so far',
				paidBack: '0.00',
				salaryMetrics: true
			}
		});
		expect(exactSalary.body).toContain('Salary');
		expect(exactSalary.body).toContain('100%');
		expect(exactSalary.body).not.toContain('Lower than salary');
	});

	it('renders deficit, paid-back note, extreme YoY deltas, and neutral 0% / 0.0 pts tones cleanly', () => {
		setLanguage('en');
		const extreme = render(Lead, {
			props: {
				totals: makeSaved({
					income: '4000.00',
					spent: '5000.00',
					saved: '-1000.00',
					rate: '-25.0',
					work: '4000.00',
					from_work: '100.0',
					rate_salary: '-25.0'
				}),
				yearBefore: makeSaved({
					income: '3000.00',
					spent: '187.50',
					saved: '2812.50',
					rate: '93.8',
					work: '3000.00',
					from_work: '100.0',
					rate_salary: '93.8'
				}),
				currency: 'EUR',
				range: '2026',
				paidBack: '250.00',
				salaryMetrics: true
			}
		});
		expect(extreme.body).toContain('Deficit');
		expect(extreme.body).toContain('Savings, or money from earlier, made up the difference.');
		expect(extreme.body).toContain('paid back.');
		expect(extreme.body).toContain('+2’567% YoY');
		expect(extreme.body).toContain('−136% YoY');
		expect(extreme.body).toContain('+118.8 pts YoY');
		expect(extreme.body).toContain('[&amp;>span]:bg-loss-soft [&amp;>span]:text-loss');
		expect(extreme.body).toContain('bg-loss');

		const flat = render(Lead, {
			props: {
				totals: makeSaved({
					income: '10000.00',
					spent: '4000.00',
					saved: '6000.00',
					rate: '60.00',
					work: '10000.00',
					from_work: '100.0',
					rate_salary: '60.00'
				}),
				yearBefore: makeSaved({
					income: '10000.00',
					spent: '4002.00',
					saved: '5998.00',
					rate: '59.98',
					work: '10000.00',
					from_work: '100.0',
					rate_salary: '59.98'
				}),
				currency: 'EUR',
				range: '2026',
				paidBack: '0.00',
				salaryMetrics: true
			}
		});
		expect(flat.body).toContain('0% YoY');
		expect(flat.body).toContain('0.0 pts YoY');
		expect(flat.body).toContain(
			'[&amp;>span]:bg-sunken [&amp;>span]:text-ink-secondary dark:[&amp;>span]:bg-raised'
		);
	});
});
