// Deterministic fallback monograms and asset-class mapping for holdings without a stored logo.

const ISIN = /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/;
const CUSIP = /^[0-9][A-Z0-9]{7}[0-9]$/;

const ASSET_BY_TYPE: Readonly<Record<string, string>> = {
	etf: 'ETFs',
	stock: 'Stocks',
	fund: 'Funds',
	bill: 'Bills',
	bond: 'Bills',
	option: 'Options',
	'pillar 3a': 'Pillar 3a',
	pillar_3a: 'Pillar 3a',
	pillar3a: 'Pillar 3a',
	'pillar 2': 'Pillar 2',
	pillar_2: 'Pillar 2',
	pillar2: 'Pillar 2'
};

/** Map an instrument `type` (`etf`, `stock`, `fund`, `bill`, `bond`, `option`) or unnamed paying
 * `account` to its `ASSET_COLORS` key for consistent badge tinting. */
export function assetOfInstrumentType(
	type: string | null | undefined,
	account?: string | null
): string {
	if (account) return 'Cash';
	if (!type) return '';
	return ASSET_BY_TYPE[type.toLowerCase()] ?? '';
}

function fromWords(text: string): string {
	const words = text.match(/[A-Za-z0-9]+/g);
	if (!words || words.length === 0) return '';
	if (words.length >= 2) {
		return `${words[0][0]}${words[1][0]}`.toUpperCase();
	}
	return words[0].slice(0, 2).toUpperCase();
}

/** Short 1-2 character monogram for an instrument without a logo. For opaque ISIN/CUSIP symbols
 * with a readable `name`, derive initials from the name so Swiss/UCITS funds do not all read `CH`
 * or `IE`. */
export function logoMonogram(symbol: string, name?: string): string {
	const sym = symbol.trim().toUpperCase();
	const label = (name ?? '').trim();
	if (label && (!sym || ISIN.test(sym) || CUSIP.test(sym))) {
		const initials = fromWords(label);
		if (initials) return initials;
	}
	if (sym) {
		const base = sym.split('.')[0] || sym;
		const clean = base.replace(/[^A-Z0-9]/g, '');
		if (clean) return clean.slice(0, 2);
	}
	if (label) {
		const initials = fromWords(label);
		if (initials) return initials;
	}
	return '?';
}
