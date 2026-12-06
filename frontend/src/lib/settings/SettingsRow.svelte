<!--
@component
Standardized Settings list row with optional leading indicator, main content, trailing action
buttons, and an optional footer slot.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { cn } from '#lib/ui/cn.js';

	interface Props {
		leading?: Snippet;
		/** Vertical alignment between `leading` and main content (default `'baseline'`). */
		align?: 'baseline' | 'center';
		/** Stack `actions` onto its own full-width row below `sm` (mobile), keeping desktop inline. */
		stackActions?: boolean;
		children: Snippet;
		actions?: Snippet;
		footer?: Snippet;
		class?: string;
	}

	let {
		leading,
		align = 'baseline',
		stackActions = false,
		children,
		actions,
		footer,
		class: className
	}: Props = $props();
</script>

<li class={cn('group py-2.5', className)}>
	<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 sm:flex-nowrap">
		<div
			class={cn(
				'flex min-w-0 flex-1 gap-3',
				align === 'center' ? 'items-center' : 'items-baseline'
			)}
		>
			{#if leading}
				<div class="shrink-0">{@render leading()}</div>
			{/if}
			<div class="min-w-0 flex-1">{@render children()}</div>
		</div>
		{#if actions}
			<div
				class={cn(
					'flex max-w-full min-w-0 flex-wrap items-center gap-1',
					stackActions ? 'basis-full sm:ml-auto sm:basis-auto' : 'ml-auto'
				)}
			>
				{@render actions()}
			</div>
		{/if}
	</div>
	{#if footer}
		{@render footer()}
	{/if}
</li>
