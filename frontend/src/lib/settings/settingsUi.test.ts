import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

const here = dirname(fileURLToPath(import.meta.url));
const srcRoot = resolve(here, '../..');
const read = (rel: string) => readFileSync(resolve(srcRoot, rel), 'utf8');

const ALL_SETTINGS_PAGES = [
	'routes/settings/categories/+page.svelte',
	'routes/settings/rules/+page.svelte',
	'routes/settings/people/+page.svelte',
	'routes/settings/accounts/+page.svelte',
	'routes/settings/currencies/+page.svelte',
	'routes/settings/benchmarks/+page.svelte',
	'routes/settings/instruments/+page.svelte',
	'routes/settings/logos/+page.svelte',
	'routes/settings/appearance/+page.svelte'
] as const;

const DIALOG_FORM_PAGES = [
	'routes/settings/categories/+page.svelte',
	'routes/settings/rules/+page.svelte',
	'routes/settings/people/+page.svelte',
	'routes/settings/accounts/+page.svelte',
	'routes/settings/currencies/+page.svelte',
	'routes/settings/benchmarks/+page.svelte',
	'routes/settings/instruments/+page.svelte'
] as const;

describe('Settings UX architecture invariants', () => {
	it('removes the redundant header subtitle and keeps a conditional read-only notice', () => {
		const layout = read('routes/settings/+layout.svelte');
		expect(layout).not.toContain('settings.subtitle');
		expect(layout).not.toContain('settings.readOnlySuffix');
		expect(layout).toContain('data.session.read_only');
		expect(layout).toContain('Notice');
		expect(layout).toContain('settings.readOnlyBanner');
	});

	it('eliminates window.confirm(), <details>, and duplicated local style constants across all 9 Settings routes and shared controls', () => {
		const auditedFiles = [
			...ALL_SETTINGS_PAGES,
			'lib/settings/CategoryRow.svelte',
			'lib/settings/RuleRow.svelte',
			'lib/holdings/LogoControl.svelte'
		];
		for (const file of auditedFiles) {
			const content = read(file);
			expect(content, file).not.toMatch(/\b(?:window\.)?confirm\s*\(/);
			expect(content, file).not.toContain('<details');
			expect(content, file).not.toMatch(/\bconst\s+(?:field|iconBtn|iconButton|quiet)\s*=/);
		}
	});

	it('uses shared SettingsList, Dialog, ConfirmDialog, Button, and Field primitives across Settings', () => {
		for (const file of ALL_SETTINGS_PAGES) {
			const content = read(file);
			expect(content, file).toContain('SettingsList');
		}

		for (const file of DIALOG_FORM_PAGES) {
			const content = read(file);
			expect(content, file).toContain('Dialog');
			expect(content, file).toContain('ConfirmDialog');
			expect(content, file).toContain('Button');
			expect(content, file).toContain('Field');
		}

		for (const file of ['routes/settings/logos/+page.svelte', 'lib/holdings/LogoControl.svelte']) {
			const content = read(file);
			expect(content, file).toContain('ConfirmDialog');
			expect(content, file).toContain('Button');
		}

		for (const row of ['lib/settings/CategoryRow.svelte', 'lib/settings/RuleRow.svelte']) {
			const content = read(row);
			expect(content, row).toContain('SettingsRow');
			expect(content, row).toContain('Button');
		}
	});

	it('preserves ordered list semantics on Currencies and Benchmarks via SettingsList', () => {
		const settingsList = read('lib/settings/SettingsList.svelte');
		expect(settingsList).toContain("as?: 'ul' | 'ol'");
		expect(settingsList).toContain('<svelte:element');

		expect(read('routes/settings/currencies/+page.svelte')).toContain('<SettingsList as="ol">');
		expect(read('routes/settings/benchmarks/+page.svelte')).toContain('<SettingsList as="ol">');
	});

	it('clarifies browser-local vs scrooge.yaml persistence scopes on Appearance and Currencies', () => {
		for (const file of [
			'routes/settings/appearance/+page.svelte',
			'routes/settings/currencies/+page.svelte'
		]) {
			const content = read(file);
			expect(content, file).toContain('SettingsRow');
			expect(content, file).toContain('settings.scopeBrowser');
			expect(content, file).toContain('settings.scopeConfig');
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
