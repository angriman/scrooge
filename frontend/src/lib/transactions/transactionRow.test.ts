import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Headed, Transaction } from '#lib/types.js';
import BulkCategoryDialog from './BulkCategoryDialog.svelte';
import Days from './Days.svelte';
import SelectionBar from './SelectionBar.svelte';
import TransactionRow from './TransactionRow.svelte';

afterEach(() => {
	setLanguage('en');
});

const source = readFileSync(new URL('./TransactionRow.svelte', import.meta.url), 'utf8');

function makeTransaction(overrides: Partial<Transaction> = {}): Transaction {
	return {
		id: 'tx-1',
		date: '2026-09-12',
		booking_date: '2026-09-12',
		owner: 'Anna',
		account: 'Migros',
		description: 'Subscription invoice',
		counterparty: 'Streamio',
		amount: '-14.90',
		currency: 'CHF',
		kind: 'expense',
		category: 'Digital subscriptions',
		category_parent: 'Subscriptions',
		category_context: true,
		merchant: 'Streamio',
		file: null,
		recurring: 'monthly',
		changeable: true,
		original: null,
		...overrides
	};
}

function extractAccountBlock(): string {
	const match = source.match(/<!-- 4\. Account[\s\S]*?(?=<!-- 5\. Amount)/);
	if (!match) throw new Error('Account column block not found in TransactionRow.svelte');
	return match[0];
}

function extractStatementLinkTag(): string {
	const accountBlock = extractAccountBlock();
	const match = accountBlock.match(/<a\b[\s\S]*?>/);
	if (!match) throw new Error('Statement download link not found in Account column');
	return match[0];
}

describe('TransactionRow statement download alignment', () => {
	it('centers the account name and statement link inside the account flex container', () => {
		const accountBlock = extractAccountBlock();
		expect(accountBlock).toMatch(
			/<div\s+class="[^"]*\bflex\b[^"]*\bitems-center\b[^"]*\bgap-1\b[^"]*"/
		);
	});

	it('aligns the statement download link cleanly without vertical or left negative-margin hacks', () => {
		const linkTag = extractStatementLinkTag();

		// Must not use vertical negative margins (which collapse row height and protrude past the row)
		// or negative left margins (which overlap the account name text on hover).
		expect(linkTag).not.toMatch(/(?:^|[\s"':])-my-/);
		expect(linkTag).not.toMatch(/(?:^|[\s"':])-ml-/);
		expect(linkTag).not.toContain('md:-mr-');

		// Uses a real 44x44px mobile tap target (28px desktop) with smooth hover transition and dim-at-rest.
		expect(linkTag).toContain('inline-flex');
		expect(linkTag).toContain('size-11');
		expect(linkTag).toContain('md:size-7');
		expect(linkTag).toContain('items-center');
		expect(linkTag).toContain('justify-center');
		expect(linkTag).toContain('md:opacity-50');
		expect(linkTag).toContain('md:group-hover/row:opacity-100');

		// Keeps mobile icon right-aligned flush with Amount and desktop icon vertically aligned before Account name.
		expect(linkTag).toContain('relative');
		expect(linkTag).toContain('-mr-3.5');
		expect(linkTag).toContain('md:order-first');
		expect(linkTag).toContain('md:mr-0');
		expect(extractAccountBlock()).toContain('md:justify-start');
	});

	it('preserves download link behavior, hover tokens, and localized accessible labels', () => {
		const accountBlock = extractAccountBlock();
		const linkTag = extractStatementLinkTag();

		expect(accountBlock).toContain('{#if row.original}');
		expect(linkTag).toContain('href={row.original}');
		expect(linkTag).toContain('data-sveltekit-reload');
		expect(linkTag).toContain('rounded-control');
		expect(linkTag).toContain('text-ink-muted');
		expect(linkTag).toContain('hover:bg-sunken');
		expect(linkTag).toContain('dark:hover:bg-raised');
		expect(linkTag).toContain('hover:text-brand');
		expect(linkTag).toContain("title={t('transactions.statementFileTitle')}");
		expect(linkTag).toContain(
			"aria-label={t('transactions.statementFileAria', { account: row.account })}"
		);
	});

	it('constrains the mobile account column width and keeps it flush right under Amount', () => {
		const accountBlock = extractAccountBlock();
		expect(accountBlock).toContain('max-w-36');
		expect(accountBlock).toContain('justify-self-end');
		expect(accountBlock).toContain('md:max-w-none');
		expect(accountBlock).toContain('md:justify-self-auto');
	});
});

describe('TransactionRow category edit trigger', () => {
	it('marks the Category Pencil button with aria-haspopup="dialog" and Night hover lift', () => {
		const { body } = render(TransactionRow, {
			props: {
				row: makeTransaction({ changeable: true, original: '/api/statements/1/file' }),
				booking: false,
				thisYear: 2026,
				people: true,
				changeable: true,
				activeDetail: 'category:Digital subscriptions',
				ondetail: () => {},
				onedit: () => {}
			}
		});

		const pencilMatch = body.match(/<button[^>]*title="Change the category"[^>]*>/);
		expect(pencilMatch).not.toBeNull();
		expect(pencilMatch?.[0]).toContain('aria-haspopup="dialog"');
		expect(pencilMatch?.[0]).toContain('dark:hover:bg-raised');
	});
});

describe('Transactions filter targets and route structure', () => {
	it('keeps mobile touch targets >= 44px, focus-visible rings, and reduced-motion hygiene across filter controls', () => {
		const chipSource = readFileSync(new URL('./FilterChip.svelte', import.meta.url), 'utf8');
		const filtersSource = readFileSync(new URL('./Filters.svelte', import.meta.url), 'utf8');
		const accountPickerSource = readFileSync(
			new URL('./AccountFilterPicker.svelte', import.meta.url),
			'utf8'
		);

		expect(chipSource).toContain('size-11');
		expect(chipSource).toContain('sm:size-7');
		expect(chipSource).not.toContain('size-10');
		expect(
			chipSource.match(/focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus/g)
				?.length
		).toBeGreaterThanOrEqual(2);
		expect(chipSource.match(/motion-reduce:transition-none/g)?.length).toBeGreaterThanOrEqual(3);

		expect(accountPickerSource).toContain('min-h-11 min-w-11');
		expect(accountPickerSource).toContain('sm:min-w-7');
		expect(accountPickerSource).not.toContain('min-w-9');
		expect(accountPickerSource).toContain('focus-visible:ring-2 focus-visible:ring-focus');
		expect(accountPickerSource).toContain('motion-reduce:transition-none');

		expect(filtersSource).toContain('size-11');
		expect(filtersSource).toContain('sm:size-7');
		expect(filtersSource).toContain('focus-visible:ring-2 focus-visible:ring-focus');
		expect(filtersSource).toContain('motion-reduce:transition-none');
	});

	it('renders an unconditional sr-only h1, EmptyState h2, zero-match h2, and singular summary verb', () => {
		const pageSource = readFileSync(
			new URL('../../routes/transactions/+page.svelte', import.meta.url),
			'utf8'
		);
		const summarySource = readFileSync(new URL('./Summary.svelte', import.meta.url), 'utf8');

		const h1Index = pageSource.indexOf('<h1 class="sr-only">{t(\'transactions.heading\')}</h1>');
		const emptyCheckIndex = pageSource.indexOf('{#if !listed.count && !cut}');
		expect(h1Index).toBeGreaterThan(-1);
		expect(h1Index).toBeLessThan(emptyCheckIndex);
		expect(pageSource).toMatch(/<EmptyState[\s\S]*?level="h2"/);
		expect(pageSource).toContain(
			'<h2 class="text-title font-medium text-ink">{t(\'transactions.noMatchHeading\')}</h2>'
		);
		expect(pageSource).toContain('<Summary count={listed.count} totals={listed.totals}>');
		expect(pageSource.indexOf('<Filters')).toBeLessThan(pageSource.indexOf('<Summary'));
		expect(summarySource).toContain("count === 1 ? 'transactions.addUpToOne'");
		expect(pageSource.indexOf('<ContextPanel')).toBeLessThan(pageSource.indexOf('<CategoryDialog'));
	});
});

describe('TransactionRow recurring CadenceChip rendering', () => {
	it('renders the shared compact CadenceChip in EN and IT and spans subtitle rows on desktop', () => {
		expect(source).toContain("import CadenceChip from '#lib/ui/CadenceChip.svelte';");

		const enBody = render(TransactionRow, {
			props: {
				row: makeTransaction({ recurring: 'monthly' }),
				booking: false,
				thisYear: 2026,
				people: false,
				changeable: true,
				activeDetail: null,
				ondetail: () => {},
				onedit: () => {}
			}
		}).body;
		expect(enBody).toContain('border-brand/20');
		expect(enBody).toContain('bg-brand-soft');
		expect(enBody).toContain('sr-only sm:not-sr-only');
		expect(enBody).toContain('justify-self-end');
		expect(enBody).toContain('md:row-span-2');
		expect(enBody).toContain('Monthly');

		setLanguage('it');
		const itBody = render(TransactionRow, {
			props: {
				row: makeTransaction({ recurring: 'yearly', description: 'Streamio' }),
				booking: false,
				thisYear: 2026,
				people: false,
				changeable: true,
				activeDetail: null,
				ondetail: () => {},
				onedit: () => {}
			}
		}).body;
		expect(itBody).toContain('Annuale');
		expect(itBody).not.toContain('md:row-span-2');
	});

	it('omits CadenceChip when the transaction is not recurring', () => {
		const { body } = render(TransactionRow, {
			props: {
				row: makeTransaction({ recurring: null }),
				booking: false,
				thisYear: 2026,
				people: false,
				changeable: true,
				activeDetail: null,
				ondetail: () => {},
				onedit: () => {}
			}
		});
		expect(body).not.toContain('border-brand/20');
		expect(body).not.toContain('Monthly');
		expect(body).not.toContain('Yearly');
	});
});

describe('Transactions bulk selection UI and read-only boundary', () => {
	const leaves: Headed[] = [
		{ heading: 'Expenses', names: ['Groceries', 'Travel'] },
		{ heading: 'Transfers', names: ['Own transfer'] }
	];

	it('renders hover-revealed row checkboxes only on changeable rows and hides all controls in read-only mode', () => {
		const writableBody = render(TransactionRow, {
			props: {
				row: makeTransaction({ changeable: true }),
				booking: false,
				thisYear: 2026,
				people: false,
				changeable: true,
				hasEditable: true,
				selected: false,
				inSelectionMode: false,
				activeDetail: null,
				ondetail: () => {},
				onedit: () => {}
			}
		}).body;
		expect(writableBody).toContain('type="checkbox"');
		expect(writableBody).toContain('aria-label="Select Streamio"');
		expect(writableBody).toContain('md:opacity-0');
		expect(writableBody).toContain('md:group-hover/row:opacity-100');

		// Non-changeable sibling row renders no checkbox.
		const tradeBody = render(TransactionRow, {
			props: {
				row: makeTransaction({ id: 'tx-2', kind: 'security_trade', changeable: false }),
				booking: false,
				thisYear: 2026,
				people: false,
				changeable: true,
				hasEditable: true,
				selected: false,
				inSelectionMode: true,
				activeDetail: null,
				ondetail: () => {},
				onedit: () => {}
			}
		}).body;
		expect(tradeBody).not.toContain('type="checkbox"');

		// Read-only mode omits checkboxes completely.
		const readOnlyBody = render(TransactionRow, {
			props: {
				row: makeTransaction({ changeable: true }),
				booking: false,
				thisYear: 2026,
				people: false,
				changeable: false,
				activeDetail: null,
				ondetail: () => {},
				onedit: () => {}
			}
		}).body;
		expect(readOnlyBody).not.toContain('type="checkbox"');
	});

	it('renders per-day select-all checkboxes in Days only when in selection mode for editable days', () => {
		const rows: Transaction[] = [
			makeTransaction({ id: 't1', date: '2026-09-12', changeable: true }),
			makeTransaction({ id: 't2', date: '2026-09-11', kind: 'dividends', changeable: false })
		];

		const idleBody = render(Days, {
			props: {
				rows,
				booking: false,
				people: false,
				changeable: true,
				thisYear: 2026,
				activeDetail: null,
				selected: new Set<string>(),
				inSelectionMode: false,
				ondetail: () => {},
				onedit: () => {}
			}
		}).body;
		expect(idleBody).not.toContain('Select all transactions on');

		const activeBody = render(Days, {
			props: {
				rows,
				booking: false,
				people: false,
				changeable: true,
				thisYear: 2026,
				activeDetail: null,
				selected: new Set(['t1']),
				inSelectionMode: true,
				ondetail: () => {},
				onedit: () => {}
			}
		}).body;
		// Day with changeable row gets a deselect-all checkbox; dividend-only day does not.
		expect(activeBody).toContain('Deselect all transactions on');
		expect((activeBody.match(/type="checkbox"/g) ?? []).length).toBe(2);

		const readOnlyBody = render(Days, {
			props: {
				rows,
				booking: false,
				people: false,
				changeable: false,
				thisYear: 2026,
				activeDetail: null,
				selected: new Set(['t1']),
				inSelectionMode: true,
				ondetail: () => {},
				onedit: () => {}
			}
		}).body;
		expect(readOnlyBody).not.toContain('type="checkbox"');
	});

	it('renders sticky SelectionBar only when rows are selected and disables Select all when complete', () => {
		const emptyBar = render(SelectionBar, {
			props: {
				selectedCount: 0,
				selectableCount: 4,
				onselectall: () => {},
				onclear: () => {},
				onopen: () => {}
			}
		}).body;
		expect(emptyBar.replace(/<!--[\s\S]*?-->/g, '').trim()).toBe('');

		const partialBar = render(SelectionBar, {
			props: {
				selectedCount: 2,
				selectableCount: 4,
				onselectall: () => {},
				onclear: () => {},
				onopen: () => {}
			}
		}).body;
		expect(partialBar).toContain('2 selected');
		expect(partialBar).toContain('Select all loaded');
		expect(partialBar).toContain('Clear');
		expect(partialBar).toContain('Change category');
		expect(partialBar).toContain('bottom-[calc(4rem+env(safe-area-inset-bottom))]');

		const fullBar = render(SelectionBar, {
			props: {
				selectedCount: 4,
				selectableCount: 4,
				onselectall: () => {},
				onclear: () => {},
				onopen: () => {}
			}
		}).body;
		expect(fullBar).toMatch(/disabled=""[^>]*>(?:<!---->|\s)*Select all loaded/);
	});

	it('wires BulkCategoryDialog with wider Dialog, CategoryPicker, and localized multi-owner/account scope notes', () => {
		const dialogSource = readFileSync(
			new URL('./BulkCategoryDialog.svelte', import.meta.url),
			'utf8'
		);
		expect(dialogSource).toContain("import CategoryPicker from './CategoryPicker.svelte';");
		expect(dialogSource).toContain('class="sm:max-w-2xl"');
		expect(dialogSource).toContain("import Dialog from '#lib/ui/Dialog.svelte';");
		expect(dialogSource).toContain("t('transactions.bulkDialogTitle')");
		expect(dialogSource).toContain("t('transactions.bulkDialogOne')");
		expect(dialogSource).toContain("t('transactions.bulkDialogMany'");
		expect(dialogSource).toContain("t('transactions.bulkScopeOwnersAccounts'");
		expect(dialogSource).toContain("t('transactions.bulkScopeOwners'");
		expect(dialogSource).toContain("t('transactions.bulkScopeAccounts'");

		// SSR mounts BitsDialog.Root without throwing (portal body renders client-side).
		expect(() =>
			render(BulkCategoryDialog, {
				props: {
					open: true,
					summary: {
						count: 3,
						owners: ['Lukas', 'Anna'],
						accountCount: 3,
						items: [
							{ owner: 'Lukas', id: '1' },
							{ owner: 'Lukas', id: '2' },
							{ owner: 'Anna', id: '3' }
						]
					},
					leaves,
					onclose: () => {},
					onsave: async () => {}
				}
			})
		).not.toThrow();

		// Page wires SelectionBar and BulkCategoryDialog strictly behind !session.read_only.
		const pageSource = readFileSync(
			new URL('../../routes/transactions/+page.svelte', import.meta.url),
			'utf8'
		);
		expect(pageSource).toContain('{#if !session.read_only}\n\t\t\t\t<SelectionBar');
		expect(pageSource).toContain('open={!session.read_only && bulkOpen && selectedCount > 0}');
	});
});
