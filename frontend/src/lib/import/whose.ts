// Whose statements an import is for. The header's person picker (`?owner=`) is the one place
// a person is chosen; an import belongs to one person, so on Household it asks for one.

/** Who statements can be imported for, and whose the draft loaded is (`/api/import`). */
export interface Importable {
	owners: readonly string[];
	owner: string;
}

/** The person the header chose, or the only one there is; null while the header is on
 * Household (or names nobody importable) and there are several to choose from. */
export function whoseImport(asked: string | null, staged: Importable): string | null {
	if (asked) return staged.owners.includes(asked) ? asked : null;
	return staged.owners.length > 1 ? null : staged.owner;
}
