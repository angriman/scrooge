<!--
@component
Interactive chart legend with standardized series filtering: single click (or Enter/Space) hides
or restores a series, double click (or Shift+Click / Shift+Enter / Shift+Space) isolates a series
or restores all when already isolated, and a "Show all" control resets any active filter.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import Swatch from '#lib/ui/Swatch.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { createLegendInteraction, hasHiddenSeries, isSeriesIsolated } from './seriesFilter.js';

	export interface SeriesLegendItem {
		key: string;
		label: string;
		color: string;
		value?: string;
		/** Muted aside after the value, such as a contribution (`+3.2 pp`). */
		note?: string;
		kind?: 'swatch' | 'line';
		swatchClass?: string;
	}

	interface Props {
		items: readonly SeriesLegendItem[];
		hidden: ReadonlySet<string>;
		onchange: (hidden: ReadonlySet<string>) => void;
		highlighted?: string | null;
		pinned?: boolean;
		onhover?: (key: string | null) => void;
		label?: string;
		class?: string;
	}

	let {
		items,
		hidden,
		onchange,
		highlighted = null,
		pinned = false,
		onhover,
		label,
		class: className
	}: Props = $props();

	const uid = $props.id();
	const hintId = `${uid}-hint`;
	const ariaLabel = $derived(label ?? t('chart.legendAria'));
	const keys = $derived(items.map((item) => item.key));
	const canFilter = $derived(items.length > 1);
	const hasHidden = $derived(hasHiddenSeries(keys, hidden));

	const interaction = createLegendInteraction({
		getKeys: () => keys,
		getHidden: () => hidden,
		onchange: (next) => onchange(next)
	});

	$effect.pre(() => {
		void keys;
		interaction.clear();
	});

	function tooltip(item: SeriesLegendItem, shown: boolean, isolated: boolean): string {
		if (!canFilter) return item.label;
		if (isolated) return t('chart.legendRestore', { name: item.label });
		if (shown) return t('chart.legendHide', { name: item.label });
		return t('chart.legendShow', { name: item.label });
	}
</script>

{#if items.length}
	{#if canFilter}
		<span id={hintId} class="sr-only">{t('chart.legendHint')}</span>
	{/if}
	<ul
		class={cn('flex flex-wrap items-center gap-x-1 gap-y-1', className)}
		aria-label={ariaLabel}
		aria-describedby={canFilter ? hintId : undefined}
	>
		{#each items as item (item.key)}
			{@const shown = !hidden.has(item.key)}
			{@const isolated = isSeriesIsolated(keys, hidden, item.key)}
			{@const isHighlighted = shown && highlighted === item.key}
			{@const isDimmed = shown && highlighted != null && highlighted !== item.key}
			<li>
				<button
					type="button"
					data-legend-key={item.key}
					data-highlighted={isHighlighted ? 'true' : undefined}
					data-pinned={isHighlighted && pinned ? 'true' : undefined}
					aria-pressed={shown}
					aria-keyshortcuts={canFilter ? 'Shift+Enter Shift+Space' : undefined}
					title={tooltip(item, shown, isolated)}
					onclick={(event) => interaction.onclick(item.key, event)}
					ondblclick={() => interaction.ondblclick(item.key)}
					onkeydown={(event) => interaction.onkeydown(item.key, event)}
					onpointerenter={onhover
						? () => {
								if (shown) onhover(item.key);
							}
						: undefined}
					onpointerleave={onhover ? () => onhover(null) : undefined}
					onfocus={onhover
						? () => {
								if (shown) onhover(item.key);
							}
						: undefined}
					onblur={onhover ? () => onhover(null) : undefined}
					class={cn(
						'flex min-h-11 items-center gap-2 rounded-control px-2 py-1 text-small transition-[opacity,background-color] duration-150 select-none hover:bg-sunken motion-reduce:transition-none sm:min-h-0 dark:hover:bg-raised',
						!shown && 'opacity-45',
						isDimmed && 'opacity-50',
						isHighlighted &&
							(pinned
								? 'bg-brand-soft ring-1 ring-brand/40 ring-inset'
								: 'bg-sunken ring-1 ring-line-strong ring-inset dark:bg-raised')
					)}
				>
					{#if item.kind === 'line'}
						<span
							class={cn(
								'inline-block h-0.5 w-3 shrink-0 rounded',
								shown ? item.swatchClass : 'bg-ink-muted'
							)}
							style:background-color={shown ? item.color : undefined}
							aria-hidden="true"
						></span>
					{:else}
						<Swatch
							color={shown ? item.color : 'transparent'}
							class={shown ? item.swatchClass : 'ring-1 ring-ink-muted ring-inset'}
						/>
					{/if}
					<span
						class={cn(
							'max-w-44 truncate',
							!shown
								? 'text-ink-muted line-through'
								: isHighlighted
									? 'font-medium text-ink'
									: 'text-ink-secondary'
						)}
					>
						{item.label}
					</span>
					{#if item.value !== undefined}
						<span class="text-ink tabular-nums">{item.value}</span>
					{/if}
					{#if item.note !== undefined}
						<span class="text-caption text-ink-muted tabular-nums">({item.note})</span>
					{/if}
				</button>
			</li>
		{/each}
		{#if hasHidden}
			<li>
				<button
					type="button"
					onclick={() => interaction.reset()}
					class="flex min-h-11 items-center rounded-control px-2 py-1 text-small text-brand hover:text-brand-hover sm:min-h-0"
				>
					{t('overview.showAll')}
				</button>
			</li>
		{/if}
	</ul>
{/if}
