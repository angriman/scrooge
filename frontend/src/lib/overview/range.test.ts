import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	daysBack,
	moved,
	movedBetween,
	rangeLabel,
	rangeOptions,
	rangePhrase,
	rangeWindow,
	rangeYears
} from './range.js';

describe('ranges', () => {
	it('start a month, 6 months, a year or the year to date before the last day', () => {
		expect(daysBack('1m', '2026-09-30')).toBe(30);
		expect(daysBack('6m', '2026-09-30')).toBe(183);
		expect(daysBack('1y', '2026-09-30')).toBe(365);
		expect(daysBack('ytd', '2026-09-30')).toBe(273);
		expect(daysBack('ytd', '2026-01-01')).toBe(1);
		expect(daysBack('2025', '2026-09-30')).toBeNull();
		expect(daysBack('all', '2026-09-30')).toBeNull();
	});

	it('compute bounded index windows for rolling presets and calendar years', () => {
		// 2024-12-30 through 2026-01-02 (369 days: index 0 = 2024-12-30, 1 = 2024-12-31, 366 = 2025-12-31)
		expect(rangeWindow('2025', '2024-12-30', 369)).toEqual({ start: 1, end: 366, base: 1 });
		// History starting mid-2025: chart starts at 0, base is negative (change unknown)
		expect(rangeWindow('2025', '2025-07-01', 300)).toEqual({ start: 0, end: 183, base: -182 });
		// Out-of-history year returns null
		expect(rangeWindow('2024', '2025-07-01', 300)).toBeNull();
		expect(rangeWindow('6m', '2025-07-01', 300)).toEqual({ start: 116, end: 299, base: 116 });
	});

	it('are named for what their change covers', () => {
		expect(rangeLabel('1m', '2026-08-31')).toBe('Past month');
		expect(rangeLabel('6m', '2026-08-31')).toBe('Past 6 months');
		expect(rangeLabel('2025', '2024-01-01')).toBe('2025');
		expect(rangeLabel('all', '2026-08-31')).toBe('Since 31 Aug 2026');
	});

	it('formats inline timeframe phrases in English and Italian', () => {
		expect(rangePhrase('1m', '2026-08-31')).toBe('past month');
		expect(rangePhrase('6m', '2026-08-31')).toBe('past 6 months');
		expect(rangePhrase('ytd', '2026-08-31')).toBe('this year');
		expect(rangePhrase('1y', '2026-08-31')).toBe('past year');
		expect(rangePhrase('2025', '2024-01-01')).toBe('in 2025');
		expect(rangePhrase('all', '2026-08-31')).toBe('since 31 Aug 2026');
		expect(rangePhrase('all', null)).toBe('since the start');

		setLanguage('it');
		try {
			expect(rangePhrase('1m', '2026-08-31')).toBe('nell’ultimo mese');
			expect(rangePhrase('6m', '2026-08-31')).toBe('negli ultimi 6 mesi');
			expect(rangePhrase('ytd', '2026-08-31')).toBe('quest’anno');
			expect(rangePhrase('1y', '2026-08-31')).toBe('nell’ultimo anno');
			expect(rangePhrase('2025', '2024-01-01')).toBe('nel 2025');
			expect(rangePhrase('all', '2026-08-31')).toBe('dal 31 Ago 2026');
			expect(rangePhrase('all', null)).toBe('dall’inizio');
		} finally {
			setLanguage('en');
		}
	});

	it('orders range options chronologically without calendar year pills', () => {
		expect(rangeOptions('2026-01-01', '2026-09-30').map((o) => o.value)).toEqual([
			'1m',
			'6m',
			'ytd',
			'1y'
		]);
		expect(rangeOptions('2024-01-01', '2026-09-30').map((o) => o.value)).toEqual([
			'1m',
			'6m',
			'ytd',
			'1y',
			'all'
		]);
		expect(rangeYears('2026-01-01', '2026-09-30')).toEqual([]);
		expect(rangeYears('2022-03-01', '2026-09-30')).toEqual(['2025', '2024', '2023', '2022']);
	});
	it('localizes range labels and pills in Italian', () => {
		setLanguage('it');
		try {
			expect(rangeOptions('2024-01-01', '2026-09-30').map((o) => o.label)).toEqual([
				'1M',
				'6M',
				'YTD',
				'1A',
				'Tutto'
			]);
			expect(rangeLabel('6m', null)).toBe('Ultimi 6 mesi');
			expect(rangeLabel('1y', null)).toBe('Ultimo anno');
			expect(rangeLabel('2025', '2024-01-01')).toBe('2025');
			expect(rangeLabel('all', '2026-08-31')).toBe('Dal 31 Ago 2026');
		} finally {
			setLanguage('en');
		}
	});
});

describe('movedBetween with bounded calendar-year windows', () => {
	// Indices: 0 = 2024-12-31, 1 = in 2025 (account arrived +500), 2 = 2025-12-31, 3 = 2026-06-30
	const values = ['1000.00', '1550.00', '1650.00', '2000.00'];
	const arrived = { '1': '500.00', '3': '200.00' };

	it('measures only within [base, end] and ignores arrivals outside the window', () => {
		expect(movedBetween(values, { start: 0, end: 2, base: 0 }, arrived)).toEqual({
			before: '1000.00',
			amount: '150.00',
			percent: '10.00',
			arrived: '500.00'
		});
		expect(movedBetween(values, { start: 0, end: 2, base: -1 }, arrived)).toBeNull();
		expect(movedBetween(values, null, arrived)).toBeNull();
	});
});

describe('moved, with accounts coming into view', () => {
	// An account worth 900 comes in on the third day: net worth rises by it, nothing is made.
	const values = ['1000.00', '1010.00', '1915.00', '1930.00'];
	const arrived = { '2': '900.00' };

	it('leaves out what an account brought, and sets the rest against all there was', () => {
		expect(moved(values, null, arrived)).toEqual({
			before: '1000.00',
			amount: '30.00',
			percent: '1.58',
			arrived: '900.00'
		});
	});

	it('counts what came in only within the range, not on its first day', () => {
		expect(moved(values, 1, arrived)).toMatchObject({ amount: '15.00', arrived: '0' });
		expect(moved(values, 2, arrived)).toMatchObject({ amount: '20.00', arrived: '900.00' });
	});
});

describe('moved', () => {
	const values = ['1000.00', '1100.00', '1050.50', '1200.00'];

	it('is the last day less the range’s first, exactly, and its percent', () => {
		expect(moved(values, 2)).toEqual({
			before: '1100.00',
			amount: '100.00',
			percent: '9.09',
			arrived: '0'
		});
		expect(moved(values, null)).toMatchObject({ amount: '200.00', percent: '20.00' });
	});

	it('is not known when the history is shorter than the range', () => {
		expect(moved(values, 4)).toBeNull();
		expect(moved([], null)).toBeNull();
	});

	it('has no percent of what was not above zero', () => {
		expect(moved(['0', '50'], 1)).toMatchObject({ before: '0', amount: '50', percent: null });
	});
});
