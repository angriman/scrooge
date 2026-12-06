<!--
@component
Instrument mark: renders a stored logo clipped cleanly to a rounded square with a subtle hairline
border, or falls back to an asset-tinted monogram badge when no logo URL is provided.
-->
<script lang="ts">
	import { cn } from '#lib/ui/cn.js';
	import LogoBadge from './LogoBadge.svelte';

	interface Props {
		src?: string | null;
		symbol?: string;
		name?: string;
		asset?: string;
		size?: 'sm' | 'md';
		class?: string;
	}

	let {
		src = null,
		symbol = '',
		name = '',
		asset = '',
		size = 'sm',
		class: extra
	}: Props = $props();

	const px = $derived(size === 'md' ? 32 : 28);
</script>

{#if src}
	<img
		{src}
		alt=""
		width={px}
		height={px}
		loading="lazy"
		class={cn(
			'shrink-0 overflow-hidden rounded-control border border-line bg-raised object-contain',
			size === 'md' ? 'size-8' : 'size-7',
			extra
		)}
	/>
{:else if symbol}
	<LogoBadge {symbol} {name} {asset} {size} />
{/if}
