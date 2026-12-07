import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import PeriodPicker from './PeriodPicker.svelte';

afterEach(() => {
	setLanguage('en');
});

describe('PeriodPicker.svelte rendering', () => {
	it('hydrates compact YYYY URL bounds into concrete ISO dates instead of blanking inputs', () => {
		const { body } = render(PeriodPicker, {
			props: {
				from: '2026',
				to: '2026',
				booking: false,
				today: '2026-12-07',
				onapply: () => {},
				onbooking: () => {}
			}
		});

		expect(body).toContain('value="2026-01-01"');
		expect(body).toContain('value="2026-12-31"');
		expect(body).not.toMatch(/<input[^>]*type="date"/);
		expect(body).toContain('Clear From date');
		expect(body).toContain('Clear To date');
		expect(body).toContain('Last 30 days');
		expect(body).toContain('Last 90 days');
		expect(body).toContain('Show this period');
		// Active "This year" preset is the ONLY pressed preset even in December (when Last 12 months
		// shares identical hydrated dates).
		const pressedButtons = body.match(/aria-pressed="true"/g) ?? [];
		expect(pressedButtons).toHaveLength(1);
		const thisYearBtn =
			body.match(/<button[^>]*aria-pressed="true"[^>]*>[\s\S]*?This year[\s\S]*?<\/button>/)?.[0] ??
			'';
		expect(thisYearBtn).toContain('This year');
		// Calendar opens to January 2026 with Jan 1 marked as selection start.
		expect(body).toMatch(/<option value="1"[^>]*selected/);
		expect(body).toMatch(/<option value="2026"[^>]*selected/);
		expect(body).toContain('data-value="2026-01-01"');
	});

	it('hydrates compact YYYY-MM URL bounds into exact first and last day of the month', () => {
		const { body } = render(PeriodPicker, {
			props: {
				from: '2024-02',
				to: '2024-02',
				booking: true,
				today: '2026-12-07',
				onapply: () => {},
				onbooking: () => {}
			}
		});

		expect(body).toContain('value="2024-02-01"');
		expect(body).toContain('value="2024-02-29"');
		expect(body).toMatch(/<input[^>]*type="checkbox"[^>]*checked/);
		expect(body).toMatch(/<option value="2"[^>]*selected/);
		expect(body).toMatch(/<option value="2024"[^>]*selected/);
	});

	it('supports open-ended from-only and to-only bounds with targeted clear controls', () => {
		const fromOnly = render(PeriodPicker, {
			props: {
				from: '2026-09-01',
				to: '',
				booking: false,
				today: '2026-12-07',
				onapply: () => {},
				onbooking: () => {}
			}
		}).body;
		expect(fromOnly).toContain('value="2026-09-01"');
		expect(fromOnly).toContain('Clear From date');
		expect(fromOnly).not.toContain('Clear To date');

		const toOnly = render(PeriodPicker, {
			props: {
				from: '',
				to: '2026-09-30',
				booking: false,
				today: '2026-12-07',
				onapply: () => {},
				onbooking: () => {}
			}
		}).body;
		expect(toOnly).toContain('value="2026-09-30"');
		expect(toOnly).not.toContain('Clear From date');
		expect(toOnly).toContain('Clear To date');
		expect(toOnly).toMatch(/<option value="9"[^>]*selected/);
		expect(toOnly).toContain('data-bound-end=""');

		const empty = render(PeriodPicker, {
			props: {
				from: '',
				to: '',
				booking: false,
				today: '2026-12-07',
				onapply: () => {},
				onbooking: () => {}
			}
		}).body;
		expect(empty).not.toContain('Clear From date');
		expect(empty).not.toContain('Clear To date');
		expect(empty).toMatch(/<option value="12"[^>]*selected/);
	});

	it('renders localized Italian presets, labels, placeholders, and calendar controls', () => {
		setLanguage('it');
		const { body } = render(PeriodPicker, {
			props: {
				from: '2026-12',
				to: '2026-12',
				booking: false,
				today: '2026-12-07',
				onapply: () => {},
				onbooking: () => {}
			}
		});

		expect(body).toContain('Questo mese');
		expect(body).toContain('Mese scorso');
		expect(body).toContain('Ultimi 30 giorni');
		expect(body).toContain('Ultimi 90 giorni');
		expect(body).toContain('Ultimi 12 mesi');
		expect(body).toContain('Quest’anno');
		expect(body).toContain('Anno scorso');
		expect(body).toContain('placeholder="AAAA-MM-GG"');
		expect(body).toContain('Cancella data iniziale');
		expect(body).toContain('Cancella data finale');
		expect(body).toContain('Per data contabile (come sugli estratti)');
		expect(body).toContain('Applica periodo');
		expect(body).toContain('Mese precedente');
		expect(body).toContain('Mese successivo');
	});

	it('wires FilterChip with optional contentClass, collisionPadding, and overscroll containment', () => {
		const chipSource = readFileSync(new URL('./FilterChip.svelte', import.meta.url), 'utf8');
		const filtersSource = readFileSync(new URL('./Filters.svelte', import.meta.url), 'utf8');

		expect(chipSource).toContain('contentClass?: string');
		expect(chipSource).toContain('collisionPadding={12}');
		expect(chipSource).toContain('overscroll-contain');
		expect(filtersSource).toContain('<PeriodPicker');
		expect(filtersSource).toContain('contentClass=');
	});
});
