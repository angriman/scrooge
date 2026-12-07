import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import RangePicker from './RangePicker.svelte';
import { customTriggerAria, resolveRangeSelection, yearTriggerAria } from './rangePicker.js';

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

	it('preserves visible text in the Year and Custom trigger aria-labels at rest and when active', () => {
		expect(yearTriggerAria('Calendar year', null)).toBe('Calendar year');
		expect(yearTriggerAria('Calendar year', '2023')).toBe('Calendar year: 2023');
		expect(yearTriggerAria('Anno solare', null)).toBe('Anno solare');
		expect(yearTriggerAria('Anno solare', '2023')).toBe('Anno solare: 2023');

		expect(customTriggerAria('Custom range', null)).toBe('Custom range');
		expect(customTriggerAria('Custom range', '1 Aug – 30 Nov 2025')).toBe(
			'Custom range: 1 Aug – 30 Nov 2025'
		);
		expect(customTriggerAria('Periodo personalizzato', null)).toBe('Periodo personalizzato');
		expect(customTriggerAria('Periodo personalizzato', 'Q3 2025')).toBe(
			'Periodo personalizzato: Q3 2025'
		);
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
		expect(source).toContain('w-[min(22rem,calc(100vw-2rem))]');
		expect(source).toContain('collisionPadding={12}');
	});

	it('omits custom trigger when custom prop is absent and renders inactive vs active custom pill in EN and IT', () => {
		const withoutCustom = render(RangePicker, {
			props: {
				label: 'Range',
				value: 'ytd',
				presets: PRESETS,
				years: ['2025', '2024'],
				onchange: () => {}
			}
		}).body;
		expect(withoutCustom).not.toContain('data-custom-range-trigger');
		expect(withoutCustom).not.toContain('Custom…');

		const inactiveEn = render(RangePicker, {
			props: {
				label: 'Range',
				value: 'ytd',
				presets: PRESETS,
				years: ['2025', '2024'],
				onchange: () => {},
				custom: {
					active: false,
					from: '',
					to: '',
					today: '2026-09-30',
					onapply: () => {},
					onreset: () => {}
				}
			}
		}).body;
		expect(inactiveEn).toContain('data-custom-range-trigger');
		expect(inactiveEn).toContain('Custom…');
		expect(inactiveEn).toContain('aria-label="Custom range"');
		expect(inactiveEn).not.toContain('data-custom-range-pill=""');
		expect(inactiveEn).not.toContain('data-custom-range-reset');

		const activeEn = render(RangePicker, {
			props: {
				label: 'Range',
				value: '',
				presets: PRESETS,
				years: ['2025', '2024'],
				onchange: () => {},
				custom: {
					active: true,
					from: '2025-08-01',
					to: '2025-11-30',
					today: '2026-09-30',
					label: '1 Aug – 30 Nov 2025',
					onapply: () => {},
					onreset: () => {}
				}
			}
		}).body;
		expect(activeEn).toContain('data-custom-range-pill=""');
		expect(activeEn).toContain('1 Aug – 30 Nov 2025');
		expect(activeEn).toContain('aria-label="Custom range: 1 Aug – 30 Nov 2025"');
		expect(activeEn).toContain('border-brand/40 bg-brand-soft font-medium text-ink');
		expect(activeEn).toContain('data-custom-range-reset');
		expect(activeEn).toContain('aria-label="Reset custom range"');
		expect(activeEn).toContain('size-11');
		expect(activeEn).not.toContain('data-state="on"');

		setLanguage('it');
		const inactiveIt = render(RangePicker, {
			props: {
				label: 'Periodo',
				value: '1y',
				presets: PRESETS,
				years: ['2025', '2024'],
				onchange: () => {},
				custom: {
					active: false,
					from: '',
					to: '',
					today: '2026-09-30',
					onapply: () => {},
					onreset: () => {}
				}
			}
		}).body;
		expect(inactiveIt).toContain('Personalizzato…');
		expect(inactiveIt).toContain('aria-label="Periodo personalizzato"');

		const activeIt = render(RangePicker, {
			props: {
				label: 'Periodo',
				value: '',
				presets: PRESETS,
				years: ['2025', '2024'],
				onchange: () => {},
				custom: {
					active: true,
					from: '2025-07-01',
					to: '2025-09-30',
					today: '2026-09-30',
					label: 'Q3 2025',
					onapply: () => {},
					onreset: () => {}
				}
			}
		}).body;
		expect(activeIt).toContain('aria-label="Periodo personalizzato: Q3 2025"');
		expect(activeIt).toContain('aria-label="Ripristina periodo personalizzato"');
	});

	it('wires Cash Flow and Investments Payouts with custom RangePicker without duplicating labels', () => {
		const cashflowSource = readFileSync(
			new URL('../../routes/cashflow/+page.svelte', import.meta.url),
			'utf8'
		);
		const investmentsSource = readFileSync(
			new URL('../../routes/investments/+page.svelte', import.meta.url),
			'utf8'
		);

		expect(cashflowSource).toContain('isCustomRangeActive(');
		expect(cashflowSource).toContain('applyCustomRange(');
		expect(cashflowSource).toContain('class="justify-start sm:justify-end"');
		expect(cashflowSource).not.toContain('data-custom-range-label');
		expect(cashflowSource).toContain('returnTarget !== null');

		expect(investmentsSource).toContain('isCustomRangeActive(');
		expect(investmentsSource).toContain('applyCustomRange(');
		expect(investmentsSource).toContain('customSubRangeLabel(');
		expect(investmentsSource).toContain('class="justify-start sm:justify-end"');
	});
});
