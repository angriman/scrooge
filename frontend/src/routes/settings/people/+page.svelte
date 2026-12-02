<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, getWithToken, send } from '#lib/api.js';
	import { day } from '#lib/format/date.js';
	import { joinList, t } from '#lib/i18n/index.svelte.js';
	import {
		cleanPatterns,
		configuredNames,
		peopleTestQuery,
		removeBlockReason,
		type RemoveBlockReason
	} from '#lib/settings/people.js';
	import type { CounterpartyPatternTest, ListedPerson } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const listed = $derived(data.people);
	const token = $derived(data.session.token);
	const configured = $derived(configuredNames(listed.people));

	let savingDefault = $state(false);
	let defaultProblem = $state<string | null>(null);

	let editingOwner = $state<string | null>(null);
	let editPatterns = $state<string[]>([]);
	let savingEdit = $state(false);
	let editProblem = $state<string | null>(null);

	let removingOwner = $state<string | null>(null);
	let removeProblem = $state<string | null>(null);

	let addOpen = $state(false);
	let newName = $state('');
	let newPatterns = $state<string[]>(['']);
	let savingAdd = $state(false);
	let addProblem = $state<string | null>(null);

	// Shared Python regex tester panel (used from view chips, edit form, or add form).
	let testPattern = $state<string | null>(null);
	let testSample = $state('');
	let testing = $state(false);
	let testResult = $state<CounterpartyPatternTest | null>(null);

	const defaultOptions = $derived(configured.map((name) => ({ value: name, label: name })));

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
				return;
			}
			await invalidateAll();
		} finally {
			savingDefault = false;
		}
	}

	function startEdit(person: ListedPerson) {
		editingOwner = person.name;
		editPatterns = person.patterns.length ? [...person.patterns] : [''];
		editProblem = null;
	}

	function cancelEdit() {
		editingOwner = null;
		editProblem = null;
	}

	async function saveEdit(event: SubmitEvent) {
		event.preventDefault();
		if (!editingOwner || savingEdit) return;
		savingEdit = true;
		editProblem = null;
		try {
			const cleaned = cleanPatterns(editPatterns);
			const done = await send(
				'/api/settings/people/update',
				{ name: editingOwner, patterns: cleaned },
				token
			);
			if (!done.ok) {
				editProblem = errorMessage(done);
				return;
			}
			editingOwner = null;
			await invalidateAll();
		} finally {
			savingEdit = false;
		}
	}

	async function removePerson(person: ListedPerson) {
		if (!listed.editable || removingOwner) return;
		if (!confirm(t('settings.peopleConfirmRemove', { name: person.name }))) return;
		removingOwner = person.name;
		removeProblem = null;
		try {
			const done = await send('/api/settings/people/remove', { name: person.name }, token);
			if (!done.ok) {
				removeProblem = errorMessage(done);
				return;
			}
			if (editingOwner === person.name) editingOwner = null;
			await invalidateAll();
		} finally {
			removingOwner = null;
		}
	}

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		if (!listed.editable || savingAdd) return;
		savingAdd = true;
		addProblem = null;
		try {
			const done = await send(
				'/api/settings/people/add',
				{ name: newName.trim(), patterns: cleanPatterns(newPatterns) },
				token
			);
			if (!done.ok) {
				addProblem = errorMessage(done);
				return;
			}
			newName = '';
			newPatterns = [''];
			addOpen = false;
			await invalidateAll();
		} finally {
			savingAdd = false;
		}
	}

	async function runTest(pattern: string) {
		if (!pattern.trim()) return;
		testPattern = pattern;
		testing = true;
		const answer = await getWithToken<CounterpartyPatternTest>(
			`/api/settings/people/test?${peopleTestQuery(pattern, testSample)}`,
			token
		);
		testResult = answer.ok
			? answer.sent
			: {
					count: 0,
					rows: [],
					sample_matched: null,
					errors: [errorMessage(answer) ?? t('api.changeRefused')]
				};
		testing = false;
	}

	function closeTest() {
		testPattern = null;
		testResult = null;
	}

	const rowsLabel = (count: number) =>
		count === 1 ? t('settings.committedRowOne') : t('settings.committedRowMany', { count });

	const field =
		'h-11 rounded-control border border-line bg-raised px-2 text-small text-ink focus:border-brand focus:outline-none disabled:opacity-60 sm:h-8';
	const iconBtn =
		'inline-flex size-11 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink disabled:opacity-40 disabled:hover:bg-transparent sm:size-7';
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionPeople') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	{#if configured.length}
		<Panel title={t('settings.peopleDefaultTitle')} note={t('settings.peopleDefaultNote')}>
			<div class="flex flex-wrap items-center gap-3">
				{#if configured.length <= 4}
					<Segmented
						label={t('settings.peopleDefaultLabel')}
						value={listed.default_owner ?? ''}
						options={defaultOptions}
						disabled={!listed.editable || savingDefault}
						onchange={chooseDefaultOwner}
					/>
				{:else}
					<select
						value={listed.default_owner ?? ''}
						disabled={!listed.editable || savingDefault}
						aria-label={t('settings.peopleDefaultLabel')}
						onchange={(event) => chooseDefaultOwner(event.currentTarget.value)}
						class={field}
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
		{#each listed.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		{#if testPattern !== null}
			<div class="mb-4 rounded-panel border border-line bg-sunken p-3" aria-live="polite">
				<div class="flex flex-wrap items-center justify-between gap-2">
					<p class="text-small font-medium text-ink">
						{t('settings.peopleTestTitle', { pattern: testPattern })}
					</p>
					<button
						type="button"
						onclick={closeTest}
						class="text-caption text-ink-secondary hover:text-ink"
					>
						{t('settings.peopleCloseTest')}
					</button>
				</div>
				<form
					onsubmit={(event) => {
						event.preventDefault();
						if (testPattern !== null) void runTest(testPattern);
					}}
					class="mt-2 flex flex-wrap items-end gap-2"
				>
					<label
						class="flex min-w-0 flex-1 basis-56 flex-col gap-1 text-caption text-ink-secondary"
					>
						{t('settings.peopleSampleLabel')}
						<input
							bind:value={testSample}
							placeholder={t('settings.peopleSamplePlaceholder')}
							class="{field} w-full"
						/>
					</label>
					<button
						type="submit"
						disabled={testing}
						class="h-11 rounded-control border border-line bg-raised px-3 text-small text-ink hover:border-line-strong disabled:opacity-60 sm:h-8"
					>
						{testing ? t('settings.trying') : t('settings.try')}
					</button>
				</form>
				{#if testResult}
					<div class="mt-2.5">
						{#each testResult.errors as error (error)}
							<p class="text-small text-loss" role="alert">{error}</p>
						{/each}
						{#if testResult.sample_matched !== null}
							<p
								class="text-small font-medium {testResult.sample_matched
									? 'text-gain'
									: 'text-ink-muted'}"
							>
								{testResult.sample_matched
									? t('settings.peopleSampleMatched')
									: t('settings.peopleSampleNotMatched')}
							</p>
						{/if}
						{#if !testResult.errors.length}
							<p class="mt-1 text-small text-ink-secondary">
								{t('settings.matchesCountPrefix', {
									rows: rowsLabel(testResult.count),
									tail:
										testResult.count > testResult.rows.length
											? t('settings.matchesNewestTail', { shown: testResult.rows.length })
											: testResult.count
												? ':'
												: '.'
								})}
							</p>
							{#if testResult.rows.length}
								<ul class="mt-2 max-h-60 divide-y divide-line overflow-y-auto">
									{#each testResult.rows as row (row.id)}
										<li
											class="grid grid-cols-[auto_minmax(0,1fr)_auto] items-baseline gap-x-3 py-1.5 text-small"
										>
											<span class="text-ink-muted tabular-nums">{day(row.date)}</span>
											<span class="min-w-0 truncate text-ink" title={row.description}>
												{row.counterparty || row.description}
												<span class="text-ink-muted">· {row.owner}</span>
											</span>
											<Amount value={row.amount} currency={row.currency} class="text-ink" />
										</li>
									{/each}
								</ul>
							{/if}
						{/if}
					</div>
				{/if}
			</div>
		{/if}

		{#if removeProblem}
			<p class="mb-3 text-small text-loss" role="alert">{removeProblem}</p>
		{/if}

		{#if !listed.people.length}
			<p class="text-body text-ink-secondary">{t('settings.peopleEmpty')}</p>
		{:else}
			<div class="flex flex-col divide-y divide-line">
				{#each listed.people as person (person.name)}
					{@const openAccounts = person.accounts.filter((account) => account.closed === null)}
					{@const closedAccounts = person.accounts.filter((account) => account.closed !== null)}
					{@const blockReason = removeBlockReason(person, listed.default_owner, configured.length)}
					<section class="py-4 first:pt-0 last:pb-0">
						<div class="flex flex-wrap items-center justify-between gap-2">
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

							{#if listed.editable && person.configured}
								<div class="flex items-center gap-2">
									{#if blockReason}
										<span class="text-caption text-ink-muted">{blockReasonText(blockReason)}</span>
									{/if}
									<button
										type="button"
										class={iconBtn}
										aria-label={t('settings.peopleRemoveAria', { name: person.name })}
										title={blockReason ? blockReasonText(blockReason) : t('accounts.remove')}
										disabled={blockReason !== null || removingOwner === person.name}
										onclick={() => removePerson(person)}
									>
										<Trash class="size-4" aria-hidden="true" />
									</button>
								</div>
							{/if}
						</div>

						<div class="mt-2">
							<div class="flex flex-wrap items-center justify-between gap-2">
								<p class="text-caption font-medium text-ink-secondary">
									{t('settings.peoplePatterns')}
								</p>
								{#if listed.editable && person.configured && editingOwner !== person.name}
									<button
										type="button"
										onclick={() => startEdit(person)}
										class="inline-flex items-center gap-1 text-caption text-ink-secondary hover:text-ink"
									>
										<Pencil class="size-3.5" aria-hidden="true" />
										{t('settings.peopleEditPatterns')}
									</button>
								{/if}
							</div>

							{#if editingOwner === person.name}
								<form onsubmit={saveEdit} class="mt-2 flex flex-col gap-2">
									{#each editPatterns as _, index (index)}
										<div class="flex flex-wrap items-center gap-2">
											<input
												bind:value={editPatterns[index]}
												maxlength="200"
												spellcheck="false"
												placeholder={t('settings.peoplePatternPlaceholder')}
												aria-label={t('settings.peoplePatternAria', { index: index + 1 })}
												class="{field} min-w-0 flex-1 font-mono"
											/>
											<button
												type="button"
												disabled={!editPatterns[index].trim() || testing}
												onclick={() => runTest(editPatterns[index])}
												class="h-11 rounded-control border border-line px-2.5 text-small text-ink-secondary hover:text-ink disabled:opacity-40 sm:h-8"
											>
												{t('settings.try')}
											</button>
											<button
												type="button"
												class={iconBtn}
												aria-label={t('settings.peopleRemovePatternAria', {
													pattern: editPatterns[index] || String(index + 1)
												})}
												onclick={() => {
													editPatterns = editPatterns.filter((__, i) => i !== index);
												}}
											>
												<Trash class="size-4" aria-hidden="true" />
											</button>
										</div>
									{/each}
									<div class="mt-1 flex flex-wrap items-center gap-2">
										<button
											type="button"
											onclick={() => (editPatterns = [...editPatterns, ''])}
											class="inline-flex h-11 items-center gap-1 rounded-control border border-line px-3 text-small text-ink-secondary hover:text-ink sm:h-8"
										>
											<Plus class="size-3.5" aria-hidden="true" />
											{t('settings.peopleAddPattern')}
										</button>
										<div class="flex-1"></div>
										<button
											type="button"
											onclick={cancelEdit}
											class="h-11 rounded-control border border-line px-3 text-small text-ink-secondary hover:text-ink sm:h-8"
										>
											{t('accounts.cancel')}
										</button>
										<button
											type="submit"
											disabled={savingEdit}
											class="h-11 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
										>
											{savingEdit ? t('settings.saving') : t('settings.save')}
										</button>
									</div>
									{#if editProblem}
										<p class="text-small text-loss" role="alert">{editProblem}</p>
									{/if}
								</form>
							{:else if person.patterns.length}
								<div class="mt-1 flex flex-wrap gap-1.5">
									{#each person.patterns as pattern (pattern)}
										<button
											type="button"
											onclick={() => runTest(pattern)}
											aria-label={t('settings.peopleTestPatternAria', { pattern })}
											title={t('settings.tryPatternTitle')}
											class="rounded-control border border-line bg-sunken px-2 py-0.5 font-mono text-caption text-ink hover:border-brand/60"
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
									<ul class="mt-1 divide-y divide-line">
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
									</ul>
								{/if}

								{#if closedAccounts.length}
									<p class="mt-3 text-caption font-medium text-ink-muted">
										{t('settings.peopleClosedAccounts')}
									</p>
									<ul class="mt-1 divide-y divide-line">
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
									</ul>
								{/if}
							{/if}
						</div>
					</section>
				{/each}
			</div>
		{/if}

		{#if listed.editable}
			<details bind:open={addOpen} class="mt-4 border-t border-line pt-4">
				<summary class="cursor-pointer text-small font-medium text-ink hover:text-brand">
					{t('settings.peopleAddSummary')}
				</summary>
				<form onsubmit={submitAdd} class="mt-3 flex flex-col gap-3">
					<label class="flex max-w-xs flex-col gap-1 text-caption text-ink-secondary">
						{t('settings.peopleNameLabel')}
						<input
							bind:value={newName}
							required
							maxlength="60"
							placeholder={t('settings.peopleNamePlaceholder')}
							class={field}
						/>
					</label>

					<div class="flex flex-col gap-2">
						<p class="text-caption text-ink-secondary">{t('settings.peoplePatterns')}</p>
						{#each newPatterns as _, index (index)}
							<div class="flex flex-wrap items-center gap-2">
								<input
									bind:value={newPatterns[index]}
									maxlength="200"
									spellcheck="false"
									placeholder={t('settings.peoplePatternPlaceholder')}
									aria-label={t('settings.peoplePatternAria', { index: index + 1 })}
									class="{field} min-w-0 flex-1 font-mono"
								/>
								<button
									type="button"
									disabled={!newPatterns[index].trim() || testing}
									onclick={() => runTest(newPatterns[index])}
									class="h-11 rounded-control border border-line px-2.5 text-small text-ink-secondary hover:text-ink disabled:opacity-40 sm:h-8"
								>
									{t('settings.try')}
								</button>
								{#if newPatterns.length > 1}
									<button
										type="button"
										class={iconBtn}
										aria-label={t('settings.peopleRemovePatternAria', {
											pattern: newPatterns[index] || String(index + 1)
										})}
										onclick={() => {
											newPatterns = newPatterns.filter((__, i) => i !== index);
										}}
									>
										<Trash class="size-4" aria-hidden="true" />
									</button>
								{/if}
							</div>
						{/each}
						<div class="flex flex-wrap items-center gap-2">
							<button
								type="button"
								onclick={() => (newPatterns = [...newPatterns, ''])}
								class="inline-flex h-11 items-center gap-1 rounded-control border border-line px-3 text-small text-ink-secondary hover:text-ink sm:h-8"
							>
								<Plus class="size-3.5" aria-hidden="true" />
								{t('settings.peopleAddPattern')}
							</button>
							<button
								type="submit"
								disabled={savingAdd || !newName.trim()}
								class="h-11 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
							>
								{savingAdd ? t('settings.peopleAdding') : t('settings.peopleAddButton')}
							</button>
						</div>
					</div>
					{#if addProblem}
						<p class="text-small text-loss" role="alert">{addProblem}</p>
					{/if}
				</form>
			</details>
		{/if}

		<p class="mt-4 text-caption text-ink-muted">
			{#if listed.editable}
				{t('settings.peopleSavedHint')}
			{:else if data.session.read_only}
				{t('settings.peopleReadOnlyHint')}
			{:else}
				{t('settings.peopleNoConfigHint')}
			{/if}
		</p>
	</Panel>
</div>
