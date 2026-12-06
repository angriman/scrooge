// Pure helpers for Settings -> Benchmarks (Yahoo Finance ticker list).

import { t } from '#lib/i18n/index.svelte.js';

export function normalizeTicker(raw: string): string {
	return raw.trim().toUpperCase();
}

export function addBenchmark(current: readonly string[], raw: string): string[] {
	const symbol = normalizeTicker(raw);
	if (!symbol || /\s/.test(symbol) || current.includes(symbol)) return [...current];
	return [...current, symbol];
}

export function removeBenchmark(current: readonly string[], symbol: string): string[] {
	return current.filter((item) => item !== symbol);
}

export function moveBenchmark(current: readonly string[], index: number, delta: -1 | 1): string[] {
	const target = index + delta;
	if (index < 0 || target < 0 || index >= current.length || target >= current.length) {
		return [...current];
	}
	const next = [...current];
	[next[index], next[target]] = [next[target], next[index]];
	return next;
}

export function missingDefaults(defaults: readonly string[], current: readonly string[]): string[] {
	const active = new Set(current);
	return defaults.filter((symbol) => !active.has(symbol));
}

export function matchesDefaults(current: readonly string[], defaults: readonly string[]): boolean {
	return (
		current.length === defaults.length &&
		current.every((symbol, index) => symbol === defaults[index])
	);
}

/** Localized status line describing the current benchmark ticker list. */
export function benchmarksStatusLabel(count: number, configured: boolean): string {
	if (count === 0) return t('settings.benchmarksStatusEmpty');
	if (!configured) {
		return count === 1
			? t('settings.benchmarksStatusDefaultOne')
			: t('settings.benchmarksStatusDefault', { count });
	}
	return count === 1
		? t('settings.benchmarksStatusCustomOne')
		: t('settings.benchmarksStatusCustom', { count });
}

/** Singular/plural confirmation copy when clearing all configured benchmarks. */
export function benchmarksClearConfirmMessage(count: number): string {
	return count === 1
		? t('settings.benchmarksConfirmClearOne')
		: t('settings.benchmarksConfirmClear', { count });
}
