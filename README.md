<h1>
  <img src="src/scrooge/web/static/icons/icon.svg" alt="Scrooge" width="36" height="36" align="absmiddle">
  scrooge
</h1>

[![CI](https://github.com/angriman/scrooge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/angriman/scrooge/actions/workflows/ci.yml)
[![coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fangriman%2Fscrooge%2Fbadges%2Fcoverage.json)](https://github.com/angriman/scrooge/actions/workflows/coverage-badge.yml)
[![version](https://img.shields.io/github/v/tag/angriman/scrooge?sort=semver&label=version)](https://github.com/angriman/scrooge/tags)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
[![Docker](https://img.shields.io/badge/docker-ghcr.io%2Fangriman%2Fscrooge-2496ED)](deploy/README.md)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

Self-hosted personal and household finance web app that parses bank, card, brokerage, and pension statements, reconciles every balance, and stores your history in a local SQLite database.  
Offline and deterministic — no bank logins, no LLMs, and no cloud sync; only optional daily market-price and FX lookups.

| Night | Alpine |
| :---: | :---: |
| ![Overview in Night theme: net worth over the past year by asset type, allocation, largest holdings, YTD net-worth bridge, and spending](.github/screenshots/overview.png) | ![Overview in Alpine light theme: net worth over the past year by asset type, allocation, largest holdings, YTD net-worth bridge, and spending](.github/screenshots/overview-alpine.png) |

![Cash Flow: YTD income, spending, and savings rate with the Sankey diagram from income sources to spending categories and savings](.github/screenshots/cashflow.png)

![Investments: time-weighted portfolio return, securities treemap and sortable holdings list, allocation, margin debt, and investment & pension accounts](.github/screenshots/investments.png)

*All screenshots are captured from `make demo` (two invented people and two years of synthetic statements).*

---

## Why Scrooge

- **Offline & private**: Everything lives in a local SQLite database and plain YAML files on your machine or NAS. Zero bank credentials, zero API keys, zero LLMs, and vendored assets with no external CDN. All optional network calls (daily prices/FX, on-demand T-bill maturities, and keyless logo fetches) go through a single module (`scrooge.prices`).
- **Reconciled & transactional**: Every statement is verified against its stated running/closing balances, chained against prior statements, checked for holdings and split continuity, and matched against bank card debits before an atomic single-transaction commit. A broken file is refused on its own without blocking siblings.
- **One person or two-person household**: Works cleanly for an individual or a couple sharing a database. Counterparty rules identify partner transfers so household views never double-count income or spending, while preserving per-person slices and "Who paid" breakdowns.
- **Zero lock-in**: Open SQLite schema, human-readable YAML configs, content-addressed copies of every imported statement (`originals/`), CSV exports, and automated verified backups.

---

## Supported institutions

Files are recognized strictly by **content** (never by filename), `.zip` archives unpack automatically, and a combined IBKR statement of several accounts splits into one statement per account.

| Category | Institutions & formats |
| --- | --- |
| **Banks** | Migros Bank (`CSV`), Revolut (`CSV` / `TSV`), Revolut Savings (`TSV`), Wise (`CSV`, multi-currency pockets & FX), `camt.053` (`XML` — UBS, PostFinance, cantonal & ISO 20022 banks), `MT940` (`.sta` / `.mt940` / `.940` / `.txt`) |
| **Cards** | Swisscard (`PDF` invoice & Web Services `CSV` — reconciled against bank card debits) |
| **Brokers & Equity Plans** | Interactive Brokers / IBKR (`CSV` activity statements — stocks, ETFs, options, bonds/T-bills, margin), Tastytrade (`CSV`), Morgan Stanley Stock Plan (`PDF`), Charles Schwab Equity Awards (`CSV`) |
| **Pensions** | finpension 3a (`TSV` / `CSV`), AXA & Servisa Pillar 2 scanned certificates (`PDF` via local Tesseract OCR) |

Any institution without an extractor — or pension funds between annual certificates — can be tracked with point-in-time **typed balances and positions** directly from the **Accounts** page.

---

## Quick Start

### 1. Docker Compose (Recommended)

Runs on any Linux server, NAS (Synology, QNAP, Unraid), 64-bit Raspberry Pi, Mac, or Windows PC (`amd64` and `arm64` image at `ghcr.io/angriman/scrooge`). Includes built-in containers for **daily market-price fetches** and **daily verified backups**.

```sh
mkdir -p ~/scrooge/data && cd ~/scrooge
curl -fsSLO https://raw.githubusercontent.com/angriman/scrooge/main/deploy/compose.yaml
curl -fsSL -o .env https://raw.githubusercontent.com/angriman/scrooge/main/deploy/.env.example
# Set SCROOGE_UID and SCROOGE_GID in .env to match `id -u` and `id -g`
docker compose run --rm scrooge scrooge init --container
docker compose up -d
```

Open **`http://localhost:8765`**, sign in with the password you chose, and drop your first statements on the **Import** page. See [deploy/README.md](deploy/README.md) for updates, Tailscale/reverse-proxy access, Synology NAS notes, and restores.

### 2. Run locally (macOS / Linux)

Installs a self-contained Python environment in `.local/` and `.venv/` (nothing written to `~/.cache` or `~/.config`), creates your setup under `users/<name>/`, and starts the web app on loopback:

```sh
make setup                       # install via ./uv and run `scrooge init`
make ocr                         # optional: install local Tesseract for AXA/Servisa scans
./uv run --no-dev scrooge serve  # open http://127.0.0.1:8765
```

### 3. Try the Demo

Explore two years of synthetic two-person history (`output/demo/`, including two extra months of unimported statements in `output/demo/to_import/` to try the Import flow):

```sh
make demo
./uv run scrooge serve --config output/demo/scrooge.yaml --rules output/demo/rules.yaml --instruments output/demo/instruments.yaml
```

---

## Using Scrooge (in the browser)

Once initialized, day-to-day workflows happen in the web UI (English & Italian, Night & Alpine themes, desktop & mobile):

- **Import**: Drag and drop PDFs, CSVs, TSVs, XMLs, folders, or `.zip` archives. Scrooge identifies each source, reconciles balances, resolves missing instrument tabs or T-bill maturities inline, groups unknown merchants for quick categorization (including adding new categories or expense groups), offers one-click rule suggestions, and commits atomically.
- **Accounts**: Inspect statement coverage across open and closed accounts, download original imported files, uncommit or discard statements, enter typed cash balances and security positions (with optional inline cost basis), mark infrequent accounts quiet, close or reopen zero-balance accounts, and review the reconciliation checks ledger.
- **Explore**:
  - **Home**: Daily net worth over time (by asset type, person, liquidity, or total) with a month-end table, allocation donut, largest holdings, net-worth movement waterfall, top spending vs. usual, and on-demand price/FX refresh.
  - **Investments**: **Holdings** and **Payouts** views, time-weighted portfolio return (TWR %, absolute, attribution) with benchmark comparisons, interactive securities treemap and sortable holdings list with detail drawer and manual cost basis overrides, allocation breakdowns, margin debt & effective APR, and account/pension returns.
  - **Cash Flow**: **Overview** and multi-year **Compare** views, custom date ranges, Sankey flow diagram, interactive Over Time drill-down, income/spending tables, recurring payments & subscriptions, and household "Who paid" splits.
  - **Transactions**: Fast multi-filter search (date, account, searchable category picker, multi-select kind, amount bounds, owner, text), single and bulk recategorization, and native-currency CSV export.
- **Settings**:
  - *General*: **Appearance** (Night/Alpine themes, 6 asset color palettes + per-asset overrides, display preferences), **People** (counterparty match patterns & live tester), **Accounts** (frozen/illiquid accounts & broker/bank labels), **Currencies & language** (display currency, month-end columns, EN/IT), and **System** (live setup health checks, on-demand price/FX refresh, and verified backup creation & downloads).
  - *Classification*: **Categories** (add, rename, reorder, merge, remove, and unmatched fallback) and **Rules** (search, filter, live regex tester, account scope, kind override, and reapply to history).
  - *Portfolio & data*: **Instruments** (asset tabs, symbol aliases, T-bill maturities, price symbols, unpriced flags, and manual cost bases), **Benchmarks**, and **Logos** (upload SVG/PNG or fetch keyless).

---

## Data layout & backups

Each setup lives in a single git-ignored folder under `users/<name>/` (or `data/users/<name>/` in Docker):

| Path | Contents |
| --- | --- |
| `scrooge.db` | Local SQLite database (transactions, holdings, prices, FX rates, logos) |
| `originals/` | Content-addressed archive of every raw statement file imported |
| `backups/` | Daily verified backups (`scrooge-backup-…Z.db`, retained 7 days / 8 weeks / 12 months) plus newest 10 pre-operation snapshots |
| `scrooge.yaml` | Setup config (owners, currencies, frozen accounts, benchmarks, UI preferences, server auth) |
| `rules.yaml`, `rules.<owner>.yaml` | Shared and per-person regex classification rules |
| `categories.yaml` | Editable expense groups, income, and transfer categories |
| `instruments.yaml` | Asset tabs, ticker aliases, T-bill maturities, and Yahoo price symbols |
| `statements/` | Optional local drop folder for CLI imports |

Back up `users/<name>/` (or `data/` in Docker) to another disk or encrypted cloud storage to protect against local disk failure.

---

## CLI & operations

Host/container bootstrap (`init`, `serve`, `password`, `migrate --dry-run`, `migrate-files`, `publish`, `keep`), automation/scripting (`prices`, `doctor`, `backup`, `query`), terminal equivalents of UI actions, self-contained `./uv` & `./tesseract` details, and full YAML schemas are documented in **[docs/cli.md](docs/cli.md)**.

For Docker Compose deployment, upgrades, reverse proxies, Tailscale, Synology NAS permissions, and restores, see **[deploy/README.md](deploy/README.md)**.

---

## Development & License

- **Tests & gates**: `make check` runs Ruff lint/format, `mypy --strict`, and pytest with branch coverage (90% global floor, 100% on validation, staging, market data, and storage). `make web-check` checks Prettier formatting, `svelte-check`, and Vitest unit tests; `make web` builds the SPA.
- **Synthetic databases**: `make dev-db` builds a quick fixture database in `output/dev/`; `make demo` builds the two-year synthetic showcase in `output/demo/`. Never commit real statements or `users/`.
- **Contributing**: See [CONTRIBUTING.md](CONTRIBUTING.md) (including [Adding a source](CONTRIBUTING.md#adding-a-source) for new bank/broker extractors).
- **License**: Apache License 2.0 — see [LICENSE](LICENSE).
