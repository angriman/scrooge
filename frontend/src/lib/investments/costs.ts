// What investing costs, as the costs panel under the income view shows it: the years newest
// first, what an account's cost is made of, and the transactions behind a figure.

import { isHttpError } from '@sveltejs/kit';
import { approximate, currencySymbol, money, negate } from '#lib/format/number.js';
import { t, type MessageKey } from '#lib/i18n/index.svelte.js';
import type { Cost, CostsReport, CostYear } from '#lib/types.js';

/** The categories the rows of a cost have, by their keys: commissions (`categories.FEES`),
 * tax withheld (`categories.WITHHOLDING_TAX`), and debit interest (`categories.INTEREST_CHARGED`). */
export const COMMISSIONS = 'fees';
export const TAX = 'withholding_tax';
export const INTEREST_CHARGED = 'interest_charged';

/** The years of the table, newest first. */
export function newestFirst(years: readonly CostYear[]): CostYear[] {
	return [...years].reverse();
}

/** Whether any year has non-zero broker debit interest: hides the Interest column on unlevered
 * portfolios so the table stays unchanged. */
export function hasInterest(costs: Pick<CostsReport, 'years'>): boolean {
	return costs.years.some((year) => approximate(year.interest) !== 0);
}

/** What an account's cost is made of, in whole units (or with currency symbol when `currency` is
 * given): `commissions 3, tax withheld 14`, of those it has anything of. More refunded than
 * charged is said so: `commissions refunded 2`. */
export function parts(
	cost: Pick<Cost, 'commissions' | 'tax'> & { interest?: string },
	currency?: string
): string {
	const unit = currency ? ` ${currencySymbol(currency)}` : '';
	return (
		[
			['costs.commissionsLower', cost.commissions],
			['costs.taxWithheldLower', cost.tax],
			['costs.interestChargedLower', cost.interest ?? '0']
		] as [MessageKey, string][]
	)
		.filter(([, amount]) => approximate(amount) !== 0)
		.map(([key, amount]) => {
			const name = t(key);
			const places = Math.abs(approximate(amount)) < 1 ? 2 : 0;
			return approximate(amount) < 0
				? t('costs.partRefunded', { name, amount: `${money(negate(amount), places)}${unit}` })
				: t('costs.partCharged', { name, amount: `${money(amount, places)}${unit}` });
		})
		.join(', ');
}

/** Whether anything cost something: when nothing did, the panel says so in a line. */
export function costsAnything(costs: Pick<CostsReport, 'years'>): boolean {
	return costs.years.some((year) => approximate(year.total) !== 0);
}

/** Why the costs could not be loaded, as a sentence: what the API said, else what failed. */
export function whyNot(failed: unknown): string {
	if (isHttpError(failed)) return failed.body.message;
	return failed instanceof Error ? `${failed.message}.` : '';
}

/** What a figure of the panel stands for: commissions, tax, or debit interest of a year or every
 * year; or what one account cost, every year. */
export type CostFigure =
	| { category: typeof COMMISSIONS | typeof TAX | typeof INTEREST_CHARGED; year?: number }
	| {
			account: string;
			owner: string;
			broker: boolean;
			hasInterest?: boolean;
			onlyInterest?: boolean;
	  };

/** The filter of the rows behind a figure. Commissions and debit interest are those of broker
 * accounts, as the panel counts them. A broker's account opens its commissions and tax (plus
 * interest when it has debit interest, or `category=interest_charged` alone when interest is its
 * only cost); any other account opens its tax withheld alone. */
export function costsOf(what: CostFigure, owner: string | null): URLSearchParams {
	const query = new URLSearchParams();
	const whose = 'account' in what ? what.owner : owner;
	if (whose) query.set('owner', whose);
	if ('account' in what) {
		query.set('account', what.account);
		if (!what.broker) {
			query.set('category', TAX);
		} else if (what.onlyInterest) {
			query.set('category', INTEREST_CHARGED);
		} else {
			query.set('kind', what.hasInterest ? 'commission,tax,interest' : 'commission,tax');
		}
		return query;
	}
	query.set('category', what.category);
	if (what.category === COMMISSIONS || what.category === INTEREST_CHARGED) {
		query.set('accounts', 'broker');
	}
	if (what.year !== undefined) {
		query.set('from', String(what.year));
		query.set('to', String(what.year));
	}
	return query;
}
