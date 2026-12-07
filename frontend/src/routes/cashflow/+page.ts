import { get } from '#lib/api.js';
import { resolveCashflowView } from '#lib/cashflow/compare.js';
import type { CashFlow, CashFlowCompareResponse, Recurring } from '#lib/types.js';
import { pick } from '#lib/view.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ depends, fetch, url }) => {
	if (resolveCashflowView(url.searchParams.get('view')) === 'compare') {
		const compare = await get<CashFlowCompareResponse>(
			fetch,
			'/api/cashflow/compare',
			pick(url, ['owner', 'currency', 'align'])
		);
		return { view: 'compare' as const, flow: null, recurring: null, compare };
	}
	depends('api:recurring');
	const [flow, recurring] = await Promise.all([
		get<CashFlow>(
			fetch,
			'/api/cashflow',
			pick(url, ['owner', 'currency', 'from', 'to', 'by', 'range'])
		),
		get<Recurring>(fetch, '/api/recurring', pick(url, ['owner', 'currency']))
	]);
	return { view: 'overview' as const, flow, recurring, compare: null };
};
