import { describe, expect, it } from 'vitest';
import type { CashFlowPeriod } from '#lib/types.js';
import { GROUPS } from './names.js';
import {
	incomeKey,
	overTimeDetail,
	overTimeKeys,
	overTimeScale,
	RATE_KEY,
	spendingKey
} from './overTime.js';

const FRAME = { top: 12, bottom: 22, height: 240 };

function makePeriod(overrides: Partial<CashFlowPeriod> = {}): CashFlowPeriod {
	return {
		name: '2026-06',
		first: '2026-06-01',
		last: '2026-06-30',
		income: '5000.30',
		spent: '2100.10', // e.g. 2200.10 gross minus 100.00 Paid back
		saved: '2900.20',
		rate: '58.00',
		from_work: '90.00',
		work: '4500.00',
		rate_salary: '64.45',
		rate_12: '52.50',
		rate_salary_12: '59.10',
		earned_by: {
			Work: '4500.00',
			Investments: '300.20',
			Other: '200.10'
		},
		spent_by: {
			Housing: '1500.05',
			Food: '500.03',
			Other: '200.02'
		},
		...overrides
	};
}

describe('overTimeKeys', () => {
	it('namespaces income, spending, and rate keys to avoid collisions', () => {
		const keys = overTimeKeys(GROUPS, ['Housing', 'Other', 'Investments', 'rate']);
		expect(new Set(keys).size).toBe(keys.length);
		expect(keys).toContain(incomeKey('Other'));
		expect(keys).toContain(spendingKey('Other'));
		expect(keys).toContain(incomeKey('Investments'));
		expect(keys).toContain(spendingKey('Investments'));
		expect(keys).toContain(spendingKey('rate'));
		expect(keys).toContain(RATE_KEY);
		expect(incomeKey('Other')).not.toBe(spendingKey('Other'));
		expect(spendingKey('rate')).not.toBe(RATE_KEY);
	});
});

describe('overTimeDetail', () => {
	const parts = ['Housing', 'Food', 'Other'];
	const period = makePeriod();

	it('passes through exact API fields (including paid_back) when unfiltered', () => {
		const detail = overTimeDetail(period, GROUPS, parts, new Set());
		expect(detail).toEqual({
			name: '2026-06',
			income: '5000.30',
			spent: '2100.10',
			saved: '2900.20',
			rate: '58.00',
			rate_salary: '64.45',
			rate_12: '52.50',
			rate_salary_12: '59.10'
		});
	});

	it('preserves exact API totals and omits rates when only Savings rate is hidden', () => {
		const detail = overTimeDetail(period, GROUPS, parts, new Set([RATE_KEY]));
		expect(detail.income).toBe('5000.30');
		expect(detail.spent).toBe('2100.10');
		expect(detail.saved).toBe('2900.20');
		expect(detail.rate).toBeNull();
		expect(detail.rate_salary).toBeNull();
		expect(detail.rate_12).toBeNull();
		expect(detail.rate_salary_12).toBeNull();
	});

	it('recalculates In, Out, Saved with exact decimal cent arithmetic when filtering bars', () => {
		// Hide spending 'Other' (200.02) and income 'Other' (200.10) — no collision
		const hidden = new Set([incomeKey('Other'), spendingKey('Other')]);
		const detail = overTimeDetail(period, GROUPS, parts, hidden);
		expect(detail.income).toBe('4800.20');
		expect(detail.spent).toBe('2000.08');
		expect(detail.saved).toBe('2800.12');
		expect(detail.rate).toBeNull();
		expect(detail.rate_salary).toBeNull();
		expect(detail.rate_12).toBeNull();
		expect(detail.rate_salary_12).toBeNull();
	});

	it('omits Out, Saved, and rates when isolating an income group', () => {
		const hidden = new Set([
			incomeKey('Investments'),
			incomeKey('Other'),
			...parts.map(spendingKey),
			RATE_KEY
		]);
		const detail = overTimeDetail(period, GROUPS, parts, hidden);
		expect(detail.income).toBe('4500.00');
		expect(detail.spent).toBeNull();
		expect(detail.saved).toBeNull();
		expect(detail.rate).toBeNull();
	});

	it('omits In, Saved, and rates when isolating a spending category', () => {
		const hidden = new Set([
			...GROUPS.map(incomeKey),
			spendingKey('Food'),
			spendingKey('Other'),
			RATE_KEY
		]);
		const detail = overTimeDetail(period, GROUPS, parts, hidden);
		expect(detail.income).toBeNull();
		expect(detail.spent).toBe('1500.05');
		expect(detail.saved).toBeNull();
		expect(detail.rate).toBeNull();
	});

	it('keeps rate metrics and omits bar totals when isolating Savings rate', () => {
		const hidden = new Set([...GROUPS.map(incomeKey), ...parts.map(spendingKey)]);
		const detail = overTimeDetail(period, GROUPS, parts, hidden);
		expect(detail.income).toBeNull();
		expect(detail.spent).toBeNull();
		expect(detail.saved).toBeNull();
		expect(detail.rate).toBe('58.00');
		expect(detail.rate_salary).toBe('64.45');
		expect(detail.rate_12).toBe('52.50');
		expect(detail.rate_salary_12).toBe('59.10');
	});
});

describe('overTimeScale', () => {
	const parts = ['Housing', 'Food', 'Other'];
	const periods = [makePeriod()];

	it('splits height proportionally when both income and spending are shown', () => {
		const scale = overTimeScale(periods, GROUPS, parts, new Set(), FRAME);
		expect(scale.showHighestTick).toBe(true);
		expect(scale.showLowestTick).toBe(true);
		expect(scale.showRate).toBe(true);
		expect(scale.highest).toBeCloseTo(5000.3);
		expect(scale.lowest).toBeCloseTo(2200.1);
		expect(scale.zero).toBeGreaterThan(FRAME.top);
		expect(scale.zero).toBeLessThan(FRAME.height - FRAME.bottom);
		expect(Number.isFinite(scale.scale)).toBe(true);
	});

	it('moves zero to bottom and omits lowest tick when all spending is hidden', () => {
		const hidden = new Set([...parts.map(spendingKey), RATE_KEY]);
		const scale = overTimeScale(periods, GROUPS, parts, hidden, FRAME);
		expect(scale.showHighestTick).toBe(true);
		expect(scale.showLowestTick).toBe(false);
		expect(scale.zero).toBe(FRAME.height - FRAME.bottom);
		expect(scale.scale).toBeCloseTo((FRAME.height - FRAME.top - FRAME.bottom) / 5000.3);
	});

	it('moves zero to top and omits highest tick when all income and rate are hidden', () => {
		const hidden = new Set([
			...GROUPS.map(incomeKey),
			spendingKey('Food'),
			spendingKey('Other'),
			RATE_KEY
		]);
		const scale = overTimeScale(periods, GROUPS, parts, hidden, FRAME);
		expect(scale.showHighestTick).toBe(false);
		expect(scale.showLowestTick).toBe(true);
		expect(scale.showRate).toBe(false);
		expect(scale.zero).toBe(FRAME.top);
		expect(scale.lowest).toBeCloseTo(1500.05);
		expect(scale.scale).toBeCloseTo((FRAME.height - FRAME.top - FRAME.bottom) / 1500.05);
	});

	it('reserves rate space without dummy income tick when income is hidden but rate is shown', () => {
		const hidden = new Set(GROUPS.map(incomeKey));
		const scale = overTimeScale(periods, GROUPS, parts, hidden, FRAME);
		expect(scale.showHighestTick).toBe(false);
		expect(scale.showLowestTick).toBe(true);
		expect(scale.showRate).toBe(true);
		expect(scale.zero).toBeGreaterThan(FRAME.top);
		expect(scale.zero).toBeLessThan(FRAME.height - FRAME.bottom);
		expect(scale.scale).toBeGreaterThan(0);
	});

	it('handles rate-only isolation cleanly without NaN or bogus ticks', () => {
		const hidden = new Set([...GROUPS.map(incomeKey), ...parts.map(spendingKey)]);
		const scale = overTimeScale(periods, GROUPS, parts, hidden, FRAME);
		expect(scale.showHighestTick).toBe(false);
		expect(scale.showLowestTick).toBe(false);
		expect(scale.showRate).toBe(true);
		expect(scale.zero).toBe(FRAME.height - FRAME.bottom);
		expect(scale.scale).toBe(0);
	});

	it('handles empty periods and zero values without NaN or division by zero', () => {
		const zeroScale = overTimeScale([], GROUPS, parts, new Set(), FRAME);
		expect(Number.isFinite(zeroScale.zero)).toBe(true);
		expect(Number.isFinite(zeroScale.scale)).toBe(true);
	});
});
