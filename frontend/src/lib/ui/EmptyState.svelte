<!--
@component
A page or view with nothing to show yet: what is missing, and, where statements can be
imported (`importCta`), the button that goes to `/import`.
-->
<script lang="ts">
	import { resolve } from '$app/paths';
	import { t } from '#lib/i18n/index.svelte.js';

	interface Props {
		heading: string;
		body: string;
		importCta?: boolean;
		/** Optional custom `/import` link (e.g. preserving `?owner=...`); defaults to `/import`. */
		importHref?: string;
		/** Optional secondary action link (e.g. reopening the `/welcome` setup guide). */
		secondaryHref?: string;
		secondaryLabel?: string;
		level?: 'h1' | 'h2' | 'h3';
		/** `'panel'` renders a standalone bordered card; `'inline'` sits inside an existing `Panel`. */
		variant?: 'panel' | 'inline';
	}

	let {
		heading,
		body,
		importCta = false,
		importHref,
		secondaryHref,
		secondaryLabel,
		level = 'h2',
		variant = 'panel'
	}: Props = $props();
</script>

{#snippet content()}
	{#if level === 'h3'}
		<h3 class="text-body font-medium text-ink">{heading}</h3>
	{:else if level === 'h2'}
		<h2 class="text-heading font-medium text-ink">{heading}</h2>
	{:else}
		<h1 class="text-heading font-medium text-ink">{heading}</h1>
	{/if}
	<p class="mx-auto mt-2 max-w-prose text-body text-ink-secondary">{body}</p>
	{#if importCta || (secondaryHref && secondaryLabel)}
		<div class="mt-6 flex flex-wrap items-center justify-center gap-3">
			{#if importCta}
				<a
					href={importHref ?? resolve('/import')}
					class="inline-flex min-h-11 items-center rounded-control bg-brand px-4 py-2 text-body font-medium text-on-brand transition-colors hover:bg-brand-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:min-h-0"
				>
					{t('overview.emptyCta')}
				</a>
			{/if}
			{#if secondaryHref && secondaryLabel}
				<a
					href={secondaryHref}
					class="inline-flex min-h-11 items-center rounded-control border border-line bg-sunken px-4 py-2 text-body font-medium text-ink transition-colors hover:border-line-strong hover:bg-raised focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:min-h-0"
				>
					{secondaryLabel}
				</a>
			{/if}
		</div>
	{/if}
{/snippet}

{#if variant === 'inline'}
	<div class="px-4 py-8 text-center">
		{@render content()}
	</div>
{:else}
	<section class="rounded-lead border border-line bg-panel px-6 py-16 text-center">
		{@render content()}
	</section>
{/if}
