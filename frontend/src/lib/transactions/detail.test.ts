import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { detailNavigation, type Address } from '#lib/view.js';
import {
	contextDirectionParam,
	drillDown,
	EMPTY_DRILL,
	formatDetail,
	parseDetail,
	popDrill,
	syncDrillState
} from './detail.js';

const here = dirname(fileURLToPath(import.meta.url));

function at(href: string): Address {
	const url = new URL(`http://x${href}`);
	return { pathname: url.pathname, search: url.search, searchParams: url.searchParams };
}

describe('transactions detail parameter', () => {
	it('round-trips categories and merchants, including spaces and colons', () => {
		const category = formatDetail('category', 'Doctor/Pharmacy');
		expect(category).toBe('category:Doctor/Pharmacy');
		expect(parseDetail(category)).toEqual({ kind: 'category', name: 'Doctor/Pharmacy' });

		const merchant = formatDetail('merchant', 'Cafe: Zurich Central');
		expect(merchant).toBe('merchant:Cafe: Zurich Central');
		expect(parseDetail(merchant)).toEqual({ kind: 'merchant', name: 'Cafe: Zurich Central' });
	});

	it('rejects null, empty, unknown kinds, or blank names', () => {
		expect(parseDetail(null)).toBeNull();
		expect(parseDetail('')).toBeNull();
		expect(parseDetail('Food')).toBeNull();
		expect(parseDetail(':Food')).toBeNull();
		expect(parseDetail('category:')).toBeNull();
		expect(parseDetail('category:   ')).toBeNull();
		expect(parseDetail('account:Migros')).toBeNull();
	});

	it('pushes on open/close and replaces history when switching between details', () => {
		const closed = at('/app/cashflow?range=1y');
		expect(detailNavigation(closed, 'detail', formatDetail('category', 'Food'))).toEqual({
			href: '/app/cashflow?range=1y&detail=category%3AFood',
			replace: false
		});

		const open = at('/app/cashflow?range=1y&detail=category%3AFood');
		expect(detailNavigation(open, 'detail', formatDetail('merchant', 'Coop Bern'))).toEqual({
			href: '/app/cashflow?range=1y&detail=merchant%3ACoop+Bern',
			replace: true
		});
		expect(detailNavigation(open, 'detail', null)).toEqual({
			href: '/app/cashflow?range=1y',
			replace: false
		});
	});

	it('derives direction query param for dual-side contexts and earned merchants only', () => {
		expect(contextDirectionParam('category', null)).toBeUndefined();
		expect(contextDirectionParam('merchant', undefined)).toBeUndefined();
		expect(contextDirectionParam('category', { dual_side: true, earned: true })).toBe('in');
		expect(contextDirectionParam('category', { dual_side: true, earned: false })).toBe('out');
		expect(contextDirectionParam('merchant', { dual_side: true, earned: true })).toBe('in');
		expect(contextDirectionParam('merchant', { dual_side: true, earned: false })).toBe('out');
		expect(contextDirectionParam('merchant', { dual_side: false, earned: true })).toBe('in');
		expect(contextDirectionParam('merchant', { dual_side: false, earned: false })).toBeUndefined();
		expect(contextDirectionParam('category', { dual_side: false, earned: true })).toBeUndefined();
		expect(contextDirectionParam('category', { dual_side: false, earned: false })).toBeUndefined();
	});
});

describe('ContextPanel multi-level drill stack', () => {
	it('retains Parent -> Leaf -> Merchant breadcrumbs across async navigation and pops cleanly', () => {
		const toLeaf = drillDown(
			EMPTY_DRILL,
			{ raw: 'category:Home', name: 'Home', side: 'expenses' },
			'category',
			'Rent',
			'expenses'
		);
		expect(toLeaf).toEqual({
			trail: [{ raw: 'category:Home', name: 'Home', side: 'expenses' }],
			fromRaw: 'category:Home',
			targetRaw: 'category:Rent',
			targetSide: 'expenses',
			entered: false
		});

		// Before goto resolves, raw is still the parent: keep pending drill state.
		expect(syncDrillState(toLeaf, 'category:Home', 'expenses')).toBe(toLeaf);

		// Once goto resolves to the leaf, mark entered and retain Home in the trail.
		const atLeaf = syncDrillState(toLeaf, 'category:Rent', 'expenses');
		expect(atLeaf).toEqual({ ...toLeaf, fromRaw: null, entered: true });
		expect(syncDrillState(atLeaf, 'category:Rent', null)).toBe(atLeaf);

		// Drill deeper from leaf Rent into top payee Landlord.
		const toMerchant = drillDown(
			atLeaf,
			{ raw: 'category:Rent', name: 'Rent', side: 'expenses' },
			'merchant',
			'Landlord AG',
			'expenses'
		);
		expect(syncDrillState(toMerchant, 'category:Rent', 'expenses')).toBe(toMerchant);
		const atMerchant = syncDrillState(toMerchant, 'merchant:Landlord AG', 'expenses');
		expect(atMerchant.trail).toEqual([
			{ raw: 'category:Home', name: 'Home', side: 'expenses' },
			{ raw: 'category:Rent', name: 'Rent', side: 'expenses' }
		]);
		expect(atMerchant.entered).toBe(true);

		// Pop one level from Landlord AG back to Rent: keeps Home across async goto.
		const backToLeaf = popDrill(atMerchant, 'merchant:Landlord AG');
		expect(backToLeaf.origin).toEqual({ raw: 'category:Rent', name: 'Rent', side: 'expenses' });
		expect(syncDrillState(backToLeaf.next, 'merchant:Landlord AG', 'expenses')).toBe(
			backToLeaf.next
		);
		const settledLeaf = syncDrillState(backToLeaf.next, 'category:Rent', 'expenses');
		expect(settledLeaf.trail).toEqual([{ raw: 'category:Home', name: 'Home', side: 'expenses' }]);
		expect(settledLeaf.entered).toBe(true);

		// Pop final level from Rent back to Home: clears the trail.
		const backToHome = popDrill(settledLeaf, 'category:Rent');
		expect(backToHome).toEqual({
			origin: { raw: 'category:Home', name: 'Home', side: 'expenses' },
			next: EMPTY_DRILL
		});
		expect(popDrill(EMPTY_DRILL, 'category:Home')).toEqual({ origin: null, next: EMPTY_DRILL });
	});

	it('clears drill state on side mismatch, external open, or close', () => {
		const pending = drillDown(
			EMPTY_DRILL,
			{ raw: 'category:Salary', name: 'Salary', side: 'income' },
			'merchant',
			'ACME SWITZERLAND GMBH',
			'income'
		);
		const active = syncDrillState(pending, 'merchant:ACME SWITZERLAND GMBH', 'income');
		expect(active.entered).toBe(true);

		// Switching side on the same merchant (e.g. clicking a spending row externally) clears origin.
		expect(syncDrillState(active, 'merchant:ACME SWITZERLAND GMBH', 'expenses')).toEqual(
			EMPTY_DRILL
		);

		// External navigation to another category, merchant, or even the original category clears origin.
		expect(syncDrillState(active, 'category:Food', 'expenses')).toEqual(EMPTY_DRILL);
		expect(syncDrillState(active, 'merchant:Coop Bern', 'expenses')).toEqual(EMPTY_DRILL);
		expect(syncDrillState(active, 'category:Salary', 'income')).toEqual(EMPTY_DRILL);

		// Closing the panel clears origin.
		expect(syncDrillState(active, null, null)).toEqual(EMPTY_DRILL);
	});

	it('wires range props, focus-preserving sort key, leaf drill-down, a11y busy state, and reduced motion', () => {
		const source = readFileSync(resolve(here, 'ContextPanel.svelte'), 'utf8');
		expect(source).toContain('{#snippet meta()}');
		expect(source).toContain('<span aria-hidden="true">·</span>');
		expect(source).toContain('from = null');
		expect(source).toContain('to = null');
		expect(source).toContain('rangeLabel = null');
		expect(source).toContain("params.set('from', currentFrom)");
		expect(source).toContain("params.set('to', currentTo)");
		expect(source).toContain("params.set('sort', currentSort)");
		// Subject key excludes sort so toggling Largest | Latest never steals focus or resets scroll.
		expect(source).toContain(
			"const fetchKey = $derived(\n\t\traw ? [raw, effectiveSide ?? '', from ?? '', to ?? ''].join('|') : null\n\t);"
		);
		expect(source).toContain('subject={fetchKey}');
		expect(source).toContain('oncategory={oncategory ? handleCategory : undefined}');
		expect(source).toContain('bg-sunken');
		expect(source).toContain('hover:bg-raised');
		expect(source).toContain('min-h-11');
		expect(source).toContain('aria-busy="true"');
		expect(source).toContain('aria-busy={detailLoading || undefined}');
		expect(source).toContain('motion-reduce:transition-none');
		expect(source).toContain("t('transactions.backToCategory'");
	});
});
