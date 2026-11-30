// Sankey graph builder for the cash flow diagram.

import { incomeGroupName } from '#lib/design/data.js';
import { approximate } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { CashFlowReport } from '#lib/types.js';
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

/** Build the Sankey graph for a cash flow report without mutating the input report. */
export function buildFlowGraph(
	report: CashFlowReport,
	colors: ReadonlyMap<string, string>
): FlowGraph {
	const earned = new Map<string, number>();
	// A source can lose money (trading): it counts against its group, which is drawn only
	// when it comes to more than nothing.
	for (const source of report.sources) {
		earned.set(source.group, (earned.get(source.group) ?? 0) + approximate(source.total));
	}
	for (const [group, value] of earned) earned.set(group, Math.max(0, value));
	const spent = report.categories.map((c) => ({
		name: c.name,
		value: Math.max(0, approximate(c.spent))
	}));
	const rest = spent.slice(SHOWN).reduce((sum, c) => sum + c.value, 0);
	const outs = [
		...spent.slice(0, SHOWN),
		...(rest > 0 ? [{ name: OTHERS, value: rest }] : [])
	].filter((c) => c.value > 0);
	const income = [...earned.values()].reduce((sum, v) => sum + v, 0);
	const out = outs.reduce((sum, c) => sum + c.value, 0);
	// What was saved is the lead's figure: income less spending once paid back.
	const saved = approximate(report.totals?.saved ?? '0');
	const nodes: FlowNode[] = [
		...GROUPS.filter((g) => (earned.get(g) ?? 0) > 0).map((g) => ({
			id: g,
			label: incomeGroupName(g),
			fill: incomeColor(g)
		})),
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
		...GROUPS.filter((g) => (earned.get(g) ?? 0) > 0).map((g) => ({
			source: g,
			target: FLOW_IN,
			value: earned.get(g)!
		})),
		...(out > income ? [{ source: FLOW_DRAWN, target: FLOW_IN, value: out - income }] : []),
		...outs.map((c) => ({ source: FLOW_IN, target: c.name, value: c.value })),
		...(saved > 0 ? [{ source: FLOW_IN, target: FLOW_SAVED, value: saved }] : [])
	];
	return { nodes, links };
}
