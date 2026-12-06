import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { Rule } from '#lib/types.js';
import RuleRow from './RuleRow.svelte';

afterEach(() => {
	setLanguage('en');
});

const noop = () => {};

function makeRule(overrides: Partial<Rule> = {}): Rule {
	return {
		file: 'rules.yaml',
		owner: null,
		position: 1,
		match: 'KONSUM',
		category: 'Groceries',
		direction: 'out',
		account: '',
		matches: 5,
		version: 'v1',
		fixed: null,
		counted: true,
		...overrides
	};
}

function renderRow(
	rule: Rule,
	options: { editable?: boolean; canMoveFile?: boolean } = {}
): string {
	return render(RuleRow, {
		props: {
			rule,
			canMoveFile: options.canMoveFile ?? false,
			editable: options.editable ?? true,
			first: true,
			last: true,
			ontry: noop,
			onedit: noop,
			onmoveto: noop,
			onmove: noop,
			onremove: noop
		}
	}).body;
}

describe('RuleRow clickable match count', () => {
	it('renders an accessible clickable button with dialog semantics when matches > 0', () => {
		const body = renderRow(makeRule({ match: 'KONSUM', matches: 5 }));

		expect(body).toContain('aria-haspopup="dialog"');
		expect(body).toContain('min-h-11');
		expect(body).toContain('sm:min-h-0');
		expect(body).toContain(
			'aria-label="would match 5 rows on its own — show matching transactions for KONSUM"'
		);
		expect(body).toContain('title="Show matching transactions"');
		expect(body).toContain('would match 5 rows on its own');
	});

	it('keeps the match count clickable even in read-only mode or for fixed rules', () => {
		const readOnlyBody = renderRow(makeRule({ matches: 1 }), { editable: false });
		expect(readOnlyBody).toContain('aria-haspopup="dialog"');
		expect(readOnlyBody).toContain('would match 1 row on its own');

		const fixedBody = renderRow(makeRule({ matches: 3, fixed: 'rules.yaml' }), {
			editable: true
		});
		expect(fixedBody).toContain('aria-haspopup="dialog"');
		expect(fixedBody).toContain('would match 3 rows on its own');
	});

	it('renders non-clickable text when matches is 0, null, or uncounted', () => {
		const zeroBody = renderRow(makeRule({ matches: 0 }));
		expect(zeroBody).not.toContain('aria-haspopup="dialog"');
		expect(zeroBody).toContain('would match no rows');

		const invalidBody = renderRow(makeRule({ matches: null, counted: true }));
		expect(invalidBody).not.toContain('aria-haspopup="dialog"');
		expect(invalidBody).toContain('not a pattern');
		expect(invalidBody).toContain('text-caution');

		const uncountedBody = renderRow(makeRule({ matches: null, counted: false }));
		expect(uncountedBody).not.toContain('aria-haspopup="dialog"');
		expect(uncountedBody).toContain('not counted: counting took too long');
	});

	it('localizes the clickable match count and aria-label in Italian', () => {
		setLanguage('it');
		const body = renderRow(makeRule({ match: 'KONSUM', matches: 4 }));

		expect(body).toContain('aria-haspopup="dialog"');
		expect(body).toContain(
			'aria-label="abbinerebbe 4 movimenti — mostra movimenti corrispondenti per KONSUM"'
		);
		expect(body).toContain('title="Mostra movimenti corrispondenti"');
		expect(body).toContain('abbinerebbe 4 movimenti');
	});
});
