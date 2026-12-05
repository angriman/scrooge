<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { assetColor, assetName } from '#lib/design/data.js';
	import { day } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import {
		draftFromEntry,
		emptyInstrumentDraft,
		hasAnyMetadata,
		hasUnpricedConflict,
		knownBySymbol,
		toSavePayload,
		unconfiguredKnownInstruments,
		type InstrumentDraft
	} from '#lib/settings/instruments.js';
	import type { InstrumentConfigEntry, KnownInstrumentInfo } from '#lib/types.js';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const settings = $derived(data.instruments);
	const token = $derived(data.session.token);

	let addOpen = $state(false);
	let addDraft = $state<InstrumentDraft>(emptyInstrumentDraft());
	let savingAdd = $state(false);
	let addProblem = $state<string | null>(null);

	let editingSymbol = $state<string | null>(null);
	let editDraft = $state<InstrumentDraft>(emptyInstrumentDraft());
	let savingEdit = $state(false);
	let editProblem = $state<string | null>(null);

	let removingSymbol = $state<string | null>(null);
	let confirmRemoveSymbol = $state<string | null>(null);
	let removeTriggerRef = $state<HTMLElement | null>(null);
	let removeProblem = $state<string | null>(null);

	const knownLookup = $derived(knownBySymbol(settings.known));
	const unconfigured = $derived(unconfiguredKnownInstruments(settings.known, settings.entries));

	function startEdit(entry: InstrumentConfigEntry) {
		editingSymbol = entry.symbol;
		editDraft = draftFromEntry(entry);
		editProblem = null;
	}

	function cancelEdit() {
		editingSymbol = null;
		editProblem = null;
	}

	function prefillKnown(item: KnownInstrumentInfo) {
		addDraft = {
			symbol: item.symbol,
			tab: '',
			ticker: '',
			maturity: item.maturity ?? '',
			price_symbol: item.price_symbol ?? '',
			unpriced: false
		};
		addProblem = null;
		addOpen = true;
	}

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		if (!settings.editable || savingAdd) return;
		if (hasUnpricedConflict(addDraft)) {
			addProblem = t('settings.instrumentsUnpricedConflictError');
			return;
		}
		if (!hasAnyMetadata(addDraft)) {
			addProblem = t('settings.instrumentsNeedFieldError');
			return;
		}
		savingAdd = true;
		addProblem = null;
		try {
			const done = await send('/api/settings/instruments/save', toSavePayload(addDraft), token);
			if (!done.ok) {
				addProblem = errorMessage(done);
				return;
			}
			addDraft = emptyInstrumentDraft();
			addOpen = false;
			await invalidateAll();
		} finally {
			savingAdd = false;
		}
	}

	async function submitEdit(event: SubmitEvent) {
		event.preventDefault();
		if (!settings.editable || !editingSymbol || savingEdit) return;
		if (hasUnpricedConflict(editDraft)) {
			editProblem = t('settings.instrumentsUnpricedConflictError');
			return;
		}
		if (!hasAnyMetadata(editDraft)) {
			editProblem = t('settings.instrumentsNeedFieldError');
			return;
		}
		savingEdit = true;
		editProblem = null;
		try {
			const done = await send(
				'/api/settings/instruments/save',
				toSavePayload(editDraft, editingSymbol),
				token
			);
			if (!done.ok) {
				editProblem = errorMessage(done);
				return;
			}
			editingSymbol = null;
			await invalidateAll();
		} finally {
			savingEdit = false;
		}
	}

	function askRemoveEntry(symbol: string, trigger: HTMLElement | null) {
		if (!settings.editable || removingSymbol) return;
		removeTriggerRef = trigger;
		removeProblem = null;
		confirmRemoveSymbol = symbol;
	}

	async function confirmRemoveEntry() {
		const symbol = confirmRemoveSymbol;
		if (!settings.editable || !symbol || removingSymbol) return;
		removingSymbol = symbol;
		removeProblem = null;
		try {
			const done = await send('/api/settings/instruments/remove', { symbol }, token);
			if (!done.ok) {
				removeProblem = errorMessage(done);
				return;
			}
			confirmRemoveSymbol = null;
			if (editingSymbol === symbol) editingSymbol = null;
			await invalidateAll();
		} finally {
			removingSymbol = null;
		}
	}

	const field =
		'h-11 rounded-control border border-line bg-raised px-2.5 text-small text-ink focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-8';
	const iconBtn =
		'inline-flex size-11 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink disabled:opacity-40 disabled:hover:bg-transparent sm:size-7';
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionInstruments') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.instrumentsTitle')} note={t('settings.instrumentsNote')}>
		{#snippet actions()}
			{#if settings.entries.length}
				<span class="text-caption text-ink-muted tabular-nums">
					{t('settings.instrumentsCount', { count: settings.entries.length })}
				</span>
			{/if}
		{/snippet}

		{#each settings.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}

		{#if removeProblem}
			<p class="mb-3 text-small text-loss" role="alert">{removeProblem}</p>
		{/if}

		{#if !settings.entries.length}
			<p class="text-body text-ink-secondary">{t('settings.instrumentsEmpty')}</p>
		{:else}
			<ul class="divide-y divide-line rounded-panel border border-line bg-sunken/35 px-3">
				{#each settings.entries as entry (entry.symbol)}
					{@const known = knownLookup.get(entry.symbol)}
					<li class="py-3">
						{#if editingSymbol === entry.symbol}
							<form onsubmit={submitEdit} class="flex flex-col gap-3">
								<div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
									<label class="flex flex-col gap-1 text-caption text-ink-secondary">
										{t('settings.instrumentsSymbolLabel')}
										<input
											bind:value={editDraft.symbol}
											required
											disabled={savingEdit}
											spellcheck="false"
											class="{field} w-full font-mono"
										/>
									</label>
									<label class="flex flex-col gap-1 text-caption text-ink-secondary">
										{t('settings.instrumentsTabLabel')}
										<select bind:value={editDraft.tab} disabled={savingEdit} class="{field} w-full">
											<option value="">{t('settings.instrumentsTabFromStatement')}</option>
											{#each settings.tabs as tab (tab)}
												<option value={tab}>{assetName(tab)}</option>
											{/each}
										</select>
									</label>
									<label class="flex flex-col gap-1 text-caption text-ink-secondary">
										{t('settings.instrumentsTickerLabel')}
										<input
											bind:value={editDraft.ticker}
											disabled={savingEdit}
											spellcheck="false"
											placeholder={t('settings.instrumentsTickerPlaceholder')}
											class="{field} w-full font-mono"
										/>
									</label>
									<label class="flex flex-col gap-1 text-caption text-ink-secondary">
										{t('settings.instrumentsPriceSymbolLabel')}
										<input
											bind:value={editDraft.price_symbol}
											disabled={savingEdit}
											spellcheck="false"
											placeholder={t('settings.instrumentsPriceSymbolPlaceholder')}
											class="{field} w-full font-mono"
										/>
									</label>
									<label class="flex flex-col gap-1 text-caption text-ink-secondary">
										{t('settings.instrumentsMaturityLabel')}
										<input
											type="date"
											bind:value={editDraft.maturity}
											disabled={savingEdit}
											class="{field} w-full font-mono"
										/>
									</label>
									<label
										class="flex min-h-11 cursor-pointer items-start gap-2.5 rounded-control border border-line bg-raised px-3 py-2 text-small text-ink sm:col-span-2 sm:min-h-9"
									>
										<input
											type="checkbox"
											bind:checked={editDraft.unpriced}
											disabled={savingEdit}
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
								<div class="flex flex-wrap items-center justify-end gap-2">
									<button
										type="button"
										onclick={cancelEdit}
										class="h-11 rounded-control border border-line px-3 text-small text-ink-secondary hover:text-ink sm:h-8"
									>
										{t('accounts.cancel')}
									</button>
									<button
										type="submit"
										disabled={savingEdit || !editDraft.symbol.trim()}
										class="h-11 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
									>
										{savingEdit ? t('settings.saving') : t('settings.save')}
									</button>
								</div>
								{#if editProblem}
									<p class="text-small text-loss" role="alert">{editProblem}</p>
								{/if}
							</form>
						{:else}
							<div class="flex items-start justify-between gap-3">
								<div class="min-w-0">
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
								</div>

								{#if settings.editable}
									<div class="flex shrink-0 items-center gap-1">
										<button
											type="button"
											class={iconBtn}
											disabled={removingSymbol === entry.symbol}
											aria-label={t('settings.instrumentsEditAria', { symbol: entry.symbol })}
											onclick={() => startEdit(entry)}
										>
											<Pencil class="size-4" aria-hidden="true" />
										</button>
										<button
											type="button"
											class={iconBtn}
											disabled={removingSymbol === entry.symbol}
											aria-label={t('settings.instrumentsRemoveAria', { symbol: entry.symbol })}
											onclick={(event) => askRemoveEntry(entry.symbol, event.currentTarget)}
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
			<details bind:open={addOpen} class="mt-4 border-t border-line pt-4">
				<summary class="cursor-pointer text-small font-medium text-ink hover:text-brand">
					{t('settings.instrumentsAddSummary')}
				</summary>
				<form onsubmit={submitAdd} class="mt-3 flex flex-col gap-3">
					<div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
						<label class="flex flex-col gap-1 text-caption text-ink-secondary">
							{t('settings.instrumentsSymbolLabel')}
							<input
								bind:value={addDraft.symbol}
								list="known-instruments-list"
								required
								disabled={savingAdd}
								spellcheck="false"
								placeholder={t('settings.instrumentsSymbolPlaceholder')}
								class="{field} w-full font-mono"
							/>
						</label>
						<datalist id="known-instruments-list">
							{#each settings.known as item (item.symbol)}
								<option value={item.symbol}>{item.name || item.symbol}</option>
							{/each}
						</datalist>

						<label class="flex flex-col gap-1 text-caption text-ink-secondary">
							{t('settings.instrumentsTabLabel')}
							<select bind:value={addDraft.tab} disabled={savingAdd} class="{field} w-full">
								<option value="">{t('settings.instrumentsTabFromStatement')}</option>
								{#each settings.tabs as tab (tab)}
									<option value={tab}>{assetName(tab)}</option>
								{/each}
							</select>
						</label>

						<label class="flex flex-col gap-1 text-caption text-ink-secondary">
							{t('settings.instrumentsTickerLabel')}
							<input
								bind:value={addDraft.ticker}
								disabled={savingAdd}
								spellcheck="false"
								placeholder={t('settings.instrumentsTickerPlaceholder')}
								class="{field} w-full font-mono"
							/>
						</label>

						<label class="flex flex-col gap-1 text-caption text-ink-secondary">
							{t('settings.instrumentsPriceSymbolLabel')}
							<input
								bind:value={addDraft.price_symbol}
								disabled={savingAdd}
								spellcheck="false"
								placeholder={t('settings.instrumentsPriceSymbolPlaceholder')}
								class="{field} w-full font-mono"
							/>
						</label>

						<label class="flex flex-col gap-1 text-caption text-ink-secondary">
							{t('settings.instrumentsMaturityLabel')}
							<input
								type="date"
								bind:value={addDraft.maturity}
								disabled={savingAdd}
								aria-describedby="instruments-maturity-hint"
								class="{field} w-full font-mono"
							/>
							<span id="instruments-maturity-hint" class="text-caption text-ink-muted">
								{t('settings.instrumentsMaturityHint')}
							</span>
						</label>

						<label
							class="flex min-h-11 cursor-pointer items-start gap-2.5 rounded-control border border-line bg-raised px-3 py-2 text-small text-ink sm:col-span-2 sm:min-h-9"
						>
							<input
								type="checkbox"
								bind:checked={addDraft.unpriced}
								disabled={savingAdd}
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

					<div class="flex items-center gap-2">
						<button
							type="submit"
							disabled={savingAdd || !addDraft.symbol.trim()}
							class="inline-flex h-11 items-center gap-1.5 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
						>
							<Plus class="size-3.5" aria-hidden="true" />
							{savingAdd ? t('settings.saving') : t('settings.instrumentsAddButton')}
						</button>
					</div>

					{#if addProblem}
						<p class="text-small text-loss" role="alert">{addProblem}</p>
					{/if}
				</form>
			</details>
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

	{#if unconfigured.length}
		<Panel title={t('settings.instrumentsKnownTitle')} note={t('settings.instrumentsKnownNote')}>
			<ul class="divide-y divide-line">
				{#each unconfigured as item (item.symbol)}
					<li class="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
						<div class="min-w-0">
							<div class="flex flex-wrap items-baseline gap-2">
								<span class="font-mono text-small font-medium text-ink">{item.symbol}</span>
								{#if item.name}
									<span class="truncate text-small text-ink-secondary">{item.name}</span>
								{/if}
							</div>
							<p class="mt-0.5 text-caption text-ink-muted">
								{item.kind.toUpperCase()}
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
						</div>
						{#if settings.editable}
							<button
								type="button"
								onclick={() => prefillKnown(item)}
								class="h-11 rounded-control border border-line px-3 text-small text-ink-secondary hover:border-line-strong hover:text-ink sm:h-8"
							>
								{t('settings.instrumentsKnownConfigure')}
							</button>
						{/if}
					</li>
				{/each}
			</ul>
		</Panel>
	{/if}
</div>

<ConfirmDialog
	open={confirmRemoveSymbol !== null}
	title={confirmRemoveSymbol
		? t('settings.instrumentsConfirmRemoveTitle', { symbol: confirmRemoveSymbol })
		: ''}
	message={confirmRemoveSymbol
		? t('settings.instrumentsConfirmRemove', { symbol: confirmRemoveSymbol })
		: ''}
	confirmLabel={t('accounts.remove')}
	tone="danger"
	busy={removingSymbol !== null}
	error={removeProblem}
	returnFocus={() => removeTriggerRef}
	onconfirm={confirmRemoveEntry}
	oncancel={() => {
		if (!removingSymbol) {
			confirmRemoveSymbol = null;
			removeProblem = null;
		}
	}}
/>
