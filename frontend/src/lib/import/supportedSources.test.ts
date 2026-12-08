import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { SupportedSource } from '#lib/types.js';
import SupportedSources from './SupportedSources.svelte';

const SAMPLE_SOURCES: SupportedSource[] = [
	{
		name: 'migros',
		label: 'Migros Bank account statement',
		group: 'bank',
		formats: ['CSV'],
		ocr: false,
		note_key: null
	},
	{
		name: 'swisscard',
		label: 'Swisscard statement',
		group: 'bank',
		formats: ['PDF', 'CSV'],
		ocr: false,
		note_key: 'swisscard'
	},
	{
		name: 'schwab',
		label: 'Schwab Equity Awards transactions',
		group: 'broker',
		formats: ['CSV'],
		ocr: false,
		note_key: 'schwab'
	},
	{
		name: 'axa',
		label: 'AXA pension certificate',
		group: 'pension',
		formats: ['PDF (OCR)'],
		ocr: true,
		note_key: 'ocr'
	}
];

afterEach(() => {
	setLanguage('en');
});

describe('SupportedSources', () => {
	it('renders grouped institutions, format badges, caveats, and Accounts footer in EN and IT', () => {
		setLanguage('en');
		const enHtml = render(SupportedSources, {
			props: { sources: SAMPLE_SOURCES, ocrAvailable: true, defaultOpen: true }
		}).body;

		expect(enHtml).toMatch(/<details\b[^>]*\bopen(?:\s|>|=)/);
		expect(enHtml).toContain('Supported institutions &amp; formats');
		expect(enHtml).toContain('4 sources');
		expect(enHtml).toContain('Banks &amp; cards');
		expect(enHtml).toContain('Brokers &amp; stock plans');
		expect(enHtml).toContain('Pensions');
		expect(enHtml).toContain('Migros Bank account statement');
		expect(enHtml).toContain('Swisscard statement');
		expect(enHtml).toContain('PDF');
		expect(enHtml).toContain('CSV');
		expect(enHtml).toContain('PDF (OCR)');
		expect(enHtml).toContain('matched automatically against bank card debits');
		expect(enHtml).toContain('Keep the original export filename');
		expect(enHtml).toContain('Scanned PDF read locally offline with Tesseract OCR.');
		expect(enHtml).not.toContain('OCR unavailable');
		expect(enHtml).toContain('Go to Accounts');
		expect(enHtml).toContain('href="/app/accounts"');
		expect(enHtml).toContain('min-h-11');
		expect(enHtml).toContain('focus-visible:ring-focus');
		expect(enHtml).toContain('motion-reduce:transition-none');

		setLanguage('it');
		const itHtml = render(SupportedSources, {
			props: {
				sources: SAMPLE_SOURCES,
				ocrAvailable: true,
				defaultOpen: false,
				accountsHref: '/app/accounts?owner=Lukas'
			}
		}).body;

		expect(itHtml).not.toMatch(/<details\b[^>]*\bopen(?:\s|>|=)/);
		expect(itHtml).toContain('Istituti e formati supportati');
		expect(itHtml).toContain('4 fonti');
		expect(itHtml).toContain('Banche e carte');
		expect(itHtml).toContain('Broker e piani azionari');
		expect(itHtml).toContain('Previdenza');
		expect(itHtml).toContain('Estratto conto Banca Migros');
		expect(itHtml).toContain('abbinati automaticamente agli addebiti bancari');
		expect(itHtml).toContain('Vai a Conti');
		expect(itHtml).toContain('href="/app/accounts?owner=Lukas"');
	});

	it('shows OCR unavailable caution badge only on OCR sources and displays guidance when OCR is missing', () => {
		const html = render(SupportedSources, {
			props: { sources: SAMPLE_SOURCES, ocrAvailable: false, defaultOpen: true }
		}).body;

		const badgeMatches = html.match(/OCR unavailable/g) ?? [];
		expect(badgeMatches).toHaveLength(1);
		expect(html).toContain('bg-caution-soft');
		expect(html).toContain('text-caution');
		expect(html).toContain('Local Tesseract OCR isn’t installed on this server.');

		setLanguage('it');
		const itHtml = render(SupportedSources, {
			props: { sources: SAMPLE_SOURCES, ocrAvailable: false, defaultOpen: true }
		}).body;
		expect(itHtml).toContain('OCR non disponibile');
		expect(itHtml).toContain('Tesseract OCR non è installato su questo server.');
	});

	it('handles unknown sources, unknown note keys, and empty groups safely', () => {
		const futureSources: SupportedSource[] = [
			{
				name: 'future_bank',
				label: 'Future Bank export',
				group: 'bank',
				formats: ['CSV'],
				ocr: false,
				note_key: 'unknown_future_note'
			}
		];
		const html = render(SupportedSources, {
			props: { sources: futureSources, ocrAvailable: false, defaultOpen: true }
		}).body;

		expect(html).toContain('Future Bank export');
		expect(html).toContain('Banks &amp; cards');
		expect(html).not.toContain('Brokers &amp; stock plans');
		expect(html).not.toContain('Pensions');
		expect(html).not.toContain('OCR unavailable');
		expect(html).not.toContain('unknown_future_note');
	});
});
