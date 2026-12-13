// Lazy loading and caching for Overview's chart breakdown (`/api/networth?by=...`) and month
// recap (`/api/month?month=...`), scoped to one `(owner, currency)` page load. Switching between
// already-loaded views is synchronous; uncached requests are deduplicated, cached on success,
// and sequence-guarded so out-of-order responses never overwrite a newer selection.

import { isHttpError, isRedirect } from '@sveltejs/kit';
import { t } from '#lib/i18n/index.svelte.js';
import type { Month, NetWorth } from '#lib/types.js';
import type { Address } from '#lib/view.js';

/** Why `what` is not known, after `failure`: the app's own sentences when it refused. */
export function refusal(failure: unknown, what: string): string {
	if (isRedirect(failure)) return t('overview.notKnownWhy', { what, why: t('api.signedOut') });
	const why = isHttpError(failure) ? failure.body.message : t('api.unreachable');
	return t('overview.notKnownWhy', { what, why });
}

export const BREAKDOWNS = ['asset', 'owner', 'liquidity', 'total'] as const;
export type Breakdown = (typeof BREAKDOWNS)[number];
export type LazyBreakdown = Exclude<Breakdown, 'asset' | 'total'>;

const RECAP_MODES = ['month', 'ytd'] as const;
export type RecapMode = (typeof RECAP_MODES)[number];
export const YTD_KEY = 'ytd';

/** Active recap mode from URL search params: honors an explicit valid `recap` (`month` or
 * `ytd`), falls back to `month` when a non-empty `month` param is present (e.g. deep links or
 * month-stepping links), and defaults to `ytd` otherwise. */
export function resolveRecapMode(url: Pick<Address, 'searchParams'>): RecapMode {
	const explicit = url.searchParams.get('recap');
	if (explicit === 'month' || explicit === 'ytd') return explicit;
	const month = url.searchParams.get('month')?.trim() ?? '';
	return month ? 'month' : 'ytd';
}

/** Value for the `recap` query parameter when switching modes, keeping default `/app` (YTD)
 * and stepped `?month=YYYY-MM` URLs clean while preserving any stepped `month` across toggles. */
export function recapQueryParam(mode: RecapMode, month: string): RecapMode | null {
	const hasMonth = month.trim().length > 0;
	if (mode === 'ytd') return hasMonth ? 'ytd' : null;
	return hasMonth ? null : 'month';
}

export type LazyResult<V> = { cached: true; value: V } | { cached: false; promise: Promise<V> };

interface LazyCacheOptions<K, V> {
	/** Extra keys to cache a resolved value under (e.g. the month string returned by `/api/month`). */
	aliasesOf?: (key: K, value: V) => readonly K[];
	/** Whether to store a resolved value in the cache (defaults to always caching). */
	shouldCache?: (value: V) => boolean;
}

interface LazyCache<K, V> {
	peek(key: K): V | undefined;
	seed(key: K, value: V, aliases?: readonly K[]): void;
	load(key: K): LazyResult<V>;
	clear(): void;
}

/** Derive the `by=total` net worth response in memory from the already-loaded `by=asset` series. */
export function totalWorth(assets: NetWorth): NetWorth {
	return {
		...assets,
		series: assets.series ? { ...assets.series, parts: [] } : null
	};
}

/** Per-scope cache with synchronous reads, in-flight deduplication, alias seeding, and retry on
 * rejection. */
export function createLazyCache<K, V>(
	fetchValue: (key: K) => Promise<V>,
	options: LazyCacheOptions<K, V> = {}
): LazyCache<K, V> {
	const resolved = new Map<K, V>();
	const inflight = new Map<K, Promise<V>>();
	const { aliasesOf, shouldCache } = options;
	let epoch = 0;

	function seed(key: K, value: V, aliases: readonly K[] = []): void {
		resolved.set(key, value);
		for (const alias of aliases) resolved.set(alias, value);
	}

	function peek(key: K): V | undefined {
		return resolved.get(key);
	}

	function load(key: K): LazyResult<V> {
		if (resolved.has(key)) {
			return { cached: true, value: resolved.get(key)! };
		}
		const pending = inflight.get(key);
		if (pending) {
			return { cached: false, promise: pending };
		}
		const startedAt = epoch;
		const promise = fetchValue(key).then(
			(value) => {
				if (startedAt === epoch) {
					inflight.delete(key);
					if (!shouldCache || shouldCache(value)) {
						seed(key, value, aliasesOf ? aliasesOf(key, value) : []);
					}
				}
				return value;
			},
			(failure) => {
				if (startedAt === epoch) {
					inflight.delete(key);
				}
				throw failure;
			}
		);
		inflight.set(key, promise);
		return { cached: false, promise };
	}

	function clear(): void {
		epoch += 1;
		resolved.clear();
		inflight.clear();
	}

	return { peek, seed, load, clear };
}

export interface WorthLoader {
	peek(by: Breakdown): NetWorth | undefined;
	load(by: Breakdown): LazyResult<NetWorth>;
}

/** Lazy breakdown loader seeded with `asset`, derived `total`, and any breakdown loaded initially. */
export function createWorthLoader(
	assets: NetWorth,
	fetchCut: (by: LazyBreakdown) => Promise<NetWorth>,
	initial?: { by: Breakdown; worth: NetWorth }
): WorthLoader {
	const cache = createLazyCache<Breakdown, NetWorth>(
		(by) => {
			if (by === 'asset') return Promise.resolve(assets);
			if (by === 'total') return Promise.resolve(totalWorth(assets));
			return fetchCut(by);
		},
		{ shouldCache: (worth) => worth.series !== null }
	);
	cache.seed('asset', assets);
	cache.seed('total', totalWorth(assets));
	if (
		initial &&
		initial.by !== 'asset' &&
		initial.by !== 'total' &&
		initial.worth.series !== null
	) {
		cache.seed(initial.by, initial.worth);
	}
	return { peek: cache.peek, load: cache.load };
}

export interface MonthLoader {
	peek(month: string): Month | undefined;
	load(month: string): LazyResult<Month>;
}

/** Lazy month loader seeded with the initial recap response. When loaded without `?month=` in
 * month mode, aliases both `''` and the returned `recap.month` so stepping away and back needs no
 * refetch. YTD responses (`YTD_KEY` / `recap.ytd`) are never aliased to `recap.month` (`YYYY-01`)
 * so switching back to January still fetches the single-month recap. */
export function createMonthLoader(
	initialParam: string,
	initialMonth: Month,
	fetchMonth: (month: string) => Promise<Month>
): MonthLoader {
	const aliasesOf = (asked: string, sent: Month): readonly string[] =>
		sent.month && asked !== YTD_KEY && !sent.month.ytd && sent.month.month !== asked
			? [sent.month.month]
			: [];
	const cache = createLazyCache<string, Month>(fetchMonth, {
		aliasesOf,
		shouldCache: (sent) => sent.month !== null
	});
	if (initialMonth.month !== null) {
		cache.seed(initialParam, initialMonth, aliasesOf(initialParam, initialMonth));
	}
	return { peek: cache.peek, load: cache.load };
}

interface LatestRunnerCallbacks<K, V> {
	subject: (key?: K) => string;
	onImmediate: (key: K, value: V) => void;
	onLoading: (key: K) => void;
	onSuccess: (key: K, value: V) => void;
	onError: (key: K, message: string) => void;
	onRedirect: (location: string) => void;
}

export interface LatestRunner<K> {
	run(key: K): void;
	reset(): void;
	dispose(): void;
}

/** Sequence-guarded coordinator over a lazy loader: serves cached hits synchronously, suppresses
 * stale resolutions/errors when superseded, and forwards 401 redirects. */
export function createLatestRunner<K, V>(
	loader: Pick<LazyCache<K, V>, 'load'>,
	callbacks: LatestRunnerCallbacks<K, V>
): LatestRunner<K> {
	let seq = 0;
	let disposed = false;

	function run(key: K): void {
		if (disposed) return;
		const ticket = ++seq;
		const result = loader.load(key);
		if (result.cached) {
			callbacks.onImmediate(key, result.value);
			return;
		}
		callbacks.onLoading(key);
		result.promise.then(
			(value) => {
				if (disposed || ticket !== seq) return;
				callbacks.onSuccess(key, value);
			},
			(failure) => {
				if (disposed || ticket !== seq) return;
				if (isRedirect(failure)) {
					callbacks.onRedirect(failure.location);
					return;
				}
				callbacks.onError(key, refusal(failure, callbacks.subject(key)));
			}
		);
	}

	function reset(): void {
		seq += 1;
	}

	function dispose(): void {
		disposed = true;
		seq += 1;
	}

	return { run, reset, dispose };
}

export interface LazyOverride<L, K, V> {
	loader: L;
	key: K;
	value: V;
	loading: boolean;
	error: string | null;
	missingRates: boolean;
}

interface SoftErrorPayload {
	errors: string[];
	missing_rates?: boolean;
}

interface OverrideRunnerOptions<
	L extends Pick<LazyCache<K, V>, 'load'>,
	K,
	V extends SoftErrorPayload
> {
	loader: L;
	fallbackKey: K;
	fallbackValue: V;
	read: () => LazyOverride<L, K, V> | null;
	write: (next: LazyOverride<L, K, V>) => void;
	isReady: (value: V) => boolean;
	subject: (key?: K) => string;
	onRedirect: (location: string) => void;
}

/** Coordinator over a lazy loader that keeps the last ready value visible while loading or on
 * soft/network errors, surfacing `missing_rates` for Fetch prices actions. */
export function createOverrideRunner<
	L extends Pick<LazyCache<K, V>, 'load'>,
	K,
	V extends SoftErrorPayload
>(options: OverrideRunnerOptions<L, K, V>): LatestRunner<K> {
	const { loader, fallbackKey, fallbackValue, read, write, isReady, subject, onRedirect } = options;
	const current = () => {
		const prev = read();
		return prev?.loader === loader
			? { key: prev.key, value: prev.value }
			: { key: fallbackKey, value: fallbackValue };
	};
	return createLatestRunner<K, V>(loader, {
		subject,
		onImmediate(chosen, sent) {
			write({ loader, key: chosen, value: sent, loading: false, error: null, missingRates: false });
		},
		onLoading() {
			write({ loader, ...current(), loading: true, error: null, missingRates: false });
		},
		onSuccess(chosen, sent) {
			if (isReady(sent)) {
				write({
					loader,
					key: chosen,
					value: sent,
					loading: false,
					error: null,
					missingRates: false
				});
			} else {
				write({
					loader,
					...current(),
					loading: false,
					error:
						sent.errors.join(' ') ||
						t('overview.notKnownWhy', {
							what: subject(chosen),
							why: t('api.unreachable')
						}),
					missingRates: Boolean(sent.missing_rates)
				});
			}
		},
		onError(_chosen, message) {
			write({ loader, ...current(), loading: false, error: message, missingRates: false });
		},
		onRedirect
	});
}

export interface LazyLoadState<V> {
	loader: () => Promise<V>;
	value: V | null;
	loading: boolean;
	error: string | null;
}

/** Run a one-shot lazy promise loader scoped to `loader` identity, returning an effect cleanup
 * that ignores late resolutions after cancellation. Skips work when `current` already holds a
 * resolved value for the same `loader`. */
export function runLazyLoad<V>(
	loader: () => Promise<V>,
	current: LazyLoadState<V> | null,
	write: (next: LazyLoadState<V>) => void,
	errorText: () => string
): (() => void) | undefined {
	if (current?.loader === loader && current.value !== null) return;
	let cancelled = false;
	write({ loader, value: null, loading: true, error: null });
	loader().then(
		(sent) => {
			if (!cancelled) write({ loader, value: sent, loading: false, error: null });
		},
		() => {
			if (!cancelled) {
				write({ loader, value: null, loading: false, error: errorText() });
			}
		}
	);
	return () => {
		cancelled = true;
	};
}
