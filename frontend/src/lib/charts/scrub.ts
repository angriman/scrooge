// Shared chart interaction and axis ceiling helpers: keyboard scrubbing, nearest-X pointer
// hit-testing, and clean power-of-ten Y-axis ceilings.

/** Next focused index for keyboard scrubbing on a chart of `length` points. Returns `undefined`
 * for unhandled keys, `null` on Escape, or the target index. When `current` is null and `fallback`
 * is provided, ArrowLeft/ArrowRight step from `fallback`; otherwise ArrowLeft starts at the last
 * point and ArrowRight starts at the first. */
export function resolveScrubIndex(
	key: string,
	current: number | null,
	length: number,
	fallback?: number
): number | null | undefined {
	if (length <= 0) return undefined;
	switch (key) {
		case 'ArrowLeft': {
			const start = current ?? fallback;
			return start === undefined ? length - 1 : Math.max(0, start - 1);
		}
		case 'ArrowRight': {
			const start = current ?? fallback;
			return start === undefined ? 0 : Math.min(length - 1, start + 1);
		}
		case 'Home':
			return 0;
		case 'End':
			return length - 1;
		case 'Escape':
			return null;
		default:
			return undefined;
	}
}

/** Index of the coordinate or point in `xs` closest horizontally to `x`, or `null` when empty. */
export function nearestXIndex(
	xs: readonly number[] | readonly { readonly x: number }[],
	x: number
): number | null {
	if (!xs.length) return null;
	const xAt = (i: number) => {
		const item = xs[i];
		return typeof item === 'number' ? item : item.x;
	};
	let best = 0;
	let distance = Math.abs(xAt(0) - x);
	for (let i = 1; i < xs.length; i++) {
		const candidate = Math.abs(xAt(i) - x);
		if (candidate < distance) {
			best = i;
			distance = candidate;
		}
	}
	return best;
}

export const DEFAULT_CEILING_STEPS = [1, 2, 2.5, 5, 10] as const;
export const FINE_CEILING_STEPS = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10] as const;

export interface NiceCeilingOptions {
	steps?: readonly number[];
	zeroFallback?: number;
	integer?: boolean;
}

/** Round `maxVal` up to a clean power-of-ten multiple for chart Y-axis ceilings. */
export function niceCeiling(maxVal: number, options: NiceCeilingOptions = {}): number {
	const { steps = DEFAULT_CEILING_STEPS, zeroFallback = 0, integer = false } = options;
	if (!Number.isFinite(maxVal) || maxVal <= 0) return zeroFallback;
	const magnitude = 10 ** Math.floor(Math.log10(maxVal));
	const normalized = maxVal / magnitude;
	const step = steps.find((candidate) => normalized <= candidate) ?? 10;
	const scaled = step * magnitude;
	return integer ? Math.ceil(scaled) : Number(scaled.toPrecision(6));
}
