<!--
@component
Accessible form field wrapper pairing a label, optional hint, and optional error message with a
control. Pass `for` to link an explicit control `id`, or omit it to wrap the control directly in
the `<label>`.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { cn } from './cn.js';

	interface Props {
		label: string;
		/** Optional explicit `id` of the nested control; when omitted, `<label>` wraps the control. */
		for?: string;
		hint?: string;
		hintId?: string;
		error?: string | null;
		errorId?: string;
		/** Optional trailing element aligned with the label (only when `for` is provided). */
		action?: Snippet;
		children: Snippet;
		class?: string;
	}

	let {
		label,
		for: forId,
		hint,
		hintId,
		error,
		errorId,
		action,
		children,
		class: className
	}: Props = $props();
</script>

<div class={cn('flex flex-col gap-1', className)}>
	{#if forId}
		<div class="flex items-center justify-between gap-2">
			<label for={forId} class="text-caption font-medium text-ink-secondary">{label}</label>
			{@render action?.()}
		</div>
		{@render children()}
	{:else}
		<label class="flex flex-col gap-1 text-caption font-medium text-ink-secondary">
			<span>{label}</span>
			{@render children()}
		</label>
	{/if}
	{#if hint}
		<p id={hintId} class="text-caption text-ink-muted">{hint}</p>
	{/if}
	{#if error}
		<p id={errorId} class="text-small text-loss" role="alert">{error}</p>
	{/if}
</div>
