import { describe, expect, it, vi } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	createLegendInteraction,
	formatFilteredTitle,
	hasHiddenSeries,
	includesBreakdownTitle,
	isSeriesIsolated,
	isolateSeries,
	pruneHidden,
	toggleSeries
} from './seriesFilter.js';

describe('pruneHidden', () => {
	it('returns the same empty set when nothing is hidden', () => {
		const empty = new Set<string>();
		expect(pruneHidden(['a', 'b'], empty)).toBe(empty);
	});

	it('keeps valid hidden keys without reallocating when unchanged', () => {
		const hidden = new Set(['a']);
		expect(pruneHidden(['a', 'b'], hidden)).toBe(hidden);
	});

	it('drops keys that are no longer present', () => {
		expect([...pruneHidden(['a', 'b'], new Set(['a', 'stale']))]).toEqual(['a']);
	});

	it('resets to empty when remaining keys would all be hidden', () => {
		expect(pruneHidden(['a', 'b'], new Set(['a', 'b', 'c'])).size).toBe(0);
		expect(pruneHidden(['a'], new Set(['a'])).size).toBe(0);
		expect(pruneHidden([], new Set(['a'])).size).toBe(0);
	});
});

describe('hasHiddenSeries', () => {
	it('is true only when at least one active key is hidden', () => {
		expect(hasHiddenSeries(['a', 'b'], new Set())).toBe(false);
		expect(hasHiddenSeries(['a', 'b'], new Set(['stale']))).toBe(false);
		expect(hasHiddenSeries(['a', 'b'], new Set(['b']))).toBe(true);
	});
});

describe('isSeriesIsolated', () => {
	it('is true iff key is the only visible series among multiple keys', () => {
		expect(isSeriesIsolated(['a', 'b', 'c'], new Set(['b', 'c']), 'a')).toBe(true);
		expect(isSeriesIsolated(['a', 'b'], new Set(['b']), 'a')).toBe(true);
		expect(isSeriesIsolated(['a', 'b', 'c'], new Set(['b', 'c', 'stale']), 'a')).toBe(true);
	});

	it('is false when more than one series is visible, key is hidden, unknown, or sole series', () => {
		expect(isSeriesIsolated(['a', 'b', 'c'], new Set(['b']), 'a')).toBe(false);
		expect(isSeriesIsolated(['a', 'b', 'c'], new Set(), 'a')).toBe(false);
		expect(isSeriesIsolated(['a', 'b', 'c'], new Set(['a', 'b']), 'a')).toBe(false);
		expect(isSeriesIsolated(['a', 'b'], new Set(['b']), 'unknown')).toBe(false);
		expect(isSeriesIsolated(['a'], new Set(), 'a')).toBe(false);
	});
});

describe('toggleSeries', () => {
	it('hides a visible series and restores a hidden series', () => {
		const keys = ['a', 'b', 'c'];
		const afterHide = toggleSeries(keys, new Set(), 'a');
		expect([...afterHide]).toEqual(['a']);
		const afterShow = toggleSeries(keys, afterHide, 'a');
		expect([...afterShow]).toEqual([]);
	});

	it('restores all series when hiding the last visible series', () => {
		expect([...toggleSeries(['a', 'b'], new Set(['a']), 'b')]).toEqual([]);
		expect([...toggleSeries(['a', 'b', 'c'], new Set(['a', 'b']), 'c')]).toEqual([]);
	});

	it('is a no-op on unknown keys or single-item lists and prunes stale keys', () => {
		expect([...toggleSeries(['a', 'b'], new Set(['a', 'stale']), 'unknown')]).toEqual(['a']);
		expect([...toggleSeries(['a'], new Set(), 'a')]).toEqual([]);
		expect([...toggleSeries([], new Set(), 'a')]).toEqual([]);
	});
});

describe('isolateSeries', () => {
	it('hides all other series from all-visible, partial, or target-hidden states', () => {
		const keys = ['a', 'b', 'c'];
		expect([...isolateSeries(keys, new Set(), 'b')].sort()).toEqual(['a', 'c']);
		expect([...isolateSeries(keys, new Set(['a']), 'b')].sort()).toEqual(['a', 'c']);
		expect([...isolateSeries(keys, new Set(['b']), 'b')].sort()).toEqual(['a', 'c']);
	});

	it('restores all series when the target is already isolated', () => {
		expect([...isolateSeries(['a', 'b', 'c'], new Set(['a', 'c']), 'b')]).toEqual([]);
		expect([...isolateSeries(['liquid', 'frozen'], new Set(['frozen']), 'liquid')]).toEqual([]);
	});

	it('returns an empty set for <= 1 key or unknown keys', () => {
		expect([...isolateSeries(['a'], new Set(), 'a')]).toEqual([]);
		expect([...isolateSeries([], new Set(), 'a')]).toEqual([]);
		expect([...isolateSeries(['a', 'b'], new Set(['a']), 'unknown')]).toEqual([]);
	});
});

describe('createLegendInteraction', () => {
	function setup(keys: string[], initial: string[] = []) {
		let hidden: ReadonlySet<string> = new Set(initial);
		let clock = 1000;
		const changes: string[][] = [];
		const interaction = createLegendInteraction({
			getKeys: () => keys,
			getHidden: () => hidden,
			onchange: (next) => {
				hidden = next;
				changes.push([...next].sort());
			},
			now: () => clock
		});
		return {
			interaction,
			getHidden: () => [...hidden].sort(),
			changes,
			advance: (ms: number) => {
				clock += ms;
			}
		};
	}

	it('handles single pointer click (detail 1) and keyboard click (detail 0)', () => {
		const ctx = setup(['a', 'b', 'c']);
		ctx.interaction.onclick('a', { detail: 1, shiftKey: false });
		expect(ctx.getHidden()).toEqual(['a']);

		ctx.interaction.onclick('a', { detail: 0, shiftKey: false });
		expect(ctx.getHidden()).toEqual([]);
	});

	it('isolates on fast double-click from all-visible (click 1 -> click 2 -> dblclick)', () => {
		const ctx = setup(['a', 'b', 'c']);
		ctx.interaction.onclick('a', { detail: 1, shiftKey: false });
		expect(ctx.getHidden()).toEqual(['a']);
		ctx.advance(80);
		ctx.interaction.onclick('a', { detail: 2, shiftKey: false });
		expect(ctx.getHidden()).toEqual(['a']); // detail >= 2 ignored
		ctx.interaction.ondblclick('a');
		expect(ctx.getHidden()).toEqual(['b', 'c']);
	});

	it('restores all on fast double-click when ALREADY isolated (snapshot rollback)', () => {
		const ctx = setup(['a', 'b', 'c'], ['b', 'c']);
		// Click 1 fires first and resets hidden to empty (hiding last visible)
		ctx.interaction.onclick('a', { detail: 1, shiftKey: false });
		expect(ctx.getHidden()).toEqual([]);
		ctx.advance(80);
		ctx.interaction.onclick('a', { detail: 2, shiftKey: false });
		// dblclick resolves against pre-click snapshot (['b', 'c']), so it restores all
		ctx.interaction.ondblclick('a');
		expect(ctx.getHidden()).toEqual([]);
	});

	it('restores all on fast double-click for a 2-series chart when already isolated', () => {
		const ctx = setup(['liquid', 'frozen'], ['frozen']);
		ctx.interaction.onclick('liquid', { detail: 1, shiftKey: false });
		expect(ctx.getHidden()).toEqual([]);
		ctx.advance(50);
		ctx.interaction.onclick('liquid', { detail: 2, shiftKey: false });
		ctx.interaction.ondblclick('liquid');
		expect(ctx.getHidden()).toEqual([]);
	});

	it('handles direct synthetic dblclick without a preceding click', () => {
		const ctx = setup(['a', 'b', 'c']);
		ctx.interaction.ondblclick('b');
		expect(ctx.getHidden()).toEqual(['a', 'c']);
		ctx.interaction.ondblclick('b');
		expect(ctx.getHidden()).toEqual([]);
	});

	it('ignores stale pending snapshot outside the double-click window', () => {
		const ctx = setup(['a', 'b', 'c'], ['b', 'c']);
		ctx.interaction.onclick('a', { detail: 1, shiftKey: false });
		expect(ctx.getHidden()).toEqual([]);
		ctx.advance(1000);
		// Window expired: dblclick resolves against current state (all visible) and isolates 'a'
		ctx.interaction.ondblclick('a');
		expect(ctx.getHidden()).toEqual(['b', 'c']);
	});

	it('isolates and restores on Shift+Click', () => {
		const ctx = setup(['a', 'b', 'c']);
		ctx.interaction.onclick('b', { detail: 1, shiftKey: true });
		expect(ctx.getHidden()).toEqual(['a', 'c']);
		ctx.interaction.onclick('b', { detail: 1, shiftKey: true });
		expect(ctx.getHidden()).toEqual([]);
	});

	it('isolates and restores on Shift+Enter and Shift+Space keydown with preventDefault', () => {
		const ctx = setup(['a', 'b', 'c']);
		const preventEnter = vi.fn();
		ctx.interaction.onkeydown('a', { key: 'Enter', shiftKey: true, preventDefault: preventEnter });
		expect(preventEnter).toHaveBeenCalledOnce();
		expect(ctx.getHidden()).toEqual(['b', 'c']);

		const preventSpace = vi.fn();
		ctx.interaction.onkeydown('a', { key: ' ', shiftKey: true, preventDefault: preventSpace });
		expect(preventSpace).toHaveBeenCalledOnce();
		expect(ctx.getHidden()).toEqual([]);

		// Plain Enter without Shift is left to native button click
		const preventPlain = vi.fn();
		ctx.interaction.onkeydown('a', { key: 'Enter', shiftKey: false, preventDefault: preventPlain });
		expect(preventPlain).not.toHaveBeenCalled();
	});

	it('clears hidden state and pending snapshot on reset()', () => {
		const ctx = setup(['a', 'b', 'c'], ['a']);
		ctx.interaction.reset();
		expect(ctx.getHidden()).toEqual([]);
	});
});

describe('formatFilteredTitle & includesBreakdownTitle', () => {
	const labels: Record<string, string> = {
		cash: 'Cash',
		etfs: 'ETFs',
		stocks: 'Stocks',
		bonds: 'Bonds'
	};
	const nameOf = (key: string) => labels[key] ?? key;

	it('returns the base title when nothing is hidden', () => {
		expect(formatFilteredTitle('Net worth', ['cash', 'etfs'], new Set(), nameOf)).toBe('Net worth');
	});

	it('uses "without ..." when hidden count is less than or equal to visible count', () => {
		expect(
			formatFilteredTitle('Net worth', ['cash', 'etfs', 'stocks'], new Set(['bonds']), nameOf)
		).toBe('Net worth without Bonds');
		expect(
			formatFilteredTitle('Net worth', ['cash', 'etfs'], new Set(['stocks', 'bonds']), nameOf)
		).toBe('Net worth without Stocks and Bonds');
	});

	it('lists the kept names when fewer series stay visible than are hidden', () => {
		expect(
			formatFilteredTitle('Net worth', ['etfs'], new Set(['cash', 'stocks', 'bonds']), nameOf)
		).toBe('ETFs');
		expect(
			formatFilteredTitle('Portfolio', ['cash', 'etfs'], new Set(['stocks', 'bonds', 'gold']))
		).toBe('cash and etfs');
	});

	it('localizes the excluded title in Italian', () => {
		setLanguage('it');
		try {
			expect(
				formatFilteredTitle('Patrimonio netto', ['cash', 'etfs'], new Set(['stocks']), nameOf)
			).toBe('Patrimonio netto senza Stocks');
		} finally {
			setLanguage('en');
		}
	});

	it('enables the breakdown suffix only when at least one series is visible and hidden <= visible', () => {
		expect(includesBreakdownTitle(3, 0)).toBe(true);
		expect(includesBreakdownTitle(2, 2)).toBe(true);
		expect(includesBreakdownTitle(1, 2)).toBe(false);
		expect(includesBreakdownTitle(0, 0)).toBe(false);
	});
});
