<!--
@component
One classification rule row inside `SettingsList`: shows its position, pattern, target category,
match count, and consistent icon actions that delegate editing/moving/testing/deletion to
page-level dialogs.
-->
<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowLeftRight from '@lucide/svelte/icons/arrow-left-right';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Search from '@lucide/svelte/icons/search';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { t } from '#lib/i18n/index.svelte.js';
	import { kindName } from '#lib/transactions/filter.js';
	import type { Rule } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import { cn } from '#lib/ui/cn.js';
	import SettingsRow from './SettingsRow.svelte';
	import { directionName, matchesName, ruleKey } from './rules.js';

	interface Props {
		rule: Rule;
		canMoveFile: boolean;
		editable: boolean;
		first: boolean;
		last: boolean;
		reorderDisabled?: boolean;
		moving?: boolean;
		error?: string | null;
		ontry: (trigger: HTMLElement | null) => void;
		onedit: (trigger: HTMLElement | null) => void;
		onmoveto: (trigger: HTMLElement | null) => void;
		onmove: (by: -1 | 1, trigger: HTMLButtonElement | null) => void;
		onremove: (trigger: HTMLElement | null) => void;
	}

	let {
		rule,
		canMoveFile,
		editable,
		first,
		last,
		reorderDisabled = false,
		moving = false,
		error = null,
		ontry,
		onedit,
		onmoveto,
		onmove,
		onremove
	}: Props = $props();

	let matchBtn = $state<HTMLButtonElement | null>(null);
	let tryBtn = $state<HTMLButtonElement | null>(null);
	let editBtn = $state<HTMLButtonElement | null>(null);
	let moveFileBtn = $state<HTMLButtonElement | null>(null);
	let moveUpBtn = $state<HTMLButtonElement | null>(null);
	let moveDownBtn = $state<HTMLButtonElement | null>(null);
	let removeBtn = $state<HTMLButtonElement | null>(null);

	const key = $derived(ruleKey(rule));
	const canEdit = $derived(editable && !rule.fixed);
	const matchesLabel = $derived(matchesName(rule.matches, rule.counted));
	const canPreviewMatches = $derived(rule.matches !== null && rule.matches > 0);
</script>

<SettingsRow
	stackActions={canEdit}
	class="[content-visibility:auto] [contain-intrinsic-size:auto_4rem]"
>
	{#snippet leading()}
		<span class="inline-block w-6 text-right text-caption text-ink-muted tabular-nums">
			{rule.position}
		</span>
	{/snippet}

	<p class="flex min-w-0 flex-wrap items-baseline gap-x-2 text-body">
		<code class="min-w-0 truncate font-mono text-small text-ink" title={rule.match}>
			{rule.match}
		</code>
		<span class="text-ink-muted" aria-hidden="true">→</span>
		<span class="text-ink">{rule.category}</span>
	</p>
	<div class="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-caption text-ink-muted">
		<span class="inline-flex flex-wrap items-baseline gap-x-1">
			<span>{directionName(rule.direction)} ·</span>
			{#if canPreviewMatches}
				<button
					bind:this={matchBtn}
					type="button"
					aria-haspopup="dialog"
					aria-label={t('settings.showMatchesAria', {
						match: rule.match,
						matches: matchesLabel
					})}
					title={t('settings.showMatchesTitle')}
					class="-my-2 inline-flex min-h-11 cursor-pointer items-center rounded-mark text-left text-ink-secondary underline decoration-line-strong underline-offset-2 transition-colors motion-reduce:transition-none hover:text-brand hover:decoration-brand focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:min-h-0"
					onclick={() => ontry(matchBtn)}
				>
					{matchesLabel}
				</button>
			{:else}
				<span class={rule.matches === null ? 'text-caution' : ''}>
					{matchesLabel}
				</span>
			{/if}
		</span>
		{#if rule.account}
			<span
				class="inline-flex max-w-44 items-center rounded-control border border-line bg-sunken px-1.5 py-0.5 text-caption text-ink-secondary"
				title={rule.account}
			>
				<span class="sr-only">{t('settings.ruleAccountChipSr')} </span>
				<span class="truncate">{rule.account}</span>
			</span>
		{/if}
		{#if rule.kind}
			{@const kindLabel = kindName(rule.kind)}
			<span
				class="inline-flex max-w-44 items-center rounded-control border border-line bg-sunken px-1.5 py-0.5 text-caption text-ink-secondary"
				title={kindLabel}
			>
				<span class="sr-only">{t('settings.ruleKindChipSr')} </span>
				<span class="truncate">{kindLabel}</span>
			</span>
		{/if}
	</div>
	{#if editable && rule.fixed}
		<p class="text-caption text-caution">
			{t('settings.changeInFile', { file: rule.fixed })}
		</p>
	{/if}

	{#snippet actions()}
		<div
			class={cn(
				'flex items-center gap-0.5',
				canEdit &&
					'transition-opacity motion-reduce:transition-none md:opacity-0 md:group-focus-within:opacity-100 md:group-hover:opacity-100'
			)}
		>
			<Button
				bind:ref={tryBtn}
				variant="ghost"
				size="icon"
				aria-label={t('settings.tryRuleAria', { match: rule.match })}
				title={t('settings.tryPatternTitle')}
				onclick={() => ontry(tryBtn)}
			>
				<Search class="size-4" aria-hidden="true" />
			</Button>
			{#if canEdit}
				{#if canMoveFile}
					<Button
						bind:ref={moveFileBtn}
						variant="ghost"
						size="icon"
						aria-label={t('settings.moveRuleAria', { match: rule.match })}
						title={t('settings.moveRuleTitle')}
						aria-busy={moving || undefined}
						onclick={() => onmoveto(moveFileBtn)}
					>
						<ArrowLeftRight class="size-4" aria-hidden="true" />
					</Button>
				{/if}
				<Button
					bind:ref={moveUpBtn}
					variant="ghost"
					size="icon"
					data-rule-key={key}
					data-move="up"
					aria-label={t('settings.moveUpAria', { match: rule.match })}
					title={reorderDisabled
						? t('settings.rulesReorderDisabledHint')
						: t('settings.triedEarlierTitle')}
					disabled={reorderDisabled || first}
					aria-busy={moving || undefined}
					onclick={() => onmove(-1, moveUpBtn)}
				>
					<ArrowUp class="size-4" aria-hidden="true" />
				</Button>
				<Button
					bind:ref={moveDownBtn}
					variant="ghost"
					size="icon"
					data-rule-key={key}
					data-move="down"
					aria-label={t('settings.moveDownAria', { match: rule.match })}
					title={reorderDisabled
						? t('settings.rulesReorderDisabledHint')
						: t('settings.triedLaterTitle')}
					disabled={reorderDisabled || last}
					aria-busy={moving || undefined}
					onclick={() => onmove(1, moveDownBtn)}
				>
					<ArrowDown class="size-4" aria-hidden="true" />
				</Button>
			{/if}
		</div>
		{#if canEdit}
			<Button
				bind:ref={editBtn}
				variant="ghost"
				size="icon"
				aria-label={t('settings.editRuleAria', { match: rule.match })}
				title={t('settings.edit')}
				aria-busy={moving || undefined}
				class="enabled:md:opacity-65 enabled:md:group-focus-within:opacity-100 enabled:md:group-hover:opacity-100"
				onclick={() => onedit(editBtn)}
			>
				<Pencil class="size-4" aria-hidden="true" />
			</Button>
			<Button
				bind:ref={removeBtn}
				variant="danger-ghost"
				size="icon"
				aria-label={t('settings.removeRuleAria', { match: rule.match })}
				title={t('accounts.remove')}
				aria-busy={moving || undefined}
				class="enabled:md:opacity-65 enabled:md:group-focus-within:opacity-100 enabled:md:group-hover:opacity-100"
				onclick={() => onremove(removeBtn)}
			>
				<Trash class="size-4" aria-hidden="true" />
			</Button>
		{/if}
	{/snippet}

	{#snippet footer()}
		{#if error}
			<p class="mt-1.5 text-small text-loss" role="alert">{error}</p>
		{/if}
	{/snippet}
</SettingsRow>
