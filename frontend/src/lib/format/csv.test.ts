import { describe, expect, it } from 'vitest';
import { csvNumber, toCsv } from './csv.js';

describe('CSV formatting', () => {
	it('writes RFC 4180 lines with quoting and escaped quotes', () => {
		const out = toCsv(
			['Period', 'Note, extra'],
			[
				['Oct 2026', 'Plain text'],
				['Nov 2026', 'Contains "quotes", a comma,\nand a newline']
			]
		);
		expect(out).toBe(
			'Period,"Note, extra"\r\n' +
				'Oct 2026,Plain text\r\n' +
				'Nov 2026,"Contains ""quotes"", a comma,\nand a newline"\r\n'
		);
	});

	it('neutralises spreadsheet formulas in text cells while leaving negative decimals numeric', () => {
		const out = toCsv(
			['Label', 'Amount', 'Percent'],
			[
				['=SUM(A1:A2)', csvNumber('-125.00'), csvNumber('-1.12')],
				['+cmd', csvNumber('11000.00'), csvNumber('0.00')],
				['-minus text', csvNumber(null), csvNumber(undefined)],
				['@at', null, undefined],
				['\ttab', csvNumber('42'), csvNumber('-0.5')],
				['\rcr', csvNumber('=EVIL()'), 'normal']
			]
		);
		expect(out).toBe(
			'Label,Amount,Percent\r\n' +
				"'=SUM(A1:A2),-125.00,-1.12\r\n" +
				"'+cmd,11000.00,0.00\r\n" +
				"'-minus text,,\r\n" +
				"'@at,,\r\n" +
				"'\ttab,42,-0.5\r\n" +
				`"'` +
				'\rcr",' +
				"'=EVIL(),normal\r\n"
		);
	});
});
