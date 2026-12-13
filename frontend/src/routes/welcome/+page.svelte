<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import Lock from '@lucide/svelte/icons/lock';
	import { beforeNavigate, goto, invalidateAll } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { t } from '#lib/i18n/index.svelte.js';
	import Button from '#lib/ui/Button.svelte';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import Notice from '#lib/ui/Notice.svelte';
	import { cn } from '#lib/ui/cn.js';
	import { here, show } from '#lib/view.js';
	import WelcomeStepData from '#lib/welcome/WelcomeStepData.svelte';
	import WelcomeStepPrices from '#lib/welcome/WelcomeStepPrices.svelte';
	import WelcomeStepSetup from '#lib/welcome/WelcomeStepSetup.svelte';
	import WelcomeStepper from '#lib/welcome/WelcomeStepper.svelte';
	import { persistOnboardingCompleted, type WelcomeStep } from '#lib/welcome/onboarding.js';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	let step = $state<WelcomeStep>(1);
	let maxVisited = $state<WelcomeStep>(1);
	let committedCount = $state(0);
	let manualAdded = $state(false);
	let pendingChoices = $state(0);

	let completing = $state(false);
	let completeError = $state<string | null>(null);
	const wideStep = $derived(step === 2 && (data.staged?.files.length ?? 0) > 0);

	type LeaveTarget =
		| { kind: 'route'; targetUrl: URL }
		| { kind: 'step'; nextStep: WelcomeStep }
		| { kind: 'complete' };

	let leaveModal = $state<LeaveTarget | null>(null);
	let allowLeave = false;

	function goToStep(next: WelcomeStep) {
		if (next === step) return;
		if (step === 2 && pendingChoices > 0) {
			leaveModal = { kind: 'step', nextStep: next };
			return;
		}
		step = next;
		if (next > maxVisited) maxVisited = next;
		if (typeof window !== 'undefined') {
			window.scrollTo({ top: 0, behavior: 'auto' });
		}
	}

	async function completeOnboarding() {
		if (completing) return;
		if (step === 2 && pendingChoices > 0 && !allowLeave) {
			leaveModal = { kind: 'complete' };
			return;
		}
		completeError = null;
		if (data.session.read_only) {
			allowLeave = true;
			try {
				await goto(resolve('/'));
			} finally {
				allowLeave = false;
			}
			return;
		}
		completing = true;
		try {
			const result = await persistOnboardingCompleted(data.session.token, data.session.ui.editable);
			if (!result.ok) {
				completeError = result.error;
				return;
			}
			allowLeave = true;
			await invalidateAll();
			await goto(resolve('/'));
		} finally {
			completing = false;
			allowLeave = false;
		}
	}

	async function handleSelectOwner(nextOwner: string) {
		allowLeave = true;
		try {
			await show(here(), { owner: nextOwner });
		} finally {
			allowLeave = false;
		}
	}

	async function handleRefresh() {
		await invalidateAll();
	}

	async function handleManualDone() {
		manualAdded = true;
		await invalidateAll();
	}

	beforeNavigate((navigation) => {
		if (allowLeave || step !== 2 || pendingChoices === 0) return;
		if (!navigation.to?.route.id) return;
		navigation.cancel();
		leaveModal = { kind: 'route', targetUrl: navigation.to.url };
	});

	function handleBeforeUnload(event: BeforeUnloadEvent) {
		if (step !== 2 || pendingChoices === 0) return;
		event.preventDefault();
		event.returnValue = '';
	}

	async function confirmLeave() {
		const target = leaveModal;
		if (!target) return;
		leaveModal = null;
		pendingChoices = 0;
		if (target.kind === 'step') {
			step = target.nextStep;
			if (target.nextStep > maxVisited) maxVisited = target.nextStep;
			return;
		}
		if (target.kind === 'complete') {
			allowLeave = true;
			await completeOnboarding();
			return;
		}
		allowLeave = true;
		try {
			await goto(target.targetUrl);
		} finally {
			allowLeave = false;
		}
	}
</script>

<svelte:window onbeforeunload={handleBeforeUnload} />

<svelte:head>
	<title>{t('welcome.pageTitle')}</title>
</svelte:head>

<div class={cn('mx-auto flex w-full flex-col gap-5', wideStep ? 'max-w-7xl' : 'max-w-4xl')}>
	<header class="flex flex-wrap items-start justify-between gap-3">
		<div class="min-w-0 flex-1">
			<h1 class="text-heading font-medium text-ink">{t('welcome.heading')}</h1>
			<p class="mt-1 max-w-prose text-small text-ink-secondary">{t('welcome.subtitle')}</p>
		</div>
		<Button
			variant="ghost"
			aria-busy={completing || undefined}
			onclick={completeOnboarding}
			class="shrink-0"
		>
			{completing ? t('welcome.skipping') : t('welcome.skip')}
		</Button>
	</header>

	{#if data.session.read_only}
		<Notice tone="caution" icon={Lock}>{t('welcome.readOnlyBanner')}</Notice>
	{/if}

	{#if completeError && step !== 3}
		<Notice tone="loss" icon={CircleAlert} role="alert">{completeError}</Notice>
	{/if}

	<WelcomeStepper current={step} {maxVisited} onselect={goToStep} />

	{#if step === 1}
		<WelcomeStepSetup
			session={data.session}
			currencies={data.currencies}
			people={data.people}
			categories={data.categories}
			onupdated={handleRefresh}
			oncontinue={() => goToStep(2)}
		/>
	{:else if step === 2}
		<WelcomeStepData
			session={data.session}
			sources={data.catalog.sources}
			ocrAvailable={data.catalog.ocr_available}
			staged={data.staged}
			selectedOwner={data.selectedOwner}
			defaultCurrency={data.currencies.currency}
			{committedCount}
			{manualAdded}
			onselectowner={handleSelectOwner}
			onrefresh={handleRefresh}
			oncommitted={(count) => (committedCount += count)}
			onmanualdone={handleManualDone}
			onpendingchange={(count) => (pendingChoices = count)}
			onback={() => goToStep(1)}
			oncontinue={() => goToStep(3)}
		/>
	{:else}
		<WelcomeStepPrices
			session={data.session}
			currencies={data.currencies}
			people={data.people}
			categories={data.categories}
			{committedCount}
			{manualAdded}
			finishing={completing}
			finishError={completeError}
			onback={() => goToStep(2)}
			onpricesfetched={handleRefresh}
			onfinish={completeOnboarding}
		/>
	{/if}
</div>

<ConfirmDialog
	open={leaveModal !== null}
	title={t('import.leaveTitle')}
	message={t('import.leaveMessage')}
	confirmLabel={t('import.leaveConfirm')}
	tone="danger"
	onconfirm={confirmLeave}
	oncancel={() => (leaveModal = null)}
/>
