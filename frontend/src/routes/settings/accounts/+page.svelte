<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Snowflake from '@lucide/svelte/icons/snowflake';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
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
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const settings = $derived(data.accounts);
	const token = $derived(data.session.token);

	// Frozen accounts state
	let frozenAccount = $state('');
	let frozenOwner = $state('');
	let savingFrozen = $state(false);
	let frozenProblem = $state<string | null>(null);

	// Account labels state
	let newAccountId = $state('');
	let newLabel = $state('');
	let savingLabels = $state(false);
	let labelsProblem = $state<string | null>(null);

	let editingId = $state<string | null>(null);
	let editAccountId = $state('');
	let editLabel = $state('');

	const suggestedNames = $derived(suggestedAccountNames(settings.accounts));
	const quickPickAccounts = $derived(
		settings.accounts.filter((acct) => !acct.always_frozen && acct.closed === null)
	);
	const knownIdMap = $derived(new Map(settings.account_ids.map((item) => [item.account_id, item])));

	async function saveFrozen(next: FrozenAccountEntry[]) {
		if (!settings.editable || savingFrozen) return;
		savingFrozen = true;
		frozenProblem = null;
		try {
			const done = await send('/api/settings/accounts/frozen', { frozen: next }, token);
			if (!done.ok) {
				frozenProblem = errorMessage(done);
				return;
			}
			await invalidateAll();
		} finally {
			savingFrozen = false;
		}
	}

	async function submitFrozen(event: SubmitEvent) {
		event.preventDefault();
		if (!frozenAccount.trim()) return;
		const next = addFrozenEntry(settings.frozen, frozenAccount, frozenOwner || null);
		await saveFrozen(next);
		if (!frozenProblem) {
			frozenAccount = '';
			frozenOwner = '';
		}
	}

	function removeFrozen(entry: FrozenAccountEntry) {
		const next = removeFrozenEntry(settings.frozen, entry);
		void saveFrozen(next);
	}

	function toggleQuickAccount(owner: string, name: string) {
		const next = toggleBookedFrozen(settings.frozen, owner, name);
		void saveFrozen(next);
	}

	async function saveLabels(next: AccountLabelEntry[]): Promise<boolean> {
		if (!settings.editable || savingLabels) return false;
		savingLabels = true;
		labelsProblem = null;
		try {
			const done = await send('/api/settings/accounts/labels', { labels: next }, token);
			if (!done.ok) {
				labelsProblem = errorMessage(done);
				return false;
			}
			await invalidateAll();
			return true;
		} finally {
			savingLabels = false;
		}
	}

	async function submitAddLabel(event: SubmitEvent) {
		event.preventDefault();
		const cleanedId = newAccountId.trim();
		const cleanedLabel = newLabel.trim();
		if (!cleanedId || !cleanedLabel) return;
		if (settings.labels.some((item) => item.account_id === cleanedId)) {
			labelsProblem = t('settings.labelsDuplicateError', { id: cleanedId });
			return;
		}
		const next = upsertAccountLabel(settings.labels, cleanedId, cleanedLabel);
		const ok = await saveLabels(next);
		if (ok) {
			newAccountId = '';
			newLabel = '';
		}
	}

	function startEditLabel(entry: AccountLabelEntry) {
		editingId = entry.account_id;
		editAccountId = entry.account_id;
		editLabel = entry.label;
		labelsProblem = null;
	}

	function cancelEditLabel() {
		editingId = null;
		labelsProblem = null;
	}

	async function submitEditLabel(event: SubmitEvent) {
		event.preventDefault();
		if (editingId === null) return;
		const cleanedId = editAccountId.trim();
		const cleanedLabel = editLabel.trim();
		if (!cleanedId || !cleanedLabel) return;
		if (cleanedId !== editingId && settings.labels.some((item) => item.account_id === cleanedId)) {
			labelsProblem = t('settings.labelsDuplicateError', { id: cleanedId });
			return;
		}
		const next = upsertAccountLabel(settings.labels, cleanedId, cleanedLabel, editingId);
		const ok = await saveLabels(next);
		if (ok) {
			editingId = null;
		}
	}

	function deleteLabel(accountId: string) {
		const next = removeAccountLabel(settings.labels, accountId);
		if (editingId === accountId) editingId = null;
		void saveLabels(next);
	}

	const field =
		'h-11 rounded-control border border-line bg-raised px-2.5 text-small text-ink focus:border-brand focus:outline-none disabled:opacity-60 sm:h-8';
	const iconBtn =
		'inline-flex size-11 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink disabled:opacity-40 disabled:hover:bg-transparent sm:size-7';
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionAccounts') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.frozenTitle')} note={t('settings.frozenNote')}>
		{#each settings.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		{#each settings.frozen_notes as note (note)}
			<p
				class="mb-3 rounded-control border border-caution/40 bg-sunken px-3 py-2 text-small text-caution"
				role="status"
			>
				{note}
			</p>
		{/each}

		{#if !settings.frozen.length}
			<p class="text-body text-ink-secondary">{t('settings.frozenEmpty')}</p>
		{:else}
			<ul class="divide-y divide-line rounded-panel border border-line bg-page px-3">
				{#each settings.frozen as entry (frozenKey(entry))}
					<li class="flex items-center justify-between gap-3 py-2">
						<div class="flex min-w-0 flex-wrap items-center gap-2">
							<Snowflake class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
							<span class="truncate text-body font-medium text-ink">{entry.account}</span>
							<span
								class="rounded-control border border-line bg-sunken px-1.5 py-0.5 text-caption text-ink-secondary"
							>
								{entry.owner ?? t('settings.frozenAllOwners')}
							</span>
						</div>
						{#if settings.editable}
							<button
								type="button"
								class={iconBtn}
								disabled={savingFrozen}
								aria-label={t('settings.frozenRemoveAria', {
									name: entry.owner ? `${entry.owner} · ${entry.account}` : entry.account
								})}
								onclick={() => removeFrozen(entry)}
							>
								<Trash class="size-4" aria-hidden="true" />
							</button>
						{/if}
					</li>
				{/each}
			</ul>
		{/if}

		{#if settings.editable && quickPickAccounts.length}
			<div class="mt-4">
				<p class="text-caption font-medium text-ink-secondary">
					{t('settings.frozenQuickPickLabel')}
				</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.frozenQuickPickHint')}</p>
				<div class="mt-2 flex flex-wrap gap-1.5">
					{#each quickPickAccounts as acct (`${acct.owner}|${acct.name}`)}
						{@const active = isBookedFrozen(settings.frozen, acct.owner, acct.name)}
						<button
							type="button"
							disabled={savingFrozen}
							aria-pressed={active}
							onclick={() => toggleQuickAccount(acct.owner, acct.name)}
							class={cn(
								'inline-flex h-11 items-center gap-1.5 rounded-control border px-2.5 text-small transition-colors disabled:opacity-50 sm:h-8',
								active
									? 'border-brand/50 bg-brand-soft font-medium text-brand'
									: 'border-line bg-sunken text-ink-secondary hover:border-line-strong hover:text-ink'
							)}
						>
							<Snowflake class="size-3.5 shrink-0" aria-hidden="true" />
							<span>{acct.owner} · {acct.name}</span>
						</button>
					{/each}
				</div>
			</div>
		{/if}

		{#if settings.editable}
			<form onsubmit={submitFrozen} class="mt-4 flex flex-wrap items-end gap-2">
				<label class="flex min-w-0 flex-1 basis-52 flex-col gap-1 text-caption text-ink-secondary">
					{t('settings.frozenAccountLabel')}
					<input
						bind:value={frozenAccount}
						list="frozen-account-names"
						required
						disabled={savingFrozen}
						placeholder={t('settings.frozenAccountPlaceholder')}
						class="{field} w-full"
					/>
				</label>
				<datalist id="frozen-account-names">
					{#each suggestedNames as name (name)}
						<option value={name}></option>
					{/each}
				</datalist>

				<label class="flex basis-44 flex-col gap-1 text-caption text-ink-secondary">
					{t('settings.frozenOwnerLabel')}
					<select bind:value={frozenOwner} disabled={savingFrozen} class={field}>
						<option value="">{t('settings.frozenAllOwnersOption')}</option>
						{#each settings.owners as owner (owner)}
							<option value={owner}>{owner}</option>
						{/each}
					</select>
				</label>

				<button
					type="submit"
					disabled={savingFrozen || !frozenAccount.trim()}
					class="inline-flex h-11 items-center gap-1.5 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
				>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.frozenAddButton')}
				</button>
			</form>
		{/if}

		{#if frozenProblem}
			<p class="mt-3 text-small text-loss" role="alert">{frozenProblem}</p>
		{/if}

		<p class="mt-4 text-caption text-ink-muted">
			{#if settings.editable}
				{t('settings.frozenSavedHint')}
			{:else if data.session.read_only}
				{t('settings.frozenReadOnlyHint')}
			{:else}
				{t('settings.frozenNoConfigHint')}
			{/if}
		</p>
	</Panel>

	<Panel title={t('settings.labelsTitle')} note={t('settings.labelsNote')}>
		{#if !settings.labels.length}
			<p class="text-body text-ink-secondary">{t('settings.labelsEmpty')}</p>
		{:else}
			<ul class="divide-y divide-line rounded-panel border border-line bg-page px-3">
				{#each settings.labels as entry (entry.account_id)}
					{@const known = knownIdMap.get(entry.account_id)}
					<li class="py-2.5">
						{#if editingId === entry.account_id}
							<form onsubmit={submitEditLabel} class="flex flex-wrap items-end gap-2">
								<label
									class="flex min-w-0 flex-1 basis-48 flex-col gap-1 text-caption text-ink-secondary"
								>
									{t('settings.labelsIdLabel')}
									<input
										bind:value={editAccountId}
										required
										disabled={savingLabels}
										spellcheck="false"
										class="{field} w-full font-mono"
									/>
								</label>
								<label
									class="flex min-w-0 flex-1 basis-40 flex-col gap-1 text-caption text-ink-secondary"
								>
									{t('settings.labelsNameLabel')}
									<input
										bind:value={editLabel}
										required
										disabled={savingLabels}
										class="{field} w-full"
									/>
								</label>
								<div class="flex items-center gap-2">
									<button
										type="button"
										onclick={cancelEditLabel}
										class="h-11 rounded-control border border-line px-3 text-small text-ink-secondary hover:text-ink sm:h-8"
									>
										{t('accounts.cancel')}
									</button>
									<button
										type="submit"
										disabled={savingLabels || !editAccountId.trim() || !editLabel.trim()}
										class="h-11 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
									>
										{savingLabels ? t('settings.saving') : t('settings.save')}
									</button>
								</div>
							</form>
						{:else}
							<div class="flex items-center justify-between gap-3">
								<div class="min-w-0">
									<div class="flex flex-wrap items-baseline gap-2">
										<span class="font-mono text-small text-ink">{entry.account_id}</span>
										<span class="text-caption text-ink-muted" aria-hidden="true">→</span>
										<span class="text-body font-medium text-ink">{entry.label}</span>
									</div>
									{#if known}
										<p class="mt-0.5 text-caption text-ink-muted">
											{known.owner} · {known.label}
										</p>
									{/if}
								</div>
								{#if settings.editable}
									<div class="flex shrink-0 items-center gap-1">
										<button
											type="button"
											class={iconBtn}
											disabled={savingLabels}
											aria-label={t('settings.labelsEditAria', { id: entry.account_id })}
											onclick={() => startEditLabel(entry)}
										>
											<Pencil class="size-4" aria-hidden="true" />
										</button>
										<button
											type="button"
											class={iconBtn}
											disabled={savingLabels}
											aria-label={t('settings.labelsRemoveAria', { id: entry.account_id })}
											onclick={() => deleteLabel(entry.account_id)}
										>
											<Trash class="size-4" aria-hidden="true" />
										</button>
									</div>
								{/if}
							</div>
						{/if}
					</li>
				{/each}
			</ul>
		{/if}

		{#if settings.editable}
			<form onsubmit={submitAddLabel} class="mt-4 flex flex-wrap items-end gap-2">
				<label class="flex min-w-0 flex-1 basis-52 flex-col gap-1 text-caption text-ink-secondary">
					{t('settings.labelsIdLabel')}
					<input
						bind:value={newAccountId}
						list="known-account-ids"
						required
						disabled={savingLabels}
						spellcheck="false"
						placeholder={t('settings.labelsIdPlaceholder')}
						class="{field} w-full font-mono"
					/>
				</label>
				<datalist id="known-account-ids">
					{#each settings.account_ids as item (`${item.account_id}|${item.owner}|${item.source}`)}
						<option value={item.account_id}>{item.owner} · {item.label}</option>
					{/each}
				</datalist>

				<label class="flex min-w-0 flex-1 basis-44 flex-col gap-1 text-caption text-ink-secondary">
					{t('settings.labelsNameLabel')}
					<input
						bind:value={newLabel}
						required
						disabled={savingLabels}
						placeholder={t('settings.labelsNamePlaceholder')}
						class="{field} w-full"
					/>
				</label>

				<button
					type="submit"
					disabled={savingLabels || !newAccountId.trim() || !newLabel.trim()}
					class="inline-flex h-11 items-center gap-1.5 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
				>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.labelsAddButton')}
				</button>
			</form>
		{/if}

		{#if labelsProblem}
			<p class="mt-3 text-small text-loss" role="alert">{labelsProblem}</p>
		{/if}

		<p class="mt-4 text-caption text-ink-muted">
			{#if settings.editable}
				{t('settings.labelsSavedHint')}
			{:else if data.session.read_only}
				{t('settings.labelsReadOnlyHint')}
			{:else}
				{t('settings.labelsNoConfigHint')}
			{/if}
		</p>
	</Panel>
</div>
