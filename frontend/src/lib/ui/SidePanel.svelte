<!--
@component
Details for one item (a holding, account, category or merchant): slides in from the right on
desktop while keeping the list behind it visible and clickable, and takes the full screen on a
phone. Controlled by the caller (typically from a URL query parameter via `lib/view.ts`).
-->
<script lang="ts">
	import X from '@lucide/svelte/icons/x';
	import { Dialog as BitsDialog } from 'bits-ui';
	import type { Snippet } from 'svelte';
	import { MediaQuery } from 'svelte/reactivity';
	import { t } from '#lib/i18n/index.svelte.js';
	import { cn } from './cn.js';
	import { lockScroll, PHONE_QUERY, shouldKeepSidePanelOpen } from './sidePanel.js';

	interface Props {
		/** Whether the panel is open. */
		open: boolean;
		/** Heading of the panel, also its accessible name. */
		title: string;
		/** Optional short description shown under the title. */
		description?: string;
		/** Identity of the shown item; changing it while open moves focus into the panel. */
		subject?: string | null;
		/** Optional mark or logo shown before the title. */
		leading?: Snippet;
		/** Optional metadata line shown under the title. */
		meta?: Snippet;
		/** Called when the user closes the panel (Escape or the close button). */
		onclose: () => void;
		/** Element to return focus to when the panel closes (e.g. the active row or chart node). */
		returnFocus?: () => HTMLElement | SVGElement | null | undefined;
		children: Snippet;
		class?: string;
	}

	let {
		open,
		title,
		description,
		subject = null,
		leading,
		meta,
		onclose,
		returnFocus,
		children,
		class: className
	}: Props = $props();

	let contentRef = $state<HTMLElement | null>(null);
	let bodyRef = $state<HTMLElement | null>(null);
	let lastSubject: string | null | undefined = undefined;
	// Only the full-screen phone sheet is modal; on desktop the list behind stays reachable.
	const phone = new MediaQuery(PHONE_QUERY);
	const mobile = $derived(phone.current);

	// bits-ui reads `preventScroll` only when the panel opens, so the page lock lives here and
	// follows the viewport: rotating a phone past the breakpoint with the panel open releases it.
	$effect(() => {
		if (!open || !mobile) return;
		return lockScroll(document.documentElement.style);
	});

	// When switching directly from one row to another while the panel stays open, reset scroll
	// and move focus into the panel without scrolling the list behind it.
	$effect(() => {
		if (!open) {
			lastSubject = undefined;
			return;
		}
		const current = subject;
		if (lastSubject !== undefined && current !== lastSubject) {
			bodyRef?.scrollTo({ top: 0 });
			contentRef?.focus({ preventScroll: true });
		}
		lastSubject = current;
	});

	function handleCloseAutoFocus(event: Event) {
		const target = returnFocus?.();
		if (target && target.isConnected) {
			event.preventDefault();
			target.focus({ preventScroll: true });
		}
	}
</script>

<BitsDialog.Root
	bind:open={
		() => open,
		(next) => {
			if (!next && open) onclose();
		}
	}
>
	<BitsDialog.Portal>
		<BitsDialog.Content
			bind:ref={contentRef}
			preventScroll={false}
			trapFocus={mobile}
			interactOutsideBehavior="close"
			onInteractOutside={(event) => {
				if (shouldKeepSidePanelOpen(event.target)) event.preventDefault();
			}}
			escapeKeydownBehavior="close"
			onCloseAutoFocus={handleCloseAutoFocus}
			class={cn(
				'fixed inset-0 z-50 flex flex-col bg-panel outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-inset md:inset-y-0 md:right-0 md:left-auto md:w-[min(36rem,46vw)] md:border-l md:border-line md:shadow-float',
				'data-[state=open]:animate-in data-[state=open]:duration-200 data-[state=open]:fade-in-0 data-[state=open]:motion-reduce:animate-none md:data-[state=open]:slide-in-from-right',
				'data-[state=closed]:animate-out data-[state=closed]:duration-150 data-[state=closed]:fade-out-0 data-[state=closed]:motion-reduce:animate-none md:data-[state=closed]:slide-out-to-right',
				className
			)}
		>
			{#snippet child({ props })}
				<div {...props} bind:this={contentRef} aria-modal={mobile ? 'true' : undefined}>
					<header
						class="flex shrink-0 items-start justify-between gap-3 border-b border-line px-5 pt-[calc(1rem+env(safe-area-inset-top))] pb-4 md:pt-4"
					>
						<div class="flex min-w-0 items-start gap-3">
							{@render leading?.()}
							<div class="min-w-0 flex-1">
								<BitsDialog.Title
									class="line-clamp-2 break-words text-heading font-medium text-ink"
									title={title || undefined}
								>
									{title}
								</BitsDialog.Title>
								{#if description}
									<BitsDialog.Description class="mt-0.5 text-small text-ink-secondary">
										{description}
									</BitsDialog.Description>
								{/if}
								{#if meta}
									<div class="mt-0.5 text-small text-ink-muted">
										{@render meta()}
									</div>
								{/if}
							</div>
						</div>
						<BitsDialog.Close
							aria-label={t('ui.close')}
							title={t('ui.close')}
							class="-my-1.5 -mr-2 inline-flex size-11 shrink-0 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink focus-visible:ring-2 focus-visible:ring-focus focus-visible:outline-none md:m-0 md:size-8 dark:hover:bg-raised"
						>
							<X class="size-4" aria-hidden="true" />
						</BitsDialog.Close>
					</header>
					<div
						bind:this={bodyRef}
						class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pt-4 pb-[calc(1.5rem+env(safe-area-inset-bottom))]"
					>
						{@render children()}
					</div>
				</div>
			{/snippet}
		</BitsDialog.Content>
	</BitsDialog.Portal>
</BitsDialog.Root>
