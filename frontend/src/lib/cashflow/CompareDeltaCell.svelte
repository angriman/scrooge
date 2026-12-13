<!--
@component
Signed amount + whole-percent change cell shared by `CompareSummary` and `CompareMatrix`.
-->
<script lang="ts">
	import { signedPercent } from '#lib/format/number.js';
	import AmountView from '#lib/ui/Amount.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { isRoundedZero, type CompareDelta } from './compare.js';

	interface Props {
		change: CompareDelta | null;
	}

	let { change }: Props = $props();
</script>

{#if change}
	{@const isZero = isRoundedZero(change.delta)}
	<div class="flex flex-col items-end leading-tight tabular-nums">
		<span class={cn('text-small font-medium whitespace-nowrap', change.tone)}>
			{#if isZero}
				<AmountView value="0" places={0} />
			{:else}
				<AmountView value={change.delta} places={0} sign />
			{/if}
		</span>
		<span class="text-caption whitespace-nowrap text-ink-muted">
			{change.pct !== null ? (change.pct === '0' ? '0%' : signedPercent(change.pct, 0)) : '–'}
		</span>
	</div>
{:else}
	<span class="text-small text-ink-muted">–</span>
{/if}
