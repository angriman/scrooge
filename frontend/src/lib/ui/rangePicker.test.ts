import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import RangePicker from './RangePicker.svelte';
import { resolveRangeSelection, yearTriggerAria } from './rangePicker.js';

const source = readFileSync(new URL('./RangePicker.svelte', import.meta.url), 'utf8');

const PRESETS = [
	{ value: '1m', label: '1M' },
	{ value: '6m', label: '6M' },
	{ value: 'ytd', label: 'YTD' },
	{ value: '1y', label: '1Y' },
	{ value: 'all', label: 'All' }
];

const MANY_YEARS = [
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
];

afterEach(() => {
	setLanguage('en');
});

describe('rangePicker helpers', () => {
	it('partitions value between presets and past calendar years, leaving unlisted values neutral', () => {
		expect(resolveRangeSelection('1y', PRESETS, ['2025', '2024'])).toEqual({
			activePreset: '1y',
			activeYear: null
		});
		expect(resolveRangeSelection('2024', PRESETS, ['2025', '2024'])).toEqual({
			activePreset: '',
			activeYear: '2024'
		});
		// Current calendar year deep link or custom span highlights neither control.
		expect(resolveRangeSelection('2026', PRESETS, ['2025', '2024'])).toEqual({
			activePreset: '',
			activeYear: null
		});
		expect(resolveRangeSelection('', PRESETS, ['2025', '2024'])).toEqual({
			activePreset: '',
			activeYear: null
		});
	});

	it('preserves visible text in the Year trigger aria-label at rest and when active', () => {
		expect(yearTriggerAria('Calendar year', null)).toBe('Calendar year');
		expect(yearTriggerAria('Calendar year', '2023')).toBe('Calendar year: 2023');
		expect(yearTriggerAria('Anno solare', null)).toBe('Anno solare');
		expect(yearTriggerAria('Anno solare', '2023')).toBe('Anno solare: 2023');
	});
});

describe('RangePicker.svelte rendering', () => {
	it('omits the Year selector when history spans only a single year', () => {
		const { body } = render(RangePicker, {
			props: {
				label: 'Range',
				value: 'ytd',
				presets: PRESETS.slice(0, 4),
				years: [],
				onchange: () => {}
			}
		});
		expect(body).toContain('aria-label="Range"');
		expect(body).toContain('YTD');
		expect(body).not.toContain('Calendar year');
		expect(body).not.toContain('>Year<');
	});

	it('renders neutral Year / Anno trigger when a preset is active and highlights active calendar years', () => {
		const presetActive = render(RangePicker, {
			props: {
				label: 'Range',
				value: '1y',
				presets: PRESETS,
				years: MANY_YEARS,
				onchange: () => {}
			}
		}).body;
		expect(presetActive).toContain('aria-label="Calendar year"');
		expect(presetActive).toContain('>Year<');
		expect(presetActive).toContain('border-line bg-sunken text-ink-secondary');
		expect(presetActive).not.toContain('border-brand/40 bg-brand-soft');

		const yearActive = render(RangePicker, {
			props: {
				label: 'Range',
				value: '2019',
				presets: PRESETS,
				years: MANY_YEARS,
				onchange: () => {}
			}
		}).body;
		expect(yearActive).toContain('aria-label="Calendar year: 2019"');
		expect(yearActive).toContain('>2019<');
		expect(yearActive).toContain('border-brand/40 bg-brand-soft font-medium text-ink');
		expect(yearActive).not.toContain('data-state="on"');

		setLanguage('it');
		const italian = render(RangePicker, {
			props: {
				label: 'Periodo',
				value: '1y',
				presets: PRESETS,
				years: ['2025', '2024'],
				onchange: () => {}
			}
		}).body;
		expect(italian).toContain('aria-label="Anno solare"');
		expect(italian).toContain('>Anno<');
	});

	it('merges responsive display classes cleanly and enforces Scrooge design-system invariants', () => {
		const hiddenMobile = render(RangePicker, {
			props: {
				label: 'Line of time',
				value: '1y',
				presets: PRESETS,
				years: ['2025', '2024'],
				class: 'hidden md:flex',
				onchange: () => {}
			}
		}).body;
		const wrapperClass = hiddenMobile.match(/<div class="([^"]+)"/)?.[1] ?? '';
		const tokens = wrapperClass.split(/\s+/);
		expect(tokens).toContain('hidden');
		expect(tokens).toContain('md:flex');
		expect(tokens).not.toContain('flex');

		expect(source).toContain('h-11');
		expect(source).toContain('sm:h-8');
		expect(source).toContain('tabular-nums');
		expect(source).toContain('focus-visible:ring-2 focus-visible:ring-focus');
		expect(source).toContain('motion-reduce:transition-none');
		expect(source).toContain('max-h-64');
		expect(source).toContain('overflow-y-auto overscroll-contain');
		expect(source).toContain('flex-wrap items-center justify-end gap-1.5');
	});
});
