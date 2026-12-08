<!--
@component
One thing that waits for the reader, on a line of its own: what it is, and the action that
deals with it. `waiting` is work to do (statements to commit); `caution` is something off
(an account behind, figures that differ).
-->
<script module lang="ts">
	export type NoticeAction =
		| { label: string; href: string; reload?: boolean }
		| { label: string; onclick: () => void; busy?: boolean };
</script>

<script lang="ts">
	import type { Component, Snippet } from 'svelte';
	import { cn } from './cn.js';

	interface Props {
		tone: 'waiting' | 'caution' | 'gain' | 'loss';
		icon: Component<{ class?: string; 'aria-hidden'?: boolean | 'true' }>;
		/** Optional live region role (e.g. `status` or `alert`). */
		role?: 'status' | 'alert';
		/** What to do about it: a navigation link or an inline action button. */
		action?: NoticeAction;
		children: Snippet;
		class?: string;
	}

	let { tone, icon: Icon, role, action, children, class: className }: Props = $props();
</script>

<div
	{role}
	class={cn(
		'flex flex-wrap items-center gap-x-3 gap-y-1 rounded-panel border px-4 py-2.5 text-body text-ink',
		tone === 'waiting' && 'border-brand/30 bg-brand-soft',
		tone === 'caution' && 'border-caution/30 bg-caution-soft',
		tone === 'gain' && 'border-gain/30 bg-gain-soft',
		tone === 'loss' && 'border-loss/30 bg-loss-soft',
		className
	)}
>
	<Icon
		class={cn(
			'size-4 shrink-0',
			tone === 'waiting' && 'text-brand',
			tone === 'caution' && 'text-caution',
			tone === 'gain' && 'text-gain',
			tone === 'loss' && 'text-loss'
		)}
		aria-hidden="true"
	/>
	<span class="min-w-0 flex-1">{@render children()}</span>
	{#if action}
		{#if 'href' in action}
			<a
				href={action.href}
				data-sveltekit-reload={action.reload ? '' : undefined}
				class="-my-2.5 inline-flex min-h-11 items-center rounded-control text-small font-medium whitespace-nowrap text-brand hover:text-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:min-h-0"
			>
				{action.label}
			</a>
		{:else}
			<button
				type="button"
				aria-busy={action.busy || undefined}
				onclick={() => {
					if (action.busy) return;
					action.onclick();
				}}
				class={cn(
					'-my-2.5 inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center rounded-control text-small font-medium whitespace-nowrap text-brand transition-colors hover:text-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:my-0 sm:min-h-0 sm:min-w-0',
					action.busy && 'cursor-wait opacity-70'
				)}
			>
				{action.label}
			</button>
		{/if}
	{/if}
</div>
