<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { tick } from 'svelte';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { getLanguage, setLanguage, t, type Language } from '#lib/i18n/index.svelte.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import {
		addCurrency,
		availableCurrencies,
		moveCurrency,
		removeCurrency
	} from '#lib/settings/currencies.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const settings = $derived(data.currencies);
	let languageProblem = $state<string | null>(null);
	let currencyProblem = $state<string | null>(null);
	let savingCurrency = $state(false);

	type CurrencyModal = { kind: 'add' } | { kind: 'confirm-remove'; code: string };

	let modal = $state<CurrencyModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let addButtonRef = $state<HTMLButtonElement | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);
	let toAdd = $state('');

	const returnFocus = () => triggerRef;

	const languageNames: Record<Language, () => string> = {
		en: () => t('settings.languageEn'),
		it: () => t('settings.languageIt')
	};

	const languageOptions = $derived(
		settings.languages.map((lang) => ({
			value: lang,
			label: `${lang.toUpperCase()} · ${languageNames[lang]()}`
		}))
	);

	const currencyOptions = $derived(
		settings.currencies.map((code) => ({
			value: code,
			label: code
		}))
	);

	const remaining = $derived(availableCurrencies(settings.currencies, settings.table_currencies));
	const effectiveToAdd = $derived(remaining.includes(toAdd) ? toAdd : (remaining[0] ?? ''));

	function openAdd() {
		if (!remaining.length || savingCurrency || busy) return;
		triggerRef = addButtonRef;
		toAdd = remaining[0] ?? '';
		problem = null;
		modal = { kind: 'add' };
	}

	function openRemove(code: string, trigger: HTMLElement | null) {
		if (settings.table_currencies.length <= 1 || savingCurrency || busy) return;
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-remove', code };
	}

	function closeModal() {
		if (busy) return;
		modal = null;
		problem = null;
	}

	async function chooseLanguage(chosen: Language) {
		if (chosen === getLanguage()) return;
		languageProblem = null;
		const done = await send('/api/language', { language: chosen }, data.session.token);
		if (!done.ok) {
			languageProblem = errorMessage(done);
			return;
		}
		setLanguage(chosen);
		await invalidateAll();
	}

	async function updateCurrencies(
		patch: { currency?: string; table_currencies?: string[] },
		inModal: boolean
	): Promise<boolean> {
		if (!settings.editable || savingCurrency || busy) return false;
		if (inModal) {
			busy = true;
			problem = null;
		} else {
			savingCurrency = true;
			currencyProblem = null;
		}
		try {
			const done = await send('/api/settings/currencies', patch, data.session.token);
			if (!done.ok) {
				const message = errorMessage(done);
				if (inModal) problem = message;
				else currencyProblem = message;
				return false;
			}
			await invalidateAll();
			return true;
		} finally {
			if (inModal) busy = false;
			else savingCurrency = false;
		}
	}

	function chooseDefaultCurrency(chosen: string) {
		if (chosen === settings.currency) return;
		void updateCurrencies({ currency: chosen }, false);
	}

	async function moveColumn(index: number, delta: -1 | 1, trigger: HTMLButtonElement | null) {
		if (!settings.editable || savingCurrency || busy) return;
		const code = settings.table_currencies[index];
		if (!code) return;
		const wasFocused = trigger !== null && document.activeElement === trigger;
		const next = moveCurrency(settings.table_currencies, index, delta);
		const ok = await updateCurrencies({ table_currencies: next }, false);
		if (ok && wasFocused) {
			await tick();
			const preferred = delta === -1 ? 'up' : 'down';
			const fallback = delta === -1 ? 'down' : 'up';
			const escaped = CSS.escape(code);
			const nextBtn =
				document.querySelector<HTMLButtonElement>(
					`button[data-currency="${escaped}"][data-move="${preferred}"]:not(:disabled)`
				) ??
				document.querySelector<HTMLButtonElement>(
					`button[data-currency="${escaped}"][data-move="${fallback}"]:not(:disabled)`
				);
			nextBtn?.focus();
		}
	}

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		if (!effectiveToAdd || busy) return;
		const next = addCurrency(settings.table_currencies, effectiveToAdd);
		const ok = await updateCurrencies({ table_currencies: next }, true);
		if (ok) modal = null;
	}

	async function confirmRemove() {
		if (modal?.kind !== 'confirm-remove' || settings.table_currencies.length <= 1 || busy) return;
		const next = removeCurrency(settings.table_currencies, modal.code);
		const ok = await updateCurrencies({ table_currencies: next }, true);
		if (ok) modal = null;
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionCurrencies') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.languageTitle')} note={t('settings.languageNote')}>
		<Segmented
			label={t('settings.languageLabel')}
			value={getLanguage()}
			options={languageOptions}
			onchange={chooseLanguage}
		/>

		{#if languageProblem}
			<p class="mt-3 text-small text-loss" role="alert">{languageProblem}</p>
		{/if}
	</Panel>

	<Panel title={t('settings.currenciesTitle')} note={t('settings.currenciesNote')}>
		{#snippet actions()}
			{#if settings.editable && remaining.length}
				<Button
					bind:ref={addButtonRef}
					variant="primary"
					aria-busy={savingCurrency || undefined}
					onclick={openAdd}
				>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.currencyAddDialogButton')}
				</Button>
			{/if}
		{/snippet}

		{#each settings.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		<div class="flex flex-wrap items-center justify-between gap-3">
			<div class="min-w-0">
				<p class="text-body font-medium text-ink">{t('settings.currencyDefault')}</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.currencyDefaultHint')}</p>
			</div>
			<div aria-busy={savingCurrency || undefined}>
				<Segmented
					label={t('settings.currencyDefault')}
					value={settings.currency}
					options={currencyOptions}
					disabled={!settings.editable}
					onchange={chooseDefaultCurrency}
				/>
			</div>
		</div>

		<div class="mt-5 border-t border-line pt-5">
			<div class="mb-2.5 min-w-0">
				<p class="text-body font-medium text-ink">{t('settings.currencyTable')}</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.currencyTableHint')}</p>
			</div>

			<SettingsList as="ol">
				{#each settings.table_currencies as code, index (code)}
					<SettingsRow>
						{#snippet leading()}
							<span class="inline-block w-4 text-right text-caption text-ink-muted tabular-nums">
								{index + 1}
							</span>
						{/snippet}

						<span class="text-body font-medium text-ink">{code}</span>

						{#snippet actions()}
							{#if settings.editable}
								<Button
									variant="ghost"
									size="icon"
									data-currency={code}
									data-move="up"
									aria-label={t('settings.currencyMoveUpAria', { code })}
									title={t('settings.currencyMoveUpAria', { code })}
									disabled={index === 0}
									aria-busy={savingCurrency || undefined}
									onclick={(event) => void moveColumn(index, -1, event.currentTarget)}
								>
									<ArrowUp class="size-4" aria-hidden="true" />
								</Button>
								<Button
									variant="ghost"
									size="icon"
									data-currency={code}
									data-move="down"
									aria-label={t('settings.currencyMoveDownAria', { code })}
									title={t('settings.currencyMoveDownAria', { code })}
									disabled={index === settings.table_currencies.length - 1}
									aria-busy={savingCurrency || undefined}
									onclick={(event) => void moveColumn(index, 1, event.currentTarget)}
								>
									<ArrowDown class="size-4" aria-hidden="true" />
								</Button>
								<Button
									variant="danger-ghost"
									size="icon"
									aria-label={t('settings.currencyRemoveAria', { code })}
									title={settings.table_currencies.length <= 1
										? t('settings.currencyKeepOneHint')
										: t('accounts.remove')}
									disabled={settings.table_currencies.length <= 1}
									aria-busy={savingCurrency || undefined}
									onclick={(event) => openRemove(code, event.currentTarget)}
								>
									<Trash class="size-4" aria-hidden="true" />
								</Button>
							{/if}
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		</div>

		{#if currencyProblem}
			<p class="mt-3 text-small text-loss" role="alert">{currencyProblem}</p>
		{/if}

		{#if !settings.editable}
			<p class="mt-4 text-caption text-ink-muted">
				{#if data.session.read_only}
					{t('settings.currencyReadOnlyHint')}
				{:else}
					{t('settings.currencyNoConfigHint')}
				{/if}
			</p>
		{/if}
	</Panel>
</div>

<Dialog
	open={modal?.kind === 'add'}
	title={t('settings.currencyAddDialogTitle')}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
>
	{#if modal?.kind === 'add'}
		<form onsubmit={submitAdd} class="flex flex-col gap-4">
			<Field label={t('settings.currencyAddLabel')}>
				<select
					value={effectiveToAdd}
					onchange={(event) => (toAdd = event.currentTarget.value)}
					disabled={busy}
					class={controlClass({ className: 'w-full' })}
				>
					{#each remaining as code (code)}
						<option value={code}>{code}</option>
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
				<Button type="submit" variant="primary" disabled={busy || !effectiveToAdd}>
					{busy ? t('settings.saving') : t('settings.currencyAddButton')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<ConfirmDialog
	open={modal?.kind === 'confirm-remove'}
	title={modal?.kind === 'confirm-remove'
		? t('settings.currencyConfirmRemoveTitle', { code: modal.code })
		: ''}
	message={modal?.kind === 'confirm-remove'
		? t('settings.currencyConfirmRemove', { code: modal.code })
		: ''}
	confirmLabel={t('accounts.remove')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmRemove}
	oncancel={closeModal}
/>
