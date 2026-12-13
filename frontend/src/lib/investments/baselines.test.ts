import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { BaselineOption, Session } from '#lib/types.js';
import { load } from '../../routes/investments/+page.js';
import { perfCacheKey } from './portfolioPerformance.js';
import {
	COMPARE_STORAGE_KEY,
	baselineLabel,
	baselineSubtitle,
	compareButtonLabel,
	compareParamFor,
	groupBaselines,
	parseCompareParam,
	readStoredCompare,
	resetStoredCompareFallback,
	resolveCompareSelection,
	sanitizeCompareParam,
	writeStoredCompare
} from './baselines.js';

const OPTIONS: BaselineOption[] = [
	{ key: 'sp500', kind: 'asset', symbols: ['VOO'] },
	{ key: 'gold', kind: 'asset', symbols: ['GLD'] },
	{ key: '60_40', kind: 'portfolio', symbols: ['URTH', 'BNDW'] },
	{ key: 'CHSPI.SW', kind: 'custom', symbols: ['CHSPI.SW'] }
];

function memoryStorage(initial: Record<string, string> = {}) {
	const map = new Map<string, string>(Object.entries(initial));
	return {
		getItem: (key: string) => map.get(key) ?? null,
		setItem: (key: string, value: string) => {
			map.set(key, value);
		},
		raw: () => map.get(COMPARE_STORAGE_KEY) ?? null
	};
}

function throwingStorage() {
	return {
		getItem: () => {
			throw new DOMException('Blocked', 'SecurityError');
		},
		setItem: () => {
			throw new DOMException('Blocked', 'SecurityError');
		}
	};
}

function sampleSession(overrides: Partial<Session['ui']> = {}): Session {
	return {
		people: [],
		has_data: true,
		currencies: ['CHF', 'USD', 'EUR'],
		currency: 'CHF',
		table_currencies: ['CHF', 'USD', 'EUR'],
		default_owner: null,
		languages: ['en', 'it'],
		language: 'en',
		read_only: overrides.editable === false,
		signing: false,
		rules: true,
		prices: true,
		typing: [],
		token: 'tok',
		build: { version: '0.1.0', sha: 'abc1234', date: '2026-08-31' },
		ui: {
			currency_display: 'symbol',
			top_bar_selectors: false,
			cashflow_salary_metrics: true,
			securities_show_options: true,
			investments_compare: [],
			asset_palette: 'classic',
			asset_colors: {},
			onboarding_completed: false,
			editable: true,
			...overrides
		}
	};
}

afterEach(() => {
	resetStoredCompareFallback();
});

describe('baselines helpers', () => {
	it('parses, normalizes, deduplicates, and serializes compare query parameters', () => {
		expect(parseCompareParam(null)).toEqual([]);
		expect(parseCompareParam('  ')).toEqual([]);
		expect(parseCompareParam('SP500|60_40,chspi.sw|sp500')).toEqual(['sp500', '60_40', 'CHSPI.SW']);
		expect(sanitizeCompareParam('SP500, 60_40')).toBe('sp500|60_40');
		expect(sanitizeCompareParam('')).toBeNull();
		expect(compareParamFor(new Set(['60_40', 'sp500']), OPTIONS)).toBe('sp500|60_40');
		expect(compareParamFor(new Set(), OPTIONS)).toBeNull();
	});

	it('formats localized labels, subtitles, trigger labels, and groups in English and Italian', () => {
		expect(baselineLabel('sp500')).toBe('S&P 500');
		expect(baselineLabel('60_40')).toBe('60/40 Global');
		expect(baselineLabel('CHSPI.SW')).toBe('CHSPI.SW');
		expect(baselineSubtitle(OPTIONS[0])).toBe('US large-cap equities · VOO');
		expect(baselineSubtitle(OPTIONS[3])).toBe('CHSPI.SW');
		expect(compareButtonLabel([])).toBe('Compare');
		expect(compareButtonLabel(['sp500'])).toBe('S&P 500');
		expect(compareButtonLabel(['sp500', '60_40'])).toBe('Compare (2)');

		const groups = groupBaselines(OPTIONS);
		expect(groups.map((g) => g.heading)).toEqual(['Assets', 'Model portfolios', 'Custom']);
		const withExtra = groupBaselines(OPTIONS.slice(0, 3), ['sp500', 'VT']);
		expect(withExtra.find((g) => g.kind === 'custom')?.items.map((i) => i.key)).toEqual(['VT']);

		setLanguage('it');
		try {
			expect(baselineLabel('gold')).toBe('Oro');
			expect(baselineLabel('60_40')).toBe('60/40 Globale');
			expect(compareButtonLabel([])).toBe('Confronta');
			expect(compareButtonLabel(['sp500', 'gold'])).toBe('Confronta (2)');
		} finally {
			setLanguage('en');
		}
	});
});

describe('benchmark persistence storage helpers', () => {
	it('distinguishes unset (null) from explicitly cleared ([]) and deduplicates valid arrays', () => {
		const storage = memoryStorage();
		expect(readStoredCompare(storage)).toBeNull();

		writeStoredCompare(['SP500', 'vt', 'sp500', '  '], storage);
		expect(storage.raw()).toBe('["sp500","VT"]');
		expect(readStoredCompare(storage)).toEqual(['sp500', 'VT']);

		writeStoredCompare([], storage);
		expect(storage.raw()).toBe('[]');
		expect(readStoredCompare(storage)).toEqual([]);
	});

	it('returns null for corrupt JSON or non-string arrays', () => {
		expect(readStoredCompare(memoryStorage({ [COMPARE_STORAGE_KEY]: '{bad' }))).toBeNull();
		expect(readStoredCompare(memoryStorage({ [COMPARE_STORAGE_KEY]: '"VT"' }))).toBeNull();
		expect(readStoredCompare(memoryStorage({ [COMPARE_STORAGE_KEY]: '[1, 2]' }))).toBeNull();
	});

	it('keeps an in-memory session fallback without throwing when storage is blocked', () => {
		const blocked = throwingStorage();
		expect(readStoredCompare(blocked)).toBeNull();
		expect(() => writeStoredCompare(['sp500', 'VT'], blocked)).not.toThrow();
		expect(readStoredCompare(blocked)).toEqual(['sp500', 'VT']);

		writeStoredCompare([], blocked);
		expect(readStoredCompare(blocked)).toEqual([]);
	});

	it('resolves compare selection with URL > read-only localStorage > scrooge.yaml precedence', () => {
		const storage = memoryStorage({ [COMPARE_STORAGE_KEY]: '["gold"]' });

		// 1. Explicit URL parameter always wins (both populated and empty).
		expect(
			resolveCompareSelection(
				new URLSearchParams('compare=VT,VOO'),
				{ editable: true, investments_compare: ['sp500'] },
				storage
			)
		).toEqual({ selected: ['VT', 'VOO'], explicit: true });

		expect(
			resolveCompareSelection(
				new URLSearchParams('compare='),
				{ editable: false, investments_compare: ['sp500'] },
				storage
			)
		).toEqual({ selected: [], explicit: true });

		// 2. Writable mode uses scrooge.yaml and ignores stale localStorage.
		expect(
			resolveCompareSelection(
				new URLSearchParams(),
				{ editable: true, investments_compare: ['sp500', '60_40'] },
				storage
			)
		).toEqual({ selected: ['sp500', '60_40'], explicit: false });

		// 3. Read-only mode uses localStorage override (including explicit empty '[]'), falling back
		// to scrooge.yaml when unset or corrupt.
		expect(
			resolveCompareSelection(
				new URLSearchParams(),
				{ editable: false, investments_compare: ['sp500'] },
				storage
			)
		).toEqual({ selected: ['gold'], explicit: false });

		const cleared = memoryStorage({ [COMPARE_STORAGE_KEY]: '[]' });
		expect(
			resolveCompareSelection(
				new URLSearchParams(),
				{ editable: false, investments_compare: ['sp500'] },
				cleared
			)
		).toEqual({ selected: [], explicit: false });

		const unset = memoryStorage();
		expect(
			resolveCompareSelection(
				new URLSearchParams(),
				{ editable: false, investments_compare: ['sp500'] },
				unset
			)
		).toEqual({ selected: ['sp500'], explicit: false });

		const corrupt = memoryStorage({ [COMPARE_STORAGE_KEY]: 'not-json' });
		expect(
			resolveCompareSelection(
				new URLSearchParams(),
				{ editable: false, investments_compare: ['sp500'] },
				corrupt
			)
		).toEqual({ selected: ['sp500'], explicit: false });
	});
});

describe('investments page loader benchmark persistence', () => {
	const json = (body: unknown, status = 200) =>
		new Response(JSON.stringify(body), {
			status,
			headers: { 'content-type': 'application/json' }
		});

	async function runLoad(
		href: string,
		session: Session,
		perfResponder: (url: URL) => Response | Promise<Response>
	) {
		const requested: string[] = [];
		const fetchMock = vi.fn<typeof globalThis.fetch>(async (input) => {
			const target = typeof input === 'string' ? input : input.toString();
			requested.push(target);
			const parsed = new URL(target, 'http://127.0.0.1');
			if (
				parsed.pathname === '/api/performance' ||
				parsed.pathname === '/api/portfolio-performance'
			) {
				return perfResponder(parsed);
			}
			return json({ holdings: null, pensions: null, errors: [] });
		});
		const event = {
			fetch: fetchMock,
			url: new URL(href, 'http://127.0.0.1'),
			parent: async () => ({ session }),
			untrack: <T>(fn: () => T) => fn()
		} as unknown as Parameters<typeof load>[0];
		const result = await load(event);
		if (!result) throw new Error('the load returned nothing');
		return { result, requested };
	}

	it('passes persisted ui.investments_compare and accounts to /api/performance and /api/portfolio-performance', async () => {
		const session = sampleSession({ editable: true, investments_compare: ['sp500', 'VT'] });
		const { result, requested } = await runLoad(
			'/app/investments?owner=Anna&currency=USD&range=1y&accounts=Anna:IBKR',
			session,
			() => json({ performance: null, errors: [] })
		);
		const first = await result.portfolioPerf;
		await result.performance;
		const perfCalls = requested.filter((item) => item.startsWith('/api/performance'));
		expect(perfCalls).toHaveLength(1);
		const perfUrl = new URL(perfCalls[0], 'http://127.0.0.1');
		expect(perfUrl.searchParams.get('range')).toBe('1y');
		expect(perfUrl.searchParams.get('compare')).toBe('sp500|VT');

		const portfolioCalls = requested.filter((item) =>
			item.startsWith('/api/portfolio-performance')
		);
		expect(portfolioCalls).toHaveLength(1);
		const portfolioUrl = new URL(portfolioCalls[0], 'http://127.0.0.1');
		expect(portfolioUrl.searchParams.get('owner')).toBe('Anna');
		expect(portfolioUrl.searchParams.get('currency')).toBe('USD');
		expect(portfolioUrl.searchParams.get('range')).toBe('1y');
		expect(portfolioUrl.searchParams.get('accounts')).toBe('Anna:IBKR');
		expect(portfolioUrl.searchParams.get('compare')).toBe('sp500|VT');
		expect(result.compareSelected).toEqual(['sp500', 'VT']);
		expect(first?.compareSelected).toEqual(['sp500', 'VT']);
		expect(first?.key).toBe(perfCacheKey('1y', 'Anna:IBKR', 'sp500|VT'));
		expect(result.initialPortfolioPerfKey).toBe(first?.key);
		expect(result.portfolioPerfLoader?.peek(first!.key)).toBe(first?.response);
	});

	it('retries /api/performance and /api/portfolio-performance once without compare when a stale persisted ticker returns 400', async () => {
		const session = sampleSession({ editable: true, investments_compare: ['REMOVED'] });
		const { result, requested } = await runLoad('/app/investments?range=ytd', session, (url) => {
			if (url.searchParams.get('compare') === 'REMOVED') {
				return json({ errors: ['Unknown benchmark: REMOVED.'] }, 400);
			}
			return json({ performance: null, errors: [] });
		});
		const first = await result.portfolioPerf;
		await result.performance;
		const perfCalls = requested.filter((item) => item.startsWith('/api/performance'));
		expect(perfCalls).toHaveLength(2);
		expect(new URL(perfCalls[0], 'http://127.0.0.1').searchParams.get('compare')).toBe('REMOVED');
		expect(new URL(perfCalls[1], 'http://127.0.0.1').searchParams.has('compare')).toBe(false);

		const portfolioCalls = requested.filter((item) =>
			item.startsWith('/api/portfolio-performance')
		);
		expect(portfolioCalls).toHaveLength(2);
		expect(new URL(portfolioCalls[0], 'http://127.0.0.1').searchParams.get('compare')).toBe(
			'REMOVED'
		);
		expect(new URL(portfolioCalls[1], 'http://127.0.0.1').searchParams.has('compare')).toBe(false);
		// The page opens with what was asked; the streamed answer says it was asked without it.
		expect(result.compareSelected).toEqual(['REMOVED']);
		expect(result.initialPortfolioPerfKey).toBe(perfCacheKey('ytd', null, 'REMOVED'));
		expect(first?.compareSelected).toEqual([]);
		expect(first?.key).toBe(perfCacheKey('ytd', null, null));
		expect(result.portfolioPerfLoader?.peek(first!.key)).toBe(first?.response);
		expect(result.portfolioPerfLoader?.peek(result.initialPortfolioPerfKey)).toBeUndefined();
	});

	it('streams HTTP 400 for an explicit invalid ?compare= URL parameter, still opening the page', async () => {
		const session = sampleSession({ editable: true, investments_compare: ['sp500'] });
		const { result, requested } = await runLoad('/app/investments?compare=UNKNOWN', session, () =>
			json({ errors: ['Unknown benchmark: UNKNOWN.'] }, 400)
		);
		expect(result.held).toEqual({ holdings: null, pensions: null, errors: [] });
		await expect(result.portfolioPerf).rejects.toMatchObject({ status: 400 });
		await expect(result.performance).rejects.toMatchObject({ status: 400 });
		expect(requested.filter((item) => item.includes('compare='))).toHaveLength(2);
	});

	it('opens the page once holdings and pensions are in, while both performances still stream', async () => {
		const session = sampleSession({ editable: true, investments_compare: [] });
		const slow: ((sent: Response) => void)[] = [];
		const { result, requested } = await runLoad(
			'/app/investments?view=holdings&holding=ACME%7CUSD%7CStocks',
			session,
			() => new Promise<Response>((resolve) => slow.push(resolve))
		);
		expect(result.held).not.toBeNull();
		expect(result.pensions).not.toBeNull();
		expect(requested.map((item) => new URL(item, 'http://127.0.0.1').pathname).sort()).toEqual([
			'/api/debt',
			'/api/holdings',
			'/api/pensions',
			'/api/performance',
			'/api/portfolio-performance'
		]);
		let settled = false;
		void result.portfolioPerf?.then(() => (settled = true));
		await Promise.resolve();
		expect(settled).toBe(false);

		for (const resolve of slow) resolve(json({ performance: null, errors: [] }));
		const first = await result.portfolioPerf;
		expect(first?.response).toEqual({ performance: null, errors: [] });
		expect(first?.compareSelected).toEqual([]);
		await expect(result.performance).resolves.toEqual({ performance: null, errors: [] });
	});

	it('streams nothing for the payouts view', async () => {
		const session = sampleSession({ editable: true, investments_compare: [] });
		const { result } = await runLoad('/app/investments?view=payouts', session, () =>
			json({ performance: null, errors: [] })
		);
		expect(result.performance).toBeNull();
		expect(result.portfolioPerf).toBeNull();
		expect(result.portfolioPerfLoader).toBeNull();
	});
});
