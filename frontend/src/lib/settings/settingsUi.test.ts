import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const here = dirname(fileURLToPath(import.meta.url));
const srcRoot = resolve(here, '../..');
const read = (rel: string) => readFileSync(resolve(srcRoot, rel), 'utf8');

describe('Settings UX Part 1 architecture invariants', () => {
	it('removes the redundant header subtitle and keeps a conditional read-only notice', () => {
		const layout = read('routes/settings/+layout.svelte');
		expect(layout).not.toContain('settings.subtitle');
		expect(layout).not.toContain('settings.readOnlySuffix');
		expect(layout).toContain('data.session.read_only');
		expect(layout).toContain('Notice');
		expect(layout).toContain('settings.readOnlyBanner');
	});

	it('uses Dialog, ConfirmDialog, SettingsList, Button, and Field with zero window.confirm() or <details> in the 4 migrated sections', () => {
		const pages = [
			'routes/settings/categories/+page.svelte',
			'routes/settings/rules/+page.svelte',
			'routes/settings/people/+page.svelte',
			'routes/settings/accounts/+page.svelte'
		];
		for (const file of pages) {
			const content = read(file);
			expect(content, file).not.toMatch(/\b(?:window\.)?confirm\s*\(/);
			expect(content, file).not.toContain('<details');
			expect(content, file).toContain('Dialog');
			expect(content, file).toContain('ConfirmDialog');
			expect(content, file).toContain('SettingsList');
			expect(content, file).toContain('Button');
			expect(content, file).toContain('Field');
		}

		for (const row of ['lib/settings/CategoryRow.svelte', 'lib/settings/RuleRow.svelte']) {
			const content = read(row);
			expect(content, row).not.toMatch(/\b(?:window\.)?confirm\s*\(/);
			expect(content, row).toContain('SettingsRow');
			expect(content, row).toContain('Button');
		}
	});

	it('unifies regex pattern testing via PatternTest in both Rules and People', () => {
		const rulesPage = read('routes/settings/rules/+page.svelte');
		const peoplePage = read('routes/settings/people/+page.svelte');
		const patternsEditor = read('lib/settings/PersonPatternsEditor.svelte');
		const patternTest = read('lib/settings/PatternTest.svelte');

		expect(rulesPage).toContain("import PatternTest from '#lib/settings/PatternTest.svelte'");
		expect(peoplePage).toContain("import PatternTest from '#lib/settings/PatternTest.svelte'");
		expect(patternsEditor).toContain("import PatternTest from './PatternTest.svelte'");
		expect(patternTest).toContain('/api/settings/rules/test');
		expect(patternTest).toContain('/api/settings/people/test');
	});

	it('protects destructive confirmations with AlertDialog, focusing Cancel and locking dismissal while busy', () => {
		const confirmDialog = read('lib/ui/ConfirmDialog.svelte');
		expect(confirmDialog).toContain('AlertDialog');
		expect(confirmDialog).toContain("escapeKeydownBehavior={busy ? 'ignore' : 'close'}");
		expect(confirmDialog).toContain("interactOutsideBehavior={busy ? 'ignore' : 'close'}");
		expect(confirmDialog).toContain("tone === 'danger' && cancelRef");
	});
});
