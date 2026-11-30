import { describe, expect, it } from 'vitest';
import { formatBuildLabel } from './build.js';

describe('formatBuildLabel', () => {
	it('formats version, short sha, and build date', () => {
		expect(formatBuildLabel({ version: '0.1.0', sha: 'ccfa0c1', date: '2026-11-30' })).toBe(
			'v0.1.0 · ccfa0c1 · 2026-11-30'
		);
	});

	it('omits missing git sha cleanly', () => {
		expect(formatBuildLabel({ version: '0.1.0', sha: null, date: '2026-11-30' })).toBe(
			'v0.1.0 · 2026-11-30'
		);
	});

	it('normalizes pre-prefixed version and long uppercase sha', () => {
		expect(
			formatBuildLabel({
				version: 'v0.1.0',
				sha: 'CCFA0C1ABCDEF1234567890',
				date: '2026-11-30'
			})
		).toBe('v0.1.0 · ccfa0c1 · 2026-11-30');
		expect(formatBuildLabel({ version: 'V0.2.0', sha: null, date: null }, '2026-11-30')).toBe(
			'v0.2.0 · 2026-11-30'
		);
	});

	it('falls back to fallbackDate when server date is missing or malformed', () => {
		expect(formatBuildLabel({ version: '0.1.0', sha: 'ccfa0c1', date: null }, '2026-11-30')).toBe(
			'v0.1.0 · ccfa0c1 · 2026-11-30'
		);
		expect(
			formatBuildLabel({ version: '0.1.0', sha: 'not-hex', date: '2026-02-30' }, '2026-11-30')
		).toBe('v0.1.0 · 2026-11-30');
	});

	it('prefers server build date over fallbackDate', () => {
		expect(
			formatBuildLabel({ version: '0.1.0', sha: null, date: '2026-11-29' }, '2026-11-30')
		).toBe('v0.1.0 · 2026-11-29');
	});

	it('returns an empty string when all fields are missing', () => {
		expect(formatBuildLabel({ version: null, sha: null, date: null })).toBe('');
		expect(formatBuildLabel(null)).toBe('');
		expect(formatBuildLabel(undefined, 'invalid')).toBe('');
	});
});
