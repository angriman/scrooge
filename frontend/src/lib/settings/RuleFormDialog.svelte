<!--
@component
Shared Add / Edit classification rule dialog for Settings -> Rules: file and placement fields
(add mode), pattern, category, direction, account, kind, embedded PatternTest preview, apply-to-
existing checkbox, error alert, and submit/cancel footer.
-->
<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.js';
	import CategorySelect from '#lib/import/CategorySelect.svelte';
	import { kindName } from '#lib/transactions/filter.js';
	import type { Headed, RulesFile } from '#lib/types.js';
	import Button from '#lib/ui/Button.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Field from '#lib/ui/Field.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import PatternTest from './PatternTest.svelte';
	import RuleAccountSelect from './RuleAccountSelect.svelte';
	import { fileTitle, ruleScope, type Draft } from './rules.js';

	interface Props {
		open: boolean;
		mode: 'add' | 'edit';
		/** Draft fields bound to the form. */
		draft: Draft;
		/** Target rule file key (used when `mode === 'add'`). */
		file?: string;
		/** Whether a new rule is inserted first or last (used when `mode === 'add'`). */
		first?: boolean;
		/** Whether to re-apply the rule to existing transactions. */
		applyToExisting: boolean;
		/** Available target files for new rules (`mode === 'add'`). */
		addTargets?: readonly RulesFile[];
		/** Original pattern length in edit mode so longer hand-edited patterns stay editable. */
		initialMatch?: string;
		/** Rule owner scope (empty string for shared). */
		owner: string;
		showOwner: boolean;
		leaves: Headed[];
		accounts: readonly string[];
		kinds: readonly string[];
		token: string;
		busy: boolean;
		problem: string | null;
		returnFocus?: () => HTMLElement | null | undefined;
		onclose: () => void;
		onsubmit: (event: SubmitEvent) => void;
	}

	let {
		open,
		mode,
		draft = $bindable(),
		file = $bindable(''),
		first = $bindable(true),
		applyToExisting = $bindable(),
		addTargets = [],
		initialMatch = '',
		owner,
		showOwner,
		leaves,
		accounts,
		kinds,
		token,
		busy,
		problem,
		returnFocus,
		onclose,
		onsubmit
	}: Props = $props();

	const title = $derived(
		mode === 'edit' ? t('settings.editRuleDialogTitle') : t('settings.addRuleDialogTitle')
	);
	const description = $derived(
		mode === 'edit' ? (ruleScope(owner || null, draft.account.trim()) ?? undefined) : undefined
	);
	const categoryLabel = $derived(
		mode === 'edit'
			? `${t('transactions.chipCategory')}: ${initialMatch}`
			: t('transactions.chipCategory')
	);
	const patternMaxLength = $derived(mode === 'edit' ? Math.max(200, initialMatch.length) : 200);
	const submitDisabled = $derived(
		busy || !draft.category || (mode === 'add' && !draft.match.trim())
	);
	const submitLabel = $derived(
		mode === 'edit'
			? busy
				? t('settings.saving')
				: t('settings.save')
			: busy
				? t('import.adding')
				: t('settings.addRuleButton')
	);
</script>

<Dialog
	{open}
	{title}
	{description}
	dismissible={!busy}
	{onclose}
	{returnFocus}
	class="sm:max-w-xl"
>
	{#if open}
		<form {onsubmit} class="flex flex-col gap-4">
			{#if mode === 'add' && addTargets.length > 1}
				<Field label={t('settings.ruleFileLabel')}>
					<select bind:value={file} disabled={busy} class={controlClass({ className: 'w-full' })}>
						{#each addTargets as target (target.key)}
							<option value={target.key}>{fileTitle(target)}</option>
						{/each}
					</select>
				</Field>
			{/if}

			<Field label={t('settings.patternLabel')}>
				<input
					bind:value={draft.match}
					required
					maxlength={patternMaxLength}
					spellcheck="false"
					disabled={busy}
					placeholder={mode === 'add' ? t('settings.rulePatternPlaceholder') : undefined}
					class={controlClass({ mono: true, className: 'w-full' })}
				/>
			</Field>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<Field label={t('transactions.chipCategory')}>
					<CategorySelect
						bind:value={draft.category}
						{leaves}
						label={categoryLabel}
						disabled={busy}
						class="w-full"
					/>
				</Field>

				<Field label={t('settings.moneyLabel')}>
					<select
						bind:value={draft.direction}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('settings.moneyBoth')}</option>
						<option value="in">{t('cashflow.inShort')}</option>
						<option value="out">{t('cashflow.outShort')}</option>
					</select>
				</Field>
			</div>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<Field label={t('settings.ruleAccountLabel')}>
					<RuleAccountSelect
						bind:value={draft.account}
						{accounts}
						label={t('settings.ruleAccountLabel')}
						disabled={busy}
						class="w-full"
					/>
				</Field>

				<Field label={t('settings.ruleKindLabel')}>
					<select
						bind:value={draft.kind}
						disabled={busy}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="">{t('settings.kindKeepStatement')}</option>
						{#each kinds as kind (kind)}
							<option value={kind}>{kindName(kind)}</option>
						{/each}
					</select>
				</Field>
			</div>

			{#if mode === 'add'}
				<Field label={t('settings.rulePlacementLabel')}>
					<select
						value={first ? 'first' : 'last'}
						disabled={busy}
						onchange={(event) => (first = event.currentTarget.value === 'first')}
						class={controlClass({ className: 'w-full' })}
					>
						<option value="first">{t('settings.rulePlaceFirst')}</option>
						<option value="last">{t('settings.rulePlaceLast')}</option>
					</select>
				</Field>
			{/if}

			<PatternTest
				mode="rule"
				embedded
				autoRun={mode === 'edit'}
				{token}
				{owner}
				account={draft.account.trim()}
				{showOwner}
				bind:match={draft.match}
				bind:direction={draft.direction}
			/>

			<label
				class="flex min-h-11 cursor-pointer items-center gap-2.5 text-small text-ink sm:min-h-0"
			>
				<input
					type="checkbox"
					bind:checked={applyToExisting}
					disabled={busy}
					class="size-4 shrink-0 accent-brand"
				/>
				<span>{t('settings.applyRuleToExisting')}</span>
			</label>

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2">
				<Button variant="secondary" disabled={busy} onclick={onclose}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={submitDisabled}>
					{submitLabel}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>
