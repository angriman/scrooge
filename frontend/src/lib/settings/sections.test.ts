import { describe, expect, it } from 'vitest';
import {
	DEFAULT_SECTION,
	SETTINGS_GROUPS,
	SETTINGS_SECTIONS,
	activeSection,
	sectionByKey
} from './sections.js';

describe('settings sections', () => {
	it('lists all ten subpages in order', () => {
		expect(SETTINGS_SECTIONS.map((section) => section.key)).toEqual([
			'categories',
			'rules',
			'people',
			'accounts',
			'currencies',
			'benchmarks',
			'instruments',
			'logos',
			'appearance',
			'system'
		]);
		expect(SETTINGS_SECTIONS.map((section) => section.path)).toEqual([
			'/settings/categories',
			'/settings/rules',
			'/settings/people',
			'/settings/accounts',
			'/settings/currencies',
			'/settings/benchmarks',
			'/settings/instruments',
			'/settings/logos',
			'/settings/appearance',
			'/settings/system'
		]);
	});

	it('matches active section with or without /app base and trailing slash', () => {
		expect(activeSection('/app/settings/categories', '/app')).toBe('categories');
		expect(activeSection('/app/settings/rules/', '/app')).toBe('rules');
		expect(activeSection('/app/settings/people', '/app/')).toBe('people');
		expect(activeSection('/app/settings/accounts', '/app')).toBe('accounts');
		expect(activeSection('/settings/currencies')).toBe('currencies');
		expect(activeSection('/app/settings/benchmarks/', '/app')).toBe('benchmarks');
		expect(activeSection('/settings/instruments')).toBe('instruments');
		expect(activeSection('/app/settings/logos')).toBe('logos');
		expect(activeSection('/app/settings/appearance', '/app')).toBe('appearance');
		expect(activeSection('/settings/appearance')).toBe('appearance');
		expect(activeSection('/app/settings/system', '/app')).toBe('system');
		expect(activeSection('/settings/system/')).toBe('system');
		expect(DEFAULT_SECTION).toBe('appearance');
		expect(activeSection('/app/settings', '/app')).toBe('appearance');
		expect(activeSection('/app/settings/unknown', '/app')).toBe(DEFAULT_SECTION);
	});

	it('finds a section by key', () => {
		expect(sectionByKey('people')?.path).toBe('/settings/people');
		expect(sectionByKey('accounts')?.path).toBe('/settings/accounts');
		expect(sectionByKey('benchmarks')?.path).toBe('/settings/benchmarks');
		expect(sectionByKey('instruments')?.path).toBe('/settings/instruments');
		expect(sectionByKey('appearance')?.path).toBe('/settings/appearance');
		expect(sectionByKey('system')?.path).toBe('/settings/system');
		expect(sectionByKey('system')?.group).toBe('general');
		expect(sectionByKey('missing')).toBeUndefined();
	});

	it('groups every section once across the three Settings groups', () => {
		expect(SETTINGS_GROUPS.map((group) => group.key)).toEqual([
			'general',
			'classification',
			'portfolio'
		]);
		const groupedKeys = SETTINGS_GROUPS.flatMap((group) => group.sections.map((s) => s.key));
		expect([...groupedKeys].sort()).toEqual([...SETTINGS_SECTIONS.map((s) => s.key)].sort());
		expect(new Set(groupedKeys).size).toBe(SETTINGS_SECTIONS.length);
	});
});
