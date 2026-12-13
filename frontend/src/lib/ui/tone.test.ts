import { describe, expect, it } from 'vitest';
import { amountTone, directionTone } from './tone.js';

describe('directionTone', () => {
	it('maps rounded figure direction to gain, loss, or secondary text classes', () => {
		expect(directionTone('12.40')).toBe('text-gain');
		expect(directionTone('-12.40')).toBe('text-loss');
		expect(directionTone('0')).toBe('text-ink-secondary');
		expect(directionTone(null)).toBe('text-ink-secondary');
		expect(directionTone('-0.4', 0)).toBe('text-ink-secondary');
		expect(directionTone('-0.4', 1)).toBe('text-loss');
		expect(directionTone('0.004', 2)).toBe('text-ink-secondary');
		expect(directionTone('0.006', 2)).toBe('text-gain');
	});
});

describe('amountTone', () => {
	it('mutes transfers and internals, leaves outflows neutral ink, and highlights inflows', () => {
		expect(amountTone({ kind: 'transfer', amount: '100.00' })).toBe('text-ink-secondary');
		expect(amountTone({ kind: 'transfer', amount: '-100.00' })).toBe('text-ink-secondary');
		expect(amountTone({ kind: 'internal', amount: '50.00' })).toBe('text-ink-secondary');
		expect(amountTone({ kind: 'spending', amount: '-42.50' })).toBe('text-ink');
		expect(amountTone({ kind: 'income', amount: '1200.00' })).toBe('text-gain');
		expect(amountTone({ kind: 'dividend', amount: '15.00' })).toBe('text-gain');
	});
});
