<!--
@component
Modal dialog to assign a category to multiple selected transactions in one atomic update.
Reuses `CategorySelect` and notes when the selection spans multiple owners or accounts.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import CategorySelect from '#lib/import/CategorySelect.svelte';
	import type { Headed } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import type { SelectionSummary } from './selection.js';

	interface Props {
		open: boolean;
		summary: SelectionSummary;
		leaves: Headed[];
		returnFocus?: () => HTMLElement | null | undefined;
		onclose: () => void;
		onsave: (category: string) => Promise<void>;
	}

	let { open, summary, leaves, returnFocus, onclose, onsave }: Props = $props();

	let displayed = $state<SelectionSummary>({ count: 0, owners: [], accountCount: 0, items: [] });
	let category = $state('');
	let saving = $state(false);
	let problem = $state<string | null>(null);

	$effect(() => {
		if (open) {
			displayed = summary;
			category = '';
			problem = null;
		}
	});

	const shown = $derived(open ? summary : displayed);
	const description = $derived(
		shown.count === 1
			? t('transactions.bulkDialogOne')
			: t('transactions.bulkDialogMany', { count: shown.count })
	);
	const scopeNote = $derived.by(() => {
		const multiOwners = shown.owners.length > 1;
		const multiAccounts = shown.accountCount > 1;
		if (multiOwners && multiAccounts) {
			return t('transactions.bulkScopeOwnersAccounts', {
				owners: shown.owners.length,
				accounts: shown.accountCount
			});
		}
		if (multiOwners) return t('transactions.bulkScopeOwners', { owners: shown.owners.length });
		if (multiAccounts) {
			return t('transactions.bulkScopeAccounts', { accounts: shown.accountCount });
		}
		return null;
	});

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (!open || !category || saving) return;
		saving = true;
		problem = null;
		try {
			await onsave(category);
			onclose();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			saving = false;
		}
	}
</script>

<Dialog
	{open}
	title={t('transactions.bulkDialogTitle')}
	{description}
	dismissible={!saving}
	{onclose}
	{returnFocus}
>
	<form onsubmit={submit} class="space-y-4">
		{#if scopeNote}
			<p class="rounded-control bg-sunken px-3 py-2 text-small text-ink-secondary">{scopeNote}</p>
		{/if}

		<div class="space-y-1.5">
			<label for="bulk-category-select" class="block text-small text-ink-secondary">
				{t('transactions.chipCategory')}
			</label>
			<CategorySelect
				id="bulk-category-select"
				bind:value={category}
				{leaves}
				label={t('transactions.chipCategory')}
				disabled={saving}
				class="w-full"
			/>
		</div>

		{#if problem}
			<p class="text-small text-loss" role="alert">{problem}</p>
		{/if}

		<div class="flex justify-end gap-2 pt-1">
			<Button variant="ghost" onclick={onclose} disabled={saving}>
				{t('accounts.cancel')}
			</Button>
			<Button type="submit" variant="primary" disabled={saving || !category}>
				{t(saving ? 'transactions.savingCategory' : 'transactions.saveCategory')}
			</Button>
		</div>
	</form>
</Dialog>
