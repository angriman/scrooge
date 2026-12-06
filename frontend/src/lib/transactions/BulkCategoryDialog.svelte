<!--
@component
Modal dialog to assign a category to multiple selected transactions in one atomic update.
Uses `CategoryPicker` and notes when the selection spans multiple owners or accounts.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import type { Headed } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import CategoryPicker from './CategoryPicker.svelte';
	import type { SelectionSummary } from './selection.js';

	interface Props {
		open: boolean;
		summary: SelectionSummary;
		leaves: Headed[];
		groups?: string[];
		defaultSide?: 'expenses' | 'income';
		editable?: boolean;
		token?: string;
		returnFocus?: () => HTMLElement | null | undefined;
		onclose: () => void;
		onsave: (category: string) => Promise<void>;
		oncategoryadded?: (name: string) => void | Promise<void>;
	}

	let {
		open,
		summary,
		leaves,
		groups,
		defaultSide = 'expenses',
		editable = false,
		token = '',
		returnFocus,
		onclose,
		onsave,
		oncategoryadded
	}: Props = $props();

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
	class="sm:max-w-2xl"
>
	<form onsubmit={submit} class="space-y-4">
		{#if scopeNote}
			<p class="rounded-control bg-sunken px-3 py-2 text-small text-ink-secondary">{scopeNote}</p>
		{/if}

		<div class="space-y-1.5">
			<div class="flex items-center justify-between gap-2">
				<label for="bulk-category-search" class="block text-small text-ink-secondary">
					{t('transactions.chipCategory')}
				</label>
				{#if category}
					<span class="min-w-0 truncate text-caption font-medium text-brand">{category}</span>
				{/if}
			</div>
			<CategoryPicker
				id="bulk-category-search"
				bind:value={category}
				{leaves}
				{groups}
				{defaultSide}
				{editable}
				{token}
				disabled={saving}
				resetKey={open}
				{oncategoryadded}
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
