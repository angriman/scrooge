import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { encodeSegment, nextSegment } from './segmented.js';

describe('Segmented option encoding and transitions', () => {
	it('encodes empty option values to a non-empty key distinct from other values', () => {
		const emptyKey = encodeSegment('');
		expect(emptyKey).not.toBe('');
		expect(emptyKey).not.toBe(encodeSegment('Anna'));
		expect(emptyKey).not.toBe(encodeSegment('Lukas'));
		expect(encodeSegment('opt:a')).not.toBe(encodeSegment('a'));
	});

	it('allows switching back to an empty option value (Household) from a family member', () => {
		expect(nextSegment('Anna', encodeSegment(''))).toBe('');
		expect(nextSegment('Lukas', encodeSegment(''))).toBe('');
	});

	it('switches from empty option value (Household or custom range) to a named option', () => {
		expect(nextSegment('', encodeSegment('Lukas'))).toBe('Lukas');
		expect(nextSegment('', encodeSegment('ytd'))).toBe('ytd');
		expect(nextSegment('Anna', encodeSegment('Lukas'))).toBe('Lukas');
	});

	it('ignores deselection sentinel and unchanged choices so re-clicking never deselects', () => {
		expect(nextSegment('Anna', '')).toBeNull();
		expect(nextSegment('', '')).toBeNull();
		expect(nextSegment('Anna', encodeSegment('Anna'))).toBeNull();
		expect(nextSegment('', encodeSegment(''))).toBeNull();
	});

	it('round-trips values that already contain the prefix', () => {
		expect(nextSegment('opt:first', encodeSegment('opt:second'))).toBe('opt:second');
		expect(nextSegment('opt:first', encodeSegment('opt:first'))).toBeNull();
	});

	it('wires Segmented.svelte through bind:value with encodeSegment and nextSegment', () => {
		const source = readFileSync(new URL('./Segmented.svelte', import.meta.url), 'utf8');
		expect(source).toContain('bind:value={');
		expect(source).toContain('encodeSegment(value)');
		expect(source).toContain('nextSegment(value, chosen)');
		expect(source).toContain('value={encodeSegment(option.value)}');
	});
});
