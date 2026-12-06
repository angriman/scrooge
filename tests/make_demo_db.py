"""Builds a demo database with two years of invented history: `make demo`.

    uv run python -m tests.make_demo_db [folder]     (default: output/demo)

`make dev-db` holds the fixtures: one month, enough to develop against. This one is for
showing the app (the README's screenshots): the same invented people, Lukas and Anna Meier,
with 24 months of history written out as their statements would be, in each source's own
format, and imported and committed through the services `scrooge import` and `scrooge commit`
use, so that every balance reconciles as a real one must. Two additional unimported months of
synthetic statements are written under `to_import/<owner>/`, chained onto the committed balances
and open positions, for testing the import flow.

Lukas has a Migros EUR account his salary is paid into, Revolut for his EUR card, a multi-currency
Wise account (CHF and EUR, with CHF-to-EUR conversions) for Swiss and European travel spending, a
Swisscard CHF credit card (Web Services CSV) paid monthly from Migros, and an IBKR account that
buys a world ETF in euros every month plus European and US stocks, a mix of
invented option strategies (naked puts, put and call credit spreads, 1x2 ratio spreads, covered
calls, and multi-month LEAPS), EUR credit interest, and USD margin borrowing with debit interest;
Anna has her own Migros EUR and Revolut accounts and a finpension 3a she pays into every month.
Each half of the rent goes from each person's bank account. Every name, amount and price is
invented: the closes and rates are random walks, the same on every run (`SEED`), and nothing
connects (D9).

Like `make dev-db`, only a folder this script made is ever emptied, and never the real
database's.
"""

from __future__ import annotations

import csv
import io
import random
import shutil
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal, TextIO

import yaml

from scrooge import benchmark, importing, marketdata, networth, overview, prices
from scrooge.storage import db
from tests.conftest import FIXTURES
from tests.fakes import FakeSource
from tests.make_dev_db import (
    OWNERS,
    PEOPLE_YAML,
    REAL,
    REAL_CONFIG,
    ROOT,
    SCANS,
    SETUPS,
    Built,
    RefusedError,
    _check,
    _configured,
    _load,
    _people,
    _shown,
    can_read_scans,
)

DEFAULT = ROOT / "output" / "demo"
DATABASE = "scrooge.db"
MARK = ".made-by-make-demo"
CURRENCY = "EUR"
MONTHS = 24
IMPORT_MONTHS = 2
TO_IMPORT = "to_import"
SEED = 20261123
CENT = Decimal("0.01")
ITALIAN = [
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
]
_MONTH_ABBR = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_EQUITY_OPTIONS = "Equity and Index Options"
_FUTURES_OPTIONS = "Options On Futures"
# Rules for the invented shops and payers below, before the starter's generic words.
RULES = """rules:
  - {match: 'IMMOBILIEN LINDENHOF', category: Rent}
  - {match: 'ACME SWITZERLAND|BEISPIEL PHARMA', category: Salary}
  - {match: 'KONSUM|FRISCHMARKT', category: Groceries}
  - {match: 'RAMEN|OSTERIA', category: Eating out}
  - {match: 'TELCO MOBILE', category: Phone}
  - {match: 'LISTENLY|VIDORA', category: Digital subscriptions}
  - {match: 'MODARIO', category: Clothes}
  - {match: 'FITPARK', category: Sport}
  - {match: 'ALPENBAHN', category: Public transport}
  - {match: 'VELOSHARE', category: Public transport}
  - {match: 'AEROSUR', category: Flights}
  - {match: 'MOBILHAUS', category: Household}
  - {match: 'TECHNIKUM', category: Electronics}
  - {match: 'FINPENSION', category: Own transfer, kind: transfer}
"""
# Closes in the instrument's currency on the first day, and their yearly drift and volatility.
STOCKS = {
    "VWCE": ("EUR", "54.20", 0.09, 0.14),
    "SAP": ("EUR", "68.50", 0.10, 0.22),
    "AAPL": ("USD", "96.40", 0.12, 0.26),
    "GOOG": ("USD", "166.10", 0.24, 0.26),
}
FUNDS = {
    "CH0000000011": ("ALPHACH.SW", "Equities Switzerland", "1402", 0.06, 0.12),
    "CH0000000029": ("ALPHAWLD.SW", "Equities World ex CH", "1158", 0.09, 0.14),
}
# The benchmarks the investments are set beside (`benchmark.DEFAULT`), in dollars: held by no one.
BENCHMARKS = {
    "VT": ("112.30", 0.08, 0.15),
    "VOO": ("468.50", 0.10, 0.16),
    "QQQ": ("425.00", 0.13, 0.21),
    "URTH": ("142.00", 0.09, 0.15),
    "GLD": ("198.00", 0.11, 0.14),
    "BIL": ("91.50", 0.045, 0.005),
    "BNDW": ("68.40", 0.035, 0.05),
    "TLT": ("94.00", 0.02, 0.13),
}
RATES = {
    "USD": ("0.8850", -0.04, 0.06),
    "EUR": ("0.9420", -0.01, 0.04),
    "GBP": ("1.1210", 0.00, 0.05),
    "JPY": ("0.0058", -0.02, 0.08),
}
INSTRUMENTS = "instruments:\n  VWCE: {tab: ETFs}\n"


def build(
    folder: Path,
    out: TextIO,
    *,
    now: datetime | None = None,
    real: Sequence[Path] = REAL,
    config: Path = REAL_CONFIG,
    real_benchmarks: bool = False,
) -> Built:
    """(Re)build the demo database in `folder`; what it prints goes to `out`."""
    folder = folder.expanduser().resolve()
    setups = sorted(SETUPS.glob("*/scrooge.yaml"))
    places = [place for c in (config, *setups) for place in _configured(c)]
    _check(folder, [*real, *places], MARK)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / MARK).write_text("made by make demo: emptied by the next run\n", encoding="utf-8")
    now = now or datetime.now(UTC)
    built = _files(folder)
    setup = importing.Setup([built.rules], built.instruments, _people(), {})
    first = _month(now.date(), -(MONTHS + IMPORT_MONTHS))
    market = Market.walk(
        first - timedelta(days=7), now.date() - timedelta(days=1), real_benchmarks=real_benchmarks
    )
    scans = can_read_scans()
    if not scans:
        out.write("No Tesseract: the pension certificates are left out (make ocr).\n")
    conn = db.connect(built.database)
    try:
        db.migrate(conn, now)
        committed, pending = _statements(folder, first, market, scans=scans)
        for owner, files in committed.items():
            _load(conn, built.database, owner, [files], setup=setup, now=now)
        refreshed = marketdata.refresh(
            conn,
            market.source(),
            through=market.last,
            now=now,
            currencies=networth.CURRENCIES,
            benchmarks=benchmark.DEFAULT,
        )
        shown = overview.run(conn, currency=CURRENCY)
    finally:
        conn.close()
    pending_count = sum(len(files) for files in pending.values())
    out.write(
        f"{_shown(built.database)}: {MONTHS} months for {' and '.join(OWNERS)}, "
        f"{refreshed.closes} closes and {refreshed.rates} rates; "
        f"net worth {shown.total:,.2f} {CURRENCY} on {shown.day}\n"
        f"{_shown(folder / TO_IMPORT)}: {pending_count} unimported synthetic statements "
        f"({IMPORT_MONTHS} next months) ready to test imports\n"
    )
    return Built(built.database, built.config, built.rules, built.instruments, scans)


def _files(folder: Path) -> Built:
    """The config, the rules, the categories and the instruments the database is built with."""
    database = folder / DATABASE
    config = folder / "scrooge.yaml"
    config.write_text(
        "# The demo database: invented people and history, built by make demo.\n"
        + yaml.safe_dump(
            {
                "database": str(database),
                "owner": OWNERS[0],
                "currency": CURRENCY,
                "owners": PEOPLE_YAML,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    starter = ROOT / "src" / "scrooge" / "starter"
    generic = (starter / "rules.yaml").read_text(encoding="utf-8").partition("rules:\n")[2]
    rules = folder / "rules.yaml"
    rules.write_text(RULES + generic, encoding="utf-8")
    shutil.copy(starter / "categories.yaml", folder / "categories.yaml")
    instruments = folder / "instruments.yaml"
    instruments.write_text(INSTRUMENTS, encoding="utf-8")
    return Built(database, config, rules, instruments, certificates=False)


def _month(day: date, shift: int) -> date:
    """The first day of the month `shift` months from `day`'s."""
    index = day.year * 12 + day.month - 1 + shift
    return date(index // 12, index % 12 + 1, 1)


def _months(first: date, count: int = MONTHS) -> Iterator[tuple[date, date]]:
    """The first and last day of each of `count` months from `first`."""
    for n in range(count):
        start = _month(first, n)
        yield start, _month(first, n + 1) - timedelta(days=1)


# ----------------------------------------------------------------------------- the market


@dataclass(frozen=True, slots=True)
class Market:
    """Every close and rate of the demo, by symbol and day."""

    closes: Mapping[str, Mapping[date, Decimal]]
    last: date

    @classmethod
    def walk(cls, first: date, last: date, *, real_benchmarks: bool = False) -> Market:
        draw = random.Random(SEED)  # noqa: S311  # invented figures, the same on every run
        days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
        walks = {
            **{symbol: spec[1:] for symbol, spec in STOCKS.items()},
            **{symbol: (start, drift, vol) for symbol, _, start, drift, vol in FUNDS.values()},
            **{prices.rate_symbol(c, marketdata.BASE): spec for c, spec in RATES.items()},
            **BENCHMARKS,  # last: the walks before them stay as they were
        }
        closes = {symbol: _walk(draw, days, *spec) for symbol, spec in walks.items()}
        if real_benchmarks:
            yahoo = prices.Yahoo()
            for symbol in (*BENCHMARKS, *(prices.rate_symbol(c, marketdata.BASE) for c in RATES)):
                closes[symbol] = _yahoo_series(yahoo, symbol, days)
        return cls(closes, last)

    def close(self, symbol: str, day: date) -> Decimal:
        return self.closes[symbol][day]

    def rate(self, currency: str, day: date) -> Decimal:
        return self.close(prices.rate_symbol(currency, marketdata.BASE), day)

    def source(self) -> FakeSource:
        return FakeSource(
            {s: [(day, str(c)) for day, c in sorted(by.items())] for s, by in self.closes.items()},
            currencies={
                **{symbol: currency for symbol, (currency, *_) in STOCKS.items()},
                **{symbol: "CHF" for symbol, *_ in FUNDS.values()},
            },
            isins={isin: symbol for isin, (symbol, *_) in FUNDS.items()},
        )


def _yahoo_series(
    source: prices.PriceSource, symbol: str, days: Sequence[date]
) -> dict[date, Decimal]:
    """Fetch real closes for `symbol` and forward-fill across every calendar day in `days`."""
    history = source.history(symbol, days[0] - timedelta(days=7), days[-1])
    by_day = dict(history.closes)
    filled: dict[date, Decimal] = {}
    last = history.closes[0][1]
    for day in days:
        last = by_day.get(day, last)
        filled[day] = last
    return filled


def _walk(
    draw: random.Random, days: Sequence[date], start: str, drift: float, volatility: float
) -> dict[date, Decimal]:
    """A geometric random walk from `start`, a step a day, kept to four significant places."""
    value = float(start)
    places = Decimal(1).scaleb(min(-2, Decimal(start).adjusted() - 3))
    walk = {}
    for day in days:
        walk[day] = Decimal(str(value)).quantize(places)
        value *= 1 + drift / 365 + volatility / 365**0.5 * draw.gauss(0, 1)
    return walk


# ----------------------------------------------------------------------------- statements


def _statements(
    folder: Path, first: date, market: Market, *, scans: bool
) -> tuple[dict[str, list[Path]], dict[str, list[Path]]]:
    """Each owner's committed statements under `statements/<owner>/` and unimported synthetic
    statements for the next months under `to_import/<owner>/`."""
    draw = random.Random(SEED)  # noqa: S311  # invented figures, the same on every run
    lukas = Household("Lukas", draw, salary=Decimal(2450), opening=Decimal("2850.35"))
    anna = Household("Anna", draw, salary=Decimal(2050), opening=Decimal("2180.80"))
    wise_draw = random.Random(SEED + 1)  # noqa: S311  # invented figures, the same on every run
    wise = WiseAccount("Lukas Meier", wise_draw, market)
    swisscard = SwisscardCard(
        random.Random(SEED + 2),  # noqa: S311  # invented figures, the same on every run
        market,
    )
    ibkr = Broker(market)
    pension = Pension(market)
    committed: dict[str, list[Path]] = {owner: [] for owner in OWNERS}
    pending: dict[str, list[Path]] = {owner: [] for owner in OWNERS}
    for owner in OWNERS:
        (folder / "statements" / owner).mkdir(parents=True)
        (folder / TO_IMPORT / owner).mkdir(parents=True)

    def write(bucket: dict[str, list[Path]], root: str, owner: str, name: str, text: str) -> None:
        path = folder / root / owner / name
        path.write_text(text, encoding="utf-8")
        bucket[owner].append(path)

    def write_month(
        bucket: dict[str, list[Path]], root: str, idx: int, start: date, end: date
    ) -> None:
        lukas.month(start, end, invest=Decimal(900))
        wise.month(start, end)
        swisscard.month(start, end, lukas.bank)
        anna.month(start, end, pension=Decimal(220))
        pension.month(start, end, Decimal(205))
        write(bucket, root, "Lukas", f"Migros {start:%Y-%m}.csv", lukas.bank.statement(start, end))
        write(bucket, root, "Anna", f"Migros {start:%Y-%m}.csv", anna.bank.statement(start, end))
        write(
            bucket,
            root,
            "Lukas",
            f"IBKR {start:%Y-%m}.csv",
            ibkr.statement(idx, start, end, Decimal(900)),
        )

    all_months = list(_months(first, MONTHS + IMPORT_MONTHS))
    for idx, (start, end) in enumerate(all_months[:MONTHS]):
        write_month(committed, "statements", idx, start, end)
    write(committed, "statements", "Lukas", "Revolut.tsv", lukas.card.statement())
    write(committed, "statements", "Lukas", "Wise CHF.csv", wise.chf.statement())
    write(committed, "statements", "Lukas", "Wise EUR.csv", wise.eur.statement())
    write(committed, "statements", "Lukas", "Swisscard.csv", swisscard.statement())
    write(committed, "statements", "Anna", "Revolut.tsv", anna.card.statement())
    write(committed, "statements", "Anna", "finpension.tsv", pension.statement())
    if scans:
        for name, source in SCANS["Anna"].items():
            path = folder / "statements" / "Anna" / name
            shutil.copy(FIXTURES / source / "certificate.pdf", path)
            committed["Anna"].append(path)

    marks = [len(lukas.card.rows), len(anna.card.rows), len(wise.chf.rows), len(wise.eur.rows)]
    for idx, (start, end) in enumerate(all_months[MONTHS:], start=MONTHS):
        write_month(pending, TO_IMPORT, idx, start, end)
        write(
            pending,
            TO_IMPORT,
            "Lukas",
            f"Revolut {start:%Y-%m}.tsv",
            lukas.card.statement(marks[0]),
        )
        write(
            pending, TO_IMPORT, "Anna", f"Revolut {start:%Y-%m}.tsv", anna.card.statement(marks[1])
        )
        write(
            pending, TO_IMPORT, "Lukas", f"Wise CHF {start:%Y-%m}.csv", wise.chf.statement(marks[2])
        )
        write(
            pending, TO_IMPORT, "Lukas", f"Wise EUR {start:%Y-%m}.csv", wise.eur.statement(marks[3])
        )
        marks = [len(lukas.card.rows), len(anna.card.rows), len(wise.chf.rows), len(wise.eur.rows)]
    write(
        pending,
        TO_IMPORT,
        "Lukas",
        "Swisscard.csv",
        swisscard.statement(pending_day=all_months[-1][1] + timedelta(days=1)),
    )
    write(pending, TO_IMPORT, "Anna", "finpension.tsv", pension.statement())
    return committed, pending


def _eur(value: float) -> Decimal:
    return Decimal(str(value)).quantize(CENT)


def _at(day: date, draw: random.Random) -> str:
    return f"{day:%Y-%m-%d} {draw.randint(8, 21)}:{draw.randint(0, 59):02}:{draw.randint(0, 59):02}"


@dataclass(slots=True)
class Bank:
    """A Migros account: its rows, each with the balance after it."""

    name: str  # the holder, as the statement prints them
    iban: str
    balance: Decimal
    rows: list[tuple[date, str, str, Decimal]] = field(default_factory=list)  # day, text, note

    def book(self, day: date, text: str, amount: Decimal, note: str = "") -> None:
        self.rows.append((day, text, note, amount))

    def card(self, day: date, shop: str, amount: Decimal) -> None:
        self.book(
            day,
            f"Acquisto {shop} {day:%d.%m.%Y} 12:{day.day:02} Carta: 000000******0000 "
            f"Importo: EUR {amount:.2f}",
            -amount,
        )

    def statement(self, start: date, end: date) -> str:
        """The month's rows as Migros exports them, in the order they were booked."""
        lines = []
        for day, text, note, amount in sorted(
            (row for row in self.rows if start <= row[0] <= end), key=lambda row: row[0]
        ):
            self.balance += amount
            lines.append(
                f'"{day:%d.%m.%Y}";"{text}";"{note}";;"{amount:.2f}";"{self.balance:.2f}";'
                f'"{day:%d.%m.%Y}"'
            )
        return "\n".join(
            [
                f'"Estratto conto da:";"{start}"',
                f'"Estratto conto fino:";"{end}"',
                ";",
                '"Contratto:";"EB00000000"',
                f'"Numero di conto / IBAN:";"00.000.000 / {self.iban}"',
                '"Denominazione:";"Conto privato"',
                f'"Saldo:";"EUR {self.balance:.2f}"',
                ";",
                f'"{self.name}"',
                '"Musterstrasse 1"',
                '"8000 Zürich"',
                ";",
                ";",
                (
                    '"Data";"Testo di registrazione";"Comunicazione";"Numero di riferimento";'
                    '"Importo";"Saldo";"Valuta"'
                ),
                *lines,
                "",
            ]
        )


@dataclass(slots=True)
class Card:
    """A Revolut account in euros: its rows in completion order."""

    draw: random.Random
    balance: Decimal = Decimal(0)
    rows: list[str] = field(default_factory=list)

    def pay(self, day: date, shop: str, amount: Decimal) -> None:
        self._row("Card Payment", day, shop, -amount)

    def top_up(self, day: date, amount: Decimal) -> None:
        self._row("Deposit", day, "Top-up by *1234", amount)

    def _row(self, kind: str, day: date, text: str, amount: Decimal) -> None:
        self.balance += amount
        at = _at(day, self.draw)
        self.rows.append(
            f"{kind}\tCurrent\t{at}\t{at}\t{text}\t{amount}\t0\tEUR\tCOMPLETED\t{self.balance}"
        )

    def statement(self, since: int = 0) -> str:
        header = "Type\tProduct\tStarted Date\tCompleted Date\tDescription\tAmount\tFee\t"
        return "\n".join([header + "Currency\tState\tBalance", *self.rows[since:], ""])


_WISE_HEADER = (
    '"TransferWise ID",Date,"Date Time",Amount,Currency,Description,"Payment Reference",'
    '"Running Balance","Exchange From","Exchange To","Exchange Rate","Payer Name","Payee Name",'
    '"Payee Account Number",Merchant,"Card Last Four Digits","Card Holder Full Name",'
    'Attachment,Note,"Total fees","Exchange To Amount","Transaction Type",'
    '"Transaction Details Type"'
)
_WISE_CHF_SHOPS = (
    ("Cafe Lindenhof", 2, 6.5),
    ("ALPENBAHN", 1, 28),
    ("Apotheke am Platz", 0.5, 22),
)
_WISE_EUR_SHOPS = (
    ("Supermercato Alpina", 1, 38),
    ("Osteria del Corso", 1, 44),
    ("Carburanti Nord", 0.6, 52),
    ("Autostrada Pedaggio", 0.6, 14),
)

_SWISSCARD_AMEX = "3700 00**** *0001"
_SWISSCARD_MC = "5100 00** **** 0002"
_SWISSCARD_HEADER = (
    "Transaction date,Description,Merchant,Card number,Currency,Amount,"
    "Foreign Currency,Amount in foreign currency,Debit/Credit,Status,"
    "Merchant Category,Registered Category"
)
# Invented CHF card shops (card number, description, merchant, category, mcc, typical CHF).
_SWISSCARD_SHOPS = (
    (
        _SWISSCARD_AMEX,
        "FRISCHMARKT ZENTRUM, ZÜRICH",
        "Frischmarkt",
        "Groceries",
        "GROCERY STORES, SUPERMARKETS",
        38.0,
    ),
    (
        _SWISSCARD_AMEX,
        "CAFE LINDENHOF, ZÜRICH",
        "Cafe Lindenhof",
        "Food and Drink",
        "EATING PLACES, RESTAURANTS",
        6.5,
    ),
    (
        _SWISSCARD_MC,
        "PIZZERIA BELLAVISTA, ZÜRICH",
        "Pizzeria Bellavista",
        "Food and Drink",
        "EATING PLACES, RESTAURANTS",
        32.0,
    ),
    (
        _SWISSCARD_AMEX,
        "ALPENBAHN AG, BERN",
        "Alpenbahn",
        "Travel",
        "PASSENGER RAILWAYS",
        28.0,
    ),
    (
        _SWISSCARD_MC,
        "KINO LICHTSPIEL, ZÜRICH",
        "Kino Lichtspiel",
        "Entertainment",
        "MOTION PICTURE THEATERS",
        18.0,
    ),
)


@dataclass(slots=True)
class WiseBalance:
    """One currency pocket of a Wise account: rows stored chronologically, exported newest first."""

    currency: str
    holder: str
    draw: random.Random
    balance: Decimal
    card_last4: str = "4321"
    seq: int = 10000000
    rows: list[tuple[str, ...]] = field(default_factory=list)

    def _next_id(self, prefix: str) -> str:
        self.seq += 1
        return f"{prefix}-{self.seq}"

    def _timestamp(self, day: date) -> str:
        h = self.draw.randint(8, 21)
        m = self.draw.randint(0, 59)
        s = self.draw.randint(0, 59)
        ms = self.draw.randint(0, 999)
        return f"{day:%d-%m-%Y} {h:02}:{m:02}:{s:02}.{ms:03}"

    def _record(
        self,
        *,
        row_id: str,
        day: date,
        amount: Decimal,
        description: str,
        details: str,
        merchant: str = "",
        card: bool = False,
        fee: Decimal = Decimal("0.00"),
        fx: tuple[str, str, Decimal, Decimal] | None = None,
    ) -> None:
        self.balance += amount
        txn_type = "DEBIT" if amount < 0 else "CREDIT"
        fx_from, fx_to, fx_rate, fx_to_amt = (
            (fx[0], fx[1], f"{fx[2]:.4f}", f"{fx[3]:.2f}") if fx else ("", "", "", "")
        )
        self.rows.append(
            (
                row_id,
                f"{day:%d-%m-%Y}",
                self._timestamp(day),
                f"{amount:.2f}",
                self.currency,
                description,
                "",
                f"{self.balance:.2f}",
                fx_from,
                fx_to,
                fx_rate,
                "",
                "",
                "",
                merchant,
                self.card_last4 if card else "",
                self.holder if card else "",
                "",
                "",
                f"{fee:.2f}",
                fx_to_amt,
                txn_type,
                details,
            )
        )

    def card_pay(self, day: date, merchant: str, amount: Decimal, row_id: str = "") -> str:
        tx_id = row_id or self._next_id("CARD")
        self._record(
            row_id=tx_id,
            day=day,
            amount=-amount,
            description=f"Card transaction of {amount:.2f} {self.currency} issued by {merchant}",
            details="CARD",
            merchant=merchant,
            card=True,
        )
        return tx_id

    def card_refund(self, day: date, merchant: str, amount: Decimal, row_id: str) -> None:
        self._record(
            row_id=row_id,
            day=day,
            amount=amount,
            description=f"Card transaction of {amount:.2f} {self.currency} issued by {merchant}",
            details="CARD",
            merchant=merchant,
            card=True,
        )

    def atm(self, day: date, amount: Decimal) -> None:
        self._record(
            row_id=self._next_id("CARD"),
            day=day,
            amount=-amount,
            description=f"Cash withdrawal of {amount:.2f} {self.currency} issued by Atm Bahnhof",
            details="CARD",
            merchant="Atm Bahnhof",
            card=True,
        )

    def top_up(self, day: date, amount: Decimal) -> None:
        self._record(
            row_id=self._next_id("DEPOSIT"),
            day=day,
            amount=amount,
            description=f"Added money to {self.currency} balance",
            details="MONEY_ADDED",
        )

    def convert(
        self,
        day: date,
        row_id: str,
        amount: Decimal,
        fee: Decimal,
        fx: tuple[str, str, Decimal, Decimal],
    ) -> None:
        fx_from, fx_to, _, fx_to_amt = fx
        gross = abs(amount) - fee
        self._record(
            row_id=row_id,
            day=day,
            amount=amount,
            description=f"Converted {gross:.2f} {fx_from} to {fx_to_amt:.2f} {fx_to}",
            details="CONVERSION",
            fee=fee,
            fx=fx,
        )

    def cashback(self, day: date, amount: Decimal) -> None:
        self._record(
            row_id=self._next_id("BALANCE"),
            day=day,
            amount=amount,
            description="Wise balance cashback",
            details="BALANCE_CASHBACK",
        )

    def interest(self, day: date, amount: Decimal) -> None:
        self._record(
            row_id=self._next_id("BALANCE"),
            day=day,
            amount=amount,
            description=f"Interest paid on {self.currency} balance",
            details="BALANCE_INTEREST",
        )

    def statement(self, since: int = 0) -> str:
        buf = io.StringIO()
        buf.write(_WISE_HEADER + "\n")
        writer = csv.writer(buf, lineterminator="\n")
        for row in reversed(self.rows[since:]):
            writer.writerow(row)
        return buf.getvalue()


@dataclass(slots=True)
class WiseAccount:
    """Lukas's multi-currency Wise account (CHF and EUR pockets) with CHF-to-EUR conversions."""

    holder: str
    draw: random.Random
    market: Market
    chf: WiseBalance = field(init=False)
    eur: WiseBalance = field(init=False)
    conv_seq: int = 5000000

    def __post_init__(self) -> None:
        self.chf = WiseBalance("CHF", self.holder, self.draw, Decimal("1850.00"))
        self.eur = WiseBalance("EUR", self.holder, self.draw, Decimal("950.00"))

    def _times(self, often: float) -> int:
        whole = int(often)
        return whole + (self.draw.random() < often - whole)

    def _fund_chf(self, day: date, needed: Decimal) -> None:
        if self.chf.balance >= needed + 300:
            return
        top_up = Decimal(500) * (1 + int((needed + 300 - self.chf.balance) // 500))
        self.chf.top_up(day, top_up)

    def _convert_chf_to_eur(self, day: date, gross_chf: Decimal) -> None:
        self._fund_chf(day, gross_chf)
        fee = Decimal("0.65")
        net_chf = gross_chf - fee
        rate = (Decimal(1) / self.market.rate("EUR", day)).quantize(
            Decimal("0.0001"), ROUND_HALF_UP
        )
        eur_amount = (net_chf * rate).quantize(CENT, ROUND_HALF_UP)
        self.conv_seq += 1
        row_id = f"CONVERSION-{self.conv_seq}"
        fx = ("CHF", "EUR", rate, eur_amount)
        self.chf.convert(day, row_id, -gross_chf, fee, fx)
        self.eur.convert(day, row_id, eur_amount, Decimal("0.00"), fx)

    def _plan_month(self, start: date, end: date) -> list[tuple[date, int, str, str, Decimal]]:
        draw, days = self.draw, (end - start).days + 1
        events: list[tuple[date, int, str, str, Decimal]] = [
            (
                start + timedelta(days=draw.randrange(days)),
                1,
                "chf_card",
                shop,
                _eur(draw.uniform(0.8, 1.2) * t),
            )
            for shop, often, t in _WISE_CHF_SHOPS
            for _ in range(self._times(often))
        ]
        events.append((start.replace(day=11), 0, "fx", "", Decimal("250.00")))
        events.extend(
            (
                start + timedelta(days=draw.randrange(days)),
                2,
                "eur_card",
                shop,
                _eur(draw.uniform(0.7, 1.3) * t),
            )
            for shop, often, t in _WISE_EUR_SHOPS
            for _ in range(self._times(often))
        )
        if start.month % 4 == 2:
            stay = start.replace(day=14)
            events.append((stay, 3, "hotel_stay", "Hotel Seeblick", Decimal("165.00")))
            events.append(
                (stay + timedelta(days=2), 3, "hotel_release", "Hotel Seeblick", Decimal("100.00"))
            )
        if start.month % 3 == 0:
            events.append((start.replace(day=18), 4, "atm", "Atm Bahnhof", Decimal("50.00")))
        return sorted(events, key=lambda row: (row[0], row[1]))

    def month(self, start: date, end: date) -> None:
        hold_id = ""
        for day, _, kind, shop, amount in self._plan_month(start, end):
            if kind == "chf_card":
                self._fund_chf(day, amount)
                self.chf.card_pay(day, shop, amount)
            elif kind == "fx":
                self._convert_chf_to_eur(day, amount)
            elif kind == "eur_card":
                if self.eur.balance < amount + 150:
                    self._convert_chf_to_eur(day, Decimal("250.00"))
                self.eur.card_pay(day, shop, amount)
            elif kind == "hotel_stay":
                if self.eur.balance < amount + Decimal("250.00"):
                    self._convert_chf_to_eur(day, Decimal("300.00"))
                hold_id = self.eur.card_pay(day, shop, Decimal("100.00"))
                self.eur.card_pay(day, shop, amount)
            elif kind == "hotel_release":
                self.eur.card_refund(day, shop, amount, hold_id)
            elif kind == "atm":
                if self.eur.balance < amount + 150:
                    self._convert_chf_to_eur(day, Decimal("200.00"))
                self.eur.atm(day, amount)
        self.eur.cashback(end, _eur(self.draw.uniform(0.45, 1.15)))
        interest = max(Decimal("0.25"), (self.eur.balance * Decimal("0.002")).quantize(CENT))
        self.eur.interest(end, interest)


@dataclass(slots=True)
class SwisscardCard:
    """Lukas's invented Swisscard Cashback account (CHF), exported in Web Services CSV format."""

    draw: random.Random
    market: Market
    owed: Decimal = Decimal(0)
    yearly_spend: Decimal = Decimal(0)
    rows: list[tuple[date, int, str]] = field(default_factory=list)

    def month(self, start: date, end: date, bank: Bank) -> None:
        if self.owed > 0:
            pay_day = start.replace(day=8)
            paid = self.owed
            self._row(
                day=pay_day,
                description="IL SUO PAGAMENTO \u2013 GRAZIE",
                merchant="",
                card=_SWISSCARD_AMEX,
                amount=-paid,
                side="Credit",
                status="Posted",
                category="Payment",
                mcc="",
            )
            self.owed = Decimal(0)
            bank_eur = (paid / self.market.rate("EUR", pay_day)).quantize(CENT)
            bank.book(pay_day, "Swisscard AECS GmbH, Casella postale 227, 8810 Horgen", -bank_eur)
        days = (end - start).days + 1
        for card, desc, merchant, category, mcc, typical in _SWISSCARD_SHOPS:
            day = start + timedelta(days=self.draw.randrange(days))
            amount = _eur(self.draw.uniform(0.75, 1.25) * typical)
            self._purchase(
                day=day,
                description=desc,
                merchant=merchant,
                card=card,
                amount=amount,
                category=category,
                mcc=mcc,
            )
        if start.month % 4 == 1:
            day = start.replace(day=16)
            eur_amount = _eur(self.draw.uniform(75.0, 115.0))
            chf_amount = (eur_amount * self.market.rate("EUR", day)).quantize(CENT)
            self._purchase(
                day=day,
                description="AEROSUR, MADRID",
                merchant="Aerosur",
                card=_SWISSCARD_AMEX,
                amount=chf_amount,
                category="Travel",
                mcc="AIRLINES, AIR CARRIERS",
                fx=("EUR", eur_amount),
            )
        if start.month % 6 == 2:
            self._purchase(
                day=start.replace(day=11),
                description="VELOSHARE AG, BERN",
                merchant="Veloshare",
                card=_SWISSCARD_AMEX,
                amount=Decimal("2.40"),
                category="Travel",
                mcc="TRANSPORTATION SERVICES, NOT SPECIFIED",
            )
            self._row(
                day=start.replace(day=14),
                description="VELOSHARE AG, BERN",
                merchant="Veloshare",
                card=_SWISSCARD_AMEX,
                amount=Decimal("-2.40"),
                side="Credit",
                status="Posted",
                category="General",
                mcc="TRANSPORTATION SERVICES, NOT SPECIFIED",
            )
            self.owed -= Decimal("2.40")
        if start.month == 8 and self.yearly_spend > 0:
            cashback = min(
                (self.yearly_spend * Decimal("0.01")).quantize(CENT),
                max(Decimal(0), self.owed - Decimal("10.00")),
            )
            if cashback > 0:
                self._row(
                    day=end,
                    description="CASHBACK",
                    merchant="",
                    card=_SWISSCARD_AMEX,
                    amount=-cashback,
                    side="Credit",
                    status="Posted",
                    category="General",
                    mcc="",
                )
                self.owed -= cashback
                self.yearly_spend = Decimal(0)

    def _purchase(
        self,
        *,
        day: date,
        description: str,
        merchant: str,
        card: str,
        amount: Decimal,
        category: str,
        mcc: str,
        fx: tuple[str, Decimal] | None = None,
    ) -> None:
        self.owed += amount
        self.yearly_spend += amount
        self._row(
            day=day,
            description=description,
            merchant=merchant,
            card=card,
            amount=amount,
            side="Debit",
            status="Posted",
            category=category,
            mcc=mcc,
            fx=fx,
        )

    def _row(
        self,
        *,
        day: date,
        description: str,
        merchant: str,
        card: str,
        amount: Decimal,
        side: str,
        status: str,
        category: str,
        mcc: str,
        fx: tuple[str, Decimal] | None = None,
    ) -> None:
        fx_ccy, fx_amt = (fx[0], f"{fx[1]:.2f}") if fx is not None else ("", "")
        cells = (
            f"{day:%d.%m.%Y}",
            description,
            merchant,
            card,
            "CHF",
            f"{amount:.2f}",
            fx_ccy,
            fx_amt,
            side,
            status,
            category,
            mcc,
        )
        line = ",".join(f'"{cell}"' for cell in cells)
        self.rows.append((day, len(self.rows), line))

    def statement(self, *, pending_day: date | None = None) -> str:
        """All rows so far, newest first, as Swisscard Web Services exports them."""
        ordered = [
            line
            for _, _, line in sorted(self.rows, key=lambda item: (item[0], item[1]), reverse=True)
        ]
        if pending_day is not None:
            pending_cells = (
                f"{pending_day:%d.%m.%Y}",
                "CAFE LINDENHOF, ZÜRICH",
                "Cafe Lindenhof",
                _SWISSCARD_AMEX,
                "CHF",
                "5.50",
                "",
                "",
                "Debit",
                "Pending",
                "Food and Drink",
                "EATING PLACES, RESTAURANTS",
            )
            ordered.insert(0, ",".join(f'"{cell}"' for cell in pending_cells))
        return "\n".join([_SWISSCARD_HEADER, *ordered, ""])


# Where each person spends by card: the shop, how often in a month, and a typical amount.
OUT = {
    "Lukas": (
        ("Pizzeria Bellavista", 2, 26),
        ("Cafe Lindenhof", 4, 5.5),
        ("Ramen Kumo", 1, 19),
        ("VELOSHARE", 3, 3),
        ("ALPENBAHN", 1, 34),
        ("Listenly", 1, 10.99),
        ("Kino Lichtspiel", 0.5, 13),
        ("Buchhandlung Seitenweise", 0.4, 21),
        ("Coiffeur Lumen", 0.5, 26),
    ),
    "Anna": (
        ("Bakery Kornfeld", 4, 5.5),
        ("Osteria del Ponte", 1.5, 36),
        ("Vidora", 1, 12.99),
        ("FITPARK Talstadt", 1, 45),
        ("Modario", 0.8, 58),
        ("Apotheke am Platz", 0.6, 18),
        ("Kunstmuseum Talstadt", 0.3, 14),
        ("ALPENBAHN", 0.8, 29),
    ),
}
# Card purchases on the bank account: groceries every week or so, and now and then a big one.
SHOPS = (("SUPERMARKET ALPINA", 4, 48), ("KONSUM-1234", 2, 22))
BIG = (
    ("TECHNIKUM", 0.1, 290),
    ("MOBILHAUS", 0.08, 380),
    ("FRISCHMARKT", 0.4, 32),
)


@dataclass(slots=True)
class Household:
    """One person's money: the bank account their salary is paid into, and their card."""

    owner: str
    draw: random.Random
    salary: Decimal
    opening: Decimal
    bank: Bank = field(init=False)
    card: Card = field(init=False)

    def __post_init__(self) -> None:
        number = "1" if self.owner == "Lukas" else "2"
        self.bank = Bank(f"Meier {self.owner}", f"CH00 0000 0000 0000 0000 {number}", self.opening)
        self.card = Card(self.draw)

    def month(
        self, start: date, end: date, *, invest: Decimal = Decimal(0), pension: Decimal = Decimal(0)
    ) -> None:
        bank, draw, month = self.bank, self.draw, ITALIAN[start.month - 1]
        bank.book(
            start,
            "Immobilien Lindenhof AG, Seestrasse 12, 8002 Zürich",
            Decimal(-625),
            f"Affitto {month} (metà)",
        )
        employer = (
            "ACME SWITZERLAND GMBH, 0000000001"
            if self.owner == "Lukas"
            else "Beispiel Pharma AG, 0000000002"
        )
        bank.book(start.replace(day=25), employer, self.salary, "Salario")
        insurance = Decimal("145.50") if self.owner == "Lukas" else Decimal("138.20")
        bank.book(start.replace(day=5), "Krankenversicherung Helvia AG, 6000 Luzern", -insurance)
        bank.book(start.replace(day=8), "Telco Mobile AG, Postfach, 8000 Zürich", Decimal("-19.90"))
        if self.owner == "Lukas" and start.month % 3 == 0:
            bill = _eur(draw.uniform(85, 130))
            bank.book(start.replace(day=12), "Elektrizitätswerk Talstadt, 8000 Zürich", -bill)
        if start.month == 3:
            tax = Decimal(580) if self.owner == "Lukas" else Decimal(440)
            bank.book(start.replace(day=28), "Steueramt Zürich, 8090 Zürich", -tax)
        if invest:
            bank.book(
                start.replace(day=10),
                "Interactive Brokers LLC, One Pickwick Plaza, 06830 Greenwich, Connecticut",
                -invest,
                "U1234567",
            )
        if pension:
            bank.book(start.replace(day=2), "finpension AG, 6300 Zug", -pension, "Pilastro 3a")
        days = (end - start).days + 1
        for shop, often, typical in SHOPS:
            for _ in range(self._times(often)):
                day = start + timedelta(days=draw.randrange(days))
                bank.card(day, shop, _eur(draw.uniform(0.6, 1.4) * typical))
        for shop, chance, typical in BIG:
            if draw.random() < chance:
                day = start + timedelta(days=draw.randrange(days))
                bank.card(day, shop, _eur(draw.uniform(0.7, 1.3) * typical))
        bank.book(end, "Spese per traffico pagamenti", Decimal("-2.50"))
        self._card(start, end)

    def _times(self, often: float) -> int:
        """How many times in a month something that happens `often` times a month does."""
        whole = int(often)
        return whole + (self.draw.random() < often - whole)

    def _card(self, start: date, end: date) -> None:
        """A month of card payments, topped up from the bank whenever the card runs low."""
        draw, days = self.draw, (end - start).days + 1
        payments = [
            (start + timedelta(days=draw.randrange(days)), shop, _eur(draw.uniform(0.6, 1.4) * t))
            for shop, often, t in OUT[self.owner]
            for _ in range(self._times(often))
        ]
        if draw.random() < 0.12:  # a trip
            day = start + timedelta(days=draw.randrange(days - 4))
            payments += [
                (day, "AEROSUR", _eur(draw.uniform(140, 280))),
                (day + timedelta(days=1), "Hotel Seeblick", _eur(draw.uniform(210, 390))),
                (day + timedelta(days=2), "Ristorante Al Lago", _eur(draw.uniform(55, 95))),
            ]
        for day, shop, amount in sorted(payments, key=lambda row: row[0]):
            if self.card.balance < amount + 40:
                top_up = Decimal(200) * (1 + int((amount + 40 - self.card.balance) // 200))
                self.card.top_up(day, top_up)
                self.bank.book(
                    day,
                    f"Acquisto Revolut**1234* {day:%d.%m.%Y} 07:00 Carta: 000000******0000 "
                    f"Importo: EUR {top_up:.2f}",
                    -top_up,
                )
            self.card.pay(day, shop, amount)


def _third_friday(month_start: date) -> date:
    offset = (4 - month_start.weekday()) % 7
    return month_start + timedelta(days=offset + 14)


def _option_symbol(underlying: str, expiry: date, strike: Decimal, right: Literal["C", "P"]) -> str:
    abbr = _MONTH_ABBR[expiry.month - 1]
    return f"{underlying} {expiry.day:02d}{abbr}{expiry.year % 100:02d} {strike} {right}"


def _nearest_five(price: Decimal) -> Decimal:
    return (price / Decimal(5)).quantize(Decimal(1), ROUND_HALF_UP) * Decimal(5)


@dataclass(frozen=True, slots=True)
class OptionLeg:
    symbol: str
    category: str
    currency: str
    underlying: str
    exchange: str
    expiry: date
    strike: Decimal
    right: Literal["C", "P"]
    multiplier: Decimal
    quantity: Decimal
    open_day: date
    open_price: Decimal
    mark_price: Decimal
    close_price: Decimal | None
    close_idx: int | None
    commission: Decimal
    conid: int
    extrinsic: Decimal = Decimal(0)


def _leaps_price(leg: OptionLeg, market: Market, day: date) -> Decimal:
    spot = market.close(leg.underlying, day)
    intrinsic = (
        max(Decimal(0), spot - leg.strike)
        if leg.right == "C"
        else max(Decimal(0), leg.strike - spot)
    )
    total_days = max(1, (leg.expiry - leg.open_day).days)
    rem_days = max(0, (leg.expiry - day).days)
    decay = (Decimal(rem_days) / Decimal(total_days)).sqrt()
    return max(Decimal("0.05"), (intrinsic + leg.extrinsic * decay).quantize(CENT))


def _mark_on(leg: OptionLeg, market: Market, day: date) -> Decimal:
    return _leaps_price(leg, market, day) if leg.extrinsic > 0 else leg.mark_price


def _close_on(leg: OptionLeg, market: Market, day: date) -> Decimal | None:
    return _leaps_price(leg, market, day) if leg.extrinsic > 0 else leg.close_price


_DAX_PUT_CREDIT: Mapping[
    int, tuple[tuple[str, str, str | None], tuple[str, str, str | None], bool]
] = {
    1: (("42.00", "30.00", None), ("22.00", "14.00", None), False),
    7: (("40.00", "54.00", "66.00"), ("21.00", "28.00", "34.00"), False),
    13: (("43.00", "24.00", "14.00"), ("23.00", "10.00", "5.00"), False),
    19: (("45.00", "27.00", None), ("24.00", "11.00", None), False),
    MONTHS + IMPORT_MONTHS - 1: (("41.20", "34.00", None), ("25.60", "20.00", None), True),
}
_DAX_CALL_CREDIT: Mapping[int, tuple[tuple[str, str, str | None], tuple[str, str, str | None]]] = {
    4: (("38.00", "22.00", "12.00"), ("18.00", "9.00", "4.00")),
    10: (("41.00", "25.00", None), ("20.00", "10.00", None)),
    16: (("37.00", "51.00", "62.00"), ("18.00", "26.00", "33.00")),
    22: (("40.00", "23.00", "11.00"), ("19.00", "9.50", "4.00")),
}
_DAX_PUT_RATIO: Mapping[int, tuple[tuple[str, str, str | None], tuple[str, str, str | None]]] = {
    6: (("44.00", "28.00", None), ("25.00", "13.00", None)),
    15: (("46.00", "31.00", "19.00"), ("27.00", "16.00", "8.00")),
    MONTHS - 1: (("45.00", "32.00", "21.00"), ("26.50", "17.50", "9.50")),
}
_EQUITY_SINGLES: Mapping[
    int, tuple[str, str, str, Literal["C", "P"], int, int, str, str, str | None]
] = {
    2: ("AAPL", "USD", "CBOE", "P", -1, -5, "2.60", "1.45", None),
    5: ("AAPL", "USD", "CBOE", "C", -1, 10, "2.15", "1.10", None),
    8: ("SAP", "EUR", "DTB", "C", -1, 5, "1.85", "0.95", None),
    12: ("AAPL", "USD", "CBOE", "P", -1, -5, "2.70", "3.45", "3.85"),
    17: ("SAP", "EUR", "DTB", "C", -1, 5, "2.05", "1.10", "0.70"),
    18: ("AAPL", "USD", "CBOE", "C", -1, 10, "2.40", "1.30", "0.75"),
    20: ("AAPL", "USD", "CBOE", "P", -1, -5, "2.80", "1.40", None),
    MONTHS - 1: ("AAPL", "USD", "CBOE", "C", -1, 10, "2.25", "1.35", None),
    MONTHS: ("SAP", "EUR", "DTB", "C", -1, 5, "1.95", "1.05", None),
}
_GOOG_CALL_CREDIT: Mapping[int, tuple[tuple[str, str, str | None], tuple[str, str, str | None]]] = {
    9: (("3.20", "1.80", None), ("1.40", "0.65", None)),
    17: (("3.50", "2.10", "1.10"), ("1.55", "0.80", "0.35")),
    MONTHS: (("3.40", "1.95", "0.90"), ("1.50", "0.75", "0.30")),
}
_MES_NAKED_PUTS: Mapping[int, tuple[str, str, str | None]] = {
    3: ("38.00", "24.00", None),
    8: ("42.00", "29.00", "19.00"),
    14: ("36.00", "48.00", "56.00"),
    21: ("44.00", "26.00", None),
}
_MES_CALL_RATIO: Mapping[int, tuple[tuple[str, str, str | None], tuple[str, str, str | None]]] = {
    11: (("48.00", "64.00", "72.00"), ("28.00", "44.00", "52.00")),
    MONTHS: (("46.00", "29.00", None), ("26.00", "13.00", None)),
}
_LEAPS: Mapping[int, tuple[str, str, str, int, int, int | None, str]] = {
    4: ("SAP", "EUR", "DTB", 5, 14, 14, "5.40"),
    16: ("AAPL", "USD", "CBOE", 0, 15, None, "6.80"),
}
_MARGIN_START = 12
_MARGIN_REPAY_MONTHS = frozenset({18, 22, 25})
_MARGIN_FLOOR_USD = Decimal(-3000)
_MARGIN_BUY_USD = Decimal(950)
_CREDIT_RATES = {"EUR": Decimal("0.022"), "USD": Decimal("0.038")}
_DEBIT_RATES = {"EUR": Decimal("0.042"), "USD": Decimal("0.058")}


@dataclass(slots=True)
class Broker:
    """Lukas's IBKR account: euros in every month, invested in ETFs, stocks, and options."""

    market: Market
    cash: dict[str, Decimal] = field(default_factory=lambda: {"EUR": Decimal(0), "USD": Decimal(0)})
    held: dict[str, Decimal] = field(default_factory=dict)  # shares
    cost: dict[str, Decimal] = field(default_factory=dict)  # paid in the stock's currency
    options: dict[str, OptionLeg] = field(default_factory=dict)
    next_conid: int = 20001
    prev_label: str = ""
    prev_days: int = 0
    prev_avg_cash: dict[str, Decimal] = field(
        default_factory=lambda: {"EUR": Decimal(0), "USD": Decimal(0)}
    )

    def statement(self, idx: int, start: date, end: date, deposit: Decimal) -> str:
        """One month's activity statement: interest, deposit, FX, options, buys, and dividends."""
        opening = dict(self.cash)
        interest = self._interest(start)
        after_interest = dict(self.cash)
        deposits = [
            (
                f"Deposits & Withdrawals,Data,EUR,{start.replace(day=12)},"
                f"Electronic Fund Transfer,{deposit}"
            )
        ]
        self.cash["EUR"] += deposit
        after_deposit = dict(self.cash)
        to_close = [
            leg
            for leg in self.options.values()
            if (leg.close_idx == idx) or (leg.close_idx is None and start <= leg.expiry <= end)
        ]
        to_open = self._planned_options(idx, start)
        usd_pick = "AAPL" if start.month % 4 == 1 else "GOOG" if start.month % 4 == 3 else ""
        forex = self._fx(idx, start, usd_pick, to_close, to_open)
        after_fx = dict(self.cash)
        trades: list[str] = []
        active_options: dict[str, OptionLeg] = dict(self.options)
        trades += self._close_options(start, to_close)
        trades += self._open_options(start, to_open, active_options)
        after_options = dict(self.cash)
        trades += self._buy_stocks(idx, start, usd_pick)
        dividends, withheld = self._dividends(start)
        days = (end - start).days + 1
        self._record_average_cash(
            start,
            days,
            (
                (2, opening),
                (9, after_interest),
                (1, after_deposit),
                (1, after_fx),
                (1, after_options),
                (days - 14, self.cash),
            ),
        )
        return "\n".join(
            [
                "Statement,Header,Field Name,Field Value",
                "Statement,Data,BrokerName,Interactive Brokers Ireland Limited",
                "Statement,Data,Title,Activity Statement",
                (
                    f'Statement,Data,Period,"{start:%B} {start.day}, {start.year} - '
                    f'{end:%B} {end.day}, {end.year}"'
                ),
                "Account Information,Header,Field Name,Field Value",
                "Account Information,Data,Name,Lukas Meier",
                "Account Information,Data,Account,U1234567",
                "Account Information,Data,Base Currency,EUR",
                "Cash Report,Header,Currency Summary,Currency,Total,Securities,Futures",
                *(
                    f"Cash Report,Data,{label},{currency},{amount},{amount},0"
                    for currency in sorted(self.cash)
                    for label, amount in (
                        ("Starting Cash", opening[currency]),
                        ("Ending Cash", self.cash[currency]),
                    )
                ),
                (
                    "Open Positions,Header,DataDiscriminator,Asset Category,Currency,Symbol,"
                    "Quantity,Mult,Cost Price,Cost Basis,Close Price,Value,Unrealized P/L,"
                    "Unrealized P/L %,Code"
                ),
                *self._positions(end),
                *self._option_positions(end),
                (
                    "Trades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,"
                    "Quantity,T. Price,C. Price,Proceeds,Comm/Fee,Basis,Realized P/L,"
                    "Realized P/L %,MTM P/L,Code"
                ),
                *trades,
                (
                    "Trades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,"
                    "Quantity,T. Price,,Proceeds,Comm in EUR,,,,MTM in EUR,Code"
                ),
                *forex,
                "Deposits & Withdrawals,Header,Currency,Settle Date,Description,Amount",
                *deposits,
                "Dividends,Header,Currency,Date,Description,Amount",
                *dividends,
                "Withholding Tax,Header,Currency,Date,Description,Amount,Code",
                *withheld,
                "Interest,Header,Currency,Date,Description,Amount",
                *interest,
                (
                    "Financial Instrument Information,Header,Asset Category,Symbol,Description,"
                    "Conid,Security ID,Underlying,Listing Exch,Multiplier,Type,Code"
                ),
                (
                    "Financial Instrument Information,Data,Stocks,AAPL,APPLE INC,1001,US0378331005,"
                    "AAPL,NASDAQ,1,COMMON,"
                ),
                (
                    "Financial Instrument Information,Data,Stocks,VWCE,"
                    "VANGUARD FTSE ALL-WORLD,1003,IE00BK5BQT80,VWCE,IBIS,1,ETF,"
                ),
                (
                    "Financial Instrument Information,Data,Stocks,GOOG,ALPHABET INC-CL C,1004,"
                    "US02079K1079,GOOG,NASDAQ,1,COMMON,"
                ),
                (
                    "Financial Instrument Information,Data,Stocks,SAP,SAP SE,1005,"
                    "DE0007164600,SAP,IBIS,1,COMMON,"
                ),
                *self._option_info(active_options),
                "",
            ]
        )

    def _interest(self, start: date) -> list[str]:
        if not self.prev_days:
            return []
        paid_on = start.replace(day=3)
        rows: list[str] = []
        for ccy in sorted(self.cash):
            avg = self.prev_avg_cash[ccy]
            if avg < Decimal(-50):
                amount = -(
                    abs(avg) * _DEBIT_RATES[ccy] * Decimal(self.prev_days) / Decimal(365)
                ).quantize(CENT)
                kind = "Debit"
            elif avg > Decimal(150):
                amount = (
                    avg * _CREDIT_RATES[ccy] * Decimal(self.prev_days) / Decimal(365)
                ).quantize(CENT)
                kind = "Credit"
            else:
                continue
            if amount == 0:
                continue
            self.cash[ccy] += amount
            rows.append(
                f"Interest,Data,{ccy},{paid_on},"
                f"{ccy} {kind} Interest for {self.prev_label},{amount}"
            )
        return rows

    def _record_average_cash(
        self,
        start: date,
        days: int,
        stages: Sequence[tuple[int, Mapping[str, Decimal]]],
    ) -> None:
        self.prev_label = f"{start:%b-%Y}"
        self.prev_days = days
        self.prev_avg_cash = {
            ccy: sum((balances[ccy] * weight for weight, balances in stages), Decimal(0))
            / Decimal(days)
            for ccy in self.cash
        }

    def _new_conid(self) -> int:
        conid = self.next_conid
        self.next_conid += 1
        return conid

    def _make_leg(
        self,
        *,
        category: str,
        currency: str,
        underlying: str,
        exchange: str,
        expiry: date,
        strike: Decimal,
        right: Literal["C", "P"],
        multiplier: Decimal,
        quantity: Decimal,
        open_day: date,
        prices_spec: tuple[str, str, str | None],
        commission: Decimal,
        close_idx: int | None = None,
        extrinsic: Decimal = Decimal(0),
    ) -> OptionLeg:
        opened, mark, closed = prices_spec
        return OptionLeg(
            symbol=_option_symbol(underlying, expiry, strike, right),
            category=category,
            currency=currency,
            underlying=underlying,
            exchange=exchange,
            expiry=expiry,
            strike=strike,
            right=right,
            multiplier=multiplier,
            quantity=quantity,
            open_day=open_day,
            open_price=Decimal(opened),
            mark_price=Decimal(mark),
            close_price=Decimal(closed) if closed is not None else None,
            close_idx=close_idx,
            commission=commission,
            conid=self._new_conid(),
            extrinsic=extrinsic,
        )

    def _planned_options(self, idx: int, start: date) -> list[OptionLeg]:
        open_day = start.replace(day=14)
        return [
            *self._dax_legs(idx, start, open_day),
            *self._equity_legs(idx, start, open_day),
            *self._mes_legs(idx, start, open_day),
            *self._leaps_legs(idx, start, open_day),
        ]

    def _dax_legs(self, idx: int, start: date, open_day: date) -> list[OptionLeg]:
        base = Decimal(21000 + (idx // 3) * 200)
        specs: list[
            tuple[date, Literal["C", "P"], Decimal, Decimal, tuple[str, str, str | None]]
        ] = []
        if idx in _DAX_PUT_CREDIT:
            short_px, long_px, two_months = _DAX_PUT_CREDIT[idx]
            expiry = _third_friday(_month(start, 2 if two_months else 1))
            specs += [
                (expiry, "P", Decimal(-1), base, short_px),
                (expiry, "P", Decimal(1), base - Decimal(500), long_px),
            ]
        if idx in _DAX_CALL_CREDIT:
            short_px, long_px = _DAX_CALL_CREDIT[idx]
            expiry = _third_friday(_month(start, 1))
            specs += [
                (expiry, "C", Decimal(-1), base + Decimal(600), short_px),
                (expiry, "C", Decimal(1), base + Decimal(1100), long_px),
            ]
        if idx in _DAX_PUT_RATIO:
            long_px, short_px = _DAX_PUT_RATIO[idx]
            expiry = _third_friday(_month(start, 1))
            specs += [
                (expiry, "P", Decimal(1), base, long_px),
                (expiry, "P", Decimal(-2), base - Decimal(500), short_px),
            ]
        return [
            self._make_leg(
                category=_EQUITY_OPTIONS,
                currency="EUR",
                underlying="DAX",
                exchange="DTB",
                expiry=expiry,
                strike=strike,
                right=right,
                multiplier=Decimal(5),
                quantity=qty,
                open_day=open_day,
                prices_spec=px,
                commission=Decimal("-2.00") * abs(qty),
            )
            for expiry, right, qty, strike, px in specs
        ]

    def _equity_legs(self, idx: int, start: date, open_day: date) -> list[OptionLeg]:
        legs: list[OptionLeg] = []
        expiry = _third_friday(_month(start, 1))
        if idx in _EQUITY_SINGLES:
            sym, ccy, exch, right, qty_int, offset, opened, mark, closed = _EQUITY_SINGLES[idx]
            strike = _nearest_five(self.market.close(sym, open_day)) + Decimal(offset)
            legs.append(
                self._make_leg(
                    category=_EQUITY_OPTIONS,
                    currency=ccy,
                    underlying=sym,
                    exchange=exch,
                    expiry=expiry,
                    strike=strike,
                    right=right,
                    multiplier=Decimal(100),
                    quantity=Decimal(qty_int),
                    open_day=open_day,
                    prices_spec=(opened, mark, closed),
                    commission=Decimal("-1.05"),
                )
            )
        if idx in _GOOG_CALL_CREDIT:
            short_px, long_px = _GOOG_CALL_CREDIT[idx]
            base = _nearest_five(self.market.close("GOOG", open_day)) + Decimal(10)
            for qty, strike, px in (
                (Decimal(-1), base, short_px),
                (Decimal(1), base + Decimal(10), long_px),
            ):
                legs.append(
                    self._make_leg(
                        category=_EQUITY_OPTIONS,
                        currency="USD",
                        underlying="GOOG",
                        exchange="CBOE",
                        expiry=expiry,
                        strike=strike,
                        right="C",
                        multiplier=Decimal(100),
                        quantity=qty,
                        open_day=open_day,
                        prices_spec=px,
                        commission=Decimal("-1.05"),
                    )
                )
        return legs

    def _mes_legs(self, idx: int, start: date, open_day: date) -> list[OptionLeg]:
        legs: list[OptionLeg] = []
        expiry = _third_friday(_month(start, 1))
        strike = Decimal(5700 + (idx // 4) * 100)
        if idx in _MES_NAKED_PUTS:
            legs.append(
                self._make_leg(
                    category=_FUTURES_OPTIONS,
                    currency="USD",
                    underlying="MES",
                    exchange="CME",
                    expiry=expiry,
                    strike=strike,
                    right="P",
                    multiplier=Decimal(5),
                    quantity=Decimal(-1),
                    open_day=open_day,
                    prices_spec=_MES_NAKED_PUTS[idx],
                    commission=Decimal("-1.62"),
                )
            )
        if idx in _MES_CALL_RATIO:
            long_px, short_px = _MES_CALL_RATIO[idx]
            for qty, leg_strike, px in (
                (Decimal(1), strike + Decimal(200), long_px),
                (Decimal(-2), strike + Decimal(350), short_px),
            ):
                legs.append(
                    self._make_leg(
                        category=_FUTURES_OPTIONS,
                        currency="USD",
                        underlying="MES",
                        exchange="CME",
                        expiry=expiry,
                        strike=leg_strike,
                        right="C",
                        multiplier=Decimal(5),
                        quantity=qty,
                        open_day=open_day,
                        prices_spec=px,
                        commission=Decimal("-1.62") * abs(qty),
                    )
                )
        return legs

    def _leaps_legs(self, idx: int, start: date, open_day: date) -> list[OptionLeg]:
        if idx not in _LEAPS:
            return []
        sym, ccy, exch, offset, months_out, close_idx, extrinsic_text = _LEAPS[idx]
        expiry = _third_friday(_month(start, months_out))
        spot = self.market.close(sym, open_day)
        strike = _nearest_five(spot) + Decimal(offset)
        extrinsic = Decimal(extrinsic_text)
        intrinsic = max(Decimal(0), spot - strike)
        opened = str((intrinsic + extrinsic).quantize(CENT))
        return [
            self._make_leg(
                category=_EQUITY_OPTIONS,
                currency=ccy,
                underlying=sym,
                exchange=exch,
                expiry=expiry,
                strike=strike,
                right="C",
                multiplier=Decimal(100),
                quantity=Decimal(1),
                open_day=open_day,
                prices_spec=(opened, opened, opened),
                commission=Decimal("-1.05"),
                close_idx=close_idx,
                extrinsic=extrinsic,
            )
        ]

    def _option_outflow(
        self,
        currency: str,
        start: date,
        to_close: Sequence[OptionLeg],
        to_open: Sequence[OptionLeg],
    ) -> Decimal:
        close_day = start.replace(day=14)
        net = Decimal(0)
        for leg in to_close:
            price = _close_on(leg, self.market, close_day)
            if leg.currency == currency and price is not None:
                net += leg.quantity * leg.multiplier * price + leg.commission
        for leg in to_open:
            if leg.currency == currency:
                net += -(leg.quantity * leg.multiplier * leg.open_price) + leg.commission
        return max(Decimal(0), -net)

    def _fx(
        self,
        idx: int,
        start: date,
        usd_pick: str,
        to_close: Sequence[OptionLeg],
        to_open: Sequence[OptionLeg],
    ) -> list[str]:
        needed_eur = self._option_outflow("EUR", start, to_close, to_open)
        fx_day = start.replace(day=13)
        eur_per_usd = (self.market.rate("USD", fx_day) / self.market.rate("EUR", fx_day)).quantize(
            Decimal("0.0001")
        )
        eur_reserve = needed_eur + Decimal(260)
        max_affordable = ((self.cash["EUR"] - eur_reserve) / eur_per_usd).quantize(
            Decimal(1), ROUND_DOWN
        )
        if idx >= _MARGIN_START:
            if idx not in _MARGIN_REPAY_MONTHS or self.cash["USD"] >= 0:
                return []
            target = ((self.cash["EUR"] * Decimal("0.38")) / eur_per_usd).quantize(
                Decimal(1), ROUND_DOWN
            )
            dollars = min(target, max_affordable)
        else:
            needed_usd = self._option_outflow("USD", start, to_close, to_open)
            shortfall = max(Decimal(0), needed_usd + Decimal(40) - self.cash["USD"])
            if not usd_pick and shortfall <= 0:
                return []
            regular = (
                ((self.cash["EUR"] * Decimal("0.42")) / eur_per_usd).quantize(
                    Decimal(1), ROUND_DOWN
                )
                if usd_pick
                else Decimal(0)
            )
            top_up = (
                (shortfall + Decimal(1)).quantize(Decimal(1), ROUND_DOWN)
                if shortfall > 0
                else Decimal(0)
            )
            dollars = min(max(regular, top_up), max_affordable)
        if dollars <= 0:
            return []
        paid = -(dollars * eur_per_usd)
        self.cash["EUR"] += paid - 1
        self.cash["USD"] += dollars
        return [
            (
                f'Trades,Data,Order,Forex,EUR,USD.EUR,"{fx_day}, 09:42:07",{dollars},'
                f"{eur_per_usd},,{paid},-1,,,,0,"
            )
        ]

    def _close_options(self, start: date, to_close: Sequence[OptionLeg]) -> list[str]:
        rows: list[str] = []
        close_day = start.replace(day=14)
        for leg in to_close:
            del self.options[leg.symbol]
            close_qty = -leg.quantity
            price = _close_on(leg, self.market, close_day)
            if price is None:
                rows.append(
                    f"Trades,Data,Order,{leg.category},{leg.currency},{leg.symbol},"
                    f'"{leg.expiry}, 16:00:00",{close_qty},0,0,0,0,0,0,0,0,C;Ep'
                )
            else:
                proceeds = -(close_qty * leg.multiplier * price)
                self.cash[leg.currency] += proceeds + leg.commission
                rows.append(
                    f"Trades,Data,Order,{leg.category},{leg.currency},{leg.symbol},"
                    f'"{close_day}, 14:20:00",{close_qty},{price},{price},'
                    f"{proceeds},{leg.commission},{-proceeds - leg.commission},0,0,0,C"
                )
        return rows

    def _open_options(
        self,
        start: date,
        to_open: Sequence[OptionLeg],
        active_options: dict[str, OptionLeg],
    ) -> list[str]:
        rows: list[str] = []
        open_day = start.replace(day=14)
        for leg in to_open:
            proceeds = -(leg.quantity * leg.multiplier * leg.open_price)
            self.cash[leg.currency] += proceeds + leg.commission
            self.options[leg.symbol] = leg
            active_options[leg.symbol] = leg
            rows.append(
                f"Trades,Data,Order,{leg.category},{leg.currency},{leg.symbol},"
                f'"{open_day}, 14:15:00",{leg.quantity},{leg.open_price},{leg.open_price},'
                f"{proceeds},{leg.commission},{-proceeds - leg.commission},0,0,0,O"
            )
        return rows

    def _buy_stocks(self, idx: int, start: date, usd_pick: str) -> list[str]:
        buys: list[tuple[str, Decimal]] = [("VWCE", Decimal("0.55"))]
        if start.month % 4 == 2:
            buys.append(("SAP", Decimal("0.70")))
        elif usd_pick:
            buys.append((usd_pick, Decimal("0.9")))
        trade_day = start.replace(day=15)
        rows: list[str] = []
        for symbol, share in buys:
            ccy = STOCKS[symbol][0]
            price = self.market.close(symbol, trade_day)
            if ccy == "USD" and idx >= _MARGIN_START:
                budget = min(_MARGIN_BUY_USD, max(Decimal(0), self.cash["USD"] - _MARGIN_FLOOR_USD))
                quantity = (budget / price).quantize(Decimal(1), ROUND_DOWN)
            else:
                reserve = Decimal(260) if ccy == "EUR" else Decimal(5)
                quantity = ((self.cash[ccy] - reserve) * share / price).quantize(
                    Decimal(1), ROUND_DOWN
                )
            if quantity <= 0:
                continue
            proceeds = -(quantity * price)
            self.cash[ccy] += proceeds - 1
            self.held[symbol] = self.held.get(symbol, Decimal(0)) + quantity
            self.cost[symbol] = self.cost.get(symbol, Decimal(0)) - proceeds + 1
            rows.append(
                f'Trades,Data,Order,Stocks,{ccy},{symbol},"{trade_day}, 15:31:07",{quantity},'
                f"{price},{price},{proceeds},-1,{-proceeds + 1},0,0,0,O"
            )
        return rows

    def _dividends(self, start: date) -> tuple[list[str], list[str]]:
        if start.month % 3 != 0 or not self.held.get("VWCE"):
            return [], []
        paid_on = start.replace(day=22)
        gross = (self.held["VWCE"] * Decimal("0.34")).quantize(CENT)
        tax = -(gross * Decimal("0.15")).quantize(CENT)
        self.cash["EUR"] += gross + tax
        what = "VWCE(IE00BK5BQT80) Cash Dividend EUR 0.34 per Share"
        return (
            [f"Dividends,Data,EUR,{paid_on},{what} (Ordinary Dividend),{gross}"],
            [f"Withholding Tax,Data,EUR,{paid_on},{what} - Tax,{tax},"],
        )

    def _positions(self, end: date) -> Iterator[str]:
        for symbol, quantity in sorted(self.held.items()):
            ccy = STOCKS[symbol][0]
            close = self.market.close(symbol, end)
            cost = self.cost[symbol].quantize(CENT)
            value = (quantity * close).quantize(CENT)
            gain = value - cost
            yield (
                f"Open Positions,Data,Summary,Stocks,{ccy},{symbol},{quantity},1,"
                f"{(cost / quantity).quantize(CENT)},{cost},{close},{value},{gain},"
                f"{(gain / cost * 100).quantize(CENT)},"
            )

    def _option_positions(self, end: date) -> Iterator[str]:
        for leg in sorted(self.options.values(), key=lambda item: item.symbol):
            mark = _mark_on(leg, self.market, end)
            cost = (leg.quantity * leg.multiplier * leg.open_price).quantize(CENT)
            value = (leg.quantity * leg.multiplier * mark).quantize(CENT)
            gain = value - cost
            pct = (gain / abs(cost) * 100).quantize(CENT)
            yield (
                f"Open Positions,Data,Summary,{leg.category},{leg.currency},{leg.symbol},"
                f"{leg.quantity},{leg.multiplier},{leg.open_price},{cost},{mark},"
                f"{value},{gain},{pct},"
            )

    def _option_info(self, active: Mapping[str, OptionLeg]) -> Iterator[str]:
        if not active:
            return
        yield (
            "Financial Instrument Information,Header,Asset Category,Symbol,Description,Conid,"
            "Underlying,Listing Exch,Multiplier,Expiry,Delivery Month,Type,Strike,Code"
        )
        for leg in sorted(active.values(), key=lambda item: item.symbol):
            yield (
                f"Financial Instrument Information,Data,{leg.category},{leg.symbol},{leg.symbol},"
                f"{leg.conid},{leg.underlying},{leg.exchange},{leg.multiplier},"
                f"{leg.expiry},{leg.expiry:%Y-%m},{leg.right},{leg.strike},"
            )


@dataclass(slots=True)
class Pension:
    """Anna's finpension 3a: a deposit a month, invested at once in two funds, 60 to 40."""

    market: Market
    balance: Decimal = Decimal(0)
    paid: Decimal = Decimal(0)  # every deposit so far, which the fee is a part of
    rows: list[str] = field(default_factory=list)

    def month(self, start: date, end: date, deposit: Decimal) -> None:
        self._row(start.replace(day=3), "Deposit", deposit)
        self.paid += deposit
        day = start.replace(day=4)
        for (isin, (symbol, name, *_)), share in zip(FUNDS.items(), ("0.6", "0.4"), strict=True):
            price = self.market.close(symbol, day)
            units = (deposit * Decimal(share) / price).quantize(Decimal("0.001"), ROUND_DOWN)
            self._row(day, "Buy", -(units * price), (name, isin, units, price))
        if end.month % 3 == 0:
            fee = (self.paid * Decimal("0.0004")).quantize(Decimal("0.0001"))
            self._row(end, "Flat-rate administrative fee", -fee)

    def _row(
        self,
        day: date,
        category: str,
        flow: Decimal,
        fund: tuple[str, str, Decimal, Decimal] | None = None,
    ) -> None:
        self.balance += flow
        name, isin, units, price = (
            (f"ALPHA (CH) Index Fund - {fund[0]} I-acc", fund[1], str(fund[2]), str(fund[3]))
            if fund
            else ("", "", "", "")
        )
        self.rows.append(
            f"{day}\t{category}\t{name}\t{isin}\t{units}\tCHF\t1\t{price}\t{flow}\t{self.balance}"
        )

    def statement(self) -> str:
        return "\n".join(
            [
                (
                    "Date\tCategory\tAsset Name\tISIN\tNumber of Shares\tAsset Currency\t"
                    "Currency Rate\tAsset Price in CHF\tCash Flow\tBalance"
                ),
                *self.rows,
                "",
            ]
        )


def main(argv: Sequence[str], out: TextIO) -> int:
    real_benchmarks = "--real-benchmarks" in argv
    args = [arg for arg in argv if arg != "--real-benchmarks"]
    folder = Path(args[0]) if args else DEFAULT
    try:
        built = build(folder, out, real_benchmarks=real_benchmarks)
    except (RefusedError, prices.PriceError) as exc:
        out.write(f"error: {exc}\n")
        return 1
    out.write(f"Serve it with:\n  {built.serve()}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], sys.stdout))
