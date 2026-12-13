// Helpers for adding and removing month-end table currencies in Settings.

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
