// Shared helpers for on-demand market price / FX refreshes (`POST /api/prices`) and stale copy.

import { errorMessage, send } from '#lib/api.js';
import { day } from '#lib/format/date.js';
import { getLanguage, joinList, t, type Language } from '#lib/i18n/index.svelte.js';
import type { PriceFreshness, PricesFetched } from '#lib/types.js';

export interface FetchPricesResult {
	ok: boolean;
	sent: PricesFetched | null;
	errors: string[];
}

export interface PriceFeedback {
	tone: 'gain' | 'caution' | 'loss';
	message: string;
	details?: string[];
}

/** Trigger `POST /api/prices` with an optional list of comparison baselines to include. */
export async function fetchLatestPrices(
	token: string,
	options?: { compare?: readonly string[] }
): Promise<FetchPricesResult> {
	const payload = options?.compare?.length ? { compare: [...options.compare] } : {};
	const answer = await send<PricesFetched>('/api/prices', payload, token);
	const problem = errorMessage(answer);
	if (problem !== null) {
		return { ok: false, sent: null, errors: [problem] };
	}
	return {
		ok: true,
		sent: answer.sent,
		errors: [...new Set(answer.sent.errors ?? [])]
	};
}

/** Concise localized summary of what `POST /api/prices` added, or "Already up to date.". */
export function pricesFetchedSummary(sent: PricesFetched): string {
	const parts: string[] = [];
	if (sent.closes > 0) {
		parts.push(
			sent.closes === 1 ? t('prices.closesOne') : t('prices.closesMany', { count: sent.closes })
		);
	}
	if (sent.rates > 0) {
		parts.push(
			sent.rates === 1 ? t('prices.ratesOne') : t('prices.ratesMany', { count: sent.rates })
		);
	}
	if (sent.splits > 0) {
		parts.push(
			sent.splits === 1 ? t('prices.splitsOne') : t('prices.splitsMany', { count: sent.splits })
		);
	}
	if (sent.dividends > 0) {
		parts.push(
			sent.dividends === 1
				? t('prices.dividendsOne')
				: t('prices.dividendsMany', { count: sent.dividends })
		);
	}
	if (parts.length === 0) return t('prices.alreadyUpToDate');
	return t('prices.addedSummary', { items: joinList(parts) });
}

/** Map a `fetchLatestPrices` outcome into a semantic inline feedback notice for Settings -> System. */
export function priceFetchFeedback(result: FetchPricesResult): PriceFeedback {
	if (!result.ok || result.sent === null) {
		return {
			tone: 'loss',
			message: result.errors[0] ?? t('prices.fetchFailed')
		};
	}
	const added = result.sent.closes + result.sent.rates + result.sent.splits + result.sent.dividends;
	if (result.errors.length === 0) {
		return {
			tone: 'gain',
			message: pricesFetchedSummary(result.sent)
		};
	}
	if (added > 0) {
		const summary = pricesFetchedSummary(result.sent);
		return {
			tone: 'caution',
			message:
				result.errors.length === 1
					? t('prices.addedWithErrorOne', { summary })
					: t('prices.addedWithErrorMany', { summary, count: result.errors.length }),
			details: result.errors
		};
	}
	return {
		tone: 'loss',
		message:
			result.errors.length === 1
				? t('prices.noneAddedErrorOne')
				: t('prices.noneAddedErrorMany', { count: result.errors.length }),
		details: result.errors
	};
}

/** Localized stale-prices sentence stating how far stored prices go (or that none are stored yet). */
export function stalePricesNoticeText(
	freshness: PriceFreshness,
	language: Language = getLanguage()
): string {
	const latest = freshness.latest_price_date;
	if (!latest) {
		return t('prices.staleNoneStored');
	}
	const date = day(latest, language);
	const latestIsStale =
		freshness.problems.length === 0 ||
		freshness.problems.some((problem) => problem.includes(latest));
	if (latestIsStale) {
		return t('prices.staleUpTo', { date });
	}
	const count = Math.max(1, freshness.missing_count || freshness.problems.length);
	return count === 1
		? t('prices.staleMixedOne', { date })
		: t('prices.staleMixedMany', { date, count });
}
