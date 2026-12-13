<!--
@component
Modal dialog to set, edit, or clear a manual cost basis for one held position.
Supports Total cost or Average cost per share (total-only for options and short positions),
opening-shares (FIFO-anchored) vs entire-position (static) scope when pre-history shares exist,
an optional acquisition date for FX conversion, and an optional note.
-->
<script lang="ts">
	import { errorMessage, send } from '#lib/api.js';
	import { todayIso } from '#lib/format/date.js';
	import { currencySymbol, exact, money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import Dialog from '#lib/ui/Dialog.svelte';
	import CostBasisFields from './CostBasisFields.svelte';
	import CostBasisScopePicker from './CostBasisScopePicker.svelte';
	import {
		canUseOpeningScope,
		canUsePerShare,
		defaultCostScope,
		impliedCostPreview,
		initialCostAmount,
		isShortPosition,
		validateCostInput,
		type CostBasisMode,
		type CostBasisTarget,
		type CostScope
	} from './costBasis.js';
	import { holdingName } from './names.js';

	interface Props {
		/** The holding and position being edited, or null when closed. */
		target: CostBasisTarget | null;
		/** CSRF token required for writes; null in read-only mode. */
		token: string | null;
		/** Whether several people's positions are listed on the page. */
		people: boolean;
		/** Element to return focus to when the dialog closes. */
		returnFocus?: () => HTMLElement | null | undefined;
		onclose: () => void;
		onsaved: () => void | Promise<void>;
	}

	let { target, token, people, returnFocus, onclose, onsaved }: Props = $props();

	let displayed = $state<CostBasisTarget | null>(null);
	let chosenScope = $state<CostScope | null>(null);
	let mode = $state<CostBasisMode>('total');
	let amount = $state('');
	let costDate = $state('');
	let note = $state('');
	let saving = $state(false);
	let clearing = $state(false);
	let problem = $state<string | null>(null);

	$effect(() => {
		if (target) {
			displayed = target;
			chosenScope = null;
			mode = 'total';
			amount = initialCostAmount(target.position);
			costDate = target.position.cost_date ?? '';
			note = target.position.cost_note ?? '';
			problem = null;
		}
	});

	const shown = $derived(target ?? displayed);
	const busy = $derived(saving || clearing);
	const isManual = $derived(
		shown?.position.cost_source === 'manual' || shown?.position.cost_scope != null
	);
	const allowOpening = $derived(shown ? canUseOpeningScope(shown.position) : false);
	const scope = $derived<CostScope>(
		allowOpening
			? (chosenScope ?? (shown ? defaultCostScope(shown.position) : 'position'))
			: 'position'
	);
	const allowPerShare = $derived(
		shown ? canUsePerShare(shown.holding, shown.position, scope) : false
	);
	const effectiveMode = $derived<CostBasisMode>(allowPerShare ? mode : 'total');
	const shortPos = $derived(shown ? isShortPosition(shown.position, scope) : false);
	const maxDate = $derived(todayIso());
	const preview = $derived(
		shown ? impliedCostPreview(amount, effectiveMode, shown.holding, shown.position, scope) : null
	);

	const dialogDescription = $derived.by(() => {
		if (!shown) return undefined;
		const who = people
			? `${shown.position.account}, ${shown.position.owner}`
			: shown.position.account;
		return `${holdingName(shown.holding)} · ${who}`;
	});

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (!target || !token || busy) return;
		const effectiveScope: CostScope = allowOpening ? scope : 'position';
		const errKey = validateCostInput(
			amount,
			effectiveMode,
			target.holding,
			target.position,
			effectiveScope
		);
		if (errKey) {
			problem = t(errKey);
			return;
		}
		saving = true;
		problem = null;
		try {
			const done = await send(
				'/api/holdings/cost',
				{
					owner: target.position.owner,
					account: target.position.account,
					symbol: target.holding.symbol,
					currency: target.holding.currency,
					cost: amount.trim(),
					basis: effectiveMode,
					scope: effectiveScope,
					date: costDate.trim() || null,
					note: note.trim()
				},
				token
			);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			await onsaved();
			onclose();
		} finally {
			saving = false;
		}
	}

	async function resetToAutomatic() {
		if (!target || !token || busy) return;
		clearing = true;
		problem = null;
		try {
			const done = await send(
				'/api/holdings/cost/clear',
				{
					owner: target.position.owner,
					account: target.position.account,
					symbol: target.holding.symbol,
					currency: target.holding.currency
				},
				token
			);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			await onsaved();
			onclose();
		} finally {
			clearing = false;
		}
	}
</script>

<Dialog
	open={Boolean(target)}
	title={t(isManual ? 'holdings.costBasisEditTitle' : 'holdings.costBasisSetTitle')}
	description={dialogDescription}
	dismissible={!busy}
	{onclose}
	{returnFocus}
>
	{#if shown}
		{#if shown.position.quantity !== null || shown.position.value_native !== null}
			<div
				class="mb-4 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 rounded-control bg-sunken px-3 py-2 text-small"
			>
				{#if shown.position.quantity !== null}
					<span class="text-ink-secondary tabular-nums">
						{t('holdings.colQuantity')}:
						<strong class="font-medium text-ink">{exact(shown.position.quantity)}</strong>
					</span>
				{/if}
				{#if shown.position.value_native !== null}
					<span class="text-ink-secondary tabular-nums">
						{t('holdings.costBasisCurrentValue')}:
						<strong class="font-medium text-ink">
							{money(shown.position.value_native)}
							{currencySymbol(shown.holding.currency)}
						</strong>
					</span>
				{/if}
			</div>
		{/if}

		<form onsubmit={submit} class="space-y-4">
			{#if allowOpening && shown.position.opening_quantity != null}
				<CostBasisScopePicker
					{scope}
					openingQuantity={shown.position.opening_quantity}
					{busy}
					onchange={(chosen) => {
						chosenScope = chosen;
						if (!canUsePerShare(shown.holding, shown.position, chosen)) {
							mode = 'total';
						}
						problem = null;
					}}
				/>
			{/if}

			<CostBasisFields
				bind:mode
				bind:amount
				bind:costDate
				bind:note
				currency={shown.holding.currency}
				{maxDate}
				showPerShare={allowPerShare}
				{preview}
				shortHint={shortPos}
				autofocus
				{busy}
				oninput={() => (problem = null)}
			/>

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex flex-wrap items-center justify-between gap-2 pt-1">
				{#if isManual}
					<button
						type="button"
						onclick={resetToAutomatic}
						disabled={busy}
						class="h-11 rounded-control px-2 text-small text-ink-secondary hover:text-loss focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-8"
					>
						{t(clearing ? 'holdings.costBasisResetting' : 'holdings.costBasisReset')}
					</button>
				{:else}
					<span></span>
				{/if}
				<div class="flex items-center gap-2">
					<button
						type="button"
						onclick={onclose}
						disabled={busy}
						class="h-11 rounded-control px-3 text-small text-ink-secondary hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-8"
					>
						{t('accounts.cancel')}
					</button>
					<button
						type="submit"
						disabled={busy || !amount.trim()}
						class="h-11 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-8"
					>
						{t(saving ? 'holdings.costBasisSaving' : 'holdings.costBasisSave')}
					</button>
				</div>
			</div>
		</form>
	{/if}
</Dialog>
