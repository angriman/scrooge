<!--
@component
What became of each file just sent, and what the import found on the way: rows left as they
were, figures that differ from what is committed, a certificate's balance. An import stopped
on missing instrument asset tabs or undated T-bills lets the user resolve them inline (or
look bills up on TreasuryDirect) and import the same files again.
-->
<script lang="ts">
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import CircleMinus from '@lucide/svelte/icons/circle-minus';
	import CircleX from '@lucide/svelte/icons/circle-x';
	import { untrack } from 'svelte';
	import { assetName } from '#lib/design/data.js';
	import { day } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import { sourceLabel } from '#lib/i18n/sources.js';
	import {
		RESOLUTION_TABS,
		showManualMaturities,
		syncResolveDraft,
		validateResolution,
		type ResolveDraft,
		type ResolvePayload
	} from '#lib/import/resolve.js';
	import type { InstrumentTab, Upload } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';

	interface Props {
		answer: Upload;
		owner: string;
		looking: boolean;
		resolving: boolean;
		lookupFailed: boolean;
		resolveError: string | null;
		onlookup: (held: string) => void;
		onresolve: (payload: ResolvePayload) => void;
	}

	let {
		answer,
		owner,
		looking,
		resolving,
		lookupFailed,
		resolveError,
		onlookup,
		onresolve
	}: Props = $props();

	let draft = $state<ResolveDraft>({ held: null, tabs: {}, maturities: {} });
	let validationErrors = $state<string[]>([]);

	$effect.pre(() => {
		const current = answer;
		untrack(() => {
			const next = syncResolveDraft(draft, current);
			if (next.held !== draft.held) {
				validationErrors = [];
			}
			draft = next;
		});
	});

	const instruments = $derived(answer.instruments ?? []);
	const bills = $derived(answer.bills ?? []);
	const manualMaturities = $derived(showManualMaturities(answer, lookupFailed));
	const hasInlineForm = $derived(
		Boolean(answer.held) && (instruments.length > 0 || manualMaturities)
	);
	const busy = $derived(looking || resolving);
	const tabOptions = $derived(
		RESOLUTION_TABS.map((tab) => ({
			value: tab as InstrumentTab | '',
			label: assetName(tab)
		}))
	);

	function setTab(symbol: string, tab: InstrumentTab | '') {
		draft = { ...draft, tabs: { ...draft.tabs, [symbol]: tab } };
		validationErrors = [];
	}

	function setMaturity(bill: string, value: string) {
		draft = { ...draft, maturities: { ...draft.maturities, [bill]: value } };
		validationErrors = [];
	}

	function submitResolve(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;
		const checked = validateResolution(answer, draft, manualMaturities);
		if (!checked.ok) {
			const nextErrors: string[] = [];
			if (checked.missingTabs.length > 0) {
				nextErrors.push(
					t('import.resolveMissingTabsError', { symbols: checked.missingTabs.join(', ') })
				);
			}
			if (checked.invalidMaturities.length > 0) {
				nextErrors.push(
					t('import.resolveInvalidMaturitiesError', { bills: checked.invalidMaturities.join(', ') })
				);
			}
			validationErrors = nextErrors;
			return;
		}
		validationErrors = [];
		onresolve(checked.payload);
	}

	const notes = $derived.by(() => {
		const found = answer.imported;
		if (!found) return [];
		return [
			...found.unreconciled.map((account) => t('import.unreconciledAccount', { account })),
			...(found.already
				? [
						t(found.already === 1 ? 'import.alreadyCommittedOne' : 'import.alreadyCommittedMany', {
							count: found.already
						})
					]
				: []),
			...(found.later
				? [
						t(found.later === 1 ? 'import.laterBookedOne' : 'import.laterBookedMany', {
							count: found.later
						})
					]
				: [])
		];
	});
</script>

<Panel title={t('import.resultTitle')}>
	{#if answer.notice}
		<p class="mb-3 text-body text-gain" role="status">{answer.notice}</p>
	{/if}
	{#each answer.errors as error (error)}
		<p class="mb-3 text-body text-loss" role="alert">{error}</p>
	{/each}
	{#if resolveError}
		<p class="mb-3 text-body text-loss" role="alert">{resolveError}</p>
	{/if}

	{#if answer.undated?.held}
		<button
			type="button"
			disabled={busy}
			onclick={() => onlookup(answer.undated!.held!)}
			class="mb-3 min-h-11 rounded-control bg-brand px-4 py-2 text-body font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:min-h-9"
		>
			{looking
				? t('import.lookingUpBills')
				: t('import.lookupBillsCta', { bills: answer.undated.bills.join(', ') })}
		</button>
	{/if}

	{#if hasInlineForm}
		<form
			onsubmit={submitResolve}
			novalidate
			class="mb-3 space-y-4 rounded-panel border border-line bg-page p-3.5"
		>
			{#if instruments.length > 0}
				<div class="space-y-2">
					<div>
						<p class="text-small font-medium text-ink">{t('import.resolveInstrumentsTitle')}</p>
						<p class="text-caption text-ink-secondary">{t('import.resolveInstrumentsNote')}</p>
					</div>
					<ul class="divide-y divide-line">
						{#each instruments as symbol (symbol)}
							<li
								class="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0"
							>
								<span class="font-mono text-body font-medium text-ink">{symbol}</span>
								<Segmented
									label={t('import.resolveTabForAria', { symbol })}
									value={draft.tabs[symbol] ?? ''}
									options={tabOptions}
									disabled={busy}
									onchange={(tab) => setTab(symbol, tab)}
								/>
							</li>
						{/each}
					</ul>
				</div>
			{/if}

			{#if manualMaturities}
				<div class="space-y-2">
					<div>
						<p class="text-small font-medium text-ink">{t('import.resolveMaturitiesTitle')}</p>
						<p class="text-caption text-ink-secondary">{t('import.resolveMaturitiesNote')}</p>
					</div>
					<ul class="divide-y divide-line">
						{#each bills as bill (bill)}
							{@const inputId = `resolve-maturity-${bill}`}
							<li
								class="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0"
							>
								<label for={inputId} class="font-mono text-body font-medium text-ink">{bill}</label>
								<input
									id={inputId}
									type="date"
									value={draft.maturities[bill] ?? ''}
									oninput={(event) => setMaturity(bill, event.currentTarget.value)}
									aria-label={t('import.resolveMaturityForAria', { bill })}
									disabled={busy}
									placeholder="YYYY-MM-DD"
									class="h-11 w-full rounded-control border border-line bg-raised px-2.5 font-mono text-small text-ink focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-8 sm:w-44"
								/>
							</li>
						{/each}
					</ul>
				</div>
			{/if}

			{#each validationErrors as error (error)}
				<p class="text-small text-loss" role="alert">{error}</p>
			{/each}

			<div class="flex flex-wrap items-center gap-2">
				<button
					type="submit"
					disabled={busy}
					class="min-h-11 rounded-control bg-brand px-4 py-2 text-body font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:min-h-9"
				>
					{resolving ? t('import.resolveSaving') : t('import.resolveSaveCta')}
				</button>
			</div>
		</form>
	{:else}
		{#if instruments.length > 0}
			<p class="mb-3 text-body text-ink-secondary">
				{t(
					instruments.length === 1
						? 'import.addInstrumentsHintOne'
						: 'import.addInstrumentsHintMany',
					{ symbols: instruments.join(', ') }
				)}
			</p>
		{/if}
		{#if !answer.undated?.held && answer.undated}
			<p class="mb-3 text-body text-ink-secondary">
				{t(
					answer.undated.bills.length === 1
						? 'import.addMaturitiesHintOne'
						: 'import.addMaturitiesHintMany',
					{ bills: answer.undated.bills.join(', ') }
				)}
			</p>
		{/if}
	{/if}

	{#if answer.imported}
		<ul class="divide-y divide-line">
			{#each answer.imported.files as file, index (index)}
				<li class="flex items-start gap-3 py-2">
					{#if file.problem}
						<CircleX class="mt-0.5 size-4 shrink-0 text-loss" aria-hidden="true" />
					{:else if file.staged}
						<CircleCheck class="mt-0.5 size-4 shrink-0 text-gain" aria-hidden="true" />
					{:else}
						<CircleMinus class="mt-0.5 size-4 shrink-0 text-ink-muted" aria-hidden="true" />
					{/if}
					<span class="min-w-0 flex-1">
						<span class="block truncate text-body text-ink">{file.name}</span>
						<span class="block text-small text-ink-secondary">
							{#if file.problem}
								<span class="text-loss">{t('import.notImported', { problem: file.problem })}</span>
							{:else if !file.label || file.label === 'not a statement'}
								{t('import.notAStatement')}
							{:else if file.label === 'not read'}
								{t('import.notRead')}
							{:else if file.staged}
								{t('import.fileStaged', { label: sourceLabel(file.source, file.label) })}
							{:else}
								{t('import.fileAlreadyCommitted', { label: sourceLabel(file.source, file.label) })}
							{/if}
						</span>
					</span>
				</li>
			{/each}
		</ul>
		{#each answer.imported.certificates as certificate, index (index)}
			<p class="mt-3 text-body text-ink">
				{t('import.certificateLine', { account: certificate.account, owner })}
				<Amount value={certificate.balance} currency={certificate.currency} />
				{t('import.certificateAsOf', {
					date: day(certificate.as_of),
					filename: certificate.filename
				})}
				{#if !certificate.adds_up}
					<span class="text-caution">{t('import.certificateDoesNotAddUp')}</span>
				{/if}
			</p>
		{/each}
		{#if notes.length || answer.imported.differences.length}
			<ul class="mt-3 space-y-1 text-small text-ink-secondary">
				{#each notes as note (note)}<li>{note}</li>{/each}
				{#each answer.imported.differences as line (line)}
					<li class="text-caution">{t('import.differsCommitted', { line })}</li>
				{/each}
				{#if answer.imported.differences.length}
					<li>
						{t('import.differsAdvice')}
					</li>
				{/if}
			</ul>
		{/if}
	{/if}
</Panel>
