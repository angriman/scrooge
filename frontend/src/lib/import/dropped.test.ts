import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { RuleSuggestion, StagedFile, StagedRow, Upload } from '#lib/types.js';
import AddCategory from './AddCategory.svelte';
import DropZone from './DropZone.svelte';
import RuleOffers from './RuleOffers.svelte';
import StagedFiles from './StagedFiles.svelte';
import StagedRows from './StagedRows.svelte';
import UploadResult from './UploadResult.svelte';
import Waiting from './Waiting.svelte';
import { droppedFiles, hidden, shouldClearDragHighlight, shown } from './dropped.js';

afterEach(() => {
	setLanguage('en');
});

/** A file of a drop, as the browser gives it. */
function file(name: string) {
	const made = (done: (f: File) => void) => done(new File(['x'], name));
	return { name, isFile: true, isDirectory: false, file: made };
}

/** A folder whose reader gives two entries at a time, then an empty part. */
function folder(name: string, entries: object[]) {
	return {
		name,
		isFile: false,
		isDirectory: true,
		createReader() {
			let at = 0;
			return {
				readEntries(done: (part: object[]) => void) {
					done(entries.slice(at, at + 2));
					at += 2;
				}
			};
		}
	};
}

/** A drop of `entries`; `null` is an item the browser gives no entry for. */
function drop(entries: (object | null)[], files: File[] = []): DataTransfer {
	const items = entries.map((entry) => ({ kind: 'file', webkitGetAsEntry: () => entry }));
	return { items, files } as unknown as DataTransfer;
}

const names = (files: File[]) => files.map((f) => f.name);

describe('the files of a drop', () => {
	it('are the files dropped and those of the folders, at any depth', async () => {
		const year = folder('2026', [
			file('a.csv'),
			file('b.csv'),
			file('c.pdf'),
			folder('Revolut', [file('d.tsv')])
		]);
		expect(names(await droppedFiles(drop([file('loose.csv'), year])))).toEqual([
			'loose.csv',
			'a.csv',
			'b.csv',
			'c.pdf',
			'd.tsv'
		]);
	});

	it('leave out hidden files and folders and __MACOSX', async () => {
		const all = folder('statements', [
			file('.DS_Store'),
			file('a.csv'),
			folder('.git', [file('config')]),
			folder('__MACOSX', [file('._a.csv')])
		]);
		expect(names(await droppedFiles(drop([all, file('.hidden')])))).toEqual(['a.csv']);
		expect(names(await droppedFiles(drop([folder('empty', [])])))).toEqual([]);
	});

	it('are the files as they are without entries', async () => {
		const files = [new File(['x'], 'a.csv')];
		expect(await droppedFiles(drop([null], files))).toEqual(files);
		expect(await droppedFiles(drop([], files))).toEqual(files);
	});
});

describe('what is hidden', () => {
	it('is a name with a dot first, or __MACOSX', () => {
		expect([hidden('.DS_Store'), hidden('__MACOSX'), hidden('a.csv')]).toEqual([true, true, false]);
	});

	it('is a file chosen with its folder with something hidden on its path', () => {
		const at = (path: string) => {
			const chosen = new File(['x'], path.split('/').at(-1)!);
			Object.defineProperty(chosen, 'webkitRelativePath', { value: path });
			return chosen;
		};
		expect(shown(at('statements/a.csv'))).toBe(true);
		expect(shown(at('statements/.DS_Store'))).toBe(false);
		expect(shown(at('statements/__MACOSX/a.csv'))).toBe(false);
		expect(shown(new File(['x'], 'a.csv'))).toBe(true);
	});
});

describe('shouldClearDragHighlight', () => {
	it('keeps the drag highlight when leaving onto a descendant node and clears it otherwise', () => {
		const child = {} as unknown as Node;
		const outside = {} as unknown as Node;
		const container = { contains: (node: Node | null) => node === child };

		expect(shouldClearDragHighlight(container, child as unknown as EventTarget)).toBe(false);
		expect(shouldClearDragHighlight(container, outside as unknown as EventTarget)).toBe(true);
		expect(shouldClearDragHighlight(container, null)).toBe(true);
	});
});

describe('Import page and component a11y, sizing, and layout polish', () => {
	it('renders visible page heading, collapsible h2 summary, flexible CTAs, inline discard errors, and transfer separator on /import', () => {
		const pageSource = readFileSync(
			new URL('../../routes/import/+page.svelte', import.meta.url),
			'utf8'
		);
		const workspaceSource = readFileSync(
			new URL('./StagedImportWorkspace.svelte', import.meta.url),
			'utf8'
		);

		expect(pageSource).toContain('<h1 class="text-heading font-medium text-ink">');
		expect(pageSource).not.toContain('<h1 class="sr-only">');
		expect(pageSource).toContain('<StagedImportWorkspace');
		expect(pageSource).toContain("{' · '}{t('import.transferTag')}");

		expect(workspaceSource).toContain('<h2 class="inline text-title font-medium text-ink">');
		expect(workspaceSource).toContain('rounded-panel border border-line bg-panel p-4 sm:p-5');
		expect(workspaceSource).toContain('min-h-11 cursor-pointer');
		expect(workspaceSource).toContain('min-h-11 w-full rounded-control bg-brand px-4 py-2');
		expect(workspaceSource).toContain('sm:min-h-10');
		expect(workspaceSource).toContain('sm:min-h-9');
		expect(workspaceSource).not.toMatch(/(?:^|[\s"'])h-11 w-full/);
		expect(workspaceSource).toContain('error={confirmError}');
		expect(workspaceSource).toContain('confirmError = errorMessage(done)');
		expect(workspaceSource.indexOf('let confirmError =')).toBeLessThan(
			workspaceSource.indexOf('confirmError = null;')
		);
	});

	it('wires DropZone dragleave guard and uses flexible-height CTA on UploadResult', () => {
		const dropZoneSource = readFileSync(new URL('./DropZone.svelte', import.meta.url), 'utf8');
		expect(dropZoneSource).toContain(
			'shouldClearDragHighlight(event.currentTarget, event.relatedTarget)'
		);

		const dropBody = render(DropZone, {
			props: { owner: 'Anna', busy: false, onfiles: () => {} }
		}).body;
		expect(dropBody).toContain('recognized');
		expect(dropBody).not.toContain('recognised');

		const answer: Upload = {
			notice: null,
			errors: [],
			undated: { bills: ['912797AA1', '912797BB2'], held: 'held-1' }
		};
		const resultBody = render(UploadResult, {
			props: {
				answer,
				owner: 'Anna',
				looking: false,
				resolving: false,
				lookupFailed: false,
				resolveError: null,
				onlookup: () => {},
				onresolve: () => {}
			}
		}).body;
		expect(resultBody).toContain('min-h-11 rounded-control bg-brand px-4 py-2');
		expect(resultBody).toContain('sm:min-h-9');
	});

	it('normalizes AddCategory padding/summary height, offers New group creation, and prevents date wrapping in StagedRows & Waiting', () => {
		const addBody = render(AddCategory, {
			props: { under: ['Living'], onadd: async () => null }
		}).body;
		expect(addBody).toContain('p-4 sm:p-5');
		expect(addBody).toContain('min-h-11');
		expect(addBody).toContain('New group…');
		expect(addBody).toContain('Living');
		expect(addBody).toContain('A group of its own');

		const addSource = readFileSync(new URL('./AddCategory.svelte', import.meta.url), 'utf8');
		const expenseGroupSource = readFileSync(
			new URL('../settings/ExpenseGroupFields.svelte', import.meta.url),
			'utf8'
		);
		expect(addSource).toContain('NEW_GROUP_OPTION');
		expect(addSource).toContain('OWN_GROUP_OPTION');
		expect(addSource).toContain('<ExpenseGroupFields');
		expect(addSource).toContain('aria-busy={adding || undefined}');
		expect(addSource).not.toMatch(/disabled=\{[^}]*adding/);
		expect(expenseGroupSource).toContain("t('settings.newGroupNameLabel')");
		expect(expenseGroupSource).toContain("t('settings.newGroupPlaceholder')");
		expect(expenseGroupSource).toContain('maxlength="60"');
		expect(expenseGroupSource).toContain('sm:w-48');

		const workspaceSource = readFileSync(
			new URL('./StagedImportWorkspace.svelte', import.meta.url),
			'utf8'
		);
		expect(workspaceSource).toContain('createImportCategory(');
		const actionsSource = readFileSync(new URL('./actions.ts', import.meta.url), 'utf8');
		expect(actionsSource).toContain('new_group: newGroup');

		setLanguage('it');
		const addBodyIt = render(AddCategory, {
			props: { under: ['Casa'], onadd: async () => null }
		}).body;
		expect(addBodyIt).toContain('Nuovo gruppo…');
		expect(addBodyIt).toContain('Gruppo principale a sé');
		const row: StagedRow = {
			id: 'r1',
			date: '2026-05-28',
			account: 'Migros',
			counterparty: 'Coop',
			description: 'Coop',
			amount: '-42.10',
			currency: 'CHF',
			category: null,
			side: null,
			choosable: true,
			statement: 1,
			original: null
		};
		const rowsBody = render(StagedRows, {
			props: { rows: [row], leaves: [{ heading: 'Spese', names: ['Spesa'] }], own: {} }
		}).body;
		expect(rowsBody).toContain('grid-cols-[3.5rem_minmax(0,1fr)_auto]');
		expect(rowsBody).toContain('whitespace-nowrap');
		expect(rowsBody).toContain('28 Mag');

		const waitingBody = render(Waiting, {
			props: {
				groups: [{ name: 'Coop', incoming: false, ids: ['r1'] }],
				rows: new Map([['r1', row]]),
				leaves: [{ heading: 'Spese', names: ['Spesa'] }],
				rules: true,
				chosen: { 'out:Coop': { category: '', rule: false } }
			}
		}).body;
		expect(waitingBody).toContain('role="img"');
		expect(waitingBody).toContain('aria-label="Uscita"');
		expect(waitingBody).toContain('min-w-12 shrink-0 whitespace-nowrap');
	});

	it('adds role="img" on RuleOffers direction icons and Night hover lift on StagedFiles action icons', () => {
		const offer: RuleSuggestion = {
			id: 'o1',
			merchant: 'Coop',
			direction: 'in',
			category: 'Refunds',
			file: 'rules.yaml',
			match: 'Coop'
		};
		const offersBody = render(RuleOffers, {
			props: {
				offers: [offer],
				unoffered: null,
				adding: null,
				added: {},
				errors: {},
				onadd: () => {}
			}
		}).body;
		expect(offersBody).toContain('role="img"');
		expect(offersBody).toContain('aria-label="Received"');

		const stagedFile: StagedFile = {
			id: 1,
			filename: 'migros.csv',
			label: 'Migros',
			first: '2026-09-01',
			last: '2026-09-30',
			transactions: 5,
			checked: true,
			ready: true,
			requires: [],
			uncategorized: 0,
			reasons: [],
			original: '/api/statements/1/file'
		};
		const filesBody = render(StagedFiles, {
			props: {
				files: [stagedFile],
				readiness: [
					{
						id: 1,
						ready: true,
						committable: true,
						uncategorized: 0,
						reasons: [],
						waitingOn: [],
						requires: []
					}
				],
				selected: [1],
				busy: false,
				removing: null,
				ontoggle: () => {},
				ontoggleall: () => {},
				onremove: () => {},
				ondiscardselected: () => {},
				ondiscardall: () => {}
			}
		}).body;
		const hoverMatches = filesBody.match(/dark:hover:bg-raised/g) ?? [];
		expect(hoverMatches.length).toBe(2);
	});
});
