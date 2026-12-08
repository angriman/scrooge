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
		kind: null,
		matches: 5,
		version: 'v1',
		fixed: null,
		counted: true,
		...overrides
	};
}

function renderRow(
	rule: Rule,
	options: {
		editable?: boolean;
		canMoveFile?: boolean;
		first?: boolean;
		last?: boolean;
		reorderDisabled?: boolean;
		moving?: boolean;
	} = {}
): string {
	return render(RuleRow, {
		props: {
			rule,
			canMoveFile: options.canMoveFile ?? false,
			editable: options.editable ?? true,
			first: options.first ?? true,
			last: options.last ?? true,
			reorderDisabled: options.reorderDisabled ?? false,
			moving: options.moving ?? false,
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

describe('RuleRow reorder locking while filtered', () => {
	function buttonTag(html: string, marker: string): string {
		const idx = html.indexOf(marker);
		expect(idx, `missing marker ${marker}`).toBeGreaterThan(-1);
		const start = html.lastIndexOf('<button', idx);
		const end = html.indexOf('>', idx);
		return html.slice(start, end + 1);
	}

	function hasDisabledAttr(tag: string): boolean {
		const withoutClass = tag.replace(/\sclass="[^"]*"/, '');
		return /\sdisabled(?:=""|\s|>)/.test(withoutClass);
	}

	it('disables only move-up and move-down buttons when reorderDisabled is true while keeping other actions active', () => {
		const body = renderRow(makeRule({ match: 'KONSUM', position: 4, matches: 3 }), {
			editable: true,
			canMoveFile: true,
			first: false,
			last: false,
			reorderDisabled: true
		});

		const upTag = buttonTag(body, 'data-move="up"');
		const downTag = buttonTag(body, 'data-move="down"');
		expect(hasDisabledAttr(upTag)).toBe(true);
		expect(hasDisabledAttr(downTag)).toBe(true);
		expect(upTag).toContain('title="Clear filters to change rule order."');
		expect(downTag).toContain('title="Clear filters to change rule order."');

		// All other row interactions stay enabled and position remains visible.
		expect(body).toContain('>4<');
		expect(hasDisabledAttr(buttonTag(body, 'aria-label="Try KONSUM"'))).toBe(false);
		expect(hasDisabledAttr(buttonTag(body, 'aria-label="Move KONSUM to another rules list"'))).toBe(
			false
		);
		expect(hasDisabledAttr(buttonTag(body, 'aria-label="Edit the rule KONSUM"'))).toBe(false);
		expect(hasDisabledAttr(buttonTag(body, 'aria-label="Remove the rule KONSUM"'))).toBe(false);
		expect(hasDisabledAttr(buttonTag(body, 'aria-haspopup="dialog"'))).toBe(false);
	});

	it('keeps move-up and move-down enabled for middle rows when unfiltered and preserves aria-busy during moves', () => {
		const body = renderRow(makeRule({ match: 'KONSUM', position: 2 }), {
			editable: true,
			first: false,
			last: false,
			reorderDisabled: false,
			moving: true
		});

		const upTag = buttonTag(body, 'data-move="up"');
		const downTag = buttonTag(body, 'data-move="down"');
		expect(hasDisabledAttr(upTag)).toBe(false);
		expect(hasDisabledAttr(downTag)).toBe(false);
		expect(upTag).toContain('aria-busy="true"');
		expect(downTag).toContain('aria-busy="true"');
		expect(upTag).toContain('title="Tried earlier"');
		expect(downTag).toContain('title="Tried later"');
	});

	it('localizes the reorder-disabled tooltip in Italian', () => {
		setLanguage('it');
		const body = renderRow(makeRule({ match: 'KONSUM' }), {
			editable: true,
			first: false,
			last: false,
			reorderDisabled: true
		});

		expect(buttonTag(body, 'data-move="up"')).toContain(
			'title="Azzera i filtri per cambiare l’ordine delle regole."'
		);
		expect(buttonTag(body, 'data-move="down"')).toContain(
			'title="Azzera i filtri per cambiare l’ordine delle regole."'
		);
	});
});

describe('RuleRow account scope and kind override metadata chips', () => {
	it('omits metadata chips when account and kind are unset', () => {
		const body = renderRow(makeRule({ account: '', kind: null }));
		expect(body).not.toContain('Account:');
		expect(body).not.toContain('Kind:');
		expect(body).not.toContain('border-line bg-sunken');
		expect(body).not.toContain('max-w-44');
	});

	it('renders subtle aligned chips with sr-only labels for account and kind', () => {
		const body = renderRow(makeRule({ account: 'Revolut CHF', kind: 'transfer' }));
		expect(body).toContain('Account:');
		expect(body).toContain('Revolut CHF');
		expect(body).toContain('Kind:');
		expect(body).toContain('Transfers');
		expect(body).toContain('rounded-control border border-line bg-sunken');
		expect(body).toContain('max-w-44');
		expect(body).toContain('sr-only');
		expect(body).toContain('title="Revolut CHF"');
		expect(body).toContain('title="Transfers"');
	});

	it('renders each chip independently and localizes labels in Italian', () => {
		const acctOnly = renderRow(makeRule({ account: 'Migros', kind: null }));
		expect(acctOnly).toContain('Account:');
		expect(acctOnly).toContain('Migros');
		expect(acctOnly).not.toContain('Kind:');

		setLanguage('it');
		const kindAndAcct = renderRow(makeRule({ account: 'Revolut CHF', kind: 'commission' }));
		expect(kindAndAcct).toContain('Conto:');
		expect(kindAndAcct).toContain('Revolut CHF');
		expect(kindAndAcct).toContain('Tipo:');
		expect(kindAndAcct).toContain('Commissioni');
	});
});
