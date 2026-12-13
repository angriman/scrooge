import { afterEach, describe, expect, it } from 'vitest';
import { getCurrencyDisplay, setCurrencyDisplay } from './currency.svelte.js';
import {
	approximate,
	currencySymbol,
	difference,
	direction,
	divideExact,
	exact,
	negate,
	percentOf,
	sum,
	money,
	percent,
	short,
	shortSigned,
	shortTick,
	signed,
	signedPercent
} from './number.js';

describe('money', () => {
	it('groups thousands with an apostrophe and keeps two decimals', () => {
		expect(money('1234567.5')).toBe('1’234’567.50');
		expect(money('12')).toBe('12.00');
		expect(money('0.5')).toBe('0.50');
	});

	it('writes a negative amount with a minus sign', () => {
		expect(money('-1234.5')).toBe('−1’234.50');
	});

	it('rounds a tie to the even cent, as the pages do', () => {
		expect(money('0.125')).toBe('0.12');
		expect(money('0.135')).toBe('0.14');
		expect(money('-2.675')).toBe('−2.68');
	});

	it('drops the minus of an amount that rounds to zero', () => {
		expect(money('-0.001')).toBe('0.00');
	});

	it('rounds to whole francs when asked', () => {
		expect(money('482299.5', 0)).toBe('482’300');
		expect(money('482300.49', 0)).toBe('482’300');
	});

	it('keeps every digit of an amount too large for a float', () => {
		expect(money('12345678901234567.89')).toBe('12’345’678’901’234’567.89');
	});

	it('refuses what is not a decimal', () => {
		expect(() => money('12,50')).toThrow(RangeError);
		expect(() => money('')).toThrow(RangeError);
		expect(() => money('.')).toThrow(RangeError);
	});
});

describe('signed', () => {
	it('always writes the sign', () => {
		expect(signed('1500')).toBe('+1’500.00');
		expect(signed('-1500')).toBe('−1’500.00');
		expect(signed('0')).toBe('+0.00');
	});
});

describe('short', () => {
	it('writes an amount under a thousand whole, half up', () => {
		expect(short('849.5')).toBe('850');
		expect(short('-849.4')).toBe('−849');
		expect(short('-0.4')).toBe('0');
	});

	it('writes thousands to a tenth', () => {
		expect(short('12345')).toBe('12.3k');
		expect(short('12000')).toBe('12.0k');
		expect(short('999.5')).toBe('1.0k');
		expect(short('-75500')).toBe('−75.5k');
	});

	it('writes millions to a tenth, grouped', () => {
		expect(short('999960')).toBe('1.0M');
		expect(short('1250000')).toBe('1.3M');
		expect(short('1234500000')).toBe('1’234.5M');
	});
});

describe('shortTick', () => {
	it('drops a trailing .0 on thousands and millions while keeping real tenths', () => {
		expect(shortTick('0')).toBe('0');
		expect(shortTick('-0')).toBe('0');
		expect(shortTick('-0.4')).toBe('0');
		expect(shortTick('850')).toBe('850');
		expect(shortTick('999.5')).toBe('1k');
		expect(shortTick('10000')).toBe('10k');
		expect(shortTick('100000')).toBe('100k');
		expect(shortTick('12500')).toBe('12.5k');
		expect(shortTick('-10000')).toBe('−10k');
		expect(shortTick('-12500')).toBe('−12.5k');
		expect(shortTick('999960')).toBe('1M');
		expect(shortTick('1000000')).toBe('1M');
		expect(shortTick('1250000')).toBe('1.3M');
	});
});

describe('shortSigned', () => {
	it('writes a plus only before a change that rounds above zero', () => {
		expect(shortSigned('12345')).toBe('+12.3k');
		expect(shortSigned('-850')).toBe('−850');
		expect(shortSigned('0.4')).toBe('0');
	});
});

describe('exact', () => {
	it('writes a quantity as stored, without the zeros that say nothing', () => {
		expect(exact('1234.500')).toBe('1’234.5');
		expect(exact('10.000')).toBe('10');
		expect(exact('0.00012345')).toBe('0.00012345');
		expect(exact('1200')).toBe('1’200');
	});
});

describe('percent', () => {
	it('writes a share to a tenth, half up', () => {
		expect(percent('42.35')).toBe('42.4%');
		expect(percent('7')).toBe('7.0%');
		expect(percent('3.14159', 2)).toBe('3.14%');
	});

	it('writes a change with its sign', () => {
		expect(signedPercent('4.25')).toBe('+4.3%');
		expect(signedPercent('-13.26')).toBe('−13.3%');
	});
});

describe('sum', () => {
	it('adds exactly, as decimal text', () => {
		expect(sum(['0.1', '0.2'])).toBe('0.3');
		expect(sum(['1850.00', '920', '-0.5'])).toBe('2769.50');
		expect(sum([])).toBe('0');
	});

	it('turns a sign', () => {
		expect(negate('150.00')).toBe('-150.00');
		expect(negate('-150')).toBe('150');
		expect(negate('+2')).toBe('-2');
	});
});

describe('difference', () => {
	it('subtracts exactly, as decimal text', () => {
		expect(difference('1000.10', '999.9')).toBe('0.20');
		expect(difference('0.1', '0.3')).toBe('-0.2');
		expect(difference('-5', '7.25')).toBe('-12.25');
		expect(difference('12345678901234567.89', '0.01')).toBe('12345678901234567.88');
	});
});

describe('percentOf', () => {
	it('divides exactly, to two decimals, a tie to the even neighbour', () => {
		expect(percentOf('-127.50', '30975.00')).toBe('-0.41');
		expect(percentOf('500.00', '1000.00')).toBe('50.00');
		expect(percentOf('1', '3')).toBe('33.33');
		expect(percentOf('2', '3')).toBe('66.67');
		expect(percentOf('1', '8', 1)).toBe('12.5');
		expect(percentOf('1', '16', 1)).toBe('6.2');
		expect(percentOf('3', '16', 1)).toBe('18.8');
	});

	it('has no percent of what is not above zero', () => {
		expect(percentOf('10', '0')).toBeNull();
		expect(percentOf('10', '-5')).toBeNull();
	});
});

describe('divideExact', () => {
	it('divides exact decimals with half-even rounding and handles negatives', () => {
		expect(divideExact('1000.00', 4, 2)).toBe('250.00');
		expect(divideExact('10.00', 3, 2)).toBe('3.33');
		expect(divideExact('0.05', 2, 2)).toBe('0.02');
		expect(divideExact('0.07', 2, 2)).toBe('0.04');
		expect(divideExact('-500.00', 4, 2)).toBe('-125.00');
		expect(divideExact('-0.00', 7, 2)).toBe('0.00');
		expect(divideExact('10.500', 3, 1)).toBe('3.5');
		expect(divideExact('5', 2, 0)).toBe('2');
		expect(divideExact('7', 2, 0)).toBe('4');
	});

	it('rejects non-decimals and non-positive or non-integer divisors', () => {
		expect(() => divideExact('bad', 2)).toThrow(RangeError);
		expect(() => divideExact('10', 0)).toThrow(RangeError);
		expect(() => divideExact('10', -2)).toThrow(RangeError);
		expect(() => divideExact('10', 1.5)).toThrow(RangeError);
	});
});

describe('direction', () => {
	it('classifies figures by their sign after rounding to display precision', () => {
		expect(direction('12.40')).toBe('up');
		expect(direction('-12.40')).toBe('down');
		expect(direction('0')).toBe('flat');
		expect(direction('-0.4')).toBe('flat');
		expect(direction('-0.4', 1)).toBe('down');
		expect(direction('0.004', 2)).toBe('flat');
		expect(direction('0.006', 2)).toBe('up');
		expect(direction(null)).toBe('flat');
	});
});

describe('approximate', () => {
	it('gives the nearest float, for drawing', () => {
		expect(approximate('1234.5')).toBe(1234.5);
	});

	it('refuses what is not a decimal', () => {
		expect(() => approximate('NaN')).toThrow(RangeError);
	});
});

describe('currencySymbol', () => {
	afterEach(() => {
		setCurrencyDisplay('symbol');
	});

	it('maps standard ISO codes to their symbols in symbol mode', () => {
		expect(getCurrencyDisplay()).toBe('symbol');
		expect(currencySymbol('EUR')).toBe('€');
		expect(currencySymbol('USD')).toBe('$');
		expect(currencySymbol('CHF')).toBe('Fr.');
		expect(currencySymbol('GBP')).toBe('£');
		expect(currencySymbol('JPY')).toBe('¥');
	});

	it('normalizes case and surrounding whitespace', () => {
		expect(currencySymbol(' usd ')).toBe('$');
		expect(currencySymbol('eur')).toBe('€');
		expect(currencySymbol(' chf ')).toBe('Fr.');
		expect(currencySymbol(' gbp')).toBe('£');
		expect(currencySymbol('jpy ')).toBe('¥');
	});

	it('keeps unmapped codes readable as uppercase ISO codes in symbol mode', () => {
		expect(currencySymbol('CAD')).toBe('CAD');
		expect(currencySymbol('AUD')).toBe('AUD');
		expect(currencySymbol('HKD')).toBe('HKD');
		expect(currencySymbol('SGD')).toBe('SGD');
		expect(currencySymbol('XYZ')).toBe('XYZ');
		expect(currencySymbol('')).toBe('');
		expect(currencySymbol('   ')).toBe('');
	});

	it('returns uppercase ISO codes in code mode via explicit argument or shared display state', () => {
		expect(currencySymbol('EUR', 'code')).toBe('EUR');
		expect(currencySymbol('USD', 'code')).toBe('USD');
		expect(currencySymbol('CHF', 'code')).toBe('CHF');
		expect(currencySymbol('GBP', 'code')).toBe('GBP');
		expect(currencySymbol('JPY', 'code')).toBe('JPY');
		expect(currencySymbol(' chf ', 'code')).toBe('CHF');

		setCurrencyDisplay('code');
		expect(getCurrencyDisplay()).toBe('code');
		expect(currencySymbol('EUR')).toBe('EUR');
		expect(currencySymbol('USD')).toBe('USD');
		expect(currencySymbol('CHF')).toBe('CHF');
		expect(currencySymbol('GBP')).toBe('GBP');
		expect(currencySymbol('JPY')).toBe('JPY');
		expect(currencySymbol('EUR', 'symbol')).toBe('€');
	});
});
