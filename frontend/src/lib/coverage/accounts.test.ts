import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { StatementsAccount } from '#lib/types.js';
import {
	accountKey,
	accountParam,
	allClosedSummary,
	balancePlot,
	findAccount,
	findParentKey,
	flattenAccounts,
	nearestBalancePoint,
	timelineTicks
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

describe('balancePlot and nearestBalancePoint', () => {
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
		expect(nearestBalancePoint(plot!.points, 195)).toBe(1);
		expect(nearestBalancePoint(plot!.points, 0)).toBe(0);
		expect(nearestBalancePoint(plot!.points, 500)).toBe(2);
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

	it('centers flat series vertically and handles empty nearest lookup', () => {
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
		expect(nearestBalancePoint([], 50)).toBe(-1);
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

	it('uses standardRangeOptions and resolveRange so year deep links work without year pills', () => {
		expect(coverageSource).toContain('standardRangeOptions(earliest, today)');
		expect(coverageSource).toContain("resolveRange(askedRange, ranges, '1y', earliest, today)");
		expect(coverageSource).toContain(
			"ranges.some((option) => option.value === range) ? range : ''"
		);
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

	it('enforces 44px mobile touch targets in CloseAccount and AccountDetails', () => {
		expect(closeAccountSource).toContain('min-h-11 cursor-pointer items-center');
		expect(closeAccountSource).toContain('sm:min-h-0');
		expect(accountDetailsSource).toContain(
			'-my-1.5 inline-flex min-h-11 min-w-11 items-center text-brand hover:text-brand-hover sm:my-0 sm:min-h-0 sm:min-w-0'
		);
	});

	it('normalizes Checks spacing, single-person parity, closed metadata, and all-closed lead copy', () => {
		expect(accountsPageSource).toContain('<div class="mt-6">');
		expect(accountsPageSource).not.toContain('<div class="mt-10">');
		expect(accountsPageSource).toContain('single={single || owner !== null}');
		expect(accountsPageSource).toContain("t('accounts.closedOnMeta'");
		expect(accountsPageSource).toContain('allClosedSummary(opened.length, closed.length)');
	});
});
