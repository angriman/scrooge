import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { PriceFreshness, PricesStatus, Session } from '#lib/types.js';
import {
	addedPricesCount,
	checkPrices,
	createPriceSync,
	didBackgroundRefreshAddData,
	fetchLatestPrices,
	fetchPricesStatus,
	overviewErrorAlerts,
	priceFetchFeedback,
	pricesAutoRefreshLabel,
	pricesFetchedSummary,
	scopedPath,
	SESSION_NUDGE_STORAGE_KEY,
	stalePricesNoticeText,
	updateMarketDataSettings
} from './prices.js';

afterEach(() => {
	setLanguage('en');
	vi.useRealTimers();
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

	it('fetches status, nudges check endpoint, updates market-data settings, and formats auto-refresh labels', async () => {
		const statusPayload: PricesStatus = {
			refreshing: false,
			auto_refresh: true,
			refresh_interval: '6h',
			auto_logos: true,
			editable: true,
			can_fetch: true,
			latest_day: '2026-10-11',
			stale: false,
			last_checked_at: '2026-10-12T09:00:00Z',
			last_succeeded_at: '2026-10-12T09:00:00Z',
			last_error: null,
			last_updated: { closes: 4, rates: 1, splits: 0, dividends: 0 }
		};
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ ...statusPayload, errors: [] }), {
					status: 200,
					headers: { 'content-type': 'application/json' }
				})
			)
			.mockResolvedValueOnce(
				new Response(
					JSON.stringify({ ...statusPayload, started: true, refreshing: true, errors: [] }),
					{
						status: 200,
						headers: { 'content-type': 'application/json' }
					}
				)
			)
			.mockResolvedValueOnce(
				new Response(
					JSON.stringify({ market_data: { ...statusPayload, auto_refresh: false }, errors: [] }),
					{
						status: 200,
						headers: { 'content-type': 'application/json' }
					}
				)
			)
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ errors: ['No scrooge.yaml config file is configured.'] }), {
					status: 409,
					headers: { 'content-type': 'application/json' }
				})
			);

		const polled = await fetchPricesStatus();
		expect(fetchSpy).toHaveBeenNthCalledWith(1, '/api/prices/status', { cache: 'no-store' });
		expect(polled.ok).toBe(true);
		expect(polled.sent?.latest_day).toBe('2026-10-11');

		const nudged = await checkPrices('tok-check');
		expect(fetchSpy).toHaveBeenNthCalledWith(
			2,
			'/api/prices/check',
			expect.objectContaining({
				method: 'POST',
				headers: { 'content-type': 'application/json', 'x-token': 'tok-check' },
				body: '{}'
			})
		);
		expect(nudged.ok).toBe(true);
		expect(nudged.sent?.started).toBe(true);

		const saved = await updateMarketDataSettings({ auto_refresh: false }, 'tok-save');
		expect(fetchSpy).toHaveBeenNthCalledWith(
			3,
			'/api/settings/system/market-data',
			expect.objectContaining({
				method: 'POST',
				headers: { 'content-type': 'application/json', 'x-token': 'tok-save' },
				body: JSON.stringify({ auto_refresh: false })
			})
		);
		expect(saved.ok).toBe(true);
		expect(saved.sent?.market_data.auto_refresh).toBe(false);

		const refused = await updateMarketDataSettings({ refresh_interval: '12h' }, 'tok-save');
		expect(refused).toEqual({
			ok: false,
			sent: null,
			errors: ['No scrooge.yaml config file is configured.']
		});

		setLanguage('en');
		expect(pricesAutoRefreshLabel({ auto_refresh: true, refresh_interval: '6h' })).toBe(
			'Auto-updates every 6h'
		);
		expect(pricesAutoRefreshLabel({ auto_refresh: true, refresh_interval: '12h' })).toBe(
			'Auto-updates every 12h'
		);
		expect(pricesAutoRefreshLabel({ auto_refresh: true, refresh_interval: '24h' })).toBe(
			'Auto-updates daily'
		);
		expect(pricesAutoRefreshLabel({ auto_refresh: false, refresh_interval: '6h' })).toBe(
			'Manual updates only'
		);

		setLanguage('it');
		expect(pricesAutoRefreshLabel({ auto_refresh: true, refresh_interval: '6h' })).toBe(
			'Aggiornamento automatico ogni 6 ore'
		);
		expect(pricesAutoRefreshLabel({ auto_refresh: false, refresh_interval: '24h' })).toBe(
			'Solo aggiornamenti manuali'
		);
	});

	it('detects newly added background data across full success, partial success, no-op, and first-ever run', () => {
		const counts = { closes: 3, rates: 1, splits: 0, dividends: 0 };
		const zero = { closes: 0, rates: 0, splits: 0, dividends: 0 };

		expect(addedPricesCount(counts)).toBe(4);
		expect(addedPricesCount(null)).toBe(0);

		// Full success advancing last_succeeded_at
		expect(
			didBackgroundRefreshAddData(
				{ last_succeeded_at: '2026-10-11T09:00:00Z', last_checked_at: '2026-10-11T09:00:00Z' },
				{
					last_succeeded_at: '2026-10-12T09:00:00Z',
					last_checked_at: '2026-10-12T09:00:00Z',
					last_updated: counts
				}
			)
		).toBe(true);

		// Partial success: new closes stored alongside a ticker error (last_checked_at advanced, last_succeeded_at unchanged)
		expect(
			didBackgroundRefreshAddData(
				{ last_succeeded_at: '2026-10-11T09:00:00Z', last_checked_at: '2026-10-11T09:00:00Z' },
				{
					last_succeeded_at: '2026-10-11T09:00:00Z',
					last_checked_at: '2026-10-12T09:00:00Z',
					last_updated: counts
				}
			)
		).toBe(true);

		// First-ever refresh (null -> timestamp)
		expect(
			didBackgroundRefreshAddData(
				{ last_succeeded_at: null, last_checked_at: null },
				{
					last_succeeded_at: '2026-10-12T09:00:00Z',
					last_checked_at: '2026-10-12T09:00:00Z',
					last_updated: counts
				}
			)
		).toBe(true);

		// No-op: timestamps advanced but 0 rows added
		expect(
			didBackgroundRefreshAddData(
				{ last_succeeded_at: '2026-10-11T09:00:00Z', last_checked_at: '2026-10-11T09:00:00Z' },
				{
					last_succeeded_at: '2026-10-12T09:00:00Z',
					last_checked_at: '2026-10-12T09:00:00Z',
					last_updated: zero
				}
			)
		).toBe(false);

		// Unchanged timestamps
		expect(
			didBackgroundRefreshAddData(
				{ last_succeeded_at: '2026-10-12T09:00:00Z', last_checked_at: '2026-10-12T09:00:00Z' },
				{
					last_succeeded_at: '2026-10-12T09:00:00Z',
					last_checked_at: '2026-10-12T09:00:00Z',
					last_updated: counts
				}
			)
		).toBe(false);
	});
});

function makeSession(overrides: Partial<Session> = {}): Session {
	return {
		people: [],
		has_data: true,
		currencies: ['CHF', 'USD'],
		currency: 'CHF',
		table_currencies: ['CHF', 'USD'],
		default_owner: null,
		languages: ['en', 'it'],
		language: 'en',
		read_only: false,
		signing: false,
		rules: true,
		prices: true,
		price_freshness: {
			latest_price_date: '2026-10-10',
			stale: true,
			missing_count: 1,
			problems: ['ACME: stale'],
			can_fetch: true
		},
		prices_status: {
			refreshing: false,
			auto_refresh: true,
			refresh_interval: '24h',
			auto_logos: true,
			last_checked_at: '2026-10-10T09:00:00Z',
			last_succeeded_at: '2026-10-10T09:00:00Z',
			last_error: null
		},
		typing: [],
		token: 'tok-sync',
		build: { version: '0.1.0', sha: 'abc', date: '2026-10-12' },
		ui: {
			currency_display: 'symbol',
			top_bar_selectors: false,
			cashflow_salary_metrics: true,
			securities_show_options: true,
			investments_compare: [],
			asset_palette: 'classic',
			asset_colors: {},
			onboarding_completed: true,
			editable: true
		},
		...overrides
	};
}

function makeStatus(overrides: Partial<PricesStatus> = {}): PricesStatus {
	return {
		refreshing: false,
		auto_refresh: true,
		refresh_interval: '24h',
		auto_logos: true,
		editable: true,
		can_fetch: true,
		latest_day: '2026-10-11',
		stale: false,
		last_checked_at: '2026-10-12T09:00:00Z',
		last_succeeded_at: '2026-10-12T09:00:00Z',
		last_error: null,
		last_updated: { closes: 4, rates: 1, splits: 0, dividends: 0 },
		...overrides
	};
}

describe('createPriceSync background lifecycle', () => {
	it('skips check nudges and polling when read_only, !prices, !auto_refresh, or !has_data', async () => {
		const checkMock = vi.fn();
		const fetchStatusMock = vi.fn();

		for (const session of [
			makeSession({ read_only: true }),
			makeSession({ prices: false }),
			makeSession({ has_data: false }),
			makeSession({
				prices_status: { ...makeSession().prices_status!, auto_refresh: false }
			})
		]) {
			const sync = createPriceSync({
				checkPrices: checkMock,
				fetchStatus: fetchStatusMock,
				storage: null,
				isVisible: () => true
			});
			sync.syncFromSession(session);
			await Promise.resolve();
			sync.dispose();
		}

		expect(checkMock).not.toHaveBeenCalled();
		expect(fetchStatusMock).not.toHaveBeenCalled();
	});

	it('nudges once on mount, polls while refreshing, clears caches, invalidates, and auto-clears notice', async () => {
		vi.useFakeTimers();
		let nowMs = 1_000_000;
		const storeMap = new Map<string, string>();
		const storage = {
			getItem: (key: string) => storeMap.get(key) ?? null,
			setItem: (key: string, value: string) => {
				storeMap.set(key, value);
			}
		};
		const clearCache = vi.fn();
		const invalidateAll = vi.fn(async () => {});
		const onBgData = vi.fn();

		const checkMock = vi.fn().mockResolvedValueOnce({
			ok: true,
			status: 200,
			sent: {
				...makeStatus({
					refreshing: true,
					latest_day: '2026-10-10',
					last_checked_at: '2026-10-10T09:00:00Z',
					last_succeeded_at: '2026-10-10T09:00:00Z',
					last_updated: { closes: 0, rates: 0, splits: 0, dividends: 0 }
				}),
				started: true,
				errors: []
			},
			errors: []
		});
		const fetchStatusMock = vi
			.fn()
			.mockResolvedValueOnce({
				ok: true,
				status: 200,
				sent: {
					...makeStatus({
						refreshing: true,
						latest_day: '2026-10-10',
						last_checked_at: '2026-10-10T09:00:00Z',
						last_succeeded_at: '2026-10-10T09:00:00Z',
						last_updated: { closes: 0, rates: 0, splits: 0, dividends: 0 }
					}),
					errors: []
				},
				errors: []
			})
			.mockResolvedValueOnce({
				ok: true,
				status: 200,
				sent: { ...makeStatus({ refreshing: false }), errors: [] },
				errors: []
			});

		const sync = createPriceSync({
			checkPrices: checkMock,
			fetchStatus: fetchStatusMock,
			clearCache,
			invalidateAll,
			now: () => nowMs,
			storage,
			isVisible: () => true
		});
		sync.onBackgroundData(onBgData);

		sync.syncFromSession(makeSession());
		await vi.advanceTimersByTimeAsync(0);
		expect(checkMock).toHaveBeenCalledTimes(1);
		expect(storeMap.get(SESSION_NUDGE_STORAGE_KEY)).toBe(String(nowMs));
		expect(sync.getSnapshot().refreshing).toBe(true);

		// Subsequent syncFromSession in the same session does not re-nudge.
		sync.syncFromSession(makeSession());
		expect(checkMock).toHaveBeenCalledTimes(1);

		// First poll after 2s: still refreshing.
		await vi.advanceTimersByTimeAsync(2_000);
		expect(fetchStatusMock).toHaveBeenCalledTimes(1);
		expect(sync.getSnapshot().refreshing).toBe(true);
		expect(invalidateAll).not.toHaveBeenCalled();

		// Second poll after another 2s: finished with 5 new rows.
		await vi.advanceTimersByTimeAsync(2_000);
		expect(fetchStatusMock).toHaveBeenCalledTimes(2);
		expect(sync.getSnapshot().refreshing).toBe(false);
		expect(sync.getSnapshot().latestDay).toBe('2026-10-11');
		expect(clearCache).toHaveBeenCalledTimes(1);
		expect(onBgData).toHaveBeenCalledTimes(1);
		expect(invalidateAll).toHaveBeenCalledTimes(1);
		expect(sync.getSnapshot().updatedNotice).toBe(true);

		// No further polls once finished.
		await vi.advanceTimersByTimeAsync(4_000);
		expect(fetchStatusMock).toHaveBeenCalledTimes(2);

		// Notice auto-clears at 5s.
		await vi.advanceTimersByTimeAsync(1_000);
		expect(sync.getSnapshot().updatedNotice).toBe(false);

		// Visibility return before 15m gap does not nudge; after >= 15m gap nudges again.
		nowMs += 5 * 60_000;
		sync.handleVisibilityChange(true);
		await vi.advanceTimersByTimeAsync(0);
		expect(checkMock).toHaveBeenCalledTimes(1);

		checkMock.mockResolvedValueOnce({
			ok: true,
			status: 200,
			sent: { ...makeStatus({ refreshing: false }), started: false, errors: [] },
			errors: []
		});
		nowMs += 15 * 60_000;
		sync.handleVisibilityChange(true);
		await vi.advanceTimersByTimeAsync(0);
		expect(checkMock).toHaveBeenCalledTimes(2);

		sync.dispose();
	});

	it('does not invalidate on 0-row completion, pauses polling when hidden, stops after poll errors, and cleans up on dispose', async () => {
		vi.useFakeTimers();
		let visible = true;
		const invalidateAll = vi.fn();
		const fetchStatusMock = vi.fn().mockResolvedValueOnce({
			ok: true,
			status: 200,
			sent: {
				...makeStatus({
					refreshing: false,
					last_updated: { closes: 0, rates: 0, splits: 0, dividends: 0 },
					last_error: 'Rate limit exceeded'
				}),
				errors: []
			},
			errors: []
		});

		const sync = createPriceSync({
			checkPrices: vi.fn(),
			fetchStatus: fetchStatusMock,
			invalidateAll,
			storage: null,
			isVisible: () => visible
		});

		// Session reports refreshing already in progress (e.g., startup or post-commit refresh).
		sync.syncFromSession(
			makeSession({
				prices_status: { ...makeSession().prices_status!, refreshing: true }
			})
		);
		expect(sync.getSnapshot().refreshing).toBe(true);

		// Tab hidden pauses polling until visible again.
		visible = false;
		sync.handleVisibilityChange(false);
		await vi.advanceTimersByTimeAsync(6_000);
		expect(fetchStatusMock).not.toHaveBeenCalled();

		visible = true;
		sync.handleVisibilityChange(true);
		await vi.advanceTimersByTimeAsync(2_000);
		expect(fetchStatusMock).toHaveBeenCalledTimes(1);
		expect(sync.getSnapshot().refreshing).toBe(false);
		expect(sync.getSnapshot().status?.last_error).toBe('Rate limit exceeded');
		expect(invalidateAll).not.toHaveBeenCalled();
		expect(sync.getSnapshot().updatedNotice).toBe(false);

		// Consecutive poll errors stop polling cleanly.
		fetchStatusMock.mockResolvedValue({ ok: false, status: 500, sent: null, errors: ['Error'] });
		sync.syncFromStatus(makeStatus({ refreshing: true }));
		expect(sync.getSnapshot().refreshing).toBe(true);
		await vi.advanceTimersByTimeAsync(12_000);
		expect(sync.getSnapshot().refreshing).toBe(false);
		const callsAfterStop = fetchStatusMock.mock.calls.length;
		await vi.advanceTimersByTimeAsync(6_000);
		expect(fetchStatusMock.mock.calls.length).toBe(callsAfterStop);

		// Manual refresh sets refreshing and suppresses background polling, and dispose cancels timers.
		sync.markManualRefresh(true);
		expect(sync.getSnapshot().refreshing).toBe(true);
		sync.markManualRefresh(false);
		expect(sync.getSnapshot().refreshing).toBe(false);

		sync.syncFromStatus(makeStatus({ refreshing: false }), { checkAfterMs: 350 });
		sync.dispose();
		await vi.advanceTimersByTimeAsync(1_000);
		expect(fetchStatusMock.mock.calls.length).toBe(callsAfterStop);
	});

	it('notifies onBackgroundComplete on 0-row completion, starts polling from syncFromStatus despite cached session, and tracks lastUpdated', async () => {
		vi.useFakeTimers();
		const invalidateAll = vi.fn();
		const onComplete = vi.fn();
		const fetchStatusMock = vi.fn().mockResolvedValueOnce({
			ok: true,
			status: 200,
			sent: {
				...makeStatus({
					refreshing: false,
					last_checked_at: '2026-10-12T10:05:00Z',
					last_succeeded_at: '2026-10-12T10:05:00Z',
					last_updated: { closes: 0, rates: 0, splits: 0, dividends: 0 }
				}),
				errors: []
			},
			errors: []
		});

		const sync = createPriceSync({
			checkPrices: vi.fn().mockResolvedValue({
				ok: true,
				status: 200,
				sent: { ...makeStatus({ refreshing: false }), started: false, errors: [] },
				errors: []
			}),
			fetchStatus: fetchStatusMock,
			invalidateAll,
			storage: null,
			isVisible: () => true
		});
		sync.onBackgroundComplete(onComplete);

		// Simulate cached /api/session with refreshing: false (auto_refresh off to isolate syncFromStatus).
		sync.syncFromSession(
			makeSession({
				prices_status: { ...makeSession().prices_status!, auto_refresh: false, refreshing: false }
			})
		);
		expect(sync.getSnapshot().refreshing).toBe(false);

		// Settings -> System loads fresh market_data with refreshing: true and syncs into priceSync.
		sync.syncFromStatus(
			makeStatus({
				refreshing: true,
				last_checked_at: '2026-10-10T09:00:00Z',
				last_succeeded_at: '2026-10-10T09:00:00Z',
				last_updated: { closes: 5, rates: 2, splits: 0, dividends: 0 }
			})
		);
		expect(sync.getSnapshot().refreshing).toBe(true);

		// A stale cached /api/session arriving mid-poll must not cancel or clobber refreshing: true.
		sync.syncFromSession(
			makeSession({
				prices_status: { ...makeSession().prices_status!, auto_refresh: false, refreshing: false }
			})
		);
		expect(sync.getSnapshot().refreshing).toBe(true);

		// Poll finishes with 0 rows added: refreshing clears, lastUpdated becomes zeros, onBackgroundComplete(false) fires.
		await vi.advanceTimersByTimeAsync(2_000);
		expect(fetchStatusMock).toHaveBeenCalledTimes(1);
		expect(sync.getSnapshot().refreshing).toBe(false);
		expect(sync.getSnapshot().lastUpdated).toEqual({
			closes: 0,
			rates: 0,
			splits: 0,
			dividends: 0
		});
		expect(onComplete).toHaveBeenCalledTimes(1);
		expect(onComplete).toHaveBeenCalledWith(false);
		expect(invalidateAll).not.toHaveBeenCalled();

		sync.dispose();
	});

	it('sends optional prices/logos/deferred check options and suppresses auto-nudges while on /welcome', async () => {
		vi.useFakeTimers();
		let nowMs = 2_000_000;
		const storeMap = new Map<string, string>();
		const storage = {
			getItem: (key: string) => storeMap.get(key) ?? null,
			setItem: (key: string, value: string) => {
				storeMap.set(key, value);
			}
		};

		// checkPrices serializes optional flags only when supplied.
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ ...makeStatus(), started: true, errors: [] }), {
					status: 200,
					headers: { 'content-type': 'application/json' }
				})
			)
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ ...makeStatus(), started: true, errors: [] }), {
					status: 200,
					headers: { 'content-type': 'application/json' }
				})
			);
		await checkPrices('tok-a');
		expect(fetchSpy).toHaveBeenNthCalledWith(
			1,
			'/api/prices/check',
			expect.objectContaining({ body: '{}' })
		);
		await checkPrices('tok-a', { prices: true, logos: true, deferred: true });
		expect(fetchSpy).toHaveBeenNthCalledWith(
			2,
			'/api/prices/check',
			expect.objectContaining({
				body: JSON.stringify({ prices: true, logos: true, deferred: true })
			})
		);

		const checkMock = vi.fn().mockResolvedValue({
			ok: true,
			status: 200,
			sent: { ...makeStatus({ refreshing: false }), started: true, errors: [] },
			errors: []
		});
		const sync = createPriceSync({
			checkPrices: checkMock,
			fetchStatus: vi.fn(),
			now: () => nowMs,
			storage,
			isVisible: () => true
		});

		// While on /welcome (suppressNudge: true), neither mount nor visibility changes fire a check.
		sync.syncFromSession(makeSession(), { suppressNudge: true });
		await vi.advanceTimersByTimeAsync(0);
		expect(checkMock).not.toHaveBeenCalled();

		nowMs += 20 * 60_000;
		sync.handleVisibilityChange(true);
		await vi.advanceTimersByTimeAsync(0);
		expect(checkMock).not.toHaveBeenCalled();

		// Pre-record a recent nudge within the 15m visibility window: triggerOnboardingCheck still runs.
		storeMap.set(SESSION_NUDGE_STORAGE_KEY, String(nowMs - 1_000));
		await sync.triggerOnboardingCheck({ prices: true, logos: true, deferred: true });
		expect(checkMock).toHaveBeenCalledTimes(1);
		expect(checkMock).toHaveBeenCalledWith('tok-sync', {
			prices: true,
			logos: true,
			deferred: true
		});

		// Leaving /welcome after triggerOnboardingCheck does not fire a duplicate mount check.
		sync.syncFromSession(makeSession(), { suppressNudge: false });
		await vi.advanceTimersByTimeAsync(0);
		expect(checkMock).toHaveBeenCalledTimes(1);

		sync.dispose();
	});

	it('resumes mount nudge after leaving /welcome, respects markSessionNudged, and gates onboarding checks on auto settings', async () => {
		const checkMock = vi.fn().mockResolvedValue({
			ok: true,
			status: 200,
			sent: { ...makeStatus({ refreshing: false }), started: false, errors: [] },
			errors: []
		});

		// 1. Leaving /welcome without finishing via triggerOnboardingCheck resumes normal auto-nudge.
		const syncLeave = createPriceSync({
			checkPrices: checkMock,
			fetchStatus: vi.fn(),
			storage: null,
			isVisible: () => true
		});
		syncLeave.syncFromSession(makeSession(), { suppressNudge: true });
		expect(checkMock).not.toHaveBeenCalled();
		syncLeave.syncFromSession(makeSession(), { suppressNudge: false });
		await Promise.resolve();
		expect(checkMock).toHaveBeenCalledTimes(1);
		syncLeave.dispose();

		// 2. markSessionNudged prevents auto-nudge on subsequent Overview sync; logos-only respects auto_logos.
		checkMock.mockClear();
		const syncManual = createPriceSync({
			checkPrices: checkMock,
			fetchStatus: vi.fn(),
			storage: null,
			isVisible: () => true
		});
		syncManual.syncFromSession(makeSession(), { suppressNudge: true });
		syncManual.markSessionNudged();
		syncManual.syncFromSession(makeSession(), { suppressNudge: false });
		await Promise.resolve();
		expect(checkMock).not.toHaveBeenCalled();

		await syncManual.triggerOnboardingCheck({ prices: false, logos: true, deferred: false });
		expect(checkMock).toHaveBeenCalledTimes(1);
		expect(checkMock).toHaveBeenCalledWith('tok-sync', {
			prices: false,
			logos: true,
			deferred: false
		});

		// Opted out of both auto_refresh and auto_logos -> onboarding checks send zero requests.
		checkMock.mockClear();
		syncManual.syncFromSession(
			makeSession({
				prices_status: {
					...makeSession().prices_status!,
					auto_refresh: false,
					auto_logos: false
				}
			}),
			{ suppressNudge: true }
		);
		await syncManual.triggerOnboardingCheck({ prices: true, logos: true, deferred: true });
		await syncManual.triggerOnboardingCheck({ prices: false, logos: true, deferred: false });
		expect(checkMock).not.toHaveBeenCalled();
		syncManual.dispose();
	});
});
