import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { KnownMerchant } from '#lib/types.js';
import MerchantPicker from './MerchantPicker.svelte';
import { fold, narrow, offered, tokenizeText, typedName } from './merchants.js';

afterEach(() => {
	setLanguage('en');
});

const known = (...names: string[]): KnownMerchant[] =>
	names.map((name, index) => ({
		name,
		spent: String(1000 - index * 100),
		count: 1,
		last: '2026-08-01'
	}));

const names = (merchants: { name: string }[]) => merchants.map((merchant) => merchant.name);

describe('the merchants the chip offers', () => {
	const merchants = known(
		'Hotel Adler',
		'KONSUM ZUERICH',
		'Coop Bern',
		'Café Zürich',
		'Coop Pronto'
	);

	it('lists them all, the largest first, until something is typed', () => {
		expect(names(narrow(merchants, ''))).toEqual(names(merchants));
		expect(names(narrow(merchants, '   '))).toEqual(names(merchants));
		expect(names(narrow(merchants, '', 2))).toEqual(['Hotel Adler', 'KONSUM ZUERICH']);
	});

	it('narrows them to the names that hold every word typed, whatever the case', () => {
		expect(names(narrow(merchants, 'coop'))).toEqual(['Coop Bern', 'Coop Pronto']);
		expect(names(narrow(merchants, 'bern  COOP'))).toEqual(['Coop Bern']);
		expect(narrow(merchants, 'migros')).toEqual([]);
	});

	it('puts a name that starts with what is typed first, then one with a word that does', () => {
		const shops = known('Bäckerei Zur Ecke', 'Zurich Insurance', 'Hotel Zurlinden', 'Café Zürich');
		expect(names(narrow(shops, 'zur'))).toEqual([
			'Zurich Insurance',
			'Bäckerei Zur Ecke',
			'Hotel Zurlinden',
			'Café Zürich'
		]);
		expect(names(narrow(shops, 'ich'))).toEqual(['Zurich Insurance', 'Café Zürich']);
	});

	it('leaves accents out of the comparison', () => {
		expect(names(narrow(merchants, 'cafe zurich'))).toEqual(['Café Zürich']);
		expect(fold('  Café   ZÜRICH ')).toBe('cafe zurich');
	});

	it('lists no more than asked', () => {
		const many = known(...Array.from({ length: 80 }, (_, n) => `Shop ${'abcdefghij'[n % 10]}${n}`));
		expect(narrow(many, 'shop')).toHaveLength(50);
		expect(narrow(many, 'shop', 5)).toHaveLength(5);
	});
});

describe('the merchants sent', () => {
	it('are those with figures first, then those named alone, all of them found by typing', () => {
		const all = offered({
			currency: 'CHF',
			since: '2025-09-01',
			through: '2026-08-31',
			merchants: known('Coop Bern'),
			others: ['Jelmoli', 'Coop Pronto'],
			errors: []
		});
		expect(all).toEqual([...known('Coop Bern'), { name: 'Jelmoli' }, { name: 'Coop Pronto' }]);
		expect(names(narrow(all, 'coop'))).toEqual(['Coop Bern', 'Coop Pronto']);
		expect(typedName(all, 'jelmoli')).toBeNull();
		expect(offered(null)).toEqual([]);
	});
});

describe('what is typed, as a merchant of its own', () => {
	const merchants = known('Coop Bern', 'Café Zürich');

	it('is offered with its spaces tidied when no merchant known has that name', () => {
		expect(typedName(merchants, '  Coop   Basel ')).toBe('Coop Basel');
		expect(typedName([], 'Jelmoli')).toBe('Jelmoli');
	});

	it('is not offered when it is nothing or a merchant known', () => {
		expect(typedName(merchants, '  ')).toBeNull();
		expect(typedName(merchants, 'coop  BERN')).toBeNull();
		expect(typedName(merchants, 'Cafe Zurich')).toBeNull();
	});
});

describe('shared text tokenization and MerchantPicker accessibility', () => {
	it('tokenizes text across spaces and /, &, - separators while folding accents', () => {
		expect(tokenizeText('Crédit Agricole / Wise-EUR & Co')).toEqual([
			'credit',
			'agricole',
			'wise',
			'eur',
			'co'
		]);
		expect(tokenizeText('   ')).toEqual([]);
		expect(tokenizeText('/ & -')).toEqual([]);
	});

	it('clamps MerchantPicker list height, adds an accessible clear button, and avoids label-wrapped buttons', () => {
		const pickerSource = readFileSync(new URL('./MerchantPicker.svelte', import.meta.url), 'utf8');
		const markup = pickerSource.slice(pickerSource.indexOf('</script>'));

		expect(pickerSource).toContain('--bits-popover-content-available-height');
		expect(pickerSource).toContain('min-h-0 flex-1 overflow-y-auto overscroll-contain');
		expect(pickerSource).not.toContain('max-h-72');
		expect(pickerSource).toContain("t('transactions.pickerClearSearch')");
		expect(pickerSource).toContain('size-11');
		expect(pickerSource).toContain('sm:size-7');
		expect(pickerSource).toContain('focusIfFinePointer');
		expect(pickerSource).toContain("event.key === 'Enter'");
		expect(pickerSource).toContain('event.stopPropagation()');
		expect(pickerSource).toContain('focus-visible:outline-none');
		expect(pickerSource).toContain('focus-visible:ring-2');
		expect(pickerSource).toContain('focus-visible:ring-focus');
		expect(pickerSource).toContain('motion-reduce:transition-none');
		expect(markup).not.toMatch(/<label[\s>]/);

		const load = () =>
			new Promise<never>(() => {
				// stay pending in SSR
			});
		const enBody = render(MerchantPicker, {
			props: { current: '', load, onpick: () => {} }
		}).body;
		expect(enBody).toContain('placeholder="Who was paid…"');
		expect(enBody).toContain('aria-label="Who was paid, as the cash flow names them"');
		expect(enBody).not.toContain('aria-label="Clear search"');

		setLanguage('it');
		const itBody = render(MerchantPicker, {
			props: { current: '', load, onpick: () => {} }
		}).body;
		expect(itBody).toContain('placeholder="Cerca esercente…"');
		expect(itBody).toContain('aria-label="Esercente o beneficiario"');
	});
});
