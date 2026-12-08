import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setCurrencyDisplay } from '#lib/format/currency.svelte.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Attention, PriceFreshness, RecurringChange } from '#lib/types.js';
import Notices from './Notices.svelte';
import { changeText, folded, noticeLines, type NoticeLinks } from './notices.js';

afterEach(() => {
	setCurrencyDisplay('symbol');
	setLanguage('en');
});

const links: NoticeLinks = {
	importing: (owner) => `/import?owner=${owner}`,
	checks: '/accounts#checks',
	investments: '/investments',
	transactions: (query) => `/transactions?${new URLSearchParams(query)}`
};

const nothing: Attention = {
	staged: [],
	behind: [],
	differ: 0,
	currency: 'CHF',
	unmatched: 'Uncategorized',
	uncategorised: [],
	recurring: [],
	errors: []
};

const payment = (fields: Partial<RecurringChange>): RecurringChange => ({
	id: 's1',
	name: 'Streamio',
	account: 'Migros',
	owner: 'Lukas',
	every: 'monthly',
	kind: 'up',
	change: '2.00',
	since: '2026-09-03',
	alone: true,
	...fields
});

const household = { onePerson: false, readOnly: false };
const onePerson = { onePerson: true, readOnly: false };

describe('what needs a look', () => {
	it('is nothing when nothing waits', () => {
		expect(noticeLines(nothing, household, links)).toEqual([]);
	});

	it('keeps the statements first, then the rows to categorise and the payments', () => {
		const lines = noticeLines(
			{
				...nothing,
				staged: [{ owner: 'Anna', count: 2 }],
				behind: [
					{
						owner: 'Lukas',
						account: 'Swisscard',
						label: 'Swisscard',
						committed: '2026-09-30'
					}
				],
				differ: 1,
				uncategorised: [{ owner: 'Anna', count: 3 }],
				recurring: [payment({}), payment({ id: 'g1', name: 'Gymly', kind: 'new', change: '50.00' })]
			},
			household,
			links
		);
		expect(lines.map((line) => [line.kind, line.tone, line.text])).toEqual([
			['staged', 'waiting', '2 statements of Anna are staged and not yet counted.'],
			[
				'behind',
				'caution',
				'Lukas’s Swisscard statements end on 30 Sep 2026, over a month before the others.'
			],
			['differ', 'caution', '1 balance differs from what the statements say.'],
			['uncategorised', 'waiting', '3 rows of Anna are still in Uncategorized.'],
			['up', 'caution', 'Lukas’s Streamio costs 2.00 Fr. more a month since 3 Sep.'],
			['new', 'waiting', 'Lukas’s Gymly is a new payment: 50.00 Fr. a month since 3 Sep.']
		]);
		expect(new Set(lines.map((line) => line.key)).size).toBe(lines.length);
	});

	it('opens the rows to categorise and a payment’s rows, of their own person', () => {
		const lines = noticeLines(
			{
				...nothing,
				uncategorised: [{ owner: 'Anna', count: 1 }],
				recurring: [payment({})]
			},
			onePerson,
			links
		);
		expect(lines.map((line) => [line.text, line.action])).toEqual([
			[
				'1 row is still in Uncategorized.',
				{
					label: 'Categorise',
					href: '/transactions?category=Uncategorized&owner=Anna'
				}
			],
			[
				'Streamio costs 2.00 Fr. more a month since 3 Sep.',
				{
					label: 'See payments',
					href: '/transactions?merchant=Streamio&account=Migros&owner=Lukas'
				}
			]
		]);
	});

	it('falls back to localized Uncategorized when unmatched is unset', () => {
		const enLines = noticeLines(
			{
				...nothing,
				unmatched: null,
				uncategorised: [{ owner: 'Anna', count: 2 }]
			},
			onePerson,
			links
		);
		expect(enLines.map((line) => [line.text, line.action])).toEqual([
			[
				'2 rows are still in Uncategorized.',
				{
					label: 'Categorise',
					href: '/transactions?category=Uncategorized&owner=Anna'
				}
			]
		]);

		setLanguage('it');
		const itLines = noticeLines(
			{
				...nothing,
				unmatched: null,
				uncategorised: [{ owner: 'Anna', count: 2 }]
			},
			onePerson,
			links
		);
		expect(itLines.map((line) => [line.text, line.action])).toEqual([
			[
				'2 movimenti sono ancora in Non classificato.',
				{
					label: 'Categorizza',
					href: '/transactions?category=Non+classificato&owner=Anna'
				}
			]
		]);

		expect(
			noticeLines({ ...nothing, unmatched: null, uncategorised: [] }, onePerson, links)
		).toEqual([]);
	});

	it('says what changed, or only that it did when a rate is missing', () => {
		expect(changeText(payment({ every: 'yearly', change: '1200' }), 'EUR', true)).toBe(
			'Streamio costs 1’200.00 € more a year since 3 Sep.'
		);
		expect(changeText(payment({ every: 'monthly', change: '15' }), 'USD', true)).toBe(
			'Streamio costs 15.00 $ more a month since 3 Sep.'
		);
		expect(changeText(payment({ every: 'monthly', change: '9.99' }), 'GBP', true)).toBe(
			'Streamio costs 9.99 £ more a month since 3 Sep.'
		);
		expect(changeText(payment({ every: 'monthly', change: '500' }), 'JPY', true)).toBe(
			'Streamio costs 500.00 ¥ more a month since 3 Sep.'
		);
		setCurrencyDisplay('code');
		expect(changeText(payment({ every: 'monthly', change: '15' }), 'USD', true)).toBe(
			'Streamio costs 15.00 USD more a month since 3 Sep.'
		);
		expect(changeText(payment({ every: 'monthly', change: '2' }), 'CHF', true)).toBe(
			'Streamio costs 2.00 CHF more a month since 3 Sep.'
		);
		setCurrencyDisplay('symbol');
		expect(changeText(payment({ change: null }), 'EUR', true)).toBe(
			'Streamio costs more since 3 Sep.'
		);
		expect(changeText(payment({ kind: 'new', change: null }), 'EUR', true)).toBe(
			'Streamio is a new payment since 3 Sep.'
		);
	});

	it('keeps to five lines, the rest behind one that says how many more', () => {
		expect(folded([1, 2, 3, 4, 5])).toEqual({
			shown: [1, 2, 3, 4, 5],
			more: 0
		});
		expect(folded([1, 2, 3, 4, 5, 6])).toEqual({
			shown: [1, 2, 3, 4],
			more: 2
		});
		expect(folded([1, 2, 3], 2)).toEqual({ shown: [1], more: 2 });
	});

	it('opens no payment whose name other payees share, and only shows rows on a copy', () => {
		const lines = noticeLines(
			{
				...nothing,
				uncategorised: [{ owner: 'Anna', count: 1 }],
				recurring: [payment({ alone: false })]
			},
			{ onePerson: true, readOnly: true },
			links
		);
		expect(lines.map((line) => line.action?.label)).toEqual(['See them', undefined]);
	});

	it('keys each payment by its id, even when two share a name', () => {
		const lines = noticeLines(
			{ ...nothing, recurring: [payment({}), payment({ id: 's2' })] },
			onePerson,
			links
		);
		expect(lines.map((line) => line.key)).toEqual(['recurring|s1', 'recurring|s2']);
	});

	it('lists no payments when they were not asked for', () => {
		expect(noticeLines({ ...nothing, recurring: null }, onePerson, links)).toEqual([]);
	});

	it('localizes notice sentences and actions in Italian', () => {
		setLanguage('it');
		try {
			const lines = noticeLines(
				{
					...nothing,
					staged: [{ owner: 'Anna', count: 2 }],
					behind: [
						{
							owner: 'Lukas',
							account: 'Swisscard',
							label: 'Swisscard',
							committed: '2026-09-30'
						}
					],
					recurring: [payment({})]
				},
				household,
				links
			);
			expect(lines.map((line) => line.text)).toEqual([
				'2 estratti di Anna sono in attesa e non ancora conteggiati.',
				'Gli estratti di Swisscard di Lukas terminano il 30 Set 2026, oltre un mese prima degli altri.',
				'Streamio di Lukas costa 2.00 Fr. in più al mese dal 3 Set.'
			]);
			expect(changeText(payment({ every: 'yearly', change: '1200' }), 'EUR', true)).toBe(
				'Streamio costa 1’200.00 € in più all’anno dal 3 Set.'
			);
			expect(lines[0].action?.label).toBe('Conferma');
		} finally {
			setLanguage('en');
		}
	});

	it('surfaces missing cost basis notice in English and Italian and adapts to read-only mode', () => {
		const one = noticeLines({ ...nothing, unknown_cost: 1 }, onePerson, links);
		expect(one).toEqual([
			{
				key: 'missing_cost',
				kind: 'missing_cost',
				tone: 'caution',
				text: '1 position is missing a cost basis.',
				action: { label: 'Set cost basis', href: '/investments' }
			}
		]);
		const manyReadOnly = noticeLines(
			{ ...nothing, unknown_cost: 3 },
			{ onePerson: true, readOnly: true },
			links
		);
		expect(manyReadOnly[0]).toMatchObject({
			text: '3 positions are missing a cost basis.',
			action: { label: 'See them', href: '/investments' }
		});

		setLanguage('it');
		const itMany = noticeLines({ ...nothing, unknown_cost: 2 }, onePerson, links);
		expect(itMany[0]).toMatchObject({
			text: 'A 2 posizioni manca il costo di carico.',
			action: { label: 'Imposta costo di carico', href: '/investments' }
		});
	});

	it('omits /import actions for behind and staged notices in read-only mode across EN and IT', () => {
		const attention: Attention = {
			...nothing,
			staged: [{ owner: 'Anna', count: 1 }],
			behind: [
				{
					owner: 'Lukas',
					account: 'Swisscard',
					label: 'Swisscard',
					committed: '2026-09-30'
				}
			],
			unknown_cost: 1,
			uncategorised: [{ owner: 'Anna', count: 2 }]
		};

		const editable = noticeLines(attention, household, links);
		expect(editable.find((line) => line.kind === 'staged')?.action).toEqual({
			label: 'Commit them',
			href: '/import?owner=Anna'
		});
		expect(editable.find((line) => line.kind === 'behind')?.action).toEqual({
			label: 'Import',
			href: '/import?owner=Lukas'
		});

		const readOnly = noticeLines(attention, { onePerson: false, readOnly: true }, links);
		expect(readOnly.find((line) => line.kind === 'staged')?.action).toBeUndefined();
		expect(readOnly.find((line) => line.kind === 'behind')?.action).toBeUndefined();
		expect(readOnly.find((line) => line.kind === 'missing_cost')?.action).toEqual({
			label: 'See them',
			href: '/investments'
		});
		expect(readOnly.find((line) => line.kind === 'uncategorised')?.action).toEqual({
			label: 'See them',
			href: '/transactions?category=Uncategorized&owner=Anna'
		});

		setLanguage('it');
		const itEditable = noticeLines(attention, household, links);
		expect(itEditable.find((line) => line.kind === 'behind')?.action).toEqual({
			label: 'Importa',
			href: '/import?owner=Lukas'
		});
		const itReadOnly = noticeLines(attention, { onePerson: false, readOnly: true }, links);
		expect(itReadOnly.find((line) => line.kind === 'behind')?.action).toBeUndefined();
		expect(itReadOnly.find((line) => line.kind === 'staged')?.action).toBeUndefined();
	});

	it('adapts behind notice copy to monthly, quiet, and slower non-monthly cadence in EN and IT', () => {
		const attention: Attention = {
			...nothing,
			behind: [
				{
					owner: 'Lukas',
					account: 'Swisscard',
					label: 'Swisscard statement',
					committed: '2026-09-30',
					quiet: false,
					monthly: true
				},
				{
					owner: 'Lukas',
					account: 'Revolut',
					label: 'Revolut account statement',
					committed: '2026-02-28',
					quiet: true,
					monthly: false
				},
				{
					owner: 'Anna',
					account: 'Finpension 3a',
					label: 'finpension pillar 3a transactions',
					committed: '2025-06-30',
					quiet: false,
					monthly: false
				},
				{
					owner: 'Anna',
					account: 'Legacy',
					label: 'Migros Bank account statement',
					committed: null
				}
			]
		};

		expect(noticeLines(attention, household, links).map((line) => line.text)).toEqual([
			'Lukas’s Swisscard statements end on 30 Sep 2026, over a month before the others.',
			'Lukas’s Revolut statements end on 28 Feb 2026, over half a year before the others.',
			'Anna’s Finpension 3a statements end on 30 Jun 2025, well before the others.',
			'Anna’s Legacy statements end on no day yet, over a month before the others.'
		]);
		expect(noticeLines(attention, onePerson, links).map((line) => line.text)).toEqual([
			'Swisscard statements end on 30 Sep 2026, over a month before the others.',
			'Revolut statements end on 28 Feb 2026, over half a year before the others.',
			'Finpension 3a statements end on 30 Jun 2025, well before the others.',
			'Legacy statements end on no day yet, over a month before the others.'
		]);

		setLanguage('it');
		expect(noticeLines(attention, household, links).map((line) => line.text)).toEqual([
			'Gli estratti di Swisscard di Lukas terminano il 30 Set 2026, oltre un mese prima degli altri.',
			'Gli estratti di Revolut di Lukas terminano il 28 Feb 2026, oltre sei mesi prima degli altri.',
			'Gli estratti di Finpension 3a di Anna terminano il 30 Giu 2025, molto prima degli altri.',
			'Gli estratti di Legacy di Anna terminano il nessuna data, oltre un mese prima degli altri.'
		]);
		expect(noticeLines(attention, onePerson, links).map((line) => line.text)).toEqual([
			'Gli estratti di Swisscard terminano il 30 Set 2026, oltre un mese prima degli altri.',
			'Gli estratti di Revolut terminano il 28 Feb 2026, oltre sei mesi prima degli altri.',
			'Gli estratti di Finpension 3a terminano il 30 Giu 2025, molto prima degli altri.',
			'Gli estratti di Legacy terminano il nessuna data, oltre un mese prima degli altri.'
		]);
	});

	it('surfaces a stale-prices notice with button action only when stale, writable, and enabled', () => {
		const stale: PriceFreshness = {
			latest_price_date: '2026-09-18',
			stale: true,
			missing_count: 2,
			problems: [
				'ACME: the newest close is of 2026-09-18',
				'USD: the newest rate is of 2026-09-18'
			],
			can_fetch: true
		};
		const fresh: PriceFreshness = {
			latest_price_date: '2026-09-30',
			stale: false,
			missing_count: 0,
			problems: [],
			can_fetch: true
		};
		const onfetchprices = () => {};

		// Fresh: completely omitted.
		expect(
			noticeLines(
				nothing,
				{ ...onePerson, priceFreshness: fresh, canFetchPrices: true, onfetchprices },
				links
			)
		).toEqual([]);

		// Read-only or price fetching disabled: omitted.
		expect(
			noticeLines(
				nothing,
				{
					onePerson: true,
					readOnly: true,
					priceFreshness: stale,
					canFetchPrices: true,
					onfetchprices
				},
				links
			)
		).toEqual([]);
		expect(
			noticeLines(
				nothing,
				{ ...onePerson, priceFreshness: stale, canFetchPrices: false, onfetchprices },
				links
			)
		).toEqual([]);

		// Stale & writable: renders one caution notice with button action.
		const lines = noticeLines(
			nothing,
			{ ...onePerson, priceFreshness: stale, canFetchPrices: true, onfetchprices },
			links
		);
		expect(lines).toHaveLength(1);
		expect(lines[0]).toMatchObject({
			key: 'stale_prices',
			kind: 'stale_prices',
			tone: 'caution',
			text: 'Market prices only go up to 18 Sep 2026.',
			action: { label: 'Fetch latest prices', onclick: onfetchprices, busy: false }
		});

		const busy = noticeLines(
			nothing,
			{
				...onePerson,
				priceFreshness: stale,
				canFetchPrices: true,
				fetchingPrices: true,
				onfetchprices
			},
			links
		);
		expect(busy[0].action).toMatchObject({ label: 'Fetching prices…', busy: true });

		// SSR rendering of Notices.svelte: shows button when stale + writable, empty when fresh/read-only.
		const url = new URL('http://127.0.0.1/app');
		const renderedStale = render(Notices, {
			props: {
				attention: nothing,
				onePerson: true,
				readOnly: false,
				priceFreshness: stale,
				canFetchPrices: true,
				onfetchprices,
				url
			}
		}).body;
		expect(renderedStale).toContain('Market prices only go up to 18 Sep 2026.');
		expect(renderedStale).toContain('<button');
		expect(renderedStale).toContain('Fetch latest prices');

		const renderedFresh = render(Notices, {
			props: {
				attention: nothing,
				onePerson: true,
				readOnly: false,
				priceFreshness: fresh,
				canFetchPrices: true,
				onfetchprices,
				url
			}
		}).body;
		expect(renderedFresh).not.toContain('Fetch latest prices');

		const renderedAccounts = render(Notices, {
			props: { attention: nothing, onePerson: true, readOnly: false, url }
		}).body;
		expect(renderedAccounts).not.toContain('Fetch latest prices');

		setLanguage('it');
		const renderedIt = render(Notices, {
			props: {
				attention: nothing,
				onePerson: true,
				readOnly: false,
				priceFreshness: stale,
				canFetchPrices: true,
				onfetchprices,
				url
			}
		}).body;
		expect(renderedIt).toContain('I prezzi di mercato arrivano solo al 18 Set 2026.');
		expect(renderedIt).toContain('Aggiorna prezzi');
	});
});
