<!--
@component
Unified list container for Settings sections: subtle hairline-divided rows that sit cleanly inside
a bordered `<Panel>` without inverting card elevation.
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
		variant === 'card' && 'rounded-panel border border-line bg-sunken/35 px-3',
		className
	)}
>
	{@render children()}
</svelte:element>
