<!--
@component
Broker margin debt & interest paid card on Investments → Holdings: headline snapshot (current
debt, LTV, Leverage, clickable gross interest paid, effective APR with trailing 12M guard),
interactive daily-debt + monthly-interest SVG chart, and per-broker & currency breakdown table.
Omitted completely when `report.active` is false.
-->
<script lang="ts">
	import { resolve } from '$app/paths';
	import { day, month as formatMonth } from '#lib/format/date.js';
	import { approximate } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { DebtReport } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		DEBT_COLOR,
		DEBT_FILL,
		debtChartGeometry,
		formatApr,
		formatAxisTick,
		formatLeverage,
		formatLtv,
		INTEREST_COLOR,
		interestTransactions,
		monthInterestForDay,
		nearestDayIndex
	} from './debt.js';

	interface Props {
		report: DebtReport;
		/** Active page owner filter (null = household). */
		owner: string | null;
		/** Whether multiple owners are shown together (adds owner label per account row). */
		people: boolean;
	}

	let { report, owner, people }: Props = $props();

	const currency = $derived(report.currency);
	const note = $derived(
		report.last ? t('debt.note', { currency, date: day(report.last) }) : undefined
	);

	const totalInterestHref = $derived(
		`${resolve('/transactions')}?${interestTransactions(report, owner)}`
	);
	const accountInterestHref = (row: DebtReport['accounts'][number]) =>
		`${resolve('/transactions')}?${interestTransactions(report, owner, {
			owner: row.owner,
			account: row.account
		})}`;

	const hasDebtNow = $derived(approximate(report.current_debt) > 0);
	const hasInterestPaid = $derived(approximate(report.interest_paid) > 0);

	let width = $state(640);
	const HEIGHT = 196;
	const chart = $derived(debtChartGeometry(report.daily, report.months, width, HEIGHT));

	let activeIndex = $state<number | null>(null);
	const shownIndex = $derived(
		activeIndex !== null && activeIndex < chart.points.length
			? activeIndex
			: chart.points.length > 0
				? chart.points.length - 1
				: null
	);
	const activePoint = $derived(shownIndex !== null ? chart.points[shownIndex] : null);
	const activeMonthInterest = $derived(
		activePoint ? monthInterestForDay(report.months, activePoint.day) : '0.00'
	);

	function handlePointerMove(event: PointerEvent) {
		const target = event.currentTarget as SVGSVGElement;
		const rect = target.getBoundingClientRect();
		if (rect.width <= 0) return;
		const x = ((event.clientX - rect.left) / rect.width) * width;
		activeIndex = nearestDayIndex(chart.points, x);
	}

	function handleKeyDown(event: KeyboardEvent) {
		if (!chart.points.length) return;
		const current = shownIndex ?? chart.points.length - 1;
		if (event.key === 'ArrowLeft') {
			event.preventDefault();
			activeIndex = Math.max(0, current - 1);
		} else if (event.key === 'ArrowRight') {
			event.preventDefault();
			activeIndex = Math.min(chart.points.length - 1, current + 1);
		} else if (event.key === 'Escape') {
			activeIndex = null;
		}
	}
</script>

{#if report.active}
	<Panel
		class="mt-6"
		id="margin-debt"
		title={t('debt.title')}
		{note}
		info={t(report.apr_trailing ? 'debt.footnoteTrailing' : 'debt.footnote')}
	>
		<!-- Headline KPIs -->
		<dl
			class="grid grid-cols-2 gap-x-6 gap-y-3 border-b border-line pb-4 sm:grid-cols-3 lg:grid-cols-5"
		>
			<div>
				<dt class="text-caption text-ink-muted">{t('debt.currentDebt')}</dt>
				<dd class={cn('mt-0.5 text-title font-medium', hasDebtNow ? 'text-loss' : 'text-ink')}>
					<Amount
						value={report.current_debt}
						{currency}
						places={approximate(report.current_debt) < 10 && hasDebtNow ? 2 : 0}
					/>
				</dd>
			</div>

			<div>
				<dt class="text-caption text-ink-muted" title={t('debt.ltvTitle')}>{t('debt.ltv')}</dt>
				<dd class="mt-0.5 text-title font-medium text-ink tabular-nums">
					{formatLtv(report.ltv)}
				</dd>
			</div>

			<div>
				<dt class="text-caption text-ink-muted" title={t('debt.leverageTitle')}>
					{t('debt.leverage')}
				</dt>
				<dd class="mt-0.5 text-title font-medium text-ink tabular-nums">
					{formatLeverage(report.leverage)}
				</dd>
			</div>

			<div>
				<dt class="text-caption text-ink-muted">{t('debt.interestPaid')}</dt>
				<dd class="mt-0.5 text-title font-medium text-ink">
					{#if hasInterestPaid}
						<a href={totalInterestHref} class="text-brand hover:text-brand-hover hover:underline">
							<Amount value={report.interest_paid} {currency} places={2} />
						</a>
					{:else}
						<Amount value={report.interest_paid} {currency} places={2} class="text-ink-secondary" />
					{/if}
				</dd>
			</div>

			<div>
				<dt class="text-caption text-ink-muted">{t('debt.effectiveApr')}</dt>
				<dd
					class="mt-0.5 flex flex-wrap items-baseline gap-1.5 text-title font-medium text-ink tabular-nums"
				>
					<span>{formatApr(report.apr)}</span>
					{#if report.apr_trailing && report.apr !== null}
						<span
							class="rounded-mark bg-sunken px-1.5 py-0.5 text-caption font-normal text-ink-muted"
							title={t('debt.trailing12mTitle')}
						>
							{t('debt.trailing12mBadge')}
						</span>
					{/if}
				</dd>
			</div>
		</dl>

		<!-- Daily debt + monthly gross interest chart -->
		{#if chart.points.length > 0 && (chart.hasDebt || chart.hasInterest)}
			<div class="mt-4" bind:clientWidth={width}>
				<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
				<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
				<svg
					viewBox="0 0 {Math.max(240, width)} {HEIGHT}"
					class="block h-[196px] w-full touch-pan-y select-none rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
					role="img"
					aria-label={t('debt.chartAria')}
					tabindex="0"
					onpointermove={handlePointerMove}
					onpointerleave={() => (activeIndex = null)}
					onkeydown={handleKeyDown}
				>
					<!-- Horizontal gridlines -->
					<line
						x1={chart.plotLeft}
						x2={chart.plotRight}
						y1={chart.plotTop}
						y2={chart.plotTop}
						class="stroke-chart-grid"
						stroke-dasharray="2 3"
					/>
					<line
						x1={chart.plotLeft}
						x2={chart.plotRight}
						y1={chart.plotTop + chart.plotHeight / 2}
						y2={chart.plotTop + chart.plotHeight / 2}
						class="stroke-chart-grid"
						stroke-dasharray="2 3"
					/>
					<line
						x1={chart.plotLeft}
						x2={chart.plotRight}
						y1={chart.plotBottom}
						y2={chart.plotBottom}
						class="stroke-line-strong"
					/>

					<!-- Left Y-axis ticks (debt balance) -->
					{#if chart.hasDebt}
						<text
							x={chart.plotLeft - 6}
							y={chart.plotTop + 4}
							text-anchor="end"
							class="fill-chart-axis text-caption"
						>
							{formatAxisTick(chart.debtMax, chart.debtMax)}
						</text>
						<text
							x={chart.plotLeft - 6}
							y={chart.plotTop + chart.plotHeight / 2 + 4}
							text-anchor="end"
							class="fill-chart-axis text-caption"
						>
							{formatAxisTick(chart.debtMax / 2, chart.debtMax)}
						</text>
					{/if}
					<text
						x={chart.plotLeft - 6}
						y={chart.plotBottom}
						text-anchor="end"
						class="fill-chart-axis text-caption"
					>
						0
					</text>

					<!-- Right Y-axis ticks (monthly gross interest) -->
					{#if chart.hasInterest}
						<text
							x={chart.plotRight + 6}
							y={chart.plotTop + 4}
							text-anchor="start"
							class="fill-chart-axis text-caption"
						>
							{formatAxisTick(chart.interestMax, chart.interestMax)}
						</text>
						<text
							x={chart.plotRight + 6}
							y={chart.plotBottom}
							text-anchor="start"
							class="fill-chart-axis text-caption"
						>
							0
						</text>
					{/if}

					<!-- Monthly gross interest bars -->
					{#each chart.bars as bar (bar.month)}
						<rect
							x={bar.x}
							y={bar.y}
							width={bar.width}
							height={bar.height}
							rx="2"
							fill={INTEREST_COLOR}
							opacity={activePoint && activePoint.day.startsWith(bar.month) ? 0.72 : 0.35}
						/>
					{/each}

					<!-- Daily debt area & line -->
					{#if chart.areaPath}
						<path d={chart.areaPath} fill={DEBT_FILL} />
					{/if}
					{#if chart.linePath}
						<path
							d={chart.linePath}
							fill="none"
							stroke={DEBT_COLOR}
							stroke-width="2"
							stroke-linejoin="round"
							stroke-linecap="round"
						/>
					{/if}

					<!-- Hover crosshair & marker -->
					{#if activePoint}
						<line
							x1={activePoint.x}
							x2={activePoint.x}
							y1={chart.plotTop}
							y2={chart.plotBottom}
							class="stroke-line-strong"
							stroke-dasharray="2 2"
						/>
						{#if chart.hasDebt}
							<circle
								cx={activePoint.x}
								cy={activePoint.y}
								r="3.5"
								fill={DEBT_COLOR}
								class="stroke-panel"
								stroke-width="1.5"
							/>
						{/if}
					{/if}

					<!-- X-axis date ticks -->
					{#each chart.xTicks as tick (tick.x)}
						<text
							x={tick.x}
							y={HEIGHT - 6}
							text-anchor={tick.anchor}
							class="fill-chart-axis text-caption"
						>
							{tick.label}
						</text>
					{/each}
				</svg>

				{#if activePoint}
					<p
						class="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-small text-ink-secondary"
						aria-live="polite"
					>
						<span class="font-medium text-ink">{day(activePoint.day)}</span>
						<span>
							{t('debt.readoutDebt')}
							<Amount
								value={activePoint.debt}
								{currency}
								places={approximate(activePoint.debt) < 10 && approximate(activePoint.debt) > 0
									? 2
									: 0}
								class="text-ink"
							/>
						</span>
						{#if chart.hasInterest}
							<span>
								{t('debt.readoutMonthInterest', { month: formatMonth(activePoint.day) })}
								<Amount value={activeMonthInterest} {currency} places={2} class="text-ink" />
							</span>
						{/if}
					</p>
				{/if}

				<ul class="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-caption text-ink-secondary">
					{#if chart.hasDebt}
						<li class="flex items-center gap-1.5">
							<span class="h-0.5 w-3 rounded-full" style:background={DEBT_COLOR}></span>
							{t('debt.legendDebt')}
						</li>
					{/if}
					{#if chart.hasInterest}
						<li class="flex items-center gap-1.5">
							<span class="size-2 rounded-[2px]" style:background={INTEREST_COLOR}></span>
							{t('debt.legendInterest')}
						</li>
					{/if}
				</ul>
			</div>
		{/if}

		<!-- Per-broker & currency breakdown table -->
		{#if report.accounts.length > 0}
			<div class="mt-5 overflow-x-auto">
				<table class="w-full text-small tabular-nums">
					<thead class="text-caption text-ink-muted">
						<tr>
							<th scope="col" class="pb-2 text-left font-normal">{t('debt.colAccount')}</th>
							<th scope="col" class="pb-2 text-right font-normal">{t('debt.colDebt')}</th>
							<th scope="col" class="pb-2 text-right font-normal">{t('debt.colInterest')}</th>
							<th scope="col" class="pb-2 pl-3 text-right font-normal">{t('debt.colApr')}</th>
						</tr>
					</thead>
					<tbody>
						{#each report.accounts as row (`${row.owner}|${row.account}|${row.currency}`)}
							{@const diffCcy = row.currency !== currency}
							{@const rowHasDebt = approximate(row.current_debt_native) > 0}
							{@const rowHasInterest = approximate(row.interest_native) > 0}
							<tr class="border-t border-line">
								<th scope="row" class="py-2.5 text-left font-normal">
									<span class="flex flex-wrap items-center gap-1.5">
										<span class="font-medium text-ink">{row.account}</span>
										<span
											class="rounded-mark bg-sunken px-1.5 py-0.25 text-caption text-ink-secondary"
										>
											{row.currency}
										</span>
										{#if people}
											<span class="text-caption text-ink-muted">{row.owner}</span>
										{/if}
									</span>
								</th>

								<td class="py-2.5 text-right">
									{#if rowHasDebt}
										<Amount
											value={row.current_debt}
											{currency}
											places={approximate(row.current_debt) < 10 ? 2 : 0}
											class="text-loss"
										/>
										{#if diffCcy}
											<span class="block text-caption text-ink-muted">
												<Amount
													value={row.current_debt_native}
													currency={row.currency}
													places={approximate(row.current_debt_native) < 10 ? 2 : 0}
												/>
											</span>
										{/if}
									{:else}
										<span class="text-ink-muted">–</span>
									{/if}
								</td>

								<td class="py-2.5 text-right">
									{#if rowHasInterest}
										<a
											href={accountInterestHref(row)}
											class="-my-2 inline-flex min-h-11 items-center text-brand hover:text-brand-hover hover:underline sm:my-0 sm:inline sm:min-h-0"
										>
											<Amount value={row.interest} {currency} places={2} />
										</a>
										{#if diffCcy}
											<span class="block text-caption text-ink-muted">
												<Amount value={row.interest_native} currency={row.currency} places={2} />
											</span>
										{/if}
									{:else}
										<span class="text-ink-muted">–</span>
									{/if}
								</td>

								<td class="py-2.5 pl-3 text-right text-ink-secondary">
									{formatApr(row.apr)}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</Panel>
{/if}
