import { describe, expect, it } from 'vitest';
import {
	addBenchmark,
	matchesDefaults,
	missingDefaults,
	moveBenchmark,
	normalizeTicker,
	removeBenchmark
} from './benchmarks.js';

describe('settings benchmarks helpers', () => {
	it('normalizes, adds, deduplicates, and rejects invalid whitespace tickers', () => {
		expect(normalizeTicker(' vwrl.l ')).toBe('VWRL.L');
		expect(addBenchmark(['VT'], ' ^gspc ')).toEqual(['VT', '^GSPC']);
		expect(addBenchmark(['VT', 'BRK-B'], 'brk-b')).toEqual(['VT', 'BRK-B']);
		expect(addBenchmark(['VT'], 'BAD TICKER')).toEqual(['VT']);
		expect(addBenchmark(['VT'], '   ')).toEqual(['VT']);
	});

	it('reorders and removes benchmarks including emptying the list', () => {
		expect(moveBenchmark(['VT', 'VOO', 'QQQ'], 2, -1)).toEqual(['VT', 'QQQ', 'VOO']);
		expect(moveBenchmark(['VT', 'VOO'], 0, -1)).toEqual(['VT', 'VOO']);
		expect(moveBenchmark(['VT', 'VOO'], 1, 1)).toEqual(['VT', 'VOO']);
		expect(removeBenchmark(['VT'], 'VT')).toEqual([]);
	});

	it('computes missing defaults and default equality', () => {
		const defaults = ['VT', 'VOO', 'QQQ'];
		expect(missingDefaults(defaults, ['VT', '^GSPC'])).toEqual(['VOO', 'QQQ']);
		expect(matchesDefaults(['VT', 'VOO', 'QQQ'], defaults)).toBe(true);
		expect(matchesDefaults(['VOO', 'VT', 'QQQ'], defaults)).toBe(false);
		expect(matchesDefaults([], defaults)).toBe(false);
	});
});
