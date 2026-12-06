import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { lockScroll, shouldKeepSidePanelOpen } from './sidePanel.js';

const sidePanelSource = readFileSync(new URL('./SidePanel.svelte', import.meta.url), 'utf8');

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

describe('SidePanel.svelte accessibility and layout invariants', () => {
	it('wraps long titles to 2 lines with a full-title fallback and top-aligns leading icons', () => {
		expect(sidePanelSource).toContain('flex min-w-0 items-start gap-3');
		expect(sidePanelSource).toContain('<div class="min-w-0 flex-1">');
		expect(sidePanelSource).toMatch(
			/<BitsDialog\.Title[\s\S]*?line-clamp-2[\s\S]*?break-words[\s\S]*?title=\{title \|\| undefined\}/
		);
		expect(sidePanelSource).not.toMatch(/<BitsDialog\.Title[^>]*truncate/);
	});

	it('pairs programmatic focus with an inset focus-visible ring and honors reduced motion', () => {
		expect(sidePanelSource).toContain('outline-none');
		expect(sidePanelSource).toContain('focus-visible:ring-2');
		expect(sidePanelSource).toContain('focus-visible:ring-inset');
		expect(sidePanelSource).toContain('focus-visible:ring-focus');
		expect(sidePanelSource).toContain('data-[state=open]:motion-reduce:animate-none');
		expect(sidePanelSource).toContain('data-[state=closed]:motion-reduce:animate-none');
	});

	it('keeps a 44px close hit target across the full-screen sheet breakpoint (< md) with a focus ring', () => {
		const closeMatch = sidePanelSource.match(/<BitsDialog\.Close[\s\S]*?>/);
		expect(closeMatch).not.toBeNull();
		const closeTag = closeMatch![0];
		expect(closeTag).toContain('size-11');
		expect(closeTag).toContain('md:m-0');
		expect(closeTag).toContain('md:size-8');
		expect(closeTag).not.toContain('sm:m-0');
		expect(closeTag).not.toContain('sm:size-8');
		expect(closeTag).toContain('focus-visible:outline-none');
		expect(closeTag).toContain('focus-visible:ring-2');
		expect(closeTag).toContain('focus-visible:ring-focus');
	});
});
