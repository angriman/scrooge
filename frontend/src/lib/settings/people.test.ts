import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { ListedPerson } from '#lib/types.js';
import PersonFormDialogs from './PersonFormDialogs.svelte';
import PersonPatternsEditor from './PersonPatternsEditor.svelte';
import {
	addPerson,
	cleanPatterns,
	configuredNames,
	initialPersonPatterns,
	peopleTestQuery,
	removeBlockReason,
	updatePersonPatterns
} from './people.js';

const person = (overrides: Partial<ListedPerson> = {}): ListedPerson => ({
	name: 'Clara',
	patterns: [],
	committed: 0,
	staged: 0,
	configured: true,
	accounts: [],
	...overrides
});

afterEach(() => {
	setLanguage('en');
	vi.restoreAllMocks();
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

	it('seeds pattern editor rows with a copy of existing patterns or one blank row', () => {
		const original = ['LUKAS MULLER', 'MULLER L\\.'];
		const seeded = initialPersonPatterns(original);
		expect(seeded).toEqual(original);
		expect(seeded).not.toBe(original);
		expect(initialPersonPatterns([])).toEqual(['']);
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

	it('posts trimmed add-person and cleaned edit-patterns payloads to the settings API', async () => {
		const fetchSpy = vi
			.spyOn(globalThis, 'fetch')
			.mockResolvedValueOnce(
				new Response(JSON.stringify({}), {
					status: 200,
					headers: { 'content-type': 'application/json' }
				})
			)
			.mockResolvedValueOnce(
				new Response(JSON.stringify({ errors: ['Invalid regex.'] }), {
					status: 400,
					headers: { 'content-type': 'application/json' }
				})
			);

		const addRes = await addPerson('  Anna  ', ['ANNA', '', '  ', 'ANNA', 'MEIER'], 'tok-p');
		expect(addRes.ok).toBe(true);
		expect(fetchSpy).toHaveBeenNthCalledWith(
			1,
			'/api/settings/people/add',
			expect.objectContaining({
				method: 'POST',
				headers: { 'content-type': 'application/json', 'x-token': 'tok-p' },
				body: JSON.stringify({ name: 'Anna', patterns: ['ANNA', 'MEIER'] })
			})
		);

		const editRes = await updatePersonPatterns('Lukas', ['[unclosed', ''], 'tok-p');
		expect(editRes.ok).toBe(false);
		expect(editRes.sent.errors).toEqual(['Invalid regex.']);
		expect(fetchSpy).toHaveBeenNthCalledWith(
			2,
			'/api/settings/people/update',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({ name: 'Lukas', patterns: ['[unclosed'] })
			})
		);
	});
});

describe('PersonFormDialogs and PersonPatternsEditor SSR rendering', () => {
	it('mounts PersonFormDialogs safely in SSR across closed, add, and edit-patterns modes in EN and IT', () => {
		const target = person({ name: 'Lukas', patterns: ['LUKAS MULLER'] });
		for (const lang of ['en', 'it'] as const) {
			setLanguage(lang);
			expect(() =>
				render(PersonFormDialogs, {
					props: {
						modal: null,
						editable: true,
						token: 'tok',
						onclose: () => {},
						onsaved: async () => {}
					}
				})
			).not.toThrow();

			expect(() =>
				render(PersonFormDialogs, {
					props: {
						modal: { kind: 'add' },
						editable: true,
						token: 'tok',
						onclose: () => {},
						onsaved: async () => {}
					}
				})
			).not.toThrow();

			expect(() =>
				render(PersonFormDialogs, {
					props: {
						modal: { kind: 'edit-patterns', person: target },
						editable: true,
						token: 'tok',
						onclose: () => {},
						onsaved: async () => {}
					}
				})
			).not.toThrow();
		}
	});

	it('renders PersonPatternsEditor rows with localized labels in EN and IT', () => {
		const enHtml = render(PersonPatternsEditor, {
			props: {
				patterns: ['LUKAS MULLER', 'MULLER L\\.'],
				token: 'tok'
			}
		}).body;
		expect(enHtml).toContain('Counterparty patterns');
		expect(enHtml).toContain('LUKAS MULLER');
		expect(enHtml).toContain('MULLER L\\.');
		expect(enHtml).toContain('Add pattern');

		setLanguage('it');
		const itHtml = render(PersonPatternsEditor, {
			props: {
				patterns: ['LUKAS MULLER'],
				token: 'tok'
			}
		}).body;
		expect(itHtml).toContain('LUKAS MULLER');
		expect(itHtml).toContain('Aggiungi pattern');
	});

	it('preserves dialog focus restoration, busy dismissal lock, validation, and alert errors in PersonFormDialogs', () => {
		const source = readFileSync(new URL('./PersonFormDialogs.svelte', import.meta.url), 'utf8');
		expect(source).toContain('dismissible={!busy}');
		expect(source).toContain('{returnFocus}');
		expect(source).toContain('role="alert"');
		expect(source).toContain('maxlength="60"');
		expect(source).toContain("t('settings.peopleAddDialogTitle')");
		expect(source).toContain("t('settings.peopleEditPatternsTitle'");
		expect(source).toContain('addPerson(');
		expect(source).toContain('updatePersonPatterns(');
	});
});
