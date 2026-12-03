// Sankey graph builder, exact hover metrics, path highlight resolution, and tooltip placement
// for the cash flow diagram.

import { incomeGroupName } from '#lib/design/data.js';
import { approximate, difference, percentOf, sum } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { Amount, CashFlowReport } from '#lib/types.js';
import { GROUPS, incomeColor, OTHERS, spendingPartName } from './names.js';

const SHOWN = 8; // categories with a band of their own; the rest go together
export const FLOW_IN = 'In';
export const FLOW_SAVED = 'Saved';
export const FLOW_DRAWN = 'From savings';

export interface FlowNode {
	id: string;
	label: string;
	fill: string;
}

export interface FlowLink {
	source: string;
	target: string;
	value: number;
}

export interface FlowGraph {
	nodes: FlowNode[];
	links: FlowLink[];
}

export type FlowNodeRole = 'income' | 'drawn' | 'hub' | 'expense' | 'saved';

export interface FlowNodeDetail {
	id: string;
	label: string;
	role: FlowNodeRole;
	/** Exact decimal amount represented by this node. */
	amount: Amount;
	/** Share of positive money in (1-decimal percent text), or null when not applicable. */
	pctOfIncome: Amount | null;
	/** Share of total spending (1-decimal percent text), for expense nodes only. */
	pctOfSpent: Amount | null;
	/** Share of total flow through the center hub (1-decimal percent text). */
	pctOfFlow: Amount | null;
}

export interface FlowHighlight {
	/** Active node ID driving the highlight, or null when nothing is active. */
	activeId: string | null;
	/** Node IDs kept at full emphasis; empty when `activeId` is null. */
	nodes: ReadonlySet<string>;
	/** Link keys (`${source}->${target}`) kept at full emphasis; empty when `activeId` is null. */
	links: ReadonlySet<string>;
}

export type FlowTooltipSide = 'left' | 'hub' | 'right';

export interface FlowTooltipAnchor {
	/** Node left edge in chart container pixels (including chart left padding). */
	x0: number;
	/** Node right edge in chart container pixels (including chart left padding). */
	x1: number;
	/** Node vertical midpoint in chart container pixels (including chart top padding). */
	midY: number;
	side: FlowTooltipSide;
}

export interface FlowTooltipBounds {
	containerWidth: number;
	containerHeight: number;
	tooltipWidth: number;
	tooltipHeight: number;
	gap?: number;
	margin?: number;
}

export interface FlowTooltipPosition {
	left: number;
	top: number;
}

const WORK_SHADES = [100, 82, 72] as const;

interface IncomeNode {
	id: string;
	label: string;
	amount: Amount;
	value: number;
	fill: string;
}

function isPositive(value: Amount): boolean {
	return approximate(value) > 0;
}

function workLeafColor(index: number): string {
	const strength = WORK_SHADES[Math.min(index, WORK_SHADES.length - 1)];
	return `color-mix(in srgb, var(--gain) ${strength}%, var(--surface-panel))`;
}

/** Collect positive left-hand income nodes in display order: Work leaves directly (e.g. Salary,
 * RSU), with Investments and Other grouped. */
function collectIncomeNodes(sources: CashFlowReport['sources']): IncomeNode[] {
	const nodes: IncomeNode[] = [];
	for (const group of GROUPS) {
		const groupSources = sources.filter((s) => s.group === group);
		if (!groupSources.length) continue;
		if (group === 'Work') {
			let workIndex = 0;
			for (const source of groupSources) {
				if (!isPositive(source.total)) continue;
				nodes.push({
					id: source.name,
					label: source.name,
					amount: source.total,
					value: approximate(source.total),
					fill: workLeafColor(workIndex++)
				});
			}
			continue;
		}
		// A source can lose money (trading): it counts against its group, which is drawn only
		// when it comes to more than nothing.
		const total = sum(groupSources.map((s) => s.total));
		if (isPositive(total)) {
			nodes.push({
				id: group,
				label: incomeGroupName(group),
				amount: total,
				value: approximate(total),
				fill: incomeColor(group)
			});
		}
	}
	return nodes;
}

/** Build the Sankey graph for a cash flow report without mutating the input report. */
export function buildFlowGraph(
	report: CashFlowReport,
	colors: ReadonlyMap<string, string>
): FlowGraph {
	const incomeNodes = collectIncomeNodes(report.sources);
	const spent = report.categories.map((c) => ({
		name: c.name,
		value: Math.max(0, approximate(c.spent))
	}));
	const rest = spent.slice(SHOWN).reduce((total, c) => total + c.value, 0);
	const outs = [
		...spent.slice(0, SHOWN),
		...(rest > 0 ? [{ name: OTHERS, value: rest }] : [])
	].filter((c) => c.value > 0);
	const income = incomeNodes.reduce((total, node) => total + node.value, 0);
	const out = outs.reduce((total, c) => total + c.value, 0);
	// What was saved is the lead's figure: income less spending once paid back.
	const saved = approximate(report.totals?.saved ?? '0');
	const nodes: FlowNode[] = [
		...incomeNodes.map(({ id, label, fill }) => ({ id, label, fill })),
		...(out > income
			? [{ id: FLOW_DRAWN, label: t('cashflow.flowDrawn'), fill: 'var(--caution)' }]
			: []),
		{ id: FLOW_IN, label: t('cashflow.flowIn'), fill: 'var(--ink-muted)' },
		...outs.map((c) => ({
			id: c.name,
			label: spendingPartName(c.name),
			fill: colors.get(c.name) ?? 'var(--data-other)'
		})),
		...(saved > 0 ? [{ id: FLOW_SAVED, label: t('cashflow.saved'), fill: 'var(--brand)' }] : [])
	];
	const links: FlowLink[] = [
		...incomeNodes.map(({ id, value }) => ({ source: id, target: FLOW_IN, value })),
		...(out > income ? [{ source: FLOW_DRAWN, target: FLOW_IN, value: out - income }] : []),
		...outs.map((c) => ({ source: FLOW_IN, target: c.name, value: c.value })),
		...(saved > 0 ? [{ source: FLOW_IN, target: FLOW_SAVED, value: saved }] : [])
	];
	return { nodes, links };
}

/** Exact per-node amounts and percentage shares for interactive hover/pin readouts. */
export function buildFlowDetails(report: CashFlowReport): ReadonlyMap<string, FlowNodeDetail> {
	const details = new Map<string, FlowNodeDetail>();

	const incomeNodes = collectIncomeNodes(report.sources);
	const drawnIncome = incomeNodes.length ? sum(incomeNodes.map((n) => n.amount)) : '0';

	const shownExpenses = report.categories
		.slice(0, SHOWN)
		.filter((c) => isPositive(c.spent))
		.map((c) => ({ id: c.name, amount: c.spent }));
	const restExpenses = report.categories.slice(SHOWN).filter((c) => isPositive(c.spent));
	const restAmount = restExpenses.length ? sum(restExpenses.map((c) => c.spent)) : '0';
	const outs = [
		...shownExpenses,
		...(isPositive(restAmount) ? [{ id: OTHERS, amount: restAmount }] : [])
	];
	const totalOut = outs.length ? sum(outs.map((o) => o.amount)) : '0';

	const deficitDiff = difference(totalOut, drawnIncome);
	const hasDrawn = isPositive(deficitDiff);
	const drawnAmount = hasDrawn ? deficitDiff : '0';

	const savedRaw = report.totals?.saved ?? '0';
	const hasSaved = isPositive(savedRaw);
	const savedAmount = hasSaved ? savedRaw : '0';

	const totalFlow = hasDrawn ? totalOut : isPositive(drawnIncome) ? drawnIncome : totalOut;

	// For Saved and expense shares of money in, follow Lead.svelte's `totals.income` when positive.
	const reportedIncome = report.totals?.income ?? drawnIncome;
	const incomeBase = isPositive(reportedIncome)
		? reportedIncome
		: isPositive(drawnIncome)
			? drawnIncome
			: '0';

	for (const node of incomeNodes) {
		details.set(node.id, {
			id: node.id,
			label: node.label,
			role: 'income',
			amount: node.amount,
			pctOfIncome: percentOf(node.amount, drawnIncome, 1),
			pctOfSpent: null,
			pctOfFlow: percentOf(node.amount, totalFlow, 1)
		});
	}

	if (hasDrawn) {
		details.set(FLOW_DRAWN, {
			id: FLOW_DRAWN,
			label: t('cashflow.flowDrawn'),
			role: 'drawn',
			amount: drawnAmount,
			pctOfIncome: null,
			pctOfSpent: null,
			pctOfFlow: percentOf(drawnAmount, totalFlow, 1)
		});
	}

	details.set(FLOW_IN, {
		id: FLOW_IN,
		label: t('cashflow.flowIn'),
		role: 'hub',
		amount: totalFlow,
		pctOfIncome: !hasDrawn && isPositive(drawnIncome) ? '100.0' : null,
		pctOfSpent: null,
		pctOfFlow: isPositive(totalFlow) ? '100.0' : null
	});

	for (const expense of outs) {
		details.set(expense.id, {
			id: expense.id,
			label: spendingPartName(expense.id),
			role: 'expense',
			amount: expense.amount,
			pctOfIncome: isPositive(incomeBase) ? percentOf(expense.amount, incomeBase, 1) : null,
			pctOfSpent: percentOf(expense.amount, totalOut, 1),
			pctOfFlow: percentOf(expense.amount, totalFlow, 1)
		});
	}

	if (hasSaved) {
		details.set(FLOW_SAVED, {
			id: FLOW_SAVED,
			label: t('cashflow.saved'),
			role: 'saved',
			amount: savedAmount,
			pctOfIncome: isPositive(incomeBase) ? percentOf(savedAmount, incomeBase, 1) : null,
			pctOfSpent: null,
			pctOfFlow: percentOf(savedAmount, totalFlow, 1)
		});
	}

	return details;
}

/** Map a Sankey link to the outer node ID it represents (left source or right target). */
export function flowLinkFocusId(sourceId: string, targetId: string): string {
	return targetId === FLOW_IN ? sourceId : targetId;
}

/** Resolve which nodes and links stay highlighted for a given active node ID. */
export function resolveFlowHighlight(activeId: string | null, graph: FlowGraph): FlowHighlight {
	if (activeId === null || !graph.nodes.some((node) => node.id === activeId)) {
		return { activeId: null, nodes: new Set(), links: new Set() };
	}
	if (activeId === FLOW_IN) {
		return {
			activeId: FLOW_IN,
			nodes: new Set(graph.nodes.map((node) => node.id)),
			links: new Set(graph.links.map((link) => `${link.source}->${link.target}`))
		};
	}
	const nodes = new Set<string>([activeId]);
	const links = new Set<string>();
	for (const link of graph.links) {
		if (link.source === activeId || link.target === activeId) {
			links.add(`${link.source}->${link.target}`);
			nodes.add(link.source);
			nodes.add(link.target);
		}
	}
	return { activeId, nodes, links };
}

/** Place the floating flow tooltip on the inward side of a node, clamped inside container bounds. */
export function placeFlowTooltip(
	anchor: FlowTooltipAnchor,
	bounds: FlowTooltipBounds
): FlowTooltipPosition {
	const gap = bounds.gap ?? 12;
	const margin = bounds.margin ?? 8;
	const rawLeft = anchor.side === 'left' ? anchor.x1 + gap : anchor.x0 - gap - bounds.tooltipWidth;
	const maxLeft = Math.max(margin, bounds.containerWidth - bounds.tooltipWidth - margin);
	const left = Math.min(maxLeft, Math.max(margin, rawLeft));
	const rawTop = anchor.midY - bounds.tooltipHeight / 2;
	const maxTop = Math.max(margin, bounds.containerHeight - bounds.tooltipHeight - margin);
	const top = Math.min(maxTop, Math.max(margin, rawTop));
	return { left: Math.round(left), top: Math.round(top) };
}
