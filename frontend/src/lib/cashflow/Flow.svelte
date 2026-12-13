<!--
@component
The range as one flow: where the money came from on the left, all of it together in the
middle, and where it went on the right, the categories and what was saved, each as thick as
its amount. When more went out than came in, the difference comes from savings; net-negative
spending categories fold into Others on the right (falling back to Refunded spending on the left
only when they exceed Others), what was paid back comes in on the left, and income groups that
lost money go out on the right, so both sides of the middle always carry the same total. Hovering,
tapping, or focusing a node or band highlights its path and shows its exact amount and share;
clicking or activating one that stands for a single category opens its details in the side panel
(on a phone, the first tap shows the figures and a second opens it), while one that merges several
stays highlighted. The header button downloads the diagram as a 2× PNG matching the active
theme.
-->
<script lang="ts">
	import Download from '@lucide/svelte/icons/download';
	import { Chart, Svg } from 'layerchart';
	import { Sankey } from 'layerchart/graph';
	import { downloadBlob } from '#lib/format/csv.js';
	import { currencySymbol, money, percent, short } from '#lib/format/number.js';
	import { t } from '#lib/i18n/index.svelte.js';
	import type { DetailSide } from '#lib/transactions/detail.js';
	import type { CashFlowReport } from '#lib/types.js';
	import Amount from '#lib/ui/Amount.svelte';
	import Panel from '#lib/ui/Panel.svelte';
	import {
		buildFlowDetails,
		buildFlowGraph,
		fitFlowNodeLabel,
		FLOW_IN,
		flowIncludesLine,
		flowLabelPlacement,
		flowLinkFocusId,
		flowNodeHitBoxes,
		flowNodeTarget,
		flowScrollCueState,
		placeFlowTooltip,
		resolveFlowHighlight,
		type FlowNodeDetail,
		type FlowNodeTarget,
		type FlowScrollState
	} from './flow.js';
	import { flowPngFilename, renderSvgToPngBlob } from './flowExport.js';

	interface Props {
		report: CashFlowReport;
		/** The colour of each category, as the bars have it. */
		colors: Map<string, string>;
		/** Range identifier used for the downloaded PNG filename (e.g. `ytd`, `2025`). */
		rangeSlug?: string;
		/** Category currently open in the side panel, if any, for `aria-expanded` state. */
		selected?: { category: string; side: DetailSide | null } | null;
		/** Called when a single-category node or band is activated to open the side panel. */
		onselect?: (
			category: string,
			side: DetailSide,
			trigger: HTMLElement | SVGElement | null
		) => void;
		class?: string;
	}

	type LayoutNode = {
		id: string;
		x0?: number;
		x1?: number;
		y0?: number;
		y1?: number;
		depth?: number;
	};

	const CHART_HEIGHT = 340;
	// Room at the top for the hub's label, which sits above the hub, off the bands.
	const PADDING = { left: 140, right: 148, top: 22, bottom: 6 };
	const PLOT_HEIGHT = CHART_HEIGHT - PADDING.top - PADDING.bottom;

	let { report, colors, rangeSlug, selected = null, onselect, class: className }: Props = $props();

	const graph = $derived(buildFlowGraph(report, colors));
	const details = $derived(buildFlowDetails(report));
	const fill = (id: string) =>
		graph.nodes.find((node) => node.id === id)?.fill ?? 'var(--data-other)';

	const nodeRefs = new Map<string, SVGGElement>();
	function registerNode(el: SVGGElement, id: string) {
		nodeRefs.set(id, el);
		return {
			update(nextId: string) {
				if (nextId !== id) {
					if (nodeRefs.get(id) === el) nodeRefs.delete(id);
					id = nextId;
					nodeRefs.set(id, el);
				}
			},
			destroy() {
				if (nodeRefs.get(id) === el) nodeRefs.delete(id);
			}
		};
	}

	let scrollRef = $state<HTMLDivElement | undefined>(undefined);
	let scrollCue = $state<FlowScrollState>({ canScrollLeft: false, canScrollRight: false });
	let svgRef = $state<SVGSVGElement | undefined>(undefined);
	let sankeyLayout = $state<{ nodes: LayoutNode[] } | null>(null);
	let hoveredId = $state<string | null>(null);
	let pinnedId = $state<string | null>(null);
	let focusedId = $state<string | null>(null);
	let focusVisible = $state(false);
	let exporting = $state(false);
	let containerWidth = $state(640);
	let tooltipWidth = $state(168);
	let tooltipHeight = $state(72);
	// How the last node or band was reached: a touch first shows the figures, then opens.
	let pointer = $state<'mouse' | 'touch' | 'keyboard'>('mouse');

	function updateScrollCue() {
		const node = scrollRef;
		if (!node) {
			scrollCue = { canScrollLeft: false, canScrollRight: false };
			return;
		}
		scrollCue = flowScrollCueState(node.scrollLeft, node.clientWidth, node.scrollWidth);
	}

	$effect(() => {
		const node = scrollRef;
		void graph;
		void containerWidth;
		if (!node) return;
		updateScrollCue();
		if (typeof ResizeObserver === 'undefined') return;
		const observer = new ResizeObserver(() => updateScrollCue());
		observer.observe(node);
		return () => observer.disconnect();
	});

	$effect.pre(() => {
		void report;
		void colors;
		hoveredId = null;
		pinnedId = null;
		focusedId = null;
		focusVisible = false;
		sankeyLayout = null;
	});

	const activeId = $derived(hoveredId ?? pinnedId ?? focusedId);
	const highlight = $derived(resolveFlowHighlight(activeId, graph));
	const activeDetail = $derived(
		highlight.activeId !== null ? (details.get(highlight.activeId) ?? null) : null
	);
	const activeColor = $derived(
		highlight.activeId !== null ? fill(highlight.activeId) : 'var(--data-other)'
	);
	const activeLayoutNode = $derived(
		highlight.activeId !== null && sankeyLayout
			? (sankeyLayout.nodes.find((node) => node.id === highlight.activeId) ?? null)
			: null
	);
	const tooltipPosition = $derived.by(() => {
		if (!activeLayoutNode) return null;
		const side =
			activeLayoutNode.id === FLOW_IN ? 'hub' : activeLayoutNode.depth === 0 ? 'left' : 'right';
		return placeFlowTooltip(
			{
				x0: PADDING.left + (activeLayoutNode.x0 ?? 0),
				x1: PADDING.left + (activeLayoutNode.x1 ?? 0),
				midY: PADDING.top + ((activeLayoutNode.y0 ?? 0) + (activeLayoutNode.y1 ?? 0)) / 2,
				side
			},
			{
				containerWidth,
				containerHeight: CHART_HEIGHT,
				tooltipWidth,
				tooltipHeight
			}
		);
	});

	function detailLines(detail: FlowNodeDetail): string[] {
		const includes = flowIncludesLine(detail.includes);
		return includes ? [...shareLines(detail), includes] : shareLines(detail);
	}

	function shareLines(detail: FlowNodeDetail): string[] {
		if (detail.role === 'expense') {
			const lines: string[] = [];
			if (detail.pctOfSpent !== null) {
				lines.push(t('cashflow.flowOfSpending', { pct: percent(detail.pctOfSpent) }));
			}
			if (detail.pctOfIncome !== null) {
				lines.push(t('cashflow.flowOfMoneyIn', { pct: percent(detail.pctOfIncome) }));
			}
			return lines;
		}
		if (
			detail.role === 'drawn' ||
			detail.role === 'paidBack' ||
			detail.role === 'refunds' ||
			detail.role === 'loss'
		) {
			return detail.pctOfFlow !== null
				? [t('cashflow.flowOfTotalFlow', { pct: percent(detail.pctOfFlow) })]
				: [];
		}
		if (detail.role === 'hub') {
			if (detail.pctOfIncome !== null) {
				return [t('cashflow.flowOfMoneyIn', { pct: percent(detail.pctOfIncome) })];
			}
			return detail.pctOfFlow !== null
				? [t('cashflow.flowOfTotalFlow', { pct: percent(detail.pctOfFlow) })]
				: [];
		}
		if (detail.role === 'saved') {
			return detail.pctOfIncome !== null
				? [t('cashflow.flowOfMoneyIn', { pct: percent(detail.pctOfIncome) })]
				: [];
		}
		return detail.pctOfIncome !== null
			? [t('cashflow.flowOfMoneyIn', { pct: percent(detail.pctOfIncome) })]
			: [];
	}

	function nodeAnnouncement(detail: FlowNodeDetail): string {
		const amountText = `${money(detail.amount)} ${currencySymbol(report.currency)}`;
		const pctText = detailLines(detail).join(', ');
		return pctText
			? t('cashflow.flowNodeAria', { label: detail.label, amount: amountText, detail: pctText })
			: `${detail.label}: ${amountText}`;
	}

	function nodeAriaLabel(id: string): string {
		const detail = details.get(id);
		return detail ? nodeAnnouncement(detail) : id;
	}

	/** SidePanel target for a single-category node or band, or null when merged/non-category. */
	function targetOf(id: string): FlowNodeTarget | null {
		if (!onselect) return null;
		return flowNodeTarget(details.get(id));
	}

	/** Whether a click on a node or band that opens details goes there now: a touch first
	 * shows its figures, as hovering does. */
	function opensNow(id: string): boolean {
		return pointer !== 'touch' || pinnedId === id;
	}

	function openTarget(id: string) {
		const target = targetOf(id);
		if (!target || !onselect) return;
		hoveredId = null;
		pinnedId = null;
		onselect(target.category, target.side, nodeRefs.get(id) ?? null);
	}

	function activate(event: MouseEvent, id: string) {
		event.preventDefault();
		event.stopPropagation();
		if (targetOf(id) !== null && opensNow(id)) {
			openTarget(id);
		} else {
			togglePin(id);
		}
	}

	function activateBand(id: string) {
		if (targetOf(id) !== null && opensNow(id)) {
			openTarget(id);
		} else {
			togglePin(id);
		}
	}

	const activeLines = $derived(activeDetail ? detailLines(activeDetail) : []);
	const activeHint = $derived(
		activeDetail && targetOf(activeDetail.id) !== null
			? t(pointer === 'touch' ? 'cashflow.flowTapToOpen' : 'cashflow.flowClickToOpen')
			: null
	);
	const liveAnnouncement = $derived(activeDetail ? nodeAnnouncement(activeDetail) : '');

	function enterTarget(event: PointerEvent, id: string) {
		if (event.pointerType !== 'touch') hoveredId = id;
	}

	function leaveTarget(event: PointerEvent, id: string) {
		if (event.pointerType !== 'touch' && hoveredId === id) hoveredId = null;
	}

	function togglePin(id: string) {
		pinnedId = pinnedId === id ? null : id;
	}

	function clearActive() {
		hoveredId = null;
		pinnedId = null;
		focusedId = null;
		focusVisible = false;
	}

	function onNodeKeydown(event: KeyboardEvent, id: string) {
		pointer = 'keyboard';
		if (event.key === 'Enter' || event.key === ' ') {
			event.preventDefault();
			if (targetOf(id) !== null) openTarget(id);
			else togglePin(id);
		} else if (event.key === 'Escape') {
			event.preventDefault();
			clearActive();
		}
	}

	async function downloadPng() {
		if (!svgRef || exporting) return;
		exporting = true;
		try {
			const blob = await renderSvgToPngBlob(svgRef);
			downloadBlob(blob, flowPngFilename(rangeSlug));
		} finally {
			exporting = false;
		}
	}
</script>

<svelte:window
	onkeydown={(event) => {
		if (event.key === 'Escape' && activeId !== null) clearActive();
	}}
	onpointerdown={(event) => {
		pointer = event.pointerType === 'touch' ? 'touch' : 'mouse';
		if (
			pinnedId !== null &&
			event.target instanceof Element &&
			!event.target.closest('[data-flow-interactive]')
		) {
			pinnedId = null;
		}
	}}
/>

<Panel title={t('cashflow.viewFlow')} class={className}>
	{#snippet actions()}
		{#if graph.links.length}
			<button
				type="button"
				aria-label={t('cashflow.downloadFlowPngAria')}
				title={t('cashflow.downloadFlowPngAria')}
				disabled={exporting}
				onclick={downloadPng}
				class="inline-flex size-11 shrink-0 items-center justify-center rounded-control border border-line bg-sunken text-ink-secondary transition-colors hover:border-line-strong hover:text-ink disabled:opacity-50 sm:size-8"
			>
				<Download class="size-4" aria-hidden="true" />
			</button>
		{/if}
	{/snippet}

	<!-- Narrower than its labels need, it scrolls sideways rather than squeeze the bands. -->
	{#if graph.links.length}
		<div class="relative -mx-4">
			<div
				bind:this={scrollRef}
				onscroll={updateScrollCue}
				class="overflow-x-auto overscroll-x-contain px-4"
				data-flow-scroll
			>
				<div
					bind:clientWidth={containerWidth}
					class="relative h-[340px] w-full min-w-[34rem]"
					data-flow-chart
				>
					{#key graph}
						<Chart data={graph} padding={PADDING}>
							<Svg bind:ref={svgRef} aria-label={t('cashflow.flowAria')}>
								<Sankey
									nodeId={(d) => d.id}
									nodeWidth={8}
									nodePadding={12}
									nodeAlign="justify"
									onUpdate={(layout) =>
										(sankeyLayout = layout as unknown as { nodes: LayoutNode[] })}
								>
									{#snippet children({ nodes, links })}
										{@const leftHitBoxes = flowNodeHitBoxes(
											nodes
												.filter((n) => n.id !== FLOW_IN && n.depth === 0)
												.map((n) => ({ id: n.id, y0: n.y0 ?? 0, y1: n.y1 ?? 0 })),
											{ minY: 0, maxY: PLOT_HEIGHT }
										)}
										{@const rightHitBoxes = flowNodeHitBoxes(
											nodes
												.filter((n) => n.id !== FLOW_IN && n.depth !== 0)
												.map((n) => ({ id: n.id, y0: n.y0 ?? 0, y1: n.y1 ?? 0 })),
											{ minY: 0, maxY: PLOT_HEIGHT }
										)}
										{#each links as link (`${link.source.id}->${link.target.id}`)}
											{@const linkKey = `${link.source.id}->${link.target.id}`}
											{@const from = link.source.x1 ?? 0}
											{@const to = link.target.x0 ?? 0}
											{@const middle = (from + to) / 2}
											{@const d = `M${from},${link.y0} C${middle},${link.y0} ${middle},${link.y1} ${to},${link.y1}`}
											{@const focusId = flowLinkFocusId(link.source.id, link.target.id)}
											{@const bandTarget = targetOf(focusId)}
											{@const isHighlighted =
												highlight.activeId !== null && highlight.links.has(linkKey)}
											{@const isDimmed = highlight.activeId !== null && !isHighlighted}
											<path
												{d}
												fill="none"
												stroke={fill(focusId)}
												stroke-opacity={isHighlighted ? 0.65 : isDimmed ? 0.1 : 0.35}
												data-export-opacity="0.35"
												stroke-width={Math.max(1, link.width ?? 1)}
												class="pointer-events-none transition-[stroke-opacity] duration-150 motion-reduce:transition-none"
											/>
											<path
												{d}
												role="presentation"
												fill="none"
												stroke="transparent"
												stroke-width={Math.max(16, link.width ?? 1)}
												data-export-ignore="true"
												data-flow-interactive="true"
												data-flow-link={linkKey}
												data-sidepanel-trigger={bandTarget ? 'true' : undefined}
												class="cursor-pointer"
												onpointerenter={(event) => enterTarget(event, focusId)}
												onpointerleave={(event) => leaveTarget(event, focusId)}
												onclick={() => activateBand(focusId)}
											/>
										{/each}
										{#each nodes as node (node.id)}
											{@const left = node.depth === 0}
											{@const isHub = node.id === FLOW_IN}
											{@const x0 = node.x0 ?? 0}
											{@const x1 = node.x1 ?? 0}
											{@const y0 = node.y0 ?? 0}
											{@const y1 = node.y1 ?? 0}
											{@const nodeWidth = x1 - x0}
											{@const nodeHeight = Math.max(1, y1 - y0)}
											{@const hitBox = isHub
												? { y: y0, height: nodeHeight }
												: ((left ? leftHitBoxes : rightHitBoxes).get(node.id) ?? {
														y: y0,
														height: nodeHeight
													})}
											{@const hitX = isHub ? x0 - 2 : left ? x0 - PADDING.left : x0}
											{@const hitWidth = isHub
												? nodeWidth + 4
												: left
													? PADDING.left + nodeWidth
													: nodeWidth + PADDING.right}
											{@const amountText = isHub ? '' : short(String(Math.round(node.value ?? 0)))}
											{@const displayLabel = isHub
												? node.label
												: fitFlowNodeLabel(
														node.label,
														amountText,
														(left ? PADDING.left : PADDING.right) - 12
													)}
											{@const isHighlighted =
												highlight.activeId !== null && highlight.nodes.has(node.id)}
											{@const isDimmed = highlight.activeId !== null && !isHighlighted}
											{@const isFocused = focusedId === node.id && focusVisible}
											{@const label = flowLabelPlacement({
												x0,
												x1,
												y0,
												y1,
												side: isHub ? 'hub' : left ? 'left' : 'right'
											})}
											{@const target = targetOf(node.id)}
											{@const isExpanded = Boolean(
												target &&
												selected?.category === target.category &&
												(selected.side === null || selected.side === target.side)
											)}
											<g
												data-flow-node={node.id}
												data-flow-interactive="true"
												data-export-opacity="1"
												opacity={isDimmed ? 0.28 : 1}
												class="cursor-pointer transition-opacity duration-150 motion-reduce:transition-none"
											>
												<!-- A node of one category opens the range-aware SidePanel; one of
												several, or of none, toggles its path highlight. -->
												<g
													use:registerNode={node.id}
													role="button"
													tabindex="0"
													aria-label={nodeAriaLabel(node.id)}
													aria-haspopup={target ? 'dialog' : undefined}
													aria-expanded={target ? isExpanded : undefined}
													aria-pressed={target ? undefined : pinnedId === node.id}
													data-sidepanel-trigger={target ? 'true' : undefined}
													data-flow-target={target
														? `${target.side}:${target.category}`
														: undefined}
													class="outline-none"
													onpointerenter={(event: PointerEvent) => enterTarget(event, node.id)}
													onpointerleave={(event: PointerEvent) => leaveTarget(event, node.id)}
													onclick={(event: MouseEvent) => activate(event, node.id)}
													onkeydown={(event: KeyboardEvent) => onNodeKeydown(event, node.id)}
													onfocus={(event: FocusEvent) => {
														focusedId = node.id;
														focusVisible = (event.currentTarget as Element).matches(
															':focus-visible'
														);
													}}
													onblur={() => {
														if (focusedId === node.id) {
															focusedId = null;
															focusVisible = false;
														}
													}}
												>
													<rect
														x={hitX}
														y={hitBox.y}
														width={hitWidth}
														height={hitBox.height}
														fill="transparent"
														data-export-ignore="true"
													/>
													{#if isFocused}
														<rect
															x={x0 - 2}
															y={y0 - 2}
															width={nodeWidth + 4}
															height={nodeHeight + 4}
															rx="3"
															fill="none"
															stroke="var(--focus)"
															stroke-width="2"
															data-export-ignore="true"
															class="pointer-events-none"
														/>
													{/if}
													<rect
														x={x0}
														y={y0}
														width={nodeWidth}
														height={nodeHeight}
														fill={node.fill}
														rx="2"
													/>
													<text
														x={label.x}
														y={label.y}
														dy={label.dy}
														text-anchor={label.anchor}
														class="pointer-events-none fill-ink text-caption"
													>
														{displayLabel}
														{#if amountText}<tspan class="fill-ink-muted">{amountText}</tspan>{/if}
													</text>
												</g>
											</g>
										{/each}
									{/snippet}
								</Sankey>
							</Svg>
						</Chart>
					{/key}

					{#if activeDetail && tooltipPosition}
						<div
							bind:offsetWidth={tooltipWidth}
							bind:offsetHeight={tooltipHeight}
							data-flow-tooltip
							aria-hidden="true"
							class="pointer-events-none absolute z-20 min-w-32 max-w-52 rounded-panel border border-line bg-raised/95 px-2.5 py-2 text-caption text-ink shadow-float tabular-nums"
							style:left="{tooltipPosition.left}px"
							style:top="{tooltipPosition.top}px"
						>
							<div class="flex items-center gap-1.5">
								<span
									class="inline-block size-2 shrink-0 rounded-mark"
									style:background-color={activeColor}
								></span>
								<span class="truncate font-medium text-ink">{activeDetail.label}</span>
							</div>
							<p class="mt-0.5 text-small font-medium text-ink">
								<Amount value={activeDetail.amount} currency={report.currency} />
							</p>
							{#if activeLines.length}
								<ul class="mt-1 space-y-0.5 text-caption text-ink-secondary">
									{#each activeLines as line (line)}
										<li>{line}</li>
									{/each}
								</ul>
							{/if}
							{#if activeHint}
								<p class="mt-1 text-caption text-brand">{activeHint}</p>
							{/if}
						</div>
					{/if}
				</div>
			</div>
			{#if scrollCue.canScrollLeft}
				<div
					aria-hidden="true"
					data-flow-scroll-cue="left"
					class="pointer-events-none absolute inset-y-0 left-0 z-10 w-8 bg-linear-to-r from-panel via-panel/75 to-transparent"
				></div>
			{/if}
			{#if scrollCue.canScrollRight}
				<div
					aria-hidden="true"
					data-flow-scroll-cue="right"
					class="pointer-events-none absolute inset-y-0 right-0 z-10 w-10 bg-linear-to-l from-panel via-panel/80 to-transparent"
				></div>
			{/if}
		</div>
		<p class="sr-only" aria-live="polite">{liveAnnouncement}</p>
	{:else}
		<p class="text-body text-ink-secondary">{t('cashflow.emptyHeading')}</p>
	{/if}
</Panel>
