import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Headed } from '#lib/types.js';
import CategoryPicker from './CategoryPicker.svelte';
import {
	buildPickerTree,
	createCategory,
	findSelectionGroupId,
	hasExactMatch,
	inferSide,
	isUncategorizedName,
	mergeExpenseGroups,
	mergeLeaves,
	pickInitialGroupId,
	searchPickerTree,
	type AddedCategory,
	type CategorySender
} from './categoryPicker.js';

afterEach(() => {
	setLanguage('en');
});

const sampleLeaves: Headed[] = [
	{ heading: 'Home', side: 'expenses', names: ['Rent', 'Utilities'] },
	{ heading: 'Food', side: 'expenses', names: ['Groceries'] },
	{ heading: 'Transport', side: 'expenses', names: ['Trains', 'Local transport'] },
	{ heading: 'Banking', side: 'expenses', names: ['Fees', 'Withholding tax'] },
	{ heading: 'Uncategorized', side: 'expenses', names: ['Uncategorized'] },
	{ heading: 'Income', side: 'income', names: ['Salary', 'Dividends', 'Fees', 'Uncategorized'] },
	{ heading: 'Transfer', side: 'transfer', names: ['Own transfer', 'Withdrawals'] }
];

const enSideLabels = { income: 'Income', transfer: 'Between accounts' };
const itSideLabels = { income: 'Entrate', transfer: 'Tra conti' };

describe('categoryPicker pure helpers', () => {
	it('infers taxonomy side from explicit side or fallback heading names', () => {
		expect(inferSide({ heading: 'Food', side: 'expenses', names: ['Groceries'] })).toBe('expenses');
		expect(inferSide({ heading: 'Income', names: ['Salary'] })).toBe('income');
		expect(inferSide({ heading: 'Entrate', names: ['Stipendio'] })).toBe('income');
		expect(inferSide({ heading: 'Transfer', names: ['Own transfer'] })).toBe('transfer');
		expect(inferSide({ heading: 'Transfers', names: ['Own transfer'] })).toBe('transfer');
		expect(inferSide({ heading: 'Tra conti', names: ['Giroconto'] })).toBe('transfer');
		expect(inferSide({ heading: 'Casa', names: ['Affitto'] })).toBe('expenses');
	});

	it('detects empty and localized uncategorized labels', () => {
		expect(isUncategorizedName('')).toBe(true);
		expect(isUncategorizedName('   ')).toBe(true);
		expect(isUncategorizedName('Uncategorized')).toBe(true);
		expect(isUncategorizedName('Non classificato')).toBe(true);
		expect(isUncategorizedName('Groceries')).toBe(false);
	});

	it('builds a tree with localized Income and Transfer labels while preserving expense headings', () => {
		const itLeaves: Headed[] = [
			{ heading: 'Casa', side: 'expenses', names: ['Affitto', 'Utenze'] },
			{ heading: 'Income', side: 'income', names: ['Stipendio'] },
			{ heading: 'Transfer', side: 'transfer', names: ['Giroconto'] }
		];
		const tree = buildPickerTree(itLeaves, itSideLabels);
		expect(tree.expenseGroups.map((g) => g.label)).toEqual(['Casa']);
		expect(tree.incomeGroup?.label).toBe('Entrate');
		expect(tree.transferGroup?.label).toBe('Tra conti');
		expect(tree.allGroups.map((g) => g.id)).toEqual(['expenses:Casa', 'income', 'transfer']);
	});

	it('picks smart initial group for existing, dual-side, and uncategorized transactions', () => {
		const tree = buildPickerTree(sampleLeaves, enSideLabels);

		// Existing single-side category selects its parent group.
		expect(pickInitialGroupId(tree, 'Local transport', 'Transport', 'expenses')).toBe(
			'expenses:Transport'
		);
		expect(pickInitialGroupId(tree, 'Own transfer', null, 'expenses')).toBe('transfer');

		// Dual-side category ("Fees") disambiguates via currentParent, then defaultSide.
		expect(pickInitialGroupId(tree, 'Fees', 'Banking', 'expenses')).toBe('expenses:Banking');
		expect(pickInitialGroupId(tree, 'Fees', null, 'income')).toBe('income');
		expect(pickInitialGroupId(tree, 'Fees', null, 'expenses')).toBe('expenses:Banking');

		// Uncategorized / empty defaults to Income for inflows and first Expenses group for outflows.
		expect(pickInitialGroupId(tree, '', null, 'expenses')).toBe('expenses:Home');
		expect(pickInitialGroupId(tree, '', null, 'income')).toBe('income');
		expect(pickInitialGroupId(tree, 'Uncategorized', 'Uncategorized', 'expenses')).toBe(
			'expenses:Home'
		);
		expect(pickInitialGroupId(tree, 'Uncategorized', null, 'income')).toBe('income');

		// findSelectionGroupId still locates Uncategorized so the rail indicator dot stays accurate.
		expect(findSelectionGroupId(tree, 'Uncategorized', 'Uncategorized', 'expenses')).toBe(
			'expenses:Uncategorized'
		);
	});

	it('searches leaf names and localized group labels with breadcrumbs and exact-match detection', () => {
		const tree = buildPickerTree(sampleLeaves, enSideLabels);

		const byLeaf = searchPickerTree(tree, 'local');
		expect(byLeaf).toHaveLength(1);
		expect(byLeaf[0]).toMatchObject({
			name: 'Local transport',
			groupLabel: 'Transport',
			side: 'expenses',
			exact: false
		});

		const byGroup = searchPickerTree(tree, 'transport');
		expect(byGroup.map((h) => h.name)).toEqual(['Local transport', 'Trains']);

		// Dual-side "Fees" produces distinct keys and breadcrumbs for Banking and Income.
		const dual = searchPickerTree(tree, 'fees');
		expect(dual.map((h) => `${h.groupLabel} › ${h.name}`)).toEqual([
			'Banking › Fees',
			'Income › Fees'
		]);
		expect(new Set(dual.map((h) => h.key)).size).toBe(2);
		expect(hasExactMatch(dual, 'Fees')).toBe(true);
		expect(hasExactMatch(dual, 'fee')).toBe(false);

		// Matches localized side label ("Between accounts") as well.
		const bySide = searchPickerTree(tree, 'between');
		expect(bySide.map((h) => h.name)).toEqual(['Own transfer', 'Withdrawals']);
	});

	it('optimistically merges newly created categories and deduplicates once server choices refresh', () => {
		const added: AddedCategory[] = [
			{ name: 'Coffee', side: 'expenses', group: 'Food' },
			{ name: 'Pet care', side: 'expenses', group: '' },
			{ name: 'Bonus', side: 'income', group: '' },
			{ name: 'Savings transfer', side: 'transfer', group: '' }
		];

		const merged = mergeLeaves(sampleLeaves, added);
		expect(merged.find((g) => g.heading === 'Food')?.names).toEqual(['Groceries', 'Coffee']);
		expect(merged.find((g) => g.heading === 'Pet care')?.names).toEqual(['Pet care']);
		expect(merged.find((g) => g.side === 'income')?.names).toContain('Bonus');
		expect(merged.find((g) => g.side === 'transfer')?.names).toContain('Savings transfer');

		// Once backend choices refresh with those entries, merging again produces no duplicates.
		const refreshedMerged = mergeLeaves(merged, added);
		expect(refreshedMerged.find((g) => g.heading === 'Food')?.names).toEqual([
			'Groceries',
			'Coffee'
		]);
		expect(refreshedMerged.filter((g) => g.heading === 'Pet care')).toHaveLength(1);

		const mergedGroups = mergeExpenseGroups(['Home', 'Food'], sampleLeaves, added);
		expect(mergedGroups).toEqual(['Home', 'Food', 'Pet care']);
		expect(mergeExpenseGroups(['Home', 'Food', 'Pet care'], sampleLeaves, added)).toEqual([
			'Home',
			'Food',
			'Pet care'
		]);
	});

	it('validates and submits inline category creation via /api/settings/categories/add', async () => {
		const sender = vi.fn<CategorySender>();

		// Empty name fails locally without hitting the network.
		const empty = await createCategory(
			{ name: '   ', side: 'expenses', group: 'Food' },
			'tok',
			sender
		);
		expect(empty).toEqual({ ok: false, error: 'Enter a category name.' });
		expect(sender).not.toHaveBeenCalled();

		// Success path trims, strips group on non-expense sides, and returns server-normalized name.
		sender.mockResolvedValueOnce({
			ok: true,
			status: 200,
			sent: { name: 'Specialty coffee', errors: [] }
		});
		const created = await createCategory(
			{ name: '  Specialty   coffee ', side: 'expenses', group: 'Food' },
			'csrf-1',
			sender
		);
		expect(sender).toHaveBeenCalledWith(
			'/api/settings/categories/add',
			{ name: 'Specialty   coffee', side: 'expenses', group: 'Food' },
			'csrf-1'
		);
		expect(created).toEqual({
			ok: true,
			added: { name: 'Specialty coffee', side: 'expenses', group: 'Food' }
		});

		// Non-expense side sends empty group.
		sender.mockResolvedValueOnce({
			ok: true,
			status: 200,
			sent: { name: 'Consulting', errors: [] }
		});
		const createdIncome = await createCategory(
			{ name: 'Consulting', side: 'income', group: 'Food' },
			'csrf-1',
			sender
		);
		expect(sender).toHaveBeenLastCalledWith(
			'/api/settings/categories/add',
			{ name: 'Consulting', side: 'income', group: '' },
			'csrf-1'
		);
		expect(createdIncome).toEqual({
			ok: true,
			added: { name: 'Consulting', side: 'income', group: '' }
		});

		// Conflict / read-only error surfaces server error text cleanly.
		sender.mockResolvedValueOnce({
			ok: false,
			status: 409,
			sent: { errors: ["There is already a category 'Groceries'."] }
		});
		const failed = await createCategory(
			{ name: 'Groceries', side: 'expenses', group: 'Food' },
			'csrf-1',
			sender
		);
		expect(failed).toEqual({
			ok: false,
			error: "There is already a category 'Groceries'."
		});
	});
});

describe('CategoryPicker SSR and read-only boundary', () => {
	it('renders two-pane tree, search input, 44px mobile targets, and creation triggers when editable', () => {
		const { body } = render(CategoryPicker, {
			props: {
				id: 'test-picker',
				value: 'Groceries',
				leaves: sampleLeaves,
				groups: ['Home', 'Food', 'Transport', 'Banking'],
				currentParent: 'Food',
				defaultSide: 'expenses',
				editable: true,
				token: 'tok-1'
			}
		});

		expect(body).toContain('role="searchbox"');
		expect(body).toContain('placeholder="Search categories…"');
		expect(body).toContain('New group…');
		expect(body).toContain('New category in Food');
		expect(body).toContain('Between accounts');
		expect(body).toContain('min-h-11');
		expect(body).toContain('aria-selected="true"');
		// Never renders a nested <form> inside the picker.
		expect(body).not.toContain('<form');
	});

	it('hides all inline category creation actions when editable is false (read-only or no rules)', () => {
		const { body } = render(CategoryPicker, {
			props: {
				value: 'Groceries',
				leaves: sampleLeaves,
				currentParent: 'Food',
				editable: false
			}
		});

		expect(body).toContain('Groceries');
		expect(body).not.toContain('New group…');
		expect(body).not.toContain('New category in Food');
		expect(body).not.toContain('New category');
	});

	it('renders Italian localized rail headings, search copy, and creation controls', () => {
		setLanguage('it');
		const itLeaves: Headed[] = [
			{ heading: 'Alimentari', side: 'expenses', names: ['Spesa'] },
			{ heading: 'Income', side: 'income', names: ['Stipendio'] },
			{ heading: 'Transfer', side: 'transfer', names: ['Giroconto'] }
		];
		const { body } = render(CategoryPicker, {
			props: {
				value: 'Spesa',
				leaves: itLeaves,
				groups: ['Alimentari'],
				currentParent: 'Alimentari',
				editable: true,
				token: 'tok-1'
			}
		});

		expect(body).toContain('Cerca categorie…');
		expect(body).toContain('Uscite');
		expect(body).toContain('Entrate');
		expect(body).toContain('Tra conti');
		expect(body).toContain('Nuovo gruppo…');
		expect(body).toContain('Nuova categoria in Alimentari');
		expect(body).toContain('Gruppi');
	});

	it('handles Escape and Enter cleanly without nested forms or unconditional mount focus', () => {
		const source = readFileSync(new URL('./CategoryPicker.svelte', import.meta.url), 'utf8');
		const markup = source.slice(source.indexOf('</script>'));
		expect(markup).not.toMatch(/<form[\s>]/);
		expect(source).toContain("event.key === 'Escape'");
		expect(source).toContain('event.stopPropagation()');
		expect(source).toContain("event.key === 'Enter'");
		expect(source).toContain('focusIfFinePointer');
		expect(source).toContain('overscroll-contain');
	});
});
