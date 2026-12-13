import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('$app/state', () => ({
	page: { url: new URL('http://127.0.0.1/app/accounts') }
}));

import { setLanguage } from '#lib/i18n/index.svelte.js';
import { saveOrCommitStaged } from '#lib/import/actions.js';
import type { StatementsAccount } from '#lib/types.js';
import AccountDetails from './AccountDetails.svelte';
import BalanceChart from './BalanceChart.svelte';
import CloseAccount from './CloseAccount.svelte';
import TypedFigure from './TypedFigure.svelte';
import {
	NEW_ACCOUNT_OPTION,
	OTHER_CURRENCY_OPTION,
	normalizeCurrency,
	resolveAccountSelection,
	resolveAccountValue,
	resolveCurrencySelection,
	resolveCurrencyValue,
	resolveCustomCurrencyValue,
	resolveInlineCostPayload,
	uniqueCurrencies,
	uniqueValues
} from './typed.js';
import {
	accountKey,
	accountParam,
	accountStatusText,
	allClosedSummary,
	applyCloseResult,
	balancePlot,
	closeAccount,
	coverageRangeSpan,
	earliestSpanDay,
	filterBalanceMonths,
	findAccount,
	findParentKey,
	flattenAccounts,
	timelinePercent,
	timelineTicks,
	type CloseResult
} from './accounts.js';

function makeAccount(
	owner: string,
	account: string,
	source: string | null = 'migros'
): StatementsAccount {
	return {
		owner,
		account,
		label: source ? `${source} statement` : '',
		committed: source ? '2026-10-31' : null,
		source,
		staged: null,
		behind: false,
		closed: null,
		quiet: false,
		can_quiet: Boolean(source),
		monthly: Boolean(source),
		balance: '1000.00',
		spans: [],
		statements: [],
		holds: null,
		parts: [account],
		typed: [],
		typable: source === null ? 'both' : 'none'
	};
}

describe('account identity and query params', () => {
	const lukasMigros = makeAccount('Lukas', 'Migros', 'migros');
	const annaMigros = makeAccount('Anna', 'Migros', 'migros');
	const lukasIbkr = makeAccount('Lukas', 'IBKR', 'ibkr');
	const lukasCash = makeAccount('Lukas', 'Kasse', null);
	const all = [lukasMigros, annaMigros, lukasIbkr, lukasCash];

	it('builds a stable key including null sources', () => {
		expect(accountKey(lukasMigros)).toBe('Lukas|Migros|migros');
		expect(accountKey(lukasCash)).toBe('Lukas|Kasse|');
	});

	it('uses the bare account name when unique and falls back to full key on duplicates', () => {
		expect(accountParam(lukasIbkr, all)).toBe('IBKR');
		expect(accountParam(lukasCash, all)).toBe('Kasse');
		expect(accountParam(lukasMigros, all)).toBe('Lukas|Migros|migros');
		expect(accountParam(annaMigros, all)).toBe('Anna|Migros|migros');
	});

	it('finds an account by full key first, then bare name, else null', () => {
		expect(findAccount(all, 'Anna|Migros|migros')).toBe(annaMigros);
		expect(findAccount(all, 'Lukas|Kasse|')).toBe(lukasCash);
		expect(findAccount(all, 'IBKR')).toBe(lukasIbkr);
		expect(findAccount(all, 'Migros')).toBe(lukasMigros);
		expect(findAccount(all, 'Unknown')).toBeNull();
		expect(findAccount(all, null)).toBeNull();
	});

	it('resolves nested sub_accounts in findAccount, accountParam, and findParentKey', () => {
		const lukasRevChf = makeAccount('Lukas', 'Revolut CHF', 'revolut');
		const lukasRevEur = makeAccount('Lukas', 'Revolut EUR', 'revolut');
		const lukasRev: StatementsAccount = {
			...makeAccount('Lukas', 'Revolut', 'revolut'),
			parts: ['Revolut CHF', 'Revolut EUR'],
			sub_accounts: [lukasRevChf, lukasRevEur]
		};
		const annaRevEur = makeAccount('Anna', 'Revolut EUR', 'revolut');
		const annaRevUsd = makeAccount('Anna', 'Revolut USD', 'revolut');
		const annaRev: StatementsAccount = {
			...makeAccount('Anna', 'Revolut', 'revolut'),
			parts: ['Revolut EUR', 'Revolut USD'],
			sub_accounts: [annaRevEur, annaRevUsd]
		};
		const list = [lukasRev, annaRev, lukasMigros];

		expect(flattenAccounts(list)).toHaveLength(7);
		// Unique sub-account uses bare name; colliding sub-account across owners uses full key.
		expect(accountParam(lukasRevChf, list)).toBe('Revolut CHF');
		expect(accountParam(lukasRevEur, list)).toBe('Lukas|Revolut EUR|revolut');
		expect(accountParam(annaRevEur, list)).toBe('Anna|Revolut EUR|revolut');

		// findAccount finds nested sub-accounts by full key and bare name.
		expect(findAccount(list, 'Revolut CHF')).toBe(lukasRevChf);
		expect(findAccount(list, 'Anna|Revolut EUR|revolut')).toBe(annaRevEur);
		expect(findAccount(list, 'Lukas|Revolut|revolut')).toBe(lukasRev);

		// findParentKey locates the containing parent for auto-expanding deep-linked sub-accounts.
		expect(findParentKey(list, accountKey(lukasRevEur))).toBe(accountKey(lukasRev));
		expect(findParentKey(list, accountKey(annaRevUsd))).toBe(accountKey(annaRev));
		expect(findParentKey(list, accountKey(lukasRev))).toBeNull();
		expect(findParentKey(list, accountKey(lukasMigros))).toBeNull();
	});

	it('keeps a closed sub-account independently selectable when split out of its active parent', () => {
		const ibkrChf = makeAccount('Lukas', 'IBKR CHF', 'ibkr');
		const ibkrUsd = makeAccount('Lukas', 'IBKR USD', 'ibkr');
		const openIbkr: StatementsAccount = {
			...makeAccount('Lukas', 'IBKR', 'ibkr'),
			parts: ['IBKR CHF', 'IBKR USD'],
			sub_accounts: [ibkrChf, ibkrUsd]
		};
		const closedJpy: StatementsAccount = {
			...makeAccount('Lukas', 'IBKR JPY', 'ibkr'),
			closed: '2026-09-30',
			balance: '0.00',
			parts: ['IBKR JPY'],
			sub_accounts: []
		};
		const list = [openIbkr, closedJpy];

		expect(accountParam(closedJpy, list)).toBe('IBKR JPY');
		expect(findAccount(list, 'IBKR JPY')).toBe(closedJpy);
		expect(findAccount(list, 'IBKR')).toBe(openIbkr);
		expect(findParentKey(list, accountKey(closedJpy))).toBeNull();
		expect(findParentKey(list, accountKey(ibkrUsd))).toBe(accountKey(openIbkr));
	});
});

describe('timelineTicks', () => {
	it('uses short month names with year only on January at 1Y on wide desktop', () => {
		const ticks = timelineTicks('2025-11-26', '2026-11-26', 700, 'en');
		const labels = ticks.filter((tick) => tick.label !== null).map((tick) => tick.label);
		expect(labels).toContain('Jan 2026');
		expect(labels).toContain('Feb');
		expect(labels).toContain('Nov');
		// Non-January months never repeat the year
		expect(labels.filter((label) => /\d{4}/.test(label!))).toEqual(['Jan 2026']);
	});

	it('localizes month labels to Italian', () => {
		const ticks = timelineTicks('2025-11-26', '2026-11-26', 700, 'it');
		const labels = ticks.filter((tick) => tick.label !== null).map((tick) => tick.label);
		expect(labels).toContain('Gen 2026');
		expect(labels).toContain('Mag');
		expect(labels).toContain('Ott');
	});

	it('drops colliding neighbors while keeping Jan 2026 on narrower desktop widths', () => {
		const narrow = timelineTicks('2025-11-26', '2026-11-26', 320, 'en');
		const labels = narrow.filter((tick) => tick.label !== null).map((tick) => tick.label);
		expect(labels).toContain('Jan 2026');
		// Dec is at ~1.4% and collides with Jan 2026 at ~9.9% on 320px/480px widths
		expect(labels).not.toContain('Dec');
		expect(labels.length).toBeLessThan(12);

		const medium = timelineTicks('2025-11-26', '2026-11-26', 480, 'en');
		const mediumLabels = medium.filter((tick) => tick.label !== null).map((tick) => tick.label);
		expect(mediumLabels).toContain('Jan 2026');
		expect(mediumLabels).not.toContain('Dec');
	});

	it('left-aligns January when it falls right near the left edge so the year is not clipped', () => {
		const ticks = timelineTicks('2025-12-20', '2026-12-20', 600, 'en');
		const jan = ticks.find((tick) => tick.label === 'Jan 2026');
		expect(jan).toBeDefined();
		expect(jan?.align).toBe('left');
	});

	it('shows yearly ticks on 3Y and long All ranges', () => {
		const ticks = timelineTicks('2023-11-26', '2026-11-26', 500, 'en');
		expect(ticks.map((tick) => tick.label)).toEqual(['2024', '2025', '2026']);
	});

	it('returns unlabelled gridline ticks before track width is measured', () => {
		const ticks = timelineTicks('2025-11-26', '2026-11-26', 0, 'en');
		expect(ticks.length).toBe(12);
		expect(ticks.every((tick) => tick.label === null)).toBe(true);
	});

	it('includes January at the left edge for calendar-year and YTD ranges starting on the 1st', () => {
		const ticks = timelineTicks('2025-01-01', '2025-12-31', 700, 'en');
		const labels = ticks.filter((tick) => tick.label !== null).map((tick) => tick.label);
		expect(labels[0]).toBe('Jan 2025');
		expect(ticks[0].left).toBe(0);
		expect(ticks[0].align).toBe('left');
		expect(labels).toContain('Dec');
	});

	it('uses day ticks for 1M and short YTD ranges so the axis is never blank', () => {
		const oneMonth = timelineTicks('2026-08-31', '2026-09-30', 600, 'en');
		const labels = oneMonth.filter((tick) => tick.label !== null).map((tick) => tick.label);
		expect(labels[0]).toBe('31 Aug');
		expect(labels.at(-1)).toBe('30 Sep');
		expect(labels.length).toBeGreaterThanOrEqual(4);

		const earlyYtd = timelineTicks('2026-01-01', '2026-01-10', 400, 'it');
		const itLabels = earlyYtd.filter((tick) => tick.label !== null).map((tick) => tick.label);
		expect(itLabels[0]).toBe('1 Gen');
		expect(itLabels.at(-1)).toBe('10 Gen');
	});
});

describe('balancePlot', () => {
	it('returns null for fewer than two month-ends', () => {
		expect(balancePlot([], 400, 120)).toBeNull();
		expect(balancePlot([{ day: '2026-09-30', balance: '500.00' }], 400, 120)).toBeNull();
	});

	it('plots positive balances without a zero line', () => {
		const plot = balancePlot(
			[
				{ day: '2026-07-31', balance: '100.00' },
				{ day: '2026-08-31', balance: '300.00' },
				{ day: '2026-09-30', balance: '200.00' }
			],
			420,
			120,
			{ top: 10, right: 10, bottom: 10, left: 10 }
		);
		expect(plot).not.toBeNull();
		expect(plot!.zeroY).toBeNull();
		expect(plot!.points.map((p) => [p.x, p.y])).toEqual([
			[10, 110],
			[210, 10],
			[410, 60]
		]);
	});

	it('plots negative (credit card) balances cleanly without clamping low to zero', () => {
		const plot = balancePlot(
			[
				{ day: '2026-08-31', balance: '-300.00' },
				{ day: '2026-09-30', balance: '-150.00' }
			],
			220,
			120,
			{ top: 10, right: 10, bottom: 10, left: 10 }
		);
		expect(plot).not.toBeNull();
		expect(plot!.zeroY).toBeNull();
		expect(plot!.points[0].y).toBe(110);
		expect(plot!.points[1].y).toBe(10);
	});

	it('draws a zero reference line when balances cross zero', () => {
		const plot = balancePlot(
			[
				{ day: '2026-08-31', balance: '-100.00' },
				{ day: '2026-09-30', balance: '100.00' }
			],
			220,
			120,
			{ top: 10, right: 10, bottom: 10, left: 10 }
		);
		expect(plot).not.toBeNull();
		expect(plot!.zeroY).toBe(60);
		expect(plot!.baseY).toBe(60);
	});

	it('centers flat series vertically', () => {
		const plot = balancePlot(
			[
				{ day: '2026-08-31', balance: '50.00' },
				{ day: '2026-09-30', balance: '50.00' }
			],
			220,
			120,
			{ top: 10, right: 10, bottom: 10, left: 10 }
		);
		expect(plot!.points.map((p) => p.y)).toEqual([60, 60]);
	});
});

describe('coverageRangeSpan and filterBalanceMonths', () => {
	const today = '2026-09-30';
	const months = [
		{ day: '2023-12-31', balance: '900.00' },
		{ day: '2024-06-30', balance: '1000.00' },
		{ day: '2024-12-31', balance: '1200.00' },
		{ day: '2025-03-31', balance: '1300.00' },
		{ day: '2025-09-30', balance: '1450.00' },
		{ day: '2025-12-31', balance: '1600.00' },
		{ day: '2026-03-31', balance: '1700.00' },
		{ day: '2026-08-31', balance: '1850.00' },
		{ day: '2026-09-30', balance: '1900.00' }
	];

	it('computes inclusive date spans across all presets and calendar years', () => {
		expect(coverageRangeSpan('all', today, '2024-01-01')).toEqual({
			start: '2024-01-01',
			end: '2026-09-30'
		});
		expect(coverageRangeSpan('all', today, null)).toEqual({
			start: '2026-09-30',
			end: '2026-09-30'
		});
		expect(coverageRangeSpan('ytd', today, '2024-01-01')).toEqual({
			start: '2026-01-01',
			end: '2026-09-30'
		});
		expect(coverageRangeSpan('1y', today, '2024-01-01')).toEqual({
			start: '2025-09-30',
			end: '2026-09-30'
		});
		expect(coverageRangeSpan('6m', today, '2024-01-01')).toEqual({
			start: '2026-03-31',
			end: '2026-09-30'
		});
		expect(coverageRangeSpan('1m', today, '2024-01-01')).toEqual({
			start: '2026-08-31',
			end: '2026-09-30'
		});
		expect(coverageRangeSpan('2025', today, '2024-01-01')).toEqual({
			start: '2025-01-01',
			end: '2025-12-31'
		});
		expect(coverageRangeSpan('2024', today, '2024-01-01')).toEqual({
			start: '2024-01-01',
			end: '2024-12-31'
		});
		expect(coverageRangeSpan('2026', today, '2024-01-01')).toEqual({
			start: '2026-01-01',
			end: '2026-09-30'
		});
	});

	it('filters month-end balances by range while preserving all points on all', () => {
		const all = filterBalanceMonths(months, 'all', today);
		expect(all).toEqual(months);
		expect(all).not.toBe(months);

		expect(filterBalanceMonths(months, '1y', today).map((m) => m.day)).toEqual([
			'2025-09-30',
			'2025-12-31',
			'2026-03-31',
			'2026-08-31',
			'2026-09-30'
		]);
		expect(filterBalanceMonths(months, 'ytd', today).map((m) => m.day)).toEqual([
			'2026-03-31',
			'2026-08-31',
			'2026-09-30'
		]);
		expect(filterBalanceMonths(months, '6m', today).map((m) => m.day)).toEqual([
			'2026-03-31',
			'2026-08-31',
			'2026-09-30'
		]);
		expect(filterBalanceMonths(months, '1m', today).map((m) => m.day)).toEqual([
			'2026-08-31',
			'2026-09-30'
		]);
		expect(filterBalanceMonths(months, '2025', today).map((m) => m.day)).toEqual([
			'2025-03-31',
			'2025-09-30',
			'2025-12-31'
		]);
		expect(filterBalanceMonths(months, '2024', today).map((m) => m.day)).toEqual([
			'2024-06-30',
			'2024-12-31'
		]);
		expect(filterBalanceMonths(months, '2022', today)).toEqual([]);
	});
});

describe('allClosedSummary', () => {
	it('returns null when open accounts exist or no accounts are listed', () => {
		expect(allClosedSummary(2, 0)).toBeNull();
		expect(allClosedSummary(2, 3)).toBeNull();
		expect(allClosedSummary(0, 0)).toBeNull();
	});

	it('returns singular and plural closed-account copy when every listed account is closed', () => {
		setLanguage('en');
		expect(allClosedSummary(0, 1)).toBe('1 closed account, none open.');
		expect(allClosedSummary(0, 3)).toBe('3 closed accounts, none open.');

		setLanguage('it');
		try {
			expect(allClosedSummary(0, 1)).toBe('1 conto chiuso, nessuno aperto.');
			expect(allClosedSummary(0, 3)).toBe('3 conti chiusi, nessuno aperto.');
		} finally {
			setLanguage('en');
		}
	});
});

describe('earliestSpanDay, timelinePercent, and accountStatusText', () => {
	it('finds the earliest statement span start day across accounts or null when empty', () => {
		expect(earliestSpanDay([])).toBeNull();
		expect(earliestSpanDay([{ spans: [] }])).toBeNull();
		expect(
			earliestSpanDay([
				{
					spans: [
						{ first: '2025-03-01', last: '2025-06-30', committed: true },
						{ first: '2024-11-01', last: '2024-12-31', committed: true }
					]
				},
				{ spans: [{ first: '2024-05-15', last: '2024-10-31', committed: false }] }
			])
		).toBe('2024-05-15');
	});

	it('clamps timelinePercent to 0..100', () => {
		expect(timelinePercent('2026-01-01', '2026-01-01', 10)).toBe(0);
		expect(timelinePercent('2025-12-20', '2026-01-01', 10)).toBe(0);
		expect(timelinePercent('2026-01-06', '2026-01-01', 10)).toBe(50);
		expect(timelinePercent('2026-01-11', '2026-01-01', 10)).toBe(100);
		expect(timelinePercent('2026-02-01', '2026-01-01', 10)).toBe(100);
	});

	it('formats typed-only, behind, committed, committed+staged, and staged-only status lines', () => {
		setLanguage('en');
		expect(accountStatusText({ source: null, behind: false, committed: null, staged: null })).toBe(
			'Manual balances only'
		);
		expect(
			accountStatusText({ source: 'migros', behind: true, committed: '2026-06-30', staged: null })
		).toBe('Behind: ends on 30 Jun 2026');
		expect(
			accountStatusText({ source: 'migros', behind: true, committed: null, staged: null })
		).toBe('Behind: ends on no day');
		expect(
			accountStatusText({ source: 'migros', behind: false, committed: '2026-09-30', staged: null })
		).toBe('Up to 30 Sep 2026');
		expect(
			accountStatusText({
				source: 'migros',
				behind: false,
				committed: '2026-09-30',
				staged: '2026-10-31'
			})
		).toBe('Up to 30 Sep 2026, staged to 31 Oct 2026');
		expect(
			accountStatusText({ source: 'migros', behind: false, committed: null, staged: '2026-10-31' })
		).toBe('Staged only');
	});
});

describe('Coverage timeframe presets', () => {
	const coverageSource = readFileSync(new URL('./Coverage.svelte', import.meta.url), 'utf8');
	const balanceChartSource = readFileSync(
		new URL('./BalanceChart.svelte', import.meta.url),
		'utf8'
	);
	const checksSource = readFileSync(new URL('./Checks.svelte', import.meta.url), 'utf8');
	const closeAccountSource = readFileSync(
		new URL('./CloseAccount.svelte', import.meta.url),
		'utf8'
	);
	const accountDetailsSource = readFileSync(
		new URL('./AccountDetails.svelte', import.meta.url),
		'utf8'
	);
	const accountsPageSource = readFileSync(
		new URL('../../routes/accounts/+page.svelte', import.meta.url),
		'utf8'
	);

	it('uses RangePicker with standardRangeOptions, pastYears, and resolveRange to unlock past calendar years', () => {
		expect(coverageSource).toContain("import RangePicker from '#lib/ui/RangePicker.svelte';");
		expect(coverageSource).toContain('standardRangeOptions(earliest, today)');
		expect(coverageSource).toContain('pastYears(earliest, today)');
		expect(coverageSource).toContain("resolveRange(askedRange, ranges, '1y', earliest, today)");
		expect(coverageSource).toContain(
			'ranges.some((option) => option.value === range) || (years as readonly string[]).includes(range)'
		);
		expect(coverageSource).toContain('<RangePicker');
		expect(coverageSource).toContain('value={selectedRange}');
	});

	it('hides dead timeline legend and range controls below md and sizes mobile chevrons to 44x44px', () => {
		expect(coverageSource).toContain(
			'class="hidden items-center gap-3 text-caption text-ink-muted md:flex"'
		);
		expect(coverageSource).toContain('class="hidden md:flex"');
		expect(coverageSource).toContain('min-h-11 min-w-11');
		expect(coverageSource).toContain('w-9 shrink-0 items-center justify-start sm:w-7');
		expect(coverageSource).toContain('<span class="w-9 shrink-0 sm:w-7" aria-hidden="true">');
	});

	it('draws BalanceChart open-canvas with the --surface-panel halo token', () => {
		expect(balanceChartSource).toContain('stroke="var(--surface-panel)"');
		expect(balanceChartSource).not.toContain('var(--panel)');
		expect(balanceChartSource).not.toContain('bg-raised/40');
	});

	it('renders an h2 inside Checks summary with horizontal padding between columns', () => {
		expect(checksSource).toContain('<h2 class="col-start-1 text-title font-medium text-ink">');
		expect(checksSource).toContain('pr-3 pb-2 text-left');
		expect(checksSource).toContain('pb-2 pl-3 text-right');
		expect(checksSource).toContain('py-2 pr-3');
		expect(checksSource).toContain('py-2 pl-3');
	});

	it('enforces 44px mobile touch targets and scopes the quiet toggle inside AccountDetails', () => {
		expect(closeAccountSource).not.toContain('onquiet');
		expect(closeAccountSource).not.toContain("t('accounts.quiet')");
		expect(closeAccountSource).toContain("import Button from '#lib/ui/Button.svelte'");
		expect(closeAccountSource).toContain('variant="danger"');
		expect(accountDetailsSource).toContain(
			'Boolean(onquiet && account.source && !account.closed && (account.can_quiet || account.quiet))'
		);
		expect(accountDetailsSource).toContain('min-h-11 cursor-pointer items-center');
		expect(accountDetailsSource).toContain("t('accounts.quietHelp')");
		expect(accountDetailsSource).toContain('aria-describedby="quiet-help-{uid}"');
		expect(accountDetailsSource).toContain('if (error) box.checked = account.quiet;');
		expect(accountDetailsSource).not.toContain('hover:bg-sunken/60');
		expect(accountDetailsSource).toContain('text-ink-secondary hover:text-loss');
		expect(accountDetailsSource).toContain(
			'-my-1.5 inline-flex min-h-11 min-w-11 items-center text-brand hover:text-brand-hover sm:my-0 sm:min-h-0 sm:min-w-0'
		);
		expect(accountDetailsSource).toContain("'accounts.typedNoteBoth'");
		expect(accountDetailsSource).toContain("'accounts.typedNoteCard'");
		expect(accountDetailsSource).toContain("'accounts.typedNoteBalance'");
		expect(accountDetailsSource).not.toContain("t('typed.note')");
	});

	it('restores ConfirmDialog focus to the triggering statement action button', () => {
		expect(accountsPageSource).toContain('removeReturnFocus');
		expect(accountsPageSource).toContain('returnFocus={() => removeReturnFocus}');
		expect(accountDetailsSource).toContain('onremove(statement, event.currentTarget)');
	});

	it('normalizes Checks spacing, single-person parity, closed metadata, and all-closed lead copy', () => {
		expect(accountsPageSource).toContain('<div class="mt-6">');
		expect(accountsPageSource).not.toContain('<div class="mt-10">');
		expect(accountsPageSource).toContain('single={single || owner !== null}');
		expect(accountsPageSource).toContain("t('accounts.closedOnMeta'");
		expect(accountsPageSource).toContain('allClosedSummary(opened.length, closed.length)');
	});
});

describe('Account SidePanel SSR components', () => {
	it('renders BalanceChart with vertical Y-axis min/max, dot readout, and single-month heading', () => {
		setLanguage('en');
		const multi = render(BalanceChart, {
			props: {
				months: [
					{ day: '2026-08-31', balance: '8562.00' },
					{ day: '2026-12-05', balance: '9245.00' }
				],
				currency: 'EUR'
			}
		});
		expect(multi.body).toContain('Balance over time');
		expect(multi.body).toContain('justify-between');
		expect(multi.body).toContain('·');
		expect(multi.body).toContain('role="slider"');
		expect(multi.body).toContain('border-b border-line pb-4 last:mb-0 last:border-b-0 last:pb-0');

		const flat = render(BalanceChart, {
			props: {
				months: [
					{ day: '2026-08-31', balance: '500.00' },
					{ day: '2026-09-30', balance: '500.00' }
				],
				currency: 'CHF'
			}
		});
		expect(flat.body).toContain('justify-center');
		expect(flat.body.match(/500/g)?.length).toBeGreaterThanOrEqual(2);

		const single = render(BalanceChart, {
			props: {
				months: [{ day: '2026-09-30', balance: '500.00' }],
				currency: 'CHF'
			}
		});
		expect(single.body).toContain('<h3');
		expect(single.body).toContain('Balance over time');
		expect(single.body).toContain('One month-end recorded: 30 Sep 2026.');

		const empty = render(BalanceChart, {
			props: { months: [], currency: 'CHF' }
		});
		expect(empty.body.replace(/<!--[\s\S]*?-->/g, '').trim()).toBe('');

		const emptyWithMessage = render(BalanceChart, {
			props: {
				months: [],
				currency: 'CHF',
				emptyMessage: 'No balance history in this range.'
			}
		});
		expect(emptyWithMessage.body).toContain('<h3');
		expect(emptyWithMessage.body).toContain('Balance over time');
		expect(emptyWithMessage.body).toContain('No balance history in this range.');
		expect(emptyWithMessage.body).not.toContain('role="slider"');
	});

	it('scopes AccountDetails BalanceChart month-ends to the selected range', () => {
		setLanguage('en');
		const multiYearAccount: StatementsAccount = {
			...makeAccount('Lukas', 'Migros', 'migros'),
			balance: '2400.00',
			holds: {
				cash: [{ asset: 'Cash', currency: 'CHF', amount: '2400.00', converted: '2400.00' }],
				securities: null,
				months: [
					{ day: '2024-06-30', balance: '1100.00' },
					{ day: '2024-12-31', balance: '1400.00' },
					{ day: '2025-03-31', balance: '1500.00' },
					{ day: '2025-12-31', balance: '1900.00' },
					{ day: '2026-03-31', balance: '2100.00' },
					{ day: '2026-09-30', balance: '2400.00' }
				]
			}
		};
		const baseProps = {
			account: multiYearAccount,
			currency: 'CHF',
			today: '2026-09-30',
			currencies: ['CHF'],
			token: null,
			canType: false,
			ontyped: () => {}
		};

		const year2025 = render(AccountDetails, {
			props: { ...baseProps, balanceRange: '2025' }
		}).body;
		expect(year2025).toContain('Mar 2025');
		expect(year2025).toContain('Dec 2025');
		expect(year2025).toContain('31 Dec 2025');
		expect(year2025).not.toContain('30 Sep 2026');
		expect(year2025).not.toContain('Jun 2024');

		const all = render(AccountDetails, {
			props: { ...baseProps, balanceRange: 'all' }
		}).body;
		expect(all).toContain('Jun 2024');
		expect(all).toContain('Sep 2026');
		expect(all).toContain('30 Sep 2026');

		const emptyYear = render(AccountDetails, {
			props: { ...baseProps, balanceRange: '2023' }
		}).body;
		expect(emptyYear).toContain('Balance over time');
		expect(emptyYear).toContain('No balance history in this range.');
		expect(emptyYear).not.toContain('role="slider"');

		setLanguage('it');
		try {
			const itEmpty = render(AccountDetails, {
				props: { ...baseProps, balanceRange: '2023' }
			}).body;
			expect(itEmpty).toContain('Andamento del saldo');
			expect(itEmpty).toContain('Nessuno storico del saldo in questo periodo.');
		} finally {
			setLanguage('en');
		}
	});

	it('renders CloseAccount with shared Button primitives and no quiet checkbox', () => {
		setLanguage('en');
		const closedResult = async (): Promise<CloseResult> => ({ status: 'closed' });
		const open = render(CloseAccount, {
			props: {
				account: makeAccount('Lukas', 'Migros', 'migros'),
				onclose: closedResult,
				onreopen: async () => null
			}
		});
		expect(open.body).toContain('Close account');
		expect(open.body).not.toContain('type="checkbox"');
		expect(open.body).toContain('bg-sunken');

		const closed = render(CloseAccount, {
			props: {
				account: { ...makeAccount('Lukas', 'Migros', 'migros'), closed: '2026-09-30' },
				onclose: closedResult,
				onreopen: async () => null
			}
		});
		expect(closed.body).toContain('Closed on 30 Sep 2026.');
		expect(closed.body).toContain('Reopen');
	});

	it('renders TypedFigure with responsive grid, crisp bg-panel inputs, and shared Buttons', () => {
		setLanguage('en');
		const scoped = render(TypedFigure, {
			props: {
				owners: ['Lukas'],
				owner: 'Lukas',
				accounts: ['Pillar 2 AXA'],
				currencies: ['CHF', 'USD'],
				today: '2026-12-06',
				token: 'tok',
				fixedOwner: 'Lukas',
				fixedAccounts: ['Pillar 2 AXA'],
				allowPosition: false,
				defaultCurrency: 'CHF',
				showRemove: false,
				ondone: () => {}
			}
		});
		expect(scoped.body).toContain('grid grid-cols-1 gap-3 sm:grid-cols-2');
		expect(scoped.body).toContain('bg-panel');
		expect(scoped.body).toContain('bg-brand');
		expect(scoped.body).toContain('h-11');
		expect(scoped.body).toContain('sm:h-8');
		expect(scoped.body).toContain('focus-visible:ring-2');
		expect(scoped.body).toContain('focus-visible:ring-focus');
		expect(scoped.body).toContain('motion-reduce:transition-none');
		expect(scoped.body).toContain('Save');
		expect(scoped.body).not.toContain('Remove entry');
		expect(scoped.body).not.toContain('Position');
		expect(scoped.body).not.toContain('<datalist');
		expect(scoped.body).not.toContain('list=');
		expect(scoped.body).not.toContain('Choose account…');
		expect(scoped.body).not.toContain('New account…');
		expect(scoped.body).not.toContain('Choose currency…');
		expect(scoped.body).toMatch(/<option value="CHF"[^>]*selected/);
		expect(scoped.body).toContain('<option value="USD">USD</option>');
		expect(scoped.body).toContain('Other…</option>');
		expect(scoped.body).not.toContain('Currency code');

		const multiPart = render(TypedFigure, {
			props: {
				owners: ['Lukas'],
				owner: 'Lukas',
				accounts: ['Schwab USD', 'Schwab EUR'],
				currencies: ['CHF', 'USD'],
				today: '2026-12-06',
				token: 'tok',
				fixedOwner: 'Lukas',
				fixedAccounts: ['Schwab USD', 'Schwab EUR'],
				defaultCurrency: 'USD',
				showRemove: false,
				ondone: () => {}
			}
		});
		expect(multiPart.body).toContain('Account part');
		expect(multiPart.body).toContain('<option value="Schwab USD"');
		expect(multiPart.body).toContain('<option value="Schwab EUR"');
		expect(multiPart.body).not.toContain('New account…');

		const dialog = render(TypedFigure, {
			props: {
				owners: ['Lukas', 'Anna'],
				owner: 'Lukas',
				accounts: ['Schwab USD', 'Schwab USD', 'Pillar 2 AXA'],
				currencies: ['CHF', 'USD', 'CHF'],
				today: '2026-12-06',
				token: 'tok',
				ondone: () => {}
			}
		});
		expect(dialog.body).toContain('col-span-full');
		expect(dialog.body).toContain('Position');
		expect(dialog.body).toContain('Remove entry');
		expect(dialog.body).not.toContain('<datalist');
		expect(dialog.body).not.toContain('list=');
		expect(dialog.body).toContain('Choose account…');
		expect(dialog.body.match(/value="Schwab USD"/g)).toHaveLength(1);
		expect(dialog.body).toContain('Pillar 2 AXA');
		expect(dialog.body).toContain('New account…');
		expect(dialog.body).not.toContain('New account name');
		expect(dialog.body).toContain('Choose currency…');
		expect(dialog.body.match(/value="CHF"/g)).toHaveLength(1);
		expect(dialog.body).toContain('USD');
		expect(dialog.body).toContain('Other…');
		expect(dialog.body).not.toContain('Currency code');
	});

	it('renders direct input fallbacks when accounts or currencies are empty, and reveals custom input for unlisted defaultCurrency', () => {
		setLanguage('en');
		const emptyLists = render(TypedFigure, {
			props: {
				owners: ['Lukas'],
				owner: 'Lukas',
				accounts: [],
				currencies: [],
				today: '2026-12-06',
				token: 'tok',
				ondone: () => {}
			}
		});
		expect(emptyLists.body).toContain('placeholder="e.g. Pillar 3a, Cash…"');
		expect(emptyLists.body).not.toContain('Choose account…');
		expect(emptyLists.body).not.toContain('New account…');
		expect(emptyLists.body).toContain('placeholder="CHF"');
		expect(emptyLists.body).not.toContain('Choose currency…');
		expect(emptyLists.body).not.toContain('Other…');

		const unlistedDefault = render(TypedFigure, {
			props: {
				owners: ['Lukas'],
				owner: 'Lukas',
				accounts: ['Nordic Cash'],
				currencies: ['CHF', 'USD'],
				today: '2026-12-06',
				token: 'tok',
				fixedOwner: 'Lukas',
				fixedAccounts: ['Nordic Cash'],
				defaultCurrency: 'SEK',
				showRemove: false,
				ondone: () => {}
			}
		});
		expect(unlistedDefault.body).toContain('Other…</option>');
		expect(unlistedDefault.body).toContain('Currency code');
		expect(unlistedDefault.body).toContain('value="SEK"');
	});

	it('localizes TypedFigure account and currency selectors in Italian', () => {
		setLanguage('it');
		try {
			const dialog = render(TypedFigure, {
				props: {
					owners: ['Lukas'],
					owner: 'Lukas',
					accounts: ['Schwab USD'],
					currencies: ['CHF', 'EUR'],
					today: '2026-12-06',
					token: 'tok',
					ondone: () => {}
				}
			});
			expect(dialog.body).toContain('Scegli conto…');
			expect(dialog.body).toContain('Nuovo conto…');
			expect(dialog.body).toContain('Scegli valuta…');
			expect(dialog.body).toContain('Altra…');

			const emptyAccounts = render(TypedFigure, {
				props: {
					owners: ['Lukas'],
					owner: 'Lukas',
					accounts: [],
					currencies: ['CHF'],
					defaultCurrency: 'SEK',
					today: '2026-12-06',
					token: 'tok',
					ondone: () => {}
				}
			});
			expect(emptyAccounts.body).toContain('placeholder="es. Pilastro 3a, Contanti…"');
			expect(emptyAccounts.body).toContain('Codice valuta');
		} finally {
			setLanguage('en');
		}
	});
});

describe('TypedFigure state helpers and source contract', () => {
	const typedFigureSource = readFileSync(new URL('./TypedFigure.svelte', import.meta.url), 'utf8');

	it('removes all native datalist elements and enforces accessibility and motion classes', () => {
		expect(typedFigureSource).not.toContain('<datalist');
		expect(typedFigureSource).not.toContain('list=');
		expect(typedFigureSource).toContain('motion-reduce:transition-none');
		expect(typedFigureSource).toContain('controlClass(');
		expect(NEW_ACCOUNT_OPTION.startsWith('\0')).toBe(true);
		expect(OTHER_CURRENCY_OPTION.startsWith('\0')).toBe(true);
	});

	it('deduplicates accounts and normalizes currency lists', () => {
		expect(uniqueValues(['Schwab USD', '', 'Pillar 2', 'Schwab USD'])).toEqual([
			'Schwab USD',
			'Pillar 2'
		]);
		expect(normalizeCurrency(' chf ')).toBe('CHF');
		expect(uniqueCurrencies(['chf', 'USD', ' CHF ', '', 'eur'])).toEqual(['CHF', 'USD', 'EUR']);
	});

	it('resolves account selection and value across fixed, listed, new, empty, and stale states', () => {
		expect(resolveAccountSelection(['Schwab USD'], '')).toBe('');
		expect(resolveAccountSelection(['Schwab USD'], 'Schwab USD')).toBe('Schwab USD');
		expect(resolveAccountSelection(['Schwab USD'], 'Removed Account')).toBe('');
		expect(resolveAccountSelection(['Schwab USD'], NEW_ACCOUNT_OPTION)).toBe(NEW_ACCOUNT_OPTION);

		// Fixed single account
		expect(
			resolveAccountValue({
				accounts: ['Pillar 2 AXA'],
				fixedAccounts: ['Pillar 2 AXA'],
				selectedAccount: '',
				newAccount: 'Ignored'
			})
		).toBe('Pillar 2 AXA');

		// Fixed multi-part account
		expect(
			resolveAccountValue({
				accounts: ['Schwab USD', 'Schwab EUR'],
				fixedAccounts: ['Schwab USD', 'Schwab EUR'],
				selectedAccount: 'Schwab EUR',
				newAccount: ''
			})
		).toBe('Schwab EUR');
		expect(
			resolveAccountValue({
				accounts: ['Schwab USD', 'Schwab EUR'],
				fixedAccounts: ['Schwab USD', 'Schwab EUR'],
				selectedAccount: 'Stale',
				newAccount: ''
			})
		).toBe('Schwab USD');

		// Empty accounts list -> direct text input trimmed
		expect(
			resolveAccountValue({
				accounts: [],
				selectedAccount: '',
				newAccount: '  Pillar 3a  '
			})
		).toBe('Pillar 3a');
		expect(
			resolveAccountValue({
				accounts: [],
				selectedAccount: '',
				newAccount: '   '
			})
		).toBe('');

		// Listed accounts -> select existing, empty, stale, or New account…
		expect(
			resolveAccountValue({
				accounts: ['Schwab USD'],
				selectedAccount: '',
				newAccount: 'Stale draft'
			})
		).toBe('');
		expect(
			resolveAccountValue({
				accounts: ['Schwab USD'],
				selectedAccount: 'Schwab USD',
				newAccount: 'Ignored'
			})
		).toBe('Schwab USD');
		expect(
			resolveAccountValue({
				accounts: ['Schwab USD'],
				selectedAccount: 'Deleted account',
				newAccount: 'Ignored'
			})
		).toBe('');
		expect(
			resolveAccountValue({
				accounts: ['Schwab USD'],
				selectedAccount: NEW_ACCOUNT_OPTION,
				newAccount: '  Cash  '
			})
		).toBe('Cash');
		expect(
			resolveAccountValue({
				accounts: ['Schwab USD'],
				selectedAccount: NEW_ACCOUNT_OPTION,
				newAccount: '   '
			})
		).toBe('');
	});

	it('resolves currency selection and custom input across listed, default, unlisted, and empty states', () => {
		// Empty currencies list falls back to direct custom input
		expect(resolveCurrencySelection([], null, '')).toBe(OTHER_CURRENCY_OPTION);
		expect(resolveCurrencySelection([], null, 'chf')).toBe(OTHER_CURRENCY_OPTION);
		expect(
			resolveCurrencyValue({
				currencies: [],
				selectedChoice: null,
				customCurrency: null,
				defaultCurrency: 'chf'
			})
		).toBe('CHF');
		expect(
			resolveCurrencyValue({
				currencies: [],
				selectedChoice: null,
				customCurrency: '',
				defaultCurrency: 'CHF'
			})
		).toBe('');
		expect(
			resolveCurrencyValue({
				currencies: [],
				selectedChoice: null,
				customCurrency: ' jpy ',
				defaultCurrency: 'CHF'
			})
		).toBe('JPY');

		// Listed currencies without defaultCurrency
		expect(resolveCurrencySelection(['CHF', 'USD'], null, '')).toBe('');
		expect(resolveCurrencySelection(['CHF', 'USD'], '', '')).toBe('');
		expect(resolveCurrencySelection(['CHF', 'USD'], 'USD', '')).toBe('USD');
		expect(resolveCurrencySelection(['CHF', 'USD'], 'GBP', '')).toBe('');
		expect(
			resolveCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: null,
				customCurrency: null,
				defaultCurrency: ''
			})
		).toBe('');

		// Listed currencies with listed defaultCurrency
		expect(resolveCurrencySelection(['CHF', 'USD'], null, 'usd')).toBe('USD');
		expect(resolveCurrencySelection(['CHF', 'USD'], 'GBP', 'USD')).toBe('USD');
		expect(
			resolveCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: null,
				customCurrency: null,
				defaultCurrency: 'USD'
			})
		).toBe('USD');

		// Manually switching from listed defaultCurrency to Other… starts empty (not defaultCurrency)
		expect(resolveCurrencySelection(['CHF', 'USD'], OTHER_CURRENCY_OPTION, 'USD')).toBe(
			OTHER_CURRENCY_OPTION
		);
		expect(
			resolveCustomCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: OTHER_CURRENCY_OPTION,
				customCurrency: null,
				defaultCurrency: 'USD'
			})
		).toBe('');
		expect(
			resolveCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: OTHER_CURRENCY_OPTION,
				customCurrency: '  cad ',
				defaultCurrency: 'USD'
			})
		).toBe('CAD');
		expect(
			resolveCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: OTHER_CURRENCY_OPTION,
				customCurrency: '   ',
				defaultCurrency: 'USD'
			})
		).toBe('');

		// Switching back to a listed currency ignores previous customCurrency
		expect(
			resolveCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: 'CHF',
				customCurrency: 'CAD',
				defaultCurrency: 'USD'
			})
		).toBe('CHF');

		// Unlisted defaultCurrency selects Other… and pre-fills custom input
		expect(resolveCurrencySelection(['CHF', 'USD'], null, 'sek')).toBe(OTHER_CURRENCY_OPTION);
		expect(
			resolveCustomCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: null,
				customCurrency: null,
				defaultCurrency: 'sek'
			})
		).toBe('SEK');
		expect(
			resolveCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: null,
				customCurrency: null,
				defaultCurrency: 'sek'
			})
		).toBe('SEK');
		expect(
			resolveCurrencyValue({
				currencies: ['CHF', 'USD'],
				selectedChoice: null,
				customCurrency: '',
				defaultCurrency: 'SEK'
			})
		).toBe('');
	});

	it('resolves and validates inline cost basis payloads for typed positions', () => {
		const pos = { quantity: '10', currency: 'USD', tab: 'ETFs' };

		// Omitted in balance mode or remove mode even if stale draft values exist
		expect(
			resolveInlineCostPayload(
				'balance',
				false,
				{ amount: '500', mode: 'total', date: '2025-01-01', note: 'stale' },
				pos
			)
		).toEqual({ payload: null, errorKey: null });
		expect(
			resolveInlineCostPayload(
				'position',
				true,
				{ amount: '500', mode: 'total', date: '2025-01-01', note: 'stale' },
				pos
			)
		).toEqual({ payload: null, errorKey: null });

		// All-blank cost fields omit cost basis without error
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: ' ', mode: 'per_share', date: '', note: '  ' },
				pos
			)
		).toEqual({ payload: null, errorKey: null });

		// Date or note without amount is rejected before POST
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: '', mode: 'total', date: '2025-06-01', note: '' },
				pos
			)
		).toEqual({ payload: null, errorKey: 'typed.costBasisRequiresAmount' });
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: '', mode: 'total', date: '', note: 'lot' },
				pos
			)
		).toEqual({ payload: null, errorKey: 'typed.costBasisRequiresAmount' });

		// Invalid numbers, negative amounts, and >9 decimals return costBasis validation errors
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: 'abc', mode: 'total', date: '', note: '' },
				pos
			).errorKey
		).toBe('holdings.costBasisErrorNumber');
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: '-10', mode: 'total', date: '', note: '' },
				pos
			).errorKey
		).toBe('holdings.costBasisErrorNegative');
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: '1.1234567891', mode: 'total', date: '', note: '' },
				pos
			).errorKey
		).toBe('holdings.costBasisErrorPrecision');

		// Valid total and per-share payloads include position currency
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: ' 1250.50 ', mode: 'total', date: '2025-06-15', note: '  opening  ' },
				pos
			)
		).toEqual({
			payload: {
				cost_amount: '1250.50',
				cost_mode: 'total',
				cost_currency: 'USD',
				cost_date: '2025-06-15',
				cost_note: 'opening'
			},
			errorKey: null
		});
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: '50', mode: 'per_share', date: '', note: '' },
				pos
			)
		).toEqual({
			payload: {
				cost_amount: '50',
				cost_mode: 'per_share',
				cost_currency: 'USD',
				cost_date: null,
				cost_note: ''
			},
			errorKey: null
		});

		// Zero quantity falls back to total mode automatically
		expect(
			resolveInlineCostPayload(
				'position',
				false,
				{ amount: '100', mode: 'per_share', date: '', note: '' },
				{ quantity: '0', currency: 'CHF', tab: '' }
			)
		).toEqual({
			payload: {
				cost_amount: '100',
				cost_mode: 'total',
				cost_currency: 'CHF',
				cost_date: null,
				cost_note: ''
			},
			errorKey: null
		});
	});

	it('renders a collapsed-by-default cost basis toggle on position mode and enforces UI contract', () => {
		const costBasisFieldsSource = readFileSync(
			new URL('../holdings/CostBasisFields.svelte', import.meta.url),
			'utf8'
		);
		expect(typedFigureSource).not.toContain('<details');
		expect(typedFigureSource).toContain('CostBasisFields');
		expect(costBasisFieldsSource).toContain('Segmented');
		expect(typedFigureSource).toContain('resolveInlineCostPayload');
		expect(typedFigureSource).toContain('min-h-11');
		expect(typedFigureSource).toContain('focus-visible:ring-2');
		expect(typedFigureSource).toContain('focus-visible:ring-focus');

		setLanguage('en');
		const balanceMode = render(TypedFigure, {
			props: {
				owners: ['Lukas'],
				owner: 'Lukas',
				accounts: ['Broker'],
				currencies: ['USD'],
				today: '2026-12-06',
				token: 'tok',
				ondone: () => {}
			}
		}).body;
		expect(balanceMode).not.toContain('Cost basis');

		const positionMode = render(TypedFigure, {
			props: {
				owners: ['Lukas'],
				owner: 'Lukas',
				accounts: ['Broker'],
				currencies: ['USD'],
				today: '2026-12-06',
				token: 'tok',
				initialWhat: 'position',
				ondone: () => {}
			}
		}).body;
		expect(positionMode).toContain('Cost basis');
		expect(positionMode).toContain('Optional');
		expect(positionMode).toContain('aria-expanded="false"');
		expect(positionMode).toContain('min-h-11');
		expect(positionMode).not.toContain('<details');

		setLanguage('it');
		try {
			const itPosition = render(TypedFigure, {
				props: {
					owners: ['Lukas'],
					owner: 'Lukas',
					accounts: ['Broker'],
					currencies: ['USD'],
					today: '2026-12-06',
					token: 'tok',
					initialWhat: 'position',
					ondone: () => {}
				}
			}).body;
			expect(itPosition).toContain('Costo di carico');
			expect(itPosition).toContain('Facoltativo');
		} finally {
			setLanguage('en');
		}
	});

	it('includes defer_background only when explicitly opted in for TypedFigure and saveOrCommitStaged', async () => {
		expect(typedFigureSource).toContain('deferBackground = false');
		expect(typedFigureSource).toContain('...(deferBackground ? { defer_background: true } : {})');

		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ changed: 0, committed: 1, errors: [] }), {
					status: 200,
					headers: { 'content-type': 'application/json' }
				})
			)
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ changed: 0, committed: 1, errors: [] }), {
					status: 200,
					headers: { 'content-type': 'application/json' }
				})
			);
		try {
			await saveOrCommitStaged({ owner: 'Lukas', choices: [], commit: true }, 'tok-import');
			expect(fetchSpy).toHaveBeenNthCalledWith(
				1,
				'/api/import/categories',
				expect.objectContaining({
					body: JSON.stringify({ owner: 'Lukas', choices: [], commit: true })
				})
			);

			await saveOrCommitStaged({ owner: 'Lukas', choices: [], commit: true }, 'tok-welcome', {
				deferBackground: true
			});
			expect(fetchSpy).toHaveBeenNthCalledWith(
				2,
				'/api/import/categories',
				expect.objectContaining({
					body: JSON.stringify({
						owner: 'Lukas',
						choices: [],
						commit: true,
						defer_background: true
					})
				})
			);
		} finally {
			vi.restoreAllMocks();
		}
	});
});

describe('CloseAccount dust confirmation flow', () => {
	const closeAccountSource = readFileSync(
		new URL('./CloseAccount.svelte', import.meta.url),
		'utf8'
	);
	const enSource = readFileSync(new URL('../i18n/en.ts', import.meta.url), 'utf8');
	const itSource = readFileSync(new URL('../i18n/it.ts', import.meta.url), 'utf8');

	it('posts close without allow_dust, surfaces dust warning on 409 allow_dust, and retries with allow_dust', async () => {
		const account = makeAccount('Lukas', 'IBKR JPY', 'ibkr');
		const dustMsg =
			"IBKR JPY of Lukas held 1.00 JPY at the end of 2026-09-30: close it on a day it held nothing, or allow dust ('scrooge close --allow-dust').";
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ errors: [dustMsg], allow_dust: true }), {
					status: 409,
					headers: { 'content-type': 'application/json' }
				})
			)
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ owner: 'Lukas', account: 'IBKR JPY', errors: [] }), {
					status: 200,
					headers: { 'content-type': 'application/json' }
				})
			)
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ errors: ['IBKR JPY of Lukas held 50.00 JPY.'] }), {
					status: 409,
					headers: { 'content-type': 'application/json' }
				})
			);

		const first = await closeAccount(account, '2026-09-30', 'tok-close');
		expect(first).toEqual({ status: 'dust', message: dustMsg });
		expect(fetchSpy).toHaveBeenNthCalledWith(
			1,
			'/api/accounts/close',
			expect.objectContaining({
				body: JSON.stringify({ owner: 'Lukas', account: 'IBKR JPY', day: '2026-09-30' })
			})
		);

		const confirmed = await closeAccount(account, '2026-09-30', 'tok-close', true);
		expect(confirmed).toEqual({ status: 'closed' });
		expect(fetchSpy).toHaveBeenNthCalledWith(
			2,
			'/api/accounts/close',
			expect.objectContaining({
				body: JSON.stringify({
					owner: 'Lukas',
					account: 'IBKR JPY',
					day: '2026-09-30',
					allow_dust: true
				})
			})
		);

		const nonDust = await closeAccount(account, '2026-09-30', 'tok-close');
		expect(nonDust).toEqual({ status: 'error', message: 'IBKR JPY of Lukas held 50.00 JPY.' });
	});

	it('maps CloseResult variants into dust warning, error, and closed UI states', () => {
		expect(applyCloseResult({ status: 'dust', message: 'Held 1.00 JPY.' })).toEqual({
			closing: true,
			dustWarning: 'Held 1.00 JPY.',
			problem: null
		});
		expect(applyCloseResult({ status: 'error', message: 'Held 50.00 CHF.' })).toEqual({
			closing: true,
			dustWarning: null,
			problem: 'Held 50.00 CHF.'
		});
		expect(applyCloseResult({ status: 'closed' })).toEqual({
			closing: false,
			dustWarning: null,
			problem: null
		});
	});

	it('wires dust confirmation button, date-edit reset, cancel reset, and EN/IT copy in CloseAccount', () => {
		expect(closeAccountSource).toContain('oninput={clearFeedback}');
		expect(closeAccountSource).toContain('onclick={cancel}');
		expect(closeAccountSource).toContain('onclick={confirmDust}');
		expect(closeAccountSource).toContain('await runClose(true)');
		expect(closeAccountSource).toContain('await onclose(when, allowDust)');
		expect(closeAccountSource).toContain("t(busy ? 'accounts.closing' : 'accounts.closeWithDust')");
		expect(closeAccountSource).toContain('{#if dustWarning}');
		expect(enSource).toContain("'accounts.closeWithDust': 'Close with dust'");
		expect(itSource).toContain("'accounts.closeWithDust': 'Chiudi con saldo residuo'");
	});
});

afterEach(() => {
	vi.restoreAllMocks();
});
