<!--
@component
One more category, for a row that fits none: an expense under one of the groups there are or
in a group of its own, income, or a move between accounts. Every import from now on has it.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import type { ListedCategory } from '#lib/types.js';

	interface Props {
		/** The top-level expense categories it can go under. */
		under: string[];
		onadd: (name: string, side: string, group: string) => Promise<string | null>;
		/** What opens the form. */
		summary?: string;
	}

	let { under, onadd, summary = t('import.addCategorySummaryDefault') }: Props = $props();

	let name = $state('');
	let side = $state<ListedCategory['side']>('expenses');
	let group = $state('');
	let adding = $state(false);
	let problem = $state<string | null>(null);

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		adding = true;
		problem = await onadd(name, side, side === 'expenses' ? group : '');
		adding = false;
		if (!problem) name = '';
	}

	const field =
		'h-11 rounded-control border border-line bg-raised px-2 text-small text-ink focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8';
</script>

<details class="group rounded-panel border border-line bg-panel p-4 sm:p-5">
	<summary
		class="-my-3 min-h-11 cursor-pointer py-3 text-body text-ink-secondary marker:text-ink-muted hover:text-ink sm:my-0 sm:min-h-0 sm:py-0"
	>
		{summary}
	</summary>
	<form onsubmit={submit} class="mt-3 flex flex-wrap items-end gap-3">
		<label class="flex flex-col gap-1 text-caption text-ink-secondary">
			{t('import.categoryNameLabel')}
			<input bind:value={name} required maxlength="60" class="{field} w-56" />
		</label>
		<label class="flex flex-col gap-1 text-caption text-ink-secondary">
			{t('import.categoryTypeLabel')}
			<select bind:value={side} class={field}>
				<option value="expenses">{t('settings.sideExpenses')}</option>
				<option value="income">{t('settings.sideIncome')}</option>
				<option value="transfer">{t('settings.sideTransfer')}</option>
			</select>
		</label>
		{#if side === 'expenses'}
			<label class="flex flex-col gap-1 text-caption text-ink-secondary">
				{t('import.categoryGroupLabel')}
				<select bind:value={group} class={field}>
					<option value="">{t('import.ownGroupOption')}</option>
					{#each under as each (each)}
						<option value={each}>{each}</option>
					{/each}
				</select>
			</label>
		{/if}
		<button
			type="submit"
			disabled={adding}
			class="h-11 rounded-control border border-line px-3 text-small text-ink hover:border-line-strong disabled:opacity-60 sm:h-8"
		>
			{t(adding ? 'import.adding' : 'import.addCategoryButton')}
		</button>
		{#if problem}<p class="w-full text-small text-loss" role="alert">{problem}</p>{/if}
	</form>
</details>
