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
		children: Snippet;
		actions?: Snippet;
		footer?: Snippet;
		class?: string;
	}

	let { leading, children, actions, footer, class: className }: Props = $props();
</script>

<li class={cn('group py-2.5', className)}>
	<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 sm:flex-nowrap">
		<div class="flex min-w-0 flex-1 items-baseline gap-3">
			{#if leading}
				<div class="shrink-0">{@render leading()}</div>
			{/if}
			<div class="min-w-0 flex-1">{@render children()}</div>
		</div>
		{#if actions}
			<div class="ml-auto flex shrink-0 flex-wrap items-center gap-1">
				{@render actions()}
			</div>
		{/if}
	</div>
	{#if footer}
		{@render footer()}
	{/if}
</li>
