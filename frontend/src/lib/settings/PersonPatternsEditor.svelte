<!--
@component
Shared list editor for a person's counterparty regex patterns inside Add Person / Edit Patterns
dialogs, with an embedded `PatternTest` panel so regexes can be tested without leaving the dialog.
-->
<script lang="ts">
	import Plus from '@lucide/svelte/icons/plus';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { tick } from 'svelte';
	import { t } from '#lib/i18n/index.svelte.js';
	import Button from '#lib/ui/Button.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import PatternTest from './PatternTest.svelte';

	interface Props {
		patterns: string[];
		token: string;
		disabled?: boolean;
	}

	let { patterns = $bindable([]), token, disabled = false }: Props = $props();

	let activeTestIndex = $state<number | null>(null);
	let testSample = $state('');
	let tester = $state<PatternTest>();

	const activePattern = $derived(
		activeTestIndex !== null && activeTestIndex < patterns.length ? patterns[activeTestIndex] : ''
	);

	async function tryIndex(index: number) {
		const pattern = patterns[index];
		if (!pattern?.trim()) return;
		activeTestIndex = index;
		await tick();
		await tester?.run(pattern);
	}

	function removeAt(index: number) {
		patterns = patterns.filter((_, i) => i !== index);
		if (activeTestIndex === index) {
			activeTestIndex = null;
		} else if (activeTestIndex !== null && activeTestIndex > index) {
			activeTestIndex -= 1;
		}
	}
</script>

<div class="flex flex-col gap-2">
	<span class="text-caption font-medium text-ink-secondary">{t('settings.peoplePatterns')}</span>
	{#each patterns as _, index (index)}
		<div class="flex items-center gap-2">
			<input
				bind:value={patterns[index]}
				{disabled}
				maxlength="200"
				spellcheck="false"
				placeholder={t('settings.peoplePatternPlaceholder')}
				aria-label={t('settings.peoplePatternAria', { index: index + 1 })}
				class={controlClass({ mono: true, className: 'min-w-0 flex-1' })}
			/>
			<Button
				variant="secondary"
				size="md"
				disabled={disabled || !patterns[index].trim()}
				aria-label={t('settings.peopleTryPatternAria', {
					pattern: patterns[index].trim() || String(index + 1)
				})}
				onclick={() => void tryIndex(index)}
			>
				{t('settings.try')}
			</Button>
			<Button
				variant="danger-ghost"
				size="icon"
				{disabled}
				aria-label={t('settings.peopleRemovePatternAria', {
					pattern: patterns[index] || String(index + 1)
				})}
				title={t('accounts.remove')}
				onclick={() => removeAt(index)}
			>
				<Trash class="size-4" aria-hidden="true" />
			</Button>
		</div>
	{/each}
	<div>
		<Button variant="secondary" size="sm" {disabled} onclick={() => (patterns = [...patterns, ''])}>
			<Plus class="size-3.5" aria-hidden="true" />
			{t('settings.peopleAddPattern')}
		</Button>
	</div>

	{#if activeTestIndex !== null && activePattern.trim()}
		<div class="mt-1">
			<div class="mb-1 flex items-center justify-between gap-2">
				<span class="truncate text-caption text-ink-secondary">
					{t('settings.peopleTestTitle', { pattern: activePattern })}
				</span>
				<Button
					variant="ghost"
					size="sm"
					class="min-w-11 shrink-0 sm:min-w-0"
					onclick={() => (activeTestIndex = null)}
				>
					{t('settings.peopleCloseTest')}
				</Button>
			</div>
			<PatternTest
				bind:this={tester}
				mode="person"
				embedded
				{token}
				match={activePattern}
				bind:sample={testSample}
			/>
		</div>
	{/if}
</div>
