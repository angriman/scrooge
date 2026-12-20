// Pure selection and accessibility helpers for `RangePicker.svelte`.

import type { StepMode, StepOption } from './rangeStepper.js';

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

export interface RangePickerCustom {
	/** Whether a custom `from`/`to` range is currently active. */
	active: boolean;
	/** Active URL `from` bound (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or `''`). */
	from: string;
	/** Active URL `to` bound (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or `''`). */
	to: string;
	/** Reference ISO day (`YYYY-MM-DD`) for the calendar's default visible month and year window. */
	today: string;
	/** Formatted span shown on the active trigger (e.g. `Jul 2025`, `1 Aug – 30 Nov 2025`). */
	label?: string | null;
	/** Optional accessible base label (defaults to `t('range.customAria')`). */
	ariaLabel?: string;
	/** Optional accessible label for the one-click reset button (defaults to `t('range.resetCustomAria')`). */
	resetAriaLabel?: string;
	/** Apply chosen custom bounds and close the popover. */
	onapply: (changes: { from: string | null; to: string | null }) => void;
	/** Reset the active custom range back to a preset in one click. */
	onreset?: () => void;
}

export interface RangePickerStepper {
	/** Compact label for the currently viewed window (e.g. `Nov 2026`, `Jun–Nov 2026`, `2025`). */
	label: string;
	/** Accessible label for the Previous button. */
	prevAriaLabel: string;
	/** Accessible label for the Next button. */
	nextAriaLabel: string;
	/** Whether stepping backward is enabled. */
	canPrev: boolean;
	/** Whether stepping forward is enabled. */
	canNext: boolean;
	/** Disable the entire stepper cluster. */
	disabled?: boolean;
	/** Whether to show the step-size toggle (`full` vs `1M`). */
	showStepToggle: boolean;
	/** Currently active step size. */
	stepMode: StepMode;
	/** Step-size segmented options (two options when toggle is shown). */
	stepOptions: readonly StepOption[];
	/** Step backward one unit. */
	onprev: () => void;
	/** Step forward one unit. */
	onnext: () => void;
	/** Switch between full-window and 1-month stepping. */
	onstepmodechange: (mode: StepMode) => void;
}

/** Accessible label for the Year trigger that preserves the visible label in its name
 * (`Calendar year` at rest, `Calendar year: 2023` when a year is chosen). */
export function yearTriggerAria(yearLabel: string, activeYear: string | null): string {
	return activeYear ? `${yearLabel}: ${activeYear}` : yearLabel;
}

/** Accessible label for the Custom range trigger preserving the visible text in its name
 * (`Custom range` at rest, `Custom range: 1 Aug – 30 Nov 2025` when active). */
export function customTriggerAria(customLabel: string, activeLabel: string | null): string {
	return activeLabel ? `${customLabel}: ${activeLabel}` : customLabel;
}
