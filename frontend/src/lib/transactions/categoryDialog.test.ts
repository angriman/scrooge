import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import type { CategoryPreview, Headed, Transaction } from '#lib/types.js';
import CategoryDialog from './CategoryDialog.svelte';
import {
	amountDirection,
	buildCategoryChangeRequest,
	countForDirection,
	countsForAction,
	defaultsForAction,
	isNoopCategoryChange
} from './categoryDialog.js';

const leaves: Headed[] = [
	{ heading: 'Expenses', names: ['Groceries', 'Eating out', 'Gifts'] },
	{ heading: 'Income', names: ['Salary'] }
];

function makeRow(overrides: Partial<Transaction> = {}): Transaction {
	return {
		id: 'tx-1',
		owner: 'Lukas',
		account: 'Migros',
		date: '2026-09-12',
		booking_date: '2026-09-12',
		amount: '-45.00',
		currency: 'CHF',
		description: 'KONSUM',
		counterparty: 'KONSUM',
		kind: 'expense',
		category: 'Groceries',
		category_parent: 'Food',
		file: 1,
		original: null,
		recurring: null,
		changeable: true,
		merchant: 'Konsum',
		category_context: true,
		...overrides
	};
}

function makePreview(overrides: Partial<CategoryPreview> = {}): CategoryPreview {
	return {
		direction: 'out',
		counterparty: 'KONSUM',
		can_remember: true,
		matched_rule: {
			file: 'rules.yaml',
			owner: null,
			position: 1,
			version: 'v1234567890abcdef',
			match: 'KONSUM',
			category: 'Groceries',
			direction: '',
			account: '',
			fixed: null,
			matches: 4,
			other_matches: { out: 2, in: 1, both: 3 }
		},
		manual_matches: { out: 3, in: 1, both: 4 },
		rule_matches: { out: 1, in: 1, both: 2 },
		errors: [],
		...overrides
	};
}

describe('categoryDialog pure helpers', () => {
	it('infers direction from signed amount strings', () => {
		expect(amountDirection('-45.00')).toBe('out');
		expect(amountDirection('0.00')).toBe('out');
		expect(amountDirection('15.50')).toBe('in');
		expect(amountDirection('')).toBe('out');
	});

	it('selects direction counts per rule action and direction', () => {
		const preview = makePreview();
		expect(countsForAction(null, 'none')).toEqual({ out: 0, in: 0, both: 0 });
		expect(countsForAction(preview, 'none')).toEqual({ out: 3, in: 1, both: 4 });
		expect(countsForAction(preview, 'update')).toEqual({ out: 2, in: 1, both: 3 });
		expect(countsForAction(preview, 'add')).toEqual({ out: 1, in: 1, both: 2 });

		const counts = countsForAction(preview, 'update');
		expect(countForDirection(counts, 'out')).toBe(2);
		expect(countForDirection(counts, 'in')).toBe(1);
		expect(countForDirection(counts, '')).toBe(3);
	});

	it('computes default direction and auto-checked applyMatching per rule action', () => {
		const preview = makePreview();
		expect(defaultsForAction(preview, 'none')).toEqual({
			direction: 'out',
			applyMatching: false
		});
		// Updating a matched rule defaults to the matched rule's direction ("") and auto-checks apply.
		expect(defaultsForAction(preview, 'update')).toEqual({
			direction: '',
			applyMatching: true
		});
		// Adding a new rule defaults to the transaction's direction ("out") and auto-checks apply.
		expect(defaultsForAction(preview, 'add')).toEqual({
			direction: 'out',
			applyMatching: true
		});
		// Zero other matches leaves applyMatching false.
		const noOthers = makePreview({
			rule_matches: { out: 0, in: 0, both: 0 },
			matched_rule: {
				...makePreview().matched_rule!,
				direction: 'out',
				other_matches: { out: 0, in: 0, both: 0 }
			}
		});
		expect(defaultsForAction(noOthers, 'update')).toEqual({
			direction: 'out',
			applyMatching: false
		});
		expect(defaultsForAction(noOthers, 'add')).toEqual({
			direction: 'out',
			applyMatching: false
		});
	});

	it('treats same-category changes as actionable when rule or applyMatching is set', () => {
		expect(isNoopCategoryChange('Groceries', 'Groceries', 'none', false)).toBe(true);
		expect(isNoopCategoryChange('Groceries', 'Groceries', 'none', true)).toBe(false);
		expect(isNoopCategoryChange('Groceries', 'Groceries', 'update', false)).toBe(false);
		expect(isNoopCategoryChange('Groceries', 'Groceries', 'add', false)).toBe(false);
		expect(isNoopCategoryChange('Groceries', 'Eating out', 'none', false)).toBe(false);
	});

	it('builds API payloads for none, update, and add actions', () => {
		const preview = makePreview();

		expect(
			buildCategoryChangeRequest({
				category: 'Eating out',
				action: 'none',
				applyMatching: false,
				direction: 'out',
				preview
			})
		).toEqual({
			category: 'Eating out',
			rule_action: 'none',
			apply_matching: false
		});

		expect(
			buildCategoryChangeRequest({
				category: 'Eating out',
				action: 'none',
				applyMatching: true,
				direction: '',
				preview
			})
		).toEqual({
			category: 'Eating out',
			rule_action: 'none',
			apply_matching: true,
			direction: ''
		});

		expect(
			buildCategoryChangeRequest({
				category: 'Eating out',
				action: 'update',
				applyMatching: true,
				direction: 'out',
				preview
			})
		).toEqual({
			category: 'Eating out',
			rule_action: 'update',
			apply_matching: true,
			direction: 'out',
			rule: {
				file: 'rules.yaml',
				position: 1,
				version: 'v1234567890abcdef'
			}
		});

		expect(
			buildCategoryChangeRequest({
				category: 'Gifts',
				action: 'add',
				applyMatching: true,
				direction: 'in',
				preview
			})
		).toEqual({
			category: 'Gifts',
			rule_action: 'add',
			apply_matching: true,
			direction: 'in'
		});
	});
});

describe('CategoryDialog component and Transactions page wiring', () => {
	it('mounts via SSR without throwing and wires preview, rule radios, Segmented direction, and live counts', () => {
		expect(() =>
			render(CategoryDialog, {
				props: {
					row: makeRow(),
					leaves,
					rules: true,
					onclose: () => {},
					onsave: async () => {}
				}
			})
		).not.toThrow();

		const dialogSource = readFileSync(new URL('./CategoryDialog.svelte', import.meta.url), 'utf8');
		expect(dialogSource).toContain("'/api/transactions/category/preview'");
		expect(dialogSource).toContain("import CategoryPicker from './CategoryPicker.svelte';");
		expect(dialogSource).toContain('class="sm:max-w-2xl"');
		expect(dialogSource).toContain("import Segmented from '#lib/ui/Segmented.svelte';");
		expect(dialogSource).toContain('{#if !matched.fixed}');
		expect(dialogSource).toContain("t('transactions.ruleActionNone')");
		expect(dialogSource).toContain("t('transactions.ruleActionUpdate')");
		expect(dialogSource).toContain("t('transactions.ruleActionAddAbove')");
		expect(dialogSource).toContain("t('transactions.saveAsRule')");
		expect(dialogSource).toContain("t('transactions.alsoUpdateOne')");
		expect(dialogSource).toContain("t('transactions.alsoUpdateMany'");

		const pageSource = readFileSync(
			new URL('../../routes/transactions/+page.svelte', import.meta.url),
			'utf8'
		);
		expect(pageSource).toContain('rule_action: request.rule_action');
		expect(pageSource).toContain('apply_matching: request.apply_matching');
		expect(pageSource).toContain('recategorizeNotice(');
		expect(pageSource).toContain(
			'const categoriesEditable = $derived(session.rules && !session.read_only);'
		);
		expect(pageSource).toContain('groups={listed.choices.groups}');
		expect(pageSource).toContain("oncategoryadded={() => void invalidate('api:transactions')}");
	});
});
