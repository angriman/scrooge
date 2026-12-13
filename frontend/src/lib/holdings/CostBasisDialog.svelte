<!--
@component
Modal dialog to set, edit, or clear a manual cost basis for one held position.
Supports Total cost or Average cost per share (total-only for options and short positions),
an optional acquisition date for FX conversion, and an optional note.
-->
<script lang="ts">
	import { errorMessage, send } from '#lib/api.js';
	import { todayIso } from '#lib/format/date.js';
	import { currencySymbol, exact, money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import {
		canUsePerShare,
		impliedCostPreview,
		isShortPosition,
		validateCostInput,
		type CostBasisMode,
		type CostBasisTarget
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
			mode = 'total';
			amount =
				target.position.cost_source === 'manual' && target.position.cost_native !== null
					? target.position.cost_native
					: '';
			costDate = target.position.cost_date ?? '';
			note = target.position.cost_note ?? '';
			problem = null;
		}
	});

	const shown = $derived(target ?? displayed);
	const busy = $derived(saving || clearing);
	const isManual = $derived(shown?.position.cost_source === 'manual');
	const allowPerShare = $derived(shown ? canUsePerShare(shown.holding, shown.position) : false);
	const shortPos = $derived(shown ? isShortPosition(shown.position) : false);
	const maxDate = $derived(todayIso());
	const preview = $derived(
		shown ? impliedCostPreview(amount, mode, shown.holding, shown.position) : null
	);

	const modeOptions = $derived([
		{ value: 'total' as const, label: t('holdings.costBasisModeTotal') },
		{ value: 'per_share' as const, label: t('holdings.costBasisModePerShare') }
	]);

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
		const errKey = validateCostInput(amount, mode, target.holding, target.position);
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
					basis: allowPerShare ? mode : 'total',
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
			{#if allowPerShare}
				<Segmented
					label={t('holdings.costBasisModeAria')}
					value={mode}
					options={modeOptions}
					onchange={(chosen) => {
						mode = chosen;
						problem = null;
					}}
				/>
			{/if}

			<label class="block space-y-1.5 text-small text-ink-secondary">
				<span>
					{t(
						mode === 'per_share' && allowPerShare
							? 'holdings.costBasisPerShareLabel'
							: 'holdings.costBasisAmountLabel',
						{ currency: shown.holding.currency }
					)}
				</span>
				<div class="relative flex items-center">
					<!-- svelte-ignore a11y_autofocus -->
					<input
						type="text"
						inputmode="decimal"
						autocomplete="off"
						bind:value={amount}
						autofocus
						disabled={busy}
						placeholder="0.00"
						oninput={() => (problem = null)}
						class="h-11 w-full rounded-control border border-line bg-raised pr-14 pl-3 text-body text-ink tabular-nums focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-9"
					/>
					<span
						class="pointer-events-none absolute right-3 text-small text-ink-muted"
						aria-hidden="true"
					>
						{shown.holding.currency}
					</span>
				</div>
				{#if preview}
					<p class="text-caption text-ink-muted tabular-nums">
						{t(
							preview.kind === 'total'
								? 'holdings.costBasisImpliedTotal'
								: 'holdings.costBasisImpliedPerShare',
							{ amount: preview.amount, currency: shown.holding.currency }
						)}
					</p>
				{:else if shortPos}
					<p class="text-caption text-ink-muted">{t('holdings.costBasisShortHint')}</p>
				{/if}
			</label>

			<label class="block space-y-1.5 text-small text-ink-secondary">
				<span>{t('holdings.costBasisDateLabel')}</span>
				<input
					type="date"
					bind:value={costDate}
					max={maxDate}
					disabled={busy}
					class="h-11 w-full rounded-control border border-line bg-raised px-3 text-body text-ink tabular-nums focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-9"
				/>
				<p class="text-caption text-ink-muted">{t('holdings.costBasisDateHint')}</p>
			</label>

			<label class="block space-y-1.5 text-small text-ink-secondary">
				<span>{t('holdings.costBasisNoteLabel')}</span>
				<input
					type="text"
					maxlength={500}
					bind:value={note}
					disabled={busy}
					placeholder={t('holdings.costBasisNotePlaceholder')}
					class="h-11 w-full rounded-control border border-line bg-raised px-3 text-body text-ink focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-9"
				/>
			</label>

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex flex-wrap items-center justify-between gap-2 pt-1">
				{#if isManual}
					<button
						type="button"
						onclick={resetToAutomatic}
						disabled={busy}
						class="h-11 rounded-control px-2 text-small text-ink-secondary hover:text-loss disabled:opacity-60 sm:h-8"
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
						class="h-11 rounded-control px-3 text-small text-ink-secondary hover:text-ink disabled:opacity-60 sm:h-8"
					>
						{t('accounts.cancel')}
					</button>
					<button
						type="submit"
						disabled={busy || !amount.trim()}
						class="h-11 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
					>
						{t(saving ? 'holdings.costBasisSaving' : 'holdings.costBasisSave')}
					</button>
				</div>
			</div>
		</form>
	{/if}
</Dialog>
