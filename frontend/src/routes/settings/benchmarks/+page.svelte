<script lang="ts">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import Plus from '@lucide/svelte/icons/plus';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { tick } from 'svelte';
	import { invalidateAll } from '$app/navigation';
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import SettingsList from '#lib/settings/SettingsList.svelte';
	import SettingsRow from '#lib/settings/SettingsRow.svelte';
	import {
		addBenchmark,
		benchmarksClearConfirmMessage,
		benchmarksStatusLabel,
		matchesDefaults,
		missingDefaults,
		moveBenchmark,
		normalizeTicker,
		removeBenchmark
	} from '#lib/settings/benchmarks.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { controlClass } from '#lib/ui/field.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const settings = $derived(data.benchmarks);
	const token = $derived(data.session.token);

	let saving = $state(false);
	let inlineProblem = $state<string | null>(null);

	type BenchmarkModal =
		| { kind: 'add' }
		| { kind: 'confirm-remove'; symbol: string }
		| { kind: 'confirm-clear' }
		| { kind: 'confirm-reset' };

	let modal = $state<BenchmarkModal | null>(null);
	let triggerRef = $state<HTMLElement | null>(null);
	let addButtonRef = $state<HTMLButtonElement | null>(null);
	let clearButtonRef = $state<HTMLButtonElement | null>(null);
	let resetButtonRef = $state<HTMLButtonElement | null>(null);
	let tickerInputRef = $state<HTMLInputElement | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);
	let newTicker = $state('');

	const returnFocus = () => triggerRef;

	const canReset = $derived(
		settings.configured || !matchesDefaults(settings.benchmarks, settings.defaults)
	);
	const missing = $derived(missingDefaults(settings.defaults, settings.benchmarks));

	const statusText = $derived(
		benchmarksStatusLabel(settings.benchmarks.length, settings.configured)
	);

	const confirmSpec = $derived.by(() => {
		if (modal?.kind === 'confirm-remove') {
			return {
				title: t('settings.benchmarksConfirmRemoveTitle', { symbol: modal.symbol }),
				message: t('settings.benchmarksConfirmRemove', { symbol: modal.symbol }),
				confirmLabel: t('accounts.remove')
			};
		}
		if (modal?.kind === 'confirm-clear') {
			return {
				title: t('settings.benchmarksConfirmClearTitle'),
				message: benchmarksClearConfirmMessage(settings.benchmarks.length),
				confirmLabel: t('settings.benchmarksClearButton')
			};
		}
		if (modal?.kind === 'confirm-reset') {
			return {
				title: t('settings.benchmarksConfirmResetTitle'),
				message: t('settings.benchmarksConfirmReset'),
				confirmLabel: t('settings.benchmarksResetButton')
			};
		}
		return null;
	});

	function openAdd() {
		if (saving || busy) return;
		triggerRef = addButtonRef;
		newTicker = '';
		problem = null;
		modal = { kind: 'add' };
	}

	function openRemove(symbol: string, trigger: HTMLElement | null) {
		if (saving || busy) return;
		triggerRef = trigger;
		problem = null;
		modal = { kind: 'confirm-remove', symbol };
	}

	function openClear() {
		if (!settings.benchmarks.length || saving || busy) return;
		triggerRef = clearButtonRef;
		problem = null;
		modal = { kind: 'confirm-clear' };
	}

	function openReset() {
		if (!canReset || saving || busy) return;
		triggerRef = resetButtonRef;
		problem = null;
		modal = { kind: 'confirm-reset' };
	}

	function closeModal() {
		if (busy) return;
		modal = null;
		problem = null;
	}

	async function persist(
		body: { benchmarks?: string[]; reset?: boolean },
		inModal: boolean
	): Promise<boolean> {
		if (!settings.editable || saving || busy) return false;
		if (inModal) {
			busy = true;
			problem = null;
		} else {
			saving = true;
			inlineProblem = null;
		}
		try {
			const done = await send('/api/settings/benchmarks', body, token);
			if (!done.ok) {
				const message = errorMessage(done);
				if (inModal) problem = message;
				else inlineProblem = message;
				return false;
			}
			await invalidateAll();
			return true;
		} finally {
			if (inModal) busy = false;
			else saving = false;
		}
	}

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;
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
		const ok = await persist({ benchmarks: next }, true);
		if (ok) {
			newTicker = '';
			modal = null;
		}
	}

	async function quickAdd(symbol: string, trigger: HTMLButtonElement | null) {
		if (!settings.editable || saving || busy) return;
		const wasFocused = trigger !== null && document.activeElement === trigger;
		const prevIndex = missing.indexOf(symbol);
		const next = addBenchmark(settings.benchmarks, symbol);
		const ok = await persist({ benchmarks: next }, true);
		if (ok && wasFocused) {
			await tick();
			const remainingChips = document.querySelectorAll<HTMLButtonElement>(
				'button[data-benchmark-quick]'
			);
			const nextTarget =
				remainingChips[Math.min(prevIndex, remainingChips.length - 1)] ?? tickerInputRef;
			nextTarget?.focus();
		}
	}

	async function moveRow(index: number, delta: -1 | 1, trigger: HTMLButtonElement | null) {
		if (!settings.editable || saving || busy) return;
		const symbol = settings.benchmarks[index];
		if (!symbol) return;
		const wasFocused = trigger !== null && document.activeElement === trigger;
		const next = moveBenchmark(settings.benchmarks, index, delta);
		const ok = await persist({ benchmarks: next }, false);
		if (ok && wasFocused) {
			await tick();
			const preferred = delta === -1 ? 'up' : 'down';
			const fallback = delta === -1 ? 'down' : 'up';
			const escaped = CSS.escape(symbol);
			const nextBtn =
				document.querySelector<HTMLButtonElement>(
					`button[data-benchmark="${escaped}"][data-move="${preferred}"]:not(:disabled)`
				) ??
				document.querySelector<HTMLButtonElement>(
					`button[data-benchmark="${escaped}"][data-move="${fallback}"]:not(:disabled)`
				);
			nextBtn?.focus();
		}
	}

	async function runConfirm() {
		if (!modal || busy) return;
		let body: { benchmarks?: string[]; reset?: boolean } | null = null;
		if (modal.kind === 'confirm-remove') {
			body = { benchmarks: removeBenchmark(settings.benchmarks, modal.symbol) };
		} else if (modal.kind === 'confirm-clear') {
			body = { benchmarks: [] };
		} else if (modal.kind === 'confirm-reset') {
			body = { reset: true };
		}
		if (!body) return;
		const ok = await persist(body, true);
		if (ok) modal = null;
	}
</script>

<svelte:head>
	<title>{t('settings.subpageTitle', { section: t('settings.sectionBenchmarks') })}</title>
</svelte:head>

<Panel title={t('settings.benchmarksTitle')} note={t('settings.benchmarksNote')}>
	{#snippet actions()}
		{#if settings.editable}
			{#if settings.benchmarks.length}
				<Button
					bind:ref={clearButtonRef}
					variant="secondary"
					aria-busy={saving || undefined}
					onclick={openClear}
				>
					{t('settings.benchmarksClearButton')}
				</Button>
			{/if}
			{#if canReset}
				<Button
					bind:ref={resetButtonRef}
					variant="secondary"
					aria-busy={saving || undefined}
					onclick={openReset}
				>
					<RotateCcw class="size-3.5" aria-hidden="true" />
					{t('settings.benchmarksResetButton')}
				</Button>
			{/if}
			<Button
				bind:ref={addButtonRef}
				variant="primary"
				aria-busy={saving || undefined}
				onclick={openAdd}
			>
				<Plus class="size-3.5" aria-hidden="true" />
				{t('settings.benchmarksAddDialogButton')}
			</Button>
		{/if}
	{/snippet}

	{#each settings.errors as error (error)}
		<p class="mb-2 text-small text-caution" role="status">{error}</p>
	{/each}

	<p class="mb-3 text-caption text-ink-secondary">{statusText}</p>

	{#if !settings.benchmarks.length}
		<p class="text-body text-ink-secondary">{t('settings.benchmarksEmpty')}</p>
	{:else}
		<SettingsList as="ol">
			{#each settings.benchmarks as symbol, index (symbol)}
				<SettingsRow>
					{#snippet leading()}
						<span class="inline-block w-4 text-right text-caption text-ink-muted tabular-nums">
							{index + 1}
						</span>
					{/snippet}

					<span class="font-mono text-body font-medium text-ink">{symbol}</span>

					{#snippet actions()}
						{#if settings.editable}
							<Button
								variant="ghost"
								size="icon"
								data-benchmark={symbol}
								data-move="up"
								aria-label={t('settings.benchmarksMoveUpAria', { symbol })}
								title={t('settings.benchmarksMoveUpAria', { symbol })}
								disabled={index === 0}
								aria-busy={saving || undefined}
								onclick={(event) => void moveRow(index, -1, event.currentTarget)}
							>
								<ArrowUp class="size-4" aria-hidden="true" />
							</Button>
							<Button
								variant="ghost"
								size="icon"
								data-benchmark={symbol}
								data-move="down"
								aria-label={t('settings.benchmarksMoveDownAria', { symbol })}
								title={t('settings.benchmarksMoveDownAria', { symbol })}
								disabled={index === settings.benchmarks.length - 1}
								aria-busy={saving || undefined}
								onclick={(event) => void moveRow(index, 1, event.currentTarget)}
							>
								<ArrowDown class="size-4" aria-hidden="true" />
							</Button>
							<Button
								variant="danger-ghost"
								size="icon"
								aria-label={t('settings.benchmarksRemoveAria', { symbol })}
								title={t('accounts.remove')}
								aria-busy={saving || undefined}
								onclick={(event) => openRemove(symbol, event.currentTarget)}
							>
								<Trash class="size-4" aria-hidden="true" />
							</Button>
						{/if}
					{/snippet}
				</SettingsRow>
			{/each}
		</SettingsList>
	{/if}

	{#if inlineProblem}
		<p class="mt-3 text-small text-loss" role="alert">{inlineProblem}</p>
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

<Dialog
	open={modal?.kind === 'add'}
	title={t('settings.benchmarksAddDialogTitle')}
	dismissible={!busy}
	onclose={closeModal}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'add'}
		<div class="flex flex-col gap-5">
			{#if missing.length}
				<div>
					<p class="text-caption font-medium text-ink-secondary">
						{t('settings.benchmarksQuickAddLabel')}
					</p>
					<div class="mt-2 flex flex-wrap gap-1.5">
						{#each missing as symbol (symbol)}
							<Button
								variant="secondary"
								size="sm"
								data-benchmark-quick={symbol}
								aria-busy={busy || undefined}
								aria-label={t('settings.benchmarksQuickAddAria', { symbol })}
								onclick={(event) => void quickAdd(symbol, event.currentTarget)}
								class="font-mono"
							>
								<Plus class="size-3" aria-hidden="true" />
								{symbol}
							</Button>
						{/each}
					</div>
				</div>
			{/if}

			<form
				onsubmit={submitAdd}
				class={cn('flex flex-col gap-4', missing.length && 'border-t border-line pt-4')}
			>
				{#if missing.length}
					<p class="text-caption font-medium text-ink-secondary">
						{t('settings.benchmarksCustomHeading')}
					</p>
				{/if}

				<Field label={t('settings.benchmarksInputLabel')}>
					<input
						bind:this={tickerInputRef}
						bind:value={newTicker}
						required
						disabled={busy}
						spellcheck="false"
						placeholder={t('settings.benchmarksInputPlaceholder')}
						class={controlClass({ mono: true, className: 'w-full uppercase' })}
					/>
				</Field>

				{#if problem}
					<p class="text-small text-loss" role="alert">{problem}</p>
				{/if}

				<div class="flex justify-end gap-2">
					<Button variant="secondary" disabled={busy} onclick={closeModal}>
						{t('settings.done')}
					</Button>
					<Button type="submit" variant="primary" disabled={busy || !newTicker.trim()}>
						{busy ? t('settings.saving') : t('settings.benchmarksAddButton')}
					</Button>
				</div>
			</form>
		</div>
	{/if}
</Dialog>

<ConfirmDialog
	open={confirmSpec !== null}
	title={confirmSpec?.title ?? ''}
	message={confirmSpec?.message ?? ''}
	confirmLabel={confirmSpec?.confirmLabel ?? t('accounts.remove')}
	tone="danger"
	{busy}
	error={problem}
	{returnFocus}
	onconfirm={runConfirm}
	oncancel={closeModal}
/>
