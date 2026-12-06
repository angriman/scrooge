import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import { logosFetchStatus } from './logos.js';

describe('settings logos helpers', () => {
	it('formats bulk logo fetch outcomes with accurate singular/plural copy in EN and IT', () => {
		setLanguage('en');
		expect(logosFetchStatus(0, 0)).toBeNull();
		expect(logosFetchStatus(1, 0)).toBe('Fetched 1 logo.');
		expect(logosFetchStatus(3, 0)).toBe('Fetched 3 logos.');
		expect(logosFetchStatus(0, 1)).toBe('No logos found (1 tried).');
		expect(logosFetchStatus(0, 3)).toBe('No logos found (3 tried).');
		expect(logosFetchStatus(1, 1)).toBe('Fetched 1, 1 not found.');
		expect(logosFetchStatus(1, 3)).toBe('Fetched 1, 3 not found.');
		expect(logosFetchStatus(2, 1)).toBe('Fetched 2, 1 not found.');
		expect(logosFetchStatus(2, 3)).toBe('Fetched 2, 3 not found.');

		setLanguage('it');
		try {
			expect(logosFetchStatus(0, 0)).toBeNull();
			expect(logosFetchStatus(1, 0)).toBe('1 logo scaricato.');
			expect(logosFetchStatus(3, 0)).toBe('3 loghi scaricati.');
			expect(logosFetchStatus(0, 1)).toBe('Nessun logo trovato (1 provato).');
			expect(logosFetchStatus(0, 3)).toBe('Nessun logo trovato (3 provati).');
			expect(logosFetchStatus(1, 1)).toBe('1 scaricato, 1 non trovato.');
			expect(logosFetchStatus(1, 3)).toBe('1 scaricato, 3 non trovati.');
			expect(logosFetchStatus(2, 1)).toBe('2 scaricati, 1 non trovato.');
			expect(logosFetchStatus(2, 3)).toBe('2 scaricati, 3 non trovati.');
		} finally {
			setLanguage('en');
		}
	});
});
