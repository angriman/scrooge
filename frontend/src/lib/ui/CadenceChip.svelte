<!--
@component
Recurring cadence badge (`Monthly` / `Yearly`) shared by Cash Flow Top payees and transaction rows.
-->
<script lang="ts">
	import Repeat from '@lucide/svelte/icons/repeat';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { RecurringPayment } from '#lib/types.js';
	import { cn } from './cn.js';

	interface Props {
		every: RecurringPayment['every'];
		/** Collapse text to icon-only on narrow (`< sm`) viewports while keeping it screen-reader accessible. */
		compact?: boolean;
		class?: string;
	}

	let { every, compact = false, class: className }: Props = $props();

	const label = $derived(
		t(every === 'monthly' ? 'cashflow.recurringMonthly' : 'cashflow.recurringYearly')
	);
	const title = $derived(
		t(every === 'monthly' ? 'transactions.repeatsMonthlyTitle' : 'transactions.repeatsYearlyTitle')
	);
</script>

<span
	class={cn(
		'inline-flex shrink-0 items-center gap-1 rounded-full border border-brand/20 bg-brand-soft py-px text-caption font-medium text-brand',
		compact ? 'px-1.5 sm:px-2' : 'px-2',
		className
	)}
	{title}
>
	<Repeat class="size-2.5 shrink-0" aria-hidden="true" />
	<span class={compact ? 'sr-only sm:not-sr-only' : undefined}>{label}</span>
</span>
