<!--
@component
The categories a row can be given, under their headings, as the device's own menu: typing a
letter jumps to it, and a phone shows its own picker.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Headed } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';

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
		class: className
	}: Props = $props();
</script>

<select
	{id}
	bind:value
	{disabled}
	onchange={() => onchange?.(value)}
	aria-label={label}
	aria-describedby={describedBy}
	class={cn(
		controlClass(),
		'max-w-full min-w-0',
		value ? 'border-brand/50 text-ink' : 'text-ink-secondary',
		className
	)}
>
	<option value="">{placeholder}</option>
	{#each leaves as group (group.heading)}
		<optgroup label={group.heading}>
			{#each group.names as name (name)}
				<option value={name}>{name}</option>
			{/each}
		</optgroup>
	{/each}
</select>
