import { describe, expect, it } from 'vitest';
import type { ListedPerson } from '#lib/types.js';
import { cleanPatterns, configuredNames, peopleTestQuery, removeBlockReason } from './people.js';

const person = (overrides: Partial<ListedPerson> = {}): ListedPerson => ({
	name: 'Clara',
	patterns: [],
	committed: 0,
	staged: 0,
	configured: true,
	accounts: [],
	...overrides
});

describe('people settings helpers', () => {
	it('reports exact safeguard reasons preventing removal', () => {
		expect(removeBlockReason(person({ configured: false }), null, 1)).toBe('not_configured');
		expect(removeBlockReason(person({ committed: 2 }), null, 2)).toBe('committed');
		expect(removeBlockReason(person({ staged: 1 }), null, 2)).toBe('staged');
		expect(
			removeBlockReason(
				person({
					accounts: [{ name: 'Cash', source: null, label: null, parts: ['Cash'], closed: null }]
				}),
				null,
				2
			)
		).toBe('accounts');
		expect(removeBlockReason(person({ name: 'Lukas' }), 'Lukas', 2)).toBe('default_owner');
		// Sole remaining owner with zero DB usage can be removed cleanly.
		expect(removeBlockReason(person({ name: 'Lukas' }), 'Lukas', 1)).toBeNull();
		expect(removeBlockReason(person({ name: 'Clara' }), 'Lukas', 2)).toBeNull();
	});

	it('cleans blank and duplicate patterns while keeping Python regex syntax intact', () => {
		expect(cleanPatterns(['(?m)^ANNA$', '', '  ', 'ANNA MEIER', '(?m)^ANNA$'])).toEqual([
			'(?m)^ANNA$',
			'ANNA MEIER'
		]);
	});

	it('builds pattern test queries and filters configured owner names', () => {
		expect(peopleTestQuery('ANNA', '')).toBe('match=ANNA');
		expect(peopleTestQuery('ANNA', 'Transfer to Anna')).toBe('match=ANNA&sample=Transfer+to+Anna');
		expect(
			configuredNames([
				person({ name: 'Lukas', configured: true }),
				person({ name: 'Legacy', configured: false }),
				person({ name: 'Anna', configured: true })
			])
		).toEqual(['Lukas', 'Anna']);
	});
});
