import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { PriceFeedback } from '#lib/prices.js';
import PostCommitNotice from './PostCommitNotice.svelte';

const importPageSource = readFileSync(
	new URL('../../routes/import/+page.svelte', import.meta.url),
	'utf8'
);

afterEach(() => {
	setLanguage('en');
});

function baseProps(overrides: Partial<Parameters<typeof PostCommitNotice>[1]> = {}) {
	return {
		committed: 2,
		overviewHref: '/app?owner=Anna&currency=CHF',
		transactionsHref: '/app/transactions?owner=Anna&currency=CHF',
		canFetchPrices: true,
		fetchingPrices: false,
		priceFeedback: null as PriceFeedback | null,
		onfetchprices: () => {},
		...overrides
	};
}

describe('PostCommitNotice', () => {
	it('renders only the nothing-staged message when committed is 0', () => {
		const html = render(PostCommitNotice, {
			props: baseProps({
				committed: 0,
				priceFeedback: { tone: 'gain', message: 'Already up to date.' }
			})
		}).body;

		expect(html).toContain('Nothing was staged to commit.');
		expect(html).not.toContain('See Overview');
		expect(html).not.toContain('See the transactions');
		expect(html).not.toContain('Fetch latest prices');
		expect(html).not.toContain('Already up to date.');
	});

	it('renders See Overview, See the transactions, and inline Fetch prices in EN and IT', () => {
		setLanguage('en');
		const oneHtml = render(PostCommitNotice, {
			props: baseProps({ committed: 1 })
		}).body;

		expect(oneHtml).toContain('role="status"');
		expect(oneHtml).toContain('1 statement committed: every page counts it now.');
		expect(oneHtml).toContain('href="/app?owner=Anna&amp;currency=CHF"');
		expect(oneHtml).toContain('See Overview');
		expect(oneHtml).toContain('href="/app/transactions?owner=Anna&amp;currency=CHF"');
		expect(oneHtml).toContain('See the transactions');
		expect(oneHtml).toContain('Fetch latest prices');
		expect(oneHtml).toContain('min-h-11');
		expect(oneHtml).toContain('h-11');
		expect(oneHtml).toContain('focus-visible:ring-focus');
		expect(oneHtml).toContain('motion-reduce:transition-none');

		setLanguage('it');
		const manyHtml = render(PostCommitNotice, {
			props: baseProps({
				committed: 3,
				overviewHref: '/app',
				transactionsHref: '/app/transactions'
			})
		}).body;

		expect(manyHtml).toContain('3 estratti confermati: i dati sono stati aggiornati.');
		expect(manyHtml).toContain('href="/app"');
		expect(manyHtml).toContain('Vedi Home');
		expect(manyHtml).toContain('href="/app/transactions"');
		expect(manyHtml).toContain('Vedi i movimenti');
		expect(manyHtml).toContain('Aggiorna prezzi');
	});

	it('hides the Fetch prices button when prices are unavailable or read-only', () => {
		const html = render(PostCommitNotice, {
			props: baseProps({ canFetchPrices: false })
		}).body;

		expect(html).toContain('See Overview');
		expect(html).toContain('See the transactions');
		expect(html).not.toContain('Fetch latest prices');
	});

	it('shows focus-preserving busy state while fetching prices', () => {
		const html = render(PostCommitNotice, {
			props: baseProps({ fetchingPrices: true })
		}).body;

		expect(html).toContain('Fetching prices…');
		expect(html).toContain('aria-busy="true"');
		expect(html).toContain('aria-disabled="true"');
		expect(html).toContain('animate-spin motion-reduce:animate-none');
		expect(html).not.toMatch(/<button\b[^>]*\sdisabled(?==|\s|>)/);
		expect(html).toContain('See Overview');
		expect(html).toContain('See the transactions');
	});

	it('renders gain, caution, and loss price feedback without clearing navigation links', () => {
		const gainHtml = render(PostCommitNotice, {
			props: baseProps({
				priceFeedback: { tone: 'gain', message: 'Added 4 closes and 2 FX rates.' }
			})
		}).body;
		expect(gainHtml).toContain('Added 4 closes and 2 FX rates.');
		expect(gainHtml).toContain('bg-gain-soft');
		expect(gainHtml).toContain('See Overview');
		expect(gainHtml).toContain('See the transactions');

		const upToDateHtml = render(PostCommitNotice, {
			props: baseProps({
				priceFeedback: { tone: 'gain', message: 'Already up to date.' }
			})
		}).body;
		expect(upToDateHtml).toContain('Already up to date.');
		expect(upToDateHtml).toContain('See Overview');
		expect(upToDateHtml).toContain('See the transactions');

		const cautionHtml = render(PostCommitNotice, {
			props: baseProps({
				priceFeedback: {
					tone: 'caution',
					message: 'Added 2 closes. 1 ticker or currency couldn’t be fetched.',
					details: ['ACME: no prices.']
				}
			})
		}).body;
		expect(cautionHtml).toContain('role="alert"');
		expect(cautionHtml).toContain('bg-caution-soft');
		expect(cautionHtml).toContain('Added 2 closes. 1 ticker or currency couldn’t be fetched.');
		expect(cautionHtml).toContain('ACME: no prices.');
		expect(cautionHtml).toContain('[overflow-wrap:anywhere]');
		expect(cautionHtml).toContain('See Overview');
		expect(cautionHtml).toContain('See the transactions');

		const lossHtml = render(PostCommitNotice, {
			props: baseProps({
				priceFeedback: {
					tone: 'loss',
					message: 'Couldn’t fetch market prices.',
					details: ['Network unreachable.']
				}
			})
		}).body;
		expect(lossHtml).toContain('role="alert"');
		expect(lossHtml).toContain('bg-loss-soft');
		expect(lossHtml).toContain('Couldn’t fetch market prices.');
		expect(lossHtml).toContain('Network unreachable.');
		expect(lossHtml).toContain('See Overview');
		expect(lossHtml).toContain('See the transactions');
	});

	it('wires PostCommitNotice, scopedPath, read-only guards, and invalidateAll on /import', () => {
		expect(importPageSource).toContain('<PostCommitNotice');
		expect(importPageSource).toContain("scopedPath(resolve('/'), here())");
		expect(importPageSource).toContain("scopedPath(resolve('/transactions'), here())");
		expect(importPageSource).toContain(
			'const canFetchPrices = $derived(data.session.prices && !data.session.read_only);'
		);
		expect(importPageSource).toContain('fetchLatestPrices(token)');
		expect(importPageSource).toContain('priceFetchFeedback(result)');
		expect(importPageSource).toContain('invalidateAll()');
	});
});
