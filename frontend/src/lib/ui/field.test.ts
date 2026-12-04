import { describe, expect, it } from 'vitest';
import { controlClass } from './field.js';

describe('controlClass', () => {
	it('includes responsive 44px mobile / 32px desktop heights and semantic border tokens', () => {
		const cls = controlClass();
		expect(cls).toContain('h-11');
		expect(cls).toContain('sm:h-8');
		expect(cls).toContain('border-line');
		expect(cls).toContain('bg-raised');
		expect(cls).toContain('focus:border-brand');
		expect(cls).not.toContain('font-mono');
	});

	it('applies monospace and invalid tokens when requested', () => {
		const cls = controlClass({ mono: true, invalid: true, className: 'w-full' });
		expect(cls).toContain('font-mono');
		expect(cls).toContain('border-loss');
		expect(cls).toContain('focus:border-loss');
		expect(cls).toContain('w-full');
		expect(cls).not.toContain('border-line');
	});
});
