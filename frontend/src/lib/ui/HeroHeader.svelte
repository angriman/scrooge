<!--
@component
Shared hero and section summary header: title alongside optional right-aligned metadata or top-bar
controls, headline amount, and compact gain/% delta underneath. Keeps Home Net Worth, Investments
Portfolio, and Investments Securities visually aligned without shifting height on interaction.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { Amount as AmountValue } from '#lib/types.js';
	import Amount from './Amount.svelte';
	import Performance from './Performance.svelte';
	import { cn } from './cn.js';

	interface Props {
		id: string;
		title: string;
		headingTag?: 'h1' | 'h2';
		/** Visual weight of the headline figure: `hero` (40px) for page leads, `section` (28px) for secondary cards. */
		prominence?: 'hero' | 'section';
		value: AmountValue | null;
		currency: string;
		/** Decimals shown on the headline figure (default 2; PerformanceHero uses 0). */
		places?: number;
		/** Whether the headline figure updates dynamically on chart hover (`aria-live="polite"`). */
		live?: boolean;
		/** Dim the figure and delta while new data is loading (keeps top controls crisp). */
		busy?: boolean;
		amount: AmountValue | null;
		percent: AmountValue | null;
		suffix?: string;
		/** Fallback copy shown when `amount` is null (defaults to `common.notKnownShorterHistory`). */
		emptyText?: string;
		/** Inline content rendered after the delta suffix (e.g. an info popover or muted badge). */
		deltaExtra?: Snippet;
		/** Compact right-aligned metadata text (e.g. valuation date or holdings count). */
		asideText?: string;
		/** Tooltip text for `asideText` (defaults to `asideText`). */
		asideTitle?: string;
		/** Compact inline controls rendered right beside `asideText` (e.g. freshness info & refresh). */
		asideExtra?: Snippet;
		/** Interactive control bar placed in the top row beside the title (wraps cleanly below `lg`). */
		controls?: Snippet;
		/** Reserve a fixed `sm:h-[7.75rem]` desktop height when using the compact metadata layout. */
		fixedHeight?: boolean;
		class?: string;
	}

	let {
		id,
		title,
		headingTag = 'h1',
		prominence = 'hero',
		value,
		currency,
		places = 2,
		live = false,
		busy = false,
		amount,
		percent,
		suffix,
		emptyText,
		deltaExtra,
		asideText,
		asideTitle,
		asideExtra,
		controls,
		fixedHeight = false,
		class: className
	}: Props = $props();
</script>

{#snippet headline(figureClass: string, deltaClass: string)}
	<p
		class={cn(
			'truncate font-medium tracking-tight text-ink tabular-nums',
			prominence === 'hero' ? 'text-hero' : 'text-figure',
			figureClass
		)}
		aria-live={live ? 'polite' : undefined}
	>
		{#if value !== null}
			<Amount {value} {currency} {places} />
		{:else}
			–
		{/if}
	</p>
	<Performance
		{amount}
		{percent}
		size="compact"
		{suffix}
		{emptyText}
		extra={deltaExtra}
		class={cn('mt-1.5 min-h-6', deltaClass)}
	/>
{/snippet}

{#if controls}
	<div class={className} data-hero-header>
		<header class="flex flex-wrap items-center justify-between gap-2 lg:h-9 lg:flex-nowrap">
			<svelte:element this={headingTag} {id} class="min-w-0 truncate text-small text-ink-secondary">
				{title}
			</svelte:element>
			<div class="flex flex-wrap items-center justify-end gap-2 lg:shrink-0 lg:flex-nowrap">
				{@render controls()}
			</div>
		</header>
		<div
			aria-busy={busy || undefined}
			class={cn('mt-3 transition-opacity motion-reduce:transition-none', busy && 'opacity-60')}
		>
			{@render headline('', '')}
		</div>
	</div>
{:else}
	<div
		class={cn(
			"grid grid-cols-1 content-start gap-x-6 [grid-template-areas:'title'_'figure'_'moved'_'when'] sm:grid-cols-[minmax(0,1fr)_auto] sm:items-baseline sm:[grid-template-areas:'title_when'_'figure_figure'_'moved_moved']",
			fixedHeight && 'sm:h-[7.75rem]',
			className
		)}
		data-hero-header
	>
		<svelte:element
			this={headingTag}
			{id}
			class="truncate text-small text-ink-secondary [grid-area:title]"
		>
			{title}
		</svelte:element>
		{@render headline('mt-1 [grid-area:figure]', '[grid-area:moved]')}
		{#if asideText || asideExtra}
			<div
				class="mt-1 flex flex-wrap items-center gap-x-1 gap-y-0.5 text-small text-ink-muted [grid-area:when] sm:mt-0 sm:flex-nowrap sm:justify-end"
			>
				{#if asideText}
					<p class="min-w-0 sm:truncate sm:text-right" title={asideTitle ?? asideText}>
						{asideText}
					</p>
				{/if}
				{#if asideExtra}
					<div class="inline-flex shrink-0 items-center gap-0.5">
						{@render asideExtra()}
					</div>
				{/if}
			</div>
		{/if}
	</div>
{/if}
