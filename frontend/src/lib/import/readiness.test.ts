import { describe, expect, it } from 'vitest';
import type { Sent } from './choices.js';
import {
	evaluateReadiness,
	sameSelection,
	syncSelection,
	toggleAllSelection
} from './readiness.js';
import type { StagedFile, StagedRow } from '#lib/types.js';

function file(overrides: Partial<StagedFile> & { id: number; filename: string }): StagedFile {
	return {
		label: 'Migros Bank',
		first: '2026-09-01',
		last: '2026-09-30',
		checked: true,
		transactions: 2,
		original: null,
		ready: true,
		reasons: [],
		requires: [],
		uncategorized: 0,
		...overrides
	};
}

function row(overrides: Partial<StagedRow> & { id: string; statement: number }): StagedRow {
	return {
		date: '2026-09-10',
		account: 'Migros',
		amount: '-25.00',
		currency: 'CHF',
		counterparty: 'Kiosk',
		description: 'Kiosk',
		category: null,
		side: null,
		choosable: true,
		original: null,
		...overrides
	};
}

describe('evaluateReadiness', () => {
	it('distinguishes independent ready and structurally blocked files', () => {
		const files = [
			file({ id: 1, filename: 'migros.csv' }),
			file({
				id: 2,
				filename: 'ibkr.csv',
				label: 'IBKR',
				ready: false,
				reasons: ['IBKR USD: missing statement between 2026-08-31 and 2026-09-30']
			})
		];

		const statuses = evaluateReadiness(files, [], []);
		expect(statuses.map((s) => ({ id: s.id, ready: s.ready, reasons: s.reasons }))).toEqual([
			{ id: 1, ready: true, reasons: [] },
			{
				id: 2,
				ready: false,
				reasons: ['IBKR USD: missing statement between 2026-08-31 and 2026-09-30']
			}
		]);
	});

	it('flips a file and its dependent successors to ready once pending choices cover its rows', () => {
		const sep = file({ id: 1, filename: 'migros-sep.csv', ready: false, uncategorized: 2 });
		const oct = file({
			id: 2,
			filename: 'migros-oct.csv',
			first: '2026-10-01',
			last: '2026-10-31',
			ready: false,
			requires: [1]
		});
		const nov = file({
			id: 3,
			filename: 'migros-nov.csv',
			first: '2026-11-01',
			last: '2026-11-30',
			ready: false,
			requires: [2]
		});
		const rows = [
			row({ id: 'r1', statement: 1 }),
			row({ id: 'r2', statement: 1 }),
			row({ id: 'r3', statement: 2, category: 'Groceries', side: 'expenses' })
		];

		// Before assigning categories: sep blocked by 2 uncategorized, oct waiting on sep, nov waiting on oct.
		const before = evaluateReadiness([sep, oct, nov], rows, []);
		expect(before[0]).toMatchObject({ id: 1, ready: false, uncategorized: 2, waitingOn: [] });
		expect(before[1]).toMatchObject({ id: 2, ready: false, uncategorized: 0, waitingOn: [sep] });
		expect(before[2]).toMatchObject({ id: 3, ready: false, uncategorized: 0, waitingOn: [oct] });

		// Assigning only 1 of 2 rows keeps sep (and oct, nov) blocked with uncategorized: 1.
		const partial: Sent[] = [{ ids: ['r1'], category: 'Groceries', rule: false }];
		const half = evaluateReadiness([sep, oct, nov], rows, partial);
		expect(half[0]).toMatchObject({ id: 1, ready: false, uncategorized: 1 });
		expect(half[1].ready).toBe(false);
		expect(half[2].ready).toBe(false);

		// Assigning both rows flips sep, oct, and nov to ready immediately.
		const complete: Sent[] = [{ ids: ['r1', 'r2'], category: 'Groceries', rule: false }];
		const after = evaluateReadiness([sep, oct, nov], rows, complete);
		expect(after.map((s) => s.ready)).toEqual([true, true, true]);
		expect(after.map((s) => s.waitingOn)).toEqual([[], [], []]);
	});

	it('keeps earlier clean prefix ready while blocking later structurally broken file and its successor', () => {
		const sep = file({ id: 1, filename: 'sep.csv' });
		const nov = file({
			id: 2,
			filename: 'nov.csv',
			ready: false,
			reasons: ['Migros: missing statement between 2026-09-30 and 2026-10-31'],
			requires: [1]
		});
		const dec = file({ id: 3, filename: 'dec.csv', ready: false, requires: [2] });

		const statuses = evaluateReadiness([sep, nov, dec], [], []);
		expect(statuses[0].ready).toBe(true);
		expect(statuses[1]).toMatchObject({ id: 2, ready: false, waitingOn: [] });
		expect(statuses[2]).toMatchObject({ id: 3, ready: false, waitingOn: [nov] });
	});
});

describe('syncSelection & sameSelection', () => {
	const f1 = file({ id: 1, filename: 'a.csv' });
	const f2 = file({ id: 2, filename: 'b.csv' });
	const f3 = file({ id: 3, filename: 'c.csv', ready: false });

	it('resets selection to all ready files on initial load or owner switch', () => {
		expect(syncSelection([99], [f1, f2, f3], [1, 2], new Set(), true)).toEqual([1, 2]);
	});

	it('preserves manual uncheck of a ready file while auto-selecting newly ready files and pruning gone ones', () => {
		// User unchecked f2 (which was already ready), f1 was committed/removed, f3 just became ready.
		const next = syncSelection([1], [f2, f3], [2, 3], new Set([1, 2]), false);
		expect(next).toEqual([3]);
	});

	it('compares selections independent of order', () => {
		expect(sameSelection([1, 2], [2, 1])).toBe(true);
		expect(sameSelection([1, 2], [1])).toBe(false);
		expect(sameSelection([1, 2], [1, 3])).toBe(false);
	});

	it('toggles all staged file ids on and off', () => {
		expect(toggleAllSelection([], [])).toEqual([]);
		expect(toggleAllSelection([], [f1, f2, f3])).toEqual([1, 2, 3]);
		expect(toggleAllSelection([1], [f1, f2, f3])).toEqual([1, 2, 3]);
		expect(toggleAllSelection([1, 2, 3], [f1, f2, f3])).toEqual([]);
	});
});
