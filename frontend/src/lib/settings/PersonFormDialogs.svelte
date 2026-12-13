<!--
@component
Shared Add-person and Edit-patterns modal dialogs used by `/settings/people` and Step 1 of
`/welcome`.
-->
<script lang="ts">
	import { untrack } from 'svelte';
	import { errorMessage } from '#lib/api.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import PersonPatternsEditor from '#lib/settings/PersonPatternsEditor.svelte';
	import {
		addPerson,
		initialPersonPatterns,
		updatePersonPatterns,
		type PersonFormModal
	} from '#lib/settings/people.js';
	import Button from '#lib/ui/Button.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import { controlClass } from '#lib/ui/field.js';

	interface Props {
		modal: PersonFormModal | null;
		editable: boolean;
		token: string;
		returnFocus?: () => HTMLElement | null | undefined;
		onclose: () => void;
		onsaved: () => Promise<void>;
	}

	let { modal, editable, token, returnFocus, onclose, onsaved }: Props = $props();

	function initialPatterns(current: PersonFormModal | null): string[] {
		return current?.kind === 'edit-patterns'
			? initialPersonPatterns(current.person.patterns)
			: [''];
	}

	let busy = $state(false);
	let problem = $state<string | null>(null);
	let newName = $state('');
	let newPatterns = $state<string[]>(['']);
	let editPatterns = $state<string[]>(untrack(() => initialPatterns(modal)));

	$effect.pre(() => {
		const current = modal;
		untrack(() => {
			problem = null;
			if (current?.kind === 'add') {
				newName = '';
				newPatterns = [''];
			} else if (current?.kind === 'edit-patterns') {
				editPatterns = initialPatterns(current);
			}
		});
	});

	function close() {
		if (busy) return;
		problem = null;
		onclose();
	}

	async function submitAdd(event: SubmitEvent) {
		event.preventDefault();
		if (!editable || busy || !newName.trim()) return;
		busy = true;
		problem = null;
		try {
			const done = await addPerson(newName, newPatterns, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			onclose();
			await onsaved();
		} finally {
			busy = false;
		}
	}

	async function submitEditPatterns(event: SubmitEvent) {
		event.preventDefault();
		if (modal?.kind !== 'edit-patterns' || !editable || busy) return;
		busy = true;
		problem = null;
		try {
			const done = await updatePersonPatterns(modal.person.name, editPatterns, token);
			if (!done.ok) {
				problem = errorMessage(done);
				return;
			}
			onclose();
			await onsaved();
		} finally {
			busy = false;
		}
	}
</script>

<Dialog
	open={modal?.kind === 'add'}
	title={t('settings.peopleAddDialogTitle')}
	dismissible={!busy}
	onclose={close}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'add'}
		<form onsubmit={submitAdd} class="flex flex-col gap-4">
			<Field label={t('settings.peopleNameLabel')}>
				<input
					bind:value={newName}
					required
					maxlength="60"
					disabled={busy}
					placeholder={t('settings.peopleNamePlaceholder')}
					class={controlClass({ className: 'w-full' })}
				/>
			</Field>

			<PersonPatternsEditor bind:patterns={newPatterns} {token} disabled={busy} />

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={close}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy || !newName.trim()}>
					{busy ? t('settings.peopleAdding') : t('settings.peopleAddButton')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>

<Dialog
	open={modal?.kind === 'edit-patterns'}
	title={modal?.kind === 'edit-patterns'
		? t('settings.peopleEditPatternsTitle', { name: modal.person.name })
		: ''}
	dismissible={!busy}
	onclose={close}
	{returnFocus}
	class="sm:max-w-lg"
>
	{#if modal?.kind === 'edit-patterns'}
		<form onsubmit={submitEditPatterns} class="flex flex-col gap-4">
			<PersonPatternsEditor bind:patterns={editPatterns} {token} disabled={busy} />

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={close}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={busy}>
					{busy ? t('settings.saving') : t('settings.save')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>
