<!--
@component
Diverging horizontal bar chart for Allocation -> Cash whenever any currency balance is negative.
Positive currencies extend right from the zero axis in their assigned palette slot; negative
currencies extend left in the semantic loss role. Hovering, clicking, or focusing a bar syncs
directly with the Allocation table below inside the same fixed `h-48` footprint as the donut.
-->
<script lang="ts">
	import { approximate, percent, sum } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashPart } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cashDivergingRowLabel, computeDivergingLayout } from './cashDiverging.js';

	interface Props {
		parts: readonly CashPart[];
		currency: string;
		colorOf: (part: CashPart) => string;
		hovered: string | null;
		onhover: (name: string | null) => void;
		ariaLabel: string;
	}

	let { parts, currency, colorOf, hovered, onhover, ariaLabel }: Props = $props();

	let width = $state(360);

	const netTotal = $derived(sum(parts.map((part) => part.value)));
	const pointed = $derived(
		hovered === null ? null : (parts.find((part) => part.name === hovered) ?? null)
	);
	const layout = $derived(computeDivergingLayout(parts, width, colorOf));

	function handleKeydown(event: KeyboardEvent, name: string) {
		if (event.key === 'Escape') {
			onhover(null);
			return;
		}
		if (event.key === 'Enter' || event.key === ' ') {
			event.preventDefault();
			onhover(hovered === name ? null : name);
		}
	}
</script>

<div class="flex h-48 shrink-0 flex-col">
	<div class="flex h-9 shrink-0 items-center justify-between gap-2 pb-1">
		{#if pointed}
			<span class="flex min-w-0 items-center gap-1.5">
				<Swatch color={colorOf(pointed)} />
				<span class="truncate text-small font-medium text-ink">{pointed.name}</span>
				{#if pointed.share !== null}
					<span
						class="text-caption tabular-nums {approximate(pointed.value) < 0
							? 'text-loss'
							: 'text-ink-secondary'}"
					>
						{percent(pointed.share)}
					</span>
				{/if}
			</span>
			<span class="flex shrink-0 items-baseline gap-2">
				<Amount
					value={pointed.native}
					currency={pointed.name}
					places={0}
					class="text-body font-medium text-ink"
				/>
				{#if pointed.name !== currency}
					<Amount value={pointed.value} {currency} places={0} class="text-caption text-ink-muted" />
				{/if}
			</span>
		{:else}
			<span class="text-caption text-ink-secondary">{t('overview.netCash')}</span>
			<Amount value={netTotal} {currency} places={0} class="text-body font-medium text-ink" />
		{/if}
	</div>

	<div
		class="flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain"
		bind:clientWidth={width}
	>
		<svg
			width={layout.width}
			height={layout.height}
			class="my-auto block w-full shrink-0 overflow-visible"
			role="img"
			aria-label={ariaLabel}
		>
			<line
				x1={layout.zeroX}
				x2={layout.zeroX}
				y1={2}
				y2={layout.height - 2}
				class="stroke-chart-axis"
				stroke-width="1"
			/>
			{#each layout.bars as bar (bar.name)}
				{@const active = pointed?.name === bar.name}
				{@const dimmed = pointed !== null && !active}
				<g
					role="button"
					tabindex="0"
					data-cash-bar={bar.name}
					aria-label={cashDivergingRowLabel(bar.part, currency)}
					aria-pressed={active}
					opacity={dimmed ? 0.35 : 1}
					class="cursor-pointer transition-opacity duration-150 focus:outline-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus motion-reduce:transition-none"
					onpointerenter={(event) => {
						if (event.pointerType !== 'touch') onhover(bar.name);
					}}
					onpointerleave={(event) => {
						if (event.pointerType !== 'touch' && hovered === bar.name) onhover(null);
					}}
					onfocus={() => onhover(bar.name)}
					onblur={() => {
						if (hovered === bar.name) onhover(null);
					}}
					onclick={() => onhover(hovered === bar.name ? null : bar.name)}
					onkeydown={(event) => handleKeydown(event, bar.name)}
				>
					<rect
						x="0"
						y={bar.rowY}
						width={layout.width}
						height={layout.rowHeight}
						rx="4"
						class={active ? 'fill-sunken dark:fill-raised' : 'fill-transparent'}
					/>
					<text
						x="4"
						y={bar.textY}
						dominant-baseline="central"
						class="fill-ink-secondary text-caption font-medium"
					>
						{bar.name}
					</text>
					<rect
						x={bar.barX}
						y={bar.barY}
						width={bar.barWidth}
						height={bar.barHeight}
						rx="3"
						fill={bar.color}
					/>
					<text
						x={bar.labelX}
						y={bar.textY}
						text-anchor={bar.labelAnchor}
						dominant-baseline="central"
						class="{bar.negative ? 'fill-loss' : 'fill-ink-secondary'} text-caption tabular-nums"
					>
						{bar.label}
					</text>
				</g>
			{/each}
		</svg>
	</div>
</div>
