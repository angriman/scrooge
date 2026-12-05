"""Tests for broker margin debt and debit interest tracking (`scrooge.debt`)."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from scrooge import categories, debt, networth, performance, query, staging
from scrooge.models import CashBalance, Kind, SecurityTrade, Transaction
from scrooge.storage import db, store
from tests.storage.helpers import CLOSED_AT, OWNER, PARTNER, batch, statement, trade, txn
from tests.test_networth import price

_INTEREST = {"kind": Kind.INTEREST, "category": categories.INTEREST}


def _commit(
    conn: sqlite3.Connection,
    owner: str,
    start: date,
    end: date,
    *stmts: tuple[str, list[Transaction], list[CashBalance]],
) -> None:
    built = []
    for n, (source, rows, balances) in enumerate(stmts, 1):
        fname = f"{owner}_{source}_{start}_{n}.csv"
        stamped = [replace(row, source_file=fname) for row in rows]
        built.append(statement(source, stamped, balances, filename=fname, month=start, end=end))
    staging.stage(conn, batch(*built, owner=owner, month=start, end=end), CLOSED_AT)
    staging.commit(conn, owner=owner, now=CLOSED_AT)


def _fresh_db() -> sqlite3.Connection:
    conn = db.connect(":memory:")
    db.migrate(conn, CLOSED_AT)
    return conn


def test_empty_db_and_unlevered_broker_are_inactive() -> None:
    conn = _fresh_db()
    empty = debt.run(conn, currency="CHF")
    assert not empty.active
    assert (empty.first, empty.last, empty.daily, empty.months, empty.accounts) == (
        None,
        None,
        (),
        (),
        (),
    )
    assert (empty.current_debt, empty.interest_paid, empty.ltv, empty.leverage, empty.apr) == (
        Decimal("0.00"),
        Decimal("0.00"),
        None,
        None,
        None,
    )

    # Bank overdraft + card debt + unlevered broker with credit interest -> still inactive!
    _commit(
        conn,
        OWNER,
        date(2026, 1, 1),
        date(2026, 3, 31),
        (
            "migros",
            [
                txn("-200", date=date(2026, 1, 10), source_ref="m1"),
                txn("-5.00", date=date(2026, 2, 1), source_ref="m2", **_INTEREST),
            ],
            [CashBalance("Migros", "CHF", Decimal(100), Decimal(-105))],
        ),
        (
            "swisscard",
            [txn("-80", date=date(2026, 2, 5), account="Swisscard", source_ref="c1")],
            [CashBalance("Swisscard", "CHF", Decimal(0), Decimal(-80))],
        ),
        (
            "ibkr",
            [
                txn(
                    "12.50",
                    date=date(2026, 2, 3),
                    account="IBKR CHF",
                    currency="CHF",
                    source_ref="i1",
                    **_INTEREST,
                )
            ],
            [CashBalance("IBKR CHF", "CHF", Decimal(1000), Decimal("1012.50"))],
        ),
    )
    shown = debt.run(conn, owner=OWNER, currency="CHF", range_="ytd")
    assert not shown.active
    assert shown.current_debt == Decimal("0.00")
    assert shown.interest_paid == Decimal("0.00")
    assert shown.accounts == ()
    assert len(shown.months) == 3
    conn.close()


def test_no_overlap_calendar_year_returns_inactive() -> None:
    conn = _fresh_db()
    _commit(
        conn,
        OWNER,
        date(2026, 1, 1),
        date(2026, 3, 31),
        (
            "ibkr",
            [],
            [CashBalance("IBKR CHF", "CHF", Decimal(-1000), Decimal(-1000))],
        ),
    )
    shown = debt.run(conn, owner=OWNER, currency="CHF", range_="2024")
    assert not shown.active
    assert (shown.first, shown.last) == (None, None)
    conn.close()


def test_bank_only_db_returns_inactive_with_window_bounds() -> None:
    conn = _fresh_db()
    _commit(
        conn,
        OWNER,
        date(2026, 1, 1),
        date(2026, 1, 31),
        (
            "migros",
            [txn("-50", date=date(2026, 1, 10), source_ref="m1")],
            [CashBalance("Migros", "CHF", Decimal(200), Decimal(150))],
        ),
    )
    shown = debt.run(conn, owner=OWNER, currency="CHF", range_="ytd")
    assert not shown.active
    assert (shown.first, shown.last) == (date(2026, 1, 1), date(2026, 1, 31))
    conn.close()


def test_multi_currency_non_netting_ltv_leverage_and_pension_exclusion() -> None:
    conn = _fresh_db()
    # IBKR holds +10,000 USD cash, -5,060 CHF margin debt, and 200 ACME shares at 100 USD.
    # At USD/CHF = 0.80, positive USD cash must not mask CHF margin debt, and Finpension 3a
    # must stay excluded from gross securities and net broker equity.
    buy_acme: SecurityTrade = trade(
        "-20000",
        "ACME",
        "200",
        date=date(2026, 1, 1),
        account="IBKR USD",
        currency="USD",
        price=Decimal(100),
        source_ref="t1",
    )
    buy_3a: SecurityTrade = trade(
        "-10000",
        "CH0000000011",
        "10",
        date=date(2026, 1, 1),
        account="Finpension",
        currency="CHF",
        price=Decimal(1000),
        asset_tab="Funds",
        source_file="finpension.csv",
        source_ref="f1",
    )
    _commit(
        conn,
        OWNER,
        date(2026, 1, 1),
        date(2026, 3, 31),
        (
            "ibkr",
            [
                buy_acme,
                txn(
                    "-60.00",
                    date=date(2026, 3, 3),
                    account="IBKR CHF",
                    currency="CHF",
                    source_ref="int1",
                    **_INTEREST,
                ),
            ],
            [
                CashBalance("IBKR USD", "USD", Decimal(30000), Decimal(10000)),
                CashBalance("IBKR CHF", "CHF", Decimal(-5000), Decimal(-5060)),
            ],
        ),
        (
            "finpension",
            [buy_3a],
            [CashBalance("Finpension", "CHF", Decimal(15000), Decimal(5000))],
        ),
    )
    store.set_rate(conn, date(2026, 1, 1), "USD", Decimal("0.80"), source="fetched:yahoo")
    price(conn, "ACME", date(2026, 1, 1), "100")
    price(conn, "CH0000000011", date(2026, 1, 1), "1000")

    shown = debt.run(conn, owner=OWNER, currency="CHF", range_="ytd")
    assert shown.active
    assert (shown.first, shown.last) == (date(2026, 1, 1), date(2026, 3, 31))
    assert shown.current_debt == Decimal("5060.00")
    assert shown.gross_securities == Decimal("16000.00")
    assert shown.net_broker_cash == Decimal("2940.00")
    assert shown.net_broker_equity == Decimal("18940.00")
    assert shown.ltv == Decimal(5060) / Decimal(16000)
    assert shown.leverage == Decimal(16000) / Decimal(18940)
    assert shown.interest_paid == Decimal("60.00")
    assert not shown.apr_trailing  # 90 days >= 60

    # Daily debt is 5000 on Jan 1..Mar 2 (61 days) and 5060 on Mar 3..Mar 31 (29 days).
    expected_debt_days = Decimal(5000) * 61 + Decimal(5060) * 29
    expected_apr = (Decimal(60) / expected_debt_days) * Decimal(365)
    assert shown.apr == expected_apr

    assert len(shown.accounts) == 1
    row = shown.accounts[0]
    assert (row.owner, row.account, row.currency) == (OWNER, "IBKR CHF", "CHF")
    assert row.current_debt_native == Decimal("5060.00")
    assert row.current_debt == Decimal("5060.00")
    assert row.interest_native == Decimal("60.00")
    assert row.interest == Decimal("60.00")
    assert row.apr == expected_apr
    assert not row.apr_trailing

    # Monthly buckets cover Jan, Feb, Mar
    assert [(m.month, m.interest) for m in shown.months] == [
        ("2026-01", Decimal("0.00")),
        ("2026-02", Decimal("0.00")),
        ("2026-03", Decimal("60.00")),
    ]
    conn.close()


def test_short_range_falls_back_to_trailing_12m_apr_and_caps_carried_days() -> None:
    conn = _fresh_db()
    # Constant -10,000 USD debt from Jan 1 through Mar 31 (90 days), with 100 USD debit interest
    # paid on Feb 3 and 100 USD paid on Mar 3 (total 200 USD).
    # Then a fetched FX rate extends valued.days to Apr 20 (20 carried days after Mar 31).
    _commit(
        conn,
        OWNER,
        date(2026, 1, 1),
        date(2026, 3, 31),
        (
            "ibkr",
            [
                txn(
                    "-100",
                    date=date(2026, 2, 3),
                    account="IBKR USD",
                    currency="USD",
                    source_ref="i1",
                    **_INTEREST,
                ),
                txn(
                    "100",
                    date=date(2026, 2, 3),
                    account="IBKR USD",
                    currency="USD",
                    kind=Kind.TRANSFER,
                    category=categories.OWN_TRANSFER,
                    source_ref="t1",
                ),
                txn(
                    "-100",
                    date=date(2026, 3, 3),
                    account="IBKR USD",
                    currency="USD",
                    source_ref="i2",
                    **_INTEREST,
                ),
                txn(
                    "100",
                    date=date(2026, 3, 3),
                    account="IBKR USD",
                    currency="USD",
                    kind=Kind.TRANSFER,
                    category=categories.OWN_TRANSFER,
                    source_ref="t2",
                ),
            ],
            [CashBalance("IBKR USD", "USD", Decimal(-10000), Decimal(-10000))],
        ),
    )
    store.set_rate(conn, date(2026, 1, 1), "USD", Decimal("0.80"), source="fetched:yahoo")
    # Extend valued.days by 20 carried days past period_end (Mar 31) with an FX rate on Apr 20.
    store.set_rate(conn, date(2026, 4, 20), "USD", Decimal("0.90"), source="fetched:yahoo")

    # 1M range (Mar 22..Apr 20 = 30 days < 60):
    # - Interest in 1M range is 0 (last interest was Mar 3)
    # - Trailing 12M interest is 200 USD (at 0.80 = 160 CHF)
    # - Trailing 12M debt-days is capped at Mar 31 (90 days, NOT 110 days!)
    short = debt.run(conn, owner=OWNER, currency="CHF", range_="1m")
    assert short.active
    assert short.apr_trailing is True
    assert short.interest_paid == Decimal("0.00")
    assert short.interest_trailing_12m == Decimal("160.00")
    # Current debt on Apr 20 is valued at Apr 20 FX rate (0.90) -> 9,000 CHF
    assert short.current_debt == Decimal("9000.00")
    # Opening anchor is stored on 2025-12-31, so history from Dec 31 through Mar 31 is 91 days
    # (NOT 111 days through carried Apr 20).
    expected_native_apr = (Decimal(200) / (Decimal(10000) * 91)) * Decimal(365)
    assert short.accounts[0].apr == expected_native_apr
    assert short.accounts[0].apr_trailing is True
    # Blended APR in CHF also capped at Mar 31 (all 91 days at 0.80 -> same APR as native!)
    assert short.apr == expected_native_apr
    conn.close()


def test_zero_denominators_for_ltv_leverage_and_repaid_late_interest_apr() -> None:
    conn = _fresh_db()
    # Debt only, zero securities -> ltv is None, leverage is None (equity < 0)
    _commit(
        conn,
        OWNER,
        date(2026, 1, 1),
        date(2026, 3, 31),
        (
            "ibkr",
            [
                txn(
                    "-25",
                    date=date(2026, 3, 3),
                    account="IBKR CHF",
                    currency="CHF",
                    source_ref="i1",
                    **_INTEREST,
                ),
            ],
            [CashBalance("IBKR CHF", "CHF", Decimal(100), Decimal(75))],
        ),
    )
    shown = debt.run(conn, owner=OWNER, currency="CHF", range_="ytd")
    assert shown.active
    assert shown.current_debt == Decimal("0.00")
    assert shown.interest_paid == Decimal("25.00")
    assert shown.ltv is None
    assert shown.leverage is None
    assert shown.apr is None  # zero daily debt-days
    assert shown.accounts[0].apr is None
    conn.close()


def test_missing_fx_rate_skips_unconvertible_currency_and_records_errors() -> None:
    conn = _fresh_db()
    buy_gbp: SecurityTrade = trade(
        "-500",
        "UKCO",
        "10",
        date=date(2026, 1, 5),
        account="IBKR GBP",
        currency="GBP",
        price=Decimal(50),
        source_ref="g1",
    )
    _commit(
        conn,
        OWNER,
        date(2026, 1, 1),
        date(2026, 3, 31),
        (
            "ibkr",
            [
                buy_gbp,
                txn(
                    "-15",
                    date=date(2026, 2, 3),
                    account="IBKR GBP",
                    currency="GBP",
                    source_ref="gi1",
                    **_INTEREST,
                ),
                txn(
                    "-10",
                    date=date(2026, 2, 3),
                    account="IBKR CHF",
                    currency="CHF",
                    source_ref="ci1",
                    **_INTEREST,
                ),
            ],
            [
                CashBalance("IBKR GBP", "GBP", Decimal(0), Decimal(-515)),
                CashBalance("IBKR CHF", "CHF", Decimal(-1000), Decimal(-1010)),
            ],
        ),
    )
    price(conn, "UKCO", date(2026, 1, 5), "50")

    shown = debt.run(conn, owner=OWNER, currency="CHF", range_="ytd")
    assert shown.active
    assert shown.current_debt == Decimal("1010.00")
    assert shown.interest_paid == Decimal("10.00")
    assert [r.account for r in shown.accounts] == ["IBKR CHF"]
    assert shown.missing == ("no exchange rate is stored for GBP",)
    assert shown.left_out == (f"IBKR GBP ({OWNER})",)
    conn.close()


def test_from_valued_matches_run_and_owner_filtering_isolates_owners() -> None:
    conn = _fresh_db()
    _commit(
        conn,
        OWNER,
        date(2026, 1, 1),
        date(2026, 3, 31),
        (
            "ibkr",
            [
                txn(
                    "-30",
                    date=date(2026, 2, 3),
                    account="IBKR CHF",
                    currency="CHF",
                    source_ref="li1",
                    **_INTEREST,
                ),
            ],
            [CashBalance("IBKR CHF", "CHF", Decimal(-2000), Decimal(-2030))],
        ),
    )
    _commit(
        conn,
        PARTNER,
        date(2026, 1, 1),
        date(2026, 3, 31),
        (
            "tastytrade",
            [
                txn(
                    "-10",
                    date=date(2026, 2, 15),
                    account="Tastytrade",
                    currency="USD",
                    source_ref="ai1",
                    **_INTEREST,
                ),
            ],
            [CashBalance("Tastytrade", "USD", Decimal(-500), Decimal(-510))],
        ),
    )
    store.set_rate(conn, date(2026, 1, 1), "USD", Decimal("0.80"), source="fetched:yahoo")

    both = debt.run(conn, currency="CHF", range_="ytd")
    assert both.current_debt == Decimal("2030.00") + Decimal(510) * Decimal("0.80")
    assert both.interest_paid == Decimal("38.00")
    assert [(r.owner, r.account) for r in both.accounts] == [
        (OWNER, "IBKR CHF"),
        (PARTNER, "Tastytrade"),
    ]

    lukas_run = debt.run(conn, owner=OWNER, currency="CHF", range_="ytd")
    market = networth.load_market_data(conn)
    valued = networth.value(conn, OWNER, market=market)
    assert valued is not None
    rates = networth.rates_on(conn, valued.days, market=market)
    lukas_from_valued = debt.from_valued(
        conn,
        performance.Prepared(valued, rates, market),
        currency="CHF",
        range_="ytd",
    )
    assert lukas_from_valued == lukas_run
    assert [r.owner for r in lukas_run.accounts] == [OWNER]

    with pytest.raises(query.QueryError):
        debt.run(conn, owner="Nobody", currency="CHF")
    conn.close()
