import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Transaction } from '#lib/types.js';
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
		expect(linkTag).toContain('hover:text-brand');
		expect(linkTag).toContain("title={t('transactions.statementFileTitle')}");
		expect(linkTag).toContain(
			"aria-label={t('transactions.statementFileAria', { account: row.account })}"
		);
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
