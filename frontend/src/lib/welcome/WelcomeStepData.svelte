<!--
@component
Step 2 of `/welcome`: bring in first data via inline statement upload/staging/commit,
inline manual balance/position dialog, and the expanded SupportedSources export guide.
-->
<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import PenLine from '@lucide/svelte/icons/pen-line';
	import { resolve } from '$app/paths';
	import TypedFigure from '#lib/coverage/TypedFigure.svelte';
	import { todayIso } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import StagedImportWorkspace from '#lib/import/StagedImportWorkspace.svelte';
	import SupportedSources from '#lib/import/SupportedSources.svelte';
	import type { Session, Staged, SupportedSource } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import { controlClass } from '#lib/ui/field.js';

	interface Props {
		session: Session;
		sources: SupportedSource[];
		ocrAvailable: boolean;
		staged: Staged | null;
		selectedOwner: string | null;
		defaultCurrency: string;
		committedCount: number;
		manualAdded: boolean;
		onselectowner: (owner: string) => void | Promise<void>;
		onrefresh: () => Promise<void>;
		oncommitted: (count: number) => void;
		onmanualdone: () => Promise<void>;
		onpendingchange: (count: number) => void;
		onback: () => void;
		oncontinue: () => void;
	}

	let {
		session,
		sources,
		ocrAvailable,
		staged,
		selectedOwner,
		defaultCurrency,
		committedCount,
		manualAdded,
		onselectowner,
		onrefresh,
		oncommitted,
		onmanualdone,
		onpendingchange,
		onback,
		oncontinue
	}: Props = $props();

	const token = $derived(session.token);
	const canImport = $derived(!session.read_only && session.typing.length > 0 && staged !== null);
	const canType = $derived(!session.read_only && session.typing.length > 0);
	const activeOwner = $derived(staged?.owner ?? selectedOwner ?? session.typing[0] ?? null);
	const ownerOptions = $derived(session.typing.map((name) => ({ value: name, label: name })));
	const hasAnyData = $derived(session.has_data || committedCount > 0 || manualAdded);

	let workspaceRef = $state<StagedImportWorkspace | null>(null);
	let pendingCount = $state(0);
	let switchOwnerTarget = $state<string | null>(null);

	let typingOpen = $state(false);
	let typingBusy = $state(false);
	let manualButtonRef = $state<HTMLButtonElement | null>(null);
	const today = $derived(todayIso());

	function handlePendingChange(count: number) {
		pendingCount = count;
		onpendingchange(count);
	}

	function requestOwnerChange(nextOwner: string) {
		if (!nextOwner || nextOwner === activeOwner) return;
		if (pendingCount > 0) {
			switchOwnerTarget = nextOwner;
			return;
		}
		void onselectowner(nextOwner);
	}

	async function confirmSwitchOwner() {
		const nextOwner = switchOwnerTarget;
		if (!nextOwner) return;
		switchOwnerTarget = null;
		workspaceRef?.clearPending();
		await onselectowner(nextOwner);
	}

	async function handleManualDone() {
		typingOpen = false;
		await onmanualdone();
	}

	const confirmationText = $derived.by(() => {
		if (committedCount > 0) {
			return committedCount === 1
				? t('welcome.dataReadyOne')
				: t('welcome.dataReadyMany', { count: committedCount });
		}
		if (manualAdded) return t('welcome.dataReadyManual');
		if (session.has_data) return t('welcome.dataReadyExisting');
		return null;
	});

	const accountsHref = $derived(
		resolve('/accounts') + (activeOwner ? `?owner=${encodeURIComponent(activeOwner)}` : '')
	);
</script>

<div class="flex flex-col gap-5">
	{#if confirmationText}
		<Notice tone="gain" icon={CircleCheck}>{confirmationText}</Notice>
	{/if}

	{#if canImport && staged}
		<StagedImportWorkspace
			bind:this={workspaceRef}
			{staged}
			{token}
			showEmptyMessage={false}
			deferBackground={true}
			onrefresh={() => onrefresh()}
			onsaved={(count) => {
				if (count) oncommitted(count);
			}}
			onpendingchange={handlePendingChange}
		>
			{#snippet uploadSection(dropZone)}
				<Panel title={t('welcome.dataTitle')} note={t('welcome.dataNote')}>
					<div class="flex flex-col gap-4">
						{#if session.typing.length > 1}
							<div class="flex flex-wrap items-center justify-between gap-2">
								<span class="text-small font-medium text-ink-secondary">
									{t('welcome.ownerLabel')}
								</span>
								{#if session.typing.length <= 4}
									<Segmented
										label={t('welcome.ownerLabel')}
										value={staged.owner}
										options={ownerOptions}
										onchange={requestOwnerChange}
									/>
								{:else}
									<select
										value={staged.owner}
										aria-label={t('welcome.ownerLabel')}
										onchange={(event) => requestOwnerChange(event.currentTarget.value)}
										class={controlClass()}
									>
										{#each session.typing as name (name)}
											<option value={name}>{name}</option>
										{/each}
									</select>
								{/if}
							</div>
						{/if}

						{@render dropZone()}

						{#if canType}
							<div class="flex flex-wrap items-center justify-center">
								<Button
									bind:ref={manualButtonRef}
									variant="secondary"
									onclick={() => (typingOpen = true)}
								>
									<PenLine class="size-4" aria-hidden="true" />
									{t('welcome.orRecordBalance')}
								</Button>
							</div>
						{/if}
					</div>
				</Panel>
			{/snippet}
		</StagedImportWorkspace>
	{:else}
		<Panel title={t('welcome.dataTitle')} note={t('welcome.dataNote')}>
			{#if session.read_only}
				<p class="text-small text-ink-secondary">{t('welcome.dataReadOnlyHint')}</p>
			{:else}
				<p class="text-small text-ink-secondary">{t('welcome.dataNoConfigHint')}</p>
			{/if}
		</Panel>
	{/if}

	<SupportedSources {sources} {ocrAvailable} defaultOpen={true} {accountsHref} />

	<div class="flex flex-wrap items-center justify-between gap-3 pt-1">
		<Button variant="secondary" onclick={onback}>
			<ArrowLeft class="size-4" aria-hidden="true" />
			{t('welcome.back')}
		</Button>
		<Button variant={hasAnyData ? 'primary' : 'secondary'} onclick={oncontinue}>
			{hasAnyData ? t('welcome.continue') : t('welcome.skipForNow')}
			<ArrowRight class="size-4" aria-hidden="true" />
		</Button>
	</div>
</div>

{#if canType}
	<Dialog
		bind:open={typingOpen}
		title={t('typed.title')}
		description={t('typed.note')}
		dismissible={!typingBusy}
		returnFocus={() => manualButtonRef}
	>
		<TypedFigure
			owners={session.typing}
			owner={activeOwner}
			accounts={[]}
			currencies={session.currencies}
			{defaultCurrency}
			{today}
			{token}
			showRemove={false}
			deferBackground={true}
			ondone={handleManualDone}
			onbusy={(state) => (typingBusy = state)}
		/>
	</Dialog>
{/if}

<ConfirmDialog
	open={switchOwnerTarget !== null}
	title={t('welcome.switchOwnerTitle')}
	message={t('welcome.switchOwnerMessage', { owner: staged?.owner ?? '' })}
	confirmLabel={t('welcome.switchOwnerConfirm')}
	tone="danger"
	onconfirm={confirmSwitchOwner}
	oncancel={() => (switchOwnerTarget = null)}
/>
