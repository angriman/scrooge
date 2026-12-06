<!--
@component
Sticky action bar shown whenever one or more transactions are selected: displays the selected
count, select-all-loaded and clear actions, and the primary button to bulk-change their category.
Floats clear of the mobile bottom navigation bar and below modals/side panels.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import Button from '#lib/ui/Button.svelte';

	interface Props {
		selectedCount: number;
		selectableCount: number;
		changeTrigger?: HTMLButtonElement | null;
		onselectall: () => void;
		onclear: () => void;
		onopen: () => void;
	}

	let {
		selectedCount,
		selectableCount,
		changeTrigger = $bindable(null),
		onselectall,
		onclear,
		onopen
	}: Props = $props();

	const allSelected = $derived(selectableCount > 0 && selectedCount >= selectableCount);
	const countLabel = $derived(
		selectedCount === 1
			? t('transactions.selectedOne')
			: t('transactions.selectedMany', { count: selectedCount })
	);
</script>

{#if selectedCount > 0}
	<div
		role="region"
		aria-label={t('transactions.selectionBarAria')}
		class="sticky bottom-[calc(4rem+env(safe-area-inset-bottom))] z-30 mt-4 flex flex-wrap items-center justify-between gap-2 rounded-panel border border-line-strong bg-panel px-3 py-2.5 shadow-float sm:gap-3 sm:px-4 md:bottom-4"
	>
		<div class="flex flex-wrap items-center gap-x-2 gap-y-1">
			<span class="text-small font-medium text-ink tabular-nums" aria-live="polite">
				{countLabel}
			</span>
			<Button variant="ghost" size="sm" onclick={onselectall} disabled={allSelected}>
				{t('transactions.selectAllLoaded')}
			</Button>
			<Button variant="ghost" size="sm" onclick={onclear}>
				{t('transactions.clearSelection')}
			</Button>
		</div>

		<Button
			bind:ref={changeTrigger}
			variant="primary"
			size="md"
			aria-haspopup="dialog"
			onclick={onopen}
			class="ml-auto"
		>
			{t('transactions.saveCategory')}
		</Button>
	</div>
{/if}
