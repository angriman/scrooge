<!--
@component
Close an account, or open it again. Closing asks for a day, the last its statements cover to
begin with, and says why when the account held something that day: it is closed on a day it held
nothing. A broker's currencies are closed and opened together.
-->
<script lang="ts">
	import { day as shown } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { StatementsAccount } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import { applyCloseResult, type CloseResult } from './accounts.js';

	interface Props {
		account: StatementsAccount;
		/** Close it on a day; returns closed, dust warning, or error. */
		onclose: (day: string, allowDust?: boolean) => Promise<CloseResult>;
		/** Open it again; the reason it was refused, or null. */
		onreopen: () => Promise<string | null>;
	}

	let { account, onclose, onreopen }: Props = $props();

	let closing = $state(false);
	let when = $state('');
	let busy = $state(false);
	let problem = $state<string | null>(null);
	let dustWarning = $state<string | null>(null);

	function clearFeedback() {
		problem = null;
		dustWarning = null;
	}

	function start() {
		when = account.committed ?? '';
		clearFeedback();
		closing = true;
	}

	function cancel() {
		closing = false;
		clearFeedback();
	}

	async function runClose(allowDust: boolean) {
		busy = true;
		problem = null;
		if (!allowDust) dustWarning = null;
		const result = await onclose(when, allowDust);
		busy = false;
		const next = applyCloseResult(result);
		closing = next.closing;
		dustWarning = next.dustWarning;
		problem = next.problem;
	}

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		await runClose(false);
	}

	async function confirmDust() {
		await runClose(true);
	}

	async function reopen() {
		busy = true;
		clearFeedback();
		problem = await onreopen();
		busy = false;
	}
</script>

<div>
	{#if account.closed}
		<p class="flex flex-wrap items-center gap-3 text-small text-ink-muted">
			{t('accounts.closedOn', { date: shown(account.closed) })}
			<Button variant="secondary" disabled={busy} onclick={reopen}>
				{t('accounts.reopen')}
			</Button>
		</p>
	{:else if closing}
		<form onsubmit={submit} class="flex flex-wrap items-end gap-2">
			<label class="flex flex-col gap-1 text-caption text-ink-secondary">
				{t('accounts.closedOnLabel')}
				<input
					type="date"
					bind:value={when}
					oninput={clearFeedback}
					required
					class={controlClass()}
				/>
			</label>
			<Button type="submit" variant="danger" disabled={busy}>
				{t(busy ? 'accounts.closing' : 'accounts.closeAccount')}
			</Button>
			<Button variant="secondary" disabled={busy} onclick={cancel}>
				{t('accounts.cancel')}
			</Button>
		</form>
		{#if dustWarning}
			<div
				class="mt-3 rounded-control border border-caution/30 bg-caution-soft p-3 text-small text-ink"
				role="alert"
			>
				<p>{dustWarning}</p>
				<div class="mt-2.5 flex flex-wrap gap-2">
					<Button variant="danger" disabled={busy} onclick={confirmDust}>
						{t(busy ? 'accounts.closing' : 'accounts.closeWithDust')}
					</Button>
				</div>
			</div>
		{/if}
	{:else}
		<Button variant="secondary" onclick={start}>{t('accounts.closeAccount')}</Button>
	{/if}
	{#if problem}<p class="mt-2 text-small text-loss" role="alert">{problem}</p>{/if}
</div>
