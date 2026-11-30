<!--
@component
A wide modal dialog that shows a chart's underlying tabular data paired with a client-side CSV
download action for the currently displayed range.
-->
<script lang="ts">
	import Download from '@lucide/svelte/icons/download';
	import type { Snippet } from 'svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import Dialog from './Dialog.svelte';
	import { cn } from './cn.js';

	interface Props {
		open: boolean;
		title: string;
		description?: string;
		onclose: () => void;
		returnFocus?: () => HTMLElement | null | undefined;
		/** Triggered when the reader clicks Download CSV. */
		ondownload: () => void;
		/** False while data is still loading, failed, or empty. */
		canDownload?: boolean;
		children: Snippet;
		class?: string;
	}

	let {
		open,
		title,
		description,
		onclose,
		returnFocus,
		ondownload,
		canDownload = true,
		children,
		class: className
	}: Props = $props();
</script>

<Dialog {open} {title} {description} {onclose} {returnFocus} class={cn('sm:max-w-5xl', className)}>
	{#snippet actions()}
		<button
			type="button"
			disabled={!canDownload}
			onclick={ondownload}
			class="inline-flex min-h-11 items-center gap-1.5 rounded-control border border-line bg-sunken px-3 py-1.5 text-small text-ink-secondary transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-40 sm:min-h-0 sm:py-1 dark:hover:bg-raised"
		>
			<Download class="size-3.5 shrink-0" aria-hidden="true" />
			<span>{t('ui.downloadCsv')}</span>
		</button>
	{/snippet}
	{@render children()}
</Dialog>
