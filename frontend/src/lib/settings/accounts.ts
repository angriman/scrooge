// Pure helpers for Settings -> Accounts (frozen accounts and account labels).

import type { AccountLabelEntry, BookedAccountInfo, FrozenAccountEntry } from '#lib/types.js';

export function frozenKey(entry: FrozenAccountEntry): string {
	return `${entry.owner ?? '*'}::${entry.account}`;
}

export function sameFrozen(a: FrozenAccountEntry, b: FrozenAccountEntry): boolean {
	return a.account === b.account && (a.owner ?? null) === (b.owner ?? null);
}

/** Whether a booked `(owner, account)` row is covered by the configured `frozen` list
 * (either via an owner-scoped entry or a bare global account name). */
export function isBookedFrozen(
	frozen: readonly FrozenAccountEntry[],
	owner: string,
	account: string
): boolean {
	return frozen.some(
		(entry) => entry.account === account && (entry.owner === null || entry.owner === owner)
	);
}

export function addFrozenEntry(
	current: readonly FrozenAccountEntry[],
	account: string,
	owner: string | null
): FrozenAccountEntry[] {
	const cleanedAccount = account.trim();
	const cleanedOwner = owner?.trim() || null;
	if (!cleanedAccount) return [...current];
	const next: FrozenAccountEntry = { account: cleanedAccount, owner: cleanedOwner };
	if (current.some((entry) => sameFrozen(entry, next))) return [...current];
	return [...current, next];
}

export function removeFrozenEntry(
	current: readonly FrozenAccountEntry[],
	target: FrozenAccountEntry
): FrozenAccountEntry[] {
	return current.filter((entry) => !sameFrozen(entry, target));
}

/** Toggle a specific booked `(owner, account)` in `frozen`:
 * - If covered by an exact `{owner, account}` entry, removes that entry.
 * - If covered by a bare global `{account, owner: null}` entry, removes the bare entry.
 * - Otherwise appends `{account, owner}`. */
export function toggleBookedFrozen(
	current: readonly FrozenAccountEntry[],
	owner: string,
	account: string
): FrozenAccountEntry[] {
	const exact = current.find((entry) => entry.account === account && entry.owner === owner);
	if (exact) return removeFrozenEntry(current, exact);
	const bare = current.find((entry) => entry.account === account && entry.owner === null);
	if (bare) return removeFrozenEntry(current, bare);
	return addFrozenEntry(current, account, owner);
}

/** Distinct exact `accounts.name` suggestions (excluding always-frozen pension accounts). */
export function suggestedAccountNames(accounts: readonly BookedAccountInfo[]): string[] {
	const seen = new Set<string>();
	const names: string[] = [];
	for (const acct of accounts) {
		if (acct.always_frozen) continue;
		if (!seen.has(acct.name)) {
			seen.add(acct.name);
			names.push(acct.name);
		}
	}
	return names;
}

export function upsertAccountLabel(
	current: readonly AccountLabelEntry[],
	accountId: string,
	label: string,
	previousAccountId: string | null = null
): AccountLabelEntry[] {
	const cleanedId = accountId.trim();
	const cleanedLabel = label.trim();
	if (!cleanedId || !cleanedLabel) return [...current];
	if (previousAccountId === null) {
		if (current.some((item) => item.account_id === cleanedId)) return [...current];
		return [...current, { account_id: cleanedId, label: cleanedLabel }];
	}
	return current.map((item) =>
		item.account_id === previousAccountId ? { account_id: cleanedId, label: cleanedLabel } : item
	);
}

export function removeAccountLabel(
	current: readonly AccountLabelEntry[],
	accountId: string
): AccountLabelEntry[] {
	return current.filter((item) => item.account_id !== accountId);
}
