import { isRedirect } from '@sveltejs/kit';
import { get } from '#lib/api.js';
import { resolveCompareSelection } from '#lib/investments/baselines.js';
import { whyNot } from '#lib/investments/costs.js';
import { rangeOf, resolveView, type Range } from '#lib/investments/performance.js';
import {
	createPortfolioPerfLoader,
	perfCacheKey,
	sanitizeAccountsParam
} from '#lib/investments/portfolioPerformance.js';
import {
	streamed,
	withCompareFallback,
	type FirstPortfolioPerf
} from '#lib/investments/streamed.js';
import type {
	Holdings,
	InvestmentCosts,
	InvestmentDebt,
	InvestmentIncome,
	InvestmentPensions,
	InvestmentPerformance,
	PortfolioPerformanceResponse
} from '#lib/types.js';
import { pick } from '#lib/view.js';
import type { PageLoad } from './$types';

// Default view (`holdings`, plus legacy `view=performance`) waits for holdings and pensions, and
// streams performance (for AccountsBreakdown) and portfolio-performance (for PerformanceHero):
// both are slow on a cold server cache, and following a link to a holding must not wait on them.
// `view=payouts` (or legacy `view=income`) loads payouts and costs.
export const load: PageLoad = async ({ fetch, url, parent, untrack }) => {
	const readUntracked = <T>(fn: () => T): T => (untrack ? untrack(fn) : fn());

	if (resolveView(url.searchParams.get('view')) === 'payouts') {
		// What investing cost each year is under what was paid, whatever the range. Costs that
		// cannot be loaded leave what was paid shown, and their panel says why.
		const [income, costs] = await Promise.all([
			get<InvestmentIncome>(
				fetch,
				'/api/income',
				pick(url, ['owner', 'currency', 'from', 'to', 'range'])
			),
			get<InvestmentCosts>(fetch, '/api/costs', pick(url, ['owner', 'currency'])).then(
				(sent) => ({ sent, unavailable: '' }),
				(failed: unknown) => {
					if (isRedirect(failed)) throw failed;
					return { sent: null, unavailable: whyNot(failed) };
				}
			)
		]);
		return {
			held: null,
			pensions: null,
			debt: null,
			performance: null,
			portfolioPerf: null,
			portfolioPerfLoader: null,
			initialPortfolioPerfKey: '',
			compareSelected: [] as string[],
			income,
			costs
		};
	}

	const { session } = await parent();
	const asked = pick(url, ['owner', 'currency']);
	const range = rangeOf(url.searchParams.get('range'));
	const accountsParam = readUntracked(() =>
		sanitizeAccountsParam(url.searchParams.get('accounts'), asked.get('owner'))
	);
	const resolved = resolveCompareSelection(url.searchParams, session.ui);
	const compareParam = resolved.selected.length ? resolved.selected.join('|') : null;

	const fetchPortfolioPerf = (over: Range, accounts: string | null, compare: string | null) =>
		get<PortfolioPerformanceResponse>(
			fetch,
			'/api/portfolio-performance',
			new URLSearchParams([
				...asked,
				['range', over],
				...(accounts ? ([['accounts', accounts]] as [string, string][]) : []),
				...(compare ? ([['compare', compare]] as [string, string][]) : [])
			])
		);
	const portfolioPerfLoader = createPortfolioPerfLoader(fetchPortfolioPerf);

	const performance = streamed(
		withCompareFallback(
			(compare) => {
				const perfQuery = pick(url, ['owner', 'currency', 'range']);
				if (compare) perfQuery.set('compare', compare);
				return get<InvestmentPerformance>(fetch, '/api/performance', perfQuery);
			},
			compareParam,
			resolved.explicit
		).then(({ value }) => value)
	);
	const portfolioPerf = streamed(
		withCompareFallback(
			(compare) => fetchPortfolioPerf(range, accountsParam, compare),
			compareParam,
			resolved.explicit
		).then(({ value, compare }): FirstPortfolioPerf => {
			const key = perfCacheKey(range, accountsParam, compare);
			portfolioPerfLoader.seed(key, value);
			return { response: value, key, compareSelected: compare ? resolved.selected : [] };
		})
	);

	const [held, pensions, debt] = await Promise.all([
		get<Holdings>(fetch, '/api/holdings', asked),
		get<InvestmentPensions>(fetch, '/api/pensions', asked),
		get<InvestmentDebt>(fetch, '/api/debt', pick(url, ['owner', 'currency', 'range']))
	]);
	return {
		held,
		pensions,
		debt,
		performance,
		portfolioPerf,
		portfolioPerfLoader,
		initialPortfolioPerfKey: perfCacheKey(range, accountsParam, compareParam),
		compareSelected: resolved.selected,
		income: null,
		costs: null
	};
};
