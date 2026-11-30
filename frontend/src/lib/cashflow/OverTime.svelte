<!--
@component
Each period of the range as a column: what came in stacked above the line, by where it came
from, and what went out below it, by category; the savings rate of each period runs across as
a line. The legend is also a filter: a single click hides or restores a series and a double click
isolates it, rescaling the chart and updating the readout beneath.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import SeriesLegend, { type SeriesLegendItem } from '#lib/charts/SeriesLegend.svelte';
	import { pruneHidden } from '#lib/charts/seriesFilter.js';
	import { incomeGroupName } from '#lib/design/data.js';
	import { month as monthName } from '#lib/format/date.js';
	import { approximate, percent, short } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CashFlowPeriod } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { periodName } from './table.js';
	import { GROUPS, incomeColor, PAID_BACK, spendingPartName } from './names.js';
	import {
		incomeKey,
		overTimeDetail,
		overTimeKeys,
		overTimeScale,
		RATE_KEY,
		spendingKey
	} from './overTime.js';

	interface Props {
		periods: CashFlowPeriod[];
		/** The categories stacked below the line, and their colours. */
		colors: Map<string, string>;
		currency: string;
	}

	let { periods, colors, currency }: Props = $props();

	let width = $state(640);
	const HEIGHT = 240;
	const TOP = 12;
	const BOTTOM = 22; // room for the names of the periods
	const LEFT = 44; // room for the amounts
	const RIGHT = 36; // room for the rate
	const PLOT = HEIGHT - TOP - BOTTOM;

	const parts = $derived([...colors.keys()].filter((name) => name !== PAID_BACK));
	const legendKeys = $derived(overTimeKeys(GROUPS, parts));

	let hidden = $state<ReadonlySet<string>>(new Set());
	$effect.pre(() => {
		const current = untrack(() => hidden);
		const next = pruneHidden(legendKeys, current);
		if (next !== current) hidden = next;
	});

	const layout = $derived(
		overTimeScale(periods, GROUPS, parts, hidden, { top: TOP, bottom: BOTTOM, height: HEIGHT })
	);
	const step = $derived(Math.max(0, width - LEFT - RIGHT) / Math.max(1, periods.length));
	const bar = $derived(Math.max(3, Math.min(36, step * 0.6)));

	const columns = $derived(
		periods.map((period, index) => {
			const x = LEFT + step * index + (step - bar) / 2;
			let up = layout.zero;
			const above = layout.visibleGroups.map((group) => {
				const height = Math.max(0, approximate(period.earned_by[group] ?? '0')) * layout.scale;
				up -= height;
				return { name: group, y: up, height, fill: incomeColor(group) };
			});
			let down = layout.zero;
			const below = layout.visibleParts.map((name) => {
				const height = Math.max(0, approximate(period.spent_by[name] ?? '0')) * layout.scale;
				const y = down;
				down += height;
				return { name, y, height, fill: colors.get(name) ?? 'var(--data-other)' };
			});
			return { period, x, above, below };
		})
	);
	// The rate of each period, from no saving (the line) to all of it saved (the top).
	const rate = $derived(
		layout.showRate
			? periods.map((period, index) => {
					const value =
						period.rate === null ? null : Math.min(100, Math.max(0, approximate(period.rate)));
					return value === null
						? null
						: {
								x: LEFT + step * index + step / 2,
								y: layout.zero - ((layout.zero - TOP) * value) / 100
							};
				})
			: []
	);
	const path = $derived(
		rate
			.map((point, index) => (point ? `${rate[index - 1] ? 'L' : 'M'}${point.x},${point.y}` : ''))
			.join('')
	);
	const label = (name: string) =>
		/^\d{4}-\d{2}$/.test(name)
			? monthName(`${name}-01`).replace(/ \d{4}$/, '')
			: name.replace(/^\d{4}-/, '');
	// Names every few columns when they would crowd.
	const every = $derived(Math.ceil(42 / Math.max(1, step)));

	let shown = $state<number | null>(null);
	$effect.pre(() => {
		void periods;
		void colors;
		void currency;
		shown = null;
	});
	const activePeriod = $derived(periods[shown ?? periods.length - 1] ?? periods.at(-1));
	const detail = $derived(
		activePeriod ? overTimeDetail(activePeriod, GROUPS, parts, hidden) : null
	);

	const legendItems = $derived<SeriesLegendItem[]>([
		...GROUPS.map((group) => ({
			key: incomeKey(group),
			label: incomeGroupName(group),
			color: incomeColor(group)
		})),
		...parts.map((name) => ({
			key: spendingKey(name),
			label: spendingPartName(name),
			color: colors.get(name) ?? 'var(--data-other)',
			swatchClass: 'opacity-85'
		})),
		{
			key: RATE_KEY,
			label: t('cashflow.savingsRate'),
			color: 'var(--brand)',
			kind: 'line'
		}
	]);
</script>

<div bind:clientWidth={width}>
	<svg
		viewBox="0 0 {width} {HEIGHT}"
		class="block h-[240px] w-full"
		role="img"
		aria-label={t('cashflow.overTimeAria')}
	>
		{#if layout.showHighestTick}
			<text x={LEFT - 6} y={TOP + 4} text-anchor="end" class="fill-ink-muted text-caption"
				>{short(String(layout.highest))}</text
			>
		{/if}
		{#if layout.showLowestTick}
			<text x={LEFT - 6} y={HEIGHT - BOTTOM} text-anchor="end" class="fill-ink-muted text-caption"
				>−{short(String(layout.lowest))}</text
			>
		{/if}
		{#if layout.showRate}
			<text x={width - RIGHT + 6} y={TOP + 4} class="fill-brand text-caption">100%</text>
		{/if}
		{#each columns as column, index (column.period.name)}
			<g
				role="presentation"
				onpointerenter={() => (shown = index)}
				onpointerleave={() => (shown = null)}
				opacity={shown === null || shown === index ? 1 : 0.45}
			>
				<rect x={LEFT + step * index} y={TOP} width={step} height={PLOT} fill="transparent" />
				{#each column.above as piece (piece.name)}
					{#if piece.height > 0}<rect
							x={column.x}
							y={piece.y}
							width={bar}
							height={piece.height}
							fill={piece.fill}
						/>{/if}
				{/each}
				{#each column.below as piece (piece.name)}
					{#if piece.height > 0}<rect
							x={column.x}
							y={piece.y}
							width={bar}
							height={piece.height}
							fill={piece.fill}
							opacity="0.85"
						/>{/if}
				{/each}
				{#if index % every === 0 || index === columns.length - 1}
					<text
						x={column.x + bar / 2}
						y={HEIGHT - 6}
						text-anchor="middle"
						class="fill-ink-muted text-caption"
					>
						{label(column.period.name)}
					</text>
				{/if}
			</g>
		{/each}
		<line
			x1={LEFT}
			x2={width - RIGHT}
			y1={layout.zero}
			y2={layout.zero}
			class="stroke-line-strong"
		/>
		{#if layout.showRate}
			<path d={path} fill="none" class="stroke-brand" stroke-width="2" stroke-linejoin="round" />
			{#each rate as point, index (index)}
				{#if point}<circle
						cx={point.x}
						cy={point.y}
						r={shown === index ? 4 : 2.5}
						class="fill-brand"
					/>{/if}
			{/each}
		{/if}
	</svg>

	{#if detail}
		<p
			class="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-small text-ink-secondary"
			aria-live="polite"
		>
			<span class="font-medium text-ink">{periodName(detail.name)}</span>
			{#if detail.income !== null}
				<span
					>{t('cashflow.inShort')}
					<Amount value={detail.income} {currency} places={0} class="text-gain" /></span
				>
			{/if}
			{#if detail.spent !== null}
				<span
					>{t('cashflow.outShort')}
					<Amount value={detail.spent} {currency} places={0} class="text-ink" /></span
				>
			{/if}
			{#if detail.saved !== null}
				<span
					>{t('cashflow.savedShort')}
					<Amount value={detail.saved} {currency} places={0} class="text-ink" /></span
				>
			{/if}
			{#if detail.rate !== null}<span
					>{t('cashflow.rateShort')} <span class="text-brand">{percent(detail.rate, 0)}</span></span
				>{/if}
			{#if detail.rate_salary !== null}<span
					>{t('cashflow.onSalaryShort')}
					<span class="text-brand">{percent(detail.rate_salary, 0)}</span></span
				>{/if}
			{#if detail.rate_12 !== null}<span
					>{t('cashflow.twelveMonthRate')}
					<span class="text-brand">{percent(detail.rate_12, 0)}</span></span
				>{/if}
			{#if detail.rate_salary_12 !== null}<span
					>{t('cashflow.twelveMonthOnSalary')}
					<span class="text-brand">{percent(detail.rate_salary_12, 0)}</span></span
				>{/if}
		</p>
	{/if}

	<SeriesLegend
		items={legendItems}
		{hidden}
		onchange={(next) => (hidden = next)}
		label={t('chart.legendAria')}
		class="mt-3"
	/>
</div>
