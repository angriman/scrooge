// Helpers for ordering, adding, and removing month-end table currencies in Settings.

/** Move the currency at `index` one slot up (-1) or down (+1), returning a new list. */
export function moveCurrency(list: readonly string[], index: number, delta: -1 | 1): string[] {
	const target = index + delta;
	if (index < 0 || index >= list.length || target < 0 || target >= list.length) {
		return [...list];
	}
	const next = [...list];
	[next[index], next[target]] = [next[target], next[index]];
	return next;
}

/** Remove `code` from `list`, refusing to remove the last remaining currency. */
export function removeCurrency(list: readonly string[], code: string): string[] {
	if (list.length <= 1) return [...list];
	return list.filter((item) => item !== code);
}

/** Append `code` to `list` if valid and not already present. */
export function addCurrency(list: readonly string[], code: string): string[] {
	const normalized = code.trim().toUpperCase();
	if (!normalized || list.includes(normalized)) return [...list];
	return [...list, normalized];
}

/** Offered currencies that are not yet in `selected`. */
export function availableCurrencies(
	offered: readonly string[],
	selected: readonly string[]
): string[] {
	const chosen = new Set(selected);
	return offered.filter((code) => !chosen.has(code));
}
