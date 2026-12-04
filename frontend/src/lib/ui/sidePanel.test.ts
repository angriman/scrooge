import { describe, expect, it } from 'vitest';
import { lockScroll } from './sidePanel.js';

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
