import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
import type { BaselineKind, BaselineOption } from '#lib/types.js';

const PRESET_NAME_KEYS: Readonly<Record<string, MessageKey>> = {
	sp500: 'baselines.name.sp500',
	nasdaq: 'baselines.name.nasdaq',
	msci_world: 'baselines.name.msci_world',
	all_world: 'baselines.name.all_world',
	gold: 'baselines.name.gold',
	tbills: 'baselines.name.tbills',
	global_bonds: 'baselines.name.global_bonds',
	'60_40': 'baselines.name.60_40',
	'80_20': 'baselines.name.80_20',
	permanent: 'baselines.name.permanent'
};

const PRESET_SUB_KEYS: Readonly<Record<string, MessageKey>> = {
	sp500: 'baselines.sub.sp500',
	nasdaq: 'baselines.sub.nasdaq',
	msci_world: 'baselines.sub.msci_world',
	all_world: 'baselines.sub.all_world',
	gold: 'baselines.sub.gold',
	tbills: 'baselines.sub.tbills',
	global_bonds: 'baselines.sub.global_bonds',
	'60_40': 'baselines.sub.60_40',
	'80_20': 'baselines.sub.80_20',
	permanent: 'baselines.sub.permanent'
};

export function normalizeBaselineKey(raw: string): string {
	const trimmed = raw.trim();
	if (!trimmed) return '';
	const lower = trimmed.toLowerCase();
	return lower in PRESET_NAME_KEYS ? lower : trimmed.toUpperCase();
}

export function baselineLabel(key: string): string {
	const lower = key.trim().toLowerCase();
	return lower in PRESET_NAME_KEYS ? t(PRESET_NAME_KEYS[lower]) : key;
}

export function baselineSubtitle(option: BaselineOption): string {
	const lower = option.key.trim().toLowerCase();
	return lower in PRESET_SUB_KEYS ? t(PRESET_SUB_KEYS[lower]) : option.symbols.join(' · ');
}

export function parseCompareParam(raw: string | null): string[] {
	if (!raw) return [];
	const seen = new Set<string>();
	const result: string[] = [];
	for (const part of raw.split(/[|,]/)) {
		const normalized = normalizeBaselineKey(part);
		if (normalized && !seen.has(normalized)) {
			seen.add(normalized);
			result.push(normalized);
		}
	}
	return result;
}

export function sanitizeCompareParam(raw: string | null): string | null {
	const parsed = parseCompareParam(raw);
	return parsed.length ? parsed.join('|') : null;
}

export function compareParamFor(
	selected: ReadonlySet<string>,
	options: readonly BaselineOption[] = []
): string | null {
	if (!selected.size) return null;
	const ordered: string[] = [];
	const remaining = new Set(selected);
	for (const option of options) {
		if (remaining.delete(option.key)) {
			ordered.push(option.key);
		}
	}
	for (const extra of remaining) {
		ordered.push(extra);
	}
	return ordered.length ? ordered.join('|') : null;
}

export function compareButtonLabel(selected: readonly string[]): string {
	if (selected.length === 0) return t('baselines.button');
	if (selected.length === 1) return baselineLabel(selected[0]);
	return t('baselines.count', { count: selected.length });
}

export interface BaselineGroup {
	kind: BaselineKind;
	heading: string;
	items: BaselineOption[];
}

export function groupBaselines(
	options: readonly BaselineOption[],
	selected: readonly string[] = []
): BaselineGroup[] {
	const buckets: Record<BaselineKind, BaselineOption[]> = {
		asset: [],
		portfolio: [],
		custom: []
	};
	const known = new Set<string>();
	for (const option of options) {
		known.add(option.key);
		buckets[option.kind].push(option);
	}
	for (const raw of selected) {
		const key = normalizeBaselineKey(raw);
		if (key && !known.has(key)) {
			known.add(key);
			buckets.custom.push({ key, kind: 'custom', symbols: [key] });
		}
	}
	const headings: Record<BaselineKind, string> = {
		asset: t('baselines.groupAssets'),
		portfolio: t('baselines.groupPortfolios'),
		custom: t('baselines.groupCustom')
	};
	return (['asset', 'portfolio', 'custom'] as const)
		.filter((kind) => buckets[kind].length > 0)
		.map((kind) => ({ kind, heading: headings[kind], items: buckets[kind] }));
}
