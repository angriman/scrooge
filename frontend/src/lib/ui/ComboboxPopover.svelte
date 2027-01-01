<!--
@component
Shared searchable combobox popover shell (Bits UI Popover): renders a control-styled trigger
button, portals content at z-[60] above dialogs/scroll containers, opens via ArrowUp/ArrowDown,
focuses the search input on desktop without popping touch keyboards, restores focus on selection
or Escape, and prevents enclosing `<label>` double-toggle clicks.

The content is positioned `fixed`. The list scrolls its highlighted item into view as it opens,
before the popover is placed; with absolute positioning the unplaced layer sat at the top of the
page, so the whole page scrolled up to it, away from a trigger far down a long list (/import).
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import { Popover } from 'bits-ui';
	import type { Snippet } from 'svelte';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';
	import { isCoarsePointer } from '#lib/ui/focus.js';

	interface Props {
		id?: string;
		open?: boolean;
		/** Text shown inside the trigger button. */
		display: string;
		/** Whether a non-empty value is currently selected (highlights trigger border/text). */
		active?: boolean;
		label: string;
		disabled?: boolean;
		describedBy?: string;
		/** Optional element (e.g. search input) to focus on desktop open. */
		focusTarget?: () => HTMLElement | null;
		/** Size/height overrides for the portaled `Popover.Content`. */
		contentClass?: string;
		class?: string;
		children: Snippet<[{ close: () => void }]>;
	}

	let {
		id,
		open = $bindable(false),
		display,
		active = false,
		label,
		disabled = false,
		describedBy,
		focusTarget,
		contentClass,
		class: className,
		children
	}: Props = $props();

	let triggerRef = $state<HTMLButtonElement | null>(null);
	let contentRef = $state<HTMLDivElement | null>(null);
	let restoreTriggerFocus = false;

	$effect(() => {
		if (disabled && open) open = false;
	});

	function handleTriggerKeydown(event: KeyboardEvent) {
		if (disabled || open) return;
		if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
			event.preventDefault();
			open = true;
		}
	}

	function handleOpenAutoFocus(event: Event) {
		if (isCoarsePointer()) {
			event.preventDefault();
			contentRef?.focus({ preventScroll: true });
			return;
		}
		const target = focusTarget?.();
		if (target) {
			event.preventDefault();
			target.focus({ preventScroll: true });
		}
	}

	function handleCloseAutoFocus(event: Event) {
		if (!restoreTriggerFocus) return;
		restoreTriggerFocus = false;
		if (triggerRef && triggerRef.isConnected) {
			event.preventDefault();
			triggerRef.focus({ preventScroll: true });
		}
	}

	function handleEscapeKeydown() {
		restoreTriggerFocus = true;
	}

	function handleInteractOutside(event: Event) {
		if (!triggerRef || !(event.target instanceof Element)) return;
		const enclosingLabel = event.target.closest('label');
		if (enclosingLabel && enclosingLabel.control === triggerRef) {
			event.preventDefault();
		}
	}

	function close() {
		restoreTriggerFocus = true;
		open = false;
	}
</script>

<Popover.Root bind:open>
	<Popover.Trigger
		{id}
		bind:ref={triggerRef}
		type="button"
		{disabled}
		aria-label={label}
		aria-describedby={describedBy}
		onkeydown={handleTriggerKeydown}
		class={cn(
			controlClass(),
			'inline-flex max-w-full min-w-0 items-center justify-between gap-2 text-left font-normal motion-reduce:transition-none',
			active ? 'border-brand/50 text-ink' : 'text-ink-secondary',
			!disabled && 'hover:border-line-strong',
			open && 'border-brand',
			className
		)}
	>
		<span class="min-w-0 flex-1 truncate">{display}</span>
		<ChevronDown
			class={cn(
				'size-3.5 shrink-0 text-ink-muted transition-transform motion-reduce:transition-none',
				open && 'rotate-180'
			)}
			aria-hidden="true"
		/>
	</Popover.Trigger>
	<Popover.Portal>
		<Popover.Content
			bind:ref={contentRef}
			strategy="fixed"
			sideOffset={6}
			collisionPadding={12}
			align="start"
			onOpenAutoFocus={handleOpenAutoFocus}
			onCloseAutoFocus={handleCloseAutoFocus}
			onEscapeKeydown={handleEscapeKeydown}
			onInteractOutside={handleInteractOutside}
			class={cn(
				'z-[60] flex max-w-[calc(100vw-1.5rem)] flex-col overflow-hidden rounded-panel border border-line bg-raised p-2 shadow-float outline-none',
				contentClass
			)}
		>
			{@render children({ close })}
		</Popover.Content>
	</Popover.Portal>
</Popover.Root>
