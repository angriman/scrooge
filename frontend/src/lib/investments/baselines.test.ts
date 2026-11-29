import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { BaselineOption } from '#lib/types.js';
import {
	baselineLabel,
	baselineSubtitle,
	compareButtonLabel,
	compareParamFor,
	groupBaselines,
	parseCompareParam,
	sanitizeCompareParam
} from './baselines.js';

const OPTIONS: BaselineOption[] = [
	{ key: 'sp500', kind: 'asset', symbols: ['VOO'] },
	{ key: 'gold', kind: 'asset', symbols: ['GLD'] },
	{ key: '60_40', kind: 'portfolio', symbols: ['URTH', 'BNDW'] },
	{ key: 'CHSPI.SW', kind: 'custom', symbols: ['CHSPI.SW'] }
];

describe('baselines helpers', () => {
	it('parses, normalizes, deduplicates, and serializes compare query parameters', () => {
		expect(parseCompareParam(null)).toEqual([]);
		expect(parseCompareParam('  ')).toEqual([]);
		expect(parseCompareParam('SP500|60_40,chspi.sw|sp500')).toEqual(['sp500', '60_40', 'CHSPI.SW']);
		expect(sanitizeCompareParam('SP500, 60_40')).toBe('sp500|60_40');
		expect(sanitizeCompareParam('')).toBeNull();
		expect(compareParamFor(new Set(['60_40', 'sp500']), OPTIONS)).toBe('sp500|60_40');
		expect(compareParamFor(new Set(), OPTIONS)).toBeNull();
	});

	it('formats localized labels, subtitles, trigger labels, and groups in English and Italian', () => {
		expect(baselineLabel('sp500')).toBe('S&P 500');
		expect(baselineLabel('60_40')).toBe('60/40 Global');
		expect(baselineLabel('CHSPI.SW')).toBe('CHSPI.SW');
		expect(baselineSubtitle(OPTIONS[0])).toBe('US large-cap equities · VOO');
		expect(baselineSubtitle(OPTIONS[3])).toBe('CHSPI.SW');
		expect(compareButtonLabel([])).toBe('Compare');
		expect(compareButtonLabel(['sp500'])).toBe('S&P 500');
		expect(compareButtonLabel(['sp500', '60_40'])).toBe('Compare (2)');

		const groups = groupBaselines(OPTIONS);
		expect(groups.map((g) => g.heading)).toEqual(['Assets', 'Model portfolios', 'Custom']);
		const withExtra = groupBaselines(OPTIONS.slice(0, 3), ['sp500', 'VT']);
		expect(withExtra.find((g) => g.kind === 'custom')?.items.map((i) => i.key)).toEqual(['VT']);

		setLanguage('it');
		try {
			expect(baselineLabel('gold')).toBe('Oro');
			expect(baselineLabel('60_40')).toBe('60/40 Globale');
			expect(compareButtonLabel([])).toBe('Confronta');
			expect(compareButtonLabel(['sp500', 'gold'])).toBe('Confronta (2)');
		} finally {
			setLanguage('en');
		}
	});
});
