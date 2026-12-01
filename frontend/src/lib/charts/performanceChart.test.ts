import { describe, expect, it } from 'vitest';
import { performanceYDomain } from './performanceChart.js';

describe('performanceYDomain', () => {
	it('computes unstacked bounds across crossing-zero slices instead of stacking positives', () => {
		// Individual parts reach +400 and -300, total reaches +500; stacked positive sum would be +700.
		const domain = performanceYDomain({
			line: [0, 200, 500, 150],
			parts: [
				{ values: [0, 300, 400, -100] },
				{ values: [0, -100, 300, 250] },
				{ values: [0, 0, -200, -300] }
			],
			firstIndex: 0,
			lastIndex: 3
		});

		expect(domain).toEqual([-340, 540]);
	});

	it('includes zero even when all series are strictly positive or strictly negative', () => {
		const positive = performanceYDomain({
			line: [100, 200],
			parts: [{ values: [100, 200] }],
			firstIndex: 0,
			lastIndex: 1
		});
		expect(positive).toEqual([-10, 210]);

		const negative = performanceYDomain({
			line: [-100, -200],
			parts: [{ values: [-100, -200] }],
			firstIndex: 0,
			lastIndex: 1
		});
		expect(negative).toEqual([-210, 10]);
	});

	it('falls back to [-1, 1] when all visible values sit at zero', () => {
		expect(
			performanceYDomain({
				line: [0, 0, 0],
				parts: [{ values: [0, 0, 0] }],
				firstIndex: 0,
				lastIndex: 2
			})
		).toEqual([-1, 1]);

		// All slices hidden -> parts empty and line is all zeros.
		expect(
			performanceYDomain({
				line: [0, 0, 0],
				parts: [],
				firstIndex: 0,
				lastIndex: 2
			})
		).toEqual([-1, 1]);
	});

	it('handles Total mode with no parts and expands for benchmark overlays', () => {
		const totalOnly = performanceYDomain({
			line: [0, 150, -50],
			parts: [],
			firstIndex: 0,
			lastIndex: 2
		});
		expect(totalOnly).toEqual([-60, 160]);

		const withOverlay = performanceYDomain({
			line: [0, 150, -50],
			parts: [],
			overlays: [{ numbers: [0, 400, 200] }],
			firstIndex: 0,
			lastIndex: 2
		});
		expect(withOverlay).toEqual([-72.5, 422.5]);
	});

	it('respects the visible index window and rescales when large slices are hidden', () => {
		const windowed = performanceYDomain({
			line: [1000, 10, 20, -1000],
			parts: [{ values: [1000, 10, 20, -1000] }],
			firstIndex: 1,
			lastIndex: 2
		});
		expect(windowed).toEqual([-1, 21]);

		const afterHiding = performanceYDomain({
			line: [0, 40, 80],
			parts: [{ values: [0, 40, 80] }],
			firstIndex: 0,
			lastIndex: 2
		});
		expect(afterHiding).toEqual([-4, 84]);
	});

	it('returns undefined for empty series or inverted index bounds', () => {
		expect(
			performanceYDomain({
				line: [],
				parts: [],
				firstIndex: 0,
				lastIndex: 0
			})
		).toBeUndefined();

		expect(
			performanceYDomain({
				line: [0, 10],
				parts: [],
				firstIndex: 2,
				lastIndex: 1
			})
		).toBeUndefined();
	});
});
