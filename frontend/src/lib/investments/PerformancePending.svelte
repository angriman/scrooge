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
		<div class="grid gap-5 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
			<div>
				<div class={`${bar} h-4 w-40`}></div>
				<div class={`${bar} mt-3 h-9 w-56`}></div>
				<div class={`${bar} mt-2 h-5 w-44`}></div>
			</div>
			<div class="grid grid-cols-3 gap-x-6 gap-y-2">
				{#each [0, 1, 2] as cell (cell)}
					<div>
						<div class={`${bar} h-3 w-14`}></div>
						<div class={`${bar} mt-1.5 h-5 w-20`}></div>
					</div>
				{/each}
			</div>
		</div>
		<div
			class="mt-6 flex h-[clamp(220px,38vh,360px)] flex-col items-center justify-center gap-2 text-center"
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
