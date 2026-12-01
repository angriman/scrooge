import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { CashFlowReport } from '#lib/types.js';
import { buildFlowGraph, FLOW_DRAWN, FLOW_IN, FLOW_SAVED } from './flow.js';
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
			'Work',
			'Investments',
			FLOW_IN,
			'Housing',
			'Groceries',
			FLOW_SAVED
		]);
		expect(memberGraph.nodes.map((node) => node.id)).toEqual([
			'Work',
			FLOW_IN,
			'Banking',
			FLOW_SAVED
		]);
		expect(memberGraph.links).toEqual([
			{ source: 'Work', target: FLOW_IN, value: 2500 },
			{ source: FLOW_IN, target: 'Banking', value: 200 },
			{ source: FLOW_IN, target: FLOW_SAVED, value: 2300 }
		]);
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
		expect(graph.nodes.map((node) => node.id)).toEqual(['Work', FLOW_DRAWN, FLOW_IN, 'Travel']);
		expect(graph.links).toEqual([
			{ source: 'Work', target: FLOW_IN, value: 1000 },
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

describe('Cash Flow reactive component guards', () => {
	it('re-keys LayerChart Sankey on graph changes and keys links by endpoint IDs', () => {
		const source = readFileSync(new URL('./Flow.svelte', import.meta.url), 'utf8');
		expect(source).toContain('{#key graph}');
		expect(source).toContain('`${link.source.id}->${link.target.id}`');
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
