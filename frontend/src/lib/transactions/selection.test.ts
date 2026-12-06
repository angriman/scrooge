import { describe, expect, it } from 'vitest';
import type { Transaction } from '#lib/types.js';
import {
	daySelectionState,
	EMPTY_SELECTION,
	pruneSelection,
	selectableIds,
	selectAllLoaded,
	summarizeSelection,
	toggleDaySelection,
	toggleRowSelection
} from './selection.js';

function row(overrides: Partial<Transaction> = {}): Transaction {
	return {
		id: 't1',
		owner: 'Lukas',
		account: 'Migros',
		date: '2026-09-16',
		booking_date: '2026-09-16',
		amount: '-25.00',
		currency: 'CHF',
		description: 'Groceries',
		counterparty: 'Coop',
		kind: 'expense',
		category: 'Groceries',
		category_parent: 'Food',
		file: 1,
		original: null,
		recurring: null,
		changeable: true,
		merchant: 'Coop',
		category_context: true,
		...overrides
	};
}

describe('transactions bulk selection helpers', () => {
	const sampleRows: Transaction[] = [
		row({ id: 'a', owner: 'Lukas', account: 'Migros', date: '2026-09-16', changeable: true }),
		row({
			id: 'b-trade',
			owner: 'Lukas',
			account: 'IBKR',
			date: '2026-09-16',
			kind: 'security_trade',
			changeable: false
		}),
		row({ id: 'c', owner: 'Lukas', account: 'Swisscard', date: '2026-09-16', changeable: true }),
		row({ id: 'd', owner: 'Anna', account: 'Migros', date: '2026-09-15', changeable: true }),
		row({
			id: 'e-div',
			owner: 'Anna',
			account: 'IBKR',
			date: '2026-09-15',
			kind: 'dividends',
			changeable: false
		}),
		row({ id: 'f', owner: 'Anna', account: 'Revolut', date: '2026-09-15', changeable: true })
	];

	it('selectableIds skips non-changeable rows and preserves order', () => {
		expect(selectableIds(sampleRows)).toEqual(['a', 'c', 'd', 'f']);
	});

	it('toggleRowSelection handles single toggle, forward/backward Shift+Click ranges, and deselection', () => {
		const order = selectableIds(sampleRows);

		// Non-selectable ID is ignored.
		expect(toggleRowSelection(EMPTY_SELECTION, 'b-trade', order, false)).toBe(EMPTY_SELECTION);

		// Single click selects 'a' and sets anchor.
		let state = toggleRowSelection(EMPTY_SELECTION, 'a', order, false);
		expect([...state.selected]).toEqual(['a']);
		expect(state.anchorId).toBe('a');

		// Shift+Click forward to 'd' selects a, c, d (skipping non-changeable b-trade).
		state = toggleRowSelection(state, 'd', order, true);
		expect([...state.selected]).toEqual(['a', 'c', 'd']);
		expect(state.anchorId).toBe('a');

		// Single click unchecks 'd', moving anchor to 'd' (now unchecked).
		state = toggleRowSelection(state, 'd', order, false);
		expect([...state.selected]).toEqual(['a', 'c']);
		expect(state.anchorId).toBe('d');

		// Shift+Click backward from unchecked anchor 'd' to 'a' clears a..d and clears anchor.
		state = toggleRowSelection(state, 'a', order, true);
		expect([...state.selected]).toEqual([]);
		expect(state.anchorId).toBeNull();

		// Shift+Click with no anchor falls back to toggling the target row.
		state = toggleRowSelection(state, 'f', order, true);
		expect([...state.selected]).toEqual(['f']);
		expect(state.anchorId).toBe('f');

		// Shift+Click backward from checked anchor 'f' to 'c' selects f, c, d.
		state = toggleRowSelection(state, 'c', order, true);
		expect([...state.selected].sort()).toEqual(['c', 'd', 'f']);

		// Shift+Click when anchor is no longer in `order` falls back to single toggle.
		const staleAnchor = { selected: new Set(['c']), anchorId: 'gone' };
		const next = toggleRowSelection(staleAnchor, 'd', order, true);
		expect([...next.selected].sort()).toEqual(['c', 'd']);
		expect(next.anchorId).toBe('d');
	});

	it('daySelectionState and toggleDaySelection handle partial, full, and non-changeable days', () => {
		const day1 = sampleRows.slice(0, 3); // a (ok), b-trade (no), c (ok)
		const nonChangeableDay = [sampleRows[1], sampleRows[4]];

		expect(daySelectionState(day1, new Set())).toEqual({
			selectableCount: 2,
			selectedCount: 0,
			all: false,
			some: false
		});
		expect(daySelectionState(day1, new Set(['a']))).toEqual({
			selectableCount: 2,
			selectedCount: 1,
			all: false,
			some: true
		});
		expect(daySelectionState(day1, new Set(['a', 'c']))).toEqual({
			selectableCount: 2,
			selectedCount: 2,
			all: true,
			some: false
		});
		expect(daySelectionState(nonChangeableDay, new Set(['a']))).toEqual({
			selectableCount: 0,
			selectedCount: 0,
			all: false,
			some: false
		});

		// Day with no changeable rows is a no-op.
		expect(toggleDaySelection(EMPTY_SELECTION, nonChangeableDay)).toBe(EMPTY_SELECTION);

		// Partial day -> selects all changeable rows in that day.
		let state = toggleDaySelection({ selected: new Set(['a', 'd']), anchorId: 'd' }, day1);
		expect([...state.selected].sort()).toEqual(['a', 'c', 'd']);
		expect(state.anchorId).toBe('c');

		// Full day -> deselects all changeable rows in that day, leaving other days intact.
		state = toggleDaySelection(state, day1);
		expect([...state.selected]).toEqual(['d']);
		expect(state.anchorId).toBeNull();
	});

	it('selectAllLoaded and pruneSelection manage loaded changeable rows cleanly', () => {
		const all = selectAllLoaded(sampleRows);
		expect([...all.selected]).toEqual(['a', 'c', 'd', 'f']);
		expect(all.anchorId).toBe('f');

		expect(pruneSelection(EMPTY_SELECTION, sampleRows)).toBe(EMPTY_SELECTION);
		expect(pruneSelection(all, sampleRows)).toBe(all);

		// Dropping row 'f' and making 'c' non-changeable prunes both and clears stale anchor.
		const shrunk = [sampleRows[0], { ...sampleRows[2], changeable: false }, sampleRows[3]];
		const pruned = pruneSelection(all, shrunk);
		expect([...pruned.selected]).toEqual(['a', 'd']);
		expect(pruned.anchorId).toBeNull();
	});

	it('summarizeSelection counts distinct owners and (owner, account) pairs accurately', () => {
		// Same account name ("Migros") owned by Lukas and Anna counts as 2 accounts and 2 owners.
		const crossOwner = summarizeSelection(sampleRows, new Set(['a', 'd', 'b-trade']));
		expect(crossOwner).toEqual({
			count: 2,
			owners: ['Lukas', 'Anna'],
			accountCount: 2,
			items: [
				{ owner: 'Lukas', id: 'a' },
				{ owner: 'Anna', id: 'd' }
			]
		});

		const singleOwnerTwoAccounts = summarizeSelection(sampleRows, new Set(['a', 'c']));
		expect(singleOwnerTwoAccounts).toEqual({
			count: 2,
			owners: ['Lukas'],
			accountCount: 2,
			items: [
				{ owner: 'Lukas', id: 'a' },
				{ owner: 'Lukas', id: 'c' }
			]
		});
	});
});
