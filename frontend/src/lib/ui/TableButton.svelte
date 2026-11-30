<!--
@component
A subtle secondary icon button placed alongside a chart's header controls to open its underlying
data table in a dialog.
-->
<script lang="ts">
	import Table2 from '@lucide/svelte/icons/table-2';
	import { cn } from './cn.js';

	interface Props {
		/** Accessible label and tooltip describing the table that opens. */
		label: string;
		/** Whether the table dialog is currently open. */
		open: boolean;
		onclick: () => void;
		/** Bindable button reference for returning focus when the dialog closes. */
		ref?: HTMLButtonElement | null;
		class?: string;
	}

	let { label, open, onclick, ref = $bindable(null), class: className }: Props = $props();
</script>

<button
	bind:this={ref}
	type="button"
	aria-label={label}
	title={label}
	aria-haspopup="dialog"
	aria-expanded={open}
	{onclick}
	class={cn(
		'inline-flex size-11 shrink-0 items-center justify-center rounded-control border border-line bg-sunken text-ink-secondary transition-colors hover:border-line-strong hover:text-ink sm:size-8',
		open && 'border-line-strong bg-raised text-ink',
		className
	)}
>
	<Table2 class="size-4" aria-hidden="true" />
</button>
