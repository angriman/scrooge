<!--
@component
One category row inside `SettingsList`: displays its name, unmatched fallback hint, committed row
count, and either reorder + `Edit` action buttons (editable custom categories) or a `Built in`
badge (system categories).
-->
<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Pencil from '@lucide/svelte/icons/pencil';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { ListedCategory } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import { cn } from '#lib/ui/cn.js';
	import SettingsRow from './SettingsRow.svelte';
	import { categoryKey, rowsName } from './categories.js';

	interface Props {
		category: ListedCategory;
		/** What the config gives rows no rule matches. */
		unmatched: string | null;
		editable: boolean;
		first?: boolean;
		last?: boolean;
		moving?: boolean;
		onmove?: (by: -1 | 1, trigger: HTMLButtonElement | null) => void;
		onedit: (trigger: HTMLElement | null) => void;
	}

	let {
		category,
		unmatched,
		editable,
		first = false,
		last = false,
		moving = false,
		onmove,
		onedit
	}: Props = $props();

	let moveUpBtn = $state<HTMLButtonElement | null>(null);
	let moveDownBtn = $state<HTMLButtonElement | null>(null);
	let editBtn = $state<HTMLButtonElement | null>(null);

	const key = $derived(categoryKey(category));
	const canEdit = $derived(editable && !category.built_in);
	const hasTrailing = $derived(canEdit || category.built_in);
</script>

{#snippet actions()}
	{#if canEdit}
		<span class="inline-flex items-center gap-0.5 sm:min-h-8 sm:w-28 sm:shrink-0 sm:justify-end">
			<Button
				bind:ref={moveUpBtn}
				variant="ghost"
				size="icon"
				data-category-key={key}
				data-move="up"
				aria-label={t('settings.moveCategoryUpAria', { name: category.name })}
				title={t('settings.moveUpTitle')}
				disabled={first}
				aria-busy={moving || undefined}
				class="transition-[color,background-color,opacity] motion-reduce:transition-none enabled:md:opacity-65 enabled:md:group-focus-within:opacity-100 enabled:md:group-hover:opacity-100 disabled:md:opacity-25 disabled:md:group-focus-within:opacity-45 disabled:md:group-hover:opacity-45"
				onclick={() => onmove?.(-1, moveUpBtn)}
			>
				<ArrowUp class="size-4" aria-hidden="true" />
			</Button>
			<Button
				bind:ref={moveDownBtn}
				variant="ghost"
				size="icon"
				data-category-key={key}
				data-move="down"
				aria-label={t('settings.moveCategoryDownAria', { name: category.name })}
				title={t('settings.moveDownTitle')}
				disabled={last}
				aria-busy={moving || undefined}
				class="transition-[color,background-color,opacity] motion-reduce:transition-none enabled:md:opacity-65 enabled:md:group-focus-within:opacity-100 enabled:md:group-hover:opacity-100 disabled:md:opacity-25 disabled:md:group-focus-within:opacity-45 disabled:md:group-hover:opacity-45"
				onclick={() => onmove?.(1, moveDownBtn)}
			>
				<ArrowDown class="size-4" aria-hidden="true" />
			</Button>
			<Button
				bind:ref={editBtn}
				variant="ghost"
				size="icon"
				aria-label={t('settings.editCategoryAria', { name: category.name })}
				title={t('settings.edit')}
				aria-busy={moving || undefined}
				onclick={() => onedit(editBtn)}
			>
				<Pencil class="size-4" aria-hidden="true" />
			</Button>
		</span>
	{:else if category.built_in}
		<span
			class={cn(
				'inline-flex items-center',
				editable && 'sm:min-h-8 sm:w-28 sm:shrink-0 sm:justify-end'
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

<SettingsRow
	align="center"
	stackActions={false}
	actions={hasTrailing ? actions : undefined}
	class="[content-visibility:auto] [contain-intrinsic-size:auto_3.25rem]"
>
	<div
		class="flex flex-col gap-0.5 sm:min-h-8 sm:flex-row sm:items-center sm:justify-between sm:gap-2"
	>
		<div class="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5">
			<span class="text-body break-words text-ink">{category.name}</span>
			{#if category.name === unmatched}
				<span class="text-caption text-ink-muted">
					{t('settings.unmatchedHint')}
				</span>
			{/if}
		</div>
		<span class="text-caption text-ink-muted tabular-nums sm:shrink-0 sm:text-right">
			{rowsName(category.rows)}
		</span>
	</div>
</SettingsRow>
