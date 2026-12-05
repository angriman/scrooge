<!--
@component
One choice of a few, all in sight: a range, a breakdown. Arrow keys move between them.
-->
<script lang="ts" generics="T extends string">
	import { ToggleGroup } from 'bits-ui';
	import { cn } from './cn.js';
	import { encodeSegment, nextSegment } from './segmented.js';

	interface Props {
		value: T;
		options: readonly { value: T; label: string }[];
		/** What is chosen, for a screen reader: `Range`, `Break down by`. */
		label: string;
		onchange: (value: T) => void;
		onhover?: (value: T) => void;
		/** Stretch across the full container width with equal-width options. */
		fullWidth?: boolean;
		disabled?: boolean;
		class?: string;
	}

	let {
		value,
		options,
		label,
		onchange,
		onhover,
		fullWidth = false,
		disabled = false,
		class: className
	}: Props = $props();
</script>

<ToggleGroup.Root
	type="single"
	{disabled}
	bind:value={
		() => encodeSegment(value),
		(chosen) => {
			if (disabled) return;
			// Choosing the chosen one again leaves it chosen: one is always.
			const next = nextSegment(value, chosen);
			if (next !== null) onchange(next);
		}
	}
	aria-label={label}
	class={cn(
		fullWidth ? 'flex w-full' : 'inline-flex',
		'max-w-full [scrollbar-width:none] overflow-x-auto rounded-control border border-line bg-sunken p-0.5',
		disabled && 'opacity-60',
		className
	)}
>
	{#each options as option (option.value)}
		<ToggleGroup.Item
			value={encodeSegment(option.value)}
			onpointerenter={() => {
				if (!disabled) onhover?.(option.value);
			}}
			onfocus={() => {
				if (!disabled) onhover?.(option.value);
			}}
			class={cn(
				'inline-flex min-h-11 min-w-11 items-center justify-center rounded-[calc(var(--radius-control)-2px)] px-2.5 py-1.5 text-small whitespace-nowrap text-ink-secondary transition-colors hover:text-ink disabled:cursor-not-allowed disabled:hover:text-ink-secondary data-[state=on]:bg-raised data-[state=on]:font-medium data-[state=on]:text-ink sm:min-h-0 sm:min-w-0 sm:py-1',
				fullWidth ? 'min-w-0 flex-1' : 'shrink-0'
			)}
		>
			{option.label}
		</ToggleGroup.Item>
	{/each}
</ToggleGroup.Root>
