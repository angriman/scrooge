import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const source = readFileSync(new URL('./TransactionRow.svelte', import.meta.url), 'utf8');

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

		// Matches sibling edit icon sizing (36px mobile, 28px desktop) and smooth hover transition.
		expect(linkTag).toContain('inline-flex');
		expect(linkTag).toContain('size-9');
		expect(linkTag).toContain('md:size-7');
		expect(linkTag).toContain('items-center');
		expect(linkTag).toContain('justify-center');
		expect(linkTag).toContain('transition-colors');

		// Keeps mobile icon right-aligned beneath Amount while preserving a 44x44 mobile tap target.
		expect(linkTag).toContain('relative');
		expect(linkTag).toContain('-mr-2');
		expect(linkTag).toContain('md:mr-0');
		expect(linkTag).toContain('after:absolute');
		expect(linkTag).toContain('after:-inset-1');
		expect(linkTag).toContain("after:content-['']");
		expect(linkTag).toContain('md:after:hidden');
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
