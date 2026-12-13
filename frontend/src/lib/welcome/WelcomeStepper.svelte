<!--
@component
3-step progress indicator for `/welcome` with clickable completed/previous steps,
semantic `aria-current="step"`, and >= 44px mobile touch targets.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import { t } from '#lib/i18n/index.svelte.js';
	import { cn } from '#lib/ui/cn.js';
	import type { WelcomeStep } from './onboarding.js';

	interface Props {
		current: WelcomeStep;
		maxVisited: WelcomeStep;
		onselect: (step: WelcomeStep) => void;
	}

	let { current, maxVisited, onselect }: Props = $props();

	const steps = $derived([
		{ id: 1 as const, label: t('welcome.step1Label') },
		{ id: 2 as const, label: t('welcome.step2Label') },
		{ id: 3 as const, label: t('welcome.step3Label') }
	]);
</script>

<nav aria-label={t('welcome.stepsAria')}>
	<ol class="grid grid-cols-3 gap-2 sm:gap-3">
		{#each steps as item (item.id)}
			{@const isCurrent = item.id === current}
			{@const isCompleted = item.id < current}
			{@const isClickable = !isCurrent && (isCompleted || item.id <= maxVisited)}
			<li class="min-w-0">
				{#if isClickable}
					<button
						type="button"
						onclick={() => onselect(item.id)}
						class={cn(
							'flex min-h-11 w-full items-center gap-2 rounded-control border border-line bg-panel px-2.5 py-2 text-left transition-colors hover:border-line-strong hover:bg-sunken/60 focus:outline-none focus-visible:ring-2 focus-visible:ring-focus motion-reduce:transition-none sm:px-3.5'
						)}
					>
						<span
							class={cn(
								'inline-flex size-6 shrink-0 items-center justify-center rounded-full text-caption font-medium tabular-nums',
								isCompleted ? 'bg-gain-soft text-gain' : 'bg-sunken text-ink-secondary'
							)}
							aria-hidden="true"
						>
							{#if isCompleted}
								<Check class="size-3.5" strokeWidth={2.5} />
							{:else}
								{item.id}
							{/if}
						</span>
						<span class="min-w-0 truncate text-caption font-medium text-ink sm:text-small">
							{item.label}
						</span>
					</button>
				{:else}
					<div
						aria-current={isCurrent ? 'step' : undefined}
						class={cn(
							'flex min-h-11 w-full items-center gap-2 rounded-control border px-2.5 py-2 sm:px-3.5',
							isCurrent ? 'border-brand bg-brand-soft' : 'border-line bg-sunken/40 text-ink-muted'
						)}
					>
						<span
							class={cn(
								'inline-flex size-6 shrink-0 items-center justify-center rounded-full text-caption font-medium tabular-nums',
								isCurrent ? 'bg-brand text-on-brand' : 'bg-sunken text-ink-muted'
							)}
							aria-hidden="true"
						>
							{item.id}
						</span>
						<span
							class={cn(
								'min-w-0 truncate text-caption sm:text-small',
								isCurrent ? 'font-medium text-ink' : 'text-ink-muted'
							)}
						>
							{item.label}
						</span>
					</div>
				{/if}
			</li>
		{/each}
	</ol>
</nav>
