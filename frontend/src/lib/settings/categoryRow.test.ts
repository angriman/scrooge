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
	options: { unmatched?: string | null; editable?: boolean } = {}
): string {
	return render(CategoryRow, {
		props: {
			category,
			unmatched: options.unmatched ?? null,
			editable: options.editable ?? true,
			onedit: noop
		}
	}).body;
}

describe('CategoryRow alignment, single Edit action, and Built in badge slot', () => {
	it('aligns editable built-in rows in the right-hand actions column with matching desktop height', () => {
		const body = renderRow(makeCategory({ name: 'Salary', built_in: true, rows: 3 }));

		expect(body).toContain('items-center');
		expect(body).toContain('sm:min-h-8');
		expect(body).toContain('sm:w-20');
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

	it('renders a single 44px mobile / 32px desktop Edit button for editable custom categories', () => {
		const body = renderRow(
			makeCategory({
				name: 'Groceries',
				side: 'expenses',
				parent: 'Food',
				built_in: false,
				rows: 0
			})
		);

		expect(body.match(/<button\b/g)?.length).toBe(1);
		expect(body).toContain('aria-label="Edit Groceries"');
		expect(body).toContain('size-11 shrink-0 sm:size-8');
		expect(body).toContain('sm:w-20');
		expect(body).toContain('sm:min-h-8');
		expect(body).not.toContain('grid-cols-[repeat(4');
		expect(body).not.toContain('Built in');
	});

	it('still renders the single Edit button for editable custom unmatched categories', () => {
		const body = renderRow(
			makeCategory({ name: 'Other income', side: 'income', built_in: false, rows: 2 }),
			{ unmatched: 'Other income' }
		);

		expect(body.match(/<button\b/g)?.length).toBe(1);
		expect(body).toContain('aria-label="Edit Other income"');
		expect(body).toContain('for rows no rule matches');
		expect(body).toContain('sm:w-20');
		expect(body).not.toContain('Built in');
	});

	it('places Built in beside row counts in read-only mode without reserving an empty actions column', () => {
		const builtInBody = renderRow(makeCategory({ name: 'Dividends', built_in: true, rows: 7 }), {
			editable: false
		});
		expect(builtInBody).toContain('sm:min-h-8');
		expect(builtInBody).toContain('Built in');
		expect(builtInBody.indexOf('Built in')).toBeGreaterThan(builtInBody.indexOf('7 rows'));
		expect(builtInBody).not.toContain('sm:w-20');
		expect(builtInBody).not.toContain('<button');

		const customBody = renderRow(
			makeCategory({ name: 'Cashback', side: 'income', built_in: false, rows: 1 }),
			{ editable: false }
		);
		expect(customBody).toContain('sm:min-h-8');
		expect(customBody).toContain('1 row');
		expect(customBody).not.toContain('Built in');
		expect(customBody).not.toContain('sm:w-20');
		expect(customBody).not.toContain('mr-1');
		expect(customBody).not.toContain('<button');
	});

	it('localizes the Built in badge, Edit button, and row counts in Italian', () => {
		setLanguage('it');
		const builtIn = renderRow(
			makeCategory({ name: 'Investments', side: 'income', built_in: true, rows: 14 }),
			{ unmatched: 'Investments' }
		);

		expect(builtIn).toContain('Di sistema');
		expect(builtIn).toContain('14 movimenti');
		expect(builtIn).toContain('per movimenti senza regola');
		expect(builtIn.indexOf('Di sistema')).toBeGreaterThan(builtIn.indexOf('14 movimenti'));

		const custom = renderRow(
			makeCategory({
				name: 'Spesa',
				side: 'expenses',
				parent: 'Alimentari',
				built_in: false,
				rows: 4
			})
		);
		expect(custom).toContain('aria-label="Modifica Spesa"');
		expect(custom).toContain('title="Modifica"');
	});
});
