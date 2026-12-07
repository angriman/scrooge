<!--
@component
One field of the filter as a chip: its name until it is set, then what it is set to, with a
cross that clears it. Choosing it opens what it can be set to.
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import X from '@lucide/svelte/icons/x';
	import { Popover } from 'bits-ui';
	import type { Snippet } from 'svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import { cn } from '#lib/ui/cn.js';

	interface Props {
		/** What the field is: `Account`. */
		label: string;
		/** What it is set to, written out; null when it is not set. */
		value: string | null;
		onclear: () => void;
		open?: boolean;
		/** Extra classes merged onto the popover panel (e.g. a wider date range picker). */
		contentClass?: string;
		/** What it can be set to; `close` closes the chip once it is. */
		children: Snippet<[close: () => void]>;
	}

	let { label, value, onclear, open = $bindable(false), contentClass, children }: Props = $props();
	const close = () => (open = false);
</script>

<span
	class={cn(
		'inline-flex h-11 items-center rounded-full border text-small transition-colors motion-reduce:transition-none sm:h-8',
		value
			? 'border-brand/40 bg-brand-soft text-ink'
			: 'border-line bg-sunken text-ink-secondary hover:border-line-strong hover:text-ink'
	)}
>
	<Popover.Root bind:open>
		<Popover.Trigger
			class={cn(
				'inline-flex h-full items-center gap-1.5 rounded-full pl-3 transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus',
				value ? 'pr-1.5' : 'pr-2.5'
			)}
		>
			{#if value}
				<span class="sr-only">{label}:</span>
				<span class="max-w-48 truncate">{value}</span>
			{:else}
				{label}
				<ChevronDown class="size-3.5" aria-hidden="true" />
			{/if}
		</Popover.Trigger>
		<Popover.Portal>
			<Popover.Content
				sideOffset={6}
				collisionPadding={12}
				align="start"
				class={cn(
					'z-50 max-h-[min(36rem,var(--bits-popover-content-available-height))] w-72 overflow-y-auto overscroll-contain rounded-panel border border-line bg-raised p-2 shadow-float',
					contentClass
				)}
			>
				{@render children(close)}
			</Popover.Content>
		</Popover.Portal>
	</Popover.Root>
	{#if value}
		<button
			type="button"
			onclick={onclear}
			aria-label={t('transactions.clearFilterAria', { label: label.toLowerCase() })}
			class="-my-px grid size-11 shrink-0 place-items-center rounded-full text-ink-secondary transition-colors motion-reduce:transition-none hover:bg-sunken hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:mr-0.5 sm:size-7 dark:hover:bg-raised"
		>
			<X class="size-3.5" aria-hidden="true" />
		</button>
	{/if}
</span>
