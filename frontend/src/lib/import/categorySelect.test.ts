import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Headed, StagedRow } from '#lib/types.js';
import CategorySelect from './CategorySelect.svelte';
import StagedRows from './StagedRows.svelte';
import Waiting from './Waiting.svelte';
import { groupKey } from './choices.js';

afterEach(() => {
	setLanguage('en');
});

const sampleLeaves: Headed[] = [
	{ heading: 'Food', side: 'expenses', names: ['Groceries', 'Dining'] },
	{ heading: 'Investments', side: 'expenses', names: ['Investments', 'Trading'] },
	{ heading: 'Income', side: 'income', names: ['Salary', 'Trading'] },
	{ heading: 'Transfer', side: 'transfer', names: ['Own transfer'] }
];

describe('CategorySelect.svelte trigger rendering and accessibility', () => {
	it('renders a controlClass button trigger with muted placeholder styling when unset', () => {
		const { body } = render(CategorySelect, {
			props: {
				id: 'rule-category',
				value: '',
				leaves: sampleLeaves,
				label: 'Category for Coop',
				describedBy: 'category-hint',
				class: 'w-full'
			}
		});

		expect(body).not.toContain('<select');
		expect(body).toContain('<button');
		expect(body).toContain('type="button"');
		expect(body).toContain('id="rule-category"');
		expect(body).toContain('aria-label="Category for Coop"');
		expect(body).toContain('aria-describedby="category-hint"');
		expect(body).toContain('aria-haspopup="dialog"');
		expect(body).toContain('aria-expanded="false"');
		expect(body).toContain('h-11');
		expect(body).toContain('sm:h-8');
		expect(body).toContain('focus-visible:ring-2');
		expect(body).toContain('focus-visible:ring-focus');
		expect(body).toContain('text-ink-secondary');
		expect(body).not.toContain('border-brand/50');
		expect(body).toContain('Choose a category…');
		expect(body).toContain('<svg');
		expect(body).toContain('aria-hidden="true"');
		expect(body).toContain('w-full');
	});

	it('renders active styling when a category is selected and supports disabled state', () => {
		const { body } = render(CategorySelect, {
			props: {
				value: 'Groceries',
				leaves: sampleLeaves,
				label: 'Category',
				disabled: true
			}
		});

		expect(body).toContain('Groceries');
		expect(body).toContain('border-brand/50');
		expect(body).toContain('text-ink');
		expect(body).toContain('disabled=""');
	});

	it('localizes default placeholder in Italian and handles empty leaves or retired values gracefully', () => {
		setLanguage('it');
		const unset = render(CategorySelect, {
			props: {
				value: '',
				leaves: [],
				label: 'Categoria'
			}
		}).body;
		expect(unset).toContain('Scegli una categoria…');

		const retired = render(CategorySelect, {
			props: {
				value: 'Retired category',
				leaves: [],
				label: 'Categoria'
			}
		}).body;
		expect(retired).toContain('Retired category');
		expect(retired).toContain('border-brand/50');
	});

	it('enforces popover portal, z-[60] modal stacking, touch/keyboard focus, and label-click invariants', () => {
		const source = readFileSync(new URL('./CategorySelect.svelte', import.meta.url), 'utf8');
		const popoverSource = readFileSync(
			new URL('../ui/ComboboxPopover.svelte', import.meta.url),
			'utf8'
		);

		expect(source).not.toContain('<select');
		expect(source).toContain('ComboboxPopover');
		expect(source).toContain('--bits-popover-content-available-height');
		expect(source).toContain('--bits-popover-anchor-width');
		expect(source).toContain('markParentGroups={false}');
		expect(source).toContain('emptyLabel={clearable ? placeholder : undefined}');
		expect(source).toContain('{emptyHint}');
		expect(source).toContain('{selectEmptyOnUnset}');

		expect(popoverSource).toContain('Popover.Root');
		expect(popoverSource).toContain('Popover.Trigger');
		expect(popoverSource).toContain('Popover.Portal');
		expect(popoverSource).toContain('Popover.Content');
		// Fixed, so the list scrolling its highlighted item into view as it opens, before the
		// popover is placed, never scrolls the page away from the trigger (/import, #527).
		expect(popoverSource).toMatch(
			/<Popover\.Content\s[^]*?\bstrategy="fixed"[^]*?<\/Popover\.Content>/
		);
		expect(popoverSource).toContain('z-[60]');
		expect(popoverSource).toContain('max-w-[calc(100vw-1.5rem)]');
		expect(popoverSource).toContain('isCoarsePointer');
		expect(popoverSource).toContain('onOpenAutoFocus');
		expect(popoverSource).toContain('onCloseAutoFocus');
		expect(popoverSource).toContain('onEscapeKeydown');
		expect(popoverSource).toContain('onInteractOutside');
		expect(popoverSource).toContain('enclosingLabel.control === triggerRef');
		expect(popoverSource).toContain("event.key === 'ArrowDown'");
		expect(popoverSource).toContain("event.key === 'ArrowUp'");
		expect(popoverSource).toContain('if (disabled && open) open = false');
		expect(popoverSource).toContain('motion-reduce:transition-none');
	});
});

describe('CategorySelect caller integration', () => {
	const baseRow: StagedRow = {
		id: 'r1',
		date: '2026-05-28',
		account: 'Migros',
		counterparty: 'Coop',
		description: 'Coop',
		amount: '-42.10',
		currency: 'CHF',
		category: 'Groceries',
		side: 'expenses',
		choosable: true,
		statement: 1,
		original: null
	};

	it('renders searchable combobox triggers in Waiting and StagedRows with default vs override styling', () => {
		const group = { name: 'Coop', incoming: false, ids: ['r1'] };
		const waitingBody = render(Waiting, {
			props: {
				groups: [group],
				rows: new Map([['r1', { ...baseRow, category: null }]]),
				leaves: sampleLeaves,
				rules: true,
				chosen: { [groupKey(group)]: { category: '', rule: false } }
			}
		}).body;
		expect(waitingBody).not.toContain('<select');
		expect(waitingBody).toContain('aria-label="Category for Coop"');
		expect(waitingBody).toContain('Choose a category…');

		const defaultRowBody = render(StagedRows, {
			props: { rows: [baseRow], leaves: sampleLeaves, own: {} }
		}).body;
		expect(defaultRowBody).not.toContain('<select');
		expect(defaultRowBody).toContain('Groceries');
		expect(defaultRowBody).toContain('text-ink-secondary');
		expect(defaultRowBody).not.toContain('border-brand/50');

		const overriddenRowBody = render(StagedRows, {
			props: { rows: [baseRow], leaves: sampleLeaves, own: { r1: 'Dining' } }
		}).body;
		expect(overriddenRowBody).toContain('Dining');
		expect(overriddenRowBody).toContain('border-brand/50');
	});

	it('wires clearable and default-hint props appropriately across Import and Settings callers', () => {
		const waitingSource = readFileSync(new URL('./Waiting.svelte', import.meta.url), 'utf8');
		const stagedRowsSource = readFileSync(new URL('./StagedRows.svelte', import.meta.url), 'utf8');
		const categoriesPage = readFileSync(
			new URL('../../routes/settings/categories/+page.svelte', import.meta.url),
			'utf8'
		);
		const rulesPage = readFileSync(
			new URL('../../routes/settings/rules/+page.svelte', import.meta.url),
			'utf8'
		);
		const ruleFormDialog = readFileSync(
			new URL('../settings/RuleFormDialog.svelte', import.meta.url),
			'utf8'
		);

		expect(waitingSource).toContain('clearable={Boolean(choice.category)}');
		expect(stagedRowsSource).toContain('clearable={Boolean(own[row.id] || row.category)}');
		expect(stagedRowsSource).toContain(
			"emptyHint={row.category ? t('import.defaultCategoryHint') : undefined}"
		);
		expect(stagedRowsSource).toContain('selectEmptyOnUnset={Boolean(row.category)}');

		// Unmatched fallback selector allows clearing back to None; Merge & Rules pickers stay required.
		const unmatchedBlock = categoriesPage.slice(
			categoriesPage.indexOf('id="unmatched-category-select"'),
			categoriesPage.indexOf('/>', categoriesPage.indexOf('id="unmatched-category-select"'))
		);
		expect(unmatchedBlock).toContain('clearable');
		expect(unmatchedBlock).toContain('selectEmptyOnUnset');

		const mergeBlock = categoriesPage.slice(
			categoriesPage.indexOf('id="edit-category-merge-target"'),
			categoriesPage.indexOf('/>', categoriesPage.indexOf('id="edit-category-merge-target"'))
		);
		expect(mergeBlock).not.toContain('clearable');

		expect(rulesPage).toContain('<RuleFormDialog');
		expect(ruleFormDialog).toContain('<CategorySelect');
		expect(ruleFormDialog).not.toContain('clearable');
	});
});
