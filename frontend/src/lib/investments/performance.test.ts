import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { InvestedDay, MeasuredAccount, PortfolioPerformanceReport } from '#lib/types.js';
import PerformanceChart from '#lib/charts/PerformanceChart.svelte';
import AccountsPicker from './AccountsPicker.svelte';
import BaselinePicker from './BaselinePicker.svelte';
import PerformanceHero from './PerformanceHero.svelte';
import PerformancePending from './PerformancePending.svelte';
import {
	absolutePlot,
	benchmarkDelta,
	compared,
	cumulativeGain,
	described,
	direction,
	formatCurrencyTick,
	formatReturnTick,
	instead,
	missingBenchmarksNote,
	mwrPer,
	nearest,
	netFlowsToDate,
	niceTicks,
	over,
	plot,
	rangeOf,
	rangeOptions,
	rangeYears,
	resolvePointIndex,
	resolveView,
	twrPlot,
	twrSinceNote
} from './performance.js';

describe('the range', () => {
	it('is the one asked for, or the year to date', () => {
		expect(rangeOf('6M')).toBe('6m');
		expect(rangeOf('2025')).toBe('2025');
		expect(rangeOf('all')).toBe('all');
		expect(rangeOf(null)).toBe('ytd');
		expect(rangeOf('3y')).toBe('ytd');
		expect(rangeOf('5y')).toBe('ytd');
	});

	it('offers 1M, 6M, YTD, 1Y (plus All on multi-year history) without past calendar years', () => {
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

	it('is named after the figure it is of', () => {
		expect(over('ytd', '2026-01-01', '2026-09-30')).toBe('this year');
		expect(over('1m', '2026-09-01', '2026-09-30')).toBe('over the past month');
		expect(over('6m', '2026-04-01', '2026-09-30')).toBe('over the past 6 months');
		expect(over('2025', '2025-01-01', '2025-12-31')).toBe('in 2025');
		expect(over('2025', '2025-07-01', '2025-12-31')).toBe('from 1 Jul 2025 to 31 Dec 2025');
		expect(over('2025', '2025-01-01', '2025-12-31', '2025-03-15')).toBe(
			'from 15 Mar 2025 to 31 Dec 2025'
		);
		expect(over('all', '2024-03-01', '2026-09-30')).toBe('since 1 Mar 2024');
	});

	it('says where it starts when the history starts after it would', () => {
		expect(over('1y', '2026-08-31', '2026-09-30')).toBe('since 31 Aug 2026');
		expect(over('ytd', '2026-03-01', '2026-09-30')).toBe('since 1 Mar 2026');
	});

	it('uses the day the return starts counting when that is after the range’s first day', () => {
		// Reproduces #143: Performance showed 'since 5 Jul 2026' while Overview showed 'since 31 Aug 2026'.
		expect(over('1y', '2026-07-05', '2026-09-30', '2026-08-31')).toBe('since 31 Aug 2026');
		expect(over('ytd', '2026-07-05', '2026-09-30', '2026-08-31')).toBe('since 31 Aug 2026');
		expect(over('all', '2026-07-05', '2026-09-30', '2026-08-31')).toBe('since 31 Aug 2026');
		expect(over('1y', '2025-10-01', '2026-09-30', '2026-03-03')).toBe('since 3 Mar 2026');
		// Same day as range start keeps the normal range name.
		expect(over('1y', '2025-10-01', '2026-09-30', '2025-10-01')).toBe('over the past year');
		expect(over('1y', '2025-10-01', '2026-09-30', null)).toBe('over the past year');
	});

	it('notes the range start only when the time-weighted return counts from a later day', () => {
		expect(twrSinceNote('2026-07-05', '2026-08-31')).toBe(
			'The range starts on 5 Jul 2026; before 31 Aug 2026, next to nothing was invested.'
		);
		expect(twrSinceNote('2026-07-05', '2026-07-05')).toBeNull();
		expect(twrSinceNote('2026-07-05', null)).toBeNull();
		expect(twrSinceNote(null, '2026-08-31')).toBeNull();
	});
});

describe('which way a figure went', () => {
	it('is as its rounding writes it', () => {
		expect(direction('12.40')).toBe('up');
		expect(direction('-0.4')).toBe('flat');
		expect(direction('-0.4', 1)).toBe('down');
		expect(direction(null)).toBe('flat');
	});
});

describe('the chart', () => {
	const frame = {
		width: 110,
		height: 120,
		top: 10,
		right: 0,
		bottom: 10,
		left: 10
	};
	const series: InvestedDay[] = [
		{
			day: '2026-09-01',
			value: '0.00',
			invested: '0.00',
			benchmarks: [],
			twr: '0.00',
			benchmark_returns: []
		},
		{
			day: '2026-09-02',
			value: '1000.00',
			invested: '1000.00',
			benchmarks: [],
			twr: '0.00',
			benchmark_returns: []
		},
		{
			day: '2026-09-11',
			value: '1100.00',
			invested: '1000.00',
			benchmarks: [],
			twr: '10.00',
			benchmark_returns: []
		}
	];

	it('runs across by day and up by amount, both lines on one scale', () => {
		const drawn = plot(series, frame)!;
		expect(drawn.xs).toEqual([10, 20, 110]);
		// From nothing: the plot starts at zero and leaves a little room above the highest.
		expect([drawn.low, drawn.high]).toEqual([0, 1188]);
		expect(drawn.y(0)).toBe(110);
		expect(drawn.y(1188)).toBe(10);
		expect(drawn.value).toBe('M10,110L20,25.8L110,17.4');
		expect(drawn.invested).toBe('M10,110L20,25.8L110,25.8');
		expect(drawn.area).toBe('M10,110L20,25.8L110,17.4L110,110L10,110Z');
	});

	it('draws each benchmark on the same scale, higher than the rest if it went higher', () => {
		const beside = series.map((point, index) => ({
			...point,
			benchmarks: [['0.00', '1000.00', '1250.00'][index]]
		}));
		const drawn = plot(beside, frame)!;
		expect([drawn.low, drawn.high]).toEqual([0, 1350]);
		expect(drawn.benchmarks).toEqual(['M10,110L20,35.9L110,17.4']);
		expect(plot(series, frame)!.benchmarks).toEqual([]);
	});

	it('draws nothing without two days', () => {
		expect(plot(series.slice(0, 1), frame)).toBeNull();
	});

	it('finds the day nearest the pointer', () => {
		expect(nearest([10, 20, 110], 14)).toBe(0);
		expect(nearest([10, 20, 110], 70)).toBe(2);
	});
});

describe('an account', () => {
	const ibkr: MeasuredAccount = {
		owner: 'Lukas',
		name: 'IBKR',
		accounts: ['IBKR CHF', 'IBKR USD'],
		start: '0.00',
		end: '1000.00',
		net_flows: '900.00',
		gain: '100.00',
		twr: '11.10',
		mwr: null,
		mwr_a_year: false,
		twr_since: null
	};

	it('says whose it is when both people are listed, and what it is made of', () => {
		expect(described(ibkr, true)).toBe('Lukas · IBKR CHF, IBKR USD');
		expect(described(ibkr, false)).toBe('IBKR CHF, IBKR USD');
		expect(described({ ...ibkr, accounts: ['IBKR USD'] }, true)).toBe('Lukas');
		expect(described({ ...ibkr, accounts: ['IBKR USD'] }, false)).toBe('');
	});

	it('says the day its return counts from when that is not the one of the whole', () => {
		const later = { ...ibkr, accounts: ['IBKR USD'], twr_since: '2026-09-15' };
		expect(described(later, false)).toBe('return from 15 Sep 2026');
		expect(described(later, true, '2026-09-15')).toBe('Lukas');
	});
});

describe('the money-weighted return', () => {
	it('is a rate a year from a year up, and over the period below', () => {
		expect(mwrPer({ mwr_a_year: true })).toBe('a year');
		expect(mwrPer({ mwr_a_year: false })).toBe('over the period');
	});
});

describe('the benchmarks', () => {
	const vt = { symbol: 'VT', return: '12.34' };
	const voo = { symbol: 'VOO', return: '-3.05' };

	it('are set beside the time-weighted return over the same days', () => {
		expect(compared('10.00', [vt, voo])).toBe('VT +12.3%, VOO −3.1% over the same period');
		expect(compared('10.00', [vt])).toBe('VT +12.3% over the same period');
		expect(
			compared('10.00', [
				{ symbol: 'sp500', return: '14.20' },
				{ symbol: '60_40', return: '8.50' }
			])
		).toBe('S&P 500 +14.2%, 60/40 Global +8.5% over the same period');
	});

	it('are not set beside a return there is not, nor said when there are none', () => {
		expect(compared(null, [vt])).toBeNull();
		expect(compared('10.00', [])).toBeNull();
	});

	it('are named in the caption of the chart', () => {
		const worth = 'what that money would be worth had it gone into';
		expect(instead([])).toBe('');
		expect(instead([vt])).toBe(` In VT is ${worth} VT instead, on the same days.`);
		expect(instead([vt, voo, { symbol: 'ACWI', return: '1' }])).toBe(
			` In VT, in VOO and in ACWI are ${worth} each instead, on the same days.`
		);
	});

	it('names missing benchmarks in one quiet note without terminal commands', () => {
		expect(missingBenchmarksNote([])).toBeNull();
		expect(missingBenchmarksNote(['VT'])).toBe('VT will show once its prices are fetched.');
		expect(missingBenchmarksNote(['VT', 'VOO'])).toBe(
			'VT and VOO will show once their prices are fetched.'
		);
		expect(missingBenchmarksNote(['VT', 'VOO', 'ACWI'])).toBe(
			'VT, VOO and ACWI will show once their prices are fetched.'
		);
	});

	it('localizes performance labels and captions in Italian', () => {
		setLanguage('it');
		try {
			expect(over('ytd', '2026-01-01', '2026-09-30')).toBe('quest’anno');
			expect(over('6m', '2026-04-01', '2026-09-30')).toBe('negli ultimi 6 mesi');
			expect(over('2025', '2025-01-01', '2025-12-31')).toBe('nel 2025');
			expect(over('2025', '2025-07-01', '2025-12-31')).toBe('dal 1 Lug 2025 al 31 Dic 2025');
			expect(over('1y', '2026-07-05', '2026-09-30', '2026-08-31')).toBe('dal 31 Ago 2026');
			expect(twrSinceNote('2026-07-05', '2026-08-31')).toBe(
				'Il periodo inizia il 5 Lug 2026; prima del 31 Ago 2026 non risultavano capitali investiti rilevanti.'
			);
			expect(mwrPer({ mwr_a_year: true })).toBe('annuo');
			expect(compared('10.00', [vt])).toBe('VT +12.3% nello stesso periodo');
			expect(instead([vt, voo, { symbol: 'ACWI', return: '1' }])).toBe(
				' Le linee VT, VOO e ACWI mostrano quanto varrebbe lo stesso capitale investito in ciascun indice negli stessi giorni.'
			);
			expect(missingBenchmarksNote([])).toBeNull();
			expect(missingBenchmarksNote(['VT'])).toBe(
				'VT apparirà non appena i suoi prezzi verranno scaricati.'
			);
			expect(missingBenchmarksNote(['VT', 'VOO'])).toBe(
				'VT e VOO appariranno non appena i loro prezzi verranno scaricati.'
			);
			expect(missingBenchmarksNote(['VT', 'VOO', 'ACWI'])).toBe(
				'VT, VOO e ACWI appariranno non appena i loro prezzi verranno scaricati.'
			);
		} finally {
			setLanguage('en');
		}
	});
});

describe('view resolution', () => {
	it('resolves missing, holdings, legacy performance, and unknown views to holdings', () => {
		expect(resolveView(null)).toBe('holdings');
		expect(resolveView('holdings')).toBe('holdings');
		expect(resolveView('performance')).toBe('holdings');
		expect(resolveView('unknown')).toBe('holdings');
	});

	it('resolves payouts and legacy income to payouts', () => {
		expect(resolveView('payouts')).toBe('payouts');
		expect(resolveView('income')).toBe('payouts');
	});
});

describe('single-axis TWR % and Absolute plots and hero metrics', () => {
	const frame = {
		width: 600,
		height: 264,
		top: 12,
		right: 12,
		bottom: 26,
		left: 56
	};

	const richSeries: InvestedDay[] = [
		{
			day: '2026-01-01',
			value: '10000.00',
			invested: '10000.00',
			benchmarks: ['10000.00'],
			twr: '0.00',
			benchmark_returns: ['0.00']
		},
		{
			day: '2026-06-01',
			value: '12500.00',
			invested: '11000.00',
			benchmarks: ['18500.00'],
			twr: '14.50',
			benchmark_returns: ['5.00']
		},
		{
			day: '2026-09-30',
			value: '15000.00',
			invested: '12000.00',
			benchmarks: ['22000.00'],
			twr: '25.00',
			benchmark_returns: ['10.00']
		}
	];

	it('twrPlot scales a single % Y-axis independently of currency and closes twrArea to 0%', () => {
		const drawn = twrPlot(richSeries, frame)!;
		expect(drawn).not.toBeNull();
		expect(drawn.hasReturns).toBe(true);
		expect(drawn.returnLow).toBe(0);
		expect(drawn.returnHigh).toBeGreaterThanOrEqual(25);
		expect(drawn.zeroReturnY).toBeNull();
		expect(drawn.twr).toMatch(/^M.*L.*L/);
		const zeroY = Math.round(drawn.yReturn(0) * 10) / 10;
		expect(drawn.twrArea).toMatch(new RegExp(`^M.*L.*L.*,${zeroY}L.*,${zeroY}Z$`));
		expect(drawn.benchmarkReturns).toHaveLength(1);
		expect(drawn.benchmarkReturns[0]).toMatch(/^M.*L.*L/);
		expect(drawn.xTicks.length).toBeGreaterThanOrEqual(2);
	});

	it('twrPlot skips leading null return points for both line and area', () => {
		const series: InvestedDay[] = [
			{
				day: '2026-08-30',
				value: '0.00',
				invested: '0.00',
				benchmarks: ['0.00'],
				twr: null,
				benchmark_returns: [null]
			},
			{
				day: '2026-09-09',
				value: '0.00',
				invested: '0.00',
				benchmarks: ['0.00'],
				twr: '0.00',
				benchmark_returns: ['0.00']
			},
			{
				day: '2026-09-30',
				value: '1050.00',
				invested: '1000.00',
				benchmarks: ['1120.00'],
				twr: '5.00',
				benchmark_returns: ['12.00']
			}
		];
		const drawn = twrPlot(series, frame)!;
		expect(drawn.twrYs[0]).toBeNull();
		expect(drawn.twrYs[1]).not.toBeNull();
		expect(drawn.benchmarkReturnYs[0][0]).toBeNull();
		expect(drawn.benchmarkReturnYs[0][1]).not.toBeNull();
		const secondX = Math.round(drawn.xs[1] * 10) / 10;
		expect(drawn.twr.startsWith(`M${secondX},`)).toBe(true);
		expect(drawn.twrArea.startsWith(`M${secondX},`)).toBe(true);
		expect(drawn.benchmarkReturns[0].startsWith(`M${secondX},`)).toBe(true);
	});

	it('twrPlot computes zeroReturnY when returns cross from negative to positive', () => {
		const series: InvestedDay[] = [
			{
				day: '2026-09-01',
				value: '1000.00',
				invested: '1000.00',
				benchmarks: [],
				twr: '0.00',
				benchmark_returns: []
			},
			{
				day: '2026-09-10',
				value: '950.00',
				invested: '1000.00',
				benchmarks: [],
				twr: '-5.00',
				benchmark_returns: []
			},
			{
				day: '2026-09-20',
				value: '1080.00',
				invested: '1000.00',
				benchmarks: [],
				twr: '8.00',
				benchmark_returns: []
			}
		];
		const drawn = twrPlot(series, frame)!;
		expect(drawn.returnLow).toBeLessThan(0);
		expect(drawn.returnHigh).toBeGreaterThan(0);
		expect(drawn.zeroReturnY).toBe(drawn.yReturn(0));
		expect(drawn.returnTicks).toContain(0);
	});

	it('twrPlot handles flat 0% returns, all-null returns, and short/narrow frames safely', () => {
		const flat: InvestedDay[] = [
			{
				day: '2026-09-01',
				value: '5000.00',
				invested: '5000.00',
				benchmarks: [],
				twr: '0.00',
				benchmark_returns: []
			},
			{
				day: '2026-09-30',
				value: '5000.00',
				invested: '5000.00',
				benchmarks: [],
				twr: '0.00',
				benchmark_returns: []
			}
		];
		const drawnFlat = twrPlot(flat, frame)!;
		expect(drawnFlat.returnTicks).toEqual([-1, 0, 1]);
		expect(drawnFlat.zeroReturnY).toBe(drawnFlat.yReturn(0));

		const noTwr = flat.map((pt) => ({ ...pt, twr: null }));
		const drawnNoTwr = twrPlot(noTwr, frame)!;
		expect(drawnNoTwr.hasReturns).toBe(false);
		expect(drawnNoTwr.twr).toBe('');
		expect(drawnNoTwr.twrArea).toBe('');
		expect(drawnNoTwr.zeroReturnY).toBeNull();

		expect(twrPlot(flat.slice(0, 1), frame)).toBeNull();
		expect(twrPlot(flat, { ...frame, width: 60 })).toBeNull();
	});

	it('absolutePlot scales value and invested on a single currency Y-axis ignoring benchmarks', () => {
		const drawn = absolutePlot(richSeries, frame)!;
		expect(drawn).not.toBeNull();
		expect(drawn.valueLow).toBeLessThanOrEqual(10000);
		// Ignores the 22000 benchmark value when scaling Absolute mode.
		expect(drawn.valueHigh).toBeGreaterThanOrEqual(15000);
		expect(drawn.valueHigh).toBeLessThan(20000);
		expect(drawn.zeroValueY).toBeNull();
		expect(drawn.value).toMatch(/^M.*L.*L/);
		expect(drawn.invested).toMatch(/^M.*L.*L/);
		expect(drawn.area).toMatch(/^M.*Z$/);
		expect(drawn.xTicks.length).toBeGreaterThanOrEqual(2);
	});

	it('absolutePlot computes zeroValueY when values cross zero and handles flat/degenerate inputs', () => {
		const negativeToPositive: InvestedDay[] = [
			{
				day: '2026-09-01',
				value: '-500.00',
				invested: '0.00',
				benchmarks: [],
				twr: null,
				benchmark_returns: []
			},
			{
				day: '2026-09-30',
				value: '1500.00',
				invested: '1000.00',
				benchmarks: [],
				twr: null,
				benchmark_returns: []
			}
		];
		const crossed = absolutePlot(negativeToPositive, frame)!;
		expect(crossed.valueLow).toBeLessThan(0);
		expect(crossed.valueHigh).toBeGreaterThan(0);
		expect(crossed.zeroValueY).toBe(crossed.yValue(0));

		const flat: InvestedDay[] = [
			{
				day: '2026-09-01',
				value: '5000.00',
				invested: '5000.00',
				benchmarks: [],
				twr: '0.00',
				benchmark_returns: []
			},
			{
				day: '2026-09-30',
				value: '5000.00',
				invested: '5000.00',
				benchmarks: [],
				twr: '0.00',
				benchmark_returns: []
			}
		];
		const drawnFlat = absolutePlot(flat, frame)!;
		expect(Number.isFinite(drawnFlat.yValue(5000))).toBe(true);
		expect(absolutePlot(flat.slice(0, 1), frame)).toBeNull();
		expect(absolutePlot(flat, { ...frame, width: 60 })).toBeNull();
	});

	it('formats ticks with currency symbols and exact percentage signs', () => {
		try {
			expect(niceTicks(0, 17550, 4)).toEqual([0, 5000, 10000, 15000, 20000]);
			expect(niceTicks(-4.2, 12.8, 4)).toEqual([-5, 0, 5, 10, 15]);
			expect(formatCurrencyTick(15000, 'USD')).toBe('$15k');
			expect(formatCurrencyTick(20000, 'EUR')).toBe('€20k');
			expect(formatCurrencyTick(-5000, 'GBP')).toBe('−£5k');
			expect(formatCurrencyTick(15000, 'JPY')).toBe('¥15k');
			expect(formatCurrencyTick(15000, 'CHF')).toBe('15k');
			setCurrencyDisplay('code');
			expect(formatCurrencyTick(15000, 'USD')).toBe('15k');
			expect(formatCurrencyTick(15000, 'JPY')).toBe('15k');
			expect(formatReturnTick(0)).toBe('0%');
			expect(formatReturnTick(5)).toBe('+5%');
			expect(formatReturnTick(-2.5)).toBe('−2.5%');
		} finally {
			setCurrencyDisplay('symbol');
		}
	});

	it('computes exact cumulative gain, net flows to date, and benchmark deltas', () => {
		expect(cumulativeGain({ value: '15070.00', invested: '15000.00' })).toBe('70.00');
		expect(cumulativeGain({ value: '9500.25', invested: '10000.00' })).toBe('-499.75');
		expect(netFlowsToDate({ invested: '17500.00' }, '12500.00')).toBe('5000.00');
		expect(netFlowsToDate({ invested: '8000.00' }, '10000.00')).toBe('-2000.00');
		expect(benchmarkDelta('12.50', '10.00')).toBe('2.50');
		expect(benchmarkDelta('8.00', '10.25')).toBe('-2.25');
		expect(benchmarkDelta(null, '10.00')).toBeNull();
		expect(benchmarkDelta('10.00', null)).toBeNull();
	});

	it('handles keyboard scrubbing navigation cleanly', () => {
		expect(resolvePointIndex('ArrowLeft', null, 5)).toBe(4);
		expect(resolvePointIndex('ArrowLeft', 2, 5)).toBe(1);
		expect(resolvePointIndex('ArrowLeft', 0, 5)).toBe(0);
		expect(resolvePointIndex('ArrowRight', null, 5)).toBe(0);
		expect(resolvePointIndex('ArrowRight', 2, 5)).toBe(3);
		expect(resolvePointIndex('ArrowRight', 4, 5)).toBe(4);
		expect(resolvePointIndex('Home', 3, 5)).toBe(0);
		expect(resolvePointIndex('End', 1, 5)).toBe(4);
		expect(resolvePointIndex('Escape', 2, 5)).toBeNull();
		expect(resolvePointIndex('Enter', 2, 5)).toBeUndefined();
		expect(resolvePointIndex('ArrowLeft', null, 0)).toBeUndefined();
	});

	it('wires PerformanceHero with TWR % / Absolute / Attribution modes, AccountsPicker, and fixed layout boxes', () => {
		const heroSource = readFileSync(new URL('./PerformanceHero.svelte', import.meta.url), 'utf8');
		const investmentsPageSource = readFileSync(
			new URL('../../routes/investments/+page.svelte', import.meta.url),
			'utf8'
		);
		const pickerSource = readFileSync(new URL('./BaselinePicker.svelte', import.meta.url), 'utf8');
		const accountsPickerSource = readFileSync(
			new URL('./AccountsPicker.svelte', import.meta.url),
			'utf8'
		);
		const perfChartSource = readFileSync(
			new URL('../charts/PerformanceChart.svelte', import.meta.url),
			'utf8'
		);

		expect(heroSource).toContain("t('investments.chartModeTwr')");
		expect(heroSource).toContain("t('investments.chartModeAbsolute')");
		expect(heroSource).toContain("t('investments.chartModeAttribution')");
		expect(heroSource).toContain('<AccountsPicker');
		expect(heroSource).toContain('<RangePicker');
		expect(investmentsPageSource).toContain('<RangePicker');
		expect(investmentsPageSource).toContain('splitOfferedRanges(ranges)');
		expect(investmentsPageSource).toContain(
			'returns.rangeYears(perfHistoryFirst, perfHistoryLast)'
		);
		expect(investmentsPageSource).toContain('years={perfYears}');
		expect(heroSource).toContain('<PerformanceChart');
		expect(heroSource).toContain('<SeriesLegend');
		expect(heroSource).toContain("t('investments.perfByHolding')");
		expect(heroSource).toContain("t('investments.perfByAccount')");
		expect(heroSource).toContain("t('investments.perfTopButton'");
		expect(heroSource).toContain('twrPlot(series, frame)');
		expect(heroSource).toContain('absolutePlot(series, frame)');
		expect(heroSource).not.toContain('dualPlot');
		expect(heroSource).toContain('right: 64');
		expect(heroSource).toContain('left: 12');
		expect(heroSource).toContain('x={width - 8}');
		expect(heroSource).toContain('attributionOverlayColors(baselines, attrColors)');
		expect(heroSource).toContain('money(active.value, 0)');
		expect(heroSource).toContain('signed(cumulativeGain(active), 0)');
		expect(heroSource).toContain('({mwrPer(totals)})');
		expect(heroSource).not.toContain('title={mwrPer(totals)}');
		expect(heroSource).toContain('transition-opacity motion-reduce:transition-none');
		expect(heroSource).toContain("disabled={mode === 'absolute'}");
		expect(heroSource).toContain('data-saved-benchmarks-notice');
		expect(heroSource).toContain("t('investments.switchToTwr')");
		expect(heroSource).toContain("t('investments.switchToAbsolute')");
		expect(heroSource).toContain('data-chart-readout');
		expect(heroSource).toContain('<HeroHeader');
		expect(heroSource).toContain("t('investments.twrInfoAria')");
		expect(heroSource).toContain('data-hero-toolbar');
		expect(heroSource).toContain('data-chart-box');
		expect(heroSource).toContain('data-legend-box');
		expect(heroSource).toContain('{#if hasToolbarContent}');
		expect(heroSource).not.toContain('sm:h-16');
		expect(heroSource).not.toContain('bg-sunken/25');
		expect(heroSource).toContain('mt-3 border-t border-line px-5 py-3');
		// TWR explanation prose lives in the (i) popover, not in the TWR footer.
		const legendBox = heroSource.slice(heroSource.indexOf('data-legend-box'));
		expect(legendBox).not.toContain('twrChartNote');
		expect(legendBox).not.toContain('benchmarkPriceNote');
		expect(heroSource).toContain("t('investments.portfolioValueLegend')");
		expect(heroSource).toContain("t('investments.netInvestedLegend')");
		expect(pickerSource).toContain('if (disabled && open) open = false;');
		expect(pickerSource).toContain('baselines.rebalanceNote');
		expect(accountsPickerSource).toContain(
			"aria-checked={state === 'mixed' ? 'mixed' : state === 'checked'}"
		);
		expect(accountsPickerSource).toContain("t('investments.perfAccountOnly')");
		expect(accountsPickerSource).toContain('min-h-11 min-w-11');
		expect(pickerSource).toContain('min-h-11 min-w-11');
		expect(perfChartSource).toContain("t('investments.viewPerformance')");
		expect(perfChartSource).not.toContain("t('overview.viewPerformance')");
		expect(perfChartSource).toContain('<LineChart');
		expect(perfChartSource).not.toContain('stackDiverging');
		expect(perfChartSource).toContain('stroke-panel stroke-[5]');
		expect(perfChartSource).toContain('stroke-ink stroke-[2.5]');
		expect(perfChartSource).toContain('<Rule y={0}');
		expect(perfChartSource).toContain('y0={() => 0}');
		expect(perfChartSource).toContain('strokeWidth={14}');
		expect(perfChartSource).toContain('data-chart-slice={s.key}');
		expect(perfChartSource).toContain('resolvePointIndex(event.key, scrubbedIndex, days.length)');
		expect(perfChartSource).toContain('padding={{ left: 28, right: 64, bottom: 24, top: 8 }}');
		expect(perfChartSource).toContain('dx: 56');
	});

	it('renders PerformanceHero with unified HeroHeader, TWR info trigger, and clean TWR footer across edge states', () => {
		const baseReport: PortfolioPerformanceReport = {
			currency: 'CHF',
			range: 'ytd',
			first: '2026-01-01',
			base: '2025-12-31',
			last: '2026-09-30',
			through: '2026-09-30',
			history_first: '2026-01-01',
			history_last: '2026-09-30',
			totals: {
				start: '10000.00',
				end: '15000.00',
				net_flows: '2000.00',
				gain: '3000.00',
				twr: '25.00',
				mwr: '28.50',
				mwr_a_year: false,
				twr_since: null
			},
			series: richSeries,
			values: ['0.00', '1500.00', '3000.00'],
			returns: ['0.00', '14.50', '25.00'],
			accounts: [
				{
					key: 'Lukas:IBKR',
					owner: 'Lukas',
					name: 'IBKR',
					kind: 'investment',
					accounts: ['IBKR USD'],
					default_included: true,
					included: true
				}
			],
			by_holding: [],
			by_account: [],
			baselines: [],
			available_baselines: [],
			missing_baselines: [],
			notes: []
		};

		const commonProps = {
			range: 'ytd' as const,
			ranges: [{ value: 'ytd', label: 'YTD' }],
			selectedRange: 'ytd',
			mode: 'twr' as const,
			onmode: () => {},
			by: 'holding' as const,
			onby: () => {},
			top: 6,
			ontop: () => {},
			onaccounts: () => {},
			compareSelected: [],
			owner: null,
			peopleCount: 1,
			onrange: () => {},
			oncompare: () => {}
		};

		const normal = render(PerformanceHero, {
			props: { ...commonProps, report: baseReport }
		}).body;
		expect(normal).toContain('data-hero-header');
		expect(normal).toContain('15’000');
		expect(normal).toContain('+3’000');
		expect(normal).toContain('+25.0%');
		expect(normal).toContain('Time-weighted return, this year');
		expect(normal).toContain('About time-weighted return and benchmarks');
		expect(normal).toContain('aria-label="Market price freshness"');
		expect(normal).not.toContain('aria-label="Refresh market prices"');

		// Writable mode renders hero RefreshCw icon beside As of, spinning cleanly when refreshingPrices is true.
		const writableRefreshing = render(PerformanceHero, {
			props: {
				...commonProps,
				report: baseReport,
				canFetchPrices: true,
				refreshingPrices: true,
				priceSettingsHref: '/app/settings/system'
			}
		}).body;
		expect(writableRefreshing).toContain('aria-label="Market price freshness"');
		expect(writableRefreshing).toContain('aria-label="Refreshing market prices…"');
		expect(writableRefreshing).toContain('aria-busy="true"');
		expect(writableRefreshing).toContain('animate-spin motion-reduce:animate-none');
		expect(writableRefreshing.match(/aria-live="polite"/g)).toHaveLength(1);
		// Single aria-live="polite" region across all three chart modes (no HeroHeader live conflict).
		expect(normal.match(/aria-live="polite"/g)).toHaveLength(1);
		const absolute = render(PerformanceHero, {
			props: { ...commonProps, mode: 'absolute', report: baseReport }
		}).body;
		expect(absolute.match(/aria-live="polite"/g)).toHaveLength(1);
		const attribution = render(PerformanceHero, {
			props: { ...commonProps, mode: 'attribution', report: baseReport }
		}).body;
		expect(attribution.match(/aria-live="polite"/g)).toHaveLength(1);
		// Footer contains legend swatch without dense TWR explanation prose.
		expect(normal).not.toContain('independently of deposits and withdrawals');

		// Null totals renders a quiet dash rather than "Not known: the history is shorter".
		const empty = render(PerformanceHero, {
			props: { ...commonProps, report: { ...baseReport, totals: null, series: [] } }
		}).body;
		expect(empty).not.toContain('history is shorter');
		expect(empty).not.toContain('About time-weighted return and benchmarks');

		// Nothing invested renders investments.notInvested.
		const notInvested = render(PerformanceHero, {
			props: {
				...commonProps,
				report: {
					...baseReport,
					totals: { ...baseReport.totals!, twr: null, gain: '0.00' }
				}
			}
		}).body;
		expect(notInvested).toContain('Not known: nothing was invested');

		// Opposing signs between gain and TWR % are colored independently.
		const opposing = render(PerformanceHero, {
			props: {
				...commonProps,
				report: {
					...baseReport,
					totals: { ...baseReport.totals!, gain: '-500.00', twr: '4.20' }
				}
			}
		}).body;
		expect(opposing).toContain('text-loss');
		expect(opposing).toContain('−500');
		expect(opposing).toContain('bg-gain-soft text-gain');
		expect(opposing).toContain('+4.2%');

		// Past calendar year highlights in the Year selector; out-of-history year stays unhighlighted alongside the empty-period All CTA.
		const pastYear = render(PerformanceHero, {
			props: {
				...commonProps,
				range: '2023',
				ranges: [
					{ value: 'ytd', label: 'YTD' },
					{ value: 'all', label: 'All' }
				],
				years: ['2025', '2024', '2023'],
				selectedRange: '2023',
				report: baseReport
			}
		}).body;
		expect(pastYear).toContain('aria-label="Calendar year: 2023"');
		expect(pastYear).toContain('border-brand/40 bg-brand-soft font-medium text-ink');

		const beforeBroker = render(PerformanceHero, {
			props: {
				...commonProps,
				range: '2020',
				ranges: [
					{ value: 'ytd', label: 'YTD' },
					{ value: 'all', label: 'All' }
				],
				years: ['2025', '2024'],
				selectedRange: '',
				report: { ...baseReport, totals: null, series: [] }
			}
		}).body;
		expect(beforeBroker).toContain('Nothing to show for this period');
		expect(beforeBroker).toContain('aria-label="Calendar year"');
		expect(beforeBroker).not.toContain('border-brand/40 bg-brand-soft');
	});

	it('renders PerformancePending hero skeleton matching HeroHeader and PerformanceChart keyboard scrubber', () => {
		const skeleton = render(PerformancePending, { props: { kind: 'hero' } }).body;
		expect(skeleton).toContain('sm:h-[7.75rem]');
		expect(skeleton).toContain('[grid-area:title]');
		expect(skeleton).toContain('[grid-area:figure]');
		expect(skeleton).toContain('[grid-area:when]');
		expect(skeleton).not.toContain('grid-cols-3');

		const chartHtml = render(PerformanceChart, {
			props: {
				series: {
					currency: 'CHF',
					first: '2026-01-01',
					total: ['0.00', '150.00', '300.00'],
					arrived: {},
					parts: [{ name: 'a', values: ['0.00', '150.00', '300.00'], arrived: {} }],
					notes: []
				},
				colors: new Map([['a', 'var(--data-1)']]),
				currency: 'CHF',
				label: 'Portfolio attribution'
			}
		}).body;
		expect(chartHtml).toContain('role="slider"');
		expect(chartHtml).toContain('aria-valuemin="0"');
		expect(chartHtml).toContain('aria-valuemax="2"');
		expect(chartHtml).toContain('aria-label="Portfolio attribution"');
		expect(chartHtml.match(/aria-live="polite"/g)).toHaveLength(1);
	});

	it('enforces focus-visible rings, motion hygiene, and mobile touch targets in AccountsPicker and BaselinePicker', () => {
		const accountsSource = readFileSync(
			new URL('./AccountsPicker.svelte', import.meta.url),
			'utf8'
		);
		const baselineSource = readFileSync(
			new URL('./BaselinePicker.svelte', import.meta.url),
			'utf8'
		);

		// AccountsPicker: Trigger, expand chevron, parent checkbox, parent Only, sub checkbox, sub Only, Default, All = 8 focusable buttons.
		expect(
			accountsSource.match(
				/focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus/g
			)?.length
		).toBe(8);
		expect(accountsSource.match(/motion-reduce:transition-none/g)?.length).toBeGreaterThanOrEqual(
			10
		);
		expect(accountsSource).toContain('min-h-11 min-w-11');

		// BaselinePicker: Trigger, checkbox, Only, Clear = 4 focusable buttons.
		expect(
			baselineSource.match(
				/focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus/g
			)?.length
		).toBe(4);
		expect(baselineSource.match(/motion-reduce:transition-none/g)?.length).toBeGreaterThanOrEqual(
			6
		);
		expect(baselineSource).toContain('min-h-11 min-w-11');

		const accountsHtml = render(AccountsPicker, {
			props: {
				choices: [
					{
						key: 'Lukas:IBKR',
						owner: 'Lukas',
						name: 'IBKR',
						kind: 'investment',
						accounts: ['IBKR CHF', 'IBKR USD'],
						default_included: true,
						included: true
					}
				],
				multiplePeople: false,
				onchange: () => {}
			}
		}).body;
		expect(accountsHtml).toContain(
			'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus'
		);
		expect(accountsHtml).toContain('motion-reduce:transition-none');

		const baselineHtml = render(BaselinePicker, {
			props: {
				options: [
					{
						key: 'VT',
						kind: 'custom',
						symbols: ['VT']
					}
				],
				selected: [],
				onchange: () => {}
			}
		}).body;
		expect(baselineHtml).toContain(
			'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus'
		);
		expect(baselineHtml).toContain('motion-reduce:transition-none');
	});
});
