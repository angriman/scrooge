// Helpers for managing people/owners and counterparty regex patterns in Settings.

import { send } from '#lib/api.js';
import type { ListedPerson } from '#lib/types.js';

export type RemoveBlockReason =
	'not_configured' | 'committed' | 'staged' | 'accounts' | 'default_owner';

export type PersonFormModal = { kind: 'add' } | { kind: 'edit-patterns'; person: ListedPerson };

/** Seed the pattern editor with a person's existing patterns, or a single blank row. */
export function initialPersonPatterns(patterns: readonly string[]): string[] {
	return patterns.length ? [...patterns] : [''];
}

/** POST `/api/settings/people/add` with a trimmed name and cleaned patterns. */
export function addPerson(name: string, patterns: readonly string[], token: string) {
	return send(
		'/api/settings/people/add',
		{ name: name.trim(), patterns: cleanPatterns(patterns) },
		token
	);
}

/** POST `/api/settings/people/update` with cleaned patterns for `name`. */
export function updatePersonPatterns(name: string, patterns: readonly string[], token: string) {
	return send('/api/settings/people/update', { name, patterns: cleanPatterns(patterns) }, token);
}

/** Why `person` cannot be removed from `scrooge.yaml`, or null when removal is safe. */
export function removeBlockReason(
	person: ListedPerson,
	defaultOwner: string | null,
	configuredCount: number
): RemoveBlockReason | null {
	if (!person.configured) return 'not_configured';
	if (person.committed > 0) return 'committed';
	if (person.staged > 0) return 'staged';
	if (person.accounts.length > 0) return 'accounts';
	if (defaultOwner === person.name && configuredCount > 1) return 'default_owner';
	return null;
}

/** Drop blank lines and exact duplicates while keeping pattern text and order intact. */
export function cleanPatterns(patterns: readonly string[]): string[] {
	const seen = new Set<string>();
	const cleaned: string[] = [];
	for (const pattern of patterns) {
		if (!pattern.trim() || seen.has(pattern)) continue;
		seen.add(pattern);
		cleaned.push(pattern);
	}
	return cleaned;
}

/** Build the query string for `/api/settings/people/test`. */
export function peopleTestQuery(match: string, sample: string): string {
	const params = new URLSearchParams({ match });
	if (sample) params.set('sample', sample);
	return params.toString();
}

/** Names of people currently configured in `scrooge.yaml`, preserving config order. */
export function configuredNames(people: readonly ListedPerson[]): string[] {
	return people.filter((person) => person.configured).map((person) => person.name);
}
