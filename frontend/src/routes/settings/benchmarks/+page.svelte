<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Plus from '@lucide/svelte/icons/plus';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import {
		addBenchmark,
		matchesDefaults,
		missingDefaults,
		moveBenchmark,
		normalizeTicker,
		removeBenchmark
	} from '#lib/settings/benchmarks.js';
	import Panel from '#lib/ui/Panel.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const settings = $derived(data.benchmarks);
	const token = $derived(data.session.token);

	let newTicker = $state('');
	let saving = $state(false);
	let problem = $state<string | null>(null);

	const canReset = $derived(
		settings.configured || !matchesDefaults(settings.benchmarks, settings.defaults)
	);
	const missing = $derived(missingDefaults(settings.defaults, settings.benchmarks));

	const statusText = $derived.by(() => {
		if (!settings.benchmarks.length) return t('settings.benchmarksStatusEmpty');
		if (!settings.configured) {
			return t('settings.benchmarksStatusDefault', { count: settings.benchmarks.length });
		}
		return t('settings.benchmarksStatusCustom', { count: settings.benchmarks.length });
	});

	async function persist(body: { benchmarks?: string[]; reset?: boolean }): Promise<boolean> {
		if (!settings.editable || saving) return false;
		saving = true;
		problem = null;
		try {
			const done = await send('/api/settings/benchmarks', body, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return false;
			}
			await invalidateAll();
			return true;
		} finally {
			saving = false;
		}
	}

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		const symbol = normalizeTicker(newTicker);
		if (!symbol || /\s/.test(symbol)) {
			problem = t('settings.benchmarksInvalidTicker');
			return;
		}
		if (settings.benchmarks.includes(symbol)) {
			problem = t('settings.benchmarksDuplicateTicker', { symbol });
			return;
		}
		const next = addBenchmark(settings.benchmarks, symbol);
		const ok = await persist({ benchmarks: next });
		if (ok) newTicker = '';
	}

	function quickAdd(symbol: string) {
		const next = addBenchmark(settings.benchmarks, symbol);
		void persist({ benchmarks: next });
	}

	function moveRow(index: number, delta: -1 | 1) {
		const next = moveBenchmark(settings.benchmarks, index, delta);
		void persist({ benchmarks: next });
	}

	function removeRow(symbol: string) {
		const next = removeBenchmark(settings.benchmarks, symbol);
		void persist({ benchmarks: next });
	}

	function clearAll() {
		void persist({ benchmarks: [] });
	}

	function resetDefaults() {
		void persist({ reset: true });
	}

	const field =
		'h-11 rounded-control border border-line bg-raised px-2.5 text-small text-ink focus:border-brand focus:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:opacity-60 sm:h-8';
	const iconBtn =
		'inline-flex size-11 items-center justify-center rounded-control text-ink-secondary hover:bg-sunken hover:text-ink disabled:opacity-40 disabled:hover:bg-transparent sm:size-7';
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionBenchmarks') })}</title>
</svelte:head>

<Panel title={t('settings.benchmarksTitle')} note={t('settings.benchmarksNote')}>
	{#snippet actions()}
		{#if settings.editable}
			<div class="flex flex-wrap items-center gap-2">
				{#if settings.benchmarks.length}
					<button
						type="button"
						disabled={saving}
						onclick={clearAll}
						class="h-11 rounded-control border border-line px-2.5 text-small text-ink-secondary hover:border-line-strong hover:text-ink disabled:opacity-50 sm:h-8"
					>
						{t('settings.benchmarksClearButton')}
					</button>
				{/if}
				{#if canReset}
					<button
						type="button"
						disabled={saving}
						onclick={resetDefaults}
						class="inline-flex h-11 items-center gap-1.5 rounded-control border border-line px-2.5 text-small text-ink hover:border-line-strong disabled:opacity-50 sm:h-8"
					>
						<RotateCcw class="size-3.5" aria-hidden="true" />
						{t('settings.benchmarksResetButton')}
					</button>
				{/if}
			</div>
		{/if}
	{/snippet}

	{#each settings.errors as error (error)}
		<p class="mb-2 text-small text-caution" role="status">{error}</p>
	{/each}

	<p class="mb-3 text-caption text-ink-secondary">{statusText}</p>

	{#if !settings.benchmarks.length}
		<p class="text-body text-ink-secondary">{t('settings.benchmarksEmpty')}</p>
	{:else}
		<ol class="divide-y divide-line rounded-panel border border-line bg-sunken/35 px-3">
			{#each settings.benchmarks as symbol, index (symbol)}
				<li class="flex items-center justify-between gap-3 py-2">
					<div class="flex items-baseline gap-3">
						<span class="w-4 text-right text-caption text-ink-muted tabular-nums">
							{index + 1}
						</span>
						<span class="font-mono text-body font-medium text-ink">{symbol}</span>
					</div>
					{#if settings.editable}
						<div class="flex items-center gap-1">
							<button
								type="button"
								class={iconBtn}
								aria-label={t('settings.benchmarksMoveUpAria', { symbol })}
								disabled={saving || index === 0}
								onclick={() => moveRow(index, -1)}
							>
								<ArrowUp class="size-4" aria-hidden="true" />
							</button>
							<button
								type="button"
								class={iconBtn}
								aria-label={t('settings.benchmarksMoveDownAria', { symbol })}
								disabled={saving || index === settings.benchmarks.length - 1}
								onclick={() => moveRow(index, 1)}
							>
								<ArrowDown class="size-4" aria-hidden="true" />
							</button>
							<button
								type="button"
								class={iconBtn}
								aria-label={t('settings.benchmarksRemoveAria', { symbol })}
								disabled={saving}
								onclick={() => removeRow(symbol)}
							>
								<Trash class="size-4" aria-hidden="true" />
							</button>
						</div>
					{/if}
				</li>
			{/each}
		</ol>
	{/if}

	{#if settings.editable}
		<form onsubmit={submitAdd} class="mt-4 flex flex-wrap items-end gap-2">
			<label class="flex min-w-0 flex-1 basis-56 flex-col gap-1 text-caption text-ink-secondary">
				{t('settings.benchmarksInputLabel')}
				<input
					bind:value={newTicker}
					required
					disabled={saving}
					spellcheck="false"
					placeholder={t('settings.benchmarksInputPlaceholder')}
					class="{field} w-full font-mono uppercase"
				/>
			</label>
			<button
				type="submit"
				disabled={saving || !newTicker.trim()}
				class="inline-flex h-11 items-center gap-1.5 rounded-control bg-brand px-3 text-small font-medium text-on-brand hover:bg-brand-hover disabled:opacity-60 sm:h-8"
			>
				<Plus class="size-3.5" aria-hidden="true" />
				{t('settings.benchmarksAddButton')}
			</button>
		</form>

		{#if missing.length}
			<div class="mt-4">
				<p class="text-caption text-ink-muted">{t('settings.benchmarksQuickAddLabel')}</p>
				<div class="mt-1.5 flex flex-wrap gap-1.5">
					{#each missing as symbol (symbol)}
						<button
							type="button"
							disabled={saving}
							aria-label={t('settings.benchmarksQuickAddAria', { symbol })}
							onclick={() => quickAdd(symbol)}
							class="inline-flex h-11 items-center gap-1 rounded-control border border-line bg-sunken px-2.5 font-mono text-small text-ink-secondary hover:border-line-strong hover:text-ink disabled:opacity-50 sm:h-7 sm:text-caption"
						>
							<Plus class="size-3" aria-hidden="true" />
							{symbol}
						</button>
					{/each}
				</div>
			</div>
		{/if}
	{/if}

	{#if problem}
		<p class="mt-3 text-small text-loss" role="alert">{problem}</p>
	{/if}

	{#if !settings.editable}
		<p class="mt-4 text-caption text-ink-muted">
			{#if data.session.read_only}
				{t('settings.benchmarksReadOnlyHint')}
			{:else}
				{t('settings.benchmarksNoConfigHint')}
			{/if}
		</p>
	{/if}
</Panel>
