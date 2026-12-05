import sqlite3
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from scrooge import categories, costs, query
from scrooge.costs import Account, Cost
from scrooge.models import Kind, Transaction
from scrooge.storage import db, store
from tests.storage.helpers import CLOSED_AT, OWNER, PARTNER, close, txn

START, END = date(2025, 1, 1), date(2026, 8, 31)
USD = {"account": "IBKR USD", "currency": "USD", "source_file": "ibkr.csv"}
GBP = {"account": "IBKR GBP", "currency": "GBP", "source_file": "ibkr gbp.csv"}
FUND = {"account": "Finpension", "source_file": "finpension.csv"}
COMMISSION = {"kind": Kind.COMMISSION, "category": categories.FEES}
TAX = {"kind": Kind.TAX, "category": categories.WITHHOLDING_TAX}
DIVIDEND = {"kind": Kind.DIVIDEND, "category": categories.DIVIDENDS}
INTEREST = {"kind": Kind.INTEREST, "category": categories.INTEREST}


def row(amount: str, day: date, ref: str, **fields: Any) -> Transaction:
    return txn(amount, date=day, source_ref=ref, counterparty="ACME", **fields)


LUKAS_USD = [
    row("100", date(2025, 3, 15), "1", **DIVIDEND, **USD),
    row("-2", date(2025, 3, 15), "2", **COMMISSION, **USD),
    row("100", date(2026, 3, 16), "3", **DIVIDEND, **USD),
    row("-15", date(2026, 3, 16), "4", **TAX, **USD),
    row("-3", date(2026, 3, 16), "5", **COMMISSION, **USD),
    # A commission refunded lowers what commissions cost.
    row("1", date(2026, 6, 1), "6", **COMMISSION, **USD),
    # Broker debit interest counts as a cost; broker credit interest does not.
    row("-10", date(2026, 6, 3), "7", **INTEREST, **USD),
    row("4", date(2026, 6, 4), "8", **INTEREST, **USD),
]
# No rate is stored for pounds: this commission cannot be converted.
LUKAS_GBP = [row("-7", date(2026, 5, 4), "1", **COMMISSION, **GBP)]
LUKAS_FUND = [
    row("50", date(2026, 4, 10), "1", **DIVIDEND, **FUND),
    row("-10", date(2026, 4, 10), "2", **COMMISSION, **FUND),
]
LUKAS = [
    # A bank's fee and overdraft interest are no cost of investing; tax withheld is.
    row("-5", date(2026, 5, 1), "1", **COMMISSION),
    row("5", date(2026, 5, 31), "2", **INTEREST),
    row("-1.75", date(2026, 5, 31), "3", **TAX),
    row("-3", date(2026, 6, 15), "4", **INTEREST),
]
ANNA_USD = [row("-4", date(2026, 2, 2), "1", **COMMISSION, **USD)]
# A commission refunded in full: the account cost nothing, and is not listed.
TASTY = {"account": "Tastytrade", "currency": "USD", "source_file": "tastytrade.csv"}
ANNA_TASTY = [
    row("-2", date(2026, 4, 1), "1", **COMMISSION, **TASTY),
    row("2", date(2026, 4, 2), "2", **COMMISSION, **TASTY),
]
# More refunded than charged: the account is listed, its cost below zero.
ANNA_FUND = [
    row("-1", date(2026, 3, 1), "1", **COMMISSION, account="Finpension 3a"),
    row("3", date(2026, 6, 1), "2", **COMMISSION, account="Finpension 3a"),
]


@pytest.fixture(scope="module")
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    files = (("ibkr", LUKAS_USD), ("ibkr", LUKAS_GBP), ("finpension", LUKAS_FUND))
    close(connection, OWNER, (START, END), END, *files, ("migros", LUKAS))
    close(
        connection,
        PARTNER,
        (date(2026, 1, 1), END),
        END,
        ("ibkr", ANNA_USD),
        ("tastytrade", ANNA_TASTY),
        ("finpension", ANNA_FUND),
    )
    for day, currency, rate in (
        (date(2025, 1, 1), "EUR", "0.95"),
        (date(2025, 3, 14), "USD", "0.80"),
        (date(2026, 3, 16), "USD", "0.90"),
    ):
        store.set_rate(connection, day, currency, Decimal(rate), source="fetched:yahoo")
    yield connection
    connection.close()


def cost(commissions: str, tax: str, interest: str = "0") -> Cost:
    return Cost(Decimal(commissions), Decimal(tax), Decimal(interest))


def test_each_year_has_its_commissions_and_tax_each_row_at_its_day_s_rate(
    conn: sqlite3.Connection,
) -> None:
    shown = costs.run(conn, owner=OWNER, currency="CHF")
    assert (shown.currency, shown.through) == ("CHF", END)
    # Dollars at 0.80, then at 0.90 from March 2026; the bank's fee and overdraft interest are
    # not there, nor the commission in pounds. Broker debit interest (-10 USD at 0.90 = 9.00 CHF)
    # is counted; broker credit interest (+4 USD at 0.90 = 3.60 CHF) goes to `paid`, not costs.
    first, second = shown.years
    assert (first.year, first.cost, first.paid, first.last) == (
        2025,
        cost("1.60", "0", "0"),
        Decimal(80),
        date(2025, 12, 31),
    )
    assert first.whole
    assert first.tax_share == 0
    assert (second.year, second.cost, second.paid, second.last) == (
        2026,
        cost("11.80", "15.25", "9.00"),
        Decimal("148.60"),
        END,
    )
    assert second.cost.total == Decimal("36.05")
    # The year of the last day committed is counted so far.
    assert not second.whole
    # Not rounded: it is rounded once, where it is shown; tax_share stays tax / paid.
    assert second.tax_share == Decimal("15.25") / Decimal("148.60")
    assert shown.totals == cost("13.40", "15.25", "9.00")
    assert shown.paid == Decimal("228.60")
    assert shown.tax_share == Decimal("15.25") / Decimal("228.60")


def test_each_account_what_cost_the_most_first(conn: sqlite3.Connection) -> None:
    assert costs.run(conn, owner=OWNER, currency="CHF").accounts == (
        Account(OWNER, "IBKR USD", "IBKR USD", cost("3.40", "13.50", "9.00"), broker=True),
        Account(OWNER, "Finpension", "Finpension", cost("10.00", "0", "0"), broker=True),
        # A bank's: only its tax withheld counts, not its fee or overdraft interest.
        Account(OWNER, "Migros", "Migros", cost("0", "1.75", "0"), broker=False),
    )


def test_both_people_together_name_their_accounts_of_a_name_after_each(
    conn: sqlite3.Connection,
) -> None:
    shown = costs.run(conn, currency="CHF")
    assert [year.cost for year in shown.years] == [
        cost("1.60", "0", "0"),
        cost("13.00", "15.25", "9.00"),
    ]
    assert [(each.name, each.owner, each.cost) for each in shown.accounts] == [
        (f"IBKR USD ({OWNER})", OWNER, cost("3.40", "13.50", "9.00")),
        ("Finpension", OWNER, cost("10.00", "0", "0")),
        (f"IBKR USD ({PARTNER})", PARTNER, cost("3.20", "0", "0")),
        ("Migros", OWNER, cost("0", "1.75", "0")),
        ("Finpension 3a", PARTNER, cost("-2.00", "0", "0")),
    ]
    # Her figures alone: her statements start in 2026, and nothing was paid her.
    hers = costs.run(conn, owner=PARTNER, currency="CHF")
    assert [year.year for year in hers.years] == [2026]
    assert hers.accounts == (
        Account(PARTNER, "IBKR USD", "IBKR USD", cost("3.20", "0", "0"), broker=True),
        Account(PARTNER, "Finpension 3a", "Finpension 3a", cost("-2.00", "0", "0"), broker=True),
    )
    assert hers.tax_share is None


def test_rows_in_a_currency_without_a_rate_are_left_out_and_said(conn: sqlite3.Connection) -> None:
    said = "no exchange rate is stored for GBP"
    assert costs.run(conn, owner=OWNER, currency="CHF").missing == (said,)
    # In pounds, only the pounds are counted.
    pounds = costs.run(conn, owner=OWNER, currency="GBP")
    assert pounds.totals == cost("7.00", "0", "0")
    assert pounds.paid == 0
    assert [each.account for each in pounds.accounts] == ["IBKR GBP"]
    # Nothing else can be: no rate is stored for pounds.
    assert pounds.missing == (said,)


def test_nothing_committed_costs_nothing() -> None:
    empty = db.connect(":memory:")
    db.migrate(empty, CLOSED_AT)
    shown = costs.run(empty)
    assert (shown.through, shown.years, shown.totals, shown.accounts, shown.currency) == (
        None,
        (),
        costs.NOTHING,
        (),
        "EUR",
    )


def test_the_rows_behind_the_commissions_are_those_of_broker_accounts(
    conn: sqlite3.Connection,
) -> None:
    """What the panel's link to a year's commissions lists: the bank's fee is not there."""
    wanted = query.Filter(
        owner=OWNER, category=categories.FEES, account_kinds=query.ACCOUNTS["broker"]
    )
    found = query.run(conn, wanted).rows
    assert {row.account for row in found} == {"IBKR USD", "IBKR GBP", "Finpension"}
    every = query.run(conn, query.Filter(owner=OWNER, category=categories.FEES)).rows
    assert {row.account for row in every} - {row.account for row in found} == {"Migros"}
    banks = query.Filter(owner=OWNER, account_kinds=query.ACCOUNTS["bank"])
    assert {row.account for row in query.run(conn, banks).rows} == {"Migros"}
