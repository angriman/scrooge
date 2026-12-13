import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	activeHtmlElement,
	focusIfFinePointer,
	isCoarsePointer,
	resolveReturnFocus,
	rowButtonById
} from './focus.js';

const originalWindow = globalThis.window;
const originalDocument = globalThis.document;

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
	if (originalDocument === undefined) {
		delete (globalThis as { document?: unknown }).document;
	} else {
		Object.defineProperty(globalThis, 'document', {
			value: originalDocument,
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

describe('return focus helpers', () => {
	it('returns null safely in SSR when document is absent', () => {
		delete (globalThis as { document?: unknown }).document;
		expect(activeHtmlElement()).toBeNull();
		expect(rowButtonById('holding-ACME')).toBeNull();
		expect(resolveReturnFocus(null, ['holding-ACME'])).toBeNull();
	});

	it('prefers connected trigger element, otherwise falls back to first matching row button', () => {
		const primaryBtn = { id: 'btn-primary' } as unknown as HTMLElement;
		const fallbackBtn = { id: 'btn-fallback' } as unknown as HTMLElement;
		Object.defineProperty(globalThis, 'document', {
			value: {
				getElementById: (id: string) => {
					if (id === 'row-a') return { querySelector: () => primaryBtn };
					if (id === 'row-b') return { querySelector: () => fallbackBtn };
					return null;
				}
			},
			configurable: true,
			writable: true
		});

		const connected = { isConnected: true } as unknown as HTMLElement;
		const detached = { isConnected: false } as unknown as HTMLElement;

		expect(resolveReturnFocus(connected, ['row-a'])).toBe(connected);
		expect(resolveReturnFocus(detached, [null, 'missing', 'row-a', 'row-b'])).toBe(primaryBtn);
		expect(resolveReturnFocus(null, ['missing', 'row-b'])).toBe(fallbackBtn);
		expect(resolveReturnFocus(null, ['missing', undefined])).toBeNull();
	});
});
