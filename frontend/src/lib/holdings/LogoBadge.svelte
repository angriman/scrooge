<!--
@component
Deterministic asset-tinted monogram badge shown when an instrument has no stored logo.
-->
<script lang="ts">
	import { assetColor } from '#lib/design/data.js';
	import { cn } from '#lib/ui/cn.js';
	import { logoMonogram } from './logos.js';

	interface Props {
		symbol: string;
		name?: string;
		asset: string;
		size?: 'sm' | 'md';
	}

	let { symbol, name = '', asset, size = 'sm' }: Props = $props();

	const color = $derived(assetColor(asset));
	const monogram = $derived(logoMonogram(symbol, name));
</script>

<span
	aria-hidden="true"
	class={cn(
		'inline-flex shrink-0 items-center justify-center rounded-control text-caption font-semibold tracking-tight select-none',
		size === 'md' ? 'size-8' : 'size-7'
	)}
	style:background={`color-mix(in srgb, ${color} 15%, var(--surface-panel))`}
	style:border={`1px solid color-mix(in srgb, ${color} 28%, transparent)`}
	style:color
>
	{monogram}
</span>
