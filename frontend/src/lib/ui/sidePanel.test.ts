import { describe, expect, it } from 'vitest';
import { lockScroll, shouldKeepSidePanelOpen } from './sidePanel.js';

describe('SidePanel scroll lock', () => {
	it('locks the page scroll and restores the previous overflow on release', () => {
		const style = { overflow: 'auto' };
		const release = lockScroll(style);
		expect(style.overflow).toBe('hidden');
		release();
		expect(style.overflow).toBe('auto');
	});

	it('restores an unset overflow to unset', () => {
		const style = { overflow: '' };
		const release = lockScroll(style);
		expect(style.overflow).toBe('hidden');
		release();
		expect(style.overflow).toBe('');
	});
});

describe('shouldKeepSidePanelOpen', () => {
	const fakeTarget = (matched: boolean) =>
		({
			closest: (selector: string) => (matched && selector.includes('aria-haspopup') ? {} : null)
		}) as unknown as EventTarget;

	it('returns false for null or non-element targets and plain page elements', () => {
		expect(shouldKeepSidePanelOpen(null)).toBe(false);
		expect(shouldKeepSidePanelOpen({} as EventTarget)).toBe(false);
		expect(shouldKeepSidePanelOpen(fakeTarget(false))).toBe(false);
	});

	it('returns true when clicking another side-panel trigger or nested modal/popover', () => {
		expect(shouldKeepSidePanelOpen(fakeTarget(true))).toBe(true);
	});
});
