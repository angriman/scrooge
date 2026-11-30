import { describe, expect, it } from 'vitest';
import {
	detailNavigation,
	detailOf,
	isTableOpen,
	oneOf,
	pick,
	tableNavigation,
	withQuery,
	type Address
} from './view.js';

function at(href: string): Address {
	const url = new URL(`http://x${href}`);
	return { pathname: url.pathname, search: url.search, searchParams: url.searchParams };
}

describe('the address of a page', () => {
	it('adds, replaces and removes query fields, and drops ? when none remain', () => {
		expect(withQuery(at('/app/cashflow?owner=Anna&by=month'), { by: null, from: '2025' })).toBe(
			'/app/cashflow?owner=Anna&from=2025'
		);
		expect(withQuery(at('/app/cashflow?by=year'), { by: null })).toBe('/app/cashflow');
	});

	it('picks only the non-empty query fields an API asks for', () => {
		const picked = pick(at('/app/transactions?owner=Lukas&text=&kind=expense&extra=1'), [
			'owner',
			'text',
			'kind',
			'missing'
		]);
		expect(picked.toString()).toBe('owner=Lukas&kind=expense');
	});

	it('chooses an allowed query value or falls back', () => {
		expect(oneOf(at('/app?by=quarter'), 'by', ['month', 'quarter', 'year'], 'month')).toBe(
			'quarter'
		);
		expect(oneOf(at('/app?by=decade'), 'by', ['month', 'quarter', 'year'], 'month')).toBe('month');
		expect(oneOf(at('/app'), 'by', ['month', 'quarter', 'year'], 'month')).toBe('month');
	});

	it('reads an open detail param and treats missing or empty values as closed', () => {
		expect(detailOf(at('/app/investments?view=holdings&holding=ACME'), 'holding')).toBe('ACME');
		expect(detailOf(at('/app/investments?view=holdings&holding='), 'holding')).toBeNull();
		expect(detailOf(at('/app/investments?view=holdings'), 'holding')).toBeNull();
	});

	it('pushes when opening or closing a detail, replaces when switching, and skips no-ops', () => {
		const closed = at('/app/investments?view=holdings&owner=Anna&currency=CHF');
		expect(detailNavigation(closed, 'holding', null)).toBeNull();
		expect(detailNavigation(closed, 'holding', '')).toBeNull();
		expect(detailNavigation(closed, 'holding', 'ACME')).toEqual({
			href: '/app/investments?view=holdings&owner=Anna&currency=CHF&holding=ACME',
			replace: false
		});

		const open = at('/app/investments?view=holdings&owner=Anna&holding=ACME');
		expect(detailNavigation(open, 'holding', 'ACME')).toBeNull();
		expect(detailNavigation(open, 'holding', 'WIDG')).toEqual({
			href: '/app/investments?view=holdings&owner=Anna&holding=WIDG',
			replace: true
		});
		expect(detailNavigation(open, 'holding', null)).toEqual({
			href: '/app/investments?view=holdings&owner=Anna',
			replace: false
		});
		expect(detailNavigation(open, 'holding', '')).toEqual({
			href: '/app/investments?view=holdings&owner=Anna',
			replace: false
		});
	});

	it('opens, closes, and preserves params for the secondary table dialog including legacy ?view=table', () => {
		expect(isTableOpen(at('/app'))).toBe(false);
		expect(isTableOpen(at('/app?view=performance'))).toBe(false);
		expect(isTableOpen(at('/app?table=1'))).toBe(true);
		expect(isTableOpen(at('/app?view=table'))).toBe(true);
		expect(isTableOpen(at('/app/cashflow?view=table&by=quarter'))).toBe(true);

		// Closed -> open sets ?table=1 and preserves existing params (including ?view=performance).
		expect(tableNavigation(at('/app?range=3m&owner=Anna'), false)).toBeNull();
		expect(tableNavigation(at('/app?view=performance&range=3m&owner=Anna'), true)).toEqual({
			href: '/app?view=performance&range=3m&owner=Anna&table=1',
			replace: false
		});

		// Already open -> open is a no-op.
		expect(tableNavigation(at('/app?table=1'), true)).toBeNull();
		expect(tableNavigation(at('/app?view=table'), true)).toBeNull();

		// Closing ?table=1 removes table while preserving view=performance and other params.
		expect(tableNavigation(at('/app?view=performance&range=3m&table=1'), false)).toEqual({
			href: '/app?view=performance&range=3m',
			replace: false
		});

		// Closing legacy ?view=table clears view=table (and table if present) while keeping other params.
		expect(
			tableNavigation(at('/app/cashflow?owner=Anna&by=quarter&from=2025-01-01&view=table'), false)
		).toEqual({
			href: '/app/cashflow?owner=Anna&by=quarter&from=2025-01-01',
			replace: false
		});
		expect(tableNavigation(at('/app?view=table&table=1'), false)).toEqual({
			href: '/app',
			replace: false
		});
	});
});
