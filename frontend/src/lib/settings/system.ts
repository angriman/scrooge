// Pure helpers for Settings -> System (health checks and verified SQLite backups).

import { day, formatRelativeAge, formatTimestamp } from '#lib/format/date.js';
import { getLanguage, t, type Language, type MessageKey } from '#lib/i18n/index.svelte.js';
import { addedPricesCount, pricesFetchedSummary, type PriceSyncSnapshot } from '#lib/prices.js';
import type {
	MarketDataSettingsPatch,
	PricesStatus,
	PricesUpdatedCounts,
	SettingsSystem,
	SystemBackup,
	SystemBackupResult,
	SystemCheck
} from '#lib/types.js';

export type SystemCheckStatus = 'ok' | 'warning' | 'error';

export interface SystemFeedback {
	tone: 'gain' | 'loss';
	message: string;
	details?: string[];
}

export interface MarketDataSummary {
	status: 'ok' | 'warning';
	skipped: boolean;
	badge: string;
	primary: string;
	secondary: string;
}

export interface MarketDataRefreshDetails {
	lastChecked: string;
	lastCheckedTitle?: string;
	lastUpdated: string | null;
	lastError: string | null;
}

const ERROR_CHECKS: ReadonlySet<string> = new Set(['database', 'schema', 'integrity', 'rules']);

const CHECK_TITLE_KEYS: Readonly<Record<string, MessageKey>> = {
	schema: 'settings.systemCheckSchema',
	integrity: 'settings.systemCheckIntegrity',
	rules: 'settings.systemCheckRules',
	originals: 'settings.systemCheckOriginals',
	prices: 'settings.systemCheckPrices',
	database: 'settings.systemCheckDatabase'
};

const UTC_TIMESTAMP = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})(?::\d{2})?Z$/;

/** Map a `doctor` check into a semantic UI status. Skipped checks (`not looked at: ...`) are
 * always warnings rather than green `ok`. */
export function checkStatus(check: SystemCheck): SystemCheckStatus {
	if (check.problems.length > 0) {
		return ERROR_CHECKS.has(check.name) ? 'error' : 'warning';
	}
	if (!check.ok || check.said.startsWith('not looked at:')) {
		return 'warning';
	}
	return 'ok';
}

/** Localized display title for a `doctor` check name, with a graceful fallback for future checks. */
export function checkTitle(name: string): string {
	const key = CHECK_TITLE_KEYS[name];
	if (key) return t(key);
	return name ? name[0].toUpperCase() + name.slice(1) : name;
}

/** Concise localized badge label summarizing one `doctor` check's status. */
export function checkBadgeLabel(check: SystemCheck): string {
	if (check.problems.length === 1) return t('settings.systemProblemsOne');
	if (check.problems.length > 1) {
		return t('settings.systemProblemsMany', { count: check.problems.length });
	}
	if (!check.ok || check.said.startsWith('not looked at:')) {
		return t('settings.systemStatusSkipped');
	}
	return t('settings.systemStatusOk');
}

/** Overall summary line for the Setup health panel header. */
export function systemHealthSummary(checks: readonly SystemCheck[]): string {
	const issues = checks.reduce((sum, check) => sum + check.problems.length, 0);
	if (issues === 1) return t('settings.systemHealthIssuesOne', { count: checks.length });
	if (issues > 1) return t('settings.systemHealthIssuesMany', { issues, count: checks.length });
	const attention = checks.filter((check) => checkStatus(check) !== 'ok').length;
	if (attention === 1) return t('settings.systemHealthAttentionOne');
	if (attention > 1) return t('settings.systemHealthAttentionMany', { attention });
	return t('settings.systemHealthAllOk', { count: checks.length });
}

/** Format a byte count into a concise human-readable label (`0 B`, `512 B`, `1.5 KB`, `12.4 MB`). */
export function formatBytes(bytes: number): string {
	if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
	const units = ['B', 'KB', 'MB', 'GB', 'TB'] as const;
	let value = bytes;
	let unit = 0;
	while (value >= 1024 && unit < units.length - 1) {
		value /= 1024;
		unit += 1;
	}
	if (unit === 0) return `${Math.round(value)} B`;
	const formatted = value >= 100 ? value.toFixed(0) : value.toFixed(1).replace(/\.0$/, '');
	return `${formatted} ${units[unit]}`;
}

/** Format a UTC ISO timestamp (`YYYY-MM-DDTHH:MM:SSZ`) deterministically as `12 Oct 2026, 09:30 UTC`. */
export function formatBackupTimestamp(isoUtc: string, language: Language = getLanguage()): string {
	const match = UTC_TIMESTAMP.exec(isoUtc.trim());
	if (!match) return isoUtc;
	const [, datePart, hours, minutes] = match;
	return `${day(datePart, language)}, ${hours}:${minutes} UTC`;
}

/** Safe URL for downloading a verified backup by its filename. */
export function backupDownloadUrl(filename: string): string {
	return `/system/backups/${encodeURIComponent(filename)}`;
}

/** Summary line shown above the verified backups list (`null` when empty). */
export function backupsSummary(
	backups: readonly SystemBackup[],
	language: Language = getLanguage()
): string | null {
	if (!backups.length) return null;
	const date = formatBackupTimestamp(backups[0].created_at, language);
	if (backups.length === 1) return t('settings.systemBackupsSummaryOne', { date });
	return t('settings.systemBackupsSummaryMany', { count: backups.length, date });
}

/** User-facing feedback notice after `POST /api/settings/system/backup` completes. */
export function backupSuccessSummary(result: SystemBackupResult): SystemFeedback {
	const filename = result.backup.filename;
	if (result.damage.length > 0) {
		return {
			tone: 'loss',
			message: t('settings.systemBackupDamaged', { filename }),
			details: result.damage
		};
	}
	if (result.pruned === 1) {
		return {
			tone: 'gain',
			message: t('settings.systemBackupSavedPrunedOne', { filename })
		};
	}
	if (result.pruned > 1) {
		return {
			tone: 'gain',
			message: t('settings.systemBackupSavedPrunedMany', { filename, count: result.pruned })
		};
	}
	return {
		tone: 'gain',
		message: t('settings.systemBackupSaved', { filename })
	};
}

/** Display summary for the Market data card on Settings -> System. */
export function marketDataSummary(
	system: SettingsSystem,
	language: Language = getLanguage()
): MarketDataSummary {
	const pricesCheck = system.checks.find((item) => item.name === 'prices');
	if (!pricesCheck || pricesCheck.said.startsWith('not looked at:')) {
		return {
			status: 'warning',
			skipped: true,
			badge: t('settings.systemStatusSkipped'),
			primary: t('settings.systemPricesSkippedTitle'),
			secondary: pricesCheck?.said ?? t('settings.systemPricesSkippedDetail')
		};
	}
	const { latest_price_date: latest, stale, missing_count: missing } = system.prices;
	const primary = latest
		? t('settings.systemPricesLatestDate', { date: day(latest, language) })
		: t('settings.systemPricesNoneStored');
	if (stale) {
		const count = Math.max(1, missing);
		return {
			status: 'warning',
			skipped: false,
			badge:
				count === 1 ? t('settings.systemProblemsOne') : t('settings.systemProblemsMany', { count }),
			primary,
			secondary:
				count === 1
					? t('settings.systemPricesStaleOne')
					: t('settings.systemPricesStaleMany', { count })
		};
	}
	return {
		status: 'ok',
		skipped: false,
		badge: t('settings.systemStatusOk'),
		primary,
		secondary: latest ? t('settings.systemPricesUpToDate') : t('settings.systemPricesNoneNeeded')
	};
}

/** Format persisted market-data refresh timestamps and last background error for Settings -> System. */
export function marketDataRefreshDetails(
	marketData: Pick<
		PricesStatus,
		'last_checked_at' | 'last_succeeded_at' | 'last_error' | 'last_updated'
	>,
	options: { language?: Language; now?: Date | number; timeZone?: string } = {}
): MarketDataRefreshDetails {
	const language = options.language ?? getLanguage();
	const lastChecked = marketData.last_checked_at
		? t('settings.systemPricesLastChecked', {
				time: formatRelativeAge(marketData.last_checked_at, {
					language,
					now: options.now,
					timeZone: options.timeZone
				})
			})
		: t('settings.systemPricesNotCheckedYet');
	const lastCheckedTitle = marketData.last_checked_at
		? formatTimestamp(marketData.last_checked_at, { language, timeZone: options.timeZone })
		: undefined;

	const added = addedPricesCount(marketData.last_updated);
	let lastUpdated: string | null = null;
	if (
		marketData.last_succeeded_at &&
		(marketData.last_succeeded_at !== marketData.last_checked_at || added > 0)
	) {
		const time = formatTimestamp(marketData.last_succeeded_at, {
			language,
			timeZone: options.timeZone
		});
		if (added > 0) {
			const summary = pricesFetchedSummary({
				...marketData.last_updated,
				errors: []
			}).replace(/\.$/, '');
			lastUpdated = t('settings.systemPricesLastUpdatedWithCounts', { time, summary });
		} else {
			lastUpdated = t('settings.systemPricesLastUpdated', { time });
		}
	}

	const trimmedError = marketData.last_error?.trim() || null;
	return {
		lastChecked,
		lastCheckedTitle,
		lastUpdated,
		lastError: trimmedError
	};
}

const ZERO_UPDATED_COUNTS: PricesUpdatedCounts = {
	closes: 0,
	rates: 0,
	splits: 0,
	dividends: 0
};

/** Merge server-loaded `market_data`, live `priceSync` state, and optimistic settings patches.
 * When `priceSync` has live status, its `refreshing` flag is authoritative so a 0-row or errored
 * background completion immediately clears a stale `base.refreshing === true` and never pairs
 * stale `base.last_updated` counts with a newer `last_succeeded_at`. */
export function mergeMarketData(
	base: PricesStatus,
	sync: Pick<PriceSyncSnapshot, 'status' | 'lastUpdated' | 'refreshing'> | null,
	pendingPatch: MarketDataSettingsPatch = {}
): PricesStatus {
	const live = sync?.status ?? null;
	if (!live) {
		return {
			...base,
			refreshing: Boolean(sync ? sync.refreshing || base.refreshing : base.refreshing),
			...pendingPatch
		};
	}
	const lastUpdated =
		sync?.lastUpdated ??
		(live.last_succeeded_at === base.last_succeeded_at ? base.last_updated : ZERO_UPDATED_COUNTS);
	return {
		...base,
		refreshing: Boolean(sync?.refreshing),
		last_checked_at: live.last_checked_at,
		last_succeeded_at: live.last_succeeded_at,
		last_error: live.last_error,
		last_updated: lastUpdated,
		...pendingPatch
	};
}
