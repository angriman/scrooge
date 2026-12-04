import { describe, expect, it } from 'vitest';
import { statementsUpTo } from './through.js';

const day = '2026-10-15';

describe('the statement floor shown on the net-worth hero', () => {
	it('always uses the header’s covered floor when present and earlier than day', () => {
		// Through later than covered (e.g. one broker newer than a bank, prices even newer):
		expect(statementsUpTo('2026-10-10', day, '2026-09-30')).toBe('2026-09-30');
		// Through reaches day while a monthly account lags behind at covered:
		expect(statementsUpTo(day, day, '2026-09-30')).toBe('2026-09-30');
		// Through equals or precedes covered (household with non-monthly account):
		expect(statementsUpTo('2026-09-30', day, '2026-09-30')).toBe('2026-09-30');
		expect(statementsUpTo('2026-09-20', day, '2026-09-30')).toBe('2026-09-30');
		// Through null with a covered floor earlier than day:
		expect(statementsUpTo(null, day, '2026-09-30')).toBe('2026-09-30');
	});

	it('falls back to through when there are no open monthly accounts (covered is null)', () => {
		expect(statementsUpTo('2026-10-10', day, null)).toBe('2026-10-10');
	});

	it('returns null when the floor is on or after day, or when both inputs are null', () => {
		expect(statementsUpTo('2026-10-10', day, day)).toBeNull();
		expect(statementsUpTo(day, day, '2026-10-31')).toBeNull();
		expect(statementsUpTo('2026-10-31', day, '2026-10-31')).toBeNull();
		expect(statementsUpTo(day, day, null)).toBeNull();
		expect(statementsUpTo('2026-10-31', day, null)).toBeNull();
		expect(statementsUpTo(null, day, null)).toBeNull();
	});
});
