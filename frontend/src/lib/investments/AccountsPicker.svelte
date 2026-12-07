<!--
@component
Account filter popover for the Investments performance hero: supports investment, Pillar 3a,
bank, Pillar 2, and card accounts, including grouped multi-currency sub-accounts with tri-state
checkboxes, expand/collapse, Only selection, and Default / All quick actions.
-->
<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Minus from '@lucide/svelte/icons/minus';
	import { Popover } from 'bits-ui';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { PortfolioAccountChoice } from '#lib/types.js';
	import { cn } from '#lib/ui/cn.js';
	import {
		accountKindLabel,
		accountsButtonLabel,
		accountsParamFor,
		choiceState,
		isAllSelection,
		isDefaultSelection,
		selectedLeafKeys
	} from './portfolioPerformance.js';

	interface Props {
		choices: readonly PortfolioAccountChoice[];
		multiplePeople: boolean;
		onchange: (accountsParam: string | null) => void;
	}

	let { choices, multiplePeople, onchange }: Props = $props();

	let open = $state(false);
	let expanded = $state<Record<string, boolean>>({});

	const accountsLabel = $derived(accountsButtonLabel(choices, multiplePeople));
	const isDefault = $derived(isDefaultSelection(choices));
	const isAll = $derived(isAllSelection(choices));

	$effect(() => {
		for (const choice of choices) {
			if (choiceState(choice) === 'mixed' && !expanded[choice.key]) {
				expanded[choice.key] = true;
			}
		}
	});

	function toggleAccount(target: PortfolioAccountChoice) {
		const next = selectedLeafKeys(choices);
		const subs = target.sub_accounts;
		if (subs && subs.length > 1) {
			const allSelected = subs.every((sub) => next.has(sub.key));
			for (const sub of subs) {
				if (allSelected) next.delete(sub.key);
				else next.add(sub.key);
			}
		} else if (next.has(target.key)) {
			next.delete(target.key);
		} else {
			next.add(target.key);
		}
		onchange(accountsParamFor(choices, next));
	}

	function toggleSubAccount(subKey: string) {
		const next = selectedLeafKeys(choices);
		if (next.has(subKey)) next.delete(subKey);
		else next.add(subKey);
		onchange(accountsParamFor(choices, next));
	}

	function selectOnlyAccount(target: PortfolioAccountChoice) {
		const keys =
			target.sub_accounts && target.sub_accounts.length > 1
				? target.sub_accounts.map((sub) => sub.key)
				: [target.key];
		onchange(accountsParamFor(choices, new Set(keys)));
		open = false;
	}

	function selectOnlySubAccount(subKey: string) {
		onchange(accountsParamFor(choices, new Set([subKey])));
		open = false;
	}

	function selectDefault() {
		onchange(null);
		open = false;
	}

	function selectAll() {
		onchange(accountsParamFor(choices, new Set(choices.map((c) => c.key))));
		open = false;
	}
</script>

{#if choices.length > 0}
	<Popover.Root bind:open>
		<Popover.Trigger
			aria-label={t('investments.perfAccountsAria')}
			title={accountsLabel}
			class={cn(
				'inline-flex h-11 shrink-0 items-center gap-1 rounded-control border px-2 text-small transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:h-8',
				isDefault
					? 'border-line bg-sunken text-ink hover:border-line-strong'
					: 'border-brand/40 bg-brand-soft text-ink'
			)}
		>
			<span class="max-w-28 truncate xl:max-w-36">{accountsLabel}</span>
			<ChevronDown class="size-3.5 shrink-0 text-ink-secondary" aria-hidden="true" />
		</Popover.Trigger>
		<Popover.Portal>
			<Popover.Content
				sideOffset={6}
				align="end"
				class="z-50 max-h-[min(26rem,var(--bits-popover-content-available-height))] w-72 overflow-y-auto overscroll-contain rounded-panel border border-line bg-raised p-2 shadow-float"
			>
				<ul class="grid gap-0.5" aria-label={t('investments.perfAccountsAria')}>
					{#each choices as choice (choice.key)}
						{@const displayName = multiplePeople ? `${choice.name} (${choice.owner})` : choice.name}
						{@const state = choiceState(choice)}
						{@const subs = choice.sub_accounts ?? []}
						{@const hasSubs = subs.length > 1}
						{@const isExpanded = hasSubs && Boolean(expanded[choice.key])}
						<li>
							<div
								class="flex items-center justify-between gap-1 rounded-control px-2 py-1.5 transition-colors motion-reduce:transition-none hover:bg-sunken dark:hover:bg-panel"
							>
								{#if hasSubs}
									<button
										type="button"
										aria-expanded={isExpanded}
										aria-label={t(
											isExpanded ? 'accounts.collapseSubAccounts' : 'accounts.expandSubAccounts',
											{ account: displayName }
										)}
										onclick={() => (expanded[choice.key] = !isExpanded)}
										class="-ml-2 grid min-h-11 min-w-11 shrink-0 place-items-center rounded-control text-ink-muted transition-colors motion-reduce:transition-none hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:-ml-1 sm:size-6 sm:min-h-0 sm:min-w-0"
									>
										<ChevronDown
											class={cn(
												'size-3.5 transition-transform motion-reduce:transition-none',
												!isExpanded && '-rotate-90'
											)}
											aria-hidden="true"
										/>
									</button>
								{/if}
								<button
									type="button"
									role="checkbox"
									aria-checked={state === 'mixed' ? 'mixed' : state === 'checked'}
									onclick={() => toggleAccount(choice)}
									class="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 rounded-control text-left text-small transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0"
								>
									<span
										class={cn(
											'grid size-4 shrink-0 place-items-center rounded-[4px] border transition-colors motion-reduce:transition-none',
											state !== 'unchecked'
												? 'border-brand bg-brand text-on-brand'
												: 'border-line-strong bg-panel'
										)}
										aria-hidden="true"
									>
										{#if state === 'checked'}
											<Check class="size-3 stroke-[2.5]" />
										{:else if state === 'mixed'}
											<Minus class="size-3 stroke-[2.5]" />
										{/if}
									</span>
									<span class="min-w-0 flex-1">
										<span class="block truncate text-ink">{displayName}</span>
										<span class="block text-caption text-ink-muted">
											{accountKindLabel(choice.kind)}{#if hasSubs}
												{' · '}{t('accounts.currenciesCount', { count: subs.length })}{/if}
										</span>
									</span>
								</button>
								<button
									type="button"
									aria-label="{t('investments.perfAccountOnly')}: {displayName}"
									onclick={() => selectOnlyAccount(choice)}
									class="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-control px-2 py-1 text-caption font-medium text-brand transition-colors motion-reduce:transition-none hover:bg-brand-soft hover:text-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:min-w-0"
								>
									{t('investments.perfAccountOnly')}
								</button>
							</div>
							{#if isExpanded}
								<ul class="mt-0.5 ml-5 grid gap-0.5 border-l border-line pl-2">
									{#each subs as sub (sub.key)}
										<li
											class="flex items-center justify-between gap-2 rounded-control px-2 py-1 transition-colors motion-reduce:transition-none hover:bg-sunken dark:hover:bg-panel"
										>
											<button
												type="button"
												role="checkbox"
												aria-checked={sub.included}
												onclick={() => toggleSubAccount(sub.key)}
												class="flex min-h-11 min-w-0 flex-1 items-center gap-2 rounded-control text-left text-small transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0"
											>
												<span
													class={cn(
														'grid size-3.5 shrink-0 place-items-center rounded-[4px] border transition-colors motion-reduce:transition-none',
														sub.included
															? 'border-brand bg-brand text-on-brand'
															: 'border-line-strong bg-panel'
													)}
													aria-hidden="true"
												>
													{#if sub.included}
														<Check class="size-2.5 stroke-[2.5]" />
													{/if}
												</span>
												<span class="truncate text-ink">{sub.name}</span>
											</button>
											<button
												type="button"
												aria-label="{t('investments.perfAccountOnly')}: {sub.name}"
												onclick={() => selectOnlySubAccount(sub.key)}
												class="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-control px-2 py-1 text-caption font-medium text-brand transition-colors motion-reduce:transition-none hover:bg-brand-soft hover:text-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus sm:min-h-0 sm:min-w-0"
											>
												{t('investments.perfAccountOnly')}
											</button>
										</li>
									{/each}
								</ul>
							{/if}
						</li>
					{/each}
				</ul>
				<div
					class="mt-2 flex items-center justify-between border-t border-line px-2 pt-2 text-small"
				>
					<button
						type="button"
						disabled={isDefault}
						onclick={selectDefault}
						class="inline-flex min-h-11 min-w-11 items-center justify-center rounded-control px-2 font-medium text-brand transition-colors motion-reduce:transition-none hover:text-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:text-ink-muted sm:min-h-0 sm:min-w-0 sm:px-0"
					>
						{t('investments.perfAccountsDefault')}
					</button>
					<button
						type="button"
						disabled={isAll}
						onclick={selectAll}
						class="inline-flex min-h-11 min-w-11 items-center justify-center rounded-control px-2 font-medium text-brand transition-colors motion-reduce:transition-none hover:text-brand-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus disabled:text-ink-muted sm:min-h-0 sm:min-w-0 sm:px-0"
					>
						{t('investments.perfAccountsAll')}
					</button>
				</div>
			</Popover.Content>
		</Popover.Portal>
	</Popover.Root>
{/if}
