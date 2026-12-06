<!--
@component
Interactive balance-over-time chart for one account inside the side panel: plots month-end
balances with hover/touch inspection, zero reference line when crossing zero, and clean
fallbacks for a single month-end.
-->
<script lang="ts">
	import { day, month } from '#lib/format/date.js';
	import { currencySymbol, money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Amount as AmountText, Day } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { balancePlot, nearestBalancePoint } from './accounts.js';

	interface Props {
		/** Oldest first. */
		months: { day: Day; balance: AmountText }[];
		currency: string;
	}

	let { months, currency }: Props = $props();

	const WIDTH = 440;
	const HEIGHT = 128;

	let svgWidth = $state(0);
	const chartWidth = $derived(Math.max(160, Math.round(svgWidth || WIDTH)));
	const plot = $derived(balancePlot(months, chartWidth, HEIGHT));
	let hovered = $state<number | null>(null);
	let svgEl = $state<SVGSVGElement | null>(null);

	const active = $derived(plot ? plot.points[hovered ?? plot.points.length - 1] : null);

	const extremes = $derived.by(() => {
		if (!plot) return null;
		let minPoint = plot.points[0];
		let maxPoint = plot.points[0];
		for (const point of plot.points) {
			if (point.value < minPoint.value) minPoint = point;
			if (point.value > maxPoint.value) maxPoint = point;
		}
		return { min: minPoint.balance, max: maxPoint.balance };
	});

	const ariaLabel = $derived.by(() => {
		if (!plot) return '';
		const first = plot.points[0];
		const last = plot.points[plot.points.length - 1];
		const unit = currencySymbol(currency);
		return t('accounts.balanceChartAria', {
			start: `${money(first.balance, 0)} ${unit}`,
			first: day(first.day),
			end: `${money(last.balance, 0)} ${unit}`,
			last: day(last.day)
		});
	});

	function inspect(event: PointerEvent) {
		if (!plot || !svgEl) return;
		const rect = svgEl.getBoundingClientRect();
		if (rect.width <= 0) return;
		const x = ((event.clientX - rect.left) / rect.width) * chartWidth;
		hovered = nearestBalancePoint(plot.points, x);
	}

	function handleKeydown(event: KeyboardEvent) {
		if (!plot || plot.points.length === 0) return;
		const last = plot.points.length - 1;
		const current = hovered ?? last;
		if (event.key === 'ArrowLeft') {
			event.preventDefault();
			hovered = Math.max(0, current - 1);
		} else if (event.key === 'ArrowRight') {
			event.preventDefault();
			hovered = Math.min(last, current + 1);
		} else if (event.key === 'Home') {
			event.preventDefault();
			hovered = 0;
		} else if (event.key === 'End') {
			event.preventDefault();
			hovered = last;
		} else if (event.key === 'Escape') {
			hovered = null;
		}
	}
</script>

{#if plot && active && extremes}
	<section class="mb-5 border-b border-line pb-4 last:mb-0 last:border-b-0 last:pb-0">
		<div class="mb-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
			<h3 class="text-small font-medium text-ink-secondary">{t('accounts.balanceOverTime')}</h3>
			<p class="text-small text-ink-secondary tabular-nums" aria-live="polite">
				<span class="text-ink-muted">{day(active.day)}</span>
				<span class="mx-1 text-ink-muted" aria-hidden="true">·</span>
				<Amount value={active.balance} {currency} places={0} class="font-medium text-ink" />
			</p>
		</div>

		<div class="flex items-start gap-2.5">
			<div
				class={cn(
					'flex h-32 shrink-0 flex-col py-1 text-right text-caption leading-none text-ink-muted tabular-nums',
					extremes.min === extremes.max ? 'justify-center' : 'justify-between'
				)}
				aria-hidden="true"
			>
				<span class="whitespace-nowrap">{money(extremes.max, 0)} {currencySymbol(currency)}</span>
				{#if extremes.min !== extremes.max}
					<span class="whitespace-nowrap">{money(extremes.min, 0)} {currencySymbol(currency)}</span>
				{/if}
			</div>
			<div class="min-w-0 flex-1">
				<div bind:clientWidth={svgWidth}>
					<svg
						bind:this={svgEl}
						viewBox="0 0 {chartWidth} {HEIGHT}"
						class="block h-32 w-full touch-pan-y rounded-control select-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
						role="slider"
						tabindex="0"
						aria-label={ariaLabel}
						aria-valuemin={0}
						aria-valuemax={Math.max(0, plot.points.length - 1)}
						aria-valuenow={hovered ?? Math.max(0, plot.points.length - 1)}
						aria-valuetext={`${day(active.day)}: ${money(active.balance, 0)} ${currencySymbol(currency)}`}
						onpointermove={inspect}
						onpointerdown={inspect}
						onpointerleave={() => (hovered = null)}
						onkeydown={handleKeydown}
						onblur={() => (hovered = null)}
					>
						<line
							x1={plot.pad.left}
							x2={chartWidth - plot.pad.right}
							y1={plot.pad.top}
							y2={plot.pad.top}
							class="stroke-line/60"
							stroke-width="1"
						/>
						<line
							x1={plot.pad.left}
							x2={chartWidth - plot.pad.right}
							y1={HEIGHT - plot.pad.bottom}
							y2={HEIGHT - plot.pad.bottom}
							class="stroke-line/60"
							stroke-width="1"
						/>
						{#if plot.zeroY !== null}
							<line
								x1={plot.pad.left}
								x2={chartWidth - plot.pad.right}
								y1={plot.zeroY}
								y2={plot.zeroY}
								class="stroke-line-strong"
								stroke-width="1"
								stroke-dasharray="3 3"
							/>
						{/if}
						<path d={plot.area} fill="var(--brand)" fill-opacity="0.1" />
						<polyline
							points={plot.line}
							fill="none"
							stroke="var(--brand)"
							stroke-width="2"
							stroke-linejoin="round"
							stroke-linecap="round"
						/>
						{#if hovered !== null}
							<line
								x1={active.x}
								x2={active.x}
								y1={plot.pad.top}
								y2={HEIGHT - plot.pad.bottom}
								class="stroke-line-strong"
								stroke-width="1"
								stroke-dasharray="2 2"
							/>
						{/if}
						<circle
							cx={active.x}
							cy={active.y}
							r="3.5"
							fill="var(--brand)"
							stroke="var(--surface-panel)"
							stroke-width="1.5"
						/>
					</svg>
				</div>
				<div class="mt-1 flex items-center justify-between text-caption text-ink-muted">
					<span>{month(months[0].day)}</span>
					<span>{month(months[months.length - 1].day)}</span>
				</div>
			</div>
		</div>
	</section>
{:else if months.length === 1}
	<section class="mb-5 border-b border-line pb-4 last:mb-0 last:border-b-0 last:pb-0">
		<h3 class="mb-1 text-small font-medium text-ink-secondary">{t('accounts.balanceOverTime')}</h3>
		<p class="text-small text-ink-muted">
			{t('accounts.balanceSingleMonth', { date: day(months[0].day) })}
		</p>
	</section>
{/if}
