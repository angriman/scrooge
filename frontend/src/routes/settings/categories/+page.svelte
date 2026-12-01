<script lang="ts">
	import { invalidate, invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import AddCategory from '#lib/import/AddCategory.svelte';
	import CategorySelect from '#lib/import/CategorySelect.svelte';
	import CategoryRow from '#lib/settings/CategoryRow.svelte';
	import { categoryKey, mergeInto, sections, unmatchedOptions } from '#lib/settings/categories.js';
	import Panel from '#lib/ui/Panel.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const token = $derived(data.session.token);
	const listed = $derived(data.categories);
	const fallbackChoices = $derived(unmatchedOptions(listed.categories));

	let selectedUnmatched = $state('');
	let savingUnmatched = $state(false);
	let unmatchedProblem = $state<string | null>(null);

	$effect(() => {
		selectedUnmatched = listed.unmatched ?? '';
	});

	async function updateUnmatched(next: string) {
		if (!listed.unmatched_editable || savingUnmatched) return;
		const wanted = next || null;
		if (wanted === listed.unmatched) return;
		savingUnmatched = true;
		unmatchedProblem = null;
		try {
			const done = await send('/api/settings/categories/unmatched', { unmatched: wanted }, token);
			if (!done.ok) {
				unmatchedProblem = errorMessage(done);
				selectedUnmatched = listed.unmatched ?? '';
				return;
			}
			await invalidateAll();
		} finally {
			savingUnmatched = false;
		}
	}

	async function change(path: string, body: unknown): Promise<string | null> {
		const done = await send(`/api/settings/${path}`, body, token);
		if (!done.ok) return errorMessage(done);
		await invalidate('api:settings:categories');
		return null;
	}

	const add = (name: string, side: string, group: string) =>
		change('categories/add', { name, side, group });
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionCategories') })}</title>
</svelte:head>

<div class="flex flex-col gap-6">
	<Panel title={t('settings.unmatchedTitle')} note={t('settings.unmatchedNote')}>
		<div class="flex flex-wrap items-center gap-2">
			<CategorySelect
				bind:value={selectedUnmatched}
				leaves={fallbackChoices}
				label={t('settings.unmatchedLabel')}
				placeholder={t('settings.unmatchedNoneOption')}
				disabled={!listed.unmatched_editable || savingUnmatched}
				onchange={updateUnmatched}
			/>
			{#if listed.unmatched_editable && listed.unmatched !== null}
				<button
					type="button"
					disabled={savingUnmatched}
					onclick={() => updateUnmatched('')}
					class="h-11 rounded-control border border-line px-3 text-small text-ink-secondary hover:text-ink disabled:opacity-60 sm:h-8"
				>
					{t('settings.unmatchedClear')}
				</button>
			{/if}
		</div>
		{#if unmatchedProblem}
			<p class="mt-2 text-small text-loss" role="alert">{unmatchedProblem}</p>
		{/if}
		<p class="mt-4 text-caption text-ink-muted">
			{#if listed.unmatched_editable}
				{t('settings.unmatchedSavedHint')}
			{:else if data.session.read_only}
				{t('settings.unmatchedReadOnlyHint')}
			{:else}
				{t('settings.unmatchedNoConfigHint')}
			{/if}
		</p>
	</Panel>

	<Panel title={t('settings.categoriesTitle')} note={t('settings.categoriesNote')}>
		{#each listed.errors as error (error)}
			<p class="mb-2 text-small text-caution" role="status">{error}</p>
		{/each}
		<div class="flex flex-col gap-4">
			{#each sections(listed.categories) as section (section.heading)}
				<section>
					<h3 class="text-caption font-medium text-ink-secondary">{section.heading}</h3>
					<ul class="divide-y divide-line">
						{#each section.categories as category (categoryKey(category))}
							<CategoryRow
								{category}
								into={mergeInto(listed.categories, category)}
								groups={listed.groups}
								unmatched={listed.unmatched}
								editable={listed.editable}
								onrename={(to) => change('categories/rename', { name: category.name, to })}
								onmerge={(into) => change('categories/merge', { name: category.name, into })}
								onmove={(under) => change('categories/move', { name: category.name, under })}
								onremove={() => change('categories/remove', { name: category.name })}
							/>
						{/each}
					</ul>
				</section>
			{/each}
			{#if listed.editable}
				<AddCategory under={listed.groups} onadd={add} summary={t('settings.addCategorySummary')} />
			{/if}
		</div>
	</Panel>
</div>
