// Readable display names and maturity/option metadata for held instruments, especially Treasury
// bills whose symbols are opaque CUSIPs and option contracts with strike/expiry/put-call metadata.

import { day, dayOfYear } from '#lib/format/date.js';
import { approximate, exact } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import type { HeldInstrument, OptionMetadata, PayingHolding, Position } from '#lib/types.js';

export type NamedHolding = Pick<HeldInstrument, 'symbol' | 'name' | 'asset'> & {
	type?: string;
	maturity?: string | null;
	option?: OptionMetadata | null;
	positions?: readonly Pick<Position, 'quantity'>[];
};

export interface HoldingMetaToken {
	text: string;
	kind: 'badge' | 'secondary' | 'tabular' | 'muted';
}

const ISIN = /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/;

/** Whether `holding` is a bill or bond whose symbol is a CUSIP/bond id rather than a ticker. */
export function isBill(holding: Pick<NamedHolding, 'asset' | 'type'>): boolean {
	return holding.asset === 'Bills' || holding.type === 'bill' || holding.type === 'bond';
}

/** Whether `holding` is an option contract. */
export function isOption(holding: Pick<NamedHolding, 'asset' | 'type' | 'option'>): boolean {
	return holding.asset === 'Options' || holding.type === 'option' || Boolean(holding.option);
}

/** Localized Put/Call label for an option contract. */
export function optionPutCall(option: OptionMetadata): string {
	return option.put_call === 'call' ? t('holdings.optionCall') : t('holdings.optionPut');
}

/** Localized Long/Short label derived from the net contract quantity across positions; empty
 * when positions are unavailable or flat. */
export function optionDirection(holding: Pick<NamedHolding, 'positions' | 'option'>): string {
	if (!holding.option || !holding.positions?.length) return '';
	const net = holding.positions.reduce((total, pos) => total + approximate(pos.quantity), 0);
	if (net < 0) return t('holdings.optionShort');
	if (net > 0) return t('holdings.optionLong');
	return '';
}

/** Readable name for an option contract: `<underlying> <strike> <Call|Put>`. */
export function optionName(holding: Pick<NamedHolding, 'symbol' | 'name' | 'option'>): string {
	if (!holding.option) return holding.name || holding.symbol;
	return `${holding.option.underlying} ${exact(holding.option.strike)} ${optionPutCall(holding.option)}`;
}

/** Localized expiry metadata for an option (`exp 16 Oct 2026`), or empty for non-options. */
export function optionExpiry(holding: Pick<NamedHolding, 'option'>): string {
	if (!holding.option) return '';
	return t('holdings.optionExpiry', { date: day(holding.option.expiry) });
}

/** Formatted contract multiplier (`×20`), or empty for non-options. */
export function optionMultiplier(holding: Pick<NamedHolding, 'option'>): string {
	if (!holding.option) return '';
	return t('holdings.optionMultiplier', { multiplier: exact(holding.option.multiplier) });
}

/** Readable name for a Treasury bill or bond: its stored name when present, else localized label. */
export function billName(holding: Pick<NamedHolding, 'name' | 'type'>): string {
	if (holding.name) return holding.name;
	return holding.type === 'bond' ? t('holdings.bondName') : t('holdings.billName');
}

/** Primary display name of a holding in lists, allocation text, and the side-panel header. */
export function holdingName(holding: NamedHolding): string {
	if (isBill(holding)) return billName(holding);
	if (holding.option) return optionName(holding);
	return holding.name || holding.symbol;
}

/** Localized maturity metadata for bills and bonds (`due 24 Dec 2026` / `no maturity`); empty for
 * equities, funds, and options. */
export function holdingDue(holding: NamedHolding): string {
	if (!isBill(holding)) return '';
	return holding.maturity
		? t('holdings.dueDate', { date: day(holding.maturity) })
		: t('holdings.noMaturity');
}

/** Short label for treemap tiles: readable bill name (with short maturity when unnamed), compact
 * option descriptor (`DAX 22,000P`), fund name when the symbol is an ISIN, or the ticker. */
export function mapLabel(holding: NamedHolding): string {
	if (isBill(holding)) {
		if (holding.name) return holding.name;
		return holding.maturity
			? `${billName(holding)} · ${dayOfYear(holding.maturity)}`
			: billName(holding);
	}
	if (holding.option) {
		const letter = holding.option.put_call === 'call' ? 'C' : 'P';
		return `${holding.option.underlying} ${exact(holding.option.strike)}${letter}`;
	}
	return holding.name && ISIN.test(holding.symbol) ? holding.name : holding.symbol;
}

/** Primary display name of a paying holding on Investments -> Payouts. */
export function payingName(
	holding: Pick<PayingHolding, 'key' | 'name' | 'symbol' | 'type' | 'maturity' | 'account'>
): string {
	if (holding.account) return holding.name;
	if (holding.type === 'bill' && holding.name === holding.symbol) {
		return holding.maturity ? t('bills.nameDue', { date: day(holding.maturity) }) : t('bills.name');
	}
	return holding.name;
}

/** Optional metadata tokens shown after the asset class in the Holding SidePanel subtitle,
 * separated by middots (`·`). */
export function holdingMetaTokens(holding: NamedHolding): HoldingMetaToken[] {
	const tokens: HoldingMetaToken[] = [];
	const display = holdingName(holding);
	const optDir = optionDirection(holding);
	const optExp = optionExpiry(holding);
	const optMult = optionMultiplier(holding);
	const due = holdingDue(holding);

	if (optDir) tokens.push({ text: optDir, kind: 'badge' });
	if (optExp) tokens.push({ text: optExp, kind: 'secondary' });
	if (optMult) tokens.push({ text: optMult, kind: 'tabular' });
	if (due) tokens.push({ text: due, kind: 'secondary' });
	if (display !== holding.symbol) tokens.push({ text: holding.symbol, kind: 'muted' });
	if ((holding.positions?.length ?? 0) > 1) {
		tokens.push({
			text: t('holdings.inAccounts', { count: holding.positions!.length }),
			kind: 'muted'
		});
	}
	return tokens;
}
