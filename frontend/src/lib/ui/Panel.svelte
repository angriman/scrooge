<!--
@component
A block of a page: a title, what it shows, the controls that change it, and its content.
-->
<script lang="ts">
	import Info from '@lucide/svelte/icons/info';
	import { Popover } from 'bits-ui';
	import type { Snippet } from 'svelte';
	import { cn } from './cn.js';

	interface Props {
		id?: string;
		title?: string;
		/** A short line under the title: what the figures are, as of when. */
		note?: string;
		/** Optional methodology note tucked behind a compact `(i)` popover beside the title. */
		info?: string;
		/** Accessible label for the optional `(i)` popover trigger. */
		infoLabel?: string;
		/** Controls at the right of the title (a range, a breakdown). */
		actions?: Snippet;
		children: Snippet;
		class?: string;
	}

	let { id, title, note, info, infoLabel, actions, children, class: className }: Props = $props();
</script>

<section {id} class={cn('rounded-panel border border-line bg-panel p-4 sm:p-5', className)}>
	{#if title || actions}
		<header
			class="mb-4 flex min-h-7 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2"
		>
			<div class="min-w-0">
				{#if title}
					<div class="flex items-center gap-1.5">
						<h2 class="text-title font-medium text-ink">{title}</h2>
						{#if info}
							<Popover.Root>
								<Popover.Trigger
									aria-label={infoLabel ?? title}
									title={infoLabel ?? title}
									class="-my-1.5 inline-flex size-11 shrink-0 items-center justify-center rounded-full text-ink-muted transition-colors hover:bg-sunken hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:size-7"
								>
									<Info class="size-3.5" aria-hidden="true" />
								</Popover.Trigger>
								<Popover.Portal>
									<Popover.Content
										sideOffset={6}
										align="start"
										class="z-50 max-w-80 rounded-panel border border-line bg-raised p-3 text-caption leading-relaxed text-ink-secondary shadow-float"
									>
										{info}
									</Popover.Content>
								</Popover.Portal>
							</Popover.Root>
						{/if}
					</div>
				{/if}
				{#if note}<p class="mt-0.5 text-small text-ink-secondary">{note}</p>{/if}
			</div>
			{#if actions}<div class="flex flex-wrap items-center gap-2">{@render actions()}</div>{/if}
		</header>
	{/if}
	{@render children()}
</section>
