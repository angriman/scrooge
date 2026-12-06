import os
import re
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from scrooge import (
    cashflow,
    categories,
    classification,
    months,
    pipeline,
    portfolio_performance,
    staging,
)
from scrooge.categories import Extra
from scrooge.extractors.migros import extract as extract_migros
from scrooge.models import CashBalance, Holding, Kind, TypedHolding
from scrooge.staging import Batch
from scrooge.storage import db, holdings, store
from scrooge.storage.money import PrecisionError, from_nano
from scrooge.validation import (
    CertificatesDisagreeError,
    ChainMismatchError,
    HoldingsMismatchError,
    MissingLotsError,
    MissingStatementError,
)
from tests.conftest import INSTRUMENTS, write_rules
from tests.extractors.golden import FIXTURES
from tests.storage.helpers import (
    AUGUST,
    OCTOBER,
    OWNER,
    PARTNER,
    PEOPLE,
    SEPTEMBER,
    batch,
    bill,
    certificate,
    certified,
    dump,
    migros,
    rows,
    statement,
    tastytrade,
    trade,
    txn,
)

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)  # after every day the fixtures cover
LATER = datetime(2026, 12, 21, 9, 30, tzinfo=UTC)


def new_database() -> sqlite3.Connection:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    return conn


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = new_database()
    yield connection
    connection.close()


def month_of(month: date, opening: str, *amounts: str) -> Batch:
    """A month with just a Migros statement."""
    return batch(migros(opening, *amounts, month=month), month=month)


def fixture_batch(folder: Path, rules: Path | None = None) -> Batch:
    """September 2026 from the redacted fixtures, through the real pipeline."""
    statements, skipped = pipeline.load_statements(folder)
    month = pipeline.process(
        [(s.source, s.extraction) for s in statements],
        classification.load_rules([rules or write_rules(folder)]),
        INSTRUMENTS,
        skipped,
    )
    return Batch(OWNER, statements, month, PEOPLE)


def stage_september(
    conn: sqlite3.Connection, folder: Path, rules: Path | None = None, now: datetime = NOW
) -> staging.Staged:
    """The fixture month, after the August purchase of the bill that matures in it."""
    bought = bill("-9920", "10000", date(2026, 8, 20), price=Decimal("99.2"))
    staging.stage(conn, tastytrade(bought, month=AUGUST), now)
    return staging.stage(conn, fixture_batch(folder, rules), now)


FIRST = "2026-09-01"  # for queries that look at September only

# ------------------------------------------------------------------ the fixture month


def test_every_transaction_of_the_month_is_stored(conn: sqlite3.Connection, folder: Path) -> None:
    september = fixture_batch(folder)
    staged = stage_september(conn, folder)
    assert (staged.transactions, staged.uncategorized) == (len(september.month.transactions), 0)
    assert staged.gaps == staged.differences == staged.nothing_new == ()
    assert (staged.already, staged.later) == (0, 0)
    # one row more than the statements have: the interest split off the matured bill
    stored_rows = rows(conn, "SELECT count(*) FROM transactions WHERE booking_date >= ?", FIRST)
    assert stored_rows == [(staged.transactions + 1,)]

    expected: dict[tuple[str, str], Decimal] = {}
    for row in september.month.transactions:
        key = (row.account, row.currency)
        expected[key] = expected.get(key, Decimal(0)) + row.amount
    stored = rows(
        conn,
        "SELECT a.name, t.currency, sum(t.amount_nano) FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id WHERE t.booking_date >= ? GROUP BY 1, 2",
        FIRST,
    )
    assert {(name, currency): from_nano(total) for name, currency, total in stored} == expected


def test_both_dates_are_stored(conn: sqlite3.Connection, folder: Path) -> None:
    staging.stage(conn, fixture_batch(folder), NOW)
    card = rows(
        conn,
        "SELECT date, booking_date FROM transactions WHERE description LIKE 'ALPENBAHN%'",
    )
    assert card == [("2026-08-04", "2026-09-04")]  # bought in August, billed in September
    outside = rows(
        conn,
        "SELECT count(*) FROM transactions WHERE booking_date NOT BETWEEN ? AND ?",
        "2026-09-01",
        "2026-09-30",
    )
    assert outside == [(0,)]


def test_a_schwab_award_account_is_a_broker_account(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    (tmp_path / "Schwab.csv").write_bytes(
        (Path(__file__).parent / "fixtures" / "schwab" / "transactions.csv").read_bytes()
    )
    staging.stage(conn, fixture_batch(tmp_path), NOW)
    assert rows(conn, "SELECT kind FROM accounts WHERE name = 'Schwab'") == [("broker_cash",)]


def test_accounts_trades_and_statement_files_are_stored(
    conn: sqlite3.Connection, folder: Path
) -> None:
    staging.stage(conn, fixture_batch(folder), NOW)
    accounts = dict(rows(conn, "SELECT name, kind || ':' || source FROM accounts"))
    assert accounts["Migros"] == "bank:migros"
    assert accounts["Swisscard"] == "card:swisscard"  # an account of its own
    assert accounts["IBKR USD"] == "broker_cash:ibkr"
    assert accounts["Tastytrade"] == "broker_cash:tastytrade"
    files = dict(rows(conn, "SELECT source, reconciled FROM statement_files"))
    assert files["migros"] == "yes"
    assert files["revolut_savings"] == "nothing_to_check"
    assert set(files) == {"ibkr", "migros", "revolut", "revolut_savings", "swisscard", "tastytrade"}
    # every buy and sell, plus the bill that matured at each broker and the shares moved in
    trades = rows(conn, "SELECT count(*) FROM trades")
    month = fixture_batch(folder).month
    bought = [t for t in month.transactions if t.kind is Kind.SECURITY_TRADE]
    assert trades == [(len(bought) + 3,)]
    bills = rows(conn, "SELECT symbol, maturity FROM instruments WHERE type = 'bill' ORDER BY 1")
    assert ("912797ZZ1", "2026-12-24") in bills


def test_importing_the_same_month_again_changes_nothing(
    conn: sqlite3.Connection, folder: Path
) -> None:
    stage_september(conn, folder)
    before = dump(conn)
    stage_september(conn, folder, now=LATER)
    assert dump(conn) == before


def test_staged_statements_are_invisible_until_committed(
    conn: sqlite3.Connection, folder: Path
) -> None:
    staged = stage_september(conn, folder)
    assert rows(conn, "SELECT count(*) FROM committed_transactions") == [(0,)]
    done = staging.commit(conn, owner=OWNER, now=LATER)
    assert len(done) == 7  # the six statements of September and the bill bought in August
    assert {f.source for f in done} >= {"migros", "swisscard"}
    visible = rows(conn, "SELECT count(*), min(booking_date) FROM committed_transactions")
    assert visible == [(staged.transactions + 2, "2026-08-20")]  # the purchase, the interest
    assert rows(conn, "SELECT DISTINCT committed_at FROM statement_files") == [
        ("2026-12-21T09:30:00+00:00",)
    ]
    sample = rows(
        conn,
        "SELECT owner, account, category, category_parent, category_side "
        "FROM committed_transactions WHERE description LIKE 'FRISCHMARKT%' LIMIT 1",
    )
    assert sample == [(OWNER, "Swisscard", categories.GROCERIES, categories.GROUP_FOOD, "expenses")]


def test_committing_again_is_a_no_op(conn: sqlite3.Connection, folder: Path) -> None:
    stage_september(conn, folder)
    staging.commit(conn, owner=OWNER, now=NOW)
    before = dump(conn)
    assert staging.commit(conn, owner=OWNER, now=LATER) == []
    assert dump(conn) == before


def test_a_committed_statement_read_again_adds_nothing(
    conn: sqlite3.Connection, folder: Path
) -> None:
    first = stage_september(conn, folder)
    staging.commit(conn, owner=OWNER, now=NOW)
    before = dump(conn)
    again = staging.stage(conn, fixture_batch(folder), LATER)
    assert dump(conn) == before  # the same statements: found there, nothing touched
    assert (again.transactions, again.files, again.differences) == (0, (), ())
    assert again.already == first.transactions
    assert len(again.nothing_new) == 6


def test_uncategorized_rows_block_the_commit(conn: sqlite3.Connection, folder: Path) -> None:
    rules = folder / "few.yaml"
    rules.write_text("rules:\n  - {match: 'Hans Muster', category: Rent}\n", encoding="utf-8")
    staged = stage_september(conn, folder, rules)
    assert staged.uncategorized > 0
    with pytest.raises(staging.UncategorizedRowsError, match=f"{staged.uncategorized} staged"):
        staging.commit(conn, owner=OWNER, now=NOW)
    assert rows(conn, "SELECT count(*) FROM committed_transactions") == [(0,)]


# ------------------------------------------------------------------ months by hand


def test_internal_rows_need_no_category(conn: sqlite3.Connection) -> None:
    bill = migros("1000", "-200", kind=Kind.INTERNAL, category="", description="Swisscard")
    assert staging.stage(conn, batch(bill), NOW).uncategorized == 0
    assert staging.commit(conn, owner=OWNER, now=NOW)


def test_nothing_staged_means_nothing_to_commit(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("0", "-1")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    for owner in (OWNER, "Nobody"):
        assert staging.commit(conn, owner=owner, now=LATER) == []


@pytest.mark.parametrize("owner", [OWNER, "Nobody"])
def test_a_statement_that_is_not_there_cannot_be_taken_back_or_discarded(
    conn: sqlite3.Connection, owner: str
) -> None:
    staging.stage(conn, batch(migros("0", "-1")), NOW)
    with pytest.raises(staging.NothingStagedError, match=f"{owner} has no statement 99"):
        staging.uncommit(conn, owner=owner, file_id=99)
    with pytest.raises(staging.NothingStagedError, match=f"{owner} has no statement 99"):
        staging.discard(conn, owner=owner, file_id=99)


def test_categories_follow_the_sign_and_fall_back_to_the_other_side(
    conn: sqlite3.Connection,
) -> None:
    amounts = {
        "expense": txn("-50", description="expense", category=categories.TRADING),
        "income": txn("70", description="income", category=categories.TRADING),
        "refund": txn("5", description="refund", category=categories.GROCERIES),
        "clawback": txn("-9", description="clawback", category=categories.SALARY),
        "transfer": txn("-100", description="transfer", category=categories.REVOLUT_TOP_UP),
    }
    staging.stage(conn, batch(statement("migros", list(amounts.values()))), NOW)
    sides = dict(
        rows(
            conn,
            "SELECT t.description, c.side || '/' || c.key FROM transactions t "
            "JOIN categories c ON c.id = t.category_id",
        )
    )
    assert sides == {
        "expense": f"expenses/{categories.TRADING}",
        "income": f"income/{categories.TRADING}",
        "refund": f"expenses/{categories.GROCERIES}",
        "clawback": f"income/{categories.SALARY}",
        "transfer": f"transfer/{categories.REVOLUT_TOP_UP}",
    }
    assert rows(conn, "SELECT DISTINCT category_source FROM transactions") == [("rule",)]


def test_an_unknown_category_stops_the_import(conn: sqlite3.Connection) -> None:
    with pytest.raises(store.UnknownCategoryError, match="'Unicorni'"):
        staging.stage(conn, batch(migros("0", "-1", category="Unicorni")), NOW)
    assert rows(conn, "SELECT count(*) FROM owners") == [(0,)]  # nothing was kept


def test_the_taxonomy_is_seeded_once(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("0", "-1")), NOW)
    before = rows(conn, "SELECT * FROM categories ORDER BY id")
    staging.stage(conn, batch(migros("0", "-1")), NOW)
    assert rows(conn, "SELECT * FROM categories ORDER BY id") == before
    tree = rows(
        conn,
        "SELECT c.key, p.key FROM categories c JOIN categories p ON p.id = c.parent_id "
        "WHERE c.key IN ('gifts', 'flights') ORDER BY 1",
    )
    assert tree == [
        (categories.FLIGHTS, categories.GROUP_TRANSPORT),
        (categories.GIFTS, categories.GROUP_GIFTS),
    ]


def test_added_categories_are_stored_with_the_taxonomy(conn: sqlite3.Connection) -> None:
    added = (
        Extra("Prestiti", "expenses", "Prestiti"),
        Extra("Garden", "expenses", categories.GROUP_HOME),
        Extra("Prestiti", "income"),
    )
    lent = batch(migros("0", "-1", category=added[0].key))  # a row carries the key
    staging.stage(conn, replace(lent, categories=(*categories.seed(), *added)), NOW)
    tree = rows(
        conn,
        "SELECT c.key, c.side, p.key FROM categories c LEFT JOIN categories p "
        "ON p.id = c.parent_id WHERE c.key IN ('prestiti', 'garden') ORDER BY c.id",
    )
    assert tree == [
        ("garden", "expenses", categories.GROUP_HOME),
        ("prestiti", "expenses", None),
        ("prestiti", "expenses", "prestiti"),
        ("prestiti", "income", None),
    ]
    used = "SELECT c.side, p.key FROM transactions t JOIN categories c ON c.id = t.category_id "
    assert rows(conn, used + "JOIN categories p ON p.id = c.parent_id") == [
        ("expenses", "prestiti")
    ]
    names = rows(conn, "SELECT DISTINCT name FROM categories WHERE key IN ('prestiti', 'garden')")
    assert sorted(names) == [("Garden",), ("Prestiti",)]  # an added category's label


def test_money_between_the_two_of_us_is_marked(conn: sqlite3.Connection) -> None:
    lines = [
        txn("-40", description="TWINT Anna Meier", category=categories.EATING_OUT),
        txn("25", description="Bonifico", counterparty="ANNA MEIER", category=categories.REFUNDS),
        txn("-12", description="KONSUM"),
        txn(
            "-500", description="ANNA MEIER", kind=Kind.TRANSFER, category=categories.REVOLUT_TOP_UP
        ),
        txn("-3", description="LUKAS MEIER"),  # the owner is not their own counterparty
    ]
    staging.stage(conn, batch(statement("migros", lines)), NOW)
    marked = rows(
        conn,
        "SELECT t.amount_nano, o.name FROM transactions t "
        "LEFT JOIN owners o ON o.id = t.counterparty_owner_id ORDER BY t.amount_nano",
    )
    assert marked == [
        (-500_000_000_000, None),
        (-40_000_000_000, PARTNER),
        (-12_000_000_000, None),
        (-3_000_000_000, None),
        (25_000_000_000, PARTNER),
    ]


def marked(conn: sqlite3.Connection) -> list[tuple[Any, ...]]:
    return rows(
        conn,
        "SELECT o.name, t.amount_nano / 1000000000, c.name FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id JOIN owners o ON o.id = a.owner_id "
        "LEFT JOIN owners c ON c.id = t.counterparty_owner_id ORDER BY o.name, t.source_ref",
    )


def revolut(*lines: tuple[str, str, int], owner: str = OWNER) -> Batch:
    """A Revolut statement: one row per (amount, description, day of September)."""
    found = [
        txn(
            amount,
            description=text,
            account="Revolut EUR",
            currency="EUR",
            date=SEPTEMBER.replace(day=day),
            source_ref=str(n),
            source_file="revolut.tsv",
        )
        for n, (amount, text, day) in enumerate(lines, start=1)
    ]
    return batch(statement("revolut", found), owner=owner)


def test_the_half_that_does_not_name_the_other_person_is_marked_too(
    conn: sqlite3.Connection,
) -> None:
    his = revolut(
        ("-200", "Revolut Bank", 7),  # her 200 of the day after
        ("-200", "Revolut Bank", 20),  # nobody received this one
        ("-50", "Transfer to ANNA MEIER", 9),  # named on both sides
        ("-50", "Revolut Bank", 9),  # her second 50 of that day
        ("30", "Revolut Bank", 12),  # two days from her payment: not the same money
    )
    hers = revolut(
        ("200", "Transfer from LUKAS MEIER", 8),
        ("50", "Transfer from LUKAS MEIER", 9),
        ("50", "Transfer from LUKAS MEIER", 9),
        ("-30", "Transfer to LUKAS MEIER", 10),
        ("200", "Transfer from LUKAS MEIER", 28),  # he sent it from somewhere else
        owner=PARTNER,
    )
    staging.stage(conn, his, NOW)
    assert [who for _, _, who in marked(conn)] == [None, None, PARTNER, None, None]
    staging.stage(conn, hers, NOW)  # her import settles his rows as well
    hers_then_his = [who for _, _, who in marked(conn)]
    assert hers_then_his[:5] == [OWNER] * 5
    assert hers_then_his[5:] == [PARTNER, None, PARTNER, PARTNER, None]
    before = dump(conn)
    staging.stage(conn, his, NOW)  # and the order of the imports does not matter
    assert dump(conn)["transactions"] == before["transactions"]


def test_a_mark_made_by_pairing_goes_when_the_other_half_is_discarded(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, revolut(("-200", "Revolut Bank", 7)), NOW)
    staging.stage(conn, revolut(("200", "Transfer from LUKAS MEIER", 8), owner=PARTNER), NOW)
    assert [who for _, _, who in marked(conn)] == [OWNER, PARTNER]  # hers, then his
    owner = store.owner_id(conn, PARTNER)
    assert owner is not None
    staging.discard(conn, owner=PARTNER, file_id=store.statement_files(conn, owner)[0].id)
    assert [who for _, _, who in marked(conn)] == [None]  # an expense of the family again
    staging.stage(conn, revolut(("200", "Transfer from LUKAS MEIER", 8), owner=PARTNER), NOW)
    assert [who for _, _, who in marked(conn)] == [OWNER, PARTNER]  # and paired again


def test_a_mark_made_by_pairing_goes_when_the_other_import_lacks_the_row(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, revolut(("-200", "Revolut Bank", 7)), NOW)
    staging.stage(conn, revolut(("200", "Transfer from LUKAS MEIER", 8), owner=PARTNER), NOW)
    staging.stage(conn, revolut(("5", "Interest", 8), owner=PARTNER), NOW)  # the row is gone
    assert [who for _, _, who in marked(conn)] == [None, None]


def test_a_mark_made_by_pairing_is_given_to_another_half_when_one_goes(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, revolut(("-200", "Revolut Bank", 7), ("-200", "Revolut Bank", 8)), NOW)
    staging.stage(conn, revolut(("200", "Transfer from LUKAS MEIER", 7), owner=PARTNER), NOW)
    assert [who for _, _, who in marked(conn)] == [OWNER, PARTNER, None]
    staging.stage(conn, revolut(("200", "Transfer from LUKAS MEIER", 8), owner=PARTNER), NOW)
    assert [who for _, _, who in marked(conn)] == [OWNER, None, PARTNER]  # the first one is free


def test_a_row_the_statement_names_keeps_its_owner_without_a_partner(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, revolut(("-50", "Transfer to ANNA MEIER", 9)), NOW)
    staging.stage(conn, revolut(("5", "Interest", 9), owner=PARTNER), NOW)
    assert [who for _, _, who in marked(conn)] == [None, PARTNER]


def test_a_committed_mark_stays_when_the_other_half_is_taken_back(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, revolut(("-200", "Revolut Bank", 7)), NOW)
    staging.stage(conn, revolut(("200", "Transfer from LUKAS MEIER", 8), owner=PARTNER), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    staging.commit(conn, owner=PARTNER, now=NOW)
    owner = store.owner_id(conn, PARTNER)
    assert owner is not None
    staging.uncommit(conn, owner=PARTNER, file_id=store.statement_files(conn, owner)[0].id)
    staging.discard(conn, owner=PARTNER, file_id=store.statement_files(conn, owner)[0].id)
    assert [who for _, _, who in marked(conn)] == [PARTNER]  # his, committed


def test_a_committed_month_is_not_marked_afterwards(conn: sqlite3.Connection) -> None:
    staging.stage(conn, revolut(("-200", "Revolut Bank", 7)), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    staging.stage(conn, revolut(("200", "From LUKAS MEIER", 7), owner=PARTNER), NOW)
    assert [who for _, _, who in marked(conn)] == [OWNER, None]


def test_another_bank_or_currency_is_not_the_other_half(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("500", "-200", description="Bonifico")), NOW)
    staging.stage(conn, revolut(("200", "From LUKAS MEIER", 10), owner=PARTNER), NOW)
    assert [who for _, _, who in marked(conn)] == [OWNER, None]


def test_each_person_has_their_own_accounts_and_commits(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("100", "-1")), NOW)
    staging.stage(conn, batch(migros("900", "-2"), owner=PARTNER), NOW)
    staging.commit(conn, owner=PARTNER, now=NOW)
    files = "SELECT o.name, f.committed_at IS NOT NULL FROM statement_files f JOIN owners o "
    assert rows(conn, files + "ON o.id = f.owner_id") == [(OWNER, 0), (PARTNER, 1)]
    assert rows(conn, "SELECT owner, account, amount_nano FROM committed_transactions") == [
        (PARTNER, "Migros", -2_000_000_000)
    ]
    assert rows(conn, "SELECT count(*) FROM accounts WHERE name = 'Migros'") == [(2,)]


def test_trades_and_instruments(conn: sqlite3.Connection) -> None:
    buys = [
        trade("-2025", "WIDG", "20"),
        trade(
            "-9851",
            "912797ZZ1",
            "10000",
            price=Decimal("98.51"),
            asset_tab="Bonds",
            maturity=date(2026, 12, 24),
            source_ref="Trades:2",
        ),
    ]
    staging.stage(conn, batch(statement("ibkr", buys)), NOW)
    stored = rows(
        conn,
        "SELECT i.symbol, i.type, i.currency, i.maturity, t.quantity, t.price, t.cost_nano "
        "FROM trades t JOIN instruments i ON i.id = t.instrument_id ORDER BY 1",
    )
    assert stored == [
        ("912797ZZ1", "bill", "USD", "2026-12-24", "10000", "98.51", 9_851_000_000_000),
        ("WIDG", "etf", "USD", None, "20", "101.25", 2_025_000_000_000),
    ]
    staging.stage(conn, batch(statement("ibkr", [replace(buys[1], maturity=None)])), NOW)
    assert rows(conn, "SELECT maturity FROM instruments WHERE type = 'bill'") == [("2026-12-24",)]
    assert rows(conn, "SELECT count(*) FROM trades") == [(1,)]  # WIDG went with its transaction


def test_a_manual_category_survives_a_new_import(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("0", "-30", "-8")), NOW)
    (txn_id,) = rows(conn, "SELECT id FROM transactions WHERE amount_nano = -30000000000")[0]
    (flights,) = rows(conn, "SELECT id FROM categories WHERE key = 'flights'")[0]
    conn.execute(
        "INSERT INTO overrides (transaction_id, category_id, created_at) VALUES (?, ?, 'x')",
        (txn_id, flights),
    )
    (other,) = rows(conn, "SELECT id FROM transactions WHERE amount_nano = -8000000000")[0]
    conn.execute(
        "INSERT INTO overrides (transaction_id, kind, created_at) VALUES (?, 'transfer', 'x')",
        (other,),
    )
    staging.stage(conn, batch(migros("0", "-30", "-8")), LATER)
    kept = rows(
        conn,
        "SELECT t.amount_nano, c.key, t.category_source, t.kind FROM transactions t "
        "JOIN categories c ON c.id = t.category_id ORDER BY 1",
    )
    assert kept == [
        (-30_000_000_000, categories.FLIGHTS, "manual", "expense"),
        (-8_000_000_000, categories.GROCERIES, "rule", "transfer"),
    ]


def test_a_re_exported_statement_replaces_the_old_one(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("0", "-30", "-8")), NOW)
    corrected = replace(migros("0", "-30", "-8", "-2"), sha256="another export")
    staging.stage(conn, batch(corrected), LATER)
    assert rows(conn, "SELECT sha256, imported_at FROM statement_files") == [
        ("another export", "2026-12-21T09:30:00+00:00")
    ]
    totals = rows(conn, "SELECT count(*), sum(amount_nano) FROM transactions")
    assert totals == [(3, -40_000_000_000)]
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-08-31", 0),
        ("2026-09-30", -40_000_000_000),
    ]


def test_a_file_that_still_has_rows_is_kept(conn: sqlite3.Connection) -> None:
    both = [
        txn("-1", account="Revolut CHF", source_file="all.tsv"),
        txn("-2", account="Revolut EUR", currency="EUR", source_file="all.tsv"),
    ]
    staging.stage(conn, batch(statement("revolut", both)), NOW)
    only_chf = [txn("-1", account="Revolut CHF", source_file="chf.tsv")]
    staging.stage(conn, batch(statement("revolut", only_chf)), LATER)
    assert rows(conn, "SELECT filename FROM statement_files ORDER BY 1") == [
        ("all.tsv",),
        ("chf.tsv",),
    ]
    assert rows(
        conn,
        "SELECT a.name, f.filename FROM transactions t JOIN accounts a ON a.id = t.account_id "
        "JOIN statement_files f ON f.id = t.statement_file_id ORDER BY 1",
    ) == [("Revolut CHF", "chf.tsv"), ("Revolut EUR", "all.tsv")]


def test_two_statements_of_one_account_are_refused(conn: sqlite3.Connection) -> None:
    first = statement("revolut", [txn("-1", account="Revolut CHF", source_file="a.tsv")])
    second = statement("revolut", [txn("-1", account="Revolut CHF", source_file="b.tsv")])
    with pytest.raises(staging.DuplicateStatementError, match=r"a\.tsv and b\.tsv are both"):
        staging.stage(conn, batch(first, second), NOW)
    assert rows(conn, "SELECT count(*) FROM transactions") == [(0,)]


def test_one_name_cannot_be_two_accounts(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("0", "-1")), NOW)
    euros = statement("migros", [txn("-1", currency="EUR")])
    with pytest.raises(store.AccountMismatchError, match="'Migros' is in CHF"):
        staging.stage(conn, batch(euros), NOW)


def test_an_amount_that_does_not_fit_is_refused_and_nothing_is_kept(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(PrecisionError):
        staging.stage(conn, batch(statement("migros", [txn("-0.0000000001")])), NOW)
    assert rows(conn, "SELECT count(*) FROM statement_files") == [(0,)]


# ------------------------------------------------------------------ the chain of balances


def test_statement_balances_are_stored_at_both_ends(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("1000", "-200", "50")), NOW)
    assert rows(conn, "SELECT date, amount_nano, source FROM balances ORDER BY 1") == [
        ("2026-08-31", 1_000_000_000_000, "statement"),
        ("2026-09-30", 850_000_000_000, "statement"),
    ]


def test_the_next_month_must_open_where_this_one_closed(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("1000", "-200")), NOW)
    before = dump(conn)
    wrong = month_of(OCTOBER, "790", "-90")
    with pytest.raises(ChainMismatchError) as caught:
        staging.stage(conn, wrong, NOW)
    assert (caught.value.expected, caught.value.actual) == (Decimal(700), Decimal(710))
    assert caught.value.span == (date(2026, 9, 30), date(2026, 10, 31))
    assert "Migros (CHF): balance 700 on 2026-10-31" in str(caught.value)
    assert dump(conn) == before

    staging.stage(conn, month_of(OCTOBER, "800", "-90"), NOW)
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-08-31", 1_000_000_000_000),
        ("2026-09-30", 800_000_000_000),
        ("2026-10-31", 710_000_000_000),
    ]


def test_an_earlier_month_imported_later_is_checked_too(conn: sqlite3.Connection) -> None:
    staging.stage(conn, month_of(OCTOBER, "800", "-90"), NOW)
    with pytest.raises(ChainMismatchError, match="2026-10-31"):
        staging.stage(conn, batch(migros("1000", "-150")), NOW)  # closes on 850, not 800
    staging.stage(conn, batch(migros("1000", "-200")), NOW)
    assert staging.commit(conn, owner=OWNER, now=NOW)


def test_a_month_without_a_statement_is_reported_and_blocks_the_commit(
    conn: sqlite3.Connection,
) -> None:
    november = date(2026, 11, 1)
    staging.stage(conn, batch(migros("1000", "-200")), NOW)
    staged = staging.stage(conn, month_of(november, "650", "-50"), NOW)
    assert staged.gaps == (
        (
            "Migros (CHF): no statement covers the days after 2026-09-30 up to 2026-10-31, "
            "yet the balance went from 800 to 650"
        ),
    )
    with pytest.raises(MissingStatementError, match="no statement covers") as caught:
        staging.commit(conn, owner=OWNER, now=NOW)
    assert caught.value.span == (date(2026, 9, 30), date(2026, 10, 31))
    assert caught.value.balances == (Decimal(800), Decimal(650))
    assert rows(conn, "SELECT count(*) FROM committed_transactions") == [(0,)]

    filled = staging.stage(conn, month_of(OCTOBER, "800", "-150"), NOW)
    assert filled.gaps == ()
    assert staging.commit(conn, owner=OWNER, now=NOW)


def test_a_quiet_month_without_a_statement_is_no_gap(conn: sqlite3.Connection) -> None:
    november = date(2026, 11, 1)
    staging.stage(conn, batch(migros("1000", "-200")), NOW)
    staged = staging.stage(conn, month_of(november, "800", "-50"), NOW)
    assert staged.gaps == ()
    assert staging.commit(conn, owner=OWNER, now=NOW)


MIGROS_CSV = (FIXTURES / "migros" / "migros.csv").read_text(encoding="utf-8")
EXPORTED = datetime(2026, 9, 30, 8, 0, tzinfo=UTC)  # the fixture's last day


def quiet_export(saldo: str = "9000.00", iban: str = "CH00 0000 0000 0000 0000 0") -> Batch:
    """A Migros export of September with no bookings, its `Saldo:` of the export day."""
    text = MIGROS_CSV[: MIGROS_CSV.index('"01.09.2026"')].replace("CHF 9000.00", f"CHF {saldo}")
    text = text.replace("CH00 0000 0000 0000 0000 0", iban)
    extraction = extract_migros(text, source_file="quiet.csv")
    return batch(pipeline.Statement("migros", "quiet.csv", f"quiet {saldo} {iban}", extraction))


def test_an_export_without_bookings_up_to_its_import_keeps_its_balance(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, quiet_export(), EXPORTED)
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-08-31", 9_000_000_000_000),
        ("2026-09-29", 9_000_000_000_000),
    ]
    # Its balance is stored, but nothing in it was checked.
    assert rows(conn, "SELECT reconciled FROM statement_files") == [("nothing_to_check",)]
    assert staging.commit(conn, owner=OWNER, now=EXPORTED)


def test_an_export_without_bookings_that_ends_before_its_import_is_refused(
    conn: sqlite3.Connection,
) -> None:
    # Imported on 1 October: something may have been booked that morning, before the export,
    # and its balance would then not be the one of 30 September.
    later = datetime(2026, 10, 1, 8, 0, tzinfo=UTC)
    with pytest.raises(staging.StagingError, match="no bookings and runs to 2026-09-30"):
        staging.stage(conn, quiet_export(), later)
    assert rows(conn, "SELECT count(*) FROM statement_files") == [(0,)]


def test_an_export_without_bookings_must_follow_on_from_the_one_before(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, batch(migros("8000", "-200", month=AUGUST)), EXPORTED)
    with pytest.raises(ChainMismatchError, match="2026-08-31") as caught:
        staging.stage(conn, quiet_export("9000.00"), EXPORTED)
    assert (caught.value.expected, caught.value.actual) == (Decimal(9000), Decimal(7800))
    staging.stage(conn, quiet_export("7800.00"), EXPORTED)
    assert staging.commit(conn, owner=OWNER, now=EXPORTED)


def test_two_account_numbers_on_one_account_are_refused(conn: sqlite3.Connection) -> None:
    staging.stage(conn, quiet_export(), EXPORTED)
    staging.commit(conn, owner=OWNER, now=EXPORTED)
    savings = quiet_export(iban="CH11 1111 1111 1111 1111 1")
    with pytest.raises(staging.DuplicateStatementError, match="account_labels"):
        staging.stage(conn, savings, EXPORTED)
    # The same number again is no other account.
    assert staging.stage(conn, quiet_export(), EXPORTED).nothing_new == ("quiet.csv",)


def test_two_account_numbers_on_one_account_in_one_import_are_refused(
    conn: sqlite3.Connection,
) -> None:
    private = migros("8000", "-200", month=AUGUST)
    private = replace(
        private, extraction=replace(private.extraction, account_id="CH0000000000000000000")
    )
    savings = quiet_export(iban="CH11 1111 1111 1111 1111 1").statements[0]
    with pytest.raises(staging.DuplicateStatementError, match="is of account number"):
        staging.stage(conn, batch(private, savings), EXPORTED)


def test_a_commit_checks_the_chain_again(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("1000", "-200")), NOW)
    conn.execute("UPDATE transactions SET amount_nano = amount_nano - 1")
    with pytest.raises(ChainMismatchError):
        staging.commit(conn, owner=OWNER, now=NOW)
    assert rows(conn, "SELECT count(*) FROM committed_transactions") == [(0,)]


def test_rows_another_source_books_on_the_account_stay_out_of_its_balance(
    conn: sqlite3.Connection,
) -> None:
    # D8: savings interest is booked on the Revolut account, whose statement does not show it.
    euro = {"account": "Revolut EUR", "currency": "EUR"}
    current = statement(
        "revolut",
        [txn("-5", source_file="eur.tsv", **euro)],
        [CashBalance("Revolut EUR", "EUR", Decimal(20), Decimal(15))],
    )
    paid = {"source_file": "savings.tsv", "kind": Kind.INTEREST, "category": categories.INTEREST}
    interest = txn("0.08", **paid, **euro)
    staging.stage(conn, batch(current, statement("revolut_savings", [interest])), NOW)
    assert rows(conn, "SELECT sum(amount_nano) FROM transactions") == [(-4_920_000_000,)]
    assert staging.commit(conn, owner=OWNER, now=NOW)


def test_the_card_is_an_account_whose_invoices_chain(
    conn: sqlite3.Connection, folder: Path
) -> None:
    stage_september(conn, folder)
    card = rows(
        conn,
        "SELECT b.date, b.amount_nano FROM balances b JOIN accounts a ON a.id = b.account_id "
        "WHERE a.name = 'Swisscard' ORDER BY 1",
    )
    assert card == [("2026-08-04", -1_142_600_000_000), ("2026-09-04", -1_288_180_000_000)]
    legs = rows(
        conn,
        "SELECT a.name, t.date, t.amount_nano FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id "
        "WHERE t.kind = 'internal' AND a.name IN ('Migros', 'Swisscard') ORDER BY t.date",
    )
    assert legs == [
        ("Swisscard", "2026-08-26", 1_142_600_000_000),  # August's payment, as the invoice lists it
        ("Migros", "2026-09-08", -1_288_180_000_000),  # September's, as the bank debits it
    ]


def test_accounts_are_chained_one_by_one(conn: sqlite3.Connection) -> None:
    euro = statement(
        "revolut",
        [txn("-5", account="Revolut EUR", currency="EUR", source_file="eur.tsv")],
        [CashBalance("Revolut EUR", "EUR", Decimal(20), Decimal(15))],
    )
    staging.stage(conn, batch(migros("1000", "-200"), euro), NOW)
    assert rows(conn, "SELECT count(*) FROM balances") == [(4,)]


# ------------------------------------------------------------------ typed balances


def test_an_account_without_statements_gets_typed_balances(conn: sqlite3.Connection) -> None:
    def typed(day: date, amount: str, currency: str = "EUR") -> None:
        staging.type_balance(
            conn, owner=OWNER, account="Kasse", day=day, amount=Decimal(amount), currency=currency
        )

    typed(date(2023, 1, 31), "5000.10")
    typed(date(2023, 2, 28), "1200")
    typed(date(2023, 1, 31), "5000.20")  # corrected
    stored = rows(
        conn,
        "SELECT a.name, a.kind, a.source, b.date, b.amount_nano, b.source FROM balances b "
        "JOIN accounts a ON a.id = b.account_id ORDER BY b.date",
    )
    assert stored == [
        ("Kasse", "manual", None, "2023-01-31", 5_000_200_000_000, "manual"),
        ("Kasse", "manual", None, "2023-02-28", 1_200_000_000_000, "manual"),
    ]
    with pytest.raises(store.AccountMismatchError, match="'Kasse' is in EUR, not CHF"):
        typed(date(2023, 3, 31), "1", "CHF")
    # Typed balances are no statement: nothing is chained through them.
    staging.stage(conn, batch(migros("0", "-1")), NOW)
    assert staging.commit(conn, owner=OWNER, now=NOW)


def test_an_account_is_fed_by_statements_or_typed_never_both(conn: sqlite3.Connection) -> None:
    staging.stage(conn, batch(migros("0", "-1")), NOW)
    with pytest.raises(store.AccountMismatchError, match="both statements and typed balances"):
        staging.type_balance(
            conn,
            owner=OWNER,
            account="Migros",
            day=date(2026, 9, 30),
            amount=Decimal(5),
            currency="CHF",
        )
    assert rows(conn, "SELECT count(*) FROM balances WHERE source = 'manual'") == [(0,)]


# ------------------------------------------------------------------ pension certificates

MARCH = date(2026, 3, 1)
BALANCES = (
    "SELECT a.name, b.date, b.amount_nano, b.source, f.filename FROM balances b "
    "JOIN accounts a ON a.id = b.account_id "
    "LEFT JOIN statement_files f ON f.id = b.statement_file_id ORDER BY a.name, b.date"
)


def test_a_certificate_gives_its_account_a_balance_and_no_rows(conn: sqlite3.Connection) -> None:
    axa = certificate(MARCH, "35802.00")
    servisa = certificate(date(2026, 1, 15), "3579.40", issuer="Servisa")
    staged = staging.stage(conn, certified(axa, servisa), NOW)
    assert (len(staged.files), staged.transactions, staged.uncategorized) == (2, 0, 0)
    assert rows(conn, "SELECT name, kind, currency, source FROM accounts ORDER BY name") == [
        ("Pillar 2 AXA", "manual", "CHF", "axa"),
        ("Pillar 2 Servisa", "manual", "CHF", "servisa"),
    ]
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2026-03-01", 35_802_000_000_000, "statement", axa.filename),
        ("Pillar 2 Servisa", "2026-01-15", 3_579_400_000_000, "statement", servisa.filename),
    ]
    files = "SELECT source, sha256, period_start, period_end, reconciled, holdings "
    assert rows(conn, files + "FROM statement_files ORDER BY source") == [
        ("axa", axa.sha256, "2026-03-01", "2026-03-01", "yes", "not_printed"),
        ("servisa", servisa.sha256, "2026-01-15", "2026-01-15", "nothing_to_check", "not_printed"),
    ]
    # each is a statement of the one day it is dated
    links = "SELECT f.source, a.name FROM statement_accounts s JOIN statement_files f "
    assert rows(
        conn,
        links + "ON f.id = s.statement_file_id JOIN accounts a ON a.id = s.account_id "
        "ORDER BY f.source",
    ) == [
        ("axa", "Pillar 2 AXA"),
        ("servisa", "Pillar 2 Servisa"),
    ]
    assert rows(conn, "SELECT count(*) FROM transactions") == [(0,)]


def test_a_certificate_read_again_changes_nothing(conn: sqlite3.Connection) -> None:
    staging.stage(conn, certified(certificate(MARCH, "35802.00")), NOW)
    before = dump(conn)
    staging.stage(conn, certified(certificate(MARCH, "35802.00")), LATER)
    assert dump(conn) == before


def test_a_newer_certificate_adds_a_balance_and_leaves_the_older(conn: sqlite3.Connection) -> None:
    old, new = certificate(MARCH, "35802.00"), certificate(date(2027, 3, 1), "41000.50")
    staging.stage(conn, certified(old), NOW)
    staging.stage(conn, certified(new), LATER)
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2026-03-01", 35_802_000_000_000, "statement", old.filename),
        ("Pillar 2 AXA", "2027-03-01", 41_000_500_000_000, "statement", new.filename),
    ]
    # Nothing is booked between the two and nothing has to be: they are not chained.
    owner = store.owner_id(conn, OWNER)
    assert owner is not None
    assert store.anchors(conn, owner) == []
    assert staging.would_refuse(conn, owner) == []
    assert len(staging.commit(conn, owner=OWNER, now=LATER)) == 2


def test_a_new_scan_of_a_certificate_replaces_what_the_first_stored(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, certified(certificate(MARCH, "35802.00")), NOW)
    again = certificate(MARCH, "35802.00", filename="rescan.pdf", content="other bytes")
    staging.stage(conn, certified(again), LATER)
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2026-03-01", 35_802_000_000_000, "statement", "rescan.pdf")
    ]
    assert rows(conn, "SELECT filename FROM statement_files") == [("rescan.pdf",)]


def test_a_certificate_of_a_committed_day_is_not_replaced_until_taken_back(
    conn: sqlite3.Connection,
) -> None:
    first = certificate(MARCH, "35802.00")
    staging.stage(conn, certified(first), NOW)
    (committed,) = staging.commit(conn, owner=OWNER, now=NOW)
    before = dump(conn)
    same = staging.stage(conn, certified(first), LATER)
    assert (same.files, same.nothing_new) == ((), (first.filename,))
    assert dump(conn) == before

    rescan = certificate(MARCH, "35802.00", filename="rescan.pdf", content="other bytes")
    with pytest.raises(staging.CommittedError, match="is committed: take it back before rescan"):
        staging.stage(conn, certified(rescan), LATER)
    assert dump(conn) == before

    staging.uncommit(conn, owner=OWNER, file_id=committed.id)
    staging.stage(conn, certified(rescan), LATER)
    assert rows(conn, "SELECT filename, committed_at FROM statement_files") == [
        ("rescan.pdf", None)
    ]
    assert len(staging.commit(conn, owner=OWNER, now=LATER)) == 1
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2026-03-01", 35_802_000_000_000, "statement", "rescan.pdf")
    ]


def test_a_certificate_of_a_month_with_committed_statements_is_staged(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, batch(migros("1000", "-200", month=MARCH), month=MARCH), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    staged = staging.stage(conn, certified(certificate(MARCH, "35802.00")), LATER)
    assert len(staged.files) == 1
    assert len(staging.commit(conn, owner=OWNER, now=LATER)) == 1
    assert rows(conn, "SELECT count(*) FROM transactions") == [(1,)]
    assert rows(conn, "SELECT count(*) FROM balances") == [(3,)]


def test_statements_and_certificates_are_staged_together_or_not_at_all(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, certified(certificate(MARCH, "35802.00")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    before = dump(conn)
    september = batch(migros("800", "-1"))
    rescan = certificate(MARCH, "35802.00", filename="rescan.pdf", content="other bytes")
    both = replace(september, certificates=(rescan,))
    with pytest.raises(staging.CommittedError):
        staging.stage(conn, both, LATER)
    assert dump(conn) == before
    later = replace(september, certificates=(certificate(date(2026, 9, 1), "36000"),))
    staged = staging.stage(conn, later, LATER)
    assert (len(staged.files), staged.transactions) == (2, 1)
    assert rows(conn, "SELECT count(*) FROM balances") == [(4,)]
    assert rows(conn, "SELECT count(*) FROM statement_files") == [(3,)]


JANUARY, YEAR_BEFORE = date(2026, 1, 1), date(2025, 1, 1)


def test_a_yearly_certificate_also_gives_the_balance_its_year_began_with(
    conn: sqlite3.Connection,
) -> None:
    yearly = certificate(JANUARY, "84710.65", opened=(YEAR_BEFORE, "58240.30"))
    staging.stage(conn, certified(yearly), NOW)
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2025-01-01", 58_240_300_000_000, "statement", yearly.filename),
        ("Pillar 2 AXA", "2026-01-01", 84_710_650_000_000, "statement", yearly.filename),
    ]
    # like the balance a bank statement opens with, it is no statement of that earlier day
    assert rows(conn, "SELECT period_start, period_end FROM statement_files") == [
        ("2026-01-01", "2026-01-01")
    ]
    before = dump(conn)
    staging.stage(conn, certified(yearly), LATER)
    assert dump(conn) == before


def test_a_new_scan_replaces_the_balance_the_year_began_with_too(conn: sqlite3.Connection) -> None:
    staging.stage(
        conn, certified(certificate(JANUARY, "84710.65", opened=(YEAR_BEFORE, "58240.30"))), NOW
    )
    again = certificate(JANUARY, "84710.65", opened=(YEAR_BEFORE, "58240.20"), filename="again.pdf")
    staging.stage(conn, certified(again), LATER)
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2025-01-01", 58_240_200_000_000, "statement", "again.pdf"),
        ("Pillar 2 AXA", "2026-01-01", 84_710_650_000_000, "statement", "again.pdf"),
    ]
    assert rows(conn, "SELECT filename FROM statement_files") == [("again.pdf",)]


def test_a_staged_certificate_never_takes_a_day_from_a_committed_one(
    conn: sqlite3.Connection,
) -> None:
    yearly = certificate(JANUARY, "84710.65", opened=(YEAR_BEFORE, "58240.30"))
    staging.stage(conn, certified(yearly), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    before = rows(conn, BALANCES)
    own = certificate(YEAR_BEFORE, "58240.30")
    staging.stage(conn, certified(own), LATER)
    assert rows(conn, BALANCES) == before
    own_id = rows(conn, "SELECT id FROM statement_files WHERE filename = ?", own.filename)[0][0]
    staging.discard(conn, owner=OWNER, file_id=own_id)
    assert rows(conn, BALANCES) == before


def test_a_balance_passes_to_the_certificate_that_still_states_its_day(
    conn: sqlite3.Connection,
) -> None:
    yearly = certificate(JANUARY, "84710.65", opened=(YEAR_BEFORE, "58240.30"))
    own = certificate(YEAR_BEFORE, "58240.30")
    for scan in (yearly, own):
        staging.stage(conn, certified(scan), NOW)
        staging.commit(conn, owner=OWNER, now=NOW)
    yearly_id = rows(conn, "SELECT id FROM statement_files WHERE filename = ?", yearly.filename)
    staging.uncommit(conn, owner=OWNER, file_id=yearly_id[0][0])
    staging.discard(conn, owner=OWNER, file_id=yearly_id[0][0])
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2025-01-01", 58_240_300_000_000, "statement", own.filename)
    ]


@pytest.mark.parametrize("together", [True, False])
@pytest.mark.parametrize("yearly_first", [True, False])
def test_a_day_belongs_to_its_own_certificate_whichever_comes_first(
    conn: sqlite3.Connection, together: bool, yearly_first: bool
) -> None:
    own = certificate(YEAR_BEFORE, "58240.30")
    yearly = certificate(JANUARY, "84710.65", opened=(YEAR_BEFORE, "58240.30"))
    scans = (yearly, own) if yearly_first else (own, yearly)
    for group in [scans] if together else [scans[:1], scans[1:]]:
        staging.stage(conn, certified(*group), NOW)
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2025-01-01", 58_240_300_000_000, "statement", own.filename),
        ("Pillar 2 AXA", "2026-01-01", 84_710_650_000_000, "statement", yearly.filename),
    ]


@pytest.mark.parametrize("yearly_first", [True, False])
def test_two_certificates_that_disagree_on_a_day_are_refused(
    conn: sqlite3.Connection, yearly_first: bool
) -> None:
    own = certificate(YEAR_BEFORE, "58240.30")
    yearly = certificate(JANUARY, "84710.65", opened=(YEAR_BEFORE, "58240.20"))
    first, second = (yearly, own) if yearly_first else (own, yearly)
    staging.stage(conn, certified(first), NOW)
    before = dump(conn)
    with pytest.raises(
        CertificatesDisagreeError,
        match=r"Pillar 2 AXA \(CHF\): two certificates disagree on 2025-01-01: 58240\.[23]0 and",
    ):
        staging.stage(conn, certified(second), LATER)
    assert dump(conn) == before


def test_two_certificates_of_one_account_for_one_day_are_refused(conn: sqlite3.Connection) -> None:
    one = certificate(MARCH, "35802.00", filename="a.pdf")
    other = certificate(MARCH, "35802.00", filename="b.pdf")
    with pytest.raises(
        staging.DuplicateStatementError,
        match=r"a\.pdf and b\.pdf are both certificates of Pillar 2 AXA for 2026-03-01",
    ):
        staging.stage(conn, certified(one, other), NOW)
    assert rows(conn, "SELECT count(*) FROM balances") == [(0,)]
    # the same day at two pension funds is two accounts
    servisa = certificate(MARCH, "3579.40", issuer="Servisa")
    staging.stage(conn, certified(one, one, servisa), NOW)
    assert rows(conn, "SELECT count(*) FROM balances") == [(2,)]


def test_a_pension_account_fed_by_certificates_takes_typed_balances_between_them(
    conn: sqlite3.Connection,
) -> None:
    """What the fund shows online between two certificates (decided 2026-11-21)."""

    def typed(account: str, day: date, amount: str = "5", currency: str = "CHF") -> None:
        staging.type_balance(
            conn, owner=OWNER, account=account, day=day, amount=Decimal(amount), currency=currency
        )

    march = certificate(MARCH, "35802.00")
    staging.stage(conn, certified(march), NOW)
    typed("Pillar 2 AXA", date(2026, 6, 30), "36500.25")
    typed("Pillar 2 AXA", date(2026, 6, 30), "36500.50")  # corrected
    assert rows(conn, BALANCES) == [
        ("Pillar 2 AXA", "2026-03-01", 35_802_000_000_000, "statement", march.filename),
        ("Pillar 2 AXA", "2026-06-30", 36_500_500_000_000, "manual", None),
    ]
    # Not on the day of a certificate, and not in another currency.
    with pytest.raises(
        store.AccountMismatchError,
        match=r"Pillar 2 AXA has a certificate for 2026-03-01, which says 35,802\.00 CHF",
    ):
        typed("Pillar 2 AXA", MARCH)
    with pytest.raises(store.AccountMismatchError, match="'Pillar 2 AXA' is in CHF, not EUR"):
        typed("Pillar 2 AXA", date(2026, 7, 31), currency="EUR")
    # A pension fund never seen in a certificate is a typed account as any other, and stays one.
    typed("Pillar 2 Servisa", MARCH)
    with pytest.raises(store.AccountMismatchError, match="both statements and typed balances"):
        staging.stage(conn, certified(certificate(MARCH, "1", issuer="Servisa")), NOW)
    assert rows(conn, "SELECT count(*) FROM balances") == [(3,)]


def _type_pension(conn: sqlite3.Connection, day: date, amount: str) -> None:
    staging.type_balance(
        conn, owner=OWNER, account="Pillar 2 AXA", day=day, amount=Decimal(amount), currency="CHF"
    )


def test_a_certificate_of_a_day_typed_is_refused_until_the_figure_is_removed(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, certified(certificate(YEAR_BEFORE, "58000.00")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    _type_pension(conn, JANUARY, "84000")
    _type_pension(conn, MARCH, "86000")
    before = dump(conn)
    # The yearly certificate of 2026-01-01 states that day and the one its year began with.
    yearly = certificate(JANUARY, "84710.65", opened=(YEAR_BEFORE, "58000.00"))
    with pytest.raises(staging.CommittedError, match="for which a figure was typed: remove it"):
        staging.stage(conn, certified(yearly), LATER)
    assert dump(conn) == before  # nothing typed is replaced, so nothing is lost

    staging.remove_typed(conn, owner=OWNER, account="Pillar 2 AXA", day=JANUARY)
    staging.stage(conn, certified(yearly), LATER)
    assert rows(conn, BALANCES) == [
        (
            "Pillar 2 AXA",
            "2025-01-01",
            58_000_000_000_000,
            "statement",
            f"scan AXA {YEAR_BEFORE}.pdf",
        ),
        ("Pillar 2 AXA", "2026-01-01", 84_710_650_000_000, "statement", yearly.filename),
        ("Pillar 2 AXA", "2026-03-01", 86_000_000_000_000, "manual", None),
    ]
    # Discarding the certificate leaves what was typed as it was.
    file_id = rows(conn, "SELECT id FROM statement_files WHERE filename = ?", yearly.filename)
    staging.discard(conn, owner=OWNER, file_id=file_id[0][0])
    assert ("Pillar 2 AXA", "2026-03-01", 86_000_000_000_000, "manual", None) in rows(
        conn, BALANCES
    )


def test_a_pension_fund_is_typed_from_its_first_certificate_s_day_on(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, certified(certificate(JANUARY, "84000.00")), NOW)
    with pytest.raises(store.AccountMismatchError, match="first certificate's day, 2026-01-01"):
        _type_pension(conn, YEAR_BEFORE, "58000")
    with pytest.raises(store.AccountMismatchError, match="has a certificate for 2026-01-01"):
        _type_pension(conn, JANUARY, "84000")
    _type_pension(conn, MARCH, "86000")


def test_a_fund_typed_before_its_first_certificate_takes_it_once_what_was_typed_is_removed(
    conn: sqlite3.Connection,
) -> None:
    _type_pension(conn, MARCH, "86000")  # a typed account, since no certificate is known
    with pytest.raises(store.AccountMismatchError, match="scrooge balance --remove"):
        staging.stage(conn, certified(certificate(JANUARY, "84000.00")), NOW)
    staging.remove_typed(conn, owner=OWNER, account="Pillar 2 AXA", day=MARCH)
    assert rows(conn, "SELECT count(*) FROM accounts") == [(0,)]  # nothing was left of it
    staging.stage(conn, certified(certificate(JANUARY, "84000.00")), NOW)
    _type_pension(conn, MARCH, "86000")
    assert rows(conn, "SELECT kind, source FROM accounts") == [("manual", "axa")]


def test_removing_what_was_never_typed_is_an_error(conn: sqlite3.Connection) -> None:
    with pytest.raises(staging.NothingStagedError, match="nothing was typed for Kasse"):
        staging.remove_typed(conn, owner=OWNER, account="Kasse", day=MARCH)
    _type_pension(conn, MARCH, "1")
    with pytest.raises(staging.NothingStagedError, match="nothing ABCD was typed"):
        staging.remove_typed(conn, owner=OWNER, account="Pillar 2 AXA", day=MARCH, symbol="ABCD")
    holding = TypedHolding("ABCD", Decimal(2), "CHF")
    staging.type_holding(conn, owner=OWNER, account="Pillar 2 AXA", day=JANUARY, holding=holding)
    staging.remove_typed(conn, owner=OWNER, account="Pillar 2 AXA", day=MARCH)
    assert rows(conn, "SELECT count(*) FROM accounts") == [(1,)]  # it still holds ABCD
    staging.remove_typed(conn, owner=OWNER, account="Pillar 2 AXA", day=JANUARY, symbol="ABCD")
    assert rows(conn, "SELECT count(*) FROM accounts") == [(0,)]


@settings(deadline=None)
@given(
    st.lists(
        st.tuples(
            st.dates(date(2024, 1, 1), date(2027, 12, 31)),
            st.decimals(0, 500_000, places=2),
            st.sampled_from(["AXA", "Servisa"]),
        ),
        min_size=1,
        max_size=6,
    ),
    st.randoms(),
)
def test_however_certificates_arrive_each_day_keeps_the_last_figure_read(
    read: list[tuple[date, Decimal, str]], shuffled: Any
) -> None:
    conn = new_database()
    expected: dict[tuple[str, str], int] = {}
    for n, (day, balance, issuer) in enumerate(read):
        scan = certificate(day, str(balance), issuer=issuer, content=str(n))
        staging.stage(conn, certified(scan), NOW)
        expected[f"Pillar 2 {issuer}", day.isoformat()] = int(balance * 1_000_000_000)
    stored = {(name, day): nano for name, day, nano, _, _ in rows(conn, BALANCES)}
    assert stored == expected
    assert rows(conn, "SELECT count(*) FROM statement_files") == [(len(expected),)]
    # importing everything once more, in any order, changes nothing
    before = dump(conn)
    last = {(issuer, day): n for n, (day, _, issuer) in enumerate(read)}
    kept = [
        certificate(day, str(balance), issuer=issuer, content=str(n))
        for n, (day, balance, issuer) in enumerate(read)
        if last[issuer, day] == n
    ]
    shuffled.shuffle(kept)
    staging.stage(conn, certified(*kept), LATER)
    assert dump(conn) == before
    owner = store.owner_id(conn, OWNER)
    assert owner is not None
    assert staging.would_refuse(conn, owner) == []
    conn.close()


# ------------------------------------------------------------------ several months at once

JULY = date(2026, 7, 1)
PENSION = Path(__file__).parent / "fixtures" / "finpension" / "transactions.tsv"


def pension_batch(folder: Path) -> Batch:
    """The pillar 3a fixture (July to September 2026)."""
    (folder / "pillar 3a.tsv").write_bytes(PENSION.read_bytes())
    statements, skipped = pipeline.load_statements(folder)
    extractions = [(s.source, s.extraction) for s in statements]
    month = pipeline.process(extractions, (), {}, skipped)
    return Batch(OWNER, statements, month, PEOPLE)


def test_a_statement_of_several_months_is_one_file(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    staged = staging.stage(conn, pension_batch(tmp_path), NOW)
    assert (len(staged.files), staged.transactions, staged.uncategorized) == (1, 9, 0)
    assert rows(conn, "SELECT period_start, period_end FROM statement_files") == [
        ("2026-07-06", "2026-09-16")
    ]
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-07-05", 0),
        ("2026-09-16", 13_671_078_000),
    ]
    funds = rows(
        conn,
        "SELECT i.symbol, i.type, a.kind, sum(CAST(tr.quantity AS TEXT) <> '') "
        "FROM trades tr JOIN instruments i ON i.id = tr.instrument_id "
        "JOIN transactions t ON t.id = tr.transaction_id JOIN accounts a ON a.id = t.account_id "
        "GROUP BY 1 ORDER BY 1",
    )
    assert funds == [
        ("CH0000000011", "fund", "broker_cash", 2),
        ("CH0000000029", "fund", "broker_cash", 2),
    ]


def test_a_statement_of_several_months_is_committed_whole_and_taken_back_whole(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    staging.stage(conn, pension_batch(tmp_path), NOW)
    before = dump(conn)
    (done,) = staging.commit(conn, owner=OWNER, now=NOW)
    visible = rows(conn, "SELECT DISTINCT substr(booking_date, 1, 7) FROM committed_transactions")
    assert visible == [("2026-07",), ("2026-08",), ("2026-09",)]

    staging.stage(conn, pension_batch(tmp_path), LATER)  # read again: found, nothing touched
    committed = dump(conn)
    assert staging.uncommit(conn, owner=OWNER, file_id=done.id).id == done.id
    assert rows(conn, "SELECT count(*) FROM committed_transactions") == [(0,)]
    assert dump(conn) == before
    assert committed != before
    staging.stage(conn, pension_batch(tmp_path), LATER)
    staging.commit(conn, owner=OWNER, now=NOW)
    assert dump(conn) == committed


def test_statements_of_one_account_for_different_periods_go_in_together(
    conn: sqlite3.Connection,
) -> None:
    july = migros("100", "-10", month=JULY)
    august = migros("90", "-20", month=AUGUST)
    july = replace(july, filename="july.csv")  # same account, same source, another period
    both = Batch(
        OWNER,
        (august, july),
        pipeline.Month(JULY, (), (), (), date(2026, 8, 31)),
        PEOPLE,
    )
    rows_of = [replace(t, source_file="july.csv") for t in july.extraction.transactions]
    both = replace(
        both,
        month=replace(both.month, transactions=(*august.extraction.transactions, *rows_of)),
    )
    staged = staging.stage(conn, both, NOW)
    assert (staged.transactions, staged.gaps) == (2, ())
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-06-30", 100_000_000_000),
        ("2026-07-31", 90_000_000_000),
        ("2026-08-31", 70_000_000_000),
    ]
    assert rows(conn, "SELECT filename, period_start FROM statement_files ORDER BY 2") == [
        ("july.csv", "2026-07-01"),
        ("migros.csv", "2026-08-01"),
    ]


def test_a_longer_export_replaces_a_shorter_one(conn: sqlite3.Connection) -> None:
    july = migros("100", "-10", "-5", month=JULY)
    staging.stage(conn, batch(july, month=JULY), NOW)
    longer_rows = [
        txn("-10", date=date(2026, 7, 10), source_ref="1"),
        txn("-5", date=date(2026, 7, 10), source_ref="2"),
        txn("-20", date=date(2026, 8, 10), source_ref="3"),
    ]
    balance = CashBalance("Migros", "CHF", Decimal(100), Decimal(65))
    august_end = date(2026, 8, 31)
    longer = statement("migros", longer_rows, [balance], month=JULY, end=august_end, content="2")
    staging.stage(conn, batch(longer, month=JULY, end=august_end), LATER)
    totals = rows(conn, "SELECT count(*), sum(amount_nano) FROM transactions")
    assert totals == [(3, -35_000_000_000)]
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-06-30", 100_000_000_000),
        ("2026-07-31", 85_000_000_000),
        ("2026-08-31", 65_000_000_000),
    ]
    assert rows(conn, "SELECT count(*) FROM statement_files") == [(2,)]


# ------------------------------------------------------------------ the interest on bills


def test_the_fixture_bill_is_split_into_cost_and_interest(
    conn: sqlite3.Connection, folder: Path
) -> None:
    stage_september(conn, folder)
    parts = rows(
        conn,
        "SELECT t.description, t.amount_nano, t.kind, c.key, t.split_of IS NOT NULL "
        "FROM transactions t JOIN categories c ON c.id = t.category_id "
        "WHERE t.description LIKE 'Maturity%' ORDER BY t.amount_nano DESC",
    )
    assert parts == [
        ("Maturity 10.0 912797YY2 @ 1000", 9_920_000_000_000, "income", categories.INVESTMENTS, 0),
        (
            "Maturity 10.0 912797YY2 @ 1000 (interest)",
            80_000_000_000,
            "interest",
            categories.INTEREST,
            1,
        ),
    ]


def test_a_bill_whose_purchase_is_not_stored_blocks_the_commit(
    conn: sqlite3.Connection, folder: Path
) -> None:
    staged = staging.stage(conn, fixture_batch(folder), NOW)
    assert staged.gaps == (
        (
            "Tastytrade: 912797YY2 matured or was sold on 2026-09-16, but its purchases are not "
            "all stored (import the earlier statements): the interest cannot be split from the cost"
        ),
    )
    whole = rows(conn, "SELECT amount_nano FROM transactions WHERE description LIKE 'Maturity%'")
    assert whole == [(10_000_000_000_000,)]
    with pytest.raises(MissingLotsError, match="912797YY2 matured or was sold on 2026-09-16"):
        staging.commit(conn, owner=OWNER, now=NOW)

    # The purchase arrives later: the month already staged is corrected.
    bought = bill("-9920", "10000", date(2026, 8, 20), price=Decimal("99.2"))
    assert staging.stage(conn, tastytrade(bought, month=AUGUST), NOW).gaps == ()
    split = rows(
        conn,
        "SELECT amount_nano FROM transactions WHERE description LIKE 'Maturity%' ORDER BY 1",
    )
    assert split == [(80_000_000_000,), (9_920_000_000_000,)]
    assert staging.commit(conn, owner=OWNER, now=NOW)


def test_lots_are_closed_first_in_first_out(conn: sqlite3.Connection) -> None:
    august = tastytrade(
        bill("-4950", "5000", date(2026, 8, 3)),
        bill("-4960", "5000", date(2026, 8, 17), source_ref="2"),
        month=AUGUST,
    )
    staging.stage(conn, august, NOW)
    september = tastytrade(
        bill("2982", "-3000", date(2026, 9, 2)),  # from the first lot: cost 2970
        bill("7000", "-7000", date(2026, 9, 16), kind=Kind.INCOME, source_ref="m"),
    )
    assert staging.stage(conn, september, NOW).gaps == ()
    parts = rows(
        conn,
        "SELECT t.date, t.kind, c.key, t.amount_nano FROM transactions t "
        "JOIN categories c ON c.id = t.category_id WHERE t.booking_date >= ? ORDER BY 1, 4 DESC",
        FIRST,
    )
    assert parts == [
        ("2026-09-02", "security_trade", categories.INVESTMENTS, 2_970_000_000_000),
        ("2026-09-02", "interest", categories.INTEREST, 12_000_000_000),
        ("2026-09-16", "income", categories.INVESTMENTS, 6_940_000_000_000),  # 1980 + 4960
        ("2026-09-16", "interest", categories.INTEREST, 60_000_000_000),
    ]
    # the statement's figures are untouched in total, and the split is stable
    total = rows(conn, "SELECT sum(amount_nano) FROM transactions WHERE booking_date >= ?", FIRST)
    assert total == [(9_982_000_000_000,)]
    before = dump(conn)
    staging.stage(conn, september, LATER)
    assert dump(conn) == before


def test_a_bill_sold_at_its_cost_has_no_interest_row(conn: sqlite3.Connection) -> None:
    staging.stage(conn, tastytrade(bill("-4950", "5000", date(2026, 8, 3)), month=AUGUST), NOW)
    staging.stage(conn, tastytrade(bill("4950", "-5000", date(2026, 9, 2))), NOW)
    assert rows(conn, "SELECT count(*) FROM transactions WHERE split_of IS NOT NULL") == [(0,)]


def test_a_manual_category_on_the_interest_survives(conn: sqlite3.Connection) -> None:
    staging.stage(conn, tastytrade(bill("-4950", "5000", date(2026, 8, 3)), month=AUGUST), NOW)
    sale = tastytrade(bill("4980", "-5000", date(2026, 9, 2)))
    staging.stage(conn, sale, NOW)
    (dividends,) = rows(conn, "SELECT id FROM categories WHERE key = 'dividends'")[0]
    conn.execute(
        "INSERT INTO overrides (transaction_id, category_id, created_at) "
        "SELECT id, ?, 'x' FROM transactions WHERE split_of IS NOT NULL",
        (dividends,),
    )
    staging.stage(conn, sale, LATER)
    kept = rows(
        conn,
        "SELECT c.key, t.category_source, t.amount_nano FROM transactions t "
        "JOIN categories c ON c.id = t.category_id WHERE t.split_of IS NOT NULL",
    )
    assert kept == [(categories.DIVIDENDS, "manual", 30_000_000_000)]


def test_a_bill_sold_at_ibkr_is_split_the_same_way(conn: sqlite3.Connection) -> None:
    ibkr = {"account": "IBKR USD", "source_file": "ibkr.csv"}
    bought = bill("-4950", "5000", date(2026, 8, 3), **ibkr)
    staging.stage(conn, batch(statement("ibkr", [bought], month=AUGUST), month=AUGUST), NOW)
    # IBKR's maturity comes already split by the extractor, and is not a trade.
    matured = {**ibkr, "currency": "USD", "date": date(2026, 9, 16)}
    september = [
        bill("2982", "-3000", date(2026, 9, 2), **ibkr),
        txn(
            "1980",
            kind=Kind.INCOME,
            category=categories.INVESTMENTS,
            description="principal",
            **matured,
        ),
        txn(
            "20",
            kind=Kind.INTEREST,
            category=categories.INTEREST,
            description="interest",
            **matured,
        ),
    ]
    staged = staging.stage(conn, batch(statement("ibkr", september)), NOW)
    assert staged.gaps == ()
    parts = rows(
        conn,
        "SELECT t.description, c.key, t.amount_nano FROM transactions t "
        "JOIN categories c ON c.id = t.category_id WHERE t.booking_date >= ? "
        "ORDER BY t.date, 3 DESC",
        FIRST,
    )
    assert parts == [
        ("-3000 912797YY2", categories.INVESTMENTS, 2_970_000_000_000),
        ("-3000 912797YY2 (interest)", categories.INTEREST, 12_000_000_000),
        ("principal", categories.INVESTMENTS, 1_980_000_000_000),
        ("interest", categories.INTEREST, 20_000_000_000),
    ]


# ------------------------------------------------------------------ invariants

AMOUNTS = st.lists(
    st.decimals(min_value=-100_000, max_value=100_000, places=2).map(str), min_size=1, max_size=12
)


@settings(deadline=None)
@given(AMOUNTS)
def test_what_is_stored_adds_up_to_what_was_imported(amounts: list[str]) -> None:
    conn = new_database()
    month = batch(migros("500", *amounts))
    staging.stage(conn, month, NOW)
    total = sum((row.amount for row in month.month.transactions), Decimal(0))
    (stored,) = rows(conn, "SELECT sum(amount_nano) FROM transactions")[0]
    assert from_nano(stored) == total
    (closing,) = rows(conn, "SELECT amount_nano FROM balances WHERE date = '2026-09-30'")[0]
    assert from_nano(closing) == Decimal(500) + total
    conn.close()


@settings(deadline=None)
@given(AMOUNTS)
def test_taking_a_statement_back_and_importing_it_again_yields_the_same_database(
    amounts: list[str],
) -> None:
    conn = new_database()
    staging.stage(conn, batch(migros("500", *amounts)), NOW)
    (done,) = staging.commit(conn, owner=OWNER, now=NOW)
    before = dump(conn)
    staging.uncommit(conn, owner=OWNER, file_id=done.id)
    staging.stage(conn, batch(migros("500", *amounts)), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    assert dump(conn) == before
    conn.close()


def test_a_commit_with_a_copy_keeps_the_copy_only_when_something_changed(tmp_path: Path) -> None:
    database = tmp_path / "scrooge.db"
    conn = db.connect(database)
    db.migrate(conn, NOW)
    staging.stage(conn, month_of(SEPTEMBER, "100", "-20"), NOW)
    copies = tmp_path / "backups"

    def commit() -> Path | None:
        return staging.commit_with_copy(conn, database, owner=OWNER, now=LATER)[1]

    conn.execute("UPDATE transactions SET category_id = NULL, category_source = NULL")
    with pytest.raises(staging.UncategorizedRowsError):
        commit()
    assert list(copies.iterdir()) == []

    staging.stage(conn, month_of(SEPTEMBER, "100", "-20"), NOW)
    copy = commit()
    assert copy == copies / "scrooge-20261221T093000.db"
    before = db.connect(copy)
    assert rows(before, "SELECT committed_at FROM statement_files") == [(None,)]
    before.close()
    assert rows(conn, "SELECT committed_at FROM statement_files") == [
        ("2026-12-21T09:30:00+00:00",)
    ]

    assert copy is not None
    copy.unlink()
    assert commit() is None
    assert list(copies.iterdir()) == []
    conn.close()


def test_two_commits_in_one_second_do_not_share_a_copy(tmp_path: Path) -> None:
    database = tmp_path / "scrooge.db"
    conn = db.connect(database)
    db.migrate(conn, NOW)
    staging.stage(conn, month_of(SEPTEMBER, "100", "-20"), NOW)
    staging.stage(conn, batch(migros("0", "-5"), owner=PARTNER), NOW)
    conn.execute(
        "UPDATE transactions SET category_id = NULL, category_source = NULL "
        "WHERE amount_nano = -5000000000"
    )
    done, kept = staging.commit_with_copy(conn, database, owner=OWNER, now=LATER)
    assert kept is not None
    assert len(done) == 1
    # The same second: once refused, once with nothing left to commit.
    with pytest.raises(staging.UncategorizedRowsError):
        staging.commit_with_copy(conn, database, owner=PARTNER, now=LATER)
    assert staging.commit_with_copy(conn, database, owner=OWNER, now=LATER) == ([], None)
    assert list((tmp_path / "backups").iterdir()) == [kept]
    before = db.connect(kept)
    assert rows(before, "SELECT DISTINCT committed_at FROM statement_files") == [(None,)]
    before.close()

    second = staging.copy_before(conn, database, LATER)
    third = staging.copy_before(conn, database, LATER)
    assert [second.name, third.name] == [
        "scrooge-20261221T093000-2.db",
        "scrooge-20261221T093000-3.db",
    ]
    conn.close()


def copy_named(folder: Path, name: str) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(b"x")
    return path


def test_copies_are_ordered_by_their_name_and_only_those_of_this_kind(tmp_path: Path) -> None:
    database = tmp_path / "scrooge.db"
    folder = tmp_path / "backups"
    assert staging.copies(database) == []  # no folder yet
    names = [
        "scrooge-20261101T000000-10.db",
        "scrooge-20261101T000000.db",
        "scrooge-20261101T000000-2.db",
        "scrooge-20261001T235959.db",
    ]
    mine = [copy_named(folder, name) for name in names]
    for other in (
        "scrooge-backup-20261101T000000Z.db",  # of `scrooge backup`
        "other-20261101T000000.db",  # of another database
        "scrooge-20261101T000000.db.part",
        "scrooge-20261101T000000-x.db",
        "scrooge-20261301T000000.db",  # no such month
        "notes.txt",
    ):
        copy_named(folder, other)
    (folder / "scrooge-20260101T000000.db").mkdir()  # a folder is no copy
    os.utime(mine[3], (4_000_000_000, 4_000_000_000))  # mtime is no matter
    assert staging.copies(database) == [mine[3], mine[1], mine[2], mine[0]]


def test_pruning_keeps_the_newest_copies_and_nothing_else_goes(tmp_path: Path) -> None:
    database = tmp_path / "scrooge.db"
    folder = tmp_path / "backups"
    old = [copy_named(folder, f"scrooge-202610{day:02d}T120000.db") for day in range(1, 16)]
    same_second = [copy_named(folder, f"scrooge-20261020T120000{n}.db") for n in ("", "-2", "-3")]
    others = [
        copy_named(folder, "scrooge-backup-20260101T000000Z.db"),
        copy_named(folder, "mine.txt"),
        copy_named(tmp_path, "scrooge-20260101T000000.db"),  # not in backups/
    ]
    newest = same_second[-1]
    removed = staging.prune_copies(database, keep=newest)
    kept = [*old[-7:], *same_second]
    assert staging.COPIES_KEPT == 10
    assert removed == old[:8]
    assert staging.copies(database) == kept
    assert all(path.exists() for path in others)
    assert staging.prune_copies(database, keep=newest) == []  # nothing more to do


def test_pruning_never_removes_the_copy_just_made(tmp_path: Path) -> None:
    database = tmp_path / "scrooge.db"
    folder = tmp_path / "backups"
    paths = [copy_named(folder, f"scrooge-202610{day:02d}T120000.db") for day in range(1, 14)]
    # Its name is older than ten others (a clock set back): it is kept all the same.
    removed = staging.prune_copies(database, keep=paths[0])
    assert removed == paths[1:3]
    assert staging.copies(database) == [paths[0], *paths[3:]]


def test_a_copy_that_cannot_be_removed_is_left_and_the_rest_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "scrooge.db"
    folder = tmp_path / "backups"
    paths = [copy_named(folder, f"scrooge-202610{day:02d}T120000.db") for day in range(1, 15)]
    unlink = Path.unlink

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path == paths[1]:
            raise PermissionError(path)
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    removed = staging.prune_copies(database, keep=paths[-1])
    assert removed == [paths[0], paths[2], paths[3]]
    assert staging.copies(database) == [paths[1], *paths[4:]]


def test_a_commit_prunes_the_older_copies_only_when_it_changed_something(tmp_path: Path) -> None:
    database = tmp_path / "scrooge.db"
    conn = db.connect(database)
    db.migrate(conn, NOW)
    folder = tmp_path / "backups"
    old = [copy_named(folder, f"scrooge-202610{day:02d}T120000.db") for day in range(1, 13)]
    other = copy_named(folder, "scrooge-backup-20261001T000000Z.db")

    assert staging.commit_with_copy(conn, database, owner=OWNER, now=LATER) == ([], None)
    assert staging.copies(database) == old  # nothing committed: nothing pruned

    staging.stage(conn, month_of(SEPTEMBER, "100", "-20"), NOW)
    conn.execute("UPDATE transactions SET category_id = NULL, category_source = NULL")
    with pytest.raises(staging.UncategorizedRowsError):
        staging.commit_with_copy(conn, database, owner=OWNER, now=LATER)
    assert staging.copies(database) == old  # refused: nothing pruned

    staging.stage(conn, month_of(SEPTEMBER, "100", "-20"), NOW)
    _, copy = staging.commit_with_copy(conn, database, owner=OWNER, now=LATER)
    assert copy is not None
    assert staging.copies(database) == [*old[3:], copy]
    assert other.exists()
    conn.close()


def waiting_month(conn: sqlite3.Connection) -> dict[str, str]:
    """September staged with rows that need a category; returns description -> id."""
    plain = {"category": "", "date": date(2026, 9, 10)}
    found = [
        txn("-20", source_ref="1", description="KIOSK", **plain),
        txn("-30", source_ref="2", description="KIOSK", **plain),
        txn("5", source_ref="3", description="KIOSK", kind=Kind.INCOME, **plain),
        txn("-200", source_ref="4", description="TWINT", counterparty="Anna Meier", **plain),
        txn("-500", source_ref="5", description="TO SAVINGS", **plain),
        txn("-7", source_ref="6", description=" ", **plain),
        txn("-9", source_ref="7", description="DONE", date=date(2026, 9, 10)),
    ]
    balance = CashBalance("Migros", "CHF", Decimal(100), Decimal(-661))
    staging.stage(conn, batch(statement("migros", found, [balance])), NOW)
    stored = rows(conn, "SELECT description, source_ref, id FROM transactions")
    return {f"{description.strip()}{ref}": txn_id for description, ref, txn_id in stored}


def choose(
    conn: sqlite3.Connection,
    ids: list[str],
    category: str,
    remember: staging.Remember | None = None,
    owner: str = OWNER,
) -> int:
    return staging.categorize(
        conn, owner=owner, ids=ids, category=category, now=LATER, remember=remember
    )


def category_of(conn: sqlite3.Connection, txn_id: str) -> tuple[Any, ...]:
    (found,) = rows(
        conn,
        "SELECT c.key, c.side, t.category_source, t.kind FROM transactions t "
        "LEFT JOIN categories c ON c.id = t.category_id WHERE t.id = ?",
        txn_id,
    )
    return found


def test_a_choice_for_these_rows_alone_is_an_override_that_survives_an_import(
    conn: sqlite3.Connection,
) -> None:
    ids = waiting_month(conn)
    assert choose(conn, [ids["KIOSK1"], ids["KIOSK3"]], categories.GIFTS) == 2
    assert category_of(conn, ids["KIOSK1"]) == (categories.GIFTS, "expenses", "manual", "expense")
    assert category_of(conn, ids["KIOSK3"]) == (categories.GIFTS, "expenses", "manual", "income")
    assert category_of(conn, ids["KIOSK2"]) == (None, None, None, "expense")
    # The kind was not chosen: it is not pinned, and a later import may give another.
    assert rows(conn, "SELECT count(*), min(created_at), max(kind) FROM overrides") == [
        (2, "2026-12-21T09:30:00+00:00", None)
    ]

    assert waiting_month(conn) == ids  # imported again: the same rows, the choice put back
    assert category_of(conn, ids["KIOSK1"]) == (categories.GIFTS, "expenses", "manual", "expense")
    assert category_of(conn, ids["KIOSK2"]) == (None, None, None, "expense")


def test_a_choice_to_remember_becomes_a_rule_per_counterparty_and_direction(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    ids = waiting_month(conn)
    shared, own = tmp_path / "rules.local.yaml", tmp_path / "rules.lukas.yaml"
    everyone = [pattern for patterns in PEOPLE.values() for pattern in patterns]
    remember = staging.Remember(shared, own, everyone)
    chosen = [ids["KIOSK1"], ids["KIOSK2"], ids["KIOSK3"], ids["TWINT4"]]
    assert choose(conn, chosen, categories.GIFTS, remember) == 4
    assert category_of(conn, ids["KIOSK2"]) == (categories.GIFTS, "expenses", "rule", "expense")
    assert rows(conn, "SELECT count(*) FROM overrides") == [(0,)]
    assert shared.read_text(encoding="utf-8") == (
        "rules:\n"
        '  - {match: "(?m)^KIOSK$", category: "Gifts", direction: out}\n'
        '  - {match: "(?m)^KIOSK$", category: "Gifts", direction: in}\n'
    )
    assert own.read_text(encoding="utf-8") == (
        'rules:\n  - {match: "(?m)^Anna\\\\ Meier$", category: "Gifts", direction: out}\n'
    )


def test_a_transfer_category_makes_the_row_a_transfer(conn: sqlite3.Connection) -> None:
    ids = waiting_month(conn)
    choose(conn, [ids["TO SAVINGS5"]], categories.OWN_TRANSFER)
    assert category_of(conn, ids["TO SAVINGS5"]) == (
        categories.OWN_TRANSFER,
        "transfer",
        "manual",
        "transfer",
    )
    assert rows(conn, "SELECT kind FROM overrides") == [("transfer",)]


def named(conn: sqlite3.Connection, txn_id: str) -> Any:
    return rows(conn, "SELECT counterparty_owner_id FROM transactions WHERE id = ?", txn_id)[0][0]


def test_a_row_made_a_transfer_is_no_longer_money_between_the_two(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    ids = waiting_month(conn)
    twint = ids["TWINT4"]
    assert named(conn, twint) is not None
    choose(conn, [ids["KIOSK1"]], categories.GIFTS)
    before = dump(conn)

    # As a rule it would be lost on the next import: transfer rules skip rows naming the other.
    everyone = [pattern for patterns in PEOPLE.values() for pattern in patterns]
    shared, own = tmp_path / "rules.local.yaml", tmp_path / "rules.lukas.yaml"
    remember = staging.Remember(shared, own, everyone, PEOPLE[PARTNER])
    with pytest.raises(staging.StagingError, match=r"a transfer \(Anna Meier\)"):
        choose(conn, [twint], categories.OWN_TRANSFER, remember)
    assert dump(conn) == before
    assert not list(tmp_path.iterdir())
    # Not a transfer: a rule of his own.
    assert choose(conn, [twint], categories.GIFTS, remember) == 1
    assert named(conn, twint) is not None
    assert [path.name for path in tmp_path.iterdir()] == ["rules.lukas.yaml"]

    ids = waiting_month(conn)  # imported again without that rule: the row waits again
    choose(conn, [twint], categories.OWN_TRANSFER)
    assert category_of(conn, twint) == (categories.OWN_TRANSFER, "transfer", "manual", "transfer")
    assert named(conn, twint) is None
    assert waiting_month(conn) == ids  # and the override says the same after an import
    assert category_of(conn, twint) == (categories.OWN_TRANSFER, "transfer", "manual", "transfer")
    assert named(conn, twint) is None


def test_rules_files_are_left_as_they_were_when_a_choice_fails(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = waiting_month(conn)
    before = dump(conn)
    shared, own = tmp_path / "rules.local.yaml", tmp_path / "rules.lukas.yaml"
    everyone = [pattern for patterns in PEOPLE.values() for pattern in patterns]
    remember = staging.Remember(shared, own, everyone)
    chosen = [ids["KIOSK1"], ids["KIOSK3"], ids["TWINT4"]]
    append = classification.append_rule
    saved: list[Path] = []

    def full_disk(path: Path, *rule: str, first: bool) -> None:
        if len(saved) == 2:  # the third rule cannot be saved
            raise OSError("no space left")
        saved.append(path)
        append(path, *rule, first=first)

    monkeypatch.setattr(classification, "append_rule", full_disk)
    with pytest.raises(OSError, match="no space left"):
        choose(conn, chosen, categories.GIFTS, remember)
    assert len(saved) == 2
    assert not list(tmp_path.iterdir())  # files that were not there are gone again

    saved.clear()
    shared.write_text("rules: []\n", encoding="utf-8")
    own.write_text("rules: []\n", encoding="utf-8")
    with pytest.raises(OSError, match="no space left"):
        choose(conn, chosen, categories.GIFTS, remember)
    assert shared.read_text(encoding="utf-8") == own.read_text(encoding="utf-8") == "rules: []\n"
    assert dump(conn) == before


def test_a_choice_that_cannot_be_made_changes_nothing(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    ids = waiting_month(conn)
    before = dump(conn)
    remember = staging.Remember(tmp_path / "rules.yaml", tmp_path / "own.yaml", ())
    one = [ids["KIOSK1"]]
    refused: list[tuple[list[str], str, staging.Remember | None, str]] = [
        ([*one, ids["DONE7"]], categories.GIFTS, None, "no longer waiting"),
        ([*one, "no-such-row"], categories.GIFTS, None, "no longer waiting"),
        ([], categories.GIFTS, None, "no longer waiting"),
        (one, "", None, "no category was chosen"),
        ([*one, ids["6"]], categories.GIFTS, remember, "any text"),
    ]
    for chosen, category, how, message in refused:
        with pytest.raises(staging.StagingError, match=message):
            choose(conn, chosen, category, how)
    with pytest.raises(store.UnknownCategoryError, match="'Regalo'"):
        choose(conn, one, "Regalo")
    assert dump(conn) == before
    assert not list(tmp_path.iterdir())

    # The same id twice is one row; a row without text can still be set for itself alone.
    assert choose(conn, [ids["6"], ids["6"]], categories.GIFTS) == 1

    # A text whose pattern exceeds the settings page's limit cannot become a rule.
    conn.execute(
        "UPDATE transactions SET description = ? WHERE id = ?",
        ("A" * classification.LONGEST, ids["KIOSK1"]),
    )
    with pytest.raises(staging.StagingError, match="too long to become a rule"):
        choose(conn, [ids["KIOSK1"]], categories.GIFTS, remember)
    assert not list(tmp_path.iterdir())


def choose_all(
    conn: sqlite3.Connection,
    choices: list[staging.Choice],
    remember: staging.Remember | None = None,
) -> int:
    return staging.categorize_all(conn, owner=OWNER, choices=choices, now=LATER, remember=remember)


def test_choices_made_together_are_given_all_or_none(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    ids = waiting_month(conn)
    before = dump(conn)
    shared, own = tmp_path / "rules.local.yaml", tmp_path / "rules.lukas.yaml"
    everyone = [pattern for patterns in PEOPLE.values() for pattern in patterns]
    remember = staging.Remember(shared, own, everyone)
    kiosk = staging.Choice((ids["KIOSK1"], ids["KIOSK2"]), categories.GIFTS, rule=True)
    unknown = staging.Choice((ids["TO SAVINGS5"],), "Regalo")
    with pytest.raises(store.UnknownCategoryError, match="'Regalo'"):
        choose_all(conn, [kiosk, unknown], remember)
    assert dump(conn) == before
    assert not list(tmp_path.iterdir())  # the rule of the first choice went with it

    savings = staging.Choice((ids["TO SAVINGS5"],), categories.OWN_TRANSFER)
    changed = staging.Choice((ids["DONE7"],), categories.GIFTS, change=True)
    assert choose_all(conn, [kiosk, savings, changed], remember) == 4
    assert category_of(conn, ids["KIOSK2"]) == (categories.GIFTS, "expenses", "rule", "expense")
    assert category_of(conn, ids["TO SAVINGS5"]) == (
        categories.OWN_TRANSFER,
        "transfer",
        "manual",
        "transfer",
    )
    assert category_of(conn, ids["DONE7"]) == (categories.GIFTS, "expenses", "manual", "expense")
    assert shared.read_text(encoding="utf-8") == (
        'rules:\n  - {match: "(?m)^KIOSK$", category: "Gifts", direction: out}\n'
    )
    assert not own.exists()
    # Without a place for rules, a choice to remember is kept for its rows alone.
    choice = staging.Choice((ids["KIOSK3"],), categories.GIFTS, rule=True)
    assert choose_all(conn, [choice]) == 1
    assert category_of(conn, ids["KIOSK3"]) == (categories.GIFTS, "expenses", "manual", "income")
    assert choose_all(conn, []) == 0


def test_categorize_many_updates_multiple_owners_atomically_and_rolls_back_on_error(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    lukas_rows = [
        txn("-45", source_ref="1", description="HOTEL", category=categories.GROCERIES),
        txn(
            "15", source_ref="2", description="REFUND", kind=Kind.INCOME, category=categories.SALARY
        ),
    ]
    anna_rows = [
        txn(
            "-100",
            source_ref="1",
            description="TRAIN",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
    ]
    staging.stage(
        conn,
        batch(
            statement(
                "migros", lukas_rows, [CashBalance("Migros", "CHF", Decimal(100), Decimal(70))]
            )
        ),
        NOW,
    )
    staging.stage(
        conn,
        batch(
            statement(
                "migros", anna_rows, [CashBalance("Migros", "CHF", Decimal(200), Decimal(100))]
            ),
            owner=PARTNER,
        ),
        NOW,
    )
    staging.commit(conn, owner=OWNER, now=NOW)
    staging.commit(conn, owner=PARTNER, now=NOW)

    by_desc = {desc: tid for tid, desc in rows(conn, "SELECT id, description FROM transactions")}
    assert staging.categorize_many(conn, [], now=LATER) == 0

    shared = tmp_path / "rules.local.yaml"
    lukas_own = tmp_path / "rules.lukas.yaml"
    anna_own = tmp_path / "rules.anna.yaml"
    everyone = [pattern for patterns in PEOPLE.values() for pattern in patterns]
    lukas_remember = staging.Remember(shared, lukas_own, everyone)
    anna_remember = staging.Remember(shared, anna_own, everyone)

    # Failure in second owner's batch rolls back first owner's DB update and rule file.
    before = dump(conn)
    with pytest.raises(staging.StagingError, match="cannot be given another category"):
        staging.categorize_many(
            conn,
            [
                (
                    OWNER,
                    [staging.Choice((by_desc["HOTEL"],), categories.GIFTS, rule=True, change=True)],
                    lukas_remember,
                ),
                (
                    PARTNER,
                    [staging.Choice(("missing-id",), categories.GIFTS, rule=True, change=True)],
                    anna_remember,
                ),
            ],
            now=LATER,
        )
    assert dump(conn) == before
    assert not list(tmp_path.iterdir())

    # Atomic cross-owner update resolves mixed signs and transfer -> expense per row.
    changed = staging.categorize_many(
        conn,
        [
            (
                OWNER,
                [
                    staging.Choice(
                        (by_desc["HOTEL"], by_desc["REFUND"]), categories.GIFTS, change=True
                    )
                ],
                None,
            ),
            (
                PARTNER,
                [staging.Choice((by_desc["TRAIN"],), categories.GIFTS, change=True)],
                None,
            ),
        ],
        now=LATER,
    )
    assert changed == 3
    assert category_of(conn, by_desc["HOTEL"]) == (
        categories.GIFTS,
        "expenses",
        "manual",
        "expense",
    )
    assert category_of(conn, by_desc["REFUND"]) == (
        categories.GIFTS,
        "expenses",
        "manual",
        "income",
    )
    assert category_of(conn, by_desc["TRAIN"]) == (
        categories.GIFTS,
        "expenses",
        "manual",
        "expense",
    )
    assert len(rows(conn, "SELECT transaction_id FROM overrides")) == 3


def test_rows_of_a_committed_statement_or_of_nobody_are_not_waiting_for_a_category(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, month_of(SEPTEMBER, "100", "-20"), NOW)
    (txn_id,) = rows(conn, "SELECT id FROM transactions")[0]
    staging.commit(conn, owner=OWNER, now=NOW)
    with pytest.raises(staging.StagingError, match=f"{staging._NOT_WAITING}"):
        choose(conn, [txn_id], categories.GIFTS)
    with pytest.raises(staging.StagingError, match="load the page again"):
        choose(conn, [txn_id], categories.GIFTS, owner="Nobody")


def change(
    conn: sqlite3.Connection,
    ids: list[str],
    category: str,
    remember: staging.Remember | None = None,
) -> int:
    return staging.categorize(
        conn,
        owner=OWNER,
        ids=ids,
        category=category,
        now=LATER,
        remember=remember,
        change=True,
    )


def test_a_row_that_has_a_category_can_be_given_another_which_an_import_keeps(
    conn: sqlite3.Connection,
) -> None:
    ids = waiting_month(conn)
    assert category_of(conn, ids["DONE7"]) == (categories.GROCERIES, "expenses", "rule", "expense")
    assert change(conn, [ids["DONE7"]], categories.GIFTS) == 1
    assert category_of(conn, ids["DONE7"]) == (categories.GIFTS, "expenses", "manual", "expense")
    assert waiting_month(conn) == ids  # imported again, with the category the statement gave
    assert category_of(conn, ids["DONE7"]) == (categories.GIFTS, "expenses", "manual", "expense")


def test_a_changed_category_to_remember_goes_before_the_rule_that_was_wrong(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    ids = waiting_month(conn)
    shared, own = tmp_path / "rules.local.yaml", tmp_path / "rules.lukas.yaml"
    shared.write_text("rules:\n  - {match: 'DONE', category: Groceries}\n", encoding="utf-8")
    remember = staging.Remember(shared, own, [])
    assert change(conn, [ids["DONE7"]], categories.GIFTS, remember) == 1
    assert shared.read_text(encoding="utf-8") == (
        "rules:\n"
        '  - {match: "(?m)^DONE$", category: "Gifts", direction: out}\n'
        "  - {match: 'DONE', category: Groceries}\n"
    )
    # These rows keep it whatever the rules say on the next import.
    assert rows(conn, "SELECT transaction_id, kind FROM overrides") == [(ids["DONE7"], None)]
    assert category_of(conn, ids["DONE7"]) == (categories.GIFTS, "expenses", "manual", "expense")


def test_a_transfer_given_an_expense_category_is_an_expense_again(
    conn: sqlite3.Connection,
) -> None:
    ids = waiting_month(conn)
    choose(conn, [ids["TO SAVINGS5"], ids["KIOSK3"]], categories.OWN_TRANSFER)
    assert category_of(conn, ids["KIOSK3"])[3] == "transfer"
    assert change(conn, [ids["TO SAVINGS5"], ids["KIOSK3"]], categories.GIFTS) == 2
    assert category_of(conn, ids["TO SAVINGS5"]) == (
        categories.GIFTS,
        "expenses",
        "manual",
        "expense",
    )
    assert category_of(conn, ids["KIOSK3"]) == (categories.GIFTS, "expenses", "manual", "income")
    assert rows(conn, "SELECT kind FROM overrides ORDER BY kind") == [("expense",), ("income",)]


def test_a_transfer_changed_twice_stays_the_kind_the_first_change_gave_after_an_import(
    conn: sqlite3.Connection,
) -> None:
    def month() -> Batch:
        kept = {"kind": Kind.TRANSFER, "category": categories.OWN_TRANSFER}
        found = [txn("-50", source_ref="1", description="SAVINGS", **kept)]
        balance = CashBalance("Migros", "CHF", Decimal(100), Decimal(50))
        return batch(statement("migros", found, [balance]))

    staging.stage(conn, month(), NOW)
    ((txn_id,),) = rows(conn, "SELECT id FROM transactions")
    assert category_of(conn, txn_id) == (categories.OWN_TRANSFER, "transfer", "rule", "transfer")
    change(conn, [txn_id], categories.GIFTS)
    change(conn, [txn_id], categories.GROCERIES)
    staging.stage(conn, month(), NOW)  # the rule makes it a transfer again
    assert category_of(conn, txn_id) == (categories.GROCERIES, "expenses", "manual", "expense")


def test_an_expense_changed_to_one_transfer_and_then_another_stays_a_transfer_after_an_import(
    conn: sqlite3.Connection,
) -> None:
    ids = waiting_month(conn)
    change(conn, [ids["DONE7"]], categories.OWN_TRANSFER)
    change(conn, [ids["DONE7"]], categories.WITHDRAWALS)
    waiting_month(conn)  # imported again, with the kind the statement gave
    assert category_of(conn, ids["DONE7"]) == (
        categories.WITHDRAWALS,
        "transfer",
        "manual",
        "transfer",
    )


def test_only_rows_that_have_a_category_and_are_money_in_or_out_can_be_changed(
    conn: sqlite3.Connection,
) -> None:
    ids = waiting_month(conn)
    with pytest.raises(staging.StagingError, match="cannot be given another category"):
        change(conn, [ids["KIOSK1"]], categories.GIFTS)  # it has none yet
    bought = trade("-1012.50", "WIDG", "10", date=date(2026, 9, 15))
    staging.stage(conn, batch(statement("ibkr", [bought])), NOW)
    (trade_id,) = rows(conn, "SELECT id FROM transactions WHERE kind = 'security_trade'")
    with pytest.raises(staging.StagingError, match="cannot be given another category"):
        change(conn, [trade_id[0]], categories.GIFTS)


def test_a_committed_row_can_be_given_another_category(conn: sqlite3.Connection) -> None:
    staging.stage(conn, month_of(SEPTEMBER, "100", "-20"), NOW)
    (txn_id,) = rows(conn, "SELECT id FROM transactions")[0]
    staging.commit(conn, owner=OWNER, now=NOW)
    assert change(conn, [txn_id], categories.GIFTS) == 1
    seen = rows(conn, "SELECT category FROM committed_transactions")
    assert seen == [(categories.GIFTS,)]  # the dashboards follow at once


def added(conn: sqlite3.Connection) -> list[tuple[Any, ...]]:
    return rows(
        conn,
        "SELECT c.key, c.side, p.key FROM categories c "
        "LEFT JOIN categories p ON p.id = c.parent_id "
        "WHERE c.key IN ('prestiti', 'pets', 'wise_top_up')",
    )


def test_a_category_can_be_added_under_a_group_of_its_own_an_old_one_income_or_transfer(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    waiting_month(conn)
    file = tmp_path / "categories.yaml"
    staging.add_category(conn, file, name="  Prestiti ", side="expenses", group="")
    staging.add_category(conn, file, name="Pets", side="expenses", group=categories.GROUP_HOME)
    staging.add_category(conn, file, name="Prestiti", side="income", group="")
    staging.add_category(conn, file, name="Wise top-up", side="transfer", group="")
    assert sorted(added(conn), key=str) == sorted(
        [
            ("prestiti", "expenses", None),  # the group
            ("prestiti", "expenses", "prestiti"),  # and its one leaf
            ("pets", "expenses", categories.GROUP_HOME),
            ("prestiti", "income", None),
            ("wise_top_up", "transfer", None),
        ],
        key=str,
    )
    loaded = categories.load(file)
    assert categories.Extra("Prestiti", "expenses", "Prestiti") in loaded
    assert categories.Extra("Pets", "expenses", "Home") in loaded
    assert categories.Extra("Prestiti", "income") in loaded
    assert categories.Extra("Wise top-up", "transfer") in loaded


@pytest.mark.parametrize(
    ("wanted", "message"),
    [
        ((" ", "expenses", ""), "a category needs a name"),
        (
            ("Groceries", "expenses", categories.GROUP_HOME),
            "there is already a category 'Groceries'",
        ),
        (("Spesa", "expenses", ""), "there is already a category 'Spesa'"),  # its Italian name
        ((categories.SALARY, "income", ""), "there is already a category 'salary'"),
        ((categories.STOCK_VESTING, "income", ""), "there is already a category 'stock_vesting'"),
        (("RSU", "income", ""), "there is already a category 'RSU'"),
        (
            ("RSU / Stock vesting", "income", ""),
            "there is already a category 'RSU / Stock vesting'",
        ),
        (("Stock vesting", "income", ""), "there is already a category 'Stock vesting'"),
        (("Dividends", "expenses", ""), "there is already a category 'Dividends'"),
        (("Own transfer", "expenses", ""), "there is already a category 'Own transfer'"),
        (("Own transfer", "transfer", ""), "there is already a category 'Own transfer'"),
        (("Groceries", "transfer", ""), "there is already a category 'Groceries'"),
        (("?!", "expenses", ""), "a category needs a name, with a letter or a digit"),
        (("Pets", "expenses", "Zoo"), "no group of categories named 'Zoo'"),
        (("Pets", "other", ""), "a category is added to expenses, income or transfers"),
    ],
)
def test_a_category_that_cannot_be_added_changes_nothing(
    conn: sqlite3.Connection, tmp_path: Path, wanted: tuple[str, str, str], message: str
) -> None:
    name, side, group = wanted
    waiting_month(conn)
    file = tmp_path / "categories.yaml"
    before = dump(conn)
    with pytest.raises(staging.StagingError, match=message):
        staging.add_category(conn, file, name=name, side=side, group=group)
    assert dump(conn) == before
    assert not file.exists()


def test_a_category_the_database_refuses_is_not_left_in_the_file(
    conn: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting_month(conn)
    file = tmp_path / "categories.yaml"
    file.write_text("# ours\ncategories:\n  entrate: [Prestiti]\n", encoding="utf-8")

    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(store, "seed_categories", broken)
    with pytest.raises(sqlite3.OperationalError):
        staging.add_category(conn, file, name="Pets", side="expenses", group=categories.GROUP_HOME)
    assert file.read_text(encoding="utf-8") == "# ours\ncategories:\n  entrate: [Prestiti]\n"


def test_add_category_with_allow_new_group_creates_named_group_and_validates(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    waiting_month(conn)
    file = tmp_path / "categories.yaml"

    # Brand-new group normalizes whitespace; existing Italian label resolves to written label.
    staging.add_category(
        conn, file, name="Dog food", side="expenses", group="  Pets  care ", allow_new_group=True
    )
    staging.add_category(
        conn, file, name="Garden", side="expenses", group="Casa", allow_new_group=True
    )
    staging.add_category(
        conn, file, name="Hobbies", side="expenses", group="Hobbies", allow_new_group=True
    )
    loaded = categories.load(file)
    assert categories.Extra("Dog food", "expenses", "Pets care") in loaded
    assert categories.Extra("Garden", "expenses", "Home") in loaded
    assert categories.Extra("Hobbies", "expenses", "Hobbies") in loaded

    # Rejects punctuation-only/blank group names and leaf-only category collisions.
    for group, problem in [
        ("   ", "a group needs a name"),
        ("?!", "a group needs a name"),
        ("Groceries", "a category of its own"),
    ]:
        with pytest.raises(staging.StagingError, match=problem):
            staging.add_category(
                conn, file, name="Vet", side="expenses", group=group, allow_new_group=True
            )


# ------------------------------------------------- statements that reach into committed days


def year_so_far(*extra: Any, first: str = "-10") -> Batch:
    """An export of July to September: July as `migros` above stores it, then two months."""
    found = [
        txn(first, date=date(2026, 7, 10), source_ref="1"),
        txn("-5", date=date(2026, 7, 10), source_ref="2"),
        txn("-20", date=date(2026, 8, 10), source_ref="3"),
        txn("-30", date=date(2026, 9, 10), source_ref="4"),
        *extra,
    ]
    closing = Decimal(100) + sum((row.amount for row in found), Decimal(0))
    balance = CashBalance("Migros", "CHF", Decimal(100), closing)
    last = date(2026, 9, 30)
    export = statement("migros", found, [balance], month=JULY, end=last, content="year")
    return batch(export, month=JULY, end=last)


def committed_july(conn: sqlite3.Connection) -> dict[str, list[tuple[Any, ...]]]:
    staging.stage(conn, batch(migros("100", "-10", "-5", month=JULY), month=JULY), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    return dump(conn)


def of_july(conn: sqlite3.Connection) -> list[tuple[Any, ...]]:
    return rows(conn, "SELECT * FROM transactions WHERE booking_date < '2026-08' ORDER BY id")


def test_a_statement_that_reaches_into_committed_days_stages_only_the_rest(
    conn: sqlite3.Connection,
) -> None:
    before = committed_july(conn)
    staged = staging.stage(conn, year_so_far(), LATER)
    assert (staged.transactions, staged.already, staged.differences) == (2, 2, ())
    assert len(staged.files) == 1
    assert staged.gaps == ()  # July's closing balance leads to the new one
    assert of_july(conn) == before["transactions"]
    assert rows(conn, "SELECT committed_at IS NOT NULL FROM statement_files ORDER BY id") == [
        (1,),
        (0,),
    ]
    assert rows(conn, "SELECT period_start, period_end FROM statement_files ORDER BY 1") == [
        ("2026-07-01", "2026-07-31"),
        ("2026-08-01", "2026-09-30"),  # the days the export adds
    ]
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-06-30", 100_000_000_000),
        ("2026-07-31", 85_000_000_000),
        ("2026-09-30", 35_000_000_000),
    ]
    assert staging.stage(conn, year_so_far(), LATER) == staged  # and again: the same
    assert len(staging.commit(conn, owner=OWNER, now=LATER)) == 1
    coverage = rows(conn, "SELECT count(*) FROM committed_transactions")
    assert coverage == [(4,)]


def test_rows_that_disagree_with_committed_days_stop_an_import_whose_balances_show_it(
    conn: sqlite3.Connection,
) -> None:
    before = committed_july(conn)
    with pytest.raises(ChainMismatchError, match="off by 1"):
        staging.stage(conn, year_so_far(first="-11"), LATER)
    assert dump(conn) == before


def broker(*found: Any, month: date = JULY, end: date | None = None) -> Batch:
    """A statement without balances, as a broker's list of transactions is."""
    listed = [replace(row, source_file="ytd.csv") for row in found]
    export = statement("tastytrade", listed, month=month, end=end, content=str(found))
    return batch(export, month=month, end=end)


def test_rows_that_disagree_with_committed_days_are_said_and_change_nothing(
    conn: sqlite3.Connection,
) -> None:
    early = txn("-7", date=date(2026, 7, 3), source_ref="0", description="FEE")
    last = txn("-5", date=date(2026, 7, 31), source_ref="1", description="FEE")
    staging.stage(conn, broker(early, last), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    before = of_july(conn)

    august = txn("-9", date=date(2026, 8, 4), source_ref="2")
    # The export begins on 31 July: what was booked before that day is not its business.
    same = staging.stage(conn, broker(last, august, end=date(2026, 8, 31)), LATER)
    assert (same.transactions, same.already, same.differences) == (1, 1, ())

    other = replace(last, amount=Decimal(-6))
    staged = staging.stage(conn, broker(other, august, end=date(2026, 8, 31)), LATER)
    assert staged.differences == (
        "Migros 2026-07-31: FEE (-6 CHF) is in ytd.csv and is not among the committed rows",
        "Migros 2026-07-31: FEE is committed and is not in ytd.csv",
    )
    assert (staged.transactions, staged.already) == (1, 0)
    assert of_july(conn) == before


def test_a_statement_of_committed_days_alone_stores_nothing(conn: sqlite3.Connection) -> None:
    before = committed_july(conn)
    again = statement("migros", [txn("-10", date=date(2026, 7, 10))], month=JULY, content="x")
    staged = staging.stage(conn, batch(again, month=JULY), LATER)
    assert dump(conn) == before
    assert (staged.files, staged.transactions, staged.nothing_new) == ((), 0, ("migros.csv",))
    (difference,) = staged.differences  # the second row of July is not in this file
    assert difference == "Migros 2026-07-10: KONSUM is committed and is not in migros.csv"


def moved_july(conn: sqlite3.Connection) -> None:
    """July committed with its rows booked three days after they happened, as an older
    import booked them."""
    rows_of = [
        txn("-10", date=date(2026, 7, 10), booking_date=date(2026, 7, 13), source_ref="1"),
        txn("-5", date=date(2026, 7, 10), booking_date=date(2026, 7, 13), source_ref="2"),
        txn("-5", date=date(2026, 7, 10), booking_date=date(2026, 7, 13), source_ref="3"),
    ]
    balance = CashBalance("Migros", "CHF", Decimal(100), Decimal(80))
    july = statement("migros", rows_of, [balance], month=JULY, content="old")
    staging.stage(conn, batch(july, month=JULY), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)


def re_export(*amounts: str, closing: str = "60") -> Batch:
    """July to August, the July rows booked on the day they happened; the days of July are
    committed, so it closes on what follows from July's closing balance, 80, and August."""
    found = [
        txn(a, date=date(2026, 7, 10), source_ref=str(n)) for n, a in enumerate(amounts, start=1)
    ]
    found.append(txn("-20", date=date(2026, 8, 10), source_ref="9"))
    balance = CashBalance("Migros", "CHF", Decimal(100), Decimal(closing))
    last = date(2026, 8, 31)
    return batch(
        statement("migros", found, [balance], month=JULY, end=last, content="new"),
        month=JULY,
        end=last,
    )


def test_a_row_an_older_import_booked_on_another_day_is_the_same_row(
    conn: sqlite3.Connection,
) -> None:
    moved_july(conn)
    before = of_july(conn)
    staged = staging.stage(conn, re_export("-10", "-5", "-5"), LATER)
    assert (staged.transactions, staged.already, staged.differences) == (1, 3, ())
    assert of_july(conn) == before


def test_rows_booked_on_another_day_are_matched_one_to_one(conn: sqlite3.Connection) -> None:
    moved_july(conn)
    # Two of the three identical rows are there, the third is missing; a new one is added.
    new = txn("-3", date=date(2026, 7, 11), source_ref="4", description="OTHER")
    found = [
        txn("-10", date=date(2026, 7, 10), source_ref="1"),
        txn("-5", date=date(2026, 7, 10), source_ref="2"),
        txn("-5", date=date(2026, 7, 10), source_ref="2b"),
        txn("-5", date=date(2026, 7, 10), source_ref="2c"),
        new,
    ]
    balance = CashBalance("Migros", "CHF", Decimal(100), Decimal(80))
    export = statement("migros", found, [balance], month=JULY, end=date(2026, 8, 31), content="n")
    staged = staging.stage(conn, batch(export, month=JULY, end=date(2026, 8, 31)), LATER)
    # three of the five match the three stored rows, one for one; the third "-5" and "OTHER"
    # have none left to match: they are said as differences (July is committed), not staged
    assert staged.already == 3
    assert staged.transactions == 0
    assert staged.differences == (
        "Migros 2026-07-10: KONSUM (-5 CHF) is in migros.csv and is not among the committed rows",
        "Migros 2026-07-11: OTHER (-3 CHF) is in migros.csv and is not among the committed rows",
    )

    fewer = re_export("-10", "-5", closing="60")  # and the other way: a stored row it does not have
    again = staging.stage(conn, fewer, LATER)
    assert again.already == 2
    assert again.differences == ("Migros 2026-07-13: KONSUM is committed and is not in migros.csv",)


@pytest.mark.parametrize(("booked", "same"), [(date(2026, 7, 3), True), (date(2026, 7, 2), False)])
def test_a_row_is_looked_for_a_week_before_the_first_day_of_the_statement(
    conn: sqlite3.Connection, booked: date, same: bool
) -> None:
    stored = txn("-10", date=date(2026, 7, 1), booking_date=booked, source_ref="1")
    balance = CashBalance("Migros", "CHF", Decimal(100), Decimal(90))
    staging.stage(
        conn, batch(statement("migros", [stored], [balance], month=JULY), month=JULY), NOW
    )
    staging.commit(conn, owner=OWNER, now=NOW)
    export = statement(
        "migros",
        [
            txn("-10", date=date(2026, 7, 1), booking_date=date(2026, 7, 10), source_ref="1"),
            txn("-1", date=date(2026, 8, 3)),
        ],
        [CashBalance("Migros", "CHF", Decimal(100), Decimal(89))],
        month=JULY,
        end=date(2026, 8, 31),
        content="n",
    )
    staged = staging.stage(conn, batch(export, month=JULY, end=date(2026, 8, 31)), LATER)
    assert (staged.already, len(staged.differences)) == ((1, 0) if same else (0, 1))


# ------------------------------------------------------ days that are not over yet

OCTOBER_FIRST = datetime(2026, 10, 8, 12, 0, tzinfo=UTC)  # 7 October is the last day over


def october(*, holdings: bool = False, content: str = "october") -> Batch:
    """An October statement whose rows are on the 3rd, 9th and 20th, opening on 100."""
    found = [
        txn("-10", date=date(2026, 10, 3), source_ref="1"),
        txn("-20", date=date(2026, 10, 9), source_ref="2"),
        txn("-5", date=date(2026, 10, 20), source_ref="3"),
    ]
    balance = CashBalance("Migros", "CHF", Decimal(100), Decimal(65))
    export = statement("migros", found, [balance], month=OCTOBER, content=content)
    extraction = replace(export.extraction, holdings=() if holdings else None)
    return batch(replace(export, extraction=extraction), month=OCTOBER)


def test_days_that_are_not_over_are_left_for_the_next_import(conn: sqlite3.Connection) -> None:
    staged = staging.stage(conn, october(), OCTOBER_FIRST)
    assert (staged.transactions, staged.later) == (1, 2)
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-09-30", 100_000_000_000),
        ("2026-10-07", 90_000_000_000),  # moved back by what was left out
    ]
    assert rows(conn, "SELECT period_start, period_end FROM statement_files") == [
        ("2026-10-01", "2026-10-07")
    ]
    staging.commit(conn, owner=OWNER, now=OCTOBER_FIRST)

    rest = staging.stage(conn, october(content="whole"), NOW)  # exported again, October over
    assert (rest.transactions, rest.already, rest.later, rest.differences) == (2, 1, 0, ())
    assert rows(conn, "SELECT period_start, period_end FROM statement_files ORDER BY 1") == [
        ("2026-10-01", "2026-10-07"),
        ("2026-10-08", "2026-10-31"),
    ]
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-09-30", 100_000_000_000),
        ("2026-10-07", 90_000_000_000),
        ("2026-10-31", 65_000_000_000),
    ]
    assert len(staging.commit(conn, owner=OWNER, now=NOW)) == 1


def test_the_same_file_committed_before_its_days_were_over_must_be_downloaded_again(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, october(), OCTOBER_FIRST)
    staging.commit(conn, owner=OWNER, now=OCTOBER_FIRST)
    before = dump(conn)
    with pytest.raises(staging.CommittedError, match="download it again"):
        staging.stage(conn, october(), NOW)  # the very same bytes, October now over
    assert dump(conn) == before


def test_a_statement_not_yet_over_replaces_the_staged_part_of_itself(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, october(), OCTOBER_FIRST)
    staged = staging.stage(conn, october(content="whole"), NOW)
    assert (staged.transactions, staged.later) == (3, 0)
    # the rows are the new file's; the shorter file keeps the balance it closed on, as a
    # shorter export does when a longer one replaces it (the opening one is the new file's
    # once the shorter is discarded, see below)
    assert rows(conn, "SELECT count(*) FROM transactions") == [(3,)]
    assert rows(conn, "SELECT period_end FROM statement_files ORDER BY id") == [
        ("2026-10-07",),
        ("2026-10-31",),
    ]


def test_discarding_the_shorter_file_leaves_the_longer_one_its_opening_balance(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, october(), OCTOBER_FIRST)
    staging.stage(conn, october(content="whole"), NOW)
    shorter = rows(conn, "SELECT id FROM statement_files WHERE period_end = '2026-10-07'")[0][0]
    staging.discard(conn, owner=OWNER, file_id=shorter)
    assert rows(
        conn,
        "SELECT b.date, b.amount_nano, f.period_end FROM balances b "
        "JOIN statement_files f ON f.id = b.statement_file_id ORDER BY 1",
    ) == [
        ("2026-09-30", 100_000_000_000, "2026-10-31"),
        ("2026-10-31", 65_000_000_000, "2026-10-31"),
    ]
    assert [f.filename for f in staging.commit(conn, owner=OWNER, now=NOW)] == ["migros.csv"]


def test_a_statement_that_begins_today_has_nothing_to_stage_yet(conn: sqlite3.Connection) -> None:
    coming = txn("-5", date=date(2026, 10, 20))
    export = statement("migros", [coming], month=OCTOBER)
    extraction = replace(export.extraction, start=date(2026, 10, 20))
    staged = staging.stage(conn, batch(replace(export, extraction=extraction)), OCTOBER_FIRST)
    assert (staged.files, staged.transactions, staged.later) == ((), 0, 1)
    assert staged.nothing_new == ("migros.csv",)
    assert rows(conn, "SELECT count(*) FROM statement_files") == [(0,)]


def test_a_statement_of_holdings_that_runs_into_today_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(staging.StagingError, match=r"not over yet.*export it up to 2026-10-07"):
        staging.stage(conn, october(holdings=True), OCTOBER_FIRST)
    assert rows(conn, "SELECT count(*) FROM statement_files") == [(0,)]
    assert staging.stage(conn, october(holdings=True), NOW).transactions == 3


# ------------------------------------------------ before what is committed, and after


def test_a_statement_older_than_what_is_committed_is_staged_whole_and_chained(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, batch(migros("90", "-10")), NOW)  # September: 90 -> 80
    staging.commit(conn, owner=OWNER, now=NOW)
    older = staging.stage(conn, batch(migros("100", "-10", month=JULY), month=JULY), LATER)
    assert (older.transactions, older.already, older.differences) == (1, 0, ())
    assert older.gaps == ()
    assert [(c.committed, c.staged) for c in months.coverage(conn, OWNER)] == [
        (date(2026, 9, 30), None)
    ]


def test_a_statement_that_starts_before_what_is_committed_and_reaches_into_it_stages_the_prefix(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, month_of(AUGUST, "90", "-10"), NOW)
    staging.stage(conn, batch(migros("80", "-10")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    before_aug = rows(
        conn, "SELECT * FROM transactions WHERE booking_date >= '2026-08' ORDER BY id"
    )

    july = txn("-10", date=date(2026, 7, 10), source_ref="j")
    august = txn("-10", date=date(2026, 8, 10), source_ref="1")
    reaching = statement(
        "migros",
        [july, august],
        [CashBalance("Migros", "CHF", Decimal(100), Decimal(80))],
        month=JULY,
        end=date(2026, 8, 31),
        content="jul-aug",
    )
    staged = staging.stage(conn, batch(reaching, month=JULY, end=date(2026, 8, 31)), LATER)
    assert (staged.transactions, staged.already, staged.differences, staged.gaps) == (1, 1, (), ())
    assert rows(conn, "SELECT period_start, period_end FROM statement_files ORDER BY 1") == [
        ("2026-07-01", "2026-07-31"),
        ("2026-08-01", "2026-08-31"),
        ("2026-09-01", "2026-09-30"),
    ]
    assert rows(conn, "SELECT * FROM transactions WHERE booking_date >= '2026-08' ORDER BY id") == (
        before_aug
    )
    # Re-staging is idempotent, and discarding leaves committed August untouched.
    assert staging.stage(conn, batch(reaching, month=JULY, end=date(2026, 8, 31)), LATER) == staged
    staging.discard(conn, owner=OWNER, file_id=staged.files[0])
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-07-31", 90_000_000_000),
        ("2026-08-31", 80_000_000_000),
        ("2026-09-30", 70_000_000_000),
    ]


def test_a_wider_schwab_export_wraps_committed_days_and_stages_before_and_after(
    conn: sqlite3.Connection,
) -> None:
    initial_row = txn(
        "50",
        account="Schwab",
        currency="USD",
        date=date(2026, 5, 15),
        description="Dividend ACME",
        kind=Kind.DIVIDEND,
        category="dividends",
        source_file="schwab_initial.csv",
        source_ref="1",
    )
    initial = statement(
        "schwab",
        [initial_row],
        filename="schwab_initial.csv",
        month=date(2026, 1, 1),
        end=date(2026, 10, 28),
        content="initial",
    )
    initial = replace(initial, extraction=replace(initial.extraction, start=date(2026, 1, 28)))
    staging.stage(conn, batch(initial, month=date(2026, 1, 1), end=date(2026, 10, 28)), NOW)
    (committed_file,) = staging.commit(conn, owner=OWNER, now=NOW)
    before_committed = rows(
        conn, "SELECT id, statement_file_id FROM transactions ORDER BY booking_date"
    )

    earlier_row = replace(
        initial_row,
        date=date(2022, 12, 29),
        booking_date=date(2022, 12, 29),
        amount=Decimal(25),
        source_file="EquityAwardsCenter_Transactions_20261202120000.csv",
        source_ref="10",
    )
    same_row = replace(
        initial_row,
        source_file="EquityAwardsCenter_Transactions_20261202120000.csv",
        source_ref="5",
    )
    newer_row = replace(
        initial_row,
        date=date(2026, 11, 20),
        booking_date=date(2026, 11, 20),
        amount=Decimal(60),
        source_file="EquityAwardsCenter_Transactions_20261202120000.csv",
        source_ref="2",
    )
    today_row = replace(
        initial_row,
        date=date(2026, 12, 2),
        booking_date=date(2026, 12, 2),
        amount=Decimal(10),
        source_file="EquityAwardsCenter_Transactions_20261202120000.csv",
        source_ref="1",
    )
    wider = statement(
        "schwab",
        [today_row, newer_row, same_row, earlier_row],
        filename="EquityAwardsCenter_Transactions_20261202120000.csv",
        month=date(2022, 12, 1),
        end=date(2026, 12, 2),
        content="wider",
    )
    wider = replace(wider, extraction=replace(wider.extraction, start=date(2022, 12, 29)))
    import_day = datetime(2026, 12, 2, 21, 55, tzinfo=UTC)
    staged = staging.stage(
        conn, batch(wider, month=date(2022, 12, 1), end=date(2026, 12, 2)), import_day
    )
    assert (staged.transactions, staged.already, staged.later, staged.differences) == (2, 1, 1, ())
    assert rows(
        conn,
        "SELECT period_start, period_end, committed_at IS NOT NULL "
        "FROM statement_files ORDER BY id",
    ) == [
        ("2026-01-28", "2026-10-28", 1),
        ("2022-12-29", "2026-12-01", 0),
    ]
    # Committed row kept its original statement_file_id untouched.
    assert (
        rows(
            conn,
            "SELECT id, statement_file_id FROM transactions WHERE booking_date = '2026-05-15'",
        )
        == before_committed
    )
    # Re-staging the same file is idempotent.
    assert (
        staging.stage(
            conn, batch(wider, month=date(2022, 12, 1), end=date(2026, 12, 2)), import_day
        )
        == staged
    )
    (wrapping_file,) = staging.commit(conn, owner=OWNER, now=import_day)
    assert rows(conn, "SELECT count(*) FROM committed_transactions") == [(3,)]

    # Inner committed file cannot be uncommitted while the wrapping file is committed.
    with pytest.raises(staging.CommittedError, match="between other committed"):
        staging.uncommit(conn, owner=OWNER, file_id=committed_file.id)
    # The outer wrapping file CAN be uncommitted, restoring the inner file alone.
    staging.uncommit(conn, owner=OWNER, file_id=wrapping_file.id)
    staging.commit(conn, owner=OWNER, now=import_day)

    # A subsequent export extending past 2026-12-01 stages only the new tail.
    dec_rows = [
        replace(r, source_file="schwab_dec.csv")
        for r in (today_row, newer_row, same_row, earlier_row)
    ]
    dec = statement(
        "schwab",
        dec_rows,
        filename="schwab_dec.csv",
        month=date(2022, 12, 1),
        end=date(2026, 12, 10),
        content="dec",
    )
    dec = replace(dec, extraction=replace(dec.extraction, start=date(2022, 12, 29)))
    next_staged = staging.stage(
        conn, batch(dec, month=date(2022, 12, 1), end=date(2026, 12, 10)), NOW
    )
    assert (next_staged.transactions, next_staged.already, next_staged.differences) == (1, 3, ())
    assert rows(
        conn, "SELECT period_start, period_end FROM statement_files WHERE committed_at IS NULL"
    ) == [("2026-12-02", "2026-12-10")]


def test_a_wrapping_balance_statement_stages_before_and_after_and_checks_committed_balances(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, month_of(AUGUST, "90", "-10"), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    before = dump(conn)

    # Wrong July balance: doesn't reach August's committed opening balance (90).
    bad_july = statement(
        "migros",
        [
            txn("-11", date=date(2026, 7, 10), source_ref="j"),
            txn("-10", date=date(2026, 8, 10), source_ref="1"),
        ],
        [CashBalance("Migros", "CHF", Decimal(100), Decimal(79))],
        month=JULY,
        end=date(2026, 8, 31),
        content="bad-july",
    )
    with pytest.raises(ChainMismatchError, match="off by -1"):
        staging.stage(conn, batch(bad_july, month=JULY, end=date(2026, 8, 31)), LATER)
    assert dump(conn) == before

    # July matches (90), but August row disagrees with committed closing (80).
    bad_aug = statement(
        "migros",
        [
            txn("-10", date=date(2026, 7, 10), source_ref="j"),
            txn("-11", date=date(2026, 8, 10), source_ref="1"),
        ],
        [CashBalance("Migros", "CHF", Decimal(100), Decimal(79))],
        month=JULY,
        end=date(2026, 8, 31),
        content="bad-aug",
    )
    with pytest.raises(ChainMismatchError, match="off by -1"):
        staging.stage(conn, batch(bad_aug, month=JULY, end=date(2026, 8, 31)), LATER)
    assert dump(conn) == before

    # Valid wrapping statement Jul..Sep around committed August: stages Jul and Sep cleanly.
    wrapping = statement(
        "migros",
        [
            txn("-10", date=date(2026, 7, 10), source_ref="j"),
            txn("-10", date=date(2026, 8, 10), source_ref="1"),
            txn("-20", date=date(2026, 9, 10), source_ref="s"),
        ],
        [CashBalance("Migros", "CHF", Decimal(100), Decimal(60))],
        month=JULY,
        end=date(2026, 9, 30),
        content="jul-sep",
    )
    staged = staging.stage(conn, batch(wrapping, month=JULY, end=date(2026, 9, 30)), LATER)
    assert (staged.transactions, staged.already, staged.differences, staged.gaps) == (2, 1, (), ())
    assert rows(conn, "SELECT date, amount_nano FROM balances ORDER BY 1") == [
        ("2026-06-30", 100_000_000_000),
        ("2026-07-31", 90_000_000_000),
        ("2026-08-31", 80_000_000_000),
        ("2026-09-30", 60_000_000_000),
    ]
    assert len(staging.commit(conn, owner=OWNER, now=LATER)) == 1


def test_a_prefix_overlap_skips_valuation_and_a_multi_account_overlap_keeps_committed_holdings(
    conn: sqlite3.Connection,
) -> None:
    aug_holding = Holding("IBKR", "ACME", "USD", Decimal(10), Decimal(50), Decimal(500), "Stocks")
    aug = statement(
        "ibkr",
        [txn("-10", account="IBKR", currency="USD", date=date(2026, 8, 10), source_ref="1")],
        [CashBalance("IBKR", "USD", Decimal(90), Decimal(80))],
        month=AUGUST,
        content="ibkr-aug",
    )
    aug = replace(aug, extraction=replace(aug.extraction, holdings=(aug_holding,)))
    staging.stage(conn, batch(aug, month=AUGUST), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    # Prefix-only overlap Jul..Aug: does not store valuation/holdings for Aug 31.
    jul_aug = statement(
        "ibkr",
        [
            txn("-10", account="IBKR", currency="USD", date=date(2026, 7, 10), source_ref="j"),
            txn("-10", account="IBKR", currency="USD", date=date(2026, 8, 10), source_ref="1"),
        ],
        [CashBalance("IBKR", "USD", Decimal(100), Decimal(80))],
        month=JULY,
        end=date(2026, 8, 31),
        content="ibkr-jul-aug",
    )
    jul_aug = replace(jul_aug, extraction=replace(jul_aug.extraction, holdings=(aug_holding,)))
    staged = staging.stage(conn, batch(jul_aug, month=JULY, end=date(2026, 8, 31)), LATER)
    assert staged.transactions == 1
    assert rows(conn, "SELECT holdings FROM statement_files WHERE id = ?", staged.files[0]) == [
        ("not_printed",)
    ]
    staging.discard(conn, owner=OWNER, file_id=staged.files[0])

    # Multi-account statement where IBKR ends inside committed and IBKR EUR extends to Sep 30.
    sep_usd = statement(
        "ibkr",
        [txn("-5", account="IBKR", currency="USD", date=date(2026, 9, 10), source_ref="s")],
        [CashBalance("IBKR", "USD", Decimal(80), Decimal(75))],
        month=SEPTEMBER,
        content="ibkr-sep",
    )
    sep_usd = replace(sep_usd, extraction=replace(sep_usd.extraction, holdings=(aug_holding,)))
    staging.stage(conn, batch(sep_usd), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    eur_holding = Holding(
        "IBKR EUR", "ACME", "EUR", Decimal(5), Decimal(50), Decimal(250), "Stocks"
    )
    multi = statement(
        "ibkr",
        [
            txn("-10", account="IBKR", currency="USD", date=date(2026, 7, 10), source_ref="j"),
            txn("-10", account="IBKR", currency="USD", date=date(2026, 8, 10), source_ref="1"),
            txn("-5", account="IBKR", currency="USD", date=date(2026, 9, 10), source_ref="s"),
            txn("-20", account="IBKR EUR", currency="EUR", date=date(2026, 9, 15), source_ref="e"),
        ],
        [
            CashBalance("IBKR", "USD", Decimal(100), Decimal(75)),
            CashBalance("IBKR EUR", "EUR", Decimal(100), Decimal(80)),
        ],
        month=JULY,
        end=date(2026, 9, 30),
        content="ibkr-multi",
    )
    multi = replace(
        multi, extraction=replace(multi.extraction, holdings=(aug_holding, eur_holding))
    )
    multi_staged = staging.stage(conn, batch(multi, month=JULY, end=date(2026, 9, 30)), LATER)
    assert multi_staged.transactions == 2
    assert multi_staged.gaps == ()
    # Committed IBKR position stays owned by its committed file; IBKR EUR position is staged.
    assert rows(
        conn,
        "SELECT a.name, f.committed_at IS NOT NULL FROM positions p "
        "JOIN accounts a ON a.id = p.account_id "
        "JOIN statement_files f ON f.id = p.statement_file_id "
        "WHERE p.date = '2026-09-30' ORDER BY a.name",
    ) == [("IBKR", 1), ("IBKR EUR", 0)]


def test_overlapping_statement_fills_a_gap_between_committed_spans_and_reports_empty_overlap(
    conn: sqlite3.Connection,
) -> None:
    jul_row = txn("-5", date=date(2026, 7, 10), source_ref="1", description="FEE")
    sep_row = txn("-6", date=date(2026, 9, 10), source_ref="2", description="FEE")
    staging.stage(conn, broker(jul_row, month=JULY), NOW)
    staging.stage(conn, broker(sep_row, month=SEPTEMBER), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    # Full export Jul..Oct missing committed Sep row, and with no rows in July (starts on Jul 1).
    aug_row = txn("-7", date=date(2026, 8, 10), source_ref="3", description="AUG")
    oct_row = txn("-8", date=date(2026, 10, 10), source_ref="4", description="OCT")
    full = broker(aug_row, oct_row, month=JULY, end=date(2026, 10, 31))
    staged = staging.stage(conn, full, LATER)
    assert (staged.transactions, staged.already) == (2, 0)
    assert staged.differences == ("Migros 2026-09-10: FEE is committed and is not in ytd.csv",)


def test_uncommit_blocks_wrapping_file_when_another_committed_file_lies_outside_either_end(
    conn: sqlite3.Connection,
) -> None:
    def schwab_file(name: str, day: date, start: date, end: date) -> int:
        row = txn(
            "10",
            account="Schwab",
            currency="USD",
            date=day,
            description=f"Dividend {name}",
            kind=Kind.DIVIDEND,
            category="dividends",
            source_file=name,
            source_ref="1",
        )
        st = statement("schwab", [row], filename=name, month=start, end=end, content=name)
        st = replace(st, extraction=replace(st.extraction, start=start))
        staging.stage(conn, batch(st, month=start, end=end), NOW)
        return staging.commit(conn, owner=OWNER, now=NOW)[0].id

    inner = schwab_file("inner.csv", date(2026, 5, 1), date(2026, 1, 28), date(2026, 10, 28))
    wrapping = schwab_file("wrap.csv", date(2025, 6, 1), date(2025, 1, 1), date(2026, 11, 30))
    later = schwab_file("later.csv", date(2026, 12, 5), date(2026, 12, 1), date(2026, 12, 10))
    # Wrapping file has `inner` inside and `later` after it: must take back `later` first.
    with pytest.raises(staging.CommittedError, match=r"later\.csv"):
        staging.uncommit(conn, owner=OWNER, file_id=wrapping)
    staging.uncommit(conn, owner=OWNER, file_id=later)
    staging.discard(conn, owner=OWNER, file_id=later)

    earlier = schwab_file("early.csv", date(2024, 6, 1), date(2024, 1, 1), date(2024, 12, 31))
    # Wrapping file has `earlier` before it and `inner` inside: must take back `earlier` first.
    with pytest.raises(staging.CommittedError, match=r"early\.csv"):
        staging.uncommit(conn, owner=OWNER, file_id=wrapping)
    staging.uncommit(conn, owner=OWNER, file_id=earlier)
    staging.discard(conn, owner=OWNER, file_id=earlier)
    # With only `inner` left, `wrapping` can be uncommitted (while `inner` stays blocked).
    assert store.later_committed(conn, inner) == ["wrap.csv"]
    staging.uncommit(conn, owner=OWNER, file_id=wrapping)


# ---------------------------------------------------------------- taking back, discarding


def three_months(conn: sqlite3.Connection) -> list[int]:
    ids = []
    for month, opening in ((JULY, "100"), (AUGUST, "90"), (SEPTEMBER, "80")):
        staging.stage(conn, month_of(month, opening, "-10"), NOW)
        ids += [f.id for f in staging.commit(conn, owner=OWNER, now=NOW)]
    return ids


def test_a_committed_statement_taken_back_is_staged_again(conn: sqlite3.Connection) -> None:
    july, august, september = three_months(conn)
    taken = staging.uncommit(conn, owner=OWNER, file_id=september)
    assert (taken.id, taken.committed_at) == (september, "2026-12-20T12:00:00+00:00")
    assert rows(conn, "SELECT committed_at FROM statement_files WHERE id = ?", september) == [
        (None,)
    ]
    assert rows(conn, "SELECT DISTINCT substr(booking_date, 1, 7) FROM committed_transactions") == [
        ("2026-07",),
        ("2026-08",),
    ]
    assert [(c.committed, c.staged) for c in months.coverage(conn, OWNER)] == [
        (date(2026, 8, 31), date(2026, 9, 30))
    ]
    staging.uncommit(conn, owner=OWNER, file_id=august)
    staging.uncommit(conn, owner=OWNER, file_id=july)
    assert rows(conn, "SELECT count(*) FROM committed_transactions") == [(0,)]


def test_a_statement_between_committed_ones_cannot_be_taken_back(conn: sqlite3.Connection) -> None:
    july, august, _ = three_months(conn)
    before = dump(conn)
    with pytest.raises(
        staging.CommittedError, match=r"between other committed.*take back the later"
    ):
        staging.uncommit(conn, owner=OWNER, file_id=august)
    assert dump(conn) == before
    staging.uncommit(conn, owner=OWNER, file_id=july)  # the first of them is at an end


def test_only_a_committed_statement_can_be_taken_back(conn: sqlite3.Connection) -> None:
    staging.stage(conn, month_of(SEPTEMBER, "100", "-10"), NOW)
    with pytest.raises(staging.StagingError, match=r"migros\.csv is not committed"):
        staging.uncommit(conn, owner=OWNER, file_id=1)


def test_a_staged_statement_is_discarded_with_everything_it_gave(conn: sqlite3.Connection) -> None:
    staging.stage(conn, tastytrade(bill("-4950", "5000", date(2026, 8, 3)), month=AUGUST), NOW)
    sale = tastytrade(bill("4980", "-5000", date(2026, 9, 2)))
    staging.stage(conn, sale, NOW)
    assert rows(conn, "SELECT count(*) FROM transactions WHERE split_of IS NOT NULL") == [(1,)]
    owner = store.owner_id(conn, OWNER)
    assert owner is not None
    (purchase, _) = store.statement_files(conn, owner, staged=True)

    discarded = staging.discard(conn, owner=OWNER, file_id=purchase.id)
    assert discarded.filename == "tastytrade 2026-08.csv"
    assert rows(conn, "SELECT count(*) FROM trades") == [(1,)]
    assert rows(conn, "SELECT count(*) FROM balances WHERE statement_file_id = ?", purchase.id) == [
        (0,)
    ]
    # without the purchase the interest cannot be split off the sale any more
    assert rows(conn, "SELECT count(*) FROM transactions WHERE split_of IS NOT NULL") == [(0,)]
    assert [type(gap) for gap in staging.would_refuse(conn, owner)] == [MissingLotsError]
    assert [f.filename for f in store.statement_files(conn, owner)] == ["tastytrade 2026-09.csv"]


def test_a_committed_statement_cannot_be_discarded(conn: sqlite3.Connection) -> None:
    ((file_id),) = [
        f.id
        for f in (
            staging.stage(conn, month_of(SEPTEMBER, "1", "-1"), NOW),
            staging.commit(conn, owner=OWNER, now=NOW),
        )[1]
    ]
    before = dump(conn)
    with pytest.raises(staging.CommittedError, match="is committed: take it back first"):
        staging.discard(conn, owner=OWNER, file_id=file_id)
    assert dump(conn) == before
    staging.uncommit(conn, owner=OWNER, file_id=file_id)
    staging.discard(conn, owner=OWNER, file_id=file_id)
    assert rows(conn, "SELECT count(*) FROM statement_files") == [(0,)]


# ------------------------------------------------------- statements of another person

IBAN = "CH9300762011623852957"


def numbered(owner: str, number: str, content: str = "") -> Batch:
    export = migros("0", "-1")
    extraction = replace(export.extraction, account_id=number)
    return batch(replace(export, extraction=extraction, sha256=content + number), owner=owner)


def test_a_statement_of_an_account_imported_for_the_other_person_is_refused(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, numbered(PARTNER, IBAN), NOW)
    before = dump(conn)
    with pytest.raises(staging.OtherOwnerError, match=f"is of {PARTNER}'s account {IBAN}"):
        staging.stage(conn, numbered(OWNER, IBAN, "x"), NOW)
    assert dump(conn) == before
    staging.stage(conn, numbered(PARTNER, IBAN, "again"), LATER)  # hers again is fine


def test_a_statement_whose_account_number_names_the_other_person_is_refused(
    conn: sqlite3.Connection,
) -> None:
    people = {OWNER: [re.compile("CH11")], PARTNER: [re.compile(IBAN)]}
    mine = replace(numbered(OWNER, IBAN), people=people)
    with pytest.raises(staging.OtherOwnerError, match="not of Lukas's"):
        staging.stage(conn, mine, NOW)
    assert rows(conn, "SELECT count(*) FROM owners") == [(0,)]
    # the owner's own patterns settle it first, and a number nobody names is anybody's
    both = {OWNER: [re.compile(IBAN)], PARTNER: [re.compile(IBAN)]}
    assert staging.stage(conn, replace(numbered(OWNER, IBAN), people=both), NOW).transactions == 1
    nobody = replace(numbered(OWNER, "CH0000", "n"), people={PARTNER: [re.compile(IBAN)]})
    assert staging.stage(conn, nobody, NOW).transactions == 1
    no_number = staging.stage(conn, batch(migros("0", "-1"), owner=OWNER), LATER)
    assert no_number.transactions == 1


def test_a_statement_of_two_accounts_stages_the_one_that_has_days_left(
    conn: sqlite3.Connection,
) -> None:
    chf = txn("-1", account="Revolut CHF", source_file="a.tsv", date=date(2026, 7, 5))
    first = statement(
        "revolut",
        [chf],
        [CashBalance("Revolut CHF", "CHF", Decimal(10), Decimal(9))],
        month=JULY,
        content="a",
    )
    staging.stage(conn, batch(first, month=JULY), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    both = [
        replace(chf, source_file="b.tsv"),
        txn(
            "-2", account="Revolut EUR", currency="EUR", source_file="b.tsv", date=date(2026, 7, 6)
        ),
    ]
    balances = [
        CashBalance("Revolut CHF", "CHF", Decimal(10), Decimal(9)),
        CashBalance("Revolut EUR", "EUR", Decimal(5), Decimal(3)),
    ]
    second = statement("revolut", both, balances, month=JULY, content="b")
    staged = staging.stage(conn, batch(second, month=JULY), LATER)
    assert (staged.transactions, staged.already, staged.differences) == (1, 1, ())
    assert rows(conn, "SELECT count(*) FROM statement_accounts WHERE statement_file_id = 2") == [
        (1,)
    ]  # the account that has days left; CHF is the first file's
    assert rows(
        conn,
        "SELECT a.name, b.date FROM balances b JOIN accounts a ON a.id = b.account_id "
        "WHERE b.statement_file_id = 2 ORDER BY 1, 2",
    ) == [("Revolut EUR", "2026-06-30"), ("Revolut EUR", "2026-07-31")]


def test_holdings_of_an_account_with_no_days_left_are_not_stored_again(
    conn: sqlite3.Connection,
) -> None:
    usd = CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))
    first = statement("ibkr", [], [usd], filename="a.csv", month=JULY, content="a")
    first = replace(first, extraction=replace(first.extraction, holdings=()))
    staging.stage(conn, batch(first, month=JULY), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    eur = CashBalance("IBKR EUR", "EUR", Decimal(0), Decimal(0))
    printed = (
        Holding("IBKR USD", "WIDG", "USD", Decimal(3), Decimal(50), Decimal(150), "ETFs"),
        Holding("IBKR EUR", "GADG", "EUR", Decimal(2), Decimal(50), Decimal(100), "ETFs"),
    )
    second = statement("ibkr", [], [usd, eur], filename="b.csv", month=JULY, content="b")
    second = replace(second, extraction=replace(second.extraction, holdings=printed))
    staged = staging.stage(conn, batch(second, month=JULY), LATER)
    assert len(staged.files) == 1
    held = rows(
        conn,
        "SELECT a.name FROM positions p JOIN accounts a ON a.id = p.account_id ORDER BY 1",
    )
    assert held == [("IBKR EUR",)]


@pytest.mark.parametrize("quantity", ["NaN", "Infinity", "-1"])
def test_a_typed_quantity_must_be_a_number_of_shares(
    conn: sqlite3.Connection, quantity: str
) -> None:
    holding = TypedHolding("ABCD", Decimal(quantity), "USD")
    with pytest.raises(staging.StagingError, match="no number of shares held"):
        staging.type_holding(
            conn, owner=OWNER, account="Broker", day=date(2026, 9, 1), holding=holding
        )
    assert rows(conn, "SELECT count(*) FROM positions") == [(0,)]


def test_a_statement_that_says_what_typed_figures_said_is_refused(
    conn: sqlite3.Connection,
) -> None:
    vest = txn("10", account="Schwab", currency="USD", source_file="schwab.csv")
    staging.stage(conn, batch(statement("schwab", [vest], filename="schwab.csv")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    staging.type_balance(
        conn,
        owner=OWNER,
        account="Schwab",
        day=date(2026, 9, 30),
        amount=Decimal(10),
        currency="USD",
    )
    stating = statement(
        "schwab",
        [],
        [CashBalance("Schwab", "USD", Decimal(10), Decimal(10))],
        month=OCTOBER,
        filename="later.csv",
    )
    with pytest.raises(staging.StagingError, match="figures were typed for it: remove them"):
        staging.stage(conn, batch(stating, month=OCTOBER), NOW)


# ------------------------------------------------------------------ selective commit & readiness


NOVEMBER = date(2026, 11, 1)
DECEMBER = date(2026, 12, 1)


def _file_id(conn: sqlite3.Connection, filename: str) -> int:
    found = rows(conn, "SELECT id FROM statement_files WHERE filename = ?", filename)
    assert len(found) == 1
    return int(found[0][0])


def _revolut(
    opening: str, *amounts: str, month: date = SEPTEMBER, filename: str = "revolut.tsv"
) -> Any:
    day = month.replace(day=10)
    txns = [
        txn(
            amount,
            account="Revolut EUR",
            currency="EUR",
            date=day,
            source_file=filename,
            source_ref=str(n),
        )
        for n, amount in enumerate(amounts, 1)
    ]
    closing = Decimal(opening) + sum((row.amount for row in txns), Decimal(0))
    balance = CashBalance("Revolut EUR", "EUR", Decimal(opening), closing)
    return statement("revolut", txns, [balance], filename=filename, month=month)


def test_selective_commit_commits_clean_bank_while_blocked_other_accounts_stay_staged(
    conn: sqlite3.Connection,
) -> None:
    # Migros has a clean September statement; Revolut has a gap (missing October);
    # IBKR has a holdings mismatch; Tastytrade has a bill maturity missing its purchase lot;
    # another Migros-like account has an uncategorized row.
    staging.stage(conn, batch(_revolut("100", "-10", month=SEPTEMBER, filename="rev_sep.tsv")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    # Clean Migros Sep
    clean = replace(migros("500", "-20", month=SEPTEMBER), filename="migros_sep.csv")
    clean_rows = tuple(
        replace(r, source_file="migros_sep.csv") for r in clean.extraction.transactions
    )
    clean = replace(clean, extraction=replace(clean.extraction, transactions=clean_rows))
    staging.stage(conn, batch(clean, month=SEPTEMBER), NOW)

    # Blocked Revolut Nov (missing Oct: balance jumped from 90 to 200)
    staging.stage(
        conn,
        batch(_revolut("200", "-5", month=NOVEMBER, filename="rev_nov.tsv"), month=NOVEMBER),
        NOW,
    )

    # Blocked Tastytrade: matured bill with no purchase lot
    matured = bill("10000", "-10000", date(2026, 9, 16), price=Decimal(100))
    staging.stage(conn, tastytrade(matured, month=SEPTEMBER), NOW)

    # Blocked IBKR: holdings mismatch between Aug (committed) and Sep (staged)
    ibkr_aug = statement(
        "ibkr",
        [trade("-100", "WIDG", "1", date=date(2026, 8, 10), source_file="ibkr_aug.csv")],
        [CashBalance("IBKR USD", "USD", Decimal(100), Decimal(0))],
        filename="ibkr_aug.csv",
        month=AUGUST,
    )
    ibkr_aug = replace(
        ibkr_aug,
        extraction=replace(
            ibkr_aug.extraction,
            holdings=(
                Holding("IBKR USD", "WIDG", "USD", Decimal(1), Decimal(100), Decimal(100), "ETFs"),
            ),
        ),
    )
    staging.stage(conn, batch(ibkr_aug, month=AUGUST), NOW)
    staging.commit(conn, owner=OWNER, now=NOW, file_ids=[_file_id(conn, "ibkr_aug.csv")])

    ibkr_sep = statement(
        "ibkr",
        [],
        [CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))],
        filename="ibkr_sep.csv",
        month=SEPTEMBER,
    )
    ibkr_sep = replace(
        ibkr_sep,
        extraction=replace(
            ibkr_sep.extraction,
            holdings=(
                Holding("IBKR USD", "WIDG", "USD", Decimal(5), Decimal(100), Decimal(500), "ETFs"),
            ),
        ),
    )
    staging.stage(conn, batch(ibkr_sep, month=SEPTEMBER), NOW)

    # Uncategorized statement on Swisscard
    card_row = txn(
        "-30", account="Swisscard", date=date(2026, 9, 5), source_file="card.csv", category=""
    )
    card = statement(
        "swisscard",
        [card_row],
        [CashBalance("Swisscard", "CHF", Decimal(0), Decimal(-30))],
        filename="card.csv",
        month=SEPTEMBER,
    )
    staging.stage(conn, batch(card, month=SEPTEMBER), NOW)

    migros_id = _file_id(conn, "migros_sep.csv")
    rev_nov_id = _file_id(conn, "rev_nov.tsv")
    tasty_id = _file_id(conn, "tastytrade 2026-09.csv")
    ibkr_sep_id = _file_id(conn, "ibkr_sep.csv")
    card_id = _file_id(conn, "card.csv")

    # Committing each blocked file individually raises its specific error
    with pytest.raises(MissingStatementError):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[rev_nov_id])
    with pytest.raises(MissingLotsError):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[tasty_id])
    with pytest.raises(HoldingsMismatchError):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[ibkr_sep_id])
    with pytest.raises(staging.UncategorizedRowsError):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[card_id])

    # Committing the clean Migros file succeeds while all 4 blocked files stay staged
    done = staging.commit(conn, owner=OWNER, now=LATER, file_ids=[migros_id, migros_id])
    assert [f.filename for f in done] == ["migros_sep.csv"]
    committed_files = rows(
        conn,
        "SELECT filename FROM statement_files WHERE committed_at IS NOT NULL ORDER BY filename",
    )
    assert committed_files == [("ibkr_aug.csv",), ("migros_sep.csv",), ("rev_sep.tsv",)]
    staged_files = rows(
        conn, "SELECT filename FROM statement_files WHERE committed_at IS NULL ORDER BY filename"
    )
    assert staged_files == [
        ("card.csv",),
        ("ibkr_sep.csv",),
        ("rev_nov.tsv",),
        ("tastytrade 2026-09.csv",),
    ]
    assert rows(conn, "SELECT count(*) FROM committed_transactions WHERE account = 'Migros'") == [
        (1,)
    ]


def test_selective_commit_preserves_unselected_staged_bill_interest_split(
    conn: sqlite3.Connection,
) -> None:
    bought = bill("-9920", "10000", date(2026, 8, 20), price=Decimal("99.2"))
    matured = bill("10000", "-10000", date(2026, 9, 16), price=Decimal(100))
    staging.stage(conn, tastytrade(bought, month=AUGUST), NOW)
    staging.stage(conn, tastytrade(matured, month=SEPTEMBER), NOW)
    aug_id = _file_id(conn, "tastytrade 2026-08.csv")
    sep_id = _file_id(conn, "tastytrade 2026-09.csv")

    # Before commit, Sep's maturity is already split into cost + :interest
    assert rows(conn, "SELECT count(*) FROM transactions WHERE split_of IS NOT NULL") == [(1,)]

    # Trying to commit Sep without Aug fails cleanly (ordering) and leaves DB untouched
    with pytest.raises(staging.StagingError, match=r"needs tastytrade 2026-08\.csv"):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[sep_id])

    # Committing Aug alone succeeds and preserves Sep's staged :interest split row
    done = staging.commit(conn, owner=OWNER, now=NOW, file_ids=[aug_id])
    assert [f.id for f in done] == [aug_id]
    assert rows(
        conn,
        "SELECT statement_file_id, amount_nano FROM transactions WHERE split_of IS NOT NULL",
    ) == [(sep_id, 80_000_000_000)]

    # Now Sep can be committed cleanly too
    done_sep = staging.commit(conn, owner=OWNER, now=LATER, file_ids=[sep_id])
    assert [f.id for f in done_sep] == [sep_id]
    assert rows(
        conn,
        "SELECT count(*) FROM committed_transactions WHERE kind = 'interest'",
    ) == [(1,)]


def test_selective_commit_contiguous_prefix_and_chronological_hole_refusal(
    conn: sqlite3.Connection,
) -> None:
    # Commit August (0 -> -10)
    aug = replace(migros("0", "-10", month=AUGUST), filename="aug.csv")
    aug = replace(
        aug,
        extraction=replace(
            aug.extraction,
            transactions=tuple(
                replace(r, source_file="aug.csv") for r in aug.extraction.transactions
            ),
        ),
    )
    staging.stage(conn, batch(aug, month=AUGUST), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    # Stage Sep (-10 -> -30), Oct (-30 -> -50), Dec (-100 -> -120, gap for Nov)
    for name, month, opening, amount in (
        ("sep.csv", SEPTEMBER, "-10", "-20"),
        ("oct.csv", OCTOBER, "-30", "-20"),
        ("dec.csv", DECEMBER, "-100", "-20"),
    ):
        stmt = replace(migros(opening, amount, month=month), filename=name)
        stmt = replace(
            stmt,
            extraction=replace(
                stmt.extraction,
                transactions=tuple(
                    replace(r, source_file=name) for r in stmt.extraction.transactions
                ),
            ),
        )
        staging.stage(conn, batch(stmt, month=month), NOW)

    sep_id = _file_id(conn, "sep.csv")
    oct_id = _file_id(conn, "oct.csv")
    dec_id = _file_id(conn, "dec.csv")

    # Skipping Sep is refused
    with pytest.raises(staging.StagingError, match=r"oct\.csv needs sep\.csv"):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[oct_id])
    # Skipping Oct for Dec is refused
    with pytest.raises(staging.StagingError, match=r"dec\.csv needs oct\.csv"):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[sep_id, dec_id])

    # Committing contiguous prefix [sep, oct] succeeds while dec stays staged
    done = staging.commit(conn, owner=OWNER, now=LATER, file_ids=[oct_id, sep_id])
    assert [f.filename for f in done] == ["sep.csv", "oct.csv"]
    assert rows(conn, "SELECT filename FROM statement_files WHERE committed_at IS NULL") == [
        ("dec.csv",)
    ]

    # Readiness now shows dec blocked by MissingStatementError
    owner_id = store.owner_id(conn, OWNER)
    assert owner_id is not None
    (dec_status,) = staging.readiness(conn, owner_id)
    assert dec_status.file_id == dec_id
    assert dec_status.requires == ()
    assert len(dec_status.reasons) == 1
    assert "Migros" in dec_status.reasons[0]


def test_selective_commit_backfill_ordering_and_independent_forward_commit(
    conn: sqlite3.Connection,
) -> None:
    # Commit September (100 -> 80)
    sep = replace(migros("100", "-20", month=SEPTEMBER), filename="sep.csv")
    sep = replace(
        sep,
        extraction=replace(
            sep.extraction,
            transactions=tuple(
                replace(r, source_file="sep.csv") for r in sep.extraction.transactions
            ),
        ),
    )
    staging.stage(conn, batch(sep, month=SEPTEMBER), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    # Stage backfill Jul (150 -> 130) & Aug (130 -> 100) before Sep, and clean Oct after Sep
    for name, month, opening, amount in (
        ("jul.csv", JULY, "150", "-20"),
        ("aug.csv", AUGUST, "130", "-30"),
        ("oct.csv", OCTOBER, "80", "-20"),
    ):
        stmt = replace(migros(opening, amount, month=month), filename=name)
        stmt = replace(
            stmt,
            extraction=replace(
                stmt.extraction,
                transactions=tuple(
                    replace(r, source_file=name) for r in stmt.extraction.transactions
                ),
            ),
        )
        staging.stage(conn, batch(stmt, month=month), NOW)

    jul_id = _file_id(conn, "jul.csv")
    aug_id = _file_id(conn, "aug.csv")
    oct_id = _file_id(conn, "oct.csv")

    # Trying to commit Jul without Aug (which sits between Jul and committed Sep) is refused
    with pytest.raises(staging.StagingError, match=r"jul\.csv needs aug\.csv"):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[jul_id])

    # Committing Oct (after committed Sep) succeeds even with staged backfills before Sep
    done_oct = staging.commit(conn, owner=OWNER, now=NOW, file_ids=[oct_id])
    assert [f.filename for f in done_oct] == ["oct.csv"]

    # Committing Aug (adjacent before Sep) succeeds; then Jul can commit
    assert [f.filename for f in staging.commit(conn, owner=OWNER, now=NOW, file_ids=[aug_id])] == [
        "aug.csv"
    ]
    assert [f.filename for f in staging.commit(conn, owner=OWNER, now=NOW, file_ids=[jul_id])] == [
        "jul.csv"
    ]


def test_selective_commit_refuses_overlapping_staged_files_and_flags_readiness(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, october(), OCTOBER_FIRST)
    staging.stage(conn, october(content="whole"), NOW)
    shorter = rows(conn, "SELECT id FROM statement_files WHERE period_end = '2026-10-07'")[0][0]
    longer = rows(conn, "SELECT id FROM statement_files WHERE period_end = '2026-10-31'")[0][0]

    # Also stage November after October so it requires the overlapping file
    nov = replace(migros("65", "-10", month=NOVEMBER), filename="nov.csv")
    nov = replace(
        nov,
        extraction=replace(
            nov.extraction,
            transactions=tuple(
                replace(r, source_file="nov.csv") for r in nov.extraction.transactions
            ),
        ),
    )
    staging.stage(conn, batch(nov, month=NOVEMBER), NOW)
    nov_id = _file_id(conn, "nov.csv")

    owner_id = store.owner_id(conn, OWNER)
    assert owner_id is not None
    by_id = {item.file_id: item for item in staging.readiness(conn, owner_id)}
    assert any("overlaps staged statement" in r for r in by_id[shorter].reasons)
    assert any("overlaps staged statement" in r for r in by_id[longer].reasons)
    assert by_id[nov_id].requires == (longer,)
    assert by_id[nov_id].reasons == ()

    for bad in ([shorter], [longer], [shorter, longer]):
        with pytest.raises(staging.DuplicateStatementError, match="overlaps staged statement"):
            staging.commit(conn, owner=OWNER, now=NOW, file_ids=bad)


def test_selective_commit_validates_ids_chain_mismatch_and_backup_copies(
    tmp_path: Path,
) -> None:
    database = tmp_path / "scrooge.db"
    conn = db.connect(database)
    try:
        db.migrate(conn, NOW)
        # Empty file_ids is a no-op and unlinks the backup copy
        assert staging.commit(conn, owner=OWNER, now=NOW, file_ids=[]) == []
        assert staging.commit_with_copy(conn, database, owner=OWNER, now=NOW, file_ids=[]) == (
            [],
            None,
        )
        assert staging.copies(database) == []

        # Unknown owner with non-empty file_ids raises NothingStagedError
        with pytest.raises(staging.NothingStagedError, match="has no statement 99"):
            staging.commit(conn, owner=OWNER, now=NOW, file_ids=[99])

        # Stage and commit August for Lukas, stage September for Anna and Lukas (chain mismatch)
        staging.stage(conn, batch(migros("100", "-10", month=AUGUST), month=AUGUST), NOW)
        aug_id = _file_id(conn, "migros.csv")
        staging.commit(conn, owner=OWNER, now=NOW)

        staging.stage(
            conn,
            batch(_revolut("50", "-5", month=SEPTEMBER, filename="anna.tsv"), owner=PARTNER),
            NOW,
        )
        anna_id = _file_id(conn, "anna.tsv")

        # Already committed ID -> CommittedError
        with pytest.raises(staging.CommittedError, match="already committed"):
            staging.commit(conn, owner=OWNER, now=NOW, file_ids=[aug_id])
        # Another owner's ID -> NothingStagedError
        with pytest.raises(staging.NothingStagedError, match=f"has no statement {anna_id}"):
            staging.commit(conn, owner=OWNER, now=NOW, file_ids=[anna_id])

        # Stage Sep (90 -> 80) and clean Revolut, then alter Sep's closing balance
        bad_sep = statement(
            "migros",
            [txn("-10", date=date(2026, 9, 10), source_file="bad_sep.csv")],
            [CashBalance("Migros", "CHF", Decimal(90), Decimal(80))],
            filename="bad_sep.csv",
            month=SEPTEMBER,
        )
        staging.stage(conn, batch(bad_sep, month=SEPTEMBER), NOW)
        bad_sep_id = _file_id(conn, "bad_sep.csv")
        staging.stage(
            conn,
            batch(_revolut("20", "-5", month=SEPTEMBER, filename="rev_ok.tsv"), month=SEPTEMBER),
            NOW,
        )
        rev_ok_id = _file_id(conn, "rev_ok.tsv")
        conn.execute(
            "UPDATE balances SET amount_nano = 90000000000 WHERE statement_file_id = ?",
            (bad_sep_id,),
        )
        conn.commit()

        owner_id = store.owner_id(conn, OWNER)
        assert owner_id is not None
        status = {item.file_id: item for item in staging.readiness(conn, owner_id)}
        assert status[rev_ok_id].reasons == ()
        assert len(status[bad_sep_id].reasons) == 1
        assert "Migros" in status[bad_sep_id].reasons[0]

        # commit_with_copy refuses bad_sep and unlinks the backup copy
        with pytest.raises(ChainMismatchError):
            staging.commit_with_copy(conn, database, owner=OWNER, now=NOW, file_ids=[bad_sep_id])
        assert staging.copies(database) == []

        # commit_with_copy succeeds on rev_ok, keeps backup, and prunes older copies
        for minute in range(staging.COPIES_KEPT + 2):
            staging.copy_before(conn, database, NOW.replace(minute=minute))
        done, copy = staging.commit_with_copy(
            conn, database, owner=OWNER, now=LATER, file_ids=[rev_ok_id]
        )
        assert [f.id for f in done] == [rev_ok_id]
        assert copy is not None
        assert copy.is_file()
        assert len(staging.copies(database)) == staging.COPIES_KEPT
    finally:
        conn.close()


def test_readiness_handles_empty_state_and_multi_account_diamond_dependencies(
    conn: sqlite3.Connection,
) -> None:
    # Empty staged list -> ()
    owner_id = store.ensure_owner(conn, OWNER)
    assert staging.readiness(conn, owner_id) == ()

    # Multi-account diamond:
    # f1 (IBKR Sep: CHF + USD) -> f2 (IBKR Oct: CHF only, requires f1)
    # -> f3 (IBKR Nov: CHF + USD, requires f2 on CHF and f1 on USD)
    chf_sep = CashBalance("IBKR CHF", "CHF", Decimal(100), Decimal(90))
    usd_sep = CashBalance("IBKR USD", "USD", Decimal(50), Decimal(40))
    f1 = statement(
        "ibkr",
        [
            txn(
                "-10",
                account="IBKR CHF",
                currency="CHF",
                date=date(2026, 9, 5),
                source_file="ib1.csv",
            ),
            txn(
                "-10",
                account="IBKR USD",
                currency="USD",
                date=date(2026, 9, 6),
                source_file="ib1.csv",
            ),
        ],
        [chf_sep, usd_sep],
        filename="ib1.csv",
        month=SEPTEMBER,
    )
    f2 = statement(
        "ibkr",
        [
            txn(
                "-5",
                account="IBKR CHF",
                currency="CHF",
                date=date(2026, 10, 5),
                source_file="ib2.csv",
            )
        ],
        [CashBalance("IBKR CHF", "CHF", Decimal(90), Decimal(85))],
        filename="ib2.csv",
        month=OCTOBER,
    )
    f3 = statement(
        "ibkr",
        [
            txn(
                "-5",
                account="IBKR CHF",
                currency="CHF",
                date=date(2026, 11, 5),
                source_file="ib3.csv",
            ),
            txn(
                "-5",
                account="IBKR USD",
                currency="USD",
                date=date(2026, 11, 6),
                source_file="ib3.csv",
            ),
        ],
        [
            CashBalance("IBKR CHF", "CHF", Decimal(85), Decimal(80)),
            CashBalance("IBKR USD", "USD", Decimal(40), Decimal(35)),
        ],
        filename="ib3.csv",
        month=NOVEMBER,
    )
    staging.stage(conn, batch(f1, month=SEPTEMBER), NOW)
    staging.stage(conn, batch(f2, month=OCTOBER), NOW)
    staging.stage(conn, batch(f3, month=NOVEMBER), NOW)

    id1, id2, id3 = _file_id(conn, "ib1.csv"), _file_id(conn, "ib2.csv"), _file_id(conn, "ib3.csv")
    by_id = {item.file_id: item for item in staging.readiness(conn, owner_id)}
    assert by_id[id1] == staging.FileReadiness(id1, (), ())
    assert by_id[id2] == staging.FileReadiness(id2, (), (id1,))
    assert by_id[id3] == staging.FileReadiness(id3, (), (id1, id2))


def test_selective_commit_orders_multi_account_file_spanning_committed_c_max(
    conn: sqlite3.Connection,
) -> None:
    # IBKR USD is committed through 2026-10-15; IBKR CHF has nothing committed yet.
    usd_early = txn(
        "-10",
        account="IBKR USD",
        currency="USD",
        date=date(2026, 10, 5),
        source_file="usd_half.csv",
        source_ref="1",
    )
    half_end = date(2026, 10, 15)
    half = statement(
        "ibkr",
        [usd_early],
        [CashBalance("IBKR USD", "USD", Decimal(100), Decimal(90))],
        filename="usd_half.csv",
        month=OCTOBER,
        end=half_end,
    )
    staging.stage(conn, batch(half, month=OCTOBER, end=half_end), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    # Multi-account October file covers IBKR CHF from Oct 1 (not committed) and IBKR USD
    # through Oct 31 (already committed through Oct 15): its stored period_start is 2026-10-01
    # (<= c_max = 2026-10-15) while period_end is 2026-10-31 (> c_max).
    oct_rows = [
        txn(
            "-5",
            account="IBKR CHF",
            currency="CHF",
            date=date(2026, 10, 10),
            source_file="oct_full.csv",
            source_ref="chf1",
        ),
        replace(usd_early, source_file="oct_full.csv"),
        txn(
            "-20",
            account="IBKR USD",
            currency="USD",
            date=date(2026, 10, 20),
            source_file="oct_full.csv",
            source_ref="2",
        ),
    ]
    oct_full = statement(
        "ibkr",
        oct_rows,
        [
            CashBalance("IBKR CHF", "CHF", Decimal(50), Decimal(45)),
            CashBalance("IBKR USD", "USD", Decimal(100), Decimal(70)),
        ],
        filename="oct_full.csv",
        month=OCTOBER,
    )
    staging.stage(conn, batch(oct_full, month=OCTOBER), NOW)

    nov = statement(
        "ibkr",
        [
            txn(
                "-10",
                account="IBKR USD",
                currency="USD",
                date=date(2026, 11, 5),
                source_file="nov.csv",
                source_ref="3",
            )
        ],
        [CashBalance("IBKR USD", "USD", Decimal(70), Decimal(60))],
        filename="nov.csv",
        month=NOVEMBER,
    )
    staging.stage(conn, batch(nov, month=NOVEMBER), NOW)

    oct_id = _file_id(conn, "oct_full.csv")
    nov_id = _file_id(conn, "nov.csv")
    assert rows(
        conn, "SELECT period_start, period_end FROM statement_files WHERE id = ?", oct_id
    ) == [("2026-10-01", "2026-10-31")]

    owner_id = store.owner_id(conn, OWNER)
    assert owner_id is not None
    by_id = {item.file_id: item for item in staging.readiness(conn, owner_id)}
    assert by_id[oct_id] == staging.FileReadiness(oct_id, (), ())
    assert by_id[nov_id] == staging.FileReadiness(nov_id, (), (oct_id,))

    # Committing nov alone would leave IBKR USD 2026-10-16..2026-10-31 staged (a hole) -> refused
    with pytest.raises(staging.StagingError, match=r"nov\.csv needs oct_full\.csv"):
        staging.commit(conn, owner=OWNER, now=NOW, file_ids=[nov_id])

    # Committing both together succeeds cleanly
    done = staging.commit(conn, owner=OWNER, now=LATER, file_ids=[oct_id, nov_id])
    assert [f.filename for f in done] == ["oct_full.csv", "nov.csv"]


def _ibkr_statement_csv(
    period: str,
    starting_cash: str,
    ending_cash: str,
    *,
    open_positions: str = "",
    trades: str = "",
    corporate_actions: str = "",
    instrument_info: str = "",
) -> str:
    parts = [
        "Statement,Header,Field Name,Field Value",
        "Statement,Data,BrokerName,Interactive Brokers (U.K.) Limited",
        "Statement,Data,Title,Activity Statement",
        f'Statement,Data,Period,"{period}"',
        "Account Information,Header,Field Name,Field Value",
        "Account Information,Data,Name,Lukas Meier",
        "Account Information,Data,Account,U12345678",
        "Account Information,Data,Base Currency,USD",
        "Cash Report,Header,Currency Summary,Currency,Total,Securities,Futures",
        f"Cash Report,Data,Starting Cash,USD,{starting_cash},{starting_cash},0",
        f"Cash Report,Data,Ending Cash,USD,{ending_cash},{ending_cash},0",
    ]
    if open_positions:
        parts.append(
            "Open Positions,Header,DataDiscriminator,Asset Category,Currency,Symbol,Quantity,"
            "Mult,Cost Price,Cost Basis,Close Price,Value,Unrealized P/L,Unrealized P/L %,Code"
        )
        parts.append(open_positions)
    if trades:
        parts.append(
            "Trades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,Quantity,"
            "T. Price,C. Price,Proceeds,Comm/Fee,Basis,Realized P/L,Realized P/L %,MTM P/L,Code"
        )
        parts.append(trades)
    if corporate_actions:
        parts.append(
            "Corporate Actions,Header,Asset Category,Currency,Report Date,Date/Time,Description,"
            "Quantity,Proceeds,Value,Realized P/L,Code"
        )
        parts.append(corporate_actions)
    if instrument_info:
        parts.append(
            "Financial Instrument Information,Header,Asset Category,Symbol,Description,Conid,"
            "Security ID,Underlying,Listing Exch,Multiplier,Expiry,Type,Strike,Code"
        )
        parts.append(instrument_info)
    return "\n".join(parts) + "\n"


def _stage_ibkr_csv(
    conn: sqlite3.Connection, tmp_path: Path, name: str, content: str, now: datetime
) -> staging.Staged:
    folder = tmp_path / name.removesuffix(".csv")
    folder.mkdir()
    (folder / name).write_text(content, encoding="utf-8")
    return staging.stage(conn, fixture_batch(folder), now)


def test_ibkr_option_split_reconciles_holdings_and_preserves_pnl(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    # Month 1 (Aug): sell to open -1 ACME 20NOV26 800 P @ 12.00 (+$1200 cash), held at Aug 31.
    aug_csv = _ibkr_statement_csv(
        "August 1, 2026 - August 31, 2026",
        "10000",
        "11200",
        open_positions=(
            "Open Positions,Data,Summary,Equity and Index Options,USD,ACME 20NOV26 800 P,"
            "-1,100,12,-1200,10,-1000,200,16.67,"
        ),
        trades=(
            "Trades,Data,Order,Equity and Index Options,USD,ACME 20NOV26 800 P,"
            '"2026-08-15, 10:00:00",-1,12,12,1200,0,-1200,0,0,0,O'
        ),
    )
    # Month 2 (Sep): 8-for-1 split (-7 qty) -> ACME 20NOV26 100 P, then close +8 @ 0.50 (-$400).
    sep_csv = _ibkr_statement_csv(
        "September 1, 2026 - September 30, 2026",
        "11200",
        "10800",
        trades=(
            "Trades,Data,Order,Equity and Index Options,USD,ACME 20NOV26 100 P,"
            '"2026-09-25, 11:00:00",8,0.5,0.5,-400,0,400,0,0,0,C'
        ),
        corporate_actions=(
            'Corporate Actions,Data,Equity and Index Options,USD,2026-09-14,"2026-09-11, 20:25:00",'
            '"ACME(US0000000001) Split 8 for 1 (ACME  261120P00100000, ACME 20NOV26 100 P, )",'
            "-7,0,0,0,"
        ),
    )
    _stage_ibkr_csv(conn, tmp_path, "aug.csv", aug_csv, NOW)
    _stage_ibkr_csv(conn, tmp_path, "sep.csv", sep_csv, LATER)
    owner = store.ensure_owner(conn, OWNER)
    assert holdings.check(conn, owner) == []
    staging.commit(conn, owner=OWNER, now=LATER)

    perf = portfolio_performance.run(conn, currency="USD", range_="all")
    assert perf.totals is not None
    # Net option P&L: +$1200 credit opened - $400 debit closed = +$800.00 (initial cash $10000).
    assert perf.totals.gain == Decimal("800.00")
    assert perf.totals.net_flows == Decimal("10000.00")


def test_ibkr_option_split_still_held_at_month_end_reconciles(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    # Month 1 (Aug): sell to open -1 ACME 20NOV26 800 P @ 12.00, held at Aug 31.
    aug_csv = _ibkr_statement_csv(
        "August 1, 2026 - August 31, 2026",
        "10000",
        "11200",
        open_positions=(
            "Open Positions,Data,Summary,Equity and Index Options,USD,ACME 20NOV26 800 P,"
            "-1,100,12,-1200,10,-1000,200,16.67,"
        ),
        trades=(
            "Trades,Data,Order,Equity and Index Options,USD,ACME 20NOV26 800 P,"
            '"2026-08-15, 10:00:00",-1,12,12,1200,0,-1200,0,0,0,O'
        ),
    )
    # Month 2 (Sep): 8-for-1 split (-7 qty), new -8 ACME 20NOV26 100 P still held at Sep 30.
    sep_csv = _ibkr_statement_csv(
        "September 1, 2026 - September 30, 2026",
        "11200",
        "11200",
        open_positions=(
            "Open Positions,Data,Summary,Equity and Index Options,USD,ACME 20NOV26 100 P,"
            "-8,100,1.5,-1200,0.75,-600,600,50,"
        ),
        corporate_actions=(
            'Corporate Actions,Data,Equity and Index Options,USD,2026-09-14,"2026-09-11, 20:25:00",'
            '"ACME(US0000000001) Split 8 for 1 (ACME  261120P00100000, ACME 20NOV26 100 P, )",'
            "-7,0,0,0,"
        ),
    )
    _stage_ibkr_csv(conn, tmp_path, "aug.csv", aug_csv, NOW)
    _stage_ibkr_csv(conn, tmp_path, "sep.csv", sep_csv, LATER)
    owner = store.ensure_owner(conn, OWNER)
    assert holdings.check(conn, owner) == []
    staging.commit(conn, owner=OWNER, now=LATER)

    perf = portfolio_performance.run(conn, currency="USD", range_="all")
    assert perf.totals is not None
    # Cash $11200 - open short value $600 = $10600 vs $10000 initial cash -> +$600.00 gain.
    assert perf.totals.gain == Decimal("600.00")


def test_ibkr_pre_history_option_position_split_and_expired_reconciles(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    # Pre-history short -1 ACME 18SEP26 800 P splits 8-for-1 on Sep 14 and expires worthless Sep 18.
    sep_csv = _ibkr_statement_csv(
        "September 1, 2026 - September 30, 2026",
        "5000",
        "5000",
        trades=(
            "Trades,Data,Order,Equity and Index Options,USD,ACME 18SEP26 100 P,"
            '"2026-09-18, 16:00:00",8,0,0,0,0,0,0,0,0,C;Ep'
        ),
        corporate_actions=(
            'Corporate Actions,Data,Equity and Index Options,USD,2026-09-14,"2026-09-11, 20:25:00",'
            '"ACME(US0000000001) Split 8 for 1 (ACME  260918P00100000, ACME 18SEP26 100 P, )",'
            "-7,0,0,0,"
        ),
    )
    _stage_ibkr_csv(conn, tmp_path, "sep.csv", sep_csv, NOW)
    owner = store.ensure_owner(conn, OWNER)
    assert holdings.check(conn, owner) == []
    staging.commit(conn, owner=OWNER, now=NOW)
    # Inferred opening on old strike is -1 (closed by +1 split close to match printed 0 on Sep 30).
    old_holding = next(
        h
        for h in holdings.held(conn, owner_id=owner, committed=True)
        if store.symbols(conn)[h.instrument_id] == "ACME 18SEP26 800 P"
    )
    assert old_holding.opening == Decimal(-1)


def _named_migros(opening: str, *amounts: str, month: date, filename: str) -> pipeline.Statement:
    return replace(migros(opening, *amounts, month=month, source_file=filename), filename=filename)


def test_discard_many_removes_selected_deduplicated_subset_and_keeps_rest(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, month_of(JULY, "100", "-10"), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    staging.stage(conn, batch(_named_migros("90", "-10", month=AUGUST, filename="aug.csv")), NOW)
    staging.stage(conn, batch(_named_migros("80", "-10", month=SEPTEMBER, filename="sep.csv")), NOW)
    staging.stage(
        conn,
        batch(_revolut("50", "-5", month=SEPTEMBER, filename="rev.tsv"), month=SEPTEMBER),
        NOW,
    )
    aug_id = _file_id(conn, "aug.csv")
    sep_id = _file_id(conn, "sep.csv")
    rev_id = _file_id(conn, "rev.tsv")

    removed = staging.discard_many(conn, owner=OWNER, file_ids=[sep_id, rev_id, sep_id])
    assert [f.id for f in removed] == [sep_id, rev_id]
    owner_id = store.owner_id(conn, OWNER)
    assert owner_id is not None
    assert [f.id for f in store.statement_files(conn, owner_id, staged=True)] == [aug_id]
    assert len(store.statement_files(conn, owner_id, staged=False)) == 1


def test_discard_many_all_removes_owner_staged_only_and_handles_empty(
    conn: sqlite3.Connection,
) -> None:
    # Unknown owner: returns [] without creating an owner row
    assert staging.discard_many(conn, owner=OWNER, file_ids=None) == []
    assert staging.discard_many(conn, owner=OWNER, file_ids=[]) == []
    assert rows(conn, "SELECT count(*) FROM owners") == [(0,)]

    # Committed statement for OWNER + staged statements for OWNER and PARTNER
    staging.stage(conn, month_of(JULY, "100", "-10"), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    assert staging.discard_many(conn, owner=OWNER, file_ids=None) == []
    assert staging.discard_many(conn, owner=OWNER, file_ids=[]) == []

    staging.stage(conn, batch(_named_migros("90", "-10", month=AUGUST, filename="aug.csv")), NOW)
    staging.stage(
        conn,
        batch(_revolut("50", "-5", month=SEPTEMBER, filename="rev.tsv"), month=SEPTEMBER),
        NOW,
    )
    staging.stage(
        conn,
        batch(_named_migros("40", "-5", month=AUGUST, filename="partner.csv"), owner=PARTNER),
        NOW,
    )

    removed = staging.discard_many(conn, owner=OWNER, file_ids=None)
    assert {f.filename for f in removed} == {"aug.csv", "rev.tsv"}
    owner_id = store.owner_id(conn, OWNER)
    partner_id = store.owner_id(conn, PARTNER)
    assert owner_id is not None
    assert partner_id is not None
    assert store.statement_files(conn, owner_id, staged=True) == []
    assert len(store.statement_files(conn, owner_id, staged=False)) == 1
    assert [f.filename for f in store.statement_files(conn, partner_id, staged=True)] == [
        "partner.csv"
    ]


def test_discard_many_refuses_committed_other_owner_or_unknown_atomically(
    conn: sqlite3.Connection,
) -> None:
    staging.stage(conn, month_of(JULY, "100", "-10"), NOW)
    (committed_file,) = staging.commit(conn, owner=OWNER, now=NOW)
    staging.stage(conn, batch(_named_migros("90", "-10", month=AUGUST, filename="aug.csv")), NOW)
    staging.stage(
        conn,
        batch(_named_migros("40", "-5", month=AUGUST, filename="partner.csv"), owner=PARTNER),
        NOW,
    )
    aug_id = _file_id(conn, "aug.csv")
    partner_id = _file_id(conn, "partner.csv")
    before = dump(conn)

    with pytest.raises(staging.CommittedError, match="is already committed"):
        staging.discard_many(conn, owner=OWNER, file_ids=[aug_id, committed_file.id])
    assert dump(conn) == before

    with pytest.raises(staging.NothingStagedError, match=f"{OWNER} has no statement {partner_id}"):
        staging.discard_many(conn, owner=OWNER, file_ids=[aug_id, partner_id])
    assert dump(conn) == before

    with pytest.raises(staging.NothingStagedError, match=f"{OWNER} has no statement 99999"):
        staging.discard_many(conn, owner=OWNER, file_ids=[aug_id, 99999])
    assert dump(conn) == before


def test_discard_many_recomputes_splits_pairs_and_preserves_balance_heirs(
    conn: sqlite3.Connection,
) -> None:
    # 1. T-bill purchase + sale split + overlapping shorter/longer bank statement
    staging.stage(conn, tastytrade(bill("-4950", "5000", date(2026, 8, 3)), month=AUGUST), NOW)
    staging.stage(conn, tastytrade(bill("4980", "-5000", date(2026, 9, 2))), NOW)
    staging.stage(conn, october(), OCTOBER_FIRST)
    staging.stage(conn, october(content="whole"), NOW)
    assert rows(conn, "SELECT count(*) FROM transactions WHERE split_of IS NOT NULL") == [(1,)]

    purchase_id = _file_id(conn, "tastytrade 2026-08.csv")
    shorter_id = rows(conn, "SELECT id FROM statement_files WHERE period_end = '2026-10-07'")[0][0]
    staging.discard_many(conn, owner=OWNER, file_ids=[purchase_id, shorter_id])

    # Split interest row cleared; longer October file inherited the 2026-09-30 opening balance.
    assert rows(conn, "SELECT count(*) FROM transactions WHERE split_of IS NOT NULL") == [(0,)]
    owner_id = store.owner_id(conn, OWNER)
    assert owner_id is not None
    assert [type(gap) for gap in staging.would_refuse(conn, owner_id)] == [MissingLotsError]
    assert rows(
        conn,
        "SELECT b.date, b.amount_nano, f.period_end FROM balances b "
        "JOIN statement_files f ON f.id = b.statement_file_id "
        "WHERE f.source = 'migros' ORDER BY 1",
    ) == [
        ("2026-09-30", 100_000_000_000, "2026-10-31"),
        ("2026-10-31", 65_000_000_000, "2026-10-31"),
    ]

    # 2. Cross-owner transfer pairing cleared on bulk discard
    conn2 = new_database()
    try:
        staging.stage(conn2, revolut(("-200", "Revolut Bank", 7)), NOW)
        staging.stage(conn2, revolut(("200", "Transfer from LUKAS MEIER", 8), owner=PARTNER), NOW)
        assert [who for _, _, who in marked(conn2)] == [OWNER, PARTNER]
        removed = staging.discard_many(conn2, owner=PARTNER, file_ids=None)
        assert len(removed) == 1
        assert [who for _, _, who in marked(conn2)] == [None]
    finally:
        conn2.close()


def test_commit_allow_uncategorized_assigns_fallback_preserves_transfers_and_excludes_from_cashflow(
    conn: sqlite3.Connection,
) -> None:
    mixed = [
        txn(
            "-30",
            description="waiting expense",
            category="",
            source_file="mixed.csv",
            source_ref="1",
        ),
        txn(
            "120",
            description="waiting income",
            kind=Kind.INCOME,
            category="",
            source_file="mixed.csv",
            source_ref="2",
        ),
        txn(
            "500",
            description="broker deposit",
            kind=Kind.TRANSFER,
            category="",
            source_file="mixed.csv",
            source_ref="3",
        ),
        txn(
            "-15",
            description="already categorized",
            category=categories.GROCERIES,
            source_file="mixed.csv",
            source_ref="4",
        ),
        txn(
            "-200",
            description="card settlement",
            kind=Kind.INTERNAL,
            category="",
            source_file="mixed.csv",
            source_ref="5",
        ),
    ]
    closing = Decimal(1000) + sum((r.amount for r in mixed), Decimal(0))
    stmt = statement(
        "migros",
        mixed,
        [CashBalance("Migros", "CHF", Decimal(1000), closing)],
        filename="mixed.csv",
    )
    staging.stage(conn, batch(stmt), NOW)

    # Default commit still refuses uncategorized rows.
    with pytest.raises(staging.UncategorizedRowsError, match="3 staged"):
        staging.commit(conn, owner=OWNER, now=NOW)
    assert rows(conn, "SELECT count(*) FROM committed_transactions") == [(0,)]

    # Opt-in allow_uncategorized=True commits and assigns categories.UNSORTED without overrides.
    committed = staging.commit(conn, owner=OWNER, now=NOW, allow_uncategorized=True)
    assert [f.filename for f in committed] == ["mixed.csv"]
    assert rows(conn, "SELECT count(*) FROM overrides") == [(0,)]

    stored = {
        desc: (kind, cat_key, cat_side, source)
        for desc, kind, cat_key, cat_side, source in rows(
            conn,
            "SELECT t.description, t.kind, c.key, c.side, t.category_source "
            "FROM transactions t LEFT JOIN categories c ON c.id = t.category_id",
        )
    }
    assert stored == {
        "waiting expense": ("expense", categories.UNSORTED, "expenses", "rule"),
        "waiting income": ("income", categories.UNSORTED, "income", "rule"),
        "broker deposit": ("transfer", categories.UNSORTED, "income", "rule"),
        "already categorized": ("expense", categories.GROCERIES, "expenses", "rule"),
        "card settlement": ("internal", None, None, None),
    }

    # Deferred transfer keeps kind='transfer' and is excluded from cashflow totals.
    counted = cashflow.counted(conn, OWNER)
    assert {(row.kind, row.leaf, from_nano(row.amount_nano)) for row in counted} == {
        (Kind.EXPENSE, categories.UNSORTED, Decimal(-30)),
        (Kind.INCOME, categories.UNSORTED, Decimal(120)),
        (Kind.EXPENSE, categories.GROCERIES, Decimal(-15)),
    }


def test_commit_allow_uncategorized_honors_configured_unmatched_selective_ids_and_fast_path(
    conn: sqlite3.Connection,
) -> None:
    # Fast path: allow_uncategorized=True with 0 waiting rows succeeds cleanly.
    staging.stage(conn, batch(_named_migros("100", "-10", month=AUGUST, filename="clean.csv")), NOW)
    clean_id = _file_id(conn, "clean.csv")
    assert [
        f.filename
        for f in staging.commit(
            conn, owner=OWNER, now=NOW, file_ids=[clean_id], allow_uncategorized=True
        )
    ] == ["clean.csv"]

    # Two staged files with uncategorized rows: selective commit touches only the selected file
    # and assigns the configured single-side custom `unmatched` category across signs.
    custom = Extra("Prestiti", "expenses", "Prestiti")
    migros_rows = [
        txn(
            "-40",
            date=date(2026, 9, 5),
            description="migros out",
            category="",
            source_file="migros_sep.csv",
            source_ref="1",
        ),
        txn(
            "60",
            date=date(2026, 9, 6),
            description="migros transfer in",
            kind=Kind.TRANSFER,
            category="",
            source_file="migros_sep.csv",
            source_ref="2",
        ),
    ]
    migros_stmt = statement(
        "migros",
        migros_rows,
        [CashBalance("Migros", "CHF", Decimal(90), Decimal(110))],
        filename="migros_sep.csv",
    )
    rev_rows = [
        txn(
            "-25",
            account="Revolut EUR",
            currency="EUR",
            date=date(2026, 9, 7),
            description="revolut waiting",
            category="",
            source_file="rev_sep.tsv",
            source_ref="3",
        )
    ]
    rev_stmt = statement(
        "revolut",
        rev_rows,
        [CashBalance("Revolut EUR", "EUR", Decimal(100), Decimal(75))],
        filename="rev_sep.tsv",
    )
    staging.stage(conn, replace(batch(migros_stmt), categories=(custom,)), NOW)
    staging.stage(conn, batch(rev_stmt), NOW)
    migros_id = _file_id(conn, "migros_sep.csv")

    done = staging.commit(
        conn,
        owner=OWNER,
        now=NOW,
        file_ids=[migros_id],
        allow_uncategorized=True,
        unmatched="Prestiti",
    )
    assert [f.filename for f in done] == ["migros_sep.csv"]
    by_desc = dict(
        rows(
            conn,
            "SELECT t.description, c.key FROM transactions t "
            "LEFT JOIN categories c ON c.id = t.category_id "
            "WHERE t.description IN ('migros out', 'migros transfer in', 'revolut waiting')",
        )
    )
    assert by_desc == {
        "migros out": "prestiti",
        "migros transfer in": "prestiti",
        "revolut waiting": None,
    }


def test_commit_allow_uncategorized_still_refuses_reconciliation_and_unknown_category(
    tmp_path: Path,
) -> None:
    database = tmp_path / "scrooge.db"
    conn = db.connect(database)
    try:
        db.migrate(conn, NOW)
        # Committed August closing at 90; staged October opens at 50 (gap -> MissingStatementError)
        staging.stage(conn, month_of(AUGUST, "100", "-10"), NOW)
        staging.commit(conn, owner=OWNER, now=NOW)
        oct_row = txn(
            "-20",
            date=date(2026, 10, 5),
            description="oct uncat",
            category="",
            source_file="oct_gap.csv",
        )
        oct_stmt = statement(
            "migros",
            [oct_row],
            [CashBalance("Migros", "CHF", Decimal(50), Decimal(30))],
            filename="oct_gap.csv",
            month=OCTOBER,
        )
        staging.stage(conn, batch(oct_stmt, month=OCTOBER), NOW)

        with pytest.raises(MissingStatementError):
            staging.commit_with_copy(
                conn, database, owner=OWNER, now=LATER, allow_uncategorized=True
            )
        # Rolled back: row stays uncategorized and backup copy was unlinked.
        assert rows(
            conn, "SELECT category_id FROM transactions WHERE description = 'oct uncat'"
        ) == [(None,)]
        assert staging.copies(database) == []

        # Reconciled statement on another account with unknown `unmatched` fails and rolls back.
        sep_row = txn(
            "-10",
            account="Revolut EUR",
            currency="EUR",
            date=date(2026, 9, 5),
            description="sep uncat",
            category="",
            source_file="sep_ok.tsv",
        )
        sep_stmt = statement(
            "revolut",
            [sep_row],
            [CashBalance("Revolut EUR", "EUR", Decimal(90), Decimal(80))],
            filename="sep_ok.tsv",
            month=SEPTEMBER,
        )
        staging.stage(conn, batch(sep_stmt, month=SEPTEMBER), NOW)
        sep_id = _file_id(conn, "sep_ok.tsv")

        with pytest.raises(store.UnknownCategoryError, match="'NoSuchCategory'"):
            staging.commit_with_copy(
                conn,
                database,
                owner=OWNER,
                now=LATER,
                file_ids=[sep_id],
                allow_uncategorized=True,
                unmatched="NoSuchCategory",
            )
        assert rows(
            conn, "SELECT category_id FROM transactions WHERE description = 'sep uncat'"
        ) == [(None,)]
        assert staging.copies(database) == []
    finally:
        conn.close()


_PENSION_HEADER = (
    "Date\tCategory\tAsset Name\tISIN\tNumber of Shares\tAsset Currency\t"
    "Currency Rate\tAsset Price in CHF\tCash Flow\tBalance\n"
)


def _pension_tsv(*entries: tuple[str, str, str, str, str, str, str, str]) -> str:
    balance = Decimal(0)
    lines = [_PENSION_HEADER]
    for day_str, cat, asset, isin, shares, price, flow, expected_bal in entries:
        balance += Decimal(flow)
        assert balance == Decimal(expected_bal)
        lines.append(
            f"{day_str}\t{cat}\t{asset}\t{isin}\t{shares}\tCHF\t1\t{price}\t{flow}\t{balance}\n"
        )
    return "".join(lines)


def _pension_files_batch(folder: Path, files: dict[str, str]) -> Batch:
    folder.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for name, content in files.items():
        path = folder / name
        path.write_text(content, encoding="utf-8")
        paths.append(path)
    statements, skipped = pipeline.load_files(paths)
    extractions = [(s.source, s.extraction) for s in statements]
    month = pipeline.process(extractions, (), {}, skipped)
    return Batch(OWNER, statements, month, PEOPLE)


def test_unnumbered_finpension_exports_match_committed_numbered_portfolios(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    fund_a = ("ALPHA Swiss Index", "CH0000000011")
    fund_b = ("BETA World Index", "CH0000000029")
    p1_initial = [
        ("2024-02-10", "Deposit", "", "", "", "", "1200", "1200"),
        ("2024-02-12", "Buy", *fund_a, "1", "1150", "-1150", "50"),
    ]
    p2_initial = [
        ("2025-05-12", "Deposit", "", "", "", "", "900", "900"),
        ("2025-05-14", "Buy", *fund_b, "0.5", "1700", "-850", "50"),
    ]
    p3_initial = [
        ("2026-03-04", "Deposit", "", "", "", "", "600", "600"),
        ("2026-03-05", "Buy", *fund_a, "0.5", "1180", "-590", "10"),
    ]
    initial = _pension_files_batch(
        tmp_path / "initial",
        {
            "transaction_report-1.tsv": _pension_tsv(*p1_initial),
            "transaction_report-2.tsv": _pension_tsv(*p2_initial),
            "transaction_report-3.tsv": _pension_tsv(*p3_initial),
        },
    )
    staging.stage(conn, initial, NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    updated_files = {
        "transaction_report (1).tsv": _pension_tsv(
            *p3_initial,
            ("2026-10-12", "Interests", "", "", "", "", "0.25", "10.25"),
        ),
        "transaction_report (2).tsv": _pension_tsv(
            *p1_initial,
            ("2026-10-12", "Interests", "", "", "", "", "0.40", "50.40"),
        ),
        "transaction_report.tsv": _pension_tsv(
            *p2_initial,
            ("2026-10-12", "Interests", "", "", "", "", "0.30", "50.30"),
        ),
    }
    staged = staging.stage(conn, _pension_files_batch(tmp_path / "november", updated_files), LATER)
    assert (staged.transactions, staged.already, staged.differences, staged.gaps) == (3, 6, (), ())
    assert rows(conn, "SELECT name FROM accounts ORDER BY id") == [
        ("Finpension 3a 1",),
        ("Finpension 3a 2",),
        ("Finpension 3a 3",),
    ]
    assert len(staging.commit(conn, owner=OWNER, now=LATER)) == 3
    assert rows(
        conn,
        "SELECT a.name, count(*) FROM committed_transactions t "
        "JOIN accounts a ON a.name = t.account GROUP BY a.id ORDER BY a.id",
    ) == [
        ("Finpension 3a 1", 3),
        ("Finpension 3a 2", 3),
        ("Finpension 3a 3", 3),
    ]

    again = staging.stage(conn, _pension_files_batch(tmp_path / "again", updated_files), LATER)
    assert again.nothing_new == (
        "transaction_report (1).tsv",
        "transaction_report (2).tsv",
        "transaction_report.tsv",
    )


def test_unnumbered_finpension_export_refuses_when_numbered_portfolios_do_not_match(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    initial = _pension_files_batch(
        tmp_path / "initial",
        {
            "transaction_report-1.tsv": _pension_tsv(
                ("2025-02-10", "Deposit", "", "", "", "", "1200", "1200"),
            ),
            "transaction_report-2.tsv": _pension_tsv(
                ("2025-06-10", "Deposit", "", "", "", "", "800", "800"),
            ),
        },
    )
    staging.stage(conn, initial, NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    fourth = _pension_tsv(("2026-10-05", "Deposit", "", "", "", "", "500", "500"))
    with pytest.raises(
        staging.StagingError,
        match=(
            r"does not match any committed finpension portfolio "
            r"\(Finpension 3a 1, Finpension 3a 2\)"
        ),
    ):
        staging.stage(
            conn,
            _pension_files_batch(tmp_path / "unnumbered", {"transaction_report.tsv": fourth}),
            LATER,
        )

    numbered = staging.stage(
        conn,
        _pension_files_batch(tmp_path / "numbered", {"transaction_report-3.tsv": fourth}),
        LATER,
    )
    assert numbered.transactions == 1


def test_unnumbered_finpension_export_refuses_when_two_portfolios_share_identical_history(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    same = _pension_tsv(("2025-04-01", "Deposit", "", "", "", "", "1000", "1000"))
    initial = _pension_files_batch(
        tmp_path / "initial",
        {"transaction_report-1.tsv": same, "transaction_report-2.tsv": same},
    )
    staging.stage(conn, initial, NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    extended = _pension_tsv(
        ("2025-04-01", "Deposit", "", "", "", "", "1000", "1000"),
        ("2026-10-01", "Interests", "", "", "", "", "1.50", "1001.50"),
    )
    with pytest.raises(
        staging.StagingError,
        match=r"matches more than one finpension portfolio \(Finpension 3a 1, Finpension 3a 2\)",
    ):
        staging.stage(
            conn,
            _pension_files_batch(tmp_path / "ambiguous", {"transaction_report.tsv": extended}),
            LATER,
        )


def test_single_unnumbered_finpension_portfolio_reports_differences_and_refuses_new_one(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    initial = _pension_tsv(
        ("2026-07-06", "Deposit", "", "", "", "", "1000", "1000"),
        ("2026-07-07", "Buy", "OLD Fund Name", "CH0000000011", "1", "1000", "-1000", "0"),
    )
    staging.stage(
        conn, _pension_files_batch(tmp_path / "initial", {"transaction_report.tsv": initial}), NOW
    )
    staging.commit(conn, owner=OWNER, now=NOW)

    renamed_fund = _pension_tsv(
        ("2026-07-06", "Deposit", "", "", "", "", "1000", "1000"),
        ("2026-07-07", "Buy", "NEW Fund Name", "CH0000000011", "1", "1000", "-1000", "0"),
        ("2026-10-01", "Interests", "", "", "", "", "0.50", "0.50"),
    )
    staged = staging.stage(
        conn,
        _pension_files_batch(tmp_path / "renamed", {"transaction_report.tsv": renamed_fund}),
        LATER,
    )
    assert staged.transactions == 1
    assert len(staged.differences) == 2

    second_portfolio = _pension_tsv(("2026-10-05", "Deposit", "", "", "", "", "400", "400"))
    with pytest.raises(
        staging.StagingError,
        match=r"does not match any committed finpension portfolio \(Finpension 3a\)",
    ):
        staging.stage(
            conn,
            _pension_files_batch(
                tmp_path / "second", {"transaction_report (1).tsv": second_portfolio}
            ),
            LATER,
        )

    overlapping_zero_cash = _pension_tsv(
        ("2026-05-01", "Deposit", "", "", "", "", "500", "500"),
        ("2026-05-02", "Buy", "OTHER Fund", "CH0000000029", "0.5", "1000", "-500", "0"),
        ("2026-10-05", "Deposit", "", "", "", "", "400", "400"),
    )
    with pytest.raises(
        staging.StagingError,
        match=r"does not match any committed finpension portfolio \(Finpension 3a\)",
    ):
        staging.stage(
            conn,
            _pension_files_batch(
                tmp_path / "overlapping", {"transaction_report (2).tsv": overlapping_zero_cash}
            ),
            LATER,
        )


def test_finpension_portfolio_match_checks_committed_balances(
    conn: sqlite3.Connection,
) -> None:
    row1 = txn(
        "500",
        account="Finpension 3a 1",
        currency="CHF",
        date=date(2026, 7, 10),
        description="Deposit",
        kind=Kind.TRANSFER,
        category=categories.INVESTMENTS,
        source_file="transaction_report-1.tsv",
    )
    first_stmt = statement(
        "finpension",
        [row1],
        [CashBalance("Finpension 3a 1", "CHF", Decimal(100), Decimal(600))],
        filename="transaction_report-1.tsv",
        month=JULY,
        end=date(2026, 7, 10),
    )
    staging.stage(conn, batch(first_stmt, month=JULY, end=date(2026, 7, 10)), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)

    unnumbered_row = replace(row1, account="Finpension 3a", source_file="transaction_report.tsv")
    mismatch_stmt = statement(
        "finpension",
        [unnumbered_row],
        [CashBalance("Finpension 3a", "CHF", Decimal(0), Decimal(500))],
        filename="transaction_report.tsv",
        month=JULY,
        end=date(2026, 7, 10),
    )
    with pytest.raises(staging.StagingError, match="does not match any committed finpension"):
        staging.stage(conn, batch(mismatch_stmt, month=JULY, end=date(2026, 7, 10)), LATER)


def test_swisscard_csv_stages_overlaps_and_allows_typing_balances(
    conn: sqlite3.Connection,
) -> None:
    first_purchase = txn(
        "-40",
        account="Swisscard",
        currency="CHF",
        date=date(2026, 8, 10),
        description="ALPENBAHN AG, BERN",
        source_file="sc_aug.csv",
    )
    payment = txn(
        "100",
        account="Swisscard",
        currency="CHF",
        date=date(2026, 8, 15),
        description="IL SUO PAGAMENTO",
        kind=Kind.INTERNAL,
        category="",
        source_file="sc_aug.csv",
    )
    aug = statement(
        "swisscard",
        [first_purchase, payment],
        filename="sc_aug.csv",
        month=AUGUST,
        end=date(2026, 8, 15),
        content="aug",
    )
    aug = replace(
        aug,
        extraction=replace(aug.extraction, start=date(2026, 8, 10), unreconciled=("Swisscard",)),
    )
    staged = staging.stage(conn, batch(aug, month=AUGUST, end=date(2026, 8, 15)), NOW)
    assert staged.transactions == 2
    assert not staged.differences
    staging.commit(conn, owner=OWNER, now=NOW)

    # Cumulative CSV re-export covering August + September stages only September with 0 diffs.
    sep_purchase = txn(
        "-25",
        account="Swisscard",
        currency="CHF",
        date=date(2026, 9, 5),
        description="FRISCHMARKT, ZÜRICH",
        source_file="sc_sep.csv",
    )
    sep = statement(
        "swisscard",
        [
            replace(first_purchase, source_file="sc_sep.csv"),
            replace(payment, source_file="sc_sep.csv"),
            sep_purchase,
        ],
        filename="sc_sep.csv",
        month=AUGUST,
        end=date(2026, 9, 5),
        content="sep",
    )
    sep = replace(
        sep,
        extraction=replace(sep.extraction, start=date(2026, 8, 10), unreconciled=("Swisscard",)),
    )
    again = staging.stage(conn, batch(sep, month=AUGUST, end=date(2026, 9, 5)), NOW)
    assert (again.transactions, again.already, again.differences) == (1, 2, ())
    staging.commit(conn, owner=OWNER, now=NOW)

    # Typing an anchor balance works and checks subsequent typed balances against flows.
    staging.type_balance(
        conn,
        owner=OWNER,
        account="Swisscard",
        day=date(2026, 8, 15),
        amount=Decimal(-40),
        currency="CHF",
    )
    staging.type_balance(
        conn,
        owner=OWNER,
        account="Swisscard",
        day=date(2026, 9, 5),
        amount=Decimal(-65),
        currency="CHF",
    )
    with pytest.raises(store.AccountMismatchError, match="does not follow"):
        staging.type_balance(
            conn,
            owner=OWNER,
            account="Swisscard",
            day=date(2026, 9, 5),
            amount=Decimal(-50),
            currency="CHF",
        )


def test_typing_a_balance_on_a_stated_swisscard_pdf_day_is_refused(
    conn: sqlite3.Connection,
) -> None:
    row = txn(
        "-30",
        account="Swisscard",
        currency="CHF",
        date=date(2026, 9, 5),
        source_file="swisscard.pdf",
    )
    pdf_stmt = statement(
        "swisscard",
        [row],
        [CashBalance("Swisscard", "CHF", Decimal(0), Decimal(-30))],
        filename="swisscard.pdf",
        month=SEPTEMBER,
    )
    staging.stage(conn, batch(pdf_stmt, month=SEPTEMBER), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    with pytest.raises(staging.CommittedError, match="has a statement balance for 2026-09-30"):
        staging.type_balance(
            conn,
            owner=OWNER,
            account="Swisscard",
            day=date(2026, 9, 30),
            amount=Decimal(-30),
            currency="CHF",
        )
