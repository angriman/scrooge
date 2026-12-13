import { redirect } from '@sveltejs/kit';
import { resolve } from '$app/paths';
import { get } from '#lib/api.js';
import {
	BREAKDOWNS,
	createMonthLoader,
	createWorthLoader,
	resolveRecapMode,
	totalWorth,
	YTD_KEY,
	type LazyBreakdown
} from '#lib/overview/lazy.js';
import type {
	Attention,
	Holdings,
	InvestmentPensions,
	Month,
	NetWorth,
	NetWorthMonths,
	Overview
} from '#lib/types.js';
import { oneOf, pick } from '#lib/view.js';
import { shouldAutoRedirectToWelcome } from '#lib/welcome/onboarding.js';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ fetch, url, parent, untrack }) => {
	// Legacy `/?view=performance` deep links redirect to Investments in Attribution mode,
	// preserving any scope and attribution query parameters.
	const requestedView = untrack(() => url.searchParams.get('view'));
	if (requestedView === 'performance') {
		const params = untrack(() =>
			pick(url, ['owner', 'currency', 'range', 'accounts', 'compare', 'perf_by', 'top'])
		);
		params.set('mode', 'attribution');
		redirect(307, `${resolve('/investments')}?${params.toString()}`);
	}

	const { session } = await parent();
	if (shouldAutoRedirectToWelcome(session)) {
		redirect(307, resolve('/welcome'));
	}
	// Only owner and currency reload the page; by, month, and range switch in place via shallow
	// URL updates and lazy per-scope caches.
	const whose = pick(url, ['owner', 'currency']);
	// The chart is cut by person only when there are several and they are all shown.
	const people = session.people.length > 1 && !whose.get('owner');
	const { by, monthParam, recapMode } = untrack(() => {
		const asked = oneOf(url, 'by', BREAKDOWNS, 'asset');
		return {
			by: asked === 'owner' && !people ? ('asset' as const) : asked,
			monthParam: (url.searchParams.get('month') ?? '').trim(),
			recapMode: resolveRecapMode(url)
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
	// `by=asset` is the base series for NetWorthCard: `total` is derived in memory via
	// `totalWorth(assets)`, while `owner` and `liquidity` fetch their own breakdown.
	const [shown, assets, cut, month, attention] = await Promise.all([
		get<Overview>(fetch, '/api/overview', whose),
		get<NetWorth>(fetch, '/api/networth', new URLSearchParams([...whose, ['by', 'asset']])),
		by === 'owner' || by === 'liquidity' ? fetchCut(by) : null,
		fetchMonth(initialRecapKey),
		get<Attention>(fetch, '/api/attention', new URLSearchParams([...whose, ['recurring', '1']]))
	]);
	const worth = cut ?? (by === 'total' ? totalWorth(assets) : assets);
	const worthLoader = createWorthLoader(
		assets,
		fetchCut,
		cut ? { by: by as LazyBreakdown, worth: cut } : undefined
	);
	const monthLoader = createMonthLoader(initialRecapKey, month, fetchMonth);
	// The month-end table values everything once more, in each of its currencies: it is asked
	// for only once the table dialog opens (`table=1` or legacy `view=table`, neither of which
	// reloads the page), and kept until the page loads again.
	let ends: Promise<NetWorthMonths> | undefined;
	const monthEnds = () => (ends ??= get<NetWorthMonths>(fetch, '/api/networth/months', whose));
	// Full holdings & pensions details are loaded lazily on first click of a holding row on Overview
	// so the side panel opens in place without navigating to Investments.
	let heldCache: Promise<Holdings> | undefined;
	const loadHoldings = () => (heldCache ??= get<Holdings>(fetch, '/api/holdings', whose));
	let pensionsCache: Promise<InvestmentPensions> | undefined;
	const loadPensions = () =>
		(pensionsCache ??= get<InvestmentPensions>(fetch, '/api/pensions', whose));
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
		attention,
		monthEnds,
		loadHoldings,
		loadPensions
	};
};
