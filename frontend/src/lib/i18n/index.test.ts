import { describe, expect, it as test } from 'vitest';
import { en } from './en.js';
import { it } from './it.js';
import { getLanguage, setLanguage, t } from './index.svelte.js';

describe('i18n', () => {
	test('switches between English and Italian and formats placeholders', () => {
		setLanguage('en');
		expect(getLanguage()).toBe('en');
		expect(t('nav.overview')).toBe('Home');
		expect(t('overview.pageTitle')).toBe('Home · scrooge');
		expect(t('nav.cashflow')).toBe('Cash flow');
		expect(t('cashflow.overviewHeading')).toBe('Cash flow overview');
		expect(t('cashflow.ofSalary')).toBe('of salary');
		expect(
			t('cashflow.rangeWithDates', { period: 'Year to date', dates: '1 Jan – 31 Dec 2026' })
		).toBe('Year to date · 1 Jan – 31 Dec 2026');
		expect(t('nav.statementsUpTo', { date: '30 Sep 2026' })).toBe('Statements up to 30 Sep 2026');
		expect(t('nav.statementsCompleteTitle')).toContain('market valuations');
		expect(t('overview.statementsUpTo', { date: '30 Sep 2026' })).toBe(
			' · statements up to 30 Sep 2026'
		);
		expect(t('overview.shareOfNetWorth', { percent: '12.3%' })).toBe('12.3% of net worth');
		expect(t('overview.asOfInfoAria')).toContain('valuation');
		expect(t('monthSection.seeCashFlow')).toBe('Cash flow');
		expect(t('monthSection.twelveMonthRateTitle')).toContain('12-month');

		setLanguage('it');
		expect(getLanguage()).toBe('it');
		expect(t('nav.overview')).toBe('Home');
		expect(t('overview.pageTitle')).toBe('Home · scrooge');
		expect(t('nav.cashflow')).toBe('Flussi di cassa');
		expect(t('cashflow.overviewHeading')).toBe('Panoramica flussi di cassa');
		expect(t('cashflow.ofSalary')).toBe('dello stipendio');
		expect(
			t('cashflow.rangeWithDates', { period: 'Da inizio anno', dates: '1 Gen – 31 Dic 2026' })
		).toBe('Da inizio anno · 1 Gen – 31 Dic 2026');
		expect(t('nav.statementsUpTo', { date: '30 Set 2026' })).toBe('Estratti fino al 30 Set 2026');
		expect(t('nav.statementsCompleteTitle')).toContain('valutazioni di mercato');
		expect(t('overview.statementsUpTo', { date: '30 Set 2026' })).toBe(
			' · estratti fino al 30 Set 2026'
		);
		expect(t('overview.shareOfNetWorth', { percent: '12.3%' })).toBe('12.3% del patrimonio netto');
		expect(t('overview.asOfInfoAria')).toContain('valutazione');
		expect(t('monthSection.seeCashFlow')).toBe('Flussi di cassa');
		expect(t('monthSection.twelveMonthRateTitle')).toContain('12 mesi');

		setLanguage('en');
	});

	test('uses Payouts in English and Proventi in Italian for investments payouts', () => {
		expect('costs.note' in en).toBe(false);
		expect('costs.note' in it).toBe(false);
		expect('costs.noteWithInterest' in en).toBe(false);
		expect('costs.noteWithInterest' in it).toBe(false);

		setLanguage('en');
		expect(t('overview.incomeLink')).toBe('Payouts');
		expect(t('investments.viewIncome')).toBe('Payouts');
		expect(t('investments.pageTitlePayouts')).toBe('Payouts · scrooge');
		expect(t('investments.householdPayoutsTitle')).toBe('Household payouts');
		expect(t('investments.unnamedPayments')).toBe('unattributed payments');
		expect(t('investments.holdingsPaidSubtitle')).toBe(
			'Grouped by security; unattributed payments appear under their account.'
		);

		setLanguage('it');
		expect(t('overview.incomeLink')).toBe('Proventi');
		expect(t('investments.viewIncome')).toBe('Proventi');
		expect(t('investments.pageTitlePayouts')).toBe('Proventi · scrooge');
		expect(t('investments.householdPayoutsTitle')).toBe('Proventi familiari');
		expect(t('investments.unnamedPayments')).toBe('pagamenti non associati');
		expect(t('investments.holdingsPaidSubtitle')).toBe(
			'Raggruppati per titolo; i pagamenti non associati compaiono sotto il rispettivo conto.'
		);

		setLanguage('en');
	});

	test('uses clear manual balance copy in English and Italian', () => {
		setLanguage('en');
		expect(t('typed.button')).toBe('Record balance');
		expect(t('typed.title')).toBe('Record balance or position');
		expect(t('accounts.typedHeading')).toBe('Manual balances');
		expect(t('typed.note')).toContain('accounts without statements');

		setLanguage('it');
		expect(t('typed.button')).toBe('Registra saldo');
		expect(t('typed.title')).toBe('Registra saldo o posizione');
		expect(t('accounts.typedHeading')).toBe('Saldi manuali');
		expect(t('typed.note')).toContain('conti senza estratti');

		setLanguage('en');
	});

	test('clarifies cash flow per-month, usual-month, year-before, and top payees copy in English and Italian', () => {
		setLanguage('en');
		expect(t('cashflow.colPerMonth')).toBe('Per month');
		expect(t('common.vsUsual')).toBe('vs usual');
		expect(t('common.yoy')).toBe('YoY');
		expect(t('common.yoyPct', { pct: '+12%' })).toBe('+12% YoY');
		expect(t('common.yoyPoints', { points: '+2.5' })).toBe('+2.5 pts YoY');
		expect(t('cashflow.usualSuffix', { pct: '+12%' })).toBe('+12% usual');
		expect(t('cashflow.colPerMonthTitle')).toContain('selected period');
		expect(t('common.vsUsualTitle')).toBe(
			'Compared with the usual month (median of the 12 preceding months)'
		);
		expect(t('common.yoyTitle')).toBe('Compared with the same dates a year earlier');
		expect(t('cashflow.tabTopPayees')).toBe('Top payees');
		expect(t('cashflow.colPayee')).toBe('Payee');
		expect(t('cashflow.viewMerchantTransactions')).toBe('See transactions for this merchant');
		expect(t('transactions.backToCategory', { category: 'Salary' })).toBe('Back to Salary');

		setLanguage('it');
		expect(t('cashflow.colPerMonth')).toBe('Al mese');
		expect(t('common.vsUsual')).toBe('vs abituale');
		expect(t('common.yoy')).toBe('a/a');
		expect(t('common.yoyPct', { pct: '+12%' })).toBe('+12% a/a');
		expect(t('common.yoyPoints', { points: '+2.5' })).toBe('+2.5 pt a/a');
		expect(t('cashflow.usualSuffix', { pct: '+12%' })).toBe('+12% abituale');
		expect(t('cashflow.colPerMonthTitle')).toContain('periodo selezionato');
		expect(t('common.vsUsualTitle')).toBe(
			'Rispetto al mese abituale (mediana dei 12 mesi precedenti)'
		);
		expect(t('common.yoyTitle')).toBe('Rispetto alle stesse date un anno prima');
		expect(t('cashflow.tabTopPayees')).toBe('Beneficiari');
		expect(t('cashflow.colPayee')).toBe('Beneficiario');
		expect(t('cashflow.viewMerchantTransactions')).toBe('Vedi movimenti di questo esercente');
		expect(t('transactions.backToCategory', { category: 'Stipendio' })).toBe('Torna a Stipendio');

		setLanguage('en');
	});

	test('clarifies cash salary vs RSU copy in English and Italian', () => {
		setLanguage('en');
		expect(t('cashflow.salaryTitle')).toContain('Cash salary');
		expect(t('cashflow.salaryTitle')).toContain('RSU');
		expect(t('cashflow.salaryTitle')).not.toContain('RSU / Stock vesting');
		expect(t('cashflow.colPctSalaryTitle')).toContain('cash salary');
		expect(t('cashflow.colPctSalaryTitle')).toContain('RSU');
		expect(t('cashflow.colPctSalaryTitle')).not.toContain('RSU / Stock vesting');
		expect(t('cashflow.tableNote')).toContain('cash salary');
		expect(t('cashflow.tableNote')).toContain('RSU');
		expect(t('cashflow.tableNote')).toContain('Work');
		expect(t('cashflow.tableNote')).not.toContain('RSU / Stock vesting');
		expect(t('cashflow.tableNote')).not.toContain('below');
		expect(t('settings.cashflowSalaryHint')).toContain('cash salary');
		expect(t('settings.cashflowSalaryHint')).toContain('RSU');
		expect(t('settings.cashflowSalaryHint')).not.toContain('RSU / Stock vesting');

		setLanguage('it');
		expect(t('cashflow.salaryTitle')).toContain('Stipendio in contanti');
		expect(t('cashflow.salaryTitle')).toContain('RSU');
		expect(t('cashflow.salaryTitle')).not.toContain('Vesting RSU / azioni');
		expect(t('cashflow.colPctSalaryTitle')).toContain('stipendio in contanti');
		expect(t('cashflow.colPctSalaryTitle')).toContain('RSU');
		expect(t('cashflow.colPctSalaryTitle')).not.toContain('Vesting RSU / azioni');
		expect(t('cashflow.tableNote')).toContain('stipendio in contanti');
		expect(t('cashflow.tableNote')).toContain('RSU');
		expect(t('cashflow.tableNote')).toContain('Lavoro');
		expect(t('cashflow.tableNote')).not.toContain('Vesting RSU / azioni');
		expect(t('cashflow.tableNote')).not.toContain('qui sotto');
		expect(t('settings.cashflowSalaryHint')).toContain('stipendio in contanti');
		expect(t('settings.cashflowSalaryHint')).toContain('RSU');
		expect(t('settings.cashflowSalaryHint')).not.toContain('Vesting RSU / azioni');

		setLanguage('en');
	});

	test('uses simplified recurring copy and removes recurringNote in English and Italian', () => {
		expect('cashflow.recurringNote' in en).toBe(false);
		expect('cashflow.recurringNote' in it).toBe(false);

		setLanguage('en');
		expect(t('cashflow.recurringPerMonth')).toBe('/ month');
		expect(t('cashflow.notRecurring')).toBe('Not recurring');
		expect(t('cashflow.recurringActionsAria', { name: 'Streamio' })).toBe('Actions for Streamio');

		setLanguage('it');
		expect(t('cashflow.recurringPerMonth')).toBe('/ mese');
		expect(t('cashflow.notRecurring')).toBe('Non ricorrente');
		expect(t('cashflow.recurringActionsAria', { name: 'Streamio' })).toBe('Azioni per Streamio');

		setLanguage('en');
	});

	test('provides clean Securities sublabels, TWR info aria, and Last trade price copy in EN and IT', () => {
		setLanguage('en');
		expect(t('investments.holdingsSummaryOneAccount', { holdings: 7 })).toBe(
			'7 holdings in 1 account'
		);
		expect(t('investments.holdingsSummaryManyAccounts', { holdings: 7, accounts: 2 })).toBe(
			'7 holdings in 2 accounts'
		);
		expect(
			t('investments.holdingsSummaryManyAccounts', { holdings: 7, accounts: 2 })
		).not.toContain('as of');
		expect(t('investments.gainCoverage', { known: 6, total: 7 })).toBe(
			'Gain covers 6 of 7 holdings'
		);
		expect(t('investments.gainCoveragePositions', { known: 7, total: 8 })).toBe(
			'Gain covers 7 of 8 positions'
		);
		expect(t('investments.gainCoverageTitle')).toContain('excluded from gain and return');
		expect(t('investments.twrInfoAria')).toContain('time-weighted return');
		expect(t('holdings.lastTradePriceBadge')).toBe('Last trade price');
		expect(t('holdings.lastTradePriceTitle')).toContain('last trade');

		setLanguage('it');
		expect(t('investments.holdingsSummaryOneAccount', { holdings: 7 })).toBe(
			'7 posizioni in 1 conto'
		);
		expect(t('investments.holdingsSummaryManyAccounts', { holdings: 7, accounts: 2 })).toBe(
			'7 posizioni in 2 conti'
		);
		expect(t('investments.gainCoverage', { known: 6, total: 7 })).toBe(
			'Guadagno su 6 di 7 posizioni'
		);
		expect(t('investments.gainCoveragePositions', { known: 7, total: 8 })).toBe(
			'Guadagno su 7 di 8 posizioni nei conti'
		);
		expect(t('investments.gainCoverageTitle')).toContain('escluse da guadagno e rendimento');
		expect(t('investments.twrInfoAria')).toContain('rendimento ponderato per il tempo');
		expect(t('holdings.lastTradePriceBadge')).toBe('Ultimo prezzo scambiato');
		expect(t('holdings.lastTradePriceTitle')).toContain('ultimo prezzo di scambio');

		setLanguage('en');
	});

	test('localizes attribution Interest, Fees, and Cash & FX slice labels in EN and IT', () => {
		setLanguage('en');
		expect(t('investments.perfInterest')).toBe('Interest');
		expect(t('investments.perfFees')).toBe('Fees');
		expect(t('investments.perfCash')).toBe('Cash & FX');

		setLanguage('it');
		expect(t('investments.perfInterest')).toBe('Interessi');
		expect(t('investments.perfFees')).toBe('Commissioni');
		expect(t('investments.perfCash')).toBe('Liquidità e cambi');

		setLanguage('en');
	});

	test('localizes Margin debt and Costs interest copy in EN and IT', () => {
		setLanguage('en');
		expect(t('debt.title')).toBe('Margin debt');
		expect(t('debt.trailing12mBadge')).toBe('12m avg');
		expect(t('costs.colInterest')).toBe('Interest');
		expect(t('costs.interestChargedLower')).toBe('interest charged');

		setLanguage('it');
		expect(t('debt.title')).toBe('Debito a margine');
		expect(t('debt.trailing12mBadge')).toBe('media 12m');
		expect(t('costs.colInterest')).toBe('Interessi');
		expect(t('costs.interestChargedLower')).toBe('interessi passivi');
		expect(t('investments.noSecuritiesBody')).toContain('buoni e opzioni');
		expect(t('notices.missingCostOne')).toContain('costo di carico');
		expect(t('notices.missingCostMany', { count: 2 })).toContain('costo di carico');
		expect(t('holdings.manualCostTitle')).toContain('Costo di carico');

		setLanguage('en');
	});

	test('localizes Appearance presets, Bonds, compact currency labels, and Italian cash flow wording', () => {
		setLanguage('en');
		expect(t('asset.Bonds')).toBe('Bonds');
		expect(t('settings.currencyDisplaySymbol')).toBe('Symbols');
		expect(t('settings.currencyDisplayCode')).toBe('ISO codes');
		expect(t('settings.paletteNote')).not.toContain('scrooge.yaml');
		expect(t('settings.assetColorOptionAria', { color: 'Sky', asset: 'Cash' })).toBe(
			'Assign Sky to Cash'
		);
		expect(t('settings.assetColorSharedWith', { assets: 'Bills' })).toBe('Shared with Bills');

		setLanguage('it');
		expect(t('asset.Bonds')).toBe('Obbligazioni');
		expect(t('settings.currencyDisplaySymbol')).toBe('Simboli');
		expect(t('settings.currencyDisplayCode')).toBe('Codici ISO');
		expect(t('settings.paletteClassic')).toBe('Classica');
		expect(t('settings.paletteBotanical')).toBe('Registro svizzero');
		expect(t('settings.paletteNordic')).toBe('Oceano nordico');
		expect(t('settings.paletteMineral')).toBe('Minerale caldo');
		expect(t('settings.paletteColorblind')).toBe('Alto contrasto');
		expect(t('settings.paletteQuiet')).toBe('Focus discreto');
		expect(t('settings.paletteTitle')).toBe('Colori delle attività');
		expect(t('settings.paletteNote')).not.toContain('scrooge.yaml');
		expect(t('settings.paletteNote')).not.toMatch(/\basset\b/i);
		expect(t('settings.assetColorsLabel')).toBe('Colori per tipo di attività');
		expect(t('settings.assetColorsHint')).not.toMatch(/\basset\b/i);
		expect(t('settings.assetColorOptionAria', { color: 'Cielo', asset: 'Liquidità' })).toBe(
			'Assegna Cielo a Liquidità'
		);
		expect(t('settings.assetColorSharedWith', { assets: 'Buoni del Tesoro' })).toBe(
			'Condiviso con Buoni del Tesoro'
		);
		expect(t('settings.cashflowSalaryLabel')).toContain('Flussi di cassa');
		expect(t('settings.cashflowSalaryLabel')).not.toContain('Flusso di cassa');
		expect(t('settings.cashflowSalaryHint')).toContain('Flussi di cassa');
		expect(t('settings.cashflowSalaryHint')).not.toContain('Flusso di cassa');

		setLanguage('en');
	});

	test('provides closed-account metadata and all-closed lead copy in EN and IT', () => {
		setLanguage('en');
		expect(t('accounts.closedOn', { date: '31 Dec 2025' })).toBe('Closed on 31 Dec 2025.');
		expect(t('accounts.closedOnMeta', { date: '31 Dec 2025' })).toBe('Closed on 31 Dec 2025');
		expect(t('accounts.allClosedOne')).toBe('1 closed account, none open.');
		expect(t('accounts.allClosedMany', { count: 2 })).toBe('2 closed accounts, none open.');

		setLanguage('it');
		expect(t('accounts.closedOn', { date: '31 Dic 2025' })).toBe('Chiuso il 31 Dic 2025.');
		expect(t('accounts.closedOnMeta', { date: '31 Dic 2025' })).toBe('Chiuso il 31 Dic 2025');
		expect(t('accounts.allClosedOne')).toBe('1 conto chiuso, nessuno aperto.');
		expect(t('accounts.allClosedMany', { count: 2 })).toBe('2 conti chiusi, nessuno aperto.');

		setLanguage('en');
	});

	test('provides quiet helper copy, scoped manual-balance notes, and Ritirare uncommit wording in EN and IT', () => {
		setLanguage('en');
		expect(t('accounts.quietHelp')).toContain('200 days');
		expect(t('accounts.quietHelp')).toContain('“Up to”');
		expect(t('accounts.typedNoteBoth')).not.toContain('Schwab');
		expect(t('accounts.typedNoteBalance')).toContain('certificates');

		setLanguage('it');
		expect(t('accounts.quietHelp')).toContain('200 giorni');
		expect(t('accounts.quietHelp')).toContain('“Fino al”');
		expect(t('accounts.typedNoteBoth')).not.toContain('Schwab');
		expect(t('accounts.typedNoteBalance')).toContain('certificato');
		expect(t('accounts.confirmUncommit', { filename: 'Migros.csv' })).toMatch(
			/^Ritirare Migros\.csv\?/
		);
		expect(t('accounts.confirmUncommit', { filename: 'Migros.csv' })).not.toContain('Ripristinare');

		setLanguage('en');
	});

	test('fixes Transactions and Import grammar, median wording, CSV label, apostrophes, and spelling', () => {
		setLanguage('en');
		expect(t('transactions.addUpToOne')).toBe('adds up to');
		expect(t('transactions.addUpTo')).toBe('add up to');
		expect(t('transactions.downloadCsv')).toBe(t('ui.downloadCsv'));
		expect(t('transactions.downloadCsv')).toBe('Download CSV');
		expect(t('import.everyStagedRowNote')).toContain('counterparty’s');
		expect(t('import.everyStagedRowNote')).not.toContain("counterparty's");
		expect(t('import.dropHint')).toContain('recognized');
		expect(t('import.dropHint')).not.toContain('recognised');
		expect(t('import.defaultCategoryHint')).toBe('Default');

		setLanguage('it');
		expect(t('import.defaultCategoryHint')).toBe('Predefinita');
		expect(t('transactions.addUpToOne')).toBe('per un totale di');
		expect(t('transactions.downloadCsv')).toBe(t('ui.downloadCsv'));
		expect(t('transactions.contextAgainstUsualAria')).toBe(', rispetto al mese abituale');
		expect(t('transactions.contextUsualUnknown')).toBe('Mese abituale non ancora disponibile');
		expect(t('transactions.contextUsualNet', { flow: 'accantonato' })).toBe(
			'Mese abituale: accantonato'
		);
		expect(t('transactions.contextUsual')).toBe('Mese abituale');

		setLanguage('en');
	});

	test('cleans up unused Settings keys, terminology, ellipses, and WCAG Label-in-Name copy', () => {
		const removedKeys = [
			'settings.themeHint',
			'settings.preferencesHint',
			'settings.peopleAddSummary',
			'settings.peopleSavedHint',
			'settings.frozenSavedHint',
			'settings.frozenReadOnlyHint',
			'settings.labelsSavedHint',
			'settings.labelsReadOnlyHint',
			'settings.benchmarksSavedHint',
			'settings.instrumentsAddSummary',
			'settings.instrumentsSavedHint',
			'settings.currencyOffered',
			'settings.currencyAddPlaceholder',
			'settings.currencySavedHint',
			'settings.unmatchedSavedHint',
			'settings.addCategorySummary',
			'settings.rulesNoteOwner',
			'settings.moveRuleToAria',
			'settings.scopeBrowser',
			'settings.scopeConfig',
			'settings.languageRowHint',
			'settings.languageHint'
		] as const;
		for (const key of removedKeys) {
			expect(key in en, key).toBe(false);
			expect(key in it, key).toBe(false);
		}

		const settingsEnValues = Object.entries(en)
			.filter(([key]) => key.startsWith('settings.'))
			.map(([, val]) => val);
		const settingsItValues = Object.entries(it)
			.filter(([key]) => key.startsWith('settings.'))
			.map(([, val]) => val);

		for (const text of [...settingsEnValues, ...settingsItValues]) {
			expect(text).not.toContain('(--review)');
		}
		for (const text of settingsEnValues) {
			expect(text).not.toContain('Typed balances');
		}
		for (const text of settingsItValues) {
			expect(text).not.toContain('Pilastro 2');
			expect(text).not.toContain('Saldi inseriti');
			expect(text).not.toContain('Fai clic');
			expect(text).not.toContain('delistato');
			expect(text).not.toContain('(opzionale)');
		}

		setLanguage('en');
		expect(t('settings.peopleTypedAccount')).toBe('Manual balances');
		expect(t('settings.consolidateRulesButton')).toBe('Move all into main rules');
		expect(t('settings.consolidatingRules')).toBe('Moving…');
		expect(t('settings.newGroupOption')).toBe('New group…');
		expect(t('settings.chooseRulePlace')).toBe('Choose where…');
		expect(t('settings.logosAddAria', { symbol: 'VWRL' })).toContain(t('holdings.logoAdd'));
		expect(t('settings.logosReplaceAria', { symbol: 'VWRL' })).toContain(t('holdings.logoReplace'));
		expect(t('settings.logosFetchAria', { symbol: 'VWRL' })).toContain(t('holdings.logoFetch'));
		expect(t('settings.instrumentsConfigureAria', { symbol: 'VWRL' })).toContain(
			t('settings.instrumentsKnownConfigure')
		);
		expect(t('settings.peopleTryPatternAria', { pattern: 'ANNA' })).toContain(t('settings.try'));

		setLanguage('it');
		expect(t('settings.peopleTypedAccount')).toBe('Saldi manuali');
		expect(t('settings.consolidateRulesButton')).toBe('Sposta tutte nelle regole principali');
		expect(t('settings.consolidatingRules')).toBe('Spostamento…');
		expect(t('settings.frozenNote')).toContain('2º pilastro');
		expect(t('settings.frozenQuickPickHint')).toContain('Clicca');
		expect(t('settings.peopleSampleLabel')).toContain('(facoltativo)');
		expect(t('settings.instrumentsUnpricedLabel')).toContain('non più quotato');
		expect(t('settings.newGroupOption')).toBe('Nuovo gruppo…');
		expect(t('settings.chooseRulePlace')).toBe('Scegli dove…');
		expect(t('settings.logosAddAria', { symbol: 'VWRL' })).toContain(t('holdings.logoAdd'));
		expect(t('settings.logosReplaceAria', { symbol: 'VWRL' })).toContain(t('holdings.logoReplace'));
		expect(t('settings.logosFetchAria', { symbol: 'VWRL' })).toContain(t('holdings.logoFetch'));
		expect(t('settings.instrumentsConfigureAria', { symbol: 'VWRL' })).toContain(
			t('settings.instrumentsKnownConfigure')
		);
		expect(t('settings.peopleTryPatternAria', { pattern: 'ANNA' })).toContain(t('settings.try'));

		setLanguage('en');
	});

	test('localizes Transactions direction filter and summary In / Out / Net copy in EN and IT', () => {
		setLanguage('en');
		expect(t('transactions.chipDirection')).toBe('Money');
		expect(t('transactions.directionIn')).toBe('Money in');
		expect(t('transactions.directionOut')).toBe('Money out');
		expect(t('transactions.summaryIn')).toBe('In');
		expect(t('transactions.summaryOut')).toBe('Out');
		expect(t('transactions.summaryTransfers')).toBe('Transfers');
		expect(t('transactions.summaryNet')).toBe('Net');
		expect(t('transactions.excludeTransfers')).toBe('Exclude transfers');
		expect(t('transactions.colCurrency')).toBe('Currency');
		expect(t('transactions.latestTitle')).toBe('Latest transactions');
		expect(t('transactions.latestEmpty')).toBe('No transactions yet.');
		expect(t('transactions.latestAll')).toBe('See all transactions');
		expect(t('transactions.latestAllCount', { count: 14 })).toBe('See all 14 transactions');

		setLanguage('it');
		expect(t('transactions.chipDirection')).toBe('Direzione');
		expect(t('transactions.directionIn')).toBe('In entrata');
		expect(t('transactions.directionOut')).toBe('In uscita');
		expect(t('transactions.summaryIn')).toBe('Entrate');
		expect(t('transactions.summaryOut')).toBe('Uscite');
		expect(t('transactions.summaryTransfers')).toBe('Trasferimenti');
		expect(t('transactions.summaryNet')).toBe('Netto');
		expect(t('transactions.excludeTransfers')).toBe('Escludi trasferimenti');
		expect(t('transactions.colCurrency')).toBe('Valuta');
		expect(t('transactions.latestTitle')).toBe('Ultimi movimenti');
		expect(t('transactions.latestEmpty')).toBe('Nessun movimento.');
		expect(t('transactions.latestAll')).toBe('Vedi tutti i movimenti');
		expect(t('transactions.latestAllCount', { count: 14 })).toBe('Vedi tutti i 14 movimenti');

		setLanguage('en');
	});

	test('localizes Transactions bulk selection and category edit copy in EN and IT', () => {
		setLanguage('en');
		expect(t('transactions.select')).toBe('Select');
		expect(t('transactions.doneSelecting')).toBe('Done');
		expect(t('transactions.selectedOne')).toBe('1 selected');
		expect(t('transactions.selectedMany', { count: 5 })).toBe('5 selected');
		expect(t('transactions.selectAllLoaded')).toBe('Select all loaded');
		expect(t('transactions.clearSelection')).toBe('Clear');
		expect(t('transactions.bulkDialogMany', { count: 5 })).toBe('5 transactions selected');
		expect(t('transactions.bulkScopeOwnersAccounts', { owners: 2, accounts: 3 })).toBe(
			'Across 2 people and 3 accounts.'
		);
		expect(t('transactions.bulkUpdatedOne')).toBe('Updated 1 transaction.');
		expect(t('transactions.bulkUpdatedMany', { count: 5 })).toBe('Updated 5 transactions.');

		setLanguage('it');
		expect(t('transactions.select')).toBe('Seleziona');
		expect(t('transactions.doneSelecting')).toBe('Fine');
		expect(t('transactions.selectedOne')).toBe('1 selezionato');
		expect(t('transactions.selectedMany', { count: 5 })).toBe('5 selezionati');
		expect(t('transactions.selectAllLoaded')).toBe('Seleziona tutti i caricati');
		expect(t('transactions.clearSelection')).toBe('Deseleziona');
		expect(t('transactions.bulkDialogMany', { count: 5 })).toBe('5 movimenti selezionati');
		expect(t('transactions.bulkScopeOwnersAccounts', { owners: 2, accounts: 3 })).toBe(
			'Su 2 persone e 3 conti.'
		);
		expect(t('transactions.bulkUpdatedOne')).toBe('Aggiornato 1 movimento.');
		expect(t('transactions.bulkUpdatedMany', { count: 5 })).toBe('Aggiornati 5 movimenti.');

		setLanguage('en');
	});

	test('localizes rule re-application checkbox, status, and remove confirmation copy in EN and IT', () => {
		setLanguage('en');
		expect(t('settings.applyRuleToExisting')).toBe('Update existing matching transactions');
		expect(t('settings.ruleUpdatedOne')).toBe('Updated 1 transaction.');
		expect(t('settings.ruleUpdatedMany', { count: 4 })).toBe('Updated 4 transactions.');
		expect(t('settings.confirmRemoveRule', { match: 'KONSUM', category: 'Groceries' })).toContain(
			'another matching rule'
		);

		setLanguage('it');
		expect(t('settings.applyRuleToExisting')).toBe('Aggiorna i movimenti esistenti corrispondenti');
		expect(t('settings.ruleUpdatedOne')).toBe('Aggiornato 1 movimento.');
		expect(t('settings.ruleUpdatedMany', { count: 4 })).toBe('Aggiornati 4 movimenti.');
		expect(t('settings.confirmRemoveRule', { match: 'KONSUM', category: 'Spesa' })).toContain(
			'altra regola'
		);

		setLanguage('en');
	});

	test('localizes Transactions CategoryDialog matched rule, direction, and matching copy in EN and IT', () => {
		setLanguage('en');
		expect(t('transactions.matchedRuleLabel')).toBe('Matched rule');
		expect(t('transactions.ruleActionNone')).toBe('Don’t change rules');
		expect(t('transactions.ruleActionUpdate')).toBe('Update existing rule');
		expect(t('transactions.ruleActionAddAbove')).toBe('Add a new rule above it');
		expect(t('transactions.saveAsRule')).toBe('Save as a rule for future imports');
		expect(t('transactions.directionLabel')).toBe('Direction');
		expect(t('transactions.alsoUpdateOne')).toBe('Also update 1 other matching transaction');
		expect(t('transactions.alsoUpdateMany', { count: 4 })).toBe(
			'Also update 4 other matching transactions'
		);
		expect(t('transactions.ruleUpdatedNoticeMany', { count: 3 })).toBe(
			'Rule updated and 3 transactions changed.'
		);
		expect(t('transactions.ruleAddedNoticeOne')).toBe('Rule added and 1 transaction changed.');

		setLanguage('it');
		expect(t('transactions.matchedRuleLabel')).toBe('Regola corrispondente');
		expect(t('transactions.ruleActionNone')).toBe('Non modificare le regole');
		expect(t('transactions.ruleActionUpdate')).toBe('Aggiorna la regola esistente');
		expect(t('transactions.ruleActionAddAbove')).toBe('Aggiungi una nuova regola sopra');
		expect(t('transactions.saveAsRule')).toBe('Salva come regola per i prossimi import');
		expect(t('transactions.directionLabel')).toBe('Direzione');
		expect(t('transactions.alsoUpdateOne')).toBe('Aggiorna anche 1 altro movimento corrispondente');
		expect(t('transactions.alsoUpdateMany', { count: 4 })).toBe(
			'Aggiorna anche altri 4 movimenti corrispondenti'
		);
		expect(t('transactions.ruleUpdatedNoticeMany', { count: 3 })).toBe(
			'Regola aggiornata e 3 movimenti modificati.'
		);
		expect(t('transactions.ruleAddedNoticeOne')).toBe('Regola aggiunta e 1 movimento modificato.');

		setLanguage('en');
	});

	test('localizes live rule preview, clickable match count, and preview Edit action in EN and IT', () => {
		setLanguage('en');
		expect(t('settings.editRuleButton')).toBe('Edit rule');
		expect(t('settings.showMatchesTitle')).toBe('Show matching transactions');
		expect(t('settings.ruleScope', { scope: 'Lukas · Revolut CHF' })).toBe(
			'Scoped to Lukas · Revolut CHF'
		);
		expect(t('settings.embeddedTestHint')).toContain('automatically');
		const enMatches = t('settings.matchesMany', { count: 4 });
		expect(t('settings.showMatchesAria', { match: 'KONSUM', matches: enMatches })).toContain(
			enMatches
		);

		setLanguage('it');
		expect(t('settings.editRuleButton')).toBe('Modifica regola');
		expect(t('settings.showMatchesTitle')).toBe('Mostra movimenti corrispondenti');
		expect(t('settings.ruleScope', { scope: 'Lukas · Revolut CHF' })).toBe(
			'Limitato a Lukas · Revolut CHF'
		);
		expect(t('settings.embeddedTestHint')).toContain('automaticamente');
		const itMatches = t('settings.matchesMany', { count: 4 });
		expect(t('settings.showMatchesAria', { match: 'KONSUM', matches: itMatches })).toContain(
			itMatches
		);

		setLanguage('en');
	});

	test('localizes Transactions CategoryPicker search, navigation, and inline creation copy in EN and IT', () => {
		setLanguage('en');
		expect(t('transactions.pickerSearchPlaceholder')).toBe('Search categories…');
		expect(t('transactions.categoryFilterListAria')).toBe('Categories');
		expect(t('transactions.categoryFilterGroupHint')).toBe('Group');
		expect(t('transactions.pickerBackToGroups')).toBe('Groups');
		expect(t('transactions.pickerNewInGroup', { group: 'Food' })).toBe('New category in Food');
		expect(t('transactions.pickerNewGroup')).toBe('New group…');
		expect(t('transactions.pickerCreateQuery', { name: 'Coffee' })).toBe('Create “Coffee”');

		setLanguage('it');
		expect(t('transactions.pickerSearchPlaceholder')).toBe('Cerca categorie…');
		expect(t('transactions.categoryFilterListAria')).toBe('Categorie');
		expect(t('transactions.categoryFilterGroupHint')).toBe('Gruppo');
		expect(t('transactions.pickerBackToGroups')).toBe('Gruppi');
		expect(t('transactions.pickerNewInGroup', { group: 'Alimentari' })).toBe(
			'Nuova categoria in Alimentari'
		);
		expect(t('transactions.pickerNewGroup')).toBe('Nuovo gruppo…');
		expect(t('transactions.pickerCreateQuery', { name: 'Caffè' })).toBe('Crea “Caffè”');

		setLanguage('en');
	});

	test('localizes Settings expense group editing and quick-add copy in EN and IT', () => {
		setLanguage('en');
		expect(t('settings.editGroupTitle')).toBe('Edit group');
		expect(t('settings.editGroupAria', { name: 'Home' })).toBe('Edit group Home');
		expect(t('settings.moveCategoryUpAria', { name: 'Rent' })).toBe('Move Rent up');
		expect(t('settings.moveCategoryDownAria', { name: 'Rent' })).toBe('Move Rent down');
		expect(t('settings.moveGroupUpAria', { name: 'Home' })).toBe('Move group Home up');
		expect(t('settings.moveGroupDownAria', { name: 'Home' })).toBe('Move group Home down');
		expect(t('settings.moveUpTitle')).toBe('Move up');
		expect(t('settings.moveDownTitle')).toBe('Move down');
		expect(t('settings.quickAddCategoryAria', { section: 'Home' })).toBe('Add category to Home');
		expect(t('settings.groupNameLabel')).toBe('Group name');
		expect(t('settings.mergeGroupSectionTitle')).toBe('Merge group into…');
		expect(t('settings.groupAutoRemoveNote')).toContain('removes the group automatically');

		setLanguage('it');
		expect(t('settings.editGroupTitle')).toBe('Modifica gruppo');
		expect(t('settings.editGroupAria', { name: 'Casa' })).toBe('Modifica gruppo Casa');
		expect(t('settings.moveCategoryUpAria', { name: 'Affitto' })).toBe('Sposta Affitto in su');
		expect(t('settings.moveCategoryDownAria', { name: 'Affitto' })).toBe('Sposta Affitto in giù');
		expect(t('settings.moveGroupUpAria', { name: 'Casa' })).toBe('Sposta gruppo Casa in su');
		expect(t('settings.moveGroupDownAria', { name: 'Casa' })).toBe('Sposta gruppo Casa in giù');
		expect(t('settings.moveUpTitle')).toBe('Sposta in su');
		expect(t('settings.moveDownTitle')).toBe('Sposta in giù');
		expect(t('settings.quickAddCategoryAria', { section: 'Casa' })).toBe(
			'Aggiungi categoria in Casa'
		);
		expect(t('settings.groupNameLabel')).toBe('Nome gruppo');
		expect(t('settings.mergeGroupSectionTitle')).toBe('Unisci gruppo in…');
		expect(t('settings.groupAutoRemoveNote')).toContain('rimosso automaticamente');

		setLanguage('en');
	});

	test('localizes range year selector and prior-year fallback in EN and IT', () => {
		setLanguage('en');
		expect(t('range.year')).toBe('Year');
		expect(t('range.yearAria')).toBe('Calendar year');
		expect(t('range.yearAria').toLowerCase()).toContain(t('range.year').toLowerCase());
		expect(t('cashflow.priorYearLabel')).toBe('Year earlier');

		setLanguage('it');
		expect(t('range.year')).toBe('Anno');
		expect(t('range.yearAria')).toBe('Anno solare');
		expect(t('range.yearAria').toLowerCase()).toContain(t('range.year').toLowerCase());
		expect(t('cashflow.priorYearLabel')).toBe('Anno prima');

		setLanguage('en');
	});

	test('localizes range-scoped SidePanel subcategories, sort switcher, and Sankey detail hints in EN and IT', () => {
		setLanguage('en');
		expect(t('cashflow.flowClickToOpen')).toBe('Click to see details');
		expect(t('cashflow.flowTapToOpen')).toBe('Tap again to see details');
		expect(t('transactions.subcategoriesTitle')).toBe('Subcategories');
		expect(t('transactions.periodTransactionsTitle', { period: '2025' })).toBe(
			'Transactions · 2025'
		);
		expect(t('transactions.periodTransactionsEmpty')).toBe('No transactions in this period.');
		expect(t('transactions.sortLargest')).toBe('Largest');
		expect(t('transactions.sortLatest')).toBe('Latest');
		expect(t('transactions.seeAllInTransactions')).toBe('See all in Transactions');
		expect(t('transactions.seeAllInTransactionsCount', { count: 25 })).toBe(
			'See all 25 in Transactions'
		);

		setLanguage('it');
		expect(t('cashflow.flowClickToOpen')).toBe('Clicca per vedere i dettagli');
		expect(t('cashflow.flowTapToOpen')).toBe('Tocca di nuovo per vedere i dettagli');
		expect(t('transactions.subcategoriesTitle')).toBe('Sottocategorie');
		expect(t('transactions.periodTransactionsTitle', { period: '2025' })).toBe('Movimenti · 2025');
		expect(t('transactions.periodTransactionsEmpty')).toBe('Nessun movimento in questo periodo.');
		expect(t('transactions.sortLargest')).toBe('Maggiori');
		expect(t('transactions.sortLatest')).toBe('Recenti');
		expect(t('transactions.seeAllInTransactions')).toBe('Vedi tutti in Movimenti');
		expect(t('transactions.seeAllInTransactionsCount', { count: 25 })).toBe(
			'Vedi tutti i 25 in Movimenti'
		);

		setLanguage('en');
	});

	test('localizes Cash Flow Compare view controls, summary, chart, matrix, and CSV copy in EN and IT', () => {
		setLanguage('en');
		expect(t('cashflow.viewOverview')).toBe('Overview');
		expect(t('cashflow.viewCompare')).toBe('Compare');
		expect(t('cashflow.pageTitleCompare')).toBe('Compare · Cash flow · scrooge');
		expect(t('cashflow.compareAlignYtd')).toBe('Same period');
		expect(t('cashflow.compareAlignFull')).toBe('Full years');
		expect(t('cashflow.compareUnitTotal')).toBe('Totals');
		expect(t('cashflow.compareUnitMonthly')).toBe('Per month');
		expect(t('cashflow.compareFocusLabel')).toBe('Compare');
		expect(t('cashflow.compareSpanYtd', { from: '1 Jan', to: '31 Jul' })).toBe(
			'1 Jan – 31 Jul each year'
		);
		expect(t('cashflow.compareSingleYearNotice', { year: 2026 })).toContain('2026');
		expect(t('cashflow.compareSwitchMonthly')).toBe('Switch to Per month');
		expect(t('cashflow.compareChartCumulative')).toBe('Cumulative');
		expect(t('cashflow.compareChartMonthly')).toBe('Monthly');
		expect(t('cashflow.compareSortIncrease')).toBe('Biggest increase');
		expect(t('cashflow.compareSortDecrease')).toBe('Biggest decrease');
		expect(t('ui.downloadCsv')).toBe('Download CSV');

		setLanguage('it');
		expect(t('cashflow.viewOverview')).toBe('Panoramica');
		expect(t('cashflow.viewCompare')).toBe('Confronto');
		expect(t('cashflow.pageTitleCompare')).toBe('Confronto · Flussi di cassa · scrooge');
		expect(t('cashflow.compareAlignYtd')).toBe('Stesso periodo');
		expect(t('cashflow.compareAlignFull')).toBe('Anni interi');
		expect(t('cashflow.compareUnitTotal')).toBe('Totali');
		expect(t('cashflow.compareUnitMonthly')).toBe('Al mese');
		expect(t('cashflow.compareFocusLabel')).toBe('Confronta');
		expect(t('cashflow.compareSpanYtd', { from: '1 Gen', to: '31 Lug' })).toBe(
			'1 Gen – 31 Lug di ogni anno'
		);
		expect(t('cashflow.compareSingleYearNotice', { year: 2026 })).toContain('2026');
		expect(t('cashflow.compareSwitchMonthly')).toBe('Passa ad Al mese');
		expect(t('cashflow.compareChartCumulative')).toBe('Cumulato');
		expect(t('cashflow.compareChartMonthly')).toBe('Mensile');
		expect(t('cashflow.compareSortIncrease')).toBe('Maggior aumento');
		expect(t('cashflow.compareSortDecrease')).toBe('Maggior calo');
		expect(t('ui.downloadCsv')).toBe('Scarica CSV');

		setLanguage('en');
	});

	test('localizes Transactions multi-select Kind picker and inverted Amount range error in EN and IT', () => {
		setLanguage('en');
		expect(t('transactions.kindListAria')).toBe('Transaction kinds');
		expect(t('transactions.kindOnly')).toBe('Only');
		expect(t('transactions.kindOnlyAria', { kind: 'Dividends' })).toBe('Show only Dividends');
		expect(t('transactions.kindOnlyAria', { kind: 'Dividends' }).toLowerCase()).toContain(
			t('transactions.kindOnly').toLowerCase()
		);
		expect(t('transactions.kindClear')).toBe('Clear');
		expect(t('transactions.kindSelectedOne')).toBe('1 selected');
		expect(t('transactions.kindSelectedMany', { count: 3 })).toBe('3 selected');
		expect(t('transactions.invertedAmountError')).toBe('“At least” can’t be higher than “Up to”.');

		setLanguage('it');
		expect(t('transactions.kindListAria')).toBe('Tipi di movimento');
		expect(t('transactions.kindOnly')).toBe('Solo');
		expect(t('transactions.kindOnlyAria', { kind: 'Dividendi' })).toBe('Mostra solo Dividendi');
		expect(t('transactions.kindOnlyAria', { kind: 'Dividendi' }).toLowerCase()).toContain(
			t('transactions.kindOnly').toLowerCase()
		);
		expect(t('transactions.kindClear')).toBe('Cancella');
		expect(t('transactions.kindSelectedOne')).toBe('1 selezionato');
		expect(t('transactions.kindSelectedMany', { count: 3 })).toBe('3 selezionati');
		expect(t('transactions.invertedAmountError')).toBe(
			'“Almeno” non può essere maggiore di “Fino a”.'
		);

		setLanguage('en');
	});

	test('localizes Transactions AccountFilterPicker search and empty-state copy in EN and IT', () => {
		setLanguage('en');
		expect(t('transactions.accountPickerSearchPlaceholder')).toBe('Search accounts…');
		expect(t('transactions.accountPickerSearchAria')).toBe('Search accounts');
		expect(t('transactions.accountPickerListAria')).toBe('Accounts');
		expect(t('transactions.accountPickerNoMatches')).toBe('No matching accounts.');

		setLanguage('it');
		expect(t('transactions.accountPickerSearchPlaceholder')).toBe('Cerca conti…');
		expect(t('transactions.accountPickerSearchAria')).toBe('Cerca conti');
		expect(t('transactions.accountPickerListAria')).toBe('Conti');
		expect(t('transactions.accountPickerNoMatches')).toBe('Nessun conto corrispondente.');

		setLanguage('en');
	});

	test('localizes Settings Rules search and filter bar copy in EN and IT', () => {
		setLanguage('en');
		expect(t('settings.rulesSearchPlaceholder')).toBe('Search by pattern, category, or account…');
		expect(t('settings.rulesDirectionAll')).toBe('All');
		expect(t('settings.rulesDirectionOut')).toBe('Money out');
		expect(t('settings.rulesDirectionIn')).toBe('Money in');
		expect(t('settings.rulesDirectionBoth')).toBe('Both');
		expect(t('settings.rulesFilterAllFiles')).toBe('All rule lists');
		expect(t('settings.rulesShowingMany', { shown: 12, total: 84 })).toBe('Showing 12 of 84 rules');
		expect(t('settings.rulesReorderDisabledHint')).toBe('Clear filters to change rule order.');
		expect(t('settings.rulesNoMatches')).toBe('No rules match this filter.');

		setLanguage('it');
		expect(t('settings.rulesSearchPlaceholder')).toBe('Cerca per pattern, categoria o conto…');
		expect(t('settings.rulesDirectionAll')).toBe('Tutte');
		expect(t('settings.rulesDirectionOut')).toBe('In uscita');
		expect(t('settings.rulesDirectionIn')).toBe('In entrata');
		expect(t('settings.rulesDirectionBoth')).toBe('Entrambe');
		expect(t('settings.rulesFilterAllFiles')).toBe('Tutti gli elenchi');
		expect(t('settings.rulesShowingMany', { shown: 12, total: 84 })).toBe(
			'Regole visibili: 12 su 84'
		);
		expect(t('settings.rulesReorderDisabledHint')).toBe(
			'Azzera i filtri per cambiare l’ordine delle regole.'
		);
		expect(t('settings.rulesNoMatches')).toBe('Nessuna regola corrisponde a questo filtro.');

		setLanguage('en');
	});

	test('localizes Cash Flow Over time period drill-down, custom sub-range reset, and table action copy in EN and IT', () => {
		setLanguage('en');
		expect(t('cashflow.overTimeColumnHint')).toContain('Enter or Space');
		expect(t('cashflow.overTimePinnedAria', { period: 'Jul 2025' })).toBe(
			'Jul 2025 breakdown and actions'
		);
		expect(t('cashflow.overTimePinnedStatus', { period: 'Jul 2025' })).toContain('Jul 2025');
		expect(t('cashflow.overTimeFocusPeriod', { period: 'Jul 2025' })).toBe('Focus Jul 2025');
		expect(t('cashflow.overTimeViewTransactions')).toBe('View transactions');
		expect(t('cashflow.overTimeCategoryAria', { category: 'Food', period: 'Jul 2025' })).toBe(
			'Food in Jul 2025: open details'
		);
		expect(t('cashflow.customRangeBack', { range: '2025' })).toBe('Back to 2025');
		expect(t('cashflow.customRangeAria', { period: 'Jul 2025' })).toBe('Focused period: Jul 2025');
		expect(t('cashflow.tableFocusPeriodAria', { period: 'Jul 2025' })).toBe(
			'Jul 2025: focus on Cash flow'
		);
		expect(t('cashflow.tableViewTransactionsAria', { period: 'Jul 2025' })).toBe(
			'View transactions for Jul 2025'
		);

		setLanguage('it');
		expect(t('cashflow.overTimeColumnHint')).toContain('Invio o Spazio');
		expect(t('cashflow.overTimePinnedAria', { period: 'Lug 2025' })).toBe(
			'Dettaglio e azioni per Lug 2025'
		);
		expect(t('cashflow.overTimePinnedStatus', { period: 'Lug 2025' })).toContain('Lug 2025');
		expect(t('cashflow.overTimeFocusPeriod', { period: 'Lug 2025' })).toBe('Mostra Lug 2025');
		expect(t('cashflow.overTimeViewTransactions')).toBe('Vedi movimenti');
		expect(t('cashflow.overTimeCategoryAria', { category: 'Alimentari', period: 'Lug 2025' })).toBe(
			'Alimentari in Lug 2025: apri dettagli'
		);
		expect(t('cashflow.customRangeBack', { range: '2025' })).toBe('Torna a 2025');
		expect(t('cashflow.customRangeAria', { period: 'Lug 2025' })).toBe(
			'Periodo selezionato: Lug 2025'
		);
		expect(t('cashflow.tableFocusPeriodAria', { period: 'Lug 2025' })).toBe(
			'Lug 2025: mostra in Flussi di cassa'
		);
		expect(t('cashflow.tableViewTransactionsAria', { period: 'Lug 2025' })).toBe(
			'Vedi movimenti per Lug 2025'
		);

		setLanguage('en');
	});

	test('localizes custom range picker and Overview month-jump popover copy in EN and IT', () => {
		setLanguage('en');
		expect(t('range.custom')).toBe('Custom…');
		expect(t('range.customAria')).toBe('Custom range');
		expect(t('range.customAria').toLowerCase()).toContain(
			t('range.custom').replace('…', '').toLowerCase()
		);
		expect(t('range.applyCustom')).toBe('Apply range');
		expect(t('range.resetCustomAria')).toBe('Reset custom range');
		expect(t('range.upToDay', { date: '30 Jun 2023' })).toBe('Up to 30 Jun 2023');
		expect(t('monthSection.jumpAria', { month: 'November 2026' })).toBe(
			'Jump to month: November 2026'
		);
		expect(t('monthSection.previousYear')).toBe('Previous year');
		expect(t('monthSection.nextYear')).toBe('Next year');
		expect(t('monthSection.selectYear')).toBe('Select year');
		expect(t('monthSection.monthsGridAria', { year: 2026 })).toBe('Months in 2026');

		setLanguage('it');
		expect(t('range.custom')).toBe('Personalizzato…');
		expect(t('range.customAria')).toBe('Periodo personalizzato');
		expect(t('range.customAria').toLowerCase()).toContain(
			t('range.custom').replace('…', '').toLowerCase()
		);
		expect(t('range.applyCustom')).toBe('Applica periodo');
		expect(t('range.resetCustomAria')).toBe('Ripristina periodo personalizzato');
		expect(t('range.upToDay', { date: '30 Giu 2023' })).toBe('Fino al 30 Giu 2023');
		expect(t('monthSection.jumpAria', { month: 'Novembre 2026' })).toBe(
			'Vai al mese: Novembre 2026'
		);
		expect(t('monthSection.previousYear')).toBe('Anno precedente');
		expect(t('monthSection.nextYear')).toBe('Anno successivo');
		expect(t('monthSection.selectYear')).toBe('Seleziona anno');
		expect(t('monthSection.monthsGridAria', { year: 2026 })).toBe('Mesi del 2026');

		setLanguage('en');
	});

	test('localizes inline typed cost basis and Settings Manual cost bases copy in EN and IT', () => {
		setLanguage('en');
		expect(t('typed.costBasisToggle')).toBe('Cost basis');
		expect(t('typed.optional')).toBe('Optional');
		expect(t('typed.costBasisAdded')).toBe('Added');
		expect(t('settings.manualCostsTitle')).toBe('Manual cost bases');
		expect(t('settings.manualCostsStatusClosed')).toBe('Closed');
		expect(t('settings.manualCostsStatusHidden')).toBe('Hidden (options)');
		expect(t('settings.manualCostsClearButton')).toBe('Clear');

		setLanguage('it');
		expect(t('typed.costBasisToggle')).toBe('Costo di carico');
		expect(t('typed.optional')).toBe('Facoltativo');
		expect(t('typed.costBasisAdded')).toBe('Inserito');
		expect(t('typed.costBasisPerShareLabel')).toBe('Prezzo medio per quota');
		expect(t('settings.manualCostsTitle')).toBe('Costi di carico manuali');
		expect(t('settings.manualCostsStatusClosed')).toBe('Chiusa');
		expect(t('settings.manualCostsStatusHidden')).toBe('Nascosta (opzioni)');
		expect(t('settings.manualCostsClearButton')).toBe('Rimuovi');

		setLanguage('en');
	});

	test('localizes Settings -> System health checks and backup copy in EN and IT', () => {
		setLanguage('en');
		expect(t('settings.sectionSystem')).toBe('System');
		expect(t('settings.systemHealthTitle')).toBe('Setup health');
		expect(t('settings.systemRecheck')).toBe('Re-check');
		expect(t('settings.systemRechecking')).toBe('Checking…');
		expect(t('settings.systemBackupsTitle')).toBe('Backups');
		expect(t('settings.systemBackupNow')).toBe('Back up now');
		expect(t('settings.systemBackingUp')).toBe('Backing up…');
		expect(t('settings.systemDetailsShowAria', { name: 'Originals' })).toContain(
			t('settings.systemDetailsShow')
		);
		expect(t('settings.systemDetailsHideAria', { name: 'Originals' })).toContain(
			t('settings.systemDetailsHide')
		);
		expect(
			t('settings.systemDownloadAria', { filename: 'scrooge-backup-20261012T093000Z.db' })
		).toContain(t('settings.systemDownload'));
		expect(t('settings.systemBackupsReadOnlyHint')).toContain('can’t');

		setLanguage('it');
		expect(t('settings.sectionSystem')).toBe('Sistema');
		expect(t('settings.systemHealthTitle')).toBe('Salute del sistema');
		expect(t('settings.systemRecheck')).toBe('Ricontrolla');
		expect(t('settings.systemRechecking')).toBe('Controllo…');
		expect(t('settings.systemBackupsTitle')).toBe('Backup');
		expect(t('settings.systemBackupNow')).toBe('Crea backup');
		expect(t('settings.systemBackingUp')).toBe('Backup in corso…');
		expect(t('settings.systemDetailsShowAria', { name: 'Originali' })).toContain(
			t('settings.systemDetailsShow')
		);
		expect(t('settings.systemDetailsHideAria', { name: 'Originali' })).toContain(
			t('settings.systemDetailsHide')
		);
		expect(
			t('settings.systemDownloadAria', { filename: 'scrooge-backup-20261012T093000Z.db' })
		).toContain(t('settings.systemDownload'));

		setLanguage('en');
	});

	test('localizes Market data panel and on-demand price refresh copy in EN and IT without CLI flags', () => {
		const priceKeys = Object.keys(en).filter(
			(key) => key.startsWith('prices.') || key.startsWith('settings.systemPrices')
		) as (keyof typeof en)[];
		expect(priceKeys.length).toBeGreaterThan(25);
		for (const key of priceKeys) {
			expect(en[key], key).not.toContain('scrooge prices');
			expect(it[key], key).not.toContain('scrooge prices');
			expect(en[key], key).not.toContain("'");
			expect(it[key], key).not.toContain("'");
		}

		setLanguage('en');
		expect(t('settings.systemPricesTitle')).toBe('Market data');
		expect(t('settings.systemPricesLatestDate', { date: '11 Oct 2026' })).toBe(
			'Prices through 11 Oct 2026'
		);
		expect(t('settings.systemPricesAutoRefreshLabel')).toBe('Auto-update daily prices & FX');
		expect(t('settings.systemPricesInterval6h')).toBe('Every 6h');
		expect(t('settings.systemPricesInterval12h')).toBe('Every 12h');
		expect(t('settings.systemPricesInterval24h')).toBe('Daily');
		expect(t('settings.systemPricesAutoLogosLabel')).toBe('Auto-fetch instrument logos on import');
		expect(t('prices.fetchLatest')).toBe('Fetch latest prices');
		expect(t('prices.fetching')).toBe('Fetching prices…');
		expect(t('prices.alreadyUpToDate')).toBe('Already up to date.');
		expect(t('prices.updatedToast')).toBe('Prices updated');
		expect(t('settings.systemPricesReadOnlyHint')).toContain('can’t');

		setLanguage('it');
		expect(t('settings.systemPricesTitle')).toBe('Dati di mercato');
		expect(t('settings.systemPricesLatestDate', { date: '11 Ott 2026' })).toBe(
			'Prezzi fino al 11 Ott 2026'
		);
		expect(t('settings.systemPricesAutoRefreshLabel')).toBe(
			'Aggiorna prezzi e cambi in automatico'
		);
		expect(t('settings.systemPricesInterval6h')).toBe('Ogni 6 ore');
		expect(t('settings.systemPricesInterval12h')).toBe('Ogni 12 ore');
		expect(t('settings.systemPricesInterval24h')).toBe('Ogni giorno');
		expect(t('settings.systemPricesAutoLogosLabel')).toBe('Scarica loghi titoli all’importazione');
		expect(t('prices.fetchLatest')).toBe('Aggiorna prezzi');
		expect(t('prices.fetching')).toBe('Aggiornamento…');
		expect(t('prices.alreadyUpToDate')).toBe('Già aggiornati.');
		expect(t('prices.updatedToast')).toBe('Prezzi aggiornati');
		expect(t('settings.systemPricesReadOnlyHint')).toContain('sola lettura');

		setLanguage('en');
	});

	test('localizes Supported institutions & formats guide copy in EN and IT', () => {
		const sourceGuideKeys = Object.keys(en).filter(
			(key) => key.startsWith('import.sources') || key.startsWith('import.sourceNote.')
		) as (keyof typeof en)[];
		expect(sourceGuideKeys.length).toBeGreaterThanOrEqual(14);
		for (const key of sourceGuideKeys) {
			expect(en[key], key).not.toContain('scrooge ');
			expect(it[key], key).not.toContain('scrooge ');
		}

		setLanguage('en');
		expect(t('import.seeOverview')).toBe('See Overview');
		expect(t('import.sourcesTitle')).toBe('Supported institutions & formats');
		expect(t('import.sourcesCount', { count: 14 })).toBe('14 sources');
		expect(t('import.sourcesOcrUnavailableBadge')).toBe('OCR unavailable');
		expect(t('import.sourcesOcrUnavailableHint')).toContain('isn’t');
		expect(t('import.sourcesAccountsLink')).toBe('Go to Accounts');

		setLanguage('it');
		expect(t('import.seeOverview')).toBe('Vedi Home');
		expect(t('import.sourcesTitle')).toBe('Istituti e formati supportati');
		expect(t('import.sourcesCount', { count: 14 })).toBe('14 fonti');
		expect(t('import.sourcesOcrUnavailableBadge')).toBe('OCR non disponibile');
		expect(t('import.sourcesOcrUnavailableHint')).toContain('Tesseract OCR');
		expect(t('import.sourcesAccountsLink')).toBe('Vai a Conti');

		setLanguage('en');
	});

	test('localizes /welcome onboarding wizard and re-entry copy in EN and IT', () => {
		const welcomeKeys = Object.keys(en).filter((key) =>
			key.startsWith('welcome.')
		) as (keyof typeof en)[];
		expect(welcomeKeys.length).toBeGreaterThanOrEqual(35);
		for (const key of welcomeKeys) {
			expect(en[key], key).not.toContain('scrooge init');
			expect(en[key], key).not.toContain('scrooge prices');
			expect(en[key], key).not.toContain('scrooge.yaml');
			expect(it[key], key).not.toContain('scrooge.yaml');
			expect(en[key], key).not.toContain("'");
			expect(it[key], key).not.toContain("'");
		}

		setLanguage('en');
		expect(t('overview.openSetupGuide')).toBe('Open setup guide');
		expect(t('settings.setupGuide')).toBe('Setup guide');
		expect(t('welcome.heading')).toBe('Welcome to scrooge');
		expect(t('welcome.pricesTitle')).toBe('Automatic updates');
		expect(t('welcome.pricesNote')).toContain('Settings → System');
		expect(t('welcome.readyPricesAuto')).toContain('Overview');
		expect(t('welcome.readyPricesManual')).toContain('Manual updates only');
		expect(t('welcome.modeNetWorthTitle')).toBe('Net worth first');
		expect(t('welcome.modeNetWorthDesc')).toContain(t('notices.uncategorisedFallback'));
		expect(t('welcome.modeExpensesTitle')).toBe('Track every expense');
		expect(t('welcome.orRecordBalance')).toBe('Or record a manual balance');
		expect(t('welcome.fetchPricesButton')).toBe('Fetch market prices & FX rates');
		expect(t('welcome.goToOverview')).toBe('Go to Overview');

		setLanguage('it');
		expect(t('overview.openSetupGuide')).toBe('Apri guida iniziale');
		expect(t('settings.setupGuide')).toBe('Guida iniziale');
		expect(t('welcome.heading')).toBe('Benvenuto in scrooge');
		expect(t('welcome.pricesTitle')).toBe('Aggiornamenti automatici');
		expect(t('welcome.pricesNote')).toContain('Impostazioni → Sistema');
		expect(t('welcome.readyPricesAuto')).toContain('Home');
		expect(t('welcome.readyPricesManual')).toContain('Solo aggiornamenti manuali');
		expect(t('welcome.modeNetWorthTitle')).toBe('Prima il patrimonio');
		expect(t('welcome.modeNetWorthDesc')).toContain(t('notices.uncategorisedFallback'));
		expect(t('welcome.modeNetWorthDesc')).not.toContain('Non categorizzato');
		expect(t('welcome.modeExpensesTitle')).toBe('Traccia ogni spesa');
		expect(t('welcome.orRecordBalance')).toBe('Oppure registra un saldo manuale');
		expect(t('welcome.fetchPricesButton')).toBe('Scarica prezzi e tassi di cambio');
		expect(t('welcome.goToOverview')).toBe('Vai alla Home');

		setLanguage('en');
	});

	test('keeps English and Italian message keys and placeholders in sync', () => {
		expect(Object.keys(it).sort()).toEqual(Object.keys(en).sort());
		const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
		for (const key of Object.keys(en) as (keyof typeof en)[]) {
			expect(placeholders(it[key])).toEqual(placeholders(en[key]));
		}
	});
});
