<!--
@component
Shared visual date-range form combining `DateRangePicker` with synced `From`/`To` ISO-day text
inputs, targeted clear controls, inline calendar/order validation, and an optional `extra` slot
(e.g. Transactions' booking-date toggle). Reused by `PeriodPicker` and `RangePicker`'s custom
date range popover.
-->
<script lang="ts">
	import X from '@lucide/svelte/icons/x';
	import { untrack, type Snippet } from 'svelte';
	import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
	import Button from './Button.svelte';
	import DateRangePicker from './DateRangePicker.svelte';
	import { cn } from './cn.js';
	import {
		formatIsoDay,
		hydratePeriodBounds,
		parseIsoDay,
		validatePeriodDraft,
		type PeriodValidationError
	} from './dateRange.js';

	interface Props {
		/** Active URL `from` bound (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or `''`). */
		from: string;
		/** Active URL `to` bound (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or `''`). */
		to: string;
		/** Reference ISO day (`YYYY-MM-DD`) for the default visible calendar month and year window. */
		today: string;
		/** Primary submit button label (defaults to `transactions.applyPeriod`). */
		submitLabel?: string;
		/** Apply chosen bounds (preserving untouched compact bounds when unchanged). */
		onapply: (changes: { from: string | null; to: string | null }) => void;
		/** Optional controls placed above the submit button (e.g. booking-date checkbox). */
		extra?: Snippet;
		class?: string;
	}

	let { from, to, today, submitLabel, onapply, extra, class: className }: Props = $props();

	const uid = $props.id();
	const fromId = `${uid}-from`;
	const toId = `${uid}-to`;
	const errorId = `${uid}-error`;

	const ERROR_KEYS: Record<PeriodValidationError, MessageKey> = {
		invalidFrom: 'transactions.invalidFromDateError',
		invalidTo: 'transactions.invalidToDateError',
		invertedRange: 'transactions.invertedDateRangeError'
	};

	const initialHydrated = untrack(() => hydratePeriodBounds(from, to));
	let draftFrom = $state(initialHydrated.from);
	let draftTo = $state(initialHydrated.to);
	let focusDate = $state('');
	let validationError = $state<PeriodValidationError | null>(null);
	let fromInvalid = $state(false);
	let toInvalid = $state(false);
	let lastPropKey = untrack(() => `${from}\u0000${to}`);

	// Re-hydrate only when external `from`/`to` URL params change — never on sibling toggles.
	$effect(() => {
		const propKey = `${from}\u0000${to}`;
		if (propKey === lastPropKey) return;
		lastPropKey = propKey;
		const hydrated = hydratePeriodBounds(from, to);
		draftFrom = hydrated.from;
		draftTo = hydrated.to;
		focusDate = hydrated.from || hydrated.to;
		clearValidation();
	});

	function clearValidation() {
		validationError = null;
		fromInvalid = false;
		toInvalid = false;
	}

	function handleCalendarChange(next: { from: string; to: string }) {
		draftFrom = next.from;
		draftTo = next.to;
		focusDate = '';
		clearValidation();
	}

	function handleFromInput(value: string) {
		draftFrom = value;
		const parsed = parseIsoDay(value);
		focusDate = parsed ? formatIsoDay(parsed) : '';
		if (validationError) clearValidation();
	}

	function handleToInput(value: string) {
		draftTo = value;
		const parsed = parseIsoDay(value);
		focusDate = parsed ? formatIsoDay(parsed) : '';
		if (validationError) clearValidation();
	}

	function clearFrom() {
		draftFrom = '';
		const parsedTo = parseIsoDay(draftTo);
		focusDate = parsedTo ? formatIsoDay(parsedTo) : '';
		clearValidation();
	}

	function clearTo() {
		draftTo = '';
		const parsedFrom = parseIsoDay(draftFrom);
		focusDate = parsedFrom ? formatIsoDay(parsedFrom) : '';
		clearValidation();
	}

	function handleSubmit(event: SubmitEvent) {
		event.preventDefault();
		const result = validatePeriodDraft(draftFrom, draftTo);
		if (!result.ok) {
			validationError = result.error;
			fromInvalid = result.fromInvalid;
			toInvalid = result.toInvalid;
			return;
		}
		const hydrated = hydratePeriodBounds(from, to);
		if ((from || to) && result.from === hydrated.from && result.to === hydrated.to) {
			onapply({ from: from || null, to: to || null });
			return;
		}
		onapply({ from: result.from || null, to: result.to || null });
	}

	const dateInput =
		'h-11 w-full rounded-control border bg-sunken pl-2.5 text-small text-ink tabular-nums placeholder:text-ink-muted transition-colors motion-reduce:transition-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8';
	const clearButton =
		'absolute top-0 right-0 grid size-11 place-items-center rounded-r-control text-ink-muted transition-colors motion-reduce:transition-none hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:size-8';
</script>

<div class={className}>
	<DateRangePicker
		from={draftFrom}
		to={draftTo}
		{today}
		{focusDate}
		onchange={handleCalendarChange}
	/>

	<form class="mt-3 space-y-2.5 border-t border-line pt-3" onsubmit={handleSubmit} novalidate>
		<div class="grid grid-cols-2 gap-2">
			<div class="min-w-0">
				<label for={fromId} class="block text-caption text-ink-secondary">
					{t('transactions.fromDateLabel')}
				</label>
				<div class="relative mt-1">
					<input
						id={fromId}
						type="text"
						inputmode="numeric"
						autocomplete="off"
						spellcheck="false"
						value={draftFrom}
						oninput={(event) => handleFromInput(event.currentTarget.value)}
						placeholder={t('transactions.datePlaceholder')}
						aria-invalid={fromInvalid ? 'true' : undefined}
						aria-describedby={fromInvalid && validationError ? errorId : undefined}
						class={cn(
							dateInput,
							draftFrom ? 'pr-11 sm:pr-8' : 'pr-2.5',
							fromInvalid
								? 'border-loss ring-1 ring-loss/40 focus:border-loss'
								: 'border-line hover:border-line-strong focus:border-brand'
						)}
					/>
					{#if draftFrom}
						<button
							type="button"
							onclick={clearFrom}
							aria-label={t('transactions.clearFromDateAria')}
							class={clearButton}
						>
							<X class="size-3.5" aria-hidden="true" />
						</button>
					{/if}
				</div>
			</div>

			<div class="min-w-0">
				<label for={toId} class="block text-caption text-ink-secondary">
					{t('transactions.toDateLabel')}
				</label>
				<div class="relative mt-1">
					<input
						id={toId}
						type="text"
						inputmode="numeric"
						autocomplete="off"
						spellcheck="false"
						value={draftTo}
						oninput={(event) => handleToInput(event.currentTarget.value)}
						placeholder={t('transactions.datePlaceholder')}
						aria-invalid={toInvalid ? 'true' : undefined}
						aria-describedby={toInvalid && validationError ? errorId : undefined}
						class={cn(
							dateInput,
							draftTo ? 'pr-11 sm:pr-8' : 'pr-2.5',
							toInvalid
								? 'border-loss ring-1 ring-loss/40 focus:border-loss'
								: 'border-line hover:border-line-strong focus:border-brand'
						)}
					/>
					{#if draftTo}
						<button
							type="button"
							onclick={clearTo}
							aria-label={t('transactions.clearToDateAria')}
							class={clearButton}
						>
							<X class="size-3.5" aria-hidden="true" />
						</button>
					{/if}
				</div>
			</div>
		</div>

		{#if validationError}
			<p id={errorId} class="text-caption text-loss" role="alert">
				{t(ERROR_KEYS[validationError])}
			</p>
		{/if}

		{#if extra}
			{@render extra()}
		{/if}

		<Button type="submit" variant="primary" class="w-full">
			{submitLabel ?? t('transactions.applyPeriod')}
		</Button>
	</form>
</div>
