<!--
@component
Placeholder for a performance figure still streaming in on the Investments page: the portfolio
performance hero (`hero`) or the performance by account table (`accounts`). It keeps their place
so nothing below jumps when they arrive, and says what is being worked out.
-->
<script lang="ts">
	import LoaderCircle from '@lucide/svelte/icons/loader-circle';
	import { t } from '#lib/i18n/index.svelte.js';

	interface Props {
		kind: 'hero' | 'accounts';
	}

	let { kind }: Props = $props();

	const bar = 'rounded-mark bg-sunken animate-pulse motion-reduce:animate-none';
</script>

{#if kind === 'hero'}
	<section class="rounded-lead border border-line bg-panel" aria-busy="true">
		<div
			class="grid grid-cols-1 content-start gap-x-6 px-5 pt-5 [grid-template-areas:'title'_'figure'_'moved'_'when'] sm:h-[7.75rem] sm:grid-cols-[minmax(0,1fr)_auto] sm:items-baseline sm:[grid-template-areas:'title_when'_'figure_figure'_'moved_moved']"
		>
			<div class={`${bar} h-4 w-32 [grid-area:title]`}></div>
			<div class={`${bar} mt-1 h-9 w-48 [grid-area:figure]`}></div>
			<div class={`${bar} mt-1.5 h-6 w-56 [grid-area:moved]`}></div>
			<div class={`${bar} mt-1 h-4 w-24 [grid-area:when] sm:mt-0 sm:justify-self-end`}></div>
		</div>
		<div
			class="mt-4 flex flex-col gap-2 px-5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between lg:min-h-9"
		>
			<div class={`${bar} h-11 w-56 rounded-control sm:h-8`}></div>
			<div class="flex flex-wrap items-center justify-end gap-2 self-end sm:ml-auto sm:self-auto">
				<div class={`${bar} h-11 w-24 rounded-control sm:h-8`}></div>
				<div class={`${bar} h-11 w-24 rounded-control sm:h-8`}></div>
				<div class={`${bar} h-11 w-36 rounded-control sm:h-8`}></div>
			</div>
		</div>
		<div class="mt-4 px-3 sm:px-5">
			<div
				class="flex h-[clamp(220px,38vh,360px)] flex-col items-center justify-center gap-2 text-center"
				role="status"
			>
				<LoaderCircle
					class="size-5 animate-spin text-ink-muted motion-reduce:animate-none"
					aria-hidden="true"
				/>
				<p class="text-body text-ink-muted">{t('investments.perfLoading')}</p>
			</div>
		</div>
		<div class="mt-3 border-t border-line px-5 py-3">
			<div class={`${bar} h-4 w-40`}></div>
		</div>
	</section>
{:else}
	<section class="mt-6 rounded-panel border border-line bg-panel p-4 sm:p-5" aria-busy="true">
		<div class="mb-4 flex items-center justify-between gap-3">
			<div class={`${bar} h-5 w-32`}></div>
			<p class="text-small text-ink-muted" role="status">
				{t('investments.accountsPerfLoading')}
			</p>
		</div>
		<div class="grid gap-2">
			{#each [0, 1] as row (row)}
				<div class={`${bar} h-12 w-full rounded-control`}></div>
			{/each}
		</div>
	</section>
{/if}
