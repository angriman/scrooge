<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import { Popover } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { BaselineOption } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import {
		baselineLabel,
		baselineSubtitle,
		compareButtonLabel,
		compareParamFor,
		groupBaselines
	} from './baselines.js';

	interface Props {
		options: readonly BaselineOption[];
		selected: readonly string[];
		disabled?: boolean;
		disabledTitle?: string;
		onchange: (compareParam: string | null) => void;
	}

	let { options, selected, disabled = false, disabledTitle, onchange }: Props = $props();

	let open = $state(false);
	const selectedSet = $derived(new Set(selected));
	const groups = $derived(groupBaselines(options, selected));
	const buttonLabel = $derived(compareButtonLabel(selected));
	const triggerAria = $derived(
		selected.length === 0 ? t('baselines.aria') : `${buttonLabel} — ${t('baselines.aria')}`
	);

	function toggle(key: string) {
		if (disabled) return;
		const next = new Set(selectedSet);
		if (next.has(key)) next.delete(key);
		else next.add(key);
		onchange(compareParamFor(next, options));
	}

	function selectOnly(key: string) {
		if (disabled) return;
		onchange(compareParamFor(new Set([key]), options));
		open = false;
	}

	function clearAll() {
		if (disabled) return;
		onchange(null);
		open = false;
	}
</script>

{#if groups.length > 0}
	<Popover.Root
		open={!disabled && open}
		onOpenChange={(next) => {
			open = !disabled && next;
		}}
	>
		<Popover.Trigger
			{disabled}
			aria-label={triggerAria}
			title={disabled && disabledTitle ? disabledTitle : buttonLabel}
			class={cn(
				'inline-flex h-11 items-center gap-1 rounded-control border px-2 text-small transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8',
				disabled
					? 'cursor-not-allowed border-line bg-sunken text-ink-muted opacity-60'
					: selected.length === 0
						? 'border-line bg-sunken text-ink hover:border-line-strong'
						: 'border-brand/40 bg-brand-soft text-ink'
			)}
		>
			<span class="max-w-28 truncate xl:max-w-36">{buttonLabel}</span>
			<ChevronDown class="size-3.5 shrink-0 text-ink-secondary" aria-hidden="true" />
		</Popover.Trigger>
		<Popover.Portal>
			<Popover.Content
				sideOffset={6}
				align="end"
				class="z-50 max-h-[min(28rem,var(--bits-popover-content-available-height))] w-80 overflow-y-auto overscroll-contain rounded-panel border border-line bg-raised p-2 shadow-float"
			>
				{#each groups as group, idx (group.kind)}
					<div class={cn(idx > 0 && 'mt-2 border-t border-line pt-2')}>
						<p class="px-2 pb-1 text-caption font-medium text-ink-muted">{group.heading}</p>
						<ul class="grid gap-0.5" aria-label={group.heading}>
							{#each group.items as option (option.key)}
								{@const active = selectedSet.has(option.key)}
								{@const label = baselineLabel(option.key)}
								<li
									class="flex items-center justify-between gap-2 rounded-control px-2 py-1.5 transition-colors motion-reduce:transition-none hover:bg-sunken dark:hover:bg-panel"
								>
									<button
										type="button"
										role="checkbox"
										aria-checked={active}
										onclick={() => toggle(option.key)}
										class="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 rounded-control text-left text-small transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0"
									>
										<span
											class={cn(
												'grid size-4 shrink-0 place-items-center rounded-[4px] border transition-colors motion-reduce:transition-none',
												active
													? 'border-brand bg-brand text-on-brand'
													: 'border-line-strong bg-panel'
											)}
											aria-hidden="true"
										>
											{#if active}
												<Check class="size-3 stroke-[2.5]" />
											{/if}
										</span>
										<span class="min-w-0 flex-1">
											<span class="block truncate text-ink">{label}</span>
											<span class="block truncate text-caption text-ink-muted">
												{baselineSubtitle(option)}
											</span>
										</span>
									</button>
									<button
										type="button"
										aria-label={t('baselines.onlyAria', { name: label })}
										onclick={() => selectOnly(option.key)}
										class="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-control px-2 py-1 text-caption font-medium text-brand transition-colors motion-reduce:transition-none hover:bg-brand-soft hover:text-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:min-w-0"
									>
										{t('baselines.only')}
									</button>
								</li>
							{/each}
						</ul>
					</div>
				{/each}
				<div class="mt-2 flex items-center justify-between gap-3 border-t border-line px-2 pt-2">
					<p class="text-caption text-ink-muted">{t('baselines.rebalanceNote')}</p>
					<button
						type="button"
						disabled={selected.length === 0}
						onclick={clearAll}
						class="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-control px-2 text-small font-medium text-brand transition-colors motion-reduce:transition-none hover:text-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:text-ink-muted sm:min-h-0 sm:min-w-0 sm:px-0"
					>
						{t('baselines.clear')}
					</button>
				</div>
			</Popover.Content>
		</Popover.Portal>
	</Popover.Root>
{/if}
