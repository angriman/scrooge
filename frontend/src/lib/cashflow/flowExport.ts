// Client-side 2× PNG export for the Cash Flow Sankey diagram.
// Draws the live SVG primitives directly onto an HTML5 2D canvas rather than loading a `blob:` or
// `data:` SVG into `new Image()`, because `/app` is served with `default-src 'self'` CSP and
// direct canvas rendering preserves the active `@fontsource-variable/ibm-plex-sans` webfont and
// Alpine/Night CSS theme tokens.

export const EXPORT_SCALE = 2;
export const EXPORT_PADDING = 16;

const SRGB_COLOR =
	/^color\(\s*srgb\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)\s+([0-9.eE+-]+)(?:\s*\/\s*([0-9.eE+-]+%?))?\s*\)$/i;
const TRANSLATE_TRANSFORM = /translate\(\s*([0-9.eE+-]+)(?:[\s,]+([0-9.eE+-]+))?\s*\)/g;

export interface TextRun {
	text: string;
	fill: string;
	font: string;
	fontSizePx: number;
	opacity: number;
}

export interface RenderSvgOptions {
	scale?: number;
	padding?: number;
	background?: string;
	createCanvas?: () => HTMLCanvasElement;
	getStyle?: (element: Element) => CSSStyleDeclaration;
	createPath?: (d: string) => Path2D;
}

function sanitizeSlug(raw: string): string {
	return raw
		.trim()
		.toLowerCase()
		.replace(/[^a-z0-9._-]+/g, '-')
		.replace(/^-+|-+$/g, '');
}

/** Range identifier used in exported Cash Flow PNG filenames. */
export function flowRangeSlug(
	chosen: string | null | undefined,
	first?: string | null,
	last?: string | null
): string {
	const fromChosen = chosen ? sanitizeSlug(chosen) : '';
	if (fromChosen) return fromChosen;
	if (first && last) {
		const span = sanitizeSlug(`${first}-to-${last}`);
		if (span) return span;
	}
	if (first) {
		const since = sanitizeSlug(`since-${first}`);
		if (since) return since;
	}
	return 'range';
}

/** Build a clean `.png` filename for the Cash Flow Sankey download. */
export function flowPngFilename(
	chosen: string | null | undefined,
	first?: string | null,
	last?: string | null
): string {
	return `scrooge-cashflow-${flowRangeSlug(chosen, first, last)}.png`;
}

function clamp01(value: number): number {
	return Math.min(1, Math.max(0, value));
}

/** Convert `color(srgb r g b [/ a])` (returned by Chromium for `color-mix(in srgb, ...)`) into
 * standard `rgb(...)` / `rgba(...)` for consistent Canvas 2D rendering. */
export function normalizeCssColor(color: string): string {
	const trimmed = color.trim();
	const match = SRGB_COLOR.exec(trimmed);
	if (!match) return trimmed;
	const r = Math.round(clamp01(Number(match[1])) * 255);
	const g = Math.round(clamp01(Number(match[2])) * 255);
	const b = Math.round(clamp01(Number(match[3])) * 255);
	if (match[4] === undefined) return `rgb(${r}, ${g}, ${b})`;
	const rawAlpha = match[4].endsWith('%') ? Number(match[4].slice(0, -1)) / 100 : Number(match[4]);
	const alpha = clamp01(rawAlpha);
	return alpha < 1 ? `rgba(${r}, ${g}, ${b}, ${alpha})` : `rgb(${r}, ${g}, ${b})`;
}

function isTransparentColor(color: string): boolean {
	const normalized = color.trim().toLowerCase();
	return (
		!normalized ||
		normalized === 'none' ||
		normalized === 'transparent' ||
		normalized === 'rgba(0, 0, 0, 0)' ||
		normalized === 'rgb(0 0 0 / 0)'
	);
}

function parseOpacity(raw: string | null | undefined, fallback = 1): number {
	if (raw === null || raw === undefined || raw.trim() === '') return fallback;
	const parsed = Number(raw);
	return Number.isFinite(parsed) ? clamp01(parsed) : fallback;
}

function buildCanvasFont(style: CSSStyleDeclaration): { font: string; fontSizePx: number } {
	const fontStyle = style.fontStyle && style.fontStyle !== 'normal' ? `${style.fontStyle} ` : '';
	const fontWeight = style.fontWeight || '400';
	const fontSize = style.fontSize || '12px';
	const parsedSize = Number.parseFloat(fontSize);
	const fontSizePx = Number.isFinite(parsedSize) && parsedSize > 0 ? parsedSize : 12;
	const fontFamily = style.fontFamily || 'sans-serif';
	return {
		font: `${fontStyle}${fontWeight} ${fontSize} ${fontFamily}`,
		fontSizePx
	};
}

/** Collect styled text runs from an SVG `<text>` element (including `<tspan>` children),
 * normalizing whitespace like SVG XML rendering. */
export function collectTextRuns(
	textElement: Element,
	getStyle: (element: Element) => CSSStyleDeclaration
): TextRun[] {
	const baseStyle = getStyle(textElement);
	const baseFont = buildCanvasFont(baseStyle);
	const baseFill = normalizeCssColor(baseStyle.fill || baseStyle.color || '#000000');

	const rawRuns: TextRun[] = [];
	for (const child of Array.from(textElement.childNodes)) {
		if (child.nodeType === 3) {
			const collapsed = (child.textContent ?? '').replace(/\s+/g, ' ');
			if (!collapsed) continue;
			rawRuns.push({
				text: collapsed,
				fill: baseFill,
				font: baseFont.font,
				fontSizePx: baseFont.fontSizePx,
				opacity: parseOpacity(baseStyle.fillOpacity, 1)
			});
		} else if (child.nodeType === 1) {
			const el = child as Element;
			const collapsed = (el.textContent ?? '').replace(/\s+/g, ' ');
			if (!collapsed) continue;
			const childStyle = getStyle(el);
			const childFont = buildCanvasFont(childStyle);
			const childFill = normalizeCssColor(childStyle.fill || baseFill);
			rawRuns.push({
				text: collapsed,
				fill: childFill,
				font: childFont.font,
				fontSizePx: childFont.fontSizePx,
				opacity: parseOpacity(childStyle.opacity, 1) * parseOpacity(childStyle.fillOpacity, 1)
			});
		}
	}

	// Trim outer SVG whitespace and collapse adjacent inter-run spaces.
	const runs: TextRun[] = [];
	for (const run of rawRuns) {
		let text = run.text;
		if (runs.length === 0) {
			text = text.replace(/^ +/, '');
		} else if (runs[runs.length - 1].text.endsWith(' ') && text.startsWith(' ')) {
			text = text.slice(1);
		}
		if (!text) continue;
		runs.push({ ...run, text });
	}
	while (runs.length > 0) {
		const last = runs[runs.length - 1];
		const trimmed = last.text.replace(/ +$/, '');
		if (!trimmed) {
			runs.pop();
		} else {
			last.text = trimmed;
			break;
		}
	}
	return runs;
}

/** Resolve starting X position for a multi-run SVG `<text>` given its `text-anchor`. */
export function alignTextX(
	anchorX: number,
	totalWidth: number,
	textAnchor: string | null | undefined
): number {
	const anchor = (textAnchor ?? 'start').trim().toLowerCase();
	if (anchor === 'end') return anchorX - totalWidth;
	if (anchor === 'middle') return anchorX - totalWidth / 2;
	return anchorX;
}

/** Resolve SVG `dy` offset (e.g. `0.35em` or `4px`) to pixels for alphabetic canvas baseline. */
export function resolveVerticalTextOffset(
	dyAttr: string | null | undefined,
	fontSizePx: number
): number {
	if (!dyAttr) return 0;
	const trimmed = dyAttr.trim().toLowerCase();
	if (!trimmed) return 0;
	if (trimmed.endsWith('em')) {
		const em = Number.parseFloat(trimmed.slice(0, -2));
		return Number.isFinite(em) ? em * fontSizePx : 0;
	}
	if (trimmed.endsWith('px')) {
		const px = Number.parseFloat(trimmed.slice(0, -2));
		return Number.isFinite(px) ? px : 0;
	}
	const num = Number.parseFloat(trimmed);
	return Number.isFinite(num) ? num : 0;
}

function resolveBackground(
	svg: SVGSVGElement,
	getStyle: (element: Element) => CSSStyleDeclaration,
	explicit?: string
): string {
	if (explicit && !isTransparentColor(explicit)) {
		return normalizeCssColor(explicit);
	}
	const candidates: (Element | null)[] = [
		svg.closest('section'),
		svg.parentElement,
		svg.ownerDocument?.documentElement ?? null
	];
	for (const candidate of candidates) {
		if (!candidate) continue;
		const style = getStyle(candidate);
		if (style.backgroundColor && !isTransparentColor(style.backgroundColor)) {
			return normalizeCssColor(style.backgroundColor);
		}
		const panelVar = style.getPropertyValue?.('--surface-panel');
		if (panelVar && !isTransparentColor(panelVar)) {
			return normalizeCssColor(panelVar);
		}
	}
	return '#ffffff';
}

function resolveAncestorOpacity(
	element: Element,
	svg: SVGSVGElement,
	getStyle: (element: Element) => CSSStyleDeclaration
): number {
	let opacity = 1;
	let current: Element | null = element.parentElement;
	while (current && current !== svg) {
		const exportOverride = current.getAttribute('data-export-opacity');
		if (exportOverride !== null) {
			opacity *= parseOpacity(exportOverride, 1);
		} else {
			opacity *= parseOpacity(getStyle(current).opacity, 1);
		}
		current = current.parentElement;
	}
	return opacity;
}

function applyElementTransform(
	ctx: CanvasRenderingContext2D,
	element: Element,
	svg: SVGSVGElement
): void {
	const svgEl = svg as SVGSVGElement & { getScreenCTM?: () => DOMMatrix | null };
	const graphicsEl = element as Element & { getScreenCTM?: () => DOMMatrix | null };
	if (typeof svgEl.getScreenCTM === 'function' && typeof graphicsEl.getScreenCTM === 'function') {
		const svgCtm = svgEl.getScreenCTM();
		const elCtm = graphicsEl.getScreenCTM();
		if (svgCtm && elCtm) {
			const rel = svgCtm.inverse().multiply(elCtm);
			ctx.transform(rel.a, rel.b, rel.c, rel.d, rel.e, rel.f);
			return;
		}
	}
	// Fallback when `getScreenCTM` is unavailable (e.g. jsdom): accumulate `translate(x, y)`.
	let tx = 0;
	let ty = 0;
	let current: Element | null = element;
	while (current && current !== svg) {
		const attr = current.getAttribute('transform');
		if (attr) {
			TRANSLATE_TRANSFORM.lastIndex = 0;
			let match = TRANSLATE_TRANSFORM.exec(attr);
			while (match) {
				tx += Number(match[1]) || 0;
				ty += Number(match[2] ?? 0) || 0;
				match = TRANSLATE_TRANSFORM.exec(attr);
			}
		}
		current = current.parentElement;
	}
	if (tx !== 0 || ty !== 0) {
		ctx.translate(tx, ty);
	}
}

function svgDimensions(svg: SVGSVGElement): { width: number; height: number } {
	const rect = typeof svg.getBoundingClientRect === 'function' ? svg.getBoundingClientRect() : null;
	const attrWidth = Number.parseFloat(svg.getAttribute('width') ?? '');
	const attrHeight = Number.parseFloat(svg.getAttribute('height') ?? '');
	const width = rect && rect.width > 0 ? rect.width : Number.isFinite(attrWidth) ? attrWidth : 0;
	const height =
		rect && rect.height > 0 ? rect.height : Number.isFinite(attrHeight) ? attrHeight : 0;
	return { width, height };
}

function drawRoundedRect(
	ctx: CanvasRenderingContext2D,
	x: number,
	y: number,
	width: number,
	height: number,
	radius: number
): void {
	ctx.beginPath();
	if (radius > 0 && typeof ctx.roundRect === 'function') {
		ctx.roundRect(x, y, width, height, radius);
	} else {
		ctx.rect(x, y, width, height);
	}
}

/** Render a live Cash Flow Sankey `<svg>` onto a crisp 2× PNG `Blob`, resolving current theme
 * variables and skipping interactive hit targets and active hover dimming. */
export async function renderSvgToPngBlob(
	svg: SVGSVGElement,
	options: RenderSvgOptions = {}
): Promise<Blob> {
	const scale = options.scale ?? EXPORT_SCALE;
	const padding = options.padding ?? EXPORT_PADDING;
	const doc = svg.ownerDocument ?? document;
	const getStyle =
		options.getStyle ??
		((element: Element) => (doc.defaultView ?? window).getComputedStyle(element));
	const createCanvas = options.createCanvas ?? (() => doc.createElement('canvas'));
	const createPath = options.createPath ?? ((d: string) => new Path2D(d));

	try {
		await doc.fonts?.ready;
	} catch {
		// Proceed with currently available fonts if FontFaceSet rejects.
	}

	const { width, height } = svgDimensions(svg);
	if (width <= 0 || height <= 0) {
		throw new Error('Cannot export empty SVG');
	}

	const canvas = createCanvas();
	const totalWidth = width + padding * 2;
	const totalHeight = height + padding * 2;
	canvas.width = Math.round(totalWidth * scale);
	canvas.height = Math.round(totalHeight * scale);

	const ctx = canvas.getContext('2d');
	if (!ctx) {
		throw new Error('Canvas 2D context is unavailable');
	}

	const background = resolveBackground(svg, getStyle, options.background);
	ctx.scale(scale, scale);
	ctx.fillStyle = background;
	ctx.fillRect(0, 0, totalWidth, totalHeight);
	ctx.translate(padding, padding);

	const elements = svg.querySelectorAll('path, rect, text');
	for (const element of Array.from(elements)) {
		if (element.closest('[data-export-ignore]')) continue;
		const style = getStyle(element);
		if (style.display === 'none' || style.visibility === 'hidden') continue;

		const ancestorOpacity = resolveAncestorOpacity(element, svg, getStyle);
		const tag = element.tagName.toLowerCase();

		if (tag === 'path') {
			const d = element.getAttribute('d');
			if (!d) continue;
			const fill = normalizeCssColor(style.fill || element.getAttribute('fill') || 'none');
			const stroke = normalizeCssColor(style.stroke || element.getAttribute('stroke') || 'none');
			const exportOpacityAttr = element.getAttribute('data-export-opacity');
			const exportStrokeOpacityAttr = element.getAttribute('data-export-stroke-opacity');
			const hasFill = !isTransparentColor(fill);
			const hasStroke = !isTransparentColor(stroke);
			if (!hasFill && !hasStroke) continue;

			const elemOpacity =
				!hasFill && exportOpacityAttr !== null
					? 1
					: exportOpacityAttr !== null
						? parseOpacity(exportOpacityAttr, 1)
						: parseOpacity(style.opacity, 1);

			ctx.save();
			applyElementTransform(ctx, element, svg);
			const path = createPath(d);
			if (hasFill) {
				ctx.fillStyle = fill;
				ctx.globalAlpha = ancestorOpacity * elemOpacity * parseOpacity(style.fillOpacity, 1);
				ctx.fill(path);
			}
			if (hasStroke) {
				const strokeOpacity =
					exportStrokeOpacityAttr !== null
						? parseOpacity(exportStrokeOpacityAttr, 1)
						: !hasFill && exportOpacityAttr !== null
							? parseOpacity(exportOpacityAttr, 1)
							: parseOpacity(style.strokeOpacity || element.getAttribute('stroke-opacity'), 1);
				const lineWidth = Number.parseFloat(
					style.strokeWidth || element.getAttribute('stroke-width') || '1'
				);
				ctx.strokeStyle = stroke;
				ctx.lineWidth = Number.isFinite(lineWidth) && lineWidth > 0 ? lineWidth : 1;
				ctx.globalAlpha = ancestorOpacity * elemOpacity * strokeOpacity;
				ctx.stroke(path);
			}
			ctx.restore();
		} else if (tag === 'rect') {
			const x = Number.parseFloat(element.getAttribute('x') ?? '0') || 0;
			const y = Number.parseFloat(element.getAttribute('y') ?? '0') || 0;
			const w = Number.parseFloat(element.getAttribute('width') ?? '0') || 0;
			const h = Number.parseFloat(element.getAttribute('height') ?? '0') || 0;
			if (w <= 0 || h <= 0) continue;
			const rx = Number.parseFloat(element.getAttribute('rx') ?? element.getAttribute('ry') ?? '0');
			const radius = Number.isFinite(rx) && rx > 0 ? rx : 0;
			const fill = normalizeCssColor(style.fill || element.getAttribute('fill') || 'none');
			const stroke = normalizeCssColor(style.stroke || element.getAttribute('stroke') || 'none');
			const hasFill = !isTransparentColor(fill);
			const hasStroke = !isTransparentColor(stroke);
			if (!hasFill && !hasStroke) continue;

			const exportOpacityAttr = element.getAttribute('data-export-opacity');
			const elemOpacity =
				exportOpacityAttr !== null
					? parseOpacity(exportOpacityAttr, 1)
					: parseOpacity(style.opacity, 1);

			ctx.save();
			applyElementTransform(ctx, element, svg);
			drawRoundedRect(ctx, x, y, w, h, radius);
			if (hasFill) {
				ctx.fillStyle = fill;
				ctx.globalAlpha = ancestorOpacity * elemOpacity * parseOpacity(style.fillOpacity, 1);
				ctx.fill();
			}
			if (hasStroke) {
				const lineWidth = Number.parseFloat(
					style.strokeWidth || element.getAttribute('stroke-width') || '1'
				);
				ctx.strokeStyle = stroke;
				ctx.lineWidth = Number.isFinite(lineWidth) && lineWidth > 0 ? lineWidth : 1;
				ctx.globalAlpha = ancestorOpacity * elemOpacity * parseOpacity(style.strokeOpacity, 1);
				ctx.stroke();
			}
			ctx.restore();
		} else if (tag === 'text') {
			const runs = collectTextRuns(element, getStyle);
			if (runs.length === 0) continue;
			const x = Number.parseFloat(element.getAttribute('x') ?? '0') || 0;
			const y = Number.parseFloat(element.getAttribute('y') ?? '0') || 0;
			const textAnchor = element.getAttribute('text-anchor') || style.textAnchor || 'start';
			const dyOffset = resolveVerticalTextOffset(element.getAttribute('dy'), runs[0].fontSizePx);
			const exportOpacityAttr = element.getAttribute('data-export-opacity');
			const elemOpacity =
				exportOpacityAttr !== null
					? parseOpacity(exportOpacityAttr, 1)
					: parseOpacity(style.opacity, 1);

			ctx.save();
			applyElementTransform(ctx, element, svg);
			ctx.textAlign = 'left';
			ctx.textBaseline = 'alphabetic';

			const widths = runs.map((run) => {
				ctx.font = run.font;
				return ctx.measureText(run.text).width;
			});
			const totalTextWidth = widths.reduce((sumWidth, w) => sumWidth + w, 0);
			let cursorX = alignTextX(x, totalTextWidth, textAnchor);
			const baselineY = y + dyOffset;

			for (let i = 0; i < runs.length; i += 1) {
				const run = runs[i];
				if (isTransparentColor(run.fill)) {
					cursorX += widths[i];
					continue;
				}
				ctx.font = run.font;
				ctx.fillStyle = run.fill;
				ctx.globalAlpha = ancestorOpacity * elemOpacity * run.opacity;
				ctx.fillText(run.text, cursorX, baselineY);
				cursorX += widths[i];
			}
			ctx.restore();
		}
	}

	return new Promise<Blob>((resolve, reject) => {
		canvas.toBlob((blob) => {
			if (blob) resolve(blob);
			else reject(new Error('Failed to encode PNG'));
		}, 'image/png');
	});
}

/** Trigger a client-side file download from a `Blob` (works under `default-src 'self'` CSP and in
 * read-only mode without any server round-trip). */
export function downloadBlob(filename: string, blob: Blob): void {
	const url = URL.createObjectURL(blob);
	const link = document.createElement('a');
	link.href = url;
	link.download = filename;
	link.style.display = 'none';
	document.body.append(link);
	link.click();
	link.remove();
	setTimeout(() => URL.revokeObjectURL(url), 1000);
}
