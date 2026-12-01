// Pure grouping and share summary for Cash Flow's "Where the money came from" panel.

import { percentOf, sum } from '#lib/format/number.js';
import type { Amount, CashFlowReport } from '#lib/types.js';
import { GROUPS } from './names.js';

export type IncomeGroup = (typeof GROUPS)[number];
export type IncomeSource = CashFlowReport['sources'][number];

export interface IncomeGroupSummary {
	group: IncomeGroup;
	sources: IncomeSource[];
	total: Amount;
	/** Whole-percent share of aggregate income across all groups; null when aggregate <= 0. */
	share: Amount | null;
}

/** Group `sources` in `GROUPS` order (Work → Investments → Other), omitting empty groups,
 * summing each group's exact total, and computing its whole-percent share of all income. */
export function summarizeIncomeGroups(sources: readonly IncomeSource[]): IncomeGroupSummary[] {
	const populated = GROUPS.map((group) => {
		const items = sources.filter((source) => source.group === group);
		return { group, sources: items, total: sum(items.map((source) => source.total)) };
	}).filter((entry) => entry.sources.length > 0);

	const all = sum(populated.map((entry) => entry.total));
	return populated.map((entry) => ({
		...entry,
		share: percentOf(entry.total, all, 0)
	}));
}
