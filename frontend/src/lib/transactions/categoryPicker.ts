// Pure helpers for CategoryPicker: taxonomy tree building, smart default group selection,
// substring search with breadcrumbs, optimistic merging of newly created categories, and API submit.

import { errorMessage, send, type Answer } from '#lib/api.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { CategorySide, Headed } from '#lib/types.js';

export interface AddedCategory {
	name: string;
	side: CategorySide;
	/** Expense group name, or '' when created as a group of its own / non-expense. */
	group: string;
}

export interface PickerGroup {
	id: string;
	side: CategorySide;
	/** Raw heading from backend (localized expense group name, or 'Income' / 'Transfer'). */
	heading: string;
	/** Localized label shown in the rail, pane header, and search breadcrumbs. */
	label: string;
	names: string[];
}

export interface PickerTree {
	expenseGroups: PickerGroup[];
	incomeGroup: PickerGroup | null;
	transferGroup: PickerGroup | null;
	allGroups: PickerGroup[];
}

export interface PickerSearchHit {
	key: string;
	name: string;
	groupId: string;
	groupLabel: string;
	side: CategorySide;
	exact: boolean;
}

export interface SideLabels {
	income: string;
	transfer: string;
}

export interface CreateCategoryInput {
	name: string;
	side: CategorySide;
	group: string;
}

export interface CreateCategoryResult {
	ok: boolean;
	added?: AddedCategory;
	error?: string;
}

const UNSORTED_LABELS = new Set(['uncategorized', 'non classificato']);
const INCOME_HEADINGS = new Set(['income', 'entrate']);
const TRANSFER_HEADINGS = new Set([
	'transfer',
	'transfers',
	'between accounts',
	'tra conti',
	'trasferimenti'
]);

/** Resolve a leaf group's taxonomy side, falling back cleanly when `side` is omitted. */
export function inferSide(group: Headed): CategorySide {
	if (group.side) return group.side;
	const normalized = group.heading.trim().toLowerCase();
	if (INCOME_HEADINGS.has(normalized)) return 'income';
	if (TRANSFER_HEADINGS.has(normalized)) return 'transfer';
	return 'expenses';
}

/** Whether a category name represents an uncategorized placeholder. */
export function isUncategorizedName(name: string): boolean {
	const normalized = name.trim().toLowerCase();
	return !normalized || UNSORTED_LABELS.has(normalized);
}

/** Stable identifier for a rail group. */
export function groupIdFor(side: CategorySide, heading: string): string {
	return side === 'expenses' ? `expenses:${heading}` : side;
}

function hasName(names: readonly string[], candidate: string): boolean {
	const needle = candidate.trim().toLowerCase();
	return names.some((name) => name.trim().toLowerCase() === needle);
}

/** Merge optimistically created categories into backend `leaves` without duplicating refreshed entries. */
export function mergeLeaves(leaves: readonly Headed[], added: readonly AddedCategory[]): Headed[] {
	const merged: Headed[] = leaves.map((group) => ({
		heading: group.heading,
		side: inferSide(group),
		names: [...group.names]
	}));
	for (const item of added) {
		if (item.side === 'expenses') {
			const heading = item.group || item.name;
			const target = merged.find(
				(g) => g.side === 'expenses' && g.heading.toLowerCase() === heading.toLowerCase()
			);
			if (target) {
				if (!hasName(target.names, item.name)) target.names.push(item.name);
			} else {
				merged.push({ heading, side: 'expenses', names: [item.name] });
			}
			continue;
		}
		const target = merged.find((g) => g.side === item.side);
		if (target) {
			if (!hasName(target.names, item.name)) target.names.push(item.name);
		} else {
			merged.push({
				heading: item.side === 'income' ? 'Income' : 'Transfer',
				side: item.side,
				names: [item.name]
			});
		}
	}
	return merged;
}

/** Deduplicated top-level expense groups available as parents in the inline creation form. */
export function mergeExpenseGroups(
	groups: readonly string[] | undefined,
	leaves: readonly Headed[],
	added: readonly AddedCategory[]
): string[] {
	const base =
		groups && groups.length > 0
			? [...groups]
			: leaves.filter((g) => inferSide(g) === 'expenses').map((g) => g.heading);
	for (const item of added) {
		if (item.side !== 'expenses') continue;
		const heading = item.group || item.name;
		if (!hasName(base, heading)) base.push(heading);
	}
	return base;
}

/** Group `leaves` into Expenses parent groups, Income, and Transfer with localized labels. */
export function buildPickerTree(leaves: readonly Headed[], sideLabels: SideLabels): PickerTree {
	const expenseGroups: PickerGroup[] = [];
	let incomeNames: string[] | null = null;
	let transferNames: string[] | null = null;

	for (const raw of leaves) {
		const side = inferSide(raw);
		if (side === 'income') {
			incomeNames ??= [];
			for (const name of raw.names) {
				if (!hasName(incomeNames, name)) incomeNames.push(name);
			}
		} else if (side === 'transfer') {
			transferNames ??= [];
			for (const name of raw.names) {
				if (!hasName(transferNames, name)) transferNames.push(name);
			}
		} else {
			const existing = expenseGroups.find(
				(g) => g.heading.toLowerCase() === raw.heading.toLowerCase()
			);
			if (existing) {
				for (const name of raw.names) {
					if (!hasName(existing.names, name)) existing.names.push(name);
				}
			} else {
				expenseGroups.push({
					id: groupIdFor('expenses', raw.heading),
					side: 'expenses',
					heading: raw.heading,
					label: raw.heading,
					names: [...raw.names]
				});
			}
		}
	}

	const incomeGroup: PickerGroup | null = incomeNames
		? {
				id: 'income',
				side: 'income',
				heading: 'Income',
				label: sideLabels.income,
				names: incomeNames
			}
		: null;
	const transferGroup: PickerGroup | null = transferNames
		? {
				id: 'transfer',
				side: 'transfer',
				heading: 'Transfer',
				label: sideLabels.transfer,
				names: transferNames
			}
		: null;

	const allGroups: PickerGroup[] = [
		...expenseGroups,
		...(incomeGroup ? [incomeGroup] : []),
		...(transferGroup ? [transferGroup] : [])
	];

	return { expenseGroups, incomeGroup, transferGroup, allGroups };
}

/** Locate the group holding `value`, disambiguating dual-side names via `currentParent` / `defaultSide`. */
export function findSelectionGroupId(
	tree: PickerTree,
	value: string,
	currentParent: string | null = null,
	defaultSide: 'expenses' | 'income' = 'expenses'
): string | null {
	if (!value) return null;
	const matches = tree.allGroups.filter((group) => group.names.includes(value));
	if (matches.length === 0) return null;
	if (matches.length === 1) return matches[0].id;
	if (currentParent) {
		const parentNeedle = currentParent.trim().toLowerCase();
		const byParent = matches.find(
			(g) =>
				g.heading.trim().toLowerCase() === parentNeedle ||
				g.label.trim().toLowerCase() === parentNeedle
		);
		if (byParent) return byParent.id;
	}
	const bySide = matches.find((g) => g.side === defaultSide);
	return (bySide ?? matches[0]).id;
}

/** Smart default group on open: current category's group, or Income/first Expense when uncategorized. */
export function pickInitialGroupId(
	tree: PickerTree,
	value: string,
	currentParent: string | null = null,
	defaultSide: 'expenses' | 'income' = 'expenses'
): string | null {
	if (!isUncategorizedName(value)) {
		const found = findSelectionGroupId(tree, value, currentParent, defaultSide);
		if (found) return found;
	}
	if (defaultSide === 'income' && tree.incomeGroup) return tree.incomeGroup.id;
	return tree.expenseGroups[0]?.id ?? tree.allGroups[0]?.id ?? null;
}

/** Case-insensitive substring search across leaf names and parent group/side labels. */
export function searchPickerTree(tree: PickerTree, rawQuery: string): PickerSearchHit[] {
	const needle = rawQuery.trim().toLowerCase();
	if (!needle) return [];

	const tiers: [PickerSearchHit[], PickerSearchHit[], PickerSearchHit[], PickerSearchHit[]] = [
		[],
		[],
		[],
		[]
	];

	for (const group of tree.allGroups) {
		const groupMatches =
			group.label.toLowerCase().includes(needle) || group.heading.toLowerCase().includes(needle);
		for (const name of group.names) {
			const lower = name.toLowerCase();
			const exact = lower === needle;
			const starts = lower.startsWith(needle);
			const contains = lower.includes(needle);
			if (!contains && !groupMatches) continue;
			const hit: PickerSearchHit = {
				key: `${group.side}:${group.heading}:${name}`,
				name,
				groupId: group.id,
				groupLabel: group.label,
				side: group.side,
				exact
			};
			if (exact) tiers[0].push(hit);
			else if (starts) tiers[1].push(hit);
			else if (contains) tiers[2].push(hit);
			else tiers[3].push(hit);
		}
	}

	return [...tiers[0], ...tiers[1], ...tiers[2], ...tiers[3]];
}

/** Whether `hits` already contains an exact case-insensitive leaf match for `rawQuery`. */
export function hasExactMatch(hits: readonly PickerSearchHit[], rawQuery: string): boolean {
	const needle = rawQuery.trim().toLowerCase();
	if (!needle) return false;
	return hits.some((hit) => hit.name.trim().toLowerCase() === needle);
}

export type CategorySender = (
	path: string,
	body: unknown,
	token: string
) => Promise<Answer<{ name?: string }>>;

/** Persist a new category via `/api/settings/categories/add` using `token`. */
export async function createCategory(
	input: CreateCategoryInput,
	token: string,
	sender: CategorySender = send
): Promise<CreateCategoryResult> {
	const trimmed = input.name.trim();
	if (!trimmed) {
		return { ok: false, error: t('transactions.pickerCreateNameRequired') };
	}
	const group = input.side === 'expenses' ? input.group : '';
	const done = await sender(
		'/api/settings/categories/add',
		{ name: trimmed, side: input.side, group },
		token
	);
	if (!done.ok) {
		return { ok: false, error: errorMessage(done) ?? t('api.changeRefused') };
	}
	const createdName =
		typeof done.sent.name === 'string' && done.sent.name ? done.sent.name : trimmed;
	return {
		ok: true,
		added: { name: createdName, side: input.side, group }
	};
}
