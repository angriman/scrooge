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
		align?: 'start' | 'center' | 'end';
		class?: string;
	}

	let { label, hint, align = 'end', class: className }: Props = $props();
</script>

<Popover.Root>
	<Popover.Trigger
		type="button"
		aria-label={`${label}: ${hint}`}
		class={cn(
			'cursor-pointer rounded-mark underline decoration-line-strong decoration-dotted underline-offset-4 transition-colors hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus',
			className
		)}
	>
		{label}
	</Popover.Trigger>
	<Popover.Portal>
		<Popover.Content
			sideOffset={6}
			{align}
			class="z-50 max-w-72 rounded-panel border border-line bg-raised p-3 text-left text-caption leading-relaxed font-normal text-ink-secondary shadow-float"
		>
			{hint}
		</Popover.Content>
	</Popover.Portal>
</Popover.Root>
