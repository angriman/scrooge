import { afterEach, describe, expect, it, vi } from 'vitest';
import { csvNumber, downloadBlob, downloadCsv, toCsv } from './csv.js';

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

describe('downloadBlob and downloadCsv', () => {
	const originalDocument = globalThis.document;

	afterEach(() => {
		vi.useRealTimers();
		vi.restoreAllMocks();
		if (originalDocument === undefined) {
			delete (globalThis as { document?: unknown }).document;
		} else {
			Object.defineProperty(globalThis, 'document', {
				value: originalDocument,
				configurable: true,
				writable: true
			});
		}
	});

	it('creates a temporary anchor, clicks it, removes it, and revokes the object URL', () => {
		vi.useFakeTimers();
		const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock-1');
		const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});

		const events: string[] = [];
		const link = {
			href: '',
			download: '',
			style: { display: '' },
			click: () => events.push('click'),
			remove: () => events.push('remove')
		};
		const append = vi.fn(() => events.push('append'));
		Object.defineProperty(globalThis, 'document', {
			value: {
				createElement: vi.fn(() => link),
				body: { append }
			},
			configurable: true,
			writable: true
		});

		const blob = new Blob(['png-bytes'], { type: 'image/png' });
		downloadBlob(blob, 'chart.png');

		expect(createObjectURL).toHaveBeenCalledWith(blob);
		expect(link.href).toBe('blob:mock-1');
		expect(link.download).toBe('chart.png');
		expect(link.style.display).toBe('none');
		expect(append).toHaveBeenCalledWith(link);
		expect(events).toEqual(['append', 'click', 'remove']);
		expect(revokeObjectURL).not.toHaveBeenCalled();

		vi.advanceTimersByTime(1000);
		expect(revokeObjectURL).toHaveBeenCalledWith('blob:mock-1');
	});

	it('downloadCsv wraps UTF-8 CSV content in a Blob and delegates to downloadBlob', async () => {
		vi.useFakeTimers();
		let capturedBlob: Blob | null = null;
		vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
			capturedBlob = blob as Blob;
			return 'blob:mock-csv';
		});
		vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});

		const link = {
			href: '',
			download: '',
			style: { display: '' },
			click: vi.fn(),
			remove: vi.fn()
		};
		Object.defineProperty(globalThis, 'document', {
			value: {
				createElement: vi.fn(() => link),
				body: { append: vi.fn() }
			},
			configurable: true,
			writable: true
		});

		downloadCsv('report.csv', 'A,B\r\n1,2\r\n');
		expect(link.download).toBe('report.csv');
		expect(capturedBlob).not.toBeNull();
		expect(capturedBlob!.type).toBe('text/csv;charset=utf-8');
		expect(await capturedBlob!.text()).toBe('A,B\r\n1,2\r\n');
	});
});
