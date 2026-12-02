import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Saved } from '#lib/types.js';
import Lead from './Lead.svelte';
import { summarizeLead } from './lead.js';

const source = readFileSync(new URL('./Lead.svelte', import.meta.url), 'utf8');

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
			formatted: '−15.0',
			tone: 'text-gain'
		});
		// Saved rose from 35% to 50% of income (+15.0 pts -> gain)
		expect(improved.savedOfIncomeYoY).toEqual({
			points: '15.0',
			formatted: '+15.0',
			tone: 'text-gain'
		});
		// Spent fell from 81.25% to 60% of salary (-21.25 -> -21.2 half-even -> gain)
		expect(improved.spentOfSalaryYoY).toEqual({
			points: '-21.2500',
			formatted: '−21.2',
			tone: 'text-gain'
		});
		// Saved rose from 43.75% to 60% of salary (+16.25 -> +16.2 half-even -> gain)
		expect(improved.savedOfSalaryYoY).toEqual({
			points: '16.25',
			formatted: '+16.2',
			tone: 'text-gain'
		});
		// Income +20% (gain), Spent -8% (gain)
		expect(improved.incomeChange).toEqual({
			change: '20',
			formatted: '+20%',
			tone: 'text-gain'
		});
		expect(improved.spentChange).toEqual({
			change: '-8',
			formatted: '−8%',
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
			formatted: '0.0',
			tone: 'text-ink-secondary'
		});
		expect(summary.savedOfIncomeYoY).toEqual({
			points: '0.02',
			formatted: '0.0',
			tone: 'text-ink-secondary'
		});
		expect(summary.spentOfSalaryYoY).toEqual({
			points: '-0.0200',
			formatted: '0.0',
			tone: 'text-ink-secondary'
		});
		expect(summary.incomeChange).toEqual({
			change: '0',
			formatted: '0%',
			tone: 'text-ink-secondary'
		});
		expect(summary.spentChange).toEqual({
			change: '0',
			formatted: '0%',
			tone: 'text-ink-secondary'
		});
	});
});

describe('Lead.svelte contract', () => {
	it('passes currency to primary Amount metrics so currency symbols render consistently', () => {
		expect(source).toContain('<Amount value={totals.income} {currency} places={0} />');
		expect(source).toContain('<Amount value={totals.spent} {currency} places={0} />');
		expect(source).toContain('<Amount value={summary.savedMagnitude} {currency} places={0} />');
		expect(source).toContain(
			'<Amount value={totals.work} {currency} places={0} class="font-medium text-ink" />'
		);
	});

	it('removes the inline salary toggle and gates salary rows strictly on salaryMetrics and hasSalary', () => {
		expect(source).toContain('grid-cols-1');
		expect(source).toContain('md:grid-cols-3');
		expect(source).toContain('salaryMetrics = true');
		expect(source).toContain('const showSalary = $derived(salaryMetrics && summary.hasSalary)');
		expect(source).not.toContain('aria-pressed');
		expect(source).not.toContain('salaryToggle');
	});

	it('orders % of total income before % of salary in both Spent and Saved', () => {
		const spentStart = source.indexOf("t('cashflow.spent')");
		const savedStart = source.indexOf("t(summary.deficit ? 'cashflow.deficit' : 'cashflow.saved')");
		expect(spentStart).toBeGreaterThan(-1);
		expect(savedStart).toBeGreaterThan(spentStart);

		const spentSection = source.slice(spentStart, savedStart);
		expect(spentSection.indexOf("t('cashflow.ofTotalIncome')")).toBeLessThan(
			spentSection.indexOf("t('cashflow.ofSalarySpent')")
		);

		const savedSection = source.slice(savedStart);
		expect(savedSection.indexOf("t('cashflow.ofTotalIncome')")).toBeLessThan(
			savedSection.indexOf("t('cashflow.ofSalaryAfter')")
		);
	});

	it('right-aligns headline YoY chips on Money in and Spent and adds full YoY hover tooltips', () => {
		const moneyInStart = source.indexOf("t('cashflow.moneyIn')");
		const spentStart = source.indexOf("t('cashflow.spent')");
		const savedStart = source.indexOf("t(summary.deficit ? 'cashflow.deficit' : 'cashflow.saved')");
		expect(moneyInStart).toBeGreaterThan(-1);
		expect(spentStart).toBeGreaterThan(moneyInStart);
		expect(savedStart).toBeGreaterThan(spentStart);

		const moneyInSection = source.slice(moneyInStart, spentStart);
		const spentSection = source.slice(spentStart, savedStart);
		const headlineClass = 'mt-1 flex flex-wrap items-baseline justify-between gap-x-2.5 gap-y-1';
		expect(moneyInSection).toContain(headlineClass);
		expect(spentSection).toContain(headlineClass);

		const titleMatches = source.match(/title=\{t\('cashflow\.colVsYearBeforeTitle'\)\}/g) ?? [];
		expect(titleMatches).toHaveLength(3);
	});
});

describe('Lead.svelte rendering', () => {
	it('renders unified Spent/Saved share order, headline YoY pills, and no inline toggle', () => {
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
				range: 'this year so far',
				paidBack: '0.00',
				salaryMetrics: true
			}
		});

		expect(body).not.toContain('aria-pressed');
		expect(body).not.toContain('<button');
		expect(body).toContain('Salary');
		expect(body).toContain('83%');
		expect(body).not.toContain('Lower than salary');
		expect(body).toContain('+20% YoY');
		expect(body).toContain('−8% YoY');
		expect(body).toContain('−15.0 pts YoY');
		expect(body).toContain('−21.2 pts YoY');
		expect(body).toContain('+15.0 pts YoY');
		expect(body).toContain('+16.2 pts YoY');
		expect(body.match(/title="Compared with the same dates a year earlier"/g)).toHaveLength(6);

		// Unified order: % of total income before % of salary in both Spent and Saved
		const spentIdx = body.indexOf('>Spent<');
		const savedIdx = body.indexOf('>Saved<');
		const spentChunk = body.slice(spentIdx, savedIdx);
		const savedChunk = body.slice(savedIdx);
		expect(spentChunk.indexOf('of total income')).toBeLessThan(
			spentChunk.indexOf('of salary spent')
		);
		expect(savedChunk.indexOf('of total income')).toBeLessThan(savedChunk.indexOf('of salary'));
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
		expect(body).toContain('−8% a/a');
		expect(body).toContain('−23% a/a');
		expect(body).toContain('−6.4 pt a/a');
		expect(body).toContain('+6.4 pt a/a');
		expect(body).toContain('−10.9 pt a/a');
		expect(body).toContain('−0.5 pt a/a');
		expect(body.match(/title="Rispetto alle stesse date un anno prima"/g)).toHaveLength(6);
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
		expect(extreme.body).toContain('+118.8 pts YoY');
		expect(extreme.body).toContain('bg-loss-soft text-loss');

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
		expect(flat.body).toContain('bg-sunken text-ink-secondary dark:bg-raised');
	});
});
