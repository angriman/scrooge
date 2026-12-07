// Pure helpers for the Transactions Category filter chip: taxonomy normalization with localized
// Income/Transfer headings, composite Command.Item values for dual-side names, and multi-word
// accent-insensitive search with 6-tier relevance ranking.

import type { CategorySide, Headed } from '#lib/types.js';
import { groupIdFor, inferSide, type SideLabels } from './categoryPicker.js';
import { fold } from './merchants.js';

/** Separator used to build unique `Command.Item` values (`${heading}^@${name}`). Avoids `\u0000`,
 * which `CSS.escape()` replaces with `\uFFFD` during Bits UI selector lookup. */
export const CATEGORY_VALUE_SEP = '^@';

/** Non-empty sentinel `Command.Item` value for an optional clear/reset row (Bits UI ignores `""`). */
export const EMPTY_CATEGORY_VALUE = `${CATEGORY_VALUE_SEP}empty`;

export interface BuildCategoryFilterOptions {
	/** Mark multi-leaf expense entries matching their heading with `isGroup = true` (Transactions
	 * filter view, where picking a parent filters every leaf inside it). Leaf-only pickers pass
	 * `false`. */
	markParentGroups?: boolean;
}

const TOKEN_SPLIT = /[\s/&\-]+/;

export interface CategoryFilterEntry {
	/** Unique composite value for Bits UI `Command.Item`. */
	value: string;
	/** Filter label emitted to `onchange({ category })` and displayed in the list. */
	name: string;
	/** Raw group heading as returned by `/api/transactions`. */
	groupHeading: string;
	/** Localized group label shown as section heading and search-hit context. */
	groupLabel: string;
	side: CategorySide;
	/** True for multi-leaf expense parent group rows (renders muted "Group"/"Gruppo" hint). */
	isGroup: boolean;
}

export interface CategoryFilterGroup {
	id: string;
	side: CategorySide;
	heading: string;
	label: string;
	entries: CategoryFilterEntry[];
	/** Accent-folded heading aliases matched during search (localized, raw, and English side labels). */
	searchTerms: string[];
}

/** Unique `Command.Item` value for a `(heading, name)` pair so dual-side names never collide. */
export function categoryItemValue(heading: string, name: string): string {
	return `${heading}${CATEGORY_VALUE_SEP}${name}`;
}

/** Split `text` into accent-folded tokens across whitespace and `/`, `&`, `-` separators. */
export function tokenizeCategoryText(text: string): string[] {
	const folded = fold(text);
	if (!folded) return [];
	return folded.split(TOKEN_SPLIT).filter(Boolean);
}

function groupSearchTerms(side: CategorySide, heading: string, label: string): string[] {
	const candidates = [label, heading];
	if (side === 'income') candidates.push('Income');
	if (side === 'transfer') candidates.push('Transfer', 'Between accounts');
	const seen = new Set<string>();
	for (const candidate of candidates) {
		const folded = fold(candidate);
		if (folded) seen.add(folded);
	}
	return [...seen];
}

/** Normalize grouped categories into localized groups with unique item values. */
export function buildCategoryFilterGroups(
	categories: readonly Headed[],
	sideLabels: SideLabels,
	options: BuildCategoryFilterOptions = {}
): CategoryFilterGroup[] {
	const { markParentGroups = true } = options;
	const groups: CategoryFilterGroup[] = [];
	for (const raw of categories) {
		if (raw.names.length === 0) continue;
		const side = inferSide(raw);
		const label =
			side === 'income'
				? sideLabels.income
				: side === 'transfer'
					? sideLabels.transfer
					: raw.heading;
		const multiLeafExpense = markParentGroups && side === 'expenses' && raw.names.length > 1;
		groups.push({
			id: groupIdFor(side, raw.heading),
			side,
			heading: raw.heading,
			label,
			searchTerms: groupSearchTerms(side, raw.heading, label),
			entries: raw.names.map((name) => ({
				value: categoryItemValue(raw.heading, name),
				name,
				groupHeading: raw.heading,
				groupLabel: label,
				side,
				isGroup: multiLeafExpense && name === raw.heading
			}))
		});
	}
	return groups;
}

/** Whether `entryName` matches the active filter category (case-insensitive). */
export function isActiveCategory(entryName: string, current: string): boolean {
	const needle = current.trim().toLowerCase();
	return Boolean(needle) && entryName.toLowerCase() === needle;
}

/** Composite value of the first category matching `current` (case-insensitive), or `''`. */
export function findActiveCategoryValue(
	groups: readonly CategoryFilterGroup[],
	current: string
): string {
	const needle = current.trim().toLowerCase();
	if (!needle) return '';
	for (const group of groups) {
		for (const entry of group.entries) {
			if (entry.name.toLowerCase() === needle) return entry.value;
		}
	}
	return '';
}

/** Composite value of the first selectable category in taxonomy order, or `''`. */
export function firstCategoryValue(groups: readonly CategoryFilterGroup[]): string {
	return groups[0]?.entries[0]?.value ?? '';
}

function rankCategoryHit(
	foldedName: string,
	nameTokens: readonly string[],
	groupTerms: readonly string[],
	foldedQuery: string,
	queryTokens: readonly string[],
	effectiveTokens: readonly string[]
): number {
	const matchesTokenInGroup = (token: string) => groupTerms.some((term) => term.includes(token));
	if (!effectiveTokens.every((token) => foldedName.includes(token) || matchesTokenInGroup(token))) {
		return -1;
	}
	const allInName = effectiveTokens.every((token) => foldedName.includes(token));
	if (allInName) {
		if (foldedName === foldedQuery) return 0;
		if (foldedName.startsWith(foldedQuery)) return 1;
		if (
			queryTokens.length > 0 &&
			queryTokens.every((token) => nameTokens.some((word) => word.startsWith(token)))
		) {
			return 2;
		}
		return 3;
	}
	const someInName = effectiveTokens.some((token) => foldedName.includes(token));
	return someInName ? 4 : 5;
}

/** Search normalized category groups with accent-insensitive multi-word matching across 6 tiers:
 * (0) exact name -> (1) name prefix -> (2) word-start -> (3) name substring ->
 * (4) cross-field (name + group) -> (5) group-only, preserving taxonomy order within each tier. */
export function searchCategoryFilter(
	groups: readonly CategoryFilterGroup[],
	rawQuery: string
): CategoryFilterEntry[] {
	const foldedQuery = fold(rawQuery);
	if (!foldedQuery) return [];
	const queryTokens = tokenizeCategoryText(rawQuery);
	const effectiveTokens = queryTokens.length > 0 ? queryTokens : [foldedQuery];

	const tiers: CategoryFilterEntry[][] = [[], [], [], [], [], []];
	for (const group of groups) {
		for (const entry of group.entries) {
			const foldedName = fold(entry.name);
			const nameTokens = tokenizeCategoryText(entry.name);
			const tier = rankCategoryHit(
				foldedName,
				nameTokens,
				group.searchTerms,
				foldedQuery,
				queryTokens,
				effectiveTokens
			);
			if (tier >= 0) tiers[tier].push(entry);
		}
	}
	return tiers.flat();
}
