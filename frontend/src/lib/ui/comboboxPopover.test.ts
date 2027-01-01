import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

const source = readFileSync(new URL('./ComboboxPopover.svelte', import.meta.url), 'utf8');

describe('ComboboxPopover.svelte', () => {
	it('positions its content fixed, so opening it never scrolls the page', () => {
		// The Command list scrolls its highlighted item into view before the popover is placed:
		// in an absolute layer at the top of the page, that scrolled the page away from the
		// trigger. A fixed layer is never brought into view by scrolling the page.
		const content = source.slice(source.indexOf('<Popover.Content'));
		expect(content.slice(0, content.indexOf('>'))).toContain('strategy="fixed"');
	});
});
