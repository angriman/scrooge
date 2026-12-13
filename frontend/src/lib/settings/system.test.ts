import { render } from 'svelte/server';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type { PricesStatus, SettingsSystem, SystemCheck } from '#lib/types.js';
import SystemSettings from './SystemSettings.svelte';
import {
	backupDownloadUrl,
	backupSuccessSummary,
	backupsSummary,
	checkBadgeLabel,
	checkStatus,
	checkTitle,
	formatBackupTimestamp,
	formatBytes,
	marketDataRefreshDetails,
	marketDataSummary,
	mergeMarketData,
	systemHealthSummary
} from './system.js';

const HEALTHY_CHECKS: SystemCheck[] = [
	{
		name: 'schema',
		said: 'version 16, the one this code expects',
		problems: [],
		advice: '',
		ok: true
	},
	{ name: 'integrity', said: 'no damage found', problems: [], advice: '', ok: true },
	{ name: 'rules', said: '24 rules in 2 files', problems: [], advice: '', ok: true },
	{
		name: 'originals',
		said: 'the file of each of 12 statements is kept',
		problems: [],
		advice: '',
		ok: true
	},
	{
		name: 'prices',
		said: 'a close or a rate of the last week for all that is held',
		problems: [],
		advice: '',
		ok: true
	}
];

function makeMarketData(overrides: Partial<PricesStatus> = {}): PricesStatus {
	return {
		refreshing: false,
		auto_refresh: true,
		refresh_interval: '24h',
		auto_logos: true,
		editable: true,
		can_fetch: true,
		latest_day: '2026-10-11',
		stale: false,
		last_checked_at: '2026-10-12T09:00:00Z',
		last_succeeded_at: '2026-10-12T09:00:00Z',
		last_error: null,
		last_updated: { closes: 0, rates: 0, splits: 0, dividends: 0 },
		...overrides
	};
}

function makeSystem(overrides: Partial<SettingsSystem> = {}): SettingsSystem {
	const readOnly = overrides.read_only ?? false;
	const prices = overrides.prices ?? {
		latest_price_date: '2026-10-11',
		stale: false,
		missing_count: 0,
		problems: [],
		can_fetch: !readOnly
	};
	return {
		checks: HEALTHY_CHECKS,
		prices,
		market_data:
			overrides.market_data ??
			makeMarketData({
				editable: !readOnly,
				can_fetch: prices.can_fetch,
				latest_day: prices.latest_price_date,
				stale: prices.stale
			}),
		backups: [
			{
				filename: 'scrooge-backup-20261012T093000Z.db',
				created_at: '2026-10-12T09:30:00Z',
				size_bytes: 1_572_864
			},
			{
				filename: 'scrooge-backup-20261011T080000Z.db',
				created_at: '2026-10-11T08:00:00Z',
				size_bytes: 512_000
			}
		],
		retention: { daily: 7, weekly: 8, monthly: 12 },
		read_only: readOnly,
		can_backup: !readOnly,
		can_download: !readOnly,
		errors: [],
		...overrides
	};
}

afterEach(() => {
	setLanguage('en');
});

describe('system settings helpers', () => {
	it('classifies ok, warning, error, and skipped doctor checks accurately', () => {
		expect(checkStatus(HEALTHY_CHECKS[0])).toBe('ok');
		expect(
			checkStatus({
				name: 'rules',
				said: 'an import would be refused',
				problems: ['broken yaml'],
				advice: '',
				ok: false
			})
		).toBe('error');
		expect(
			checkStatus({
				name: 'database',
				said: 'cannot be read',
				problems: ['file is not a database'],
				advice: '',
				ok: false
			})
		).toBe('error');
		expect(
			checkStatus({
				name: 'originals',
				said: '1 of 5 statements without their file',
				problems: ['migros.csv'],
				advice: 'Run scrooge keep.',
				ok: false
			})
		).toBe('warning');
		expect(
			checkStatus({
				name: 'prices',
				said: 'not looked at: they read schema version 16',
				problems: [],
				advice: '',
				ok: false
			})
		).toBe('warning');
		// Even if ok were accidentally true, a skipped check never becomes green ok.
		expect(
			checkStatus({
				name: 'originals',
				said: 'not looked at: they read schema version 16',
				problems: [],
				advice: '',
				ok: true
			})
		).toBe('warning');
	});

	it('maps check titles, badges, and health summaries in EN and IT', () => {
		setLanguage('en');
		expect(checkTitle('rules')).toBe('Rules & config');
		expect(checkTitle('database')).toBe('Database');
		expect(checkTitle('custom')).toBe('Custom');
		expect(checkBadgeLabel(HEALTHY_CHECKS[0])).toBe('OK');
		expect(
			checkBadgeLabel({
				name: 'prices',
				said: 'not looked at: they read schema version 16',
				problems: [],
				advice: '',
				ok: false
			})
		).toBe('Skipped');
		expect(
			checkBadgeLabel({
				name: 'originals',
				said: '2 missing',
				problems: ['a.csv', 'b.csv'],
				advice: '',
				ok: false
			})
		).toBe('2 issues');
		expect(systemHealthSummary(HEALTHY_CHECKS)).toBe('All 5 checks passed.');
		expect(
			systemHealthSummary([
				{ ...HEALTHY_CHECKS[0], problems: ['older'], ok: false },
				{ name: 'originals', said: 'not looked at: ...', problems: [], advice: '', ok: false }
			])
		).toBe('1 issue found across 2 checks.');
		expect(
			systemHealthSummary([
				HEALTHY_CHECKS[0],
				{ name: 'originals', said: 'not looked at: ...', problems: [], advice: '', ok: false }
			])
		).toBe('1 check needs attention.');

		setLanguage('it');
		expect(checkTitle('rules')).toBe('Regole e configurazione');
		expect(checkTitle('integrity')).toBe('Integrità');
		expect(systemHealthSummary(HEALTHY_CHECKS)).toBe('Tutti i 5 controlli superati.');
	});

	it('formats byte sizes, UTC backup timestamps, URLs, and feedback summaries deterministically', () => {
		expect(formatBytes(0)).toBe('0 B');
		expect(formatBytes(-5)).toBe('0 B');
		expect(formatBytes(512)).toBe('512 B');
		expect(formatBytes(1024)).toBe('1 KB');
		expect(formatBytes(1536)).toBe('1.5 KB');
		expect(formatBytes(128 * 1024)).toBe('128 KB');
		expect(formatBytes(1_572_864)).toBe('1.5 MB');
		expect(formatBytes(2 * 1024 ** 3)).toBe('2 GB');

		expect(formatBackupTimestamp('2026-10-12T09:30:00Z', 'en')).toBe('12 Oct 2026, 09:30 UTC');
		expect(formatBackupTimestamp('2026-10-12T09:30:00Z', 'it')).toBe('12 Ott 2026, 09:30 UTC');
		expect(formatBackupTimestamp('unexpected')).toBe('unexpected');

		expect(backupDownloadUrl('scrooge-backup-20261012T093000Z.db')).toBe(
			'/system/backups/scrooge-backup-20261012T093000Z.db'
		);

		const sampleBackup = {
			filename: 'scrooge-backup-20261012T093000Z.db',
			created_at: '2026-10-12T09:30:00Z',
			size_bytes: 1024
		};
		expect(backupsSummary([])).toBeNull();
		expect(backupsSummary([sampleBackup], 'en')).toBe(
			'1 verified backup · Latest 12 Oct 2026, 09:30 UTC'
		);
		expect(
			backupSuccessSummary({ backup: sampleBackup, pruned: 0, damage: [], errors: [] })
		).toEqual({
			tone: 'gain',
			message: 'Backup saved (scrooge-backup-20261012T093000Z.db).'
		});
		expect(
			backupSuccessSummary({ backup: sampleBackup, pruned: 1, damage: [], errors: [] }).message
		).toContain('1 older copy pruned');
		expect(
			backupSuccessSummary({ backup: sampleBackup, pruned: 3, damage: [], errors: [] }).message
		).toContain('3 older copies pruned');
		expect(
			backupSuccessSummary({
				backup: sampleBackup,
				pruned: 0,
				damage: ['orphan row'],
				errors: []
			})
		).toEqual({
			tone: 'loss',
			message:
				'Backup saved (scrooge-backup-20261012T093000Z.db), but integrity damage was detected. No older backups were pruned.',
			details: ['orphan row']
		});
	});

	it('summarizes market data freshness across current, empty, stale, and skipped states in EN and IT', () => {
		setLanguage('en');
		expect(marketDataSummary(makeSystem())).toEqual({
			status: 'ok',
			skipped: false,
			badge: 'OK',
			primary: 'Prices through 11 Oct 2026',
			secondary: 'All held securities and currencies are up to date.'
		});
		expect(
			marketDataSummary(
				makeSystem({
					prices: {
						latest_price_date: null,
						stale: false,
						missing_count: 0,
						problems: [],
						can_fetch: true
					}
				})
			)
		).toEqual({
			status: 'ok',
			skipped: false,
			badge: 'OK',
			primary: 'No prices stored yet',
			secondary: 'Nothing requires market prices yet.'
		});
		expect(
			marketDataSummary(
				makeSystem({
					prices: {
						latest_price_date: '2026-09-20',
						stale: true,
						missing_count: 1,
						problems: ['ACME: the newest close is of 2026-09-20'],
						can_fetch: true
					}
				})
			)
		).toEqual({
			status: 'warning',
			skipped: false,
			badge: '1 issue',
			primary: 'Prices through 20 Sep 2026',
			secondary: '1 holding or currency is out of date.'
		});
		expect(
			marketDataSummary(
				makeSystem({
					checks: [
						{
							name: 'prices',
							said: 'not looked at: they read schema version 16',
							problems: [],
							advice: '',
							ok: false
						}
					],
					prices: {
						latest_price_date: null,
						stale: false,
						missing_count: 0,
						problems: [],
						can_fetch: false
					}
				})
			)
		).toEqual({
			status: 'warning',
			skipped: true,
			badge: 'Skipped',
			primary: 'Not checked',
			secondary: 'not looked at: they read schema version 16'
		});

		setLanguage('it');
		expect(marketDataSummary(makeSystem())).toEqual({
			status: 'ok',
			skipped: false,
			badge: 'OK',
			primary: 'Prezzi fino al 11 Ott 2026',
			secondary: 'Tutti i titoli detenuti e le valute sono aggiornati.'
		});
	});

	it('formats persisted market-data refresh details across never-checked, updated, distinct, and error states', () => {
		const now = new Date('2026-10-12T10:00:00Z');
		setLanguage('en');
		expect(
			marketDataRefreshDetails(
				makeMarketData({
					last_checked_at: null,
					last_succeeded_at: null,
					last_error: null
				}),
				{ now, timeZone: 'UTC' }
			)
		).toEqual({
			lastChecked: 'Not checked yet',
			lastCheckedTitle: undefined,
			lastUpdated: null,
			lastError: null
		});

		expect(
			marketDataRefreshDetails(
				makeMarketData({
					last_checked_at: '2026-10-12T09:55:00Z',
					last_succeeded_at: '2026-10-12T09:55:00Z',
					last_updated: { closes: 4, rates: 1, splits: 0, dividends: 0 }
				}),
				{ now, timeZone: 'UTC' }
			)
		).toEqual({
			lastChecked: 'Last checked 5 min ago',
			lastCheckedTitle: '12 Oct 2026, 09:55',
			lastUpdated: 'Last updated 12 Oct 2026, 09:55 · Added 4 closes and 1 FX rate',
			lastError: null
		});

		expect(
			marketDataRefreshDetails(
				makeMarketData({
					last_checked_at: '2026-10-12T09:55:00Z',
					last_succeeded_at: '2026-10-11T08:00:00Z',
					last_error: 'Network timeout',
					last_updated: { closes: 0, rates: 0, splits: 0, dividends: 0 }
				}),
				{ now, timeZone: 'UTC' }
			)
		).toEqual({
			lastChecked: 'Last checked 5 min ago',
			lastCheckedTitle: '12 Oct 2026, 09:55',
			lastUpdated: 'Last updated 11 Oct 2026, 08:00',
			lastError: 'Network timeout'
		});

		setLanguage('it');
		expect(
			marketDataRefreshDetails(
				makeMarketData({
					last_checked_at: '2026-10-12T09:55:00Z',
					last_succeeded_at: '2026-10-12T09:55:00Z',
					last_updated: { closes: 2, rates: 0, splits: 0, dividends: 0 }
				}),
				{ now, timeZone: 'UTC' }
			)
		).toEqual({
			lastChecked: 'Ultimo controllo 5 min fa',
			lastCheckedTitle: '12 Ott 2026, 09:55',
			lastUpdated: 'Ultimo aggiornamento 12 Ott 2026, 09:55 · Aggiunti: 2 chiusure',
			lastError: null
		});
	});

	it('merges live priceSync state cleanly so 0-row completion never sticks refreshing true or pairs stale counts', () => {
		const staleInFlightBase = makeMarketData({
			refreshing: true,
			last_checked_at: '2026-10-10T09:00:00Z',
			last_succeeded_at: '2026-10-10T09:00:00Z',
			last_updated: { closes: 4, rates: 1, splits: 0, dividends: 0 }
		});

		// Live poll finished with 0 new rows: refreshing must immediately turn false and counts must update.
		const mergedZero = mergeMarketData(
			staleInFlightBase,
			{
				status: {
					refreshing: false,
					auto_refresh: true,
					refresh_interval: '24h',
					auto_logos: true,
					last_checked_at: '2026-10-12T10:00:00Z',
					last_succeeded_at: '2026-10-12T10:00:00Z',
					last_error: null
				},
				lastUpdated: { closes: 0, rates: 0, splits: 0, dividends: 0 },
				refreshing: false
			},
			{ refresh_interval: '6h' }
		);
		expect(mergedZero.refreshing).toBe(false);
		expect(mergedZero.last_checked_at).toBe('2026-10-12T10:00:00Z');
		expect(mergedZero.last_succeeded_at).toBe('2026-10-12T10:00:00Z');
		expect(mergedZero.last_updated).toEqual({ closes: 0, rates: 0, splits: 0, dividends: 0 });
		expect(mergedZero.refresh_interval).toBe('6h');

		// When sync.lastUpdated is null (e.g. from /api/session summary) and last_succeeded_at advanced,
		// stale base.last_updated counts must not be paired with the newer timestamp.
		const mergedFromSummary = mergeMarketData(staleInFlightBase, {
			status: {
				refreshing: false,
				auto_refresh: true,
				refresh_interval: '24h',
				auto_logos: true,
				last_checked_at: '2026-10-12T10:00:00Z',
				last_succeeded_at: '2026-10-12T10:00:00Z',
				last_error: 'Timeout'
			},
			lastUpdated: null,
			refreshing: false
		});
		expect(mergedFromSummary.refreshing).toBe(false);
		expect(mergedFromSummary.last_error).toBe('Timeout');
		expect(mergedFromSummary.last_updated).toEqual({
			closes: 0,
			rates: 0,
			splits: 0,
			dividends: 0
		});

		// Without priceSync context, base.refreshing is preserved.
		expect(mergeMarketData(staleInFlightBase, null).refreshing).toBe(true);
	});
});

describe('SystemSettings.svelte SSR rendering', () => {
	it('renders healthy setup checks and downloadable backups with retention summary', () => {
		const { body } = render(SystemSettings, {
			props: { system: makeSystem() }
		});
		expect(body).toContain('Setup health');
		expect(body).toContain('All 5 checks passed.');
		expect(body).toContain('Re-check');
		expect(body).toContain('Rules &amp; config');
		expect(body).toContain('Backups');
		expect(body).toContain('7 daily, 8 weekly, and 12 monthly');
		expect(body).toContain('Back up now');
		expect(body).toContain('2 verified backups · Latest 12 Oct 2026, 09:30 UTC');
		expect(body).toContain('Latest');
		expect(body).toContain('1.5 MB');
		expect(body).toContain('href="/system/backups/scrooge-backup-20261012T093000Z.db"');
		expect(body).toContain('data-sveltekit-reload');
		expect(body).not.toContain('<details');
	});

	it('renders errors, warnings, skipped checks, problems, advice, and feedback notices', () => {
		const degraded = makeSystem({
			checks: [
				{
					name: 'schema',
					said: 'older than this code',
					problems: ['version 15: this code brings it to 16'],
					advice: 'Run scrooge migrate --dry-run first.',
					ok: false
				},
				{
					name: 'originals',
					said: 'not looked at: they read schema version 16',
					problems: [],
					advice: '',
					ok: false
				},
				{
					name: 'prices',
					said: 'out of date',
					problems: ['ACME (USD)'],
					advice: 'Fetch missing market prices.',
					ok: false
				}
			],
			errors: ['Scrooge.yaml: invalid mapping.']
		});
		const { body } = render(SystemSettings, {
			props: {
				system: degraded,
				backupFeedback: {
					tone: 'loss',
					message: 'Integrity damage detected.',
					details: ['a row of accounts refers to a missing row of owners']
				}
			}
		});
		expect(body).toContain('2 issues found across 3 checks.');
		expect(body).toContain('Scrooge.yaml: invalid mapping.');
		expect(body).toContain('bg-loss-soft text-loss');
		expect(body).toContain('bg-caution-soft text-caution');
		expect(body).toContain('Skipped');
		expect(body).toContain('aria-expanded="true"');
		expect(body).toContain('version 15: this code brings it to 16');
		expect(body).toContain('Run scrooge migrate --dry-run first.');
		expect(body).toContain('ACME (USD)');
		expect(body).toContain('role="alert"');
		expect(body).toContain('a row of accounts refers to a missing row of owners');
	});

	it('renders inline EmptyState when no backups exist and hides mutating/download controls in read-only mode', () => {
		const emptyWritable = render(SystemSettings, {
			props: { system: makeSystem({ backups: [] }) }
		}).body;
		expect(emptyWritable).toContain('<h3');
		expect(emptyWritable).toContain('No backups yet');
		expect(emptyWritable).toContain('Back up now');
		expect(emptyWritable).not.toContain('rounded-lead');

		const readOnlyWithBackups = render(SystemSettings, {
			props: {
				system: makeSystem({ read_only: true, can_backup: false, can_download: false })
			}
		}).body;
		expect(readOnlyWithBackups).not.toContain('Back up now');
		expect(readOnlyWithBackups).not.toContain('/system/backups/');
		expect(readOnlyWithBackups).toContain(
			'Backups can’t be created or downloaded in read-only mode.'
		);
		expect(readOnlyWithBackups).toContain('Re-check');

		const readOnlyEmpty = render(SystemSettings, {
			props: {
				system: makeSystem({
					backups: [],
					read_only: true,
					can_backup: false,
					can_download: false
				})
			}
		}).body;
		expect(readOnlyEmpty).toContain('read-only database copy');
		expect(readOnlyEmpty).not.toContain('Back up now');
	});

	it('renders localized Italian copy cleanly', () => {
		setLanguage('it');
		const { body } = render(SystemSettings, {
			props: { system: makeSystem() }
		});
		expect(body).toContain('Salute del sistema');
		expect(body).toContain('Tutti i 5 controlli superati.');
		expect(body).toContain('Ricontrolla');
		expect(body).toContain('Crea backup');
		expect(body).toContain('12 Ott 2026, 09:30 UTC');
		expect(body).toContain('Più recente');
		expect(body).toContain('Scarica');
		expect(body).toContain('Dati di mercato');
		expect(body).toContain('Aggiorna prezzi');
		expect(body).toContain('Prezzi fino al 11 Ott 2026');
		expect(body).toContain('Aggiorna prezzi e cambi in automatico');
		expect(body).toContain('Ogni 6 ore');
		expect(body).toContain('Ogni 12 ore');
		expect(body).toContain('Ogni giorno');
		expect(body).toContain('Scarica loghi titoli all’importazione');
	});

	it('renders Market data card across current, auto-refresh toggles, timestamps, background refresh, error, no-config, stale, busy, feedback, read-only, unavailable, and skipped states', () => {
		const now = new Date('2026-10-12T10:00:00Z');
		const fresh = render(SystemSettings, {
			props: {
				system: makeSystem({
					market_data: makeMarketData({
						auto_refresh: true,
						refresh_interval: '6h',
						auto_logos: true,
						last_checked_at: '2026-10-12T09:50:00Z',
						last_succeeded_at: '2026-10-12T09:50:00Z',
						last_updated: { closes: 3, rates: 1, splits: 0, dividends: 0 }
					})
				}),
				now,
				timeZone: 'UTC'
			}
		}).body;
		expect(fresh).toContain('Market data');
		expect(fresh).toContain('Prices through 11 Oct 2026');
		expect(fresh).toContain('All held securities and currencies are up to date.');
		expect(fresh).toContain('Last checked 10 min ago');
		expect(fresh).toContain('Last updated 12 Oct 2026, 09:50 · Added 3 closes and 1 FX rate');
		expect(fresh).toContain('Auto-update daily prices &amp; FX');
		expect(fresh).toContain('Check interval');
		expect(fresh).toContain('Every 6h');
		expect(fresh).toContain('Every 12h');
		expect(fresh).toContain('Daily');
		expect(fresh).toContain('Auto-fetch instrument logos on import');
		expect(fresh).toContain('Fetch latest prices');

		// Turning auto_refresh off hides Check interval row; last_error renders a caution notice; background refreshing spins the button.
		const bgRefreshingWithError = render(SystemSettings, {
			props: {
				system: makeSystem({
					market_data: makeMarketData({
						refreshing: true,
						auto_refresh: false,
						auto_logos: false,
						last_checked_at: null,
						last_succeeded_at: null,
						last_error: 'Yahoo Finance timed out'
					})
				}),
				marketDataError: 'Couldn’t save config.',
				now,
				timeZone: 'UTC'
			}
		}).body;
		expect(bgRefreshingWithError).not.toContain('Check interval');
		expect(bgRefreshingWithError).toContain('Not checked yet');
		expect(bgRefreshingWithError).toContain('Last background refresh failed');
		expect(bgRefreshingWithError).toContain('Yahoo Finance timed out');
		expect(bgRefreshingWithError).toContain('Couldn’t save config.');
		expect(bgRefreshingWithError).toContain('aria-busy="true"');
		expect(bgRefreshingWithError).toContain('Fetching prices…');
		expect(bgRefreshingWithError).toContain('animate-spin motion-reduce:animate-none');

		// Non-editable (no scrooge.yaml) shows no-config hint and disables segmented controls.
		const noConfig = render(SystemSettings, {
			props: {
				system: makeSystem({
					market_data: makeMarketData({ editable: false })
				})
			}
		}).body;
		expect(noConfig).toContain(
			'No config file is attached, so market-data settings can’t be saved here.'
		);
		expect(noConfig).toContain('disabled');

		const staleBusy = render(SystemSettings, {
			props: {
				system: makeSystem({
					prices: {
						latest_price_date: null,
						stale: true,
						missing_count: 2,
						problems: ['ACME: no close stored', 'USD: no rate stored'],
						can_fetch: true
					}
				}),
				fetchingPrices: true,
				priceFeedback: {
					tone: 'caution',
					message: 'Added 4 closes. 1 ticker or currency couldn’t be fetched.',
					details: ['BADD: no prices.']
				}
			}
		}).body;
		expect(staleBusy).toContain('No prices stored yet');
		expect(staleBusy).toContain('2 holdings or currencies are out of date.');
		expect(staleBusy).toContain('2 issues');
		expect(staleBusy).toContain('bg-brand');
		expect(staleBusy).toContain('text-on-brand');
		expect(staleBusy).toContain('aria-busy="true"');
		expect(staleBusy).toContain('Fetching prices…');
		expect(staleBusy).toContain('animate-spin motion-reduce:animate-none');
		expect(staleBusy).toContain('Added 4 closes. 1 ticker or currency couldn’t be fetched.');
		expect(staleBusy).toContain('BADD: no prices.');

		const readOnly = render(SystemSettings, {
			props: {
				system: makeSystem({
					read_only: true,
					can_backup: false,
					can_download: false,
					prices: {
						latest_price_date: '2026-10-11',
						stale: false,
						missing_count: 0,
						problems: [],
						can_fetch: false
					}
				})
			}
		}).body;
		expect(readOnly).not.toContain('Fetch latest prices');
		expect(readOnly).toContain('Prices can’t be fetched in read-only mode.');

		const unavailable = render(SystemSettings, {
			props: {
				system: makeSystem({
					prices: {
						latest_price_date: '2026-10-11',
						stale: false,
						missing_count: 0,
						problems: [],
						can_fetch: false
					}
				})
			}
		}).body;
		expect(unavailable).not.toContain('Fetch latest prices');
		expect(unavailable).toContain('Automatic price fetching isn’t enabled on this server.');

		const skipped = render(SystemSettings, {
			props: {
				system: makeSystem({
					checks: [
						{
							name: 'database',
							said: 'cannot be read',
							problems: ['corrupt'],
							advice: '',
							ok: false
						}
					],
					prices: {
						latest_price_date: null,
						stale: false,
						missing_count: 0,
						problems: [],
						can_fetch: false
					}
				})
			}
		}).body;
		expect(skipped).toContain('Not checked');
		expect(skipped).toContain('Skipped');
		expect(skipped).not.toContain('Fetch latest prices');
		expect(skipped).not.toContain('Automatic price fetching isn’t enabled on this server.');
	});
});
