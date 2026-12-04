import { describe, expect, it } from 'vitest';
import { whoseImport } from './whose.js';

describe('whoseImport', () => {
	const two = { owners: ['Alba', 'Bruno'], owner: 'Alba' };

	it('follows the person chosen in the header', () => {
		expect(whoseImport('Bruno', { ...two, owner: 'Bruno' })).toBe('Bruno');
		expect(whoseImport('Alba', two)).toBe('Alba');
	});

	it('asks for a person on Household when there are several', () => {
		expect(whoseImport(null, two)).toBeNull();
		expect(whoseImport('', two)).toBeNull();
	});

	it('asks for a person when the header names nobody importable', () => {
		expect(whoseImport('Carla', two)).toBeNull();
	});

	it('takes the only person there is without asking', () => {
		const one = { owners: ['Alba'], owner: 'Alba' };
		expect(whoseImport(null, one)).toBe('Alba');
		expect(whoseImport('Alba', one)).toBe('Alba');
	});
});
