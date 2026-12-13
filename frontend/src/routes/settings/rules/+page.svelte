<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Search from '@lucide/svelte/icons/search';
	import { tick } from 'svelte';
	import { invalidate, invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import PatternTest from '#lib/settings/PatternTest.svelte';
	import RuleFormDialog from '#lib/settings/RuleFormDialog.svelte';
	import RuleRow from '#lib/settings/RuleRow.svelte';
	import RulesFilterBar from '#lib/settings/RulesFilterBar.svelte';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import { restoreMoveFocus } from '#lib/settings/order.js';
	import {
		DEFAULT_RULE_FILTERS,
		addRuleTargets,
		addedRulePayload,
		appliedStatus,
		changes,
		defaultRuleFile,
		draftOf,
		edited,
		fileNote,
		fileOwner,
		fileTitle,
		filterRuleGroups,
		isFlatSingleRules,
		isRuleFilterActive,
		moveTargets,
		moved,
		movedTo,
		ruleAccountOptions,
		ruleCategoryOptions,
		ruleKey,
		ruleScope,
		seen,
		totalRulesCount,
		visibleRuleGroups,
		type Draft,
		type FileRules,
		type RuleFilters
	} from '#lib/settings/rules.js';
	import type { Rule } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import { focusIfFinePointer } from '#lib/ui/focus.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const token = $derived(data.session.token);
	const rules = $derived(data.rules);
	const singlePerson = $derived(rules.people.length <= 1);
	const groups = $derived(visibleRuleGroups(rules.files, rules.rules, singlePerson));
	const flat = $derived(isFlatSingleRules(groups, singlePerson));
	const addTargets = $derived(addRuleTargets(rules.files, singlePerson));

	// Client-side search and facet filters
	let filters = $state<RuleFilters>({ ...DEFAULT_RULE_FILTERS });
	let searchInputRef = $state<HTMLInputElement | null>(null);
	let clearFiltersRef = $state<HTMLButtonElement | null>(null);

	const visibleRules = $derived(groups.flatMap((group) => group.rules));
	const totalCount = $derived(totalRulesCount(groups));
	const categoryOptions = $derived(ruleCategoryOptions(visibleRules, rules.leaves));
	const accountOptions = $derived(ruleAccountOptions(rules.accounts, rules.rules));
	const effectiveFileFilter = $derived(
		groups.length > 1 && groups.some((group) => group.file.key === filters.file) ? filters.file : ''
	);
	const effectiveFilters = $derived<RuleFilters>({
		...filters,
		file: effectiveFileFilter
	});
	const hasActiveFilter = $derived(isRuleFilterActive(effectiveFilters));
	const filteredGroups = $derived(filterRuleGroups(groups, effectiveFilters));
	const filteredCount = $derived(totalRulesCount(filteredGroups));

	$effect(() => {
		if (totalCount === 0 && isRuleFilterActive(filters)) {
			filters = { ...DEFAULT_RULE_FILTERS };
		} else if (filters.file && !effectiveFileFilter) {
			filters = { ...filters, file: '' };
		}
	});

	function clearFilters() {
		filters = { ...DEFAULT_RULE_FILTERS };
		void tick().then(() => focusIfFinePointer(searchInputRef));
	}

	// Reorder and consolidation state
	let movingKey = $state<string | null>(null);
	let moveError = $state<{ key: string; message: string } | null>(null);
	let consolidating = $state(false);
	let consolidateError = $state<string | null>(null);
	let applyStatus = $state<string | null>(null);

	// Dialog state
	type RuleModal =
		| { kind: 'add' }
		| { kind: 'edit'; rule: Rule }
		| { kind: 'move-file'; rule: Rule }
		| { kind: 'test'; autoRun: boolean; owner: string; rule: Rule | null }
		| { kind: 'confirm-remove'; rule: Rule };

	let modal = $state<RuleModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let addButtonRef = $state<HTMLButtonElement | null>(null);
	let testButtonRef = $state<HTMLButtonElement | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);

	// Form drafts
	let ruleDraft = $state<Draft>({ match: '', category: '', direction: '', account: '', kind: '' });
	let ruleFile = $state('');
	let ruleFirst = $state(true);
	let ruleApply = $state(true);
	let moveDestination = $state('');
	let testMatch = $state('');
	let testDirection = $state<Rule['direction']>('');
	let testAccount = $state('');

	const returnFocus = () => {
		if (triggerRef?.isConnected) return triggerRef;
		if (clearFiltersRef?.isConnected) return clearFiltersRef;
		return addButtonRef ?? testButtonRef;
	};

	const moveFileChoices = $derived(
		modal?.kind === 'move-file' ? moveTargets(modal.rule, rules.files, singlePerson) : []
	);
	const formKindOptions = $derived(
		modal?.kind === 'edit' && modal.rule.kind && !rules.kinds.includes(modal.rule.kind)
			? [...rules.kinds, modal.rule.kind]
			: rules.kinds
	);
	const formOwner = $derived(
		modal?.kind === 'add'
			? fileOwner(rules.files, ruleFile)
			: modal?.kind === 'edit'
				? (modal.rule.owner ?? '')
				: ''
	);

	function openAdd() {
		triggerRef = addButtonRef;
		ruleFile = defaultRuleFile(addTargets, fileOwner(rules.files, effectiveFileFilter));
		ruleFirst = true;
		ruleDraft = { match: '', category: '', direction: '', account: '', kind: '' };
		ruleApply = true;
		problem = null;
		modal = { kind: 'add' };
	}

	function openTest(rule: Rule | null = null, trigger?: HTMLElement | null) {
		triggerRef = trigger ?? testButtonRef;
		testMatch = rule?.match ?? '';
		testDirection = rule?.direction ?? '';
		testAccount = rule?.account ?? '';
		problem = null;
		modal = {
			kind: 'test',
			autoRun: Boolean(rule?.match.trim()),
			owner: rule?.owner ?? '',
			rule
		};
	}

	function openEdit(rule: Rule, trigger: HTMLElement | null) {
		if (movingKey !== null || consolidating) return;
		triggerRef = trigger;
		ruleDraft = draftOf(rule);
		ruleApply = true;
		problem = null;
		modal = { kind: 'edit', rule };
	}

	function openMoveFile(rule: Rule, trigger: HTMLElement | null) {
		if (movingKey !== null || consolidating) return;
		triggerRef = trigger;
		const targets = moveTargets(rule, rules.files, singlePerson);
		moveDestination = targets.length === 1 ? targets[0].key : '';
		problem = null;
		modal = { kind: 'move-file', rule };
	}

	function openRemove(rule: Rule, trigger: HTMLElement | null) {
		if (movingKey !== null || consolidating) return;
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-remove', rule };
	}

	function closeModal() {
		if (busy) return;
		modal = null;
		problem = null;
	}

	async function runModalChange(path: string, body: unknown) {
		busy = true;
		problem = null;
		try {
			const done = await send<{ rows?: number }>(`/api/settings/${path}`, body, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			const updated = done.sent.rows ?? 0;
			moveError = null;
			consolidateError = null;
			applyStatus = appliedStatus(updated);
			try {
				await (updated > 0 ? invalidateAll() : invalidate('api:settings:rules'));
				await tick();
			} finally {
				modal = null;
			}
		} finally {
			busy = false;
		}
	}

	async function submitRuleForm(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;
		if (modal?.kind === 'add') {
			if (!ruleFile || !ruleDraft.match.trim() || !ruleDraft.category) return;
			await runModalChange(
				'rules/add',
				addedRulePayload({ ...ruleDraft, file: ruleFile, first: ruleFirst }, ruleApply)
			);
			return;
		}
		if (modal?.kind === 'edit') {
			if (!ruleDraft.category) return;
			if (!changes(modal.rule, ruleDraft)) {
				modal = null;
				return;
			}
			await runModalChange('rules/edit', edited(modal.rule, ruleDraft, ruleApply, rules.kinds));
		}
	}

	async function submitMoveFile(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'move-file' || !moveDestination || busy) return;
		await runModalChange('rules/file', movedTo(modal.rule, moveDestination));
	}

	async function confirmRemove() {
		if (modal?.kind !== 'confirm-remove' || busy) return;
		await runModalChange('rules/remove', seen(modal.rule));
	}

	async function moveInFile(
		rule: Rule,
		by: -1 | 1,
		beside: Rule | undefined,
		trigger: HTMLButtonElement | null
	) {
		const key = ruleKey(rule);
		if (hasActiveFilter || movingKey !== null || consolidating) return;
		const wasFocused = trigger !== null && document.activeElement === trigger;
		const targetKey = `${rule.file}#${rule.position + by}`;
		movingKey = key;
		moveError = null;
		try {
			const done = await send<{ rows?: number }>(
				'/api/settings/rules/move',
				moved(rule, by, beside),
				token
			);
			if (!done.ok) {
				moveError = { key, message: errorMessage(done) ?? t('api.changeRefused') };
				return;
			}
			const updated = done.sent.rows ?? 0;
			applyStatus = appliedStatus(updated);
			await (updated > 0 ? invalidateAll() : invalidate('api:settings:rules'));
			if (wasFocused) {
				await restoreMoveFocus('data-rule-key', targetKey, by);
			}
		} finally {
			movingKey = null;
		}
	}

	async function consolidateRules(trigger: HTMLButtonElement | null) {
		if (consolidating || movingKey !== null) return;
		const wasFocused = trigger !== null && document.activeElement === trigger;
		consolidating = true;
		consolidateError = null;
		try {
			const done = await send('/api/settings/rules/consolidate', {}, token);
			if (!done.ok) {
				consolidateError = errorMessage(done) ?? t('api.changeRefused');
				return;
			}
			moveError = null;
			applyStatus = null;
			await invalidate('api:settings:rules');
			if (wasFocused) {
				await tick();
				(addButtonRef ?? testButtonRef)?.focus();
			}
		} finally {
			consolidating = false;
		}
	}
</script>

{#snippet ruleList(group: FileRules, listClass = '')}
	<SettingsList class={listClass}>
		{#each group.rules as rule, index (ruleKey(rule))}
			{@const key = ruleKey(rule)}
			<RuleRow
				{rule}
				canMoveFile={moveTargets(rule, rules.files, singlePerson).length > 0}
				editable={rules.editable}
				first={index === 0}
				last={index === group.rules.length - 1}
				reorderDisabled={hasActiveFilter}
				moving={movingKey !== null || consolidating}
				error={moveError?.key === key ? moveError.message : null}
				ontry={(el) => openTest(rule, el)}
				onedit={(el) => openEdit(rule, el)}
				onmoveto={(el) => openMoveFile(rule, el)}
				onmove={(by, el) => void moveInFile(rule, by, group.rules[index + by], el)}
				onremove={(el) => openRemove(rule, el)}
			/>
		{/each}
	</SettingsList>
{/snippet}

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionRules') })}</title>
</svelte:head>

<Panel title={t('settings.rulesTitle')} note={t('settings.rulesNoteAll')}>
	{#snippet actions()}
		{#if rules.files.length}
			<Button bind:ref={testButtonRef} variant="secondary" onclick={() => openTest()}>
				<Search class="size-3.5" aria-hidden="true" />
				{t('settings.testPatternButton')}
			</Button>
		{/if}
		{#if rules.editable && addTargets.length}
			<Button bind:ref={addButtonRef} variant="primary" onclick={openAdd}>
				<Plus class="size-3.5" aria-hidden="true" />
				{t('settings.addRuleButton')}
			</Button>
		{/if}
	{/snippet}

	{#each rules.errors as error (error)}
		<p class="mb-2 text-small text-caution" role="status">{error}</p>
	{/each}

	{#if applyStatus}
		<p class="mb-2 text-small text-ink-secondary" role="status">{applyStatus}</p>
	{/if}

	{#if !groups.length}
		<p class="text-body text-ink-secondary">{t('settings.noRulesFiles')}</p>
	{:else}
		{#if totalCount > 0}
			<RulesFilterBar
				bind:filters
				bind:searchRef={searchInputRef}
				bind:clearRef={clearFiltersRef}
				{groups}
				categories={categoryOptions}
				shownCount={filteredCount}
				{totalCount}
				editable={rules.editable}
				onclear={clearFilters}
			/>
		{/if}

		{#if hasActiveFilter && filteredCount === 0}
			<div
				class="flex flex-col items-start gap-3 rounded-panel border border-line bg-sunken/35 px-4 py-6 sm:items-center sm:text-center"
			>
				<p class="text-body text-ink-secondary">{t('settings.rulesNoMatches')}</p>
				<Button variant="secondary" onclick={clearFilters}>
					{t('transactions.clearFilters')}
				</Button>
			</div>
		{:else if flat}
			{#if filteredGroups[0]?.rules.length}
				{@render ruleList(filteredGroups[0])}
			{:else}
				<p class="text-small text-ink-secondary">{t('settings.noRulesYet')}</p>
			{/if}
		{:else}
			<div class="flex flex-col gap-5">
				{#each filteredGroups as group (group.file.key)}
					{@const showConsolidate =
						singlePerson && rules.editable && group.file.owner !== null && group.rules.length > 0}
					<section>
						{#if showConsolidate}
							<div class="flex flex-wrap items-start justify-between gap-2">
								<div class="min-w-0">
									<h3 class="text-body font-medium text-ink">{fileTitle(group.file)}</h3>
									<p class="text-caption text-ink-muted">{fileNote(group.file)}</p>
								</div>
								<Button
									variant="secondary"
									aria-busy={consolidating || undefined}
									onclick={(event) => void consolidateRules(event.currentTarget)}
								>
									{consolidating
										? t('settings.consolidatingRules')
										: t('settings.consolidateRulesButton')}
								</Button>
							</div>
							{#if consolidateError}
								<p class="mt-1.5 text-small text-loss" role="alert">{consolidateError}</p>
							{/if}
						{:else}
							<h3 class="text-body font-medium text-ink">{fileTitle(group.file)}</h3>
							<p class="text-caption text-ink-muted">{fileNote(group.file)}</p>
						{/if}
						{#if group.rules.length}
							{@render ruleList(group, 'mt-2')}
						{:else}
							<p class="mt-1.5 text-small text-ink-secondary">{t('settings.noRulesYet')}</p>
						{/if}
					</section>
				{/each}
			</div>
		{/if}
	{/if}

	{#if !rules.editable && !data.session.read_only}
		<p class="mt-4 text-caption text-ink-muted">{t('settings.rulesNoConfigHint')}</p>
	{/if}
</Panel>

<RuleFormDialog
	open={modal?.kind === 'add' || modal?.kind === 'edit'}
	mode={modal?.kind === 'edit' ? 'edit' : 'add'}
	bind:draft={ruleDraft}
	bind:file={ruleFile}
	bind:first={ruleFirst}
	bind:applyToExisting={ruleApply}
	{addTargets}
	initialMatch={modal?.kind === 'edit' ? modal.rule.match : ''}
	owner={formOwner}
	showOwner={!singlePerson}
	leaves={rules.leaves}
	accounts={accountOptions}
	kinds={formKindOptions}
	{token}
	{busy}
	{problem}
	{returnFocus}
	onclose={closeModal}
	onsubmit={submitRuleForm}
/>

<Dialog
	open={modal?.kind === 'move-file'}
	title={t('settings.moveRuleDialogTitle')}
	description={modal?.kind === 'move-file'
		? t('settings.moveRuleTo', { match: modal.rule.match })
		: undefined}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'move-file'}
		<form onsubmit={submitMoveFile} class="flex flex-col gap-4">
			<Field label={t('settings.ruleFileLabel')}>
				<select
					bind:value={moveDestination}
					disabled={busy}
					class={controlClass({ className: 'w-full' })}
				>
					{#if moveFileChoices.length > 1}
						<option value="">{t('settings.chooseRulePlace')}</option>
					{/if}
					{#each moveFileChoices as target (target.key)}
						<option value={target.key}>{fileTitle(target)}</option>
					{/each}
				</select>
			</Field>
			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}
			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !moveDestination}>
					{busy ? t('settings.saving') : t('settings.move')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'test'}
	title={t('settings.testPatternDialogTitle')}
	description={modal?.kind === 'test'
		? (ruleScope(modal.owner || null, testAccount.trim()) ?? undefined)
		: undefined}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-xl"
>
	{#snippet actions()}
		{#if modal?.kind === 'test' && modal.rule && rules.editable && !modal.rule.fixed}
			{@const targetRule = modal.rule}
			<Button variant="secondary" size="sm" onclick={() => openEdit(targetRule, triggerRef)}>
				<Pencil class="size-3.5" aria-hidden="true" />
				{t('settings.editRuleButton')}
			</Button>
		{/if}
	{/snippet}
	{#if modal?.kind === 'test'}
		<PatternTest
			mode="rule"
			{token}
			owner={modal.owner}
			accounts={accountOptions}
			showOwner={!singlePerson}
			bind:match={testMatch}
			bind:direction={testDirection}
			bind:account={testAccount}
			autoRun={modal.autoRun}
		/>
	{/if}
</Dialog>

<ConfirmDialog
	open={modal?.kind === 'confirm-remove'}
	title={t('settings.confirmRemoveRuleTitle')}
	message={modal?.kind === 'confirm-remove'
		? t('settings.confirmRemoveRule', {
				match: modal.rule.match,
				category: modal.rule.category
			})
		: ''}
	confirmLabel={t('accounts.remove')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmRemove}
	oncancel={closeModal}
/>
