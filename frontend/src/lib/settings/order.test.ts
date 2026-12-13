import { afterEach, describe, expect, it, vi } from 'vitest';
import { moveListItem, restoreMoveFocus } from './order.js';

const originalDocument = globalThis.document;
const originalCss = globalThis.CSS;

afterEach(() => {
	vi.restoreAllMocks();
	if (originalDocument === undefined) {
		delete (globalThis as { document?: unknown }).document;
	} else {
		Object.defineProperty(globalThis, 'document', {
			value: originalDocument,
			configurable: true,
			writable: true
		});
	}
	if (originalCss === undefined) {
		delete (globalThis as { CSS?: unknown }).CSS;
	} else {
		Object.defineProperty(globalThis, 'CSS', {
			value: originalCss,
			configurable: true,
			writable: true
		});
	}
});

describe('moveListItem', () => {
	it('swaps adjacent items without mutating the source array and handles out-of-bounds moves', () => {
		const original = ['CHF', 'USD', 'EUR'];
		expect(moveListItem(original, 1, -1)).toEqual(['USD', 'CHF', 'EUR']);
		expect(moveListItem(original, 1, 1)).toEqual(['CHF', 'EUR', 'USD']);
		expect(moveListItem(original, 0, -1)).toEqual(['CHF', 'USD', 'EUR']);
		expect(moveListItem(original, 2, 1)).toEqual(['CHF', 'USD', 'EUR']);
		expect(moveListItem(original, -1, 1)).toEqual(['CHF', 'USD', 'EUR']);
		expect(moveListItem(original, 99, -1)).toEqual(['CHF', 'USD', 'EUR']);
		expect(original).toEqual(['CHF', 'USD', 'EUR']);
	});
});

describe('restoreMoveFocus', () => {
	it('prefers the same-direction move button and falls back to the opposite direction at edges', async () => {
		const upFocus = vi.fn();
		const downFocus = vi.fn();
		const selectors: string[] = [];

		Object.defineProperty(globalThis, 'CSS', {
			value: { escape: (value: string) => `esc(${value})` },
			configurable: true,
			writable: true
		});
		Object.defineProperty(globalThis, 'document', {
			value: {
				querySelector: (selector: string) => {
					selectors.push(selector);
					if (selector.includes('[data-move="up"]')) return { focus: upFocus };
					if (selector.includes('[data-move="down"]')) return { focus: downFocus };
					return null;
				}
			},
			configurable: true,
			writable: true
		});

		await restoreMoveFocus('data-currency', 'CHF', -1);
		expect(upFocus).toHaveBeenCalledTimes(1);
		expect(downFocus).not.toHaveBeenCalled();
		expect(selectors).toEqual(['button[data-currency="esc(CHF)"][data-move="up"]:not(:disabled)']);

		// When the preferred direction is disabled (returns null), falls back to the opposite button.
		selectors.length = 0;
		Object.defineProperty(globalThis, 'document', {
			value: {
				querySelector: (selector: string) => {
					selectors.push(selector);
					if (selector.includes('[data-move="down"]')) return { focus: downFocus };
					return null;
				}
			},
			configurable: true,
			writable: true
		});

		await restoreMoveFocus('data-rule-key', 'rules.yaml#1', -1);
		expect(downFocus).toHaveBeenCalledTimes(1);
		expect(selectors).toEqual([
			'button[data-rule-key="esc(rules.yaml#1)"][data-move="up"]:not(:disabled)',
			'button[data-rule-key="esc(rules.yaml#1)"][data-move="down"]:not(:disabled)'
		]);
	});

	it('is a safe no-op in SSR when document is absent', async () => {
		delete (globalThis as { document?: unknown }).document;
		await expect(restoreMoveFocus('data-benchmark', 'VT', 1)).resolves.toBeUndefined();
	});
});
