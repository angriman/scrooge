// Client-side CSV serialisation (RFC 4180) and browser download: no network call, so it works
// in read-only mode too. Amounts and percentages pass through `csvNumber` so negative ASCII
// decimals stay numeric in spreadsheets while arbitrary text cells starting with a formula
// character (`=`, `+`, `-`, `@`, tab, CR) are neutralised with a leading `'`.

/** An exact decimal value written as ASCII without formula-neutralisation or locale separators. */
export interface CsvNumber {
	readonly numeric: string | null;
}

export type CsvCell = string | null | undefined | CsvNumber;

const ASCII_DECIMAL = /^-?\d+(?:\.\d+)?$/;
const FORMULA_PREFIX = /^[=+\-@\t\r]/;
const NEEDS_QUOTES = /[",\n\r]/;

/** Mark an exact decimal string (or null) as numeric for CSV output. */
export function csvNumber(value: string | null | undefined): CsvNumber {
	return { numeric: value ?? null };
}

function escapeField(value: string): string {
	return NEEDS_QUOTES.test(value) ? `"${value.replaceAll('"', '""')}"` : value;
}

function formatText(value: string): string {
	const safe = FORMULA_PREFIX.test(value) ? `'${value}` : value;
	return escapeField(safe);
}

function formatCell(cell: CsvCell): string {
	if (cell === null || cell === undefined) return '';
	if (typeof cell === 'object') {
		if (cell.numeric === null) return '';
		return ASCII_DECIMAL.test(cell.numeric) ? cell.numeric : formatText(cell.numeric);
	}
	return formatText(cell);
}

/** Format `headers` and `rows` as RFC 4180 CSV with CRLF line endings. */
export function toCsv(headers: readonly string[], rows: readonly (readonly CsvCell[])[]): string {
	const lines = [
		headers.map(formatText).join(','),
		...rows.map((row) => row.map(formatCell).join(','))
	];
	return `${lines.join('\r\n')}\r\n`;
}

/** Trigger a client-side file download from a `Blob` (works under `default-src 'self'` CSP and in
 * read-only mode without any server round-trip). */
export function downloadBlob(blob: Blob, filename: string): void {
	const url = URL.createObjectURL(blob);
	const link = document.createElement('a');
	link.href = url;
	link.download = filename;
	link.style.display = 'none';
	document.body.append(link);
	link.click();
	link.remove();
	setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Trigger a client-side UTF-8 CSV download in the browser. */
export function downloadCsv(filename: string, content: string): void {
	downloadBlob(new Blob([content], { type: 'text/csv;charset=utf-8' }), filename);
}
