import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { detailNavigation, type Address } from '#lib/view.js';
import {
	drillIntoMerchant,
	EMPTY_DRILL,
	formatDetail,
	parseDetail,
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
});

describe('ContextPanel category-to-merchant drill state', () => {
	it('retains origin category through async navigation and clears on back, close, or external open', () => {
		const pending = drillIntoMerchant(
			'category:Salary',
			'Salary',
			'ACME SWITZERLAND GMBH',
			'income'
		);
		expect(pending).toEqual({
			origin: { raw: 'category:Salary', name: 'Salary', side: 'income' },
			merchantRaw: 'merchant:ACME SWITZERLAND GMBH',
			entered: false
		});

		// Before goto resolves, raw is still the category: keep pending drill state.
		expect(syncDrillState(pending, 'category:Salary', 'income')).toBe(pending);

		// Once goto resolves to the drilled merchant, mark entered and retain origin.
		const active = syncDrillState(pending, 'merchant:ACME SWITZERLAND GMBH', 'income');
		expect(active).toEqual({ ...pending, entered: true });
		expect(syncDrillState(active, 'merchant:ACME SWITZERLAND GMBH', null)).toBe(active);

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

	it('uses SidePanel meta separator, secondary Alpine button fill, a11y busy state, and reduced motion', () => {
		const source = readFileSync(resolve(here, 'ContextPanel.svelte'), 'utf8');
		expect(source).toContain('{#snippet meta()}');
		expect(source).toContain('<span aria-hidden="true">·</span>');
		expect(source).toContain('bg-sunken');
		expect(source).toContain('hover:bg-raised');
		expect(source).toContain('min-h-11');
		expect(source).toContain('aria-busy="true"');
		expect(source).toContain('aria-busy={detailLoading || undefined}');
		expect(source).toContain('motion-reduce:transition-none');
		expect(source).toContain("t('transactions.backToCategory'");
	});
});
