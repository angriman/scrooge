import { readdirSync, readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import {
	ASSET_PALETTES,
	LIQUIDITY_DATA_COLLISIONS,
	PALETTE_SLOT_DATA_COLLISIONS,
	PALETTE_SLOTS,
	type LiquidityToken,
	type PaletteSlot
} from './palettes.js';

const paletteCss = readFileSync(new URL('./tokens/palette.css', import.meta.url), 'utf8');
const nightCss = readFileSync(new URL('./tokens/night.css', import.meta.url), 'utf8');
const alpineCss = readFileSync(new URL('./tokens/alpine.css', import.meta.url), 'utf8');
const palettesCss = readFileSync(new URL('./tokens/palettes.css', import.meta.url), 'utf8');
const themeCss = readFileSync(new URL('./tokens/theme.css', import.meta.url), 'utf8');
const chartsDir = new URL('../charts/', import.meta.url);

const SURFACES = ['--surface-sunken', '--surface-page', '--surface-panel', '--surface-raised'];
const TEXT_AND_SIGNALS = [
	'--ink',
	'--ink-secondary',
	'--ink-muted',
	'--brand',
	'--gain',
	'--loss',
	'--caution'
];
const DATA_SLOTS = [
	'--data-1',
	'--data-2',
	'--data-3',
	'--data-4',
	'--data-5',
	'--data-6',
	'--data-7',
	'--data-8'
];
const ASSET_TOKENS = [
	'--asset-cash',
	'--asset-bills',
	'--asset-pillar-3a',
	'--asset-pillar-2',
	'--asset-etfs',
	'--asset-funds',
	'--asset-stocks',
	'--asset-options'
];
const LIQUIDITY_TOKENS = ['--liquidity-liquid', '--liquidity-frozen'];

function parseVars(css: string): Map<string, string> {
	const vars = new Map<string, string>();
	for (const match of css.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/gi)) {
		vars.set(match[1], match[2].trim());
	}
	return vars;
}

function resolveHex(
	token: string,
	themeVars: ReadonlyMap<string, string>,
	paletteVars: ReadonlyMap<string, string>
): string {
	let current = themeVars.get(token) ?? paletteVars.get(token);
	for (let depth = 0; depth < 8 && current; depth++) {
		if (/^#[0-9a-f]{6}$/i.test(current)) return current.toLowerCase();
		const ref = /^var\((--[a-z0-9-]+)\)$/i.exec(current);
		if (!ref) break;
		current = themeVars.get(ref[1]) ?? paletteVars.get(ref[1]);
	}
	throw new Error(`Could not resolve ${token} to a #rrggbb hex colour (saw ${current ?? 'none'})`);
}

function relativeLuminance(hex: string): number {
	const channel = (offset: number) => {
		const srgb = Number.parseInt(hex.slice(offset, offset + 2), 16) / 255;
		return srgb <= 0.03928 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
	};
	return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

function contrastRatio(hexA: string, hexB: string): number {
	const lumA = relativeLuminance(hexA);
	const lumB = relativeLuminance(hexB);
	const [hi, lo] = lumA >= lumB ? [lumA, lumB] : [lumB, lumA];
	return (hi + 0.05) / (lo + 0.05);
}

/** Match CSS `color-mix(in srgb, fgHex weight%, bgHex)` channel by channel. */
function mixSrgb(fgHex: string, bgHex: string, weight: number): string {
	const mixChannel = (offset: number) => {
		const fg = Number.parseInt(fgHex.slice(offset, offset + 2), 16);
		const bg = Number.parseInt(bgHex.slice(offset, offset + 2), 16);
		return Math.round(fg * weight + bg * (1 - weight))
			.toString(16)
			.padStart(2, '0');
	};
	return `#${mixChannel(1)}${mixChannel(3)}${mixChannel(5)}`;
}

const paletteVars = parseVars(paletteCss);
const THEMES = [
	{ name: 'Night', vars: parseVars(nightCss) },
	{ name: 'Alpine', vars: parseVars(alpineCss) }
] as const;

describe('chart label type token', () => {
	it('defines --text-caption in the 11-12px range (0.75rem = 12px)', () => {
		const match = /--text-caption:\s*([\d.]+)rem;/.exec(themeCss);
		expect(match).not.toBeNull();
		const px = Number(match![1]) * 16;
		expect(px).toBeGreaterThanOrEqual(11);
		expect(px).toBeLessThanOrEqual(12);
	});

	it('sizes LayerChart axis and legend labels via --text-caption in @layer components', () => {
		const layerBlock = /@layer components\s*\{([\s\S]*?)\n\}/.exec(themeCss);
		expect(layerBlock).not.toBeNull();
		const body = layerBlock![1];
		expect(body).toContain('.lc-axis-label');
		expect(body).toContain('.lc-axis-tick-label');
		expect(body).toContain('.lc-legend-title');
		expect(body).toContain('.lc-legend-tick-text');
		expect(body).toContain('font-size: var(--text-caption);');
	});

	it('does not hardcode per-chart font sizes in frontend/src/lib/charts/', () => {
		const charts = readdirSync(chartsDir).filter((file) => file.endsWith('.svelte'));
		expect(charts.length).toBeGreaterThan(0);
		for (const file of charts) {
			const source = readFileSync(new URL(file, chartsDir), 'utf8');
			expect(source).not.toMatch(/\bfontSize\b|\bfont-size\b|text-\[\d+px\]/);
		}
	});
});

describe('semantic colour tokens and WCAG contrast', () => {
	it('exposes every --asset-* and --liquidity-* token in theme.css', () => {
		for (const token of [...ASSET_TOKENS, ...LIQUIDITY_TOKENS]) {
			const role = token.slice(2);
			expect(themeCss).toContain(`--color-${role}: var(${token});`);
		}
	});

	for (const theme of THEMES) {
		describe(`${theme.name} theme`, () => {
			const hex = (token: string) => resolveHex(token, theme.vars, paletteVars);

			it('keeps text, brand, and signals at >= 4.5:1 across all surfaces', () => {
				for (const token of TEXT_AND_SIGNALS) {
					for (const surface of SURFACES) {
						expect(
							contrastRatio(hex(token), hex(surface)),
							`${theme.name} ${token} on ${surface}`
						).toBeGreaterThanOrEqual(4.5);
					}
				}
			});

			it('keeps data, asset, and liquidity hues at >= 4.0:1 across all surfaces and >= 4.7:1 on panel', () => {
				for (const token of [...DATA_SLOTS, ...ASSET_TOKENS, ...LIQUIDITY_TOKENS]) {
					for (const surface of SURFACES) {
						expect(
							contrastRatio(hex(token), hex(surface)),
							`${theme.name} ${token} on ${surface}`
						).toBeGreaterThanOrEqual(4.0);
					}
					expect(
						contrastRatio(hex(token), hex('--surface-panel')),
						`${theme.name} ${token} on --surface-panel`
					).toBeGreaterThanOrEqual(4.7);
				}
			});

			it('keeps neutral data, asset, and liquidity hues distinct from brand, gain, loss, and data-other', () => {
				const reserved = new Set([
					hex('--brand'),
					hex('--gain'),
					hex('--loss'),
					hex('--data-other')
				]);
				for (const token of [...DATA_SLOTS, ...ASSET_TOKENS, ...LIQUIDITY_TOKENS]) {
					expect(reserved.has(hex(token)), `${theme.name} ${token} (${hex(token)})`).toBe(false);
				}
			});

			it('assigns distinct hex colours to every non-card asset class and maps Liquid to orange and Frozen to slate', () => {
				const assetHexes = ASSET_TOKENS.map((token) => hex(token));
				expect(new Set(assetHexes).size).toBe(ASSET_TOKENS.length);

				const liquidHex = hex('--liquidity-liquid');
				const frozenHex = hex('--liquidity-frozen');
				expect(liquidHex).not.toBe(frozenHex);
				expect(assetHexes).not.toContain(liquidHex);
				expect(assetHexes).not.toContain(frozenHex);
				expect(theme.vars.get('--liquidity-liquid')).toMatch(/^var\(--orange-/);
				expect(theme.vars.get('--liquidity-frozen')).toMatch(/^var\(--slate-/);
			});
		});
	}
});

function parsePaletteBlock(css: string, paletteId: string, alpine: boolean): Map<string, string> {
	const pattern = alpine
		? new RegExp(
				`\\[data-theme='alpine'\\]\\[data-palette='${paletteId}'\\],\\s*\\[data-theme='alpine'\\] \\[data-palette='${paletteId}'\\]\\s*\\{([^}]*)\\}`
			)
		: new RegExp(`(?:^|\\n)\\[data-palette='${paletteId}'\\]\\s*\\{([^}]*)\\}`);
	const match = pattern.exec(css);
	if (!match) {
		throw new Error(
			`Missing CSS block for ${paletteId} (${alpine ? 'Alpine' : 'Night'}) in palettes.css`
		);
	}
	return parseVars(match[1]);
}

describe('selectable asset colour palettes in palettes.css', () => {
	const PALETTE_TOKENS = PALETTE_SLOTS.map((slot) => `--palette-${slot}`);

	for (const paletteId of ASSET_PALETTES) {
		for (const theme of THEMES) {
			it(`${paletteId} (${theme.name}) defines 8 distinct swatches and liquidity tokens meeting WCAG contrast`, () => {
				const block = parsePaletteBlock(palettesCss, paletteId, theme.name === 'Alpine');
				expect(block.size, `${paletteId} (${theme.name}) block`).toBeGreaterThanOrEqual(10);

				const merged = new Map([...theme.vars, ...block]);
				const hex = (token: string) => resolveHex(token, merged, paletteVars);
				const reserved = new Set([
					hex('--brand'),
					hex('--gain'),
					hex('--loss'),
					hex('--data-other')
				]);

				const slotHexes = PALETTE_TOKENS.map((token) => hex(token));
				expect(new Set(slotHexes).size).toBe(PALETTE_TOKENS.length);

				const liquidHex = hex('--liquidity-liquid');
				const frozenHex = hex('--liquidity-frozen');
				expect(liquidHex).not.toBe(frozenHex);
				expect(slotHexes).not.toContain(liquidHex);
				expect(slotHexes).not.toContain(frozenHex);

				for (const token of [...PALETTE_TOKENS, ...LIQUIDITY_TOKENS]) {
					expect(reserved.has(hex(token)), `${paletteId} ${theme.name} ${token}`).toBe(false);
					for (const surface of SURFACES) {
						expect(
							contrastRatio(hex(token), hex(surface)),
							`${paletteId} ${theme.name} ${token} on ${surface}`
						).toBeGreaterThanOrEqual(4.0);
					}
					expect(
						contrastRatio(hex(token), hex('--surface-panel')),
						`${paletteId} ${theme.name} ${token} on --surface-panel`
					).toBeGreaterThanOrEqual(4.7);
				}
			});
		}
	}

	it('keeps HoldingsMap treemap tile text (>= 4.5:1 WCAG AA) across all 6 palettes and both themes', () => {
		const mapSource = readFileSync(
			new URL('../holdings/HoldingsMap.svelte', import.meta.url),
			'utf8'
		);
		const mixMatch = /color-mix\(in srgb,\s*\{color\}\s*(\d+)%,\s*var\(--surface-panel\)\)/.exec(
			mapSource
		);
		expect(mixMatch).not.toBeNull();
		const weight = Number(mixMatch![1]) / 100;
		expect(weight).toBeLessThanOrEqual(0.1);
		expect(mapSource).not.toContain('hover:brightness-');

		const tileTextTokens = ['--ink', '--ink-secondary', '--gain', '--loss'] as const;
		const tileColorTokens = [...PALETTE_TOKENS, ...LIQUIDITY_TOKENS, '--loss'] as const;

		for (const paletteId of ASSET_PALETTES) {
			for (const theme of THEMES) {
				const block = parsePaletteBlock(palettesCss, paletteId, theme.name === 'Alpine');
				const merged = new Map([...theme.vars, ...block]);
				const hex = (token: string) => resolveHex(token, merged, paletteVars);
				const panelHex = hex('--surface-panel');

				for (const tileToken of tileColorTokens) {
					const tileBg = mixSrgb(hex(tileToken), panelHex, weight);
					for (const textToken of tileTextTokens) {
						expect(
							contrastRatio(hex(textToken), tileBg),
							`${paletteId} ${theme.name} ${textToken} on ${tileToken} (${Math.round(weight * 100)}% mix)`
						).toBeGreaterThanOrEqual(4.5);
					}
				}
			}
		}
	});

	it('keeps PALETTE_SLOT_DATA_COLLISIONS and LIQUIDITY_DATA_COLLISIONS in exact sync with palettes.css', () => {
		for (const paletteId of ASSET_PALETTES) {
			const actualSlots: Partial<Record<PaletteSlot, PaletteSlot>> = {};
			const actualLiquidity: Partial<Record<LiquidityToken, PaletteSlot>> = {};

			for (const theme of THEMES) {
				const block = parsePaletteBlock(palettesCss, paletteId, theme.name === 'Alpine');
				const merged = new Map([...theme.vars, ...block]);
				const hex = (token: string) => resolveHex(token, merged, paletteVars);
				const dataByHex = new Map<string, PaletteSlot>(
					DATA_SLOTS.map((token, index) => [hex(token), (index + 1) as PaletteSlot])
				);

				for (const slot of PALETTE_SLOTS) {
					const match = dataByHex.get(hex(`--palette-${slot}`));
					if (match) {
						if (actualSlots[slot] !== undefined) {
							expect(actualSlots[slot], `${paletteId} slot ${slot}`).toBe(match);
						}
						actualSlots[slot] = match;
					}
				}

				for (const token of LIQUIDITY_TOKENS as readonly LiquidityToken[]) {
					const match = dataByHex.get(hex(token));
					if (match) {
						if (actualLiquidity[token] !== undefined) {
							expect(actualLiquidity[token], `${paletteId} ${token}`).toBe(match);
						}
						actualLiquidity[token] = match;
					}
				}
			}

			expect(PALETTE_SLOT_DATA_COLLISIONS[paletteId], `${paletteId} slot collisions`).toEqual(
				actualSlots
			);
			expect(LIQUIDITY_DATA_COLLISIONS[paletteId], `${paletteId} liquidity collisions`).toEqual(
				actualLiquidity
			);
		}
	});
});
