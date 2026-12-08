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
	options: {
		unmatched?: string | null;
		editable?: boolean;
		first?: boolean;
		last?: boolean;
		moving?: boolean;
	} = {}
): string {
	return render(CategoryRow, {
		props: {
			category,
			unmatched: options.unmatched ?? null,
			editable: options.editable ?? true,
			first: options.first ?? false,
			last: options.last ?? false,
			moving: options.moving ?? false,
			onmove: noop,
			onedit: noop
		}
	}).body;
}

describe('CategoryRow alignment, reorder and Edit actions, and Built in badge slot', () => {
	it('aligns editable built-in rows in the right-hand actions column with matching desktop height', () => {
		const body = renderRow(makeCategory({ name: 'Salary', built_in: true, rows: 3 }));

		expect(body).toContain('items-center');
		expect(body).toContain('sm:min-h-8');
		expect(body).toContain('sm:w-28');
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

	it('renders Move up, Move down, and Edit buttons with 44px mobile targets and desktop hover reveal', () => {
		const body = renderRow(
			makeCategory({
				name: 'Groceries',
				side: 'expenses',
				parent: 'Food',
				built_in: false,
				rows: 0
			}),
			{ first: true, last: false }
		);

		expect(body.match(/<button\b/g)?.length).toBe(3);
		expect(body).toContain('data-category-key="expenses|Groceries"');
		expect(body).toContain('data-move="up"');
		expect(body).toContain('data-move="down"');
		expect(body).toContain('aria-label="Move Groceries up"');
		expect(body).toContain('aria-label="Move Groceries down"');
		expect(body).toContain('aria-label="Edit Groceries"');
		expect(body).toContain('title="Move up"');
		expect(body).toContain('title="Move down"');
		expect(body).toContain('size-11 shrink-0 sm:size-8');
		expect(body).toContain('sm:w-28');
		expect(body).toContain('sm:min-h-8');
		expect(body).toContain('flex-col');
		expect(body).toContain('sm:flex-row');
		expect(body).toContain('break-words');
		expect(body).toContain('enabled:md:opacity-65');
		expect(body).toContain('enabled:md:group-hover:opacity-100');
		expect(body).toContain('disabled:md:opacity-25');
		expect(body).not.toContain('grid-cols-[repeat(4');
		expect(body).not.toContain('Built in');

		// First button is disabled while Move down stays enabled; `moving` uses aria-busy only.
		const hasDisabledAttr = (tag: string | undefined) => /\sdisabled(?:=""|\s|>)/.test(tag ?? '');
		const buttons = body.match(/<button\b[^>]*>/g) ?? [];
		expect(hasDisabledAttr(buttons[0])).toBe(true);
		expect(hasDisabledAttr(buttons[1])).toBe(false);
		expect(hasDisabledAttr(buttons[2])).toBe(false);

		const busyBody = renderRow(
			makeCategory({ name: 'Utilities', side: 'expenses', parent: 'Home', built_in: false }),
			{ first: false, last: true, moving: true }
		);
		const busyButtons = busyBody.match(/<button\b[^>]*>/g) ?? [];
		expect(busyButtons[0]).toContain('aria-busy="true"');
		expect(hasDisabledAttr(busyButtons[0])).toBe(false);
		expect(hasDisabledAttr(busyButtons[1])).toBe(true);
		expect(busyButtons[2]).toContain('aria-busy="true"');
		expect(hasDisabledAttr(busyButtons[2])).toBe(false);
	});

	it('still renders reorder and Edit buttons for editable custom unmatched categories', () => {
		const body = renderRow(
			makeCategory({ name: 'Other income', side: 'income', built_in: false, rows: 2 }),
			{ unmatched: 'Other income', first: true, last: true }
		);

		expect(body.match(/<button\b/g)?.length).toBe(3);
		expect(body).toContain('aria-label="Edit Other income"');
		expect(body).toContain('for rows no rule matches');
		expect(body).toContain('sm:w-28');
		expect(body).not.toContain('Built in');
	});

	it('places Built in beside row counts in read-only mode without reserving an empty actions column', () => {
		const builtInBody = renderRow(makeCategory({ name: 'Dividends', built_in: true, rows: 7 }), {
			editable: false
		});
		expect(builtInBody).toContain('sm:min-h-8');
		expect(builtInBody).toContain('Built in');
		expect(builtInBody.indexOf('Built in')).toBeGreaterThan(builtInBody.indexOf('7 rows'));
		expect(builtInBody).not.toContain('sm:w-28');
		expect(builtInBody).not.toContain('<button');

		const customBody = renderRow(
			makeCategory({ name: 'Cashback', side: 'income', built_in: false, rows: 1 }),
			{ editable: false }
		);
		expect(customBody).toContain('sm:min-h-8');
		expect(customBody).toContain('1 row');
		expect(customBody).not.toContain('Built in');
		expect(customBody).not.toContain('sm:w-28');
		expect(customBody).not.toContain('ml-auto');
		expect(customBody).not.toContain('mr-1');
		expect(customBody).not.toContain('<button');
	});

	it('localizes the Built in badge, move and Edit buttons, and row counts in Italian', () => {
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
		expect(custom).toContain('aria-label="Sposta Spesa in su"');
		expect(custom).toContain('aria-label="Sposta Spesa in giù"');
		expect(custom).toContain('title="Sposta in su"');
		expect(custom).toContain('title="Sposta in giù"');
		expect(custom).toContain('aria-label="Modifica Spesa"');
		expect(custom).toContain('title="Modifica"');
	});
});
