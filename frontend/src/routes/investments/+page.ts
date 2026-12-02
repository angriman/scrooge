import { isHttpError, isRedirect } from '@sveltejs/kit';
import { get } from '#lib/api.js';
import { resolveCompareSelection } from '#lib/investments/baselines.js';
import { whyNot } from '#lib/investments/costs.js';
import { rangeOf, resolveView, type Range } from '#lib/investments/performance.js';
import {
	createPortfolioPerfLoader,
	perfCacheKey,
	sanitizeAccountsParam
} from '#lib/investments/portfolioPerformance.js';
import type {
	Holdings,
	InvestmentCosts,
	InvestmentIncome,
	InvestmentPensions,
	InvestmentPerformance,
	PortfolioPerformanceResponse
} from '#lib/types.js';
import { pick } from '#lib/view.js';
import type { PageLoad } from './$types';

// Default view (`holdings`, plus legacy `view=performance`) loads holdings, pensions,
// performance (for AccountsBreakdown), and portfolio-performance (for PerformanceHero)
// concurrently; `view=payouts` (or legacy `view=income`) loads payouts and costs.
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
	const perfQuery = pick(url, ['owner', 'currency', 'range']);
	const range = rangeOf(url.searchParams.get('range'));
	const accountsParam = readUntracked(() =>
		sanitizeAccountsParam(url.searchParams.get('accounts'), asked.get('owner'))
	);
	const resolved = resolveCompareSelection(url.searchParams, session.ui);
	const compareParam = resolved.selected.length ? resolved.selected.join('|') : null;
	if (compareParam) perfQuery.set('compare', compareParam);

	let compareSelected = resolved.selected;
	let effectiveCompareParam = compareParam;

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

	const loadPerformance = async () => {
		try {
			return await get<InvestmentPerformance>(fetch, '/api/performance', perfQuery);
		} catch (failed: unknown) {
			if (!resolved.explicit && compareParam && isHttpError(failed) && failed.status === 400) {
				compareSelected = [];
				effectiveCompareParam = null;
				const fallbackQuery = pick(url, ['owner', 'currency', 'range']);
				return await get<InvestmentPerformance>(fetch, '/api/performance', fallbackQuery);
			}
			throw failed;
		}
	};

	const loadPortfolioPerf = async () => {
		try {
			return await fetchPortfolioPerf(range, accountsParam, compareParam);
		} catch (failed: unknown) {
			if (!resolved.explicit && compareParam && isHttpError(failed) && failed.status === 400) {
				compareSelected = [];
				effectiveCompareParam = null;
				return await fetchPortfolioPerf(range, accountsParam, null);
			}
			throw failed;
		}
	};

	const [held, pensions, performance, portfolioPerf] = await Promise.all([
		get<Holdings>(fetch, '/api/holdings', asked),
		get<InvestmentPensions>(fetch, '/api/pensions', asked),
		loadPerformance(),
		loadPortfolioPerf()
	]);
	const initialPortfolioPerfKey = perfCacheKey(range, accountsParam, effectiveCompareParam);
	const portfolioPerfLoader = createPortfolioPerfLoader(fetchPortfolioPerf, {
		key: initialPortfolioPerfKey,
		response: portfolioPerf
	});
	return {
		held,
		pensions,
		performance,
		portfolioPerf,
		portfolioPerfLoader,
		initialPortfolioPerfKey,
		compareSelected,
		income: null,
		costs: null
	};
};
