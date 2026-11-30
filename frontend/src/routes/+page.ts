import { get } from '#lib/api.js';
import { sanitizeCompareParam } from '#lib/investments/baselines.js';
import { loaded, paidLabel, returnedLabel, type Loaded } from '#lib/overview/investments.js';
import {
	BREAKDOWNS,
	createMonthLoader,
	createWorthLoader,
	RECAP_MODES,
	totalWorth,
	YTD_KEY,
	type LazyBreakdown
} from '#lib/overview/lazy.js';
import {
	createPortfolioPerfLoader,
	perfCacheKey,
	sanitizeAccountsParam
} from '#lib/overview/portfolioPerformance.js';
import { DEFAULT_RANGE, type Range } from '#lib/overview/range.js';
import { parseRange } from '#lib/period.js';
import type {
	Attention,
	InvestmentIncome,
	InvestmentPerformance,
	Month,
	NetWorth,
	NetWorthMonths,
	Overview,
	PortfolioPerformanceResponse
} from '#lib/types.js';
import { oneOf, pick } from '#lib/view.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url, parent, untrack }) => {
	const { session } = await parent();
	// Only owner and currency reload the page; by, month, and range switch in place via shallow
	// URL updates and lazy per-scope caches.
	const whose = pick(url, ['owner', 'currency']);
	// The chart is cut by person only when there are several and they are all shown.
	const people = session.people.length > 1 && !whose.get('owner');
	const { by, monthParam, recapMode, range, view, accountsParam, compareParam } = untrack(() => {
		const asked = oneOf(url, 'by', BREAKDOWNS, 'asset');
		return {
			by: asked === 'owner' && !people ? ('asset' as const) : asked,
			monthParam: url.searchParams.get('month') ?? '',
			recapMode: oneOf(url, 'recap', RECAP_MODES, 'month'),
			range: parseRange(url.searchParams.get('range'), DEFAULT_RANGE),
			view: url.searchParams.get('view'),
			accountsParam: sanitizeAccountsParam(url.searchParams.get('accounts'), whose.get('owner')),
			compareParam: sanitizeCompareParam(url.searchParams.get('compare'))
		};
	});
	const initialRecapKey = recapMode === 'ytd' ? YTD_KEY : monthParam;
	const fetchCut = (cut: LazyBreakdown) =>
		get<NetWorth>(fetch, '/api/networth', new URLSearchParams([...whose, ['by', cut]]));
	const fetchMonth = (asked: string) =>
		get<Month>(
			fetch,
			'/api/month',
			asked === YTD_KEY
				? new URLSearchParams([...whose, ['recap', 'ytd']])
				: asked
					? new URLSearchParams([...whose, ['month', asked]])
					: whose
		);
	const fetchPortfolioPerf = (over: Range, accounts: string | null, compare: string | null) =>
		get<PortfolioPerformanceResponse>(
			fetch,
			'/api/portfolio-performance',
			new URLSearchParams([
				...whose,
				['range', over],
				...(accounts ? ([['accounts', accounts]] as [string, string][]) : []),
				...(compare ? ([['compare', compare]] as [string, string][]) : [])
			])
		);
	// What the investments returned over a range, asked once a range is first looked at: the
	// range changes only the address, so another is asked when it is chosen. Neither that nor
	// what they paid is waited for: the card shows each when it comes, and what the app cannot
	// answer for as a sentence, so neither holds up nor stops the page.
	const returns = new Map<Range, Promise<Loaded<InvestmentPerformance>>>();
	const returnsOver = (over: Range) => {
		let asked = returns.get(over);
		if (!asked) {
			const query = new URLSearchParams([...whose, ['range', over]]);
			asked = loaded(get<InvestmentPerformance>(fetch, '/api/performance', query), returnedLabel());
			returns.set(over, asked);
		}
		return asked;
	};
	returnsOver(range);
	const paid = loaded(get<InvestmentIncome>(fetch, '/api/income', whose), paidLabel());
	// The allocation sets each type against the range: the chart's own series, when cut by type.
	// `total` is derived in memory from `asset`; only `owner` and `liquidity` need a second call.
	const [shown, assets, cut, month, attention, initialPerf] = await Promise.all([
		get<Overview>(fetch, '/api/overview', whose),
		get<NetWorth>(fetch, '/api/networth', new URLSearchParams([...whose, ['by', 'asset']])),
		by === 'owner' || by === 'liquidity' ? fetchCut(by) : null,
		fetchMonth(initialRecapKey),
		get<Attention>(fetch, '/api/attention', new URLSearchParams([...whose, ['recurring', '1']])),
		view === 'performance' ? fetchPortfolioPerf(range, accountsParam, compareParam) : null
	]);
	const worth = cut ?? (by === 'total' ? totalWorth(assets) : assets);
	const worthLoader = createWorthLoader(
		assets,
		fetchCut,
		cut ? { by: by as LazyBreakdown, worth: cut } : undefined
	);
	const monthLoader = createMonthLoader(initialRecapKey, month, fetchMonth);
	const initialPerfKey = perfCacheKey(range, accountsParam, compareParam);
	const perfLoader = createPortfolioPerfLoader(
		fetchPortfolioPerf,
		initialPerf ? { key: initialPerfKey, response: initialPerf } : undefined
	);
	// The month-end table values everything once more, in each of its currencies: it is asked
	// for only once the table dialog opens (`table=1` or legacy `view=table`, neither of which
	// reloads the page), and kept until the page loads again.
	let ends: Promise<NetWorthMonths> | undefined;
	const monthEnds = () => (ends ??= get<NetWorthMonths>(fetch, '/api/networth/months', whose));
	return {
		shown,
		assets,
		worth,
		by,
		people,
		month,
		recapKey: initialRecapKey,
		worthLoader,
		monthLoader,
		perfLoader,
		initialPerf,
		initialPerfKey,
		attention,
		monthEnds,
		returnsOver,
		paid
	};
};
