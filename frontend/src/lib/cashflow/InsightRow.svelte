<!--
@component
Shared 7-column `INSIGHT_GRID` button row for Cash Flow `Income` sources and `Spending` categories:
name + count (with optional category swatch or group indentation), proportional bar, total + mobile
chevron, per-month amount, vs usual %, YoY %, desktop chevron, and stacked mobile insight line.
-->
<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import { signedPercent } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Amount } from '#lib/types.js';
	import AmountView from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { against, barWidth, changeTone, INSIGHT_GRID } from './bars.js';

	interface Props {
		label: string;
		count: number;
		total: Amount;
		monthly: Amount;
		usual: Amount | null;
		yearBefore: Amount | null;
		largest: number;
		color: string;
		favorable: 'up' | 'down';
		active: boolean;
		swatch?: boolean;
		tintNegative?: boolean;
		onselect: (trigger: HTMLElement) => void;
	}

	let {
		label,
		count,
		total,
		monthly,
		usual,
		yearBefore,
		largest,
		color,
		favorable,
		active,
		swatch = false,
		tintNegative = false,
		onselect
	}: Props = $props();

	const vsUsual = $derived(against(monthly, usual));
	const vsBefore = $derived(against(total, yearBefore));
	const width = $derived(barWidth(total, largest));
	const totalTone = $derived(tintNegative && total.startsWith('-') ? 'text-loss' : 'text-ink');
	const monthlyTone = $derived(
		tintNegative && monthly.startsWith('-') ? 'text-loss' : 'text-ink-secondary'
	);
</script>

<li>
	<button
		type="button"
		aria-haspopup="dialog"
		aria-expanded={active}
		onclick={(event) => onselect(event.currentTarget)}
		title={t('transactions.categoryDetailsTitle', { category: label })}
		class={cn(
			'group grid min-h-11 w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1.5 rounded-control px-2 py-2.5 text-left transition-colors md:min-h-0 md:gap-y-0 md:py-2 lg:gap-x-4',
			INSIGHT_GRID,
			active ? 'bg-brand-soft' : 'hover:bg-sunken dark:hover:bg-raised'
		)}
	>
		<!-- 1. Optional swatch + name + count -->
		<span
			class={cn(
				'flex min-w-0 items-center gap-2 text-body',
				!swatch && 'pl-4',
				'md:grid',
				swatch ? 'md:grid-cols-[auto_minmax(0,1fr)_auto]' : 'md:grid-cols-[minmax(0,1fr)_auto]'
			)}
		>
			{#if swatch}
				<span class="size-2 shrink-0 rounded-mark" style:background={color} aria-hidden="true"
				></span>
			{/if}
			<span class={cn('truncate', active ? 'font-medium text-brand' : 'text-ink')}>
				{label}
			</span>
			<span class="shrink-0 text-caption text-ink-muted tabular-nums md:text-right">
				{count}×
			</span>
		</span>

		<!-- 2. Proportional bar -->
		<span
			class={cn(
				'order-3 col-span-2 self-center md:order-none md:col-span-1',
				!swatch && 'pl-4 md:pl-0'
			)}
			aria-hidden="true"
		>
			<span
				class="block h-1.5 w-full rounded-full bg-sunken transition-colors group-hover:bg-line/60"
			>
				{#if width > 0}
					<span class="block h-full rounded-full" style:width="{width}%" style:background={color}
					></span>
				{/if}
			</span>
		</span>

		<!-- 3. Total (plus mobile chevron) -->
		<span class="order-2 flex items-center justify-end gap-1 text-right md:order-none md:block">
			<AmountView value={total} places={0} class={cn('text-body', totalTone)} />
			<ChevronRight
				class={cn('size-3.5 shrink-0 md:hidden', active ? 'text-brand' : 'text-ink-muted')}
				aria-hidden="true"
			/>
		</span>

		<!-- 4. Per month (desktop) -->
		<span class="hidden text-right text-small tabular-nums md:block">
			<AmountView value={monthly} places={0} class={monthlyTone} />
		</span>

		<!-- 5. vs usual (desktop) -->
		<span
			class={cn(
				'hidden text-right text-small tabular-nums md:block',
				vsUsual !== null ? changeTone(vsUsual, favorable) : 'text-ink-muted'
			)}
		>
			{vsUsual !== null ? signedPercent(vsUsual, 0) : '–'}
		</span>

		<!-- 6. vs year before (desktop) -->
		<span
			class={cn(
				'hidden text-right text-small tabular-nums md:block',
				vsBefore !== null ? changeTone(vsBefore, favorable) : 'text-ink-muted'
			)}
		>
			{vsBefore !== null ? signedPercent(vsBefore, 0) : '–'}
		</span>

		<!-- 7. Chevron (desktop) -->
		<ChevronRight
			class={cn(
				'hidden size-3.5 justify-self-end md:block',
				active ? 'text-brand' : 'text-ink-muted'
			)}
			aria-hidden="true"
		/>

		<!-- Mobile insight line -->
		<span
			class={cn(
				'order-4 col-span-2 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-caption text-ink-muted md:hidden',
				!swatch && 'pl-4 md:pl-0'
			)}
		>
			<span>
				<AmountView value={monthly} places={0} class={monthlyTone} />
				{t('cashflow.aMonthSuffix')}
			</span>
			{#if vsUsual !== null}
				<span class={changeTone(vsUsual, favorable)}>
					{t('cashflow.usualSuffix', { pct: signedPercent(vsUsual, 0) })}
				</span>
			{/if}
			{#if vsBefore !== null}
				<span class={changeTone(vsBefore, favorable)}>
					{t('common.yoyPct', { pct: signedPercent(vsBefore, 0) })}
				</span>
			{/if}
		</span>
	</button>
</li>
