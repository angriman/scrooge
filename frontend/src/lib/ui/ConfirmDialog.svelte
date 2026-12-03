<!--
@component
Confirmation dialog built on `Dialog.svelte` to replace native `window.confirm()` calls.
Focuses Cancel by default when `tone === 'danger'` so pressing Enter never triggers an accidental
destructive action.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import Button from './Button.svelte';
	import Dialog from './Dialog.svelte';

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

	function handleCancel() {
		if (busy) return;
		open = false;
		oncancel?.();
	}
</script>

<Dialog bind:open {title} dismissible={!busy} onclose={() => oncancel?.()} {returnFocus}>
	<p class="text-body text-ink-secondary">{message}</p>
	{#if error}
		<p class="mt-3 text-small text-loss" role="alert">{error}</p>
	{/if}
	<div class="mt-5 flex flex-wrap justify-end gap-2">
		<Button
			variant="secondary"
			disabled={busy}
			autofocus={tone === 'danger' ? true : undefined}
			onclick={handleCancel}
		>
			{cancelLabel}
		</Button>
		<Button variant={tone === 'danger' ? 'danger' : 'primary'} disabled={busy} onclick={onconfirm}>
			{busy ? (busyLabel ?? t('settings.saving')) : confirmLabel}
		</Button>
	</div>
</Dialog>
