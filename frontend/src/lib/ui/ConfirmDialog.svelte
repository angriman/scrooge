<!--
@component
Confirmation dialog built on Bits UI `AlertDialog` (`role="alertdialog"`) to replace native
`window.confirm()` calls. Focuses Cancel by default when `tone === 'danger'` so pressing Enter
never triggers an accidental destructive action.
-->
<script lang="ts">
	import { AlertDialog } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import Button from './Button.svelte';

	interface Props {
		open?: boolean;
		title: string;
		message: string;
		confirmLabel: string;
		cancelLabel?: string;
		tone?: 'danger' | 'primary';
		busy?: boolean;
		busyLabel?: string;
		error?: string | null;
		returnFocus?: () => HTMLElement | null | undefined;
		onconfirm: () => void | Promise<void>;
		oncancel?: () => void;
	}

	let {
		open = $bindable(false),
		title,
		message,
		confirmLabel,
		cancelLabel = t('accounts.cancel'),
		tone = 'danger',
		busy = false,
		busyLabel,
		error = null,
		returnFocus,
		onconfirm,
		oncancel
	}: Props = $props();

	let cancelRef = $state<HTMLButtonElement | null>(null);

	function handleCancel() {
		if (busy) return;
		open = false;
		oncancel?.();
	}

	function handleOpenAutoFocus(event: Event) {
		if (tone === 'danger' && cancelRef) {
			event.preventDefault();
			cancelRef.focus({ preventScroll: true });
		}
	}

	function handleCloseAutoFocus(event: Event) {
		const target = returnFocus?.();
		if (target && target.isConnected) {
			event.preventDefault();
			target.focus({ preventScroll: true });
		}
	}
</script>

<AlertDialog.Root
	bind:open={
		() => open,
		(next) => {
			if (!next && busy) return;
			open = next;
			if (!next) oncancel?.();
		}
	}
>
	<AlertDialog.Portal>
		<AlertDialog.Overlay
			class="fixed inset-0 z-50 bg-sunken/75 data-[state=closed]:animate-out data-[state=closed]:duration-150 data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:duration-150 data-[state=open]:fade-in-0"
		/>
		<AlertDialog.Content
			trapFocus={true}
			preventScroll={true}
			escapeKeydownBehavior={busy ? 'ignore' : 'close'}
			interactOutsideBehavior={busy ? 'ignore' : 'close'}
			onOpenAutoFocus={handleOpenAutoFocus}
			onCloseAutoFocus={handleCloseAutoFocus}
			class="fixed inset-x-0 bottom-0 z-50 flex max-h-[90dvh] w-full flex-col rounded-t-lead border border-b-0 border-line bg-panel shadow-float outline-none data-[state=closed]:animate-out data-[state=closed]:duration-150 data-[state=closed]:slide-out-to-bottom data-[state=open]:animate-in data-[state=open]:duration-200 data-[state=open]:slide-in-from-bottom sm:inset-auto sm:top-1/2 sm:left-1/2 sm:max-h-[85dvh] sm:w-[calc(100vw-2rem)] sm:max-w-md sm:-translate-x-1/2 sm:-translate-y-1/2 sm:rounded-lead sm:border-b sm:data-[state=closed]:fade-out-0 sm:data-[state=closed]:zoom-out-95 sm:data-[state=closed]:slide-out-to-bottom-0 sm:data-[state=open]:fade-in-0 sm:data-[state=open]:zoom-in-95 sm:data-[state=open]:slide-in-from-bottom-0"
		>
			<header class="shrink-0 border-b border-line px-5 py-4">
				<AlertDialog.Title class="text-title font-medium text-ink">{title}</AlertDialog.Title>
			</header>
			<div
				class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pt-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] sm:pb-5"
			>
				<AlertDialog.Description class="text-body text-ink-secondary">
					{message}
				</AlertDialog.Description>
				{#if error}
					<p class="mt-3 text-small text-loss" role="alert">{error}</p>
				{/if}
				<div class="mt-5 flex flex-wrap justify-end gap-2">
					<Button bind:ref={cancelRef} variant="secondary" disabled={busy} onclick={handleCancel}>
						{cancelLabel}
					</Button>
					<Button
						variant={tone === 'danger' ? 'danger' : 'primary'}
						disabled={busy}
						onclick={onconfirm}
					>
						{busy ? (busyLabel ?? t('settings.saving')) : confirmLabel}
					</Button>
				</div>
			</div>
		</AlertDialog.Content>
	</AlertDialog.Portal>
</AlertDialog.Root>
