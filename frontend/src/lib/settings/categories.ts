// The categories on the settings page: under their headings as the taxonomy has them, and what
// each can be merged into.

import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
import type { CategorySide, Headed, ListedCategory } from '#lib/types.js';

export interface Section {
	/** Stable unique key distinguishing expense groups from flat side headings (`group|...` vs `side|...`). */
	key: string;
	heading: string;
	side: CategorySide;
	/** True for expense group sections; false for flat sides (`income`, `transfer`). */
	isGroup: boolean;
	categories: ListedCategory[];
}

export interface CategoryEditDraft {
	name: string;
	group: string;
	newGroup: string;
}

export interface CategoryEditPayload {
	name: string;
	to?: string;
	under?: string;
}

/** Sentinel `<select>` option value for placing an expense category in a group of its own. */
export const OWN_GROUP_OPTION = '\0own';
/** Sentinel `<select>` option value that reveals a text input for typing a brand-new group name. */
export const NEW_GROUP_OPTION = '\0new';

const SIDE_KEYS: Record<ListedCategory['side'], MessageKey> = {
	expenses: 'settings.sideExpenses',
	income: 'settings.sideIncome',
	transfer: 'settings.sideTransfer'
};

/** Localized display label for a category side (`Expenses`, `Income`, `Between accounts`). */
export const sideLabel = (side: ListedCategory['side']): string => t(SIDE_KEYS[side]);

/** Concise metadata subtitle for the Edit category dialog (`Expenses · 12 rows`). */
export const categoryDialogMeta = (category: ListedCategory): string =>
	t('settings.editCategoryMeta', {
		side: sideLabel(category.side),
		rows: rowsName(category.rows)
	});

/** Initial `<select>` value for an expense category's Group control in the Edit dialog. */
export function initialEditGroup(category: ListedCategory): string {
	if (category.side !== 'expenses' || !category.parent || category.parent === category.name) {
		return OWN_GROUP_OPTION;
	}
	return category.parent;
}

/** Existing expense groups excluding `category`'s own name (which is offered as Own group). */
export function otherExpenseGroups(groups: readonly string[], category: ListedCategory): string[] {
	return groups.filter((group) => group !== category.name);
}

/** Resolve a Group `<select>` value + optional new-group text input. Returns `null` when
 * `NEW_GROUP_OPTION` is chosen with an empty/whitespace-only name. */
export function resolveGroupInput(
	selected: string,
	newGroup: string,
	ownValue = ''
): string | null {
	if (selected === OWN_GROUP_OPTION) return ownValue;
	if (selected === NEW_GROUP_OPTION) {
		const trimmed = newGroup.trim();
		return trimmed ? trimmed : null;
	}
	return selected;
}

/** Whether the Edit category properties form has valid inputs and at least one editable field. */
export function isCategoryEditValid(
	category: ListedCategory,
	draft: CategoryEditDraft,
	unmatched: string | null = null
): boolean {
	const canRename = renamable(category, unmatched);
	const canMove = movable(category);
	if (!canRename && !canMove) return false;
	if (canRename && !draft.name.trim()) return false;
	if (canMove && draft.group === NEW_GROUP_OPTION && !draft.newGroup.trim()) return false;
	return true;
}

/** Build the payload for `POST /api/settings/categories/edit`, or `null` when nothing changed. */
export function buildCategoryEditPayload(
	category: ListedCategory,
	draft: CategoryEditDraft,
	unmatched: string | null = null
): CategoryEditPayload | null {
	if (!isCategoryEditValid(category, draft, unmatched)) return null;
	const canRename = renamable(category, unmatched);
	const canMove = movable(category);
	const nextName = canRename ? draft.name.trim() : category.name;
	const nameChanged = canRename && nextName !== category.name;

	let targetGroup: string | undefined;
	if (canMove) {
		const resolved = resolveGroupInput(draft.group, draft.newGroup, nextName);
		if (resolved === null) return null;
		const wasOwn = category.parent === category.name;
		const stayingOwn = wasOwn && draft.group === OWN_GROUP_OPTION;
		const groupChanged = !stayingOwn && (resolved !== category.parent || (wasOwn && nameChanged));
		if (groupChanged) targetGroup = resolved;
	}

	if (!nameChanged && targetGroup === undefined) return null;
	return {
		name: category.name,
		...(nameChanged ? { to: nextName } : {}),
		...(targetGroup !== undefined ? { under: targetGroup } : {})
	};
}

/** Inline explanation of why a non-built-in category cannot be removed, or `null` when removable. */
export function removeBlockReason(
	category: ListedCategory,
	unmatched: string | null = null
): string | null {
	if (category.name === unmatched) return t('settings.removeBlockedUnmatched');
	if (category.rows > 0) {
		return t('settings.removeBlockedInUse', { rows: rowsName(category.rows) });
	}
	return null;
}

/** The categories under their headings: each top-level expense category, then income, then
 * money between accounts. Keyed by `group|...` vs `side|...` so an expense group named like a
 * flat side heading never collides with Income or Between accounts. */
export function sections(listed: readonly ListedCategory[]): Section[] {
	const found = new Map<string, Section>();
	for (const category of listed) {
		const isGroup = category.parent !== null;
		const heading = isGroup ? category.parent! : t(SIDE_KEYS[category.side]);
		const key = isGroup ? `group|${heading}` : `side|${category.side}`;
		const existing = found.get(key);
		if (existing) {
			existing.categories.push(category);
		} else {
			found.set(key, { key, heading, side: category.side, isGroup, categories: [category] });
		}
	}
	return [...found.values()];
}

/** Whether a section is a user-editable expense group (neither a flat side nor a system group). */
export function isEditableGroup(
	section: Pick<Section, 'heading' | 'isGroup'>,
	systemGroups: readonly string[] = []
): boolean {
	return section.isGroup && !systemGroups.includes(section.heading);
}

/** User-editable expense group sections in display order (excluding system groups and flat sides). */
export function editableSections(
	grouped: readonly Section[],
	systemGroups: readonly string[] = []
): Section[] {
	return grouped.filter((section) => isEditableGroup(section, systemGroups));
}

/** User-editable categories within a section in display order (excluding built-in system rows). */
export function reorderableCategories(section: Pick<Section, 'categories'>): ListedCategory[] {
	return section.categories.filter((category) => !category.built_in);
}

/** Concise metadata subtitle for the Edit group dialog (`1 category` / `3 categories`). */
export function groupDialogMeta(count: number): string {
	return count === 1
		? t('settings.groupCategoriesOne')
		: t('settings.groupCategoriesMany', { count });
}

/** Other expense groups that `group` can be merged into (including system groups like Banking). */
export function groupMergeChoices(groups: readonly string[], group: string): string[] {
	return groups.filter((candidate) => candidate !== group);
}

/** Confirmation message when merging expense group `source` (with `count` categories) into `target`. */
export function groupMergeConfirmMessage(source: string, count: number, target: string): string {
	if (count === 1) {
		return t('settings.confirmMergeGroupOne', { source, target });
	}
	return t('settings.confirmMergeGroupMany', { count, source, target });
}

/** A category's key among all: a name is on both sides at times (Trading). */
export const categoryKey = (category: ListedCategory): string =>
	`${category.side}|${category.name}`;

/** Its rows, in words. */
export function rowsName(rows: number): string {
	if (rows === 0) return t('settings.rowsNone');
	return rows === 1 ? t('settings.rowsOne') : t('settings.rowsMany', { count: rows });
}

/** Confirmation message when merging `name` (with `rows` committed rows) into `target`. */
export function mergeConfirmMessage(name: string, rows: number, target: string): string {
	const gone = t('settings.mergeCustomGone');
	if (rows === 0) {
		return t('settings.confirmMergeNoRows', { name, target, gone });
	}
	return t('settings.confirmMerge', { name, rows: rowsName(rows), target, gone });
}

/** The sides each name is on: a few are on both (Trading). */
function sidesOf(listed: readonly ListedCategory[]): Map<string, Set<string>> {
	const sides = new Map<string, Set<string>>();
	for (const each of listed)
		sides.set(each.name, (sides.get(each.name) ?? new Set()).add(each.side));
	return sides;
}

/** What `category` can be merged into, under their headings: another on every side it is on
 * (income is not merged into an expense, nor money between accounts into either), each name
 * once. */
export function mergeInto(listed: readonly ListedCategory[], category: ListedCategory): Headed[] {
	const sides = sidesOf(listed);
	const own = sides.get(category.name) ?? new Set([category.side]);
	const others = listed.filter(
		(other) =>
			other.name !== category.name &&
			own.has(other.side) &&
			[...own].every((side) => sides.get(other.name)?.has(side))
	);
	const seen = new Set<string>();
	return sections(others)
		.map(({ heading, categories }) => ({
			heading,
			names: categories
				.map((other) => other.name)
				.filter((name) => !seen.has(name) && Boolean(seen.add(name)))
		}))
		.filter((group) => group.names.length);
}

/** Whether `category` can be renamed, moved, merged or taken out: built-in system categories
 * stay as they are (they can be merged into, never changed or merged away), and so does what
 * the config gives rows no rule matches (`unmatched`). Moved: an expense. Taken out: only when
 * no row carries it. */
export const renamable = (category: ListedCategory, unmatched: string | null = null): boolean =>
	!category.built_in && category.name !== unmatched;
export const movable = (category: ListedCategory): boolean =>
	!category.built_in && category.side === 'expenses';
export const removable = (category: ListedCategory, unmatched: string | null = null): boolean =>
	renamable(category, unmatched) && category.rows === 0;
/** Whether it can be merged away into another. */
export const mergeable = (category: ListedCategory, unmatched: string | null = null): boolean =>
	!category.built_in && category.name !== unmatched;

/** Deduplicated leaf categories grouped by heading, for choosing the `unmatched` fallback. */
export function unmatchedOptions(listed: readonly ListedCategory[]): Headed[] {
	const seen = new Set<string>();
	return sections(listed)
		.map(({ heading, categories }) => ({
			heading,
			names: categories
				.map((item) => item.name)
				.filter((name) => !seen.has(name) && Boolean(seen.add(name)))
		}))
		.filter((group) => group.names.length);
}
