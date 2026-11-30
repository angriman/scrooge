// What a page shows is in its address: whose figures (`owner`), in what currency, over what
// range, cut how. A link to it, the back button and a reload all show the same thing.

import { goto } from '$app/navigation';
import { page } from '$app/state';

/** An address as a page has it (`page.url`): where it is, and its query. */
export interface Address {
	readonly pathname: string;
	readonly search: string;
	readonly searchParams: { get(name: string): string | null };
}

/** The address of `url` with `changes` made to its query; `null` takes a field out. */
export function withQuery(url: Address, changes: Record<string, string | null>): string {
	const query = new URLSearchParams(url.search);
	for (const [name, value] of Object.entries(changes)) {
		if (value === null) query.delete(name);
		else query.set(name, value);
	}
	const written = query.toString();
	return url.pathname + (written ? `?${written}` : '');
}

/** The address shown: the page's, or the one a change of view put in its place without
 * loading anything again (`show` with `shallow`). */
export function here(): Address {
	return page.shallow?.url ?? page.url;
}

/** Show `url` with `changes` made to its query, where the reader is on the page. `shallow`:
 * only the address changes, for what the page already has the figures of (a range). `replace`:
 * update the current history entry instead of pushing a new one. */
export function show(
	url: Address,
	changes: Record<string, string | null>,
	{ shallow = false, replace = false }: { shallow?: boolean; replace?: boolean } = {}
): Promise<void> {
	return goto(withQuery(url, changes), { reset: false, shallow, replace });
}

/** The detail currently open in `url`'s query under `name`, or null when closed or empty. */
export function detailOf(url: Address, name: string): string | null {
	const value = url.searchParams.get(name);
	return value ? value : null;
}

/** Where opening, switching, or closing detail `name` goes; null when already at that state.
 * Switching while a detail is open replaces the history entry so Back closes the panel in
 * one step; opening from closed or closing pushes. */
export function detailNavigation(
	url: Address,
	name: string,
	value: string | null
): { href: string; replace: boolean } | null {
	const current = detailOf(url, name);
	const next = value ? value : null;
	if (current === next) return null;
	return {
		href: withQuery(url, { [name]: next }),
		replace: current !== null && next !== null
	};
}

/** Open, switch, or close detail `name` in the address without loading the page again. */
export function setDetail(
	name: string,
	value: string | null,
	url: Address = here()
): Promise<void> {
	const target = detailNavigation(url, name, value);
	if (!target) return Promise.resolve();
	return goto(target.href, { reset: false, shallow: true, replace: target.replace });
}

/** Whether the secondary data-table dialog is open in `url` (either `?table=1` or a legacy
 * `?view=table` deep link). */
export function isTableOpen(url: Address): boolean {
	return detailOf(url, 'table') === '1' || url.searchParams.get('view') === 'table';
}

/** Where opening or closing the secondary data-table dialog goes; null when already in that state.
 * Opening sets `?table=1` while preserving other query parameters (such as `?view=performance`);
 * closing removes `table` and clears any legacy `view=table`, always pushing so Back/Forward
 * reopens or closes the dialog cleanly. */
export function tableNavigation(
	url: Address,
	open: boolean
): { href: string; replace: boolean } | null {
	const current = isTableOpen(url);
	if (current === open) return null;
	if (open) {
		return {
			href: withQuery(url, { table: '1' }),
			replace: false
		};
	}
	const changes: Record<string, string | null> = { table: null };
	if (url.searchParams.get('view') === 'table') {
		changes.view = null;
	}
	return {
		href: withQuery(url, changes),
		replace: false
	};
}

/** Open or close the secondary data-table dialog in the address without reloading the page. */
export function setTableOpen(open: boolean, url: Address = here()): Promise<void> {
	const target = tableNavigation(url, open);
	if (!target) return Promise.resolve();
	return goto(target.href, { reset: false, shallow: true, replace: target.replace });
}

/** The fields of `url`'s query that `names` lists, for an API that takes them. */
export function pick(url: Address, names: readonly string[]): URLSearchParams {
	const picked = new URLSearchParams();
	for (const name of names) {
		const value = url.searchParams.get(name);
		if (value) picked.set(name, value);
	}
	return picked;
}

/** `url`'s field `name` if it is one of `allowed`, else `fallback`. */
export function oneOf<T extends string>(
	url: Address,
	name: string,
	allowed: readonly T[],
	fallback: T
): T {
	const value = url.searchParams.get(name);
	return allowed.includes(value as T) ? (value as T) : fallback;
}
