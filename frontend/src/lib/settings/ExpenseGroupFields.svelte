<!--
@component
Shared expense-category group selector (`OWN_GROUP_OPTION`, existing groups, and
`NEW_GROUP_OPTION`) with the conditional new-group name input. Used in Settings -> Categories
add/edit dialogs and Import's inline AddCategory form.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import { NEW_GROUP_OPTION, OWN_GROUP_OPTION } from '#lib/settings/categories.js';
	import Field from '#lib/ui/Field.svelte';
	import { controlClass } from '#lib/ui/field.js';

	interface Props {
		group: string;
		newGroup: string;
		groups: readonly string[];
		/** Label for `OWN_GROUP_OPTION` (defaults to `import.ownGroupOption`). */
		ownGroupLabel?: string;
		disabled?: boolean;
		layout?: 'dialog' | 'inline';
	}

	let {
		group = $bindable(),
		newGroup = $bindable(),
		groups,
		ownGroupLabel = t('import.ownGroupOption'),
		disabled = false,
		layout = 'dialog'
	}: Props = $props();
</script>

{#if layout === 'inline'}
	<label class="flex w-full flex-col gap-1 text-caption text-ink-secondary sm:w-auto">
		{t('import.categoryGroupLabel')}
		<select bind:value={group} {disabled} class={controlClass({ className: 'w-full sm:w-auto' })}>
			<option value={OWN_GROUP_OPTION}>{ownGroupLabel}</option>
			{#each groups as each (each)}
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
				{disabled}
				class={controlClass({ className: 'w-full sm:w-48' })}
			/>
		</label>
	{/if}
{:else}
	<Field label={t('import.categoryGroupLabel')}>
		<select bind:value={group} {disabled} class={controlClass({ className: 'w-full' })}>
			<option value={OWN_GROUP_OPTION}>{ownGroupLabel}</option>
			{#each groups as each (each)}
				<option value={each}>{each}</option>
			{/each}
			<option value={NEW_GROUP_OPTION}>{t('settings.newGroupOption')}</option>
		</select>
	</Field>
	{#if group === NEW_GROUP_OPTION}
		<Field label={t('settings.newGroupNameLabel')}>
			<input
				bind:value={newGroup}
				required
				maxlength="60"
				placeholder={t('settings.newGroupPlaceholder')}
				{disabled}
				class={controlClass({ className: 'w-full' })}
			/>
		</Field>
	{/if}
{/if}
