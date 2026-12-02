<!--
@component
The statements staged for one person: what each is, its readiness status, the days it covers and
its rows, with selection checkboxes for selective commit and a way to discard it.
-->
<script lang="ts">
	import Download from '@lucide/svelte/icons/download';
	import Trash from '@lucide/svelte/icons/trash-2';
	import { day } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { FileReadiness } from '#lib/import/readiness.js';
	import type { StagedFile } from '#lib/types.js';
	import Panel from '#lib/ui/Panel.svelte';

	interface Props {
		files: StagedFile[];
		readiness: FileReadiness[];
		selected: number[];
		/** The id of the statement being removed, if one is. */
		removing: number | null;
		ontoggle: (id: number) => void;
		onremove: (file: StagedFile) => void;
	}

	let { files, readiness, selected, removing, ontoggle, onremove }: Props = $props();

	const statusById = $derived(new Map(readiness.map((item) => [item.id, item])));
	const selectedSet = $derived(new Set(selected));
	const readyCount = $derived(readiness.filter((item) => item.ready).length);

	const sentence = (text: string) => (text.endsWith('.') ? text : `${text}.`);
</script>

<Panel
	title={t('import.stagedTitle')}
	note={files.length > 1
		? t('import.readySummary', { ready: readyCount, total: files.length })
		: t('import.stagedNote')}
>
	<ul class="divide-y divide-line">
		{#each files as file (file.id)}
			{@const status = statusById.get(file.id)}
			{@const ready = status?.ready ?? file.ready}
			{@const uncategorized = status?.uncategorized ?? file.uncategorized}
			{@const reasons = status?.reasons ?? file.reasons}
			{@const waitingOn = status?.waitingOn ?? []}
			{@const checked = selectedSet.has(file.id)}
			<li class="py-2">
				<div class="flex items-center gap-2.5">
					<label
						class="grid size-11 shrink-0 cursor-pointer place-items-center sm:size-6"
						title={t('import.selectFileAria', { filename: file.filename })}
					>
						<input
							type="checkbox"
							{checked}
							onchange={() => ontoggle(file.id)}
							aria-label={t('import.selectFileAria', { filename: file.filename })}
							class="size-4 cursor-pointer rounded border-line accent-brand"
						/>
					</label>
					<span class="min-w-0 flex-1">
						<span class="flex items-center gap-2">
							<span class="min-w-0 truncate text-body text-ink">{file.label}</span>
							<span
								class="shrink-0 rounded-full px-2 py-0.5 text-caption font-medium {ready
									? 'bg-gain-soft text-gain'
									: 'bg-caution-soft text-caution'}"
							>
								{t(ready ? 'import.readyBadge' : 'import.blockedBadge')}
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
							class="grid size-11 shrink-0 place-items-center rounded-control text-ink-muted hover:bg-sunken hover:text-brand sm:size-8"
						>
							<Download class="size-4" aria-hidden="true" />
						</a>
					{/if}
					<button
						type="button"
						onclick={() => onremove(file)}
						disabled={removing !== null}
						aria-label={t('accounts.removeAria', { filename: file.filename })}
						title={t('accounts.removeAria', { filename: file.filename })}
						class="grid size-11 shrink-0 place-items-center rounded-control text-ink-muted hover:bg-sunken hover:text-loss disabled:opacity-50 sm:size-8"
					>
						<Trash class="size-4" aria-hidden="true" />
					</button>
				</div>
				{#if !ready}
					<ul
						class="mt-1.5 ml-8 list-disc space-y-0.5 rounded-control bg-caution-soft px-3 py-1.5 pl-6 text-small text-ink-secondary"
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
</Panel>
