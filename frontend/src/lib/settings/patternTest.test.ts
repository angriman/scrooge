import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import PatternTest from './PatternTest.svelte';
import RuleAccountSelect from './RuleAccountSelect.svelte';

afterEach(() => {
	setLanguage('en');
});

describe('RuleAccountSelect rendering and design invariants', () => {
	it('renders an accessible button trigger with Any account placeholder when unset', () => {
		const { body } = render(RuleAccountSelect, {
			props: {
				id: 'rule-account',
				value: '',
				accounts: ['Migros', 'Revolut CHF'],
				label: 'Account',
				class: 'w-full'
			}
		});

		expect(body).not.toContain('<select');
		expect(body).not.toContain('<datalist');
		expect(body).toContain('<button');
		expect(body).toContain('id="rule-account"');
		expect(body).toContain('aria-label="Account"');
		expect(body).toContain('aria-haspopup="dialog"');
		expect(body).toContain('Any account');
		expect(body).toContain('h-11');
		expect(body).toContain('sm:h-8');
		expect(body).toContain('focus-visible:ring-2');
		expect(body).toContain('focus-visible:ring-focus');
		expect(body).toContain('text-ink-secondary');
		expect(body).not.toContain('border-brand/50');
	});

	it('renders active styling for selected or custom pre-import accounts and supports Italian', () => {
		const active = render(RuleAccountSelect, {
			props: {
				value: 'Neon CHF',
				accounts: ['Migros'],
				label: 'Account',
				disabled: true
			}
		}).body;
		expect(active).toContain('Neon CHF');
		expect(active).toContain('border-brand/50');
		expect(active).toContain('disabled=""');

		setLanguage('it');
		const italian = render(RuleAccountSelect, {
			props: {
				value: '',
				accounts: ['Migros'],
				label: 'Conto'
			}
		}).body;
		expect(italian).toContain('Tutti i conti');
		expect(italian).toContain('aria-label="Conto"');
	});

	it('enforces Bits UI Popover + Command portal, z-[60], mobile touch, and focus hygiene', () => {
		const source = readFileSync(new URL('./RuleAccountSelect.svelte', import.meta.url), 'utf8');
		const popoverSource = readFileSync(
			new URL('../ui/ComboboxPopover.svelte', import.meta.url),
			'utf8'
		);

		expect(source).not.toContain('<datalist');
		expect(source).toContain('ComboboxPopover');
		expect(source).toContain('Command.Root');
		expect(source).toContain('Command.Input');
		expect(source).toContain('Command.List');
		expect(source).toContain('overscroll-contain');
		expect(source).toContain('h-11');
		expect(source).toContain('sm:h-8');
		expect(source).toContain('size-11');
		expect(source).toContain('sm:size-7');
		expect(source).toContain('motion-reduce:transition-none');

		expect(popoverSource).toContain('Popover.Root');
		expect(popoverSource).toContain('Popover.Portal');
		expect(popoverSource).toContain('Popover.Content');
		expect(popoverSource).toContain('z-[60]');
		expect(popoverSource).toContain('max-w-[calc(100vw-1.5rem)]');
		expect(popoverSource).toContain('isCoarsePointer');
		expect(popoverSource).toContain('onOpenAutoFocus');
		expect(popoverSource).toContain('onCloseAutoFocus');
		expect(popoverSource).toContain('onEscapeKeydown');
		expect(popoverSource).toContain('enclosingLabel.control === triggerRef');
	});
});

describe('PatternTest standalone and embedded account selector', () => {
	it('renders the searchable account selector in standalone rule mode in English and Italian', () => {
		const body = render(PatternTest, {
			props: {
				mode: 'rule',
				token: 'tok',
				accounts: ['Migros', 'Revolut CHF'],
				account: 'Revolut CHF'
			}
		}).body;

		expect(body).toContain('Pattern to try');
		expect(body).toContain('Money');
		expect(body).toContain('Account');
		expect(body).toContain('Revolut CHF');
		expect(body).not.toContain('<datalist');

		const unset = render(PatternTest, {
			props: {
				mode: 'rule',
				token: 'tok',
				accounts: ['Migros']
			}
		}).body;
		expect(unset).toContain('Any account');

		setLanguage('it');
		const italian = render(PatternTest, {
			props: {
				mode: 'rule',
				token: 'tok',
				accounts: ['Migros']
			}
		}).body;
		expect(italian).toContain('Conto');
		expect(italian).toContain('Tutti i conti');
	});

	it('omits the account selector in person mode and embedded mode', () => {
		const personBody = render(PatternTest, {
			props: {
				mode: 'person',
				token: 'tok',
				accounts: ['Migros']
			}
		}).body;
		expect(personBody).not.toContain('Any account');
		expect(personBody).toContain('Sample text');

		const embeddedBody = render(PatternTest, {
			props: {
				mode: 'rule',
				embedded: true,
				token: 'tok',
				accounts: ['Migros']
			}
		}).body;
		expect(embeddedBody).not.toContain('<form');
		expect(embeddedBody).not.toContain('Any account');
	});
});
