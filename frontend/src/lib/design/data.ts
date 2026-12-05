// Which colour of the theme each series wears: semantic asset-class (`--asset-*`) and liquidity
// (`--liquidity-*`) tokens for net worth, holdings, and logos, and categorical slots (`--data-1`
// … `--data-8`) for ordered series such as spending categories, income groups, and benchmarks. A
// series keeps its colour on every page and in every chart: Stocks are the same colour on the
// overview's chart and on the investments page's map.

import { t, type MessageKey } from '#lib/i18n/index.svelte.js';

export type Slot = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8;

/** The asset types of `networth.ASSETS` plus `Funds` (for instrument listings such as Settings →
 * Logos), grouped into three visual families: cool blues for cash & short-term reserves, warm
 * earth/gold for retirement pensions, and stepped violet-to-plum for equities. A card is only
 * ever owed: it wears the colour of a loss (`assetColor`), not an asset token. */
export const ASSET_COLORS: Readonly<Record<string, string>> = {
	Cash: 'var(--asset-cash)',
	Bills: 'var(--asset-bills)',
	'Pillar 3a': 'var(--asset-pillar-3a)',
	'Pillar 2': 'var(--asset-pillar-2)',
	ETFs: 'var(--asset-etfs)',
	Funds: 'var(--asset-funds)',
	Stocks: 'var(--asset-stocks)',
	Options: 'var(--asset-options)'
};

/** What can be reached and what cannot, `networth.LIQUIDITY`. Liquid (active, available funds)
 * wears warm orange and Frozen (locked, inaccessible funds) wears neutral slate — both distinct
 * from every asset class so neither reads as a single asset type beside the allocation. */
export const LIQUIDITY_COLORS: Readonly<Record<string, string>> = {
	Liquid: 'var(--liquidity-liquid)',
	Frozen: 'var(--liquidity-frozen)'
};

/** The income groups of `income.GROUPS`. */
export const INCOME_SLOTS: Readonly<Record<string, Slot>> = {
	Work: 4,
	Investments: 1,
	Other: 6
};

/** The benchmarks the investments are set beside (`benchmarks` in scrooge.yaml), in the order
 * the config names them: sky for the first (VT), amber for the second (VOO), then lime and
 * coral. Never the brand's indigo: that is the investments' own line. */
export const BENCHMARK_SLOTS: readonly Slot[] = [3, 2, 4, 8, 6, 5, 7];

export function benchmarkColor(index: number): string {
	return color(BENCHMARK_SLOTS[index % BENCHMARK_SLOTS.length]);
}

/** The colour of `slot`, as CSS takes it (a `fill`, a `stroke`, a `background`). */
export function color(slot: Slot | null | undefined): string {
	return slot ? `var(--data-${slot})` : 'var(--data-other)';
}

/** The colour of an asset type, as every chart and list draws it. */
export function assetColor(name: string): string {
	return name === 'Card' ? 'var(--loss)' : (ASSET_COLORS[name] ?? 'var(--data-other)');
}

/** The colour of what is liquid and of what is frozen. */
export function liquidityColor(name: string): string {
	return LIQUIDITY_COLORS[name] ?? 'var(--data-other)';
}

const ASSET_KEYS: Readonly<Record<string, MessageKey>> = {
	Cash: 'asset.Cash',
	ETFs: 'asset.ETFs',
	Stocks: 'asset.Stocks',
	Bills: 'asset.Bills',
	Options: 'asset.Options',
	Funds: 'asset.Funds',
	'Pillar 2': 'asset.Pillar2',
	'Pillar 3a': 'asset.Pillar3a',
	Card: 'asset.Card'
};

const LIQUIDITY_KEYS: Readonly<Record<string, MessageKey>> = {
	Liquid: 'liquidity.Liquid',
	Frozen: 'liquidity.Frozen'
};

const INCOME_GROUP_KEYS: Readonly<Record<string, MessageKey>> = {
	Work: 'incomeGroup.Work',
	Investments: 'incomeGroup.Investments',
	Other: 'incomeGroup.Other'
};

/** Display label of an asset type from `networth.ASSETS`. */
export function assetName(name: string): string {
	return name in ASSET_KEYS ? t(ASSET_KEYS[name]) : name;
}

/** Display label of a liquidity bucket from `networth.LIQUIDITY`. */
export function liquidityName(name: string): string {
	return name in LIQUIDITY_KEYS ? t(LIQUIDITY_KEYS[name]) : name;
}

/** Display label of an income group from `income.GROUPS`. */
export function incomeGroupName(name: string): string {
	return name in INCOME_GROUP_KEYS ? t(INCOME_GROUP_KEYS[name]) : name;
}

/** The colour of each of `names` in the order they come: the first eight get a slot of their
 * own, in order, and the rest share the colour of the rest. For series with no fixed slot,
 * like the categories of spending, largest first. */
export function inOrder(names: readonly string[]): Map<string, string> {
	return new Map(
		names.map((name, index) => [name, color(index < 8 ? ((index + 1) as Slot) : null)])
	);
}

/** Canonical colour map for household members, anchored to the app's configured `everyone`
 * order so each person wears the same colour on Overview, Investments, and Cash Flow regardless
 * of who has figures in a given view or period. */
export function personColorMap(
	everyone: readonly string[],
	names: readonly string[] = everyone
): Map<string, string> {
	const order = [...everyone, ...names.filter((name) => !everyone.includes(name))];
	return new Map(
		names.map((name) => {
			const idx = order.indexOf(name);
			return [name, color(idx >= 0 && idx < 8 ? ((idx + 1) as Slot) : null)];
		})
	);
}

/** Semantic tokens that share a palette hue with a categorical `--data-*` slot in both themes.
 * Reserving the colliding slot alongside the semantic token keeps Pass 2 from assigning an
 * identical hue to another slice in the same chart. */
const SEMANTIC_SLOT_COLLISIONS: Readonly<Record<string, Slot>> = {
	'var(--asset-pillar-3a)': 2,
	'var(--asset-cash)': 3,
	'var(--liquidity-frozen)': 7,
	'var(--asset-options)': 8
};

/** Deterministic, rank-independent colour map for named series (instruments, accounts,
 * currencies). When a `preferred` semantic colour (such as `assetColor`) is supplied and has
 * not yet been claimed in the same chart, the first item with that preference wears it so
 * single-asset holdings match Overview and HoldingsMap; remaining items take unused `--data-*`
 * slots in canonical key order so switching date ranges never scrambles colours. */
export function stableColorMap(
	keys: readonly string[],
	preferred?: ReadonlyMap<string, string>
): Map<string, string> {
	const assigned = new Map<string, string>();
	const used = new Set<string>();
	const sorted = [...new Set(keys)].sort((a, b) => a.localeCompare(b));

	// Pass 1: claim preferred semantic colours (e.g. asset-class tokens) when unique.
	if (preferred) {
		for (const key of sorted) {
			const pref = preferred.get(key);
			if (!pref || pref === 'var(--data-other)') continue;
			const collidingSlot = SEMANTIC_SLOT_COLLISIONS[pref];
			const collidingColor = collidingSlot ? color(collidingSlot) : undefined;
			if (!used.has(pref) && (!collidingColor || !used.has(collidingColor))) {
				assigned.set(key, pref);
				used.add(pref);
				if (collidingColor) used.add(collidingColor);
			}
		}
	}

	// Pass 2: assign remaining keys to unused categorical slots in canonical key order.
	let slotIndex = 0;
	for (const key of sorted) {
		if (assigned.has(key)) continue;
		let chosen = 'var(--data-other)';
		while (slotIndex < 8) {
			const candidate = color((slotIndex + 1) as Slot);
			slotIndex += 1;
			if (!used.has(candidate)) {
				chosen = candidate;
				used.add(candidate);
				break;
			}
		}
		assigned.set(key, chosen);
	}
	return assigned;
}
