<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import { RadioGroup } from 'bits-ui';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { assetColor, assetName } from '#lib/design/data.js';
	import {
		applyAssetPalette,
		ASSET_ORDER,
		effectiveAssetSlot,
		isPaletteSlot,
		PALETTE_META,
		PALETTE_SLOTS,
		paletteSlotColor,
		paletteSwatchNameKey,
		sharedSlotPeers,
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
	import Button from '#lib/ui/Button.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cn } from '#lib/ui/cn.js';
	import type { PageProps } from './$types';

	type EditableUI = Pick<
		UIPreferences,
		| 'currency_display'
		| 'top_bar_selectors'
		| 'cashflow_salary_metrics'
		| 'securities_show_options'
		| 'asset_palette'
		| 'asset_colors'
	>;
	type UIPatch = Partial<EditableUI>;

	let { data }: PageProps = $props();

	let pendingPatch = $state<UIPatch>({});
	const ui = $derived<UIPreferences>({ ...data.session.ui, ...pendingPatch });
	const editable = $derived(data.session.ui.editable);
	let saving = $state(false);
	let problem = $state<{ area: 'palette' | 'prefs'; message: string } | null>(null);

	let queuedPatch: UIPatch | null = null;
	let queuedArea: 'palette' | 'prefs' = 'prefs';

	const hasCustomColors = $derived(Object.keys(ui.asset_colors).length > 0);
	const sharedPeers = $derived(sharedSlotPeers(ui.asset_colors));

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

	function applyDom(target: UIPreferences) {
		setCurrencyDisplay(target.currency_display);
		applyAssetPalette(target.asset_palette, target.asset_colors);
	}

	async function flushPreferences() {
		saving = true;
		problem = null;
		let syncedUi: UIPreferences = data.session.ui;
		let dirtyServer = false;
		try {
			while (queuedPatch) {
				while (queuedPatch) {
					const batch = queuedPatch;
					const area = queuedArea;
					queuedPatch = null;
					const done = await send<{ ui: UIPreferences }>(
						'/api/settings/preferences',
						batch,
						data.session.token
					);
					if (!done.ok) {
						queuedPatch = null;
						applyDom(syncedUi);
						const message = errorMessage(done);
						if (message) problem = { area, message };
						if (dirtyServer) {
							pendingPatch = { ...syncedUi };
							await invalidateAll();
						}
						pendingPatch = {};
						return;
					}
					syncedUi = done.sent.ui;
					dirtyServer = true;
				}
				if (dirtyServer) {
					applyDom(syncedUi);
					await invalidateAll();
					dirtyServer = false;
					if (queuedPatch) {
						applyDom(ui);
					}
				}
			}
			pendingPatch = {};
		} finally {
			saving = false;
		}
	}

	function updatePreference(area: 'palette' | 'prefs', patch: UIPatch) {
		if (!editable) return;
		const nextPatch = { ...pendingPatch, ...patch };
		pendingPatch = nextPatch;
		applyDom({ ...data.session.ui, ...nextPatch });
		queuedPatch = queuedPatch ? { ...queuedPatch, ...patch } : { ...patch };
		queuedArea = area;
		if (saving) return;
		void flushPreferences();
	}

	function chooseCurrencyDisplay(chosen: CurrencyDisplay) {
		if (chosen === ui.currency_display) return;
		updatePreference('prefs', { currency_display: chosen });
	}

	function chooseTopBarSelectors(chosen: 'show' | 'hide') {
		const next = chosen === 'show';
		if (next === ui.top_bar_selectors) return;
		updatePreference('prefs', { top_bar_selectors: next });
	}

	function chooseCashflowSalaryMetrics(chosen: 'on' | 'off') {
		const next = chosen === 'on';
		if (next === ui.cashflow_salary_metrics) return;
		updatePreference('prefs', { cashflow_salary_metrics: next });
	}

	function choosePalette(chosen: AssetPalette) {
		if (chosen === ui.asset_palette) return;
		updatePreference('palette', { asset_palette: chosen });
	}

	function chooseAssetColor(asset: AssignableAsset, slot: PaletteSlot) {
		if (effectiveAssetSlot(asset, ui.asset_colors) === slot) return;
		updatePreference('palette', { asset_colors: withAssetSlot(ui.asset_colors, asset, slot) });
	}

	function resetAssetColors() {
		if (!hasCustomColors) return;
		updatePreference('palette', { asset_colors: {} });
	}

	function chooseSecuritiesShowOptions(chosen: 'show' | 'hide') {
		const next = chosen === 'show';
		if (next === ui.securities_show_options) return;
		updatePreference('prefs', { securities_show_options: next });
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionAppearance') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.appearanceTitle')} note={t('settings.appearanceNote')}>
		<Segmented
			label={t('settings.themeLabel')}
			value={getThemePreference()}
			options={themeOptions}
			onchange={chooseTheme}
		/>
	</Panel>

	<Panel title={t('settings.paletteTitle')} note={t('settings.paletteNote')}>
		<div>
			<p id="palette-presets-label" class="mb-2.5 text-small font-medium text-ink">
				{t('settings.palettePresetsLabel')}
			</p>
			<div
				role="group"
				aria-labelledby="palette-presets-label"
				aria-busy={saving || undefined}
				class="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3"
			>
				{#each PALETTE_META as preset (preset.id)}
					{@const active = ui.asset_palette === preset.id}
					<button
						type="button"
						data-palette={preset.id}
						aria-pressed={active}
						disabled={!editable}
						onclick={() => choosePalette(preset.id)}
						class={cn(
							'flex flex-col gap-2 rounded-control border p-3 text-left transition-colors',
							active
								? 'border-brand bg-brand-soft'
								: 'border-line bg-page/40 hover:border-line-strong hover:bg-sunken/60',
							!editable && 'cursor-not-allowed opacity-65'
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
					<Button
						variant="secondary"
						size="sm"
						aria-busy={saving || undefined}
						onclick={resetAssetColors}
					>
						<RotateCcw class="size-3.5" aria-hidden="true" />
						{t('settings.assetColorsReset')}
					</Button>
				{/if}
			</div>

			<SettingsList>
				{#each ASSET_ORDER as asset (asset)}
					{@const currentSlot = effectiveAssetSlot(asset, ui.asset_colors)}
					{@const label = assetName(asset)}
					{@const peers = sharedPeers[asset]}
					{@const isShared = peers.length > 0}
					<SettingsRow align="center" stackActions>
						{#snippet leading()}
							<Swatch color={assetColor(asset)} class="size-2.5 rounded-mark" />
						{/snippet}

						<div class="flex flex-wrap items-center gap-x-2 gap-y-1">
							<span class="text-body font-medium text-ink">{label}</span>
							{#if isShared}
								<span
									class="inline-flex max-w-full items-center gap-1 rounded-control bg-caution-soft px-1.5 py-0.5 text-caption text-caution"
								>
									<CircleAlert class="size-3 shrink-0" aria-hidden="true" />
									<span class="break-words">
										{t('settings.assetColorSharedWith', {
											assets: peers.map((peer) => assetName(peer)).join(', ')
										})}
									</span>
								</span>
							{/if}
						</div>

						{#snippet actions()}
							<RadioGroup.Root
								orientation="horizontal"
								disabled={!editable}
								aria-label={t('settings.assetColorGroupAria', { asset: label })}
								aria-busy={saving || undefined}
								bind:value={
									() => String(currentSlot),
									(chosen) => {
										const parsed = Number(chosen);
										if (isPaletteSlot(parsed)) chooseAssetColor(asset, parsed);
									}
								}
								class="grid grid-cols-4 gap-2 sm:flex sm:items-center sm:gap-1.5"
							>
								{#each PALETTE_SLOTS as slot (slot)}
									{@const selected = currentSlot === slot}
									{@const swatchName = t(paletteSwatchNameKey(ui.asset_palette, slot))}
									<RadioGroup.Item
										value={String(slot)}
										aria-label={t('settings.assetColorOptionAria', {
											color: swatchName,
											asset: label
										})}
										title={swatchName}
										class={cn(
											'inline-flex size-11 items-center justify-center rounded-control transition-transform motion-reduce:transform-none motion-reduce:transition-none sm:size-7',
											selected
												? cn(
														'ring-2 ring-offset-2 ring-offset-panel',
														isShared ? 'ring-caution' : 'ring-ink'
													)
												: editable && 'hover:scale-105',
											!editable && 'cursor-not-allowed'
										)}
										style="background-color: {paletteSlotColor(slot)}"
									>
										{#if selected}
											<Check
												class="size-4 text-panel sm:size-3.5"
												strokeWidth={2.75}
												aria-hidden="true"
											/>
										{/if}
									</RadioGroup.Item>
								{/each}
							</RadioGroup.Root>
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		</div>

		{#if problem?.area === 'palette'}
			<p class="mt-3 text-small text-loss" role="alert">{problem.message}</p>
		{/if}

		{#if !editable && !data.session.read_only}
			<p class="mt-4 text-caption text-ink-muted">
				{t('settings.paletteNoConfigHint')}
			</p>
		{/if}
	</Panel>

	<Panel title={t('settings.preferencesTitle')}>
		<div aria-busy={saving || undefined}>
			<SettingsList>
				<SettingsRow>
					<p class="text-body font-medium text-ink">{t('settings.currencyDisplayLabel')}</p>
					<p class="mt-0.5 text-caption text-ink-muted">{t('settings.currencyDisplayHint')}</p>

					{#snippet actions()}
						<Segmented
							label={t('settings.currencyDisplayLabel')}
							value={ui.currency_display}
							options={currencyDisplayOptions}
							disabled={!editable}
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
							disabled={!editable}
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
							disabled={!editable}
							onchange={chooseCashflowSalaryMetrics}
						/>
					{/snippet}
				</SettingsRow>

				<SettingsRow>
					<p class="text-body font-medium text-ink">{t('settings.securitiesShowOptionsLabel')}</p>
					<p class="mt-0.5 text-caption text-ink-muted">
						{t('settings.securitiesShowOptionsHint')}
					</p>

					{#snippet actions()}
						<Segmented
							label={t('settings.securitiesShowOptionsLabel')}
							value={ui.securities_show_options ? 'show' : 'hide'}
							options={visibilityOptions}
							disabled={!editable}
							onchange={chooseSecuritiesShowOptions}
						/>
					{/snippet}
				</SettingsRow>
			</SettingsList>
		</div>

		{#if problem?.area === 'prefs'}
			<p class="mt-3 text-small text-loss" role="alert">{problem.message}</p>
		{/if}

		{#if !editable && !data.session.read_only}
			<p class="mt-4 text-caption text-ink-muted">
				{t('settings.preferencesNoConfigHint')}
			</p>
		{/if}
	</Panel>
</div>
