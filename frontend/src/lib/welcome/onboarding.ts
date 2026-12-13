import { errorMessage, send } from '#lib/api.js';
import type {
	MarketDataSettingsPatch,
	PricesStatusSummary,
	RefreshInterval,
	Session,
	UIPreferences
} from '#lib/types.js';

export const ONBOARDING_DISMISSED_KEY = 'scrooge:onboarding_dismissed';

export type WelcomeStep = 1 | 2 | 3;

export type StorageLike = Pick<Storage, 'getItem' | 'setItem'>;

function resolveStorage(storage?: StorageLike | null): StorageLike | null {
	if (storage !== undefined) return storage;
	if (typeof window === 'undefined') return null;
	try {
		return window.localStorage;
	} catch {
		return null;
	}
}

export function isLocalOnboardingDismissed(storage?: StorageLike | null): boolean {
	const store = resolveStorage(storage);
	if (!store) return false;
	try {
		return store.getItem(ONBOARDING_DISMISSED_KEY) === '1';
	} catch {
		return false;
	}
}

export function markLocalOnboardingDismissed(storage?: StorageLike | null): void {
	const store = resolveStorage(storage);
	if (!store) return;
	try {
		store.setItem(ONBOARDING_DISMISSED_KEY, '1');
	} catch {
		// Ignore private-browsing or quota storage failures.
	}
}

/**
 * Whether `/` (Overview) should automatically redirect a new setup to `/welcome`.
 *
 * Stale `localStorage` dismissals are ignored whenever `session.ui.editable` is true so config
 * remains the cross-device source of truth.
 */
export function shouldAutoRedirectToWelcome(
	session: Pick<Session, 'read_only' | 'has_data' | 'ui'>,
	storage?: StorageLike | null
): boolean {
	if (session.read_only || session.has_data || session.ui.onboarding_completed) {
		return false;
	}
	if (!session.ui.editable && isLocalOnboardingDismissed(storage)) {
		return false;
	}
	return true;
}

export function defaultWelcomeOwner(
	session: Pick<Session, 'default_owner' | 'typing'>
): string | null {
	if (session.default_owner && session.typing.includes(session.default_owner)) {
		return session.default_owner;
	}
	return session.typing[0] ?? null;
}

export interface WelcomeMarketData {
	auto_refresh: boolean;
	refresh_interval: RefreshInterval;
	auto_logos: boolean;
	editable: boolean;
}

export function resolveWelcomeMarketData(
	session: Pick<Session, 'read_only' | 'prices_status' | 'ui'>,
	liveStatus: PricesStatusSummary | null = null,
	pendingPatch: MarketDataSettingsPatch = {}
): WelcomeMarketData {
	const base = liveStatus ?? session.prices_status;
	return {
		auto_refresh: pendingPatch.auto_refresh ?? base?.auto_refresh ?? true,
		refresh_interval: pendingPatch.refresh_interval ?? base?.refresh_interval ?? '6h',
		auto_logos: pendingPatch.auto_logos ?? base?.auto_logos ?? true,
		editable: session.ui.editable && !session.read_only
	};
}

export interface PersistOnboardingResult {
	ok: boolean;
	error: string | null;
}

export async function persistOnboardingCompleted(
	token: string,
	editable: boolean,
	storage?: StorageLike | null
): Promise<PersistOnboardingResult> {
	if (!editable) {
		markLocalOnboardingDismissed(storage);
		return { ok: true, error: null };
	}
	const done = await send<{ ui: UIPreferences }>(
		'/api/settings/preferences',
		{ onboarding_completed: true },
		token
	);
	if (done.ok) {
		return { ok: true, error: null };
	}
	if (done.status === 404) {
		markLocalOnboardingDismissed(storage);
		return { ok: true, error: null };
	}
	return { ok: false, error: errorMessage(done) };
}
