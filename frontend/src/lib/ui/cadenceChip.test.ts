import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import CadenceChip from './CadenceChip.svelte';

afterEach(() => {
	setLanguage('en');
});

describe('CadenceChip.svelte rendering', () => {
	it('renders unified brand pill styling for monthly and yearly cadences in English and Italian', () => {
		const monthlyEn = render(CadenceChip, { props: { every: 'monthly' } }).body;
		expect(monthlyEn).toContain('border-brand/20');
		expect(monthlyEn).toContain('bg-brand-soft');
		expect(monthlyEn).toContain('text-brand');
		expect(monthlyEn).toContain('px-2');
		expect(monthlyEn).toContain('Monthly');
		expect(monthlyEn).toContain('title="Comes back every month"');
		expect(monthlyEn).not.toContain('sr-only');

		const yearlyEn = render(CadenceChip, { props: { every: 'yearly' } }).body;
		expect(yearlyEn).toContain('Yearly');
		expect(yearlyEn).toContain('title="Comes back every year"');

		setLanguage('it');
		const monthlyIt = render(CadenceChip, { props: { every: 'monthly' } }).body;
		expect(monthlyIt).toContain('Mensile');
		expect(monthlyIt).toContain('title="Ricorrente ogni mese"');

		const yearlyIt = render(CadenceChip, { props: { every: 'yearly' } }).body;
		expect(yearlyIt).toContain('Annuale');
		expect(yearlyIt).toContain('title="Ricorrente ogni anno"');
	});

	it('supports compact narrow-screen text hiding and custom class pass-through', () => {
		const { body } = render(CadenceChip, {
			props: { every: 'monthly', compact: true, class: 'justify-self-end md:row-span-2' }
		});
		expect(body).toContain('px-1.5 sm:px-2');
		expect(body).toContain('sr-only sm:not-sr-only');
		expect(body).toContain('justify-self-end md:row-span-2');
		expect(body).toContain('Monthly');
	});
});
