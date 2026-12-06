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
	const fakeTarget = (matchedSelector: string | null) =>
		({
			closest: (selector: string) => {
				if (!matchedSelector) return null;
				const parts = selector.split(',').map((part) => part.trim());
				return parts.includes(matchedSelector) ? {} : null;
			}
		}) as unknown as EventTarget;

	it('returns false for null or non-element targets and plain page elements', () => {
		expect(shouldKeepSidePanelOpen(null)).toBe(false);
		expect(shouldKeepSidePanelOpen({} as EventTarget)).toBe(false);
		expect(shouldKeepSidePanelOpen(fakeTarget(null))).toBe(false);
		expect(shouldKeepSidePanelOpen(fakeTarget('main'))).toBe(false);
	});

	it.each([
		'[aria-haspopup="dialog"]',
		'[data-sidepanel-trigger]',
		'[role="dialog"]',
		'[role="alertdialog"]',
		'[data-popover-content]',
		'[data-dialog-content]',
		'[data-dialog-overlay]',
		'[data-alert-dialog-overlay]',
		'[data-select-content]',
		'[data-dropdown-menu-content]'
	])('returns true when clicking inside %s', (selector) => {
		expect(shouldKeepSidePanelOpen(fakeTarget(selector))).toBe(true);
	});
});
