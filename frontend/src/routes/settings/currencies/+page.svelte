<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { getLanguage, setLanguage, t, type Language } from '#lib/i18n/index.svelte.js';
	import {
		addCurrency,
		availableCurrencies,
		moveCurrency,
		removeCurrency
	} from '#lib/settings/currencies.js';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const settings = $derived(data.currencies);
	let languageProblem = $state<string | null>(null);
	let currencyProblem = $state<string | null>(null);
	let savingCurrency = $state(false);
	let toAdd = $state('');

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

	$effect(() => {
		if (!remaining.includes(toAdd)) {
			toAdd = remaining[0] ?? '';
		}
	});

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

	async function updateCurrencies(patch: { currency?: string; table_currencies?: string[] }) {
		if (!settings.editable || savingCurrency) return;
		savingCurrency = true;
		currencyProblem = null;
		try {
			const done = await send('/api/settings/currencies', patch, data.session.token);
			if (!done.ok) {
				currencyProblem = errorMessage(done);
				return;
			}
			await invalidateAll();
		} finally {
			savingCurrency = false;
		}
	}

	function chooseDefaultCurrency(chosen: string) {
		if (chosen === settings.currency) return;
		void updateCurrencies({ currency: chosen });
	}

	function moveColumn(index: number, delta: -1 | 1) {
		const next = moveCurrency(settings.table_currencies, index, delta);
		void updateCurrencies({ table_currencies: next });
	}

	function removeColumn(code: string) {
		if (settings.table_currencies.length <= 1) return;
		const next = removeCurrency(settings.table_currencies, code);
		void updateCurrencies({ table_currencies: next });
	}

	function addColumn(event: SubmitEvent) {
		event.preventDefault();
		if (!toAdd) return;
		const next = addCurrency(settings.table_currencies, toAdd);
		void updateCurrencies({ table_currencies: next });
	}

	const iconButton =
		'inline-flex size-11 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink disabled:opacity-40 disabled:hover:bg-transparent sm:size-7';
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionCurrencies') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.languageTitle')} note={t('settings.languageNote')}>
		<div class="flex flex-wrap items-center gap-3">
			<Segmented
				label={t('settings.languageLabel')}
				value={getLanguage()}
				options={languageOptions}
				onchange={chooseLanguage}
			/>
		</div>
		{#if languageProblem}
			<p class="mt-2 text-small text-loss" role="alert">{languageProblem}</p>
		{/if}
	</Panel>

	<Panel title={t('settings.currenciesTitle')} note={t('settings.currenciesNote')}>
		{#each settings.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		<div class="divide-y divide-line">
			<div class="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0">
				<div class="min-w-0">
					<p class="text-body font-medium text-ink">{t('settings.currencyDefault')}</p>
					<p class="mt-0.5 text-caption text-ink-muted">{t('settings.currencyDefaultHint')}</p>
				</div>
				<Segmented
					label={t('settings.currencyDefault')}
					value={settings.currency}
					options={currencyOptions}
					disabled={!settings.editable || savingCurrency}
					onchange={chooseDefaultCurrency}
				/>
			</div>

			<div class="py-3 last:pb-0">
				<div class="min-w-0">
					<p class="text-body font-medium text-ink">{t('settings.currencyTable')}</p>
					<p class="mt-0.5 text-caption text-ink-muted">{t('settings.currencyTableHint')}</p>
				</div>

				<ol class="mt-3 divide-y divide-line rounded-panel border border-line bg-sunken/35 px-3">
					{#each settings.table_currencies as code, index (code)}
						<li class="flex items-center justify-between gap-3 py-2">
							<div class="flex items-baseline gap-3">
								<span class="w-4 text-right text-caption text-ink-muted tabular-nums">
									{index + 1}
								</span>
								<span class="text-body font-medium text-ink">{code}</span>
							</div>
							{#if settings.editable}
								<div class="flex items-center gap-1">
									<button
										type="button"
										class={iconButton}
										aria-label={t('settings.currencyMoveUpAria', { code })}
										disabled={savingCurrency || index === 0}
										onclick={() => moveColumn(index, -1)}
									>
										<ArrowUp class="size-4" aria-hidden="true" />
									</button>
									<button
										type="button"
										class={iconButton}
										aria-label={t('settings.currencyMoveDownAria', { code })}
										disabled={savingCurrency || index === settings.table_currencies.length - 1}
										onclick={() => moveColumn(index, 1)}
									>
										<ArrowDown class="size-4" aria-hidden="true" />
									</button>
									<button
										type="button"
										class={iconButton}
										aria-label={t('settings.currencyRemoveAria', { code })}
										title={settings.table_currencies.length <= 1
											? t('settings.currencyKeepOneHint')
											: t('accounts.remove')}
										disabled={savingCurrency || settings.table_currencies.length <= 1}
										onclick={() => removeColumn(code)}
									>
										<Trash class="size-4" aria-hidden="true" />
									</button>
								</div>
							{/if}
						</li>
					{/each}
				</ol>

				{#if settings.editable && remaining.length}
					<form onsubmit={addColumn} class="mt-3 flex flex-wrap items-center gap-2">
						<select
							bind:value={toAdd}
							disabled={savingCurrency}
							aria-label={t('settings.currencyAddPlaceholder')}
							class="h-11 rounded-control border border-line bg-raised px-2 text-small text-ink focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-8"
						>
							{#each remaining as code (code)}
								<option value={code}>{code}</option>
							{/each}
						</select>
						<button
							type="submit"
							disabled={savingCurrency || !toAdd}
							class="inline-flex h-11 items-center gap-1.5 rounded-control border border-line px-3 text-small text-ink hover:border-line-strong disabled:opacity-60 sm:h-8"
						>
							<Plus class="size-3.5" aria-hidden="true" />
							{t('settings.currencyAddButton')}
						</button>
					</form>
				{/if}
			</div>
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
