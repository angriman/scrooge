import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	addBenchmark,
	benchmarksClearConfirmMessage,
	benchmarksStatusLabel,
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

	it('formats singular/plural benchmark status and clear confirmations in EN and IT', () => {
		setLanguage('en');
		expect(benchmarksStatusLabel(0, true)).toContain('Empty list');
		expect(benchmarksStatusLabel(1, false)).toBe('Using built-in defaults (1 ticker).');
		expect(benchmarksStatusLabel(3, false)).toBe('Using built-in defaults (3 tickers).');
		expect(benchmarksStatusLabel(1, true)).toBe('Custom list (1 ticker).');
		expect(benchmarksStatusLabel(2, true)).toBe('Custom list (2 tickers).');
		expect(benchmarksClearConfirmMessage(1)).toContain('Remove the 1 benchmark ticker');
		expect(benchmarksClearConfirmMessage(1)).not.toContain('all 1 benchmark tickers');
		expect(benchmarksClearConfirmMessage(4)).toContain('Remove all 4 benchmark tickers');

		setLanguage('it');
		try {
			expect(benchmarksStatusLabel(0, true)).toContain('Elenco vuoto');
			expect(benchmarksStatusLabel(1, false)).toBe('Valori predefiniti attivi (1 ticker).');
			expect(benchmarksStatusLabel(3, false)).toBe('Valori predefiniti attivi (3 ticker).');
			expect(benchmarksStatusLabel(1, true)).toBe('Elenco personalizzato (1 ticker).');
			expect(benchmarksStatusLabel(2, true)).toBe('Elenco personalizzato (2 ticker).');
			expect(benchmarksClearConfirmMessage(1)).toContain('l’unico ticker benchmark');
			expect(benchmarksClearConfirmMessage(4)).toContain('tutti i 4 ticker benchmark');
		} finally {
			setLanguage('en');
		}
	});
});
