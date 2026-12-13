<!--
@component
Compact searchable category combobox popover (Bits UI Popover + Command): renders a control-styled
trigger button and portals a grouped, accent-insensitive searchable category list above surrounding
scroll containers and modal dialogs.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import CategoryFilterPicker from '#lib/transactions/CategoryFilterPicker.svelte';
	import type { Headed } from '#lib/types.js';
	import ComboboxPopover from '#lib/ui/ComboboxPopover.svelte';

	interface Props {
		id?: string;
		value: string;
		leaves: Headed[];
		/** What it chooses for, for a screen reader: `Category for Landlord AG`. */
		label: string;
		/** Shown while nothing is chosen. */
		placeholder?: string;
		disabled?: boolean;
		describedBy?: string;
		onchange?: (value: string) => void;
		/** Offer an empty/reset row at the top of the Browse list that emits `''`. */
		clearable?: boolean;
		/** Optional muted trailing hint beside the empty/reset row (e.g. `Default`). */
		emptyHint?: string;
		/** Mark the empty/reset row as active when `value` is empty. */
		selectEmptyOnUnset?: boolean;
		class?: string;
	}

	let {
		id,
		value = $bindable(),
		leaves,
		label,
		placeholder = t('import.chooseCategoryPlaceholder'),
		disabled = false,
		describedBy,
		onchange,
		clearable = false,
		emptyHint,
		selectEmptyOnUnset = false,
		class: className
	}: Props = $props();

	let searchInputRef = $state<HTMLInputElement | null>(null);

	function pick(next: string, close: () => void) {
		const changed = next !== value;
		value = next;
		close();
		if (changed) onchange?.(next);
	}
</script>

<ComboboxPopover
	{id}
	display={value || placeholder}
	active={Boolean(value)}
	{label}
	{disabled}
	{describedBy}
	focusTarget={() => searchInputRef}
	contentClass="max-h-[min(36rem,var(--bits-popover-content-available-height))] w-[max(17rem,var(--bits-popover-anchor-width))]"
	class={className}
>
	{#snippet children({ close })}
		<CategoryFilterPicker
			current={value}
			categories={leaves}
			markParentGroups={false}
			emptyLabel={clearable ? placeholder : undefined}
			{emptyHint}
			{selectEmptyOnUnset}
			bind:inputRef={searchInputRef}
			onpick={(next) => pick(next, close)}
		/>
	{/snippet}
</ComboboxPopover>
