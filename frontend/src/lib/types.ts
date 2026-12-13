import type { AssetPalette } from '#lib/design/palettes.js';
import type { CurrencyDisplay } from '#lib/format/currency.svelte.js';
import type { Language } from '#lib/i18n/index.svelte.js';
import type { Range } from '#lib/period.js';

// What /api sends (src/scrooge/web/wire.py): amounts and shares are text, so as not to lose
// a cent; days are ISO text; what is not known is null.

export type Amount = string;
export type Day = string;

export interface Person {
	name: string;
	committed: number;
	first: Day | null;
	last: Day | null;
	staged: number;
	transactions: number;
	/** Up to this day every monthly account's statements are in; null: nothing is committed. */
	covered: Day | null;
}

export interface BuildInfo {
	version: string | null;
	sha: string | null;
	date: string | null;
}

export interface UIPreferences {
	currency_display: CurrencyDisplay;
	top_bar_selectors: boolean;
	cashflow_salary_metrics: boolean;
	securities_show_options: boolean;
	investments_compare: string[];
	asset_palette: AssetPalette;
	asset_colors: Record<string, number>;
	onboarding_completed: boolean;
	editable: boolean;
}

export type RefreshInterval = '6h' | '12h' | '24h';

export interface PricesUpdatedCounts {
	closes: number;
	rates: number;
	splits: number;
	dividends: number;
}

export interface PricesStatusSummary {
	refreshing: boolean;
	auto_refresh: boolean;
	refresh_interval: RefreshInterval;
	auto_logos: boolean;
	last_checked_at: string | null;
	last_succeeded_at: string | null;
	last_error: string | null;
}

export interface PricesStatus extends PricesStatusSummary {
	editable: boolean;
	can_fetch: boolean;
	latest_day: Day | null;
	stale: boolean;
	last_updated: PricesUpdatedCounts;
}

export interface PricesStatusResponse extends PricesStatus {
	errors: string[];
}

export interface PricesCheckResult extends PricesStatus {
	started: boolean;
	errors: string[];
}

export interface MarketDataSettingsPatch {
	auto_refresh?: boolean;
	refresh_interval?: RefreshInterval;
	auto_logos?: boolean;
}

export interface MarketDataSettingsResult {
	market_data: PricesStatus;
	errors: string[];
}

export interface PriceFreshness {
	latest_price_date: Day | null;
	stale: boolean;
	missing_count: number;
	problems: string[];
	can_fetch: boolean;
}

export interface Session {
	people: Person[];
	/** True when any committed statement or manually recorded balance/position exists. */
	has_data: boolean;
	currencies: string[];
	currency: string;
	table_currencies: string[];
	default_owner: string | null;
	languages: Language[];
	language: Language;
	read_only: boolean;
	signing: boolean;
	/** Whether a category chosen can be remembered as a rule for the next import. */
	rules: boolean;
	/** Whether missing closes, splits and exchange rates can be fetched from here. */
	prices: boolean;
	/** How up to date stored market closes and exchange rates are. */
	price_freshness?: PriceFreshness;
	/** Persisted market-data refresh settings and background sync status. */
	prices_status?: PricesStatusSummary;
	/** Whose figures can be typed (`/api/accounts/typed`); empty over a copy. */
	typing: string[];
	token: string;
	build: BuildInfo;
	ui: UIPreferences;
}

export interface Part {
	name: string;
	value: Amount;
	/** In percent, to the tenth and shared out so that the parts of one list add up to 100:
	 * of net worth (of what is held, for `held`); null when that is not above zero. */
	share: Amount | null;
	then: (Amount | null)[];
}

export interface CashPart {
	/** Native currency ISO code (`CHF`, `EUR`, `USD`, …). */
	name: string;
	/** Balance in its own native currency, to the cent. */
	native: Amount;
	/** Converted value in `Summary.currency`, to the cent. */
	value: Amount;
	/** In percent of total cash (or of positive cash for `cash_held`), to the tenth; null when
	 * that whole is not above zero. */
	share: Amount | null;
}

export interface Change {
	days: number;
	before: Amount | null;
	amount: Amount | null;
	percent: Amount | null;
}

export interface Holding {
	symbol: string;
	name: string;
	asset: string;
	/** Instrument kind as stored: `etf`, `stock`, `fund`, `bill`, or `bond`. */
	type: string;
	currency: string;
	/** When a bill or bond is repaid; null otherwise. */
	maturity: Day | null;
	value: Amount;
	/** Of net worth, in percent to the tenth; null when net worth is not above zero. */
	share: Amount | null;
}

export interface HoldingsRest {
	count: number;
	value: Amount;
	share: Amount | null;
}

export interface Summary {
	currency: string;
	day: Day | null;
	through: Day | null;
	total: Amount;
	changes: Change[];
	assets: Part[];
	held: Part[];
	liquidity: Part[];
	liquidity_held: Part[];
	cash: CashPart[];
	cash_held: CashPart[];
	people: Part[];
	top: Holding[];
	rest: HoldingsRest | null;
	securities: Part;
}

export interface Check {
	owner: string;
	accounts: string;
	day: Day;
	label: string;
	currency: string;
	printed: Amount;
	derived: Amount | null;
	difference: Amount | null;
	explained: boolean;
}

export interface Overview {
	overview: Summary | null;
	checks: Check[];
	logos: Record<string, string>;
	errors: string[];
	missing_rates?: boolean;
}

/** What came into view on a day, by the index of the day: an account's worth on the day it
 * first counts. Days without any are left out. */
export type Arrived = Record<string, Amount>;

export interface Series {
	currency: string;
	first: Day | null;
	total: Amount[];
	arrived: Arrived;
	parts: { name: string; values: Amount[]; arrived: Arrived }[];
	notes: string[];
}

export interface NetWorth {
	series: Series | null;
	errors: string[];
	missing_rates?: boolean;
}

/** An account a source feeds, its cadence, and the last day committed of it. */
export interface Account {
	owner: string;
	account: string;
	label: string;
	committed: Day | null;
	/** Used now and then, not every month (`scrooge quiet`): behind only after half a year. */
	quiet?: boolean;
	/** Whether its statements run month by month to their end. */
	monthly?: boolean;
}

export interface MonthCategory {
	name: string;
	spent: Amount;
	usual: Amount | null;
	/** More (less, when negative) than usual, in percent of the usual month. */
	against_usual: Amount | null;
}

/** One month at a glance (src/scrooge/recap.py). Months are written `2026-10`. */
export interface MonthRecap {
	currency: string;
	month: string;
	first: Day;
	/** Its last day, or the last day there is while it is not over. */
	last: Day;
	over: boolean;
	/** True for year-to-date recap instead of a single month. */
	ytd: boolean;
	/** Calendar months covered (1 for a month; 1–12 for YTD). */
	months: number;
	/** Day `before` is measured on: eve of the period, or first day of history in mid-year YTD. */
	before_day: Day | null;
	before: Amount | null;
	after: Amount;
	moved: Amount | null;
	income: Amount;
	spent: Amount;
	/** What accounts held on the day they first counted, within the month. */
	arrived: Amount;
	saved: Amount;
	/** What moved net worth besides what was saved: markets, and what is not income or spending. */
	other: Amount | null;
	/** Saved, in percent of income: the month's, and the twelve months' ending with it. */
	rate: Amount | null;
	rate_year: Amount | null;
	/** The income from work, the salary. */
	work: Amount;
	/** Saved, in percent of salary: the month's, and the twelve months' ending with it. */
	rate_salary: Amount | null;
	rate_salary_year: Amount | null;
	categories: MonthCategory[];
	/** Monthly accounts whose statements end before `last`. */
	missing: Account[];
	earlier: string | null;
	later: string | null;
	/** Earliest and latest selectable months in this scope (`YYYY-MM`). */
	first_month?: string | null;
	last_month?: string | null;
}

export interface Month {
	month: MonthRecap | null;
	errors: string[];
	missing_rates?: boolean;
}

export interface Attention {
	staged: { owner: string; count: number }[];
	behind: Account[];
	/** Lines of statements whose figures differ from those worked out here. */
	differ: number;
	/** Open positions missing a cost basis (`cost_source === 'unknown'`). */
	unknown_cost?: number;
	/** What `RecurringChange.change` is in. */
	currency: string;
	/** The category of the rows no rule matched (`unmatched` in the config); null: none. */
	unmatched: string | null;
	/** Committed rows still in `unmatched`, per person. */
	uncategorised: { owner: string; count: number }[];
	/** Recurring payments still paid that went up or started lately, the latest first; null
	 * unless asked for (`recurring=1`), as only Overview does. */
	recurring: RecurringChange[] | null;
	errors: string[];
}

/** A recurring payment that went up lately (`change`: by how much a payment) or is new
 * (`change`: what a payment costs), in `Attention.currency`; null when a rate is missing. */
export interface RecurringChange {
	/** The payment's first row's id, as `RecurringPayment.id`. */
	id: string;
	/** Who was paid, as the `merchant` filter reads them. */
	name: string;
	account: string;
	owner: string;
	every: 'monthly' | 'yearly';
	kind: 'up' | 'new';
	change: Amount | null;
	/** The first payment at the new price, or the first of all. */
	since: Day;
	/** Whether `merchant`, `account` and `owner` list its rows and no other payee's. */
	alone: boolean;
}

/** How a position's cost basis was determined. */
export type CostSource = 'trades' | 'manual' | 'unknown';

/** How a holding's aggregated cost basis was determined across its accounts. */
export type HoldingCostSource = 'trades' | 'manual' | 'mixed' | 'unknown';

/** Whether a manual cost basis overrides the whole position or anchors pre-history opening shares. */
export type CostScope = 'position' | 'opening';

/** Aggregated manual cost basis scope across accounts holding one instrument. */
export type HoldingCostScope = 'position' | 'opening' | 'mixed';

/** One instrument in one account (src/scrooge/portfolio.py `Position`). Native figures are in
 * the instrument's currency; `value` is in the currency asked for. */
export interface Position {
	owner: string;
	account: string;
	quantity: Amount;
	/** The close it is valued at; null for a bill. */
	price: Amount | null;
	price_day: Day | null;
	/** No close is stored: the price of a trade stands in. */
	price_is_trade: boolean;
	value_native: Amount;
	value: Amount;
	cost_native: Amount | null;
	gain_native: Amount | null;
	gain_percent: Amount | null;
	cost_source: CostSource;
	cost_scope?: CostScope | null;
	cost_date: Day | null;
	cost_note: string;
	opening_quantity?: Amount | null;
	manual_cost_native?: Amount | null;
	has_trades?: boolean;
	/** What it returned, in the currency asked for. */
	returns: HoldingReturns | null;
}

/** Option contract metadata attached to option instruments. */
export interface OptionMetadata {
	underlying: string;
	expiry: Day;
	strike: Amount;
	put_call: 'call' | 'put';
	multiplier: Amount;
}

/** One instrument, every account together, with its positions. */
export interface HeldInstrument {
	symbol: string;
	name: string;
	asset: string;
	/** Instrument kind as stored: `etf`, `stock`, `fund`, `bill`, `bond`, or `option`. */
	type: string;
	currency: string;
	/** When a bill or bond is repaid; null otherwise. */
	maturity: Day | null;
	/** Contract terms when `type === 'option'`; null otherwise. */
	option?: OptionMetadata | null;
	/** True when any open position is valued from a trade price instead of a stored close. */
	price_is_trade: boolean;
	value: Amount;
	/** Of all securities, in percent to the tenth, shared out so that the holdings add up to
	 * 100. */
	share: Amount;
	cost: Amount | null;
	gain: Amount | null;
	return_percent: Amount | null;
	cost_source: HoldingCostSource;
	cost_scope?: HoldingCostScope | null;
	/** What it returned, every account together, in the currency asked for. */
	returns: HoldingReturns | null;
	positions: Position[];
}

/** One point of a holding's value history (`/api/holdings/detail`). */
export interface HoldingValuePoint {
	day: Day;
	value: Amount;
}

/** Daily value history and latest committed transactions for one holding. */
export interface HoldingDetail {
	symbol: string;
	currency: string;
	option?: OptionMetadata | null;
	series: HoldingValuePoint[];
	transactions: Transaction[];
	total_transactions: number;
}

/** `/api/holdings/detail` response. */
export interface HoldingDetailResponse {
	detail: HoldingDetail;
	errors: string[];
}

/** What a holding returned over a range (src/scrooge/holding_returns.py `Period`): all null
 * when it was not held through all of it. `all` is since bought. */
export interface PeriodReturn {
	range: '1m' | 'ytd' | '1y' | 'all';
	/** The first day counted. */
	first: Day | null;
	/** Time-weighted, dividends included. */
	percent: Amount | null;
	amount: Amount | null;
}

/** What a holding or a position returned (src/scrooge/holding_returns.py `Returns`). */
export interface HoldingReturns {
	periods: PeriodReturn[];
	/** What sales brought less what their lots cost; null: not known. */
	realised: Amount | null;
	unrealised: Amount | null;
	dividends: Amount;
	/** Withheld from them: negative. */
	tax: Amount;
	/** Anything of it was ever sold: else nothing could be realised. */
	sold: boolean;
	/** Never worth 100 francs at the start of a day: no range has a return. */
	too_small: boolean;
}

export interface SpreadSlice {
	name: string;
	value: Amount;
	/** Of all securities, in percent to the tenth: the slices of one cut add up to 100. */
	share: Amount;
}

/** A bill or bond held, valued on `ladder_day`; its face is what it repays. */
export interface Rung {
	symbol: string;
	name: string;
	owner: string;
	account: string;
	currency: string;
	maturity: Day | null;
	/** From `ladder_day` to the maturity; below zero: matured. */
	days: number | null;
	face: Amount;
	value_native: Amount;
	value: Amount;
	interest: Amount | null;
}

export interface Portfolio {
	currency: string;
	day: Day | null;
	through: Day | null;
	total: Amount;
	/** Of the positions whose cost is known: `unknown_cost` are in neither. */
	cost: Amount;
	gain: Amount;
	return_percent: Amount | null;
	unknown_cost: number;
	accounts: number;
	holdings: HeldInstrument[];
	spread: Record<'asset' | 'currency' | 'account' | 'owner', SpreadSlice[]>;
	ladder_day: Day | null;
	ladder: Rung[];
	notes: string[];
}

export interface Holdings {
	holdings: Portfolio | null;
	logos: Record<string, string>;
	errors: string[];
}

/** One statement file (src/scrooge/months.py `Statement`). */
export interface StatementFile {
	id: number;
	filename: string;
	label: string;
	first: Day;
	last: Day;
	/** False: the statement prints nothing to reconcile against. */
	checked: boolean;
	transactions: number;
	committed: boolean;
	imported: Day;
	/** Where its file can be downloaded, when it is kept. */
	original: string | null;
}

/** What kind of figure may be typed into an account (`src/scrooge/typed.py`). */
export type Typable = 'none' | 'balance' | 'both';

/** One balance or position typed by hand for an account (`src/scrooge/typed.py`). */
export interface TypedFigureItem {
	account: string;
	day: Day;
	what: 'balance' | 'position';
	currency: string;
	amount: Amount | null;
	symbol: string | null;
	quantity: Amount | null;
}

/** An account a source feeds, or a typed-only account (`source: null`), with its statements and
 * typed figures. */
export interface StatementsAccount extends Account {
	source: string | null;
	/** The last day staged beyond what is committed. */
	staged: Day | null;
	behind: boolean;
	/** The day it was closed (`scrooge close`); null while it is open. */
	closed: Day | null;
	/** Used now and then, not every month (`scrooge quiet`): behind only after half a year. */
	quiet: boolean;
	/** Whether marking this account quiet extends its wait before counting as behind. */
	can_quiet: boolean;
	/** Whether its statements run month by month to their end. */
	monthly: boolean;
	/** What it holds now, cash and securities, in the currency asked for. */
	balance: Amount | null;
	spans: { first: Day; last: Day; committed: boolean }[];
	statements: StatementFile[];
	/** What it holds by part; null when its balance is not known. */
	holds: AccountHolds | null;
	/** The accounts it is booked as elsewhere: a service's one per currency, whose statements
	 * it lists together; its own name alone otherwise. */
	parts: string[];
	/** Per-currency sub-accounts when aggregated under a multi-currency parent; empty otherwise. */
	sub_accounts?: StatementsAccount[];
	/** Balances and positions typed by hand for this account (or its parts), newest first. */
	typed: TypedFigureItem[];
	/** What kind of figure may be typed into this account. */
	typable: Typable;
}

/** What an account holds now by part, and its balance at the last month-ends. */
export interface AccountHolds {
	/** Its cash in each currency, the largest first: as kept, and in the currency asked for.
	 * `asset` is the kind net worth counts it as: `Cash`, `Card` (what a card owes), `Pillar 3a`
	 * (the cash inside one) or `Pillar 2` (what a pension fund's certificates state). */
	cash: { asset: string; currency: string; amount: Amount; converted: Amount }[];
	/** Its securities together, in the currency asked for; null when it holds none. */
	securities: Amount | null;
	/** Oldest first, at most twelve; the last is the last day there is. */
	months: { day: Day; balance: Amount }[];
}

export interface Statements {
	currency: string;
	/** Up to this day every monthly account's statements are in. */
	covered: Day | null;
	/** What the accounts with a known balance hold together, rounded once to the cent;
	 * null when none is known. */
	total: Amount | null;
	accounts: StatementsAccount[];
	checks: Check[];
	errors: string[];
}

export type CategorySide = 'expenses' | 'income' | 'transfer';

/** A heading of the taxonomy and the categories under it. */
export interface Headed {
	heading: string;
	/** Taxonomy side for leaf groups returned by `wire.choices`. */
	side?: CategorySide;
	names: string[];
}

export interface Transaction {
	id: string;
	owner: string;
	account: string;
	date: string;
	booking_date: string;
	amount: Amount;
	currency: string;
	description: string;
	counterparty: string;
	kind: string;
	category: string | null;
	category_parent: string | null;
	/** The statement it came from; null for a row typed by hand. */
	file: number | null;
	/** Where its statement's file can be downloaded, when it is kept. */
	original: string | null;
	/** How often it comes back, when it does. */
	recurring: 'monthly' | 'yearly' | null;
	/** Whether its category can be changed here. */
	changeable: boolean;
	/** Canonical merchant name as the cash flow counts spending there; null when not spent. */
	merchant: string | null;
	/** Whether opening category context for this row's category has spending/income history. */
	category_context: boolean;
}

export type RuleDirection = '' | 'in' | 'out';
export type RuleAction = 'none' | 'update' | 'add';

export interface DirectionCounts {
	out: number;
	in: number;
	both: number;
}

export interface MatchedRulePreview {
	file: string;
	owner: string | null;
	position: number;
	version: string;
	match: string;
	category: string;
	direction: RuleDirection;
	account: string;
	fixed: string | null;
	matches: number;
	other_matches: DirectionCounts;
}

export interface CategoryPreview {
	direction: 'in' | 'out';
	counterparty: string;
	can_remember: boolean;
	matched_rule: MatchedRulePreview | null;
	manual_matches: DirectionCounts;
	rule_matches: DirectionCounts;
	errors: string[];
}

export interface CategoryChangeRequest {
	category: string;
	rule_action: RuleAction;
	apply_matching: boolean;
	direction?: RuleDirection;
	rule?: {
		file: string;
		position: number;
		version: string;
	};
}

export interface Total {
	currency: string;
	count: number;
	total: Amount;
}

/** Per-currency totals for the transactions list, with regular flows and transfers apart. */
export interface CurrencyTotal extends Total {
	/** Sum of all positive amounts (`>= 0`). */
	money_in: Amount;
	/** Sum of all negative amounts (`<= 0`). */
	money_out: Amount;
	/** Sum of non-transfer positive inflows (`>= 0`). */
	cashflow_in: Amount;
	/** Sum of non-transfer negative outflows (`<= 0`). */
	cashflow_out: Amount;
	/** Sum of positive transfer/FX/internal amounts (`>= 0`). */
	transfer_in: Amount;
	/** Sum of negative transfer/FX/internal amounts (`<= 0`). */
	transfer_out: Amount;
	/** Signed net of transfer/FX/internal rows (`transfer_in + transfer_out`). */
	transfers: Amount;
	/** Number of matched transfer/FX/internal rows in this currency. */
	transfer_count: number;
}

/** What the rows of one top-level category add up to, in one currency. */
export interface CategoryTotal extends Total {
	key: string;
	name: string;
}

/** One selectable account or multi-currency parent group in the Transactions filter. */
export interface AccountGroup {
	name: string;
	parts: string[];
}

export interface Transactions {
	/** How many rows match, of which `rows` are those from `offset` on. */
	count: number;
	offset: number;
	totals: CurrencyTotal[];
	by_category: CategoryTotal[];
	rows: Transaction[];
	choices: {
		accounts: string[];
		account_groups?: AccountGroup[];
		/** What the category filter can be set to: headings and the names under them. */
		categories: Headed[];
		/** What a row can be given. */
		leaves: Headed[];
		/** Top-level expense groups a new expense category can go under. */
		groups?: string[];
	};
	kinds: string[];
	errors: string[];
}

/** A row of a staged statement, with the category it has, if any. */
export interface StagedRow {
	id: string;
	date: string;
	account: string;
	amount: Amount;
	currency: string;
	counterparty: string;
	description: string;
	category: string | null;
	side: string | null;
	/** Whether a category can be chosen for it here: it has none, or one a rule gave. */
	choosable: boolean;
	statement: number | null;
	/** Where its statement's file can be downloaded, when it is kept. */
	original: string | null;
}

/** One staged statement file with its server-computed commit readiness. */
export interface StagedFile {
	id: number;
	source?: string | null;
	label: string;
	filename: string;
	first: string;
	last: string;
	checked: boolean;
	transactions: number;
	/** Where its file can be downloaded, when it is kept. */
	original: string | null;
	/** Whether this file (and its prerequisites) can be committed right now on the server. */
	ready: boolean;
	/** Structural blocking reasons (reconciliation or overlap) on this file itself. */
	reasons: string[];
	/** Staged file ids that must be committed with or before this file. */
	requires: number[];
	/** Number of uncategorized rows belonging to this file on the server. */
	uncategorized: number;
}

/** Display group for the supported institutions catalog (`src/scrooge/extractors/source.py`). */
export type SourceGroup = 'bank' | 'broker' | 'pension';

/** One supported statement or pension certificate source (`/api/sources`, `/api/import`). */
export interface SupportedSource {
	name: string;
	label: string;
	group: SourceGroup;
	formats: string[];
	ocr: boolean;
	note_key: string | null;
}

/** Ordered supported institutions catalog plus local OCR availability (`/api/sources`). */
export interface SupportedSourcesCatalog {
	sources: SupportedSource[];
	ocr_available: boolean;
	errors: string[];
}

/** What is staged for one person. */
export interface Staged {
	/** Who statements can be imported for, and whose these are. */
	owners: string[];
	owner: string;
	files: StagedFile[];
	rows: StagedRow[];
	/** The rows waiting for a category, by counterparty and direction. */
	groups: { name: string; incoming: boolean; ids: string[] }[];
	totals: {
		side: string | null;
		category: string | null;
		currency: string;
		count: number;
		total: Amount;
	}[];
	/** What only another statement can settle: it cannot be committed before. */
	gaps: string[];
	/** How many rows wait for a category: none may, to commit. */
	waiting: number;
	choices: Transactions['choices'];
	/** What a new expense category can go under. */
	under: string[];
	/** Localized label of the fallback category used when committing with uncategorized rows. */
	unmatched: string;
	rules: boolean;
	/** Whether bills without a maturity can be looked up. */
	lookup: boolean;
	/** Total committed statements across the database (used to auto-collapse the guide). */
	committed: number;
	/** Supported statement and certificate sources in display order. */
	sources: SupportedSource[];
	/** Whether local Tesseract OCR is installed on this server. */
	ocr_available: boolean;
	errors: string[];
}

/** What became of the files of an import. */
export interface Imported {
	files: {
		name: string;
		source?: string | null;
		label: string;
		problem: string | null;
		staged: boolean;
		nothing_new: boolean;
	}[];
	certificates: {
		account: string;
		filename: string;
		balance: Amount;
		currency: string;
		as_of: string;
		adds_up: boolean;
	}[];
	unreconciled: string[];
	already: number;
	differences: string[];
	later: number;
}

/** What an upload, look-up, or inline metadata resolution answered. */
export interface Upload {
	imported?: Imported;
	/** Held upload token when missing instrument metadata can be resolved inline. */
	held?: string | null;
	/** Instrument tickers missing an asset tab (`Stocks`, `ETFs`, or `Bonds`). */
	instruments?: string[];
	/** T-bill CUSIPs missing a maturity date. */
	bills?: string[];
	/** True when a TreasuryDirect lookup failed or left bills unresolved. */
	lookup_failed?: boolean;
	/** Bills it stopped on, and the key that imports the same files once they are looked up. */
	undated?: { bills: string[]; held: string | null };
	notice?: string | null;
	errors: string[];
}

/** A rule offered for a row whose category was changed by hand (`/api/import/categories`). */
export interface RuleSuggestion {
	/** The row it was offered for: accepting it sends `{ owner, id }`. */
	id: string;
	merchant: string;
	match: string;
	direction: 'in' | 'out';
	category: string;
	file: string;
}

export interface CategorizeResult {
	changed: number;
	committed: number | null;
	suggestions: RuleSuggestion[];
	unoffered: string | null;
}

export interface DiscardResult {
	owner: string;
	discarded: number;
}

/** Income, spending and what was saved over a span (src/scrooge/savings.py `Totals`). */
export interface Saved {
	income: Amount;
	spent: Amount;
	saved: Amount;
	/** What was saved in percent of income; null when next to nothing came in. */
	rate: Amount | null;
	/** The share of income from work, in percent. */
	from_work: Amount | null;
	/** The income from work, the salary. */
	work: Amount;
	/** What was saved in percent of salary; null when next to nothing came from work. */
	rate_salary: Amount | null;
}

export interface CashFlowPeriod extends Saved {
	/** `2026-09`, `2026-Q3`, `2026`, as the API names it. */
	name: string;
	first: string;
	last: string;
	/** The savings rate of the twelve months ending with it. */
	rate_12: Amount | null;
	/** The same, on the salary of those twelve months. */
	rate_salary_12: Amount | null;
	/** Spent in each of `CashFlowReport.parts`. */
	spent_by: Record<string, Amount>;
	/** Earned in each income group (Work, Investments, Other). */
	earned_by: Record<string, Amount>;
}

export interface CashFlowReport {
	currency: string;
	totals: Saved | null;
	/** The same range a year earlier, when it is known. */
	year_before: Saved | null;
	periods: CashFlowPeriod[];
	/** What the bars stack: the largest categories, then "Others" and "Paid back". */
	parts: string[];
	/** The calendar months the range touches. */
	months: number;
	/** What the other person paid back, taken off what was spent. */
	paid_back: Amount;
	categories: {
		name: string;
		count: number;
		spent: Amount;
		share: Amount | null;
		monthly: Amount;
		/** The median month of the twelve before the range. */
		usual: Amount | null;
		year_before: Amount | null;
		leaves: { name: string; count: number; spent: Amount }[];
	}[];
	merchants: {
		name: string;
		category: string;
		count: number;
		spent: Amount;
		first: string;
		last: string;
	}[];
	other_merchants: { count: number; spent: Amount };
	sources: {
		group: string;
		name: string;
		count: number;
		total: Amount;
		monthly: Amount;
		/** The median month of the twelve before the range. */
		usual: Amount | null;
		year_before: Amount | null;
	}[];
	through: string | null;
	/** Who paid what the household spent; null for one person, or with only one. */
	paid_by: PaidBy | null;
}

/** Who paid what the household spent over a range (src/scrooge/paidby.py `PaidBy`). */
export interface PaidBy {
	spent: Amount;
	/** Everyone with statements committed, by name; `share` in percent of `spent`, whole and
	 * shared out so that the people add up to 100. `settled`: what they spent, and sent the
	 * others, less what the others sent them. */
	people: {
		name: string;
		spent: Amount;
		share: Amount | null;
		settled: Amount;
		settled_share: Amount | null;
	}[];
	/** Each top-level category, the largest first, and what each person spent on it. */
	categories: { name: string; spent: Amount; by: Record<string, Amount> }[];
	/** The net of what two people paid each other over the range, `amount` above zero. */
	moves: { sender: string; receiver: string; amount: Amount }[];
}

/** One range offered by `/api/cashflow` and `/api/income`. */
export interface OfferedRange {
	key: string;
	label: string;
	from: string;
	to: string;
	/** The period it is (`lib/period.ts`), empty for a year of its own. */
	range: string;
}

export interface CashFlow {
	report: CashFlowReport | null;
	/** The range shown: `last` null means up to the last day committed. */
	first: string | null;
	last: string | null;
	by: 'week' | 'month' | 'quarter' | 'year';
	/** The ranges offered, as `from` and `to` take them. */
	ranges: OfferedRange[];
	errors: string[];
}

export type CompareAlign = 'ytd' | 'full';

export interface CompareMonthPoint {
	/** 1..12 calendar month number. */
	month: number;
	income: Amount;
	/** Net spent after paid back. */
	spent: Amount;
	saved: Amount;
	cum_income: Amount;
	cum_spent: Amount;
	cum_saved: Amount;
}

export interface CompareYear {
	year: number;
	first: Day;
	last: Day;
	months: number;
	partial: boolean;
	totals: Saved;
	paid_back: Amount;
	/** Income totals by group (`Work`, `Investments`, `Other`). */
	income_groups: Record<string, Amount>;
	monthly: CompareMonthPoint[];
}

export interface CompareCell {
	amount: Amount;
	count: number;
}

export interface CompareIncomeSource {
	group: string;
	key: string;
	name: string;
	/** Per-year cell keyed by 4-digit year string. */
	years: Record<string, CompareCell>;
}

export interface CompareSpendingLeaf {
	key: string;
	name: string;
	years: Record<string, CompareCell>;
}

export interface CompareSpendingCategory {
	key: string;
	name: string;
	years: Record<string, CompareCell>;
	leaves: CompareSpendingLeaf[];
}

export interface CompareCutoff {
	month: number;
	day: number;
}

export interface CashFlowCompareReport {
	currency: string;
	align: CompareAlign;
	default_align: CompareAlign;
	through: Day | null;
	cutoff: CompareCutoff | null;
	years: CompareYear[];
	income_sources: CompareIncomeSource[];
	spending_categories: CompareSpendingCategory[];
}

export interface CashFlowCompareResponse {
	compare: CashFlowCompareReport | null;
	errors: string[];
}

/** What was paid, and withheld, over a range or in a month (src/scrooge/payouts.py `Paid`).
 * Tax withheld is negative, as stored. */
export interface Payout {
	dividends: Amount;
	interest: Amount;
	tax: Amount;
}

/** What one holding, or one account's rows that name none, paid (payouts.py `Holding`). */
export interface PayingHolding extends Payout {
	/** The counterparty the rows are grouped by, or the account's name. */
	key: string;
	name: string;
	/** As the instruments (and the logos) have it; null when no instrument has it. */
	symbol: string | null;
	/** Instrument kind as stored (`etf`, `stock`, `fund`, `bill`, `bond`); null when none matches. */
	type: string | null;
	/** When a bill or bond is repaid; null otherwise. */
	maturity: Day | null;
	/** The account, for rows that name nothing; else null. */
	account: string | null;
	/** Whose the account is, when two people have an account of its name and it is named
	 * after them; else null. */
	owner: string | null;
	count: number;
	last: Day;
}

/** What investments paid over a range (wire.py `payouts_report`). */
export interface PayoutsReport {
	currency: string;
	/** The range shown; null when nothing is committed. */
	first: Day | null;
	last: Day | null;
	through: Day | null;
	totals: Payout & { net: Amount };
	/** The same months a year earlier; null when they are not all known. */
	year_before: (Payout & { net: Amount }) | null;
	/** The twelve months up to `through`, whatever the range. */
	trailing: Payout & { net: Amount };
	months: (Payout & { month: string })[];
	holdings: PayingHolding[];
}

/** `/api/income`: what investments paid, and the ranges offered. `errors` names each currency
 * whose rows were left out for want of a rate. */
export interface InvestmentIncome {
	income: PayoutsReport;
	logos: Record<string, string>;
	ranges: OfferedRange[];
	errors: string[];
}

/** What investment accounts did over a range (src/scrooge/performance.py `Measured`). */
export interface Measured {
	/** Worth at the end of the day before the range. */
	start: Amount;
	end: Amount;
	/** Money put in, less what was taken out. */
	net_flows: Amount;
	/** The change that is not money put in or taken out. */
	gain: Amount;
	/** Time-weighted, in percent over the range; null when nothing was invested. */
	twr: Amount | null;
	/** Money-weighted, in percent; null when there is no such rate. */
	mwr: Amount | null;
	/** `mwr` is a rate a year (a range of a year or more); else it is over the range. */
	mwr_a_year: boolean;
	/** The first day `twr` counts, when it is after the range's first; else null. */
	twr_since: Day | null;
}

/** One broker's accounts of one person, in every currency together. */
export interface MeasuredAccount extends Measured {
	owner: string;
	name: string;
	accounts: string[];
}

/** One day of the chart: what the accounts were worth, and the start value with what had been
 * put in since. Daily, or weekly over a long range; the first is the day before the range. */
export interface InvestedDay {
	day: Day;
	value: Amount;
	invested: Amount;
	/** The line of each of `PerformanceReport.benchmarks`, in its order: what the money put in
	 * would be worth in it. */
	benchmarks: Amount[];
	/** Cumulative time-weighted return in percent on this day; null before TWR starts counting. */
	twr: Amount | null;
	/** Cumulative time-weighted return in percent of each benchmark, in `benchmarks` order. */
	benchmark_returns: (Amount | null)[];
}

export type BaselineKind = 'asset' | 'portfolio' | 'custom';

export interface BaselineOption {
	key: string;
	kind: BaselineKind;
	symbols: string[];
}

export interface PortfolioBaseline {
	key: string;
	kind: BaselineKind;
	return: Amount;
	gain: Amount;
	end: Amount;
	values: Amount[];
	returns: (Amount | null)[];
}

/** What holding a baseline returned in percent, over the days the time-weighted return
 * counts, in the currency asked for, with dividends reinvested (src/scrooge/benchmark.py). */
export interface BenchmarkReturn {
	symbol: string;
	return: Amount;
}

export interface PerformanceReport {
	currency: string;
	range: string;
	/** The range's first and last day; null when there is no investment account or no overlap. */
	first: Day | null;
	last: Day | null;
	/** Full investment history bounds, even when the selected range has no overlap. */
	history_first: Day | null;
	history_last: Day | null;
	totals: Measured | null;
	series: InvestedDay[];
	accounts: MeasuredAccount[];
	/** The benchmarks of the config that have the closes and rates they need. */
	benchmarks: BenchmarkReturn[];
	/** Benchmarks of the config without the closes or rate they need over this range. */
	missing_benchmarks: string[];
	available_baselines: BaselineOption[];
}

/** What `/api/prices` stored, and any symbols or currencies it could not fetch. */
export interface PricesFetched {
	closes: number;
	rates: number;
	splits: number;
	dividends: number;
	errors: string[];
}

/** What `/api/logos/fetch` stored, could not find, or errored on. */
export interface LogosFetched {
	logos: Record<string, string>;
	fetched: string[];
	not_found: string[];
	errors: string[];
}

/** `/api/performance`. `errors` names each currency whose accounts were left out for want of a
 * rate, and those accounts. */
export interface InvestmentPerformance {
	performance: PerformanceReport;
	errors: string[];
}

export type PortfolioAccountKind = 'investment' | 'pillar3a' | 'bank' | 'pillar2' | 'card';

export interface PortfolioSubAccountChoice {
	key: string;
	name: string;
	currency: string | null;
	included: boolean;
}

export interface PortfolioAccountChoice {
	key: string;
	owner: string;
	name: string;
	accounts: string[];
	kind: PortfolioAccountKind;
	default_included: boolean;
	included: boolean;
	sub_accounts?: PortfolioSubAccountChoice[];
}

export type PortfolioSliceKind =
	'account' | 'holding' | 'bills' | 'trading' | 'interest' | 'fees' | 'cash' | 'others';

export interface PortfolioSlice {
	key: string;
	kind: PortfolioSliceKind;
	name: string;
	symbol: string | null;
	asset: string | null;
	currency: string | null;
	owner: string | null;
	gain: Amount;
	twr: Amount | null;
	twr_since: Day | null;
	values: Amount[];
	returns: (Amount | null)[];
	/** Cumulative percentage points of the portfolio's TWR, day by day: a breakdown's add up to it. */
	contributions: Amount[];
}

export interface PortfolioPerformanceReport {
	currency: string;
	range: string;
	first: Day | null;
	base: Day | null;
	last: Day | null;
	through: Day | null;
	history_first: Day | null;
	history_last: Day | null;
	accounts: PortfolioAccountChoice[];
	totals: Measured | null;
	values: Amount[];
	returns: (Amount | null)[];
	series: InvestedDay[];
	by_account: PortfolioSlice[];
	by_holding: PortfolioSlice[];
	baselines: PortfolioBaseline[];
	missing_baselines: string[];
	available_baselines: BaselineOption[];
	notes: string[];
}

export interface PortfolioPerformanceResponse {
	performance: PortfolioPerformanceReport;
	errors: string[];
}

/** Net worth at a month's end in one currency, and how it moved since the month before, less
 * what accounts brought when they came into view (src/scrooge/networth.py `Figure`). */
export interface MonthEndFigure {
	total: Amount;
	/** Null for the first month: nothing before it. */
	change: Amount | null;
	/** In percent of the month before; null unless that was above zero. */
	percent: Amount | null;
	/** What of `total` can be reached, and what is frozen: the pensions and the accounts the
	 * config names `frozen`. */
	liquid: Amount;
	frozen: Amount;
	/** What accounts held when they were first counted within the month, left out of `change`:
	 * the two add up to the difference of the totals. Null with `change`. */
	arrived: Amount | null;
}

/** The last day of one month there is, and net worth on it by currency. */
export interface MonthEnd {
	/** `2026-10`. */
	month: string;
	day: Day;
	/** The month is not over: `day` is the last day there is. */
	partial: boolean;
	values: Record<string, MonthEndFigure>;
}

export interface NetWorthMonths {
	/** The table's currencies, in the order of the config. */
	currencies: string[];
	/** Newest first. */
	months: MonthEnd[];
	errors: string[];
}

/** A payment that comes back at a steady pace, as paid (positive). */
export interface RecurringPayment {
	/** Its first payment's id: two can have the same name, never the same id. */
	id: string;
	/** Who was paid, as the cash flow names them and the `merchant` filter reads them. */
	name: string;
	owner: string;
	account: string;
	/** Localized category label of the latest payment, or null when uncategorized. */
	category: string | null;
	every: 'monthly' | 'yearly';
	amount: Amount;
	currency: string;
	/** What the payment before the latest was, when the price changed between the two. */
	previous: Amount | null;
	count: number;
	first: string;
	last: string;
	next: string;
	/** The latest amount over a month, in `Recurring.currency`; null when a rate is missing. */
	monthly: Amount | null;
	/** The latest payment amount in `Recurring.currency`; null when a rate is missing. */
	converted?: Amount | null;
	/** Whether the `merchant` filter, with `account` and `owner`, lists its rows and no other
	 * payee's: the line opens them only then. */
	alone: boolean;
}

/** A detected recurring payment that was manually dismissed as not recurring. */
export interface DismissedRecurring {
	id: string;
	name: string;
	owner: string;
	account: string;
	every: 'monthly' | 'yearly';
	dismissed_at: Day;
}

export interface Recurring {
	currency: string;
	/** The last day of the statements, the day the list is as of. */
	through: string | null;
	/** What the active ones cost a month; null when a rate is missing. */
	monthly: Amount | null;
	active: RecurringPayment[];
	ended: RecurringPayment[];
	dismissed: DismissedRecurring[];
	errors: string[];
}

export type ContextSort = 'latest' | 'largest';

/** Period totals and comparisons for a range-scoped `/api/transactions/context` response. */
export interface ContextPeriod {
	first: Day;
	last: Day;
	total: Amount;
	count: number;
	monthly: Amount;
	/** Median of the 12 months preceding `first`; null when not all known. */
	usual: Amount | null;
	/** Same date span a year earlier; null when not all known. */
	year_before: Amount | null;
}

/** One subcategory (leaf) breakdown entry inside a range-scoped parent category context. */
export interface ContextLeaf {
	key: string;
	name: string;
	count: number;
	amount: Amount;
}

/** One category, merchant or account over time (`/api/transactions/context`). */
export interface TransactionsContext {
	kind: 'category' | 'merchant' | 'account';
	/** Canonical category key when `kind === 'category'`; null otherwise. */
	key?: string | null;
	name: string;
	currency: string;
	/** The amounts are money earned (a category of income), not money spent. */
	earned: boolean;
	/** The amounts are an account's net flow: money moved in less money moved out, not what
	 * the money earned or cost (dividends, interest, fees); above nothing, money put aside. */
	net: boolean;
	/** True when this category key exists on both expenses and income (excluding investing). */
	dual_side?: boolean;
	/** Resolved active period bounds when range-scoped; null when unscoped. */
	range_first?: Day | null;
	range_last?: Day | null;
	/** Period summary when range-scoped for a category or merchant; null when unscoped. */
	period?: ContextPeriod | null;
	/** Period-scoped subcategories for a parent category; null when empty or self-leaf only. */
	leaves?: ContextLeaf[] | null;
	/** Monthly history bars (24 months, or covering the selected span), oldest first; none when
	 * nothing is committed or a rate is missing. */
	months: { month: string; amount: Amount }[];
	/** The median of the twelve months before the last; null when they are not all known. */
	usual: Amount | null;
	this_month: Amount | null;
	through: Day | null;
	/** The last month shown is not over in the statements committed. */
	partial: boolean;
	/** For a category: where most was spent (or earned from) over the chart window or period. */
	merchants: { name: string; amount: Amount; count: number }[] | null;
	/** For an account: what it holds now. */
	balance: Amount | null;
	/** Matching committed transactions for a merchant, or for a range-scoped category. */
	transactions?: Transaction[] | null;
	/** Total matching committed transactions in the active scope. */
	total_transactions?: number | null;
	errors: string[];
}

/** A merchant money was spent at, as the merchant filter names them
 * (`/api/transactions/merchants`). */
export interface KnownMerchant {
	name: string;
	/** Over the twelve months up to the last day committed, a refund lowering it. */
	spent: Amount;
	/** Rows over those twelve months. */
	count: number;
	/** The day of its last row, whenever it was. */
	last: Day;
}

export interface KnownMerchants {
	currency: string;
	/** The first day of the twelve months; null when nothing is committed. */
	since: Day | null;
	through: Day | null;
	/** Those spent at in the twelve months first, the largest first; then the others, the
	 * latest first. As many as the chip lists at once. */
	merchants: KnownMerchant[];
	/** The names of the rest, in the same order: typing still finds them. */
	others: string[];
	errors: string[];
}

/** A file of rules: a person's own, tried first, or one everybody shares. */
export interface RulesFile {
	key: string;
	owner: string | null;
}

/** One rule of `/api/settings/rules`: where it is, and how many committed rows it matches. */
export interface Rule {
	file: string;
	owner: string | null;
	/** From 1, in its file. */
	position: number;
	match: string;
	category: string;
	/** `in`, `out`, or empty for both. */
	direction: '' | 'in' | 'out';
	account: string;
	/** Optional `Kind` override (`expense`, `income`, `transfer`, …), or null to keep statement kind. */
	kind: string | null;
	/** Committed rows it would match on its own, whatever rule before it takes them first;
	 * null when its pattern is none. */
	matches: number | null;
	/** What a change of it sends back: its lines as shown. */
	version: string;
	/** Why it cannot be changed here; null when it can. */
	fixed: string | null;
	/** False when time ran out before it was counted: `matches` is null then. */
	counted: boolean;
}

export interface SettingsRules {
	people: string[];
	files: RulesFile[];
	rules: Rule[];
	/** The categories a rule can give. */
	leaves: Headed[];
	/** Known booked accounts and configured account labels for rule scoping. */
	accounts: string[];
	/** Valid `Kind` enum values for optional rule kind overrides. */
	kinds: string[];
	/** Whether this app can change them: not on a copy, nor without a place for rules. */
	editable: boolean;
	errors: string[];
}

/** What a pattern tried on the committed rows matches; nothing is saved. */
export interface PatternTest {
	count: number;
	/** The newest of them. */
	rows: Transaction[];
	errors: string[];
}

/** Counterparty regex test result against committed rows and optional sample text. */
export interface CounterpartyPatternTest extends PatternTest {
	sample_matched: boolean | null;
}

export interface ListedCategory {
	name: string;
	side: CategorySide;
	/** The top-level category of an expense. */
	parent: string | null;
	built_in: boolean;
	/** Committed rows that carry it. */
	rows: number;
}

export interface SettingsCategories {
	categories: ListedCategory[];
	/** What a new expense category can go under. */
	groups: string[];
	/** Built-in expense groups that cannot be renamed or merged away. */
	system_groups?: string[];
	/** What the config gives rows no rule matches: it is not renamed, merged away or removed. */
	unmatched: string | null;
	editable: boolean;
	unmatched_editable: boolean;
	errors: string[];
}

export interface ListedAccount {
	name: string;
	source: string | null;
	label: string | null;
	parts: string[];
	closed: Day | null;
}

export interface ListedPerson {
	name: string;
	patterns: string[];
	committed: number;
	staged: number;
	configured: boolean;
	accounts: ListedAccount[];
}

export interface SettingsPeople {
	people: ListedPerson[];
	default_owner: string | null;
	editable: boolean;
	errors: string[];
}

export interface SettingsCurrencies {
	currency: string;
	currencies: string[];
	table_currencies: string[];
	language: Language;
	languages: Language[];
	editable: boolean;
	errors: string[];
}

export interface ListedLogoInstrument {
	symbol: string;
	name: string;
	asset: string;
	currencies: string[];
}

export interface SettingsLogos {
	instruments: ListedLogoInstrument[];
	logos: Record<string, string>;
	editable: boolean;
	errors: string[];
}

export interface AccountLabelEntry {
	account_id: string;
	label: string;
}

export interface FrozenAccountEntry {
	account: string;
	owner: string | null;
}

export interface BookedAccountInfo {
	owner: string;
	name: string;
	kind: string;
	currency: string | null;
	source: string | null;
	label: string | null;
	closed: Day | null;
	always_frozen: boolean;
}

export interface KnownAccountIdInfo {
	account_id: string;
	owner: string;
	source: string;
	label: string;
}

export interface SettingsAccounts {
	labels: AccountLabelEntry[];
	frozen: FrozenAccountEntry[];
	frozen_notes: string[];
	accounts: BookedAccountInfo[];
	account_ids: KnownAccountIdInfo[];
	owners: string[];
	editable: boolean;
	errors: string[];
}

export interface SettingsBenchmarks {
	benchmarks: string[];
	defaults: string[];
	configured: boolean;
	presets: BaselineOption[];
	editable: boolean;
	errors: string[];
}

export type InstrumentTab = 'ETFs' | 'Stocks' | 'Bonds';

export interface InstrumentConfigEntry {
	symbol: string;
	tab: InstrumentTab | null;
	ticker: string | null;
	maturity: Day | null;
	price_symbol: string | null;
	unpriced: boolean;
}

export interface KnownInstrumentInfo {
	symbol: string;
	name: string;
	kind: string;
	currencies: string[];
	price_symbol: string | null;
	maturity: Day | null;
}

export type ManualCostStatus = 'held' | 'closed' | 'hidden';

export interface ManualCostEntry {
	owner: string;
	account: string;
	symbol: string;
	name: string;
	ticker: string | null;
	kind: string;
	currency: string;
	cost: Amount;
	date: Day | null;
	note: string;
	status: ManualCostStatus;
	quantity: Amount | null;
	scope?: CostScope;
	opening_quantity?: Amount | null;
	has_trades?: boolean;
}

export interface SettingsInstruments {
	entries: InstrumentConfigEntry[];
	known: KnownInstrumentInfo[];
	costs: ManualCostEntry[];
	tabs: InstrumentTab[];
	editable: boolean;
	errors: string[];
}

export interface SystemCheck {
	name: string;
	said: string;
	problems: string[];
	advice: string;
	ok: boolean;
}

export interface SystemBackup {
	filename: string;
	/** UTC ISO-8601 timestamp (`YYYY-MM-DDTHH:MM:SSZ`). */
	created_at: string;
	size_bytes: number;
}

export interface SystemBackupRetention {
	daily: number;
	weekly: number;
	monthly: number;
}

export interface SettingsSystem {
	checks: SystemCheck[];
	prices: PriceFreshness;
	market_data: PricesStatus;
	backups: SystemBackup[];
	retention: SystemBackupRetention;
	read_only: boolean;
	can_backup: boolean;
	can_download: boolean;
	errors: string[];
}

export interface SystemBackupResult {
	backup: SystemBackup;
	pruned: number;
	damage: string[];
	errors: string[];
}

/** What investing cost, above zero: a refund lowers it (src/scrooge/costs.py `Cost`). */
export interface Cost {
	commissions: Amount;
	/** Withheld from what investments paid. */
	tax: Amount;
	/** Margin debit interest charged on broker accounts. */
	interest: Amount;
	total: Amount;
}

/** What investing cost each calendar year, every year together and account by account
 * (src/scrooge/costs.py `Costs`). `tax_share` is the tax in percent of `paid`, the dividends
 * and interest before tax; null when nothing was paid. */
export interface CostsReport {
	currency: string;
	through: Day | null;
	/** Oldest first; `whole` is false for the year counted so far, up to `last`. */
	years: CostYear[];
	totals: Cost & { paid: Amount; tax_share: Amount | null };
	/** What cost the most first; `name` has the owner after it when two people have one of it.
	 * `broker`: a broker's account, whose commissions count; of any other only the tax does. */
	accounts: (Cost & { owner: string; account: string; name: string; broker: boolean })[];
}

export type CostYear = Cost & {
	year: number;
	paid: Amount;
	tax_share: Amount | null;
	last: Day;
	whole: boolean;
};

export interface InvestmentCosts {
	costs: CostsReport;
	errors: string[];
}

/** What one pension did from the end of `since` to the last day (src/scrooge/pensions.py
 * `Change`). */
export interface PensionChange {
	/** The day whose end the change is measured from. */
	since: Day;
	/** The range's last day: `PensionsReport.day`, or a past year's New Year's Eve. */
	until: Day;
	/** Worth at the end of `since`; null when nothing was known of it then (a pension fund
	 * before its first certificate). */
	start: Amount | null;
	/** Worth at the end of `until`. */
	end: Amount;
	/** Money paid in, less what was taken out; null for Pillar 2, whose certificates do not
	 * tell it apart from the interest credited. */
	paid_in: Amount | null;
	/** Time-weighted, in percent over the range; null for Pillar 2, or nothing invested. */
	twr: Amount | null;
	/** Money-weighted, in percent: a year when `mwr_a_year`, else over the range. */
	mwr: Amount | null;
	mwr_a_year: boolean;
	/** The first day `twr` counts, when after the range's first; else null. */
	twr_since: Day | null;
}

/** One pension account of one person: a pension fund (`Pillar 2`) or a 3a portfolio. */
export interface Pension {
	owner: string;
	account: string;
	pillar: 'Pillar 2' | 'Pillar 3a';
	/** Of a 3a portfolio, its fund units and its cash together. */
	value: Amount;
	/** Pillar 3a: what of `value` is not invested in fund units; null for Pillar 2. */
	cash: Amount | null;
	/** Pillar 2: the day of the figure it is carried at, and whether that was typed rather than
	 * read from a certificate; null and false for Pillar 3a. */
	stated: Day | null;
	typed: boolean;
	/** Over each range of the investments time picker (`1m`, `6m`, `ytd`, `1y`, `all`) and each
	 * calendar year the history reaches into, keyed as its `range`. */
	changes: Partial<Record<Range, PensionChange>>;
}

export interface PensionsReport {
	currency: string;
	/** The last day net worth is known for; null when nothing is committed. */
	day: Day | null;
	pensions: Pension[];
}

/** `/api/pensions`. `errors` names each currency whose pensions were left out for want of a
 * rate. */
export interface InvestmentPensions {
	pensions: PensionsReport;
	errors: string[];
}

/** Daily total broker margin debt in the display currency (src/scrooge/debt.py `DailyPoint`). */
export interface DebtDailyPoint {
	day: Day;
	debt: Amount;
}

/** Monthly gross broker debit interest paid in the display currency. */
export interface DebtMonthlyInterest {
	/** `YYYY-MM`. */
	month: string;
	interest: Amount;
}

/** Margin debt and debit interest for one `(owner, account, currency)` sub-account. */
export interface AccountDebt {
	owner: string;
	account: string;
	currency: string;
	current_debt_native: Amount;
	current_debt: Amount;
	interest_native: Amount;
	interest: Amount;
	/** Effective annualized rate in percent (native currency); null when debt-days <= 0. */
	apr: Amount | null;
	/** True when APR fell back to trailing 12M because the active range is shorter than 60 days. */
	apr_trailing: boolean;
}

/** Broker margin debt, leverage, gross debit interest, and effective APR (`wire.debt_report`). */
export interface DebtReport {
	currency: string;
	range: string;
	first: Day | null;
	last: Day | null;
	/** True when there is broker debt or debit interest in range or trailing 12M. */
	active: boolean;
	current_debt: Amount;
	gross_securities: Amount;
	net_broker_cash: Amount;
	net_broker_equity: Amount;
	/** Loan-to-value (`current_debt / gross_securities`) in percent; null when securities <= 0. */
	ltv: Amount | null;
	/** Gross securities / net broker equity ratio; null when securities or equity <= 0. */
	leverage: Amount | null;
	interest_paid: Amount;
	interest_trailing_12m: Amount;
	/** Blended display-currency effective APR in percent; null when debt-days <= 0. */
	apr: Amount | null;
	/** True when APR fell back to trailing 12M due to short-range billing lag. */
	apr_trailing: boolean;
	daily: DebtDailyPoint[];
	months: DebtMonthlyInterest[];
	accounts: AccountDebt[];
}

/** `/api/debt`. `errors` names each currency whose sub-accounts were left out for want of a rate. */
export interface InvestmentDebt {
	debt: DebtReport;
	errors: string[];
}
