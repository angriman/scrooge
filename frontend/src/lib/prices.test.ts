import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { PriceFreshness } from '#lib/types.js';
import {
	fetchLatestPrices,
	overviewErrorAlerts,
	priceFetchFeedback,
	pricesFetchedSummary,
	scopedPath,
	stalePricesNoticeText
} from './prices.js';

afterEach(() => {
	setLanguage('en');
	vi.restoreAllMocks();
});

describe('prices helpers', () => {
	it('formats added closes, FX rates, splits, dividends, and up-to-date copy in EN and IT', () => {
		setLanguage('en');
		expect(pricesFetchedSummary({ closes: 0, rates: 0, splits: 0, dividends: 0, errors: [] })).toBe(
			'Already up to date.'
		);
		expect(pricesFetchedSummary({ closes: 1, rates: 0, splits: 0, dividends: 0, errors: [] })).toBe(
			'Added 1 close.'
		);
		expect(pricesFetchedSummary({ closes: 4, rates: 2, splits: 1, dividends: 3, errors: [] })).toBe(
			'Added 4 closes, 2 FX rates, 1 split and 3 dividends.'
		);
		expect(pricesFetchedSummary({ closes: 0, rates: 1, splits: 2, dividends: 1, errors: [] })).toBe(
			'Added 1 FX rate, 2 splits and 1 dividend.'
		);

		setLanguage('it');
		expect(pricesFetchedSummary({ closes: 0, rates: 0, splits: 0, dividends: 0, errors: [] })).toBe(
			'Già aggiornati.'
		);
		expect(pricesFetchedSummary({ closes: 1, rates: 0, splits: 0, dividends: 0, errors: [] })).toBe(
			'Aggiunti: 1 chiusura.'
		);
		expect(pricesFetchedSummary({ closes: 4, rates: 2, splits: 1, dividends: 3, errors: [] })).toBe(
			'Aggiunti: 4 chiusure, 2 tassi di cambio, 1 frazionamento e 3 dividendi.'
		);
	});

	it('maps fetch outcomes into gain, caution, and loss feedback with ticker details', () => {
		expect(
			priceFetchFeedback({
				ok: true,
				sent: { closes: 0, rates: 0, splits: 0, dividends: 0, errors: [] },
				errors: []
			})
		).toEqual({
			tone: 'gain',
			message: 'Already up to date.'
		});

		expect(
			priceFetchFeedback({
				ok: true,
				sent: { closes: 6, rates: 4, splits: 0, dividends: 0, errors: ['ACME: no prices.'] },
				errors: ['ACME: no prices.']
			})
		).toEqual({
			tone: 'caution',
			message: 'Added 6 closes and 4 FX rates. 1 ticker or currency couldn’t be fetched.',
			details: ['ACME: no prices.']
		});

		expect(
			priceFetchFeedback({
				ok: true,
				sent: { closes: 1, rates: 0, splits: 0, dividends: 0, errors: ['A: err', 'B: err'] },
				errors: ['A: err', 'B: err']
			})
		).toEqual({
			tone: 'caution',
			message: 'Added 1 close. 2 tickers or currencies couldn’t be fetched.',
			details: ['A: err', 'B: err']
		});

		expect(
			priceFetchFeedback({
				ok: true,
				sent: { closes: 0, rates: 0, splits: 0, dividends: 0, errors: ['ACME: no prices.'] },
				errors: ['ACME: no prices.']
			})
		).toEqual({
			tone: 'loss',
			message: 'Couldn’t fetch 1 ticker or currency.',
			details: ['ACME: no prices.']
		});

		expect(
			priceFetchFeedback({
				ok: true,
				sent: { closes: 0, rates: 0, splits: 0, dividends: 0, errors: ['A', 'B'] },
				errors: ['A', 'B']
			})
		).toEqual({
			tone: 'loss',
			message: 'Couldn’t fetch 2 tickers or currencies.',
			details: ['A', 'B']
		});

		expect(
			priceFetchFeedback({
				ok: false,
				sent: null,
				errors: ['Instruments.yaml is malformed.']
			})
		).toEqual({
			tone: 'loss',
			message: 'Instruments.yaml is malformed.'
		});

		expect(priceFetchFeedback({ ok: false, sent: null, errors: [] })).toEqual({
			tone: 'loss',
			message: 'Couldn’t fetch market prices.'
		});
	});

	it('formats stale-prices notice sentences for missing, globally stale, and mixed states in EN and IT', () => {
		const noneStored: PriceFreshness = {
			latest_price_date: null,
			stale: true,
			missing_count: 2,
			problems: ['ACME: no close stored', 'USD: no rate stored'],
			can_fetch: true
		};
		const globallyStale: PriceFreshness = {
			latest_price_date: '2026-09-20',
			stale: true,
			missing_count: 2,
			problems: [
				'ACME: the newest close is of 2026-09-20',
				'USD: the newest rate is of 2026-09-20'
			],
			can_fetch: true
		};
		const stubWithoutProblems: PriceFreshness = {
			latest_price_date: '2026-09-20',
			stale: true,
			missing_count: 2,
			problems: [],
			can_fetch: true
		};
		const mixedOne: PriceFreshness = {
			latest_price_date: '2026-09-30',
			stale: true,
			missing_count: 1,
			problems: ['NEWX: no close stored'],
			can_fetch: true
		};
		const mixedMany: PriceFreshness = {
			latest_price_date: '2026-09-30',
			stale: true,
			missing_count: 2,
			problems: ['NEWX: no close stored', 'OLDX: the newest close is of 2026-08-01'],
			can_fetch: true
		};

		setLanguage('en');
		expect(stalePricesNoticeText(noneStored)).toBe(
			'No market prices or exchange rates are stored yet.'
		);
		expect(stalePricesNoticeText(globallyStale)).toBe('Market prices only go up to 20 Sep 2026.');
		expect(stalePricesNoticeText(stubWithoutProblems)).toBe(
			'Market prices only go up to 20 Sep 2026.'
		);
		expect(stalePricesNoticeText(mixedOne)).toBe(
			'Market prices go up to 30 Sep 2026, with 1 price or rate out of date.'
		);
		expect(stalePricesNoticeText(mixedMany)).toBe(
			'Market prices go up to 30 Sep 2026, with 2 prices or rates out of date.'
		);

		setLanguage('it');
		expect(stalePricesNoticeText(noneStored)).toBe(
			'Nessun prezzo di mercato o tasso di cambio salvato.'
		);
		expect(stalePricesNoticeText(globallyStale)).toBe(
			'I prezzi di mercato arrivano solo al 20 Set 2026.'
		);
		expect(stalePricesNoticeText(mixedOne)).toBe(
			'I prezzi di mercato arrivano al 30 Set 2026, con 1 prezzo o tasso non aggiornato.'
		);
		expect(stalePricesNoticeText(mixedMany)).toBe(
			'I prezzi di mercato arrivano al 30 Set 2026, con 2 prezzi o tassi non aggiornati.'
		);
	});

	it('posts to /api/prices with token, optional compare baselines, and deduplicated errors', async () => {
		const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
			new Response(
				JSON.stringify({
					closes: 4,
					rates: 2,
					splits: 0,
					dividends: 1,
					errors: ['BADD: no prices.', 'BADD: no prices.']
				}),
				{ status: 200, headers: { 'content-type': 'application/json' } }
			)
		);

		const okRes = await fetchLatestPrices('tok-1');
		expect(fetchSpy).toHaveBeenCalledWith(
			'/api/prices',
			expect.objectContaining({
				method: 'POST',
				headers: { 'content-type': 'application/json', 'x-token': 'tok-1' },
				body: '{}'
			})
		);
		expect(okRes).toEqual({
			ok: true,
			sent: {
				closes: 4,
				rates: 2,
				splits: 0,
				dividends: 1,
				errors: ['BADD: no prices.', 'BADD: no prices.']
			},
			errors: ['BADD: no prices.']
		});

		fetchSpy.mockResolvedValueOnce(
			new Response(JSON.stringify({ errors: ['Bad instruments.yaml.'] }), {
				status: 409,
				headers: { 'content-type': 'application/json' }
			})
		);
		const errRes = await fetchLatestPrices('tok-2', { compare: ['sp500'] });
		expect(fetchSpy).toHaveBeenLastCalledWith(
			'/api/prices',
			expect.objectContaining({
				body: JSON.stringify({ compare: ['sp500'] })
			})
		);
		expect(errRes).toEqual({
			ok: false,
			sent: null,
			errors: ['Bad instruments.yaml.']
		});
	});

	it('builds owner/currency scoped paths while dropping unrelated or empty query parameters', () => {
		expect(
			scopedPath('/app', new URL('http://127.0.0.1/app/import?owner=Anna&currency=CHF&range=1y'))
		).toBe('/app?owner=Anna&currency=CHF');
		expect(
			scopedPath(
				'/app/transactions',
				new URL('http://127.0.0.1/app/import?owner=Anna&currency=EUR&by=liquidity')
			)
		).toBe('/app/transactions?owner=Anna&currency=EUR');
		expect(scopedPath('/app', new URL('http://127.0.0.1/app/import?currency=USD'))).toBe(
			'/app?currency=USD'
		);
		expect(scopedPath('/app', new URL('http://127.0.0.1/app/import?owner=&range=6m'))).toBe('/app');
		expect(scopedPath('/app', new URL('http://127.0.0.1/app/import'))).toBe('/app');
	});

	it('deduplicates Overview error alerts and isolates missing-rate alerts from frozen account notes', () => {
		// Frozen account warning alone must never be flagged as missingRates.
		expect(
			overviewErrorAlerts(
				{ errors: [], missing_rates: false },
				{ errors: ['No account is called Rent depot.'], missing_rates: false },
				{ errors: [], missing_rates: false }
			)
		).toEqual([{ message: 'No account is called Rent depot.', missingRates: false }]);

		// Missing rate deduplicated across overview, networth, and month.
		expect(
			overviewErrorAlerts(
				{ errors: ['No exchange rate for JPY.'], missing_rates: true },
				{ errors: ['No exchange rate for JPY.'], missing_rates: true },
				{ errors: ['No exchange rate for JPY.'], missing_rates: true }
			)
		).toEqual([{ message: 'No exchange rate for JPY.', missingRates: true }]);

		// Mixed: frozen_notes coexists with missing rate on worth; only the rate alert gets Fetch prices.
		expect(
			overviewErrorAlerts(
				{ errors: ['No exchange rate for JPY.'], missing_rates: true },
				{
					errors: ['No account is called Rent depot.', 'No exchange rate for JPY.'],
					missing_rates: true
				},
				{ errors: ['No exchange rate for JPY.'], missing_rates: true }
			)
		).toEqual([
			{ message: 'No exchange rate for JPY.', missingRates: true },
			{ message: 'No account is called Rent depot.', missingRates: false }
		]);

		// Worth-only missing_rates still surfaces the Fetch prices action.
		expect(
			overviewErrorAlerts(
				{ errors: [], missing_rates: false },
				{ errors: ['No exchange rate for USD.'], missing_rates: true },
				{ errors: [], missing_rates: false }
			)
		).toEqual([{ message: 'No exchange rate for USD.', missingRates: true }]);
	});
});
