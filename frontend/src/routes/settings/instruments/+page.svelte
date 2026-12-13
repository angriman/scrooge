<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { assetColor, assetName } from '#lib/design/data.js';
	import { day } from '#lib/format/date.js';
	import { currencySymbol, exact, money } from '#lib/format/number.js';
	import CostBasisDialog from '#lib/holdings/CostBasisDialog.svelte';
	import type { CostBasisTarget } from '#lib/holdings/costBasis.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import {
		draftFromEntry,
		draftFromKnown,
		emptyInstrumentDraft,
		hasAnyMetadata,
		hasUnpricedConflict,
		instrumentKindName,
		instrumentsCountLabel,
		knownBySymbol,
		manualCostsCountLabel,
		toCostBasisTarget,
		toSavePayload,
		unconfiguredKnownInstruments,
		type InstrumentDraft
	} from '#lib/settings/instruments.js';
	import type { InstrumentConfigEntry, KnownInstrumentInfo, ManualCostEntry } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const settings = $derived(data.instruments);
	const token = $derived(data.session.token);
	const showOwner = $derived(data.session.people.length > 1);
	const canEditCosts = $derived(!data.session.read_only && Boolean(token));

	type InstrumentModal =
		| { kind: 'add' }
		| { kind: 'configure'; symbol: string }
		| { kind: 'edit'; previousSymbol: string }
		| { kind: 'confirm-remove'; symbol: string }
		| { kind: 'confirm-clear-cost'; entry: ManualCostEntry };

	let modal = $state<InstrumentModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let addButtonRef = $state<HTMLButtonElement | null>(null);
	let costTarget = $state<CostBasisTarget | null>(null);
	let costTriggerRef = $state<HTMLElement | null>(null);
	let draft = $state<InstrumentDraft>(emptyInstrumentDraft());
	let busy = $state(false);
	let problem = $state<string | null>(null);

	const returnFocus = () => triggerRef;
	const returnCostFocus = () => costTriggerRef;
	const knownLookup = $derived(knownBySymbol(settings.known));
	const unconfigured = $derived(unconfiguredKnownInstruments(settings.known, settings.entries));

	const isFormModal = $derived(
		modal?.kind === 'add' || modal?.kind === 'configure' || modal?.kind === 'edit'
	);
	const isConfirmModal = $derived(
		modal?.kind === 'confirm-remove' || modal?.kind === 'confirm-clear-cost'
	);

	const confirmTitle = $derived.by(() => {
		if (modal?.kind === 'confirm-remove') {
			return t('settings.instrumentsConfirmRemoveTitle', { symbol: modal.symbol });
		}
		if (modal?.kind === 'confirm-clear-cost') {
			return t('settings.manualCostsConfirmClearTitle', { symbol: modal.entry.symbol });
		}
		return '';
	});

	const confirmMessage = $derived.by(() => {
		if (modal?.kind === 'confirm-remove') {
			return t('settings.instrumentsConfirmRemove', { symbol: modal.symbol });
		}
		if (modal?.kind === 'confirm-clear-cost') {
			return t('settings.manualCostsConfirmClear', {
				symbol: modal.entry.symbol,
				account: modal.entry.account
			});
		}
		return '';
	});

	const confirmLabel = $derived(
		modal?.kind === 'confirm-clear-cost'
			? t('settings.manualCostsClearButton')
			: t('accounts.remove')
	);

	const formTitle = $derived.by(() => {
		if (modal?.kind === 'edit') {
			return t('settings.instrumentsEditDialogTitle', { symbol: modal.previousSymbol });
		}
		if (modal?.kind === 'configure') {
			return t('settings.instrumentsConfigureDialogTitle', { symbol: modal.symbol });
		}
		return t('settings.instrumentsAddDialogTitle');
	});

	function openAdd() {
		triggerRef = addButtonRef;
		draft = emptyInstrumentDraft();
		problem = null;
		modal = { kind: 'add' };
	}

	function openConfigure(item: KnownInstrumentInfo, trigger: HTMLElement | null) {
		triggerRef = trigger;
		draft = draftFromKnown(item);
		problem = null;
		modal = { kind: 'configure', symbol: item.symbol };
	}

	function openEdit(entry: InstrumentConfigEntry, trigger: HTMLElement | null) {
		triggerRef = trigger;
		draft = draftFromEntry(entry);
		problem = null;
		modal = { kind: 'edit', previousSymbol: entry.symbol };
	}

	function openRemove(symbol: string, trigger: HTMLElement | null) {
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-remove', symbol };
	}

	function openEditCost(entry: ManualCostEntry, trigger: HTMLElement | null) {
		costTriggerRef = trigger;
		costTarget = toCostBasisTarget(entry);
	}

	function openClearCost(entry: ManualCostEntry, trigger: HTMLElement | null) {
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-clear-cost', entry };
	}

	function closeModal() {
		if (busy) return;
		modal = null;
		draft = emptyInstrumentDraft();
		problem = null;
	}

	async function submitForm(event: SubmitEvent) {
		event.preventDefault();
		if (!settings.editable || !isFormModal || busy) return;
		if (hasUnpricedConflict(draft)) {
			problem = t('settings.instrumentsUnpricedConflictError');
			return;
		}
		if (!hasAnyMetadata(draft)) {
			problem = t('settings.instrumentsNeedFieldError');
			return;
		}
		busy = true;
		problem = null;
		try {
			const previousSymbol = modal?.kind === 'edit' ? modal.previousSymbol : null;
			const done = await send(
				'/api/settings/instruments/save',
				toSavePayload(draft, previousSymbol),
				token
			);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			draft = emptyInstrumentDraft();
			modal = null;
			await invalidateAll();
		} finally {
			busy = false;
		}
	}

	async function confirmAction() {
		if (busy) return;
		if (modal?.kind === 'confirm-remove') {
			if (!settings.editable) return;
			busy = true;
			problem = null;
			try {
				const done = await send(
					'/api/settings/instruments/remove',
					{ symbol: modal.symbol },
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
			return;
		}
		if (modal?.kind === 'confirm-clear-cost') {
			if (!canEditCosts) return;
			busy = true;
			problem = null;
			try {
				const { entry } = modal;
				const done = await send(
					'/api/holdings/cost/clear',
					{
						owner: entry.owner,
						account: entry.account,
						symbol: entry.symbol,
						currency: entry.currency
					},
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
	}

	const costKey = (entry: ManualCostEntry) =>
		`${entry.owner}|${entry.account}|${entry.symbol}|${entry.currency}`;
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionInstruments') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.instrumentsTitle')} note={t('settings.instrumentsNote')}>
		{#snippet actions()}
			{#if settings.editable}
				<Button bind:ref={addButtonRef} variant="primary" disabled={busy} onclick={openAdd}>
					<Plus class="size-3.5" aria-hidden="true" />
					{t('settings.instrumentsAddButton')}
				</Button>
			{/if}
		{/snippet}

		{#each settings.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		{#if !settings.entries.length}
			<p class="text-body text-ink-secondary">{t('settings.instrumentsEmpty')}</p>
		{:else}
			<p class="mb-3 text-caption text-ink-secondary tabular-nums">
				{instrumentsCountLabel(settings.entries.length)}
			</p>
			<SettingsList>
				{#each settings.entries as entry (entry.symbol)}
					{@const known = knownLookup.get(entry.symbol)}
					<SettingsRow class="[content-visibility:auto] [contain-intrinsic-size:auto_4rem]">
						<div class="flex flex-wrap items-baseline gap-2">
							<span class="font-mono text-body font-medium text-ink">{entry.symbol}</span>
							{#if known?.name}
								<span class="truncate text-small text-ink-secondary">{known.name}</span>
							{/if}
						</div>
						<div class="mt-1.5 flex flex-wrap items-center gap-1.5">
							{#if entry.tab}
								<span
									class="inline-flex items-center gap-1.5 rounded-control border border-line bg-sunken px-2 py-0.5 text-caption text-ink-secondary"
								>
									<Swatch color={assetColor(entry.tab)} class="size-2 rounded-full" />
									{assetName(entry.tab)}
								</span>
							{/if}
							{#if entry.ticker}
								<span
									class="rounded-control border border-line bg-sunken px-2 py-0.5 font-mono text-caption text-ink-secondary"
								>
									{t('settings.instrumentsBadgeTicker', { ticker: entry.ticker })}
								</span>
							{/if}
							{#if entry.price_symbol}
								<span
									class="rounded-control border border-line bg-sunken px-2 py-0.5 font-mono text-caption text-ink-secondary"
								>
									{t('settings.instrumentsBadgePrice', { symbol: entry.price_symbol })}
								</span>
							{/if}
							{#if entry.maturity}
								<span
									class="rounded-control border border-line bg-sunken px-2 py-0.5 text-caption text-ink-secondary tabular-nums"
								>
									{t('settings.instrumentsBadgeMaturity', { date: day(entry.maturity) })}
								</span>
							{/if}
							{#if entry.unpriced}
								<span
									class="rounded-control border border-line bg-sunken px-2 py-0.5 text-caption text-ink-secondary"
								>
									{t('settings.instrumentsBadgeUnpriced')}
								</span>
							{/if}
						</div>

						{#snippet actions()}
							{#if settings.editable}
								<Button
									variant="ghost"
									size="icon"
									disabled={busy}
									aria-label={t('settings.instrumentsEditAria', { symbol: entry.symbol })}
									title={t('settings.edit')}
									onclick={(event) => openEdit(entry, event.currentTarget)}
								>
									<Pencil class="size-4" aria-hidden="true" />
								</Button>
								<Button
									variant="danger-ghost"
									size="icon"
									disabled={busy}
									aria-label={t('settings.instrumentsRemoveAria', { symbol: entry.symbol })}
									title={t('accounts.remove')}
									onclick={(event) => openRemove(entry.symbol, event.currentTarget)}
								>
									<Trash class="size-4" aria-hidden="true" />
								</Button>
							{/if}
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		{/if}

		{#if !settings.editable}
			<p class="mt-4 text-caption text-ink-muted">
				{#if data.session.read_only}
					{t('settings.instrumentsReadOnlyHint')}
				{:else}
					{t('settings.instrumentsNoFileHint')}
				{/if}
			</p>
		{/if}
	</Panel>

	<Panel title={t('settings.manualCostsTitle')} note={t('settings.manualCostsNote')}>
		{#if !settings.costs.length}
			<EmptyState
				variant="inline"
				level="h3"
				heading={t('settings.manualCostsEmptyHeading')}
				body={t('settings.manualCostsEmptyBody')}
			/>
		{:else}
			<p class="mb-3 text-caption text-ink-secondary tabular-nums">
				{manualCostsCountLabel(settings.costs.length)}
			</p>
			<SettingsList>
				{#each settings.costs as entry (costKey(entry))}
					<SettingsRow class="[content-visibility:auto] [contain-intrinsic-size:auto_4.5rem]">
						<div class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
							<div class="flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1">
								<span class="font-mono text-body font-medium text-ink">{entry.symbol}</span>
								{#if entry.ticker && entry.ticker !== entry.symbol}
									<span class="font-mono text-caption text-ink-muted">{entry.ticker}</span>
								{/if}
								{#if entry.name}
									<span class="truncate text-small text-ink-secondary">{entry.name}</span>
								{/if}
								{#if entry.scope === 'opening'}
									<span
										class="rounded-control border border-line bg-sunken px-2 py-0.5 text-caption text-ink-secondary tabular-nums"
									>
										{entry.opening_quantity != null
											? t('settings.manualCostsScopeOpeningQty', {
													qty: exact(entry.opening_quantity)
												})
											: t('settings.manualCostsScopeOpening')}
									</span>
								{/if}
								{#if entry.status !== 'held'}
									<span
										class="rounded-control border border-line bg-sunken px-2 py-0.5 text-caption text-ink-secondary"
									>
										{t(
											entry.status === 'hidden'
												? 'settings.manualCostsStatusHidden'
												: 'settings.manualCostsStatusClosed'
										)}
									</span>
								{/if}
							</div>
							<span class="shrink-0 text-body font-medium text-ink tabular-nums">
								{money(entry.cost)}
								<span class="text-small font-normal text-ink-secondary"
									>{currencySymbol(entry.currency)}</span
								>
							</span>
						</div>
						<p
							class="mt-0.5 flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5 text-caption text-ink-muted"
						>
							<span>{entry.account}</span>
							{#if showOwner}
								<span aria-hidden="true">·</span>
								<span>{entry.owner}</span>
							{/if}
							{#if entry.date}
								<span aria-hidden="true">·</span>
								<span class="tabular-nums">{day(entry.date)}</span>
							{/if}
						</p>
						{#if entry.note}
							<p class="mt-1 text-caption break-words text-ink-secondary">{entry.note}</p>
						{/if}

						{#snippet actions()}
							{#if canEditCosts}
								<Button
									variant="ghost"
									size="icon"
									disabled={busy}
									aria-label={t('settings.manualCostsEditAria', {
										symbol: entry.symbol,
										account: entry.account
									})}
									title={t('settings.edit')}
									class="transition-opacity md:opacity-55 md:group-hover:opacity-100 md:group-focus-within:opacity-100 md:focus-visible:opacity-100"
									onclick={(event) => openEditCost(entry, event.currentTarget)}
								>
									<Pencil class="size-4" aria-hidden="true" />
								</Button>
								<Button
									variant="danger-ghost"
									size="icon"
									disabled={busy}
									aria-label={t('settings.manualCostsClearAria', {
										symbol: entry.symbol,
										account: entry.account
									})}
									title={t('settings.manualCostsClearButton')}
									class="transition-opacity md:opacity-55 md:group-hover:opacity-100 md:group-focus-within:opacity-100 md:focus-visible:opacity-100"
									onclick={(event) => openClearCost(entry, event.currentTarget)}
								>
									<Trash class="size-4" aria-hidden="true" />
								</Button>
							{/if}
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		{/if}
	</Panel>

	{#if unconfigured.length}
		<Panel title={t('settings.instrumentsKnownTitle')} note={t('settings.instrumentsKnownNote')}>
			<SettingsList>
				{#each unconfigured as item (item.symbol)}
					<SettingsRow class="[content-visibility:auto] [contain-intrinsic-size:auto_4rem]">
						<div class="flex flex-wrap items-baseline gap-2">
							<span class="font-mono text-small font-medium text-ink">{item.symbol}</span>
							{#if item.name}
								<span class="truncate text-small text-ink-secondary">{item.name}</span>
							{/if}
						</div>
						<p class="mt-0.5 text-caption text-ink-muted">
							{instrumentKindName(item.kind)}
							{#if item.currencies.length}
								· {item.currencies.join(', ')}
							{/if}
							{#if item.price_symbol}
								· {t('settings.instrumentsBadgePrice', { symbol: item.price_symbol })}
							{/if}
							{#if item.maturity}
								· {day(item.maturity)}
							{/if}
						</p>

						{#snippet actions()}
							{#if settings.editable}
								<Button
									variant="secondary"
									size="sm"
									disabled={busy}
									aria-label={t('settings.instrumentsConfigureAria', { symbol: item.symbol })}
									onclick={(event) => openConfigure(item, event.currentTarget)}
								>
									{t('settings.instrumentsKnownConfigure')}
								</Button>
							{/if}
						{/snippet}
					</SettingsRow>
				{/each}
			</SettingsList>
		</Panel>
	{/if}
</div>

<Dialog
	open={isFormModal}
	title={formTitle}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if isFormModal}
		<form onsubmit={submitForm} class="flex flex-col gap-4">
			<div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
				<Field label={t('settings.instrumentsSymbolLabel')} class="sm:col-span-2">
					<input
						bind:value={draft.symbol}
						list={modal?.kind === 'add' ? 'known-instruments-list' : undefined}
						required
						disabled={busy}
						spellcheck="false"
						placeholder={t('settings.instrumentsSymbolPlaceholder')}
						class={controlClass({ mono: true, className: 'w-full' })}
					/>
				</Field>
				{#if modal?.kind === 'add'}
					<datalist id="known-instruments-list">
						{#each settings.known as item (item.symbol)}
							<option value={item.symbol}>{item.name || item.symbol}</option>
						{/each}
					</datalist>
				{/if}

				<Field label={t('settings.instrumentsTabLabel')}>
					<select
						bind:value={draft.tab}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('settings.instrumentsTabFromStatement')}</option>
						{#each settings.tabs as tab (tab)}
							<option value={tab}>{assetName(tab)}</option>
						{/each}
					</select>
				</Field>

				<Field label={t('settings.instrumentsTickerLabel')}>
					<input
						bind:value={draft.ticker}
						disabled={busy}
						spellcheck="false"
						placeholder={t('settings.instrumentsTickerPlaceholder')}
						class={controlClass({ mono: true, className: 'w-full' })}
					/>
				</Field>

				<Field label={t('settings.instrumentsPriceSymbolLabel')}>
					<input
						bind:value={draft.price_symbol}
						disabled={busy}
						spellcheck="false"
						placeholder={t('settings.instrumentsPriceSymbolPlaceholder')}
						class={controlClass({ mono: true, className: 'w-full' })}
					/>
				</Field>

				<Field
					label={t('settings.instrumentsMaturityLabel')}
					hint={t('settings.instrumentsMaturityHint')}
					hintId="instruments-maturity-hint"
				>
					<input
						type="date"
						bind:value={draft.maturity}
						disabled={busy}
						aria-describedby="instruments-maturity-hint"
						class={controlClass({ mono: true, className: 'w-full' })}
					/>
				</Field>

				<label
					class="flex min-h-11 cursor-pointer items-start gap-2.5 rounded-control border border-line bg-raised px-3 py-2 text-small text-ink sm:col-span-2 sm:min-h-9"
				>
					<input
						type="checkbox"
						bind:checked={draft.unpriced}
						disabled={busy}
						class="mt-0.5 size-4 shrink-0 accent-brand"
					/>
					<span class="flex flex-col gap-0.5">
						<span class="font-medium text-ink">
							{t('settings.instrumentsUnpricedLabel')}
						</span>
						<span class="text-caption text-ink-muted">
							{t('settings.instrumentsUnpricedHint')}
						</span>
					</span>
				</label>
			</div>

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={closeModal}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !draft.symbol.trim()}>
					{#if busy}
						{t('settings.saving')}
					{:else if modal?.kind === 'edit'}
						{t('settings.save')}
					{:else}
						{t('settings.instrumentsAddButton')}
					{/if}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<ConfirmDialog
	open={isConfirmModal}
	title={confirmTitle}
	message={confirmMessage}
	{confirmLabel}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={confirmAction}
	oncancel={closeModal}
/>

<CostBasisDialog
	target={costTarget}
	token={canEditCosts ? token : null}
	people={showOwner}
	returnFocus={returnCostFocus}
	onclose={() => (costTarget = null)}
	onsaved={() => invalidateAll()}
/>
