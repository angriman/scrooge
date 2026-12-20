<!--
@component
Unified period selector combining standardized preset pills (`1M | 6M | YTD | 1Y | All`),
a compact calendar-year dropdown (`Year ▾` / `2023 ▾`) whenever history spans at least one
earlier calendar year, and an optional `Custom…` date-range calendar popover for views that
accept arbitrary `from`/`to` spans. Supports unlimited historical years without horizontal
overflow on 390px mobile.
-->
<script lang="ts" generics="T extends string">
	import Calendar from '@lucide/svelte/icons/calendar';
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import X from '@lucide/svelte/icons/x';
	import { Popover, Select, ToggleGroup } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import DateRangeForm from './DateRangeForm.svelte';
	import Segmented from './Segmented.svelte';
	import { encodeSegment, nextSegment } from './segmented.js';
	import { cn } from './cn.js';
	import {
		customTriggerAria,
		resolveRangeSelection,
		yearTriggerAria,
		type RangePickerCustom,
		type RangePickerStepper
	} from './rangePicker.js';

	interface Props {
		value: T | '';
		presets: readonly { value: T; label: string }[];
		/** Past calendar years in reverse chronological order (`lastYear - 1` down to `startYear`). */
		years?: readonly T[];
		/** Accessible label for the preset segmented control (`Range`, `Line of time`, …). */
		label: string;
		/** Optional accessible label for the calendar-year selector. */
		yearLabel?: string;
		/** Optional custom `from`/`to` date-range popover configuration. */
		custom?: RangePickerCustom;
		/** Optional opt-in period stepper (`‹ window ›` plus optional step-size toggle). */
		stepper?: RangePickerStepper;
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
		custom,
		stepper,
		onchange,
		disabled = false,
		class: className
	}: Props = $props();

	let customOpen = $state(false);

	const selection = $derived(resolveRangeSelection(value, presets, years));
	const yearItems = $derived(years.map((year) => ({ value: year, label: year })));
	const resolvedYearLabel = $derived(yearLabel ?? t('range.yearAria'));
	const triggerAria = $derived(yearTriggerAria(resolvedYearLabel, selection.activeYear));
	const customActiveLabel = $derived(custom?.active ? custom.label?.trim() || null : null);
	const customAria = $derived(
		customTriggerAria(custom?.ariaLabel ?? t('range.customAria'), customActiveLabel)
	);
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
	{#if custom}
		{@const isActive = custom.active}
		<span
			data-custom-range-pill={isActive ? '' : undefined}
			class={cn(
				'inline-flex h-11 max-w-full shrink-0 items-center rounded-control border text-small tabular-nums transition-colors motion-reduce:transition-none sm:h-8',
				disabled && 'cursor-not-allowed opacity-60',
				isActive
					? 'border-brand/40 bg-brand-soft font-medium text-ink'
					: 'border-line bg-sunken text-ink-secondary hover:border-line-strong hover:text-ink'
			)}
		>
			<Popover.Root bind:open={customOpen}>
				<Popover.Trigger
					type="button"
					{disabled}
					data-custom-range-trigger
					aria-label={customAria}
					class={cn(
						'-my-px inline-flex h-11 min-w-0 cursor-pointer items-center gap-1.5 rounded-control pl-2.5 transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:cursor-not-allowed sm:my-0 sm:h-full',
						isActive && custom.onreset ? 'rounded-r-none pr-1.5' : 'pr-2.5'
					)}
				>
					<Calendar
						class={cn('size-3.5 shrink-0', isActive ? 'text-brand' : 'text-ink-secondary')}
						aria-hidden="true"
					/>
					<span
						class={cn('whitespace-nowrap', isActive && 'max-w-[13rem] truncate sm:max-w-[16rem]')}
					>
						{customActiveLabel ?? t('range.custom')}
					</span>
				</Popover.Trigger>
				<Popover.Portal>
					<Popover.Content
						sideOffset={6}
						collisionPadding={12}
						align="end"
						class="z-50 max-h-[min(36rem,var(--bits-popover-content-available-height))] w-[min(22rem,calc(100vw-2rem))] overflow-y-auto overscroll-contain rounded-panel border border-line bg-raised p-3 shadow-float"
					>
						<DateRangeForm
							from={isActive ? custom.from : ''}
							to={isActive ? custom.to : ''}
							today={custom.today}
							submitLabel={t('range.applyCustom')}
							onapply={(changes) => {
								customOpen = false;
								custom.onapply(changes);
							}}
						/>
					</Popover.Content>
				</Popover.Portal>
			</Popover.Root>
			{#if isActive && custom.onreset}
				<button
					type="button"
					{disabled}
					data-custom-range-reset
					aria-label={custom.resetAriaLabel ?? t('range.resetCustomAria')}
					onclick={() => {
						customOpen = false;
						custom.onreset?.();
					}}
					class="-my-px grid size-11 shrink-0 cursor-pointer place-items-center rounded-r-control text-ink-secondary transition-colors motion-reduce:transition-none hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:cursor-not-allowed sm:my-0 sm:h-full sm:w-7"
				>
					<X class="size-3.5" aria-hidden="true" />
				</button>
			{/if}
		</span>
	{/if}
	{#if stepper}
		{@const stepperDisabled = disabled || Boolean(stepper.disabled)}
		<div data-range-stepper-group class="inline-flex max-w-full flex-wrap items-center gap-1.5">
			<div
				data-range-stepper
				class={cn(
					'inline-flex h-11 max-w-full shrink-0 items-center rounded-control border border-line bg-sunken text-small tabular-nums sm:h-8',
					stepperDisabled && 'opacity-60'
				)}
			>
				<button
					type="button"
					data-range-step-prev
					aria-label={stepper.prevAriaLabel}
					disabled={stepperDisabled || !stepper.canPrev}
					onclick={stepper.onprev}
					class="-my-px grid size-11 shrink-0 cursor-pointer place-items-center rounded-l-control text-ink-secondary transition-colors motion-reduce:transition-none hover:bg-raised/60 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:text-ink-secondary sm:my-0 sm:h-full sm:w-8"
				>
					<ChevronLeft class="size-3.5" aria-hidden="true" />
				</button>
				<span
					data-range-step-label
					class="min-w-0 max-w-[12rem] truncate px-2 text-center text-ink whitespace-nowrap sm:max-w-[14rem]"
				>
					{stepper.label}
				</span>
				<button
					type="button"
					data-range-step-next
					aria-label={stepper.nextAriaLabel}
					disabled={stepperDisabled || !stepper.canNext}
					onclick={stepper.onnext}
					class="-my-px grid size-11 shrink-0 cursor-pointer place-items-center rounded-r-control text-ink-secondary transition-colors motion-reduce:transition-none hover:bg-raised/60 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:text-ink-secondary sm:my-0 sm:h-full sm:w-8"
				>
					<ChevronRight class="size-3.5" aria-hidden="true" />
				</button>
			</div>
			{#if stepper.showStepToggle && stepper.stepOptions.length === 2}
				<ToggleGroup.Root
					type="single"
					disabled={stepperDisabled}
					data-range-step-toggle=""
					bind:value={
						() => encodeSegment(stepper.stepMode),
						(chosen) => {
							if (stepperDisabled) return;
							const next = nextSegment(stepper.stepMode, chosen);
							if (next === 'full' || next === 'month') stepper.onstepmodechange(next);
						}
					}
					aria-label={t('range.stepSizeAria')}
					class={cn(
						'inline-flex h-11 max-w-full shrink-0 items-center rounded-control border border-line bg-sunken sm:h-8 sm:p-0.5',
						stepperDisabled && 'opacity-60'
					)}
				>
					{#each stepper.stepOptions as option (option.value)}
						<ToggleGroup.Item
							value={encodeSegment(option.value)}
							class="-my-px inline-flex h-11 min-w-11 shrink-0 cursor-pointer items-center justify-center rounded-control border border-transparent px-2.5 text-small whitespace-nowrap text-ink-secondary tabular-nums transition-colors motion-reduce:transition-none first:-ml-px last:-mr-px hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:cursor-not-allowed disabled:hover:text-ink-secondary data-[state=on]:border-line data-[state=on]:bg-raised data-[state=on]:font-medium data-[state=on]:text-ink sm:m-0 sm:h-full sm:min-w-0 sm:rounded-[calc(var(--radius-control)-2px)] sm:border-0"
						>
							{option.label}
						</ToggleGroup.Item>
					{/each}
				</ToggleGroup.Root>
			{/if}
		</div>
	{/if}
</div>
