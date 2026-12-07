import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	applyCustomRange,
	BASE_RANGES,
	choose,
	chosen,
	isCustomRangeActive,
	isRange,
	parseRange,
	pastYears,
	resolveRange,
	splitOfferedRanges,
	standardRangeOptions,
	type Preset
} from './period.js';

const OFFERED: Preset[] = [
	{ key: '1m', from: '2026-09', to: '', range: '1m' },
	{ key: '6m', from: '2026-04', to: '', range: '6m' },
	{ key: 'ytd', from: '2026', to: '', range: 'ytd' },
	{ key: '1y', from: '2025-10', to: '', range: '1y' },
	{ key: '2025', from: '2025', to: '2025', range: '2025' },
	{ key: 'all', from: '2024', to: '', range: 'all' }
];
const at = (query: string) => new URL(`http://scrooge.test/app/cashflow${query}`);

describe('isRange and parseRange', () => {
	it('accepts standardized presets and four-digit years, rejecting deprecated or invalid values', () => {
		expect(BASE_RANGES).toEqual(['1m', '6m', 'ytd', '1y', 'all']);
		for (const valid of ['1m', '6m', 'ytd', '1y', '2025', '2024', 'all']) {
			expect(isRange(valid)).toBe(true);
		}
		for (const invalid of ['3m', '3y', '5y', '12m', '0000', '999', '20250', 'abc', '']) {
			expect(isRange(invalid)).toBe(false);
		}
		expect(parseRange('6M', 'ytd')).toBe('6m');
		expect(parseRange('ALL', '1y')).toBe('all');
		expect(parseRange('2025', 'ytd')).toBe('2025');
		expect(parseRange('3y', '1y')).toBe('1y');
		expect(parseRange(null, 'ytd')).toBe('ytd');
	});
});

describe('standardRangeOptions', () => {
	it('omits All when history starts in the current year or bounds are missing', () => {
		expect(standardRangeOptions('2026-01-15', '2026-09-30')).toEqual([
			{ value: '1m', label: '1M' },
			{ value: '6m', label: '6M' },
			{ value: 'ytd', label: 'YTD' },
			{ value: '1y', label: '1Y' }
		]);
		expect(standardRangeOptions(null, null).map((o) => o.value)).toEqual(['1m', '6m', 'ytd', '1y']);
	});

	it('orders presets 1M, 6M, YTD, 1Y, All on multi-year history without prior calendar years', () => {
		expect(standardRangeOptions('2025-07-01', '2026-09-30').map((o) => o.value)).toEqual([
			'1m',
			'6m',
			'ytd',
			'1y',
			'all'
		]);
		expect(standardRangeOptions('2022-03-01', '2026-09-30').map((o) => o.value)).toEqual([
			'1m',
			'6m',
			'ytd',
			'1y',
			'all'
		]);
	});

	it('localizes pill labels in Italian', () => {
		setLanguage('it');
		try {
			expect(standardRangeOptions('2024-01-01', '2026-09-30')).toEqual([
				{ value: '1m', label: '1M' },
				{ value: '6m', label: '6M' },
				{ value: 'ytd', label: 'YTD' },
				{ value: '1y', label: '1A' },
				{ value: 'all', label: 'Tutto' }
			]);
		} finally {
			setLanguage('en');
		}
	});
});

describe('resolveRange', () => {
	it('accepts offered presets and in-history calendar years, falling back otherwise', () => {
		const multiYear = standardRangeOptions('2024-03-01', '2026-09-30');
		expect(resolveRange('ytd', multiYear, '1y', '2024-03-01', '2026-09-30')).toBe('ytd');
		expect(resolveRange('all', multiYear, '1y', '2024-03-01', '2026-09-30')).toBe('all');
		expect(resolveRange('2025', multiYear, '1y', '2024-03-01', '2026-09-30')).toBe('2025');
		expect(resolveRange('2024', multiYear, '1y', '2024-03-01', '2026-09-30')).toBe('2024');
		expect(resolveRange('2026', multiYear, '1y', '2024-03-01', '2026-09-30')).toBe('2026');
		// Out-of-history years fall back so charts never plot an empty/unbounded window.
		expect(resolveRange('2020', multiYear, '1y', '2024-03-01', '2026-09-30')).toBe('1y');
		expect(resolveRange('2027', multiYear, '1y', '2024-03-01', '2026-09-30')).toBe('1y');

		// Single-year history rejects unoffered `all` and prior years, while keeping current year.
		const singleYear = standardRangeOptions('2026-01-15', '2026-09-30');
		expect(resolveRange('all', singleYear, '1y', '2026-01-15', '2026-09-30')).toBe('1y');
		expect(resolveRange('2025', singleYear, '1y', '2026-01-15', '2026-09-30')).toBe('1y');
		expect(resolveRange('2026', singleYear, '1y', '2026-01-15', '2026-09-30')).toBe('2026');

		// Missing history bounds reject calendar years.
		expect(resolveRange('2025', singleYear, '1y', null, '2026-09-30')).toBe('1y');
		expect(resolveRange('2025', singleYear, '1y', '2024-03-01', null)).toBe('1y');
	});
});

describe('chosen', () => {
	it('is the default when nothing is asked', () => {
		expect(chosen(OFFERED, at(''))).toBe('1m');
		expect(chosen(OFFERED, at(''), 'ytd')).toBe('ytd');
		expect(chosen(OFFERED, at(''), '1y')).toBe('1y');
	});
	it('is the one of the period another page chose, including calendar years', () => {
		expect(chosen(OFFERED, at('?range=6m'), 'ytd')).toBe('6m');
		expect(chosen(OFFERED, at('?range=1y'), 'ytd')).toBe('1y');
		expect(chosen(OFFERED, at('?range=2025'), 'ytd')).toBe('2025');
		expect(chosen(OFFERED, at('?range=all'), 'ytd')).toBe('all');
	});
	it('is none for a period no range offered is', () => {
		expect(chosen(OFFERED, at('?range=2024'), 'ytd')).toBe('');
		expect(chosen(OFFERED, at('?range=3m'), 'ytd')).toBe('');
	});
	it('goes by the ends when they are given, whatever the period', () => {
		expect(chosen(OFFERED, at('?from=2025&to=2025&range=1y'), 'ytd')).toBe('2025');
		expect(chosen(OFFERED, at('?from=2025-03'), 'ytd')).toBe('');
	});
	it('is none when nothing is offered', () => {
		expect(chosen([], at('?range=1y'), 'ytd')).toBe('');
		expect(chosen([], at(''), 'ytd')).toBe('');
	});
});

describe('choose', () => {
	it('sets range for every standardized preset including defaults and calendar years', () => {
		expect(choose(OFFERED, 'ytd', 'ytd')).toEqual({ from: null, to: null, range: 'ytd' });
		expect(choose(OFFERED, '1y', '1y')).toEqual({ from: null, to: null, range: '1y' });
		expect(choose(OFFERED, '6m', 'ytd')).toEqual({ from: null, to: null, range: '6m' });
		expect(choose(OFFERED, '2025', 'ytd')).toEqual({ from: null, to: null, range: '2025' });
	});
	it('falls back to ends for a custom preset without a range', () => {
		const legacy: Preset[] = [
			{ key: 'ytd', from: '2026', to: '', range: 'ytd' },
			{ key: '2025', from: '2025', to: '2025', range: '' }
		];
		expect(choose(legacy, '2025')).toEqual({ from: '2025', to: '2025', range: null });
		expect(choose([legacy[1], legacy[0]], '2025')).toEqual({
			from: null,
			to: null,
			range: null
		});
	});
	it('clears the address for a key not offered', () => {
		expect(choose(OFFERED, 'Someday', 'ytd')).toEqual({ from: null, to: null, range: null });
	});
});

describe('pastYears and splitOfferedRanges', () => {
	it('returns empty for single-year, missing, or reversed bounds and reverse-chronological years otherwise', () => {
		expect(pastYears('2026-01-15', '2026-09-30')).toEqual([]);
		expect(pastYears(null, '2026-09-30')).toEqual([]);
		expect(pastYears('2024-01-01', null)).toEqual([]);
		expect(pastYears('2027-01-01', '2026-09-30')).toEqual([]);
		expect(pastYears('2023-06-01', '2026-09-30')).toEqual(['2025', '2024', '2023']);
		expect(pastYears('2014-03-01', '2026-09-30')).toEqual([
			'2025',
			'2024',
			'2023',
			'2022',
			'2021',
			'2020',
			'2019',
			'2018',
			'2017',
			'2016',
			'2015',
			'2014'
		]);
	});

	it('splits API-offered ranges into localized presets and descending calendar years', () => {
		const apiRanges = [
			{ key: '1m', label: '1M', from: '2026-09', to: '', range: '1m' },
			{ key: '6m', label: '6M', from: '2026-04', to: '', range: '6m' },
			{ key: 'ytd', label: 'YTD', from: '2026', to: '', range: 'ytd' },
			{ key: '1y', label: '1Y', from: '2025-10', to: '', range: '1y' },
			{ key: '2022', label: '2022', from: '2022', to: '2022', range: '2022' },
			{ key: '2025', label: '2025', from: '2025', to: '2025', range: '2025' },
			{ key: '2024', label: '2024', from: '2024', to: '2024', range: '2024' },
			{ key: '2023', label: '2023', from: '2023', to: '2023', range: '2023' },
			{ key: 'all', label: 'All', from: '2022', to: '', range: 'all' }
		];
		expect(splitOfferedRanges(apiRanges)).toEqual({
			presets: [
				{ value: '1m', label: '1M' },
				{ value: '6m', label: '6M' },
				{ value: 'ytd', label: 'YTD' },
				{ value: '1y', label: '1Y' },
				{ value: 'all', label: 'All' }
			],
			years: ['2025', '2024', '2023', '2022']
		});

		setLanguage('it');
		try {
			expect(splitOfferedRanges(apiRanges).presets.map((o) => o.label)).toEqual([
				'1M',
				'6M',
				'YTD',
				'1A',
				'Tutto'
			]);
		} finally {
			setLanguage('en');
		}
	});
});

describe('isCustomRangeActive and applyCustomRange', () => {
	it('activates only for explicit custom from/to URLs, never for matched presets or invalid ?range=', () => {
		expect(isCustomRangeActive(OFFERED, at('?from=2025-07-01&to=2025-07-31'), 'ytd')).toBe(true);
		expect(isCustomRangeActive(OFFERED, at('?from=2025-08-01'), 'ytd')).toBe(true);
		expect(isCustomRangeActive(OFFERED, at('?to=2025-09-30'), 'ytd')).toBe(true);
		expect(isCustomRangeActive(OFFERED, at('?from=2025-01-01&to=2025-12-31'), 'ytd')).toBe(true);

		// Matched presets, literal offered years, default URL, whitespace, and invalid ?range= are NOT custom.
		expect(isCustomRangeActive(OFFERED, at(''), 'ytd')).toBe(false);
		expect(isCustomRangeActive(OFFERED, at('?range=ytd'), 'ytd')).toBe(false);
		expect(isCustomRangeActive(OFFERED, at('?range=2025'), 'ytd')).toBe(false);
		expect(isCustomRangeActive(OFFERED, at('?from=2025&to=2025'), 'ytd')).toBe(false);
		expect(isCustomRangeActive(OFFERED, at('?range=3m'), 'ytd')).toBe(false);
		expect(isCustomRangeActive(OFFERED, at('?range=2024'), 'ytd')).toBe(false);
		expect(isCustomRangeActive(OFFERED, at('?from=%20&to=%20'), 'ytd')).toBe(false);
	});

	it('resets on empty bounds, canonicalizes offered full calendar years, and preserves custom/open bounds', () => {
		expect(applyCustomRange(OFFERED, '', '', 'ytd')).toEqual({
			from: null,
			to: null,
			range: null
		});
		expect(applyCustomRange(OFFERED, null, null, 'ytd')).toEqual({
			from: null,
			to: null,
			range: null
		});

		// Closed offered calendar year canonicalizes to ?range=YYYY.
		expect(applyCustomRange(OFFERED, '2025-01-01', '2025-12-31', 'ytd')).toEqual({
			from: null,
			to: null,
			range: '2025'
		});
		expect(applyCustomRange(OFFERED, '2025', '2025', 'ytd')).toEqual({
			from: null,
			to: null,
			range: '2025'
		});

		// Current/unoffered calendar years, partial spans, and open-ended bounds remain from/to.
		expect(applyCustomRange(OFFERED, '2026-01-01', '2026-12-31', 'ytd')).toEqual({
			from: '2026-01-01',
			to: '2026-12-31',
			range: null
		});
		expect(applyCustomRange(OFFERED, '2025-04-01', '2025-06-30', 'ytd')).toEqual({
			from: '2025-04-01',
			to: '2025-06-30',
			range: null
		});
		expect(applyCustomRange(OFFERED, '2025-01-01', '', 'ytd')).toEqual({
			from: '2025-01-01',
			to: null,
			range: null
		});
		expect(applyCustomRange(OFFERED, '', '2025-12-31', 'ytd')).toEqual({
			from: null,
			to: '2025-12-31',
			range: null
		});
	});
});
