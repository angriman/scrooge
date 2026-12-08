<!--
@component
Unified regex pattern tester for both classification rules (`mode="rule"`) and person
counterparty matching (`mode="person"`). Supports standalone usage inside a dialog or embedded
usage inside an Add/Edit form without nested `<form>` elements. Nothing is saved.
-->
<script lang="ts">
	import { onDestroy, untrack } from 'svelte';
	import { errorMessage, getWithToken } from '#lib/api.js';
	import { day } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { CounterpartyPatternTest, PatternTest, Rule } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Button from '#lib/ui/Button.svelte';
	import Field from '#lib/ui/Field.svelte';
	import { controlClass } from '#lib/ui/field.js';
	import RuleAccountSelect from './RuleAccountSelect.svelte';
	import { peopleTestQuery } from './people.js';
	import { createLatestRunner, distinctDescription, patternRowMeta, testQuery } from './rules.js';

	interface Props {
		/** Which endpoint & result format to use. */
		mode?: 'rule' | 'person';
		/** Whose rows in `rule` mode: everyone's when empty. */
		owner?: string;
		/** Exact account name in `rule` mode: all accounts when empty. */
		account?: string;
		/** Known account options for standalone `rule` mode filtering. */
		accounts?: readonly string[];
		/** Whether to display `· {row.owner}` in result rows (false for single-person setups). */
		showOwner?: boolean;
		/** The token of these pages, which a pattern tried needs. */
		token: string;
		match?: string;
		direction?: Rule['direction'];
		/** Optional sample text tested in `person` mode. */
		sample?: string;
		/** Embed inside an outer form: omits `<form>` and duplicate pattern inputs. */
		embedded?: boolean;
		/** Automatically test `match` on mount when non-empty. */
		autoRun?: boolean;
	}

	let {
		mode = 'rule',
		owner = '',
		account = $bindable(''),
		accounts = [],
		showOwner = true,
		token,
		match = $bindable(''),
		direction = $bindable(''),
		sample = $bindable(''),
		embedded = false,
		autoRun = false
	}: Props = $props();

	let found = $state<CounterpartyPatternTest | null>(null);
	let trying = $state(false);
	let initialized = false;

	const runner = createLatestRunner<CounterpartyPatternTest>({
		onStart: () => {
			trying = true;
		},
		onResult: (result) => {
			found = result;
		},
		onFinish: () => {
			trying = false;
		}
	});

	async function fetchMatches(
		pattern: string,
		targetDirection: Rule['direction'],
		targetOwner: string,
		targetAccount: string,
		targetSample: string
	): Promise<CounterpartyPatternTest> {
		if (mode === 'person') {
			const answer = await getWithToken<CounterpartyPatternTest>(
				`/api/settings/people/test?${peopleTestQuery(pattern, targetSample)}`,
				token
			);
			return answer.ok
				? answer.sent
				: {
						count: 0,
						rows: [],
						sample_matched: null,
						errors: [errorMessage(answer) ?? t('api.changeRefused')]
					};
		}
		const answer = await getWithToken<PatternTest>(
			`/api/settings/rules/test?${testQuery(pattern, targetDirection, targetOwner, targetAccount.trim())}`,
			token
		);
		return answer.ok
			? { ...answer.sent, sample_matched: null }
			: {
					count: 0,
					rows: [],
					sample_matched: null,
					errors: [errorMessage(answer) ?? t('api.changeRefused')]
				};
	}

	$effect(() => {
		const currentMatch = match;
		const currentDirection = direction;
		const currentOwner = owner;
		const currentAccount = account;
		const live = embedded && mode === 'rule';
		const shouldAutoRun = autoRun;

		untrack(() => {
			if (!initialized) {
				initialized = true;
				if (shouldAutoRun && currentMatch.trim()) {
					void runner.run(() =>
						fetchMatches(currentMatch, currentDirection, currentOwner, currentAccount, sample)
					);
				}
				return;
			}

			if (!live) return;

			if (!currentMatch.trim()) {
				runner.cancel();
				found = null;
				return;
			}

			runner.schedule(() =>
				fetchMatches(currentMatch, currentDirection, currentOwner, currentAccount, sample)
			);
		});
	});

	onDestroy(() => {
		runner.cancel();
	});

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		await run();
	}

	export function reset() {
		runner.cancel();
		found = null;
	}

	/** Try the current pattern (or an explicit override) against committed rows. */
	export async function run(overrideMatch?: string) {
		const pattern = overrideMatch ?? match;
		if (!pattern.trim()) return;
		await runner.run(() => fetchMatches(pattern, direction, owner, account, sample));
	}

	const rows = (count: number) =>
		count === 1 ? t('settings.committedRowOne') : t('settings.committedRowMany', { count });
</script>

{#if embedded}
	<div class="rounded-panel border border-line bg-sunken p-3">
		{#if mode === 'person'}
			<div class="flex flex-wrap items-end gap-2">
				<Field label={t('settings.peopleSampleLabel')} class="min-w-0 flex-1 basis-48">
					<input
						bind:value={sample}
						placeholder={t('settings.peopleSamplePlaceholder')}
						class={controlClass({ className: 'w-full' })}
					/>
				</Field>
				<Button variant="secondary" disabled={trying || !match.trim()} onclick={() => void run()}>
					{trying ? t('settings.trying') : t('settings.try')}
				</Button>
			</div>
		{:else}
			<div class="flex flex-wrap items-center justify-between gap-2">
				<p class="text-caption text-ink-secondary">{t('settings.embeddedTestHint')}</p>
				<Button
					variant="secondary"
					size="sm"
					disabled={trying || !match.trim()}
					onclick={() => void run()}
				>
					{trying ? t('settings.trying') : t('settings.testPatternButton')}
				</Button>
			</div>
		{/if}

		{#if found}
			{@render results(found)}
		{/if}
	</div>
{:else}
	<form onsubmit={submit} class="flex flex-col gap-3">
		<Field
			label={mode === 'person' ? t('settings.peoplePatternLabel') : t('settings.patternToTryLabel')}
		>
			<input
				bind:value={match}
				required
				maxlength="200"
				placeholder={mode === 'person'
					? t('settings.peoplePatternPlaceholder')
					: t('settings.rulePatternPlaceholder')}
				spellcheck="false"
				class={controlClass({ mono: true, className: 'w-full' })}
			/>
		</Field>
		{#if mode === 'rule'}
			<div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
				<Field label={t('settings.moneyLabel')}>
					<select bind:value={direction} class={controlClass({ className: 'w-full' })}>
						<option value="">{t('settings.moneyBoth')}</option>
						<option value="in">{t('cashflow.inShort')}</option>
						<option value="out">{t('cashflow.outShort')}</option>
					</select>
				</Field>
				<Field label={t('settings.ruleAccountLabel')}>
					<RuleAccountSelect
						bind:value={account}
						{accounts}
						label={t('settings.ruleAccountLabel')}
						class="w-full"
					/>
				</Field>
			</div>
		{/if}
		{#if mode === 'person'}
			<Field label={t('settings.peopleSampleLabel')}>
				<input
					bind:value={sample}
					placeholder={t('settings.peopleSamplePlaceholder')}
					class={controlClass({ className: 'w-full' })}
				/>
			</Field>
		{/if}
		<div class="flex justify-end">
			<Button type="submit" variant="primary" disabled={trying || !match.trim()}>
				{trying ? t('settings.trying') : t('settings.try')}
			</Button>
		</div>
	</form>

	{#if found}
		{@render results(found)}
	{/if}
{/if}

{#snippet results(result: CounterpartyPatternTest)}
	<div class="mt-3" aria-live="polite">
		{#each result.errors as error (error)}
			<p class="text-small text-loss" role="alert">{error}</p>
		{/each}
		{#if result.sample_matched !== null}
			<p class="text-small font-medium {result.sample_matched ? 'text-gain' : 'text-ink-muted'}">
				{result.sample_matched
					? t('settings.peopleSampleMatched')
					: t('settings.peopleSampleNotMatched')}
			</p>
		{/if}
		{#if !result.errors.length}
			<p class="mt-1 text-small text-ink-secondary">
				{t('settings.matchesCountPrefix', {
					rows: rows(result.count),
					tail:
						result.count > result.rows.length
							? t('settings.matchesNewestTail', { shown: result.rows.length })
							: result.count
								? ':'
								: '.'
				})}
			</p>
			{#if result.rows.length}
				<ul class="mt-2 max-h-56 divide-y divide-line overflow-y-auto overscroll-contain">
					{#each result.rows as row (row.id)}
						{@const secondary = distinctDescription(row.counterparty, row.description)}
						{@const meta = patternRowMeta(row.owner, row.category, showOwner, mode)}
						<li
							class="grid grid-cols-[auto_minmax(0,1fr)_auto] items-baseline gap-x-3 py-1.5 text-small"
						>
							<span class="text-ink-muted tabular-nums">{day(row.date)}</span>
							<div class="min-w-0">
								<p class="truncate text-ink" title={row.counterparty || row.description}>
									{row.counterparty || row.description}
									{#if meta}
										<span class="text-ink-muted"> · {meta}</span>
									{/if}
								</p>
								{#if secondary}
									<p class="truncate text-caption text-ink-muted" title={secondary}>
										{secondary}
									</p>
								{/if}
							</div>
							<Amount value={row.amount} currency={row.currency} class="text-ink" />
						</li>
					{/each}
				</ul>
			{/if}
		{/if}
	</div>
{/snippet}
