import { isHttpError } from '@sveltejs/kit';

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

/** What is staged, and for whom: the person the header chose, or the first importable one while
 * a person is to be chosen. The header can name someone the config does not import for, which
 * `/api/import` refuses (400): the page then asks for a person rather than failing. */
export async function stagedFor<T extends Importable>(
	asked: string | null,
	load: (owner: string | null) => Promise<T>
): Promise<{ staged: T; whose: string | null }> {
	let staged: T;
	try {
		staged = await load(asked || null);
	} catch (failure) {
		if (!asked || !isHttpError(failure, 400)) throw failure;
		staged = await load(null);
	}
	return { staged, whose: whoseImport(asked, staged) };
}
