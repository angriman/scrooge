import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { ListedCategory } from '#lib/types.js';
import {
	NEW_GROUP_OPTION,
	OWN_GROUP_OPTION,
	buildCategoryEditPayload,
	categoryDialogMeta,
	categoryKey,
	editableSections,
	groupDialogMeta,
	groupMergeChoices,
	groupMergeConfirmMessage,
	initialEditGroup,
	isCategoryEditValid,
	isEditableGroup,
	mergeable,
	mergeConfirmMessage,
	mergeInto,
	movable,
	otherExpenseGroups,
	removable,
	removeBlockReason,
	renamable,
	reorderableCategories,
	resolveGroupInput,
	rowsName,
	sections,
	unmatchedOptions
} from './categories.js';

const category = (
	name: string,
	side: ListedCategory['side'],
	parent: string | null = null,
	{ built_in = true, rows = 0 } = {}
): ListedCategory => ({ name, side, parent, built_in, rows });

const LISTED = [
	category('Groceries', 'expenses', 'Food', { rows: 3 }),
	category('Trading', 'expenses', 'Investments'),
	category('Prestiti', 'expenses', 'Prestiti', { built_in: false }),
	category('Salary', 'income'),
	category('Trading', 'income'),
	category('Own transfer', 'transfer'),
	category('Revolut top-up', 'transfer')
];

describe('sections', () => {
	it('puts each category under its heading, in the order they come', () => {
		expect(sections(LISTED).map((s) => [s.heading, s.categories.map((c) => c.name)])).toEqual([
			['Food', ['Groceries']],
			['Investments', ['Trading']],
			['Prestiti', ['Prestiti']],
			['Income', ['Salary', 'Trading']],
			['Between accounts', ['Own transfer', 'Revolut top-up']]
		]);
	});

	it('groups income categories that declare a parent (e.g. Dividends/Interest under Investments) into that section', () => {
		const grouped = [
			category('Securities', 'expenses', 'Investments', { rows: 12 }),
			category('Dividends', 'income', 'Investments', { rows: 4 }),
			category('Interest', 'income', 'Investments', { rows: 2 }),
			category('Withholding tax', 'expenses', 'Investments', { rows: 3 }),
			category('Salary', 'income'),
			category('Cashback', 'income', null, { built_in: false, rows: 1 })
		];
		expect(
			sections(grouped).map((s) => [s.heading, s.isGroup, s.categories.map((c) => c.name)])
		).toEqual([
			['Investments', true, ['Securities', 'Dividends', 'Interest', 'Withholding tax']],
			['Income', false, ['Salary', 'Cashback']]
		]);
		expect(mergeInto(grouped, grouped[5])).toEqual([
			{ heading: 'Investments', names: ['Dividends', 'Interest'] },
			{ heading: 'Income', names: ['Salary'] }
		]);
	});
});

describe('mergeInto', () => {
	it('offers the others on every side it is on, each name once', () => {
		expect(mergeInto(LISTED, LISTED[2])).toEqual([
			{ heading: 'Food', names: ['Groceries'] },
			{ heading: 'Investments', names: ['Trading'] }
		]);
		expect(mergeInto(LISTED, LISTED[3])).toEqual([{ heading: 'Income', names: ['Trading'] }]);
		expect(mergeInto(LISTED, LISTED[1])).toEqual([]); // Trading is on both sides
		expect(mergeInto(LISTED, LISTED[5])).toEqual([
			{ heading: 'Between accounts', names: ['Revolut top-up'] }
		]);
	});
});

describe('what can be done', () => {
	it('renames, merges and takes out only editable categories, and removes only when empty', () => {
		expect(renamable(LISTED[0])).toBe(false);
		expect(renamable(LISTED[2])).toBe(true);
		expect(mergeable(LISTED[0])).toBe(false);
		expect(mergeable(LISTED[2])).toBe(true);
		expect(removable(LISTED[2])).toBe(true);
		expect(removable({ ...LISTED[2], rows: 1 })).toBe(false);
		expect(removable(LISTED[0])).toBe(false);
		expect(movable(LISTED[2])).toBe(true);
		expect(movable(LISTED[0])).toBe(false);
		expect(movable({ ...LISTED[5], built_in: false })).toBe(false);
		expect(renamable({ ...LISTED[5], built_in: false })).toBe(true);
	});

	it('keeps the category of what no rule matches', () => {
		expect(renamable(LISTED[2], 'Prestiti')).toBe(false);
		expect(removable(LISTED[2], 'Prestiti')).toBe(false);
		expect(mergeable(LISTED[2], 'Prestiti')).toBe(false);
		expect(mergeable(LISTED[2], null)).toBe(true);
	});

	it('names rows and keys a category by its side', () => {
		expect([rowsName(0), rowsName(1), rowsName(4)]).toEqual(['no rows', '1 row', '4 rows']);
		expect(categoryKey(LISTED[4])).toBe('income|Trading');

		setLanguage('it');
		try {
			expect([rowsName(0), rowsName(1), rowsName(4)]).toEqual([
				'0 movimenti',
				'1 movimento',
				'4 movimenti'
			]);
			expect(sections(LISTED).map((s) => s.heading)).toEqual([
				'Food',
				'Investments',
				'Prestiti',
				'Entrate',
				'Tra conti'
			]);
		} finally {
			setLanguage('en');
		}
	});

	it('deduplicates dual-side categories for the unmatched fallback picker', () => {
		expect(unmatchedOptions(LISTED)).toEqual([
			{ heading: 'Food', names: ['Groceries'] },
			{ heading: 'Investments', names: ['Trading'] },
			{ heading: 'Prestiti', names: ['Prestiti'] },
			{ heading: 'Income', names: ['Salary'] },
			{ heading: 'Between accounts', names: ['Own transfer', 'Revolut top-up'] }
		]);
	});

	it('avoids awkward 0-row merge copy in EN and IT', () => {
		setLanguage('en');
		expect(mergeConfirmMessage('Prestiti', 0, 'Groceries')).toBe(
			'Move Prestiti’s rules to Groceries? It is then taken out.'
		);
		expect(mergeConfirmMessage('Prestiti', 1, 'Groceries')).toBe(
			'Give Prestiti’s 1 row and its rules Groceries? It is then taken out.'
		);
		expect(mergeConfirmMessage('Prestiti', 5, 'Groceries')).toBe(
			'Give Prestiti’s 5 rows and its rules Groceries? It is then taken out.'
		);

		setLanguage('it');
		try {
			expect(mergeConfirmMessage('Prestiti', 0, 'Groceries')).toBe(
				'Spostare le regole di Prestiti su Groceries? La categoria verrà poi eliminata.'
			);
			expect(mergeConfirmMessage('Prestiti', 1, 'Groceries')).toBe(
				'Spostare 1 movimento e le regole di Prestiti su Groceries? La categoria verrà poi eliminata.'
			);
			expect(mergeConfirmMessage('Prestiti', 5, 'Groceries')).toBe(
				'Spostare 5 movimenti e le regole di Prestiti su Groceries? La categoria verrà poi eliminata.'
			);
		} finally {
			setLanguage('en');
		}
	});
});

describe('Edit category dialog helpers', () => {
	const groceries = category('Groceries', 'expenses', 'Food', { built_in: false, rows: 4 });
	const prestiti = category('Prestiti', 'expenses', 'Prestiti', { built_in: false, rows: 0 });
	const cashback = category('Cashback', 'income', null, { built_in: false, rows: 1 });

	it('formats dialog metadata and resolves initial and selectable expense groups', () => {
		setLanguage('en');
		expect(categoryDialogMeta(groceries)).toBe('Expenses · 4 rows');
		expect(categoryDialogMeta(cashback)).toBe('Income · 1 row');
		expect(initialEditGroup(groceries)).toBe('Food');
		expect(initialEditGroup(prestiti)).toBe(OWN_GROUP_OPTION);
		expect(initialEditGroup(cashback)).toBe(OWN_GROUP_OPTION);
		expect(otherExpenseGroups(['Food', 'Home', 'Prestiti'], prestiti)).toEqual(['Food', 'Home']);
		expect(otherExpenseGroups(['Food', 'Home'], groceries)).toEqual(['Food', 'Home']);

		setLanguage('it');
		try {
			expect(categoryDialogMeta(groceries)).toBe('Uscite · 4 movimenti');
		} finally {
			setLanguage('en');
		}
	});

	it('resolves Own group, existing group, and New group inputs safely', () => {
		expect(resolveGroupInput(OWN_GROUP_OPTION, '', '')).toBe('');
		expect(resolveGroupInput(OWN_GROUP_OPTION, '', 'Loans')).toBe('Loans');
		expect(resolveGroupInput('Home', '', 'Loans')).toBe('Home');
		expect(resolveGroupInput(NEW_GROUP_OPTION, '  Finance  ', 'Loans')).toBe('Finance');
		expect(resolveGroupInput(NEW_GROUP_OPTION, '   ', 'Loans')).toBeNull();
	});

	it('validates drafts and builds minimal atomic edit payloads', () => {
		// Unchanged -> valid, payload is null (no-op closes cleanly).
		expect(isCategoryEditValid(groceries, { name: 'Groceries', group: 'Food', newGroup: '' })).toBe(
			true
		);
		expect(
			buildCategoryEditPayload(groceries, { name: 'Groceries', group: 'Food', newGroup: '' })
		).toBeNull();

		// Blank name or blank New group name -> invalid.
		expect(isCategoryEditValid(groceries, { name: '   ', group: 'Food', newGroup: '' })).toBe(
			false
		);
		expect(
			isCategoryEditValid(groceries, {
				name: 'Groceries',
				group: NEW_GROUP_OPTION,
				newGroup: '  '
			})
		).toBe(false);

		// Rename only, move only (existing / own / new group), and combined rename + move.
		expect(
			buildCategoryEditPayload(groceries, { name: ' Supermarket ', group: 'Food', newGroup: '' })
		).toEqual({ name: 'Groceries', to: 'Supermarket' });
		expect(
			buildCategoryEditPayload(groceries, { name: 'Groceries', group: 'Home', newGroup: '' })
		).toEqual({ name: 'Groceries', under: 'Home' });
		expect(
			buildCategoryEditPayload(groceries, {
				name: 'Supermarket',
				group: OWN_GROUP_OPTION,
				newGroup: ''
			})
		).toEqual({ name: 'Groceries', to: 'Supermarket', under: 'Supermarket' });
		expect(
			buildCategoryEditPayload(groceries, {
				name: 'Supermarket',
				group: NEW_GROUP_OPTION,
				newGroup: ' Pantry '
			})
		).toEqual({ name: 'Groceries', to: 'Supermarket', under: 'Pantry' });

		// Renaming an own-group category while keeping Own group omits redundant `under`.
		expect(
			buildCategoryEditPayload(prestiti, {
				name: 'Loans',
				group: OWN_GROUP_OPTION,
				newGroup: ''
			})
		).toEqual({ name: 'Prestiti', to: 'Loans' });

		// Unmatched expense category can move group while Name stays unchanged; unmatched income has no editable fields.
		expect(
			buildCategoryEditPayload(
				prestiti,
				{ name: 'Ignored', group: 'Home', newGroup: '' },
				'Prestiti'
			)
		).toEqual({ name: 'Prestiti', under: 'Home' });
		expect(
			isCategoryEditValid(
				cashback,
				{ name: 'Cashback', group: OWN_GROUP_OPTION, newGroup: '' },
				'Cashback'
			)
		).toBe(false);
	});

	it('explains why Remove is blocked for unmatched or in-use categories in EN and IT', () => {
		setLanguage('en');
		expect(removeBlockReason(prestiti, null)).toBeNull();
		expect(removeBlockReason(groceries, null)).toBe(
			'Used by 4 rows — merge it into another category instead.'
		);
		expect(removeBlockReason(cashback, null)).toBe(
			'Used by 1 row — merge it into another category instead.'
		);
		expect(removeBlockReason(prestiti, 'Prestiti')).toBe(
			'Used as the fallback for unmatched transactions — change it above first.'
		);

		setLanguage('it');
		try {
			expect(removeBlockReason(groceries, null)).toBe(
				'Usata da 4 movimenti — uniscila invece in un’altra categoria.'
			);
			expect(removeBlockReason(prestiti, 'Prestiti')).toBe(
				'Usata come predefinita per i movimenti senza regola — cambiala prima qui sopra.'
			);
		} finally {
			setLanguage('en');
		}
	});
});

describe('Expense group editing helpers', () => {
	it('keeps an expense group named like a side heading separate from Income and Transfer', () => {
		const withSameName = [
			category('Side hustle costs', 'expenses', 'Income', { built_in: false }),
			category('Salary', 'income'),
			category('Own transfer', 'transfer')
		];
		const grouped = sections(withSameName);
		expect(grouped.map((s) => [s.key, s.heading, s.side, s.isGroup])).toEqual([
			['group|Income', 'Income', 'expenses', true],
			['side|income', 'Income', 'income', false],
			['side|transfer', 'Between accounts', 'transfer', false]
		]);
		expect(grouped[0].categories.map((c) => c.name)).toEqual(['Side hustle costs']);
		expect(grouped[1].categories.map((c) => c.name)).toEqual(['Salary']);
	});

	it('identifies editable expense groups accurately in English and Italian', () => {
		const grouped = sections(LISTED);
		expect(grouped.map((s) => [s.heading, isEditableGroup(s, ['Banking', 'Investments'])])).toEqual(
			[
				['Food', true],
				['Investments', false],
				['Prestiti', true],
				['Income', false],
				['Between accounts', false]
			]
		);

		const itBanking = { heading: 'Banca e broker', isGroup: true };
		const itHome = { heading: 'Casa', isGroup: true };
		const systemIt = ['Banca e broker', 'Investimenti'];
		expect(isEditableGroup(itBanking, systemIt)).toBe(false);
		expect(isEditableGroup(itHome, systemIt)).toBe(true);
	});

	it('formats group dialog metadata, merge target choices, and merge confirmation in EN and IT', () => {
		setLanguage('en');
		expect(groupDialogMeta(1)).toBe('1 category');
		expect(groupDialogMeta(3)).toBe('3 categories');
		expect(groupMergeChoices(['Home', 'Clothing', 'Shopping', 'Banking'], 'Clothing')).toEqual([
			'Home',
			'Shopping',
			'Banking'
		]);
		expect(groupMergeConfirmMessage('Clothing', 1, 'Shopping')).toBe(
			'Move 1 category from Clothing into Shopping? Clothing will then be removed.'
		);
		expect(groupMergeConfirmMessage('Clothing', 3, 'Shopping')).toBe(
			'Move all 3 categories from Clothing into Shopping? Clothing will then be removed.'
		);

		setLanguage('it');
		try {
			expect(groupDialogMeta(1)).toBe('1 categoria');
			expect(groupDialogMeta(3)).toBe('3 categorie');
			expect(groupMergeConfirmMessage('Abbigliamento', 1, 'Acquisti')).toBe(
				'Spostare 1 categoria da Abbigliamento in Acquisti? Il gruppo Abbigliamento verrà poi rimosso.'
			);
			expect(groupMergeConfirmMessage('Abbigliamento', 3, 'Acquisti')).toBe(
				'Spostare tutte le 3 categorie da Abbigliamento in Acquisti? Il gruppo Abbigliamento verrà poi rimosso.'
			);
		} finally {
			setLanguage('en');
		}
	});

	it('filters editable expense sections and reorderable categories cleanly', () => {
		const mixed = [
			category('Rent', 'expenses', 'Home', { built_in: false }),
			category('Utilities', 'expenses', 'Home', { built_in: false }),
			category('Fees', 'expenses', 'Banking', { built_in: true }),
			category('Wire fee', 'expenses', 'Banking', { built_in: false }),
			category('FX fee', 'expenses', 'Banking', { built_in: false }),
			category('Groceries', 'expenses', 'Food', { built_in: false }),
			category('Salary', 'income', null, { built_in: true }),
			category('Cashback', 'income', null, { built_in: false }),
			category('Refunds', 'income', null, { built_in: false }),
			category('Own transfer', 'transfer', null, { built_in: false })
		];
		const grouped = sections(mixed);
		expect(editableSections(grouped, ['Banking', 'Investments']).map((s) => s.heading)).toEqual([
			'Home',
			'Food'
		]);
		expect(grouped.map((s) => [s.heading, reorderableCategories(s).map((c) => c.name)])).toEqual([
			['Home', ['Rent', 'Utilities']],
			['Banking', ['Wire fee', 'FX fee']],
			['Food', ['Groceries']],
			['Income', ['Cashback', 'Refunds']],
			['Between accounts', ['Own transfer']]
		]);
	});
});
