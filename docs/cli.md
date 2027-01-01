# Scrooge CLI & YAML Reference

Day-to-day workflows — importing statements, categorizing merchants, typing manual balances and positions, managing rules and categories, refreshing prices, checking setup health, and taking verified backups — all live in the web UI (see [README.md](../README.md)).

This reference documents the **command-line interface** (host/container bootstrap, operations, scripting, and terminal equivalents of browser workflows) and the **hand-edited YAML files** in `users/<name>/`. Every command accepts `--help`.

---

## Setup resolution & shared flags

Run local commands with `./uv run --no-dev scrooge <command>` (plain `uv run` installs development tools). Inside Docker Compose, prefix commands with `docker compose exec scrooge scrooge <command>` (paths are inside the container under `/data`; see [deploy/README.md](../deploy/README.md)).

Scrooge resolves its configuration in this order:

1. `--config <path>`
2. `scrooge.yaml` in the current working directory
3. `users/<name>/scrooge.yaml` named by `--user <name>` or `$SCROOGE_USER`
4. The only setup under `users/` (if there is exactly one)

Relative paths in `scrooge.yaml` are resolved against the **current working directory** (normally the folder containing `users/`). If a database or rules file does not exist there, Scrooge refuses to proceed instead of creating an empty file. Only `scrooge init` creates a new database.

| Shared flag | Scope | Description |
| --- | --- | --- |
| `--config <path>` | All commands (except `init`, `password`) | Path to `scrooge.yaml`. |
| `--user <name>` | All commands (except `init`, `password`) | Select `users/<name>/scrooge.yaml` (fallback: `$SCROOGE_USER`). |
| `--db <path>` | Database commands | Override `database` in `scrooge.yaml`. |
| `--owner <name>` | Single-person commands | Override default `owner` in `scrooge.yaml`. |
| `--rules <path>` | `import`, `serve`, `position`, `doctor`, `migrate-files` | Rules file(s), repeatable, first match wins (default: `rules` in config or `rules.yaml`). |
| `--instruments <path>` | `import`, `serve`, `position`, `prices`, `logo`, `doctor` | Instruments file (default: `instruments` in config or `instruments.yaml`). |

> **Automatic migrations & pre-operation copies**: Every write-capable command (except `doctor`, `backup`, `migrate --dry-run`, and a read-only `serve`) brings an older database schema up to date automatically, writing a pre-migration snapshot to `backups/` first. Pre-operation copies (`scrooge-YYYYMMDDTHHMMSS.db`) are pruned to the newest 10 after success.

---

## Bootstrap & host operations

These commands bootstrap a setup, manage host/container networking and authentication, test schema upgrades, maintain legacy files, or publish read-only replicas.

### `scrooge init`

Create a new setup under `users/<name>/` (starter `scrooge.yaml`, `rules.yaml`, `categories.yaml`, `instruments.yaml`, `statements/`, and an empty `scrooge.db`). Existing files are kept untouched.

```sh
scrooge init                  # interactive local setup (binds to 127.0.0.1)
scrooge init --container      # interactive Docker setup (0.0.0.0, hostnames, scrypt password)
scrooge init --db <path>      # create an empty database alone for a hand-written config
```

### `scrooge serve`

Start the web UI (default `http://127.0.0.1:8765`, loopback only, no password required).

```sh
scrooge serve [--port 8765] [--rules <path>...] [--instruments <path>]
```

- Serving on any address other than loopback requires a `serve` section in `scrooge.yaml` with `host`, `names`, and a scrypt `password` digest from `scrooge password`. There is no CLI flag to override binding or disable auth.
- When `serve.read_only: true` is set, Scrooge never creates, migrates, or writes the database; missing databases or mismatched schema versions are refused; mutating HTTP `POST` endpoints return `403` (`/api/import` returns `404`), and on the CLI only `serve`, `query`, and `statements` are permitted.

### `scrooge password`

Prompt for a password (hidden input, minimum length enforced) and print its scrypt digest line for `serve.password` in `scrooge.yaml`. Requires no config or database.

```sh
scrooge password
```

### `scrooge migrate`

Bring the database up to the current version's schema, or test pending migrations safely on a temporary copy before upgrading.

```sh
scrooge migrate --dry-run     # copy DB to temp dir, run migrations, verify integrity, leave DB untouched
scrooge migrate               # apply pending migrations (snapshot saved to backups/ first)
```

`--dry-run` exits `1` if any migration fails or integrity checks fail on the migrated copy.

### `scrooge migrate-files`

Rewrite legacy pre-2026-11-24 YAML files that use Italian category names (`Spesa`) or `uscite`/`entrate` keys in `categories.yaml` to current canonical names. Needs no database.

```sh
scrooge migrate-files         # preview changes without modifying files
scrooge migrate-files --write # apply changes; saves <file>.before-migrate-files backups
```

Comments, ordering, and quoting are preserved.

### `scrooge publish`

Snapshot the database locally and atomically replace `scrooge.db` in a mounted folder used by a read-only replica (`serve: {read_only: true}`). Only the database is copied — config, statements, backups, and rules stay on the primary machine.

```sh
scrooge publish [/path/to/mounted/share]   # defaults to `publish` in scrooge.yaml
```

The destination folder must already exist (prevents writing into an unmounted share path).

### `scrooge keep`

Archive raw statement files (or `.zip` archives / folders) into `originals/` next to the database for statements imported before `originals/` tracking existed, and report any statements still missing an original.

```sh
scrooge keep <path>...
```

---

## Automation & scripting commands

These capabilities are also available in the browser (**Settings → System** and **Transactions**), and are exposed on the CLI for scheduled jobs, container services, and terminal scripting.

### `scrooge prices`

Fetches missing daily closes, stock splits, FX rates, and configured benchmark closes from Yahoo Finance through `scrooge.prices` (Scrooge's single network boundary) and stores them permanently in SQLite (already-stored days are never refetched).

```sh
scrooge prices [--through YYYY-MM-DD] [--instruments <path>]
```

Run daily after market close (handled automatically by the `prices` service in Docker Compose, or on demand from the web UI).

### `scrooge doctor`

Inspect the database and YAML files **without** modifying or migrating anything: checks schema version, SQLite `quick_check` and foreign keys, rules files (shared + per-owner), `categories.yaml`, `unmatched`, `instruments.yaml`, missing `originals/`, and stale prices/FX rates. Exits `1` if any problem is found.

```sh
scrooge doctor [--rules <path>...] [--instruments <path>]
```

### `scrooge backup`

Create a consistent live snapshot using SQLite's backup API into `backups/<db>-backup-YYYYMMDDTHHMMSSZ.db` (written via a hidden `.part` file and atomically renamed), verify the copy with integrity checks, and prune older scheduled backups to keep:

- the newest backup of each of the last **7 days**
- the newest backup of each of the last **8 weeks**
- the newest backup of each of the last **12 months**

Pre-operation snapshots (`scrooge-YYYYMMDDTHHMMSS.db`) and unrelated files are never deleted by `backup`. If verification fails, the damaged copy is kept for inspection, nothing is pruned, and the command exits `1`.

```sh
scrooge backup
```

### `scrooge query`

Search committed transactions across both people (or one owner) and print totals per native currency (never converted). An unknown owner, account, or category name raises an error rather than returning empty output.

```sh
scrooge query [options]
```

| Flag | Description |
| --- | --- |
| `--from <span\|date>` | Start bound: `YYYY`, `YYYY-MM`, or `YYYY-MM-DD`. |
| `--to <span\|date>` | Inclusive end bound: `YYYY`, `YYYY-MM`, or `YYYY-MM-DD`. |
| `--booking` | Filter and group by `booking_date` instead of occurrence `date`. |
| `--owner <name>` | Restrict to one person (default: household). |
| `--account <name>` | Restrict to one account by display name. |
| `--category <name>` | Leaf category or top-level group (includes all its leaves). |
| `--kind <kind>` | One of `expense`, `income`, `transfer`, `fx`, `trading`, `commission`, `interest`, `dividend`, `tax`, `security_trade`, `internal`. |
| `--min <amount>` | Minimum transaction amount. |
| `--max <amount>` | Maximum transaction amount. |
| `--text <query>` | Substring match against counterparty or description. |
| `--summary` | Print totals only, without listing individual rows. |

Example:

```sh
scrooge query --from 2026-09 --to 2026-09 --category Groceries --summary
```

---

## CLI equivalents of browser workflows

Everything below can also be done directly in the web UI (**Import**, **Accounts**, **Investments**, and **Settings**).

### Importing & staging (`import`, `commit`, `statements`, `uncommit`, `discard`)

```sh
scrooge import <path>... [--owner <name>] [--review] [--rules <path>...] [--instruments <path>]
scrooge commit [--owner <name>]
scrooge statements [--owner <name>]
scrooge uncommit <id> [--owner <name>]
scrooge discard <id> [--owner <name>]
```

- **Statement recognition & reconciliation**: `import` accepts individual files, directories (recursively, skipping hidden files), and `.zip` archives (unpacking entries with size/entry caps; never storing the zip itself). A combined IBKR Activity Statement of several accounts is split the same way into one statement per account (`ibkr.csv/U7654321.csv`), each reconciled, kept and named (`account_labels`) on its own; it is refused when its statements do not match the accounts, period and Net Asset Value of its Account Summary. Files are identified strictly by content, never by filename. Already-committed dates stay untouched; new statements stage from the day after the last committed date, while same-day rows wait for the next import. Scanned second-pillar pension certificates (AXA, Servisa) are read via local Tesseract OCR and their extracted figure is printed for verification. A file that fails recognition, ownership, or reconciliation is refused individually without blocking sibling files (`import` exits `1` if any file was refused, `2` if staged rows still need categories, `0` when ready).
- **Interactive review (`--review`)**: Prompts once per unknown merchant and appends rules to `rules.yaml` (or `rules.<owner>.yaml` when naming either household member). Answer with a category number or name fragment; type `+Loans` to create a top-level category or `+Home:Garden` to create a leaf under `Home` (saved to `categories.yaml`).
- **Atomic commit**: `commit` writes all staged statements for an owner in a single SQLite transaction only after every row is categorized, every balance chain connects, holdings reconcile across trades and splits, and every credit-card invoice payment matches a bank card debit within a week.
- **Reversing staged/committed files**: `statements` prints statement IDs (staged first); `uncommit <id>` returns a committed statement to staged status; `discard <id>` deletes a staged statement while keeping its archived copy in `originals/`.

### Typed figures & cost basis (`balance`, `position`, `cost`)

For accounts without statements, pension funds between annual certificates, or exports that omit balances/holdings (such as Charles Schwab Equity Awards), enter point-in-time figures manually. Each typed figure takes effect from its date until the next one.

```sh
# Cash or pension balance (day must be in the past; --remove deletes it)
scrooge balance Sparkasse 2026-01-31 1234.56 EUR
scrooge balance "Pillar 2 AXA" 2026-11-21 60000 CHF
scrooge balance Sparkasse 2026-01-31 --remove

# Security position (valued at daily closes; optional asset tab and inline cost basis)
scrooge position Broker 2026-11-20 ACME 120 USD [--tab Stocks|ETFs] \
  [--cost 14400] [--cost-date 2025-03-15] [--cost-note "Opening lot"]
scrooge position Broker 2026-11-20 ACME --remove

# List, inspect, set, or clear manual cost basis overrides
scrooge cost                                                        # list overrides & missing-cost positions
scrooge cost Broker ACME                                            # show override for one position
scrooge cost Broker ACME 14400 [USD] [--opening] [--per-share] [--date YYYY-MM-DD] [--note "Opening lot"]
scrooge cost Broker ACME [USD] --remove                             # revert to automatic FIFO lots
```

> **Charles Schwab Equity Awards tip**: Export from the first vest onward, keep Schwab's original filename (its date sets the statement period end), then enter one opening `position` and `balance` for the `Schwab` account. Later figures that do not reconcile with intermediate rows are refused. Do not duplicate those shares in another account.

### Account lifecycle (`close`, `quiet`)

- **`close`**: Close an account or pension fund on a past day whose end-of-day balance is zero (or pass `--allow-dust` to allow negligible cash dust worth at most 0.05 CHF with zero securities). Its history stays intact under closed accounts, it is never flagged as behind, and nothing may be booked after that date (later statements repeating the unchanged dust balance are accepted).
- **`quiet`**: Mark an infrequently used account (e.g. a secondary currency pocket or savings pot) as quiet so it is flagged as behind only after 200 days instead of a month, and does not hold back the "statements up to" completeness date.

```sh
scrooge balance "Pillar 2 AXA" 2026-06-30 0 CHF
scrooge close "Pillar 2 AXA" 2026-06-30
scrooge close "IBKR JPY" 2026-09-30 --allow-dust
scrooge close Sparkasse --reopen

scrooge quiet "Revolut USD"
scrooge quiet "Revolut USD" --off
```

### Instrument logos (`logo`)

Store or fetch instrument logos (SVG or PNG, max 256 KiB) inside SQLite keyed by ticker, ISIN, or CUSIP.

```sh
scrooge logo VWCE path/to/vwce.svg [--source "Vanguard"]
scrooge logo VWCE --remove
scrooge logo --fetch [--instruments <path>]          # fetch all missing logos from keyless sources
scrooge logo VWCE --fetch [--instruments <path>]     # refresh one symbol
```

---

## Configuration & YAML reference

All personal YAML files live in `users/<name>/` (git-ignored) and can also be edited safely through **Settings** in the web UI (which preserves comments and formatting and validates atomically before replacing).

### `scrooge.yaml`

```yaml
# Core paths (relative to the folder where scrooge commands run)
database: users/lukas/scrooge.db
rules: [users/lukas/rules.yaml]
instruments: users/lukas/instruments.yaml

# Default owner for single-person CLI commands (--owner overrides this)
owner: Lukas

# Counterparty regex patterns (case-insensitive) identifying each household member.
# Transactions naming the other person are flagged so household views exclude internal transfers.
owners:
  Lukas: {match: ["LUKAS MEIER"]}
  Anna: {match: ["ANNA MEIER", "CH00\\s?0000\\s?0000\\s?0000\\s?0000\\s?0"]}

# Display currency (EUR, CHF, USD, GBP, or JPY; default EUR) and month-end table columns
currency: CHF
currencies: [CHF, USD, EUR]

# Optional fallback category for unmatched expenses/income so statements commit without review.
# Remove this key to review every unknown merchant before committing.
unmatched: Uncategorized

# Custom names for additional accounts at the same broker (account ID) or bank (IBAN), also
# when one combined IBKR statement holds several accounts
account_labels:
  U7654321: "IBKR 2"
  CH0000000000000000000: "Savings"

# Accounts treated as illiquid ("Frozen") alongside Pillar 2 and Pillar 3a (always frozen).
# Bare name applies to both people; {Owner: Account} scopes to one person.
frozen:
  - Rent Deposit
  - {Anna: Savings}

# Yahoo Finance tickers fetched by `scrooge prices` for Investments performance comparisons.
# Omitting uses built-in defaults (VT, VOO, QQQ, URTH, GLD, BIL, BNDW, TLT); [] fetches none.
benchmarks: [VT, VOO, QQQ, URTH, GLD, BIL, BNDW, TLT]

# Shared UI preferences (editable under Settings -> Appearance)
ui:
  currency_display: symbol        # "symbol" (€, $) or "code" (EUR, USD)
  top_bar_selectors: false        # show currency and language pickers in the top navigation bar
  cashflow_salary_metrics: true   # show % of salary lines on Cash Flow overview
  securities_show_options: true   # include option contracts in the Investments Securities card
  investments_compare: [world]    # remembered benchmark preset keys or tickers
  asset_palette: classic          # classic | botanical | nordic | mineral | colorblind | quiet
  asset_colors:                   # optional per-asset swatch overrides (1-8 from asset_palette)
    Stocks: 6

# Web server binding & access control (loopback-only with no password when omitted)
serve:
  host: 0.0.0.0                   # bind address; non-loopback requires `password` and `names`
  names: [localhost, nas.example.ts.net]
  password: scrypt$...            # digest printed by `scrooge password`
  read_only: false                # set true on a display-only replica fed by `scrooge publish`

# Default destination folder for `scrooge publish`
publish: /mnt/nas/scrooge-replica
```

### `rules.yaml` and `rules.<owner>.yaml`

Rules are case-insensitive Python regular expressions searched against `description` and `counterparty`. **First match wins**, so specific rules go above broad patterns.

- `rules.yaml` is shared by the household; `--review` and the Import page append here.
- `rules.<owner>.yaml` (next to the first rules file) is read **before** `rules.yaml` for that person — use it for rows naming either household member, whose meaning depends on whose account they appear on.

Optional fields on each rule:

- `kind`: override the extractor's kind (`expense`, `income`, `transfer`, `fx`, `trading`, `commission`, `interest`, `dividend`, `tax`, `security_trade`, `internal`). Assigning a transfer category automatically turns an expense/income row into a transfer (except rows naming the other household member).
- `account`: restrict the rule to one account display name.
- `direction`: restrict to incoming (`in`) or outgoing (`out`) rows.

```yaml
rules:
  - {match: 'IMMOBILIEN LINDENHOF', category: Rent}
  - {match: 'ACME SWITZERLAND', category: Salary, direction: in}
  - {match: 'FINPENSION', category: Own transfer, kind: transfer, account: 'Migros Bank EUR'}
  - {match: 'KONSUM|FRISCHMARKT', category: Groceries}
```

### `categories.yaml`

Defines the editable two-level expense taxonomy plus income and transfer categories (seeded by `scrooge init` and editable in **Settings → Categories**).

Built-in system categories used for investment, payout, and fee tracking remain fixed and do not need to be listed: **Banking** (`Fees`), **Investments** (`Securities`, `Dividends`, `Interest`, `Trading`, `Withholding tax`), and income (`Salary`, `RSU`).

```yaml
categories:
  expenses:
    Home:
      - Rent
      - Utilities
      - Household
    Food:
      - Groceries
    Dining:
      - Eating out
      - Takeout & delivery
  income:
    - Cashback
    - Refunds
    - Gifts received
  transfer:
    - Revolut top-up
    - IBKR top-up
    - Own transfer
```

### `instruments.yaml`

Supplies instrument metadata that a statement format does not provide (e.g. Tastytrade asset tabs or T-bill maturity dates) and controls market-price symbol resolution. Missing required entries block import and name the ticker/CUSIP.

| Key | Allowed values | Purpose |
| --- | --- | --- |
| `tab` | `ETFs` \| `Stocks` \| `Bonds` | Asset class tab (IBKR sets this automatically; Tastytrade requires it). |
| `ticker` | symbol string | Canonical symbol when a broker renamed a ticker. |
| `maturity` | `YYYY-MM-DD` | T-bill maturity date (keyed by CUSIP) for FIFO interest splitting. |
| `price_symbol` | Yahoo ticker | Yahoo Finance symbol when different from the broker's ticker. |
| `unpriced` | `true` | Skip Yahoo fetches for delisted/unquoted instruments (mutually exclusive with `price_symbol`). |

```yaml
instruments:
  ACME: {tab: Stocks}
  912797ZZ1: {maturity: 2026-12-24}
  OLDW: {ticker: WIDG}
  WIDG: {tab: ETFs, price_symbol: WIDG.DE}
  ACME.RTS: {unpriced: true}
```

---

## Local self-contained tooling (`./uv` and `./tesseract`)

Both helper scripts keep everything inside the repository directory — nothing is written to `~/.cache`, `~/.local`, or `~/.config`:

- **`./uv`**: Downloads `uv` into `.local/bin` on first run (verified against pinned SHA-256 digests), keeping its Python runtime and caches in `.local/` and the virtualenv in `.venv/`. Always invoke local production commands with `./uv run --no-dev` so development dependencies are not reinstalled.
- **`./tesseract`** (`make ocr`): Downloads pinned `micromamba` and installs Tesseract with English data into `.local/tesseract`, exposing only `.local/ocr/tesseract` on `PATH` for scanned pension certificates (AXA, Servisa). A system-installed `tesseract` works too; CI and the Docker image use Debian's package.
