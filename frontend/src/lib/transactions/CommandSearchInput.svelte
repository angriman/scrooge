<!--
@component
Shared Bits UI `Command.Input` with leading search icon and accessible clear button used across
`AccountFilterPicker`, `CategoryFilterPicker`, and `MerchantPicker`.
-->
<script lang="ts">
	import Search from '@lucide/svelte/icons/search';
	import X from '@lucide/svelte/icons/x';
	import { Command } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import { cn } from '#lib/ui/cn.js';
	import { focusIfFinePointer } from '#lib/ui/focus.js';

	interface Props {
		value: string;
		placeholder: string;
		ariaLabel: string;
		inputRef?: HTMLInputElement | null;
	}

	let {
		value = $bindable(),
		placeholder,
		ariaLabel,
		inputRef = $bindable<HTMLInputElement | null>(null)
	}: Props = $props();

	function clearSearch() {
		value = '';
		focusIfFinePointer(inputRef);
	}
</script>

<div class="relative shrink-0">
	<Search
		class="pointer-events-none absolute top-1/2 left-2 size-4 -translate-y-1/2 text-ink-muted"
		aria-hidden="true"
	/>
	<Command.Input
		bind:ref={inputRef}
		bind:value
		{placeholder}
		aria-label={ariaLabel}
		autocomplete="off"
		spellcheck="false"
		class={cn(
			'h-11 w-full rounded-control border border-line bg-sunken pl-8 text-small text-ink transition-colors motion-reduce:transition-none placeholder:text-ink-muted hover:border-line-strong focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8',
			value ? 'pr-11 sm:pr-8' : 'pr-2'
		)}
	/>
	{#if value}
		<button
			type="button"
			onclick={clearSearch}
			onkeydown={(event) => {
				if (event.key === 'Enter') event.stopPropagation();
			}}
			aria-label={t('transactions.pickerClearSearch')}
			class="absolute top-1/2 right-0 inline-flex size-11 -translate-y-1/2 items-center justify-center rounded-control text-ink-muted transition-colors motion-reduce:transition-none hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:right-0.5 sm:size-7"
		>
			<X class="size-3.5" aria-hidden="true" />
		</button>
	{/if}
</div>
