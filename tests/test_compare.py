"""Tests for multi-year cash flow comparison (`src/scrooge/compare.py`)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest

from scrooge import categories, compare, income, networth, query, savings, spending
from scrooge.cashflow import Grouping
from scrooge.models import Kind
from scrooge.storage import db, store
from tests.storage.helpers import CLOSED_AT, OWNER, PARTNER, close, txn


def D(value: str | int) -> Decimal:
    return Decimal(value)


def _multi_year_db() -> sqlite3.Connection:
    """Three calendar years: 2024 (Aug-Dec, mid-year start), 2025 (full), 2026 (Jan-Jul)."""
    conn = db.connect(":memory:")
    db.migrate(conn, CLOSED_AT)
    lukas = [
        # 2024 (Aug-Dec): starts after July 31 YTD cutoff
        txn(
            "5000",
            date=date(2024, 8, 25),
            source_ref="24-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-1800", date=date(2024, 8, 2), source_ref="24-2", category=categories.RENT),
        txn("-200", date=date(2024, 9, 10), source_ref="24-3", category=categories.UTILITIES),
        txn("-350", date=date(2024, 11, 5), source_ref="24-4", category=categories.GROCERIES),
        # 2025 (full year): Jan-Jul and Aug-Dec
        txn(
            "5200",
            date=date(2025, 1, 25),
            source_ref="25-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "1200",
            date=date(2025, 3, 15),
            source_ref="25-2",
            kind=Kind.INCOME,
            category=categories.STOCK_VESTING,
        ),
        txn(
            "400",
            date=date(2025, 6, 10),
            source_ref="25-3",
            kind=Kind.DIVIDEND,
            category=categories.DIVIDENDS,
        ),
        txn(
            "-150",
            date=date(2025, 6, 20),
            source_ref="25-4",
            kind=Kind.TRADING,
            category=categories.TRADING,
        ),
        txn("-1800", date=date(2025, 1, 2), source_ref="25-5", category=categories.RENT),
        txn("-120", date=date(2025, 2, 12), source_ref="25-6", category=categories.UTILITIES),
        txn("-400", date=date(2025, 4, 5), source_ref="25-7", category=categories.GROCERIES),
        txn(
            "50",
            date=date(2025, 4, 15),
            source_ref="25-8",
            kind=Kind.INCOME,
            category=categories.GROCERIES,
        ),
        # Late 2025 (after Jul 31): only in full mode
        txn(
            "5200",
            date=date(2025, 10, 25),
            source_ref="25-9",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-900", date=date(2025, 11, 1), source_ref="25-10", category=categories.FLIGHTS),
        # 2026 (Jan-Jul): partial current year
        txn(
            "5500",
            date=date(2026, 1, 25),
            source_ref="26-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "5500",
            date=date(2026, 7, 25),
            source_ref="26-2",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "300",
            date=date(2026, 5, 10),
            source_ref="26-3",
            kind=Kind.INTEREST,
            category=categories.INTEREST,
        ),
        txn("-1900", date=date(2026, 1, 2), source_ref="26-4", category=categories.RENT),
        txn("-150", date=date(2026, 3, 12), source_ref="26-5", category=categories.UTILITIES),
        txn("-500", date=date(2026, 7, 15), source_ref="26-6", category=categories.GROCERIES),
        # Inter-person payback from Anna to Lukas
        txn(
            "600",
            date=date(2026, 2, 5),
            source_ref="26-7",
            kind=Kind.INCOME,
            category=categories.REFUNDS,
            counterparty="ANNA MEIER",
        ),
        # Security trade (principal) — never counted in cash flow
        txn(
            "-3000",
            date=date(2026, 4, 1),
            source_ref="26-8",
            kind=Kind.SECURITY_TRADE,
            category=categories.INVESTMENTS,
        ),
    ]
    anna = [
        txn(
            "4000",
            date=date(2025, 1, 25),
            source_ref="a25-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-500", date=date(2025, 2, 5), source_ref="a25-2", category=categories.EATING_OUT),
        txn(
            "4200",
            date=date(2026, 1, 25),
            source_ref="a26-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "-600",
            date=date(2026, 2, 5),
            source_ref="a26-2",
            category=categories.RENT,
            counterparty="LUKAS MEIER",
        ),
    ]
    close(conn, OWNER, (date(2024, 8, 1), date(2026, 7, 31)), date(2026, 7, 31), ("migros", lukas))
    close(conn, PARTNER, (date(2025, 1, 1), date(2026, 7, 31)), date(2026, 7, 31), ("migros", anna))
    return conn


@pytest.fixture(scope="module")
def multi_conn() -> Iterator[sqlite3.Connection]:
    conn = _multi_year_db()
    yield conn
    conn.close()


def test_ytd_default_omits_year_starting_after_cutoff_and_reconciles_verbatim(
    multi_conn: sqlite3.Connection,
) -> None:
    result = compare.run(multi_conn, owner=OWNER, currency="CHF")
    assert result.align == "ytd"
    assert result.default_align == "ytd"
    assert result.through == date(2026, 7, 31)
    assert result.cutoff == (7, 31)
    # 2024 starts 2024-08-01 > 2024-07-31 YTD cutoff, so only 2025 and 2026 appear.
    assert [y.year for y in result.years] == [2025, 2026]
    assert [(y.first, y.last, y.months, y.partial) for y in result.years] == [
        (date(2025, 1, 1), date(2025, 7, 31), 7, True),
        (date(2026, 1, 1), date(2026, 7, 31), 7, True),
    ]

    # Exact reconciliation against savings.run, income.run, and spending.run for every year!
    for y in result.years:
        sav = savings.run(
            multi_conn,
            first=y.first,
            last=y.last,
            owner=OWNER,
            currency="CHF",
            grouping=Grouping.MONTH,
        )
        inc = income.run(
            multi_conn,
            first=y.first,
            last=y.last,
            owner=OWNER,
            currency="CHF",
            grouping=Grouping.MONTH,
        )
        spd = spending.run(
            multi_conn,
            first=y.first,
            last=y.last,
            owner=OWNER,
            currency="CHF",
            grouping=Grouping.MONTH,
        )
        assert y.totals == sav.totals
        assert y.paid_back == spd.paid_back
        # Monthly cumulative endpoints match year totals verbatim.
        assert len(y.monthly) == y.months
        assert y.monthly[-1].cum_income == y.totals.income
        assert y.monthly[-1].cum_spent == y.totals.spent
        assert y.monthly[-1].cum_saved == y.totals.saved
        # Each month's individual figures match savings monthly breakdown.
        sav_by_month = {p.first.month: p.totals for p in sav.periods}
        for pt in y.monthly:
            expected = sav_by_month[pt.month]
            assert (pt.income, pt.spent, pt.saved) == (
                expected.income,
                expected.spent,
                expected.saved,
            )
        # Income groups match income.run summed across periods.
        for grp in income.GROUPS:
            assert y.income_groups[grp] == sum((p.groups[grp] for p in inc.periods), D(0))
        # Income sources match income.run sources.
        inc_map = {(s.group, s.leaf): (s.total, s.count) for s in inc.sources if s.count > 0}
        cmp_inc = {
            (s.group, s.leaf): (s.years[y.year].amount, s.years[y.year].count)
            for s in result.income_sources
            if s.years[y.year].count > 0
        }
        assert cmp_inc == inc_map
        # Spending categories and leaves match spending.run verbatim.
        spd_map = {c.name: (c.spent, c.count) for c in spd.categories if c.count > 0}
        cmp_spd = {
            c.top: (c.years[y.year].amount, c.years[y.year].count)
            for c in result.spending_categories
            if c.years[y.year].count > 0
        }
        assert cmp_spd == spd_map
        for cat in spd.categories:
            if not cat.count:
                continue
            found_cat = next(c for c in result.spending_categories if c.top == cat.name)
            leaf_map = {leaf.name: (leaf.spent, leaf.count) for leaf in cat.leaves}
            cmp_leaves = {
                leaf.leaf: (leaf.years[y.year].amount, leaf.years[y.year].count)
                for leaf in found_cat.leaves
                if leaf.years[y.year].count > 0
            }
            assert cmp_leaves == leaf_map


def test_full_alignment_includes_mid_year_start_and_late_year_transactions(
    multi_conn: sqlite3.Connection,
) -> None:
    result = compare.run(multi_conn, owner=OWNER, currency="CHF", align="full")
    assert result.align == "full"
    assert result.default_align == "ytd"
    assert [(y.year, y.first, y.last, y.months, y.partial) for y in result.years] == [
        (2024, date(2024, 8, 1), date(2024, 12, 31), 5, True),
        (2025, date(2025, 1, 1), date(2025, 12, 31), 12, False),
        (2026, date(2026, 1, 1), date(2026, 7, 31), 7, True),
    ]
    # Travel / Flights from Nov 2025 shows up in full mode (0 in 2024 and 2026).
    travel = next(c for c in result.spending_categories if c.top == categories.GROUP_TRAVEL)
    assert travel.years[2024] == compare.Cell(D("0.00"), 0)
    assert travel.years[2025] == compare.Cell(D("900.00"), 1)
    assert travel.years[2026] == compare.Cell(D("0.00"), 0)
    # 2024 monthly series starts at month 8 (August) and runs through 12 (December).
    assert [pt.month for pt in result.years[0].monthly] == [8, 9, 10, 11, 12]
    assert result.years[0].monthly[-1].cum_spent == D("2350.00")


def test_single_person_paid_back_vs_household_mode(multi_conn: sqlite3.Connection) -> None:
    single = compare.run(multi_conn, owner=OWNER, currency="CHF", align="ytd")
    y26_single = single.years[-1]
    # Lukas spent 1900 rent + 150 utilities + 500 groceries = 2550 gross;
    # less 600 paid back = 1950 net.
    assert y26_single.paid_back == D("600.00")
    assert y26_single.totals.spent == D("1950.00")
    gross = sum((c.years[2026].amount for c in single.spending_categories), D(0))
    assert gross == D("2550.00")

    household = compare.run(multi_conn, owner=None, currency="CHF", align="ytd")
    y26_house = household.years[-1]
    # In household mode, inter-person transfers cancel out; paid_back is 0.
    assert y26_house.paid_back == D("0.00")
    assert y26_house.totals.spent == D("2550.00")
    assert y26_house.totals.income == D("15500.00")


def test_dec_31_through_defaults_to_full_alignment() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, CLOSED_AT)
    rows = [
        txn(
            "5000",
            date=date(2024, 6, 25),
            source_ref="1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-1000", date=date(2024, 6, 10), source_ref="2", category=categories.RENT),
        txn(
            "5500",
            date=date(2025, 6, 25),
            source_ref="3",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-1100", date=date(2025, 12, 10), source_ref="4", category=categories.RENT),
    ]
    close(conn, OWNER, (date(2024, 1, 1), date(2025, 12, 31)), date(2025, 12, 31), ("migros", rows))
    try:
        result = compare.run(conn, owner=OWNER, currency="CHF")
        assert result.align == "full"
        assert result.default_align == "full"
        assert result.cutoff == (12, 31)
        assert [y.partial for y in result.years] == [False, False]
        # Explicit ytd on Dec 31 matches full identically.
        ytd = compare.run(conn, owner=OWNER, currency="CHF", align="ytd")
        assert ytd.align == "ytd"
        assert ytd.years == result.years
    finally:
        conn.close()


def test_leap_year_feb_29_and_feb_28_alignment() -> None:
    # Case 1: through = 2024-02-29 (leap year) maps 2023 to 2023-02-28.
    conn1 = db.connect(":memory:")
    db.migrate(conn1, CLOSED_AT)
    rows1 = [
        txn(
            "4000",
            date=date(2023, 2, 28),
            source_ref="1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "9999",
            date=date(2023, 3, 1),
            source_ref="2",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "4500",
            date=date(2024, 2, 29),
            source_ref="3",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
    ]
    close(conn1, OWNER, (date(2023, 1, 1), date(2024, 2, 29)), date(2024, 2, 29), ("migros", rows1))
    try:
        res1 = compare.run(conn1, owner=OWNER, currency="CHF", align="ytd")
        assert [(y.year, y.last, y.totals.income) for y in res1.years] == [
            (2023, date(2023, 2, 28), D("4000.00")),
            (2024, date(2024, 2, 29), D("4500.00")),
        ]
    finally:
        conn1.close()

    # Case 2: through = 2025-02-28 (non-leap end of Feb) includes 2024-02-29
    # (matching analysis.year_before).
    conn2 = db.connect(":memory:")
    db.migrate(conn2, CLOSED_AT)
    rows2 = [
        txn(
            "4500",
            date=date(2024, 2, 29),
            source_ref="1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "9999",
            date=date(2024, 3, 1),
            source_ref="2",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "4800",
            date=date(2025, 2, 28),
            source_ref="3",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
    ]
    close(conn2, OWNER, (date(2024, 1, 1), date(2025, 2, 28)), date(2025, 2, 28), ("migros", rows2))
    try:
        res2 = compare.run(conn2, owner=OWNER, currency="CHF", align="ytd")
        assert [(y.year, y.last, y.totals.income) for y in res2.years] == [
            (2024, date(2024, 2, 29), D("4500.00")),
            (2025, date(2025, 2, 28), D("4800.00")),
        ]
    finally:
        conn2.close()


def test_fx_conversion_missing_rate_and_below_floor_rates() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, CLOSED_AT)
    rows = [
        # 2025: tiny income below 100 CHF floor -> rates are None
        txn(
            "50",
            date=date(2025, 2, 10),
            source_ref="1",
            kind=Kind.INTEREST,
            category=categories.INTEREST,
        ),
        txn("-200", date=date(2025, 2, 15), source_ref="2", category=categories.GROCERIES),
        # 2026: net negative trading loss + refund exceeding expense
        txn(
            "-500",
            date=date(2026, 2, 10),
            source_ref="3",
            kind=Kind.TRADING,
            category=categories.TRADING,
        ),
        txn(
            "250",
            date=date(2026, 2, 15),
            source_ref="4",
            kind=Kind.INCOME,
            category=categories.GROCERIES,
        ),
        txn("-100", date=date(2026, 2, 16), source_ref="5", category=categories.GROCERIES),
    ]
    close(conn, OWNER, (date(2025, 1, 1), date(2026, 3, 31)), date(2026, 3, 31), ("migros", rows))
    try:
        # Missing EUR rate raises MissingRateError.
        with pytest.raises(networth.MissingRateError):
            compare.run(conn, owner=OWNER, currency="EUR")

        store.set_rate(conn, date(2025, 1, 1), "EUR", D("0.95"), source="fetched:yahoo")
        res = compare.run(conn, owner=OWNER, currency="EUR")
        assert len(res.years) == 2
        # 2025: 50 CHF / 0.95 = 52.63 EUR < floor (105.26 EUR) -> rate and rate_salary are None
        y25, y26 = res.years
        assert y25.totals.rate is None
        assert y25.totals.rate_salary is None
        # 2026: negative trading income and net negative groceries spending (refund > expense)
        assert y26.totals.income < 0
        assert y26.totals.spent < 0
        assert y26.totals.rate is None
        trading = next(s for s in res.income_sources if s.leaf == categories.TRADING)
        assert trading.years[2026].amount < 0
        food = next(c for c in res.spending_categories if c.top == categories.GROUP_FOOD)
        assert food.years[2026].amount < 0
    finally:
        conn.close()


def test_zero_years_transfers_only_single_year_and_validation() -> None:
    empty_conn = db.connect(":memory:")
    db.migrate(empty_conn, CLOSED_AT)
    try:
        empty = compare.run(empty_conn, currency="CHF")
        assert empty.years == ()
        assert empty.through is None
        assert empty.cutoff is None
        assert empty.default_align == "full"

        # Invalid align raises ValueError.
        with pytest.raises(ValueError, match="ytd or full"):
            compare.run(empty_conn, align="quarterly")

        # Unknown owner raises QueryError.
        with pytest.raises(query.QueryError):
            compare.run(empty_conn, owner="Ghost")

        # Statement committed with only transfer rows -> empty years.
        transfers_only = [
            txn(
                "-500",
                date=date(2026, 3, 5),
                source_ref="t1",
                kind=Kind.TRANSFER,
                category=categories.OWN_TRANSFER,
            )
        ]
        close(
            empty_conn,
            OWNER,
            (date(2026, 3, 1), date(2026, 3, 31)),
            date(2026, 3, 31),
            ("migros", transfers_only),
        )
        no_flow = compare.run(empty_conn, owner=OWNER, currency="CHF")
        assert no_flow.years == ()
        assert no_flow.through == date(2026, 3, 31)
    finally:
        empty_conn.close()

    # Single calendar year of data returns 1 year cleanly.
    one_conn = db.connect(":memory:")
    db.migrate(one_conn, CLOSED_AT)
    one_rows = [
        txn(
            "4000",
            date=date(2026, 4, 25),
            source_ref="1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-1500", date=date(2026, 4, 2), source_ref="2", category=categories.RENT),
    ]
    close(
        one_conn,
        OWNER,
        (date(2026, 4, 1), date(2026, 4, 30)),
        date(2026, 4, 30),
        ("migros", one_rows),
    )
    try:
        single = compare.run(one_conn, owner=OWNER, currency="CHF")
        assert len(single.years) == 1
        assert single.years[0].year == 2026
        assert single.years[0].totals.saved == D("2500.00")
    finally:
        one_conn.close()


def test_disjoint_household_histories_respect_through() -> None:
    # Person A ends 2025-03-31, Person B starts 2026-01-01: earliest=2025-01-01, through=2025-03-31.
    # Verify non-overlapping histories still run cleanly and stop at through.
    conn = db.connect(":memory:")
    db.migrate(conn, CLOSED_AT)
    close(
        conn,
        OWNER,
        (date(2025, 1, 1), date(2025, 3, 31)),
        date(2025, 3, 31),
        (
            "migros",
            [
                txn(
                    "3000",
                    date=date(2025, 2, 1),
                    source_ref="1",
                    kind=Kind.INCOME,
                    category=categories.SALARY,
                )
            ],
        ),
    )
    close(
        conn,
        PARTNER,
        (date(2026, 1, 1), date(2026, 3, 31)),
        date(2026, 3, 31),
        (
            "migros",
            [
                txn(
                    "3000",
                    date=date(2026, 2, 1),
                    source_ref="2",
                    kind=Kind.INCOME,
                    category=categories.SALARY,
                )
            ],
        ),
    )
    try:
        res = compare.run(conn, owner=None, currency="CHF")
        assert [y.year for y in res.years] == [2025]
        assert res.through == date(2025, 3, 31)
    finally:
        conn.close()
