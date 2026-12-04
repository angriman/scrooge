import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashFlowReport } from '#lib/types.js';
import {
	buildFlowDetails,
	buildFlowGraph,
	FLOW_DRAWN,
	FLOW_IN,
	FLOW_SAVED,
	flowLinkFocusId,
	placeFlowTooltip,
	resolveFlowHighlight
} from './flow.js';
import { OTHERS, partColors } from './names.js';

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
			pctOfFlow: '57.1'
		});
		expect(details.get('RSU')).toEqual({
			id: 'RSU',
			label: 'RSU',
			role: 'income',
			amount: '2000.00',
			pctOfIncome: '19.0',
			pctOfSpent: null,
			pctOfFlow: '19.0'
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
			'color-mix(in srgb, var(--gain) 100%, var(--surface-panel))',
			'color-mix(in srgb, var(--gain) 82%, var(--surface-panel))',
			'color-mix(in srgb, var(--gain) 72%, var(--surface-panel))'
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
			'color-mix(in srgb, var(--gain) 100%, var(--surface-panel))'
		);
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

	it('rolls categories beyond eight into Others and clamps negative income groups to zero', () => {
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
			pctOfFlow: '75.0'
		});
		expect(details.get('Investments')).toEqual({
			id: 'Investments',
			label: 'Investments',
			role: 'income',
			amount: '2000.00',
			pctOfIncome: '25.0',
			pctOfSpent: null,
			pctOfFlow: '25.0'
		});
		expect(details.get(FLOW_IN)).toEqual({
			id: FLOW_IN,
			label: 'Came in',
			role: 'hub',
			amount: '8000.00',
			pctOfIncome: '100.0',
			pctOfSpent: null,
			pctOfFlow: '100.0'
		});
		expect(details.get('Housing')).toEqual({
			id: 'Housing',
			label: 'Housing',
			role: 'expense',
			amount: '2100.00',
			pctOfIncome: '26.2',
			pctOfSpent: '70.0',
			pctOfFlow: '26.2'
		});
		expect(details.get('Groceries')).toEqual({
			id: 'Groceries',
			label: 'Groceries',
			role: 'expense',
			amount: '900.00',
			pctOfIncome: '11.2',
			pctOfSpent: '30.0',
			pctOfFlow: '11.2'
		});
		expect(details.get(FLOW_SAVED)).toEqual({
			id: FLOW_SAVED,
			label: 'Saved',
			role: 'saved',
			amount: '5000.00',
			pctOfIncome: '62.5',
			pctOfSpent: null,
			pctOfFlow: '62.5'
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
			pctOfFlow: '37.5'
		});
		expect(details.get(FLOW_IN)).toEqual({
			id: FLOW_IN,
			label: 'Came in',
			role: 'hub',
			amount: '1600.00',
			pctOfIncome: null,
			pctOfSpent: null,
			pctOfFlow: '100.0'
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

	it('keeps exact cents across Others rollups and clamped negative income groups', () => {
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
		// Positive income group never exceeds 100%, while Saved matches Lead.svelte against totals.income.
		expect(details.has('Investments')).toBe(false);
		expect(details.get('Salary')?.amount).toBe('6000.40');
		expect(details.get('Salary')?.pctOfIncome).toBe('100.0');
		expect(details.get(FLOW_SAVED)?.amount).toBe('98.50');
		expect(details.get(FLOW_SAVED)?.pctOfIncome).toBe('1.8');
		// Categories 9 (200.15) + 10 (100.15) = 300.30 exactly.
		expect(details.get(OTHERS)?.amount).toBe('300.30');
		expect(details.get(OTHERS)?.pctOfSpent).toBe('5.5');
		expect(details.get(OTHERS)?.pctOfIncome).toBe('5.4');
	});

	it('keeps FLOW_IN aligned with drawn income in surplus reports when paid_back is positive', () => {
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
		const details = buildFlowDetails(report);
		expect(details.get(FLOW_IN)?.amount).toBe('8000.00');
		expect(details.get(FLOW_IN)?.pctOfIncome).toBe('100.0');
		expect(details.get('Salary')?.pctOfIncome).toBe('75.0');
		expect(details.get('Salary')?.pctOfFlow).toBe('75.0');
		expect(details.get(FLOW_SAVED)?.pctOfIncome).toBe('67.5');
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

		// Center hub: placed to the left of x0 so the rightward `Came in` label is never covered.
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
	it('re-keys LayerChart Sankey on graph changes and keeps interactive a11y & export contracts', () => {
		const source = readFileSync(new URL('./Flow.svelte', import.meta.url), 'utf8');
		expect(source).toContain('{#key graph}');
		expect(source).toContain('`${link.source.id}->${link.target.id}`');
		expect(source).toContain('void report;');
		expect(source).toContain('void colors;');
		expect(source).toContain('hoveredId = null;');
		expect(source).toContain('pinnedId = null;');
		expect(source).toContain('focusedId = null;');
		expect(source).toContain('sankeyLayout = null;');
		expect(source).toContain('aria-pressed={pinnedId === node.id}');
		expect(source).toContain('aria-live="polite"');
		expect(source).toContain("event.key === 'Escape'");
		expect(source).toContain('<Amount value={activeDetail.amount} currency={report.currency}');
		expect(source).toContain("t('cashflow.downloadFlowPngAria')");
		expect(source).not.toContain('role="img"');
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
