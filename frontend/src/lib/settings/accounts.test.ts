import { describe, expect, it } from 'vitest';
import type { BookedAccountInfo } from '#lib/types.js';
import {
	addFrozenEntry,
	frozenKey,
	isBookedFrozen,
	removeAccountLabel,
	removeFrozenEntry,
	suggestedAccountNames,
	toggleBookedFrozen,
	upsertAccountLabel
} from './accounts.js';

describe('settings accounts helpers', () => {
	it('adds, deduplicates, toggles, and removes frozen entries', () => {
		const initial = addFrozenEntry([], ' Rent deposit ', null);
		expect(initial).toEqual([{ account: 'Rent deposit', owner: null }]);
		expect(frozenKey(initial[0])).toBe('*::Rent deposit');

		// Deduplicates identical entries and trims whitespace
		expect(addFrozenEntry(initial, 'Rent deposit', '')).toEqual(initial);

		const scoped = addFrozenEntry(initial, 'Migros', ' Anna ');
		expect(scoped).toEqual([
			{ account: 'Rent deposit', owner: null },
			{ account: 'Migros', owner: 'Anna' }
		]);
		expect(frozenKey(scoped[1])).toBe('Anna::Migros');

		expect(isBookedFrozen(scoped, 'Lukas', 'Rent deposit')).toBe(true);
		expect(isBookedFrozen(scoped, 'Anna', 'Migros')).toBe(true);
		expect(isBookedFrozen(scoped, 'Lukas', 'Migros')).toBe(false);

		// Toggle adds owner-scoped, then removes it; toggling a globally frozen account removes bare entry
		const addedLukas = toggleBookedFrozen(scoped, 'Lukas', 'Migros');
		expect(addedLukas).toContainEqual({ account: 'Migros', owner: 'Lukas' });
		expect(toggleBookedFrozen(addedLukas, 'Lukas', 'Migros')).toEqual(scoped);
		expect(toggleBookedFrozen(scoped, 'Lukas', 'Rent deposit')).toEqual([
			{ account: 'Migros', owner: 'Anna' }
		]);

		expect(removeFrozenEntry(scoped, { account: 'Migros', owner: 'Anna' })).toEqual(initial);
	});

	it('suggests distinct non-pension account names', () => {
		const booked: BookedAccountInfo[] = [
			{
				owner: 'Lukas',
				name: 'Migros',
				kind: 'bank',
				currency: 'CHF',
				source: 'migros',
				label: 'Migros',
				closed: null,
				always_frozen: false
			},
			{
				owner: 'Anna',
				name: 'Migros',
				kind: 'bank',
				currency: 'CHF',
				source: 'migros',
				label: 'Migros',
				closed: null,
				always_frozen: false
			},
			{
				owner: 'Lukas',
				name: 'AXA',
				kind: 'manual',
				currency: 'CHF',
				source: 'axa',
				label: 'AXA',
				closed: null,
				always_frozen: true
			},
			{
				owner: 'Lukas',
				name: 'IBKR CHF',
				kind: 'broker_cash',
				currency: 'CHF',
				source: 'ibkr',
				label: 'IBKR',
				closed: null,
				always_frozen: false
			}
		];
		expect(suggestedAccountNames(booked)).toEqual(['Migros', 'IBKR CHF']);
	});

	it('adds, edits, and removes account labels cleanly', () => {
		const added = upsertAccountLabel([], ' U7654321 ', ' IBKR 2 ');
		expect(added).toEqual([{ account_id: 'U7654321', label: 'IBKR 2' }]);
		// Ignores duplicate on add
		expect(upsertAccountLabel(added, 'U7654321', 'Other')).toEqual(added);
		// Updates in place on edit (including renaming account_id)
		const edited = upsertAccountLabel(added, 'U9999999', 'IBKR Main', 'U7654321');
		expect(edited).toEqual([{ account_id: 'U9999999', label: 'IBKR Main' }]);
		expect(removeAccountLabel(edited, 'U9999999')).toEqual([]);
	});
});
