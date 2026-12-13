import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render } from 'svelte/server';

vi.mock('$app/state', () => ({
	page: { url: new URL('http://127.0.0.1/app/settings/appearance') }
}));
import { setLanguage } from '#lib/i18n/index.svelte.js';
import type {
	Session,
	SettingsCategories,
	SettingsCurrencies,
	SettingsPeople,
	Staged,
	SupportedSource
} from '#lib/types.js';
import SettingsLayout from '../../routes/settings/+layout.svelte';
import WelcomeStepData from './WelcomeStepData.svelte';
import WelcomeStepPrices from './WelcomeStepPrices.svelte';
import WelcomeStepSetup from './WelcomeStepSetup.svelte';
import WelcomeStepper from './WelcomeStepper.svelte';
import {
	ONBOARDING_DISMISSED_KEY,
	defaultWelcomeOwner,
	isLocalOnboardingDismissed,
	markLocalOnboardingDismissed,
	persistOnboardingCompleted,
	resolveWelcomeMarketData,
	shouldAutoRedirectToWelcome,
	type StorageLike
} from './onboarding.js';

function memoryStorage(
	initial: Record<string, string> = {}
): StorageLike & { data: Record<string, string> } {
	const data = { ...initial };
	return {
		data,
		getItem: (key) => (key in data ? data[key] : null),
		setItem: (key, value) => {
			data[key] = value;
		}
	};
}

function sampleSession(overrides: Partial<Session> = {}): Session {
	const base: Session = {
		people: [
			{
				name: 'Lukas',
				committed: 0,
				first: null,
				last: null,
				staged: 0,
				transactions: 0,
				covered: null
			}
		],
		has_data: false,
		currencies: ['CHF', 'EUR', 'USD'],
		currency: 'CHF',
		table_currencies: ['CHF', 'EUR'],
		default_owner: 'Lukas',
		languages: ['en', 'it'],
		language: 'en',
		read_only: false,
		signing: false,
		rules: true,
		prices: true,
		typing: ['Lukas'],
		token: 'tok-welcome',
		build: { version: '1.0.0', sha: 'abc1234', date: '2026-10-01' },
		ui: {
			currency_display: 'symbol',
			top_bar_selectors: false,
			cashflow_salary_metrics: true,
			securities_show_options: true,
			investments_compare: [],
			asset_palette: 'classic',
			asset_colors: {},
			onboarding_completed: false,
			editable: true
		}
	};
	return {
		...base,
		...overrides,
		ui: { ...base.ui, ...(overrides.ui ?? {}) }
	};
}

const SAMPLE_CURRENCIES: SettingsCurrencies = {
	currency: 'CHF',
	currencies: ['CHF', 'EUR', 'USD'],
	table_currencies: ['CHF', 'EUR'],
	language: 'en',
	languages: ['en', 'it'],
	editable: true,
	errors: []
};

const SAMPLE_PEOPLE: SettingsPeople = {
	people: [
		{
			name: 'Lukas',
			patterns: ['LUKAS MULLER'],
			committed: 0,
			staged: 0,
			configured: true,
			accounts: []
		}
	],
	default_owner: 'Lukas',
	editable: true,
	errors: []
};

const SAMPLE_CATEGORIES: SettingsCategories = {
	categories: [],
	groups: ['Home'],
	unmatched: 'Uncategorized',
	editable: true,
	unmatched_editable: true,
	errors: []
};

const SAMPLE_SOURCES: SupportedSource[] = [
	{
		name: 'migros',
		label: 'Migros Bank account statement',
		group: 'bank',
		formats: ['CSV'],
		ocr: false,
		note_key: null
	},
	{
		name: 'ibkr',
		label: 'IBKR activity statement',
		group: 'broker',
		formats: ['CSV'],
		ocr: false,
		note_key: null
	}
];

const SAMPLE_STAGED: Staged = {
	owners: ['Lukas'],
	owner: 'Lukas',
	files: [],
	rows: [],
	groups: [],
	totals: [],
	gaps: [],
	waiting: 0,
	choices: { accounts: [], categories: [], leaves: [] },
	under: ['Home'],
	unmatched: 'Uncategorized',
	rules: true,
	lookup: true,
	committed: 0,
	sources: SAMPLE_SOURCES,
	ocr_available: true,
	errors: []
};

afterEach(() => {
	setLanguage('en');
	vi.restoreAllMocks();
});

describe('onboarding helpers', () => {
	it('decides auto-redirect accurately across writable, read-only, populated, and localStorage states', () => {
		const storage = memoryStorage();
		const emptyWritable = sampleSession();
		expect(shouldAutoRedirectToWelcome(emptyWritable, storage)).toBe(true);

		expect(shouldAutoRedirectToWelcome(sampleSession({ read_only: true }), storage)).toBe(false);
		expect(shouldAutoRedirectToWelcome(sampleSession({ has_data: true }), storage)).toBe(false);
		expect(
			shouldAutoRedirectToWelcome(
				sampleSession({ ui: { ...sampleSession().ui, onboarding_completed: true } }),
				storage
			)
		).toBe(false);

		// When config is not editable, localStorage dismissal suppresses auto-redirect.
		const nonEditable = sampleSession({ ui: { ...sampleSession().ui, editable: false } });
		expect(shouldAutoRedirectToWelcome(nonEditable, storage)).toBe(true);
		markLocalOnboardingDismissed(storage);
		expect(isLocalOnboardingDismissed(storage)).toBe(true);
		expect(shouldAutoRedirectToWelcome(nonEditable, storage)).toBe(false);

		// Stale localStorage dismissal must NOT suppress /welcome when config IS editable.
		expect(shouldAutoRedirectToWelcome(emptyWritable, storage)).toBe(true);
	});

	it('resolves default welcome owner from default_owner or typing list', () => {
		expect(defaultWelcomeOwner({ default_owner: 'Anna', typing: ['Lukas', 'Anna'] })).toBe('Anna');
		expect(defaultWelcomeOwner({ default_owner: 'Missing', typing: ['Lukas', 'Anna'] })).toBe(
			'Lukas'
		);
		expect(defaultWelcomeOwner({ default_owner: null, typing: [] })).toBeNull();
	});

	it('persists onboarding_completed via preferences API with localStorage fallback on non-editable or 404', async () => {
		const storage = memoryStorage();
		const fetchSpy = vi.spyOn(globalThis, 'fetch');

		// Non-editable writes directly to localStorage without hitting network.
		const localRes = await persistOnboardingCompleted('tok', false, storage);
		expect(localRes).toEqual({ ok: true, error: null });
		expect(storage.data[ONBOARDING_DISMISSED_KEY]).toBe('1');
		expect(fetchSpy).not.toHaveBeenCalled();

		// Editable posts to /api/settings/preferences.
		fetchSpy.mockResolvedValueOnce(
			new Response(JSON.stringify({ ui: { ...sampleSession().ui, onboarding_completed: true } }), {
				status: 200,
				headers: { 'content-type': 'application/json' }
			})
		);
		const apiRes = await persistOnboardingCompleted('tok-1', true, memoryStorage());
		expect(apiRes).toEqual({ ok: true, error: null });
		expect(fetchSpy).toHaveBeenCalledWith(
			'/api/settings/preferences',
			expect.objectContaining({
				method: 'POST',
				body: JSON.stringify({ onboarding_completed: true })
			})
		);

		// 404 falls back to localStorage cleanly.
		const fallbackStorage = memoryStorage();
		fetchSpy.mockResolvedValueOnce(new Response('Not Found', { status: 404 }));
		const fallbackRes = await persistOnboardingCompleted('tok-1', true, fallbackStorage);
		expect(fallbackRes).toEqual({ ok: true, error: null });
		expect(fallbackStorage.data[ONBOARDING_DISMISSED_KEY]).toBe('1');

		// 409 broken YAML surfaces error without marking localStorage.
		const errStorage = memoryStorage();
		fetchSpy.mockResolvedValueOnce(
			new Response(JSON.stringify({ errors: ['Invalid YAML syntax.'] }), {
				status: 409,
				headers: { 'content-type': 'application/json' }
			})
		);
		const errRes = await persistOnboardingCompleted('tok-1', true, errStorage);
		expect(errRes).toEqual({ ok: false, error: 'Invalid YAML syntax.' });
		expect(errStorage.data[ONBOARDING_DISMISSED_KEY]).toBeUndefined();
	});

	it('resolves welcome market-data defaults, live sync overrides, pending patches, and editability', () => {
		const defaults = resolveWelcomeMarketData(sampleSession());
		expect(defaults).toEqual({
			auto_refresh: true,
			refresh_interval: '6h',
			auto_logos: true,
			editable: true
		});

		const fromSession = resolveWelcomeMarketData(
			sampleSession({
				prices_status: {
					refreshing: false,
					auto_refresh: false,
					refresh_interval: '24h',
					auto_logos: false,
					last_checked_at: null,
					last_succeeded_at: null,
					last_error: null
				}
			})
		);
		expect(fromSession).toEqual({
			auto_refresh: false,
			refresh_interval: '24h',
			auto_logos: false,
			editable: true
		});

		const withLiveAndPatch = resolveWelcomeMarketData(
			sampleSession({ read_only: true }),
			{
				refreshing: false,
				auto_refresh: true,
				refresh_interval: '12h',
				auto_logos: false,
				last_checked_at: null,
				last_succeeded_at: null,
				last_error: null
			},
			{ auto_logos: true }
		);
		expect(withLiveAndPatch).toEqual({
			auto_refresh: true,
			refresh_interval: '12h',
			auto_logos: true,
			editable: false
		});
	});
});

describe('Welcome wizard SSR rendering', () => {
	it('renders WelcomeStepper with clickable completed steps and aria-current="step"', () => {
		const { body } = render(WelcomeStepper, {
			props: { current: 2, maxVisited: 2, onselect: () => {} }
		});
		expect(body).toContain('aria-current="step"');
		expect(body).toContain('<button');
		expect(body).toContain('Setup');
		expect(body).toContain('First data');
		expect(body).toContain('Market prices');
	});

	it('pre-selects tracking mode accurately in both EN and IT on WelcomeStepSetup', () => {
		const enNetWorth = render(WelcomeStepSetup, {
			props: {
				session: sampleSession(),
				currencies: SAMPLE_CURRENCIES,
				people: SAMPLE_PEOPLE,
				categories: { ...SAMPLE_CATEGORIES, unmatched: 'Uncategorized' },
				onupdated: async () => {},
				oncontinue: () => {}
			}
		}).body;
		expect(enNetWorth).toContain('Net worth first');
		expect(enNetWorth).toContain('Track every expense');
		expect(enNetWorth).toContain('LUKAS MULLER');
		expect(enNetWorth).toContain('data-state="checked"');

		// Italian localized `unmatched` still pre-selects Net worth first.
		setLanguage('it');
		const itNetWorth = render(WelcomeStepSetup, {
			props: {
				session: sampleSession({ language: 'it' }),
				currencies: { ...SAMPLE_CURRENCIES, language: 'it' },
				people: SAMPLE_PEOPLE,
				categories: { ...SAMPLE_CATEGORIES, unmatched: 'Non classificato' },
				onupdated: async () => {},
				oncontinue: () => {}
			}
		}).body;
		expect(itNetWorth).toContain('Prima il patrimonio');
		expect(itNetWorth).toContain('Traccia ogni spesa');
		expect(itNetWorth).toContain('data-state="checked"');

		// Clearing `unmatched` to null pre-selects Track every expense.
		setLanguage('en');
		const strictMode = render(WelcomeStepSetup, {
			props: {
				session: sampleSession(),
				currencies: SAMPLE_CURRENCIES,
				people: SAMPLE_PEOPLE,
				categories: { ...SAMPLE_CATEGORIES, unmatched: null },
				onupdated: async () => {},
				oncontinue: () => {}
			}
		}).body;
		expect(strictMode).toContain('value="expenses"');
		expect(strictMode).toContain('aria-checked="true"');
	});

	it('renders WelcomeStepData with expanded SupportedSources, manual balance CTA, and read-only guard', () => {
		const writable = render(WelcomeStepData, {
			props: {
				session: sampleSession({ typing: ['Lukas', 'Anna'] }),
				sources: SAMPLE_SOURCES,
				ocrAvailable: true,
				staged: { ...SAMPLE_STAGED, owners: ['Lukas', 'Anna'] },
				selectedOwner: 'Lukas',
				defaultCurrency: 'CHF',
				committedCount: 1,
				manualAdded: false,
				onselectowner: () => {},
				onrefresh: async () => {},
				oncommitted: () => {},
				onmanualdone: async () => {},
				onpendingchange: () => {},
				onback: () => {},
				oncontinue: () => {}
			}
		}).body;
		expect(writable).toContain('Or record a manual balance');
		expect(writable).toContain('1 statement committed');
		expect(writable).toContain('Adding data for');
		expect(writable).toContain('Migros Bank account statement');
		expect(writable).toContain('<details open');

		const readOnly = render(WelcomeStepData, {
			props: {
				session: sampleSession({ read_only: true, typing: [] }),
				sources: SAMPLE_SOURCES,
				ocrAvailable: true,
				staged: null,
				selectedOwner: null,
				defaultCurrency: 'CHF',
				committedCount: 0,
				manualAdded: false,
				onselectowner: () => {},
				onrefresh: async () => {},
				oncommitted: () => {},
				onmanualdone: async () => {},
				onpendingchange: () => {},
				onback: () => {},
				oncontinue: () => {}
			}
		}).body;
		expect(readOnly).toContain('disabled on a read-only server');
		expect(readOnly).not.toContain('Or record a manual balance');
	});

	it('renders staged workspace as top-level sibling sections outside the top Panel and widens /welcome when staged', () => {
		const stagedRow = {
			id: 'row-1',
			date: '2026-08-12',
			account: 'Migros',
			counterparty: 'Coop',
			description: 'Coop Supermarkt',
			amount: '-42.50',
			currency: 'CHF',
			category: null,
			side: null,
			choosable: true,
			statement: 1,
			original: null
		};
		const withStaged = render(WelcomeStepData, {
			props: {
				session: sampleSession(),
				sources: SAMPLE_SOURCES,
				ocrAvailable: true,
				staged: {
					...SAMPLE_STAGED,
					files: [
						{
							id: 1,
							filename: 'migros-2026-08.csv',
							label: 'Migros Bank account statement',
							first: '2026-08-01',
							last: '2026-08-31',
							checked: true,
							transactions: 1,
							original: null,
							ready: false,
							reasons: [],
							requires: [],
							uncategorized: 1
						}
					],
					rows: [stagedRow],
					groups: [{ name: 'Coop', incoming: false, ids: ['row-1'] }],
					waiting: 1,
					choices: {
						accounts: ['Migros'],
						categories: [],
						leaves: [{ heading: 'Expenses', names: ['Groceries'] }]
					}
				},
				selectedOwner: 'Lukas',
				defaultCurrency: 'CHF',
				committedCount: 0,
				manualAdded: false,
				onselectowner: () => {},
				onrefresh: async () => {},
				oncommitted: () => {},
				onmanualdone: async () => {},
				onpendingchange: () => {},
				onback: () => {},
				oncontinue: () => {}
			}
		}).body;

		// Top <section> ("Bring in your first data") closes BEFORE the staged workspace begins (no box-in-box Panels).
		const firstSectionClose = withStaged.indexOf('</section>');
		const waitingIndex = withStaged.indexOf('Waiting for a category');
		const stagedFilesIndex = withStaged.indexOf('migros-2026-08.csv');
		expect(firstSectionClose).toBeGreaterThan(-1);
		expect(waitingIndex).toBeGreaterThan(firstSectionClose);
		expect(stagedFilesIndex).toBeGreaterThan(firstSectionClose);
		expect(withStaged).toContain('<h2 class="inline text-title font-medium text-ink">');
		expect(withStaged).toContain('lg:grid-cols-[minmax(0,1fr)_24rem]');

		const welcomePageSource = readFileSync(
			new URL('../../routes/welcome/+page.svelte', import.meta.url),
			'utf8'
		);
		expect(welcomePageSource).toContain("wideStep ? 'max-w-7xl' : 'max-w-4xl'");
	});

	it('renders WelcomeStepPrices with default-on auto-update opt-out controls, interval toggle, readiness summaries, error/editable states, and IT parity', () => {
		const writable = render(WelcomeStepPrices, {
			props: {
				session: sampleSession({ prices: true }),
				currencies: SAMPLE_CURRENCIES,
				people: SAMPLE_PEOPLE,
				categories: SAMPLE_CATEGORIES,
				committedCount: 0,
				manualAdded: true,
				finishing: false,
				finishError: null,
				onback: () => {},
				onpricesfetched: async () => {},
				onfinish: () => {}
			}
		}).body;
		expect(writable).toContain('Automatic updates');
		expect(writable).toContain('Auto-update daily prices &amp; FX');
		expect(writable).toContain('Check interval');
		expect(writable).toContain('Every 6h');
		expect(writable).toContain('Every 12h');
		expect(writable).toContain('Daily');
		expect(writable).toContain('Auto-fetch instrument logos on import');
		expect(writable).toContain('Settings → System');
		expect(writable).toContain('Fetch market prices &amp; FX rates');
		expect(writable).toContain('Go to Overview');
		expect(writable).toContain('Skip for now');
		expect(writable).toContain('Manual balance recorded');
		expect(writable).toContain('Automatic updates on — will catch up on Overview');
		expect(writable).not.toContain('scrooge.yaml');

		// Opted out: hides interval row and reflects manual-only readiness.
		const optedOut = render(WelcomeStepPrices, {
			props: {
				session: sampleSession({ prices: true }),
				currencies: SAMPLE_CURRENCIES,
				people: SAMPLE_PEOPLE,
				categories: SAMPLE_CATEGORIES,
				committedCount: 0,
				manualAdded: false,
				marketData: {
					auto_refresh: false,
					refresh_interval: '6h',
					auto_logos: false,
					editable: true
				},
				savingMarketData: true,
				marketDataError: 'Couldn’t save config.',
				finishing: false,
				finishError: null,
				onback: () => {},
				onpricesfetched: async () => {},
				onfinish: () => {}
			}
		}).body;
		expect(optedOut).not.toContain('Check interval');
		expect(optedOut).toContain('Manual updates only — fetch anytime from Overview or Settings');
		expect(optedOut).toContain('aria-busy="true"');
		expect(optedOut).not.toContain('data-disabled=""');
		expect(optedOut).toContain('role="alert"');
		expect(optedOut).toContain('Couldn’t save config.');

		// Fetched now + no-config non-editable state: disables toggles and shows missing-config hint.
		const fetchedNoConfig = render(WelcomeStepPrices, {
			props: {
				session: sampleSession({
					prices: true,
					ui: { ...sampleSession().ui, editable: false }
				}),
				currencies: SAMPLE_CURRENCIES,
				people: SAMPLE_PEOPLE,
				categories: SAMPLE_CATEGORIES,
				committedCount: 1,
				manualAdded: false,
				pricesFetchedNow: true,
				finishing: false,
				finishError: null,
				onback: () => {},
				onpricesfetched: async () => {},
				onfinish: () => {}
			}
		}).body;
		expect(fetchedNoConfig).toContain('Updated just now');
		expect(fetchedNoConfig).not.toContain('Skip for now');
		expect(fetchedNoConfig).toContain('No config file is attached');

		// Read-only state disables toggles, hides manual Fetch icon, and avoids duplicate hints.
		const readOnly = render(WelcomeStepPrices, {
			props: {
				session: sampleSession({ read_only: true, prices: false }),
				currencies: SAMPLE_CURRENCIES,
				people: SAMPLE_PEOPLE,
				categories: SAMPLE_CATEGORIES,
				committedCount: 0,
				manualAdded: false,
				finishing: false,
				finishError: null,
				onback: () => {},
				onpricesfetched: async () => {},
				onfinish: () => {}
			}
		}).body;
		expect(readOnly).toContain('disabled on a read-only server');
		expect(readOnly).not.toContain('No config file is attached');
		expect(readOnly).not.toContain('lucide-refresh-cw');

		// Italian localization renders cleanly with interval selector and auto-update summary.
		setLanguage('it');
		const italian = render(WelcomeStepPrices, {
			props: {
				session: sampleSession({ language: 'it', prices: true }),
				currencies: { ...SAMPLE_CURRENCIES, language: 'it' },
				people: SAMPLE_PEOPLE,
				categories: SAMPLE_CATEGORIES,
				committedCount: 0,
				manualAdded: false,
				finishing: false,
				finishError: null,
				onback: () => {},
				onpricesfetched: async () => {},
				onfinish: () => {}
			}
		}).body;
		expect(italian).toContain('Aggiornamenti automatici');
		expect(italian).toContain('Aggiorna prezzi e cambi in automatico');
		expect(italian).toContain('Ogni 6 ore');
		expect(italian).toContain('Scarica loghi titoli all’importazione');
		expect(italian).toContain(
			'Aggiornamenti automatici attivi — si aggiorneranno quando aggiungi dati'
		);
	});

	it('wires Step 2 deferBackground, Step 3 completion catch-up/opt-out, and /welcome layout nudge suppression', () => {
		const stepDataSource = readFileSync(
			new URL('./WelcomeStepData.svelte', import.meta.url),
			'utf8'
		);
		const workspaceSource = readFileSync(
			new URL('../import/StagedImportWorkspace.svelte', import.meta.url),
			'utf8'
		);
		expect(workspaceSource).toContain('deferBackground ? { deferBackground: true } : undefined');
		expect(stepDataSource.match(/deferBackground=\{true\}/g)?.length).toBe(2);

		const welcomePageSource = readFileSync(
			new URL('../../routes/welcome/+page.svelte', import.meta.url),
			'utf8'
		);
		expect(welcomePageSource).toContain('while (marketDataFlushPromise)');
		expect(welcomePageSource).toContain('triggerOnboardingCheck');
		expect(welcomePageSource).toContain('markSessionNudged');
		expect(welcomePageSource).toContain('pricesFetchedNow = false');

		const rootLayoutSource = readFileSync(
			new URL('../../routes/+layout.svelte', import.meta.url),
			'utf8'
		);
		expect(rootLayoutSource).toContain("isCurrentNavPath(page.url.pathname, resolve('/welcome'))");
		expect(rootLayoutSource).toContain(
			'priceSync.syncFromSession(data.session, { suppressNudge: onWelcome })'
		);
	});

	it('shows Setup guide link in Settings layout only when writable', () => {
		const writable = render(SettingsLayout, {
			props: {
				data: { session: sampleSession({ read_only: false }) },
				children: () => {}
			} as never
		}).body;
		expect(writable).toContain('href="/app/welcome"');
		expect(writable).toContain('Setup guide');

		const readOnly = render(SettingsLayout, {
			props: {
				data: { session: sampleSession({ read_only: true }) },
				children: () => {}
			} as never
		}).body;
		expect(readOnly).not.toContain('href="/app/welcome"');
		expect(readOnly).not.toContain('Setup guide');
	});
});
