import { describe, expect, it } from 'vitest';
import type { DebtDailyPoint, DebtMonthlyInterest } from '#lib/types.js';
import {
	debtChartGeometry,
	formatApr,
	formatAxisTick,
	formatLeverage,
	formatLtv,
	interestTransactions,
	monthInterestForDay,
	nearestDayIndex,
	niceCeiling
} from './debt.js';

const DAILY: DebtDailyPoint[] = [
	{ day: '2026-01-15', debt: '5000.00' },
	{ day: '2026-02-01', debt: '5000.00' },
	{ day: '2026-02-15', debt: '4000.00' },
	{ day: '2026-03-01', debt: '3000.00' },
	{ day: '2026-03-15', debt: '2000.00' }
];

const MONTHS: DebtMonthlyInterest[] = [
	{ month: '2026-01', interest: '0.00' },
	{ month: '2026-02', interest: '22.50' },
	{ month: '2026-03', interest: '18.25' }
];

describe('margin debt helpers', () => {
	it('formats leverage, APR, and LTV with dashes for nulls', () => {
		expect(formatLeverage('1.3333')).toBe('1.33×');
		expect(formatLeverage(null)).toBe('–');
		expect(formatApr('4.567')).toBe('4.57%');
		expect(formatApr(null)).toBe('–');
		expect(formatLtv('31.25')).toBe('31.3%');
		expect(formatLtv(null)).toBe('–');
	});

	it('picks clean axis ceilings and formats small and large ticks', () => {
		expect(niceCeiling(0)).toBe(1);
		expect(niceCeiling(0.14)).toBe(0.2);
		expect(niceCeiling(22.5)).toBe(25);
		expect(niceCeiling(5060)).toBe(10000);
		expect(formatAxisTick(0, 100)).toBe('0');
		expect(formatAxisTick(0.2, 0.2)).toBe('0.20');
		expect(formatAxisTick(5, 5)).toBe('5.0');
		expect(formatAxisTick(10000, 10000)).toBe('10k');
	});

	it('builds transaction drill-down queries for portfolio and per-account debit interest', () => {
		expect(
			interestTransactions({ first: '2026-01-01', last: '2026-03-31' }, 'Lukas').toString()
		).toBe('owner=Lukas&category=interest_charged&accounts=broker&from=2026-01-01&to=2026-03-31');

		expect(interestTransactions({ first: '2026-01-01', last: '2026-03-31' }, null).toString()).toBe(
			'category=interest_charged&accounts=broker&from=2026-01-01&to=2026-03-31'
		);

		expect(
			interestTransactions({ first: '2026-01-01', last: '2026-03-31' }, null, {
				owner: 'Anna',
				account: 'Tastytrade'
			}).toString()
		).toBe('owner=Anna&account=Tastytrade&category=interest_charged&from=2026-01-01&to=2026-03-31');
	});

	it('computes chart geometry with daily debt paths and monthly interest bars', () => {
		const geom = debtChartGeometry(DAILY, MONTHS, 640, 196);
		expect(geom.hasDebt).toBe(true);
		expect(geom.hasInterest).toBe(true);
		expect(geom.debtMax).toBe(5000);
		expect(geom.interestMax).toBe(25);
		expect(geom.points).toHaveLength(5);
		expect(geom.linePath).toMatch(/^M.*L/);
		expect(geom.areaPath).toMatch(/Z$/);
		expect(geom.bars).toHaveLength(2);
		expect(geom.bars.map((b) => b.month)).toEqual(['2026-02', '2026-03']);
		for (const bar of geom.bars) {
			expect(bar.x).toBeGreaterThanOrEqual(geom.plotLeft);
			expect(bar.x + bar.width).toBeLessThanOrEqual(geom.plotRight);
		}
		expect(geom.xTicks.length).toBeGreaterThanOrEqual(2);
	});

	it('handles all-zero debt with interest only, and empty daily arrays safely', () => {
		const zeroDaily: DebtDailyPoint[] = [
			{ day: '2026-03-01', debt: '0.00' },
			{ day: '2026-03-31', debt: '0.00' }
		];
		const onlyInterest = debtChartGeometry(
			zeroDaily,
			[{ month: '2026-03', interest: '12.00' }],
			480
		);
		expect(onlyInterest.hasDebt).toBe(false);
		expect(onlyInterest.hasInterest).toBe(true);
		expect(onlyInterest.linePath).toBe('');
		expect(onlyInterest.areaPath).toBe('');
		expect(onlyInterest.bars).toHaveLength(1);

		const empty = debtChartGeometry([], [], 480);
		expect(empty.points).toEqual([]);
		expect(empty.bars).toEqual([]);
		expect(empty.xTicks).toEqual([]);
		expect(nearestDayIndex(empty.points, 100)).toBeNull();
	});

	it('resolves nearest hovered day index and month interest readout', () => {
		const geom = debtChartGeometry(DAILY, MONTHS, 640);
		expect(nearestDayIndex(geom.points, geom.points[0].x - 20)).toBe(0);
		expect(nearestDayIndex(geom.points, geom.points[2].x)).toBe(2);
		expect(nearestDayIndex(geom.points, geom.points[4].x + 20)).toBe(4);
		expect(nearestDayIndex([geom.points[0]], 100)).toBe(0);

		expect(monthInterestForDay(MONTHS, '2026-02-15')).toBe('22.50');
		expect(monthInterestForDay(MONTHS, '2026-01-15')).toBe('0.00');
		expect(monthInterestForDay(MONTHS, '2025-12-31')).toBe('0.00');
	});
});
