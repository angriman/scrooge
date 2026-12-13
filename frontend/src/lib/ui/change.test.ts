import { createRawSnippet } from 'svelte';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import Change from './Change.svelte';
import HeroHeader from './HeroHeader.svelte';
import Performance from './Performance.svelte';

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

describe('Performance.svelte rendering', () => {
	it('colors the percent pill from its own sign independently of amount direction', () => {
		const mixed = render(Performance, {
			props: { amount: '-250.00', percent: '8.4', size: 'compact', suffix: 'this year' }
		}).body;
		expect(mixed).toContain('text-loss');
		expect(mixed).toContain('−250');
		expect(mixed).toContain('bg-gain-soft text-gain');
		expect(mixed).toContain('+8.4%');
		expect(mixed).toContain('this year');

		const inverse = render(Performance, {
			props: { amount: '400.00', percent: '-1.5', size: 'compact' }
		}).body;
		expect(inverse).toContain('text-gain');
		expect(inverse).toContain('+400');
		expect(inverse).toContain('bg-loss-soft text-loss');
		expect(inverse).toContain('−1.5%');

		const flatPct = render(Performance, {
			props: { amount: '100.00', percent: '0.0', size: 'compact' }
		}).body;
		expect(flatPct).toContain('bg-sunken text-ink-secondary');
		expect(flatPct).toContain('+0.0%');
	});

	it('supports custom emptyText and inline extra snippet', () => {
		const extra = createRawSnippet(() => ({
			render: () => '<span data-extra>extra note</span>'
		}));
		const emptyCustom = render(Performance, {
			props: { amount: null, percent: null, size: 'compact', emptyText: 'cost not known', extra }
		}).body;
		expect(emptyCustom).toContain('cost not known');
		expect(emptyCustom).not.toContain('shorter');
		expect(emptyCustom).toContain('data-extra');
	});
});

describe('HeroHeader.svelte rendering', () => {
	it('renders hero and section prominences, heading tags, fixedHeight grid, and null value fallback', () => {
		const hero = render(HeroHeader, {
			props: {
				id: 'net-worth',
				title: 'Household net worth',
				value: '35248.40',
				currency: 'EUR',
				amount: '1200.00',
				percent: '3.5',
				suffix: 'past year',
				asideText: 'As of 2 Dec 2026',
				asideTitle: 'Detailed tooltip',
				fixedHeight: true
			}
		}).body;
		expect(hero).toContain('<h1 id="net-worth"');
		expect(hero).toContain('text-hero');
		expect(hero).toContain('sm:h-[7.75rem]');
		expect(hero).toContain('title="Detailed tooltip"');
		expect(hero).toContain('As of 2 Dec 2026');
		expect(hero).toContain('35’248');

		const section = render(HeroHeader, {
			props: {
				id: 'securities',
				headingTag: 'h2',
				prominence: 'section',
				title: 'Household securities',
				value: null,
				currency: 'EUR',
				amount: null,
				percent: null,
				emptyText: '–'
			}
		}).body;
		expect(section).toContain('<h2 id="securities"');
		expect(section).toContain('text-figure');
		expect(section).not.toContain('sm:h-[7.75rem]');
		expect(section).toContain('–');

		const asideExtra = createRawSnippet(() => ({
			render: () => '<button type="button" aria-label="Refresh market prices">R</button>'
		}));
		const withAsideExtra = render(HeroHeader, {
			props: {
				id: 'net-worth',
				headingTag: 'h2',
				title: 'Net worth',
				value: '1000.00',
				currency: 'CHF',
				amount: '10.00',
				percent: '1.0',
				asideText: 'As of 2 Dec 2026',
				asideExtra,
				fixedHeight: true
			}
		}).body;
		expect(withAsideExtra).toContain('[grid-area:when]');
		expect(withAsideExtra).toContain('sm:flex-nowrap sm:justify-end');
		expect(withAsideExtra).toContain('As of 2 Dec 2026');
		expect(withAsideExtra).toContain('aria-label="Refresh market prices"');
	});

	it('renders responsive top controls bar and deltaExtra when controls snippet is passed', () => {
		const controls = createRawSnippet(() => ({
			render: () => '<button type="button">Filter</button>'
		}));
		const deltaExtra = createRawSnippet(() => ({
			render: () => '<button type="button" aria-label="TWR info">i</button>'
		}));
		const { body } = render(HeroHeader, {
			props: {
				id: 'portfolio-performance',
				title: 'Household portfolio',
				value: '27219',
				currency: 'EUR',
				places: 0,
				amount: '4838',
				percent: '26.0',
				suffix: 'Time-weighted return, this year',
				controls,
				deltaExtra
			}
		});
		expect(body).toContain('data-hero-header');
		expect(body).toContain('lg:h-9 lg:flex-nowrap');
		expect(body).toContain('motion-reduce:transition-none');
		expect(body).toContain('>Filter</button>');
		expect(body).toContain('aria-label="TWR info"');
		expect(body).toContain('+4’838');
		expect(body).toContain('+26.0%');
	});
});
