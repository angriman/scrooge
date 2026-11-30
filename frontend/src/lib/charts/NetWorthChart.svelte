<!--
@component
Net worth day by day, its parts stacked: what is owned above zero, what is owed below it, and
net worth itself as the line over them. It draws no tooltip of its own:
the day under the pointer is handed out (`hovered`), and the page writes its figures where the
reader is already looking, in the headline and the legend.
-->
<script lang="ts">
	import { AreaChart, Rule, Spline, type ChartState } from 'layerchart';
	import { approximate, shortTick } from '#lib/format/number.js';
	import { addDays, dayOf, monthTickOf, toDate } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Series } from '#lib/types.js';

	/** One day of the chart: its index in the series, and when it is. */
	export interface Day {
		index: number;
		day: string;
		date: Date;
	}

	export interface Overlay {
		key: string;
		label: string;
		color: string;
		values: readonly string[];
	}

	interface Props {
		series: Series;
		/** The colour of each part, by name; a series without parts is drawn in `color`. */
		colors: ReadonlyMap<string, string>;
		nameOf?: (name: string) => string;
		color?: string;
		/** How many days before the last are shown; all of them when null. Ignored when `window` is set. */
		back?: number | null;
		/** Optional explicit `[start, end]` inclusive index window to plot (e.g. a calendar year). */
		window?: { start: number; end: number } | null;
		/** Parts left out: the others are drawn, and the line is what they add up to. */
		hidden?: ReadonlySet<string>;
		overlays?: readonly Overlay[];
		/** The day under the pointer, null when there is none. */
		hovered?: Day | null;
		/** Screen-reader name for the chart figure. */
		label?: string;
		zeroLine?: boolean;
		signedTicks?: boolean;
		class?: string;
	}

	let {
		series,
		colors,
		nameOf = (name: string) => name,
		color = 'var(--brand)',
		back = null,
		window = null,
		hidden = new Set(),
		overlays = [],
		hovered = $bindable(null),
		label = t('chart.netWorth'),
		zeroLine = false,
		signedTicks = false,
		class: className
	}: Props = $props();

	// Each value read once, as a float to draw: the figures written stay those of the API.
	const total = $derived(series.total.map(approximate));
	const parts = $derived(
		series.parts
			.filter((part) => !hidden.has(part.name))
			.map((part) => ({ name: part.name, values: part.values.map(approximate) }))
	);
	// The line over the parts: net worth, or what the parts shown add up to.
	const line = $derived(
		hidden.size
			? total.map((_, index) => parts.reduce((added, part) => added + part.values[index], 0))
			: total
	);

	const firstIndex = $derived(
		window ? Math.max(0, window.start) : back === null ? 0 : Math.max(0, total.length - 1 - back)
	);
	const lastIndex = $derived(window ? Math.min(total.length - 1, window.end) : total.length - 1);

	const days = $derived.by((): Day[] => {
		if (!series.first || lastIndex < firstIndex) return [];
		return total.slice(firstIndex, lastIndex + 1).map((_, offset) => {
			const index = firstIndex + offset;
			const day = addDays(series.first!, index);
			return { index, day, date: toDate(day) };
		});
	});

	const drawn = $derived(
		parts.length
			? parts.map((part) => ({
					key: part.name,
					label: nameOf(part.name),
					value: (row: Day) => part.values[row.index],
					color: colors.get(part.name) ?? 'var(--data-other)'
				}))
			: series.parts.length
				? []
				: [
						{
							key: 'total',
							label: t('chart.netWorth'),
							value: (row: Day) => total[row.index],
							color
						}
					]
	);

	// A change of range moves the chart to its new days instead of redrawing it, unless the
	// reader asked for less motion.
	const motion = matchMedia('(prefers-reduced-motion: reduce)').matches
		? ('none' as const)
		: { type: 'tween' as const, duration: 320 };

	// LayerChart's state: what is under the pointer.
	let context = $state<ChartState<Day>>();
	$effect(() => {
		hovered = context?.tooltip.data ?? null;
	});

	const overlayLines = $derived(
		overlays.map((overlay) => ({ ...overlay, numbers: overlay.values.map(approximate) }))
	);

	const yDomain = $derived.by((): [number, number] | undefined => {
		if (!series.first || !total.length || lastIndex < firstIndex) return undefined;
		const first = firstIndex;
		const stop = lastIndex + 1;
		if (!overlayLines.length) {
			const visible = parts.length
				? [...line.slice(first, stop), ...parts.flatMap((part) => part.values.slice(first, stop))]
				: total.slice(first, stop);
			return visible.length && visible.every((val) => Math.abs(val) < 1e-6) ? [-1, 1] : undefined;
		}
		let low = zeroLine ? 0 : Infinity;
		let high = zeroLine ? 0 : -Infinity;
		for (let idx = first; idx < stop; ++idx) {
			if (parts.length) {
				let pos = 0;
				let neg = 0;
				for (const part of parts) {
					const val = part.values[idx] ?? 0;
					if (val >= 0) pos += val;
					else neg += val;
				}
				low = Math.min(low, neg, line[idx] ?? 0);
				high = Math.max(high, pos, line[idx] ?? 0);
			} else {
				const val = total[idx] ?? 0;
				low = Math.min(low, val);
				high = Math.max(high, val);
			}
			for (const overlay of overlayLines) {
				const val = overlay.numbers[idx];
				if (val !== undefined) {
					low = Math.min(low, val);
					high = Math.max(high, val);
				}
			}
		}
		if (!Number.isFinite(low) || !Number.isFinite(high)) return undefined;
		if (Math.abs(high - low) < 1e-6 && Math.abs(high) < 1e-6) return [-1, 1];
		const pad = (high - low) * 0.05 || Math.abs(high) * 0.05 || 1;
		return [zeroLine || low < 0 ? low - pad : Math.max(0, low - pad), high + pad];
	});

	const formatY = (value: number) => {
		if (Math.abs(value) < 1e-6) return '0';
		const text = shortTick(String(value));
		return signedTicks && value > 0 ? `+${text}` : text;
	};
</script>

<div class={className}>
	<AreaChart
		bind:context
		data={days}
		x="date"
		series={drawn}
		seriesLayout="stackDiverging"
		{yDomain}
		padding={{ left: 28, right: 60, bottom: 24, top: 8 }}
		{motion}
		grid={{ x: false, y: true }}
		rule={false}
		props={{
			svg: { 'aria-label': label },
			area: { fillOpacity: 1, line: { strokeWidth: 1.25, class: 'stroke-panel' } },
			// A few months or less: its ticks are days, which a month's name would repeat.
			xAxis: {
				format: days.length <= 100 ? dayOf : monthTickOf,
				tickLength: 0,
				ticks: 6,
				// With no tick marks (`tickLength: 0`), keep 12px labels clear of the plot edge.
				tickLabelProps: { dy: 6 }
			},
			yAxis: {
				placement: 'right',
				format: formatY,
				tickLength: 0,
				// Right-aligned along one edge inside the fixed right padding, flush with the
				// card's `px-5` margin (`60 - 48 = 12px` plus the chart's `px-2` = `20px`).
				tickLabelProps: { textAnchor: 'end', dx: 48 }
			},
			grid: { class: '[&_line]:stroke-chart-grid' },
			highlight: {
				points: { r: 3, class: 'stroke-panel stroke-2' },
				lines: { class: 'stroke-ink-muted' }
			}
		}}
	>
		{#snippet aboveMarks()}
			{#if zeroLine}
				<Rule y={0} class="stroke-line-strong [stroke-dasharray:3_3]" />
			{/if}
			{#if parts.length}
				<Spline y={(row: Day) => line[row.index]} class="fill-none stroke-ink stroke-[1.5]" />
			{/if}
			{#each overlayLines as overlay (overlay.key)}
				<Spline
					y={(row: Day) => overlay.numbers[row.index]}
					stroke={overlay.color}
					class="fill-none stroke-[1.75] [stroke-dasharray:6_3]"
				/>
			{/each}
		{/snippet}
		{#snippet tooltip()}{/snippet}
	</AreaChart>
</div>
