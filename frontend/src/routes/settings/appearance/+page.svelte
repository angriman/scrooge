<script lang="ts">
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { setCurrencyDisplay, type CurrencyDisplay } from '#lib/format/currency.svelte.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import {
		getThemePreference,
		setThemePreference,
		type ThemePreference
	} from '#lib/theme.svelte.js';
	import type { UIPreferences } from '#lib/types.js';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const ui = $derived(data.session.ui);
	const editable = $derived(ui.editable);
	let saving = $state(false);
	let problem = $state<string | null>(null);

	const themeOptions = $derived([
		{ value: 'system' as const, label: t('settings.themeSystem') },
		{ value: 'dark' as const, label: t('settings.themeDark') },
		{ value: 'light' as const, label: t('settings.themeLight') }
	]);

	const currencyDisplayOptions = $derived([
		{ value: 'symbol' as const, label: t('settings.currencyDisplaySymbol') },
		{ value: 'code' as const, label: t('settings.currencyDisplayCode') }
	]);

	const visibilityOptions = $derived([
		{ value: 'hide' as const, label: t('settings.prefHidden') },
		{ value: 'show' as const, label: t('settings.prefShown') }
	]);

	const toggleOptions = $derived([
		{ value: 'on' as const, label: t('settings.prefOn') },
		{ value: 'off' as const, label: t('settings.prefOff') }
	]);

	function chooseTheme(chosen: ThemePreference) {
		setThemePreference(chosen);
	}

	async function updatePreference(
		patch: Partial<
			Pick<
				UIPreferences,
				| 'currency_display'
				| 'top_bar_selectors'
				| 'cashflow_salary_metrics'
				| 'securities_show_options'
			>
		>
	) {
		if (!editable || saving) return;
		saving = true;
		problem = null;
		try {
			const done = await send<{ ui: UIPreferences }>(
				'/api/settings/preferences',
				patch,
				data.session.token
			);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			setCurrencyDisplay(done.sent.ui.currency_display);
			await invalidateAll();
		} finally {
			saving = false;
		}
	}

	function chooseCurrencyDisplay(chosen: CurrencyDisplay) {
		if (chosen === ui.currency_display) return;
		void updatePreference({ currency_display: chosen });
	}

	function chooseTopBarSelectors(chosen: 'show' | 'hide') {
		const next = chosen === 'show';
		if (next === ui.top_bar_selectors) return;
		void updatePreference({ top_bar_selectors: next });
	}

	function chooseCashflowSalaryMetrics(chosen: 'on' | 'off') {
		const next = chosen === 'on';
		if (next === ui.cashflow_salary_metrics) return;
		void updatePreference({ cashflow_salary_metrics: next });
	}

	function chooseSecuritiesShowOptions(chosen: 'show' | 'hide') {
		const next = chosen === 'show';
		if (next === ui.securities_show_options) return;
		void updatePreference({ securities_show_options: next });
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionAppearance') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.appearanceTitle')} note={t('settings.appearanceNote')}>
		{#snippet actions()}
			<span
				class="rounded-control border border-line bg-sunken px-2 py-0.5 text-caption text-ink-secondary"
			>
				{t('settings.scopeBrowser')}
			</span>
		{/snippet}

		<SettingsList>
			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('settings.themeLabel')}</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.themeRowHint')}</p>

				{#snippet actions()}
					<Segmented
						label={t('settings.themeLabel')}
						value={getThemePreference()}
						options={themeOptions}
						onchange={chooseTheme}
					/>
				{/snippet}
			</SettingsRow>
		</SettingsList>
	</Panel>

	<Panel title={t('settings.preferencesTitle')} note={t('settings.preferencesNote')}>
		{#snippet actions()}
			<span
				class="rounded-control border border-line bg-sunken px-2 py-0.5 text-caption text-ink-secondary"
			>
				{t('settings.scopeConfig')}
			</span>
		{/snippet}

		<SettingsList>
			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('settings.currencyDisplayLabel')}</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.currencyDisplayHint')}</p>

				{#snippet actions()}
					<Segmented
						label={t('settings.currencyDisplayLabel')}
						value={ui.currency_display}
						options={currencyDisplayOptions}
						disabled={!editable || saving}
						onchange={chooseCurrencyDisplay}
					/>
				{/snippet}
			</SettingsRow>

			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('settings.topBarSelectorsLabel')}</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.topBarSelectorsHint')}</p>

				{#snippet actions()}
					<Segmented
						label={t('settings.topBarSelectorsLabel')}
						value={ui.top_bar_selectors ? 'show' : 'hide'}
						options={visibilityOptions}
						disabled={!editable || saving}
						onchange={chooseTopBarSelectors}
					/>
				{/snippet}
			</SettingsRow>

			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('settings.cashflowSalaryLabel')}</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.cashflowSalaryHint')}</p>

				{#snippet actions()}
					<Segmented
						label={t('settings.cashflowSalaryLabel')}
						value={ui.cashflow_salary_metrics ? 'on' : 'off'}
						options={toggleOptions}
						disabled={!editable || saving}
						onchange={chooseCashflowSalaryMetrics}
					/>
				{/snippet}
			</SettingsRow>

			<SettingsRow>
				<p class="text-body font-medium text-ink">{t('settings.securitiesShowOptionsLabel')}</p>
				<p class="mt-0.5 text-caption text-ink-muted">{t('settings.securitiesShowOptionsHint')}</p>

				{#snippet actions()}
					<Segmented
						label={t('settings.securitiesShowOptionsLabel')}
						value={ui.securities_show_options ? 'show' : 'hide'}
						options={visibilityOptions}
						disabled={!editable || saving}
						onchange={chooseSecuritiesShowOptions}
					/>
				{/snippet}
			</SettingsRow>
		</SettingsList>

		{#if problem}
			<p class="mt-3 text-small text-loss" role="alert">{problem}</p>
		{/if}

		{#if !editable}
			<p class="mt-4 text-caption text-ink-muted">
				{#if data.session.read_only}
					{t('settings.preferencesReadOnlyHint')}
				{:else}
					{t('settings.preferencesNoConfigHint')}
				{/if}
			</p>
		{/if}
	</Panel>
</div>
