<!--
@component
Unified list container for Settings sections: bordered `bg-page` card for top-level lists, or
plain divided rows for nested sub-lists.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { cn } from '#lib/ui/cn.js';

	interface Props {
		as?: 'ul' | 'ol';
		variant?: 'card' | 'plain';
		children: Snippet;
		class?: string;
	}

	let { as = 'ul', variant = 'card', children, class: className }: Props = $props();
</script>

<svelte:element
	this={as}
	class={cn(
		'divide-y divide-line',
		variant === 'card' && 'rounded-panel border border-line bg-page px-3',
		className
	)}
>
	{@render children()}
</svelte:element>
