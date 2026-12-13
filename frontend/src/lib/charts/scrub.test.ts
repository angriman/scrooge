import { describe, expect, it } from 'vitest';
import { FINE_CEILING_STEPS, nearestXIndex, niceCeiling, resolveScrubIndex } from './scrub.js';

describe('resolveScrubIndex', () => {
	it('steps through points with arrows, jumps with Home/End, clears on Escape, and ignores other keys', () => {
		expect(resolveScrubIndex('ArrowLeft', null, 5)).toBe(4);
		expect(resolveScrubIndex('ArrowLeft', 4, 5)).toBe(3);
		expect(resolveScrubIndex('ArrowLeft', 0, 5)).toBe(0);

		expect(resolveScrubIndex('ArrowRight', null, 5)).toBe(0);
		expect(resolveScrubIndex('ArrowRight', 0, 5)).toBe(1);
		expect(resolveScrubIndex('ArrowRight', 4, 5)).toBe(4);

		expect(resolveScrubIndex('Home', 3, 5)).toBe(0);
		expect(resolveScrubIndex('End', 1, 5)).toBe(4);
		expect(resolveScrubIndex('Escape', 2, 5)).toBeNull();
		expect(resolveScrubIndex('Enter', 2, 5)).toBeUndefined();
		expect(resolveScrubIndex('ArrowLeft', null, 0)).toBeUndefined();
	});

	it('steps from fallback when current is null', () => {
		expect(resolveScrubIndex('ArrowLeft', null, 12, 11)).toBe(10);
		expect(resolveScrubIndex('ArrowRight', null, 12, 11)).toBe(11);
		expect(resolveScrubIndex('ArrowLeft', null, 12, 5)).toBe(4);
		expect(resolveScrubIndex('ArrowRight', null, 12, 5)).toBe(6);
		expect(resolveScrubIndex('ArrowLeft', 3, 12, 11)).toBe(2);
		expect(resolveScrubIndex('Home', null, 12, 5)).toBe(0);
		expect(resolveScrubIndex('End', null, 12, 5)).toBe(11);
		expect(resolveScrubIndex('Escape', 5, 12, 11)).toBeNull();
	});
});

describe('nearestXIndex', () => {
	it('returns the closest index for numeric arrays and point objects, or null when empty', () => {
		expect(nearestXIndex([], 50)).toBeNull();
		expect(nearestXIndex([42], 100)).toBe(0);
		expect(nearestXIndex([10, 20, 110], 14)).toBe(0);
		expect(nearestXIndex([10, 20, 110], 70)).toBe(2);

		const points = [{ x: 10 }, { x: 200 }, { x: 400 }];
		expect(nearestXIndex(points, 0)).toBe(0);
		expect(nearestXIndex(points, 195)).toBe(1);
		expect(nearestXIndex(points, 500)).toBe(2);
	});
});

describe('niceCeiling', () => {
	it('rounds up along default 1/2/2.5/5/10 steps with configurable zero fallback', () => {
		expect(niceCeiling(0)).toBe(0);
		expect(niceCeiling(-5)).toBe(0);
		expect(niceCeiling(Number.NaN)).toBe(0);
		expect(niceCeiling(0, { zeroFallback: 1 })).toBe(1);
		expect(niceCeiling(0.14, { zeroFallback: 1 })).toBe(0.2);
		expect(niceCeiling(22.5, { zeroFallback: 1 })).toBe(25);
		expect(niceCeiling(5060, { zeroFallback: 1 })).toBe(10000);
	});

	it('supports fine integer steps for monthly payout charts', () => {
		const opts = { steps: FINE_CEILING_STEPS, integer: true };
		expect(niceCeiling(0, opts)).toBe(0);
		expect(niceCeiling(-5, opts)).toBe(0);
		expect(niceCeiling(76, opts)).toBe(80);
		expect(niceCeiling(235, opts)).toBe(250);
		expect(niceCeiling(1000, opts)).toBe(1000);
	});
});
