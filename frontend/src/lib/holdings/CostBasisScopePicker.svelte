<!--
@component
Accessible Bits UI RadioGroup to pick whether a manual cost basis anchors pre-history opening
shares (live FIFO accumulation) or overrides the entire position statically.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import { RadioGroup } from 'bits-ui';
	import { exact } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import { cn } from '#lib/ui/cn.js';
	import type { Amount, CostScope } from '#lib/types.js';

	interface Props {
		scope: CostScope;
		openingQuantity: Amount;
		busy?: boolean;
		onchange: (scope: CostScope) => void;
	}

	let { scope, openingQuantity, busy = false, onchange }: Props = $props();

	const openingQty = $derived(exact(openingQuantity));
	const options = $derived([
		{
			value: 'opening' as const,
			title: t('holdings.costBasisScopeOpening'),
			badge: t('holdings.costBasisScopeOpeningQty', { qty: openingQty }),
			desc: t('holdings.costBasisScopeOpeningDesc')
		},
		{
			value: 'position' as const,
			title: t('holdings.costBasisScopePosition'),
			badge: null,
			desc: t('holdings.costBasisScopePositionDesc')
		}
	]);
</script>

<RadioGroup.Root
	value={scope}
	disabled={busy}
	aria-label={t('holdings.costBasisScopeAria')}
	onValueChange={(value) => {
		if (value === 'opening' || value === 'position') {
			onchange(value);
		}
	}}
	class="grid grid-cols-1 gap-2"
>
	{#each options as option (option.value)}
		{@const selected = scope === option.value}
		<RadioGroup.Item
			value={option.value}
			class={cn(
				'flex min-h-11 cursor-pointer flex-col items-start gap-1 rounded-control border px-3 py-2.5 text-left transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none',
				selected
					? 'border-brand bg-brand-soft'
					: 'border-line bg-page/40 hover:border-line-strong hover:bg-sunken/60',
				busy && 'cursor-not-allowed opacity-60'
			)}
		>
			<span class="flex w-full items-center justify-between gap-2">
				<span class="flex flex-wrap items-center gap-1.5">
					<span class="text-small font-medium text-ink">{option.title}</span>
					{#if option.badge}
						<span
							class="rounded-mark bg-panel px-1.5 py-0.5 text-caption font-medium text-brand tabular-nums"
						>
							{option.badge}
						</span>
					{/if}
				</span>
				<span
					class={cn(
						'inline-flex size-4 shrink-0 items-center justify-center rounded-full border',
						selected ? 'border-brand bg-brand text-on-brand' : 'border-line-strong bg-panel'
					)}
					aria-hidden="true"
				>
					{#if selected}
						<Check class="size-2.5" strokeWidth={3} />
					{/if}
				</span>
			</span>
			<span class="text-caption leading-snug text-ink-secondary">{option.desc}</span>
		</RadioGroup.Item>
	{/each}
</RadioGroup.Root>
