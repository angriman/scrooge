import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Rule, RulesFile } from '#lib/types.js';
import RulesFilterBar from './RulesFilterBar.svelte';
import { DEFAULT_RULE_FILTERS, type FileRules, type RuleFilters } from './rules.js';

const here = dirname(fileURLToPath(import.meta.url));
const source = readFileSync(resolve(here, 'RulesFilterBar.svelte'), 'utf8');

afterEach(() => {
	setLanguage('en');
});

const own: RulesFile = { key: 'rules.lukas.yaml', owner: 'Lukas' };
const shared: RulesFile = { key: 'rules.yaml', owner: null };

const sampleRule: Rule = {
	file: shared.key,
	owner: null,
	position: 1,
	match: 'KONSUM',
	category: 'Groceries',
	direction: 'out',
	account: '',
	kind: null,
	matches: 5,
	version: 'v1',
	fixed: null,
	counted: true
};

const singleGroup: FileRules[] = [{ file: shared, rules: [sampleRule] }];
const multiGroups: FileRules[] = [
	{ file: own, rules: [] },
	{ file: shared, rules: [sampleRule] }
];

function renderBar(
	overrides: {
		filters?: Partial<RuleFilters>;
		groups?: FileRules[];
		shownCount?: number;
		totalCount?: number;
		editable?: boolean;
	} = {}
): string {
	return render(RulesFilterBar, {
		props: {
			filters: { ...DEFAULT_RULE_FILTERS, ...overrides.filters },
			groups: overrides.groups ?? multiGroups,
			categories: [
				{ name: 'Groceries', count: 4 },
				{ name: 'Salary', count: 1 }
			],
			shownCount: overrides.shownCount ?? 12,
			totalCount: overrides.totalCount ?? 84,
			editable: overrides.editable ?? true,
			onclear: () => {}
		}
	}).body;
}

describe('RulesFilterBar rendering and accessibility', () => {
	it('renders a full-width searchbox, direction segmented options, and conditional file selector', () => {
		const single = renderBar({ groups: singleGroup });
		expect(single).toContain('role="searchbox"');
		expect(single).toContain('type="text"');
		expect(single).not.toContain('type="search"');
		expect(single).toContain('Search by pattern, category, or account…');
		expect(single).not.toContain('Clear search');
		expect(single).toContain('All');
		expect(single).toContain('Money out');
		expect(single).toContain('Money in');
		expect(single).toContain('Both');
		expect(single).not.toContain('<select');
		expect(single).not.toContain('Clear filters');

		const multi = renderBar({ groups: multiGroups });
		expect(multi).toContain('<select');
		expect(multi).toContain('All rule lists');
		expect(multi).toContain('Lukas’s own rules');
		expect(multi).toContain('Shared rules');
		expect(multi).not.toContain('>rules.yaml<');
		expect(multi).not.toContain('>rules.lukas.yaml<');
	});

	it('renders 44x44 mobile / 28x28 desktop clear buttons, active status strip, and reorder hint when filtering', () => {
		const active = renderBar({
			filters: { query: 'konsum', category: 'Groceries' },
			shownCount: 12,
			totalCount: 84,
			editable: true
		});

		expect(active).toContain('aria-label="Clear search"');
		expect(active).toContain('aria-label="Clear category"');
		expect(active).toContain('size-11');
		expect(active).toContain('sm:size-7');
		expect(active).toContain('border-brand/40 bg-brand-soft');
		expect(active).toContain('aria-live="polite"');
		expect(active).toContain('Showing 12 of 84 rules');
		expect(active).toContain('Clear filters');
		expect(active).toContain('Clear filters to change rule order.');
	});

	it('omits the reorder-paused caption in read-only mode and when zero rules match', () => {
		const readOnly = renderBar({
			filters: { direction: 'out' },
			shownCount: 12,
			totalCount: 84,
			editable: false
		});
		expect(readOnly).toContain('Showing 12 of 84 rules');
		expect(readOnly).toContain('Clear filters');
		expect(readOnly).not.toContain('Clear filters to change rule order.');

		const zeroMatches = renderBar({
			filters: { query: 'nothing' },
			shownCount: 0,
			totalCount: 84,
			editable: true
		});
		expect(zeroMatches).toContain('Showing 0 of 84 rules');
		expect(zeroMatches).not.toContain('Clear filters to change rule order.');
	});

	it('localizes search, direction options, file selector, and status copy in Italian', () => {
		setLanguage('it');
		const body = renderBar({
			filters: { query: 'spesa', direction: 'out' },
			shownCount: 5,
			totalCount: 40,
			editable: true
		});

		expect(body).toContain('Cerca per pattern, categoria o conto…');
		expect(body).toContain('Cancella ricerca');
		expect(body).toContain('Tutte');
		expect(body).toContain('In uscita');
		expect(body).toContain('In entrata');
		expect(body).toContain('Entrambe');
		expect(body).toContain('Tutti gli elenchi');
		expect(body).toContain('Regole personali di Lukas');
		expect(body).toContain('Regole condivise');
		expect(body).toContain('Regole visibili: 5 su 40');
		expect(body).toContain('Azzera filtri');
		expect(body).toContain('Azzera i filtri per cambiare l’ordine delle regole.');
	});

	it('enforces viewport-bounded popover, overscroll containment, focus rings, and reduced motion', () => {
		expect(source).not.toContain('type="search"');
		expect(source).not.toMatch(/\bconst\s+(?:field|iconBtn|iconButton|quiet)\s*=/);
		expect(source).toContain('w-[min(18rem,calc(100vw-2rem))]');
		expect(source).toContain('overscroll-contain');
		expect(source).toContain('focus-visible:ring-2 focus-visible:ring-focus');
		expect(source).toContain('motion-reduce:transition-none');
		expect(source).toContain('size-11');
		expect(source).toContain('sm:size-7');
	});
});
