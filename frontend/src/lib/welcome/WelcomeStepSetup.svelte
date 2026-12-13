<!--
@component
Step 1 of `/welcome`: confirm display currency & language, review/edit household people and
statement counterparty patterns, and choose Net worth first vs. Track every expense mode.
-->
<script lang="ts">
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import Check from '@lucide/svelte/icons/check';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import { RadioGroup } from 'bits-ui';
	import { errorMessage, send } from '#lib/api.js';
	import { getLanguage, setLanguage, t, type Language } from '#lib/i18n/index.svelte.js';
	import PersonPatternsEditor from '#lib/settings/PersonPatternsEditor.svelte';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import { cleanPatterns } from '#lib/settings/people.js';
	import type {
		ListedPerson,
		Session,
		SettingsCategories,
		SettingsCurrencies,
		SettingsPeople
	} from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';

	type TrackingMode = 'networth' | 'expenses';

	interface Props {
		session: Session;
		currencies: SettingsCurrencies;
		people: SettingsPeople;
		categories: SettingsCategories;
		onupdated: () => Promise<void>;
		oncontinue: () => void;
	}

	let { session, currencies, people, categories, onupdated, oncontinue }: Props = $props();

	const token = $derived(session.token);

	let savingCurrency = $state(false);
	let currencyProblem = $state<string | null>(null);
	let savingLanguage = $state(false);
	let languageProblem = $state<string | null>(null);

	let savingMode = $state(false);
	let pendingMode = $state<TrackingMode | null>(null);
	let modeProblem = $state<string | null>(null);

	type PeopleModal = { kind: 'add' } | { kind: 'edit-patterns'; person: ListedPerson };
	let modal = $state<PeopleModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let addButtonRef = $state<HTMLButtonElement | null>(null);
	let modalBusy = $state(false);
	let modalProblem = $state<string | null>(null);
	let newName = $state('');
	let newPatterns = $state<string[]>(['']);
	let editPatterns = $state<string[]>(['']);

	const returnFocus = () => triggerRef;

	const languageNames: Record<Language, () => string> = {
		en: () => t('settings.languageEn'),
		it: () => t('settings.languageIt')
	};

	const languageOptions = $derived(
		currencies.languages.map((lang) => ({
			value: lang,
			label: `${lang.toUpperCase()} · ${languageNames[lang]()}`
		}))
	);

	const currencyOptions = $derived(
		currencies.currencies.map((code) => ({
			value: code,
			label: code
		}))
	);

	// Derive from `categories.unmatched !== null` so localized labels ("Non categorizzato") match too.
	const trackingMode = $derived<TrackingMode>(
		pendingMode ?? (categories.unmatched !== null ? 'networth' : 'expenses')
	);

	async function chooseCurrency(chosen: string) {
		if (!currencies.editable || savingCurrency || chosen === currencies.currency) return;
		savingCurrency = true;
		currencyProblem = null;
		try {
			const done = await send('/api/settings/currencies', { currency: chosen }, token);
			if (!done.ok) {
				currencyProblem = errorMessage(done);
				return;
			}
			await onupdated();
		} finally {
			savingCurrency = false;
		}
	}

	async function chooseLanguage(chosen: Language) {
		if (savingLanguage || chosen === getLanguage()) return;
		savingLanguage = true;
		languageProblem = null;
		try {
			const done = await send('/api/language', { language: chosen }, token);
			if (!done.ok) {
				languageProblem = errorMessage(done);
				return;
			}
			setLanguage(chosen);
			await onupdated();
		} finally {
			savingLanguage = false;
		}
	}

	async function chooseTrackingMode(chosen: TrackingMode) {
		if (!categories.unmatched_editable || savingMode || chosen === trackingMode) return;
		savingMode = true;
		pendingMode = chosen;
		modeProblem = null;
		try {
			const unmatched = chosen === 'networth' ? 'Uncategorized' : null;
			const done = await send('/api/settings/categories/unmatched', { unmatched }, token);
			if (!done.ok) {
				pendingMode = null;
				modeProblem = errorMessage(done);
				return;
			}
			await onupdated();
			pendingMode = null;
		} finally {
			savingMode = false;
		}
	}

	function openAddPerson() {
		triggerRef = addButtonRef;
		newName = '';
		newPatterns = [''];
		modalProblem = null;
		modal = { kind: 'add' };
	}

	function openEditPatterns(person: ListedPerson, trigger: HTMLElement | null) {
		triggerRef = trigger;
		editPatterns = person.patterns.length ? [...person.patterns] : [''];
		modalProblem = null;
		modal = { kind: 'edit-patterns', person };
	}

	function closeModal() {
		if (modalBusy) return;
		modal = null;
		modalProblem = null;
	}

	async function submitAddPerson(event: SubmitEvent) {
		event.preventDefault();
		if (!people.editable || modalBusy || !newName.trim()) return;
		modalBusy = true;
		modalProblem = null;
		try {
			const done = await send(
				'/api/settings/people/add',
				{ name: newName.trim(), patterns: cleanPatterns(newPatterns) },
				token
			);
			if (!done.ok) {
				modalProblem = errorMessage(done);
				return;
			}
			modal = null;
			await onupdated();
		} finally {
			modalBusy = false;
		}
	}

	async function submitEditPatterns(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'edit-patterns' || !people.editable || modalBusy) return;
		modalBusy = true;
		modalProblem = null;
		try {
			const done = await send(
				'/api/settings/people/update',
				{ name: modal.person.name, patterns: cleanPatterns(editPatterns) },
				token
			);
			if (!done.ok) {
				modalProblem = errorMessage(done);
				return;
			}
			modal = null;
			await onupdated();
		} finally {
			modalBusy = false;
		}
	}
</script>

<div class="flex flex-col gap-5">
	<Panel title={t('welcome.displayTitle')} note={t('welcome.displayNote')}>
		<SettingsList>
			<SettingsRow align="center" stackActions>
				<p class="text-body font-medium text-ink">{t('settings.currencyDefault')}</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.currencyDefaultHint')}</p>

				{#snippet actions()}
					<div aria-busy={savingCurrency || undefined}>
						<Segmented
							label={t('settings.currencyDefault')}
							value={currencies.currency}
							options={currencyOptions}
							disabled={!currencies.editable}
							onchange={chooseCurrency}
						/>
					</div>
				{/snippet}
			</SettingsRow>

			<SettingsRow align="center" stackActions>
				<p class="text-body font-medium text-ink">{t('settings.languageTitle')}</p>

				{#snippet actions()}
					<div aria-busy={savingLanguage || undefined}>
						<Segmented
							label={t('settings.languageLabel')}
							value={getLanguage()}
							options={languageOptions}
							onchange={chooseLanguage}
						/>
					</div>
				{/snippet}
			</SettingsRow>
		</SettingsList>

		{#if currencyProblem}
			<p class="mt-3 text-small text-loss" role="alert">{currencyProblem}</p>
		{/if}
		{#if languageProblem}
			<p class="mt-3 text-small text-loss" role="alert">{languageProblem}</p>
		{/if}
		{#if !currencies.editable && !session.read_only}
			<p class="mt-3 text-caption text-ink-muted">{t('welcome.peopleNoConfigHint')}</p>
		{/if}
	</Panel>

	<Panel title={t('welcome.peopleTitle')} note={t('welcome.peopleNote')}>
		{#snippet actions()}
			{#if people.editable}
				<Button bind:ref={addButtonRef} variant="secondary" onclick={openAddPerson}>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.peopleAddButton')}
				</Button>
			{/if}
		{/snippet}

		{#if !people.people.length}
			<p class="text-body text-ink-secondary">{t('settings.peopleEmpty')}</p>
		{:else}
			<SettingsList>
				{#each people.people as person (person.name)}
					<SettingsRow class="py-3">
						<div class="flex flex-wrap items-center gap-2">
							<h3 class="text-body font-medium text-ink">{person.name}</h3>
							{#if people.people.length > 1 && person.name === people.default_owner}
								<span class="rounded-control bg-brand-soft px-1.5 py-0.5 text-caption text-brand">
									{t('settings.peopleDefaultBadge')}
								</span>
							{/if}
						</div>

						{#snippet actions()}
							{#if people.editable && person.configured}
								<Button
									variant="ghost"
									size="icon"
									aria-label={t('settings.peopleEditPatternsAria', { name: person.name })}
									title={t('settings.peopleEditPatterns')}
									onclick={(event) => openEditPatterns(person, event.currentTarget)}
								>
									<Pencil class="size-4" aria-hidden="true" />
								</Button>
							{/if}
						{/snippet}

						{#snippet footer()}
							<div class="mt-2">
								{#if person.patterns.length}
									<div class="flex flex-wrap gap-1.5">
										{#each person.patterns as pattern (pattern)}
											<span
												class="rounded-control border border-line bg-panel px-2 py-0.5 font-mono text-caption break-all text-ink-secondary"
											>
												{pattern}
											</span>
										{/each}
									</div>
								{:else}
									<p class="text-small text-ink-muted">{t('settings.peopleNoPatterns')}</p>
								{/if}
							</div>
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		{/if}

		{#if !people.editable && !session.read_only}
			<p class="mt-3 text-caption text-ink-muted">{t('settings.peopleNoConfigHint')}</p>
		{/if}
	</Panel>

	<Panel title={t('welcome.trackingTitle')} note={t('welcome.trackingNote')}>
		<RadioGroup.Root
			value={trackingMode}
			disabled={!categories.unmatched_editable}
			aria-label={t('welcome.trackingAria')}
			aria-busy={savingMode || undefined}
			onValueChange={(value) => {
				if (value === 'networth' || value === 'expenses') {
					void chooseTrackingMode(value);
				}
			}}
			class="grid grid-cols-1 gap-3 sm:grid-cols-2"
		>
			{#each [{ value: 'networth' as const, title: t('welcome.modeNetWorthTitle'), desc: t('welcome.modeNetWorthDesc'), recommended: true }, { value: 'expenses' as const, title: t('welcome.modeExpensesTitle'), desc: t('welcome.modeExpensesDesc'), recommended: false }] as option (option.value)}
				{@const selected = trackingMode === option.value}
				<RadioGroup.Item
					value={option.value}
					class={cn(
						'flex min-h-11 flex-col items-start gap-2 rounded-control border p-4 text-left transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none',
						selected
							? 'border-brand bg-brand-soft'
							: 'border-line bg-page/40 hover:border-line-strong hover:bg-sunken/60',
						!categories.unmatched_editable && 'cursor-not-allowed opacity-70'
					)}
				>
					<span class="flex w-full items-center justify-between gap-2">
						<span class="flex flex-wrap items-center gap-2">
							<span class="text-body font-medium text-ink">{option.title}</span>
							{#if option.recommended}
								<span
									class="rounded-control bg-panel px-1.5 py-0.5 text-caption font-medium text-brand"
								>
									{t('welcome.recommendedBadge')}
								</span>
							{/if}
						</span>
						<span
							class={cn(
								'inline-flex size-5 shrink-0 items-center justify-center rounded-full border',
								selected ? 'border-brand bg-brand text-on-brand' : 'border-line-strong bg-panel'
							)}
							aria-hidden="true"
						>
							{#if selected}
								<Check class="size-3" strokeWidth={3} />
							{/if}
						</span>
					</span>
					<span class="text-small leading-relaxed text-ink-secondary">{option.desc}</span>
				</RadioGroup.Item>
			{/each}
		</RadioGroup.Root>

		{#if modeProblem}
			<p class="mt-3 text-small text-loss" role="alert">{modeProblem}</p>
		{/if}
		{#if !categories.unmatched_editable && !session.read_only}
			<p class="mt-3 text-caption text-ink-muted">{t('welcome.trackingNoConfigHint')}</p>
		{/if}
	</Panel>

	<div class="flex items-center justify-end gap-3 pt-1">
		<Button variant="primary" onclick={oncontinue}>
			{t('welcome.continue')}
			<ArrowRight class="size-4" aria-hidden="true" />
		</Button>
	</div>
</div>

<Dialog
	open={modal?.kind === 'add'}
	title={t('settings.peopleAddDialogTitle')}
	dismissible={!modalBusy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'add'}
		<form onsubmit={submitAddPerson} class="flex flex-col gap-4">
			<Field label={t('settings.peopleNameLabel')}>
				<input
					bind:value={newName}
					required
					maxlength="60"
					disabled={modalBusy}
					placeholder={t('settings.peopleNamePlaceholder')}
					class={controlClass({ className: 'w-full' })}
				/>
			</Field>

			<PersonPatternsEditor bind:patterns={newPatterns} {token} disabled={modalBusy} />

			{#if modalProblem}
				<p class="text-small text-loss" role="alert">{modalProblem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={modalBusy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={modalBusy || !newName.trim()}>
					{modalBusy ? t('settings.peopleAdding') : t('settings.peopleAddButton')}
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
	dismissible={!modalBusy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'edit-patterns'}
		<form onsubmit={submitEditPatterns} class="flex flex-col gap-4">
			<PersonPatternsEditor bind:patterns={editPatterns} {token} disabled={modalBusy} />

			{#if modalProblem}
				<p class="text-small text-loss" role="alert">{modalProblem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={modalBusy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={modalBusy}>
					{modalBusy ? t('settings.saving') : t('settings.save')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>
