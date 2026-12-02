import { isHttpError, isRedirect } from '@sveltejs/kit';
import { get } from '#lib/api.js';
import { resolveCompareSelection } from '#lib/investments/baselines.js';
import { whyNot } from '#lib/investments/costs.js';
import { resolveView } from '#lib/investments/performance.js';
import type {
	Holdings,
	InvestmentCosts,
	InvestmentIncome,
	InvestmentPensions,
	InvestmentPerformance
} from '#lib/types.js';
import { pick } from '#lib/view.js';
import type { PageLoad } from './$types';

// Default view (`holdings`, plus legacy `view=performance`) loads holdings, pensions, and
// performance concurrently; `view=payouts` (or legacy `view=income`) loads payouts and costs.
export const load: PageLoad = async ({ fetch, url, parent }) => {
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
			compareSelected: [] as string[],
			income,
			costs
		};
	}

	const { session } = await parent();
	const asked = pick(url, ['owner', 'currency']);
	const perfQuery = pick(url, ['owner', 'currency', 'range']);
	const resolved = resolveCompareSelection(url.searchParams, session.ui);
	const compareParam = resolved.selected.length ? resolved.selected.join('|') : null;
	if (compareParam) perfQuery.set('compare', compareParam);

	let compareSelected = resolved.selected;
	const loadPerformance = async () => {
		try {
			return await get<InvestmentPerformance>(fetch, '/api/performance', perfQuery);
		} catch (failed: unknown) {
			if (!resolved.explicit && compareParam && isHttpError(failed) && failed.status === 400) {
				compareSelected = [];
				const fallbackQuery = pick(url, ['owner', 'currency', 'range']);
				return await get<InvestmentPerformance>(fetch, '/api/performance', fallbackQuery);
			}
			throw failed;
		}
	};

	const [held, pensions, performance] = await Promise.all([
		get<Holdings>(fetch, '/api/holdings', asked),
		get<InvestmentPensions>(fetch, '/api/pensions', asked),
		loadPerformance()
	]);
	return { held, pensions, performance, compareSelected, income: null, costs: null };
};
