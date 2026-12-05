<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { assetColor, assetName } from '#lib/design/data.js';
	import {
		applyAssetPalette,
		ASSET_ORDER,
		effectiveAssetSlot,
		PALETTE_META,
		PALETTE_SLOTS,
		paletteSlotColor,
		withAssetSlot,
		type AssetPalette,
		type AssignableAsset,
		type PaletteSlot
	} from '#lib/design/palettes.js';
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
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cn } from '#lib/ui/cn.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const ui = $derived(data.session.ui);
	const editable = $derived(ui.editable);
	let saving = $state(false);
	let problem = $state<{ area: 'palette' | 'prefs'; message: string } | null>(null);

	const hasCustomColors = $derived(Object.keys(ui.asset_colors).length > 0);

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
		area: 'palette' | 'prefs',
		patch: Partial<
			Pick<
				UIPreferences,
				| 'currency_display'
				| 'top_bar_selectors'
				| 'cashflow_salary_metrics'
				| 'securities_show_options'
				| 'asset_palette'
				| 'asset_colors'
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
				const message = errorMessage(done);
				if (message) problem = { area, message };
				return;
			}
			setCurrencyDisplay(done.sent.ui.currency_display);
			applyAssetPalette(done.sent.ui.asset_palette, done.sent.ui.asset_colors);
			await invalidateAll();
		} finally {
			saving = false;
		}
	}

	function chooseCurrencyDisplay(chosen: CurrencyDisplay) {
		if (chosen === ui.currency_display) return;
		void updatePreference('prefs', { currency_display: chosen });
	}

	function chooseTopBarSelectors(chosen: 'show' | 'hide') {
		const next = chosen === 'show';
		if (next === ui.top_bar_selectors) return;
		void updatePreference('prefs', { top_bar_selectors: next });
	}

	function chooseCashflowSalaryMetrics(chosen: 'on' | 'off') {
		const next = chosen === 'on';
		if (next === ui.cashflow_salary_metrics) return;
		void updatePreference('prefs', { cashflow_salary_metrics: next });
	}

	function choosePalette(chosen: AssetPalette) {
		if (chosen === ui.asset_palette) return;
		void updatePreference('palette', { asset_palette: chosen });
	}

	function chooseAssetColor(asset: AssignableAsset, slot: PaletteSlot) {
		if (effectiveAssetSlot(asset, ui.asset_colors) === slot) return;
		void updatePreference('palette', { asset_colors: withAssetSlot(ui.asset_colors, asset, slot) });
	}

	function resetAssetColors() {
		if (!hasCustomColors) return;
		void updatePreference('palette', { asset_colors: {} });
	}

	function chooseSecuritiesShowOptions(chosen: 'show' | 'hide') {
		const next = chosen === 'show';
		if (next === ui.securities_show_options) return;
		void updatePreference('prefs', { securities_show_options: next });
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

	<Panel title={t('settings.paletteTitle')} note={t('settings.paletteNote')}>
		{#snippet actions()}
			<span
				class="rounded-control border border-line bg-sunken px-2 py-0.5 text-caption text-ink-secondary"
			>
				{t('settings.scopeConfig')}
			</span>
		{/snippet}

		<div>
			<p class="mb-2.5 text-small font-medium text-ink">{t('settings.palettePresetsLabel')}</p>
			<div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
				{#each PALETTE_META as preset (preset.id)}
					{@const active = ui.asset_palette === preset.id}
					<button
						type="button"
						data-palette={preset.id}
						aria-pressed={active}
						disabled={!editable || saving}
						onclick={() => choosePalette(preset.id)}
						class={cn(
							'flex flex-col gap-2 rounded-control border p-3 text-left transition-colors',
							active
								? 'border-brand bg-brand-soft/40'
								: 'border-line bg-page/40 hover:border-line-strong hover:bg-sunken/60',
							(!editable || saving) && 'cursor-not-allowed opacity-65'
						)}
					>
						<span class="flex items-center justify-between gap-2">
							<span class="text-body font-medium text-ink">{t(preset.nameKey)}</span>
							{#if active}
								<Check class="size-4 shrink-0 text-brand" aria-hidden="true" />
							{/if}
						</span>
						<span class="text-caption text-ink-muted">{t(preset.noteKey)}</span>
						<span class="mt-0.5 flex h-2.5 gap-1" aria-hidden="true">
							{#each PALETTE_SLOTS as slot (slot)}
								<span
									class="h-full flex-1 rounded-mark"
									style:background-color={paletteSlotColor(slot)}
								></span>
							{/each}
						</span>
					</button>
				{/each}
			</div>
		</div>

		<div class="mt-5 border-t border-line pt-4">
			<div class="mb-3 flex flex-wrap items-center justify-between gap-2">
				<div>
					<p class="text-small font-medium text-ink">{t('settings.assetColorsLabel')}</p>
					<p class="mt-0.5 text-caption text-ink-muted">{t('settings.assetColorsHint')}</p>
				</div>
				{#if hasCustomColors && editable}
					<button
						type="button"
						disabled={saving}
						onclick={resetAssetColors}
						class="inline-flex items-center gap-1.5 rounded-control border border-line bg-sunken px-2.5 py-1 text-caption font-medium text-ink-secondary transition-colors hover:border-line-strong hover:text-ink disabled:opacity-50"
					>
						<RotateCcw class="size-3.5" aria-hidden="true" />
						{t('settings.assetColorsReset')}
					</button>
				{/if}
			</div>

			<ul class="divide-y divide-line">
				{#each ASSET_ORDER as asset (asset)}
					{@const currentSlot = effectiveAssetSlot(asset, ui.asset_colors)}
					{@const label = assetName(asset)}
					<li class="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
						<span class="flex min-w-28 items-center gap-2 text-body text-ink">
							<Swatch color={assetColor(asset)} class="size-2.5 rounded-mark" />
							<span>{label}</span>
						</span>
						<div
							role="radiogroup"
							aria-label={t('settings.assetColorGroupAria', { asset: label })}
							class="flex flex-wrap items-center gap-1.5"
						>
							{#each PALETTE_SLOTS as slot (slot)}
								{@const selected = currentSlot === slot}
								<button
									type="button"
									role="radio"
									aria-checked={selected}
									aria-label={t('settings.assetColorOptionAria', {
										slot: String(slot),
										asset: label
									})}
									disabled={!editable || saving}
									onclick={() => chooseAssetColor(asset, slot)}
									class={cn(
										'inline-flex size-7 items-center justify-center rounded-control transition-transform',
										selected
											? 'scale-105 ring-2 ring-ink ring-offset-2 ring-offset-panel'
											: 'opacity-80 hover:scale-105 hover:opacity-100',
										(!editable || saving) && 'cursor-not-allowed hover:scale-100'
									)}
									style:background-color={paletteSlotColor(slot)}
								>
									{#if selected}
										<span class="size-1.5 rounded-full bg-panel" aria-hidden="true"></span>
									{/if}
								</button>
							{/each}
						</div>
					</li>
				{/each}
			</ul>
		</div>

		{#if problem?.area === 'palette'}
			<p class="mt-3 text-small text-loss" role="alert">{problem.message}</p>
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

		{#if problem?.area === 'prefs'}
			<p class="mt-3 text-small text-loss" role="alert">{problem.message}</p>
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
