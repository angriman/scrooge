<!--
@component
Brief, non-intrusive inline status caption shown above the hero card when a quiet background
market-data refresh adds new closes, splits, dividends, or FX rates.
-->
<script lang="ts">
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import X from '@lucide/svelte/icons/x';
	import { t } from '#lib/i18n/index.svelte.js';
	import { cn } from './cn.js';

	interface Props {
		ondismiss?: () => void;
		class?: string;
	}

	let { ondismiss, class: className }: Props = $props();
</script>

<div
	role="status"
	class={cn(
		'flex items-center justify-between gap-2 rounded-control border border-gain/30 bg-gain-soft px-3 py-1.5 text-caption font-medium text-gain',
		className
	)}
>
	<span class="inline-flex items-center gap-1.5">
		<CircleCheck class="size-3.5 shrink-0" aria-hidden="true" />
		{t('prices.updatedToast')}
	</span>
	{#if ondismiss}
		<button
			type="button"
			aria-label={t('prices.dismissUpdatedAria')}
			onclick={ondismiss}
			class="-my-2 -mr-1.5 inline-flex size-11 shrink-0 items-center justify-center rounded-full text-gain transition-colors hover:bg-panel/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:size-6"
		>
			<X class="size-3.5" aria-hidden="true" />
		</button>
	{/if}
</div>
