// Pure encoding and transition helpers for single-select Segmented controls.
// `bits-ui` ToggleGroup in single mode uses `""` as its unselected sentinel, so option values
// are prefixed uniformly to keep an empty option value (such as Household `""`) distinct from
// deselection.

const PREFIX = 'opt:';

/** Map an option value to a non-empty ToggleGroup item key. */
export function encodeSegment(value: string): string {
	return `${PREFIX}${value}`;
}

/** Decode the next value from a ToggleGroup update, or `null` when deselected or unchanged. */
export function nextSegment<T extends string>(current: T, chosen: string): T | null {
	if (!chosen.startsWith(PREFIX)) return null;
	const decoded = chosen.slice(PREFIX.length) as T;
	return decoded === current ? null : decoded;
}
