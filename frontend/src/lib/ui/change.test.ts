import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import Change from './Change.svelte';

afterEach(() => {
	setLanguage('en');
});

describe('Change.svelte rendering', () => {
	it('baseline-aligns positive amount, percent, and label while centering only the arrow SVG', () => {
		const { body } = render(Change, {
			props: { amount: '195.00', percent: '1.2', label: '1Y' }
		});

		expect(body).toContain('inline-flex items-baseline gap-1.5 whitespace-nowrap tabular-nums');
		expect(body).toContain('inline-flex items-baseline gap-0.5 font-medium text-gain');
		expect(body).not.toContain('inline-flex items-center gap-0.5 self-center');
		expect(body).toContain('size-3.5 shrink-0 self-center');
		expect(body).toContain('+195');
		expect(body).toContain('+1.2%');
		expect(body).toContain('1Y');
	});

	it('renders negative changes with semantic loss styling and centered down arrow', () => {
		const { body } = render(Change, {
			props: { amount: '-649.00', percent: '-38.0', class: 'mt-0.5 text-body' }
		});

		expect(body).toContain('mt-0.5 text-body');
		expect(body).toContain('inline-flex items-baseline gap-0.5 font-medium text-loss');
		expect(body).toContain('size-3.5 shrink-0 self-center');
		expect(body).toContain('−649');
		expect(body).toContain('−38.0%');
	});

	it('renders localized muted copy for null and flat changes without arrow icons', () => {
		const nullEn = render(Change, { props: { amount: null, label: '1Y' } }).body;
		expect(nullEn).toContain('text-ink-muted');
		expect(nullEn).toContain('not known');
		expect(nullEn).toContain('1Y');
		expect(nullEn).not.toContain('<svg');

		const flatEn = render(Change, { props: { amount: '0.00', percent: '0.0' } }).body;
		expect(flatEn).toContain('text-ink-muted');
		expect(flatEn).toContain('no change');
		expect(flatEn).not.toContain('<svg');

		setLanguage('it');
		const nullIt = render(Change, { props: { amount: null } }).body;
		expect(nullIt).toContain('non noto');

		const flatIt = render(Change, { props: { amount: '0' } }).body;
		expect(flatIt).toContain('nessuna variazione');
	});
});
