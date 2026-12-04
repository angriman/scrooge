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
	<section class="rounded-lead border border-line bg-panel px-5 py-5" aria-busy="true">
		<div class={`${bar} h-4 w-40`}></div>
		<div class={`${bar} mt-3 h-8 w-56`}></div>
		<div class="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 border-t border-line pt-4 sm:grid-cols-4">
			{#each [0, 1, 2, 3] as cell (cell)}
				<div>
					<div class={`${bar} h-3 w-16`}></div>
					<div class={`${bar} mt-2 h-5 w-24`}></div>
				</div>
			{/each}
		</div>
		<div
			class="mt-4 flex h-[312px] flex-col items-center justify-center gap-2 rounded-panel border border-line bg-sunken/25 p-3 text-center"
			role="status"
		>
			<LoaderCircle
				class="size-5 animate-spin text-ink-muted motion-reduce:animate-none"
				aria-hidden="true"
			/>
			<p class="text-body text-ink-muted">{t('investments.perfLoading')}</p>
		</div>
	</section>
{:else}
	<section class="mt-10" aria-busy="true">
		<div class="mb-4 border-b border-line pb-3">
			<div class={`${bar} h-5 w-32`}></div>
			<p class="mt-1 text-small text-ink-muted" role="status">
				{t('investments.accountsPerfLoading')}
			</p>
		</div>
		<div class="grid gap-2">
			{#each [0, 1] as row (row)}
				<div class={`${bar} h-12 w-full rounded-panel`}></div>
			{/each}
		</div>
	</section>
{/if}
