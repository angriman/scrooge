import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { assetColor, personColorMap } from '#lib/design/data.js';
import type { Portfolio } from '#lib/types.js';
import { buildSpreadLenses, SPREAD_BAR_COLOR } from './spread.js';

const spreadSource = readFileSync(new URL('./Spread.svelte', import.meta.url), 'utf8');

const SAMPLE_SPREAD: Portfolio['spread'] = {
	asset: [
		{ name: 'ETFs', value: '125000', share: '50.0' },
		{ name: 'Stocks', value: '62500', share: '25.0' },
		{ name: 'Bills', value: '45000', share: '18.0' },
		{ name: 'Options', value: '17500', share: '7.0' }
	],
	currency: [
		{ name: 'USD', value: '160000', share: '64.0' },
		{ name: 'CHF', value: '62500', share: '25.0' },
		{ name: 'EUR', value: '27500', share: '11.0' }
	],
	account: [
		{ name: 'Northstar', value: '132500', share: '53.0' },
		{ name: 'Alpine Broker', value: '72500', share: '29.0' },
		{ name: 'Harbor Bank', value: '45000', share: '18.0' }
	],
	owner: [
		{ name: 'Leo', value: '155000', share: '62.0' },
		{ name: 'Maya', value: '95000', share: '38.0' }
	]
};

describe('securities allocation lenses', () => {
	it('keeps semantic asset colours on By type and uses per-row brand bars for Currency and Account', () => {
		const lenses = buildSpreadLenses(SAMPLE_SPREAD, false);
		expect(lenses.map((lens) => lens.id)).toEqual(['asset', 'currency', 'account']);

		const [byAsset, byCurrency, byAccount] = lenses;
		expect(byAsset.display).toBe('stacked');
		expect(byAsset.colors).toEqual(
			new Map([
				['ETFs', assetColor('ETFs')],
				['Stocks', assetColor('Stocks')],
				['Bills', assetColor('Bills')],
				['Options', assetColor('Options')]
			])
		);

		expect(byCurrency.display).toBe('bars');
		expect(byCurrency.colors).toBeNull();
		expect(byAccount.display).toBe('bars');
		expect(byAccount.colors).toBeNull();
		expect(SPREAD_BAR_COLOR).toBe('var(--brand)');
	});

	it('includes By person with canonical person colours in household mode', () => {
		const lenses = buildSpreadLenses(SAMPLE_SPREAD, true, ['Maya', 'Leo']);
		expect(lenses.map((lens) => lens.id)).toEqual(['asset', 'currency', 'account', 'owner']);

		const byOwner = lenses[3];
		expect(byOwner.display).toBe('stacked');
		expect(byOwner.colors).toEqual(personColorMap(['Maya', 'Leo'], ['Leo', 'Maya']));
	});

	it('omits empty lenses', () => {
		const lenses = buildSpreadLenses({ ...SAMPLE_SPREAD, currency: [], owner: [] }, true, [
			'Maya',
			'Leo'
		]);
		expect(lenses.map((lens) => lens.id)).toEqual(['asset', 'account']);
	});

	it('never uses categorical --data-* slots via stableColorMap or inOrder in Spread.svelte', () => {
		expect(spreadSource).not.toContain('stableColorMap');
		expect(spreadSource).not.toContain('inOrder');
		expect(spreadSource).toContain('<Share');
		expect(spreadSource).toContain('SPREAD_BAR_COLOR');
	});
});
