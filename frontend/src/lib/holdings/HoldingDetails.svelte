<!--
@component
Details of one held instrument inside the side panel: its current value and gain, a small value
chart over time, its positions account by account in the instrument's currency, what it returned
over each range, its latest committed transactions, and its logo.
-->
<script lang="ts">
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import FileText from '@lucide/svelte/icons/file-text';
	import { resolve } from '$app/paths';
	import { assetColor } from '#lib/design/data.js';
	import { day } from '#lib/format/date.js';
	import { currencySymbol, exact, money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import { kindName } from '#lib/transactions/filter.js';
	import type {
		HeldInstrument,
		HoldingDetail,
		HoldingDetailResponse,
		Position,
		Transaction
	} from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Change from '#lib/ui/Change.svelte';
	import Share from '#lib/ui/Share.svelte';
	import { cn } from '#lib/ui/cn.js';
	import HoldingReturns from './HoldingReturns.svelte';
	import LogoControl from './LogoControl.svelte';
	import { defaultCostTarget } from './costBasis.js';
	import {
		chartGeometry,
		detailParams,
		holdingTransactionsParams,
		nearestPoint
	} from './detail.js';
	import { holdingName, optionDirection, optionMultiplier, optionPutCall } from './names.js';

	interface Props {
		holding: HeldInstrument;
		/** Whether this instrument currently has a custom logo. */
		hasLogo: boolean;
		currency: string;
		/** The last day: a price from another day says so. */
		lastDay: string;
		/** Whether several people's positions are listed: each says whose it is. */
		people: boolean;
		/** Owner filter currently active on the page, or null for the household. */
		owner?: string | null;
		/** The token a change of a logo needs; null where logos cannot be changed. */
		token?: string | null;
		/** Called once a logo is changed. */
		onlogo?: () => void | Promise<void>;
		/** Called when the user sets or edits a position's manual cost basis; null in read-only mode. */
		oneditcost?: ((holding: HeldInstrument, position: Position) => void) | null;
	}

	let {
		holding,
		hasLogo,
		currency,
		lastDay,
		people,
		owner = null,
		token = null,
		onlogo = () => {},
		oneditcost = null
	}: Props = $props();

	const CHART_W = 420;
	const CHART_H = 120;
	const positionsTitleId = $props.id();

	const color = $derived(assetColor(holding.asset));
	const displayName = $derived(holdingName(holding));
	const optDir = $derived(optionDirection(holding));
	const optMult = $derived(optionMultiplier(holding));

	let detail = $state<HoldingDetail | null>(null);
	let detailErrors = $state<string[]>([]);
	let loading = $state(false);
	let loadError = $state<string | null>(null);
	let hovered = $state<number | null>(null);

	$effect(() => {
		const params = detailParams(holding, currency, owner);
		const controller = new AbortController();
		loading = true;
		loadError = null;
		detail = null;
		detailErrors = [];
		hovered = null;

		void (async () => {
			try {
				const response = await fetch(`/api/holdings/detail?${params}`, {
					signal: controller.signal
				});
				if (controller.signal.aborted) return;
				if (response.status === 401) {
					location.assign(`/login?next=${encodeURIComponent(location.pathname + location.search)}`);
					return;
				}
				const sent = (await response.json().catch(() => null)) as
					(Partial<HoldingDetailResponse> & { errors?: string[] }) | null;
				if (controller.signal.aborted) return;
				if (!response.ok || !sent?.detail) {
					loadError = (sent?.errors ?? []).join(' ') || t('holdings.chartUnavailable');
				} else {
					detail = sent.detail;
					detailErrors = sent.errors ?? [];
				}
			} catch (err) {
				if (controller.signal.aborted) return;
				if (!(err instanceof Error && err.name === 'AbortError')) {
					loadError = t('holdings.chartUnavailable');
				}
			} finally {
				if (!controller.signal.aborted) loading = false;
			}
		})();

		return () => controller.abort();
	});

	const geometry = $derived(
		detail?.series.length ? chartGeometry(detail.series, CHART_W, CHART_H) : null
	);
	const activePoint = $derived(
		geometry ? geometry.points[hovered ?? geometry.points.length - 1] : null
	);
	const chartRangeDistinct = $derived(
		geometry ? money(geometry.min, 0) !== money(geometry.max, 0) : false
	);
	const transactionsHref = $derived(
		`${resolve('/transactions')}?${holdingTransactionsParams(holding, owner)}`
	);

	function handlePointerMove(event: PointerEvent) {
		if (!geometry) return;
		const svg = event.currentTarget as SVGSVGElement;
		const rect = svg.getBoundingClientRect();
		if (!rect.width) return;
		const x = ((event.clientX - rect.left) / rect.width) * CHART_W;
		hovered = nearestPoint(geometry.points, x);
	}

	function handleChartKey(event: KeyboardEvent) {
		if (!geometry || geometry.points.length <= 1) return;
		const last = geometry.points.length - 1;
		const current = hovered ?? last;
		if (event.key === 'ArrowLeft') {
			event.preventDefault();
			hovered = Math.max(0, current - 1);
		} else if (event.key === 'ArrowRight') {
			event.preventDefault();
			hovered = Math.min(last, current + 1);
		} else if (event.key === 'Home') {
			event.preventDefault();
			hovered = 0;
		} else if (event.key === 'End') {
			event.preventDefault();
			hovered = last;
		} else if (event.key === 'Escape') {
			hovered = null;
		}
	}

	const priced = (position: Position) => {
		if (position.price === null) return '–';
		return exact(position.price);
	};
	const priceNote = (position: Position) =>
		position.price_is_trade
			? t('holdings.lastTradePrice')
			: position.price_day && position.price_day !== lastDay
				? t('holdings.closeOf', { date: day(position.price_day) })
				: '';

	const amountTone = (row: Transaction) =>
		row.kind === 'internal' || row.kind === 'transfer'
			? 'text-ink-secondary'
			: row.amount.startsWith('-')
				? 'text-ink'
				: 'text-gain';
</script>

<div
	class="mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2 border-b border-line pb-4"
>
	<div>
		<p class="text-figure font-medium tracking-tight text-ink">
			<Amount value={holding.value} {currency} places={0} />
		</p>
		<p class="mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
			<Share share={holding.share} {color} showLabel labelClass="min-w-0 text-left" />
			{#if holding.share !== null}
				<span class="text-small text-ink-secondary">{t('holdings.ofSecurities')}</span>
			{/if}
		</p>
	</div>
	<div class="text-left sm:text-right">
		{#if holding.gain === null}
			<p class="text-small text-ink-muted">{t('holdings.costNotKnown')}</p>
			{#if oneditcost}
				<button
					type="button"
					onclick={() => {
						const target = defaultCostTarget(holding);
						oneditcost(target.holding, target.position);
					}}
					class="mt-1 inline-flex min-h-11 items-center text-caption font-medium text-brand hover:text-brand-hover sm:min-h-0"
				>
					{t('holdings.setCostBasis')}
				</button>
			{/if}
		{:else}
			<p class="text-caption text-ink-muted">{t('investments.sinceBought')}</p>
			<Change amount={holding.gain} percent={holding.return_percent} class="mt-0.5 text-body" />
		{/if}
	</div>
</div>

{#if holding.option}
	<dl
		class="mb-5 grid grid-cols-2 gap-x-4 gap-y-2 border-b border-line pb-4 text-small sm:grid-cols-3"
	>
		<div>
			<dt class="text-caption text-ink-muted">{t('holdings.optionUnderlying')}</dt>
			<dd class="mt-0.5 font-medium text-ink">{holding.option.underlying}</dd>
		</div>
		<div>
			<dt class="text-caption text-ink-muted">{t('holdings.optionTypeLabel')}</dt>
			<dd class="mt-0.5 font-medium text-ink">
				{optDir ? `${optDir} ${optionPutCall(holding.option)}` : optionPutCall(holding.option)}
			</dd>
		</div>
		<div>
			<dt class="text-caption text-ink-muted">{t('holdings.optionStrike')}</dt>
			<dd class="mt-0.5 font-medium text-ink tabular-nums">{exact(holding.option.strike)}</dd>
		</div>
		<div>
			<dt class="text-caption text-ink-muted">{t('holdings.optionExpiryLabel')}</dt>
			<dd class="mt-0.5 font-medium text-ink tabular-nums">{day(holding.option.expiry)}</dd>
		</div>
		<div>
			<dt class="text-caption text-ink-muted">{t('holdings.optionMultiplierLabel')}</dt>
			<dd class="mt-0.5 font-medium text-ink tabular-nums">{optMult}</dd>
		</div>
	</dl>
{/if}

<!-- Value over time chart -->
<section class="mb-5 border-b border-line pb-4">
	<div class="mb-2 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
		<h3 class="text-small font-medium text-ink-secondary">
			{t('holdings.chartTitle', { currency })}
		</h3>
		{#if activePoint}
			<p class="text-small text-ink-secondary tabular-nums" aria-live="polite">
				<span>{day(activePoint.day)}</span>
				<span class="mx-1 text-ink-muted">·</span>
				<Amount value={activePoint.value} {currency} places={0} class="font-medium text-ink" />
			</p>
		{/if}
	</div>

	{#if loading}
		<p class="py-6 text-small text-ink-muted" aria-busy="true">{t('holdings.chartLoading')}</p>
	{:else if loadError}
		<p class="flex items-start gap-2 py-2 text-small text-ink-secondary" role="status">
			<CircleAlert class="mt-0.5 size-3.5 shrink-0 text-caution" aria-hidden="true" />
			{loadError}
		</p>
	{:else if detailErrors.length}
		{#each detailErrors as err (err)}
			<p class="flex items-start gap-2 py-2 text-small text-ink-secondary" role="status">
				<CircleAlert class="mt-0.5 size-3.5 shrink-0 text-caution" aria-hidden="true" />
				{err}
			</p>
		{/each}
	{:else if geometry}
		<div class="mb-1 flex items-center justify-between text-caption text-ink-muted tabular-nums">
			<span>{money(geometry.max, 0)} {currencySymbol(currency)}</span>
			{#if chartRangeDistinct}
				<span>{money(geometry.min, 0)} {currencySymbol(currency)}</span>
			{/if}
		</div>
		<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
		<svg
			viewBox="0 0 {CHART_W} {CHART_H}"
			class="block h-28 w-full touch-pan-y rounded-control select-none focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
			role={geometry.points.length > 1 ? 'slider' : 'img'}
			tabindex={geometry.points.length > 1 ? 0 : undefined}
			aria-label={t('holdings.chartAria', { name: displayName, currency })}
			aria-valuemin={geometry.points.length > 1 ? 0 : undefined}
			aria-valuemax={geometry.points.length > 1 ? geometry.points.length - 1 : undefined}
			aria-valuenow={geometry.points.length > 1
				? (hovered ?? geometry.points.length - 1)
				: undefined}
			aria-valuetext={activePoint
				? `${day(activePoint.day)}, ${money(activePoint.value)} ${currency}`
				: undefined}
			onpointerdown={handlePointerMove}
			onpointermove={handlePointerMove}
			onpointerleave={() => (hovered = null)}
			onkeydown={handleChartKey}
			onblur={() => (hovered = null)}
		>
			<line x1="6" x2={CHART_W - 6} y1="10" y2="10" class="stroke-line/60" stroke-width="1" />
			<line
				x1="6"
				x2={CHART_W - 6}
				y1={geometry.baselineY}
				y2={geometry.baselineY}
				class="stroke-line/60"
				stroke-width="1"
			/>
			{#if geometry.points.length === 1}
				<line
					x1="6"
					x2={CHART_W - 6}
					y1={geometry.points[0].y}
					y2={geometry.points[0].y}
					stroke={color}
					stroke-width="1.5"
					stroke-dasharray="3 3"
					opacity="0.5"
				/>
				<circle
					cx={geometry.points[0].x}
					cy={geometry.points[0].y}
					r="4"
					fill={color}
					stroke="var(--surface-panel)"
					stroke-width="1.5"
				/>
			{:else}
				<path d={geometry.areaPath} style:fill="color-mix(in srgb, {color} 18%, transparent)" />
				<path
					d={geometry.linePath}
					fill="none"
					stroke={color}
					stroke-width="2"
					stroke-linejoin="round"
					stroke-linecap="round"
				/>
				{#if activePoint && hovered !== null}
					<line
						x1={activePoint.x}
						x2={activePoint.x}
						y1="10"
						y2={geometry.baselineY}
						class="stroke-line-strong"
						stroke-width="1"
						stroke-dasharray="2 2"
					/>
				{/if}
				{#if activePoint}
					<circle
						cx={activePoint.x}
						cy={activePoint.y}
						r="3.5"
						fill={color}
						stroke="var(--surface-panel)"
						stroke-width="1.5"
					/>
				{/if}
			{/if}
		</svg>
		<div class="mt-1 flex justify-between text-caption text-ink-muted tabular-nums">
			<span>{day(geometry.points[0].day)}</span>
			{#if geometry.points.length > 1}
				<span>{day(geometry.points[geometry.points.length - 1].day)}</span>
			{/if}
		</div>
	{:else}
		<p class="py-3 text-small text-ink-muted">{t('holdings.chartNoData')}</p>
	{/if}
</section>

<!-- Positions account by account -->
<section aria-labelledby={positionsTitleId}>
	<h3 id={positionsTitleId} class="mb-2 text-small font-medium text-ink-secondary">
		{t('holdings.positionsTitle', { currency: holding.currency })}
	</h3>

	<ul
		class="divide-y divide-line border-t border-line sm:hidden"
		aria-labelledby={positionsTitleId}
	>
		{#each holding.positions as position (position.owner + position.account)}
			<li class="py-3 text-small">
				<div class="flex items-start justify-between gap-3">
					<div class="min-w-0">
						<p class="truncate font-medium text-ink">{position.account}</p>
						{#if people}
							<p class="truncate text-caption text-ink-muted">{position.owner}</p>
						{/if}
					</div>
					<div class="shrink-0 text-right tabular-nums">
						<p class="font-medium text-ink">
							{money(position.value_native)}
							<span class="text-caption font-normal text-ink-muted"
								>{currencySymbol(holding.currency)}</span
							>
						</p>
						<div class="mt-0.5 text-caption">
							<Change amount={position.gain_native} percent={position.gain_percent} />
						</div>
					</div>
				</div>
				<dl class="mt-2.5 grid grid-cols-2 gap-x-4 gap-y-2 text-small">
					<div>
						<dt class="text-caption text-ink-muted">{t('holdings.colQuantity')}</dt>
						<dd class="mt-0.5 text-ink tabular-nums">
							{exact(position.quantity)}{#if optMult}<span class="ml-1 text-caption text-ink-muted"
									>{optMult}</span
								>{/if}
						</dd>
					</div>
					<div class="text-right">
						<dt class="text-caption text-ink-muted">{t('holdings.colPrice')}</dt>
						<dd class="mt-0.5 text-ink tabular-nums">
							{priced(position)}{#if position.price !== null}{' '}<span
									class="text-caption text-ink-muted">{currencySymbol(holding.currency)}</span
								>{/if}
							{#if priceNote(position)}<span class="block text-caption text-ink-muted"
									>{priceNote(position)}</span
								>{/if}
						</dd>
					</div>
					<div
						class="col-span-2 flex items-start justify-between gap-3 border-t border-line/60 pt-2"
					>
						<div class="min-w-0">
							<dt class="text-caption text-ink-muted">{t('holdings.colCost')}</dt>
							<dd class="mt-0.5 text-ink tabular-nums">
								{#if position.cost_native === null}
									<span class="text-ink-muted">{t('common.notKnown')}</span>
								{:else}
									{money(position.cost_native)}
									<span class="text-caption text-ink-muted">{currencySymbol(holding.currency)}</span
									>
								{/if}
								{#if position.cost_source === 'manual'}
									<span class="block text-caption text-ink-muted">
										{t('holdings.manualCostBadge')}{#if position.cost_date}
											· {day(position.cost_date)}{/if}
									</span>
									{#if position.cost_note}
										<span class="block text-caption text-ink-secondary">{position.cost_note}</span>
									{/if}
								{/if}
							</dd>
						</div>
						{#if oneditcost}
							<button
								type="button"
								onclick={() => oneditcost(holding, position)}
								aria-label={t(
									position.cost_source === 'unknown'
										? 'holdings.setCostBasisAria'
										: 'holdings.editCostBasisAria',
									{ symbol: holding.symbol, account: position.account }
								)}
								class={cn(
									'inline-flex min-h-11 shrink-0 items-center text-caption font-medium',
									position.cost_source === 'unknown'
										? 'text-brand hover:text-brand-hover'
										: 'text-ink-secondary hover:text-brand'
								)}
							>
								{t(
									position.cost_source === 'unknown'
										? 'holdings.setCostBasis'
										: 'holdings.editCostBasis'
								)}
							</button>
						{/if}
					</div>
				</dl>
			</li>
		{/each}
	</ul>

	<div class="hidden overflow-x-auto sm:block">
		<table class="w-full text-small" aria-labelledby={positionsTitleId}>
			<thead class="text-caption text-ink-muted">
				<tr>
					<th scope="col" class="pb-2 text-left font-normal">{t('investments.colAccount')}</th>
					<th scope="col" class="pb-2 pl-2 text-right font-normal">{t('holdings.colQuantity')}</th>
					<th scope="col" class="pb-2 pl-2 text-right font-normal">{t('holdings.colPrice')}</th>
					<th scope="col" class="pb-2 pl-2 text-right font-normal">{t('holdings.colValue')}</th>
					<th scope="col" class="pb-2 pl-2 text-right font-normal">{t('holdings.colCost')}</th>
					<th scope="col" class="pb-2 pl-2 text-right font-normal"
						>{t('investments.sinceBought')}</th
					>
				</tr>
			</thead>
			<tbody>
				{#each holding.positions as position (position.owner + position.account)}
					<tr class="border-t border-line">
						<td class="py-2 align-top whitespace-nowrap">
							{position.account}{#if people}<span class="block text-caption text-ink-muted"
									>{position.owner}</span
								>{/if}
						</td>
						<td class="py-2 pl-2 text-right align-top whitespace-nowrap tabular-nums">
							{exact(position.quantity)}{#if optMult}<span class="block text-caption text-ink-muted"
									>{optMult}</span
								>{/if}
						</td>
						<td class="py-2 pl-2 text-right align-top tabular-nums">
							<div class="whitespace-nowrap">
								{priced(position)}{#if position.price !== null}{' '}<span
										class="text-caption text-ink-muted">{currencySymbol(holding.currency)}</span
									>{/if}
							</div>
							{#if priceNote(position)}<span
									class="block text-caption whitespace-normal text-ink-muted"
									>{priceNote(position)}</span
								>{/if}
						</td>
						<td class="py-2 pl-2 text-right align-top whitespace-nowrap tabular-nums">
							{money(position.value_native)}
							<span class="text-caption text-ink-muted">{currencySymbol(holding.currency)}</span>
						</td>
						<td class="py-2 pl-2 text-right align-top tabular-nums">
							<div class="whitespace-nowrap">
								{#if position.cost_native === null}
									<span class="text-ink-muted">{t('common.notKnown')}</span>
								{:else}
									{money(position.cost_native)}
									<span class="text-caption text-ink-muted">{currencySymbol(holding.currency)}</span
									>
								{/if}
							</div>
							{#if position.cost_source === 'manual'}
								<span class="block whitespace-nowrap text-caption text-ink-muted">
									{t('holdings.manualCostBadge')}{#if position.cost_date}
										· {day(position.cost_date)}{/if}
								</span>
								{#if position.cost_note}
									<span class="block max-w-48 whitespace-normal text-caption text-ink-secondary"
										>{position.cost_note}</span
									>
								{/if}
							{/if}
							{#if oneditcost}
								<button
									type="button"
									onclick={() => oneditcost(holding, position)}
									aria-label={t(
										position.cost_source === 'unknown'
											? 'holdings.setCostBasisAria'
											: 'holdings.editCostBasisAria',
										{ symbol: holding.symbol, account: position.account }
									)}
									class={cn(
										'mt-0.5 inline-flex min-h-11 items-center text-caption font-medium sm:min-h-0',
										position.cost_source === 'unknown'
											? 'text-brand hover:text-brand-hover'
											: 'text-ink-secondary hover:text-brand'
									)}
								>
									{t(
										position.cost_source === 'unknown'
											? 'holdings.setCostBasis'
											: 'holdings.editCostBasis'
									)}
								</button>
							{/if}
						</td>
						<td class="py-2 pl-2 text-right align-top whitespace-nowrap">
							<Change amount={position.gain_native} percent={position.gain_percent} />
						</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
</section>

<HoldingReturns {holding} {currency} {people} />

<!-- Latest committed transactions -->
{#if detail}
	<section class="mt-5 border-t border-line pt-4">
		<div class="mb-2 flex flex-wrap items-baseline justify-between gap-2">
			<h3 class="text-small font-medium text-ink-secondary">{t('holdings.transactionsTitle')}</h3>
			{#if detail.total_transactions > 0}
				<a
					href={transactionsHref}
					class="-my-2 inline-flex min-h-11 items-center text-caption font-medium text-brand hover:text-brand-hover sm:my-0 sm:min-h-0"
				>
					{detail.total_transactions > detail.transactions.length
						? t('holdings.transactionsAllCount', { count: detail.total_transactions })
						: t('holdings.transactionsAll')}
				</a>
			{/if}
		</div>
		{#if !detail.transactions.length}
			<p class="text-small text-ink-muted">{t('holdings.transactionsEmpty')}</p>
		{:else}
			<ul class="divide-y divide-line">
				{#each detail.transactions as row (row.id)}
					<li class="flex items-start justify-between gap-3 py-2 text-small">
						<div class="min-w-0">
							<p class="truncate text-ink">{row.counterparty || row.description}</p>
							<p class="truncate text-caption text-ink-muted">
								{day(row.date)} · {row.category ?? kindName(row.kind)} · {row.account}{#if people},
									{row.owner}{/if}
							</p>
						</div>
						<div class="flex shrink-0 items-center gap-1.5 text-right">
							<span class={cn('whitespace-nowrap', amountTone(row))}>
								<Amount value={row.amount} currency={row.currency} />
							</span>
							{#if row.original}
								<a
									href={row.original}
									data-sveltekit-reload
									class="-my-2 -mr-3.5 inline-flex min-h-11 min-w-11 items-center justify-center text-ink-muted hover:text-brand sm:my-0 sm:mr-0 sm:min-h-0 sm:min-w-0"
									title={t('transactions.statementFileTitle')}
									aria-label={t('transactions.statementFileAria', { account: row.account })}
								>
									<FileText class="size-3.5" aria-hidden="true" />
								</a>
							{/if}
						</div>
					</li>
				{/each}
			</ul>
		{/if}
	</section>
{/if}

{#if token && holding.asset !== 'Bills' && holding.asset !== 'Options'}
	{#key holding.symbol}
		<LogoControl symbol={holding.symbol} has={hasLogo} {token} onchange={onlogo} />
	{/key}
{/if}
