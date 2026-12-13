import sqlite3
from collections.abc import Iterator, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from scrooge import categories, closing, query, staging
from scrooge.models import CashBalance, Kind, TypedHolding
from scrooge.query import Filter
from scrooge.storage import db, store
from tests.storage.helpers import (
    OWNER,
    PARTNER,
    batch,
    certificate,
    certified,
    close,
    statement,
    txn,
)

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
START = date(2025, 1, 1)
EUR = {"account": "Revolut EUR", "currency": "EUR", "source_file": "revolut.tsv"}
GIFT = "Anna Meier"  # the other person: recognised whatever the case
FOOD = {"category": categories.EATING_OUT, "counterparty": "Trattoria Ölberg"}

# Lukas, January 2025 to September 2026; September is staged and not committed.
LUKAS = [
    txn("-45.20", date=date(2025, 5, 3), source_ref="1"),
    txn("-80", date=date(2025, 5, 20), source_ref="2", description="CARD", **FOOD),
    txn(
        "6000", date=date(2025, 6, 25), source_ref="3", kind=Kind.INCOME, category=categories.SALARY
    ),
    txn(
        "6100", date=date(2026, 6, 25), source_ref="4", kind=Kind.INCOME, category=categories.SALARY
    ),
    # Bought on the last day of June, booked in July.
    txn("-15", date=date(2026, 6, 30), booking_date=date(2026, 7, 2), source_ref="5"),
    txn(
        "-1000",
        date=date(2026, 7, 2),
        source_ref="6",
        kind=Kind.TRANSFER,
        category=categories.OWN_TRANSFER,
    ),
    txn(
        "-200", date=date(2026, 7, 10), source_ref="7", category=categories.GIFTS, counterparty=GIFT
    ),
    txn("-12", date=date(2026, 9, 10), source_ref="8", source_file="migros sep.csv"),
]
LUKAS_EUR = [
    txn("-30", date=date(2026, 7, 5), source_ref="1", description="Caffè Roma", **EUR, **FOOD),
]
ANNA = [
    txn(
        "200",
        date=date(2026, 7, 10),
        source_ref="1",
        kind=Kind.INCOME,
        category=categories.REFUNDS,
        counterparty="LUKAS MEIER",
    ),
    txn("-60", date=date(2026, 7, 12), source_ref="2"),
]


@pytest.fixture(scope="module")
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, NOW)
    lukas = (START, date(2026, 8, 31))
    committed = LUKAS[:-1]
    close(connection, OWNER, lukas, lukas[1], ("migros", committed), ("revolut", LUKAS_EUR))
    balance = sum((row.amount for row in committed), Decimal(0))
    september = statement(
        "migros",
        LUKAS[-1:],
        [CashBalance("Migros", "CHF", balance, balance + LUKAS[-1].amount)],
        month=date(2026, 9, 1),
    )
    staging.stage(connection, batch(september), NOW)
    july = (date(2026, 7, 1), date(2026, 7, 31))
    close(connection, PARTNER, july, july[1], ("migros", ANNA))
    yield connection
    connection.close()


def amounts(result: query.Result) -> list[str]:
    return [str(row.amount) for row in result.rows]


def sums(found: Sequence[query.Sum]) -> list[tuple[str, str, int, str]]:
    return [(s.period, s.currency, s.count, str(s.total)) for s in found]


def test_everything_committed_comes_back_oldest_first(conn: sqlite3.Connection) -> None:
    result = query.run(conn, Filter())
    days = [row.date for row in result.rows]
    assert days == sorted(days)
    assert len(result.rows) == len(LUKAS) + len(LUKAS_EUR) + len(ANNA) - 1
    assert date(2026, 9, 10) not in days  # September is staged
    assert sums(result.totals) == [("", "CHF", 9, "10899.8"), ("", "EUR", 1, "-30")]


def test_a_row_carries_what_the_page_shows(conn: sqlite3.Connection) -> None:
    (row,) = query.run(conn, Filter(text="anna")).rows
    assert (row.owner, row.account, row.currency) == (OWNER, "Migros", "CHF")
    assert (row.date, row.booking_date) == (date(2026, 7, 10), date(2026, 7, 10))
    assert (row.amount, row.kind) == (Decimal(-200), Kind.EXPENSE)
    assert (row.category, row.category_parent) == (categories.GIFTS, categories.GROUP_GIFTS)
    assert (row.counterparty, row.description) == ("Anna Meier", "KONSUM")
    assert row.counterparty_owner == PARTNER
    assert row.id


def test_a_top_level_category_includes_its_leaves(conn: sqlite3.Connection) -> None:
    may = Filter(first=date(2025, 5, 1), last=date(2025, 5, 31), category=categories.EATING_OUT)
    assert amounts(query.run(conn, may)) == ["-80"]
    assert amounts(query.run(conn, Filter(category=categories.EATING_OUT))) == ["-80", "-30"]


def test_a_category_over_years_is_summed_per_year_and_month(conn: sqlite3.Connection) -> None:
    result = query.run(conn, Filter(category=categories.SALARY))
    assert sums(result.totals) == [("", "CHF", 2, "12100")]
    assert sums(result.by_year) == [("2025", "CHF", 1, "6000"), ("2026", "CHF", 1, "6100")]
    assert sums(result.by_month) == [("2025-06", "CHF", 1, "6000"), ("2026-06", "CHF", 1, "6100")]


def test_each_currency_has_its_own_total(conn: sqlite3.Connection) -> None:
    result = query.run(conn, Filter(category=categories.EATING_OUT))
    assert sums(result.totals) == [("", "CHF", 1, "-80"), ("", "EUR", 1, "-30")]


def test_the_range_is_on_the_real_date_unless_booking_is_asked(conn: sqlite3.Connection) -> None:
    july = Filter(first=date(2026, 7, 1), last=date(2026, 7, 2), owner=OWNER)
    assert amounts(query.run(conn, july)) == ["-1000"]
    booked = query.run(conn, replace(july, booking=True))
    assert sorted(amounts(booked)) == ["-1000", "-15"]  # the same day: in no set order
    assert sums(booked.by_month) == [("2026-07", "CHF", 2, "-1015")]
    real = query.run(conn, Filter(first=date(2026, 6, 30), last=date(2026, 6, 30)))
    assert sums(real.by_month) == [("2026-06", "CHF", 1, "-15")]


def test_both_ends_of_the_range_are_included(conn: sqlite3.Connection) -> None:
    result = query.run(conn, Filter(first=date(2025, 5, 3), last=date(2025, 5, 20)))
    assert amounts(result) == ["-45.2", "-80"]


def test_owner_account_and_kind_narrow_the_result(conn: sqlite3.Connection) -> None:
    assert amounts(query.run(conn, Filter(owner=PARTNER))) == ["200", "-60"]
    assert amounts(query.run(conn, Filter(account="Revolut EUR"))) == ["-30"]
    assert amounts(query.run(conn, Filter(owner=OWNER, account="Revolut EUR"))) == ["-30"]
    assert amounts(query.run(conn, Filter(kind=Kind.TRANSFER))) == ["-1000"]
    assert amounts(query.run(conn, Filter(kind=Kind.INCOME, owner=OWNER))) == ["6000", "6100"]
    both = Filter(kinds=(Kind.INCOME, Kind.TRANSFER), owner=OWNER)
    assert amounts(query.run(conn, both)) == ["6000", "6100", "-1000"]


def test_the_amount_range_is_on_the_size_whatever_the_sign(conn: sqlite3.Connection) -> None:
    result = query.run(conn, Filter(at_least=Decimal(200), at_most=Decimal(1000)))
    assert sorted(amounts(result)) == ["-1000", "-200", "200"]
    assert amounts(query.run(conn, Filter(at_most=Decimal(15)))) == ["-15"]


def test_text_is_found_in_counterparty_or_description_ignoring_case(
    conn: sqlite3.Connection,
) -> None:
    assert amounts(query.run(conn, Filter(text="ölberg"))) == ["-80", "-30"]
    assert amounts(query.run(conn, Filter(text="CAFFÈ"))) == ["-30"]
    assert query.run(conn, Filter(text="nowhere")) == query.Result((), (), (), ())


def test_a_merchant_is_who_was_paid_as_the_cash_flow_names_them(
    conn: sqlite3.Connection,
) -> None:
    assert amounts(query.run(conn, Filter(merchant="trattoria ÖLBERG"))) == ["-80", "-30"]
    assert amounts(query.run(conn, Filter(merchant=" Trattoria  Ölberg "))) == ["-80", "-30"]
    assert amounts(query.run(conn, Filter(merchant="Trattoria"))) == []  # the whole name
    # A row that names nobody is the account's, and only what was spent there is listed: not
    # the salary or the transfer.
    nobody = Filter(owner=OWNER, merchant="migros")
    assert amounts(query.run(conn, nobody)) == ["-45.2", "-15"]
    # What the two paid each other is not spent for both together.
    assert amounts(query.run(conn, Filter(owner=OWNER, merchant=GIFT))) == ["-200"]
    assert amounts(query.run(conn, Filter(merchant=GIFT))) == []
    # Explicit direction="in" lets income payers (such as salary from an employer or account)
    # resolve in Transactions without changing unscoped spending-only merchant queries.
    assert amounts(query.run(conn, Filter(owner=OWNER, merchant="migros", direction="in"))) == [
        "6000",
        "6100",
    ]
    assert amounts(query.run(conn, Filter(owner=OWNER, merchant="migros", direction="out"))) == [
        "-45.2",
        "-15",
    ]


def test_a_merchant_is_named_without_numbers_places_or_addresses() -> None:
    written = "KONSUM-1234 ZUERICH, Bahnhofstrasse 1"
    assert query.merchant(Kind.EXPENSE, "Migros", written) == "KONSUM ZUERICH"
    assert query.merchant(Kind.EXPENSE, "Migros", " 42 ") == "Migros"
    assert query.merchant(Kind.COMMISSION, "IBKR USD", "/ESZ6") == "IBKR USD"


@pytest.mark.parametrize(
    ("wanted", "message"),
    [
        (Filter(owner="Lucas"), "no owner named 'Lucas'"),
        (Filter(account="Migross"), "no account named 'Migross'"),
        (Filter(owner=PARTNER, account="Revolut EUR"), "no account named 'Revolut EUR' of Anna"),
        (Filter(category="Stipendi"), "no category named 'Stipendi'"),
    ],
)
def test_a_name_the_database_does_not_have_is_refused(
    conn: sqlite3.Connection, wanted: Filter, message: str
) -> None:
    with pytest.raises(query.QueryError, match=message):
        query.run(conn, wanted)


@given(
    first=st.dates(START, date(2026, 9, 30)),
    days=st.integers(0, 700),
    booking=st.booleans(),
    owner=st.sampled_from([None, OWNER, PARTNER]),
    direction=st.sampled_from(["", *query.DIRECTIONS]),
    exclude_transfers=st.booleans(),
)
def test_subtotals_add_up_to_the_totals_and_to_the_rows(
    conn: sqlite3.Connection,
    *,
    first: date,
    days: int,
    booking: bool,
    owner: str | None,
    direction: str,
    exclude_transfers: bool,
) -> None:
    last = date.fromordinal(first.toordinal() + days)
    result = query.run(
        conn,
        Filter(
            first=first,
            last=last,
            booking=booking,
            owner=owner,
            direction=direction,
            exclude_transfers=exclude_transfers,
        ),
    )
    if exclude_transfers:
        assert not any(query.is_transfer(r) for r in result.rows)

    def per_currency(
        found: Sequence[query.Sum],
    ) -> dict[str, tuple[int, Decimal, Decimal, Decimal, Decimal, Decimal, int]]:
        added: dict[str, tuple[int, Decimal, Decimal, Decimal, Decimal, Decimal, int]] = {}
        for item in found:
            assert item.money_in >= 0
            assert item.money_out <= 0
            assert item.money_in + item.money_out == item.total
            assert item.transfer_in >= 0
            assert item.transfer_out <= 0
            assert item.cashflow_in >= 0
            assert item.cashflow_out <= 0
            assert item.cashflow_in + item.transfer_in == item.money_in
            assert item.cashflow_out + item.transfer_out == item.money_out
            assert item.cashflow_in + item.cashflow_out + item.transfers == item.total
            assert 0 <= item.transfer_count <= item.count
            if exclude_transfers:
                assert (item.transfer_count, item.transfer_in, item.transfer_out) == (
                    0,
                    Decimal(0),
                    Decimal(0),
                )
            zero = (0, Decimal(0), Decimal(0), Decimal(0), Decimal(0), Decimal(0), 0)
            count, total, money_in, money_out, transfer_in, transfer_out, transfer_count = (
                added.get(item.currency, zero)
            )
            added[item.currency] = (
                count + item.count,
                total + item.total,
                money_in + item.money_in,
                money_out + item.money_out,
                transfer_in + item.transfer_in,
                transfer_out + item.transfer_out,
                transfer_count + item.transfer_count,
            )
        return added

    from_rows = per_currency(
        [
            query.Sum(
                "",
                r.currency,
                1,
                r.amount,
                r.amount if r.amount > 0 else Decimal(0),
                r.amount if r.amount < 0 else Decimal(0),
                r.amount if query.is_transfer(r) and r.amount > 0 else Decimal(0),
                r.amount if query.is_transfer(r) and r.amount < 0 else Decimal(0),
                1 if query.is_transfer(r) else 0,
            )
            for r in result.rows
        ]
    )
    assert per_currency(result.totals) == from_rows
    assert per_currency(result.by_year) == from_rows
    assert per_currency(result.by_month) == from_rows


def test_people_are_listed_with_what_is_committed_and_what_is_staged(
    conn: sqlite3.Connection,
) -> None:
    anna, lukas = query.people(conn)
    july = date(2026, 7, 1)
    assert anna == query.Person(PARTNER, 1, july, date(2026, 7, 31), staged=0, transactions=2)
    assert lukas == query.Person(OWNER, 2, START, date(2026, 8, 31), staged=1, transactions=8)


def test_a_certificate_is_a_statement_but_covers_no_days_of_the_person() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    end = date(2025, 12, 31)
    close(conn, OWNER, (START, end), end, ("migros", [txn("-45.20", date=date(2025, 5, 3))]))
    scans = certified(certificate(date(2026, 1, 1), "9400"), certificate(date(2023, 1, 1), "8000"))
    staging.stage(conn, scans, NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    anna, lukas = query.people(conn)
    assert anna.committed == 0
    assert (lukas.committed, lukas.first, lukas.last) == (3, START, end)
    conn.close()


def test_a_person_with_certificates_alone_has_no_days_covered() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    staging.stage(conn, certified(certificate(date(2026, 1, 1), "9400")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    _, lukas = query.people(conn)
    assert lukas == query.Person(OWNER, 1, None, None, staged=0, transactions=0)
    conn.close()


def test_a_person_with_nothing_committed_is_listed_too() -> None:
    empty = db.connect(":memory:")
    db.migrate(empty, NOW)
    store.ensure_owner(empty, "Zoe")
    assert query.people(empty) == (query.Person("Zoe", 0, None, None, staged=0, transactions=0),)
    empty.close()


def test_has_data_detects_committed_statements_and_manual_figures() -> None:
    empty = db.connect(":memory:")
    db.migrate(empty, NOW)
    assert query.has_data(empty) is False

    # Staged-only statements do not count as data until committed.
    staging.stage(empty, certified(certificate(date(2026, 1, 1), "9400")), NOW)
    assert query.has_data(empty) is False

    staging.commit(empty, owner=OWNER, now=NOW)
    assert query.has_data(empty) is True
    empty.close()

    # Manual balance alone counts as data and reverts to False once removed.
    bal_conn = db.connect(":memory:")
    db.migrate(bal_conn, NOW)
    assert query.has_data(bal_conn) is False
    staging.type_balance(
        bal_conn,
        owner=OWNER,
        account="Cash Jar",
        day=date(2026, 5, 1),
        amount=Decimal(500),
        currency="CHF",
    )
    assert query.has_data(bal_conn) is True
    staging.remove_typed(bal_conn, owner=OWNER, account="Cash Jar", day=date(2026, 5, 1))
    assert query.has_data(bal_conn) is False
    bal_conn.close()

    # Manual position alone counts as data and reverts to False once removed.
    pos_conn = db.connect(":memory:")
    db.migrate(pos_conn, NOW)
    assert query.has_data(pos_conn) is False
    staging.type_holding(
        pos_conn,
        owner=OWNER,
        account="Manual Broker",
        day=date(2026, 5, 1),
        holding=TypedHolding(symbol="NESN.SW", quantity=Decimal(10), currency="CHF", tab="Stocks"),
    )
    assert query.has_data(pos_conn) is True
    staging.remove_typed(
        pos_conn, owner=OWNER, account="Manual Broker", day=date(2026, 5, 1), symbol="NESN.SW"
    )
    assert query.has_data(pos_conn) is False
    pos_conn.close()


def test_the_choices_are_the_accounts_in_view_and_the_whole_taxonomy(
    conn: sqlite3.Connection,
) -> None:
    assert query.choices(conn).accounts == ("Migros", "Revolut EUR")
    assert query.choices(conn, PARTNER).accounts == ("Migros",)
    groups = dict(query.choices(conn).categories)
    assert groups[categories.GROUP_HOME] == (
        categories.GROUP_HOME,
        categories.RENT,
        categories.UTILITIES,
        categories.HOUSEHOLD,
        categories.CLEANING,
        categories.INSURANCE,
        categories.TAXES,
        categories.PAPERWORK,
    )
    assert groups[categories.GROUP_BANKING] == (
        categories.GROUP_BANKING,
        categories.FEES,
        categories.INTEREST_CHARGED,
    )
    assert groups[categories.GROUP_INVESTMENTS] == (
        categories.GROUP_INVESTMENTS,
        categories.INVESTMENTS,
        categories.DIVIDENDS,
        categories.INTEREST,
        categories.TRADING,
        categories.WITHHOLDING_TAX,
    )
    # The leaf named like its parent: once.
    assert groups[categories.GROUP_GIFTS] == (categories.GROUP_GIFTS, categories.DONATIONS)
    assert groups["Income"][0] == categories.SALARY
    # Dual-side system leaves and Dividends/Interest are not duplicated under Income.
    assert categories.FEES not in groups["Income"]
    assert categories.TRADING not in groups["Income"]
    assert categories.INVESTMENTS not in groups["Income"]
    assert categories.DIVIDENDS not in groups["Income"]
    assert categories.INTEREST not in groups["Income"]
    assert categories.OWN_TRANSFER in groups["Transfer"]
    leaves = dict(query.choices(conn).leaves)
    assert leaves[categories.GROUP_HOME] == (
        categories.RENT,
        categories.UTILITIES,
        categories.HOUSEHOLD,
        categories.CLEANING,
        categories.INSURANCE,
        categories.TAXES,
        categories.PAPERWORK,
    )
    assert leaves[categories.GROUP_BANKING] == (categories.FEES,)
    assert leaves[categories.GROUP_INVESTMENTS] == (
        categories.INVESTMENTS,
        categories.DIVIDENDS,
        categories.INTEREST,
        categories.TRADING,
        categories.WITHHOLDING_TAX,
    )
    assert leaves[categories.GIFTS] == (categories.GIFTS, categories.DONATIONS)
    assert leaves["Income"] == groups["Income"]
    assert next(iter(groups)) == categories.GROUP_HOME
    assert [*groups][-2:] == ["Income", "Transfer"]


@pytest.mark.parametrize("text", ["May", "20266", "2026-13", "2026-02-30", ""])
def test_a_span_must_be_a_day_a_month_or_a_year(text: str) -> None:
    with pytest.raises(ValueError, match=r"month|isoformat|invalid literal|day is out"):
        query.span(text)


def test_multi_currency_service_account_groups_and_parent_filtering() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    span = (date(2026, 8, 1), date(2026, 8, 31))
    close(
        conn,
        OWNER,
        span,
        span[1],
        ("migros", [txn("-10", date=date(2026, 8, 2), source_ref="m1")]),
        (
            "migros",
            [
                txn(
                    "-20",
                    date=date(2026, 8, 3),
                    account="Migros EUR",
                    currency="EUR",
                    source_file="migros_eur.csv",
                    source_ref="m2",
                )
            ],
        ),
        (
            "revolut",
            [
                txn(
                    "-30",
                    date=date(2026, 8, 4),
                    account="Revolut CHF",
                    currency="CHF",
                    source_file="rev_chf.tsv",
                    source_ref="r1",
                )
            ],
        ),
        (
            "revolut",
            [
                txn(
                    "-40",
                    date=date(2026, 8, 5),
                    account="Revolut EUR",
                    currency="EUR",
                    source_file="rev_eur.tsv",
                    source_ref="r2",
                )
            ],
        ),
    )
    # Anna has only one currency at Revolut (GBP): must stay standalone and not vanish in household.
    close(
        conn,
        PARTNER,
        span,
        span[1],
        (
            "revolut",
            [
                txn(
                    "-50",
                    date=date(2026, 8, 6),
                    account="Revolut GBP",
                    currency="GBP",
                    source_file="rev_gbp.tsv",
                    source_ref="r3",
                )
            ],
        ),
    )

    lukas_choices = query.choices(conn, OWNER)
    assert lukas_choices.account_groups == (
        query.AccountGroup("Migros", ("Migros",)),
        query.AccountGroup("Migros EUR", ("Migros EUR",)),
        query.AccountGroup("Revolut", ("Revolut CHF", "Revolut EUR")),
    )
    household_choices = query.choices(conn)
    assert household_choices.account_groups == (
        query.AccountGroup("Migros", ("Migros",)),
        query.AccountGroup("Migros EUR", ("Migros EUR",)),
        query.AccountGroup("Revolut", ("Revolut CHF", "Revolut EUR")),
        query.AccountGroup("Revolut GBP", ("Revolut GBP",)),
    )

    # Parent name filters across all sub-accounts; sub-account name filters only itself.
    assert amounts(query.run(conn, Filter(owner=OWNER, account="Revolut"))) == ["-30", "-40"]
    assert amounts(query.run(conn, Filter(owner=OWNER, account="Revolut EUR"))) == ["-40"]
    # Bare-stem Migros matches ONLY Migros, excluding Migros EUR.
    assert amounts(query.run(conn, Filter(owner=OWNER, account="Migros"))) == ["-10"]
    # Anna has only Revolut GBP (not grouped), so filtering Anna by "Revolut" is refused.
    with pytest.raises(query.QueryError, match="no account named 'Revolut' of Anna"):
        query.run(conn, Filter(owner=PARTNER, account="Revolut"))
    conn.close()


def test_direction_filter_and_money_in_out_sums(conn: sqlite3.Connection) -> None:
    all_rows = query.run(conn, Filter())
    chf, eur = all_rows.totals
    assert (chf.currency, chf.money_in, chf.money_out, chf.total) == (
        "CHF",
        Decimal(12300),
        Decimal("-1400.20"),
        Decimal("10899.80"),
    )
    assert (eur.currency, eur.money_in, eur.money_out, eur.total) == (
        "EUR",
        Decimal(0),
        Decimal(-30),
        Decimal(-30),
    )

    inflows = query.run(conn, Filter(direction="in"))
    assert amounts(inflows) == ["6000", "6100", "200"]
    assert [(s.currency, s.money_in, s.money_out, s.total) for s in inflows.totals] == [
        ("CHF", Decimal(12300), Decimal(0), Decimal(12300))
    ]

    outflows = query.run(conn, Filter(direction="out"))
    assert all(row.amount < 0 for row in outflows.rows)
    assert [(s.currency, s.money_in, s.money_out, s.total) for s in outflows.totals] == [
        ("CHF", Decimal(0), Decimal("-1400.20"), Decimal("-1400.20")),
        ("EUR", Decimal(0), Decimal(-30), Decimal(-30)),
    ]

    # Combines cleanly with account, amount bounds, category, and kind.
    combined = query.run(
        conn,
        Filter(account="Migros", at_least=Decimal(200), at_most=Decimal(1000), direction="out"),
    )
    assert sorted(amounts(combined)) == ["-1000", "-200"]
    assert amounts(query.run(conn, Filter(account="Migros", direction="in", owner=PARTNER))) == [
        "200"
    ]
    assert amounts(query.run(conn, Filter(category=categories.EATING_OUT, direction="in"))) == []
    assert amounts(query.run(conn, Filter(kind=Kind.INCOME, direction="out"))) == []

    with pytest.raises(ValueError, match="direction"):
        Filter(direction="bad")


def test_zero_amount_rows_are_excluded_by_direction_and_counted_without_flow() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    span = (date(2026, 8, 1), date(2026, 8, 31))
    rows = [
        txn(
            "100",
            date=date(2026, 8, 2),
            source_ref="z1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("0", date=date(2026, 8, 3), source_ref="z2"),
        txn("-40", date=date(2026, 8, 4), source_ref="z3"),
    ]
    close(conn, OWNER, span, span[1], ("migros", rows))

    both = query.run(conn, Filter())
    (total,) = both.totals
    assert (total.count, total.money_in, total.money_out, total.total) == (
        3,
        Decimal(100),
        Decimal(-40),
        Decimal(60),
    )
    assert amounts(query.run(conn, Filter(direction="in"))) == ["100"]
    assert amounts(query.run(conn, Filter(direction="out"))) == ["-40"]
    conn.close()


def test_transfer_breakdown_and_exclude_transfers_filter() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    span = (date(2026, 8, 1), date(2026, 8, 31))
    rows = [
        txn(
            "6000",
            date=date(2026, 8, 1),
            source_ref="t1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-120.50", date=date(2026, 8, 2), source_ref="t2"),
        txn(
            "-1500",
            date=date(2026, 8, 3),
            source_ref="t3",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
        txn(
            "500",
            date=date(2026, 8, 4),
            source_ref="t4",
            kind=Kind.FX,
            category=categories.OWN_TRANSFER,
        ),
        txn("-300", date=date(2026, 8, 5), source_ref="t5", kind=Kind.INTERNAL, category=None),
        # An expense-kind row manually placed under a transfer-side category counts as a transfer.
        txn(
            "-200",
            date=date(2026, 8, 6),
            source_ref="t6",
            kind=Kind.EXPENSE,
            category=categories.OWN_TRANSFER,
        ),
        # Zero-amount in-kind transfer increments transfer_count without moving transfer_in/out.
        txn(
            "0",
            date=date(2026, 8, 7),
            source_ref="t7",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
    ]
    close(conn, OWNER, span, span[1], ("migros", rows))
    # Simulate a regular non-transfer row with NULL category_id so coalesce(c.side, '') is verified.
    conn.execute(
        "UPDATE transactions SET category_id = NULL, category_source = NULL WHERE source_ref = 't2'"
    )
    conn.commit()

    all_res = query.run(conn, Filter())
    (chf,) = all_res.totals
    assert chf == query.Sum(
        "",
        "CHF",
        count=7,
        total=Decimal("4379.50"),
        money_in=Decimal(6500),
        money_out=Decimal("-2120.50"),
        transfer_in=Decimal(500),
        transfer_out=Decimal(-2000),
        transfer_count=5,
    )
    assert chf.cashflow_in == Decimal(6000)
    assert chf.cashflow_out == Decimal("-120.50")
    assert chf.transfers == Decimal(-1500)
    assert chf.cashflow_in + chf.cashflow_out + chf.transfers == chf.total

    # Exclude transfers drops TRANSFER, FX, INTERNAL, and transfer-side category rows,
    # while keeping regular rows including those with NULL category_id.
    excluded = query.run(conn, Filter(exclude_transfers=True))
    assert amounts(excluded) == ["6000", "-120.5"]
    (excl_chf,) = excluded.totals
    assert (
        excl_chf.count,
        excl_chf.cashflow_in,
        excl_chf.cashflow_out,
        excl_chf.transfers,
        excl_chf.transfer_count,
        excl_chf.total,
    ) == (2, Decimal(6000), Decimal("-120.50"), Decimal(0), 0, Decimal("5879.50"))

    # Transfer-only query keeps cashflow_in/out at 0 while exposing transfers and transfer_count.
    only_transfers = query.run(conn, Filter(kind=Kind.TRANSFER))
    (tr_chf,) = only_transfers.totals
    assert (
        tr_chf.count,
        tr_chf.cashflow_in,
        tr_chf.cashflow_out,
        tr_chf.transfer_in,
        tr_chf.transfer_out,
        tr_chf.transfers,
        tr_chf.transfer_count,
        tr_chf.total,
    ) == (2, Decimal(0), Decimal(0), Decimal(0), Decimal(-1500), Decimal(-1500), 2, Decimal(-1500))

    # Conflicting exclude_transfers + kind=TRANSFER produces an empty Result.
    assert query.run(conn, Filter(kind=Kind.TRANSFER, exclude_transfers=True)) == query.Result(
        (), (), (), ()
    )
    conn.close()


def test_paired_canceling_transfers_preserve_transfer_in_and_out_volumes() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    span = (date(2026, 8, 1), date(2026, 8, 31))
    rows = [
        txn("-500", date=date(2026, 8, 2), source_ref="p1"),
        txn(
            "-1000",
            date=date(2026, 8, 3),
            source_ref="p2",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
        txn(
            "1000",
            date=date(2026, 8, 4),
            source_ref="p3",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
    ]
    close(conn, OWNER, span, span[1], ("migros", rows))
    (chf,) = query.run(conn, Filter()).totals
    assert (
        chf.cashflow_in,
        chf.cashflow_out,
        chf.transfer_in,
        chf.transfer_out,
        chf.transfers,
        chf.transfer_count,
        chf.total,
    ) == (
        Decimal(0),
        Decimal(-500),
        Decimal(1000),
        Decimal(-1000),
        Decimal(0),
        2,
        Decimal(-500),
    )
    conn.close()


def test_filtering_by_investments_group_vs_securities_leaf_and_banking() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    span = (date(2026, 8, 1), date(2026, 8, 31))
    rows = [
        txn(
            "-1000",
            date=date(2026, 8, 1),
            source_ref="buy",
            kind=Kind.SECURITY_TRADE,
            category=categories.INVESTMENTS,
            description="Buy ACME",
        ),
        txn(
            "1100",
            date=date(2026, 8, 2),
            source_ref="sell",
            kind=Kind.SECURITY_TRADE,
            category=categories.INVESTMENTS,
            description="Sell ACME",
        ),
        txn(
            "50",
            date=date(2026, 8, 3),
            source_ref="div",
            kind=Kind.DIVIDEND,
            category=categories.DIVIDENDS,
            description="ACME Div",
        ),
        txn(
            "12",
            date=date(2026, 8, 4),
            source_ref="int_pos",
            kind=Kind.INTEREST,
            category=categories.INTEREST,
            description="Credit Interest",
        ),
        txn(
            "-4",
            date=date(2026, 8, 5),
            source_ref="int_neg",
            kind=Kind.INTEREST,
            category=categories.INTEREST,
            description="Debit Interest",
        ),
        txn(
            "-7.50",
            date=date(2026, 8, 6),
            source_ref="wht",
            kind=Kind.TAX,
            category=categories.WITHHOLDING_TAX,
            description="ACME WHT",
        ),
        txn(
            "-2",
            date=date(2026, 8, 7),
            source_ref="fee",
            kind=Kind.COMMISSION,
            category=categories.FEES,
            description="Commission",
        ),
        txn(
            "-35",
            date=date(2026, 8, 8),
            source_ref="trd",
            kind=Kind.EXPENSE,
            category=categories.TRADING,
            description="Trading PnL",
        ),
    ]
    close(conn, OWNER, span, span[1], ("ibkr", rows))

    inv_descs = [r.description for r in query.run(conn, Filter(category="Investments")).rows]
    assert inv_descs == [
        "Buy ACME",
        "Sell ACME",
        "ACME Div",
        "Credit Interest",
        "ACME WHT",
        "Trading PnL",
    ]

    sec_descs = [r.description for r in query.run(conn, Filter(category="Securities")).rows]
    assert sec_descs == ["Buy ACME", "Sell ACME"]

    bank_descs = [r.description for r in query.run(conn, Filter(category="Banking")).rows]
    assert bank_descs == ["Debit Interest", "Commission"]
    conn.close()


def test_query_stays_strict_without_known_owners_and_validates_non_owner_filters(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(query.QueryError, match="no owner named 'Elena'"):
        query.run(conn, Filter(owner="Elena"))

    empty = query.run(conn, Filter(owner="Elena", merchant="Coop"), known_owners=("Elena",))
    assert (empty.rows, empty.totals, empty.by_year, empty.by_month) == ((), (), (), ())

    with pytest.raises(query.QueryError, match="no account named 'Migros' of Elena"):
        query.run(conn, Filter(owner="Elena", account="Migros"), known_owners=("Elena",))

    with pytest.raises(query.QueryError, match="no category named 'NoSuch'"):
        query.run(conn, Filter(owner="Elena", category="NoSuch"), known_owners=("Elena",))


def test_closed_sub_account_remains_filterable_in_transactions_choices_and_queries() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    span = (date(2026, 8, 1), date(2026, 8, 31))
    rows = [
        txn(
            "1000",
            date=date(2026, 8, 5),
            account="IBKR USD",
            currency="USD",
            source_ref="usd1",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
        txn(
            "50000",
            date=date(2026, 8, 6),
            account="IBKR JPY",
            currency="JPY",
            source_ref="jpy1",
            kind=Kind.FX,
            description="FX into JPY",
        ),
        txn(
            "-50000",
            date=date(2026, 8, 20),
            account="IBKR JPY",
            currency="JPY",
            source_ref="jpy2",
            kind=Kind.FX,
            description="FX out of JPY",
        ),
    ]
    close(conn, OWNER, span, span[1], ("ibkr", rows))
    closing.close(conn, owner=OWNER, account="IBKR JPY", day=date(2026, 8, 31))

    found = query.choices(conn, OWNER)
    assert "IBKR JPY" in found.accounts
    ibkr_group = next(g for g in found.account_groups if g.name == "IBKR")
    assert "IBKR JPY" in ibkr_group.parts

    jpy_rows = query.run(conn, Filter(owner=OWNER, account="IBKR JPY")).rows
    assert [r.description for r in jpy_rows] == ["FX into JPY", "FX out of JPY"]
    parent_rows = query.run(conn, Filter(owner=OWNER, account="IBKR")).rows
    assert len(parent_rows) == 3
    conn.close()
