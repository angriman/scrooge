<!--
@component
Shared manual cost-basis inputs: Total vs Average per share toggle, decimal amount input with
currency badge and live implied-cost preview, optional acquisition date, and optional note.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import { focusIfFinePointer } from '#lib/ui/focus.js';
	import type { CostBasisMode } from './costBasis.js';

	interface Props {
		mode: CostBasisMode;
		amount: string;
		costDate: string;
		note: string;
		currency: string;
		maxDate: string;
		/** Whether to show the Total / Per share mode toggle. */
		showPerShare: boolean;
		preview: { kind: 'total' | 'per_share'; amount: string } | null;
		/** Show the short-position total-cost hint when preview is absent. */
		shortHint?: boolean;
		autofocus?: boolean;
		busy?: boolean;
		layout?: 'stacked' | 'compact';
		/** Fired whenever any cost-basis input or mode changes (e.g. to clear inline errors). */
		oninput?: () => void;
	}

	let {
		mode = $bindable(),
		amount = $bindable(),
		costDate = $bindable(),
		note = $bindable(),
		currency,
		maxDate,
		showPerShare,
		preview,
		shortHint = false,
		autofocus = false,
		busy = false,
		layout = 'stacked',
		oninput
	}: Props = $props();

	const uid = $props.id();
	let amountInput = $state<HTMLInputElement | null>(null);

	$effect(() => {
		if (autofocus && amountInput) {
			focusIfFinePointer(amountInput);
		}
	});

	const modeOptions = $derived([
		{ value: 'total' as const, label: t('holdings.costBasisModeTotal') },
		{ value: 'per_share' as const, label: t('holdings.costBasisModePerShare') }
	]);

	const amountLabel = $derived.by(() => {
		const perShare = showPerShare && mode === 'per_share';
		if (currency) {
			return t(perShare ? 'holdings.costBasisPerShareLabel' : 'holdings.costBasisAmountLabel', {
				currency
			});
		}
		return t(perShare ? 'typed.costBasisPerShareLabel' : 'typed.costBasisTotalLabel');
	});

	const stackedInput =
		'h-11 w-full rounded-control border border-line bg-raised text-body text-ink focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-9';
	const compactBase = 'w-full border-line-strong/50 bg-panel motion-reduce:transition-none';
	const compactField = controlClass({ className: compactBase });
	const compactNumeric = controlClass({ className: `${compactBase} tabular-nums` });
	const compactAmountWithCurrency = controlClass({
		className: `${compactBase} pr-14 tabular-nums`
	});

	const labelClass = $derived(
		layout === 'compact'
			? 'flex flex-col gap-1 text-caption text-ink-secondary'
			: 'block space-y-1.5 text-small text-ink-secondary'
	);
	const amountClass = $derived(
		layout === 'compact'
			? currency
				? compactAmountWithCurrency
				: compactNumeric
			: `${stackedInput} tabular-nums ${currency ? 'pr-14 pl-3' : 'px-3'}`
	);
	const dateClass = $derived(
		layout === 'compact' ? compactNumeric : `${stackedInput} px-3 tabular-nums`
	);
	const noteClass = $derived(layout === 'compact' ? compactField : `${stackedInput} px-3`);

	function handleMode(chosen: CostBasisMode) {
		mode = chosen;
		oninput?.();
	}
</script>

{#if showPerShare}
	{#if layout === 'compact'}
		<div>
			<Segmented
				label={t('holdings.costBasisModeAria')}
				value={mode}
				options={modeOptions}
				onchange={handleMode}
			/>
		</div>
	{:else}
		<Segmented
			label={t('holdings.costBasisModeAria')}
			value={mode}
			options={modeOptions}
			onchange={handleMode}
		/>
	{/if}
{/if}

<label class={labelClass}>
	<span>{amountLabel}</span>
	<div class="relative flex items-center">
		<input
			bind:this={amountInput}
			type="text"
			inputmode="decimal"
			autocomplete="off"
			bind:value={amount}
			disabled={busy}
			placeholder="0.00"
			oninput={() => oninput?.()}
			class={amountClass}
		/>
		{#if currency}
			<span
				class="pointer-events-none absolute right-3 text-small text-ink-muted"
				aria-hidden="true"
			>
				{currency}
			</span>
		{/if}
	</div>
	{#if preview}
		<p class="text-caption text-ink-muted tabular-nums">
			{t(
				preview.kind === 'total'
					? 'holdings.costBasisImpliedTotal'
					: 'holdings.costBasisImpliedPerShare',
				{ amount: preview.amount, currency }
			)}
		</p>
	{:else if shortHint}
		<p class="text-caption text-ink-muted">{t('holdings.costBasisShortHint')}</p>
	{/if}
</label>

{#if layout === 'compact'}
	<div class="grid grid-cols-1 items-start gap-x-3 gap-y-2 sm:grid-cols-2">
		<label class="{labelClass} order-1">
			<span>{t('holdings.costBasisDateLabel')}</span>
			<input
				type="date"
				bind:value={costDate}
				max={maxDate}
				disabled={busy}
				aria-describedby="cost-date-hint-{uid}"
				oninput={() => oninput?.()}
				class={dateClass}
			/>
		</label>

		<p
			id="cost-date-hint-{uid}"
			class="order-2 text-caption text-ink-muted sm:order-3 sm:col-span-2"
		>
			{t('holdings.costBasisDateHint')}
		</p>

		<label class="{labelClass} order-3 sm:order-2">
			<span>{t('holdings.costBasisNoteLabel')}</span>
			<input
				type="text"
				maxlength={500}
				bind:value={note}
				disabled={busy}
				placeholder={t('holdings.costBasisNotePlaceholder')}
				oninput={() => oninput?.()}
				class={noteClass}
			/>
		</label>
	</div>
{:else}
	<label class={labelClass}>
		<span>{t('holdings.costBasisDateLabel')}</span>
		<input
			type="date"
			bind:value={costDate}
			max={maxDate}
			disabled={busy}
			oninput={() => oninput?.()}
			class={dateClass}
		/>
		<p class="text-caption text-ink-muted">{t('holdings.costBasisDateHint')}</p>
	</label>

	<label class={labelClass}>
		<span>{t('holdings.costBasisNoteLabel')}</span>
		<input
			type="text"
			maxlength={500}
			bind:value={note}
			disabled={busy}
			placeholder={t('holdings.costBasisNotePlaceholder')}
			oninput={() => oninput?.()}
			class={noteClass}
		/>
	</label>
{/if}
