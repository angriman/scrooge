<!--
@component
The statements staged for one person: what each is, its readiness status, the days it covers and
its rows, with selection checkboxes for selective commit or bulk discard and a way to discard one
or more files.
-->
<script lang="ts">
	import Download from '@lucide/svelte/icons/download';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { day } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import { sourceLabel } from '#lib/i18n/sources.js';
	import type { FileReadiness } from '#lib/import/readiness.js';
	import type { StagedFile } from '#lib/types.js';
	import Panel from '#lib/ui/Panel.svelte';

	interface Props {
		files: StagedFile[];
		readiness: FileReadiness[];
		selected: number[];
		/** True while any discard, commit, save, upload, or lookup request is in flight. */
		busy: boolean;
		/** Which discard action is in flight, if any. */
		removing: number | 'selected' | 'all' | null;
		ontoggle: (id: number) => void;
		ontoggleall: () => void;
		onremove: (file: StagedFile) => void;
		ondiscardselected: () => void;
		ondiscardall: () => void;
	}

	let {
		files,
		readiness,
		selected,
		busy,
		removing,
		ontoggle,
		ontoggleall,
		onremove,
		ondiscardselected,
		ondiscardall
	}: Props = $props();

	const statusById = $derived(new Map(readiness.map((item) => [item.id, item])));
	const selectedSet = $derived(new Set(selected));
	const readyCount = $derived(readiness.filter((item) => item.committable).length);
	const selectedCount = $derived(files.filter((file) => selectedSet.has(file.id)).length);
	const allSelected = $derived(files.length > 0 && selectedCount === files.length);
	const someSelected = $derived(selectedCount > 0 && selectedCount < files.length);

	const sentence = (text: string) => (text.endsWith('.') ? text : `${text}.`);
</script>

<Panel
	title={t('import.stagedTitle')}
	note={files.length > 1
		? t('import.readySummary', { ready: readyCount, total: files.length })
		: t('import.stagedNote')}
>
	{#if files.length > 1}
		<div class="flex items-center gap-2.5 border-b border-line pb-2">
			<label
				class="inline-flex min-h-11 items-center gap-2.5 sm:min-h-6 {busy
					? 'cursor-not-allowed opacity-60'
					: 'cursor-pointer'}"
			>
				<span class="grid size-11 shrink-0 place-items-center sm:size-6">
					<input
						type="checkbox"
						checked={allSelected}
						indeterminate={someSelected}
						disabled={busy}
						onchange={ontoggleall}
						class="size-4 cursor-pointer rounded border-line accent-brand disabled:cursor-not-allowed disabled:opacity-50"
					/>
				</span>
				<span class="text-small font-medium text-ink-secondary">
					{t(allSelected ? 'import.deselectAll' : 'import.selectAll')}
				</span>
			</label>
		</div>
	{/if}
	<ul class="divide-y divide-line">
		{#each files as file (file.id)}
			{@const status = statusById.get(file.id)}
			{@const committable = status?.committable ?? file.reasons.length === 0}
			{@const uncategorized = status?.uncategorized ?? file.uncategorized}
			{@const reasons = status?.reasons ?? file.reasons}
			{@const waitingOn = status?.waitingOn ?? []}
			{@const checked = selectedSet.has(file.id)}
			<li class="py-2">
				<div class="flex items-center gap-2.5">
					<label
						class="grid size-11 shrink-0 place-items-center sm:size-6 {busy
							? 'cursor-not-allowed opacity-60'
							: 'cursor-pointer'}"
						title={t('import.selectFileAria', { filename: file.filename })}
					>
						<input
							type="checkbox"
							{checked}
							disabled={busy}
							onchange={() => ontoggle(file.id)}
							aria-label={t('import.selectFileAria', { filename: file.filename })}
							class="size-4 cursor-pointer rounded border-line accent-brand disabled:cursor-not-allowed disabled:opacity-50"
						/>
					</label>
					<span class="min-w-0 flex-1">
						<span class="flex items-center gap-2">
							<span class="min-w-0 truncate text-body text-ink"
								>{sourceLabel(file.source, file.label)}</span
							>
							<span
								class="shrink-0 rounded-full px-2 py-0.5 text-caption font-medium {!committable
									? 'bg-loss-soft text-loss'
									: uncategorized > 0
										? 'bg-caution-soft text-caution'
										: 'bg-gain-soft text-gain'}"
							>
								{t(
									!committable
										? 'import.blockedBadge'
										: uncategorized > 0
											? 'import.uncategorizedBadge'
											: 'import.readyBadge'
								)}
							</span>
						</span>
						<span class="block truncate text-small text-ink-secondary" title={file.filename}>
							{t('import.stagedSpanMeta', {
								first: day(file.first),
								last: day(file.last),
								rows:
									file.transactions === 1
										? t('accounts.rowsOne')
										: t('accounts.rowsMany', { count: file.transactions }),
								unchecked: file.checked ? '' : t('import.nothingToCheckAgainst')
							})}
						</span>
					</span>
					{#if file.original}
						<a
							href={file.original}
							data-sveltekit-reload
							aria-label={t('accounts.downloadAria', { filename: file.filename })}
							title={t('accounts.downloadAria', { filename: file.filename })}
							class="grid size-11 shrink-0 place-items-center rounded-control text-ink-muted hover:bg-sunken hover:text-brand sm:size-8 dark:hover:bg-raised"
						>
							<Download class="size-4" aria-hidden="true" />
						</a>
					{/if}
					<button
						type="button"
						onclick={() => onremove(file)}
						disabled={busy}
						aria-label={t('accounts.removeAria', { filename: file.filename })}
						title={t('accounts.removeAria', { filename: file.filename })}
						class="grid size-11 shrink-0 place-items-center rounded-control text-ink-muted hover:bg-sunken hover:text-loss disabled:cursor-not-allowed disabled:opacity-50 sm:size-8 dark:hover:bg-raised"
					>
						<Trash class="size-4" aria-hidden="true" />
					</button>
				</div>
				{#if !committable || uncategorized > 0}
					<ul
						class="mt-1.5 ml-8 list-disc space-y-0.5 rounded-control px-3 py-1.5 pl-6 text-small text-ink-secondary {!committable
							? 'bg-loss-soft'
							: 'bg-caution-soft'}"
					>
						{#each reasons as reason (reason)}
							<li>{sentence(reason)}</li>
						{/each}
						{#if uncategorized > 0}
							<li>
								{sentence(
									t(uncategorized === 1 ? 'import.oneUncategorized' : 'import.manyUncategorized', {
										count: uncategorized
									})
								)}
							</li>
						{/if}
						{#each waitingOn as prereq (prereq.id)}
							<li>{sentence(t('import.waitingOnFile', { filename: prereq.filename }))}</li>
						{/each}
					</ul>
				{/if}
			</li>
		{/each}
	</ul>
	{#if files.length > 1}
		<div class="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
			<button
				type="button"
				onclick={ondiscardselected}
				disabled={busy || selectedCount === 0}
				class="inline-flex min-h-11 flex-1 items-center justify-center rounded-control border border-line px-3 text-small font-medium text-loss hover:border-loss/40 hover:bg-loss-soft disabled:cursor-not-allowed disabled:opacity-50 sm:min-h-8"
			>
				{removing === 'selected'
					? t('import.discarding')
					: t('import.discardSelectedCta', { count: selectedCount })}
			</button>
			<button
				type="button"
				onclick={ondiscardall}
				disabled={busy}
				class="inline-flex min-h-11 items-center justify-center rounded-control border border-line px-3 text-small font-medium text-loss hover:border-loss/40 hover:bg-loss-soft disabled:cursor-not-allowed disabled:opacity-50 sm:min-h-8"
			>
				{removing === 'all' ? t('import.discarding') : t('import.discardAllCta')}
			</button>
		</div>
	{/if}
</Panel>
