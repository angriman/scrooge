import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { ListedCategory } from '#lib/types.js';
import CategoryRow from './CategoryRow.svelte';

afterEach(() => {
	setLanguage('en');
});

const noop = () => {};

function makeCategory(overrides: Partial<ListedCategory> = {}): ListedCategory {
	return {
		name: 'Salary',
		side: 'income',
		parent: null,
		built_in: true,
		rows: 3,
		...overrides
	};
}

function renderRow(
	category: ListedCategory,
	options: { canMerge?: boolean; unmatched?: string | null; editable?: boolean } = {}
): string {
	return render(CategoryRow, {
		props: {
			category,
			canMerge: options.canMerge ?? true,
			unmatched: options.unmatched ?? null,
			editable: options.editable ?? true,
			onrename: noop,
			onmove: noop,
			onmerge: noop,
			onremove: noop
		}
	}).body;
}

describe('CategoryRow alignment and Built in badge slot', () => {
	it('aligns editable built-in rows in the right-hand actions column with matching desktop height', () => {
		const body = renderRow(makeCategory({ name: 'Salary', built_in: true, rows: 3 }));

		expect(body).toContain('items-center');
		expect(body).toContain('sm:min-h-8');
		expect(body).toContain('sm:w-35');
		expect(body).toContain('sm:justify-end');
		expect(body).toContain('inline-flex');
		expect(body).toContain('leading-none');
		expect(body).toContain('px-2 py-1');
		expect(body).toContain('whitespace-nowrap');
		expect(body).toContain('Built in');
		expect(body).not.toContain('<button');
		expect(body).not.toContain('aria-hidden="true"');

		// Built in sits after the row count inside the right-hand actions slot, not next to the name.
		const nameIdx = body.indexOf('Salary');
		const rowsIdx = body.indexOf('3 rows');
		const badgeIdx = body.indexOf('Built in');
		expect(nameIdx).toBeGreaterThan(-1);
		expect(rowsIdx).toBeGreaterThan(nameIdx);
		expect(badgeIdx).toBeGreaterThan(rowsIdx);
	});

	it('keeps unmatched hint beside the name while Built in stays in the right-hand slot', () => {
		const body = renderRow(makeCategory({ name: 'Fees', side: 'expenses', parent: 'Banking' }), {
			unmatched: 'Fees'
		});

		const nameIdx = body.indexOf('Fees');
		const hintIdx = body.indexOf('for rows no rule matches');
		const rowsIdx = body.indexOf('3 rows');
		const badgeIdx = body.indexOf('Built in');
		expect(hintIdx).toBeGreaterThan(nameIdx);
		expect(rowsIdx).toBeGreaterThan(hintIdx);
		expect(badgeIdx).toBeGreaterThan(rowsIdx);
	});

	it('renders the 4-column button grid and matching desktop height for editable custom categories', () => {
		const body = renderRow(
			makeCategory({
				name: 'Groceries',
				side: 'expenses',
				parent: 'Food',
				built_in: false,
				rows: 0
			})
		);

		expect(body).toContain('sm:min-h-8');
		expect(body).toContain('sm:grid-cols-[repeat(4,2rem)]');
		expect(body).toContain('<button');
		expect(body).not.toContain('Built in');
	});

	it('keeps a desktop-only aria-hidden spacer for editable non-built-in rows without actions', () => {
		const body = renderRow(
			makeCategory({ name: 'Other income', side: 'income', built_in: false, rows: 2 }),
			{ unmatched: 'Other income' }
		);

		expect(body).toContain('hidden sm:inline-flex');
		expect(body).toContain('sm:w-35');
		expect(body).toContain('sm:min-h-8');
		expect(body).toContain('aria-hidden="true"');
		expect(body).not.toContain('Built in');
		expect(body).not.toContain('<button');
	});

	it('places Built in beside row counts in read-only mode without reserving an empty actions column', () => {
		const builtInBody = renderRow(makeCategory({ name: 'Dividends', built_in: true, rows: 7 }), {
			editable: false
		});
		expect(builtInBody).toContain('sm:min-h-8');
		expect(builtInBody).toContain('Built in');
		expect(builtInBody.indexOf('Built in')).toBeGreaterThan(builtInBody.indexOf('7 rows'));
		expect(builtInBody).not.toContain('sm:w-35');
		expect(builtInBody).not.toContain('<button');

		const customBody = renderRow(
			makeCategory({ name: 'Cashback', side: 'income', built_in: false, rows: 1 }),
			{ editable: false }
		);
		expect(customBody).toContain('sm:min-h-8');
		expect(customBody).toContain('1 row');
		expect(customBody).not.toContain('Built in');
		expect(customBody).not.toContain('sm:w-35');
		expect(customBody).not.toContain('mr-1');
		expect(customBody).not.toContain('aria-hidden="true"');
		expect(customBody).not.toContain('<button');
	});

	it('localizes the Built in badge and row counts in Italian', () => {
		setLanguage('it');
		const body = renderRow(
			makeCategory({ name: 'Investments', side: 'income', built_in: true, rows: 14 }),
			{ unmatched: 'Investments' }
		);

		expect(body).toContain('Di sistema');
		expect(body).toContain('14 movimenti');
		expect(body).toContain('per movimenti senza regola');
		expect(body.indexOf('Di sistema')).toBeGreaterThan(body.indexOf('14 movimenti'));
	});
});
