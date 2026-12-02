import { readFileSync } from 'node:fs';
import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import Share from './Share.svelte';
import { cn } from './cn.js';
import { computeShareMetrics, SHARE_LABEL_CLASS, SHARE_TRACK_CLASS } from './share.js';

const paletteCss = readFileSync(new URL('../design/tokens/palette.css', import.meta.url), 'utf8');
const alpineCss = readFileSync(new URL('../design/tokens/alpine.css', import.meta.url), 'utf8');
const nightCss = readFileSync(new URL('../design/tokens/night.css', import.meta.url), 'utf8');
const shareSource = readFileSync(new URL('./Share.svelte', import.meta.url), 'utf8');

const CALLERS = [
	{ name: 'Allocation.svelte', url: new URL('../overview/Allocation.svelte', import.meta.url) },
	{ name: 'Holdings.svelte', url: new URL('../overview/Holdings.svelte', import.meta.url) },
	{ name: 'HoldingsList.svelte', url: new URL('../holdings/HoldingsList.svelte', import.meta.url) },
	{
		name: 'HoldingDetails.svelte',
		url: new URL('../holdings/HoldingDetails.svelte', import.meta.url)
	}
] as const;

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

describe('computeShareMetrics', () => {
	it('computes proportional width and formatted label for positive shares', () => {
		expect(computeShareMetrics('42.33')).toEqual({
			width: 42.33,
			negative: false,
			zero: false,
			clamped: false,
			label: '42.3%'
		});
		expect(computeShareMetrics('0.4')).toEqual({
			width: 0.4,
			negative: false,
			zero: false,
			clamped: false,
			label: '0.4%'
		});
		expect(computeShareMetrics('25.0', 50)).toEqual({
			width: 50,
			negative: false,
			zero: false,
			clamped: false,
			label: '25.0%'
		});
		expect(computeShareMetrics('42.36', 100, 2)).toEqual({
			width: 42.36,
			negative: false,
			zero: false,
			clamped: false,
			label: '42.36%'
		});
	});

	it('handles zero, signed-zero, null shares, and non-positive or non-finite scales', () => {
		for (const input of ['0', '0.00', '-0.0']) {
			expect(computeShareMetrics(input)).toEqual({
				width: 0,
				negative: false,
				zero: true,
				clamped: false,
				label: '0.0%'
			});
		}

		expect(computeShareMetrics(null)).toEqual({
			width: 0,
			negative: false,
			zero: true,
			clamped: false,
			label: null
		});

		for (const badScale of [0, -10, Number.NaN, Number.POSITIVE_INFINITY]) {
			expect(computeShareMetrics('25.0', badScale)).toEqual({
				width: 0,
				negative: false,
				zero: false,
				clamped: false,
				label: '25.0%'
			});
			expect(computeShareMetrics('-3.9', badScale)).toEqual({
				width: 0,
				negative: true,
				zero: false,
				clamped: false,
				label: '−3.9%'
			});
		}
	});

	it('clamps positive and negative shares exceeding scale to 100% width while preserving sign and label', () => {
		expect(computeShareMetrics('125.4')).toEqual({
			width: 100,
			negative: false,
			zero: false,
			clamped: true,
			label: '125.4%'
		});
		expect(computeShareMetrics('60', 50)).toEqual({
			width: 100,
			negative: false,
			zero: false,
			clamped: true,
			label: '60.0%'
		});
		expect(computeShareMetrics('-135.0')).toEqual({
			width: 100,
			negative: true,
			zero: false,
			clamped: true,
			label: '−135.0%'
		});
		expect(computeShareMetrics('-75', 50)).toEqual({
			width: 100,
			negative: true,
			zero: false,
			clamped: true,
			label: '−75.0%'
		});
	});

	it('computes magnitude width and Unicode minus readout for negative shares', () => {
		expect(computeShareMetrics('-3.9')).toEqual({
			width: 3.9,
			negative: true,
			zero: false,
			clamped: false,
			label: '−3.9%'
		});
		expect(computeShareMetrics('-0.4')).toEqual({
			width: 0.4,
			negative: true,
			zero: false,
			clamped: false,
			label: '−0.4%'
		});
	});
});

describe('Share.svelte rendering', () => {
	it('renders positive share bar with aligned label when showLabel is true', () => {
		const { body } = render(Share, {
			props: { share: '42.33', color: 'var(--asset-etfs)', showLabel: true }
		});
		expect(body).toContain('inline-flex items-center gap-2');
		expect(body).toContain('aria-hidden="true"');
		expect(body).toContain('w-20');
		expect(body).toContain('h-1.5');
		expect(body).toContain('bg-sunken');
		expect(body).toContain('min-w-0.5');
		expect(body).toContain('width: 42.33%');
		expect(body).toContain('background-color: var(--asset-etfs)');
		expect(body).not.toContain('bg-loss');
		expect(body).toContain('text-ink-secondary');
		expect(body).toContain('42.3%');
	});

	it('renders negative share with semantic loss fill and text without inline color override', () => {
		const { body } = render(Share, {
			props: { share: '-3.9', color: 'var(--asset-options)', showLabel: true }
		});
		expect(body).toContain('width: 3.9%');
		expect(body).toContain('min-w-0.5');
		expect(body).toContain('bg-loss');
		expect(body).not.toContain('background-color:');
		expect(body).toContain('text-loss');
		expect(body).toContain('−3.9%');
	});

	it('renders zero and null shares with empty track and no min-w-0.5 or loss styling', () => {
		const zero = render(Share, {
			props: { share: '-0.0', color: 'var(--asset-cash)', showLabel: true }
		}).body;
		expect(zero).toContain('width: 0%');
		expect(zero).not.toContain('min-w-0.5');
		expect(zero).not.toContain('bg-loss');
		expect(zero).not.toContain('text-loss');
		expect(zero).toContain('0.0%');

		const empty = render(Share, {
			props: { share: null, color: 'var(--asset-cash)', showLabel: true }
		}).body;
		expect(empty).toContain('width: 0%');
		expect(empty).not.toContain('min-w-0.5');
		expect(empty).not.toContain('text-ink-secondary');
		expect(empty).not.toContain('%</span>');
	});

	it('clamps over-100% positive and negative shares inside the overflow-hidden track', () => {
		const overPos = render(Share, {
			props: { share: '125.4', color: 'var(--asset-etfs)', showLabel: true }
		}).body;
		expect(overPos).toContain('overflow-hidden');
		expect(overPos).toContain('width: 100%');
		expect(overPos).toContain('125.4%');

		const overNeg = render(Share, {
			props: { share: '-135.0', color: 'var(--asset-options)', showLabel: true }
		}).body;
		expect(overNeg).toContain('width: 100%');
		expect(overNeg).toContain('bg-loss');
		expect(overNeg).toContain('text-loss');
		expect(overNeg).toContain('−135.0%');
	});

	it('merges responsive barClass and custom labelClass cleanly via cn()', () => {
		const mergedTrack = cn(SHARE_TRACK_CLASS, 'hidden sm:block');
		expect(mergedTrack).toContain('hidden');
		expect(mergedTrack).toContain('sm:block');
		expect(mergedTrack).not.toMatch(/(?:^|\s)block(?:\s|$)/);

		const mergedLabel = cn(SHARE_LABEL_CLASS, 'min-w-0 text-left');
		expect(mergedLabel).toContain('min-w-0');
		expect(mergedLabel).toContain('text-left');
		expect(mergedLabel).not.toContain('min-w-12');
		expect(mergedLabel).not.toContain('text-right');
	});
});

describe('Share.svelte and caller standardization contracts', () => {
	it('standardizes shared track, fill, and label tokens in Share.svelte', () => {
		expect(SHARE_TRACK_CLASS).toContain('w-20');
		expect(SHARE_TRACK_CLASS).toContain('h-1.5');
		expect(SHARE_TRACK_CLASS).toContain('bg-sunken');
		expect(SHARE_LABEL_CLASS).toContain('min-w-12');
		expect(SHARE_LABEL_CLASS).toContain('tabular-nums');
		expect(shareSource).toContain('min-w-0.5');
		expect(shareSource).toContain('bg-loss');
		expect(shareSource).toContain('text-loss');
		expect(shareSource).toContain('SHARE_TRACK_CLASS');
		expect(shareSource).toContain('SHARE_LABEL_CLASS');
	});

	it('uses standardized showLabel without per-caller bar width overrides across all callers', () => {
		for (const caller of CALLERS) {
			const source = readFileSync(caller.url, 'utf8');
			const shareTags = source.match(/<Share\b[\s\S]*?\/>/g) ?? [];
			expect(shareTags.length, `${caller.name} should render <Share />`).toBeGreaterThan(0);
			for (const tag of shareTags) {
				expect(tag, `${caller.name} should use showLabel`).toContain('showLabel');
				expect(tag, `${caller.name} should not override default track width`).not.toMatch(
					/\bw-(?:14|16|20|24)\b/
				);
			}
		}
	});
});

describe('Share semantic colour tokens in Alpine and Night themes', () => {
	const paletteVars = parseVars(paletteCss);
	const themes = [
		{ name: 'Alpine', vars: parseVars(alpineCss) },
		{ name: 'Night', vars: parseVars(nightCss) }
	] as const;

	for (const theme of themes) {
		it(`keeps --loss and --ink-secondary readable and distinct from track and panel in ${theme.name} theme`, () => {
			const sunken = resolveHex('--surface-sunken', theme.vars, paletteVars);
			const panel = resolveHex('--surface-panel', theme.vars, paletteVars);
			const loss = resolveHex('--loss', theme.vars, paletteVars);
			const secondary = resolveHex('--ink-secondary', theme.vars, paletteVars);

			expect(loss).not.toBe(sunken);
			expect(loss).not.toBe(panel);
			expect(contrastRatio(loss, panel)).toBeGreaterThanOrEqual(4.5);
			expect(contrastRatio(loss, sunken)).toBeGreaterThanOrEqual(4.5);
			expect(contrastRatio(secondary, panel)).toBeGreaterThanOrEqual(4.5);
		});
	}
});
