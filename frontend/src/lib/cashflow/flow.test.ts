import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { approximate, difference, sum } from '#lib/format/number.js';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashFlowReport } from '#lib/types.js';
import {
	buildFlowDetails,
	buildFlowGraph,
	buildFlowView,
	fitFlowNodeLabel,
	FLOW_DRAWN,
	FLOW_IN,
	FLOW_PAID_BACK,
	FLOW_REFUNDS,
	FLOW_SAVED,
	flowIncludesLine,
	flowLabelPlacement,
	flowLinkFocusId,
	flowNodeHitBoxes,
	flowNodeTarget,
	flowScrollCueState,
	placeFlowTooltip,
	resolveFlowHighlight,
	workLeafColor
} from './flow.js';
import { OTHERS, partColors } from './names.js';

type Category = CashFlowReport['categories'][number];
type Source = CashFlowReport['sources'][number];

function category(name: string, spent: string): Category {
	return {
		name,
		count: 1,
		spent,
		share: null,
		monthly: spent,
		usual: null,
		year_before: null,
		leaves: []
	};
}

function source(group: string, name: string, total: string): Source {
	return { group, name, count: 1, total, monthly: total, usual: null, year_before: null };
}

/** Both sides of the hub carry the same total: in the drawn values, and exactly in the hover
 * amounts; Saved and From savings never both appear; every node is labelled and linked. */
function expectBalanced(report: CashFlowReport): void {
	const graph = buildFlowGraph(report, partColors(report.parts));
	const into = graph.links.filter((l) => l.target === FLOW_IN);
	const out = graph.links.filter((l) => l.source === FLOW_IN);
	const drawn = (links: typeof into) => links.reduce((total, l) => total + l.value, 0);
	expect(drawn(into)).toBeCloseTo(drawn(out), 6);
	expect(graph.links.every((l) => l.value > 0)).toBe(true);
	const ids = graph.nodes.map((n) => n.id);
	expect(ids.includes(FLOW_SAVED) && ids.includes(FLOW_DRAWN)).toBe(false);
	expect(graph.nodes.every((n) => n.label.trim().length > 0)).toBe(true);
	expect(
		graph.nodes.every((n) => graph.links.some((l) => l.source === n.id || l.target === n.id))
	).toBe(true);

	const details = buildFlowDetails(report);
	const exact = (ends: string[]) => sum(ends.map((id) => details.get(id)?.amount ?? 'missing'));
	const hub = details.get(FLOW_IN)?.amount ?? 'missing';
	expect(approximate(difference(exact(into.map((l) => l.source)), hub))).toBe(0);
	expect(approximate(difference(exact(out.map((l) => l.target)), hub))).toBe(0);
	expect([...details.keys()].sort()).toEqual([...ids].sort());
}

function makeReport(overrides: Partial<CashFlowReport> = {}): CashFlowReport {
	return {
		currency: 'CHF',
		totals: {
			income: '8000.00',
			spent: '3000.00',
			saved: '5000.00',
			rate: '62.500',
			from_work: '75.000',
			work: '6000.00',
			rate_salary: '83.333'
		},
		year_before: null,
		periods: [],
		parts: ['Housing', 'Groceries'],
		months: 3,
		paid_back: '0.00',
		categories: [
			{
				name: 'Housing',
				count: 3,
				spent: '2100.00',
				share: '70.0',
				monthly: '700.00',
				usual: null,
				year_before: null,
				leaves: []
			},
			{
				name: 'Groceries',
				count: 12,
				spent: '900.00',
				share: '30.0',
				monthly: '300.00',
				usual: null,
				year_before: null,
				leaves: []
			}
		],
		merchants: [],
		other_merchants: { count: 0, spent: '0.00' },
		sources: [
			{
				group: 'Work',
				name: 'Salary',
				count: 3,
				total: '6000.00',
				monthly: '2000.00',
				usual: null,
				year_before: null
			},
			{
				group: 'Investments',
				name: 'Dividends',
				count: 2,
				total: '2000.00',
				monthly: '666.67',
				usual: null,
				year_before: null
			}
		],
		through: '2026-09-30',
		paid_by: null,
		...overrides
	};
}

describe('Cash Flow Sankey graph builder', () => {
	it('produces fresh updated nodes and links across Household and member reports without mutating inputs', () => {
		const household = makeReport();
		const member = makeReport({
			currency: 'EUR',
			totals: {
				income: '2500.00',
				spent: '200.00',
				saved: '2300.00',
				rate: '92.000',
				from_work: '100.000',
				work: '2500.00',
				rate_salary: '92.000'
			},
			parts: ['Banking'],
			categories: [
				{
					name: 'Banking',
					count: 4,
					spent: '200.00',
					share: '100.0',
					monthly: '66.67',
					usual: null,
					year_before: null,
					leaves: []
				}
			],
			sources: [
				{
					group: 'Work',
					name: 'Salary',
					count: 2,
					total: '2500.00',
					monthly: '1250.00',
					usual: null,
					year_before: null
				}
			]
		});
		const householdBefore = structuredClone(household);

		const householdGraph = buildFlowGraph(household, partColors(household.parts));
		const householdView = buildFlowView(household, partColors(household.parts));
		expect(householdView.graph).toEqual(householdGraph);
		expect(householdView.details).toEqual(buildFlowDetails(household));
		const memberGraph = buildFlowGraph(member, partColors(member.parts));

		expect(household).toEqual(householdBefore);
		expect(householdGraph).not.toBe(memberGraph);
		expect(householdGraph.nodes.map((node) => node.id)).toEqual([
			'Salary',
			'Investments',
			FLOW_IN,
			'Housing',
			'Groceries',
			FLOW_SAVED
		]);
		expect(memberGraph.nodes.map((node) => node.id)).toEqual([
			'Salary',
			FLOW_IN,
			'Banking',
			FLOW_SAVED
		]);
		expect(memberGraph.links).toEqual([
			{ source: 'Salary', target: FLOW_IN, value: 2500 },
			{ source: FLOW_IN, target: 'Banking', value: 200 },
			{ source: FLOW_IN, target: FLOW_SAVED, value: 2300 }
		]);
	});

	it('splits Work into direct Salary and RSU nodes with stepped gain shades while keeping Investments and Other grouped', () => {
		const report = makeReport({
			totals: {
				income: '10500.00',
				spent: '3000.00',
				saved: '7500.00',
				rate: '71.429',
				from_work: '57.143',
				work: '6000.00',
				rate_salary: '125.000'
			},
			sources: [
				{
					group: 'Work',
					name: 'Salary',
					count: 3,
					total: '6000.00',
					monthly: '2000.00',
					usual: null,
					year_before: null
				},
				{
					group: 'Work',
					name: 'RSU',
					count: 1,
					total: '2000.00',
					monthly: '666.67',
					usual: null,
					year_before: null
				},
				{
					group: 'Investments',
					name: 'Dividends',
					count: 2,
					total: '1200.00',
					monthly: '400.00',
					usual: null,
					year_before: null
				},
				{
					group: 'Investments',
					name: 'Interest',
					count: 2,
					total: '800.00',
					monthly: '266.67',
					usual: null,
					year_before: null
				},
				{
					group: 'Other',
					name: 'Refunds',
					count: 1,
					total: '500.00',
					monthly: '166.67',
					usual: null,
					year_before: null
				}
			]
		});

		const graph = buildFlowGraph(report, partColors(report.parts));
		expect(graph.nodes.map((node) => node.id)).toEqual([
			'Salary',
			'RSU',
			'Investments',
			'Other',
			FLOW_IN,
			'Housing',
			'Groceries',
			FLOW_SAVED
		]);
		expect(graph.nodes.find((n) => n.id === 'Salary')?.fill).toBe(
			'color-mix(in srgb, var(--gain) 100%, var(--surface-panel))'
		);
		expect(graph.nodes.find((n) => n.id === 'RSU')?.fill).toBe(
			'color-mix(in srgb, var(--gain) 82%, var(--surface-panel))'
		);
		expect(graph.nodes.find((n) => n.id === 'Investments')?.fill).toBe(
			'color-mix(in srgb, var(--gain) 65%, var(--surface-panel))'
		);
		expect(graph.nodes.find((n) => n.id === 'Other')?.fill).toBe(
			'color-mix(in srgb, var(--gain) 35%, var(--surface-panel))'
		);
		expect(graph.links).toEqual([
			{ source: 'Salary', target: FLOW_IN, value: 6000 },
			{ source: 'RSU', target: FLOW_IN, value: 2000 },
			{ source: 'Investments', target: FLOW_IN, value: 2000 },
			{ source: 'Other', target: FLOW_IN, value: 500 },
			{ source: FLOW_IN, target: 'Housing', value: 2100 },
			{ source: FLOW_IN, target: 'Groceries', value: 900 },
			{ source: FLOW_IN, target: FLOW_SAVED, value: 7500 }
		]);

		const details = buildFlowDetails(report);
		expect(details.has('Work')).toBe(false);
		expect(details.get('Salary')).toEqual({
			id: 'Salary',
			label: 'Salary',
			role: 'income',
			amount: '6000.00',
			pctOfIncome: '57.1',
			pctOfSpent: null,
			pctOfFlow: '57.1',
			includes: [],
			category: 'Salary'
		});
		expect(details.get('RSU')).toEqual({
			id: 'RSU',
			label: 'RSU',
			role: 'income',
			amount: '2000.00',
			pctOfIncome: '19.0',
			pctOfSpent: null,
			pctOfFlow: '19.0',
			includes: [],
			category: 'RSU'
		});
		expect(details.get('Investments')?.amount).toBe('2000.00');
		expect(details.get('Other')?.amount).toBe('500.00');
	});

	it('omits zero-value Work leaves, preserves extra Work leaves and ordering, and handles localized Stipendio', () => {
		const report = makeReport({
			sources: [
				{
					group: 'Work',
					name: 'RSU',
					count: 1,
					total: '4500.00',
					monthly: '1500.00',
					usual: null,
					year_before: null
				},
				{
					group: 'Work',
					name: 'Stipendio',
					count: 3,
					total: '3500.00',
					monthly: '1166.67',
					usual: null,
					year_before: null
				},
				{
					group: 'Work',
					name: 'Zero vest',
					count: 0,
					total: '0.00',
					monthly: '0.00',
					usual: '200.00',
					year_before: null
				},
				{
					group: 'Work',
					name: 'Bonus',
					count: 1,
					total: '500.00',
					monthly: '166.67',
					usual: null,
					year_before: null
				}
			]
		});

		const graph = buildFlowGraph(report, partColors(report.parts));
		const leftNodes = graph.nodes.filter((n) =>
			graph.links.some((l) => l.source === n.id && l.target === FLOW_IN)
		);
		expect(leftNodes.map((n) => n.id)).toEqual(['RSU', 'Stipendio', 'Bonus']);
		expect(leftNodes.map((n) => n.fill)).toEqual([
			'color-mix(in srgb, var(--gain) 82%, var(--surface-panel))',
			'color-mix(in srgb, var(--gain) 100%, var(--surface-panel))',
			workLeafColor('Bonus')
		]);

		const singleWork = makeReport({
			sources: [
				{
					group: 'Work',
					name: 'Salary',
					count: 0,
					total: '0.00',
					monthly: '0.00',
					usual: '2000.00',
					year_before: null
				},
				{
					group: 'Work',
					name: 'RSU',
					count: 1,
					total: '2000.00',
					monthly: '666.67',
					usual: null,
					year_before: null
				}
			]
		});
		const singleGraph = buildFlowGraph(singleWork, partColors(singleWork.parts));
		expect(singleGraph.nodes.find((n) => n.id === 'Salary')).toBeUndefined();
		expect(singleGraph.nodes.find((n) => n.id === 'RSU')?.fill).toBe(
			'color-mix(in srgb, var(--gain) 82%, var(--surface-panel))'
		);
		expect(workLeafColor('Bonus')).toBe(workLeafColor('  bonus '));
	});

	it('adds a From savings node when spending exceeds income and omits Saved', () => {
		const deficit = makeReport({
			totals: {
				income: '1000.00',
				spent: '1600.00',
				saved: '-600.00',
				rate: '-60.000',
				from_work: '100.000',
				work: '1000.00',
				rate_salary: '-60.000'
			},
			parts: ['Travel'],
			categories: [
				{
					name: 'Travel',
					count: 2,
					spent: '1600.00',
					share: '100.0',
					monthly: '800.00',
					usual: null,
					year_before: null,
					leaves: []
				}
			],
			sources: [
				{
					group: 'Work',
					name: 'Salary',
					count: 1,
					total: '1000.00',
					monthly: '1000.00',
					usual: null,
					year_before: null
				}
			]
		});

		const graph = buildFlowGraph(deficit, partColors(deficit.parts));
		expect(graph.nodes.map((node) => node.id)).toEqual(['Salary', FLOW_DRAWN, FLOW_IN, 'Travel']);
		expect(graph.links).toEqual([
			{ source: 'Salary', target: FLOW_IN, value: 1000 },
			{ source: FLOW_DRAWN, target: FLOW_IN, value: 600 },
			{ source: FLOW_IN, target: 'Travel', value: 1600 }
		]);
	});

	it('rolls categories without a colour into Others and draws a losing income group on the right', () => {
		const categories = Array.from({ length: 10 }, (_, idx) => ({
			name: `Cat ${idx + 1}`,
			count: 1,
			spent: String((10 - idx) * 100),
			share: '10.0',
			monthly: '100.00',
			usual: null,
			year_before: null,
			leaves: []
		}));
		const report = makeReport({
			parts: [...categories.slice(0, 8).map((c) => c.name), OTHERS],
			categories,
			sources: [
				{
					group: 'Work',
					name: 'Salary',
					count: 1,
					total: '6000.00',
					monthly: '2000.00',
					usual: null,
					year_before: null
				},
				{
					group: 'Investments',
					name: 'Trading',
					count: 1,
					total: '-400.00',
					monthly: '-133.33',
					usual: null,
					year_before: null
				}
			],
			totals: {
				income: '5600.00',
				spent: '5500.00',
				saved: '100.00',
				rate: '1.800',
				from_work: '100.000',
				work: '6000.00',
				rate_salary: '1.667'
			}
		});

		const graph = buildFlowGraph(report, partColors(report.parts));
		expect(graph.nodes.map((node) => node.id)).not.toContain('Investments');
		expect(graph.nodes.map((node) => node.id)).toContain(OTHERS);
		expect(graph.links.find((link) => link.target === OTHERS)?.value).toBe(300);
		expect(graph.links.find((link) => link.target === 'loss:Investments')?.value).toBe(400);
		expect(graph.nodes.find((node) => node.id === 'loss:Investments')?.label).toBe(
			'Investments (loss)'
		);
		expect(graph.links.find((link) => link.target === FLOW_SAVED)?.value).toBe(100);
		expectBalanced(report);
	});

	it('returns empty links when a report has no income or spending', () => {
		const empty = makeReport({
			totals: null,
			parts: [],
			categories: [],
			sources: []
		});
		const graph = buildFlowGraph(empty, new Map());
		expect(graph.links).toEqual([]);
	});

	it('updates localized node labels when language switches between EN and IT', () => {
		const report = makeReport({
			totals: {
				income: '1000.00',
				spent: '1500.00',
				saved: '-500.00',
				rate: '-50.000',
				from_work: '100.000',
				work: '1000.00',
				rate_salary: '-50.000'
			},
			parts: [OTHERS],
			categories: [
				{
					name: OTHERS,
					count: 1,
					spent: '1500.00',
					share: '100.0',
					monthly: '500.00',
					usual: null,
					year_before: null,
					leaves: []
				}
			],
			sources: [
				{
					group: 'Work',
					name: 'Salary',
					count: 1,
					total: '1000.00',
					monthly: '1000.00',
					usual: null,
					year_before: null
				}
			]
		});
		const colors = partColors(report.parts);
		const enLabels = buildFlowGraph(report, colors).nodes.map((n) => n.label);
		setLanguage('it');
		try {
			const itLabels = buildFlowGraph(report, colors).nodes.map((n) => n.label);
			expect(itLabels).not.toEqual(enLabels);
			expect(itLabels).toContain('Altro');
			expect(itLabels).toContain('Entrate');
			expect(itLabels).toContain('Dai risparmi');
		} finally {
			setLanguage('en');
		}
	});
});

describe('Cash Flow Sankey hover details, highlight, and tooltip placement', () => {
	it('computes exact amounts and percentages for a surplus report', () => {
		const report = makeReport();
		const details = buildFlowDetails(report);

		expect(details.get('Salary')).toEqual({
			id: 'Salary',
			label: 'Salary',
			role: 'income',
			amount: '6000.00',
			pctOfIncome: '75.0',
			pctOfSpent: null,
			pctOfFlow: '75.0',
			includes: [],
			category: 'Salary'
		});
		expect(details.get('Investments')).toEqual({
			id: 'Investments',
			label: 'Investments',
			role: 'income',
			amount: '2000.00',
			pctOfIncome: '25.0',
			pctOfSpent: null,
			pctOfFlow: '25.0',
			includes: [],
			category: 'Dividends'
		});
		expect(details.get(FLOW_IN)).toEqual({
			id: FLOW_IN,
			label: 'Came in',
			role: 'hub',
			amount: '8000.00',
			pctOfIncome: '100.0',
			pctOfSpent: null,
			pctOfFlow: '100.0',
			includes: [],
			category: null
		});
		expect(details.get('Housing')).toEqual({
			id: 'Housing',
			label: 'Housing',
			role: 'expense',
			amount: '2100.00',
			pctOfIncome: '26.2',
			pctOfSpent: '70.0',
			pctOfFlow: '26.2',
			includes: [],
			category: 'Housing'
		});
		expect(details.get('Groceries')).toEqual({
			id: 'Groceries',
			label: 'Groceries',
			role: 'expense',
			amount: '900.00',
			pctOfIncome: '11.2',
			pctOfSpent: '30.0',
			pctOfFlow: '11.2',
			includes: [],
			category: 'Groceries'
		});
		expect(details.get(FLOW_SAVED)).toEqual({
			id: FLOW_SAVED,
			label: 'Saved',
			role: 'saved',
			amount: '5000.00',
			pctOfIncome: '62.5',
			pctOfSpent: null,
			pctOfFlow: '62.5',
			includes: [],
			category: null
		});
		expect(details.has(FLOW_DRAWN)).toBe(false);
	});

	it('handles deficit reports with From savings and omits Saved', () => {
		const deficit = makeReport({
			totals: {
				income: '1000.00',
				spent: '1600.00',
				saved: '-600.00',
				rate: '-60.000',
				from_work: '100.000',
				work: '1000.00',
				rate_salary: '-60.000'
			},
			parts: ['Travel'],
			categories: [
				{
					name: 'Travel',
					count: 2,
					spent: '1600.00',
					share: '100.0',
					monthly: '800.00',
					usual: null,
					year_before: null,
					leaves: []
				}
			],
			sources: [
				{
					group: 'Work',
					name: 'Salary',
					count: 1,
					total: '1000.00',
					monthly: '1000.00',
					usual: null,
					year_before: null
				}
			]
		});

		const details = buildFlowDetails(deficit);
		expect(details.has(FLOW_SAVED)).toBe(false);
		expect(details.get(FLOW_DRAWN)).toEqual({
			id: FLOW_DRAWN,
			label: 'From savings',
			role: 'drawn',
			amount: '600.00',
			pctOfIncome: null,
			pctOfSpent: null,
			pctOfFlow: '37.5',
			includes: [],
			category: null
		});
		expect(details.get(FLOW_IN)).toEqual({
			id: FLOW_IN,
			label: 'Came in',
			role: 'hub',
			amount: '1600.00',
			pctOfIncome: null,
			pctOfSpent: null,
			pctOfFlow: '100.0',
			includes: [],
			category: null
		});
		expect(details.get('Salary')?.pctOfIncome).toBe('100.0');
		expect(details.get('Salary')?.pctOfFlow).toBe('62.5');
		expect(details.get('Travel')?.pctOfSpent).toBe('100.0');
		expect(details.get('Travel')?.pctOfIncome).toBe('160.0');
	});

	it('omits pctOfIncome on expenses when income is zero', () => {
		const spendingOnly = makeReport({
			totals: {
				income: '0.00',
				spent: '500.00',
				saved: '-500.00',
				rate: null,
				from_work: null,
				work: '0.00',
				rate_salary: null
			},
			parts: ['Groceries'],
			categories: [
				{
					name: 'Groceries',
					count: 5,
					spent: '500.00',
					share: '100.0',
					monthly: '250.00',
					usual: null,
					year_before: null,
					leaves: []
				}
			],
			sources: []
		});

		const details = buildFlowDetails(spendingOnly);
		expect(details.get(FLOW_DRAWN)?.pctOfFlow).toBe('100.0');
		expect(details.get('Groceries')?.pctOfSpent).toBe('100.0');
		expect(details.get('Groceries')?.pctOfIncome).toBeNull();
	});

	it('keeps exact cents across Others rollups and losing income groups', () => {
		const categories = Array.from({ length: 10 }, (_, idx) => ({
			name: `Cat ${idx + 1}`,
			count: 1,
			spent: `${(10 - idx) * 100}.15`,
			share: '10.0',
			monthly: '100.00',
			usual: null,
			year_before: null,
			leaves: []
		}));
		const report = makeReport({
			parts: [...categories.slice(0, 8).map((c) => c.name), OTHERS],
			categories,
			sources: [
				{
					group: 'Work',
					name: 'Salary',
					count: 1,
					total: '6000.40',
					monthly: '2000.13',
					usual: null,
					year_before: null
				},
				{
					group: 'Investments',
					name: 'Trading',
					count: 1,
					total: '-400.40',
					monthly: '-133.47',
					usual: null,
					year_before: null
				}
			],
			totals: {
				income: '5600.00',
				spent: '5501.50',
				saved: '98.50',
				rate: '1.759',
				from_work: '100.000',
				work: '6000.40',
				rate_salary: '1.642'
			}
		});

		const details = buildFlowDetails(report);
		// Trading lost more than the group made: it goes out on the right, and Saved is the lead's.
		expect(details.has('Investments')).toBe(false);
		expect(details.get('loss:Investments')?.amount).toBe('400.40');
		expect(details.get('loss:Investments')?.pctOfIncome).toBeNull();
		expect(details.get(OTHERS)?.includes).toEqual(['Cat 9', 'Cat 10']);
		expect(details.get('Salary')?.amount).toBe('6000.40');
		expect(details.get('Salary')?.pctOfIncome).toBe('100.0');
		expect(details.get(FLOW_SAVED)?.amount).toBe('98.50');
		expect(details.get(FLOW_SAVED)?.pctOfIncome).toBe('1.8');
		// Categories 9 (200.15) + 10 (100.15) = 300.30 exactly.
		expect(details.get(OTHERS)?.amount).toBe('300.30');
		expect(details.get(OTHERS)?.pctOfSpent).toBe('5.5');
		expect(details.get(OTHERS)?.pctOfIncome).toBe('5.4');
	});

	it('draws what was paid back on the left so the hub closes on the lead’s Saved', () => {
		const report = makeReport({
			paid_back: '400.00',
			totals: {
				income: '8000.00',
				spent: '2600.00',
				saved: '5400.00',
				rate: '67.500',
				from_work: '75.000',
				work: '6000.00',
				rate_salary: '90.000'
			}
		});
		expectBalanced(report);
		const details = buildFlowDetails(report);
		expect(details.get(FLOW_PAID_BACK)).toEqual({
			id: FLOW_PAID_BACK,
			label: 'Paid back',
			role: 'paidBack',
			amount: '400.00',
			pctOfIncome: null,
			pctOfSpent: null,
			pctOfFlow: '4.8',
			includes: [],
			category: null
		});
		expect(details.get(FLOW_IN)?.amount).toBe('8400.00');
		expect(details.get(FLOW_IN)?.pctOfIncome).toBeNull();
		expect(details.get('Salary')?.pctOfIncome).toBe('75.0');
		expect(details.get('Salary')?.pctOfFlow).toBe('71.4');
		expect(details.get(FLOW_SAVED)?.amount).toBe('5400.00');
		expect(details.get(FLOW_SAVED)?.pctOfIncome).toBe('67.5');
	});

	it('falls back to drawing refunds on the left when there is no Others band to absorb them', () => {
		const report = makeReport({
			parts: ['Housing', 'Gifts', 'Groceries'],
			categories: [
				category('Housing', '2100.00'),
				category('Groceries', '900.00'),
				category('Gifts', '-150.25')
			],
			totals: {
				income: '8000.00',
				spent: '2849.75',
				saved: '5150.25',
				rate: '64.378',
				from_work: '75.000',
				work: '6000.00',
				rate_salary: '85.837'
			}
		});
		expectBalanced(report);
		const details = buildFlowDetails(report);
		expect(details.get(FLOW_REFUNDS)).toMatchObject({
			role: 'refunds',
			label: 'Refunded spending',
			amount: '150.25',
			includes: ['Gifts'],
			category: 'Gifts'
		});
		expect(details.has('Gifts')).toBe(false);
		expect(details.get(FLOW_SAVED)?.amount).toBe('5150.25');
		expect(details.get(FLOW_IN)?.amount).toBe('8150.25');
		expect(details.get('Housing')?.pctOfSpent).toBe('70.0');
	});

	it('folds net-negative spending categories into Others on the right when Others stays positive', () => {
		const report = makeReport({
			parts: ['Housing', 'Groceries', OTHERS],
			categories: [
				category('Housing', '2100.00'),
				category('Groceries', '900.00'),
				category('Subscriptions', '400.00'),
				category('Taxes', '-150.25')
			],
			totals: {
				income: '8000.00',
				spent: '3249.75',
				saved: '4750.25',
				rate: '59.378',
				from_work: '75.000',
				work: '6000.00',
				rate_salary: '79.171'
			}
		});
		expectBalanced(report);
		const details = buildFlowDetails(report);
		expect(details.has(FLOW_REFUNDS)).toBe(false);
		expect(details.has('Taxes')).toBe(false);
		expect(details.get(OTHERS)).toMatchObject({
			role: 'expense',
			amount: '249.75',
			includes: ['Subscriptions', 'Taxes'],
			category: null
		});
		expect(details.get(FLOW_IN)).toMatchObject({
			amount: '8000.00',
			pctOfIncome: '100.0'
		});
		expect(details.get(FLOW_SAVED)?.amount).toBe('4750.25');
	});

	it('omits both Others and Refunded spending when Others and negative categories cancel to zero', () => {
		const report = makeReport({
			parts: ['Housing', 'Groceries', OTHERS],
			categories: [
				category('Housing', '2100.00'),
				category('Groceries', '900.00'),
				category('Hobbies', '120.00'),
				category('Gifts', '-120.00')
			],
			totals: {
				income: '8000.00',
				spent: '3000.00',
				saved: '5000.00',
				rate: '62.500',
				from_work: '75.000',
				work: '6000.00',
				rate_salary: '83.333'
			}
		});
		expectBalanced(report);
		const details = buildFlowDetails(report);
		expect(details.has(OTHERS)).toBe(false);
		expect(details.has(FLOW_REFUNDS)).toBe(false);
		expect(details.get(FLOW_IN)).toMatchObject({
			amount: '8000.00',
			pctOfIncome: '100.0'
		});
		expect(details.get(FLOW_SAVED)?.amount).toBe('5000.00');
	});

	it('falls back to Refunded spending on the left when negative categories exceed Others', () => {
		const report = makeReport({
			parts: ['Housing', 'Groceries', OTHERS],
			categories: [
				category('Housing', '2100.00'),
				category('Groceries', '900.00'),
				category('Hobbies', '50.00'),
				category('Travel', '-200.00')
			],
			totals: {
				income: '8000.00',
				spent: '2850.00',
				saved: '5150.00',
				rate: '64.375',
				from_work: '75.000',
				work: '6000.00',
				rate_salary: '85.833'
			}
		});
		expectBalanced(report);
		const details = buildFlowDetails(report);
		expect(details.get(OTHERS)).toMatchObject({
			role: 'expense',
			amount: '50.00',
			includes: ['Hobbies'],
			category: 'Hobbies'
		});
		expect(details.get(FLOW_REFUNDS)).toMatchObject({
			role: 'refunds',
			amount: '200.00',
			includes: ['Travel'],
			category: 'Travel'
		});
		expect(details.get(FLOW_IN)?.amount).toBe('8200.00');
		expect(details.get(FLOW_SAVED)?.amount).toBe('5150.00');
	});

	it('draws a group that lost money on the right, so what came in still closes', () => {
		const report = makeReport({
			sources: [
				source('Work', 'Salary', '6000.00'),
				source('Investments', 'Dividends', '2000.00'),
				source('Other', 'Lottery', '50.00'),
				source('Other', 'Fees', '-300.00')
			],
			totals: {
				income: '7750.00',
				spent: '3000.00',
				saved: '4750.00',
				rate: '61.290',
				from_work: '77.419',
				work: '6000.00',
				rate_salary: '79.167'
			}
		});
		expectBalanced(report);
		const details = buildFlowDetails(report);
		expect(details.get('loss:Other')).toMatchObject({ role: 'loss', amount: '250.00' });
		expect(details.get(FLOW_SAVED)?.amount).toBe('4750.00');
		expect(details.get(FLOW_IN)?.amount).toBe('8000.00');
	});

	it('draws a Work leaf that came to less than nothing on the right', () => {
		const report = makeReport({
			sources: [source('Work', 'Salary', '6000.00'), source('Work', 'Bonus', '-80.00')]
		});
		expectBalanced(report);
		const graph = buildFlowGraph(report, partColors(report.parts));
		expect(graph.links).toContainEqual({ source: FLOW_IN, target: 'loss:Bonus', value: 80 });
	});

	it('closes a deficit month with paid back, refunds and a loss, never drawing Saved', () => {
		const report = makeReport({
			paid_back: '120.00',
			parts: ['Travel', 'Housing'],
			categories: [
				category('Travel', '2500.00'),
				category('Housing', '1400.00'),
				category('Gifts', '-30.00')
			],
			sources: [source('Work', 'Salary', '3000.00'), source('Investments', 'Trading', '-200.00')],
			totals: {
				income: '2800.00',
				spent: '3750.00',
				saved: '-950.00',
				rate: '-33.929',
				from_work: '100.000',
				work: '3000.00',
				rate_salary: '-31.667'
			}
		});
		expectBalanced(report);
		const graph = buildFlowGraph(report, partColors(report.parts));
		expect(graph.nodes.map((n) => n.id)).toEqual([
			'Salary',
			FLOW_PAID_BACK,
			FLOW_REFUNDS,
			FLOW_DRAWN,
			FLOW_IN,
			'Travel',
			'Housing',
			'loss:Investments'
		]);
		const details = buildFlowDetails(report);
		// 2500 + 1400 + 200 went out; 3000 + 120 + 30 came in: 950 from savings, the lead's figure.
		expect(details.get(FLOW_DRAWN)?.amount).toBe('950.00');
		expect(details.get(FLOW_IN)?.amount).toBe('4100.00');
		expect(details.get(FLOW_DRAWN)?.pctOfFlow).toBe('23.2');
	});

	it('balances when everything came back and nothing was earned', () => {
		const report = makeReport({
			paid_back: '500.00',
			parts: ['Housing'],
			categories: [category('Housing', '300.00')],
			sources: [],
			totals: null
		});
		expectBalanced(report);
		const details = buildFlowDetails(report);
		expect(details.get(FLOW_SAVED)?.amount).toBe('200.00');
		expect(details.get(FLOW_SAVED)?.pctOfIncome).toBeNull();
		expect(details.get(FLOW_IN)?.pctOfIncome).toBeNull();
	});

	it('merges thin and uncoloured categories into Others, which names them on hover', () => {
		const report = makeReport({
			parts: ['Housing', 'Groceries', 'Banking', OTHERS],
			categories: [
				category('Housing', '2100.00'),
				category('Groceries', '900.00'),
				category('Banking', '40.00'),
				category('Hobbies', '300.00'),
				category('Books', '20.00')
			],
			totals: {
				income: '8000.00',
				spent: '3360.00',
				saved: '4640.00',
				rate: '58.000',
				from_work: '75.000',
				work: '6000.00',
				rate_salary: '77.333'
			}
		});
		expectBalanced(report);
		const graph = buildFlowGraph(report, partColors(report.parts));
		expect(graph.nodes.map((n) => n.id)).toEqual([
			'Salary',
			'Investments',
			FLOW_IN,
			'Housing',
			'Groceries',
			OTHERS,
			FLOW_SAVED
		]);
		const others = buildFlowDetails(report).get(OTHERS);
		expect(others?.amount).toBe('360.00');
		expect(others?.includes).toEqual(['Banking', 'Hobbies', 'Books']);
		expect(flowIncludesLine(others?.includes ?? [])).toBe('Includes Banking, Hobbies and Books');
		expect(flowIncludesLine(['A', 'B', 'C', 'D', 'E'])).toBe('Includes A, B, C and 2 more');
		expect(flowIncludesLine([])).toBeNull();
	});

	it('names the one category behind a band, and none for a band of several', () => {
		const categoryOf = (report: CashFlowReport) =>
			Object.fromEntries([...buildFlowDetails(report)].map(([id, d]) => [id, d.category]));
		const merged = makeReport({
			paid_back: '120.00',
			parts: ['Travel', OTHERS],
			categories: [
				category('Travel', '2500.00'),
				category('Hobbies', '30.00'),
				category('Books', '20.00'),
				category('Gifts', '-60.00'),
				category('Toys', '-10.00')
			],
			sources: [
				source('Work', 'Salary', '3000.00'),
				source('Work', 'Bonus', '-80.00'),
				source('Investments', 'Dividends', '400.00'),
				source('Investments', 'Trading', '100.00'),
				source('Other', 'Lottery', '-60.00')
			]
		});
		expect(categoryOf(merged)).toEqual({
			Salary: 'Salary',
			Investments: null,
			[FLOW_PAID_BACK]: null,
			[FLOW_REFUNDS]: null,
			[FLOW_IN]: null,
			Travel: 'Travel',
			[OTHERS]: null,
			'loss:Bonus': 'Bonus',
			'loss:Other': 'Lottery',
			[FLOW_SAVED]: null
		});

		const folded = makeReport({
			parts: ['Housing', OTHERS],
			categories: [
				category('Housing', '2100.00'),
				category('Hobbies', '300.00'),
				category('Gifts', '-30.00')
			]
		});
		const foldedDetails = buildFlowDetails(folded);
		expect(foldedDetails.get(OTHERS)).toMatchObject({
			amount: '270.00',
			includes: ['Hobbies', 'Gifts'],
			category: null
		});
		expect(foldedDetails.has(FLOW_REFUNDS)).toBe(false);

		const single = makeReport({
			parts: ['Housing', OTHERS],
			categories: [
				category('Housing', '2100.00'),
				category('Hobbies', '30.00'),
				category('Gifts', '-150.00')
			]
		});
		const details = buildFlowDetails(single);
		expect(details.get(OTHERS)?.category).toBe('Hobbies');
		expect(details.get(FLOW_REFUNDS)?.category).toBe('Gifts');
		expect(details.get('Investments')?.category).toBe('Dividends');
	});

	it('places the hub label above the hub, clear of the bands on either side', () => {
		const hub = flowLabelPlacement({ x0: 300, x1: 312, y0: 22, y1: 340, side: 'hub' });
		expect(hub).toEqual({ x: 306, y: 16, anchor: 'middle', dy: '0' });
		expect(hub.y).toBeLessThan(22);
		expect(flowLabelPlacement({ x0: 120, x1: 132, y0: 40, y1: 60, side: 'left' })).toEqual({
			x: 114,
			y: 50,
			anchor: 'end',
			dy: '0.35em'
		});
		expect(flowLabelPlacement({ x0: 500, x1: 512, y0: 40, y1: 60, side: 'right' })).toEqual({
			x: 518,
			y: 50,
			anchor: 'start',
			dy: '0.35em'
		});
	});

	it('resolves highlighted nodes and links for outer nodes, links, and the center hub', () => {
		const report = makeReport();
		const graph = buildFlowGraph(report, partColors(report.parts));

		expect(resolveFlowHighlight(null, graph).activeId).toBeNull();
		expect(resolveFlowHighlight('Unknown', graph).activeId).toBeNull();

		expect(flowLinkFocusId('Salary', FLOW_IN)).toBe('Salary');
		expect(flowLinkFocusId(FLOW_IN, 'Housing')).toBe('Housing');

		const incomeHit = resolveFlowHighlight('Salary', graph);
		expect(incomeHit.activeId).toBe('Salary');
		expect([...incomeHit.nodes]).toEqual(['Salary', FLOW_IN]);
		expect([...incomeHit.links]).toEqual([`Salary->${FLOW_IN}`]);

		const expenseHit = resolveFlowHighlight('Housing', graph);
		expect([...expenseHit.nodes].sort()).toEqual(['Housing', FLOW_IN].sort());
		expect([...expenseHit.links]).toEqual([`${FLOW_IN}->Housing`]);

		const hubHit = resolveFlowHighlight(FLOW_IN, graph);
		expect(hubHit.nodes.size).toBe(graph.nodes.length);
		expect(hubHit.links.size).toBe(graph.links.length);
	});

	it('places tooltips on the inward side of nodes and clamps inside container bounds', () => {
		const bounds = {
			containerWidth: 640,
			containerHeight: 340,
			tooltipWidth: 180,
			tooltipHeight: 80
		};

		// Left column: placed to the right of x1 (inward).
		expect(placeFlowTooltip({ x0: 120, x1: 128, midY: 170, side: 'left' }, bounds)).toEqual({
			left: 140,
			top: 130
		});

		// Right column: placed to the left of x0 (inward).
		expect(placeFlowTooltip({ x0: 492, x1: 500, midY: 170, side: 'right' }, bounds)).toEqual({
			left: 300,
			top: 130
		});

		// Center hub: placed to the left of x0, clear of the bands going out to the right (the
		// `Came in` label sits above the hub, see flowLabelPlacement).
		expect(placeFlowTooltip({ x0: 306, x1: 314, midY: 170, side: 'hub' }, bounds)).toEqual({
			left: 114,
			top: 130
		});

		// Clamped at top, bottom, and narrow left/right edges.
		expect(placeFlowTooltip({ x0: 120, x1: 128, midY: 8, side: 'left' }, bounds)).toEqual({
			left: 140,
			top: 8
		});
		expect(placeFlowTooltip({ x0: 492, x1: 500, midY: 335, side: 'right' }, bounds)).toEqual({
			left: 300,
			top: 252
		});
		expect(placeFlowTooltip({ x0: 80, x1: 88, midY: 170, side: 'hub' }, bounds)).toEqual({
			left: 8,
			top: 130
		});
	});
});

describe('Cash Flow reactive component guards', () => {
	it('maps single-category Sankey nodes to their SidePanel target side and ignores merged nodes', () => {
		expect(flowNodeTarget({ category: 'Salary', role: 'income' })).toEqual({
			category: 'Salary',
			side: 'income'
		});
		expect(flowNodeTarget({ category: 'Trading', role: 'loss' })).toEqual({
			category: 'Trading',
			side: 'income'
		});
		expect(flowNodeTarget({ category: 'Home', role: 'expense' })).toEqual({
			category: 'Home',
			side: 'expenses'
		});
		expect(flowNodeTarget({ category: 'Gifts', role: 'refunds' })).toEqual({
			category: 'Gifts',
			side: 'expenses'
		});
		expect(flowNodeTarget({ category: null, role: 'expense' })).toBeNull();
		expect(flowNodeTarget({ category: null, role: 'saved' })).toBeNull();
		expect(flowNodeTarget({ category: null, role: 'drawn' })).toBeNull();
		expect(flowNodeTarget({ category: null, role: 'paidBack' })).toBeNull();
		expect(flowNodeTarget({ category: null, role: 'hub' })).toBeNull();
		expect(flowNodeTarget(null)).toBeNull();
		expect(flowNodeTarget(undefined)).toBeNull();
	});

	it('re-keys LayerChart Sankey on graph changes and keeps SidePanel, a11y & export contracts', () => {
		const source = readFileSync(new URL('./Flow.svelte', import.meta.url), 'utf8');
		expect(source).toContain('buildFlowView(report, colors)');
		expect(source).not.toContain('buildFlowGraph(');
		expect(source).not.toContain('buildFlowDetails(');
		expect(source).toContain('{#key graph}');
		expect(source).toContain('`${link.source.id}->${link.target.id}`');
		expect(source).toContain('void report;');
		expect(source).toContain('void colors;');
		expect(source).toContain('hoveredId = null;');
		expect(source).toContain('pinnedId = null;');
		expect(source).toContain('focusedId = null;');
		expect(source).toContain('sankeyLayout = null;');
		expect(source).toContain('role="button"');
		expect(source).toContain("aria-haspopup={target ? 'dialog' : undefined}");
		expect(source).toContain('aria-expanded={target ? isExpanded : undefined}');
		expect(source).toContain('aria-pressed={target ? undefined : pinnedId === node.id}');
		expect(source).toContain("data-sidepanel-trigger={target ? 'true' : undefined}");
		expect(source).toContain("data-sidepanel-trigger={bandTarget ? 'true' : undefined}");
		expect(source).toContain('use:registerNode={node.id}');
		expect(source).toContain('onclick={() => activateBand(focusId)}');
		expect(source).toContain('openTarget(id)');
		expect(source).not.toContain('goto(');
		expect(source).toContain('aria-live="polite"');
		expect(source).toContain("event.key === 'Escape'");
		expect(source).toContain('<Amount value={activeDetail.amount} currency={report.currency}');
		expect(source).toContain("t('cashflow.downloadFlowPngAria')");
		expect(source).toContain('fitFlowNodeLabel(');
		expect(source).toContain('flowNodeHitBoxes(');
		expect(source).toContain('data-flow-scroll-cue="right"');
		expect(source).toContain('data-flow-scroll-cue="left"');
		expect(source).toContain('overscroll-x-contain');
		expect(source).toContain('Math.max(16, link.width ?? 1)');
		expect(source).not.toContain('role="img"');
	});

	it('fits long outer Sankey labels cleanly inside padding bounds without altering short labels', () => {
		expect(fitFlowNodeLabel('Other', '74', 120)).toBe('Other');
		expect(fitFlowNodeLabel('Home', '2.2k', 136)).toBe('Home');
		expect(fitFlowNodeLabel('', '100', 120)).toBe('');

		const longItLoss = fitFlowNodeLabel('Investimenti (perdita)', '2.1k', 136);
		expect(longItLoss.endsWith('…')).toBe(true);
		expect(longItLoss.length).toBeLessThan('Investimenti (perdita)'.length);
		expect(longItLoss).not.toMatch(/\s…$/);

		const longItRefund = fitFlowNodeLabel('Spese rimborsate', '1.2k', 120);
		expect(longItRefund.endsWith('…')).toBe(true);
		expect(longItRefund.length).toBeLessThan('Spese rimborsate'.length);

		expect(fitFlowNodeLabel('Long label', '999.9k', 10)).toBe('…');
	});

	it('expands thin Sankey node hitboxes without overlapping adjacent nodes', () => {
		const boxes = flowNodeHitBoxes(
			[
				{ id: 'Home', y0: 0, y1: 70 },
				{ id: 'Eating out', y0: 82, y1: 85 },
				{ id: 'Others', y0: 97, y1: 102 },
				{ id: 'Saved', y0: 114, y1: 280 }
			],
			{ minY: 0, maxY: 312 }
		);

		expect(boxes.get('Home')).toEqual({ y: 0, height: 70 });
		expect(boxes.get('Saved')).toEqual({ y: 114, height: 166 });

		const eating = boxes.get('Eating out')!;
		const others = boxes.get('Others')!;
		expect(eating.height).toBeGreaterThan(3);
		expect(others.height).toBeGreaterThan(5);
		// Adjacent hitboxes never overlap or encroach on tall neighbors.
		expect(eating.y).toBeGreaterThanOrEqual(76);
		expect(eating.y + eating.height).toBeLessThanOrEqual(others.y);
		expect(others.y + others.height).toBeLessThanOrEqual(108);

		// Isolated thin node near the bottom expands up to the 44px touch target within bounds.
		const sparse = flowNodeHitBoxes([{ id: 'Refunds', y0: 290, y1: 294 }], {
			minY: 0,
			maxY: 312
		});
		expect(sparse.get('Refunds')!.height).toBe(44);
		expect(sparse.get('Refunds')!.y + sparse.get('Refunds')!.height).toBeLessThanOrEqual(312);
	});

	it('computes horizontal scroll cue visibility across desktop, mobile start, mid-scroll, and right end', () => {
		expect(flowScrollCueState(0, 800, 800)).toEqual({
			canScrollLeft: false,
			canScrollRight: false
		});
		expect(flowScrollCueState(0, 358, 576)).toEqual({
			canScrollLeft: false,
			canScrollRight: true
		});
		expect(flowScrollCueState(80, 358, 576)).toEqual({
			canScrollLeft: true,
			canScrollRight: true
		});
		expect(flowScrollCueState(218, 358, 576)).toEqual({
			canScrollLeft: true,
			canScrollRight: false
		});
	});

	it('resets local interaction state across owner, range, and currency switches', () => {
		const overTime = readFileSync(new URL('./OverTime.svelte', import.meta.url), 'utf8');
		expect(overTime).toContain('void periods;');
		expect(overTime).toContain('void colors;');
		expect(overTime).toContain('void currency;');
		expect(overTime).toContain('shown = null;');
		expect(overTime).toContain('Math.max(0, width - LEFT - RIGHT)');

		const spending = readFileSync(new URL('./Spending.svelte', import.meta.url), 'utf8');
		expect(spending).toContain('void report;');
		expect(spending).toContain("tab = 'categories';");

		const recurring = readFileSync(new URL('./Recurring.svelte', import.meta.url), 'utf8');
		expect(recurring).toContain('void recurring;');
		expect(recurring).toContain('ended = false;');
	});
});
