"""One month at a glance: how net worth moved over it, and why (`recap`)."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from scrooge import analysis, categories, closing, overview, recap, savings, spending, staging
from scrooge.models import CashBalance, Kind
from scrooge.recap import Category
from scrooge.storage import db, store
from tests.storage.helpers import OWNER, statement
from tests.test_income import SALARY
from tests.test_networth import NOW, account, close, spent
from tests.test_overview import household

D = Decimal
SEPTEMBER, OCTOBER = date(2026, 9, 1), date(2026, 10, 1)


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, NOW)
    yield connection
    connection.close()


def test_nothing_committed_is_no_month(conn: sqlite3.Connection) -> None:
    assert recap.run(conn, currency="CHF") is None


def test_a_month_is_how_net_worth_moved_and_what_was_saved_of_it(
    conn: sqlite3.Connection,
) -> None:
    household(conn)
    shown = recap.run(conn, currency="USD")
    assert shown is not None
    assert (shown.month, shown.last, shown.over) == (SEPTEMBER, date(2026, 9, 30), True)
    # From the eve of the month to its last day, as the first page has it.
    first_page = overview.run(conn, currency="USD")
    assert (shown.before, shown.after) == (first_page.changes[0].before, first_page.total)
    assert (shown.before_day, shown.before, shown.after) == (
        date(2026, 8, 31),
        D("30975.00"),
        D("30847.50"),
    )
    # Nothing came in; 120 francs on the card, at 0.80 francs a dollar, went out.
    assert (shown.income, shown.spent, shown.rate) == (D(0), D("150.00"), None)
    assert shown.saved == D("-150.00")
    assert shown.categories == (Category(categories.GROUP_FOOD, D("150.00"), None),)
    # Of the 127.50 dollars net worth fell, 150 were spent: the prices made up 22.50.
    assert (shown.moved, shown.other) == (D("-127.50"), D("22.50"))
    assert shown.missing == ()
    assert (shown.earlier, shown.later) == (date(2026, 8, 1), None)
    assert (shown.first_month, shown.last_month) == (date(2026, 8, 1), SEPTEMBER)


def test_income_and_spending_are_those_of_the_analysis(conn: sqlite3.Connection) -> None:
    household(conn)
    shown = recap.run(conn, owner="Lukas", currency="CHF")
    assert shown is not None
    last = date(2026, 9, 30)
    totals = savings.run(conn, first=SEPTEMBER, last=last, owner="Lukas", currency="CHF").totals
    assert totals is not None
    assert (shown.income, shown.spent) == (totals.income, totals.spent)
    spent = spending.run(conn, first=SEPTEMBER, last=last, owner="Lukas", currency="CHF")
    assert shown.categories == tuple(Category(c.name, c.spent, c.usual) for c in spent.categories)


def test_what_was_saved_is_also_a_part_of_the_salary(conn: sqlite3.Connection) -> None:
    rows = (
        spent("5000", date(2026, 9, 25), **SALARY),
        spent("1000", date(2026, 9, 26), kind=Kind.INCOME, category=categories.INTEREST),
        spent("-1500", date(2026, 9, 10)),
    )
    close(conn, account("migros", "Migros", "CHF", "1000", *rows))
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    # 4500 saved of 6000 that came in, of which 5000 from work.
    assert (shown.income, shown.work, shown.saved) == (D("6000.00"), D("5000.00"), D("4500.00"))
    assert (shown.rate, shown.rate_salary) == (D("0.750"), D("0.900"))
    # One month of history: no twelve months to measure.
    assert (shown.rate_year, shown.rate_salary_year) == (None, None)


def test_a_month_with_next_to_nothing_in_has_no_savings_rate(conn: sqlite3.Connection) -> None:
    rows = (
        spent("15", date(2026, 9, 26), kind=Kind.INCOME, category=categories.INTEREST),
        spent("-1015", date(2026, 9, 10)),
    )
    close(conn, account("migros", "Migros", "CHF", "2000", *rows))
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    assert (shown.income, shown.spent, shown.saved) == (D("15.00"), D("1015.00"), D("-1000.00"))
    assert (shown.rate, shown.rate_salary) == (None, None)


def test_the_month_shown_is_the_last_every_account_covers(conn: sqlite3.Connection) -> None:
    household(conn)
    # October of the bank account alone: the others still end on 30 September.
    close(conn, account("migros", "Migros", "CHF", "700", month=OCTOBER), month=OCTOBER)
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    assert (shown.month, shown.later) == (SEPTEMBER, OCTOBER)
    october = recap.run(conn, currency="CHF", month=date(2026, 10, 15))
    assert october is not None
    assert (october.month, october.earlier, october.later) == (OCTOBER, SEPTEMBER, None)
    assert [(line.owner, line.account) for line in october.missing] == [
        ("Anna", "IBKR USD"),
        ("Anna", "Revolut USD"),
        ("Lukas", "IBKR USD"),
        ("Lukas", "Swisscard"),
    ]


def test_a_month_outside_the_history_is_the_nearest_in_it(conn: sqlite3.Connection) -> None:
    household(conn)
    later = recap.run(conn, currency="CHF", month=date(2030, 1, 1))
    earlier = recap.run(conn, currency="CHF", month=date(2020, 1, 1))
    assert later is not None
    assert earlier is not None
    assert later.month == SEPTEMBER
    # The history starts on the last day of August: how August moved is not known.
    assert (earlier.month, earlier.earlier, earlier.before_day, earlier.before) == (
        date(2026, 8, 1),
        None,
        None,
        None,
    )
    assert (earlier.moved, earlier.other) == (None, None)


def test_a_month_that_has_not_ended_is_so_far(conn: sqlite3.Connection) -> None:
    household(conn)
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    assert not replace(shown, last=date(2026, 9, 20)).over


@pytest.mark.parametrize(
    ("spent", "usual", "against"),
    [("150", "120", "25.0"), ("80", "120", "-33.3"), ("150", None, None), ("150", "0", None)],
)
def test_a_category_is_set_against_its_usual_month(
    spent: str, usual: str | None, against: str | None
) -> None:
    category = Category(categories.GROUP_FOOD, D(spent), None if usual is None else D(usual))
    assert category.against_usual == (None if against is None else D(against))


def test_what_an_account_brings_when_it_first_counts_is_neither_saved_nor_made(
    conn: sqlite3.Connection,
) -> None:
    close(conn, account("migros", "Migros", "CHF", "1000", spent("-100", date(2026, 9, 10))))
    rows = spent("-20", date(2026, 10, 5), account="Revolut CHF")
    close(conn, account("revolut", "Revolut CHF", "CHF", "500", rows, month=OCTOBER), month=OCTOBER)
    september = recap.run(conn, currency="CHF", month=SEPTEMBER)
    assert september is not None
    # From 1000 to 1400: 100 spent, and the 500 the second account opened with on 30 September.
    assert (september.before, september.after) == (D("1000.00"), D("1400.00"))
    assert (september.saved, september.arrived, september.other) == (
        D("-100.00"),
        D("500.00"),
        D("0.00"),
    )
    october = recap.run(conn, currency="CHF", month=OCTOBER)
    assert october is not None
    assert october.arrived == 0  # it came on the eve of October: October starts with it


def test_latest_month_stops_at_statements_even_when_prices_go_further(
    conn: sqlite3.Connection,
) -> None:
    household(conn)
    # FX rates extend two months past the committed statements (September -> November).
    store.set_rate(conn, date(2026, 11, 29), "USD", D("0.82"), source="fetched:x")
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    assert (shown.month, shown.last, shown.later) == (SEPTEMBER, date(2026, 9, 30), None)
    assert (shown.first_month, shown.last_month) == (date(2026, 8, 1), SEPTEMBER)
    # Asking for a future month covered only by prices clamps to the latest statement month.
    clamped = recap.run(conn, currency="CHF", month=date(2026, 11, 1))
    assert clamped is not None
    assert (clamped.month, clamped.later, clamped.last_month) == (SEPTEMBER, None, SEPTEMBER)


def test_typed_figure_extends_latest_data_month(conn: sqlite3.Connection) -> None:
    close(conn, account("migros", "Migros", "CHF", "1000"))
    staging.type_balance(
        conn,
        owner=OWNER,
        account="Cash box",
        day=date(2026, 10, 20),
        amount=D("500"),
        currency="CHF",
    )
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    # September is still the latest complete month, and October is reachable via Later month.
    assert (shown.month, shown.later) == (SEPTEMBER, OCTOBER)
    october = recap.run(conn, currency="CHF", month=OCTOBER)
    assert october is not None
    assert (october.month, october.last, october.over, october.later) == (
        OCTOBER,
        date(2026, 10, 20),
        False,
        None,
    )


def test_default_falls_back_to_latest_when_no_complete_month_exists(
    conn: sqlite3.Connection,
) -> None:
    # First monthly account covers only mid-September (first month of history), while another
    # account already reaches October: no complete month exists, so default falls back to latest.
    partial = statement(
        "migros",
        [spent("-50", date(2026, 9, 10), source_file="Migros 2026-09.csv")],
        [CashBalance("Migros", "CHF", D("1000"), D("950"))],
        filename="Migros 2026-09.csv",
        month=SEPTEMBER,
        end=date(2026, 9, 15),
    )
    close(conn, partial, month=SEPTEMBER)
    close(conn, account("revolut", "Revolut CHF", "CHF", "500", month=OCTOBER), month=OCTOBER)
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    assert (shown.month, shown.earlier, shown.later) == (OCTOBER, SEPTEMBER, None)


def test_default_falls_back_to_latest_for_non_monthly_accounts_only(
    conn: sqlite3.Connection,
) -> None:
    # Typed-only account has no monthly coverage (months.covered is None).
    staging.type_balance(
        conn,
        owner=OWNER,
        account="Vault",
        day=date(2026, 10, 15),
        amount=D("2500"),
        currency="CHF",
    )
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    assert (shown.month, shown.last, shown.over, shown.later) == (
        OCTOBER,
        date(2026, 10, 15),
        False,
        None,
    )


def test_closed_accounts_that_reached_closure_are_not_missing(conn: sqlite3.Connection) -> None:
    # Revolut CHF reaches 0 at end of September and is closed on 30 September;
    # Migros continues into October. Revolut CHF must not be flagged as missing in October.
    close(
        conn,
        account("migros", "Migros", "CHF", "1000"),
        account(
            "revolut",
            "Revolut CHF",
            "CHF",
            "100",
            spent("-100", date(2026, 9, 10), account="Revolut CHF"),
        ),
    )
    closing.close(conn, owner=OWNER, account="Revolut CHF", day=date(2026, 9, 30))
    close(conn, account("migros", "Migros", "CHF", "1000", month=OCTOBER), month=OCTOBER)
    october = recap.run(conn, currency="CHF", month=OCTOBER)
    assert october is not None
    assert october.missing == ()


def test_ytd_multi_year_computes_bridge_rates_and_scaled_usual(
    conn: sqlite3.Connection,
) -> None:
    # 12 months in 2025 (Jan..Dec) + 3 months in 2026 (Jan..Mar), consistent salary and food.
    balance = D("10000")
    for offset in range(15):
        month = analysis.add_months(date(2025, 1, 1), offset)
        food = D("-100") if month.year == 2025 else D("-150")
        rows = (
            spent("5000", month.replace(day=25), **SALARY),
            spent(str(food), month.replace(day=10)),
        )
        stmt = account("migros", "Migros", "CHF", str(balance), *rows, month=month)
        close(conn, stmt, month=month)
        balance += D("5000") + food
    ytd = recap.run(conn, currency="CHF", ytd=True)
    assert ytd is not None
    assert (ytd.ytd, ytd.months, ytd.month, ytd.last, ytd.over) == (
        True,
        3,
        date(2026, 1, 1),
        date(2026, 3, 31),
        True,
    )
    assert (ytd.earlier, ytd.later) == (None, None)
    # History starts on Dec 31 2024 (eve of Jan 2025 opening balance) through Mar 2026.
    assert (ytd.first_month, ytd.last_month) == (date(2024, 12, 1), date(2026, 3, 1))
    # Dec 31 2025 balance: 10000 + 12 * 4900 = 68800; Mar 31 2026: 68800 + 3 * 4850 = 83350.
    assert (ytd.before_day, ytd.before, ytd.after, ytd.moved) == (
        date(2025, 12, 31),
        D("68800.00"),
        D("83350.00"),
        D("14550.00"),
    )
    assert (ytd.income, ytd.work, ytd.spent, ytd.saved) == (
        D("15000.00"),
        D("15000.00"),
        D("450.00"),
        D("14550.00"),
    )
    assert (ytd.arrived, ytd.other) == (D(0), D("0.00"))
    assert ytd.before is not None
    assert ytd.other is not None
    assert ytd.after - ytd.before == ytd.saved + ytd.arrived + ytd.other
    # YTD savings rate: 14550 / 15000 = 0.97; trailing 12-month rate (Apr 2025..Mar 2026):
    # (9 * 4900 + 3 * 4850) / 60000 = 58650 / 60000 = 0.9775.
    assert (ytd.rate, ytd.rate_salary) == (D("0.97"), D("0.97"))
    assert (ytd.rate_year, ytd.rate_salary_year) == (D("0.9775"), D("0.9775"))
    # Usual month in 2025 was 100 -> scaled by 3 months = 300; spent 450 -> +50.0%.
    assert ytd.categories == (Category(categories.GROUP_FOOD, D("450.00"), D("300.00")),)
    assert ytd.categories[0].against_usual == D("50.0")
    assert not replace(ytd, last=date(2026, 3, 20)).over


def test_ytd_when_history_starts_mid_year_computes_bridge_from_first_day(
    conn: sqlite3.Connection,
) -> None:
    household(conn)
    ytd = recap.run(conn, currency="USD", ytd=True)
    assert ytd is not None
    assert (ytd.ytd, ytd.months, ytd.month, ytd.last, ytd.over) == (
        True,
        9,
        date(2026, 1, 1),
        date(2026, 9, 30),
        True,
    )
    assert (ytd.before_day, ytd.before, ytd.after) == (
        date(2026, 8, 31),
        D("30975.00"),
        D("30847.50"),
    )
    assert (ytd.arrived, ytd.moved, ytd.other) == (D("0"), D("-127.50"), D("22.50"))
    assert (ytd.spent, ytd.saved) == (D("150.00"), D("-150.00"))
    assert ytd.before is not None
    assert ytd.other is not None
    assert ytd.before + ytd.arrived + ytd.income - ytd.spent + ytd.other == ytd.after
    assert ytd.categories == (Category(categories.GROUP_FOOD, D("150.00"), None),)
    assert (ytd.earlier, ytd.later) == (None, None)


def test_ytd_mid_year_with_subsequent_arrivals_reconciles_bridge(
    conn: sqlite3.Connection,
) -> None:
    close(conn, account("migros", "Migros", "CHF", "1000", spent("-100", date(2026, 9, 10))))
    rows = spent("-20", date(2026, 10, 5), account="Revolut CHF")
    close(conn, account("revolut", "Revolut CHF", "CHF", "500", rows, month=OCTOBER), month=OCTOBER)
    ytd = recap.run(conn, currency="CHF", ytd=True)
    assert ytd is not None
    assert (ytd.before_day, ytd.before, ytd.after) == (
        date(2026, 8, 31),
        D("1000.00"),
        D("1380.00"),
    )
    assert (ytd.saved, ytd.arrived, ytd.other) == (D("-120.00"), D("500.00"), D("0.00"))
    assert ytd.before is not None
    assert ytd.other is not None
    assert ytd.before + ytd.arrived + ytd.income - ytd.spent + ytd.other == ytd.after


def test_ytd_when_history_starts_on_jan_1_without_prior_year_dec_31(
    conn: sqlite3.Connection,
) -> None:
    staging.type_balance(
        conn, owner=OWNER, account="Vault", day=date(2026, 1, 1), amount=D("1000"), currency="CHF"
    )
    staging.type_balance(
        conn, owner=OWNER, account="Vault", day=date(2026, 3, 15), amount=D("1250"), currency="CHF"
    )
    ytd = recap.run(conn, currency="CHF", ytd=True)
    assert ytd is not None
    assert (ytd.before_day, ytd.last, ytd.before, ytd.after) == (
        date(2026, 1, 1),
        date(2026, 3, 15),
        D("1000.00"),
        D("1250.00"),
    )
    assert (ytd.arrived, ytd.moved, ytd.other) == (D(0), D("250.00"), D("250.00"))
    assert ytd.before is not None
    assert ytd.other is not None
    assert ytd.before + ytd.arrived + ytd.income - ytd.spent + ytd.other == ytd.after


def test_stock_vesting_is_included_in_recap_income_but_not_salary_denominator(
    conn: sqlite3.Connection,
) -> None:
    rows = (
        spent("5000", date(2026, 9, 25), **SALARY),
        spent("3000", date(2026, 9, 26), kind=Kind.INCOME, category=categories.STOCK_VESTING),
        spent("-1500", date(2026, 9, 10)),
    )
    close(conn, account("migros", "Migros", "CHF", "1000", *rows))
    shown = recap.run(conn, currency="CHF")
    assert shown is not None
    # 6500 saved of 8000 income; cash salary denominator is 5000 (excluding 3000 vest).
    assert (shown.income, shown.work, shown.saved) == (D("8000.00"), D("5000.00"), D("6500.00"))
    assert (shown.rate, shown.rate_salary) == (D("0.8125"), D("1.3"))


def test_ytd_single_day_history_reconciles_zero_move(conn: sqlite3.Connection) -> None:
    staging.type_balance(
        conn, owner=OWNER, account="Vault", day=date(2026, 10, 15), amount=D("2500"), currency="CHF"
    )
    ytd = recap.run(conn, currency="CHF", ytd=True)
    assert ytd is not None
    assert (ytd.before_day, ytd.last, ytd.before, ytd.after) == (
        date(2026, 10, 15),
        date(2026, 10, 15),
        D("2500.00"),
        D("2500.00"),
    )
    assert (ytd.arrived, ytd.moved, ytd.other) == (D(0), D("0.00"), D("0.00"))
    assert ytd.before is not None
    assert ytd.other is not None
    assert ytd.before + ytd.arrived + ytd.income - ytd.spent + ytd.other == ytd.after
    assert (ytd.first_month, ytd.last_month) == (OCTOBER, OCTOBER)


def test_history_month_bounds_scope_to_owner(conn: sqlite3.Connection) -> None:
    close(conn, account("migros", "Migros", "CHF", "1000"), owner="Lukas", month=SEPTEMBER)
    close(
        conn,
        account("migros", "Migros", "CHF", "1000", month=OCTOBER),
        owner="Lukas",
        month=OCTOBER,
    )
    staging.type_balance(
        conn, owner="Anna", account="Vault", day=date(2026, 10, 15), amount=D("500"), currency="CHF"
    )
    everyone = recap.run(conn, currency="CHF")
    lukas = recap.run(conn, owner="Lukas", currency="CHF")
    anna = recap.run(conn, owner="Anna", currency="CHF")
    assert everyone is not None
    assert lukas is not None
    assert anna is not None
    assert (everyone.first_month, everyone.last_month) == (date(2026, 8, 1), OCTOBER)
    assert (lukas.first_month, lukas.last_month) == (date(2026, 8, 1), OCTOBER)
    assert (anna.first_month, anna.last_month) == (OCTOBER, OCTOBER)
