// Pure helpers for the unstacked portfolio performance line chart.

export interface PerformanceYDomainInput {
	/** Total series values (used when no breakdown parts are active). */
	line: readonly number[];
	/** Visible breakdown series (empty in Total mode or when all slices are hidden). */
	parts: readonly { values: readonly number[] }[];
	/** Optional benchmark overlay series. */
	overlays?: readonly { numbers: readonly number[] }[];
	/** Inclusive start index into each series. */
	firstIndex: number;
	/** Inclusive end index into each series. */
	lastIndex: number;
}

/**
 * Compute an unstacked Y domain covering 0, the visible total line, every visible slice, and any
 * compared benchmark overlays over `[firstIndex, lastIndex]`.
 *
 * Unlike `stackDiverging` in the Net Worth chart, slices are plotted on the same Y axis rather than
 * stacked, so the envelope is the min/max across individual series rather than the sum of positives
 * or negatives. Returns `[-1, 1]` when all values sit at zero so the zero rule stays centered.
 */
export function performanceYDomain({
	line,
	parts,
	overlays = [],
	firstIndex,
	lastIndex
}: PerformanceYDomainInput): [number, number] | undefined {
	if (!line.length || lastIndex < firstIndex) return undefined;

	const start = Math.max(0, firstIndex);
	const end = Math.min(line.length - 1, lastIndex);
	if (end < start) return undefined;

	let low = 0;
	let high = 0;
	let hasFinite = false;

	const include = (value: number | undefined) => {
		if (value === undefined || !Number.isFinite(value)) return;
		hasFinite = true;
		if (value < low) low = value;
		if (value > high) high = value;
	};

	for (let idx = start; idx <= end; ++idx) {
		include(line[idx]);
		for (const part of parts) {
			include(part.values[idx]);
		}
		for (const overlay of overlays) {
			include(overlay.numbers[idx]);
		}
	}

	if (!hasFinite || !Number.isFinite(low) || !Number.isFinite(high)) return undefined;
	if (Math.abs(high - low) < 1e-6 && Math.abs(high) < 1e-6) return [-1, 1];

	const pad = (high - low) * 0.05 || Math.abs(high) * 0.05 || 1;
	return [low - pad, high + pad];
}
