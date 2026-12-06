<!--
@component
Unified period selector combining standardized preset pills (`1M | 6M | YTD | 1Y | All`) with
a compact calendar-year dropdown (`Year ▾` / `2023 ▾`) whenever history spans at least one
earlier calendar year. Supports unlimited historical years in a scrollable popover without
horizontal overflow on 390px mobile.
-->
<script lang="ts" generics="T extends string">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import { Select } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import Segmented from './Segmented.svelte';
	import { cn } from './cn.js';
	import { resolveRangeSelection, yearTriggerAria } from './rangePicker.js';

	interface Props {
		value: T | '';
		presets: readonly { value: T; label: string }[];
		/** Past calendar years in reverse chronological order (`lastYear - 1` down to `startYear`). */
		years?: readonly T[];
		/** Accessible label for the preset segmented control (`Range`, `Line of time`, …). */
		label: string;
		/** Optional accessible label for the calendar-year selector. */
		yearLabel?: string;
		onchange: (value: T) => void;
		disabled?: boolean;
		class?: string;
	}

	let {
		value,
		presets,
		years = [],
		label,
		yearLabel,
		onchange,
		disabled = false,
		class: className
	}: Props = $props();

	const selection = $derived(resolveRangeSelection(value, presets, years));
	const yearItems = $derived(years.map((year) => ({ value: year, label: year })));
	const resolvedYearLabel = $derived(yearLabel ?? t('range.yearAria'));
	const triggerAria = $derived(yearTriggerAria(resolvedYearLabel, selection.activeYear));
</script>

<div class={cn('flex max-w-full flex-wrap items-center justify-end gap-1.5', className)}>
	{#if presets.length > 0}
		<Segmented
			{label}
			value={selection.activePreset}
			options={presets}
			{disabled}
			onchange={(chosen) => {
				if (chosen) onchange(chosen as T);
			}}
		/>
	{/if}
	{#if yearItems.length > 0}
		<Select.Root
			type="single"
			{disabled}
			value={selection.activeYear ?? ''}
			items={yearItems}
			onValueChange={(chosen) => {
				if (!disabled && chosen && chosen !== value) onchange(chosen as T);
			}}
		>
			<Select.Trigger
				aria-label={triggerAria}
				class={cn(
					'inline-flex h-11 shrink-0 items-center gap-1 rounded-control border px-2.5 text-small tabular-nums transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:h-8',
					disabled && 'cursor-not-allowed opacity-60',
					selection.activeYear
						? 'border-brand/40 bg-brand-soft font-medium text-ink'
						: 'border-line bg-sunken text-ink-secondary hover:border-line-strong hover:text-ink'
				)}
			>
				<span class="whitespace-nowrap">{selection.activeYear ?? t('range.year')}</span>
				<ChevronDown class="size-3.5 shrink-0 text-ink-secondary" aria-hidden="true" />
			</Select.Trigger>
			<Select.Portal>
				<Select.Content
					sideOffset={4}
					align="end"
					class="z-50 max-h-64 min-w-[max(5.5rem,var(--bits-select-anchor-width))] overflow-y-auto overscroll-contain rounded-control border border-line bg-raised p-1 shadow-float"
				>
					<Select.Viewport>
						{#each yearItems as item (item.value)}
							<Select.Item
								value={item.value}
								label={item.label}
								class="flex min-h-11 cursor-default items-center justify-between gap-3 rounded-[calc(var(--radius-control)-2px)] px-2 py-2.5 text-small text-ink tabular-nums outline-none data-highlighted:bg-brand-soft sm:min-h-0 sm:py-1"
							>
								{#snippet children({ selected })}
									<span>{item.label}</span>
									{#if selected}
										<Check class="size-3.5 shrink-0 text-brand" aria-hidden="true" />
									{/if}
								{/snippet}
							</Select.Item>
						{/each}
					</Select.Viewport>
				</Select.Content>
			</Select.Portal>
		</Select.Root>
	{/if}
</div>
