import { getContext, setContext } from 'svelte';
import { invalidateAll } from '$app/navigation';
import {
	createPriceSync,
	type PriceSyncController,
	type PriceSyncSnapshot,
	type PricesCheckOptions
} from '#lib/prices.js';
import type {
	Day,
	PricesStatus,
	PricesStatusSummary,
	PricesUpdatedCounts,
	Session
} from '#lib/types.js';

const PRICE_SYNC_KEY = Symbol('scrooge.priceSync');

export interface ReactivePriceSync {
	readonly status: PricesStatusSummary | null;
	readonly latestDay: Day | null;
	readonly lastUpdated: PricesUpdatedCounts | null;
	readonly refreshing: boolean;
	readonly updatedNotice: boolean;
	syncFromSession: (session: Session, options?: { suppressNudge?: boolean }) => void;
	syncFromStatus: (status: PricesStatus, options?: { checkAfterMs?: number }) => void;
	triggerOnboardingCheck: (options?: PricesCheckOptions) => Promise<void>;
	markSessionNudged: () => void;
	markManualRefresh: (active: boolean) => void;
	handleVisibilityChange: (visible: boolean) => void;
	onBackgroundData: (listener: () => Promise<void> | void) => () => void;
	onBackgroundComplete: (listener: (addedData: boolean) => Promise<void> | void) => () => void;
	dismissUpdatedNotice: () => void;
	dispose: () => void;
}

/** Reactive Svelte 5 wrapper around `createPriceSync`, scoped to a single layout instance. */
export function createReactivePriceSync(
	controller: PriceSyncController = createPriceSync({ invalidateAll: () => invalidateAll() })
): ReactivePriceSync {
	let snapshot = $state<PriceSyncSnapshot>(controller.getSnapshot());
	const unsubscribe = controller.subscribe((next) => {
		snapshot = next;
	});

	return {
		get status() {
			return snapshot.status;
		},
		get latestDay() {
			return snapshot.latestDay;
		},
		get lastUpdated() {
			return snapshot.lastUpdated;
		},
		get refreshing() {
			return snapshot.refreshing;
		},
		get updatedNotice() {
			return snapshot.updatedNotice;
		},
		syncFromSession: (session, options) => controller.syncFromSession(session, options),
		syncFromStatus: (status, options) => controller.syncFromStatus(status, options),
		triggerOnboardingCheck: (options) => controller.triggerOnboardingCheck(options),
		markSessionNudged: () => controller.markSessionNudged(),
		markManualRefresh: (active) => controller.markManualRefresh(active),
		handleVisibilityChange: (visible) => controller.handleVisibilityChange(visible),
		onBackgroundData: (listener) => controller.onBackgroundData(listener),
		onBackgroundComplete: (listener) => controller.onBackgroundComplete(listener),
		dismissUpdatedNotice: () => controller.dismissUpdatedNotice(),
		dispose() {
			unsubscribe();
			controller.dispose();
		}
	};
}

export function setPriceSync(sync: ReactivePriceSync): ReactivePriceSync {
	return setContext(PRICE_SYNC_KEY, sync);
}

export function getPriceSync(): ReactivePriceSync | null {
	return getContext<ReactivePriceSync | undefined>(PRICE_SYNC_KEY) ?? null;
}
