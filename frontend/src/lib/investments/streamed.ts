// The Investments page's slow figures (performance by account and the portfolio performance
// hero) stream in after the page opens, so following a link to a holding never waits on them.
// These helpers ask for them, fall back when saved benchmarks are refused, and report how each
// one settled.

import { isHttpError, isRedirect } from '@sveltejs/kit';
import { refusal } from '#lib/overview/lazy.js';
import type { PortfolioPerformanceResponse } from '#lib/types.js';

/** The first portfolio performance response, with the cache key and benchmarks it was asked
 * with (none when saved benchmarks were refused and it was asked again without them). */
export interface FirstPortfolioPerf {
	response: PortfolioPerformanceResponse;
	key: string;
	compareSelected: string[];
}

/** Ask `request` with the benchmarks to compare with. When they came from saved preferences
 * (not `explicit` in the address) and the API refuses them (400, e.g. a ticker since removed),
 * ask once more without them; the `compare` returned is the one the value was asked with. */
export async function withCompareFallback<T>(
	request: (compare: string | null) => Promise<T>,
	compare: string | null,
	explicit: boolean
): Promise<{ value: T; compare: string | null }> {
	try {
		return { value: await request(compare), compare };
	} catch (failed: unknown) {
		if (!explicit && compare && isHttpError(failed) && failed.status === 400) {
			return { value: await request(null), compare: null };
		}
		throw failed;
	}
}

/** `promise`, marked as handled so a refusal that lands before the page follows it is not
 * reported as unhandled; whoever follows it still sees the refusal. */
export function streamed<T>(promise: Promise<T>): Promise<T> {
	promise.catch(() => undefined);
	return promise;
}

/** How a streamed `source` settled: with its value, or with a readable sentence saying why it is
 * not known. */
export type Settled<T> =
	| { source: Promise<T>; value: T; error: null }
	| { source: Promise<T>; value: null; error: string };

/** Follow `source` until it settles and hand the outcome to `onsettle`; `subject` names what is
 * not known when it is refused. Signed out, `onredirect` gets the sign-in address instead. The
 * returned function stops following, so a source the page has moved on from never reports. */
export function follow<T>(
	source: Promise<T>,
	subject: () => string,
	onsettle: (settled: Settled<T>) => void,
	onredirect: (location: string) => void
): () => void {
	let live = true;
	source.then(
		(value) => {
			if (live) onsettle({ source, value, error: null });
		},
		(failure: unknown) => {
			if (!live) return;
			if (isRedirect(failure)) {
				onredirect(failure.location);
				return;
			}
			onsettle({ source, value: null, error: refusal(failure, subject()) });
		}
	);
	return () => {
		live = false;
	};
}
