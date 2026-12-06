<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Snowflake from '@lucide/svelte/icons/snowflake';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import {
		addFrozenEntry,
		frozenKey,
		isBookedFrozen,
		removeAccountLabel,
		removeFrozenEntry,
		suggestedAccountNames,
		toggleBookedFrozen,
		upsertAccountLabel
	} from '#lib/settings/accounts.js';
	import type { AccountLabelEntry, FrozenAccountEntry } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const settings = $derived(data.accounts);
	const token = $derived(data.session.token);

	const suggestedNames = $derived(suggestedAccountNames(settings.accounts));
	const quickPickAccounts = $derived(
		settings.accounts.filter((acct) => !acct.always_frozen && acct.closed === null)
	);
	const knownIdMap = $derived(new Map(settings.account_ids.map((item) => [item.account_id, item])));

	type AccountModal =
		| { kind: 'freeze' }
		| { kind: 'confirm-unfreeze'; entry: FrozenAccountEntry }
		| { kind: 'add-label' }
		| { kind: 'edit-label'; entry: AccountLabelEntry }
		| { kind: 'confirm-remove-label'; entry: AccountLabelEntry };

	let modal = $state<AccountModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let freezeButtonRef = $state<HTMLButtonElement | null>(null);
	let addLabelButtonRef = $state<HTMLButtonElement | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);

	// Form drafts
	let frozenAccount = $state('');
	let frozenOwner = $state('');
	let labelAccountId = $state('');
	let labelName = $state('');

	const returnFocus = () => triggerRef;

	const frozenDisplayName = (entry: FrozenAccountEntry) =>
		entry.owner ? `${entry.owner} · ${entry.account}` : entry.account;

	function openFreeze() {
		triggerRef = freezeButtonRef;
		frozenAccount = '';
		frozenOwner = '';
		problem = null;
		modal = { kind: 'freeze' };
	}

	function openUnfreeze(entry: FrozenAccountEntry, trigger: HTMLElement | null) {
		if (!settings.editable || busy) return;
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-unfreeze', entry };
	}

	function openAddLabel() {
		triggerRef = addLabelButtonRef;
		labelAccountId = '';
		labelName = '';
		problem = null;
		modal = { kind: 'add-label' };
	}

	function openEditLabel(entry: AccountLabelEntry, trigger: HTMLElement | null) {
		triggerRef = trigger;
		labelAccountId = entry.account_id;
		labelName = entry.label;
		problem = null;
		modal = { kind: 'edit-label', entry };
	}

	function openRemoveLabel(entry: AccountLabelEntry, trigger: HTMLElement | null) {
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-remove-label', entry };
	}

	function closeModal() {
		if (busy) return;
		modal = null;
		problem = null;
	}

	async function saveFrozen(next: FrozenAccountEntry[]): Promise<boolean> {
		if (!settings.editable || busy) return false;
		busy = true;
		problem = null;
		try {
			const done = await send('/api/settings/accounts/frozen', { frozen: next }, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return false;
			}
			await invalidateAll();
			return true;
		} finally {
			busy = false;
		}
	}

	async function submitFrozen(event: SubmitEvent) {
		event.preventDefault();
		if (!frozenAccount.trim()) return;
		const next = addFrozenEntry(settings.frozen, frozenAccount, frozenOwner || null);
		const ok = await saveFrozen(next);
		if (ok) {
			modal = null;
		}
	}

	async function confirmUnfreeze() {
		if (modal?.kind !== 'confirm-unfreeze' || busy) return;
		const next = removeFrozenEntry(settings.frozen, modal.entry);
		const ok = await saveFrozen(next);
		if (ok) modal = null;
	}

	function toggleQuickAccount(owner: string, name: string) {
		const next = toggleBookedFrozen(settings.frozen, owner, name);
		void saveFrozen(next);
	}

	async function saveLabels(next: AccountLabelEntry[]): Promise<boolean> {
		if (!settings.editable || busy) return false;
		busy = true;
		problem = null;
		try {
			const done = await send('/api/settings/accounts/labels', { labels: next }, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return false;
			}
			modal = null;
			await invalidateAll();
			return true;
		} finally {
			busy = false;
		}
	}

	async function submitLabel(event: SubmitEvent) {
		event.preventDefault();
		const cleanedId = labelAccountId.trim();
		const cleanedLabel = labelName.trim();
		if (!cleanedId || !cleanedLabel || busy) return;
		const previousId = modal?.kind === 'edit-label' ? modal.entry.account_id : null;
		if (cleanedId !== previousId && settings.labels.some((item) => item.account_id === cleanedId)) {
			problem = t('settings.labelsDuplicateError', { id: cleanedId });
			return;
		}
		const next = upsertAccountLabel(settings.labels, cleanedId, cleanedLabel, previousId);
		await saveLabels(next);
	}

	async function confirmRemoveLabel() {
		if (modal?.kind !== 'confirm-remove-label' || busy) return;
		const next = removeAccountLabel(settings.labels, modal.entry.account_id);
		await saveLabels(next);
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionAccounts') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.frozenTitle')} note={t('settings.frozenNote')}>
		{#snippet actions()}
			{#if settings.editable}
				<Button bind:ref={freezeButtonRef} variant="primary" onclick={openFreeze}>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.frozenAddDialogButton')}
				</Button>
			{/if}
		{/snippet}

		{#each settings.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		{#each settings.frozen_notes as note (note)}
			<Notice tone="caution" icon={CircleAlert} role="status" class="mb-3">{note}</Notice>
		{/each}

		{#if !settings.frozen.length}
			<p class="text-body text-ink-secondary">{t('settings.frozenEmpty')}</p>
		{:else}
			<SettingsList>
				{#each settings.frozen as entry (frozenKey(entry))}
					<SettingsRow>
						{#snippet leading()}
							<Snowflake class="size-3.5 text-brand" aria-hidden="true" />
						{/snippet}

						<div class="flex min-w-0 flex-wrap items-center gap-2">
							<span class="truncate text-body font-medium text-ink">{entry.account}</span>
							<span
								class="rounded-control border border-line bg-sunken px-1.5 py-0.5 text-caption text-ink-secondary"
							>
								{entry.owner ?? t('settings.frozenAllOwners')}
							</span>
						</div>

						{#snippet actions()}
							{#if settings.editable}
								<Button
									variant="danger-ghost"
									size="icon"
									aria-label={t('settings.frozenRemoveAria', { name: frozenDisplayName(entry) })}
									title={t('settings.frozenRemoveAria', { name: frozenDisplayName(entry) })}
									onclick={(event) => openUnfreeze(entry, event.currentTarget)}
								>
									<Trash class="size-4" aria-hidden="true" />
								</Button>
							{/if}
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		{/if}

		{#if !settings.editable && !data.session.read_only}
			<p class="mt-4 text-caption text-ink-muted">{t('settings.frozenNoConfigHint')}</p>
		{/if}
	</Panel>

	<Panel title={t('settings.labelsTitle')} note={t('settings.labelsNote')}>
		{#snippet actions()}
			{#if settings.editable}
				<Button bind:ref={addLabelButtonRef} variant="primary" onclick={openAddLabel}>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.labelsAddButton')}
				</Button>
			{/if}
		{/snippet}

		{#if !settings.labels.length}
			<p class="text-body text-ink-secondary">{t('settings.labelsEmpty')}</p>
		{:else}
			<SettingsList>
				{#each settings.labels as entry (entry.account_id)}
					{@const known = knownIdMap.get(entry.account_id)}
					<SettingsRow>
						<div class="flex flex-wrap items-baseline gap-2">
							<span class="min-w-0 font-mono text-small break-all text-ink">{entry.account_id}</span
							>
							<span class="text-caption text-ink-muted" aria-hidden="true">→</span>
							<span class="text-body font-medium text-ink">{entry.label}</span>
						</div>
						{#if known}
							<p class="mt-0.5 text-caption text-ink-muted">
								{known.owner} · {known.label}
							</p>
						{/if}

						{#snippet actions()}
							{#if settings.editable}
								<Button
									variant="ghost"
									size="icon"
									disabled={busy}
									aria-label={t('settings.labelsEditAria', { id: entry.account_id })}
									title={t('settings.edit')}
									onclick={(event) => openEditLabel(entry, event.currentTarget)}
								>
									<Pencil class="size-4" aria-hidden="true" />
								</Button>
								<Button
									variant="danger-ghost"
									size="icon"
									disabled={busy}
									aria-label={t('settings.labelsRemoveAria', { id: entry.account_id })}
									title={t('accounts.remove')}
									onclick={(event) => openRemoveLabel(entry, event.currentTarget)}
								>
									<Trash class="size-4" aria-hidden="true" />
								</Button>
							{/if}
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		{/if}

		{#if !settings.editable && !data.session.read_only}
			<p class="mt-4 text-caption text-ink-muted">{t('settings.labelsNoConfigHint')}</p>
		{/if}
	</Panel>
</div>

<Dialog
	open={modal?.kind === 'freeze'}
	title={t('settings.frozenAddDialogTitle')}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'freeze'}
		<div class="flex flex-col gap-5">
			{#if quickPickAccounts.length}
				<div>
					<p class="text-caption font-medium text-ink-secondary">
						{t('settings.frozenQuickPickLabel')}
					</p>
					<p class="mt-0.5 text-caption text-ink-muted">{t('settings.frozenQuickPickHint')}</p>
					<div class="mt-2 flex flex-wrap gap-1.5">
						{#each quickPickAccounts as acct (`${acct.owner}|${acct.name}`)}
							{@const active = isBookedFrozen(settings.frozen, acct.owner, acct.name)}
							<button
								type="button"
								aria-busy={busy || undefined}
								aria-pressed={active}
								onclick={() => toggleQuickAccount(acct.owner, acct.name)}
								class={cn(
									'inline-flex min-h-11 items-center gap-1.5 rounded-control border px-2.5 py-2 text-left text-small transition-colors sm:min-h-8 sm:py-1',
									active
										? 'border-brand/50 bg-brand-soft font-medium text-brand'
										: 'border-line bg-sunken text-ink-secondary hover:border-line-strong hover:text-ink',
									busy && 'opacity-70'
								)}
							>
								<Snowflake class="size-3.5 shrink-0" aria-hidden="true" />
								<span>{acct.owner} · {acct.name}</span>
							</button>
						{/each}
					</div>
				</div>
			{/if}

			<form
				onsubmit={submitFrozen}
				class={cn('flex flex-col gap-4', quickPickAccounts.length && 'border-t border-line pt-4')}
			>
				{#if quickPickAccounts.length}
					<p class="text-caption font-medium text-ink-secondary">
						{t('settings.frozenCustomHeading')}
					</p>
				{/if}

				<Field label={t('settings.frozenAccountLabel')}>
					<input
						bind:value={frozenAccount}
						list="frozen-account-names"
						required
						disabled={busy}
						placeholder={t('settings.frozenAccountPlaceholder')}
						class={controlClass({ className: 'w-full' })}
					/>
				</Field>
				<datalist id="frozen-account-names">
					{#each suggestedNames as name (name)}
						<option value={name}></option>
					{/each}
				</datalist>

				<Field label={t('settings.frozenOwnerLabel')}>
					<select
						bind:value={frozenOwner}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('settings.frozenAllOwnersOption')}</option>
						{#each settings.owners as owner (owner)}
							<option value={owner}>{owner}</option>
						{/each}
					</select>
				</Field>

				{#if problem}
					<p class="text-small text-loss" role="alert">{problem}</p>
				{/if}

				<div class="flex justify-end gap-2">
					<Button variant="secondary" disabled={busy} onclick={closeModal}>
						{t('settings.done')}
					</Button>
					<Button type="submit" variant="primary" disabled={busy || !frozenAccount.trim()}>
						{busy ? t('settings.saving') : t('settings.frozenAddButton')}
					</Button>
				</div>
			</form>
		</div>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'add-label' || modal?.kind === 'edit-label'}
	title={modal?.kind === 'edit-label'
		? t('settings.labelsEditDialogTitle')
		: t('settings.labelsAddDialogTitle')}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'add-label' || modal?.kind === 'edit-label'}
		<form onsubmit={submitLabel} class="flex flex-col gap-4">
			<Field label={t('settings.labelsIdLabel')}>
				<input
					bind:value={labelAccountId}
					list="known-account-ids"
					required
					disabled={busy}
					spellcheck="false"
					placeholder={t('settings.labelsIdPlaceholder')}
					class={controlClass({ mono: true, className: 'w-full' })}
				/>
			</Field>
			<datalist id="known-account-ids">
				{#each settings.account_ids as item (`${item.account_id}|${item.owner}|${item.source}`)}
					<option value={item.account_id}>{item.owner} · {item.label}</option>
				{/each}
			</datalist>

			<Field label={t('settings.labelsNameLabel')}>
				<input
					bind:value={labelName}
					required
					disabled={busy}
					placeholder={t('settings.labelsNamePlaceholder')}
					class={controlClass({ className: 'w-full' })}
				/>
			</Field>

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
					disabled={busy || !labelAccountId.trim() || !labelName.trim()}
				>
					{#if busy}
						{t('settings.saving')}
					{:else if modal.kind === 'edit-label'}
						{t('settings.save')}
					{:else}
						{t('settings.labelsAddButton')}
					{/if}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<ConfirmDialog
	open={modal?.kind === 'confirm-unfreeze'}
	title={modal?.kind === 'confirm-unfreeze'
		? t('settings.frozenConfirmRemoveTitle', { name: frozenDisplayName(modal.entry) })
		: ''}
	message={modal?.kind === 'confirm-unfreeze'
		? t('settings.frozenConfirmRemove', { name: frozenDisplayName(modal.entry) })
		: ''}
	confirmLabel={t('settings.frozenUnfreezeButton')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmUnfreeze}
	oncancel={closeModal}
/>

<ConfirmDialog
	open={modal?.kind === 'confirm-remove-label'}
	title={t('settings.labelsConfirmRemoveTitle')}
	message={modal?.kind === 'confirm-remove-label'
		? t('settings.labelsConfirmRemove', {
				id: modal.entry.account_id,
				label: modal.entry.label
			})
		: ''}
	confirmLabel={t('accounts.remove')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmRemoveLabel}
	oncancel={closeModal}
/>
