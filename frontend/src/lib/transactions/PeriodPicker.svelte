<!--
@component
Contents of the Period filter chip popover: quick period presets alongside the shared
`DateRangeForm` (visual `DateRangePicker` + synced `From`/`To` ISO-day inputs with validation)
and the booking-date toggle.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import { t } from '#lib/i18n/index.svelte.js';
	import DateRangeForm from '#lib/ui/DateRangeForm.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { activePeriodPreset, periods } from './filter.js';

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

	const offered = $derived(periods(today));
	const activePreset = $derived(activePeriodPreset(offered, from, to));

	const presetButton =
		'flex min-h-11 w-full items-center justify-between gap-2 rounded-control px-2.5 py-2 text-left text-small text-ink transition-colors motion-reduce:transition-none hover:bg-brand-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:py-1.5';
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

	<DateRangeForm {from} {to} {today} {onapply} class="p-3 sm:w-[19rem]">
		{#snippet extra()}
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
		{/snippet}
	</DateRangeForm>
</div>
