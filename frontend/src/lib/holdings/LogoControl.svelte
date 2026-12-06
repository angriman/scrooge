<!--
@component
The logo of one instrument: a PNG or SVG uploaded from this browser, fetched on demand from keyless
sources by the backend, or removed.
-->
<script lang="ts">
	import { errorMessage, send } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { LogosFetched } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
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
	let problem = $state<string | null>(null);
	let note = $state<string | null>(null);
	let input = $state<HTMLInputElement>();

	let confirmingRemove = $state(false);
	let removeButtonRef = $state<HTMLButtonElement | null>(null);
	let removeProblem = $state<string | null>(null);

	const working = $derived(busy || fetching);
	const returnFocus = () => removeButtonRef;

	async function answer(path: string, body: unknown): Promise<boolean> {
		busy = true;
		problem = null;
		note = null;
		try {
			const done = await send<{ logos: Record<string, string> }>(path, body, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return false;
			}
			await onchange();
			return true;
		} finally {
			busy = false;
		}
	}

	async function chosen() {
		const file = input?.files?.[0];
		if (!file) return;
		const form = new FormData();
		form.append('symbol', symbol);
		form.append('file', file);
		try {
			await answer('/api/logos', form);
		} finally {
			if (input) input.value = '';
		}
	}

	async function fetchLogo() {
		fetching = true;
		problem = null;
		note = null;
		try {
			const done = await send<LogosFetched>('/api/logos/fetch', { symbol }, token);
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
		} finally {
			fetching = false;
		}
	}

	function openRemove() {
		if (working) return;
		removeProblem = null;
		confirmingRemove = true;
	}

	function closeRemove() {
		if (busy) return;
		confirmingRemove = false;
		removeProblem = null;
	}

	async function confirmRemove() {
		if (working) return;
		busy = true;
		removeProblem = null;
		note = null;
		try {
			const done = await send<{ logos: Record<string, string> }>(
				'/api/logos/remove',
				{ symbol },
				token
			);
			if (!done.ok) {
				removeProblem = errorMessage(done);
				return;
			}
			confirmingRemove = false;
			await onchange();
		} finally {
			busy = false;
		}
	}
</script>

<div class="mt-5 flex flex-wrap items-center gap-2 border-t border-line pt-4 text-small">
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
	<Button variant="secondary" size="sm" disabled={working} onclick={() => input?.click()}>
		{busy ? t('settings.saving') : has ? t('holdings.logoReplace') : t('holdings.logoAdd')}
	</Button>
	<Button variant="secondary" size="sm" disabled={working} onclick={fetchLogo}>
		{fetching ? t('holdings.logoFetching') : t('holdings.logoFetch')}
	</Button>
	{#if has}
		<Button
			bind:ref={removeButtonRef}
			variant="danger-ghost"
			size="sm"
			disabled={working}
			onclick={openRemove}
		>
			{t('accounts.remove')}
		</Button>
	{/if}
	<span class="text-caption text-ink-muted">{t('holdings.logoHint')}</span>
	{#if note}<p class="basis-full text-small text-ink-muted" role="status">{note}</p>{/if}
	{#if problem}<p class="basis-full text-small text-loss" role="alert">{problem}</p>{/if}
</div>

<ConfirmDialog
	open={confirmingRemove}
	title={t('settings.logosConfirmRemoveTitle', { symbol })}
	message={t('holdings.logoConfirmRemove', { symbol })}
	confirmLabel={t('accounts.remove')}
	tone="danger"
	{busy}
	error={removeProblem}
	{returnFocus}
	onconfirm={confirmRemove}
	oncancel={closeRemove}
/>
