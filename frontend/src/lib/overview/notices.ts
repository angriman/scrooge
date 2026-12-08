import { everyName } from '#lib/cashflow/recurring.js';
import { day, dayOfYear } from '#lib/format/date.js';
import { currencySymbol, money } from '#lib/format/number.js';
import { t } from '#lib/i18n/index.svelte.js';
import { stalePricesNoticeText } from '#lib/prices.js';
import type { Account, Attention, PriceFreshness, RecurringChange } from '#lib/types.js';
import type { NoticeAction } from '#lib/ui/Notice.svelte';

/** What a line is about: its icon goes by it. */
export type NoticeKind =
	'staged' | 'stale_prices' | 'behind' | 'differ' | 'missing_cost' | 'uncategorised' | 'up' | 'new';

/** One line of the strip: what waits, and where it is dealt with. */
export interface NoticeLine {
	key: string;
	kind: NoticeKind;
	/** `waiting` is work to do; `caution` is something off. */
	tone: 'waiting' | 'caution';
	text: string;
	/** Where it is dealt with; none for a payment whose rows no filter lists alone. */
	action?: NoticeAction;
}

export interface NoticeOptions {
	/** Whether the figures are of one person: their name then goes without saying. */
	onePerson: boolean;
	/** Whether this is a copy, where nothing can be changed. */
	readOnly: boolean;
	/** Stored market-price freshness; surfaced on Overview only when stale and writable. */
	priceFreshness?: PriceFreshness | null;
	/** Whether the app can fetch missing prices from the price source. */
	canFetchPrices?: boolean;
	/** Whether an on-demand price fetch is currently in flight. */
	fetchingPrices?: boolean;
	/** Handler invoked by the stale-prices notice's Fetch latest prices action. */
	onfetchprices?: () => void;
}

/** Where the lines lead: the component resolves the pages. */
export interface NoticeLinks {
	importing: (owner: string) => string;
	checks: string;
	investments?: string;
	transactions: (query: Record<string, string>) => string;
}

/** Lines shown at most; beyond them all but one fold behind "N more". */
export const MOST = 5;

/** What changed about a recurring payment, as a sentence. */
export function changeText(payment: RecurringChange, currency: string, onePerson: boolean): string {
	const name = onePerson
		? payment.name
		: t('notices.ownerPossessive', { owner: payment.owner, item: payment.name });
	const since = dayOfYear(payment.since);
	const every = everyName(payment.every);
	const amount =
		payment.change === null ? null : `${money(payment.change)} ${currencySymbol(currency)}`;
	if (payment.kind === 'up') {
		return amount === null
			? t('notices.upUnknown', { name, since })
			: t('notices.upPaid', { name, amount, every, since });
	}
	return amount === null
		? t('notices.newUnknown', { name, since })
		: t('notices.newPaid', { name, amount, every, since });
}

/** Cadence-aware sentence for a lagging account: quiet -> slower non-monthly -> monthly. */
function behindText(account: Account, date: string, onePerson: boolean): string {
	const vars = { owner: account.owner, account: account.account, date };
	if (account.quiet) {
		return t(onePerson ? 'notices.behindQuiet' : 'notices.behindQuietOwner', vars);
	}
	if (account.monthly === false) {
		return t(onePerson ? 'notices.behindSlower' : 'notices.behindSlowerOwner', vars);
	}
	return t(onePerson ? 'notices.behind' : 'notices.behindOwner', vars);
}

/** Everything that waits, in the order it is best dealt with: statements to commit, accounts
 * behind, figures that differ, rows to categorise, then recurring payments that changed. */
export function noticeLines(
	attention: Attention,
	options: NoticeOptions,
	links: NoticeLinks
): NoticeLine[] {
	const onePerson = options.onePerson;
	const lines: NoticeLine[] = [];
	for (const waiting of attention.staged) {
		const text = onePerson
			? t(waiting.count === 1 ? 'notices.stagedOne' : 'notices.stagedMany', {
					count: waiting.count
				})
			: t(waiting.count === 1 ? 'notices.stagedOwnerOne' : 'notices.stagedOwnerMany', {
					count: waiting.count,
					owner: waiting.owner
				});
		lines.push({
			key: `staged|${waiting.owner}`,
			kind: 'staged',
			tone: 'waiting',
			text,
			action: options.readOnly
				? undefined
				: { label: t('notices.commitThem'), href: links.importing(waiting.owner) }
		});
	}
	if (
		!options.readOnly &&
		options.canFetchPrices &&
		options.priceFreshness?.stale &&
		options.onfetchprices
	) {
		lines.push({
			key: 'stale_prices',
			kind: 'stale_prices',
			tone: 'caution',
			text: stalePricesNoticeText(options.priceFreshness),
			action: {
				label: t(options.fetchingPrices ? 'prices.fetching' : 'prices.fetchLatest'),
				onclick: options.onfetchprices,
				busy: Boolean(options.fetchingPrices)
			}
		});
	}
	for (const account of attention.behind) {
		const date = account.committed ? day(account.committed) : t('notices.noDayYet');
		const text = behindText(account, date, onePerson);
		lines.push({
			key: `behind|${account.owner}|${account.account}`,
			kind: 'behind',
			tone: 'caution',
			text,
			// A read-only replica has no `/import` route (404): omit the import link.
			action: options.readOnly
				? undefined
				: { label: t('notices.import'), href: links.importing(account.owner) }
		});
	}
	if (attention.differ) {
		lines.push({
			key: 'differ',
			kind: 'differ',
			tone: 'caution',
			text: t(attention.differ === 1 ? 'notices.differOne' : 'notices.differMany', {
				count: attention.differ
			}),
			action: { label: t('notices.reviewThem'), href: links.checks }
		});
	}
	if (attention.unknown_cost) {
		lines.push({
			key: 'missing_cost',
			kind: 'missing_cost',
			tone: 'caution',
			text: t(attention.unknown_cost === 1 ? 'notices.missingCostOne' : 'notices.missingCostMany', {
				count: attention.unknown_cost
			}),
			action: links.investments
				? {
						label: t(options.readOnly ? 'notices.seeThem' : 'notices.setCostBasis'),
						href: links.investments
					}
				: undefined
		});
	}
	const unmatched = attention.unmatched ?? t('notices.uncategorisedFallback');
	for (const waiting of attention.uncategorised) {
		const text = onePerson
			? t(waiting.count === 1 ? 'notices.uncategorisedOne' : 'notices.uncategorisedMany', {
					count: waiting.count,
					category: unmatched
				})
			: t(
					waiting.count === 1 ? 'notices.uncategorisedOwnerOne' : 'notices.uncategorisedOwnerMany',
					{
						count: waiting.count,
						owner: waiting.owner,
						category: unmatched
					}
				);
		lines.push({
			key: `uncategorised|${waiting.owner}`,
			kind: 'uncategorised',
			tone: 'waiting',
			text,
			action: {
				// A copy only shows the rows: their category is changed where the database is.
				label: t(options.readOnly ? 'notices.seeThem' : 'notices.categorise'),
				href: links.transactions({ category: unmatched, owner: waiting.owner })
			}
		});
	}
	for (const payment of attention.recurring ?? []) {
		lines.push({
			key: `recurring|${payment.id}`,
			kind: payment.kind,
			tone: payment.kind === 'up' ? 'caution' : 'waiting',
			text: changeText(payment, attention.currency, onePerson),
			// A name other payees of the account share would list their rows too: no link then.
			action: payment.alone
				? {
						label: t('notices.seePayments'),
						href: links.transactions({
							merchant: payment.name,
							account: payment.account,
							owner: payment.owner
						})
					}
				: undefined
		});
	}
	return lines;
}

/** The lines shown before "N more" is asked for, and how many it holds: all of them when
 * they are `most` or fewer, else one less, so that the strip keeps to `most` lines. */
export function folded<T>(lines: readonly T[], most = MOST): { shown: T[]; more: number } {
	if (lines.length <= most) return { shown: [...lines], more: 0 };
	return { shown: lines.slice(0, most - 1), more: lines.length - most + 1 };
}
