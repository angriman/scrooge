<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { day } from '#lib/format/date.js';
	import { joinList, t } from '#lib/i18n/index.svelte.js';
	import PatternTest from '#lib/settings/PatternTest.svelte';
	import PersonPatternsEditor from '#lib/settings/PersonPatternsEditor.svelte';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import {
		cleanPatterns,
		configuredNames,
		removeBlockReason,
		type RemoveBlockReason
	} from '#lib/settings/people.js';
	import type { ListedPerson } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const listed = $derived(data.people);
	const token = $derived(data.session.token);
	const configured = $derived(configuredNames(listed.people));
	const defaultOptions = $derived(configured.map((name) => ({ value: name, label: name })));

	let savingDefault = $state(false);
	let defaultProblem = $state<string | null>(null);
	let defaultSelectRef = $state<HTMLSelectElement | null>(null);

	type PeopleModal =
		| { kind: 'add' }
		| { kind: 'edit-patterns'; person: ListedPerson }
		| { kind: 'test' }
		| { kind: 'confirm-remove'; person: ListedPerson };

	let modal = $state<PeopleModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let addButtonRef = $state<HTMLButtonElement | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);

	let newName = $state('');
	let newPatterns = $state<string[]>(['']);
	let editPatterns = $state<string[]>(['']);
	let testMatch = $state('');
	let testSample = $state('');

	const returnFocus = () => triggerRef;

	function blockReasonText(reason: RemoveBlockReason): string {
		if (reason === 'committed') return t('settings.peopleBlockedCommitted');
		if (reason === 'staged') return t('settings.peopleBlockedStaged');
		if (reason === 'accounts') return t('settings.peopleBlockedAccounts');
		if (reason === 'default_owner') return t('settings.peopleBlockedDefault');
		return t('settings.peopleNotConfiguredBadge');
	}

	async function chooseDefaultOwner(owner: string) {
		if (!listed.editable || savingDefault || !owner || owner === listed.default_owner) return;
		savingDefault = true;
		defaultProblem = null;
		try {
			const done = await send('/api/settings/people/default', { owner }, token);
			if (!done.ok) {
				defaultProblem = errorMessage(done);
				if (defaultSelectRef) defaultSelectRef.value = listed.default_owner ?? '';
				return;
			}
			await invalidateAll();
		} finally {
			savingDefault = false;
		}
	}

	function handleDefaultSelect(event: Event) {
		const select = event.currentTarget as HTMLSelectElement;
		if (!listed.editable || savingDefault) {
			select.value = listed.default_owner ?? '';
			return;
		}
		void chooseDefaultOwner(select.value);
	}

	function openAdd() {
		triggerRef = addButtonRef;
		newName = '';
		newPatterns = [''];
		problem = null;
		modal = { kind: 'add' };
	}

	function openEditPatterns(person: ListedPerson, trigger: HTMLElement | null) {
		triggerRef = trigger;
		editPatterns = person.patterns.length ? [...person.patterns] : [''];
		problem = null;
		modal = { kind: 'edit-patterns', person };
	}

	function openTestPattern(pattern: string, trigger: HTMLElement | null) {
		triggerRef = trigger;
		testMatch = pattern;
		testSample = '';
		problem = null;
		modal = { kind: 'test' };
	}

	function openRemove(person: ListedPerson, trigger: HTMLElement | null) {
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-remove', person };
	}

	function closeModal() {
		if (busy) return;
		modal = null;
		problem = null;
	}

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		if (!listed.editable || busy || !newName.trim()) return;
		busy = true;
		problem = null;
		try {
			const done = await send(
				'/api/settings/people/add',
				{ name: newName.trim(), patterns: cleanPatterns(newPatterns) },
				token
			);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			modal = null;
			await invalidateAll();
		} finally {
			busy = false;
		}
	}

	async function submitEditPatterns(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'edit-patterns' || busy) return;
		busy = true;
		problem = null;
		try {
			const done = await send(
				'/api/settings/people/update',
				{ name: modal.person.name, patterns: cleanPatterns(editPatterns) },
				token
			);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			modal = null;
			await invalidateAll();
		} finally {
			busy = false;
		}
	}

	async function confirmRemove() {
		if (modal?.kind !== 'confirm-remove' || !listed.editable || busy) return;
		busy = true;
		problem = null;
		try {
			const done = await send('/api/settings/people/remove', { name: modal.person.name }, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			modal = null;
			await invalidateAll();
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionPeople') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	{#if configured.length > 1}
		<Panel title={t('settings.peopleDefaultTitle')} note={t('settings.peopleDefaultNote')}>
			<div class="flex flex-wrap items-center gap-3" aria-busy={savingDefault || undefined}>
				{#if configured.length <= 4}
					<Segmented
						label={t('settings.peopleDefaultLabel')}
						value={listed.default_owner ?? ''}
						options={defaultOptions}
						disabled={!listed.editable}
						onchange={chooseDefaultOwner}
					/>
				{:else}
					<select
						bind:this={defaultSelectRef}
						value={listed.default_owner ?? ''}
						disabled={!listed.editable}
						aria-busy={savingDefault || undefined}
						aria-label={t('settings.peopleDefaultLabel')}
						onchange={handleDefaultSelect}
						class={controlClass()}
					>
						{#each configured as name (name)}
							<option value={name}>{name}</option>
						{/each}
					</select>
				{/if}
			</div>
			{#if defaultProblem}
				<p class="mt-2 text-small text-loss" role="alert">{defaultProblem}</p>
			{/if}
		</Panel>
	{/if}

	<Panel title={t('settings.peopleTitle')} note={t('settings.peopleNote')}>
		{#snippet actions()}
			{#if listed.editable}
				<Button bind:ref={addButtonRef} variant="primary" onclick={openAdd}>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.peopleAddButton')}
				</Button>
			{/if}
		{/snippet}

		{#each listed.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		{#if !listed.people.length}
			<p class="text-body text-ink-secondary">{t('settings.peopleEmpty')}</p>
		{:else}
			<SettingsList>
				{#each listed.people as person (person.name)}
					{@const openAccounts = person.accounts.filter((account) => account.closed === null)}
					{@const closedAccounts = person.accounts.filter((account) => account.closed !== null)}
					{@const blockReason = removeBlockReason(person, listed.default_owner, configured.length)}
					<SettingsRow class="py-3.5">
						<div class="flex flex-wrap items-center gap-2">
							<h3 class="text-title font-medium text-ink">{person.name}</h3>
							{#if person.name === listed.default_owner}
								<span class="rounded-control bg-brand-soft px-1.5 py-0.5 text-caption text-brand">
									{t('settings.peopleDefaultBadge')}
								</span>
							{/if}
							{#if !person.configured}
								<span
									class="rounded-control border border-line bg-sunken px-1.5 py-0.5 text-caption text-ink-muted"
								>
									{t('settings.peopleNotConfiguredBadge')}
								</span>
							{/if}
						</div>

						{#snippet actions()}
							{#if listed.editable && person.configured}
								{#if blockReason}
									<span class="mr-1 text-caption text-ink-muted">
										{blockReasonText(blockReason)}
									</span>
								{/if}
								<Button
									variant="ghost"
									size="icon"
									aria-label={t('settings.peopleEditPatternsAria', { name: person.name })}
									title={t('settings.peopleEditPatterns')}
									onclick={(event) => openEditPatterns(person, event.currentTarget)}
								>
									<Pencil class="size-4" aria-hidden="true" />
								</Button>
								<Button
									variant="danger-ghost"
									size="icon"
									aria-label={t('settings.peopleRemoveAria', { name: person.name })}
									title={blockReason ? blockReasonText(blockReason) : t('accounts.remove')}
									disabled={blockReason !== null}
									onclick={(event) => openRemove(person, event.currentTarget)}
								>
									<Trash class="size-4" aria-hidden="true" />
								</Button>
							{/if}
						{/snippet}

						{#snippet footer()}
							<div class="mt-2.5">
								<p class="text-caption font-medium text-ink-secondary">
									{t('settings.peoplePatterns')}
								</p>
								{#if person.patterns.length}
									<div class="mt-1.5 flex flex-wrap gap-1.5">
										{#each person.patterns as pattern (pattern)}
											<button
												type="button"
												onclick={(event) => openTestPattern(pattern, event.currentTarget)}
												aria-label={t('settings.peopleTestPatternAria', { pattern })}
												title={t('settings.tryPatternTitle')}
												class="inline-flex min-h-11 max-w-full min-w-11 items-center justify-center rounded-control border border-line bg-sunken px-2.5 py-1.5 text-left font-mono text-caption break-all text-ink transition-colors hover:border-brand/60 sm:min-h-0 sm:min-w-0 sm:justify-start sm:px-2 sm:py-0.5"
											>
												{pattern}
											</button>
										{/each}
									</div>
								{:else}
									<p class="mt-1 text-small text-ink-muted">{t('settings.peopleNoPatterns')}</p>
								{/if}
							</div>

							<div class="mt-3">
								<p class="text-caption font-medium text-ink-secondary">
									{t('settings.peopleAccounts')}
								</p>
								{#if !person.accounts.length}
									<p class="mt-1 text-small text-ink-muted">{t('settings.peopleNoAccounts')}</p>
								{:else}
									{#if openAccounts.length}
										<SettingsList variant="plain" class="mt-1">
											{#each openAccounts as account (`${account.name}|${account.source ?? 'typed'}`)}
												<li
													class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 py-1.5"
												>
													<div class="min-w-0">
														<span class="text-body text-ink">{account.name}</span>
														{#if account.parts.length > 1}
															<span class="ml-1.5 text-caption text-ink-muted">
																{t('accounts.bookedAs', { list: joinList(account.parts) })}
															</span>
														{/if}
													</div>
													<span class="text-caption text-ink-muted">
														{account.label ?? t('settings.peopleTypedAccount')}
													</span>
												</li>
											{/each}
										</SettingsList>
									{/if}

									{#if closedAccounts.length}
										<p class="mt-3 text-caption font-medium text-ink-muted">
											{t('settings.peopleClosedAccounts')}
										</p>
										<SettingsList variant="plain" class="mt-1">
											{#each closedAccounts as account (`${account.name}|${account.source ?? 'typed'}`)}
												<li
													class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 py-1.5"
												>
													<div class="min-w-0">
														<span class="text-body text-ink-secondary">{account.name}</span>
														{#if account.parts.length > 1}
															<span class="ml-1.5 text-caption text-ink-muted">
																{t('accounts.bookedAs', { list: joinList(account.parts) })}
															</span>
														{/if}
													</div>
													<span class="text-caption text-ink-muted">
														{account.label ?? t('settings.peopleTypedAccount')}
														{#if account.closed}
															· {t('settings.peopleClosedOn', { date: day(account.closed) })}
														{/if}
													</span>
												</li>
											{/each}
										</SettingsList>
									{/if}
								{/if}
							</div>
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		{/if}

		{#if !listed.editable}
			<p class="mt-4 text-caption text-ink-muted">
				{#if data.session.read_only}
					{t('settings.peopleReadOnlyHint')}
				{:else}
					{t('settings.peopleNoConfigHint')}
				{/if}
			</p>
		{/if}
	</Panel>
</div>

<Dialog
	open={modal?.kind === 'add'}
	title={t('settings.peopleAddDialogTitle')}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'add'}
		<form onsubmit={submitAdd} class="flex flex-col gap-4">
			<Field label={t('settings.peopleNameLabel')}>
				<input
					bind:value={newName}
					required
					maxlength="60"
					disabled={busy}
					placeholder={t('settings.peopleNamePlaceholder')}
					class={controlClass({ className: 'w-full' })}
				/>
			</Field>

			<PersonPatternsEditor bind:patterns={newPatterns} {token} disabled={busy} />

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !newName.trim()}>
					{busy ? t('settings.peopleAdding') : t('settings.peopleAddButton')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'edit-patterns'}
	title={modal?.kind === 'edit-patterns'
		? t('settings.peopleEditPatternsTitle', { name: modal.person.name })
		: ''}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'edit-patterns'}
		<form onsubmit={submitEditPatterns} class="flex flex-col gap-4">
			<PersonPatternsEditor bind:patterns={editPatterns} {token} disabled={busy} />

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy}>
					{busy ? t('settings.saving') : t('settings.save')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'test'}
	title={t('settings.peopleTestDialogTitle')}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'test'}
		<PatternTest mode="person" {token} bind:match={testMatch} bind:sample={testSample} autoRun />
	{/if}
</Dialog>

<ConfirmDialog
	open={modal?.kind === 'confirm-remove'}
	title={modal?.kind === 'confirm-remove'
		? t('settings.peopleConfirmRemoveTitle', { name: modal.person.name })
		: ''}
	message={modal?.kind === 'confirm-remove'
		? t('settings.peopleConfirmRemove', { name: modal.person.name })
		: ''}
	confirmLabel={t('accounts.remove')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmRemove}
	oncancel={closeModal}
/>
