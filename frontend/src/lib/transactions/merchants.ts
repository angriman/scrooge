// The merchants the Merchant chip offers: the known ones narrowed to what is typed, and the
// text typed itself when it names none of them. The names are the API's, as the merchant
// filter reads them.

import type { KnownMerchant, KnownMerchants } from '#lib/types.js';

/** A merchant offered: with its figures, or by its name alone past the first ones sent. */
export type Offered = Pick<KnownMerchant, 'name'> & Partial<KnownMerchant>;

/** Every merchant `known` names, those with figures first, in the order sent. */
export function offered(known: KnownMerchants | null): Offered[] {
	if (!known) return [];
	return [...known.merchants, ...known.others.map((name) => ({ name }))];
}

/** At most this many merchants are listed at once: typing narrows the rest. */
export const LISTED = 50;

/** `text` as names are compared: its words, in lower case, accents and spaces left out where
 * they could differ. */
export function fold(text: string): string {
	return text
		.normalize('NFD')
		.replace(/\p{Diacritic}/gu, '')
		.toLowerCase()
		.split(/\s+/)
		.filter(Boolean)
		.join(' ');
}

const TOKEN_SPLIT = /[\s/&\-]+/;

/** Split `text` into accent-folded tokens across whitespace and `/`, `&`, `-` separators. */
export function tokenizeText(text: string): string[] {
	const folded = fold(text);
	if (!folded) return [];
	return folded.split(TOKEN_SPLIT).filter(Boolean);
}

/** Whether `candidate` matches a non-empty trimmed `query` case-insensitively. */
export function matchesCaseInsensitive(candidate: string, query: string): boolean {
	const needle = query.trim().toLowerCase();
	return Boolean(needle) && candidate.toLowerCase() === needle;
}

/** Accent-insensitive multi-word search ranking items across 6 relevance tiers:
 * (0) exact name -> (1) name prefix -> (2) word-start -> (3) name substring ->
 * (4) cross-field (name + secondary terms) -> (5) secondary-only, preserving input order within
 * each tier. */
export function searchSixTier<T>(
	items: readonly T[],
	rawQuery: string,
	getName: (item: T) => string,
	getSecondaryTerms: (item: T) => readonly string[]
): T[] {
	const foldedQuery = fold(rawQuery);
	if (!foldedQuery) return [];
	const queryTokens = tokenizeText(rawQuery);
	const effectiveTokens = queryTokens.length > 0 ? queryTokens : [foldedQuery];

	const tiers: T[][] = [[], [], [], [], [], []];
	for (const item of items) {
		const rawName = getName(item);
		const foldedName = fold(rawName);
		const nameTokens = tokenizeText(rawName);
		const secondaryTerms = getSecondaryTerms(item).map(fold).filter(Boolean);
		const matchesSecondary = (token: string) => secondaryTerms.some((term) => term.includes(token));
		if (!effectiveTokens.every((token) => foldedName.includes(token) || matchesSecondary(token))) {
			continue;
		}
		if (effectiveTokens.every((token) => foldedName.includes(token))) {
			if (foldedName === foldedQuery) {
				tiers[0].push(item);
			} else if (foldedName.startsWith(foldedQuery)) {
				tiers[1].push(item);
			} else if (
				queryTokens.length > 0 &&
				queryTokens.every((token) => nameTokens.some((word) => word.startsWith(token)))
			) {
				tiers[2].push(item);
			} else {
				tiers[3].push(item);
			}
		} else {
			const someInName = effectiveTokens.some((token) => foldedName.includes(token));
			tiers[someInName ? 4 : 5].push(item);
		}
	}
	return tiers.flat();
}

/** The merchants whose name holds every word typed, as many as `most`: those whose name
 * starts with what is typed first, then those with a word that starts with its first word,
 * then the others, each in the order given (the largest first). Nothing typed: the first
 * `most`. */
export function narrow<T extends Offered>(
	merchants: readonly T[],
	typed: string,
	most = LISTED
): T[] {
	const wanted = fold(typed);
	if (!wanted) return merchants.slice(0, most);
	const words = wanted.split(' ');
	const ranked: T[][] = [[], [], []];
	for (const merchant of merchants) {
		const name = fold(merchant.name);
		if (!words.every((word) => name.includes(word))) continue;
		if (name.startsWith(wanted)) ranked[0].push(merchant);
		else if (name.split(' ').some((part) => part.startsWith(words[0]))) ranked[1].push(merchant);
		else ranked[2].push(merchant);
	}
	return ranked.flat().slice(0, most);
}

/** What is typed, offered as a merchant of its own: its spaces tidied, unless it is nothing or
 * already one of the merchants known. */
export function typedName(merchants: readonly Offered[], typed: string): string | null {
	const name = typed.trim().split(/\s+/).join(' ');
	if (!name) return null;
	const wanted = fold(name);
	return merchants.some((merchant) => fold(merchant.name) === wanted) ? null : name;
}
