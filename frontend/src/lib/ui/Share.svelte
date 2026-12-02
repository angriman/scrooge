<!--
@component
A share of a whole as a bar on its track, with an optional aligned percentage readout beside it.
Negative shares (debt, short options) draw in the semantic loss role (`bg-loss` / `text-loss`)
using their magnitude so the track width never breaks.
-->
<script lang="ts">
	import type { Amount } from '#lib/types.js';
	import { cn } from './cn.js';
	import { computeShareMetrics, SHARE_LABEL_CLASS, SHARE_TRACK_CLASS } from './share.js';

	interface Props {
		/** In percent of the whole (`"42.33"`, `"-3.9"`); a bar as long as the longest is `scale`. */
		share: Amount | null;
		color: string;
		/** The percent the full track stands for: the largest share of the list, so that the
		 * bars are told apart. */
		scale?: number;
		/** Decimal places in the formatted percentage label when `showLabel` is true. */
		places?: number;
		/** Show the aligned tabular-numeral percentage readout beside the bar. */
		showLabel?: boolean;
		class?: string;
		/** Extra classes merged onto the track element (e.g. responsive visibility). */
		barClass?: string;
		/** Extra classes merged onto the percentage label when `showLabel` is true. */
		labelClass?: string;
	}

	let {
		share,
		color,
		scale = 100,
		places = 1,
		showLabel = false,
		class: className,
		barClass,
		labelClass
	}: Props = $props();

	const metrics = $derived(computeShareMetrics(share, scale, places));
</script>

{#snippet track(extra?: string)}
	<span class={cn(SHARE_TRACK_CLASS, extra)} aria-hidden="true">
		<span
			class={cn(
				'block h-full rounded-mark',
				metrics.width > 0 && 'min-w-0.5',
				metrics.negative && 'bg-loss'
			)}
			style:width="{metrics.width}%"
			style:background-color={metrics.negative ? undefined : color}
		></span>
	</span>
{/snippet}

{#if showLabel}
	<span class={cn('inline-flex items-center gap-2', className)}>
		{@render track(barClass)}
		{#if metrics.label !== null}
			<span
				class={cn(
					SHARE_LABEL_CLASS,
					metrics.negative ? 'text-loss' : 'text-ink-secondary',
					labelClass
				)}
			>
				{metrics.label}
			</span>
		{/if}
	</span>
{:else}
	{@render track(cn(barClass, className))}
{/if}
