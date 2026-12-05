<!--
@component
What the transactions are cut to (or shown in the side panel), over the last two years: one
category, merchant or account, a bar for each month against its usual month (the dashed line),
the last month lighter while it is not over. A category or a merchant is what was spent (or
earned); an account is its net flow, money put aside above the line of nothing and money taken
out below it. Beside or below it, where most of a category was spent, or what an account holds
now. A month pointed at is said in full beneath.
-->
<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import { month, monthName } from '#lib/format/date.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { TransactionsContext } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import { draw, flow } from './context.js';

	interface Props {
		context: TransactionsContext;
		/** The address of the transactions of a merchant (used when `onmerchant` is not given). */
		merchant?: (name: string) => string;
		/** Called when a top merchant is clicked (e.g. to switch the side panel to it). */
		onmerchant?: (name: string) => void;
		/** Rendered inside a SidePanel: omit the outer card chrome and duplicate heading. */
		embedded?: boolean;
	}

	let { context, merchant, onmerchant, embedded = false }: Props = $props();

	const KINDS = $derived({
		category: t('transactions.kindCategory'),
		merchant: t('transactions.kindMerchant'),
		account: t('transactions.kindAccount')
	});
	const HEIGHT = 64;

	let width = $state(480);
	const drawn = $derived(
		draw(context.months, context.usual, context.partial, width, HEIGHT, context.net)
	);
	const first = $derived(context.months[0]);
	const last = $derived(context.months.at(-1));
	const verb = $derived(
		t(
			context.net
				? 'transactions.verbNetFlow'
				: context.earned
					? 'transactions.verbEarned'
					: 'transactions.verbSpent'
		)
	);
	const said = $derived(
		t(context.net ? 'transactions.lastTwoYearsNet' : 'transactions.lastTwoYears')
	);

	/** The colour of a bar: of a net flow, money put aside is a gain and money taken out a
	 * loss; the last month is lighter while it is not over. */
	function fill(negative: boolean, partial: boolean): string {
		if (negative) return partial ? 'fill-loss/35 stroke-loss' : 'fill-loss';
		if (context.net) return partial ? 'fill-gain/35 stroke-gain' : 'fill-gain';
		return partial ? 'fill-brand/35 stroke-brand' : 'fill-brand';
	}

	let shown = $state<number | null>(null);
	const pointed = $derived(shown === null ? null : context.months[shown]);

	function handleChartKey(event: KeyboardEvent) {
		const count = drawn.bars.length;
		if (count <= 1) return;
		const last = count - 1;
		const current = shown ?? last;
		if (event.key === 'ArrowLeft') {
			event.preventDefault();
			shown = Math.max(0, current - 1);
		} else if (event.key === 'ArrowRight') {
			event.preventDefault();
			shown = Math.min(last, current + 1);
		} else if (event.key === 'Home') {
			event.preventDefault();
			shown = 0;
		} else if (event.key === 'End') {
			event.preventDefault();
			shown = last;
		} else if (event.key === 'Escape') {
			shown = null;
		}
	}
</script>

{#snippet body()}
	{#each context.errors as error (error)}
		<p class="mt-3 flex items-start gap-2 text-small text-ink" role="status">
			<CircleAlert class="mt-0.5 size-4 shrink-0 text-caution" aria-hidden="true" />
			{error}
		</p>
	{/each}

	{#if first && last}
		{@const told = pointed ?? last}
		{@const sofar = context.partial && told === last ? t('transactions.contextSoFarSuffix') : ''}
		<div
			class={embedded
				? 'space-y-5'
				: 'mt-3 grid gap-x-6 gap-y-4 md:grid-cols-[minmax(0,1fr)_16rem]'}
		>
			<div class="min-w-0">
				<div bind:clientWidth={width}>
					<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
					<svg
						viewBox="0 0 {width} {HEIGHT}"
						class="block h-16 w-full touch-pan-y overflow-visible rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
						role={drawn.bars.length > 1 ? 'slider' : 'img'}
						tabindex={drawn.bars.length > 1 ? 0 : undefined}
						aria-label={t('transactions.contextChartAria', {
							verb,
							first: month(`${first.month}-01`),
							last: month(`${last.month}-01`),
							against: context.usual === null ? '' : t('transactions.contextAgainstUsualAria')
						})}
						aria-valuemin={drawn.bars.length > 1 ? 0 : undefined}
						aria-valuemax={drawn.bars.length > 1 ? drawn.bars.length - 1 : undefined}
						aria-valuenow={drawn.bars.length > 1 ? (shown ?? drawn.bars.length - 1) : undefined}
						aria-valuetext={told
							? `${monthName(told.month)}: ${told.amount} ${context.currency}`
							: undefined}
						onkeydown={handleChartKey}
						onblur={() => (shown = null)}
					>
						{#each drawn.bars as bar, index (bar.month)}
							<g
								role="presentation"
								onpointerdown={() => (shown = index)}
								onpointerenter={() => (shown = index)}
								onpointerleave={() => (shown = null)}
								opacity={shown === null || shown === index ? 1 : 0.45}
							>
								<rect
									x={bar.x - (width / drawn.bars.length - bar.width) / 2}
									y="0"
									width={width / drawn.bars.length}
									height={HEIGHT}
									fill="transparent"
								/>
								{#if bar.height > 0}
									<rect
										x={bar.x}
										y={bar.y}
										width={bar.width}
										height={bar.height}
										rx="1"
										class={fill(bar.negative, bar.partial)}
										stroke-dasharray={bar.partial ? '2 2' : undefined}
										stroke-width={bar.partial ? 1 : 0}
									/>
								{/if}
							</g>
						{/each}
						<line
							x1="0"
							x2={width}
							y1={Math.min(drawn.zero, HEIGHT - 0.5)}
							y2={Math.min(drawn.zero, HEIGHT - 0.5)}
							class="stroke-line"
						/>
						{#if drawn.usual !== null}
							<line
								x1="0"
								x2={width}
								y1={drawn.usual}
								y2={drawn.usual}
								class="stroke-ink-secondary"
								stroke-dasharray="4 3"
								pointer-events="none"
							/>
						{/if}
					</svg>
				</div>
				<div class="mt-1 flex justify-between text-caption text-ink-muted">
					<span>{month(`${first.month}-01`)}</span>
					<span
						>{month(`${last.month}-01`)}{context.partial
							? t('transactions.contextCommaSoFar')
							: ''}</span
					>
				</div>

				<p
					class="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-small text-ink-secondary"
					aria-live="polite"
				>
					<span>
						{#if context.net}
							{@const moved = flow(told.amount)}
							{t('transactions.contextInMonth', {
								verb: moved.said,
								month: monthName(told.month),
								sofar
							})}
							<Amount
								value={moved.amount}
								currency={context.currency}
								places={0}
								class="text-body text-ink"
							/>
						{:else}
							{t('transactions.contextInMonth', {
								verb,
								month: monthName(told.month),
								sofar
							})}
							<Amount
								value={told.amount}
								currency={context.currency}
								places={0}
								class="text-body text-ink"
							/>
						{/if}
					</span>
					<span class="inline-flex items-baseline gap-1.5">
						<span
							class="inline-block w-3 border-t border-dashed border-ink-secondary"
							aria-hidden="true"
						></span>
						{#if context.usual === null}
							{t('transactions.contextUsualUnknown')}
						{:else if context.net}
							{@const usual = flow(context.usual)}
							{@const usualLower = t(
								context.usual.startsWith('-')
									? 'transactions.contextTakenOutLower'
									: 'transactions.contextPutAsideLower'
							)}
							{t('transactions.contextUsualNet', { flow: usualLower })}
							<Amount
								value={usual.amount}
								currency={context.currency}
								places={0}
								class="text-body text-ink"
							/>
						{:else}
							{t('transactions.contextUsual')}
							<Amount
								value={context.usual}
								currency={context.currency}
								places={0}
								class="text-body text-ink"
							/>
						{/if}
					</span>
				</p>
			</div>

			{#if context.merchants?.length}
				<div>
					<h3 class="text-caption text-ink-muted">
						{t(context.earned ? 'transactions.mostCameFrom' : 'transactions.mostSpentAt')}
					</h3>
					<ul class="mt-1 divide-y divide-line">
						{#each context.merchants as payee (payee.name)}
							<li>
								{#if onmerchant}
									<button
										type="button"
										onclick={() => onmerchant(payee.name)}
										class="flex min-h-11 w-full items-center gap-3 rounded-control px-1.5 py-2 text-left hover:bg-sunken sm:min-h-0 sm:items-baseline sm:py-1.5"
									>
										<span class="min-w-0 flex-1 truncate text-body text-ink">{payee.name}</span>
										<span class="text-caption text-ink-muted tabular-nums">{payee.count}×</span>
										<Amount
											value={payee.amount}
											currency={context.currency}
											places={0}
											class="text-body text-ink"
										/>
									</button>
								{:else}
									<a
										href={merchant?.(payee.name)}
										class="flex min-h-11 items-center gap-3 rounded-control px-1 py-2 hover:bg-sunken sm:min-h-0 sm:items-baseline sm:py-1.5"
									>
										<span class="min-w-0 flex-1 truncate text-body text-ink">{payee.name}</span>
										<span class="text-caption text-ink-muted tabular-nums">{payee.count}×</span>
										<Amount
											value={payee.amount}
											currency={context.currency}
											places={0}
											class="text-body text-ink"
										/>
									</a>
								{/if}
							</li>
						{/each}
					</ul>
				</div>
			{/if}
		</div>
	{:else if !context.errors.length}
		<p class="mt-2 text-small text-ink-secondary">{t('transactions.contextEmpty')}</p>
	{/if}
{/snippet}

{#if embedded}
	<div>
		{@render body()}
	</div>
{:else}
	<section
		class="rounded-panel border border-line bg-panel p-4"
		aria-label={t('transactions.contextSectionAria', { name: context.name })}
	>
		<header class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
			<div class="min-w-0">
				<p class="text-caption text-ink-muted">{KINDS[context.kind]}, {said}</p>
				<h2 class="truncate text-title font-medium text-ink">{context.name}</h2>
			</div>
			{#if context.balance !== null}
				<p class="text-small text-ink-secondary">
					{t('transactions.holdsNowBefore')}
					<Amount
						value={context.balance}
						currency={context.currency}
						class="text-body text-ink"
					/>{#if t('transactions.holdsNowAfter')}
						{t('transactions.holdsNowAfter')}{/if}
				</p>
			{/if}
		</header>
		{@render body()}
	</section>
{/if}
