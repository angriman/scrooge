<!--
@component
One category row inside `SettingsList`: displays its name, badges, committed row count, and
consistent icon actions (Rename, Move, Merge, Remove) that open page-level dialogs.
-->
<script lang="ts">
	import FolderInput from '@lucide/svelte/icons/folder-input';
	import Merge from '@lucide/svelte/icons/merge';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { ListedCategory } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import SettingsRow from './SettingsRow.svelte';
	import { mergeable, movable, removable, renamable, rowsName } from './categories.js';

	interface Props {
		category: ListedCategory;
		canMerge: boolean;
		/** What the config gives rows no rule matches. */
		unmatched: string | null;
		editable: boolean;
		onrename: (trigger: HTMLElement | null) => void;
		onmove: (trigger: HTMLElement | null) => void;
		onmerge: (trigger: HTMLElement | null) => void;
		onremove: (trigger: HTMLElement | null) => void;
	}

	let { category, canMerge, unmatched, editable, onrename, onmove, onmerge, onremove }: Props =
		$props();

	let renameBtn = $state<HTMLButtonElement | null>(null);
	let moveBtn = $state<HTMLButtonElement | null>(null);
	let mergeBtn = $state<HTMLButtonElement | null>(null);
	let removeBtn = $state<HTMLButtonElement | null>(null);
</script>

<SettingsRow>
	<div class="flex flex-wrap items-center gap-1.5">
		<span class="text-body text-ink">{category.name}</span>
		{#if category.built_in}
			<span class="rounded-control bg-sunken px-1.5 py-0.5 text-caption text-ink-muted">
				{t('settings.builtInBadge')}
			</span>
		{/if}
		{#if category.name === unmatched}
			<span class="text-caption text-ink-muted" title="scrooge.yaml: unmatched">
				{t('settings.unmatchedHint')}
			</span>
		{/if}
	</div>

	{#snippet actions()}
		<span class="mr-1 text-caption text-ink-muted tabular-nums">{rowsName(category.rows)}</span>
		{#if editable}
			{#if renamable(category, unmatched)}
				<Button
					bind:ref={renameBtn}
					variant="ghost"
					size="icon"
					aria-label={t('settings.renameCategoryAria', { name: category.name })}
					title={t('settings.rename')}
					onclick={() => onrename(renameBtn)}
				>
					<Pencil class="size-4" aria-hidden="true" />
				</Button>
			{/if}
			{#if movable(category)}
				<Button
					bind:ref={moveBtn}
					variant="ghost"
					size="icon"
					aria-label={t('settings.moveCategoryAria', { name: category.name })}
					title={t('settings.move')}
					onclick={() => onmove(moveBtn)}
				>
					<FolderInput class="size-4" aria-hidden="true" />
				</Button>
			{/if}
			{#if canMerge && mergeable(category, unmatched)}
				<Button
					bind:ref={mergeBtn}
					variant="ghost"
					size="icon"
					aria-label={t('settings.mergeCategoryAria', { name: category.name })}
					title={t('settings.merge')}
					onclick={() => onmerge(mergeBtn)}
				>
					<Merge class="size-4" aria-hidden="true" />
				</Button>
			{/if}
			{#if removable(category, unmatched)}
				<Button
					bind:ref={removeBtn}
					variant="danger-ghost"
					size="icon"
					aria-label={t('settings.removeCategoryAria', { name: category.name })}
					title={t('accounts.remove')}
					onclick={() => onremove(removeBtn)}
				>
					<Trash class="size-4" aria-hidden="true" />
				</Button>
			{/if}
		{/if}
	{/snippet}
</SettingsRow>
