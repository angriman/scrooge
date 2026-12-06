import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	leadRangeLabel,
	OTHERS,
	PAID_BACK,
	partColors,
	rangeName,
	rangePillLabel,
	spendingPartName
} from './names.js';

describe('the names of the cash flow', () => {
	it('says the range in words', () => {
		expect(rangeName('1m', '2026-09-01', null, '2026-09-30')).toBe('over the last month');
		expect(rangeName('6m', '2026-04-01', null, '2026-09-30')).toBe('over the last 6 months');
		expect(rangeName('1y', '2025-10-01', null, '2026-09-30')).toBe('over the last 12 months');
		expect(rangeName('Year to date', '2026-01-01', null, '2026-09-30')).toBe('this year so far');
		expect(rangeName('12m', '2025-10-01', null, '2026-09-30')).toBe('over the last 12 months');
		expect(rangeName('all', '2025-07-01', null, '2026-09-30')).toBe('since the first statement');
		expect(rangeName('2025', '2025-01-01', '2025-12-31', '2026-09-30')).toBe('in 2025');
		expect(rangeName(null, '2026-08-01', null)).toBe('since 1 Aug 2026');
		expect(rangeName(null, '2026-03-01', '2026-05-31')).toBe('from 1 Mar 2026 to 31 May 2026');
	});

	it('falls back to dates when a preset or year starts after its nominal start', () => {
		expect(rangeName('6m', '2026-08-01', null, '2026-09-30')).toBe('since 1 Aug 2026');
		expect(rangeName('ytd', '2026-08-01', null, '2026-09-30')).toBe('since 1 Aug 2026');
		expect(rangeName('1y', '2026-08-01', null, '2026-09-30')).toBe('since 1 Aug 2026');
		expect(rangeName('1y', '2026-01-01', '2026-08-31', '2026-08-31')).toBe('since 1 Jan 2026');
		expect(rangeName('2025', '2025-07-01', '2025-12-31', '2026-09-30')).toBe(
			'from 1 Jul 2025 to 31 Dec 2025'
		);
	});

	it('formats standardized range pill labels in English', () => {
		expect(rangePillLabel({ key: '1m', label: '1M' })).toBe('1M');
		expect(rangePillLabel({ key: '6m', label: '6M' })).toBe('6M');
		expect(rangePillLabel({ key: '1y', label: '1Y' })).toBe('1Y');
		expect(rangePillLabel({ key: 'ytd', label: 'YTD' })).toBe('YTD');
		expect(rangePillLabel({ key: '2025', label: '2025' })).toBe('2025');
		expect(rangePillLabel({ key: 'all', label: 'All' })).toBe('All');
	});

	it('assigns canonical rank-independent category colours while preserving parts order and excluding Paid back', () => {
		const first = partColors(['Home', 'Groceries', 'Transport', OTHERS, PAID_BACK]);
		const reordered = partColors(['Transport', 'Home', 'Groceries', OTHERS, PAID_BACK]);

		// Preserves caller (largest-first) key order for stacked charts and legends.
		expect([...first.keys()]).toEqual(['Home', 'Groceries', 'Transport', OTHERS]);
		expect([...reordered.keys()]).toEqual(['Transport', 'Home', 'Groceries', OTHERS]);

		// Every named category keeps the exact same colour regardless of rank across date ranges.
		expect(first.get('Groceries')).toBe('var(--data-1)');
		expect(first.get('Home')).toBe('var(--data-2)');
		expect(first.get('Transport')).toBe('var(--data-3)');
		expect(first.get(OTHERS)).toBe('var(--data-other)');
		expect(first.has(PAID_BACK)).toBe(false);

		expect(reordered.get('Groceries')).toBe(first.get('Groceries'));
		expect(reordered.get('Home')).toBe(first.get('Home'));
		expect(reordered.get('Transport')).toBe(first.get('Transport'));
		expect(reordered.get(OTHERS)).toBe('var(--data-other)');
		expect(reordered.has(PAID_BACK)).toBe(false);
	});

	it('formats concrete Lead card date-range labels and disambiguates December YTD vs 1Y', () => {
		expect(leadRangeLabel('1m', '2026-09-01', null, '2026-09-30')).toBe(
			'Past month · 1 Sep – 30 Sep 2026'
		);
		expect(leadRangeLabel('6m', '2026-04-01', null, '2026-09-30')).toBe(
			'Past 6 months · 1 Apr – 30 Sep 2026'
		);
		expect(leadRangeLabel('1y', '2025-10-01', null, '2026-09-30')).toBe(
			'Past year · 1 Oct 2025 – 30 Sep 2026'
		);
		expect(leadRangeLabel('ytd', '2026-01-01', null, '2026-09-30')).toBe(
			'Year to date · 1 Jan – 30 Sep 2026'
		);
		expect(leadRangeLabel('all', '2024-01-01', null, '2026-09-30')).toBe(
			'All · 1 Jan 2024 – 30 Sep 2026'
		);

		// In December, YTD and 1Y cover the same dates: distinct preset label + identical concrete span
		expect(leadRangeLabel('ytd', '2026-01-01', null, '2026-12-31')).toBe(
			'Year to date · 1 Jan – 31 Dec 2026'
		);
		expect(leadRangeLabel('1y', '2026-01-01', null, '2026-12-31')).toBe(
			'Past year · 1 Jan – 31 Dec 2026'
		);

		// Full calendar year avoids duplicating dates; clamped year/presets show concrete span
		expect(leadRangeLabel('2025', '2025-01-01', '2025-12-31', '2026-09-30')).toBe('2025');
		expect(leadRangeLabel('2025', '2025-07-01', '2025-12-31', '2026-09-30')).toBe(
			'1 Jul – 31 Dec 2025'
		);
		expect(leadRangeLabel('1y', '2026-08-01', null, '2026-09-30')).toBe('1 Aug – 30 Sep 2026');
		expect(leadRangeLabel('ytd', '2026-08-01', null, '2026-09-30')).toBe('1 Aug – 30 Sep 2026');

		// Custom spans, single-day spans, open-ended spans, and clamping last > through
		expect(leadRangeLabel(null, '2026-03-01', '2026-05-31', '2026-09-30')).toBe(
			'1 Mar – 31 May 2026'
		);
		expect(leadRangeLabel(null, '2025-11-01', '2026-02-28', '2026-09-30')).toBe(
			'1 Nov 2025 – 28 Feb 2026'
		);
		expect(leadRangeLabel(null, '2026-09-30', '2026-09-30', '2026-09-30')).toBe('30 Sep 2026');
		expect(leadRangeLabel(null, '2026-08-01', null, null)).toBe('Since 1 Aug 2026');
		expect(leadRangeLabel('ytd', '2026-01-01', '2026-12-31', '2026-09-30')).toBe(
			'Year to date · 1 Jan – 30 Sep 2026'
		);
	});

	it('localizes range labels, range sentences, and spending slice names in Italian', () => {
		setLanguage('it');
		try {
			expect(rangePillLabel({ key: '1m', label: '1M' })).toBe('1M');
			expect(rangePillLabel({ key: '6m', label: '6M' })).toBe('6M');
			expect(rangePillLabel({ key: '1y', label: '1Y' })).toBe('1A');
			expect(rangePillLabel({ key: 'ytd', label: 'YTD' })).toBe('YTD');
			expect(rangePillLabel({ key: '2025', label: '2025' })).toBe('2025');
			expect(rangePillLabel({ key: 'all', label: 'All' })).toBe('Tutto');
			expect(rangeName('1m', '2026-09-01', null, '2026-09-30')).toBe('nell’ultimo mese');
			expect(rangeName('6m', '2026-04-01', null, '2026-09-30')).toBe('negli ultimi 6 mesi');
			expect(rangeName('1y', '2025-10-01', null, '2026-09-30')).toBe('negli ultimi 12 mesi');
			expect(rangeName('Year to date', '2026-01-01', null, '2026-09-30')).toBe('da inizio anno');
			expect(rangeName('ytd', '2026-08-01', null, '2026-09-30')).toBe('dal 1 Ago 2026');
			expect(rangeName('1y', '2026-01-01', '2026-08-31', '2026-08-31')).toBe('dal 1 Gen 2026');
			expect(rangeName('2025', '2025-01-01', '2025-12-31', '2026-09-30')).toBe('nel 2025');
			expect(rangeName('2025', '2025-07-01', '2025-12-31', '2026-09-30')).toBe(
				'dal 1 Lug 2025 al 31 Dic 2025'
			);
			expect(rangeName(null, '2026-08-01', null)).toBe('dal 1 Ago 2026');
			expect(leadRangeLabel('ytd', '2026-01-01', null, '2026-12-31')).toBe(
				'Da inizio anno · 1 Gen – 31 Dic 2026'
			);
			expect(leadRangeLabel('1y', '2026-01-01', null, '2026-12-31')).toBe(
				'Ultimo anno · 1 Gen – 31 Dic 2026'
			);
			expect(leadRangeLabel('1y', '2025-10-01', null, '2026-09-30')).toBe(
				'Ultimo anno · 1 Ott 2025 – 30 Set 2026'
			);
			expect(leadRangeLabel('all', '2024-01-01', null, '2026-09-30')).toBe(
				'Tutto · 1 Gen 2024 – 30 Set 2026'
			);
			expect(leadRangeLabel('2025', '2025-07-01', '2025-12-31', '2026-09-30')).toBe(
				'1 Lug – 31 Dic 2025'
			);
			expect(leadRangeLabel(null, '2026-08-01', null, null)).toBe('Dal 1 Ago 2026');
			expect(spendingPartName(OTHERS)).toBe('Altro');
			expect(spendingPartName(PAID_BACK)).toBe('Rimborsato');
		} finally {
			setLanguage('en');
		}
	});
});
