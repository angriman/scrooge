<!--
@component
Broker margin debt & interest paid card on Investments → Holdings: unified hero balance (current
debt + quiet LTV/leverage line) paired with Interest paid and Effective APR, open-canvas daily-debt
+ monthly-interest chart with floating hover readout, aligned broker rows, and a footer link to
debit interest transactions. Omitted completely when `report.active` is false.
-->
<script lang="ts">
	import { resolve } from '$app/paths';
	import { placeHoverReadout } from '#lib/charts/netWorth.js';
	import { day, month as formatMonth } from '#lib/format/date.js';
	import { approximate, currencySymbol, money } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { DebtReport } from '#lib/types.js';
	import { resolveScrubIndex } from '#lib/charts/scrub.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import { cn } from '#lib/ui/cn.js';
	import {
		DEBT_COLOR,
		DEBT_FILL,
		debtAccountSubtitle,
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
	const unit = $derived(currencySymbol(currency));

	const totalInterestHref = $derived(
		`${resolve('/transactions')}?${interestTransactions(report, owner)}`
	);
	const accountInterestHref = (row: DebtReport['accounts'][number]) =>
		`${resolve('/transactions')}?${interestTransactions(report, owner, {
			owner: row.owner,
			account: row.account
		})}`;

	const hasInterestPaid = $derived(approximate(report.interest_paid) > 0);

	let width = $state(640);
	let readoutWidth = $state(176);
	let readoutHeight = $state(78);
	const HEIGHT = 176;
	const chart = $derived(debtChartGeometry(report.daily, report.months, width, HEIGHT));

	let activeIndex = $state<number | null>(null);
	$effect.pre(() => {
		void report;
		activeIndex = null;
	});

	const activePoint = $derived(
		activeIndex !== null && activeIndex < chart.points.length ? chart.points[activeIndex] : null
	);
	const activeMonthInterest = $derived(
		activePoint ? monthInterestForDay(report.months, activePoint.day) : '0.00'
	);

	const shownDebt = $derived(activePoint ? activePoint.debt : report.current_debt);
	const shownDebtValue = $derived(approximate(shownDebt));
	const hasShownDebt = $derived(shownDebtValue > 0);

	const whenText = $derived(
		activePoint
			? t('overview.onDay', { date: day(activePoint.day) })
			: report.last
				? t('overview.asOf', { date: day(report.last) })
				: undefined
	);

	const ratioLine = $derived.by(() => {
		const parts: string[] = [];
		if (report.ltv !== null) {
			parts.push(t('debt.ratioLtv', { value: formatLtv(report.ltv) }));
		}
		if (report.leverage !== null) {
			parts.push(t('debt.ratioLeverage', { value: formatLeverage(report.leverage) }));
		}
		return parts.join(' · ');
	});

	const readoutPlacement = $derived.by(() => {
		if (!activePoint) return null;
		const anchorY = chart.hasDebt ? activePoint.y : chart.plotTop + chart.plotHeight / 2;
		return placeHoverReadout({
			anchorX: activePoint.x,
			anchorY,
			width: readoutWidth,
			height: readoutHeight,
			plotLeft: chart.plotLeft,
			plotRight: chart.plotRight,
			plotTop: chart.plotTop,
			plotBottom: chart.plotBottom,
			containerLeft: 4
		});
	});

	const liveAnnouncement = $derived.by(() => {
		if (!activePoint) return '';
		const debtPlaces = shownDebtValue < 10 && hasShownDebt ? 2 : 0;
		const parts = [
			day(activePoint.day),
			`${t('debt.readoutDebt')} ${money(activePoint.debt, debtPlaces)} ${unit}`
		];
		if (chart.hasInterest) {
			parts.push(
				`${t('debt.readoutMonthInterest', { month: formatMonth(activePoint.day) })} ${money(activeMonthInterest, 2)} ${unit}`
			);
		}
		return parts.join(', ');
	});

	function handlePointer(event: PointerEvent) {
		const target = event.currentTarget as SVGSVGElement;
		const rect = target.getBoundingClientRect();
		if (rect.width <= 0) return;
		const x = ((event.clientX - rect.left) / rect.width) * width;
		activeIndex = nearestDayIndex(chart.points, x);
	}

	function handleKeyDown(event: KeyboardEvent) {
		if (!chart.points.length) return;
		const next = resolveScrubIndex(event.key, activeIndex, chart.points.length);
		if (next === undefined) return;
		event.preventDefault();
		activeIndex = next;
	}

	const COLUMNS = 'sm:grid-cols-[minmax(0,1fr)_7.5rem_7.5rem_5.5rem]';
</script>

{#if report.active}
	<Panel
		class="mt-6"
		id="margin-debt"
		title={t('debt.title')}
		info={t(report.apr_trailing ? 'debt.footnoteTrailing' : 'debt.footnote')}
	>
		{#snippet actions()}
			{#if whenText}
				<span class="text-small text-ink-muted tabular-nums">{whenText}</span>
			{/if}
		{/snippet}

		<!-- Unified hero balance + 2 quiet secondary stats (clean 2-col row on mobile) -->
		<div
			class="flex flex-col gap-3 border-b border-line pb-4 sm:flex-row sm:items-end sm:justify-between sm:gap-6"
		>
			<div class="min-w-0">
				<p
					class={cn(
						'text-figure font-medium tracking-tight tabular-nums',
						hasShownDebt ? 'text-loss' : 'text-ink'
					)}
				>
					<Amount
						value={shownDebt}
						{currency}
						places={shownDebtValue < 10 && hasShownDebt ? 2 : 0}
					/>
				</p>
				{#if ratioLine}
					<p class="mt-0.5 text-small text-ink-secondary tabular-nums">{ratioLine}</p>
				{/if}
			</div>

			<dl
				class="grid grid-cols-2 gap-x-6 gap-y-1.5 border-t border-line pt-3 tabular-nums sm:flex sm:flex-wrap sm:items-start sm:border-t-0 sm:pt-0 sm:text-right"
			>
				<div class="min-w-0">
					<dt class="text-caption leading-4 text-ink-muted">{t('debt.interestPaid')}</dt>
					<dd
						class="mt-1 flex items-baseline gap-1.5 text-title font-medium leading-snug text-ink sm:justify-end"
					>
						{#if hasInterestPaid}
							<a
								href={totalInterestHref}
								class="-my-2 inline-flex min-h-11 items-center transition-colors hover:text-brand hover:underline sm:my-0 sm:inline-flex sm:min-h-0"
							>
								<Amount value={report.interest_paid} {currency} places={2} />
							</a>
						{:else}
							<Amount
								value={report.interest_paid}
								{currency}
								places={2}
								class="text-ink-secondary"
							/>
						{/if}
					</dd>
				</div>

				<div class="min-w-0">
					<dt class="text-caption leading-4 text-ink-muted">{t('debt.effectiveApr')}</dt>
					<dd
						class="mt-1 flex flex-wrap items-baseline gap-1.5 text-title font-medium leading-snug text-ink sm:justify-end"
					>
						<span class={cn(report.apr === null && 'text-ink-secondary')}>
							{formatApr(report.apr)}
						</span>
						{#if report.apr_trailing && report.apr !== null}
							<span
								class="rounded-mark bg-sunken px-1.5 py-0.5 text-caption font-normal leading-none text-ink-muted"
							>
								{t('debt.trailing12mBadge')}
							</span>
						{/if}
					</dd>
				</div>
			</dl>
		</div>

		<!-- Open-canvas daily debt + monthly interest chart with floating hover tooltip -->
		{#if chart.points.length > 0 && (chart.hasDebt || chart.hasInterest)}
			<div class="mt-4">
				<div class="relative" bind:clientWidth={width}>
					<svg
						viewBox="0 0 {Math.max(240, width)} {HEIGHT}"
						class="block h-[176px] w-full touch-pan-y select-none rounded-control focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
						role="slider"
						tabindex="0"
						aria-label={t('debt.chartAria')}
						aria-valuemin={0}
						aria-valuemax={Math.max(0, chart.points.length - 1)}
						aria-valuenow={activeIndex ?? Math.max(0, chart.points.length - 1)}
						aria-valuetext={liveAnnouncement || undefined}
						onpointerdown={handlePointer}
						onpointermove={handlePointer}
						onpointerleave={() => (activeIndex = null)}
						onkeydown={handleKeyDown}
						onblur={() => (activeIndex = null)}
					>
						<!-- Solid hairline gridlines matching PerformanceHero & NetWorthChart -->
						<line
							x1={chart.plotLeft}
							x2={chart.plotRight}
							y1={chart.plotTop}
							y2={chart.plotTop}
							class="stroke-chart-grid"
						/>
						<line
							x1={chart.plotLeft}
							x2={chart.plotRight}
							y1={chart.plotTop + chart.plotHeight / 2}
							y2={chart.plotTop + chart.plotHeight / 2}
							class="stroke-chart-grid"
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
								{`${formatAxisTick(chart.interestMax, chart.interestMax)} ${unit}`}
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
								opacity={activePoint && activePoint.day.startsWith(bar.month) ? 0.72 : 0.28}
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

						<!-- Hover / keyboard scrub crosshair & marker (hidden at rest) -->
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

					<!-- Floating hover readout pill (replaces persistent text bar) -->
					{#if activePoint && readoutPlacement}
						<div
							bind:offsetWidth={readoutWidth}
							bind:offsetHeight={readoutHeight}
							data-chart-readout
							class="pointer-events-none absolute z-20 min-w-44 max-w-60 rounded-panel border border-line bg-raised/95 px-2.5 py-2 text-caption text-ink shadow-float tabular-nums"
							style:left="{readoutPlacement.left}px"
							style:top="{readoutPlacement.top}px"
						>
							<p class="border-b border-line pb-1 font-medium text-ink">{day(activePoint.day)}</p>
							<ul class="mt-1 grid gap-0.5">
								{#if chart.hasDebt}
									<li class="flex items-center justify-between gap-3">
										<span class="flex items-center gap-1.5 text-ink-secondary">
											<span
												class="h-0.5 w-2.5 shrink-0 rounded-full"
												style:background={DEBT_COLOR}
												aria-hidden="true"
											></span>
											{t('debt.readoutDebt')}
										</span>
										<Amount
											value={activePoint.debt}
											{currency}
											places={approximate(activePoint.debt) < 10 &&
											approximate(activePoint.debt) > 0
												? 2
												: 0}
											class="font-medium text-ink"
										/>
									</li>
								{/if}
								{#if chart.hasInterest}
									<li class="flex items-center justify-between gap-3">
										<span class="flex items-center gap-1.5 text-ink-secondary">
											<span
												class="size-2 shrink-0 rounded-[2px]"
												style:background={INTEREST_COLOR}
												aria-hidden="true"
											></span>
											{t('debt.readoutMonthInterest', { month: formatMonth(activePoint.day) })}
										</span>
										<Amount value={activeMonthInterest} {currency} places={2} class="text-ink" />
									</li>
								{/if}
							</ul>
						</div>
					{/if}
				</div>

				<p class="sr-only" aria-live="polite">{liveAnnouncement}</p>

				<ul
					class="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 border-t border-line pt-2.5 text-caption text-ink-secondary"
				>
					{#if chart.hasDebt}
						<li class="flex items-center gap-1.5">
							<span class="h-0.5 w-3 rounded-full" style:background={DEBT_COLOR} aria-hidden="true"
							></span>
							{t('debt.legendDebt')}
						</li>
					{/if}
					{#if chart.hasInterest}
						<li class="flex items-center gap-1.5">
							<span
								class="size-2 rounded-[2px]"
								style:background={INTEREST_COLOR}
								aria-hidden="true"
							></span>
							{t('debt.legendInterest')}
						</li>
					{/if}
				</ul>
			</div>
		{/if}

		<!-- Per-broker breakdown rows matching AccountsBreakdown 2-line pattern -->
		{#if report.accounts.length > 0}
			<div class="mt-4">
				<div
					class={cn('hidden gap-x-4 px-1 pb-2 text-caption text-ink-muted sm:grid', COLUMNS)}
					aria-hidden="true"
				>
					<span>{t('debt.colAccount')}</span>
					<span class="text-right">{t('debt.colDebt')}</span>
					<span class="text-right">{t('debt.colInterest')}</span>
					<span class="text-right">{t('debt.colApr')}</span>
				</div>
				<ul>
					{#each report.accounts as row (`${row.owner}|${row.account}|${row.currency}`)}
						{@const diffCcy = row.currency !== currency}
						{@const rowHasDebt = approximate(row.current_debt_native) > 0}
						{@const rowHasInterest = approximate(row.interest_native) > 0}
						{@const subtitle = debtAccountSubtitle(row, people)}
						<li
							class={cn(
								'grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 border-t border-line px-1 py-2.5 text-small tabular-nums',
								COLUMNS
							)}
						>
							<div class="min-w-0">
								<span class="block truncate font-medium text-ink">{row.account}</span>
								{#if subtitle || rowHasInterest || row.apr !== null}
									<span class="block truncate text-caption text-ink-muted">
										<span class="hidden sm:inline">{subtitle}</span>
										<span class="sm:hidden">
											{subtitle}{#if subtitle && (rowHasInterest || row.apr !== null)}{' · '}{/if}{#if rowHasInterest}<Amount
													value={row.interest}
													{currency}
													places={2}
												/>{/if}{#if rowHasInterest && row.apr !== null}{' · '}{/if}{#if row.apr !== null}{formatApr(
													row.apr
												)}{/if}
										</span>
									</span>
								{/if}
							</div>

							<div class="text-right">
								<span class="sr-only">{t('debt.colDebt')}:{' '}</span>
								{#if rowHasDebt}
									<Amount
										value={row.current_debt}
										{currency}
										places={approximate(row.current_debt) < 10 ? 2 : 0}
										class="font-medium text-loss"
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
							</div>

							<div class="hidden text-right sm:block">
								<span class="sr-only">{t('debt.colInterest')}:{' '}</span>
								{#if rowHasInterest}
									<a
										href={accountInterestHref(row)}
										class="text-brand hover:text-brand-hover hover:underline"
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
							</div>

							<div class="hidden text-right text-ink-secondary sm:block">
								<span class="sr-only">{t('debt.colApr')}:{' '}</span>{formatApr(row.apr)}
							</div>
						</li>
					{/each}
				</ul>
			</div>
		{/if}

		{#if hasInterestPaid}
			<footer class="mt-3 flex items-center justify-end border-t border-line pt-3 text-small">
				<a
					href={totalInterestHref}
					class="-my-2 inline-flex min-h-11 items-center gap-1 font-medium text-brand hover:text-brand-hover sm:my-0 sm:min-h-0"
				>
					{t('debt.seeInterestTransactions')}<span aria-hidden="true">→</span>
				</a>
			</footer>
		{/if}
	</Panel>
{/if}
