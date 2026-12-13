// Sankey graph builder, exact hover metrics, path highlight resolution, label and tooltip
// placement for the cash flow diagram.

import { incomeGroupName } from '#lib/design/data.js';
import { approximate, difference, negate, percentOf, sum } from '#lib/format/number.js';
import { joinList, t } from '#lib/i18n/index.svelte.js';
import type { DetailSide } from '#lib/transactions/detail.js';
import type { Amount, CashFlowReport } from '#lib/types.js';
import { GROUPS, incomeColor, OTHERS, PAID_BACK, spendingPartName } from './names.js';

/** A category narrower than this share of the flow joins Others: a band of a pixel or two
 * cannot carry a label. */
const MIN_SHARE = 0.01;
export const FLOW_IN = 'In';
export const FLOW_SAVED = 'Saved';
export const FLOW_DRAWN = 'From savings';
export const FLOW_PAID_BACK = PAID_BACK;
// Not a category name: an income category is often called Refunds too.
export const FLOW_REFUNDS = 'back:refunds';
const LOSS = 'loss:';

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

export type FlowNodeRole =
	'income' | 'paidBack' | 'refunds' | 'drawn' | 'hub' | 'expense' | 'loss' | 'saved';

export interface FlowNodeDetail {
	id: string;
	label: string;
	role: FlowNodeRole;
	/** Exact decimal amount represented by this node. */
	amount: Amount;
	/** Share of money in (1-decimal percent text), or null when not applicable. */
	pctOfIncome: Amount | null;
	/** Share of total spending (1-decimal percent text), for expense nodes only. */
	pctOfSpent: Amount | null;
	/** Share of total flow through the center hub (1-decimal percent text). */
	pctOfFlow: Amount | null;
	/** The categories a merged node (Others, Refunds) stands for, largest first. */
	includes: string[];
	/** The one category whose transactions the node stands for, as the transactions page
	 * filters by it; null for a node that stands for several, or for none. */
	category: string | null;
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

export interface FlowLabelPlacement {
	x: number;
	y: number;
	anchor: 'start' | 'middle' | 'end';
	dy: string;
}

const CANONICAL_WORK_SHADES: Readonly<Record<string, number>> = {
	salary: 100,
	stipendio: 100,
	rsu: 82
};
const OTHER_WORK_SHADES = [72, 90, 76] as const;
const BACK_FILL = 'color-mix(in srgb, var(--gain) 50%, var(--surface-panel))';

/** One band of the diagram, on either side of the hub, with its exact amount. */
interface FlowPart {
	id: string;
	label: string;
	fill: string;
	role: FlowNodeRole;
	amount: Amount;
	includes: string[];
	category: string | null;
}

/** Both sides of the hub. Every amount is exact and `sum(ins) == sum(outs) == flow`. */
interface FlowModel {
	ins: FlowPart[];
	outs: FlowPart[];
	flow: Amount;
	/** The positive income drawn on the left. */
	income: Amount;
	/** The categories drawn on the right. */
	spent: Amount;
}

function isPositive(value: Amount): boolean {
	return approximate(value) > 0;
}

function total(values: readonly Amount[]): Amount {
	return values.length ? sum(values) : '0';
}

function part(
	id: string,
	label: string,
	fill: string,
	role: FlowNodeRole,
	amount: Amount,
	includes: string[] = [],
	category: string | null = null
): FlowPart {
	return { id, label, fill, role, amount, includes, category };
}

/** The category of a band made of `names`: the one name, or null when there are several. */
function only(names: readonly string[]): string | null {
	return names.length === 1 ? names[0] : null;
}

function hashName(value: string): number {
	let hash = 0;
	for (let i = 0; i < value.length; i += 1) {
		hash = (hash * 31 + value.charCodeAt(i)) >>> 0;
	}
	return hash;
}

/** Deterministic gain shade for a Work income leaf so Salary, RSU, and other work sources keep
 * their colour regardless of rank order or whether Salary is present in the range. */
export function workLeafColor(name: string): string {
	const key = name.trim().toLowerCase();
	const strength =
		CANONICAL_WORK_SHADES[key] ?? OTHER_WORK_SHADES[hashName(key) % OTHER_WORK_SHADES.length];
	return `color-mix(in srgb, var(--gain) ${strength}%, var(--surface-panel))`;
}

function loss(id: string, label: string, amount: Amount, category: string | null): FlowPart {
	const name = t('cashflow.flowLoss', { name: label });
	return part(`${LOSS}${id}`, name, 'var(--loss)', 'loss', negate(amount), [], category);
}

/** The income in display order: Work leaves directly (e.g. Salary, RSU), with Investments and
 * Other grouped. What comes to more than nothing flows in on the left; what lost money (a
 * trading loss bigger than the rest of its group) flows out on the right, so that both sides
 * still add up to what the lead says came in. */
function collectIncome(sources: CashFlowReport['sources']): {
	gains: FlowPart[];
	losses: FlowPart[];
} {
	const gains: FlowPart[] = [];
	const losses: FlowPart[] = [];
	for (const group of GROUPS) {
		const groupSources = sources.filter((s) => s.group === group);
		if (!groupSources.length) continue;
		if (group === 'Work') {
			for (const source of groupSources) {
				if (isPositive(source.total)) {
					const fill = workLeafColor(source.name);
					gains.push(part(source.name, source.name, fill, 'income', source.total, [], source.name));
				} else if (isPositive(negate(source.total))) {
					losses.push(loss(source.name, source.name, source.total, source.name));
				}
			}
			continue;
		}
		// A source can lose money (trading): it counts against its group.
		const amount = total(groupSources.map((s) => s.total));
		const label = incomeGroupName(group);
		const category = only(groupSources.map((s) => s.name));
		if (isPositive(amount)) {
			gains.push(part(group, label, incomeColor(group), 'income', amount, [], category));
		} else if (isPositive(negate(amount))) {
			losses.push(loss(group, label, amount, category));
		}
	}
	return { gains, losses };
}

/** What came back on the left when the other person paid back part of a shared expense. */
function paidBackParts(report: CashFlowReport): FlowPart[] {
	if (!isPositive(report.paid_back)) return [];
	return [
		part(FLOW_PAID_BACK, spendingPartName(PAID_BACK), BACK_FILL, 'paidBack', report.paid_back)
	];
}

/** Partition positive categories into those keeping their own band (`shown`) and those that
 * roll into `Others` (`rest`) for a given total `flow`. */
function partitionPositive(
	positive: CashFlowReport['categories'],
	named: ReadonlySet<string>,
	flow: Amount
): { shown: CashFlowReport['categories']; rest: CashFlowReport['categories'] } {
	const thick = (amount: Amount) => approximate(amount) >= MIN_SHARE * approximate(flow);
	const shown = positive.filter((c) => named.has(c.name) && thick(c.spent));
	const rest = positive.filter((c) => !shown.includes(c));
	return { shown, rest };
}

/** Build the right-hand expense bands from `shown` and `rest` (omitting `Others` when `rest`
 * nets to zero). */
function expenseParts(
	shown: CashFlowReport['categories'],
	rest: CashFlowReport['categories'],
	othersAmount: Amount,
	colors: ReadonlyMap<string, string>
): FlowPart[] {
	const fill = (name: string) => colors.get(name) ?? 'var(--data-other)';
	const parts = shown.map((c) =>
		part(c.name, spendingPartName(c.name), fill(c.name), 'expense', c.spent, [], c.name)
	);
	if (rest.length && isPositive(othersAmount)) {
		const names = rest.map((c) => c.name);
		const label = spendingPartName(OTHERS);
		parts.push(part(OTHERS, label, fill(OTHERS), 'expense', othersAmount, names, only(names)));
	}
	return parts;
}

/** Both sides of the hub, derived so that they always close. Net-negative spending categories
 * fold into `Others` on the right whenever `Others` stays non-negative (matching the Over time
 * chart and keeping the left side pure income); only when refunds exceed `Others` do they fall
 * back to `Refunded spending` on the left. Saved (or From savings, never both) always equals
 * the lead's Saved figure (income less spending once paid back). */
function flowModel(report: CashFlowReport, colors: ReadonlyMap<string, string>): FlowModel {
	const { gains, losses } = collectIncome(report.sources);
	const back = paidBackParts(report);
	const income = total(gains.map((g) => g.amount));
	const positive = report.categories.filter((c) => isPositive(c.spent));
	const negative = report.categories.filter((c) => isPositive(negate(c.spent)));
	const named = new Set(report.parts.filter((name) => name !== OTHERS && name !== PAID_BACK));

	const netSpent = total([...positive, ...negative].map((c) => c.spent));
	const lossTotal = total(losses.map((l) => l.amount));
	const cameInNet = total([income, ...back.map((b) => b.amount)]);
	const wentOutNet = total([netSpent, lossTotal]);
	// Saved (positive) or drawn from savings (negative) is invariant whether negative categories
	// fold into Others or fall back to Refunded spending on the left.
	const left = difference(cameInNet, wentOutNet);
	const foldedFlow = isPositive(left) ? cameInNet : wentOutNet;

	const folded = partitionPositive(positive, named, foldedFlow);
	const foldedRest = [...folded.rest, ...negative];
	const foldedOthers = total(foldedRest.map((c) => c.spent));

	let flow: Amount;
	let spent: Amount;
	let expenses: FlowPart[];
	if (negative.length && isPositive(negate(foldedOthers))) {
		const refundAmount = negate(total(negative.map((c) => c.spent)));
		const refundNames = negative.map((c) => c.name);
		back.push(
			part(
				FLOW_REFUNDS,
				t('cashflow.flowRefunds'),
				BACK_FILL,
				'refunds',
				refundAmount,
				refundNames,
				only(refundNames)
			)
		);
		spent = total(positive.map((c) => c.spent));
		const cameIn = total([cameInNet, refundAmount]);
		const wentOut = total([spent, lossTotal]);
		flow = isPositive(left) ? cameIn : wentOut;
		const unfolded = partitionPositive(positive, named, flow);
		const othersAmount = total(unfolded.rest.map((c) => c.spent));
		expenses = expenseParts(unfolded.shown, unfolded.rest, othersAmount, colors);
	} else {
		flow = foldedFlow;
		spent = netSpent;
		expenses = expenseParts(folded.shown, foldedRest, foldedOthers, colors);
	}

	const ins = [...gains, ...back];
	if (isPositive(negate(left))) {
		ins.push(part(FLOW_DRAWN, t('cashflow.flowDrawn'), 'var(--caution)', 'drawn', negate(left)));
	}
	const outs = [...expenses, ...losses];
	if (isPositive(left)) {
		outs.push(part(FLOW_SAVED, t('cashflow.saved'), 'var(--brand)', 'saved', left));
	}
	return { ins, outs, flow, income, spent };
}

function graphFromModel(model: FlowModel): FlowGraph {
	const { ins, outs } = model;
	const nodes: FlowNode[] = [
		...ins.map(({ id, label, fill }) => ({ id, label, fill })),
		{ id: FLOW_IN, label: t('cashflow.flowIn'), fill: 'var(--ink-muted)' },
		...outs.map(({ id, label, fill }) => ({ id, label, fill }))
	];
	const links: FlowLink[] = [
		...ins.map(({ id, amount }) => ({ source: id, target: FLOW_IN, value: approximate(amount) })),
		...outs.map(({ id, amount }) => ({ source: FLOW_IN, target: id, value: approximate(amount) }))
	];
	return { nodes, links };
}

function detailsFromModel(
	model: FlowModel,
	report: CashFlowReport
): ReadonlyMap<string, FlowNodeDetail> {
	const details = new Map<string, FlowNodeDetail>();
	const { ins, outs, flow, income, spent } = model;
	const share = (amount: Amount, whole: Amount) =>
		isPositive(whole) ? percentOf(amount, whole, 1) : null;
	// For Saved and expense shares of money in, follow Lead.svelte's `totals.income` when positive.
	const reportedIncome = report.totals?.income ?? income;
	const incomeBase = isPositive(reportedIncome) ? reportedIncome : income;
	const ofIncome = (p: FlowPart) => {
		if (p.role === 'income') return share(p.amount, income);
		return p.role === 'expense' || p.role === 'saved' ? share(p.amount, incomeBase) : null;
	};
	const detail = (p: FlowPart): FlowNodeDetail => ({
		id: p.id,
		label: p.label,
		role: p.role,
		amount: p.amount,
		pctOfIncome: ofIncome(p),
		pctOfSpent: p.role === 'expense' ? share(p.amount, spent) : null,
		pctOfFlow: share(p.amount, flow),
		includes: p.includes,
		category: p.category
	});

	for (const p of ins) details.set(p.id, detail(p));
	const onlyIncome = isPositive(income) && ins.every((p) => p.role === 'income');
	details.set(FLOW_IN, {
		id: FLOW_IN,
		label: t('cashflow.flowIn'),
		role: 'hub',
		amount: flow,
		pctOfIncome: onlyIncome ? '100.0' : null,
		pctOfSpent: null,
		pctOfFlow: isPositive(flow) ? '100.0' : null,
		includes: [],
		category: null
	});
	for (const p of outs) details.set(p.id, detail(p));
	return details;
}

/** Build both the Sankey graph and exact per-node hover details from a single `flowModel` pass. */
export function buildFlowView(
	report: CashFlowReport,
	colors: ReadonlyMap<string, string>
): { graph: FlowGraph; details: ReadonlyMap<string, FlowNodeDetail> } {
	const model = flowModel(report, colors);
	return { graph: graphFromModel(model), details: detailsFromModel(model, report) };
}

/** Build the Sankey graph for a cash flow report without mutating the input report. Both sides
 * of the hub carry the same total. */
export function buildFlowGraph(
	report: CashFlowReport,
	colors: ReadonlyMap<string, string>
): FlowGraph {
	return graphFromModel(flowModel(report, colors));
}

/** Exact per-node amounts and percentage shares for interactive hover/pin readouts, from the
 * same bands as the graph. */
export function buildFlowDetails(report: CashFlowReport): ReadonlyMap<string, FlowNodeDetail> {
	return detailsFromModel(flowModel(report, new Map()), report);
}

/** The categories a merged band stands for, as its hover says them: `Includes A, B and C`, or
 * the first three and how many more; null for a band that is one category. */
export function flowIncludesLine(includes: readonly string[]): string | null {
	if (!includes.length) return null;
	const names = includes.map(spendingPartName);
	if (names.length <= 3) return t('cashflow.flowIncludes', { names: joinList(names) });
	return t('cashflow.flowIncludesMore', {
		names: names.slice(0, 3).join(', '),
		count: names.length - 3
	});
}

/** Where a node's label goes, in chart coordinates: outside the left column, outside the right
 * column, and above the hub, where no band passes, so that the hub's label never sits on a
 * band flowing out to the right. */
export function flowLabelPlacement(node: {
	x0: number;
	x1: number;
	y0: number;
	y1: number;
	side: FlowTooltipSide;
}): FlowLabelPlacement {
	if (node.side === 'hub') {
		return { x: (node.x0 + node.x1) / 2, y: node.y0 - 6, anchor: 'middle', dy: '0' };
	}
	const y = (node.y0 + node.y1) / 2;
	return node.side === 'left'
		? { x: node.x0 - 6, y, anchor: 'end', dy: '0.35em' }
		: { x: node.x1 + 6, y, anchor: 'start', dy: '0.35em' };
}

/** Map a Sankey link to the outer node ID it represents (left source or right target). */
export function flowLinkFocusId(sourceId: string, targetId: string): string {
	return targetId === FLOW_IN ? sourceId : targetId;
}

export interface FlowNodeTarget {
	category: string;
	side: DetailSide;
}

/** Resolve the SidePanel category and side for a single-category Sankey node, or null for
 * merged/non-category nodes (`Others` with multiple categories, `Saved`, `From savings`,
 * `Paid back`, `Came in`). */
export function flowNodeTarget(
	detail: Pick<FlowNodeDetail, 'category' | 'role'> | null | undefined
): FlowNodeTarget | null {
	if (!detail?.category) return null;
	const side: DetailSide =
		detail.role === 'income' || detail.role === 'loss' ? 'income' : 'expenses';
	return { category: detail.category, side };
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

export interface FlowScrollState {
	canScrollLeft: boolean;
	canScrollRight: boolean;
}

/** Determine whether horizontal scroll-fade cues should appear on the Flow diagram wrapper. */
export function flowScrollCueState(
	scrollLeft: number,
	clientWidth: number,
	scrollWidth: number,
	threshold = 2
): FlowScrollState {
	if (scrollWidth <= clientWidth + threshold) {
		return { canScrollLeft: false, canScrollRight: false };
	}
	return {
		canScrollLeft: scrollLeft > threshold,
		canScrollRight: scrollWidth - clientWidth - scrollLeft > threshold
	};
}

const NARROW_CHARS = new Set([
	' ',
	'.',
	',',
	':',
	';',
	'!',
	'i',
	'l',
	'I',
	'j',
	't',
	'f',
	'r',
	'(',
	')',
	'-',
	'’',
	"'"
]);
const WIDE_CHARS = new Set(['m', 'w', 'M', 'W', '@', '%', '…']);

function estimateCaptionCharWidth(ch: string): number {
	if (NARROW_CHARS.has(ch)) return 4;
	if (WIDE_CHARS.has(ch)) return 9.5;
	if (ch >= '0' && ch <= '9') return 7.2;
	if (ch !== ch.toLowerCase() && ch === ch.toUpperCase()) return 7.8;
	return 6.3;
}

function estimateCaptionWidth(text: string): number {
	let width = 0;
	for (const ch of text) width += estimateCaptionCharWidth(ch);
	return width;
}

/** Fit an outer Sankey node label alongside its compact amount inside `maxWidthPx`, truncating
 * only the label prefix with `…` when the combined text would clip at the SVG edge. */
export function fitFlowNodeLabel(label: string, amountText: string, maxWidthPx: number): string {
	if (!label) return '';
	const suffixWidth = amountText ? estimateCaptionWidth(` ${amountText}`) : 0;
	const budget = maxWidthPx - suffixWidth;
	if (budget <= 0) return '…';
	if (estimateCaptionWidth(label) <= budget) return label;
	const ellipsisWidth = estimateCaptionCharWidth('…');
	const chars = Array.from(label);
	let end = chars.length - 1;
	while (end > 0) {
		const candidate = chars.slice(0, end).join('').trimEnd();
		if (candidate.length > 0 && estimateCaptionWidth(candidate) + ellipsisWidth <= budget) {
			return `${candidate}…`;
		}
		end -= 1;
	}
	return '…';
}

export interface FlowNodeSpan {
	id: string;
	y0: number;
	y1: number;
}

export interface FlowNodeHitBox {
	y: number;
	height: number;
}

/** Expand thin Sankey node hitboxes vertically up to `minHitHeight` within non-overlapping bounds
 * between adjacent nodes in the same column, so thin bands are easy to tap without stealing hits
 * from neighboring bands. */
export function flowNodeHitBoxes(
	columnNodes: readonly FlowNodeSpan[],
	bounds: { minY: number; maxY: number },
	minHitHeight = 44
): Map<string, FlowNodeHitBox> {
	const sorted = [...columnNodes].sort((a, b) => a.y0 - b.y0 || a.y1 - b.y1);
	const result = new Map<string, FlowNodeHitBox>();
	for (let i = 0; i < sorted.length; i += 1) {
		const node = sorted[i];
		const height = Math.max(1, node.y1 - node.y0);
		if (height >= minHitHeight) {
			result.set(node.id, { y: node.y0, height });
			continue;
		}
		const prev = sorted[i - 1];
		const next = sorted[i + 1];
		const topBound = prev ? (prev.y1 + node.y0) / 2 : Math.min(node.y0, bounds.minY);
		const bottomBound = next ? (node.y1 + next.y0) / 2 : Math.max(node.y1, bounds.maxY);
		const available = Math.max(height, bottomBound - topBound);
		const target = Math.min(minHitHeight, available);
		const mid = (node.y0 + node.y1) / 2;
		let y = mid - target / 2;
		if (y < topBound) y = topBound;
		if (y + target > bottomBound) y = Math.max(topBound, bottomBound - target);
		const finalTop = Math.min(y, node.y0);
		const finalBottom = Math.max(y + target, node.y1);
		result.set(node.id, { y: finalTop, height: finalBottom - finalTop });
	}
	return result;
}
