import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { setLanguage, t } from './i18n/index.svelte.js';
import { isCurrentNavPath, NAV_PAGES, PRESERVED_NAV_PARAMS, preservedNavQuery } from './nav.js';

const layoutSource = readFileSync(new URL('../routes/+layout.svelte', import.meta.url), 'utf8');

function urlOf(href: string): URL {
	return new URL(`http://x${href}`);
}

describe('header navigation', () => {
	it('lists the five main pages in the expected order with localized labels', () => {
		expect(NAV_PAGES.map((item) => item.key)).toEqual([
			'overview',
			'investments',
			'cashflow',
			'transactions',
			'accounts'
		]);
		expect(NAV_PAGES.map((item) => item.path)).toEqual([
			'/',
			'/investments',
			'/cashflow',
			'/transactions',
			'/accounts'
		]);

		setLanguage('en');
		expect(NAV_PAGES.map((item) => t(item.labelKey))).toEqual([
			'Home',
			'Investments',
			'Cash flow',
			'Transactions',
			'Accounts'
		]);

		setLanguage('it');
		expect(NAV_PAGES.map((item) => t(item.labelKey))).toEqual([
			'Home',
			'Investimenti',
			'Flussi di cassa',
			'Movimenti',
			'Conti'
		]);

		setLanguage('en');
	});

	it('preserves only non-empty owner, currency, and range query parameters', () => {
		expect(PRESERVED_NAV_PARAMS).toEqual(['owner', 'currency', 'range']);
		expect(
			preservedNavQuery(
				urlOf(
					'/app/transactions?owner=Lukas&currency=CHF&range=1y&view=categories&detail=foo&table=1&by=month&from=2025-01-01&to=2025-12-31&category=Food&merchant=Coop&account=Main'
				)
			)
		).toBe('?owner=Lukas&currency=CHF&range=1y');
		expect(preservedNavQuery(urlOf('/app?owner=&currency=EUR&range=&view=performance'))).toBe(
			'?currency=EUR'
		);
		expect(preservedNavQuery(urlOf('/app/accounts?view=checks&table=1'))).toBe('');
		expect(preservedNavQuery(urlOf('/app'))).toBe('');
	});

	it('matches active route paths with or without trailing slashes', () => {
		expect(isCurrentNavPath('/app', '/app')).toBe(true);
		expect(isCurrentNavPath('/app/', '/app')).toBe(true);
		expect(isCurrentNavPath('/app', '/app/')).toBe(true);
		expect(isCurrentNavPath('/app/investments', '/app/investments')).toBe(true);
		expect(isCurrentNavPath('/app/investments/', '/app/investments')).toBe(true);
		expect(isCurrentNavPath('/app/cashflow', '/app/cashflow/')).toBe(true);
		expect(isCurrentNavPath('/app/transactions', '/app/transactions')).toBe(true);
		expect(isCurrentNavPath('/app/accounts/', '/app/accounts')).toBe(true);

		expect(isCurrentNavPath('/app/accounts', '/app')).toBe(false);
		expect(isCurrentNavPath('/app/settings', '/app')).toBe(false);
		expect(isCurrentNavPath('/app/investments/details', '/app/investments')).toBe(false);
		expect(isCurrentNavPath('/app/cashflow', '/app/investments')).toBe(false);
	});

	it('keeps global top bar free of redundant coverage text and wires mobile bottom nav + translate="no"', () => {
		expect(layoutSource).not.toContain('nav.completeUpTo');
		expect(layoutSource).not.toContain('nav.statementsUpTo');
		expect(layoutSource).toContain('translate="no"');
		expect(layoutSource).toContain('item.mobileLabel');
		expect(layoutSource).toContain('showOwnerPicker');
		expect(layoutSource).toContain('!onSettings');
		setLanguage('it');
		expect(NAV_PAGES.map((item) => t(item.mobileLabelKey))).toEqual([
			'Home',
			'Investimenti',
			'Flussi',
			'Movimenti',
			'Conti'
		]);
		setLanguage('en');
	});

	it('marks /import active with aria-current, prevents mobile top-bar overflow, and guards transitions for reduced motion', () => {
		expect(layoutSource).toContain("const importNav = $derived(ours('/import'));");
		expect(layoutSource).toContain("aria-current={importNav.current ? 'page' : undefined}");
		expect(layoutSource).toContain('bg-brand-soft text-brand ring-1 ring-brand/40 ring-inset');
		expect(layoutSource).toContain('class="h-11 max-w-[min(7rem,100%)] px-2.5 text-small"');
		expect(layoutSource).toContain('class="min-w-0 md:hidden"');
		// Both Currency and Language selectors stay hidden on < sm to avoid 390px mobile overflow.
		const hiddenSelectors = layoutSource.match(/class="hidden shrink-0 sm:inline-flex"/g) ?? [];
		expect(hiddenSelectors).toHaveLength(2);
		// Every transition-colors class in the layout pairs with motion-reduce:transition-none.
		const transitions = layoutSource.match(/transition-colors/g) ?? [];
		const reduced = layoutSource.match(/motion-reduce:transition-none/g) ?? [];
		expect(transitions.length).toBeGreaterThanOrEqual(6);
		expect(reduced).toHaveLength(transitions.length);
	});

	it('gates owner picker on session.people.length > 1 and preserves ?owner= on EmptyState import CTAs across all five routes', () => {
		expect(layoutSource).toContain(
			'const showOwnerPicker = $derived(data.session.people.length > 1 && !onSettings);'
		);
		const routeFiles = [
			'../routes/+page.svelte',
			'../routes/investments/+page.svelte',
			'../routes/cashflow/+page.svelte',
			'../routes/transactions/+page.svelte',
			'../routes/accounts/+page.svelte'
		];
		for (const relPath of routeFiles) {
			const src = readFileSync(new URL(relPath, import.meta.url), 'utf8');
			expect(src, relPath).toContain(
				"owner ? `${resolve('/import')}?owner=${encodeURIComponent(owner)}` : undefined"
			);
			expect(src, relPath).toContain('{importHref}');
		}
	});
});
