<!--
@component
Collapsible guide to supported statement sources, accepted export formats, institution-specific
caveats, and local OCR status. Reusable on `/import` and `/welcome`.
-->
<script lang="ts">
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
	import { untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { t } from '#lib/i18n/index.svelte.js';
	import { sourceGroupLabel, sourceLabel, sourceNote } from '#lib/i18n/sources.js';
	import type { SourceGroup, SupportedSource } from '#lib/types.js';
	import Notice from '#lib/ui/Notice.svelte';
	import { cn } from '#lib/ui/cn.js';

	const GROUP_ORDER: readonly SourceGroup[] = ['bank', 'broker', 'pension'];

	interface Props {
		/** Ordered supported sources from `/api/sources` or `/api/import`. */
		sources: SupportedSource[];
		/** Whether local Tesseract OCR is installed on this server. */
		ocrAvailable: boolean;
		/** Whether the guide starts expanded (e.g. when no statements exist yet or on `/welcome`). */
		defaultOpen?: boolean;
		/** Destination for the manual-tracking Accounts link in the footer. */
		accountsHref?: string;
		class?: string;
	}

	let {
		sources,
		ocrAvailable,
		defaultOpen = false,
		accountsHref = resolve('/accounts'),
		class: className = ''
	}: Props = $props();

	const uid = $props.id();

	let open = $state(untrack(() => defaultOpen));
	let prevDefaultOpen = untrack(() => defaultOpen);
	$effect.pre(() => {
		const next = defaultOpen;
		untrack(() => {
			if (next !== prevDefaultOpen) {
				open = next;
				prevDefaultOpen = next;
			}
		});
	});

	const grouped = $derived(
		GROUP_ORDER.map((id) => ({
			id,
			items: sources.filter((source) => source.group === id)
		})).filter((group) => group.items.length > 0)
	);
</script>

<details
	bind:open
	class={cn('group rounded-panel border border-line bg-panel p-4 sm:p-5', className)}
>
	<summary
		class="-my-2 flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-control py-2 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:min-h-0 sm:py-0 [&::-webkit-details-marker]:hidden"
	>
		<h2 class="min-w-0 text-title font-medium text-ink">{t('import.sourcesTitle')}</h2>
		<span class="flex shrink-0 items-center gap-2 text-small text-ink-muted tabular-nums">
			<span>{t('import.sourcesCount', { count: sources.length })}</span>
			<ChevronDown
				class="size-4 transition-transform group-open:rotate-180 motion-reduce:transition-none"
				aria-hidden="true"
			/>
		</span>
	</summary>

	<div class="mt-4 space-y-5">
		{#each grouped as group (group.id)}
			{@const headingId = `${uid}-${group.id}`}
			{@const missingOcr = !ocrAvailable && group.items.some((item) => item.ocr)}
			<section aria-labelledby={headingId}>
				<h3
					id={headingId}
					class="mb-2 text-caption font-medium tracking-wide text-ink-muted uppercase"
				>
					{sourceGroupLabel(group.id)}
				</h3>
				<ul class="divide-y divide-line border-t border-line">
					{#each group.items as source (source.name)}
						{@const note = sourceNote(source.note_key)}
						<li class="py-2.5">
							<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
								<span class="min-w-0 text-body font-medium text-ink [overflow-wrap:anywhere]">
									{sourceLabel(source.name, source.label)}
								</span>
								<div class="flex shrink-0 flex-wrap items-center gap-1.5">
									{#each source.formats as format (format)}
										<span
											class="rounded-mark bg-sunken px-1.5 py-0.5 text-caption font-medium text-ink-secondary"
										>
											{format}
										</span>
									{/each}
									{#if source.ocr && !ocrAvailable}
										<span
											class="inline-flex items-center gap-1 rounded-mark bg-caution-soft px-1.5 py-0.5 text-caption font-medium text-caution"
										>
											<TriangleAlert class="size-3 shrink-0" aria-hidden="true" />
											{t('import.sourcesOcrUnavailableBadge')}
										</span>
									{/if}
								</div>
							</div>
							{#if note}
								<p class="mt-1 text-small text-ink-secondary [overflow-wrap:anywhere]">{note}</p>
							{/if}
						</li>
					{/each}
				</ul>
				{#if missingOcr}
					<Notice tone="caution" icon={TriangleAlert} class="mt-3 text-small">
						{t('import.sourcesOcrUnavailableHint')}
					</Notice>
				{/if}
			</section>
		{/each}
	</div>

	<div
		class="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-line pt-3 text-small text-ink-secondary"
	>
		<p class="min-w-0 [overflow-wrap:anywhere]">{t('import.sourcesManualFooter')}</p>
		<a
			href={accountsHref}
			class="-my-2.5 inline-flex min-h-11 shrink-0 items-center gap-1 rounded-control text-small font-medium text-brand hover:text-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:my-0 sm:min-h-0"
		>
			{t('import.sourcesAccountsLink')}
			<ArrowRight class="size-3.5" aria-hidden="true" />
		</a>
	</div>
</details>
