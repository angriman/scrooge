import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashFlowPeriod, OfferedRange } from '#lib/types.js';
import OverTimeReadout from './OverTimeReadout.svelte';
import { GROUPS, OTHERS, PAID_BACK, partColors } from './names.js';
import {
	canFocusPeriod,
	customSubRangeLabel,
	incomeKey,
	MAX_BREAKDOWN_ROWS,
	overTimeBreakdown,
	overTimeDetail,
	overTimeKeys,
	overTimePeriodStatus,
	overTimeRateOpacity,
	overTimeScale,
	overTimeSegmentOpacity,
	periodContextLabel,
	periodDateBounds,
	periodFocusQuery,
	RATE_KEY,
	resolveCustomReturnTarget,
	spendingKey
} from './overTime.js';

const FRAME = { top: 12, bottom: 22, height: 240 };

function makePeriod(overrides: Partial<CashFlowPeriod> = {}): CashFlowPeriod {
	return {
		name: '2026-06',
		first: '2026-06-01',
		last: '2026-06-30',
		income: '5000.30',
		spent: '2100.10', // e.g. 2200.10 gross minus 100.00 Paid back
		saved: '2900.20',
		rate: '58.00',
		from_work: '90.00',
		work: '4500.00',
		rate_salary: '64.45',
		rate_12: '52.50',
		rate_salary_12: '59.10',
		earned_by: {
			Work: '4500.00',
			Investments: '300.20',
			Other: '200.10'
		},
		spent_by: {
			Housing: '1500.05',
			Food: '500.03',
			Other: '200.02'
		},
		...overrides
	};
}

describe('overTimeKeys', () => {
	it('namespaces income, spending, and rate keys to avoid collisions', () => {
		const keys = overTimeKeys(GROUPS, ['Housing', 'Other', 'Investments', 'rate']);
		expect(new Set(keys).size).toBe(keys.length);
		expect(keys).toContain(incomeKey('Other'));
		expect(keys).toContain(spendingKey('Other'));
		expect(keys).toContain(incomeKey('Investments'));
		expect(keys).toContain(spendingKey('Investments'));
		expect(keys).toContain(spendingKey('rate'));
		expect(keys).toContain(RATE_KEY);
		expect(incomeKey('Other')).not.toBe(spendingKey('Other'));
		expect(spendingKey('rate')).not.toBe(RATE_KEY);
	});
});

describe('overTimeDetail', () => {
	const parts = ['Housing', 'Food', 'Other'];
	const period = makePeriod();

	it('passes through exact API fields (including paid_back) when unfiltered', () => {
		const detail = overTimeDetail(period, GROUPS, parts, new Set());
		expect(detail).toEqual({
			name: '2026-06',
			income: '5000.30',
			spent: '2100.10',
			saved: '2900.20',
			rate: '58.00',
			rate_salary: '64.45',
			rate_12: '52.50',
			rate_salary_12: '59.10'
		});
	});

	it('preserves exact API totals and omits rates when only Savings rate is hidden', () => {
		const detail = overTimeDetail(period, GROUPS, parts, new Set([RATE_KEY]));
		expect(detail.income).toBe('5000.30');
		expect(detail.spent).toBe('2100.10');
		expect(detail.saved).toBe('2900.20');
		expect(detail.rate).toBeNull();
		expect(detail.rate_salary).toBeNull();
		expect(detail.rate_12).toBeNull();
		expect(detail.rate_salary_12).toBeNull();
	});

	it('recalculates In, Out, Saved with exact decimal cent arithmetic when filtering bars', () => {
		// Hide spending 'Other' (200.02) and income 'Other' (200.10) — no collision
		const hidden = new Set([incomeKey('Other'), spendingKey('Other')]);
		const detail = overTimeDetail(period, GROUPS, parts, hidden);
		expect(detail.income).toBe('4800.20');
		expect(detail.spent).toBe('2000.08');
		expect(detail.saved).toBe('2800.12');
		expect(detail.rate).toBeNull();
		expect(detail.rate_salary).toBeNull();
		expect(detail.rate_12).toBeNull();
		expect(detail.rate_salary_12).toBeNull();
	});

	it('omits Out, Saved, and rates when isolating an income group', () => {
		const hidden = new Set([
			incomeKey('Investments'),
			incomeKey('Other'),
			...parts.map(spendingKey),
			RATE_KEY
		]);
		const detail = overTimeDetail(period, GROUPS, parts, hidden);
		expect(detail.income).toBe('4500.00');
		expect(detail.spent).toBeNull();
		expect(detail.saved).toBeNull();
		expect(detail.rate).toBeNull();
	});

	it('omits In, Saved, and rates when isolating a spending category', () => {
		const hidden = new Set([
			...GROUPS.map(incomeKey),
			spendingKey('Food'),
			spendingKey('Other'),
			RATE_KEY
		]);
		const detail = overTimeDetail(period, GROUPS, parts, hidden);
		expect(detail.income).toBeNull();
		expect(detail.spent).toBe('1500.05');
		expect(detail.saved).toBeNull();
		expect(detail.rate).toBeNull();
	});

	it('keeps rate metrics and omits bar totals when isolating Savings rate', () => {
		const hidden = new Set([...GROUPS.map(incomeKey), ...parts.map(spendingKey)]);
		const detail = overTimeDetail(period, GROUPS, parts, hidden);
		expect(detail.income).toBeNull();
		expect(detail.spent).toBeNull();
		expect(detail.saved).toBeNull();
		expect(detail.rate).toBe('58.00');
		expect(detail.rate_salary).toBe('64.45');
		expect(detail.rate_12).toBe('52.50');
		expect(detail.rate_salary_12).toBe('59.10');
	});

	it('gates rate_salary and rate_salary_12 when salaryMetrics is false across unfiltered and rate-isolated views', () => {
		const unfiltered = overTimeDetail(period, GROUPS, parts, new Set(), false);
		expect(unfiltered.rate).toBe('58.00');
		expect(unfiltered.rate_12).toBe('52.50');
		expect(unfiltered.rate_salary).toBeNull();
		expect(unfiltered.rate_salary_12).toBeNull();

		const rateOnly = overTimeDetail(
			period,
			GROUPS,
			parts,
			new Set([...GROUPS.map(incomeKey), ...parts.map(spendingKey)]),
			false
		);
		expect(rateOnly.rate).toBe('58.00');
		expect(rateOnly.rate_12).toBe('52.50');
		expect(rateOnly.rate_salary).toBeNull();
		expect(rateOnly.rate_salary_12).toBeNull();

		const rateHidden = overTimeDetail(period, GROUPS, parts, new Set([RATE_KEY]), false);
		expect(rateHidden.rate).toBeNull();
		expect(rateHidden.rate_12).toBeNull();
		expect(rateHidden.rate_salary).toBeNull();
		expect(rateHidden.rate_salary_12).toBeNull();
	});
});

describe('overTimeScale', () => {
	const parts = ['Housing', 'Food', 'Other'];
	const periods = [makePeriod()];

	it('splits height proportionally when both income and spending are shown', () => {
		const scale = overTimeScale(periods, GROUPS, parts, new Set(), FRAME);
		expect(scale.showHighestTick).toBe(true);
		expect(scale.showLowestTick).toBe(true);
		expect(scale.showRate).toBe(true);
		expect(scale.highest).toBeCloseTo(5000.3);
		expect(scale.lowest).toBeCloseTo(2200.1);
		expect(scale.zero).toBeGreaterThan(FRAME.top);
		expect(scale.zero).toBeLessThan(FRAME.height - FRAME.bottom);
		expect(Number.isFinite(scale.scale)).toBe(true);
	});

	it('moves zero to bottom and omits lowest tick when all spending is hidden', () => {
		const hidden = new Set([...parts.map(spendingKey), RATE_KEY]);
		const scale = overTimeScale(periods, GROUPS, parts, hidden, FRAME);
		expect(scale.showHighestTick).toBe(true);
		expect(scale.showLowestTick).toBe(false);
		expect(scale.zero).toBe(FRAME.height - FRAME.bottom);
		expect(scale.scale).toBeCloseTo((FRAME.height - FRAME.top - FRAME.bottom) / 5000.3);
	});

	it('moves zero to top and omits highest tick when all income and rate are hidden', () => {
		const hidden = new Set([
			...GROUPS.map(incomeKey),
			spendingKey('Food'),
			spendingKey('Other'),
			RATE_KEY
		]);
		const scale = overTimeScale(periods, GROUPS, parts, hidden, FRAME);
		expect(scale.showHighestTick).toBe(false);
		expect(scale.showLowestTick).toBe(true);
		expect(scale.showRate).toBe(false);
		expect(scale.zero).toBe(FRAME.top);
		expect(scale.lowest).toBeCloseTo(1500.05);
		expect(scale.scale).toBeCloseTo((FRAME.height - FRAME.top - FRAME.bottom) / 1500.05);
	});

	it('reserves rate space without dummy income tick when income is hidden but rate is shown', () => {
		const hidden = new Set(GROUPS.map(incomeKey));
		const scale = overTimeScale(periods, GROUPS, parts, hidden, FRAME);
		expect(scale.showHighestTick).toBe(false);
		expect(scale.showLowestTick).toBe(true);
		expect(scale.showRate).toBe(true);
		expect(scale.zero).toBeGreaterThan(FRAME.top);
		expect(scale.zero).toBeLessThan(FRAME.height - FRAME.bottom);
		expect(scale.scale).toBeGreaterThan(0);
	});

	it('handles rate-only isolation cleanly without NaN or bogus ticks', () => {
		const hidden = new Set([...GROUPS.map(incomeKey), ...parts.map(spendingKey)]);
		const scale = overTimeScale(periods, GROUPS, parts, hidden, FRAME);
		expect(scale.showHighestTick).toBe(false);
		expect(scale.showLowestTick).toBe(false);
		expect(scale.showRate).toBe(true);
		expect(scale.zero).toBe(FRAME.height - FRAME.bottom);
		expect(scale.scale).toBe(0);
	});

	it('handles empty periods and zero values without NaN or division by zero', () => {
		const zeroScale = overTimeScale([], GROUPS, parts, new Set(), FRAME);
		expect(Number.isFinite(zeroScale.zero)).toBe(true);
		expect(Number.isFinite(zeroScale.scale)).toBe(true);
	});
});

describe('overTimeBreakdown', () => {
	const parts = ['Food', 'Housing', 'Other', 'Travel'];

	it('computes exact amounts and 1-decimal percentage shares sorted by descending magnitude', () => {
		const period = makePeriod({
			earned_by: {
				Work: '4500.00',
				Investments: '0.00',
				Other: '500.00'
			},
			spent_by: {
				Food: '500.03',
				Housing: '1500.05',
				Other: '200.02',
				Travel: '0.00'
			}
		});

		const breakdown = overTimeBreakdown(period, GROUPS, parts, new Set());
		expect(breakdown.empty).toBe(false);
		expect(breakdown.incomeTotal).toBe('5000.30');
		expect(breakdown.spendingTotal).toBe('2100.10');
		expect(breakdown.hiddenSpendingCount).toBe(0);
		expect(breakdown.paidBack).toBeNull();

		expect(breakdown.income).toEqual([
			{ key: incomeKey('Work'), name: 'Work', amount: '4500.00', share: '90.0' },
			{ key: incomeKey('Other'), name: 'Other', amount: '500.00', share: '10.0' }
		]);
		expect(breakdown.spending).toEqual([
			{ key: spendingKey('Housing'), name: 'Housing', amount: '1500.05', share: '68.2' },
			{ key: spendingKey('Food'), name: 'Food', amount: '500.03', share: '22.7' },
			{ key: spendingKey('Other'), name: 'Other', amount: '200.02', share: '9.1' }
		]);
	});

	it('recalculates visible totals and shares dynamically when categories are hidden or isolated', () => {
		const period = makePeriod();
		const hidden = new Set([incomeKey('Work'), spendingKey('Housing')]);

		const breakdown = overTimeBreakdown(period, GROUPS, ['Housing', 'Food', 'Other'], hidden);
		expect(breakdown.incomeTotal).toBe('500.30');
		expect(breakdown.income).toEqual([
			{ key: incomeKey('Investments'), name: 'Investments', amount: '300.20', share: '60.0' },
			{ key: incomeKey('Other'), name: 'Other', amount: '200.10', share: '40.0' }
		]);
		expect(breakdown.spendingTotal).toBe('700.05');
		expect(breakdown.spending).toEqual([
			{ key: spendingKey('Food'), name: 'Food', amount: '500.03', share: '71.4' },
			{ key: spendingKey('Other'), name: 'Other', amount: '200.02', share: '28.6' }
		]);
	});

	it('computes spending shares over gross positive total and surfaces Paid back only when unfiltered', () => {
		const period = makePeriod({
			spent: '1700.00', // 2000.00 gross minus 300.00 Paid back
			spent_by: {
				Housing: '1500.00',
				Food: '500.00',
				[PAID_BACK]: '-300.00'
			}
		});

		const unfiltered = overTimeBreakdown(period, GROUPS, ['Housing', 'Food'], new Set());
		expect(unfiltered.spendingTotal).toBe('1700.00');
		expect(unfiltered.paidBack).toBe('-300.00');
		expect(unfiltered.spending).toEqual([
			{ key: spendingKey('Housing'), name: 'Housing', amount: '1500.00', share: '75.0' },
			{ key: spendingKey('Food'), name: 'Food', amount: '500.00', share: '25.0' }
		]);

		const filtered = overTimeBreakdown(
			period,
			GROUPS,
			['Housing', 'Food'],
			new Set([spendingKey('Food')])
		);
		expect(filtered.spendingTotal).toBe('1500.00');
		expect(filtered.paidBack).toBeNull();
		expect(filtered.spending).toEqual([
			{ key: spendingKey('Housing'), name: 'Housing', amount: '1500.00', share: '100.0' }
		]);
	});

	it('keeps negative refunds and losses with null share while positive shares sum over positive total', () => {
		const period = makePeriod({
			income: '3800.00',
			spent: '900.00',
			earned_by: {
				Work: '4000.00',
				Investments: '-200.00',
				Other: '0.00'
			},
			spent_by: {
				Housing: '800.00',
				Food: '200.00',
				Other: '-100.00'
			}
		});

		const breakdown = overTimeBreakdown(period, GROUPS, ['Housing', 'Food', 'Other'], new Set());
		expect(breakdown.income).toEqual([
			{ key: incomeKey('Work'), name: 'Work', amount: '4000.00', share: '100.0' },
			{ key: incomeKey('Investments'), name: 'Investments', amount: '-200.00', share: null }
		]);
		expect(breakdown.spending).toEqual([
			{ key: spendingKey('Housing'), name: 'Housing', amount: '800.00', share: '80.0' },
			{ key: spendingKey('Food'), name: 'Food', amount: '200.00', share: '20.0' },
			{ key: spendingKey('Other'), name: 'Other', amount: '-100.00', share: null }
		]);
	});

	it('marks all-zero periods as empty without NaN shares', () => {
		const emptyPeriod = makePeriod({
			income: '0.00',
			spent: '0.00',
			saved: '0.00',
			rate: null,
			earned_by: { Work: '0.00', Investments: '0.00', Other: '0.00' },
			spent_by: { Housing: '0.00', Food: '0.00' }
		});

		const breakdown = overTimeBreakdown(emptyPeriod, GROUPS, ['Housing', 'Food'], new Set());
		expect(breakdown.empty).toBe(true);
		expect(breakdown.income).toEqual([]);
		expect(breakdown.spending).toEqual([]);
		expect(breakdown.paidBack).toBeNull();
	});

	it('caps spending rows at MAX_BREAKDOWN_ROWS while retaining an active lower-ranked category', () => {
		const manyParts = Array.from({ length: 10 }, (_, idx) => `Cat ${idx + 1}`);
		const spentBy: Record<string, string> = {};
		manyParts.forEach((name, idx) => {
			spentBy[name] = `${(10 - idx) * 100}.00`;
		});
		const period = makePeriod({ spent_by: spentBy });

		const defaultCapped = overTimeBreakdown(period, GROUPS, manyParts, new Set());
		expect(defaultCapped.spending).toHaveLength(MAX_BREAKDOWN_ROWS);
		expect(defaultCapped.hiddenSpendingCount).toBe(10 - MAX_BREAKDOWN_ROWS);
		expect(defaultCapped.spending.map((r) => r.name)).not.toContain('Cat 10');

		const withActive = overTimeBreakdown(
			period,
			GROUPS,
			manyParts,
			new Set(),
			spendingKey('Cat 10')
		);
		expect(withActive.spending).toHaveLength(MAX_BREAKDOWN_ROWS);
		expect(withActive.hiddenSpendingCount).toBe(10 - MAX_BREAKDOWN_ROWS);
		expect(withActive.spending.map((r) => r.name)).toContain('Cat 10');
	});
});

describe('overTimeSegmentOpacity and overTimeRateOpacity', () => {
	const work = incomeKey('Work');
	const housing = spendingKey('Housing');

	it('handles idle, column-hovered, series-highlighted, and combined segment opacities', () => {
		// Idle
		expect(overTimeSegmentOpacity(work, 0, null, null, 1)).toBe(1);
		expect(overTimeSegmentOpacity(housing, 0, null, null, 0.85)).toBe(0.85);

		// Column hovered only
		expect(overTimeSegmentOpacity(work, 1, 1, null, 1)).toBe(1);
		expect(overTimeSegmentOpacity(work, 0, 1, null, 1)).toBeCloseTo(0.45);
		expect(overTimeSegmentOpacity(housing, 0, 1, null, 0.85)).toBeCloseTo(0.85 * 0.45);

		// Series highlighted across all periods (e.g. legend hover / pin without active column)
		expect(overTimeSegmentOpacity(housing, 0, null, housing, 0.85)).toBe(1);
		expect(overTimeSegmentOpacity(work, 0, null, housing, 1)).toBe(0.2);

		// Both active column and active series
		expect(overTimeSegmentOpacity(housing, 2, 2, housing, 0.85)).toBe(1);
		expect(overTimeSegmentOpacity(housing, 1, 2, housing, 0.85)).toBe(0.78);
		expect(overTimeSegmentOpacity(work, 2, 2, housing, 1)).toBe(0.28);
		expect(overTimeSegmentOpacity(work, 1, 2, housing, 1)).toBe(0.15);

		// Savings rate active dims all bar segments
		expect(overTimeSegmentOpacity(work, 0, null, RATE_KEY, 1)).toBe(0.2);
		expect(overTimeSegmentOpacity(work, 2, 2, RATE_KEY, 1)).toBe(0.28);
	});

	it('keeps rate line bright when idle or active and dims it when another series is highlighted', () => {
		expect(overTimeRateOpacity(null, null)).toBe(1);
		expect(overTimeRateOpacity(2, null)).toBe(1);
		expect(overTimeRateOpacity(null, RATE_KEY)).toBe(1);
		expect(overTimeRateOpacity(2, RATE_KEY)).toBe(1);
		expect(overTimeRateOpacity(null, housing)).toBe(0.25);
		expect(overTimeRateOpacity(2, work)).toBe(0.25);
	});
});

describe('OverTime component wiring contracts', () => {
	it('wires interactive pinned readout, keeps hover preview non-blocking, passes salaryMetrics, and preserves interactions', () => {
		const source = readFileSync(new URL('./OverTime.svelte', import.meta.url), 'utf8');
		expect(source).toContain('salaryMetrics = true');
		expect(source).toContain('overTimeDetail(period, GROUPS, parts, hidden, salaryMetrics)');
		expect(source).toContain('OverTimeReadout');
		expect(source).toContain('highlighted={resolvedSeries}');
		expect(source).toContain('pinned={pinnedSeries !== null}');
		expect(source).toContain('onhover={(key) => (legendHovered = key)}');
		expect(source).toContain('data-chart-readout');
		expect(source).toContain('data-pinned={isPinned');
		expect(source).toContain('pointer-events-auto');
		expect(source).toContain('pointer-events-none');
		expect(source).toContain('flex max-h-[min(28rem,70dvh)] flex-col overflow-hidden');
		expect(source).toContain('min-w-52');
		const readoutSource = readFileSync(
			new URL('./OverTimeReadout.svelte', import.meta.url),
			'utf8'
		);
		expect(readoutSource).toContain('min-h-0 flex-1 overflow-y-auto overscroll-contain');
		expect(source).toContain('sm:min-w-64');
		expect(source).toContain('sm:max-w-80');
		expect(source).toContain('px-3 py-2.5');
		expect(source).toContain('data-chart-slice={key}');
		expect(source).toContain('height={PLOT + BOTTOM}');
		expect(source).toContain('aria-expanded={isColumnPinned}');
		expect(source).toContain('placeHoverReadout');
		expect(source).toContain('canHighlightSlices');
		expect(source).toContain('resolveActiveSlice');
		expect(source).toContain('togglePinnedSlice');
		expect(source).toContain('pruneSliceKey');
		expect(source).toContain('onclick={handleWindowClick}');
		expect(source).toContain('onkeydown={handleWindowKeydown}');
		expect(source).toContain('OVERLAY_SELECTOR');
		expect(source).toContain('pinnedPeriod = null;');
		expect(source).toContain('focusedPeriod = null;');
		expect(source).toContain('hoveredSeries = null;');
		expect(source).toContain('pinnedSeries = null;');
		expect(source).toContain('legendHovered = null;');
		expect(source).toContain('focusColumnSilently');
		// Static bottom summary line is removed
		expect(source).not.toContain('cashflow.inShort');
		expect(source).not.toContain('cashflow.outShort');
		expect(source).not.toContain('activePeriod');
		// Accessible SVG role="group", live period status announcements, and no unreachable slice buttons
		expect(source).toContain('role="group"');
		expect(source).not.toContain('role="img"');
		expect(source).toContain('overTimePeriodStatus(');
		expect(source).toContain('announcePeriod(');
		expect(source).not.toContain('handleSegmentKeydown');
		expect(source).not.toContain('tabindex={-1}');

		const pageSource = readFileSync(
			new URL('../../routes/cashflow/+page.svelte', import.meta.url),
			'utf8'
		);
		expect(pageSource).toContain('openPeriodDetail');
		expect(pageSource).toContain('drillDetail');
		expect(pageSource).toContain('focusPeriod');
		expect(pageSource).toContain('data-custom-range-bar');
		expect(pageSource).toContain('data-custom-range-back');
	});

	it('formats screen-reader period status announcements across EN, IT, filters, salaryMetrics, and empty periods', () => {
		const parts = ['Housing', 'Food', 'Other'];
		const period = makePeriod();

		setLanguage('en');
		expect(overTimePeriodStatus(period, GROUPS, parts, new Set(), 'EUR', true)).toBe(
			'Jun 2026: Came in 5’000 €, Went out 2’100 €, Saved 2’900 €, Savings rate 58%, On salary 64%'
		);
		expect(overTimePeriodStatus(period, GROUPS, parts, new Set(), 'EUR', false)).toBe(
			'Jun 2026: Came in 5’000 €, Went out 2’100 €, Saved 2’900 €, Savings rate 58%'
		);

		// Income-only filter
		const onlyIncomeHidden = new Set([...parts.map(spendingKey), RATE_KEY]);
		expect(overTimePeriodStatus(period, GROUPS, parts, onlyIncomeHidden, 'EUR', true)).toBe(
			'Jun 2026: Came in 5’000 €'
		);

		// Rate-only filter
		const onlyRateHidden = new Set([...GROUPS.map(incomeKey), ...parts.map(spendingKey)]);
		expect(overTimePeriodStatus(period, GROUPS, parts, onlyRateHidden, 'EUR', true)).toBe(
			'Jun 2026: Savings rate 58%, On salary 64%'
		);

		// Empty period
		const emptyPeriod = makePeriod({
			income: '0.00',
			spent: '0.00',
			saved: '0.00',
			rate: null,
			rate_salary: null,
			rate_12: null,
			rate_salary_12: null,
			earned_by: { Work: '0.00', Investments: '0.00', Other: '0.00' },
			spent_by: { Housing: '0.00', Food: '0.00', Other: '0.00' }
		});
		expect(overTimePeriodStatus(emptyPeriod, GROUPS, parts, new Set(), 'EUR', true)).toBe(
			'Jun 2026: No income or spending in this period.'
		);

		setLanguage('it');
		try {
			expect(overTimePeriodStatus(period, GROUPS, parts, new Set(), 'EUR', true)).toBe(
				'Giu 2026: Entrate 5’000 €, Spese 2’100 €, Risparmi 2’900 €, Tasso di risparmio 58%, Su stipendio 64%'
			);
			expect(overTimePeriodStatus(emptyPeriod, GROUPS, parts, new Set(), 'EUR', true)).toBe(
				'Giu 2026: Nessuna entrata o spesa in questo periodo.'
			);
		} finally {
			setLanguage('en');
		}
	});
});

describe('OverTimeReadout.svelte rendering', () => {
	const parts = ['Housing', 'Food', 'Other'];
	const colors = partColors(parts);

	it('renders Saved, Rate, 12-month rate, On salary, and 12-month on salary in EN and IT', () => {
		setLanguage('en');
		const period = makePeriod();
		const detail = overTimeDetail(period, GROUPS, parts, new Set(), true);
		const breakdown = overTimeBreakdown(period, GROUPS, parts, new Set());
		const { body } = render(OverTimeReadout, {
			props: {
				periodName: 'June 2026',
				detail,
				breakdown,
				colors,
				currency: 'EUR',
				activeSeries: null
			}
		});

		expect(body).toContain('June 2026');
		expect(body).toContain('Saved');
		expect(body).toContain('Rate');
		expect(body).toContain('58%');
		expect(body).toContain('12-month rate');
		expect(body).toContain('53%');
		expect(body).toContain('On salary');
		expect(body).toContain('64%');
		expect(body).toContain('12-month on salary');
		expect(body).toContain('59%');
		expect(body).toContain('Came in');
		expect(body).toContain('Went out');
		expect(body).not.toContain('No income or spending in this period.');

		setLanguage('it');
		try {
			const itRender = render(OverTimeReadout, {
				props: {
					periodName: 'Giugno 2026',
					detail,
					breakdown,
					colors,
					currency: 'EUR',
					activeSeries: null
				}
			});
			expect(itRender.body).toContain('Giugno 2026');
			expect(itRender.body).toContain('Risparmi');
			expect(itRender.body).toContain('Tasso');
			expect(itRender.body).toContain('Tasso 12 mesi');
			expect(itRender.body).toContain('Su stipendio');
			expect(itRender.body).toContain('12 mesi su stipendio');
		} finally {
			setLanguage('en');
		}
	});

	it('hides salary rate rows when salaryMetrics is false while keeping Rate and 12-month rate', () => {
		setLanguage('en');
		const period = makePeriod();
		const detail = overTimeDetail(period, GROUPS, parts, new Set(), false);
		const breakdown = overTimeBreakdown(period, GROUPS, parts, new Set());
		const { body } = render(OverTimeReadout, {
			props: {
				periodName: 'June 2026',
				detail,
				breakdown,
				colors,
				currency: 'EUR',
				activeSeries: null
			}
		});

		expect(body).toContain('Rate');
		expect(body).toContain('12-month rate');
		expect(body).not.toContain('On salary');
		expect(body).not.toContain('12-month on salary');
	});

	it('styles negative Saved in text-loss, dims rates when another series is active, and handles empty vs rate-only periods', () => {
		setLanguage('en');
		const deficitPeriod = makePeriod({
			income: '1000.00',
			spent: '1500.00',
			saved: '-500.00',
			rate: '-50.0'
		});
		const deficitRender = render(OverTimeReadout, {
			props: {
				periodName: 'June 2026',
				detail: overTimeDetail(deficitPeriod, GROUPS, parts, new Set(), true),
				breakdown: overTimeBreakdown(deficitPeriod, GROUPS, parts, new Set()),
				colors,
				currency: 'EUR',
				activeSeries: incomeKey('Work')
			}
		});
		expect(deficitRender.body).toContain('text-loss');
		expect(deficitRender.body).toContain('opacity-55');

		// Rate isolated (bars hidden, rates visible) must NOT show empty-period message
		const rateHidden = new Set([...GROUPS.map(incomeKey), ...parts.map(spendingKey)]);
		const rateIsolated = render(OverTimeReadout, {
			props: {
				periodName: 'June 2026',
				detail: overTimeDetail(makePeriod(), GROUPS, parts, rateHidden, true),
				breakdown: overTimeBreakdown(makePeriod(), GROUPS, parts, rateHidden),
				colors,
				currency: 'EUR',
				activeSeries: RATE_KEY
			}
		});
		expect(rateIsolated.body).toContain('12-month rate');
		expect(rateIsolated.body).not.toContain('No income or spending in this period.');
		expect(rateIsolated.body).not.toContain('opacity-55');

		// Truly empty period with no bars and no rates shows empty-period message
		const emptyPeriod = makePeriod({
			income: '0.00',
			spent: '0.00',
			saved: '0.00',
			rate: null,
			rate_salary: null,
			rate_12: null,
			rate_salary_12: null,
			earned_by: { Work: '0.00', Investments: '0.00', Other: '0.00' },
			spent_by: { Housing: '0.00', Food: '0.00', Other: '0.00' }
		});
		const emptyRender = render(OverTimeReadout, {
			props: {
				periodName: 'June 2026',
				detail: overTimeDetail(emptyPeriod, GROUPS, parts, new Set(), true),
				breakdown: overTimeBreakdown(emptyPeriod, GROUPS, parts, new Set()),
				colors,
				currency: 'EUR',
				activeSeries: null
			}
		});
		expect(emptyRender.body).toContain('No income or spending in this period.');
	});

	it('renders non-interactive hover preview when pinned is false and interactive actions when pinned is true', () => {
		setLanguage('en');
		const period = makePeriod({
			spent: '2200.00',
			spent_by: {
				Housing: '1500.00',
				Food: '500.00',
				[OTHERS]: '300.00',
				[PAID_BACK]: '-100.00'
			}
		});
		const withOthersParts = ['Housing', 'Food', OTHERS];
		const withOthersColors = partColors(withOthersParts);
		const detail = overTimeDetail(period, GROUPS, withOthersParts, new Set(), true);
		const breakdown = overTimeBreakdown(period, GROUPS, withOthersParts, new Set());

		const preview = render(OverTimeReadout, {
			props: {
				periodName: 'Jun 2026',
				detail,
				breakdown,
				colors: withOthersColors,
				currency: 'EUR',
				activeSeries: null,
				pinned: false,
				canFocus: true,
				transactionsHref: '/transactions?from=2026-06-01&to=2026-06-30',
				onfocus: () => {},
				onselectCategory: () => {},
				onclose: () => {}
			}
		});
		expect(preview.body).not.toContain('data-readout-actions');
		expect(preview.body).not.toContain('data-breakdown-action');
		expect(preview.body).not.toContain('Focus Jun 2026');
		expect(preview.body).not.toContain('View transactions');

		const pinned = render(OverTimeReadout, {
			props: {
				periodName: 'Jun 2026',
				detail,
				breakdown,
				colors: withOthersColors,
				currency: 'EUR',
				activeSeries: null,
				pinned: true,
				selectedCategory: 'Housing',
				canFocus: true,
				transactionsHref: '/transactions?from=2026-06-01&to=2026-06-30',
				onfocus: () => {},
				onselectCategory: () => {},
				onclose: () => {}
			}
		});
		expect(pinned.body).toContain('aria-label="Close"');
		expect(pinned.body).toContain('data-breakdown-action="Housing"');
		expect(pinned.body).toContain('data-breakdown-action="Food"');
		expect(pinned.body).toContain('aria-haspopup="dialog"');
		expect(pinned.body).toContain('aria-expanded="true"');
		expect(pinned.body).toContain('aria-expanded="false"');
		expect(pinned.body).toContain('data-sidepanel-trigger="true"');
		expect(pinned.body).toContain('aria-label="Housing in Jun 2026: open details"');
		// Others, Paid back, and income groups stay non-clickable
		expect(pinned.body).not.toContain(`data-breakdown-action="${OTHERS}"`);
		expect(pinned.body).not.toContain(`data-breakdown-action="${PAID_BACK}"`);
		expect(pinned.body).not.toContain('data-breakdown-action="Work"');
		// Footer actions
		expect(pinned.body).toContain('data-readout-focus');
		expect(pinned.body).toContain('Focus Jun 2026');
		expect(pinned.body).toContain('data-readout-transactions');
		expect(pinned.body).toContain('View transactions');
		expect(pinned.body).toContain('/transactions?from=2026-06-01&amp;to=2026-06-30');
		// Mobile touch target minimum
		expect(pinned.body).toContain('min-h-11');

		// Single-period mode omits Focus while keeping View transactions
		const singlePeriod = render(OverTimeReadout, {
			props: {
				periodName: 'Jun 2026',
				detail,
				breakdown,
				colors: withOthersColors,
				currency: 'EUR',
				activeSeries: null,
				pinned: true,
				canFocus: false,
				transactionsHref: '/transactions?from=2026-06-01&to=2026-06-30',
				onfocus: () => {},
				onselectCategory: () => {},
				onclose: () => {}
			}
		});
		expect(singlePeriod.body).not.toContain('data-readout-focus');
		expect(singlePeriod.body).toContain('data-readout-transactions');

		setLanguage('it');
		try {
			const itPinned = render(OverTimeReadout, {
				props: {
					periodName: 'Giu 2026',
					detail,
					breakdown,
					colors: withOthersColors,
					currency: 'EUR',
					activeSeries: null,
					pinned: true,
					canFocus: true,
					transactionsHref: '/transactions?from=2026-06-01&to=2026-06-30',
					onfocus: () => {},
					onselectCategory: () => {},
					onclose: () => {}
				}
			});
			expect(itPinned.body).toContain('Mostra Giu 2026');
			expect(itPinned.body).toContain('Vedi movimenti');
			expect(itPinned.body).toContain('aria-label="Housing in Giu 2026: apri dettagli"');
		} finally {
			setLanguage('en');
		}
	});
});

describe('period drill-down helpers', () => {
	const offered: OfferedRange[] = [
		{ key: '1m', label: '1M', from: '2026-09', to: '', range: '1m' },
		{ key: '6m', label: '6M', from: '2026-04', to: '', range: '6m' },
		{ key: 'ytd', label: 'YTD', from: '2026', to: '', range: 'ytd' },
		{ key: '1y', label: '1Y', from: '2025-10', to: '', range: '1y' },
		{ key: '2025', label: '2025', from: '2025', to: '2025', range: '2025' },
		{ key: '2024', label: '2024', from: '2024', to: '2024', range: '2024' },
		{ key: 'all', label: 'All', from: '2024', to: '', range: 'all' }
	];

	it('clamps partial first and last period bounds against active range without inverting future periods', () => {
		expect(
			periodDateBounds(
				{ first: '2025-01-01', last: '2025-12-31' },
				{ first: '2025-10-01', last: null, through: '2026-09-30' }
			)
		).toEqual({ first: '2025-10-01', last: '2025-12-31' });

		expect(
			periodDateBounds(
				{ first: '2026-09-01', last: '2026-09-30' },
				{ first: '2026-01-01', last: null, through: '2026-09-15' }
			)
		).toEqual({ first: '2026-09-01', last: '2026-09-15' });

		// Explicit future period after `through` never inverts first > last
		expect(
			periodDateBounds(
				{ first: '2026-10-01', last: '2026-10-31' },
				{ first: '2026-01-01', last: '2026-12-31', through: '2026-09-15' }
			)
		).toEqual({ first: '2026-10-01', last: '2026-10-31' });
	});

	it('suppresses Focus when Cash Flow is already scoped to that exact single period', () => {
		expect(
			canFocusPeriod(
				{ first: '2026-09-01', last: '2026-09-30' },
				{ first: '2026-09-01', last: null, through: '2026-09-30' }
			)
		).toBe(false);
		expect(
			canFocusPeriod(
				{ first: '2026-09-01', last: '2026-09-30' },
				{ first: '2026-09-01', last: null, through: '2026-09-15' }
			)
		).toBe(false);
		expect(
			canFocusPeriod(
				{ first: '2025-07-01', last: '2025-09-30' },
				{ first: '2025-07-01', last: '2025-09-30', through: '2026-09-30' }
			)
		).toBe(false);
		expect(
			canFocusPeriod(
				{ first: '2025-07-01', last: '2025-07-31' },
				{ first: '2025-01-01', last: '2025-12-31', through: '2026-09-30' }
			)
		).toBe(true);
		expect(canFocusPeriod({ first: '2025-07-01', last: '2025-07-31' })).toBe(true);
	});

	it('builds ?range=YYYY for full calendar years and ?from&to for quarters, months, and partial years', () => {
		expect(
			periodFocusQuery(
				{ name: '2024', first: '2024-01-01', last: '2024-12-31' },
				{ first: '2024-01-01', last: null, through: '2026-09-30' }
			)
		).toEqual({ range: '2024', from: null, to: null, by: null, detail: null, table: null });

		// Partial year inside 1Y must NOT expand to ?range=2025
		expect(
			periodFocusQuery(
				{ name: '2025', first: '2025-01-01', last: '2025-12-31' },
				{ first: '2025-10-01', last: null, through: '2026-09-30' }
			)
		).toEqual({
			range: null,
			from: '2025-10-01',
			to: '2025-12-31',
			by: null,
			detail: null,
			table: null
		});

		// Quarter and month always use from/to and reset `by` to monthly
		expect(
			periodFocusQuery(
				{ name: '2025-Q3', first: '2025-07-01', last: '2025-09-30' },
				{ first: '2025-01-01', last: '2025-12-31', through: '2026-09-30' }
			)
		).toEqual({
			range: null,
			from: '2025-07-01',
			to: '2025-09-30',
			by: null,
			detail: null,
			table: null
		});

		expect(
			periodFocusQuery(
				{ name: '2026-09', first: '2026-09-01', last: '2026-09-30' },
				{ first: '2026-01-01', last: null, through: '2026-09-15' }
			)
		).toEqual({
			range: null,
			from: '2026-09-01',
			to: '2026-09-15',
			by: null,
			detail: null,
			table: null
		});
	});

	it('formats concise periodContextLabel and customSubRangeLabel for full and partial spans in EN and IT', () => {
		setLanguage('en');
		expect(periodContextLabel({ name: '2025-07', first: '2025-07-01', last: '2025-07-31' })).toBe(
			'Jul 2025'
		);
		expect(periodContextLabel({ name: '2025-Q3', first: '2025-07-01', last: '2025-09-30' })).toBe(
			'Q3 2025'
		);
		expect(periodContextLabel({ name: '2025', first: '2025-01-01', last: '2025-12-31' })).toBe(
			'2025'
		);
		expect(
			periodContextLabel(
				{ name: '2025', first: '2025-10-01', last: '2025-12-31' },
				{ first: '2025-10-01', last: null, through: '2026-09-30' }
			)
		).toBe('2025 · 1 Oct – 31 Dec 2025');
		expect(
			periodContextLabel(
				{ name: '2026-09', first: '2026-09-01', last: '2026-09-30' },
				{ first: '2026-01-01', last: null, through: '2026-09-15' }
			)
		).toBe('Sep 2026 · 1 Sep – 15 Sep 2026');

		expect(customSubRangeLabel('2025-07-01', '2025-07-31', '2026-09-30')).toBe('Jul 2025');
		expect(customSubRangeLabel('2025-07-01', '2025-09-30', '2026-09-30')).toBe('Q3 2025');
		expect(customSubRangeLabel('2026-01-01', '2026-12-31', '2026-12-31')).toBe('2026');
		expect(customSubRangeLabel('2025-08-01', '2025-11-30', '2026-09-30')).toBe(
			'1 Aug – 30 Nov 2025'
		);
		expect(customSubRangeLabel('2026-09-01', null, '2026-09-15')).toBe('1 Sep – 15 Sep 2026');
		expect(customSubRangeLabel('2026-08-01', null, null)).toBe('Since 1 Aug 2026');
		expect(customSubRangeLabel(null, '2023-06-30', '2026-09-30')).toBe('Up to 30 Jun 2023');
		expect(customSubRangeLabel(null, '2023-06-30', null)).toBe('Up to 30 Jun 2023');
		expect(customSubRangeLabel('2026-10-01', '2026-10-31', '2026-09-30')).toBe('Oct 2026');
		expect(customSubRangeLabel('2026-10-05', '2026-10-20', '2026-09-30')).toBe(
			'5 Oct – 20 Oct 2026'
		);
		expect(customSubRangeLabel(null, null, '2026-09-30')).toBeNull();
		expect(customSubRangeLabel(null, null, null)).toBeNull();

		setLanguage('it');
		try {
			expect(customSubRangeLabel('2025-07-01', '2025-07-31', '2026-09-30')).toBe('Lug 2025');
			expect(customSubRangeLabel(null, '2023-06-30', '2026-09-30')).toBe('Fino al 30 Giu 2023');
			expect(customSubRangeLabel('2026-10-01', '2026-10-31', '2026-09-30')).toBe('Ott 2026');
			expect(
				periodContextLabel(
					{ name: '2025-Q3', first: '2025-08-01', last: '2025-09-30' },
					{ first: '2025-08-01', last: '2025-11-30', through: '2026-09-30' }
				)
			).toBe('Q3 2025 · 1 Ago – 30 Set 2025');
		} finally {
			setLanguage('en');
		}
	});

	it('resolves custom sub-range return targets across remembered presets, nested drills, and owner switches', () => {
		setLanguage('en');
		// Remembered preset preserves non-month `by` grouping
		expect(
			resolveCustomReturnTarget(offered, { key: 'all', by: 'quarter' }, '2025-07-01', '2025-07-31')
		).toEqual({ key: 'all', label: 'All', by: 'quarter' });
		expect(
			resolveCustomReturnTarget(offered, { key: '2025', by: 'month' }, '2025-07-01', '2025-07-31')
		).toEqual({ key: '2025', label: '2025', by: null });

		// Deep link without remembered target falls back to containing offered calendar year
		expect(resolveCustomReturnTarget(offered, null, '2025-07-01', '2025-07-31')).toEqual({
			key: '2025',
			label: '2025',
			by: null
		});

		// Current-year sub-range without year preset falls back to YTD
		expect(resolveCustomReturnTarget(offered, null, '2026-03-01', '2026-03-31')).toEqual({
			key: 'ytd',
			label: 'YTD',
			by: null
		});

		// Multi-year custom span falls back to All
		expect(resolveCustomReturnTarget(offered, null, '2025-11-01', '2026-02-28')).toEqual({
			key: 'all',
			label: 'All',
			by: null
		});

		// Owner switch onto narrower history where remembered year isn't offered safely falls back
		const narrower = offered.filter((r) => ['1m', '6m', 'ytd', '1y'].includes(r.key));
		expect(
			resolveCustomReturnTarget(
				narrower,
				{ key: '2024', by: 'quarter' },
				'2026-03-01',
				'2026-03-31'
			)
		).toEqual({ key: 'ytd', label: 'YTD', by: null });

		expect(resolveCustomReturnTarget([], null, '2025-07-01', '2025-07-31')).toBeNull();

		setLanguage('it');
		try {
			expect(
				resolveCustomReturnTarget(offered, { key: 'all', by: 'year' }, '2025-07-01', '2025-07-31')
			).toEqual({ key: 'all', label: 'Tutto', by: 'year' });
		} finally {
			setLanguage('en');
		}
	});
});
