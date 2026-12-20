import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Preset } from '#lib/period.js';
import { withQuery } from '#lib/view.js';
import { resolveRangeStepper, stepRangeQuery, type RangeStepperInput } from './rangeStepper.js';

function makeOffered(throughYear: number, throughMonth: number, startYear: number): Preset[] {
	const ym = (y: number, m: number) => {
		const idx = y * 12 + (m - 1);
		const yy = Math.floor(idx / 12);
		const mm = (((idx % 12) + 12) % 12) + 1;
		return `${yy}-${String(mm).padStart(2, '0')}`;
	};
	const years: Preset[] = [];
	for (let y = throughYear - 1; y >= startYear; y--) {
		years.push({ key: String(y), from: String(y), to: String(y), range: String(y) });
	}
	return [
		{ key: '1m', from: ym(throughYear, throughMonth), to: '', range: '1m' },
		{ key: '6m', from: ym(throughYear, throughMonth - 5), to: '', range: '6m' },
		{ key: 'ytd', from: String(throughYear), to: '', range: 'ytd' },
		{ key: '1y', from: ym(throughYear, throughMonth - 11), to: '', range: '1y' },
		...years,
		...(startYear < throughYear
			? [{ key: 'all', from: String(startYear), to: '', range: 'all' }]
			: [])
	];
}

function makeInput(overrides: Partial<RangeStepperInput> = {}): RangeStepperInput {
	return {
		offered: makeOffered(2026, 12, 2024),
		chosen: '1m',
		rawFrom: '',
		rawTo: '',
		first: '2026-12-01',
		last: null,
		through: '2026-12-20',
		earliest: '2024-01-01',
		stepMode: 'full',
		byDefault: 'ytd',
		...overrides
	};
}

afterEach(() => {
	setLanguage('en');
});

describe('rangeStepper 1M and rolling presets', () => {
	it('steps 1M backward into compact YYYY-MM bounds, hides step toggle, and canonicalizes back to ?range=1m', () => {
		const dec = makeInput({ chosen: '1m', first: '2026-12-01', last: null });
		const decState = resolveRangeStepper(dec);
		expect(decState.kind).toBe('preset');
		expect(decState.label).toBe('Dec 2026');
		expect(decState.canPrev).toBe(true);
		expect(decState.canNext).toBe(false);
		expect(decState.showStepToggle).toBe(false);
		expect(decState.effectiveStep).toBe('month');
		expect(decState.prevAriaLabel).toBe('Previous period (1M)');
		expect(decState.nextAriaLabel).toBe('Next period (1M)');

		expect(stepRangeQuery(dec, -1)).toEqual({ from: '2026-11', to: '2026-11', range: null });
		expect(stepRangeQuery(dec, 1)).toBeNull();

		const nov = makeInput({
			chosen: '',
			rawFrom: '2026-11',
			rawTo: '2026-11',
			first: '2026-11-01',
			last: '2026-11-30'
		});
		const novState = resolveRangeStepper(nov);
		expect(novState.kind).toBe('months');
		expect(novState.label).toBe('Nov 2026');
		expect(novState.canPrev).toBe(true);
		expect(novState.canNext).toBe(true);
		expect(novState.showStepToggle).toBe(false);
		expect(stepRangeQuery(nov, -1)).toEqual({ from: '2026-10', to: '2026-10', range: null });
		expect(stepRangeQuery(nov, 1)).toEqual({ from: null, to: null, range: '1m' });
	});

	it('steps 6M in both full-window and 1-month sliding modes and canonicalizes back to ?range=6m', () => {
		const base = makeInput({ chosen: '6m', first: '2026-07-01', last: null });
		const fullState = resolveRangeStepper({ ...base, stepMode: 'full' });
		expect(fullState.label).toBe('Jul–Dec 2026');
		expect(fullState.showStepToggle).toBe(true);
		expect(fullState.stepOptions).toEqual([
			{ value: 'full', label: '6M' },
			{ value: 'month', label: '1M' }
		]);
		expect(fullState.prevAriaLabel).toBe('Previous period (6M)');
		expect(stepRangeQuery({ ...base, stepMode: 'full' }, -1)).toEqual({
			from: '2026-01',
			to: '2026-06',
			range: null
		});

		const prevFull = makeInput({
			chosen: '',
			rawFrom: '2026-01',
			rawTo: '2026-06',
			first: '2026-01-01',
			last: '2026-06-30',
			stepMode: 'full'
		});
		expect(stepRangeQuery(prevFull, 1)).toEqual({ from: null, to: null, range: '6m' });

		const slideState = resolveRangeStepper({ ...base, stepMode: 'month' });
		expect(slideState.prevAriaLabel).toBe('Previous period (1M)');
		expect(stepRangeQuery({ ...base, stepMode: 'month' }, -1)).toEqual({
			from: '2026-06',
			to: '2026-11',
			range: null
		});

		const prevSlide = makeInput({
			chosen: '',
			rawFrom: '2026-06',
			rawTo: '2026-11',
			first: '2026-06-01',
			last: '2026-11-30',
			stepMode: 'month'
		});
		expect(resolveRangeStepper(prevSlide).label).toBe('Jun–Nov 2026');
		expect(stepRangeQuery(prevSlide, 1)).toEqual({ from: null, to: null, range: '6m' });
	});

	it('handles 1Y in full and month modes including the December overlap with YTD', () => {
		const dec1y = makeInput({ chosen: '1y', first: '2026-01-01', last: null });
		const state = resolveRangeStepper(dec1y);
		expect(state.showStepToggle).toBe(true);
		expect(state.stepOptions).toEqual([
			{ value: 'full', label: '1Y' },
			{ value: 'month', label: '1M' }
		]);
		expect(stepRangeQuery({ ...dec1y, stepMode: 'full' }, -1)).toEqual({
			from: null,
			to: null,
			range: '2025'
		});
		expect(stepRangeQuery({ ...dec1y, stepMode: 'month' }, -1)).toEqual({
			from: '2025-12',
			to: '2026-11',
			range: null
		});

		// Sliding forward from 2025-12..2026-11 in December resolves back to 1y (not ytd).
		const shifted = makeInput({
			chosen: '',
			rawFrom: '2025-12',
			rawTo: '2026-11',
			first: '2025-12-01',
			last: '2026-11-30',
			stepMode: 'month'
		});
		expect(resolveRangeStepper(shifted).label).toBe('Dec 2025 – Nov 2026');
		expect(stepRangeQuery(shifted, 1)).toEqual({ from: null, to: null, range: '1y' });

		// Stepping forward from full year 2025 returns to ytd.
		const year2025 = makeInput({
			chosen: '2025',
			first: '2025-01-01',
			last: '2025-12-31',
			stepMode: 'full'
		});
		expect(stepRangeQuery(year2025, 1)).toEqual({ from: null, to: null, range: 'ytd' });
	});

	it('steps YTD mid-year in full and month modes and returns cleanly to ?range=ytd', () => {
		const offered = makeOffered(2026, 9, 2024);
		const midYtd = makeInput({
			offered,
			chosen: 'ytd',
			first: '2026-01-01',
			last: null,
			through: '2026-09-25',
			stepMode: 'full'
		});
		const state = resolveRangeStepper(midYtd);
		expect(state.label).toBe('Jan–Sep 2026');
		expect(state.canPrev).toBe(true);
		expect(state.canNext).toBe(false);
		expect(stepRangeQuery(midYtd, -1)).toEqual({ from: null, to: null, range: '2025' });

		expect(stepRangeQuery({ ...midYtd, stepMode: 'month' }, -1)).toEqual({
			from: '2025-12',
			to: '2026-08',
			range: null
		});

		const slid = makeInput({
			offered,
			chosen: '',
			rawFrom: '2025-12',
			rawTo: '2026-08',
			first: '2025-12-01',
			last: '2026-08-31',
			through: '2026-09-25',
			stepMode: 'month'
		});
		expect(stepRangeQuery(slid, 1)).toEqual({ from: null, to: null, range: 'ytd' });
	});

	it('steps closed calendar years in full and month modes and stops at earliest', () => {
		const y2025 = makeInput({
			chosen: '2025',
			first: '2025-01-01',
			last: '2025-12-31',
			stepMode: 'full'
		});
		expect(resolveRangeStepper(y2025).label).toBe('2025');
		expect(stepRangeQuery(y2025, -1)).toEqual({ from: null, to: null, range: '2024' });
		expect(stepRangeQuery(y2025, 1)).toEqual({ from: null, to: null, range: 'ytd' });
		expect(stepRangeQuery({ ...y2025, stepMode: 'month' }, -1)).toEqual({
			from: '2024-12',
			to: '2025-11',
			range: null
		});
		expect(stepRangeQuery({ ...y2025, stepMode: 'month' }, 1)).toEqual({
			from: '2025-02',
			to: '2026-01',
			range: null
		});

		const y2024 = makeInput({
			chosen: '2024',
			first: '2024-01-01',
			last: '2024-12-31',
			stepMode: 'full'
		});
		expect(resolveRangeStepper(y2024).canPrev).toBe(false);
		expect(resolveRangeStepper(y2024).canNext).toBe(true);
		expect(stepRangeQuery(y2024, -1)).toBeNull();
	});

	it('disables stepping for All, open-ended custom bounds, and missing bounds', () => {
		const all = resolveRangeStepper(makeInput({ chosen: 'all', first: '2024-01-01', last: null }));
		expect(all).toMatchObject({
			kind: 'all',
			label: 'All',
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});

		const fromOnly = resolveRangeStepper(
			makeInput({ chosen: '', rawFrom: '2025-06-01', rawTo: '', first: '2025-06-01', last: null })
		);
		expect(fromOnly).toMatchObject({
			kind: 'open',
			label: 'Since 1 Jun 2025',
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});

		const toOnly = resolveRangeStepper(
			makeInput({
				chosen: '',
				rawFrom: '',
				rawTo: '2025-06-30',
				first: '2024-01-01',
				last: '2025-06-30'
			})
		);
		expect(toOnly).toMatchObject({
			kind: 'open',
			label: 'Up to 30 Jun 2025',
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});

		setLanguage('it');
		expect(
			resolveRangeStepper(
				makeInput({
					chosen: '',
					rawFrom: '',
					rawTo: '2025-06-30',
					first: '2024-01-01',
					last: '2025-06-30'
				})
			).label
		).toBe('Fino al 30 Giu 2025');
		setLanguage('en');

		const unofferedYear = resolveRangeStepper(
			makeInput({
				offered: makeOffered(2026, 12, 2026),
				chosen: '',
				rawFrom: '',
				rawTo: '',
				first: '2025-01-01',
				last: '2025-12-31',
				earliest: '2026-01-01'
			})
		);
		expect(unofferedYear).toMatchObject({
			kind: 'open',
			label: '2025',
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});

		const closedCustomNoThrough = resolveRangeStepper(
			makeInput({
				chosen: '',
				rawFrom: '2026-11',
				rawTo: '2026-11',
				first: '2026-11-01',
				last: '2026-11-30',
				through: null
			})
		);
		expect(closedCustomNoThrough).toMatchObject({
			kind: 'open',
			label: 'Nov 2026',
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});

		const closedDayNoThrough = resolveRangeStepper(
			makeInput({
				chosen: '',
				rawFrom: '2026-11-10',
				rawTo: '2026-11-19',
				first: '2026-11-10',
				last: '2026-11-19',
				through: null
			})
		);
		expect(closedDayNoThrough).toMatchObject({
			kind: 'open',
			label: '10 Nov – 19 Nov 2026',
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});

		const missing = resolveRangeStepper(makeInput({ first: null, through: null }));
		expect(missing).toMatchObject({
			kind: 'open',
			label: '',
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});
		expect(stepRangeQuery(makeInput({ chosen: 'all' }), -1)).toBeNull();
	});

	it('clamps at earliest and through while preserving window length when history fits', () => {
		// Partial first year starting 2024-03-01.
		const partial2024 = makeInput({
			chosen: '2024',
			first: '2024-03-01',
			last: '2024-12-31',
			earliest: '2024-03-01',
			stepMode: 'full'
		});
		expect(resolveRangeStepper(partial2024).canPrev).toBe(false);
		expect(resolveRangeStepper(partial2024).canNext).toBe(true);

		// Stepping 6M back from 2024-06..2024-11 clamps to 2024-03..2024-08 (still 6 months).
		const clampBack = makeInput({
			chosen: '',
			rawFrom: '2024-06',
			rawTo: '2024-11',
			first: '2024-06-01',
			last: '2024-11-30',
			earliest: '2024-03-01',
			stepMode: 'full'
		});
		expect(stepRangeQuery(clampBack, -1)).toEqual({
			from: '2024-03',
			to: '2024-08',
			range: null
		});

		// Total history shorter than 6 months: both bounds disabled, toggle hidden.
		const tiny = makeInput({
			offered: makeOffered(2026, 12, 2026),
			chosen: '6m',
			first: '2026-09-01',
			last: null,
			earliest: '2026-09-01',
			through: '2026-12-20',
			stepMode: 'full'
		});
		expect(resolveRangeStepper(tiny)).toMatchObject({
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});

		// Single calendar year: YTD cannot step back, 1M can step back inside the year.
		const singleYearYtd = makeInput({
			offered: makeOffered(2026, 12, 2026),
			chosen: 'ytd',
			first: '2026-01-01',
			last: null,
			earliest: '2026-01-01',
			through: '2026-12-20'
		});
		expect(resolveRangeStepper(singleYearYtd)).toMatchObject({
			canPrev: false,
			canNext: false,
			showStepToggle: false
		});
		const singleYear1m = makeInput({
			offered: makeOffered(2026, 12, 2026),
			chosen: '1m',
			first: '2026-12-01',
			last: null,
			earliest: '2026-01-01',
			through: '2026-12-20'
		});
		expect(resolveRangeStepper(singleYear1m).canPrev).toBe(true);
		expect(stepRangeQuery(singleYear1m, -1)).toEqual({
			from: '2026-11',
			to: '2026-11',
			range: null
		});
	});

	it('handles multi-month, single-month, full-year, and day-level custom spans with leap-year clamping', () => {
		const threeMonth = makeInput({
			chosen: '',
			rawFrom: '2026-03',
			rawTo: '2026-05',
			first: '2026-03-01',
			last: '2026-05-31',
			stepMode: 'full'
		});
		expect(resolveRangeStepper(threeMonth).stepOptions).toEqual([
			{ value: 'full', label: '3M' },
			{ value: 'month', label: '1M' }
		]);
		expect(stepRangeQuery(threeMonth, -1)).toEqual({
			from: '2025-12',
			to: '2026-02',
			range: null
		});
		expect(stepRangeQuery({ ...threeMonth, stepMode: 'month' }, 1)).toEqual({
			from: '2026-04',
			to: '2026-06',
			range: null
		});

		const singleMonthCustom = makeInput({
			chosen: '',
			rawFrom: '2026-05-01',
			rawTo: '2026-05-31',
			first: '2026-05-01',
			last: '2026-05-31'
		});
		expect(resolveRangeStepper(singleMonthCustom)).toMatchObject({
			kind: 'months',
			label: 'May 2026',
			showStepToggle: false
		});

		// Full calendar year custom span
		const customFullYear = makeInput({
			chosen: '',
			rawFrom: '2025-01-01',
			rawTo: '2025-12-31',
			first: '2025-01-01',
			last: '2025-12-31'
		});
		expect(resolveRangeStepper(customFullYear)).toMatchObject({
			kind: 'year',
			label: '2025',
			showStepToggle: true
		});

		// Day-level 10-day span
		const tenDays = makeInput({
			chosen: '',
			rawFrom: '2026-11-10',
			rawTo: '2026-11-19',
			first: '2026-11-10',
			last: '2026-11-19',
			stepMode: 'full'
		});
		expect(resolveRangeStepper(tenDays)).toMatchObject({
			kind: 'days',
			label: '10 Nov – 19 Nov 2026',
			showStepToggle: true,
			stepOptions: [
				{ value: 'full', label: '10d' },
				{ value: 'month', label: '1M' }
			]
		});
		expect(stepRangeQuery(tenDays, -1)).toEqual({
			from: '2026-10-31',
			to: '2026-11-09',
			range: null
		});
		expect(stepRangeQuery(tenDays, 1)).toEqual({
			from: '2026-11-20',
			to: '2026-11-29',
			range: null
		});
		expect(stepRangeQuery({ ...tenDays, stepMode: 'month' }, 1)).toEqual({
			from: '2026-12-10',
			to: '2026-12-19',
			range: null
		});

		// Sub-month span inside through's month keeps canNext enabled
		const subMonth = makeInput({
			chosen: '',
			rawFrom: '2026-12-01',
			rawTo: '2026-12-10',
			first: '2026-12-01',
			last: '2026-12-10',
			through: '2026-12-20',
			stepMode: 'full'
		});
		expect(resolveRangeStepper(subMonth).canNext).toBe(true);
		expect(stepRangeQuery(subMonth, 1)).toEqual({
			from: '2026-12-11',
			to: '2026-12-20',
			range: null
		});

		// Month-shift day clamping (Jan 31, leap-year Feb 29, Mar 31)
		const jan31 = makeInput({
			chosen: '',
			rawFrom: '2026-01-31',
			rawTo: '2026-01-31',
			first: '2026-01-31',
			last: '2026-01-31',
			stepMode: 'month'
		});
		expect(stepRangeQuery(jan31, 1)).toEqual({
			from: '2026-02-28',
			to: '2026-02-28',
			range: null
		});

		const leapJan31 = makeInput({
			chosen: '',
			rawFrom: '2024-01-31',
			rawTo: '2024-01-31',
			first: '2024-01-31',
			last: '2024-01-31',
			stepMode: 'month'
		});
		expect(stepRangeQuery(leapJan31, 1)).toEqual({
			from: '2024-02-29',
			to: '2024-02-29',
			range: null
		});

		const mar31 = makeInput({
			chosen: '',
			rawFrom: '2026-03-31',
			rawTo: '2026-03-31',
			first: '2026-03-31',
			last: '2026-03-31',
			stepMode: 'month'
		});
		expect(stepRangeQuery(mar31, -1)).toEqual({
			from: '2026-02-28',
			to: '2026-02-28',
			range: null
		});
	});

	it('formats Italian labels and aria-labels and preserves sibling URL params via withQuery', () => {
		setLanguage('it');
		const mid = resolveRangeStepper(
			makeInput({
				chosen: '',
				rawFrom: '2026-06',
				rawTo: '2026-11',
				first: '2026-06-01',
				last: '2026-11-30'
			})
		);
		expect(mid.label).toBe('Giu–Nov 2026');
		expect(mid.prevAriaLabel).toBe('Periodo precedente (6M)');
		expect(mid.nextAriaLabel).toBe('Periodo successivo (6M)');

		const crossYear = resolveRangeStepper(
			makeInput({
				chosen: '',
				rawFrom: '2025-12',
				rawTo: '2026-05',
				first: '2025-12-01',
				last: '2026-05-31'
			})
		);
		expect(crossYear.label).toBe('Dic 2025 – Mag 2026');

		const yearIt = resolveRangeStepper(
			makeInput({
				chosen: '2025',
				first: '2025-01-01',
				last: '2025-12-31'
			})
		);
		expect(yearIt.stepOptions).toEqual([
			{ value: 'full', label: '1A' },
			{ value: 'month', label: '1M' }
		]);

		const daysIt = resolveRangeStepper(
			makeInput({
				chosen: '',
				rawFrom: '2026-11-10',
				rawTo: '2026-11-19',
				first: '2026-11-10',
				last: '2026-11-19'
			})
		);
		expect(daysIt.stepOptions).toEqual([
			{ value: 'full', label: '10g' },
			{ value: 'month', label: '1M' }
		]);

		expect(resolveRangeStepper(makeInput({ chosen: 'all' })).label).toBe('Tutto');

		// Preserving sibling params while clearing stale drilldowns
		const url = {
			pathname: '/app/cashflow',
			search: '?by=quarter&owner=Lukas&currency=CHF&range=1m&detail=category%3AFood&table=1',
			searchParams: new URLSearchParams(
				'by=quarter&owner=Lukas&currency=CHF&range=1m&detail=category%3AFood&table=1'
			)
		};
		const changes = stepRangeQuery(makeInput({ chosen: '1m' }), -1);
		expect(changes).not.toBeNull();
		const nextUrl = withQuery(url, { ...changes!, detail: null, table: null });
		expect(nextUrl).toBe(
			'/app/cashflow?by=quarter&owner=Lukas&currency=CHF&from=2026-11&to=2026-11'
		);
	});
});
