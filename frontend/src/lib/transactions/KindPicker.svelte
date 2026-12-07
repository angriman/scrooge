<!--
@component
Multi-select Kind filter popover content: accessible checkbox rows with an inline `Only`
action per kind and a conditional footer showing the active count and a `Clear` action.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import { t } from '#lib/i18n/index.svelte.js';
	import { cn } from '#lib/ui/cn.js';
	import { kindName, parseKinds, toggleKind } from './filter.js';

	interface Props {
		/** Active URL `kind` param (comma-separated values, or empty). */
		current: string;
		/** Canonical transaction kinds offered by `/api/transactions`. */
		kinds: readonly string[];
		/** Update the `kind` query param (`null` clears it). */
		onchange: (value: string | null) => void;
		/** Close the containing `FilterChip` popover (`Only` and `Clear`). */
		onclose: () => void;
	}

	let { current, kinds, onchange, onclose }: Props = $props();

	const selectedSet = $derived(new Set(parseKinds(current)));
	const selectedCount = $derived(selectedSet.size);
</script>

<div class="flex min-h-0 flex-col">
	<ul
		class="grid min-h-0 flex-1 gap-0.5 overflow-y-auto overscroll-contain"
		aria-label={t('transactions.kindListAria')}
	>
		{#each kinds as kind (kind)}
			{@const active = selectedSet.has(kind)}
			{@const label = kindName(kind)}
			<li
				class="flex items-center justify-between gap-1 rounded-control px-2 transition-colors motion-reduce:transition-none hover:bg-sunken dark:hover:bg-panel"
			>
				<button
					type="button"
					role="checkbox"
					aria-checked={active}
					onclick={() => onchange(toggleKind(current, kind, kinds))}
					class="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 rounded-control text-left text-small text-ink transition-colors motion-reduce:transition-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-8"
				>
					<span
						class={cn(
							'grid size-4 shrink-0 place-items-center rounded-[4px] border transition-colors motion-reduce:transition-none',
							active ? 'border-brand bg-brand text-on-brand' : 'border-line-strong bg-panel'
						)}
						aria-hidden="true"
					>
						{#if active}
							<Check class="size-3 stroke-[2.5]" />
						{/if}
					</span>
					<span class="min-w-0 flex-1 truncate">{label}</span>
				</button>
				<button
					type="button"
					aria-label={t('transactions.kindOnlyAria', { kind: label })}
					onclick={() => {
						onchange(kind);
						onclose();
					}}
					class="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-control px-2 py-1 text-caption font-medium text-brand transition-colors motion-reduce:transition-none hover:bg-brand-soft hover:text-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:min-w-0"
				>
					{t('transactions.kindOnly')}
				</button>
			</li>
		{/each}
	</ul>
	{#if selectedCount > 0}
		<div
			class="mt-2 flex shrink-0 items-center justify-between gap-2 border-t border-line px-2 pt-2"
		>
			<span class="text-caption text-ink-muted tabular-nums">
				{selectedCount === 1
					? t('transactions.kindSelectedOne')
					: t('transactions.kindSelectedMany', { count: selectedCount })}
			</span>
			<button
				type="button"
				onclick={() => {
					onchange(null);
					onclose();
				}}
				class="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-control px-2 py-1 text-small font-medium text-brand transition-colors motion-reduce:transition-none hover:bg-brand-soft hover:text-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:min-w-0"
			>
				{t('transactions.kindClear')}
			</button>
		</div>
	{/if}
</div>
