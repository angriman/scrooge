<!--
@component
Shared SidePanel shell for a holding on both Overview and Investments: renders the instrument
logo/monogram in the header leading slot and its asset class + middot-separated metadata tokens
(option direction/expiry/multiplier, bill maturity, ticker/ISIN, multi-account count) in meta.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { assetColor, assetName } from '#lib/design/data.js';
	import type { HeldInstrument, Holding } from '#lib/types.js';
	import SidePanel from '#lib/ui/SidePanel.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import Logo from './Logo.svelte';
	import { holdingMetaTokens, holdingName } from './names.js';

	interface Props {
		open: boolean;
		holding: HeldInstrument | Holding | null;
		logos?: Record<string, string>;
		subject?: string | null;
		onclose: () => void;
		returnFocus?: () => HTMLElement | null | undefined;
		children: Snippet;
		class?: string;
	}

	let {
		open,
		holding,
		logos = {},
		subject = null,
		onclose,
		returnFocus,
		children,
		class: className
	}: Props = $props();

	const title = $derived(holding ? holdingName(holding) : '');
	const logoUrl = $derived(holding ? logos[holding.symbol] : undefined);
	const metaTokens = $derived(holding ? holdingMetaTokens(holding) : []);
</script>

<SidePanel {open} {title} {subject} {onclose} {returnFocus} class={className}>
	{#snippet leading()}
		{#if holding}
			<Logo src={logoUrl} symbol={holding.symbol} name={title} asset={holding.asset} size="md" />
		{/if}
	{/snippet}
	{#snippet meta()}
		{#if holding}
			<span class="flex flex-wrap items-center gap-x-1.5 gap-y-1">
				<span class="inline-flex items-center gap-1.5">
					<Swatch color={assetColor(holding.asset)} class="size-2 rounded-full" />
					<span class="text-ink-secondary">{assetName(holding.asset)}</span>
				</span>
				{#each metaTokens as token, i (`${i}:${token.kind}`)}
					<span aria-hidden="true">·</span>
					{#if token.kind === 'badge'}
						<span class="rounded-mark bg-sunken px-1.5 py-0.25 text-caption text-ink-secondary"
							>{token.text}</span
						>
					{:else if token.kind === 'secondary'}
						<span class="text-ink-secondary">{token.text}</span>
					{:else if token.kind === 'tabular'}
						<span class="tabular-nums">{token.text}</span>
					{:else}
						<span>{token.text}</span>
					{/if}
				{/each}
			</span>
		{/if}
	{/snippet}
	{@render children()}
</SidePanel>
