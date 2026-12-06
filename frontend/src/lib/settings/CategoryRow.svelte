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
	import { cn } from '#lib/ui/cn.js';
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

	const canRename = $derived(editable && renamable(category, unmatched));
	const canMove = $derived(editable && movable(category));
	const canMergeRow = $derived(editable && canMerge && mergeable(category, unmatched));
	const canRemove = $derived(editable && removable(category, unmatched));
	const hasActions = $derived(canRename || canMove || canMergeRow || canRemove);
</script>

<SettingsRow
	align="center"
	stackActions={hasActions}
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
				category.built_in || hasActions ? 'mr-1' : editable && 'sm:mr-1'
			)}
		>
			{rowsName(category.rows)}
		</span>
		{#if hasActions}
			<div
				class="ml-auto grid grid-cols-[repeat(4,2.75rem)] items-center gap-1 sm:ml-0 sm:grid-cols-[repeat(4,2rem)]"
			>
				{#if canRename}
					<Button
						bind:ref={renameBtn}
						variant="ghost"
						size="icon"
						class="col-start-1"
						aria-label={t('settings.renameCategoryAria', { name: category.name })}
						title={t('settings.rename')}
						onclick={() => onrename(renameBtn)}
					>
						<Pencil class="size-4" aria-hidden="true" />
					</Button>
				{/if}
				{#if canMove}
					<Button
						bind:ref={moveBtn}
						variant="ghost"
						size="icon"
						class="col-start-2"
						aria-label={t('settings.moveCategoryAria', { name: category.name })}
						title={t('settings.move')}
						onclick={() => onmove(moveBtn)}
					>
						<FolderInput class="size-4" aria-hidden="true" />
					</Button>
				{/if}
				{#if canMergeRow}
					<Button
						bind:ref={mergeBtn}
						variant="ghost"
						size="icon"
						class="col-start-3"
						aria-label={t('settings.mergeCategoryAria', { name: category.name })}
						title={t('settings.merge')}
						onclick={() => onmerge(mergeBtn)}
					>
						<Merge class="size-4" aria-hidden="true" />
					</Button>
				{/if}
				{#if canRemove}
					<Button
						bind:ref={removeBtn}
						variant="danger-ghost"
						size="icon"
						class="col-start-4"
						aria-label={t('settings.removeCategoryAria', { name: category.name })}
						title={t('accounts.remove')}
						onclick={() => onremove(removeBtn)}
					>
						<Trash class="size-4" aria-hidden="true" />
					</Button>
				{/if}
			</div>
		{:else if editable || category.built_in}
			<span
				class={cn(
					'items-center',
					category.built_in ? 'inline-flex' : 'hidden sm:inline-flex',
					editable && 'sm:min-h-8 sm:w-35 sm:shrink-0 sm:justify-end'
				)}
				aria-hidden={!category.built_in || undefined}
			>
				{#if category.built_in}
					<span
						class="inline-flex shrink-0 items-center rounded-control bg-sunken px-2 py-1 text-caption leading-none whitespace-nowrap text-ink-muted"
					>
						{t('settings.builtInBadge')}
					</span>
				{/if}
			</span>
		{/if}
	{/snippet}
</SettingsRow>
