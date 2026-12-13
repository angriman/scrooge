// Shared helpers for on-demand market price / FX refreshes (`POST /api/prices`), background
// refresh polling (`GET /api/prices/status`, `POST /api/prices/check`), and stale copy.

import { clearGetCache, errorMessage, send } from '#lib/api.js';
import { day } from '#lib/format/date.js';
import { getLanguage, joinList, t, type Language } from '#lib/i18n/index.svelte.js';
import type {
	Day,
	MarketDataSettingsPatch,
	MarketDataSettingsResult,
	Month,
	NetWorth,
	Overview,
	PriceFreshness,
	PricesCheckResult,
	PricesFetched,
	PricesStatus,
	PricesStatusResponse,
	PricesStatusSummary,
	PricesUpdatedCounts,
	Session
} from '#lib/types.js';
import { pick, type Address } from '#lib/view.js';

export interface FetchPricesResult {
	ok: boolean;
	sent: PricesFetched | null;
	errors: string[];
}

export interface PricesStatusFetchResult {
	ok: boolean;
	status: number;
	sent: PricesStatusResponse | null;
	errors: string[];
}

export interface PricesCheckFetchResult {
	ok: boolean;
	status: number;
	sent: PricesCheckResult | null;
	errors: string[];
}

export interface UpdateMarketDataResult {
	ok: boolean;
	sent: MarketDataSettingsResult | null;
	errors: string[];
}

export interface PriceFeedback {
	tone: 'gain' | 'caution' | 'loss';
	message: string;
	details?: string[];
}

export interface OverviewErrorAlert {
	message: string;
	missingRates: boolean;
}

export const POLL_INTERVAL_MS = 2_000;
export const VISIBILITY_NUDGE_GAP_MS = 15 * 60 * 1_000;
export const UPDATED_NOTICE_MS = 5_000;
export const MAX_CONSECUTIVE_POLL_ERRORS = 5;
export const SESSION_NUDGE_STORAGE_KEY = 'scrooge.prices.lastCheckAt';

export interface PriceSyncSnapshot {
	status: PricesStatusSummary | null;
	latestDay: Day | null;
	lastUpdated: PricesUpdatedCounts | null;
	refreshing: boolean;
	updatedNotice: boolean;
}

export interface PricesCheckOptions {
	prices?: boolean;
	logos?: boolean;
	deferred?: boolean;
}

export interface PriceSyncDeps {
	checkPrices?: (token: string, options?: PricesCheckOptions) => Promise<PricesCheckFetchResult>;
	fetchStatus?: () => Promise<PricesStatusFetchResult>;
	clearCache?: () => void;
	invalidateAll?: () => Promise<void> | void;
	now?: () => number;
	isVisible?: () => boolean;
	storage?: Pick<Storage, 'getItem' | 'setItem'> | null;
	pollIntervalMs?: number;
	visibilityGapMs?: number;
	updatedNoticeMs?: number;
	maxPollErrors?: number;
}

export interface PriceSyncController {
	getSnapshot: () => PriceSyncSnapshot;
	subscribe: (listener: (snapshot: PriceSyncSnapshot) => void) => () => void;
	onBackgroundData: (listener: () => Promise<void> | void) => () => void;
	onBackgroundComplete: (listener: (addedData: boolean) => Promise<void> | void) => () => void;
	syncFromSession: (session: Session, options?: { suppressNudge?: boolean }) => void;
	syncFromStatus: (status: PricesStatus, options?: { checkAfterMs?: number }) => void;
	triggerOnboardingCheck: (options?: PricesCheckOptions) => Promise<void>;
	markSessionNudged: () => void;
	markManualRefresh: (active: boolean) => void;
	handleVisibilityChange: (visible: boolean) => void;
	dismissUpdatedNotice: () => void;
	dispose: () => void;
}

/** Build a route path carrying only the non-empty query parameters listed in `keys`. */
export function scopedPath(
	base: string,
	url: Address,
	keys: readonly string[] = ['owner', 'currency']
): string {
	const query = pick(url, keys).toString();
	return query ? `${base}?${query}` : base;
}

/** Deduplicate Overview page errors while preserving which alerts are caused by missing rates. */
export function overviewErrorAlerts(
	shown: Pick<Overview, 'errors' | 'missing_rates'>,
	worth: Pick<NetWorth, 'errors' | 'missing_rates'>,
	month: Pick<Month, 'errors' | 'missing_rates'>
): OverviewErrorAlert[] {
	const knownRateErrors = new Set<string>();
	if (shown.missing_rates) for (const message of shown.errors) knownRateErrors.add(message);
	if (month.missing_rates) for (const message of month.errors) knownRateErrors.add(message);

	const worthRateCovered =
		Boolean(worth.missing_rates) && worth.errors.some((message) => knownRateErrors.has(message));

	const alerts = new Map<string, boolean>();
	const add = (message: string, missingRates: boolean) => {
		alerts.set(message, (alerts.get(message) ?? false) || missingRates);
	};

	for (const message of shown.errors) add(message, Boolean(shown.missing_rates));
	for (const message of worth.errors) {
		add(
			message,
			Boolean(worth.missing_rates) && (!worthRateCovered || knownRateErrors.has(message))
		);
	}
	for (const message of month.errors) add(message, Boolean(month.missing_rates));

	return [...alerts.entries()].map(([message, missingRates]) => ({ message, missingRates }));
}

/** Trigger `POST /api/prices` with an optional list of comparison baselines to include. */
export async function fetchLatestPrices(
	token: string,
	options?: { compare?: readonly string[] }
): Promise<FetchPricesResult> {
	const payload = options?.compare?.length ? { compare: [...options.compare] } : {};
	const answer = await send<PricesFetched>('/api/prices', payload, token);
	const problem = errorMessage(answer);
	if (problem !== null) {
		return { ok: false, sent: null, errors: [problem] };
	}
	return {
		ok: true,
		sent: answer.sent,
		errors: [...new Set(answer.sent.errors ?? [])]
	};
}

/** Concise localized summary of what `POST /api/prices` added, or "Already up to date.". */
export function pricesFetchedSummary(sent: PricesFetched): string {
	const parts: string[] = [];
	if (sent.closes > 0) {
		parts.push(
			sent.closes === 1 ? t('prices.closesOne') : t('prices.closesMany', { count: sent.closes })
		);
	}
	if (sent.rates > 0) {
		parts.push(
			sent.rates === 1 ? t('prices.ratesOne') : t('prices.ratesMany', { count: sent.rates })
		);
	}
	if (sent.splits > 0) {
		parts.push(
			sent.splits === 1 ? t('prices.splitsOne') : t('prices.splitsMany', { count: sent.splits })
		);
	}
	if (sent.dividends > 0) {
		parts.push(
			sent.dividends === 1
				? t('prices.dividendsOne')
				: t('prices.dividendsMany', { count: sent.dividends })
		);
	}
	if (parts.length === 0) return t('prices.alreadyUpToDate');
	return t('prices.addedSummary', { items: joinList(parts) });
}

/** Map a `fetchLatestPrices` outcome into a semantic inline feedback notice for Settings -> System. */
export function priceFetchFeedback(result: FetchPricesResult): PriceFeedback {
	if (!result.ok || result.sent === null) {
		return {
			tone: 'loss',
			message: result.errors[0] ?? t('prices.fetchFailed')
		};
	}
	const added = result.sent.closes + result.sent.rates + result.sent.splits + result.sent.dividends;
	if (result.errors.length === 0) {
		return {
			tone: 'gain',
			message: pricesFetchedSummary(result.sent)
		};
	}
	if (added > 0) {
		const summary = pricesFetchedSummary(result.sent);
		return {
			tone: 'caution',
			message:
				result.errors.length === 1
					? t('prices.addedWithErrorOne', { summary })
					: t('prices.addedWithErrorMany', { summary, count: result.errors.length }),
			details: result.errors
		};
	}
	return {
		tone: 'loss',
		message:
			result.errors.length === 1
				? t('prices.noneAddedErrorOne')
				: t('prices.noneAddedErrorMany', { count: result.errors.length }),
		details: result.errors
	};
}

/** Localized stale-prices sentence stating how far stored prices go (or that none are stored yet). */
export function stalePricesNoticeText(
	freshness: PriceFreshness,
	language: Language = getLanguage()
): string {
	const latest = freshness.latest_price_date;
	if (!latest) {
		return t('prices.staleNoneStored');
	}
	const date = day(latest, language);
	const latestIsStale =
		freshness.problems.length === 0 ||
		freshness.problems.some((problem) => problem.includes(latest));
	if (latestIsStale) {
		return t('prices.staleUpTo', { date });
	}
	const count = Math.max(1, freshness.missing_count || freshness.problems.length);
	return count === 1
		? t('prices.staleMixedOne', { date })
		: t('prices.staleMixedMany', { date, count });
}

/** Total newly stored market-data rows reported by a refresh state. */
export function addedPricesCount(counts: PricesUpdatedCounts | null | undefined): number {
	if (!counts) return 0;
	return counts.closes + counts.rates + counts.splits + counts.dividends;
}

/** Whether a completed background refresh added new closes, rates, splits, or dividends relative to
 * the status observed before it finished. Checks both `last_succeeded_at` and `last_checked_at` so
 * partial successes (new data + a ticker warning) still update the UI in place. */
export function didBackgroundRefreshAddData(
	before: Pick<PricesStatusSummary, 'last_succeeded_at' | 'last_checked_at'> | null,
	after: Pick<PricesStatus, 'last_succeeded_at' | 'last_checked_at' | 'last_updated'>
): boolean {
	if (addedPricesCount(after.last_updated) <= 0) return false;
	if (!before) return after.last_succeeded_at !== null || after.last_checked_at !== null;
	return (
		(after.last_succeeded_at !== null && after.last_succeeded_at !== before.last_succeeded_at) ||
		(after.last_checked_at !== null && after.last_checked_at !== before.last_checked_at)
	);
}

/** Localized auto-refresh schedule label for hero popovers. */
export function pricesAutoRefreshLabel(
	status: Pick<PricesStatusSummary, 'auto_refresh' | 'refresh_interval'>
): string {
	if (!status.auto_refresh) return t('prices.manualUpdatesOnly');
	if (status.refresh_interval === '6h') return t('prices.autoUpdates6h');
	if (status.refresh_interval === '12h') return t('prices.autoUpdates12h');
	return t('prices.autoUpdates24h');
}

async function rawJsonRequest<T extends { errors?: string[] }>(
	url: string,
	init: RequestInit,
	fetchFn: typeof globalThis.fetch
): Promise<{ ok: boolean; status: number; sent: T | null; errors: string[] }> {
	let response: Response;
	try {
		response = await fetchFn(url, init);
	} catch {
		return { ok: false, status: 0, sent: null, errors: [t('api.unreachable')] };
	}
	const parsed = (await response.json().catch(() => null)) as T | null;
	if (!response.ok || !parsed) {
		const errors = parsed?.errors?.length
			? parsed.errors
			: [t('api.unexpectedStatus', { status: response.status })];
		return { ok: false, status: response.status, sent: null, errors };
	}
	return { ok: true, status: response.status, sent: parsed, errors: parsed.errors ?? [] };
}

/** Poll `GET /api/prices/status` bypassing `api.ts`'s 60s GET cache. */
export function fetchPricesStatus(
	fetchFn: typeof globalThis.fetch = globalThis.fetch
): Promise<PricesStatusFetchResult> {
	return rawJsonRequest<PricesStatusResponse>('/api/prices/status', { cache: 'no-store' }, fetchFn);
}

/** Lightweight `POST /api/prices/check` nudge; avoids clearing `getCache` when `started` is false. */
export function checkPrices(
	token: string,
	options: PricesCheckOptions = {},
	fetchFn: typeof globalThis.fetch = globalThis.fetch
): Promise<PricesCheckFetchResult> {
	const payload: Record<string, boolean> = {};
	if (options.prices !== undefined) payload.prices = options.prices;
	if (options.logos !== undefined) payload.logos = options.logos;
	if (options.deferred !== undefined) payload.deferred = options.deferred;
	return rawJsonRequest<PricesCheckResult>(
		'/api/prices/check',
		{
			method: 'POST',
			headers: { 'content-type': 'application/json', 'x-token': token },
			body: JSON.stringify(payload)
		},
		fetchFn
	);
}

/** Persist market-data auto-refresh settings via `POST /api/settings/system/market-data`. */
export async function updateMarketDataSettings(
	patch: MarketDataSettingsPatch,
	token: string
): Promise<UpdateMarketDataResult> {
	const answer = await send<MarketDataSettingsResult>(
		'/api/settings/system/market-data',
		patch,
		token
	);
	const problem = errorMessage(answer);
	if (problem !== null) {
		return { ok: false, sent: null, errors: [problem] };
	}
	return { ok: true, sent: answer.sent, errors: answer.sent.errors ?? [] };
}

function defaultStorage(): Pick<Storage, 'getItem' | 'setItem'> | null {
	if (typeof sessionStorage === 'undefined') return null;
	try {
		return sessionStorage;
	} catch {
		return null;
	}
}

function toSummary(status: PricesStatusSummary): PricesStatusSummary {
	return {
		refreshing: status.refreshing,
		auto_refresh: status.auto_refresh,
		refresh_interval: status.refresh_interval,
		auto_logos: status.auto_logos,
		last_checked_at: status.last_checked_at,
		last_succeeded_at: status.last_succeeded_at,
		last_error: status.last_error
	};
}

/** App-level background market-data sync controller: handles app-open / visibility nudges,
 * chained `GET /api/prices/status` polling while `refreshing === true`, and in-place route
 * invalidation when newly fetched prices arrive. */
export function createPriceSync(deps: PriceSyncDeps = {}): PriceSyncController {
	const doCheck = deps.checkPrices ?? ((token, options) => checkPrices(token, options));
	const doFetchStatus = deps.fetchStatus ?? (() => fetchPricesStatus());
	const doClearCache = deps.clearCache ?? clearGetCache;
	const doInvalidateAll = deps.invalidateAll ?? (() => {});
	const now = deps.now ?? (() => Date.now());
	const isVisible =
		deps.isVisible ??
		(() => typeof document === 'undefined' || document.visibilityState === 'visible');
	const storage = deps.storage === undefined ? defaultStorage() : deps.storage;
	const pollIntervalMs = deps.pollIntervalMs ?? POLL_INTERVAL_MS;
	const visibilityGapMs = deps.visibilityGapMs ?? VISIBILITY_NUDGE_GAP_MS;
	const updatedNoticeMs = deps.updatedNoticeMs ?? UPDATED_NOTICE_MS;
	const maxPollErrors = deps.maxPollErrors ?? MAX_CONSECUTIVE_POLL_ERRORS;

	let status: PricesStatusSummary | null = null;
	let latestDay: Day | null = null;
	let lastUpdated: PricesUpdatedCounts | null = null;
	let canFetch = false;
	let hasData = false;
	let token = '';
	let manualInFlight = false;
	let polling = false;
	let pollInFlight = false;
	let nudgeInFlight = false;
	let consecutivePollErrors = 0;
	let lastNudgeAt: number | null = null;
	let sessionNudged = false;
	let nudgeSuppressed = false;
	let updatedNotice = false;
	let disposed = false;
	let baseline: Pick<PricesStatusSummary, 'last_succeeded_at' | 'last_checked_at'> | null = null;

	let pollTimer: ReturnType<typeof setTimeout> | null = null;
	let noticeTimer: ReturnType<typeof setTimeout> | null = null;
	let delayedStatusTimer: ReturnType<typeof setTimeout> | null = null;

	const subscribers = new Set<(snapshot: PriceSyncSnapshot) => void>();
	const dataListeners = new Set<() => Promise<void> | void>();
	const completeListeners = new Set<(addedData: boolean) => Promise<void> | void>();

	function readStoredNudgeAt(): number | null {
		if (!storage) return lastNudgeAt;
		try {
			const raw = storage.getItem(SESSION_NUDGE_STORAGE_KEY);
			if (!raw) return lastNudgeAt;
			const parsed = Number(raw);
			return Number.isFinite(parsed) ? parsed : lastNudgeAt;
		} catch {
			return lastNudgeAt;
		}
	}

	function recordNudgeAt(timestamp: number) {
		lastNudgeAt = timestamp;
		if (!storage) return;
		try {
			storage.setItem(SESSION_NUDGE_STORAGE_KEY, String(timestamp));
		} catch {
			// Ignore storage quota / privacy-mode errors.
		}
	}

	function getSnapshot(): PriceSyncSnapshot {
		return {
			status,
			latestDay,
			lastUpdated,
			refreshing: Boolean(status?.refreshing) || manualInFlight,
			updatedNotice
		};
	}

	function emit() {
		const snapshot = getSnapshot();
		for (const listener of subscribers) listener(snapshot);
	}

	function clearPollTimer() {
		if (pollTimer !== null) {
			clearTimeout(pollTimer);
			pollTimer = null;
		}
	}

	function clearDelayedStatusTimer() {
		if (delayedStatusTimer !== null) {
			clearTimeout(delayedStatusTimer);
			delayedStatusTimer = null;
		}
	}

	function clearNoticeTimer() {
		if (noticeTimer !== null) {
			clearTimeout(noticeTimer);
			noticeTimer = null;
		}
	}

	function stopPolling() {
		polling = false;
		consecutivePollErrors = 0;
		baseline = null;
		clearPollTimer();
	}

	function showUpdatedNotice() {
		updatedNotice = true;
		clearNoticeTimer();
		noticeTimer = setTimeout(() => {
			noticeTimer = null;
			if (disposed || !updatedNotice) return;
			updatedNotice = false;
			emit();
		}, updatedNoticeMs);
		emit();
	}

	function scheduleNextPoll() {
		clearPollTimer();
		if (disposed || !polling || !canFetch || manualInFlight || !isVisible()) return;
		pollTimer = setTimeout(() => {
			pollTimer = null;
			void pollOnce();
		}, pollIntervalMs);
	}

	function startPolling(
		source: Pick<PricesStatusSummary, 'last_succeeded_at' | 'last_checked_at'>
	) {
		if (!canFetch || disposed) return;
		if (!polling) {
			polling = true;
			consecutivePollErrors = 0;
			baseline = {
				last_succeeded_at: source.last_succeeded_at,
				last_checked_at: source.last_checked_at
			};
		}
		if (!pollInFlight && pollTimer === null && isVisible() && !manualInFlight) {
			scheduleNextPoll();
		}
	}

	async function notifyBackgroundDataArrived() {
		doClearCache();
		for (const listener of dataListeners) {
			await listener();
		}
		if (disposed) return;
		await doInvalidateAll();
		if (disposed) return;
		showUpdatedNotice();
	}

	async function notifyBackgroundComplete(addedData: boolean) {
		for (const listener of completeListeners) {
			if (disposed) return;
			await listener(addedData);
		}
	}

	async function pollOnce() {
		if (disposed || !polling || !canFetch || manualInFlight || pollInFlight || !isVisible()) {
			return;
		}
		pollInFlight = true;
		try {
			const res = await doFetchStatus();
			if (disposed || !polling || manualInFlight) return;
			if (!res.ok || !res.sent) {
				consecutivePollErrors += 1;
				if (consecutivePollErrors >= maxPollErrors) {
					stopPolling();
					if (status?.refreshing) {
						status = { ...status, refreshing: false };
						emit();
					}
					return;
				}
				scheduleNextPoll();
				return;
			}
			consecutivePollErrors = 0;
			const next = res.sent;
			status = toSummary(next);
			latestDay = next.latest_day;
			lastUpdated = next.last_updated;
			if (next.refreshing) {
				emit();
				scheduleNextPoll();
				return;
			}
			const prior = baseline;
			stopPolling();
			emit();
			const added = didBackgroundRefreshAddData(prior, next);
			if (added) {
				await notifyBackgroundDataArrived();
			}
			if (!disposed) {
				await notifyBackgroundComplete(added);
			}
		} finally {
			pollInFlight = false;
		}
	}

	async function runCheck(options?: PricesCheckOptions) {
		nudgeInFlight = true;
		recordNudgeAt(now());
		try {
			const res = options ? await doCheck(token, options) : await doCheck(token);
			if (disposed || !res.ok || !res.sent) return;
			const next = res.sent;
			const prior = status
				? {
						last_succeeded_at: status.last_succeeded_at,
						last_checked_at: status.last_checked_at
					}
				: null;
			status = toSummary(next);
			latestDay = next.latest_day;
			lastUpdated = next.last_updated;
			if (next.refreshing) {
				startPolling(prior ?? next);
				emit();
				return;
			}
			emit();
			if (next.started) {
				const added = didBackgroundRefreshAddData(prior, next);
				if (added) {
					await notifyBackgroundDataArrived();
				}
				if (!disposed) {
					await notifyBackgroundComplete(added);
				}
			}
		} finally {
			nudgeInFlight = false;
		}
	}

	async function nudge() {
		if (
			disposed ||
			nudgeSuppressed ||
			nudgeInFlight ||
			manualInFlight ||
			polling ||
			!canFetch ||
			!hasData ||
			!token ||
			!status?.auto_refresh
		) {
			return;
		}
		await runCheck();
	}

	async function triggerOnboardingCheck(options: PricesCheckOptions = {}) {
		if (disposed || nudgeInFlight || manualInFlight || !canFetch || !hasData || !token) {
			return;
		}
		const wantPrices = options.prices ?? true;
		const wantLogos = options.logos ?? false;
		if (!wantPrices && !wantLogos) return;
		if (wantPrices && !status?.auto_refresh) return;
		if (!wantPrices && wantLogos && !status?.auto_logos) return;
		sessionNudged = true;
		if (wantPrices && polling) {
			if (!wantLogos || !status?.auto_logos) return;
			await runCheck({ prices: false, logos: true, deferred: false });
			return;
		}
		await runCheck(options);
	}

	function markSessionNudged() {
		if (disposed) return;
		sessionNudged = true;
		recordNudgeAt(now());
	}

	function shouldNudgeNow(): boolean {
		const recorded = readStoredNudgeAt();
		if (recorded === null) return true;
		return now() - recorded >= visibilityGapMs;
	}

	function syncFromSession(session: Session, options?: { suppressNudge?: boolean }) {
		if (disposed) return;
		nudgeSuppressed = Boolean(options?.suppressNudge);
		token = session.token;
		hasData = session.has_data;
		canFetch = !session.read_only && session.prices;
		if (session.price_freshness) {
			latestDay = session.price_freshness.latest_price_date;
		}
		if (session.prices_status) {
			const incoming = toSummary(session.prices_status);
			if (incoming.last_succeeded_at !== status?.last_succeeded_at) {
				lastUpdated = null;
			}
			// Keep polling state intact if a cached /api/session payload lags behind live polling.
			status = polling ? { ...incoming, refreshing: true } : incoming;
		}
		if (!canFetch) {
			stopPolling();
			clearDelayedStatusTimer();
			emit();
			return;
		}
		if (status?.refreshing) {
			startPolling(status);
			emit();
			return;
		}
		emit();
		if (!nudgeSuppressed && !sessionNudged && hasData && status?.auto_refresh && isVisible()) {
			sessionNudged = true;
			if (shouldNudgeNow()) {
				void nudge();
			}
		}
	}

	function syncFromStatus(next: PricesStatus, options?: { checkAfterMs?: number }) {
		if (disposed) return;
		canFetch = next.can_fetch;
		latestDay = next.latest_day;
		lastUpdated = next.last_updated;
		const prior = status
			? {
					last_succeeded_at: status.last_succeeded_at,
					last_checked_at: status.last_checked_at
				}
			: null;
		status = toSummary(next);
		if (!canFetch) {
			stopPolling();
			clearDelayedStatusTimer();
			emit();
			return;
		}
		if (next.refreshing) {
			clearDelayedStatusTimer();
			startPolling(prior ?? next);
			emit();
			return;
		}
		emit();
		if (options?.checkAfterMs && options.checkAfterMs > 0) {
			clearDelayedStatusTimer();
			delayedStatusTimer = setTimeout(() => {
				delayedStatusTimer = null;
				if (disposed || polling || manualInFlight || !canFetch) return;
				void doFetchStatus().then(async (res) => {
					if (disposed || !res.ok || !res.sent) return;
					const polled = res.sent;
					const beforePoll = status
						? {
								last_succeeded_at: status.last_succeeded_at,
								last_checked_at: status.last_checked_at
							}
						: null;
					status = toSummary(polled);
					latestDay = polled.latest_day;
					lastUpdated = polled.last_updated;
					if (polled.refreshing) {
						startPolling(beforePoll ?? polled);
						emit();
						return;
					}
					emit();
					const added = didBackgroundRefreshAddData(beforePoll, polled);
					if (added) {
						await notifyBackgroundDataArrived();
					}
					if (!disposed && (added || polled.last_checked_at !== beforePoll?.last_checked_at)) {
						await notifyBackgroundComplete(added);
					}
				});
			}, options.checkAfterMs);
		}
	}

	function markManualRefresh(active: boolean) {
		if (disposed || manualInFlight === active) return;
		manualInFlight = active;
		if (active) {
			stopPolling();
			clearDelayedStatusTimer();
		}
		emit();
	}

	function handleVisibilityChange(visible: boolean) {
		if (disposed) return;
		if (!visible) {
			clearPollTimer();
			return;
		}
		if (!canFetch || manualInFlight) return;
		if (polling) {
			scheduleNextPoll();
			return;
		}
		if (!nudgeSuppressed && hasData && status?.auto_refresh && shouldNudgeNow()) {
			void nudge();
		}
	}

	function dismissUpdatedNotice() {
		clearNoticeTimer();
		if (!updatedNotice) return;
		updatedNotice = false;
		emit();
	}

	function dispose() {
		disposed = true;
		stopPolling();
		clearDelayedStatusTimer();
		clearNoticeTimer();
		subscribers.clear();
		dataListeners.clear();
		completeListeners.clear();
	}

	return {
		getSnapshot,
		subscribe(listener) {
			subscribers.add(listener);
			return () => {
				subscribers.delete(listener);
			};
		},
		onBackgroundData(listener) {
			dataListeners.add(listener);
			return () => {
				dataListeners.delete(listener);
			};
		},
		onBackgroundComplete(listener) {
			completeListeners.add(listener);
			return () => {
				completeListeners.delete(listener);
			};
		},
		syncFromSession,
		syncFromStatus,
		triggerOnboardingCheck,
		markSessionNudged,
		markManualRefresh,
		handleVisibilityChange,
		dismissUpdatedNotice,
		dispose
	};
}
