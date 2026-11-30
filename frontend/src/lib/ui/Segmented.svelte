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
		class?: string;
	}

	let { value, options, label, onchange, class: className }: Props = $props();
</script>

<ToggleGroup.Root
	type="single"
	bind:value={
		() => encodeSegment(value),
		(chosen) => {
			// Choosing the chosen one again leaves it chosen: one is always.
			const next = nextSegment(value, chosen);
			if (next !== null) onchange(next);
		}
	}
	aria-label={label}
	class={cn(
		'inline-flex max-w-full [scrollbar-width:none] overflow-x-auto rounded-control border border-line bg-sunken p-0.5',
		className
	)}
>
	{#each options as option (option.value)}
		<ToggleGroup.Item
			value={encodeSegment(option.value)}
			class="inline-flex min-h-11 shrink-0 items-center justify-center rounded-[calc(var(--radius-control)-2px)] px-2.5 py-1.5 text-small whitespace-nowrap text-ink-secondary transition-colors hover:text-ink data-[state=on]:bg-raised data-[state=on]:text-ink sm:min-h-0 sm:py-1"
		>
			{option.label}
		</ToggleGroup.Item>
	{/each}
</ToggleGroup.Root>
