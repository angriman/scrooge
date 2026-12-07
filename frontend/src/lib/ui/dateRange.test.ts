import { CalendarDate } from '@internationalized/date';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import DateRangeForm from './DateRangeForm.svelte';
import DateRangePicker from './DateRangePicker.svelte';
import {
	calendarMonthName,
	calendarYears,
	daysInIsoMonth,
	expandBound,
	formatIsoDay,
	fromCalendarRange,
	hydratePeriodBounds,
	isLeapYear,
	parseIsoDay,
	toCalendarRange,
	validatePeriodDraft
} from './dateRange.js';

afterEach(() => {
	setLanguage('en');
});

describe('dateRange pure helpers', () => {
	it('computes leap years and month lengths accurately', () => {
		expect(isLeapYear(2024)).toBe(true);
		expect(isLeapYear(2026)).toBe(false);
		expect(isLeapYear(1900)).toBe(false);
		expect(isLeapYear(2000)).toBe(true);

		expect(daysInIsoMonth(2024, 2)).toBe(29);
		expect(daysInIsoMonth(2026, 2)).toBe(28);
		expect(daysInIsoMonth(2026, 4)).toBe(30);
		expect(daysInIsoMonth(2026, 10)).toBe(31);
		expect(daysInIsoMonth(2026, 0)).toBe(0);
		expect(daysInIsoMonth(2026, 13)).toBe(0);
	});

	it('parses and formats strict ISO calendar days and rejects impossible dates', () => {
		const parsed = parseIsoDay('2026-09-15');
		expect(parsed).toEqual(new CalendarDate(2026, 9, 15));
		expect(parsed && formatIsoDay(parsed)).toBe('2026-09-15');
		expect(parseIsoDay(' 2024-02-29 ')).toEqual(new CalendarDate(2024, 2, 29));

		expect(parseIsoDay('')).toBeNull();
		expect(parseIsoDay('2026-02-30')).toBeNull();
		expect(parseIsoDay('2025-02-29')).toBeNull();
		expect(parseIsoDay('2026-04-31')).toBeNull();
		expect(parseIsoDay('2026-13-01')).toBeNull();
		expect(parseIsoDay('0000-01-01')).toBeNull();
		expect(parseIsoDay('2026-9-5')).toBeNull();
		expect(parseIsoDay('not-a-date')).toBeNull();
	});

	it('expands compact YYYY, YYYY-MM, and YYYY-MM-DD bounds cleanly', () => {
		expect(expandBound('2026', 'start')).toBe('2026-01-01');
		expect(expandBound('2026', 'end')).toBe('2026-12-31');
		expect(expandBound('2026-10', 'start')).toBe('2026-10-01');
		expect(expandBound('2026-10', 'end')).toBe('2026-10-31');
		expect(expandBound('2024-02', 'end')).toBe('2024-02-29');
		expect(expandBound('2026-02', 'end')).toBe('2026-02-28');
		expect(expandBound('2026-05-15', 'start')).toBe('2026-05-15');
		expect(expandBound('2026-05-15', 'end')).toBe('2026-05-15');

		expect(expandBound('', 'start')).toBe('');
		expect(expandBound('0000', 'start')).toBe('');
		expect(expandBound('2026-13', 'end')).toBe('');
		expect(expandBound('2026-02-30', 'start')).toBe('');
		expect(expandBound('2025-02-29', 'end')).toBe('');
		expect(expandBound('bad', 'end')).toBe('');
	});

	it('converts between ISO draft strings and Bits UI DateRange safely', () => {
		const full = toCalendarRange('2026-09-01', '2026-09-30');
		expect(fromCalendarRange(full)).toEqual({ from: '2026-09-01', to: '2026-09-30' });

		const singleDay = toCalendarRange('2026-09-12', '2026-09-12');
		expect(fromCalendarRange(singleDay)).toEqual({ from: '2026-09-12', to: '2026-09-12' });

		const openEnd = toCalendarRange('2026-09-01', '');
		expect(fromCalendarRange(openEnd)).toEqual({ from: '2026-09-01', to: '' });

		// Bits UI ignores { start: undefined, end } and auto-swaps inverted ranges; return empty.
		expect(toCalendarRange('', '2026-09-30')).toEqual({ start: undefined, end: undefined });
		expect(toCalendarRange('2026-10-15', '2026-10-01')).toEqual({
			start: undefined,
			end: undefined
		});
		expect(fromCalendarRange(undefined)).toEqual({ from: '', to: '' });
	});

	it('builds chronological year options expanded for deep-linked years', () => {
		const normal = calendarYears(2026);
		expect(normal[0]).toBe(2006);
		expect(normal[normal.length - 1]).toBe(2027);

		const expanded = calendarYears(2026, 1998, 2031, null, undefined);
		expect(expanded[0]).toBe(1998);
		expect(expanded[expanded.length - 1]).toBe(2031);
	});

	it('formats capitalized month names in EN and IT', () => {
		expect(calendarMonthName(1, 'en')).toBe('January');
		expect(calendarMonthName(9, 'en')).toBe('September');
		expect(calendarMonthName(1, 'it')).toBe('Gennaio');
		expect(calendarMonthName(9, 'it')).toBe('Settembre');
	});

	it('hydrates compact bounds and validates ISO-day drafts cleanly', () => {
		expect(hydratePeriodBounds('2025', '2025')).toEqual({
			from: '2025-01-01',
			to: '2025-12-31'
		});
		expect(hydratePeriodBounds('', '2024-02')).toEqual({
			from: '',
			to: '2024-02-29'
		});
		expect(validatePeriodDraft('', '')).toEqual({
			ok: true,
			from: '',
			to: '',
			fromInvalid: false,
			toInvalid: false,
			error: null
		});
		expect(validatePeriodDraft('2026-02-30', '2026-03-01')).toMatchObject({
			ok: false,
			fromInvalid: true,
			toInvalid: false,
			error: 'invalidFrom'
		});
		expect(validatePeriodDraft('2026-03-01', '2025-02-29')).toMatchObject({
			ok: false,
			fromInvalid: false,
			toInvalid: true,
			error: 'invalidTo'
		});
		expect(validatePeriodDraft('2026-10-15', '2026-10-01')).toMatchObject({
			ok: false,
			fromInvalid: true,
			toInvalid: true,
			error: 'invertedRange'
		});
	});
});

describe('DateRangePicker.svelte SSR rendering', () => {
	it('renders localized month/year selects, overridden Prev/Next labels, Monday-first headers, and semantic range styling in EN', () => {
		const { body } = render(DateRangePicker, {
			props: {
				from: '2026-09-05',
				to: '2026-09-18',
				today: '2026-09-12',
				onchange: () => {}
			}
		});

		expect(body).toContain('aria-label="Previous month"');
		expect(body).toContain('aria-label="Next month"');
		expect(body).not.toContain('aria-label="Previous"');
		expect(body).not.toContain('aria-label="Next"');
		expect(body).toContain('aria-label="Select month"');
		expect(body).toContain('aria-label="Select year"');
		expect(body).toContain('>September</option>');
		expect(body).toContain('>2026</option>');

		// Monday-first weekday headers with screen-reader full names.
		const monIndex = body.indexOf('>Mo<');
		const sunIndex = body.indexOf('>Su<');
		expect(monIndex).toBeGreaterThan(-1);
		expect(sunIndex).toBeGreaterThan(monIndex);
		expect(body).toContain('>Monday<');
		expect(body).toContain('>Sunday<');

		// Design tokens, touch targets, tabular numerals, focus rings, reduced motion.
		expect(body).toContain('data-selection-start=""');
		expect(body).toContain('data-selection-end=""');
		expect(body).toContain('data-[selection-start]:bg-brand');
		expect(body).toContain('data-[selection-start]:text-on-brand');
		expect(body).toContain('data-[selected]:bg-brand-soft');
		expect(body).toContain('size-11');
		expect(body).toContain('sm:size-8');
		expect(body).toContain('tabular-nums');
		expect(body).toContain('focus-visible:ring-2');
		expect(body).toContain('motion-reduce:transition-none');
	});

	it('renders localized Italian controls, expands year options for old dates, and marks to-only bounds', () => {
		setLanguage('it');
		const { body } = render(DateRangePicker, {
			props: {
				from: '',
				to: '2001-09-20',
				today: '2026-09-12',
				onchange: () => {}
			}
		});

		expect(body).toContain('aria-label="Mese precedente"');
		expect(body).toContain('aria-label="Mese successivo"');
		expect(body).toContain('aria-label="Seleziona mese"');
		expect(body).toContain('aria-label="Seleziona anno"');
		expect(body).toContain('>Settembre</option>');
		expect(body).toContain('>2001</option>');
		expect(body).toContain('>Lu<');
		expect(body).toContain('>Do<');
		expect(body).toContain('>Lunedì<');
		expect(body).toContain('>Domenica<');
		expect(body).toContain('data-bound-end=""');
	});
});

describe('DateRangeForm.svelte SSR rendering', () => {
	it('renders hydrated ISO-day inputs, clear buttons, and custom submit label in EN and IT', () => {
		const enBody = render(DateRangeForm, {
			props: {
				from: '2025-04',
				to: '2025-06',
				today: '2026-09-30',
				submitLabel: 'Apply range',
				onapply: () => {}
			}
		}).body;
		expect(enBody).toContain('value="2025-04-01"');
		expect(enBody).toContain('value="2025-06-30"');
		expect(enBody).not.toMatch(/<input[^>]*type="date"/);
		expect(enBody).toContain('Clear From date');
		expect(enBody).toContain('Clear To date');
		expect(enBody).toContain('Apply range');
		expect(enBody).toContain('h-11');
		expect(enBody).toContain('focus-visible:ring-2');
		expect(enBody).toContain('motion-reduce:transition-none');

		setLanguage('it');
		const itBody = render(DateRangeForm, {
			props: {
				from: '2025-04-01',
				to: '',
				today: '2026-09-30',
				submitLabel: 'Applica periodo',
				onapply: () => {}
			}
		}).body;
		expect(itBody).toContain('value="2025-04-01"');
		expect(itBody).toContain('placeholder="AAAA-MM-GG"');
		expect(itBody).toContain('Cancella data iniziale');
		expect(itBody).not.toContain('Cancella data finale');
		expect(itBody).toContain('Applica periodo');
	});
});
