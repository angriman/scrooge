<!--
@component
The logo of one instrument: a PNG or SVG uploaded from this browser, fetched on demand from keyless
sources by the backend, or removed.
-->
<script lang="ts">
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { LogosFetched } from '#lib/types.js';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';

	interface Props {
		symbol: string;
		/** Whether it has a logo now. */
		has: boolean;
		token: string;
		/** Called once a change is made. */
		onchange: () => void | Promise<void>;
	}

	let { symbol, has, token, onchange }: Props = $props();

	let busy = $state(false);
	let fetching = $state(false);
	let confirmRemoveOpen = $state(false);
	let problem = $state<string | null>(null);
	let note = $state<string | null>(null);
	let input = $state<HTMLInputElement>();
	let removeButton = $state<HTMLButtonElement | null>(null);

	const working = $derived(busy || fetching);

	async function answer(path: string, body: unknown) {
		busy = true;
		problem = null;
		note = null;
		const done = await send<{ logos: Record<string, string> }>(path, body, token);
		busy = false;
		if (!done.ok) {
			problem = errorMessage(done);
			return;
		}
		await onchange();
	}

	async function chosen() {
		const file = input?.files?.[0];
		if (!file) return;
		const form = new FormData();
		form.append('symbol', symbol);
		form.append('file', file);
		await answer('/api/logos', form);
		if (input) input.value = '';
	}

	async function fetchLogo() {
		fetching = true;
		problem = null;
		note = null;
		const done = await send<LogosFetched>('/api/logos/fetch', { symbol }, token);
		fetching = false;
		if (!done.ok) {
			problem = errorMessage(done);
			return;
		}
		if (done.sent.errors.length > 0) {
			problem = done.sent.errors[0];
			return;
		}
		if (done.sent.fetched.length > 0) {
			await onchange();
			return;
		}
		note = t('holdings.logoNotFound', { symbol });
	}

	async function confirmRemove() {
		confirmRemoveOpen = false;
		await answer('/api/logos/remove', { symbol });
	}

	const quiet =
		'-mx-2 inline-flex min-h-11 items-center px-2 text-small text-ink-secondary hover:text-ink disabled:opacity-60 sm:m-0 sm:inline sm:min-h-0 sm:p-0';
</script>

<div class="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-small sm:gap-3">
	<span class="text-ink-muted">{t('holdings.logoLabel')}</span>
	<input
		bind:this={input}
		type="file"
		accept="image/png,image/svg+xml,.png,.svg"
		class="sr-only"
		tabindex="-1"
		aria-hidden="true"
		aria-label={t('holdings.logoChooseAria', { symbol })}
		onchange={chosen}
	/>
	<button type="button" class={quiet} disabled={working} onclick={() => input?.click()}>
		{busy ? t('settings.saving') : has ? t('holdings.logoReplace') : t('holdings.logoAdd')}
	</button>
	<button type="button" class={quiet} disabled={working} onclick={fetchLogo}>
		{fetching ? t('holdings.logoFetching') : t('holdings.logoFetch')}
	</button>
	{#if has}
		<button
			bind:this={removeButton}
			type="button"
			class={quiet}
			disabled={working}
			onclick={() => (confirmRemoveOpen = true)}
		>
			{t('accounts.remove')}
		</button>
	{/if}
	<span class="text-caption text-ink-muted">{t('holdings.logoHint')}</span>
	{#if note}<p class="basis-full text-small text-ink-muted" role="status">{note}</p>{/if}
	{#if problem}<p class="basis-full text-small text-loss" role="alert">{problem}</p>{/if}
</div>

<ConfirmDialog
	bind:open={confirmRemoveOpen}
	title={t('accounts.remove')}
	message={t('holdings.logoConfirmRemove', { symbol })}
	confirmLabel={t('accounts.remove')}
	{busy}
	returnFocus={() => removeButton}
	onconfirm={confirmRemove}
/>
