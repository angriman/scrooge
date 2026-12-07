<!--
@component
Contents of the Period filter chip popover: quick period presets alongside a visual
`DateRangePicker`, synced `From`/`To` ISO-day inputs with clear controls and inline validation,
and the booking-date toggle.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import X from '@lucide/svelte/icons/x';
	import { untrack } from 'svelte';
	import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
	import Button from '#lib/ui/Button.svelte';
	import DateRangePicker from '#lib/ui/DateRangePicker.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { formatIsoDay, parseIsoDay } from '#lib/ui/dateRange.js';
	import {
		activePeriodPreset,
		hydratePeriodBounds,
		periods,
		validatePeriodDraft,
		type PeriodValidationError
	} from './filter.js';

	interface Props {
		/** Active URL `from` bound (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or `''`). */
		from: string;
		/** Active URL `to` bound (`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or `''`). */
		to: string;
		/** Whether the list currently filters by booking date. */
		booking: boolean;
		/** Reference ISO day (`YYYY-MM-DD`) for presets and default calendar month. */
		today: string;
		/** Apply chosen bounds and close the popover. */
		onapply: (changes: { from: string | null; to: string | null }) => void;
		/** Toggle booking-date filtering live without resetting unsaved draft dates. */
		onbooking: (checked: boolean) => void;
	}

	let { from, to, booking, today, onapply, onbooking }: Props = $props();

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

	// Re-hydrate only when external `from`/`to` URL params change — never on `booking` toggles.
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

	const offered = $derived(periods(today));
	const activePreset = $derived(activePeriodPreset(offered, from, to));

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

	const presetButton =
		'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-2.5 py-2 text-left text-small text-ink transition-colors motion-reduce:transition-none hover:bg-brand-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:py-1.5';
	const dateInput =
		'h-11 w-full rounded-control border bg-sunken pl-2.5 text-small text-ink tabular-nums placeholder:text-ink-muted transition-colors motion-reduce:transition-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8';
	const clearButton =
		'absolute top-0 right-0 grid size-11 place-items-center rounded-r-control text-ink-muted transition-colors motion-reduce:transition-none hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:size-8';
</script>

<div class="flex flex-col sm:flex-row">
	<div
		role="group"
		aria-label={t('transactions.periodPresetsAria')}
		class="grid grid-cols-2 gap-1 border-b border-line p-2 sm:flex sm:w-44 sm:shrink-0 sm:flex-col sm:gap-0.5 sm:border-r sm:border-b-0"
	>
		{#each offered as preset (preset.label)}
			{@const chosen = activePreset?.label === preset.label}
			<button
				type="button"
				class={cn(presetButton, chosen && 'bg-brand-soft/70 font-medium')}
				aria-pressed={chosen}
				onclick={() => onapply({ from: preset.from, to: preset.to })}
			>
				<span class="truncate">{preset.label}</span>
				{#if chosen}
					<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
				{/if}
			</button>
		{/each}
	</div>

	<div class="p-3 sm:w-[19rem]">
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

			<label
				class="flex min-h-11 cursor-pointer items-center gap-2 py-1.5 text-small text-ink sm:min-h-0 sm:py-0.5"
			>
				<input
					type="checkbox"
					checked={booking}
					onchange={(event) => onbooking(event.currentTarget.checked)}
					class="size-4 shrink-0 accent-brand focus-visible:ring-2 focus-visible:ring-focus"
				/>
				<span>{t('transactions.byBookingDateCheckbox')}</span>
			</label>

			<Button type="submit" variant="primary" class="w-full">
				{t('transactions.applyPeriod')}
			</Button>
		</form>
	</div>
</div>
