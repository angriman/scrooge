import { describe, expect, it } from 'vitest';
import {
	alignTextX,
	collectTextRuns,
	flowPngFilename,
	flowRangeSlug,
	normalizeCssColor,
	renderSvgToPngBlob,
	resolveVerticalTextOffset
} from './flowExport.js';

describe('Cash Flow PNG filename helpers', () => {
	it('formats preset, calendar year, custom span, and fallback filenames', () => {
		expect(flowPngFilename('ytd', '2026-01-01', '2026-09-30')).toBe('scrooge-cashflow-ytd.png');
		expect(flowPngFilename('1y', '2025-10-01', '2026-09-30')).toBe('scrooge-cashflow-1y.png');
		expect(flowPngFilename('2025', '2025-01-01', '2025-12-31')).toBe('scrooge-cashflow-2025.png');
		expect(flowPngFilename('', '2025-01-01', '2025-06-30')).toBe(
			'scrooge-cashflow-2025-01-01-to-2025-06-30.png'
		);
		expect(flowPngFilename(null, '2025-01-01', null)).toBe('scrooge-cashflow-since-2025-01-01.png');
		expect(flowPngFilename(null, null, null)).toBe('scrooge-cashflow-range.png');
	});

	it('sanitizes arbitrary slugs into safe lowercase filename segments', () => {
		expect(flowRangeSlug('  My / Custom Range! ', null, null)).toBe('my-custom-range');
		expect(flowPngFilename('///', null, null)).toBe('scrooge-cashflow-range.png');
	});
});

describe('CSS color normalization', () => {
	it('converts color(srgb ...) to rgb()/rgba() and preserves standard formats', () => {
		expect(normalizeCssColor('color(srgb 0 0.5 1)')).toBe('rgb(0, 128, 255)');
		expect(normalizeCssColor('color(srgb 0.2 0.4 0.6 / 0.5)')).toBe('rgba(51, 102, 153, 0.5)');
		expect(normalizeCssColor('color(srgb 1 0 0 / 25%)')).toBe('rgba(255, 0, 0, 0.25)');
		expect(normalizeCssColor('color(srgb 1 0 0 / 1)')).toBe('rgb(255, 0, 0)');
		expect(normalizeCssColor('color(srgb 1.5 -0.2 0.5)')).toBe('rgb(255, 0, 128)');
		expect(normalizeCssColor('rgb(15, 23, 42)')).toBe('rgb(15, 23, 42)');
		expect(normalizeCssColor('rgba(15, 23, 42, 0.8)')).toBe('rgba(15, 23, 42, 0.8)');
		expect(normalizeCssColor('#1e293b')).toBe('#1e293b');
	});
});

describe('SVG text layout helpers', () => {
	it('collects multi-span text runs with SVG whitespace normalization', () => {
		const tspan = {
			nodeType: 1,
			textContent: '2.1k'
		} as unknown as Element;
		const textEl = {
			nodeType: 1,
			childNodes: [
				{ nodeType: 3, textContent: '\n\tHousing\n\t' },
				tspan,
				{ nodeType: 3, textContent: '\n' }
			]
		} as unknown as Element;

		const styles = new Map<Element, Partial<CSSStyleDeclaration>>([
			[
				textEl,
				{
					fill: 'rgb(20, 27, 45)',
					fontWeight: '400',
					fontSize: '12px',
					fontFamily: '"IBM Plex Sans Variable", sans-serif',
					fillOpacity: '1'
				}
			],
			[
				tspan,
				{
					fill: 'rgb(100, 116, 139)',
					fontWeight: '400',
					fontSize: '12px',
					fontFamily: '"IBM Plex Sans Variable", sans-serif',
					opacity: '1',
					fillOpacity: '1'
				}
			]
		]);

		const runs = collectTextRuns(textEl, (el) => (styles.get(el) ?? {}) as CSSStyleDeclaration);
		expect(runs).toEqual([
			{
				text: 'Housing ',
				fill: 'rgb(20, 27, 45)',
				font: '400 12px "IBM Plex Sans Variable", sans-serif',
				fontSizePx: 12,
				opacity: 1
			},
			{
				text: '2.1k',
				fill: 'rgb(100, 116, 139)',
				font: '400 12px "IBM Plex Sans Variable", sans-serif',
				fontSizePx: 12,
				opacity: 1
			}
		]);
	});

	it('aligns horizontal text anchor and computes vertical dy offsets', () => {
		expect(alignTextX(100, 40, 'start')).toBe(100);
		expect(alignTextX(100, 40, 'middle')).toBe(80);
		expect(alignTextX(100, 40, 'end')).toBe(60);

		expect(resolveVerticalTextOffset('0.35em', 12)).toBeCloseTo(4.2);
		expect(resolveVerticalTextOffset('5px', 12)).toBe(5);
		expect(resolveVerticalTextOffset('3', 12)).toBe(3);
		expect(resolveVerticalTextOffset(null, 12)).toBe(0);
	});
});

interface FakeNode {
	tagName: string;
	attrs: Record<string, string>;
	parentElement: FakeNode | null;
	childNodes: unknown[];
	style: Partial<CSSStyleDeclaration>;
	getAttribute(name: string): string | null;
	closest(selector: string): FakeNode | null;
}

function makeFakeElement(
	tagName: string,
	attrs: Record<string, string>,
	style: Partial<CSSStyleDeclaration>,
	parentElement: FakeNode | null = null,
	childNodes: unknown[] = []
): FakeNode {
	const node: FakeNode = {
		tagName,
		attrs,
		parentElement,
		childNodes,
		style,
		getAttribute(name: string) {
			return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null;
		},
		closest(selector: string) {
			let cur: FakeNode | null = this;
			while (cur) {
				if (
					selector === '[data-export-ignore]' &&
					cur.getAttribute('data-export-ignore') !== null
				) {
					return cur;
				}
				if (selector === cur.tagName.toLowerCase()) return cur;
				cur = cur.parentElement;
			}
			return null;
		}
	};
	return node;
}

describe('renderSvgToPngBlob', () => {
	it('renders at 2x scale with theme background, skips ignored hit targets, and restores base opacity', async () => {
		const section = makeFakeElement('section', {}, { backgroundColor: 'rgb(19, 25, 42)' });
		const svg = makeFakeElement('svg', { width: '600', height: '340' }, {}, section) as FakeNode & {
			ownerDocument: unknown;
			getBoundingClientRect: () => { width: number; height: number };
			querySelectorAll: (selector: string) => FakeNode[];
		};
		const layerG = makeFakeElement('g', { transform: 'translate(120, 6)' }, { opacity: '1' }, svg);

		// A band currently dimmed on hover (`stroke-opacity="0.1"`), with base `data-export-opacity="0.35"`.
		const band = makeFakeElement(
			'path',
			{
				d: 'M8,20 C100,20 100,30 200,30',
				fill: 'none',
				stroke: 'color(srgb 0 0.5 0.5)',
				'stroke-opacity': '0.1',
				'data-export-opacity': '0.35',
				'stroke-width': '14'
			},
			{
				fill: 'none',
				stroke: 'color(srgb 0 0.5 0.5)',
				strokeOpacity: '0.1',
				strokeWidth: '14',
				opacity: '1'
			},
			layerG
		);
		// An invisible hit path that must be skipped during export.
		const hitBand = makeFakeElement(
			'path',
			{
				d: 'M8,20 C100,20 100,30 200,30',
				fill: 'none',
				stroke: 'transparent',
				'stroke-width': '16',
				'data-export-ignore': 'true'
			},
			{ fill: 'none', stroke: 'transparent', strokeWidth: '16', opacity: '1' },
			layerG
		);
		// A node group currently dimmed (`opacity="0.28"`), with base `data-export-opacity="1"`.
		const nodeGroup = makeFakeElement(
			'g',
			{ opacity: '0.28', 'data-export-opacity': '1' },
			{ opacity: '0.28' },
			layerG
		);
		const focusRing = makeFakeElement(
			'rect',
			{ x: '-2', y: '8', width: '12', height: '24', 'data-export-ignore': 'true' },
			{ fill: 'none', stroke: 'rgb(99, 102, 241)', strokeWidth: '2', opacity: '1' },
			nodeGroup
		);
		const nodeBar = makeFakeElement(
			'rect',
			{ x: '0', y: '10', width: '8', height: '20', rx: '2' },
			{ fill: 'rgb(56, 189, 248)', stroke: 'none', opacity: '1', fillOpacity: '1' },
			nodeGroup
		);
		const nodeLabel = makeFakeElement(
			'text',
			{ x: '-6', y: '20', dy: '0.35em', 'text-anchor': 'end' },
			{
				fill: 'rgb(241, 245, 249)',
				fontWeight: '400',
				fontSize: '12px',
				fontFamily: '"IBM Plex Sans Variable", sans-serif',
				opacity: '1',
				fillOpacity: '1'
			},
			nodeGroup,
			[{ nodeType: 3, textContent: 'Work' }]
		);

		svg.ownerDocument = {
			fonts: { ready: Promise.resolve() },
			documentElement: section
		};
		svg.getBoundingClientRect = () => ({ width: 600, height: 340 });
		svg.querySelectorAll = () => [band, hitBand, focusRing, nodeBar, nodeLabel];

		const calls: { op: string; args: unknown[] }[] = [];
		const mockCtx = {
			fillStyle: '',
			strokeStyle: '',
			lineWidth: 1,
			globalAlpha: 1,
			font: '',
			textAlign: 'left',
			textBaseline: 'alphabetic',
			scale(x: number, y: number) {
				calls.push({ op: 'scale', args: [x, y] });
			},
			translate(x: number, y: number) {
				calls.push({ op: 'translate', args: [x, y] });
			},
			transform(...args: number[]) {
				calls.push({ op: 'transform', args });
			},
			save() {
				calls.push({ op: 'save', args: [] });
			},
			restore() {
				calls.push({ op: 'restore', args: [] });
			},
			beginPath() {
				calls.push({ op: 'beginPath', args: [] });
			},
			roundRect(x: number, y: number, w: number, h: number, r: number) {
				calls.push({ op: 'roundRect', args: [x, y, w, h, r] });
			},
			rect(x: number, y: number, w: number, h: number) {
				calls.push({ op: 'rect', args: [x, y, w, h] });
			},
			fillRect(x: number, y: number, w: number, h: number) {
				calls.push({ op: 'fillRect', args: [x, y, w, h, this.fillStyle] });
			},
			fill(path?: unknown) {
				calls.push({ op: 'fill', args: [this.fillStyle, this.globalAlpha, path] });
			},
			stroke(path?: unknown) {
				calls.push({
					op: 'stroke',
					args: [this.strokeStyle, this.lineWidth, this.globalAlpha, path]
				});
			},
			measureText(text: string) {
				return { width: text.length * 7 };
			},
			fillText(text: string, x: number, y: number) {
				calls.push({ op: 'fillText', args: [text, x, y, this.fillStyle, this.globalAlpha] });
			}
		};

		const mockCanvas = {
			width: 0,
			height: 0,
			getContext: (type: string) => (type === '2d' ? mockCtx : null),
			toBlob: (cb: (blob: Blob | null) => void, mime?: string) => {
				cb(new Blob(['png-bytes'], { type: mime ?? 'image/png' }));
			}
		};

		const blob = await renderSvgToPngBlob(svg as unknown as SVGSVGElement, {
			createCanvas: () => mockCanvas as unknown as HTMLCanvasElement,
			getStyle: (el) => ((el as unknown as FakeNode).style ?? {}) as CSSStyleDeclaration,
			createPath: (d) => ({ d }) as unknown as Path2D
		});

		expect(blob.type).toBe('image/png');
		// 2x resolution with 16px padding on each side: (600 + 32) * 2 = 1264, (340 + 32) * 2 = 744.
		expect(mockCanvas.width).toBe(1264);
		expect(mockCanvas.height).toBe(744);
		expect(calls.find((c) => c.op === 'scale')?.args).toEqual([2, 2]);
		// Night theme panel background filled before drawing SVG primitives.
		expect(calls.find((c) => c.op === 'fillRect')?.args).toEqual([
			0,
			0,
			632,
			372,
			'rgb(19, 25, 42)'
		]);
		// Band uses normalized sRGB color and base export opacity 0.35 (not dimmed 0.1), hit path skipped.
		const strokes = calls.filter((c) => c.op === 'stroke');
		expect(strokes).toHaveLength(1);
		expect(strokes[0].args).toEqual([
			'rgb(0, 128, 128)',
			14,
			0.35,
			{ d: 'M8,20 C100,20 100,30 200,30' }
		]);
		// Focus ring skipped; node bar and label rendered at full opacity 1 (not dimmed 0.28).
		const fills = calls.filter((c) => c.op === 'fill');
		expect(fills).toHaveLength(1);
		expect(fills[0].args[0]).toBe('rgb(56, 189, 248)');
		expect(fills[0].args[1]).toBe(1);
		const texts = calls.filter((c) => c.op === 'fillText');
		expect(texts).toHaveLength(1);
		expect(texts[0].args[0]).toBe('Work');
		// x=-6, text-anchor="end", width=4*7=28 => startX = -34; y=20 + 0.35*12 = 24.2.
		expect(texts[0].args[1]).toBe(-34);
		expect(texts[0].args[2]).toBeCloseTo(24.2);
		expect(texts[0].args[3]).toBe('rgb(241, 245, 249)');
		expect(texts[0].args[4]).toBe(1);
	});
});
