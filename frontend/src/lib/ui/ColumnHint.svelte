<!--
@component
Clickable column-header label that opens a compact popover explaining what the column shows.
Replaces non-clickable hover-only `cursor-help` tooltips so mouse, keyboard, and touch users all
get immediate access to the explanation.
-->
<script lang="ts">
	import { Popover } from 'bits-ui';
	import { cn } from './cn.js';

	interface Props {
		label: string;
		hint: string;
		/** Optional concrete figure summary shown prominently above `hint` inside the popover. */
		summary?: string;
		/** Optional accessible name for the trigger button (defaults to `label`). */
		infoLabel?: string;
		align?: 'start' | 'center' | 'end';
		class?: string;
	}

	let { label, hint, summary, infoLabel, align = 'end', class: className }: Props = $props();
</script>

<Popover.Root>
	<Popover.Trigger
		type="button"
		aria-label={infoLabel ?? label}
		class={cn(
			'-my-3.5 inline-flex min-h-11 min-w-11 cursor-pointer items-center rounded-mark py-3.5 transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:min-h-0 sm:min-w-0 sm:py-0',
			align === 'start' ? 'justify-start' : align === 'center' ? 'justify-center' : 'justify-end',
			className
		)}
	>
		<span class="underline decoration-line-strong decoration-dotted underline-offset-4">
			{label}
		</span>
	</Popover.Trigger>
	<Popover.Portal>
		<Popover.Content
			sideOffset={6}
			{align}
			class="z-50 max-w-72 rounded-panel border border-line bg-raised p-3 text-left text-caption leading-relaxed font-normal text-ink-secondary shadow-float"
		>
			{#if summary}
				<p class="font-medium text-ink tabular-nums">{summary}</p>
				<p class="mt-1">{hint}</p>
			{:else}
				{hint}
			{/if}
		</Popover.Content>
	</Popover.Portal>
</Popover.Root>
