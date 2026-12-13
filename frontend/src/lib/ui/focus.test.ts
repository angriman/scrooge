import { afterEach, describe, expect, it, vi } from 'vitest';
import { focusIfFinePointer, isCoarsePointer } from './focus.js';

const originalWindow = globalThis.window;

afterEach(() => {
	vi.restoreAllMocks();
	if (originalWindow === undefined) {
		delete (globalThis as { window?: unknown }).window;
	} else {
		Object.defineProperty(globalThis, 'window', {
			value: originalWindow,
			configurable: true,
			writable: true
		});
	}
});

function stubWindow(windowValue: unknown) {
	Object.defineProperty(globalThis, 'window', {
		value: windowValue,
		configurable: true,
		writable: true
	});
}

describe('isCoarsePointer', () => {
	it('returns false in SSR when window or matchMedia is absent', () => {
		delete (globalThis as { window?: unknown }).window;
		expect(isCoarsePointer()).toBe(false);

		stubWindow({});
		expect(isCoarsePointer()).toBe(false);
	});

	it('reflects window.matchMedia("(pointer: coarse)").matches', () => {
		const queries: string[] = [];
		stubWindow({
			matchMedia: (query: string) => {
				queries.push(query);
				return { matches: true };
			}
		});
		expect(isCoarsePointer()).toBe(true);
		expect(queries).toEqual(['(pointer: coarse)']);

		stubWindow({
			matchMedia: () => ({ matches: false })
		});
		expect(isCoarsePointer()).toBe(false);
	});
});

describe('focusIfFinePointer', () => {
	it('focuses with preventScroll on fine pointers and skips null or coarse pointers', () => {
		const focus = vi.fn();
		const el = { focus } as unknown as HTMLElement;

		focusIfFinePointer(null);
		expect(focus).not.toHaveBeenCalled();

		stubWindow({ matchMedia: () => ({ matches: false }) });
		focusIfFinePointer(el);
		expect(focus).toHaveBeenCalledTimes(1);
		expect(focus).toHaveBeenLastCalledWith({ preventScroll: true });

		stubWindow({ matchMedia: () => ({ matches: true }) });
		focusIfFinePointer(el);
		expect(focus).toHaveBeenCalledTimes(1);
	});
});
