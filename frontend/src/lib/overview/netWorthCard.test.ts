import { readFileSync } from 'node:fs';
import { describe, expect, it, vi } from 'vitest';
import { load } from '../../routes/+page.js';
import type { NetWorth, Session } from '#lib/types.js';
import { allHoldingsHref, holdingHref } from './holdings.js';
import { YTD_KEY } from './lazy.js';
import { perfCacheKey } from './portfolioPerformance.js';

const source = readFileSync(new URL('./NetWorthCard.svelte', import.meta.url), 'utf8');
const perfSource = readFileSync(
	new URL('./PortfolioPerformanceCard.svelte', import.meta.url),
	'utf8'
);
const chartSource = readFileSync(
	new URL('../charts/NetWorthChart.svelte', import.meta.url),
	'utf8'
);
const perfChartSource = readFileSync(
	new URL('../charts/PerformanceChart.svelte', import.meta.url),
	'utf8'
);
const legendSource = readFileSync(
	new URL('../charts/SeriesLegend.svelte', import.meta.url),
	'utf8'
);
const baselinePickerSource = readFileSync(
	new URL('../investments/BaselinePicker.svelte', import.meta.url),
	'utf8'
);
const pageSource = readFileSync(new URL('../../routes/+page.svelte', import.meta.url), 'utf8');
const pageLoadSource = readFileSync(new URL('../../routes/+page.ts', import.meta.url), 'utf8');

describe('NetWorthCard layout stability', () => {
	it('uses the symmetric 3-row header grid with date on the right and omits the arrived footnote', () => {
		const mobileGrid = "[grid-template-areas:'title'_'figure'_'moved'_'when']";
		const desktopGrid = "sm:[grid-template-areas:'title_when'_'figure_figure'_'moved_moved']";
		expect(source).toContain(mobileGrid);
		expect(source).toContain(desktopGrid);
		expect(perfSource).toContain(mobileGrid);
		expect(perfSource).toContain(desktopGrid);
		expect(source).not.toContain('leavesOutArrived');
		expect(source).not.toContain('[grid-area:arrived]');
		expect(source).toMatch(
			/<Performance[\s\S]*?size="compact"[\s\S]*?suffix=\{rangePhrase\(range, series\.first\)\}[\s\S]*?\[grid-area:moved\]/
		);
	});

	it('anchors the Net worth / Performance toggle on the left of the controls bar', () => {
		expect(source).toContain('lg:justify-between');
		expect(source).toContain('self-start lg:self-auto');
		expect(source).toMatch(
			/self-start lg:self-auto[\s\S]*?<Segmented[\s\S]*?overview\.showAria[\s\S]*?lg:ml-auto/
		);
	});

	it('disables SVG path morphing in NetWorthChart and PerformanceChart while keeping hover opacity transitions', () => {
		expect(chartSource).toContain('motion="none"');
		expect(chartSource).not.toContain("type: 'tween'");
		expect(chartSource).toContain('transition-opacity duration-150');
		expect(perfChartSource).toContain('motion="none"');
		expect(perfChartSource).not.toContain("type: 'tween'");
		expect(perfChartSource).toContain('transition-opacity duration-150');
	});

	it('reserves 2-row legend height and aligns the Show all button box with legend pills', () => {
		expect(source).toContain('min-h-17 px-5 pb-3');
		expect(source).not.toContain('min-h-10');
		expect(source).toContain('<SeriesLegend');
		expect(legendSource).toMatch(
			/onclick=\{\(\) => interaction\.reset\(\)\}\s*class="[^"]*\bflex\b[^"]*\bitems-center\b[^"]*"/
		);
	});

	it('tucks the month-ends table and CSV export behind TableButton and TableDialog rather than VIEWS', () => {
		expect(source).not.toContain("value: 'table'");
		expect(source).toContain('<TableButton');
		expect(source).toContain('<TableDialog');
		expect(source).toContain('monthEndsCsv(');
		expect(source).toContain('<MonthEnds');
	});
});

describe('NetWorthChart hover, readout, and slice highlight contracts', () => {
	it('uses bisect-x and a custom non-animated pointer-events-none highlight layer', () => {
		expect(chartSource).toContain("tooltipContext={{ mode: 'bisect-x' }}");
		expect(chartSource).toContain('{#snippet highlight({ context: chart })}');
		expect(chartSource).toContain('<g class="pointer-events-none">');
		expect(chartSource).toContain('data-chart-readout');
		expect(chartSource).toContain('pointer-events-none absolute');
	});

	it('wires interactive slice pinning, Escape/outside dismissal, and keyboard attributes', () => {
		expect(chartSource).toContain('data-chart-slice={interactive ? s.key : undefined}');
		expect(chartSource).toContain("role={interactive ? 'button' : undefined}");
		expect(chartSource).toContain('aria-pressed={interactive ? isPinned : undefined}');
		expect(chartSource).toContain(
			'<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />'
		);
		expect(chartSource).toContain("event.key === 'Escape'");
	});

	it('synchronizes slice hover and pinning with SeriesLegend in both Overview cards', () => {
		expect(source).toContain('bind:pinned={pinnedSlice}');
		expect(source).toContain('bind:activeSlice');
		expect(source).toContain('highlighted={activeSlice}');
		expect(perfSource).toContain('bind:pinned={pinnedSlice}');
		expect(perfSource).toContain('bind:activeSlice');
		expect(perfSource).toContain('highlighted={activeSlice}');
		expect(legendSource).toContain('bg-brand-soft ring-1 ring-brand/40');
		expect(legendSource).toContain('data-highlighted');
	});
});

describe('Overview vertical jump stability and PerformanceChart contracts', () => {
	it('keeps symmetric headers, wires Performance TWR hero and daily % readout overlays', () => {
		expect(perfSource).toContain('aria-hidden="true"');
		expect(perfSource).toContain('min-h-17 px-5 pb-3');
		expect(perfSource).toContain("part === 'breakdown'");
		expect(perfSource).toContain("kind: 'line'");
		expect(perfSource).toContain('shownTwrAt(');
		expect(perfSource).toContain('totalReturns={activeTotalReturns}');
		expect(perfSource).toContain('{sliceReturns}');
		expect(perfSource).toContain('returns: baseline.returns');
		expect(perfSource).toContain('rangePhrase(range, report?.first ?? null)');
		expect(perfSource).not.toContain('baselines.rebalanceNote');
		expect(baselinePickerSource).toContain('baselines.rebalanceNote');
		expect(legendSource).toContain('max-w-44 truncate');
		expect(perfChartSource).toContain('totalReturns = []');
		expect(perfChartSource).toContain('sliceReturns');
		expect(perfChartSource).toContain('signedPercent(row.rawReturn)');
		expect(perfChartSource).toContain('signedPercent(overlay.rawReturn)');
		expect(perfChartSource).toContain('currencySymbol(currency)');
	});

	it('renders PortfolioPerformanceCard with unstacked PerformanceChart and two-pass total line', () => {
		expect(perfSource).toContain('<PerformanceChart');
		expect(perfSource).not.toContain('<NetWorthChart');
		expect(perfChartSource).toContain('<LineChart');
		expect(perfChartSource).not.toContain('stackDiverging');
		expect(perfChartSource).toContain('stroke-panel stroke-[5]');
		expect(perfChartSource).toContain('stroke-ink stroke-[2.5]');
		expect(perfChartSource).toContain('<Rule y={0}');
		expect(perfChartSource).toContain('y0={() => 0}');
		expect(perfChartSource).toContain('strokeWidth={14}');
		expect(perfChartSource).toContain('data-chart-slice={s.key}');
		expect(perfChartSource).toContain("event.key === 'Escape'");
		expect(perfChartSource).toContain("event.key !== 'Enter' && event.key !== ' '");
	});

	it('constrains tooltip lists to minmax(0,1fr) so long holding names truncate without horizontal overflow', () => {
		expect(perfChartSource).toContain('grid-cols-[minmax(0,1fr)]');
		expect(chartSource).toContain('grid-cols-[minmax(0,1fr)]');
	});
});

function sampleSession(): Session {
	return {
		people: [
			{
				name: 'Anna',
				committed: 12,
				first: '2025-01-01',
				last: '2026-08-31',
				staged: 0,
				transactions: 120,
				covered: '2026-08-31'
			},
			{
				name: 'Lukas',
				committed: 12,
				first: '2025-01-01',
				last: '2026-08-31',
				staged: 0,
				transactions: 90,
				covered: '2026-08-31'
			}
		],
		currencies: ['CHF', 'USD', 'EUR'],
		currency: 'CHF',
		table_currencies: ['CHF', 'USD', 'EUR'],
		default_owner: 'Lukas',
		languages: ['en', 'it'],
		language: 'en',
		read_only: false,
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
			investments_compare: [],
			editable: true
		}
	};
}

function sampleWorth(): NetWorth {
	return {
		series: {
			currency: 'CHF',
			first: '2026-08-29',
			total: ['1000', '1010', '1025'],
			arrived: {},
			parts: [
				{ name: 'Cash', values: ['400', '405', '410'], arrived: {} },
				{ name: 'ETFs', values: ['600', '605', '615'], arrived: {} }
			],
			notes: []
		},
		errors: []
	};
}

async function runOverviewLoad(href: string) {
	const requested: string[] = [];
	const trackedParams: string[] = [];
	const untrackedParams: string[] = [];
	let insideUntrack = false;

	const realUrl = new URL(href, 'http://127.0.0.1');
	const trackedSearchParams = new Proxy(realUrl.searchParams, {
		get(target, prop, receiver) {
			if (prop === 'get') {
				return (name: string) => {
					(insideUntrack ? untrackedParams : trackedParams).push(name);
					return target.get(name);
				};
			}
			const value = Reflect.get(target, prop, receiver);
			return typeof value === 'function' ? value.bind(target) : value;
		}
	});
	const url = Object.defineProperty(new URL(realUrl.href), 'searchParams', {
		value: trackedSearchParams
	});

	const fetchMock = vi.fn<typeof globalThis.fetch>(async (input) => {
		const target = typeof input === 'string' ? input : input.toString();
		requested.push(target);
		const pathname = new URL(target, 'http://127.0.0.1').pathname;
		const payload: Record<string, unknown> = {
			'/api/overview': { overview: null, checks: [], logos: {}, errors: [] },
			'/api/networth': sampleWorth(),
			'/api/month': { month: null, errors: [] },
			'/api/attention': { attention: null, errors: [] },
			'/api/networth/months': { months: [], errors: [] },
			'/api/portfolio-performance': { performance: null, errors: [] }
		};
		return new Response(JSON.stringify(payload[pathname] ?? {}), {
			status: 200,
			headers: { 'content-type': 'application/json' }
		});
	});

	const untrack = <T>(fn: () => T): T => {
		const previous = insideUntrack;
		insideUntrack = true;
		try {
			return fn();
		} finally {
			insideUntrack = previous;
		}
	};

	const event = {
		fetch: fetchMock,
		url,
		parent: async () => ({ session: sampleSession() }),
		untrack
	} as unknown as Parameters<typeof load>[0];

	const result = await load(event);
	if (!result) throw new Error('expected overview load to return page data');
	return { result, requested, trackedParams, untrackedParams, fetchMock };
}

describe('Overview range isolation', () => {
	it('omits range from sibling endpoints and reads range strictly inside untrack', async () => {
		for (const href of [
			'/app?range=1m',
			'/app?range=6m',
			'/app?range=ytd',
			'/app?range=2025',
			'/app?owner=Anna&currency=USD&range=1y'
		]) {
			const { result, requested, trackedParams, untrackedParams } = await runOverviewLoad(href);
			expect(trackedParams).not.toContain('range');
			expect(new Set(trackedParams)).toEqual(new Set(['owner', 'currency']));
			expect(untrackedParams).toContain('range');

			const paths = requested.map((item) => new URL(item, 'http://127.0.0.1').pathname);
			expect(paths).toEqual(['/api/overview', '/api/networth', '/api/month', '/api/attention']);
			expect(paths).not.toContain('/api/portfolio-performance');
			for (const item of requested) {
				expect(new URL(item, 'http://127.0.0.1').searchParams.has('range')).toBe(false);
			}
			expect(result.initialPerf).toBeNull();

			const firstMonths = result.monthEnds();
			const secondMonths = result.monthEnds();
			expect(secondMonths).toBe(firstMonths);
			await firstMonths;
			const monthsRequests = requested.filter(
				(item) => new URL(item, 'http://127.0.0.1').pathname === '/api/networth/months'
			);
			expect(monthsRequests).toHaveLength(1);
			const monthsUrl = new URL(monthsRequests[0], 'http://127.0.0.1');
			expect(monthsUrl.searchParams.has('range')).toBe(false);
			if (href.includes('owner=Anna')) {
				expect(monthsUrl.searchParams.get('owner')).toBe('Anna');
				expect(monthsUrl.searchParams.get('currency')).toBe('USD');
			}
		}
	});

	it('passes range only to /api/portfolio-performance when view=performance', async () => {
		const { result, requested, trackedParams, untrackedParams } = await runOverviewLoad(
			'/app?owner=Anna&currency=USD&range=1m&view=performance&accounts=Anna:Broker&compare=SPY'
		);
		expect(trackedParams).not.toContain('range');
		expect(untrackedParams).toContain('range');

		const perfCalls = requested.filter(
			(item) => new URL(item, 'http://127.0.0.1').pathname === '/api/portfolio-performance'
		);
		expect(perfCalls).toHaveLength(1);
		const perfUrl = new URL(perfCalls[0], 'http://127.0.0.1');
		expect(perfUrl.searchParams.get('range')).toBe('1m');
		expect(perfUrl.searchParams.get('owner')).toBe('Anna');
		expect(perfUrl.searchParams.get('currency')).toBe('USD');
		expect(perfUrl.searchParams.get('accounts')).toBe('Anna:Broker');
		expect(perfUrl.searchParams.get('compare')).toBe('SPY');
		expect(result.initialPerf).not.toBeNull();
		expect(result.initialPerfKey).toBe(perfCacheKey('1m', 'Anna:Broker', 'SPY'));

		const nonPerfCalls = requested.filter(
			(item) => new URL(item, 'http://127.0.0.1').pathname !== '/api/portfolio-performance'
		);
		expect(nonPerfCalls.map((item) => new URL(item, 'http://127.0.0.1').pathname)).toEqual([
			'/api/overview',
			'/api/networth',
			'/api/month',
			'/api/attention'
		]);
		for (const item of nonPerfCalls) {
			expect(new URL(item, 'http://127.0.0.1').searchParams.has('range')).toBe(false);
		}

		// Switching range inside Performance only fetches /api/portfolio-performance.
		const beforeCount = requested.length;
		const next = result.perfLoader.load(perfCacheKey('6m', 'Anna:Broker', 'SPY'));
		expect(next.cached).toBe(false);
		await next.promise;
		const added = requested.slice(beforeCount);
		expect(added).toHaveLength(1);
		const addedUrl = new URL(added[0], 'http://127.0.0.1');
		expect(addedUrl.pathname).toBe('/api/portfolio-performance');
		expect(addedUrl.searchParams.get('range')).toBe('6m');
	});

	it('never attaches range when worthLoader or monthLoader lazily switch slices', async () => {
		const { result, requested } = await runOverviewLoad('/app?range=6m');
		const initialCount = requested.length;

		// `total` is derived in memory from `assets` with zero network requests.
		const total = result.worthLoader.load('total');
		expect(total.cached).toBe(true);
		expect(requested).toHaveLength(initialCount);

		const liquidity = result.worthLoader.load('liquidity');
		expect(liquidity.cached).toBe(false);
		await liquidity.promise;

		const july = result.monthLoader.load('2026-07');
		expect(july.cached).toBe(false);
		await july.promise;

		const added = requested.slice(initialCount).map((item) => new URL(item, 'http://127.0.0.1'));
		expect(added.map((item) => `${item.pathname}${item.search}`)).toEqual([
			'/api/networth?by=liquidity',
			'/api/month?month=2026-07'
		]);
		for (const item of added) {
			expect(item.searchParams.has('range')).toBe(false);
		}
	});

	it('isolates Allocation, Holdings, and MonthSection from NetWorthCard range in +page.svelte', () => {
		const allocationTag = pageSource.match(/<Allocation\b[\s\S]*?\/>/)?.[0];
		expect(allocationTag).toBeDefined();
		expect(allocationTag).not.toMatch(/\b(range|window|back|label|series|url)\b/);

		const holdingsTag = pageSource.match(/<Holdings\b[\s\S]*?\/>/)?.[0];
		expect(holdingsTag).toBeDefined();
		expect(holdingsTag).not.toMatch(/\b(range|returnsOver)\b/);
		expect(pageSource).not.toContain('returnsOver');
		expect(pageLoadSource).not.toContain('returnsOver');

		const monthSectionTag = pageSource.match(/<MonthSection\b[\s\S]*?\/>/)?.[0];
		expect(monthSectionTag).toBeDefined();
		expect(monthSectionTag).not.toMatch(/\brange\b/);

		// `onrange` stays shallow so changing range never re-runs +page.ts load.
		expect(pageSource).toContain(
			'onrange={(chosen: Range) => show(here(), { range: chosen }, { shallow: true })}'
		);

		// `worthRunner` and `monthRunner` effects do not track `range`; `perfRunner` only runs in
		// the PortfolioPerformanceCard view inside NetWorthCard.
		const worthEffect = pageSource.match(
			/\$effect\(\(\) => \{[\s\S]*?worthRunner\?\.run\(chosen\);[\s\S]*?\}\);/
		)?.[0];
		const monthEffect = pageSource.match(
			/\$effect\(\(\) => \{[\s\S]*?monthRunner\?\.run\(chosen\);[\s\S]*?\}\);/
		)?.[0];
		const perfEffect = pageSource.match(
			/\$effect\(\(\) => \{[\s\S]*?perfRunner\?\.run\(key\);[\s\S]*?\}\);/
		)?.[0];
		expect(worthEffect).toBeDefined();
		expect(worthEffect).not.toContain('range');
		expect(monthEffect).toBeDefined();
		expect(monthEffect).not.toContain('range');
		expect(perfEffect).toBeDefined();
		expect(perfEffect).toContain("if (activeView !== 'performance') return;");

		// Holdings links strip `range` even when `here()` carries `?range=`.
		const with1m = new URL('http://127.0.0.1/app?owner=Anna&currency=USD&range=1m');
		const with6m = new URL('http://127.0.0.1/app?owner=Anna&currency=USD&range=6m');
		const stock = { symbol: 'ACME', currency: 'USD', asset: 'Stocks' };
		expect(allHoldingsHref('/app/investments', with1m)).toBe(
			allHoldingsHref('/app/investments', with6m)
		);
		expect(allHoldingsHref('/app/investments', with1m)).not.toContain('range=');
		expect(holdingHref('/app/investments', with1m, stock)).toBe(
			holdingHref('/app/investments', with6m, stock)
		);
		expect(holdingHref('/app/investments', with1m, stock)).not.toContain('range=');
	});
	it('preserves calendar-year deep links via resolveRange without highlighting a range pill', () => {
		expect(pageSource).toContain(
			'resolveRange(askedRange, availableRanges, DEFAULT_RANGE, series?.first ?? null, lastDay)'
		);
		expect(source).toContain("ranges.some((option) => option.value === range) ? range : ''");
		expect(source).toContain('value={selectedRange}');
	});
});

describe('Overview recap default and URL routing', () => {
	const monthRequest = (requested: readonly string[]) => {
		const found = requested.find(
			(item) => new URL(item, 'http://127.0.0.1').pathname === '/api/month'
		);
		if (!found) throw new Error('expected /api/month request');
		return new URL(found, 'http://127.0.0.1');
	};

	it('defaults /app (and empty ?month=) to YTD and reads recap/month strictly inside untrack', async () => {
		for (const href of ['/app', '/app?owner=Anna&currency=USD', '/app?month=', '/app?month=%20']) {
			const { result, requested, trackedParams, untrackedParams } = await runOverviewLoad(href);
			expect(result.recapKey).toBe(YTD_KEY);
			expect(trackedParams).not.toContain('recap');
			expect(trackedParams).not.toContain('month');
			expect(untrackedParams).toContain('recap');
			expect(untrackedParams).toContain('month');

			const req = monthRequest(requested);
			expect(req.searchParams.get('recap')).toBe('ytd');
			expect(req.searchParams.has('month')).toBe(false);
		}
	});

	it('honors explicit ?recap=month, ?month=YYYY-MM, and ?month=YYYY-MM&recap=ytd', async () => {
		const monthOnly = await runOverviewLoad('/app?recap=month');
		expect(monthOnly.result.recapKey).toBe('');
		const monthOnlyUrl = monthRequest(monthOnly.requested);
		expect(monthOnlyUrl.searchParams.has('recap')).toBe(false);
		expect(monthOnlyUrl.searchParams.has('month')).toBe(false);

		const stepped = await runOverviewLoad('/app?month=2026-08');
		expect(stepped.result.recapKey).toBe('2026-08');
		const steppedUrl = monthRequest(stepped.requested);
		expect(steppedUrl.searchParams.get('month')).toBe('2026-08');
		expect(steppedUrl.searchParams.has('recap')).toBe(false);

		const steppedYtd = await runOverviewLoad('/app?month=2026-08&recap=ytd');
		expect(steppedYtd.result.recapKey).toBe(YTD_KEY);
		const steppedYtdUrl = monthRequest(steppedYtd.requested);
		expect(steppedYtdUrl.searchParams.get('recap')).toBe('ytd');
		expect(steppedYtdUrl.searchParams.has('month')).toBe(false);
	});
});
