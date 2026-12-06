<!--
@component
Modal dialog to change a committed transaction's category, apply the change to matching rows,
and update an existing matching rule in place or add a new rule with explicit direction.
-->
<script lang="ts">
	import { get } from '#lib/api.js';
	import { day } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type {
		CategoryChangeRequest,
		CategoryPreview,
		Headed,
		RuleAction,
		RuleDirection,
		Transaction
	} from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Button from '#lib/ui/Button.svelte';
	import Dialog from '#lib/ui/Dialog.svelte';
	import Segmented from '#lib/ui/Segmented.svelte';
	import CategoryPicker from './CategoryPicker.svelte';
	import {
		amountDirection,
		buildCategoryChangeRequest,
		countForDirection,
		countsForAction,
		defaultsForAction,
		isNoopCategoryChange
	} from './categoryDialog.js';

	interface Props {
		/** The transaction being edited, or null when closed. */
		row: Transaction | null;
		/** The leaf categories a row can be given, under their headings. */
		leaves: Headed[];
		/** Top-level expense groups available when creating a new category inline. */
		groups?: string[];
		/** Whether rules are configured and editable. */
		rules: boolean;
		/** Whether new categories can be created inline (`session.rules && !session.read_only`). */
		editable?: boolean;
		/** CSRF session token for inline category creation. */
		token?: string;
		/** Element to return focus to when the dialog closes. */
		returnFocus?: () => HTMLElement | null | undefined;
		onclose: () => void;
		onsave: (row: Transaction, request: CategoryChangeRequest) => Promise<void>;
		oncategoryadded?: (name: string) => void | Promise<void>;
	}

	let {
		row,
		leaves,
		groups,
		rules,
		editable = false,
		token = '',
		returnFocus,
		onclose,
		onsave,
		oncategoryadded
	}: Props = $props();

	let displayed = $state<Transaction | null>(null);
	let category = $state('');
	let ruleAction = $state<RuleAction>('none');
	let applyMatching = $state(false);
	let direction = $state<RuleDirection>('out');
	let preview = $state<CategoryPreview | null>(null);
	let previewLoading = $state(false);
	let saving = $state(false);
	let problem = $state<string | null>(null);
	let requestSeq = 0;

	$effect(() => {
		if (!row) {
			requestSeq += 1;
			previewLoading = false;
			return;
		}
		const target = row;
		const seq = ++requestSeq;
		displayed = target;
		category = target.category ?? '';
		ruleAction = 'none';
		applyMatching = false;
		direction = amountDirection(target.amount);
		preview = null;
		previewLoading = true;
		problem = null;

		void get<CategoryPreview>(
			fetch,
			'/api/transactions/category/preview',
			new URLSearchParams({ id: target.id, owner: target.owner })
		)
			.then((result) => {
				if (seq !== requestSeq) return;
				preview = result;
				direction = result.direction;
			})
			.catch(() => {
				if (seq !== requestSeq) return;
				preview = null;
			})
			.finally(() => {
				if (seq !== requestSeq) return;
				previewLoading = false;
			});
	});

	const shown = $derived(row ?? displayed);
	const who = $derived(shown ? shown.counterparty || shown.description : '');
	const txnDirection = $derived<'in' | 'out'>(
		preview ? preview.direction : shown ? amountDirection(shown.amount) : 'out'
	);
	const matched = $derived(rules ? (preview?.matched_rule ?? null) : null);
	const activeCounts = $derived(countsForAction(preview, ruleAction));
	const otherCount = $derived(countForDirection(activeCounts, direction));
	const showDirection = $derived(ruleAction !== 'none' || applyMatching);
	const showApplyCheckbox = $derived(Boolean(preview) && activeCounts.both > 0);
	const directionOptions = $derived<readonly { value: RuleDirection; label: string }[]>([
		{ value: 'out', label: t('transactions.directionOut') },
		{ value: 'in', label: t('transactions.directionIn') },
		{ value: '', label: t('settings.moneyBoth') }
	]);

	function ruleDirectionLabel(dir: RuleDirection): string {
		if (dir === 'in') return t('transactions.directionIn');
		if (dir === 'out') return t('transactions.directionOut');
		return t('settings.moneyBoth');
	}

	function selectRuleAction(next: RuleAction) {
		ruleAction = next;
		if (preview) {
			const defaults = defaultsForAction(preview, next);
			direction = defaults.direction;
			applyMatching = defaults.applyMatching;
		}
	}

	function toggleSaveRule(checked: boolean) {
		selectRuleAction(checked ? 'add' : 'none');
	}

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (!row || !category || saving || previewLoading) return;
		const effectiveApply = showApplyCheckbox && applyMatching;
		if (isNoopCategoryChange(row.category, category, ruleAction, effectiveApply)) {
			onclose();
			return;
		}
		saving = true;
		problem = null;
		try {
			const request = buildCategoryChangeRequest({
				category,
				action: ruleAction,
				applyMatching: effectiveApply,
				direction,
				preview
			});
			await onsave(row, request);
			onclose();
		} catch (error) {
			problem = error instanceof Error ? error.message : String(error);
		} finally {
			saving = false;
		}
	}
</script>

<Dialog
	open={Boolean(row)}
	title={t('transactions.changeCategoryDialogTitle')}
	description={shown
		? t('transactions.changeCategoryDialogMeta', {
				date: day(shown.date),
				account: shown.account
			})
		: undefined}
	dismissible={!saving}
	{onclose}
	{returnFocus}
	class="sm:max-w-2xl"
>
	{#if shown}
		<div class="mb-4 flex items-center justify-between gap-3 rounded-control bg-sunken px-3 py-2">
			<div class="min-w-0 flex-1 space-y-0.5">
				<p class="truncate text-body font-medium text-ink">{who}</p>
				<span
					class="inline-flex items-center rounded-pill border border-line bg-raised px-2 py-0.5 text-micro font-medium {txnDirection ===
					'in'
						? 'text-gain'
						: 'text-ink-secondary'}"
				>
					{t(txnDirection === 'in' ? 'transactions.directionIn' : 'transactions.directionOut')}
				</span>
			</div>
			<Amount value={shown.amount} currency={shown.currency} class="shrink-0 text-body text-ink" />
		</div>

		<form onsubmit={submit} class="space-y-4">
			<div class="space-y-1.5">
				<div class="flex items-center justify-between gap-2">
					<label for="category-dialog-search" class="block text-small text-ink-secondary">
						{t('transactions.chipCategory')}
					</label>
					{#if category}
						<span class="min-w-0 truncate text-caption font-medium text-brand">{category}</span>
					{/if}
				</div>
				<CategoryPicker
					id="category-dialog-search"
					bind:value={category}
					{leaves}
					{groups}
					currentParent={shown.category_parent}
					defaultSide={txnDirection === 'in' ? 'income' : 'expenses'}
					{editable}
					{token}
					disabled={saving}
					resetKey={row?.id ?? ''}
					{oncategoryadded}
				/>
			</div>

			{#if previewLoading}
				<p class="text-small text-ink-secondary">{t('transactions.categoryPreviewLoading')}</p>
			{:else if preview}
				{#if matched}
					<div class="space-y-1.5 rounded-control border border-line bg-sunken/70 px-3 py-2.5">
						<div
							class="flex flex-wrap items-center justify-between gap-2 text-micro text-ink-secondary"
						>
							<span class="font-medium">{t('transactions.matchedRuleLabel')}</span>
							{#if matched.owner}
								<span>{t('transactions.matchedRulePersonal', { owner: matched.owner })}</span>
							{/if}
						</div>
						<p class="text-small text-ink">
							<code class="font-mono text-caption break-all">{matched.match}</code>
							<span class="mx-1 text-ink-secondary" aria-hidden="true">→</span>
							<span class="font-medium">{matched.category}</span>
						</p>
						<p class="text-micro text-ink-secondary">
							{ruleDirectionLabel(matched.direction)}
							{#if matched.account}
								{' '}{t('settings.accountOnly', { account: matched.account })}
							{/if}
							{' · '}
							{matched.matches === 1
								? t('transactions.matchedRuleMatchesOne')
								: t('transactions.matchedRuleMatchesMany', { count: matched.matches })}
						</p>
						{#if matched.fixed}
							<p class="text-micro text-ink-secondary">
								{t('transactions.matchedRuleFixedNote', { reason: matched.fixed })}
							</p>
						{/if}
					</div>

					<fieldset class="space-y-1.5" disabled={saving}>
						<legend class="sr-only">{t('transactions.ruleActionLegend')}</legend>
						<label class="flex min-h-11 items-center gap-2.5 text-small text-ink sm:min-h-0">
							<input
								type="radio"
								name="category-rule-action"
								value="none"
								checked={ruleAction === 'none'}
								onchange={() => selectRuleAction('none')}
								class="size-4 shrink-0 accent-brand"
							/>
							<span>{t('transactions.ruleActionNone')}</span>
						</label>
						{#if !matched.fixed}
							<label class="flex min-h-11 items-center gap-2.5 text-small text-ink sm:min-h-0">
								<input
									type="radio"
									name="category-rule-action"
									value="update"
									checked={ruleAction === 'update'}
									onchange={() => selectRuleAction('update')}
									class="size-4 shrink-0 accent-brand"
								/>
								<span>{t('transactions.ruleActionUpdate')}</span>
							</label>
						{/if}
						{#if preview.can_remember}
							<label class="flex min-h-11 items-center gap-2.5 text-small text-ink sm:min-h-0">
								<input
									type="radio"
									name="category-rule-action"
									value="add"
									checked={ruleAction === 'add'}
									onchange={() => selectRuleAction('add')}
									class="size-4 shrink-0 accent-brand"
								/>
								<span>{t('transactions.ruleActionAddAbove')}</span>
							</label>
						{/if}
					</fieldset>
				{:else if rules && preview.can_remember}
					<label
						class="flex min-h-11 items-center gap-2.5 text-small text-ink sm:min-h-0 sm:items-start"
					>
						<input
							type="checkbox"
							checked={ruleAction === 'add'}
							onchange={(event) => toggleSaveRule(event.currentTarget.checked)}
							disabled={saving}
							class="size-4 shrink-0 accent-brand sm:mt-0.5"
						/>
						<span>{t('transactions.saveAsRule')}</span>
					</label>
				{/if}

				{#if showDirection}
					<div class="space-y-1.5">
						<span class="block text-small text-ink-secondary">
							{t('transactions.directionLabel')}
						</span>
						<Segmented
							value={direction}
							options={directionOptions}
							label={t('transactions.directionLabel')}
							fullWidth
							disabled={saving}
							onchange={(next) => {
								direction = next;
							}}
						/>
					</div>
				{/if}

				{#if showApplyCheckbox}
					<label
						class="flex min-h-11 items-center gap-2.5 text-small text-ink sm:min-h-0 sm:items-start"
					>
						<input
							type="checkbox"
							bind:checked={applyMatching}
							disabled={saving}
							class="size-4 shrink-0 accent-brand sm:mt-0.5"
						/>
						<span>
							{#if otherCount === 1}
								{t('transactions.alsoUpdateOne')}
							{:else if otherCount > 1}
								{t('transactions.alsoUpdateMany', { count: otherCount })}
							{:else}
								{t('transactions.alsoUpdateNoneForDirection')}
							{/if}
						</span>
					</label>
				{/if}
			{/if}

			{#if problem}
				<p class="text-small text-loss" role="alert">{problem}</p>
			{/if}

			<div class="flex justify-end gap-2 pt-1">
				<Button variant="ghost" onclick={onclose} disabled={saving}>
					{t('accounts.cancel')}
				</Button>
				<Button type="submit" variant="primary" disabled={saving || previewLoading || !category}>
					{t(saving ? 'transactions.savingCategory' : 'transactions.saveCategory')}
				</Button>
			</div>
		</form>
	{/if}
</Dialog>
