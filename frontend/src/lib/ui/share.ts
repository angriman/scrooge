// Pure bar geometry and readout metrics for percentage shares: positive, zero, clamped, and
// negative shares (debt or short options) all share one track, fill, and tabular readout style.

import { approximate, percent } from '#lib/format/number.js';
import type { Amount } from '#lib/types.js';

/** Default track bar classes shared across every percentage share readout. */
export const SHARE_TRACK_CLASS = 'block h-1.5 w-20 shrink-0 overflow-hidden rounded-mark bg-sunken';

/** Default aligned tabular-numeral readout classes shown beside the bar when `showLabel` is set. */
export const SHARE_LABEL_CLASS =
	'min-w-12 shrink-0 whitespace-nowrap text-right text-small tabular-nums';

export interface ShareMetrics {
	/** Fill width in percent of the track (`0`..`100`). */
	width: number;
	/** Whether the share is strictly below zero (e.g. debt or short options). */
	negative: boolean;
	/** Whether the share is absent or numerically zero (`0`, `0.00`, `-0.0`). */
	zero: boolean;
	/** Whether `|share|` exceeds `scale` and was capped at `100%`. */
	clamped: boolean;
	/** Formatted percentage text (`42.3%`, `−3.9%`), or `null` when `share` is `null`. */
	label: string | null;
}

/** Compute track width, sign, clamping, and formatted readout for a percentage share. */
export function computeShareMetrics(share: Amount | null, scale = 100, places = 1): ShareMetrics {
	if (share === null) {
		return { width: 0, negative: false, zero: true, clamped: false, label: null };
	}
	const value = approximate(share);
	const negative = value < 0;
	const zero = value === 0;
	const label = percent(share, places);
	if (zero || scale <= 0 || !Number.isFinite(scale)) {
		return { width: 0, negative, zero, clamped: false, label };
	}
	const raw = (Math.abs(value) / scale) * 100;
	const clamped = raw > 100;
	return {
		width: clamped ? 100 : raw,
		negative,
		zero,
		clamped,
		label
	};
}
