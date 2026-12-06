// Pure selection and accessibility helpers for `RangePicker.svelte`.

export interface RangePickerSelection<T extends string> {
	/** Active preset value, or `''` when a calendar year or unlisted range is active. */
	activePreset: T | '';
	/** Active past calendar year when `value` is in `years`, else `null`. */
	activeYear: T | null;
}

/** Partition `value` into whichever sub-control owns the active state (preset pills vs Year menu). */
export function resolveRangeSelection<T extends string>(
	value: T | '',
	presets: readonly { value: T }[],
	years: readonly T[]
): RangePickerSelection<T> {
	const activePreset = presets.some((option) => option.value === value) ? (value as T) : '';
	const activeYear = value !== '' && years.includes(value as T) ? (value as T) : null;
	return { activePreset, activeYear };
}

/** Accessible label for the Year trigger that preserves the visible label in its name
 * (`Calendar year` at rest, `Calendar year: 2023` when a year is chosen). */
export function yearTriggerAria(yearLabel: string, activeYear: string | null): string {
	return activeYear ? `${yearLabel}: ${activeYear}` : yearLabel;
}
