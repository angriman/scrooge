import { readFileSync } from 'node:fs';
import { isRedirect } from '@sveltejs/kit';
import { render } from 'svelte/server';
import { describe, expect, it, vi } from 'vitest';
import SeriesChart from '#lib/charts/SeriesChart.svelte';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import { daysBetween } from '#lib/format/date.js';
import { load } from '../../routes/+page.js';
import type { NetWorth, Pension, Series, Session } from '#lib/types.js';
import NetWorthCard from './NetWorthCard.svelte';
import Pillar3aHoldingDetails from './Pillar3aHoldingDetails.svelte';
import { allHoldingsHref, holdingHref } from './holdings.js';
import { YTD_KEY } from './lazy.js';
import { filterMonthEnds, monthEndsCsv } from './monthEnds.js';

const source = readFileSync(new URL('./NetWorthCard.svelte', import.meta.url), 'utf8');
const heroHeaderSource = readFileSync(new URL('../ui/HeroHeader.svelte', import.meta.url), 'utf8');
const chartSource = readFileSync(new URL('../charts/SeriesChart.svelte', import.meta.url), 'utf8');
const legendSource = readFileSync(
	new URL('../charts/SeriesLegend.svelte', import.meta.url),
	'utf8'
);
const pageSource = readFileSync(new URL('../../routes/+page.svelte', import.meta.url), 'utf8');
const pillar3aDetailsSource = readFileSync(
	new URL('./Pillar3aHoldingDetails.svelte', import.meta.url),
	'utf8'
);
const pageLoadSource = readFileSync(new URL('../../routes/+page.ts', import.meta.url), 'utf8');
const monthSectionSource = readFileSync(new URL('./MonthSection.svelte', import.meta.url), 'utf8');
const monthEndsSource = readFileSync(new URL('./MonthEnds.svelte', import.meta.url), 'utf8');
const holdingsSource = readFileSync(new URL('./Holdings.svelte', import.meta.url), 'utf8');

describe('NetWorthCard layout stability', () => {
	it('displays Net Worth only without a Performance tab switcher', () => {
		expect(source).not.toContain('VIEWS');
		expect(source).not.toContain('viewPerformance');
		expect(source).not.toContain('performanceHeader');
		expect(pageSource).not.toContain('PortfolioPerformanceCard');
		expect(pageSource).not.toContain('portfolio-performance');
		expect(pageLoadSource).not.toContain('/api/portfolio-performance');
	});

	it('uses the shared HeroHeader fixed-height 3-row grid with date on the right and omits the arrived footnote', () => {
		const mobileGrid = "[grid-template-areas:'title'_'figure'_'moved'_'when']";
		const desktopGrid = "sm:[grid-template-areas:'title_when'_'figure_figure'_'moved_moved']";
		expect(source).toContain('<HeroHeader');
		expect(source).toContain('fixedHeight');
		expect(source).toContain('suffix={rangePhrase(range, series.first)}');
		expect(source).toContain('asideText={whenText}');
		expect(source).not.toContain('asideTitle=');
		expect(source).toContain('{#snippet asideExtra()}');
		expect(source).toContain('<PriceFreshnessControl');
		expect(source).toContain('motion-reduce:transition-none');
		expect(heroHeaderSource).toContain(mobileGrid);
		expect(heroHeaderSource).toContain(desktopGrid);
		expect(heroHeaderSource).toContain('sm:h-[7.75rem]');
		expect(heroHeaderSource).toContain('content-start');
		expect(heroHeaderSource).toContain('size="compact"');
		expect(heroHeaderSource).toContain('[grid-area:moved]');
		expect(source).not.toContain('leavesOutArrived');
		expect(source).not.toContain('[grid-area:arrived]');
	});

	it('renders SeriesChart directly on the panel canvas (no nested box) with a clean divider legend', () => {
		expect(source).toContain('<SeriesChart');
		expect(source).toContain('layout="stacked"');
		expect(source).toContain('data-chart-box');
		expect(source).toContain('h-[clamp(220px,38vh,360px)]');
		expect(source).not.toContain('bg-sunken/25');
		expect(source).toContain('mt-3 border-t border-line px-5 py-3');
		expect(source).not.toContain('min-h-17');
		expect(source).not.toContain('min-h-10');
		expect(source).toContain('<SeriesLegend');
		expect(legendSource).toMatch(
			/onclick=\{\(\) => interaction\.reset\(\)\}\s*class="[^"]*\bflex\b[^"]*\bitems-center\b[^"]*"/
		);
	});

	it('disables SVG path morphing in SeriesChart while keeping hover opacity transitions', () => {
		expect(chartSource.match(/motion="none"/g)).toHaveLength(2);
		expect(chartSource).not.toContain("type: 'tween'");
		expect(chartSource).toContain('transition-opacity duration-150');
	});

	it('tucks the month-ends table and CSV export behind TableButton and TableDialog', () => {
		expect(source).not.toContain("value: 'table'");
		expect(source).toContain('<TableButton');
		expect(source).toContain('<TableDialog');
		expect(source).toContain('monthEndsCsv(');
		expect(source).toContain('<MonthEnds');
	});

	it('clarifies the hero valuation date vs monthly-statement floor with PriceFreshnessControl beside As of', () => {
		expect(source).toContain("t('overview.onDay', { date: day(hovered.day) })");
		expect(source).toContain("t('overview.asOf', { date: day(lastShownDay) })");
		expect(source).toContain("t('overview.statementsUpTo', { date: day(shownThrough) })");
		expect(source).toContain("t('overview.asOfWithStatementsTitle'");
		expect(source).toContain('<PriceFreshnessControl');
		expect(source).not.toContain('whenTitle');

		const writable = render(NetWorthCard, {
			props: {
				series: sampleWorth().series!,
				colors: new Map([
					['Cash', 'var(--asset-cash)'],
					['ETFs', 'var(--asset-etfs)']
				]),
				title: 'Household net worth',
				currency: 'CHF',
				through: '2026-08-28',
				range: '1y',
				onrange: () => {},
				breakdowns: [{ value: 'asset', label: 'Asset' }],
				by: 'asset',
				onby: () => {},
				tableOpen: false,
				ontableopen: () => {},
				months: null,
				canFetchPrices: true,
				refreshingPrices: true,
				priceSettingsHref: '/app/settings/system'
			}
		}).body;
		expect(writable).toContain('aria-label="Market price freshness"');
		expect(writable).toContain('aria-label="Refreshing market prices…"');
		expect(writable).toContain('aria-busy="true"');
		expect(writable).toContain('animate-spin motion-reduce:animate-none');

		const readOnly = render(NetWorthCard, {
			props: {
				series: sampleWorth().series!,
				colors: new Map([
					['Cash', 'var(--asset-cash)'],
					['ETFs', 'var(--asset-etfs)']
				]),
				title: 'Household net worth',
				currency: 'CHF',
				through: null,
				range: '1y',
				onrange: () => {},
				breakdowns: [{ value: 'asset', label: 'Asset' }],
				by: 'asset',
				onby: () => {},
				tableOpen: false,
				ontableopen: () => {},
				months: null,
				canFetchPrices: false
			}
		}).body;
		expect(readOnly).toContain('aria-label="Market price freshness"');
		expect(readOnly).not.toContain('aria-label="Refresh market prices"');
		expect(readOnly).not.toContain('aria-label="Refreshing market prices…"');
	});

	it('anchors unhovered headline total, legend breakdown, and As of date to activeWindow.end for past years', () => {
		setLanguage('en');
		const first = '2024-12-31';
		const end2025 = daysBetween(first, '2025-12-31');
		const lastIdx = daysBetween(first, '2026-08-31');
		const length = lastIdx + 1;
		const total = Array.from({ length }, (_, index) => (index <= end2025 ? '123456' : '234567'));
		const cash = Array.from({ length }, (_, index) => (index <= end2025 ? '40000' : '80000'));
		const etfs = Array.from({ length }, (_, index) => (index <= end2025 ? '83456' : '154567'));
		const multiYearSeries: Series = {
			currency: 'CHF',
			first,
			total,
			arrived: {},
			parts: [
				{ name: 'Cash', values: cash, arrived: {} },
				{ name: 'ETFs', values: etfs, arrived: {} }
			],
			notes: []
		};
		const baseProps = {
			series: multiYearSeries,
			colors: new Map([
				['Cash', 'var(--asset-cash)'],
				['ETFs', 'var(--asset-etfs)']
			]),
			title: 'Household net worth',
			currency: 'CHF',
			through: '2026-07-31',
			onrange: () => {},
			breakdowns: [{ value: 'asset', label: 'Asset' }],
			by: 'asset',
			onby: () => {},
			tableOpen: false,
			ontableopen: () => {},
			months: null
		};

		const pastYear = render(NetWorthCard, {
			props: { ...baseProps, range: '2025' }
		}).body;
		expect(pastYear).toContain('123’456');
		expect(pastYear).not.toContain('234’567');
		expect(pastYear).toContain('40.0k');
		expect(pastYear).toContain('83.5k');
		expect(pastYear).not.toContain('80.0k');
		expect(pastYear).not.toContain('154.6k');
		expect(pastYear).toContain('As of 31 Dec 2025');
		expect(pastYear).not.toContain('statements up to 31 Jul 2026');

		const trailingYear = render(NetWorthCard, {
			props: { ...baseProps, range: '1y' }
		}).body;
		expect(trailingYear).toContain('234’567');
		expect(trailingYear).toContain('80.0k');
		expect(trailingYear).toContain('154.6k');
		expect(trailingYear).toContain('As of 31 Aug 2026');
		expect(trailingYear).toContain('statements up to 31 Jul 2026');
	});

	it('uses ColumnHint popovers, overscroll-contain, and content-visibility on MonthEnds and Holdings', () => {
		expect(holdingsSource).toContain('overscroll-contain');
		expect(monthEndsSource).toContain('overscroll-contain');
		expect(monthEndsSource).toContain('<ColumnHint');
		expect(monthEndsSource).not.toContain('title=');
		expect(monthEndsSource).toContain('[content-visibility:auto]');
		expect(monthEndsSource).toContain('[contain-intrinsic-size:auto_2rem]');
	});

	it('formats Pillar 3a drawer share, currency units, YTD tones/timeframe, shared HoldingSidePanel, fallback layout, and dialog focus on Overview', () => {
		expect(pageSource).toContain('<Notice tone="caution" icon={CircleAlert} role="alert"');
		expect(pageSource).toContain('<HoldingSidePanel');
		expect(pageSource).toContain('<Pillar3aHoldingDetails');
		expect(pillar3aDetailsSource).toContain("t('overview.shareOfNetWorth'");
		expect(pillar3aDetailsSource).not.toContain("t('overview.ofNetWorth')");
		expect(pillar3aDetailsSource).toContain("t('investments.thisYear')");
		expect(pillar3aDetailsSource).toContain('directionTone(change, 0)');
		expect(pillar3aDetailsSource).toContain('directionTone(measured.twr, 1)');
		expect(pillar3aDetailsSource).toContain(
			'describedPension(pension, showPeople, pensionCurrency)'
		);
		expect(pillar3aDetailsSource).toContain(
			'{signed(change, 0)} {currencySymbol(pensionCurrency)}'
		);
		expect(pillar3aDetailsSource).toContain(
			'<h3 class="mb-2 text-small font-medium text-ink-secondary">{t(\'pensions.title\')}</h3>'
		);
		expect(pillar3aDetailsSource).toContain(
			'class="text-figure font-medium tracking-tight text-ink"'
		);
		expect(pageSource).toContain('<p class="text-figure font-medium tracking-tight text-ink">');
		expect(pageSource).toContain('returnFocus={returnCostFocus}');
		expect(pillar3aDetailsSource).toContain(
			"hasPillar3aMiddle ? 'border-t border-line pt-4' : undefined"
		);

		setLanguage('en');
		const samplePension: Pension = {
			owner: 'Lukas',
			account: 'Finpension 3a',
			pillar: 'Pillar 3a',
			value: '42000',
			cash: '500',
			stated: null,
			typed: false,
			changes: {
				ytd: {
					since: '2025-12-31',
					until: '2026-08-31',
					start: '38000',
					end: '42000',
					paid_in: '3000',
					twr: '2.6',
					twr_since: '2025-12-31',
					mwr: '2.6',
					mwr_a_year: false
				}
			}
		};
		const rendered = render(Pillar3aHoldingDetails, {
			props: {
				holding: {
					symbol: 'PILLAR_3A',
					name: 'Pillar 3a',
					asset: 'Pillar 3a',
					type: 'pension',
					currency: 'CHF',
					maturity: null,
					value: '42000',
					share: '18.5'
				},
				currency: 'CHF',
				pensionCurrency: 'CHF',
				accounts: [samplePension],
				showPeople: true,
				loading: false,
				error: null,
				investmentsHref: '/app/investments'
			}
		}).body;
		expect(rendered).toContain('Finpension 3a');
		expect(rendered).toContain('18.5%');
		expect(rendered).toContain('Pensions');
		expect(rendered).toContain('+2.6%');
		expect(rendered).toContain('href="/app/investments"');
	});

	it('wires structured missing-rate Fetch prices actions and feedback notices on Overview without read-only leaks', () => {
		expect(pageSource).toContain('overviewErrorAlerts(data.shown, activeWorth, activeMonth)');
		expect(pageSource).toContain(
			'const canFetchPrices = $derived(data.session.prices && !data.session.read_only);'
		);
		expect(pageSource).toContain('<PriceFeedbackNotice feedback={priceFeedback}');
		expect(pageSource).toContain('priceFetchFeedback(result)');
		expect(pageSource).toContain('await invalidateAll()');
		expect(pageSource).toContain('errorAction={worthMissingRates ? fetchPricesAction : undefined}');
		expect(pageSource).toContain('errorAction={monthMissingRates ? fetchPricesAction : undefined}');
		expect(source).toContain('action={errorAction}');
		expect(monthSectionSource).toContain('action={errorAction}');
	});

	it('replaces the left-aligned Spending subtitle in MonthSection with a right-aligned vs usual header and clickable hint', () => {
		expect(monthSectionSource).toContain(
			'<Panel title={t(\'monthSection.spendingTitle\')} class="flex flex-col">'
		);
		expect(monthSectionSource).not.toContain('spendingNote');
		expect(monthSectionSource).toContain("t('common.vsUsual')");
		expect(monthSectionSource).toContain("t('common.vsUsualTitle')");
		expect(monthSectionSource).toContain("t('monthSection.vsUsualYtdTitle'");
		expect(monthSectionSource).toContain('hint={vsUsualTitle}');
		expect(monthSectionSource).toContain('grid-cols-[minmax(0,auto)_1fr_auto_minmax(4.5rem,auto)]');
		expect(monthSectionSource).toContain('whitespace-nowrap');
	});
});

describe('SeriesChart hover, readout, and slice highlight contracts', () => {
	it('uses bisect-x and a custom non-animated pointer-events-none highlight layer', () => {
		expect(chartSource.match(/tooltipContext=\{\{ mode: 'bisect-x' \}\}/g)).toHaveLength(2);
		expect(chartSource).toContain('{#snippet highlight(');
		expect(chartSource).toContain('<g class="pointer-events-none">');
		expect(chartSource).toContain('data-chart-readout');
		expect(chartSource).toContain('pointer-events-none absolute');
	});

	it('wires interactive slice pinning, Escape/outside dismissal, keyboard scrubbing, and seam-free diverging paths', () => {
		expect(chartSource).toContain('divergingSeriesPaths(');
		expect(chartSource).toContain('line={false}');
		expect(chartSource).not.toContain('line={{');
		expect(chartSource).toContain('role="slider"');
		expect(chartSource).toContain('data-chart-scrub');
		expect(chartSource).toContain('resolveScrubIndex(');
		expect(chartSource).toContain('aria-live="polite"');
		expect(chartSource).toContain('data-chart-slice={interactive ? s.key : undefined}');
		expect(chartSource).toContain("role={interactive ? 'button' : undefined}");
		expect(chartSource).toContain('aria-pressed={interactive ? isPinned : undefined}');
		expect(chartSource).toContain(
			'<svelte:window onclick={handleWindowClick} onkeydown={handleWindowKeydown} />'
		);
		expect(chartSource).toContain("event.key === 'Escape'");
	});

	it('parses series values independently of legend hidden state', () => {
		expect(chartSource).toContain('const parsedParts = $derived(');
		expect(chartSource).toContain(
			'const parts = $derived(parsedParts.filter((part) => !hidden.has(part.name)));'
		);
	});

	it('synchronizes slice hover and pinning with SeriesLegend without clipping top chip rings', () => {
		expect(source).toContain('bind:pinned={pinnedSlice}');
		expect(source).toContain('bind:activeSlice');
		expect(source).toContain('highlighted={activeSlice}');
		expect(legendSource).toContain('bg-brand-soft ring-1 ring-brand/40 ring-inset');
		expect(legendSource).toContain('bg-sunken ring-1 ring-line-strong ring-inset dark:bg-raised');
		expect(legendSource).toContain('data-highlighted');
		expect(legendSource).toContain('max-w-44 truncate');
	});

	it('constrains tooltip lists to minmax(0,1fr) so long names truncate without horizontal overflow', () => {
		expect(chartSource).toContain('grid-cols-[minmax(0,1fr)]');
	});

	it('shows per-slice contribution notes and return percentages whenever provided across layouts', () => {
		expect(chartSource).toContain(
			'sliceNoteOf?: (key: string, index: number) => string | undefined;'
		);
		expect(chartSource).not.toContain('sliceReturns');
		expect(chartSource).toContain('note: sliceNoteOf?.(part.name, index),');
		expect(chartSource).toContain('const note = sliceNoteOf?.(part.name, index);');
		expect(chartSource).toContain('const totalReturn = totalReturns[index] ?? null;');
		expect(chartSource).toContain('if (isSigned && unit) return `${shortSigned(raw)} ${unit}`;');
		expect(chartSource).toContain(
			'const valueText = isSigned ? formatTotalValue(raw) : formatSliceValue(raw);'
		);
		expect(chartSource).toContain("if (text === '0') return '0';");
		expect(chartSource).toContain(
			'const hasRichReadout = $derived(isSigned || totalReturns.length > 0 || Boolean(sliceNoteOf));'
		);
		expect(chartSource).toContain('stackedYDomain({');
		expect(chartSource).toContain('right: isSigned ? LINE_AXIS_PADDING_RIGHT : AXIS_PADDING_RIGHT');
		expect(chartSource).toContain('dx: isSigned ? LINE_Y_TICK_OFFSET_X : Y_TICK_OFFSET_X');
		expect(chartSource).toContain('{:else if showZeroLine}');
		expect(chartSource).toContain(
			"segments.push(`${nameOf(part.name)} ${valueText}${note ? ` (${note})` : ''}`);"
		);
		expect(chartSource).toContain('{#if row.note}');
		expect(chartSource).toContain('<span class="text-ink-secondary">{row.note}</span>');
		expect(chartSource).not.toContain('row.rawReturn');
		expect(chartSource).toContain(
			'totalReturnText: totalReturn !== null ? signedPercent(totalReturn) : null'
		);
		expect(chartSource).toContain(
			"{overlay.rawReturn !== null ? signedPercent(overlay.rawReturn) : '–'}"
		);
	});

	it('SSR-renders SeriesChart in stacked, stacked attribution, and lines layouts with keyboard scrubber and live status', () => {
		const series = sampleWorth().series;
		if (!series) throw new Error('expected sample series');
		const totalOnlySeries = { ...series, parts: [] };
		const colors = new Map([
			['Cash', 'var(--data-1)'],
			['ETFs', 'var(--data-2)']
		]);
		const overlays = [
			{
				key: 'VT',
				label: 'VT',
				color: 'var(--data-3)',
				values: ['1000', '1005', '1015'],
				returns: ['0.00', '0.50', '1.50']
			}
		];

		for (const [label, layout, targetSeries, attribution] of [
			['Net worth by type', 'stacked', series, false],
			['Net worth total', 'stacked', totalOnlySeries, false],
			['Portfolio attribution stacked', 'stacked', series, true],
			['Portfolio attribution total stacked', 'stacked', totalOnlySeries, true],
			['Portfolio attribution', 'lines', series, true],
			['Portfolio total', 'lines', totalOnlySeries, true]
		] as const) {
			const html = render(SeriesChart, {
				props: {
					layout,
					series: targetSeries,
					colors,
					currency: 'CHF',
					zeroLine: attribution && layout === 'stacked',
					signedTicks: attribution && layout === 'stacked',
					overlays: attribution ? overlays : undefined,
					totalReturns: attribution ? ['0.00', '1.00', '2.50'] : undefined,
					sliceNoteOf: attribution
						? (key, index) => (key === 'ETFs' && index === 2 ? '+2.5 pp' : undefined)
						: undefined,
					label
				}
			}).body;
			expect(html).toContain('role="slider"');
			expect(html).toContain('data-chart-scrub');
			expect(html).toContain(`aria-label="${label}"`);
			expect(html).toContain('aria-valuemin="0"');
			expect(html).toContain('aria-valuemax="2"');
			expect(html.match(/aria-live="polite"/g)).toHaveLength(1);
		}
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
		has_data: true,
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
			securities_show_options: true,
			investments_compare: [],
			asset_palette: 'classic',
			asset_colors: {},
			onboarding_completed: false,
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

async function runOverviewLoad(href: string, sessionOverride?: Session) {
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
			'/api/networth/months': { months: [], errors: [] }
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
		parent: async () => ({ session: sessionOverride ?? sampleSession() }),
		untrack
	} as unknown as Parameters<typeof load>[0];

	const result = await load(event);
	if (!result) throw new Error('expected overview load to return page data');
	return { result, requested, trackedParams, untrackedParams, fetchMock };
}

describe('Overview range isolation & legacy performance redirect', () => {
	it('redirects legacy /app?view=performance deep links to /app/investments in attribution mode without API calls', async () => {
		let caught: unknown = null;
		const fetchMock = vi.fn<typeof globalThis.fetch>();
		const url = new URL(
			'/app?view=performance&owner=Anna&currency=USD&range=1m&accounts=Anna:Broker&compare=sp500&perf_by=account&top=3&by=owner',
			'http://127.0.0.1'
		);
		try {
			await load({
				fetch: fetchMock,
				url,
				parent: async () => ({ session: sampleSession() }),
				untrack: <T>(fn: () => T) => fn()
			} as unknown as Parameters<typeof load>[0]);
		} catch (thrown: unknown) {
			caught = thrown;
		}
		expect(isRedirect(caught)).toBe(true);
		if (isRedirect(caught)) {
			expect(caught.status).toBe(307);
			const target = new URL(caught.location, 'http://127.0.0.1');
			expect(target.pathname).toBe('/app/investments');
			expect(target.searchParams.has('view')).toBe(false);
			expect(target.searchParams.has('by')).toBe(false);
			expect(target.searchParams.get('mode')).toBe('attribution');
			expect(target.searchParams.get('owner')).toBe('Anna');
			expect(target.searchParams.get('currency')).toBe('USD');
			expect(target.searchParams.get('range')).toBe('1m');
			expect(target.searchParams.get('accounts')).toBe('Anna:Broker');
			expect(target.searchParams.get('compare')).toBe('sp500');
			expect(target.searchParams.get('perf_by')).toBe('account');
			expect(target.searchParams.get('top')).toBe('3');
		}
		expect(fetchMock).not.toHaveBeenCalled();
	});

	it('omits range from sibling endpoints and never fetches /api/portfolio-performance', async () => {
		for (const href of [
			'/app?range=1m',
			'/app?range=6m',
			'/app?range=ytd',
			'/app?range=2025',
			'/app?owner=Anna&currency=USD&range=1y'
		]) {
			const { result, requested, trackedParams } = await runOverviewLoad(href);
			expect(trackedParams).not.toContain('range');
			expect(new Set(trackedParams)).toEqual(new Set(['owner', 'currency']));

			const paths = requested.map((item) => new URL(item, 'http://127.0.0.1').pathname);
			expect(paths).toEqual(['/api/overview', '/api/networth', '/api/month', '/api/attention']);
			expect(paths).not.toContain('/api/portfolio-performance');
			for (const item of requested) {
				expect(new URL(item, 'http://127.0.0.1').searchParams.has('range')).toBe(false);
			}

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

		const worthEffect = pageSource.match(
			/\$effect\(\(\) => \{[\s\S]*?worthRunner\?\.run\(chosen\);[\s\S]*?\}\);/
		)?.[0];
		const monthEffect = pageSource.match(
			/\$effect\(\(\) => \{[\s\S]*?monthRunner\?\.run\(chosen\);[\s\S]*?\}\);/
		)?.[0];
		expect(worthEffect).toBeDefined();
		expect(worthEffect).not.toContain('range');
		expect(monthEffect).toBeDefined();
		expect(monthEffect).not.toContain('range');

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

	it('unlocks past calendar years via RangePicker and filters MonthEnds + CSV for older years', () => {
		expect(pageSource).toContain(
			'resolveRange(askedRange, availableRanges, DEFAULT_RANGE, series?.first ?? null, lastDay)'
		);
		expect(source).toContain("import RangePicker from '#lib/ui/RangePicker.svelte';");
		expect(source).toContain('const years = $derived(pastYears(series.first, lastDay));');
		expect(source).toContain(
			'ranges.some((option) => option.value === range) || (years as readonly string[]).includes(range)'
		);
		expect(source).toContain('<RangePicker');
		expect(source).toContain('value={selectedRange}');

		const multiYearMonths = {
			currencies: ['CHF'],
			months: [
				{
					month: '2026-08',
					day: '2026-08-31',
					partial: false,
					values: {
						CHF: {
							total: '20000.00',
							change: '500.00',
							percent: '2.56',
							liquid: '15000.00',
							frozen: '5000.00',
							arrived: null
						}
					}
				},
				{
					month: '2023-12',
					day: '2023-12-31',
					partial: false,
					values: {
						CHF: {
							total: '12000.00',
							change: '400.00',
							percent: '3.45',
							liquid: '10000.00',
							frozen: '2000.00',
							arrived: null
						}
					}
				},
				{
					month: '2023-06',
					day: '2023-06-30',
					partial: false,
					values: {
						CHF: {
							total: '11600.00',
							change: null,
							percent: null,
							liquid: '9600.00',
							frozen: '2000.00',
							arrived: null
						}
					}
				}
			],
			errors: []
		};
		const filtered2023 = filterMonthEnds(multiYearMonths, '2023', '2026-08-31');
		expect(filtered2023.months.map((m) => m.month)).toEqual(['2023-12', '2023-06']);
		const csv = monthEndsCsv(filtered2023, 'CHF');
		expect(csv).toContain('2023-12,2023-12-31,12000.00');
		expect(csv).toContain('2023-06,2023-06-30,11600.00');
		expect(csv).not.toContain('2026-08');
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

	it('handles a 1-of-2 household with a configured-but-empty partner on both household and partner views', async () => {
		const partialSession: Session = {
			...sampleSession(),
			people: [
				{
					name: 'Anna',
					committed: 0,
					first: null,
					last: null,
					staged: 0,
					transactions: 0,
					covered: null
				},
				{
					name: 'Lukas',
					committed: 2,
					first: '2026-07-01',
					last: '2026-08-31',
					staged: 0,
					transactions: 90,
					covered: '2026-08-31'
				}
			]
		};
		const householdLoad = await runOverviewLoad('/app?by=owner', partialSession);
		expect(householdLoad.result.people).toBe(true);
		expect(householdLoad.result.by).toBe('owner');

		const emptyPartnerLoad = await runOverviewLoad('/app?owner=Anna&by=owner', partialSession);
		expect(emptyPartnerLoad.result.people).toBe(false);
		expect(emptyPartnerLoad.result.by).toBe('asset');
		expect(
			emptyPartnerLoad.requested.every(
				(req) => new URL(req, 'http://127.0.0.1').searchParams.get('owner') === 'Anna'
			)
		).toBe(true);
	});

	it('redirects / to /welcome only for empty, writable, non-completed setups', async () => {
		const emptyWritable: Session = {
			...sampleSession(),
			people: [],
			has_data: false,
			read_only: false,
			ui: { ...sampleSession().ui, onboarding_completed: false, editable: true }
		};
		let thrown: unknown = null;
		try {
			await runOverviewLoad('/app', emptyWritable);
		} catch (err) {
			thrown = err;
		}
		expect(thrown).toMatchObject({ status: 307, location: '/app/welcome' });

		// Read-only replica never redirects even when empty.
		const emptyReadOnly: Session = { ...emptyWritable, read_only: true };
		const ro = await runOverviewLoad('/app', emptyReadOnly);
		expect(ro.requested.some((req) => req.includes('/api/overview'))).toBe(true);

		// Already completed never redirects.
		const completed: Session = {
			...emptyWritable,
			ui: { ...emptyWritable.ui, onboarding_completed: true }
		};
		const done = await runOverviewLoad('/app', completed);
		expect(done.requested.some((req) => req.includes('/api/overview'))).toBe(true);

		// Has data never redirects.
		const withData: Session = { ...emptyWritable, has_data: true };
		const populated = await runOverviewLoad('/app', withData);
		expect(populated.requested.some((req) => req.includes('/api/overview'))).toBe(true);
	});
});
