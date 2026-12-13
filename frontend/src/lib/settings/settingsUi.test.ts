import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import ExpenseGroupFields from './ExpenseGroupFields.svelte';
import RuleFormDialog from './RuleFormDialog.svelte';
import { NEW_GROUP_OPTION, OWN_GROUP_OPTION } from './categories.js';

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

	it('eliminates window.confirm(), <details>, and duplicated local style constants across all 10 Settings routes and shared controls', () => {
		const auditedFiles = [
			...ALL_SETTINGS_PAGES,
			'routes/settings/system/+page.svelte',
			'lib/settings/SystemSettings.svelte',
			'lib/settings/CategoryRow.svelte',
			'lib/settings/ExpenseGroupFields.svelte',
			'lib/settings/PersonFormDialogs.svelte',
			'lib/settings/RuleAccountSelect.svelte',
			'lib/settings/RuleFormDialog.svelte',
			'lib/settings/RuleRow.svelte',
			'lib/settings/RulesFilterBar.svelte',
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

		const peoplePage = read('routes/settings/people/+page.svelte');
		expect(peoplePage).toContain('Dialog');
		expect(peoplePage).toContain('ConfirmDialog');
		expect(peoplePage).toContain('Button');
		expect(peoplePage).toContain('PersonFormDialogs');

		const personDialogs = read('lib/settings/PersonFormDialogs.svelte');
		expect(personDialogs).toContain('Dialog');
		expect(personDialogs).toContain('Button');
		expect(personDialogs).toContain('Field');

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

	it('keeps Currencies flat without redundant scope badges or double-boxed Language card', () => {
		const content = read('routes/settings/currencies/+page.svelte');
		expect(content).toContain('SettingsRow');
		expect(content).not.toContain('settings.scopeBrowser');
		expect(content).not.toContain('settings.scopeConfig');
		expect(content).not.toContain('settings.languageRowHint');
		expect(content).not.toContain('settings.languageHint');
		expect(content).not.toContain('settings.currencyAddPlaceholder');
	});

	it('exposes Settings shell groups semantically, avoids ?owner= traps, and redirects /settings to appearance', () => {
		const layout = read('routes/settings/+layout.svelte');
		expect(layout).toContain("pick(here(), ['currency', 'range'])");
		expect(layout).not.toContain("'owner'");
		expect(layout).toContain('role="group"');
		expect(layout).toContain('aria-labelledby="settings-group-{group.key}"');
		expect(layout).toContain('text-caption');
		expect(layout).not.toContain('text-[11px]');
		expect(layout).not.toContain('aria-hidden="true"\n\t\t\t\t\t>');
		expect(layout).toContain('<label for="settings-section"');
		expect(layout).toContain('<select\n\t\t\tid="settings-section"');
		expect(layout).not.toMatch(/<select[^>]*aria-label=\{t\('settings\.sectionsAria'\)\}/);

		const indexLoad = read('routes/settings/+page.ts');
		expect(indexLoad).toContain("resolve('/settings/appearance')");
		expect(indexLoad).toContain("pick(url, ['currency', 'range'])");

		const rulesLoad = read('routes/settings/rules/+page.ts');
		expect(rulesLoad).not.toContain('owner');

		const rulesPage = read('routes/settings/rules/+page.svelte');
		expect(rulesPage).not.toContain('rulesNoteOwner');
		expect(rulesPage).not.toContain('moveRuleToAria');
		expect(rulesPage).toContain('settings.rulesNoConfigHint');
		expect(rulesPage).toContain('isFlatSingleRules');
		expect(rulesPage).toContain('visibleRuleGroups');
		expect(rulesPage).toContain('/api/settings/rules/consolidate');
		expect(rulesPage).toContain('settings.consolidateRulesButton');
		expect(rulesPage).toContain('settings.consolidatingRules');
		expect(rulesPage).toContain('aria-busy={consolidating || undefined}');
		expect(rulesPage).not.toMatch(/disabled=\{[^}]*consolidating/);
	});

	it('preserves keyboard focus during live saves and reorders across Settings subpages', () => {
		const currencies = read('routes/settings/currencies/+page.svelte');
		expect(currencies).not.toMatch(/disabled=\{[^}]*savingCurrency/);
		expect(currencies).toContain('aria-busy={savingCurrency || undefined}');

		const benchmarks = read('routes/settings/benchmarks/+page.svelte');
		expect(benchmarks).not.toMatch(/disabled=\{[^}]*saving/);
		expect(benchmarks).toContain('aria-busy={saving || undefined}');
		expect(benchmarks).toContain('data-benchmark-quick={symbol}');

		const ruleRow = read('lib/settings/RuleRow.svelte');
		expect(ruleRow).not.toMatch(/disabled=\{[^}]*moving/);
		expect(ruleRow).toContain('aria-busy={moving || undefined}');
		expect(ruleRow).toContain('enabled:md:group-hover:opacity-100');
		expect(ruleRow).toContain('stackActions={canEdit}');
		expect(ruleRow).toContain('[content-visibility:auto]');

		const people = read('routes/settings/people/+page.svelte');
		expect(people).not.toMatch(/disabled=\{[^}]*savingDefault/);
		expect(people).toContain('{#if configured.length > 1}');
		expect(people).toContain('break-all');

		const categories = read('routes/settings/categories/+page.svelte');
		expect(categories).not.toMatch(/disabled=\{[^}]*savingUnmatched/);
		expect(categories).not.toMatch(/disabled=\{[^}]*reordering/);
		expect(categories).toContain('aria-busy={reordering || undefined}');
		expect(categories).toContain('/api/settings/categories/reorder');
		expect(categories).toContain('/api/settings/categories/groups/reorder');
		expect(categories).toContain('data-group-key={section.key}');
		expect(categories).toContain('data-move="up"');
		expect(categories).toContain('data-move="down"');
		expect(categories).toContain('restoreMoveFocus');
		expect(categories).toContain('enabled:md:group-hover/section:opacity-100');
		expect(categories).toContain('enabled:md:group-focus-within/section:opacity-100');
		expect(categories).toContain("{#if modal?.kind === 'add'}");
		expect(categories).toContain("{#if modal?.kind === 'edit'}");
		expect(categories).toContain("{#if modal?.kind === 'edit-group'}");
		expect(categories).toContain("kind: 'confirm-merge-group'");
		expect(categories).toContain("runChange('categories/edit'");
		expect(categories).toContain("runChange('categories/groups/rename'");
		expect(categories).toContain("runChange('categories/groups/merge'");
		expect(categories).toContain('isEditableGroup');
		expect(categories).toContain('settings.quickAddCategoryAria');
		expect(categories).toContain('settings.editGroupAria');
		expect(categories).toContain('settings.groupAutoRemoveNote');
		expect(categories).toContain('NEW_GROUP_OPTION');
		expect(categories).not.toContain("kind: 'rename'");
		expect(categories).not.toContain("kind: 'move'");
		expect(categories).not.toContain("kind: 'merge'");
		expect(categories).toContain('settings.categoriesNoConfigHint');

		const logos = read('routes/settings/logos/+page.svelte');
		expect(logos).not.toMatch(/disabled=\{working\}/);
		expect(logos).toContain('tabindex="-1"');
		expect(logos).toContain('settings.logosAddAria');
		expect(logos).toContain('settings.logosReplaceAria');
		expect(logos).toContain('settings.logosFetchAria');
		expect(logos).toContain('[content-visibility:auto]');
	});

	it('enforces Accounts ConfirmDialog/Notice, Instruments localization, CategoryRow alignment, and PatternTest/People hygiene', () => {
		const accounts = read('routes/settings/accounts/+page.svelte');
		expect(accounts).toContain("kind: 'confirm-unfreeze'");
		expect(accounts).toContain('<Notice tone="caution"');
		expect(accounts).toContain('min-h-11');
		expect(accounts).toContain('break-all');
		expect(accounts).not.toContain('frozenReadOnlyHint');
		expect(accounts).not.toContain('labelsReadOnlyHint');

		const instruments = read('routes/settings/instruments/+page.svelte');
		expect(instruments).toContain('instrumentKindName(item.kind)');
		expect(instruments).toContain('instrumentsCountLabel(settings.entries.length)');
		expect(instruments).toContain('manualCostsCountLabel(settings.costs.length)');
		expect(instruments).toContain('CostBasisDialog');
		expect(instruments).toContain('EmptyState');
		expect(instruments).toContain("kind: 'confirm-clear-cost'");
		expect(instruments).toContain('canEditCosts');
		expect(instruments).not.toContain('cursor-help');
		expect(instruments).toContain('settings.instrumentsConfigureAria');
		expect(instruments).toContain('class="sm:col-span-2"');
		expect(instruments).toContain('[content-visibility:auto]');

		const categoryRow = read('lib/settings/CategoryRow.svelte');
		expect(categoryRow).not.toContain('title="scrooge.yaml: unmatched"');
		expect(categoryRow).not.toMatch(/disabled=\{[^}]*moving/);
		expect(categoryRow).toContain('aria-busy={moving || undefined}');
		expect(categoryRow).toContain('data-category-key={key}');
		expect(categoryRow).toContain('enabled:md:group-hover:opacity-100');
		expect(categoryRow).toContain('align="center"');
		expect(categoryRow).toContain('sm:min-h-8');
		expect(categoryRow).toContain('stackActions={false}');
		expect(categoryRow).toContain('settings.editCategoryAria');
		expect(categoryRow).not.toContain('grid-cols-[repeat(4');
		expect(categoryRow).toContain('[content-visibility:auto]');
		const actionsIndex = categoryRow.indexOf('{#snippet actions()}');
		expect(actionsIndex).toBeGreaterThan(-1);
		expect(categoryRow.indexOf("t('settings.builtInBadge')")).toBeGreaterThan(actionsIndex);

		const patternTest = read('lib/settings/PatternTest.svelte');
		expect(patternTest).toContain('overscroll-contain');
		expect(patternTest).toContain('distinctDescription');
		expect(patternTest).toContain('patternRowMeta');
		expect(patternTest).toContain('createLatestRunner');
		expect(patternTest).toContain('showOwner');
		expect(patternTest).toContain('account');

		const rulesPage = read('routes/settings/rules/+page.svelte');
		const ruleFormDialog = read('lib/settings/RuleFormDialog.svelte');
		expect(rulesPage).not.toContain('<datalist');
		expect(rulesPage).toContain('sm:max-w-xl');
		expect(rulesPage).toContain('<RuleFormDialog');
		expect(rulesPage).toContain('fileOwner(rules.files, ruleFile)');
		expect(rulesPage).toContain("modal.rule.owner ?? ''");
		expect(rulesPage).toContain('bind:account={testAccount}');
		expect(rulesPage).toContain('showOwner={!singlePerson}');
		expect(rulesPage).toContain('settings.editRuleButton');
		expect(rulesPage).toContain('openEdit(targetRule, triggerRef)');
		expect(rulesPage).toContain('modal.rule && rules.editable && !modal.rule.fixed');
		expect(rulesPage).toContain('RulesFilterBar');
		expect(rulesPage).toContain('reorderDisabled={hasActiveFilter}');
		expect(rulesPage).toContain('settings.rulesNoMatches');
		expect(rulesPage).toContain('triggerRef?.isConnected');
		expect(ruleFormDialog).not.toContain('<datalist');
		expect(ruleFormDialog).toContain('sm:max-w-xl');
		expect(ruleFormDialog).toContain('account={draft.account.trim()}');
		expect(ruleFormDialog).toContain('RuleAccountSelect');
		expect(ruleFormDialog).toContain('settings.ruleKindLabel');
		expect(ruleFormDialog).toContain('settings.kindKeepStatement');
		expect(ruleFormDialog).toContain('{showOwner}');

		const personPatterns = read('lib/settings/PersonPatternsEditor.svelte');
		expect(personPatterns).toContain('settings.peopleTryPatternAria');
		expect(personPatterns).toContain('min-w-11');
	});

	it('uses accessible RadioGroup swatches, focus-preserving saves, and clean card grammar on Appearance', () => {
		const appearance = read('routes/settings/appearance/+page.svelte');
		expect(appearance).toContain('RadioGroup.Root');
		expect(appearance).toContain('RadioGroup.Item');
		expect(appearance).toContain('SettingsList');
		expect(appearance).toContain('SettingsRow');
		expect(appearance).toContain('Button');
		expect(appearance).toContain('role="group"');
		expect(appearance).toContain('aria-labelledby="palette-presets-label"');
		expect(appearance).toContain('motion-reduce:transform-none');
		expect(appearance).toContain('motion-reduce:transition-none');
		expect(appearance).toContain('bg-brand-soft');
		expect(appearance).not.toContain('bg-brand-soft/40');
		expect(appearance).not.toContain('opacity-80');
		expect(appearance).not.toMatch(/disabled=\{[^}]*saving/);
		expect(appearance).not.toContain('settings.scopeBrowser');
		expect(appearance).not.toContain('settings.scopeConfig');
		expect(appearance).not.toContain('settings.preferencesReadOnlyHint');

		const row = read('lib/settings/SettingsRow.svelte');
		expect(row).toContain('max-w-full min-w-0');
		expect(row).not.toContain('ml-auto flex shrink-0');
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

	it('uses shared primitives, focus-preserving busy guards, and cache clearing on Settings -> System', () => {
		const routePage = read('routes/settings/system/+page.svelte');
		expect(routePage).toContain('SystemSettings');
		expect(routePage).toContain('clearGetCache()');
		expect(routePage).toContain("invalidate('api:settings:system')");
		expect(routePage).toContain('invalidateAll()');
		expect(routePage).toContain('fetchLatestPrices');
		expect(routePage).toContain('updateMarketDataSettings');
		expect(routePage).toContain('mergeMarketData(');
		expect(routePage).toContain('onBackgroundComplete(');
		expect(routePage).toContain('priceSync.syncFromStatus(marketData)');
		expect(routePage).toContain('untrack(');
		expect(routePage).not.toContain('base.refreshing || priceSync?.refreshing');
		expect(routePage).toContain('/api/settings/system/backup');

		const systemView = read('lib/settings/SystemSettings.svelte');
		expect(systemView).toContain('SettingsList');
		expect(systemView).toContain('SettingsRow');
		expect(systemView).toContain('Segmented');
		expect(systemView).toContain('Button');
		expect(systemView).toContain('Notice');
		expect(systemView).toContain('EmptyState');
		expect(systemView).toContain('aria-busy={rechecking || undefined}');
		expect(systemView).toContain('aria-busy={pricesBusy || undefined}');
		expect(systemView).toContain('aria-busy={savingMarketData || undefined}');
		expect(systemView).toContain('aria-busy={backingUp || undefined}');
		expect(systemView).not.toMatch(/disabled=\{[^}]*rechecking/);
		expect(systemView).not.toMatch(/disabled=\{[^}]*fetchingPrices/);
		expect(systemView).not.toMatch(/disabled=\{[^}]*pricesBusy/);
		expect(systemView).not.toMatch(/disabled=\{[^}]*savingMarketData/);
		expect(systemView).not.toMatch(/disabled=\{[^}]*backingUp/);
		expect(systemView).toContain('aria-expanded={expanded}');
		expect(systemView).toContain('focus-visible:ring-2 focus-visible:ring-focus');

		const overviewPage = read('routes/+page.svelte');
		expect(overviewPage).toContain('priceFreshness={data.session.price_freshness}');
		expect(overviewPage).toContain('fetchLatestPrices');

		const investmentsPage = read('routes/investments/+page.svelte');
		expect(investmentsPage).toContain('stalePricesNoticeText');
		expect(investmentsPage).toContain('fetchLatestPrices');
		expect(investmentsPage).toContain('data.session.price_freshness?.stale');
		expect(investmentsPage).toContain('!data.session.read_only');

		const perfHero = read('lib/investments/PerformanceHero.svelte');
		expect(perfHero).toContain('fetchLatestPrices');
		expect(perfHero).toContain('aria-busy={fetching || undefined}');
		expect(perfHero).not.toMatch(/disabled=\{fetching\}/);
	});

	it('renders shared ExpenseGroupFields and RuleFormDialog across dialog and inline modes', () => {
		setLanguage('en');
		const dialogOwn = render(ExpenseGroupFields, {
			props: {
				group: OWN_GROUP_OPTION,
				newGroup: '',
				groups: ['Food', 'Housing'],
				layout: 'dialog'
			}
		}).body;
		expect(dialogOwn).toContain('Food');
		expect(dialogOwn).toContain('Housing');
		expect(dialogOwn).toContain('New group…');
		expect(dialogOwn).not.toContain('New group name');

		const inlineNew = render(ExpenseGroupFields, {
			props: {
				group: NEW_GROUP_OPTION,
				newGroup: 'Travel',
				groups: ['Food'],
				layout: 'inline'
			}
		}).body;
		expect(inlineNew).toContain('New group name');
		expect(inlineNew).toContain('value="Travel"');
		expect(inlineNew).toContain('sm:w-48');

		const addRule = render(RuleFormDialog, {
			props: {
				open: true,
				mode: 'add',
				draft: { match: '', category: '', direction: '', account: '', kind: '' },
				file: 'rules.yaml',
				first: true,
				applyToExisting: true,
				addTargets: [
					{ key: 'rules.yaml', owner: null },
					{ key: 'rules.anna.yaml', owner: 'Anna' }
				],
				owner: '',
				showOwner: true,
				leaves: [{ heading: 'Food', side: 'expenses', names: ['Groceries'] }],
				accounts: ['Migros'],
				kinds: ['expense', 'transfer'],
				token: 'tok',
				busy: false,
				problem: null,
				onclose: () => {},
				onsubmit: () => {}
			}
		});
		expect(addRule.body).toBeTypeOf('string');

		const editRule = render(RuleFormDialog, {
			props: {
				open: true,
				mode: 'edit',
				draft: {
					match: 'COOP',
					category: 'Groceries',
					direction: 'out',
					account: 'Migros',
					kind: 'expense'
				},
				applyToExisting: true,
				initialMatch: 'COOP',
				owner: 'Anna',
				showOwner: true,
				leaves: [{ heading: 'Food', side: 'expenses', names: ['Groceries'] }],
				accounts: ['Migros'],
				kinds: ['expense', 'transfer'],
				token: 'tok',
				busy: false,
				problem: null,
				onclose: () => {},
				onsubmit: () => {}
			}
		});
		expect(editRule.body).toBeTypeOf('string');

		const dialogSource = read('lib/settings/RuleFormDialog.svelte');
		expect(dialogSource).toContain("t('settings.addRuleDialogTitle')");
		expect(dialogSource).toContain("t('settings.editRuleDialogTitle')");
		expect(dialogSource).toContain('dismissible={!busy}');
		expect(dialogSource).toContain('{returnFocus}');
		expect(dialogSource).toContain('role="alert"');
		expect(dialogSource).toContain("autoRun={mode === 'edit'}");
		expect(dialogSource).toContain("t('settings.applyRuleToExisting')");
		expect(dialogSource).toContain("t('settings.rulePlacementLabel')");
	});
});
