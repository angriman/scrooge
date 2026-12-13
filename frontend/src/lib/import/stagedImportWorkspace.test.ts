import { createRawSnippet } from 'svelte';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Staged, StagedFile, StagedRow } from '#lib/types.js';
import StagedImportWorkspace from './StagedImportWorkspace.svelte';

const SAMPLE_FILE: StagedFile = {
	id: 1,
	filename: 'migros-2026-08.csv',
	label: 'Migros Bank account statement',
	first: '2026-08-01',
	last: '2026-08-31',
	checked: true,
	transactions: 1,
	original: '/api/statements/1/file',
	ready: false,
	reasons: [],
	requires: [],
	uncategorized: 1
};

const SAMPLE_ROW: StagedRow = {
	id: 'row-1',
	date: '2026-08-12',
	account: 'Migros',
	counterparty: 'Coop',
	description: 'Coop Supermarkt',
	amount: '-42.50',
	currency: 'CHF',
	category: null,
	side: null,
	choosable: true,
	statement: 1,
	original: null
};

function sampleStaged(overrides: Partial<Staged> = {}): Staged {
	return {
		owners: ['Anna'],
		owner: 'Anna',
		files: [],
		rows: [],
		groups: [],
		totals: [],
		gaps: [],
		waiting: 0,
		choices: { accounts: [], categories: [], leaves: [] },
		under: ['Living'],
		unmatched: 'Uncategorized',
		rules: true,
		lookup: true,
		committed: 0,
		sources: [],
		ocr_available: true,
		errors: [],
		...overrides
	};
}

afterEach(() => {
	setLanguage('en');
});

describe('StagedImportWorkspace SSR rendering', () => {
	it('renders the empty-staged message by default and suppresses it when showEmptyMessage is false', () => {
		const withMessage = render(StagedImportWorkspace, {
			props: {
				staged: sampleStaged(),
				token: 'tok',
				onrefresh: async () => {}
			}
		}).body;
		expect(withMessage).toContain('Nothing is staged for Anna.');
		expect(withMessage).not.toContain('Every staged row');

		const withoutMessage = render(StagedImportWorkspace, {
			props: {
				staged: sampleStaged(),
				token: 'tok',
				showEmptyMessage: false,
				onrefresh: async () => {}
			}
		}).body;
		expect(withoutMessage).not.toContain('Nothing is staged for Anna.');
	});

	it('renders Waiting, collapsible StagedRows, AddCategory, StagedFiles, and sidebarFooter when files are staged', () => {
		const footer = createRawSnippet(() => ({
			render: () => '<aside data-testid="totals-footer">Once committed summary</aside>'
		}));

		const html = render(StagedImportWorkspace, {
			props: {
				staged: sampleStaged({
					files: [SAMPLE_FILE],
					rows: [SAMPLE_ROW],
					groups: [{ name: 'Coop', incoming: false, ids: ['row-1'] }],
					waiting: 1,
					choices: {
						accounts: ['Migros'],
						categories: [],
						leaves: [{ heading: 'Expenses', names: ['Groceries'] }]
					}
				}),
				token: 'tok',
				onrefresh: async () => {},
				sidebarFooter: footer
			}
		}).body;

		expect(html).toContain('Waiting for a category');
		expect(html).toContain(
			'<h2 class="inline text-title font-medium text-ink">Every staged row</h2>'
		);
		expect(html).not.toContain(
			'<details class="rounded-panel border border-line bg-panel p-4 sm:p-5" open'
		);
		expect(html).toContain('A row fits no category? Add one');
		expect(html).toContain('migros-2026-08.csv');
		expect(html).toContain('Once committed summary');
	});

	it('opens StagedRows by default when no groups are waiting, hides AddCategory when rules are disabled, and localizes to IT', () => {
		setLanguage('it');
		const html = render(StagedImportWorkspace, {
			props: {
				staged: sampleStaged({
					files: [{ ...SAMPLE_FILE, ready: true, uncategorized: 0 }],
					rows: [{ ...SAMPLE_ROW, category: 'Spesa', side: 'expense' }],
					groups: [],
					rules: false,
					choices: {
						accounts: ['Migros'],
						categories: [],
						leaves: [{ heading: 'Spese', names: ['Spesa'] }]
					}
				}),
				token: 'tok',
				onrefresh: async () => {}
			}
		}).body;

		expect(html).toContain(
			'<details class="rounded-panel border border-line bg-panel p-4 sm:p-5" open'
		);
		expect(html).toContain('Tutti i movimenti in attesa');
		expect(html).not.toContain('Nessuna categoria adatta? Aggiungine una');
	});
});
