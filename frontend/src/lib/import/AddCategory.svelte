<!--
@component
One more category, for a row that fits none: an expense under an existing group, a brand-new named
group, or a group of its own; income; or a move between accounts. Every import from now on has it.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import { NEW_GROUP_OPTION, OWN_GROUP_OPTION } from '#lib/settings/categories.js';
	import type { ListedCategory } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import { controlClass } from '#lib/ui/field.js';

	interface Props {
		/** The top-level expense categories it can go under. */
		under: string[];
		onadd: (name: string, side: string, group: string, newGroup?: string) => Promise<string | null>;
		/** What opens the form. */
		summary?: string;
	}

	let { under, onadd, summary = t('import.addCategorySummaryDefault') }: Props = $props();

	let name = $state('');
	let side = $state<ListedCategory['side']>('expenses');
	let group = $state(OWN_GROUP_OPTION);
	let newGroup = $state('');
	let adding = $state(false);
	let problem = $state<string | null>(null);

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (adding) return;
		const isNewGroup = side === 'expenses' && group === NEW_GROUP_OPTION;
		const chosenGroup =
			side !== 'expenses' || group === OWN_GROUP_OPTION || isNewGroup ? '' : group;
		adding = true;
		problem = null;
		try {
			problem = await onadd(name, side, chosenGroup, isNewGroup ? newGroup.trim() : undefined);
			if (!problem) {
				name = '';
				if (isNewGroup) {
					group = OWN_GROUP_OPTION;
					newGroup = '';
				}
			}
		} finally {
			adding = false;
		}
	}
</script>

<details class="group rounded-panel border border-line bg-panel p-4 sm:p-5">
	<summary
		class="-my-3 min-h-11 cursor-pointer py-3 text-body text-ink-secondary marker:text-ink-muted hover:text-ink sm:my-0 sm:min-h-0 sm:py-0"
	>
		{summary}
	</summary>
	<form onsubmit={submit} class="mt-3 flex flex-wrap items-end gap-3">
		<label class="flex w-full flex-col gap-1 text-caption text-ink-secondary sm:w-auto">
			{t('import.categoryNameLabel')}
			<input
				bind:value={name}
				required
				maxlength="60"
				class={controlClass({ className: 'w-full sm:w-56' })}
			/>
		</label>
		<label class="flex w-full flex-col gap-1 text-caption text-ink-secondary sm:w-auto">
			{t('import.categoryTypeLabel')}
			<select bind:value={side} class={controlClass({ className: 'w-full sm:w-auto' })}>
				<option value="expenses">{t('settings.sideExpenses')}</option>
				<option value="income">{t('settings.sideIncome')}</option>
				<option value="transfer">{t('settings.sideTransfer')}</option>
			</select>
		</label>
		{#if side === 'expenses'}
			<label class="flex w-full flex-col gap-1 text-caption text-ink-secondary sm:w-auto">
				{t('import.categoryGroupLabel')}
				<select bind:value={group} class={controlClass({ className: 'w-full sm:w-auto' })}>
					<option value={OWN_GROUP_OPTION}>{t('import.ownGroupOption')}</option>
					{#each under as each (each)}
						<option value={each}>{each}</option>
					{/each}
					<option value={NEW_GROUP_OPTION}>{t('settings.newGroupOption')}</option>
				</select>
			</label>
			{#if group === NEW_GROUP_OPTION}
				<label class="flex w-full flex-col gap-1 text-caption text-ink-secondary sm:w-auto">
					{t('settings.newGroupNameLabel')}
					<input
						bind:value={newGroup}
						required
						maxlength="60"
						placeholder={t('settings.newGroupPlaceholder')}
						class={controlClass({ className: 'w-full sm:w-48' })}
					/>
				</label>
			{/if}
		{/if}
		<Button type="submit" variant="secondary" aria-busy={adding || undefined}>
			{t(adding ? 'import.adding' : 'import.addCategoryButton')}
		</Button>
		{#if problem}<p class="w-full text-small text-loss" role="alert">{problem}</p>{/if}
	</form>
</details>
