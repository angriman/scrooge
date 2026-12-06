<!--
@component
One category row inside `SettingsList`: displays its name, unmatched fallback hint, committed row
count, and either a single `Edit` action button (editable custom categories) or a `Built in` badge
(system categories).
-->
<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { ListedCategory } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import { cn } from '#lib/ui/cn.js';
	import SettingsRow from './SettingsRow.svelte';
	import { rowsName } from './categories.js';

	interface Props {
		category: ListedCategory;
		/** What the config gives rows no rule matches. */
		unmatched: string | null;
		editable: boolean;
		onedit: (trigger: HTMLElement | null) => void;
	}

	let { category, unmatched, editable, onedit }: Props = $props();

	let editBtn = $state<HTMLButtonElement | null>(null);

	const canEdit = $derived(editable && !category.built_in);
</script>

<SettingsRow
	align="center"
	stackActions={false}
	class="[content-visibility:auto] [contain-intrinsic-size:auto_3.25rem]"
>
	<div class="flex flex-wrap items-center gap-1.5 sm:min-h-8">
		<span class="text-body text-ink">{category.name}</span>
		{#if category.name === unmatched}
			<span class="text-caption text-ink-muted">
				{t('settings.unmatchedHint')}
			</span>
		{/if}
	</div>

	{#snippet actions()}
		<span
			class={cn(
				'text-caption text-ink-muted tabular-nums sm:text-right',
				(category.built_in || canEdit) && 'mr-1'
			)}
		>
			{rowsName(category.rows)}
		</span>
		{#if canEdit}
			<span class="inline-flex items-center sm:min-h-8 sm:w-20 sm:shrink-0 sm:justify-end">
				<Button
					bind:ref={editBtn}
					variant="ghost"
					size="icon"
					aria-label={t('settings.editCategoryAria', { name: category.name })}
					title={t('settings.edit')}
					onclick={() => onedit(editBtn)}
				>
					<Pencil class="size-4" aria-hidden="true" />
				</Button>
			</span>
		{:else if category.built_in}
			<span
				class={cn(
					'inline-flex items-center',
					editable && 'sm:min-h-8 sm:w-20 sm:shrink-0 sm:justify-end'
				)}
			>
				<span
					class="inline-flex shrink-0 items-center rounded-control bg-sunken px-2 py-1 text-caption leading-none whitespace-nowrap text-ink-muted"
				>
					{t('settings.builtInBadge')}
				</span>
			</span>
		{/if}
	{/snippet}
</SettingsRow>
