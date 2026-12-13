import { isHttpError, isRedirect } from '@sveltejs/kit';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	clearGetCache,
	errorMessage,
	get,
	getWithToken,
	post,
	send,
	setGetCacheEnabled
} from './api.js';

describe('API client helpers', () => {
	afterEach(() => {
		setGetCacheEnabled(false);
		setLanguage('en');
		vi.useRealTimers();
		vi.unstubAllGlobals();
	});

	it('reads JSON with optional query parameters, redirects on 401, and throws HttpError on 4xx', async () => {
		vi.stubGlobal('location', {
			pathname: '/app/accounts',
			search: '?owner=Anna',
			assign: vi.fn()
		});
		const okFetch = vi.fn(async () => new Response(JSON.stringify({ value: 42 }), { status: 200 }));
		expect(
			await get<{ value: number }>(okFetch, '/api/x', new URLSearchParams('owner=Anna'))
		).toEqual({ value: 42 });
		expect(okFetch).toHaveBeenCalledWith('/api/x?owner=Anna');

		const unauth = vi.fn(async () => new Response('', { status: 401 }));
		try {
			await get(unauth, '/api/x');
			expect.unreachable();
		} catch (caught) {
			expect(isRedirect(caught)).toBe(true);
		}

		const bad = vi.fn(
			async () => new Response(JSON.stringify({ errors: ['Bad field.'] }), { status: 400 })
		);
		try {
			await get(bad, '/api/x');
			expect.unreachable();
		} catch (caught) {
			expect(isHttpError(caught, 400)).toBe(true);
		}
	});

	it('sends JSON or FormData with X-Token, handles 401/403/network errors, and extracts errorMessage', async () => {
		const assign = vi.fn();
		vi.stubGlobal('location', { pathname: '/app/settings', search: '', assign });

		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response(JSON.stringify({ count: 3, errors: [] }), { status: 200 }))
		);
		const tested = await getWithToken<{ count: number }>('/api/settings/rules/test?match=A', 'tok');
		expect(tested).toEqual({ ok: true, status: 200, sent: { count: 3, errors: [] } });
		expect(errorMessage(tested)).toBeNull();

		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response('Forbidden', { status: 403 }))
		);
		const stale = await send('/api/x', { a: 1 }, 'tok');
		expect(stale.ok).toBe(false);
		expect(errorMessage(stale)).toContain('reload');

		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response('', { status: 401 }))
		);
		const signedOut = await send('/api/x', new FormData(), 'tok');
		expect(signedOut.status).toBe(401);
		expect(assign).toHaveBeenCalledWith('/login?next=%2Fapp%2Fsettings');

		vi.stubGlobal(
			'fetch',
			vi.fn(async () => {
				throw new TypeError('Failed to fetch');
			})
		);
		const offline = await getWithToken('/api/x', 'tok');
		expect(offline.status).toBe(0);
		expect(errorMessage(offline)).toContain('could not be reached');

		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response(JSON.stringify({ errors: [] }), { status: 409 }))
		);
		await expect(post('/api/x', {}, 'tok')).rejects.toThrow('The change was refused.');
	});

	it('caches GET responses by language, deduplicates concurrent calls, expires by TTL/LRU, and invalidates on send', async () => {
		vi.useFakeTimers();
		setGetCacheEnabled(true);

		let calls = 0;
		const okFetch = vi.fn(async () => {
			calls += 1;
			return new Response(JSON.stringify({ seq: calls }), { status: 200 });
		});

		expect(await get<{ seq: number }>(okFetch, '/api/items')).toEqual({ seq: 1 });
		expect(await get<{ seq: number }>(okFetch, '/api/items')).toEqual({ seq: 1 });
		expect(okFetch).toHaveBeenCalledTimes(1);

		setLanguage('it');
		expect(await get<{ seq: number }>(okFetch, '/api/items')).toEqual({ seq: 2 });
		expect(okFetch).toHaveBeenCalledTimes(2);
		setLanguage('en');
		expect(await get<{ seq: number }>(okFetch, '/api/items')).toEqual({ seq: 1 });
		expect(okFetch).toHaveBeenCalledTimes(2);

		vi.advanceTimersByTime(60_001);
		expect(await get<{ seq: number }>(okFetch, '/api/items')).toEqual({ seq: 3 });
		expect(okFetch).toHaveBeenCalledTimes(3);

		clearGetCache();
		let resolveSlow!: (res: Response) => void;
		const slowFetch = vi.fn(
			() =>
				new Promise<Response>((resolve) => {
					resolveSlow = resolve;
				})
		);
		const first = get<{ seq: number }>(slowFetch, '/api/concurrent');
		const second = get<{ seq: number }>(slowFetch, '/api/concurrent');
		expect(slowFetch).toHaveBeenCalledTimes(1);
		resolveSlow(new Response(JSON.stringify({ seq: 99 }), { status: 200 }));
		expect(await Promise.all([first, second])).toEqual([{ seq: 99 }, { seq: 99 }]);

		let resolveStale!: (res: Response) => void;
		const staleFetch = vi.fn(
			() =>
				new Promise<Response>((resolve) => {
					resolveStale = resolve;
				})
		);
		const stalePromise = get<{ seq: number }>(staleFetch, '/api/mutating');
		vi.stubGlobal(
			'fetch',
			vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }))
		);
		await send('/api/mutate', { updated: true }, 'tok');
		resolveStale(new Response(JSON.stringify({ seq: 10 }), { status: 200 }));
		expect(await stalePromise).toEqual({ seq: 10 });

		expect(await get<{ seq: number }>(okFetch, '/api/mutating')).toEqual({ seq: 4 });
		expect(await get<{ seq: number }>(okFetch, '/api/concurrent')).toEqual({ seq: 5 });

		clearGetCache();
		const failingFetch = vi.fn(
			async () => new Response(JSON.stringify({ errors: ['Nope'] }), { status: 500 })
		);
		await expect(get(failingFetch, '/api/fail')).rejects.toBeDefined();
		expect(await get<{ seq: number }>(okFetch, '/api/fail')).toEqual({ seq: 6 });

		clearGetCache();
		for (let idx = 0; idx < 130; ++idx) {
			await get<{ seq: number }>(okFetch, `/api/lru/${idx}`);
		}
		const countAfterFill = okFetch.mock.calls.length;
		await get<{ seq: number }>(okFetch, '/api/lru/129');
		expect(okFetch.mock.calls.length).toBe(countAfterFill);
		await get<{ seq: number }>(okFetch, '/api/lru/0');
		expect(okFetch.mock.calls.length).toBe(countAfterFill + 1);
	});

	it('forwards AbortSignal to fetch, rejects pre-aborted signals, and isolates signal-bound calls from shared inflight dedup', async () => {
		setGetCacheEnabled(true);
		const controller = new AbortController();
		const okFetch = vi.fn(async () => new Response(JSON.stringify({ ok: 1 }), { status: 200 }));

		expect(await get<{ ok: number }>(okFetch, '/api/detail', undefined, controller.signal)).toEqual(
			{ ok: 1 }
		);
		expect(okFetch).toHaveBeenCalledWith('/api/detail', { signal: controller.signal });

		// Cached value is served immediately without calling fetch again.
		expect(await get<{ ok: number }>(okFetch, '/api/detail', undefined, controller.signal)).toEqual(
			{ ok: 1 }
		);
		expect(okFetch).toHaveBeenCalledTimes(1);

		// Pre-aborted signal rejects immediately even when cached.
		const aborted = new AbortController();
		aborted.abort();
		await expect(get(okFetch, '/api/detail', undefined, aborted.signal)).rejects.toThrow();
		expect(okFetch).toHaveBeenCalledTimes(1);

		// Aborting a signal-bound call does not break an unsignaled concurrent call for the same URL.
		clearGetCache();
		let resolveUnsignaled!: (res: Response) => void;
		const splitFetch = vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
			if (init?.signal) {
				return new Promise<Response>((_resolve, reject) => {
					init.signal?.addEventListener('abort', () =>
						reject(new DOMException('Aborted', 'AbortError'))
					);
				});
			}
			return new Promise<Response>((resolve) => {
				resolveUnsignaled = resolve;
			});
		});
		const c1 = new AbortController();
		const signaledPromise = get<{ ok: number }>(splitFetch, '/api/shared', undefined, c1.signal);
		const unsignaledPromise = get<{ ok: number }>(splitFetch, '/api/shared');
		c1.abort();
		await expect(signaledPromise).rejects.toThrow('Aborted');
		resolveUnsignaled(new Response(JSON.stringify({ ok: 2 }), { status: 200 }));
		expect(await unsignaledPromise).toEqual({ ok: 2 });
	});
});
