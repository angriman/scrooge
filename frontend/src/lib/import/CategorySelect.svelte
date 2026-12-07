<!--
@component
Compact searchable category combobox popover (Bits UI Popover + Command): renders a control-styled
trigger button and portals a grouped, accent-insensitive searchable category list above surrounding
scroll containers and modal dialogs.
-->
<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import { Popover } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import CategoryFilterPicker from '#lib/transactions/CategoryFilterPicker.svelte';
	import type { Headed } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';

	interface Props {
		id?: string;
		value: string;
		leaves: Headed[];
		/** What it chooses for, for a screen reader: `Category for Landlord AG`. */
		label: string;
		/** Shown while nothing is chosen. */
		placeholder?: string;
		disabled?: boolean;
		describedBy?: string;
		onchange?: (value: string) => void;
		/** Offer an empty/reset row at the top of the Browse list that emits `''`. */
		clearable?: boolean;
		/** Optional muted trailing hint beside the empty/reset row (e.g. `Default`). */
		emptyHint?: string;
		/** Mark the empty/reset row as active when `value` is empty. */
		selectEmptyOnUnset?: boolean;
		class?: string;
	}

	let {
		id,
		value = $bindable(),
		leaves,
		label,
		placeholder = t('import.chooseCategoryPlaceholder'),
		disabled = false,
		describedBy,
		onchange,
		clearable = false,
		emptyHint,
		selectEmptyOnUnset = false,
		class: className
	}: Props = $props();

	let open = $state(false);
	let triggerRef = $state<HTMLButtonElement | null>(null);
	let contentRef = $state<HTMLDivElement | null>(null);
	let searchInputRef = $state<HTMLInputElement | null>(null);
	let restoreTriggerFocus = false;

	$effect(() => {
		if (disabled && open) open = false;
	});

	function isCoarsePointer(): boolean {
		return (
			typeof window !== 'undefined' &&
			typeof window.matchMedia === 'function' &&
			window.matchMedia('(pointer: coarse)').matches
		);
	}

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
		if (searchInputRef) {
			event.preventDefault();
			searchInputRef.focus({ preventScroll: true });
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

	function pick(next: string) {
		const changed = next !== value;
		value = next;
		restoreTriggerFocus = true;
		open = false;
		if (changed) onchange?.(next);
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
			value ? 'border-brand/50 text-ink' : 'text-ink-secondary',
			!disabled && 'hover:border-line-strong',
			open && 'border-brand',
			className
		)}
	>
		<span class="min-w-0 flex-1 truncate">{value || placeholder}</span>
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
			sideOffset={6}
			collisionPadding={12}
			align="start"
			onOpenAutoFocus={handleOpenAutoFocus}
			onCloseAutoFocus={handleCloseAutoFocus}
			onEscapeKeydown={handleEscapeKeydown}
			onInteractOutside={handleInteractOutside}
			class="z-[60] flex max-h-[min(36rem,var(--bits-popover-content-available-height))] w-[max(17rem,var(--bits-popover-anchor-width))] max-w-[calc(100vw-1.5rem)] flex-col overflow-hidden rounded-panel border border-line bg-raised p-2 shadow-float outline-none"
		>
			<CategoryFilterPicker
				current={value}
				categories={leaves}
				markParentGroups={false}
				emptyLabel={clearable ? placeholder : undefined}
				{emptyHint}
				{selectEmptyOnUnset}
				bind:inputRef={searchInputRef}
				onpick={pick}
			/>
		</Popover.Content>
	</Popover.Portal>
</Popover.Root>
