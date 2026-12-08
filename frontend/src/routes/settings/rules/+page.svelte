<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Search from '@lucide/svelte/icons/search';
	import { tick } from 'svelte';
	import { invalidate, invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import CategorySelect from '#lib/import/CategorySelect.svelte';
	import PatternTest from '#lib/settings/PatternTest.svelte';
	import RuleAccountSelect from '#lib/settings/RuleAccountSelect.svelte';
	import RuleRow from '#lib/settings/RuleRow.svelte';
	import RulesFilterBar from '#lib/settings/RulesFilterBar.svelte';
	import SettingsList from '#lib/settings/SettingsList.svelte';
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
		type NewRuleDraft,
		type RuleFilters
	} from '#lib/settings/rules.js';
	import { kindName } from '#lib/transactions/filter.js';
	import type { Rule } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { controlClass } from '#lib/ui/field.js';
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
		void tick().then(() => {
			if (
				typeof window !== 'undefined' &&
				typeof window.matchMedia === 'function' &&
				window.matchMedia('(pointer: coarse)').matches
			) {
				return;
			}
			searchInputRef?.focus({ preventScroll: true });
		});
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
	let addDraft = $state<NewRuleDraft>({
		file: '',
		match: '',
		category: '',
		direction: '',
		account: '',
		kind: '',
		first: true
	});
	let addApply = $state(true);
	let editDraft = $state<Draft>({ match: '', category: '', direction: '', account: '', kind: '' });
	let editApply = $state(true);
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
	const editKindOptions = $derived(
		modal?.kind === 'edit' && modal.rule.kind && !rules.kinds.includes(modal.rule.kind)
			? [...rules.kinds, modal.rule.kind]
			: rules.kinds
	);

	function openAdd() {
		triggerRef = addButtonRef;
		addDraft = {
			file: defaultRuleFile(addTargets, fileOwner(rules.files, effectiveFileFilter)),
			match: '',
			category: '',
			direction: '',
			account: '',
			kind: '',
			first: true
		};
		addApply = true;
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
		editDraft = draftOf(rule);
		editApply = true;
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

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		if (busy || !addDraft.file || !addDraft.match.trim() || !addDraft.category) return;
		await runModalChange('rules/add', addedRulePayload(addDraft, addApply));
	}

	async function submitEdit(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'edit' || busy || !editDraft.category) return;
		if (!changes(modal.rule, editDraft)) {
			modal = null;
			return;
		}
		await runModalChange('rules/edit', edited(modal.rule, editDraft, editApply, rules.kinds));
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
				await tick();
				const preferred = by === -1 ? 'up' : 'down';
				const fallback = by === -1 ? 'down' : 'up';
				const escaped = CSS.escape(targetKey);
				const nextBtn =
					document.querySelector<HTMLButtonElement>(
						`button[data-rule-key="${escaped}"][data-move="${preferred}"]:not(:disabled)`
					) ??
					document.querySelector<HTMLButtonElement>(
						`button[data-rule-key="${escaped}"][data-move="${fallback}"]:not(:disabled)`
					);
				nextBtn?.focus();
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

<Dialog
	open={modal?.kind === 'add'}
	title={t('settings.addRuleDialogTitle')}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-xl"
>
	{#if modal?.kind === 'add'}
		<form onsubmit={submitAdd} class="flex flex-col gap-4">
			{#if addTargets.length > 1}
				<Field label={t('settings.ruleFileLabel')}>
					<select
						bind:value={addDraft.file}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						{#each addTargets as file (file.key)}
							<option value={file.key}>{fileTitle(file)}</option>
						{/each}
					</select>
				</Field>
			{/if}

			<Field label={t('settings.patternLabel')}>
				<input
					bind:value={addDraft.match}
					required
					maxlength="200"
					spellcheck="false"
					disabled={busy}
					placeholder={t('settings.rulePatternPlaceholder')}
					class={controlClass({ mono: true, className: 'w-full' })}
				/>
			</Field>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<Field label={t('transactions.chipCategory')}>
					<CategorySelect
						bind:value={addDraft.category}
						leaves={rules.leaves}
						label={t('transactions.chipCategory')}
						disabled={busy}
						class="w-full"
					/>
				</Field>

				<Field label={t('settings.moneyLabel')}>
					<select
						bind:value={addDraft.direction}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('settings.moneyBoth')}</option>
						<option value="in">{t('cashflow.inShort')}</option>
						<option value="out">{t('cashflow.outShort')}</option>
					</select>
				</Field>
			</div>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<Field label={t('settings.ruleAccountLabel')}>
					<RuleAccountSelect
						bind:value={addDraft.account}
						accounts={accountOptions}
						label={t('settings.ruleAccountLabel')}
						disabled={busy}
						class="w-full"
					/>
				</Field>

				<Field label={t('settings.ruleKindLabel')}>
					<select
						bind:value={addDraft.kind}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('settings.kindKeepStatement')}</option>
						{#each rules.kinds as kind (kind)}
							<option value={kind}>{kindName(kind)}</option>
						{/each}
					</select>
				</Field>
			</div>

			<Field label={t('settings.rulePlacementLabel')}>
				<select
					value={addDraft.first ? 'first' : 'last'}
					disabled={busy}
					onchange={(event) => (addDraft.first = event.currentTarget.value === 'first')}
					class={controlClass({ className: 'w-full' })}
				>
					<option value="first">{t('settings.rulePlaceFirst')}</option>
					<option value="last">{t('settings.rulePlaceLast')}</option>
				</select>
			</Field>

			<PatternTest
				mode="rule"
				embedded
				{token}
				owner={fileOwner(rules.files, addDraft.file)}
				account={addDraft.account.trim()}
				showOwner={!singlePerson}
				bind:match={addDraft.match}
				bind:direction={addDraft.direction}
			/>

			<label
				class="flex min-h-11 cursor-pointer items-center gap-2.5 text-small text-ink sm:min-h-0"
			>
				<input
					type="checkbox"
					bind:checked={addApply}
					disabled={busy}
					class="size-4 shrink-0 accent-brand"
				/>
				<span>{t('settings.applyRuleToExisting')}</span>
			</label>

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button
					type="submit"
					variant="primary"
					disabled={busy || !addDraft.match.trim() || !addDraft.category}
				>
					{busy ? t('import.adding') : t('settings.addRuleButton')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'edit'}
	title={t('settings.editRuleDialogTitle')}
	description={modal?.kind === 'edit'
		? (ruleScope(modal.rule.owner, editDraft.account.trim()) ?? undefined)
		: undefined}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-xl"
>
	{#if modal?.kind === 'edit'}
		<form onsubmit={submitEdit} class="flex flex-col gap-4">
			<Field label={t('settings.patternLabel')}>
				<input
					bind:value={editDraft.match}
					required
					maxlength={Math.max(200, modal.rule.match.length)}
					spellcheck="false"
					disabled={busy}
					class={controlClass({ mono: true, className: 'w-full' })}
				/>
			</Field>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<Field label={t('transactions.chipCategory')}>
					<CategorySelect
						bind:value={editDraft.category}
						leaves={rules.leaves}
						label={`${t('transactions.chipCategory')}: ${modal.rule.match}`}
						disabled={busy}
						class="w-full"
					/>
				</Field>

				<Field label={t('settings.moneyLabel')}>
					<select
						bind:value={editDraft.direction}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('settings.moneyBoth')}</option>
						<option value="in">{t('cashflow.inShort')}</option>
						<option value="out">{t('cashflow.outShort')}</option>
					</select>
				</Field>
			</div>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<Field label={t('settings.ruleAccountLabel')}>
					<RuleAccountSelect
						bind:value={editDraft.account}
						accounts={accountOptions}
						label={t('settings.ruleAccountLabel')}
						disabled={busy}
						class="w-full"
					/>
				</Field>

				<Field label={t('settings.ruleKindLabel')}>
					<select
						bind:value={editDraft.kind}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('settings.kindKeepStatement')}</option>
						{#each editKindOptions as kind (kind)}
							<option value={kind}>{kindName(kind)}</option>
						{/each}
					</select>
				</Field>
			</div>

			<PatternTest
				mode="rule"
				embedded
				autoRun
				{token}
				owner={modal.rule.owner ?? ''}
				account={editDraft.account.trim()}
				showOwner={!singlePerson}
				bind:match={editDraft.match}
				bind:direction={editDraft.direction}
			/>

			<label
				class="flex min-h-11 cursor-pointer items-center gap-2.5 text-small text-ink sm:min-h-0"
			>
				<input
					type="checkbox"
					bind:checked={editApply}
					disabled={busy}
					class="size-4 shrink-0 accent-brand"
				/>
				<span>{t('settings.applyRuleToExisting')}</span>
			</label>

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !editDraft.category}>
					{busy ? t('settings.saving') : t('settings.save')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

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
