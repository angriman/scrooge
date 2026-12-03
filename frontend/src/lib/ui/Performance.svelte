<!--
@component
How much a headline figure moved, as the second thing a reader looks at after the figure
itself: the amount large, in the colour of its direction with an arrow that says it again, and
the percent beside it. What span it is over is the caller's to say, above it.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import ArrowDownRight from '@lucide/svelte/icons/arrow-down-right';
	import ArrowUpRight from '@lucide/svelte/icons/arrow-up-right';
	import { money, signed, signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Amount } from '#lib/types.js';
	import { cn } from './cn.js';

	interface Props {
		amount: Amount | null;
		percent: Amount | null;
		/** Visual density: `default` for standalone headlines, `compact` when seated directly under a hero figure. */
		size?: 'default' | 'compact';
		/** Optional timeframe phrasing shown directly after the delta (e.g. `this year`, `past 6 months`). */
		suffix?: string;
		/** Fallback copy shown when `amount` is null (defaults to `common.notKnownShorterHistory`). */
		emptyText?: string;
		/** Optional inline content rendered after the suffix (e.g. an info popover or muted badge). */
		extra?: Snippet;
		class?: string;
	}

	let {
		amount,
		percent,
		size = 'default',
		suffix,
		emptyText,
		extra,
		class: className
	}: Props = $props();

	const written = $derived(amount === null ? null : signed(amount, 0));
	// Which way, as the whole francs written say it: a few cents either way is no change.
	const way = $derived(
		amount === null || money(amount, 0) === '0' ? 'flat' : written!.startsWith('+') ? 'up' : 'down'
	);
	const percentWritten = $derived(percent === null ? null : signedPercent(percent));
	const percentWay = $derived(
		percentWritten === null || percentWritten === '+0.0%'
			? 'flat'
			: percentWritten.startsWith('+')
				? 'up'
				: 'down'
	);
	const compact = $derived(size === 'compact');
</script>

{#if written === null}
	<div
		class={cn(
			compact
				? 'flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5 text-small text-ink-muted'
				: 'text-title text-ink-muted',
			className
		)}
	>
		<span>{emptyText ?? t('common.notKnownShorterHistory')}</span>{#if compact && suffix}
			<span>· {suffix}</span>
		{/if}
		{@render extra?.()}
	</div>
{:else}
	<div
		class={cn('flex flex-wrap items-baseline gap-y-1', compact ? 'gap-x-2' : 'gap-x-3', className)}
	>
		<span
			class={cn(
				'inline-flex items-baseline font-medium tracking-tight tabular-nums',
				compact ? 'gap-0.5 text-body' : 'gap-1 text-figure',
				way === 'up' && 'text-gain',
				way === 'down' && 'text-loss',
				way === 'flat' && 'text-ink-secondary'
			)}
		>
			{#if way === 'up'}<ArrowUpRight
					class={cn(compact ? 'size-4' : 'size-6', 'self-center')}
					aria-hidden="true"
				/>{:else if way === 'down'}<ArrowDownRight
					class={cn(compact ? 'size-4' : 'size-6', 'self-center')}
					aria-hidden="true"
				/>{/if}
			{written}
		</span>
		{#if percentWritten !== null}
			<span
				class={cn(
					'rounded-control font-medium tabular-nums',
					compact ? 'px-1.5 py-0.5 text-small' : 'px-2 py-0.5 text-body',
					percentWay === 'up' && 'bg-gain-soft text-gain',
					percentWay === 'down' && 'bg-loss-soft text-loss',
					percentWay === 'flat' && 'bg-sunken text-ink-secondary dark:bg-raised'
				)}
			>
				{percentWritten}
			</span>
		{/if}
		{#if suffix}
			<span class="text-small text-ink-muted">{suffix}</span>
		{/if}
		{@render extra?.()}
	</div>
{/if}
