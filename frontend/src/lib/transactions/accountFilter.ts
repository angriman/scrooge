// Pure helpers for the Transactions Account filter chip: multi-currency group normalization,
// CSS.escape-safe Command.Item composite values, auto-expansion for active sub-accounts, and
// accent-insensitive multi-word search across parents and currency sub-accounts.

import type { AccountGroup } from '#lib/types.js';
import { fold, tokenizeText } from './merchants.js';

/** Separator used to build unique `Command.Item` values. Avoids `\u0000`, which `CSS.escape()`
 * replaces with `\uFFFD` during Bits UI selector lookup. */
export const ACCOUNT_VALUE_SEP = '^@';

export interface AccountFilterEntry {
	/** Unique composite value for Bits UI `Command.Item`. */
	value: string;
	/** Account or parent group name emitted to `onchange({ account })`. */
	name: string;
	/** Parent multi-currency group name for sub-accounts; `null` for top-level accounts/groups. */
	parentName: string | null;
	/** Number of distinct currency sub-accounts when >= 2; `0` otherwise. */
	currencyCount: number;
	/** True when this entry is a currency sub-account under a multi-currency parent. */
	isSubAccount: boolean;
}

/** Unique `Command.Item` value for a top-level account or multi-currency parent group. */
export function accountParentValue(groupName: string): string {
	return `group${ACCOUNT_VALUE_SEP}${groupName}`;
}

/** Unique `Command.Item` value for a currency sub-account under `groupName`. */
export function accountPartValue(groupName: string, partName: string): string {
	return `part${ACCOUNT_VALUE_SEP}${groupName}${ACCOUNT_VALUE_SEP}${partName}`;
}

/** Distinct sub-accounts of a multi-currency `group`, excluding empty strings and duplicates of
 * `group.name`. Standalone accounts (`parts.length <= 1`) return `[]`. */
export function subAccountsFor(group: AccountGroup): string[] {
	if (group.parts.length <= 1) return [];
	const seen = new Set<string>();
	const subs: string[] = [];
	for (const part of group.parts) {
		if (!part || part === group.name || seen.has(part)) continue;
		seen.add(part);
		subs.push(part);
	}
	return subs;
}

/** Flatten grouped accounts into searchable entries: each parent group followed by its distinct
 * currency sub-accounts in group order. */
export function buildAccountFilterEntries(groups: readonly AccountGroup[]): AccountFilterEntry[] {
	const entries: AccountFilterEntry[] = [];
	for (const group of groups) {
		if (!group.name) continue;
		const subs = subAccountsFor(group);
		entries.push({
			value: accountParentValue(group.name),
			name: group.name,
			parentName: null,
			currencyCount: subs.length > 1 ? subs.length : 0,
			isSubAccount: false
		});
		for (const part of subs) {
			entries.push({
				value: accountPartValue(group.name, part),
				name: part,
				parentName: group.name,
				currencyCount: 0,
				isSubAccount: true
			});
		}
	}
	return entries;
}

/** Whether `accountName` matches the active filter account (case-insensitive). */
export function isActiveAccount(accountName: string, current: string): boolean {
	const needle = current.trim().toLowerCase();
	return Boolean(needle) && accountName.toLowerCase() === needle;
}

/** Parent group name when `current` is an active currency sub-account, or `null` otherwise. */
export function parentGroupForAccount(
	groups: readonly AccountGroup[],
	current: string
): string | null {
	const needle = current.trim().toLowerCase();
	if (!needle) return null;
	for (const group of groups) {
		if (!group.name || group.name.toLowerCase() === needle) continue;
		if (subAccountsFor(group).some((part) => part.toLowerCase() === needle)) {
			return group.name;
		}
	}
	return null;
}

/** Initial expanded-group map: expands the parent group when `current` is one of its sub-accounts
 * so both SSR and initial mount reveal the active selection immediately. */
export function initialExpandedAccountGroups(
	groups: readonly AccountGroup[],
	current: string
): Record<string, boolean> {
	const parent = parentGroupForAccount(groups, current);
	return parent ? { [parent]: true } : {};
}

/** Composite value of the active account or sub-account matching `current`, or `''`. */
export function findActiveAccountValue(groups: readonly AccountGroup[], current: string): string {
	const needle = current.trim().toLowerCase();
	if (!needle) return '';
	for (const group of groups) {
		if (!group.name) continue;
		if (group.name.toLowerCase() === needle) return accountParentValue(group.name);
		for (const part of subAccountsFor(group)) {
			if (part.toLowerCase() === needle) return accountPartValue(group.name, part);
		}
	}
	return '';
}

/** Composite value of the first selectable account in group order, or `''`. */
export function firstAccountValue(groups: readonly AccountGroup[]): string {
	for (const group of groups) {
		if (group.name) return accountParentValue(group.name);
	}
	return '';
}

function rankAccountHit(
	foldedName: string,
	nameTokens: readonly string[],
	foldedParent: string,
	foldedQuery: string,
	queryTokens: readonly string[],
	effectiveTokens: readonly string[]
): number {
	const matchesParent = (token: string) => Boolean(foldedParent) && foldedParent.includes(token);
	if (!effectiveTokens.every((token) => foldedName.includes(token) || matchesParent(token))) {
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

/** Search normalized account entries with accent-insensitive multi-word matching across 6 tiers:
 * (0) exact name -> (1) name prefix -> (2) word-start -> (3) name substring ->
 * (4) cross-field (part + parentName) -> (5) parent-only, preserving group order within each tier. */
export function searchAccountFilter(
	entries: readonly AccountFilterEntry[],
	rawQuery: string
): AccountFilterEntry[] {
	const foldedQuery = fold(rawQuery);
	if (!foldedQuery) return [];
	const queryTokens = tokenizeText(rawQuery);
	const effectiveTokens = queryTokens.length > 0 ? queryTokens : [foldedQuery];

	const tiers: AccountFilterEntry[][] = [[], [], [], [], [], []];
	for (const entry of entries) {
		const foldedName = fold(entry.name);
		const nameTokens = tokenizeText(entry.name);
		const foldedParent = entry.parentName ? fold(entry.parentName) : '';
		const tier = rankAccountHit(
			foldedName,
			nameTokens,
			foldedParent,
			foldedQuery,
			queryTokens,
			effectiveTokens
		);
		if (tier >= 0) tiers[tier].push(entry);
	}
	return tiers.flat();
}
