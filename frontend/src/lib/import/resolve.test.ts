import { describe, expect, it } from 'vitest';
import type { Upload } from '#lib/types.js';
import {
	isIsoDate,
	showManualMaturities,
	syncResolveDraft,
	validateResolution,
	type ResolveDraft
} from './resolve.js';

describe('isIsoDate', () => {
	it('accepts valid YYYY-MM-DD calendar dates including leap days', () => {
		expect(isIsoDate('2026-12-24')).toBe(true);
		expect(isIsoDate(' 2028-02-29 ')).toBe(true);
		expect(isIsoDate('2026-01-01')).toBe(true);
	});

	it('rejects malformed strings and impossible calendar dates', () => {
		for (const bad of [
			'',
			'   ',
			'20261224',
			'2026-2-5',
			'2026-02-29',
			'2026-02-30',
			'2026-13-01'
		]) {
			expect(isIsoDate(bad)).toBe(false);
		}
	});
});

describe('syncResolveDraft', () => {
	const empty: ResolveDraft = { held: null, tabs: {}, maturities: {} };

	it('initializes blank selections for a new held token', () => {
		const answer: Upload = {
			held: 'tok-1',
			instruments: ['ACME', 'WIDG'],
			bills: ['912797ZZ1'],
			errors: ['Missing metadata']
		};
		expect(syncResolveDraft(empty, answer)).toEqual({
			held: 'tok-1',
			tabs: { ACME: '', WIDG: '' },
			maturities: { '912797ZZ1': '' }
		});
	});

	it('preserves user entries when the same held token stays active and drops resolved bills', () => {
		const prev: ResolveDraft = {
			held: 'tok-1',
			tabs: { ACME: 'Stocks', WIDG: 'ETFs' },
			maturities: { '912797ZZ1': '2026-12-24', '912797YY2': '2027-01-15' }
		};
		const answer: Upload = {
			held: 'tok-1',
			instruments: ['ACME', 'WIDG'],
			bills: ['912797YY2'],
			errors: ['Still unknown']
		};
		expect(syncResolveDraft(prev, answer)).toEqual({
			held: 'tok-1',
			tabs: { ACME: 'Stocks', WIDG: 'ETFs' },
			maturities: { '912797YY2': '2027-01-15' }
		});
	});

	it('resets draft cleanly when a new held token arrives or the held token clears', () => {
		const prev: ResolveDraft = {
			held: 'tok-1',
			tabs: { BOND1: 'Bonds' },
			maturities: {}
		};
		const nextStep: Upload = {
			held: 'tok-2',
			instruments: [],
			bills: ['BOND1'],
			errors: ['Missing maturity']
		};
		expect(syncResolveDraft(prev, nextStep)).toEqual({
			held: 'tok-2',
			tabs: {},
			maturities: { BOND1: '' }
		});
		expect(syncResolveDraft(prev, { held: null, errors: ['Expired'] })).toEqual({
			held: null,
			tabs: {},
			maturities: {}
		});
	});
});

describe('showManualMaturities', () => {
	it('hides manual inputs while TreasuryDirect lookup is available and has not failed', () => {
		const answer: Upload = {
			held: 'tok-1',
			bills: ['912797ZZ1'],
			undated: { bills: ['912797ZZ1'], held: 'tok-1' },
			errors: []
		};
		expect(showManualMaturities(answer, false)).toBe(false);
	});

	it('shows manual inputs after lookup failure or when TreasuryDirect is unavailable', () => {
		const afterFail: Upload = {
			held: 'tok-1',
			bills: ['912797ZZ1'],
			undated: { bills: ['912797ZZ1'], held: 'tok-1' },
			lookup_failed: true,
			errors: ['Lookup failed']
		};
		expect(showManualMaturities(afterFail, false)).toBe(true);
		expect(showManualMaturities({ ...afterFail, lookup_failed: false }, true)).toBe(true);

		const noLookup: Upload = {
			held: 'tok-1',
			bills: ['912797ZZ1'],
			undated: { bills: ['912797ZZ1'], held: null },
			errors: []
		};
		expect(showManualMaturities(noLookup, false)).toBe(true);
	});

	it('returns false when held token is absent or no bills are unresolved', () => {
		expect(showManualMaturities({ held: null, bills: ['912797ZZ1'], errors: [] }, true)).toBe(
			false
		);
		expect(showManualMaturities({ held: 'tok-1', bills: [], errors: [] }, true)).toBe(false);
	});
});

describe('validateResolution', () => {
	it('builds payload for valid instrument tabs and skips hidden maturities', () => {
		const answer: Upload = {
			held: 'tok-1',
			instruments: ['ACME', 'WIDG'],
			bills: ['912797ZZ1'],
			undated: { bills: ['912797ZZ1'], held: 'tok-1' },
			errors: []
		};
		const draft: ResolveDraft = {
			held: 'tok-1',
			tabs: { ACME: 'Stocks', WIDG: 'ETFs' },
			maturities: { '912797ZZ1': '' }
		};
		expect(validateResolution(answer, draft, false)).toEqual({
			ok: true,
			payload: {
				held: 'tok-1',
				instruments: { ACME: 'Stocks', WIDG: 'ETFs' },
				maturities: {}
			}
		});
	});

	it('validates both tabs and manual maturity dates when visible', () => {
		const answer: Upload = {
			held: 'tok-1',
			instruments: ['ACME', 'WIDG'],
			bills: ['912797ZZ1', '912797YY2'],
			errors: []
		};
		const badDraft: ResolveDraft = {
			held: 'tok-1',
			tabs: { ACME: 'Stocks', WIDG: '' },
			maturities: { '912797ZZ1': '2026-12-24', '912797YY2': '2026-02-30' }
		};
		expect(validateResolution(answer, badDraft, true)).toEqual({
			ok: false,
			missingTabs: ['WIDG'],
			invalidMaturities: ['912797YY2']
		});

		const goodDraft: ResolveDraft = {
			held: 'tok-1',
			tabs: { ACME: 'Stocks', WIDG: 'Bonds' },
			maturities: { '912797ZZ1': '2026-12-24', '912797YY2': ' 2027-01-15 ' }
		};
		expect(validateResolution(answer, goodDraft, true)).toEqual({
			ok: true,
			payload: {
				held: 'tok-1',
				instruments: { ACME: 'Stocks', WIDG: 'Bonds' },
				maturities: { '912797ZZ1': '2026-12-24', '912797YY2': '2027-01-15' }
			}
		});
	});
});
