<!--
@component
Inline feedback notice for an on-demand market-price / FX fetch (`POST /api/prices`).
Maps `gain` (added or already up to date), `caution` (partial success with errors), and `loss`
(fetch failed or no prices added) to semantic `Notice` tones, icons, and live-region roles.
-->
<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
	import type { PriceFeedback } from '#lib/prices.js';
	import Notice from './Notice.svelte';
	import { cn } from './cn.js';

	interface Props {
		feedback: PriceFeedback;
		class?: string;
	}

	let { feedback, class: className }: Props = $props();

	const icon = $derived(
		feedback.tone === 'gain'
			? CircleCheck
			: feedback.tone === 'caution'
				? TriangleAlert
				: CircleAlert
	);
	const role = $derived<'status' | 'alert'>(feedback.tone === 'gain' ? 'status' : 'alert');
</script>

<Notice
	tone={feedback.tone}
	{icon}
	{role}
	class={cn(feedback.details?.length && 'items-start', className)}
>
	<span class="block [overflow-wrap:anywhere]">{feedback.message}</span>
	{#if feedback.details?.length}
		<ul class="mt-1.5 space-y-1 text-caption text-ink-secondary">
			{#each feedback.details as detail, idx (`${idx}:${detail}`)}
				<li class="[overflow-wrap:anywhere]">{detail}</li>
			{/each}
		</ul>
	{/if}
</Notice>
