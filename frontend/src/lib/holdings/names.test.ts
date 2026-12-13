import { describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import {
	billName,
	holdingDue,
	holdingMetaTokens,
	holdingName,
	isBill,
	isIsin,
	mapLabel,
	optionDirection,
	optionExpiry,
	optionMultiplier,
	optionName,
	optionPutCall,
	payingName
} from './names.js';

describe('holding names and bill maturity formatting', () => {
	const bill = {
		symbol: '912797ZZ1',
		name: '',
		type: 'bill',
		asset: 'Bills',
		maturity: '2026-12-24'
	};
	const undatedBill = { ...bill, maturity: null };
	const namedBill = { ...bill, name: 'US T-Bill Dec 2026' };
	const bond = { symbol: 'CH0001', name: '', type: 'bond', asset: 'Bills', maturity: '2028-06-15' };
	const stock = {
		symbol: 'ACME',
		name: 'Acme Corp',
		type: 'stock',
		asset: 'Stocks',
		maturity: null
	};
	const fund = {
		symbol: 'CH0000000011',
		name: 'Alpha CH Fund',
		type: 'fund',
		asset: 'Pillar 3a',
		maturity: null
	};

	it('identifies bills and bonds and gives readable names in English', () => {
		expect(isBill(bill)).toBe(true);
		expect(isBill(bond)).toBe(true);
		expect(isBill(stock)).toBe(false);

		expect(billName(bill)).toBe('T-bill');
		expect(billName(namedBill)).toBe('US T-Bill Dec 2026');
		expect(billName(bond)).toBe('Bond');

		expect(holdingName(bill)).toBe('T-bill');
		expect(holdingName(namedBill)).toBe('US T-Bill Dec 2026');
		expect(holdingName(stock)).toBe('Acme Corp');
		expect(holdingName({ ...stock, name: '' })).toBe('ACME');
	});

	it('formats due dates without duplicating them and handles undated bills', () => {
		expect(holdingDue(bill)).toBe('due 24 Dec 2026');
		expect(holdingDue(undatedBill)).toBe('no maturity');
		expect(holdingDue(stock)).toBe('');
		// Bill display name and due date are separate strings so the date never appears twice.
		expect(holdingName(bill)).not.toContain('2026');
	});

	it('produces concise map labels for bills, ISIN funds, and tickers', () => {
		expect(mapLabel(bill)).toBe('T-bill · 24 Dec');
		expect(mapLabel(undatedBill)).toBe('T-bill');
		expect(mapLabel(namedBill)).toBe('US T-Bill Dec 2026');
		expect(mapLabel(fund)).toBe('Alpha CH Fund');
		expect(mapLabel(stock)).toBe('ACME');
	});

	it('names paying T-bills on Investments -> Payouts without affecting other rows', () => {
		expect(
			payingName({
				key: '912797YY2',
				name: '912797YY2',
				symbol: '912797YY2',
				type: 'bill',
				maturity: '2026-09-16',
				account: null
			})
		).toBe('T-bill 16 Sep 2026');
		expect(
			payingName({
				key: '912797YY2',
				name: '912797YY2',
				symbol: '912797YY2',
				type: 'bill',
				maturity: null,
				account: null
			})
		).toBe('T-bill');
		expect(
			payingName({
				key: '912797YY2',
				name: 'Custom Bill',
				symbol: '912797YY2',
				type: 'bill',
				maturity: '2026-09-16',
				account: null
			})
		).toBe('Custom Bill');
		expect(
			payingName({
				key: 'ACME',
				name: 'ACME Corp',
				symbol: 'ACME',
				type: 'stock',
				maturity: null,
				account: null
			})
		).toBe('ACME Corp');
		expect(
			payingName({
				key: 'Migros',
				name: 'Migros (Anna)',
				symbol: null,
				type: null,
				maturity: null,
				account: 'Migros'
			})
		).toBe('Migros (Anna)');
	});

	it('localizes bill names, due dates, and payout names in Italian', () => {
		setLanguage('it');
		try {
			expect(holdingName(bill)).toBe('Buono del Tesoro');
			expect(holdingName(bond)).toBe('Obbligazione');
			expect(holdingDue(bill)).toBe('scad. 24 Dic 2026');
			expect(holdingDue(undatedBill)).toBe('senza scadenza');
			expect(mapLabel(bill)).toBe('Buono del Tesoro · 24 Dic');
			expect(
				payingName({
					key: '912797YY2',
					name: '912797YY2',
					symbol: '912797YY2',
					type: 'bill',
					maturity: '2026-09-16',
					account: null
				})
			).toBe('Buono del Tesoro 16 Set 2026');
		} finally {
			setLanguage('en');
		}
	});

	it('formats option contract names, direction, expiry, multiplier, and map labels in EN and IT', () => {
		const shortPut = {
			symbol: 'NQ 16OCT26 21500 P',
			name: '',
			type: 'option',
			asset: 'Options',
			maturity: null,
			option: {
				underlying: 'NQ',
				expiry: '2026-10-16',
				strike: '21500',
				put_call: 'put' as const,
				multiplier: '20'
			},
			positions: [{ quantity: '-1' }]
		};
		const longCall = {
			symbol: 'ACME 20NOV26 120 C',
			name: '',
			type: 'option',
			asset: 'Options',
			maturity: null,
			option: {
				underlying: 'ACME',
				expiry: '2026-11-20',
				strike: '120',
				put_call: 'call' as const,
				multiplier: '100'
			},
			positions: [{ quantity: '2' }]
		};

		expect(optionPutCall(shortPut.option)).toBe('Put');
		expect(optionPutCall(longCall.option)).toBe('Call');
		expect(optionName(shortPut)).toBe('NQ 21’500 Put');
		expect(holdingName(shortPut)).toBe('NQ 21’500 Put');
		expect(holdingName(longCall)).toBe('ACME 120 Call');
		expect(optionDirection(shortPut)).toBe('Short');
		expect(optionDirection(longCall)).toBe('Long');
		expect(optionExpiry(shortPut)).toBe('exp 16 Oct 2026');
		expect(optionMultiplier(shortPut)).toBe('×20');
		expect(mapLabel(shortPut)).toBe('NQ 21’500P');
		expect(mapLabel(longCall)).toBe('ACME 120C');
		expect(holdingDue(shortPut)).toBe('');

		setLanguage('it');
		try {
			expect(optionExpiry(shortPut)).toBe('scad. 16 Ott 2026');
			expect(optionDirection(shortPut)).toBe('Short');
			expect(optionDirection(longCall)).toBe('Long');
			expect(optionMultiplier(longCall)).toBe('×100');
		} finally {
			setLanguage('en');
		}
	});

	it('builds ordered HoldingSidePanel metadata tokens without empty entries', () => {
		const multiStock = {
			...stock,
			positions: [{ quantity: '10' }, { quantity: '5' }]
		};
		expect(holdingMetaTokens(multiStock)).toEqual([
			{ text: 'ACME', kind: 'muted' },
			{ text: 'in 2 accounts', kind: 'muted' }
		]);
		expect(holdingMetaTokens({ ...stock, name: '' })).toEqual([]);
		expect(holdingMetaTokens(bill)).toEqual([
			{ text: 'due 24 Dec 2026', kind: 'secondary' },
			{ text: '912797ZZ1', kind: 'muted' }
		]);
		expect(holdingMetaTokens(fund)).toEqual([{ text: 'CH0000000011', kind: 'muted' }]);

		const longCall = {
			symbol: 'ACME 20NOV26 120 C',
			name: '',
			type: 'option',
			asset: 'Options',
			maturity: null,
			option: {
				underlying: 'ACME',
				expiry: '2026-11-20',
				strike: '120',
				put_call: 'call' as const,
				multiplier: '100'
			},
			positions: [{ quantity: '2' }, { quantity: '1' }]
		};
		expect(holdingMetaTokens(longCall)).toEqual([
			{ text: 'Long', kind: 'badge' },
			{ text: 'exp 20 Nov 2026', kind: 'secondary' },
			{ text: '×100', kind: 'tabular' },
			{ text: 'ACME 20NOV26 120 C', kind: 'muted' },
			{ text: 'in 2 accounts', kind: 'muted' }
		]);
		// Flat/unavailable option positions omit the direction badge cleanly without empty tokens.
		expect(holdingMetaTokens({ ...longCall, positions: [] })).toEqual([
			{ text: 'exp 20 Nov 2026', kind: 'secondary' },
			{ text: '×100', kind: 'tabular' },
			{ text: 'ACME 20NOV26 120 C', kind: 'muted' }
		]);

		setLanguage('it');
		try {
			expect(holdingMetaTokens(multiStock)).toEqual([
				{ text: 'ACME', kind: 'muted' },
				{ text: 'in 2 conti', kind: 'muted' }
			]);
		} finally {
			setLanguage('en');
		}
	});

	it('identifies 12-character uppercase ISIN codes and rejects tickers or malformed strings', () => {
		expect(isIsin('CH0012345678')).toBe(true);
		expect(isIsin('IE00B4L5Y983')).toBe(true);
		expect(isIsin('US0378331005')).toBe(true);
		expect(isIsin('VT')).toBe(false);
		expect(isIsin('ch0012345678')).toBe(false);
		expect(isIsin('CH001234567X')).toBe(false);
		expect(isIsin('CH001234567')).toBe(false);
		expect(isIsin('912797ZZ1')).toBe(false);
		expect(isIsin('')).toBe(false);
	});
});
