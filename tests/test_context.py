import sqlite3
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest

from scrooge import categories, context, query, spending
from scrooge.context import Leaf, Merchant, PeriodSummary
from scrooge.models import Kind, Transaction
from scrooge.networth import MissingRateError
from scrooge.storage import db, store
from tests.storage.helpers import CLOSED_AT, OWNER, PARTNER, close, stage_rows, txn

START, END = date(2024, 9, 1), date(2026, 8, 20)  # the last month is not over
SHOP = "KONSUM-1234 ZUERICH"
LANDLORD = "Hans Muster, Beispielweg 8, 5000 Aarau"


def month(n: int, day: int) -> date:
    """The `day` of the `n`th month from START."""
    return date(START.year + (START.month - 1 + n) // 12, (START.month - 1 + n) % 12 + 1, day)


LUKAS = [
    *(
        txn(
            "-1500",
            date=month(n, 1),
            source_ref=f"rent{n}",
            category=categories.RENT,
            counterparty=LANDLORD,
        )
        for n in range(24)
    ),
    *(txn("-100", date=month(n, 5), source_ref=f"food{n}", counterparty=SHOP) for n in range(24)),
    # Another shop, every other month.
    *(
        txn("-40", date=month(n, 7), source_ref=f"coop{n}", counterparty="Coop-7 Bern")
        for n in range(0, 24, 2)
    ),
    *(
        txn(
            "5000",
            date=month(n, 25),
            source_ref=f"pay{n}",
            kind=Kind.INCOME,
            category=categories.SALARY,
        )
        for n in range(23)
    ),
    # A refund from the shop lowers what was spent there.
    txn("20", date=date(2026, 7, 9), source_ref="1", kind=Kind.INCOME, counterparty=SHOP),
    # Paid to the other person, and paid back by her: not income.
    txn(
        "-200",
        date=date(2026, 7, 10),
        source_ref="2",
        category=categories.GIFTS,
        counterparty="Anna Meier",
    ),
    txn(
        "900",
        date=date(2026, 7, 15),
        source_ref="3",
        kind=Kind.INCOME,
        category=categories.REFUNDS,
        counterparty="ANNA MEIER",
    ),
    # Securities are not spending.
    txn(
        "-9920",
        date=date(2026, 7, 3),
        source_ref="4",
        kind=Kind.SECURITY_TRADE,
        category=categories.INVESTMENTS,
    ),
]
LUKAS_USD: list[Transaction] = [
    # Moved in from another account of his: not spent, but the account's own money in.
    txn(
        "1000",
        date=date(2026, 1, 20),
        source_ref="0",
        kind=Kind.TRANSFER,
        category=categories.OWN_TRANSFER,
        account="IBKR USD",
        currency="USD",
        source_file="ibkr.csv",
    ),
    txn(
        "-5",
        date=date(2026, 2, 1),
        source_ref="1",
        kind=Kind.COMMISSION,
        category=categories.FEES,
        counterparty="/ESZ6",
        account="IBKR USD",
        currency="USD",
        source_file="ibkr.csv",
    ),
]
ANNA = [txn("-60", date=date(2026, 7, 12), source_ref="1", counterparty=SHOP)]


@pytest.fixture(scope="module")
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    close(connection, OWNER, (START, END), END, ("migros", LUKAS), ("ibkr", LUKAS_USD))
    close(connection, PARTNER, (date(2026, 7, 1), END), END, ("migros", ANNA))
    store.set_rate(connection, START, "USD", Decimal("0.90"), source="fetched:yahoo")
    store.set_rate(connection, date(2026, 2, 1), "USD", Decimal("0.80"), source="fetched:yahoo")
    yield connection
    connection.close()


def shown(
    conn: sqlite3.Connection, kind: str, name: str, owner: str | None = OWNER
) -> context.Context:
    return context.run(conn, kind, name, owner=owner, currency="CHF")


def amounts(found: context.Context) -> list[Decimal]:
    return [each.amount for each in found.months]


def test_a_category_month_by_month_against_its_usual_month(conn: sqlite3.Connection) -> None:
    found = shown(conn, "category", categories.GROUP_FOOD)
    assert [each.first for each in found.months[:2]] == [date(2024, 9, 1), date(2024, 10, 1)]
    assert found.months[-1].first == date(2026, 8, 1)
    # 140 in the months of both shops, 100 in the others; the refund is taken off July.
    assert amounts(found) == [Decimal(140 if n % 2 == 0 else 100) for n in range(22)] + [
        Decimal(120),
        Decimal(100),
    ]
    assert (found.usual, found.this_month) == (Decimal(110), Decimal(100))
    assert (found.through, found.partial, found.earned) == (END, True, False)
    assert found.merchants == (
        Merchant("KONSUM ZUERICH", Decimal(2380), 25),
        Merchant("Coop Bern", Decimal(480), 12),
    )
    assert (found.transactions, found.total_transactions) == (None, None)
    assert amounts(shown(conn, "category", categories.GROCERIES)) == amounts(found)  # its one leaf


def test_a_category_of_income_is_money_earned(conn: sqlite3.Connection) -> None:
    found = shown(conn, "category", categories.SALARY)
    assert found.earned
    assert amounts(found) == [Decimal(5000)] * 23 + [Decimal(0)]
    assert (found.usual, found.this_month) == (Decimal(5000), Decimal(0))
    assert found.merchants == (Merchant("Migros", Decimal(115000), 23),)  # it names nobody
    # What the other person pays back is not income.
    assert set(amounts(shown(conn, "category", categories.REFUNDS))) == {Decimal(0)}


def test_only_the_largest_merchants_of_a_category_are_listed(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(context, "MERCHANTS", 1)
    found = shown(conn, "category", categories.GROUP_FOOD)
    assert found.merchants == (Merchant("KONSUM ZUERICH", Decimal(2380), 25),)


def test_a_merchant_as_the_cash_flow_names_it(conn: sqlite3.Connection) -> None:
    found = shown(conn, "merchant", "konsum  zuerich")
    assert found.name == "KONSUM ZUERICH"  # as last written
    assert amounts(found) == [Decimal(100)] * 22 + [Decimal(80), Decimal(100)]
    assert (found.usual, found.merchants) == (Decimal(100), None)
    assert found.total_transactions == 25
    assert found.transactions is not None
    assert len(found.transactions) == context.TRANSACTIONS
    assert [(row.date, row.amount, row.owner) for row in found.transactions[:3]] == [
        (date(2026, 8, 5), Decimal(-100), OWNER),
        (date(2026, 7, 9), Decimal(20), OWNER),
        (date(2026, 7, 5), Decimal(-100), OWNER),
    ]
    nobody = shown(conn, "merchant", "Nowhere")
    assert (
        nobody.name,
        set(amounts(nobody)),
        nobody.usual,
        nobody.transactions,
        nobody.total_transactions,
    ) == (
        "Nowhere",
        {Decimal(0)},
        Decimal(0),
        (),
        0,
    )


def test_an_account_is_its_net_flow_each_row_converted_on_its_day(
    conn: sqlite3.Connection,
) -> None:
    found = shown(conn, "account", "IBKR USD")
    assert found.net
    assert not found.earned
    # January 2026: 1000 dollars moved in at 0.90. February's fee of 5 is what the money
    # cost, not money taken out: it is only in the balance.
    assert (amounts(found)[16], amounts(found)[17]) == (Decimal(900), Decimal(0))
    assert sum(amounts(found)) == Decimal(900)
    assert (found.usual, found.merchants) == (Decimal(0), None)
    assert (found.transactions, found.total_transactions) == (None, None)
    assert context.balance(conn, "IBKR USD", owner=OWNER, currency="CHF") == Decimal(796)
    assert context.balance(conn, "Nowhere", owner=OWNER, currency="CHF") is None


def test_an_account_counts_every_row_of_it_in_and_out(conn: sqlite3.Connection) -> None:
    found = shown(conn, "account", "Migros")
    # The salary less the rent and the shops: less in the months of both shops.
    assert amounts(found)[:2] == [Decimal(3360), Decimal(3400)]
    # July 2026: the refund, what went to and came back from Anna; the securities bought stay
    # inside the account, which holds them.
    assert amounts(found)[-2] == Decimal(3360 + 20 - 200 + 900)
    assert amounts(found)[-1] == Decimal(-1600)  # August: no salary yet
    assert found.usual == Decimal(3400)
    assert (found.name, found.this_month) == ("Migros", Decimal(-1600))


def test_only_an_account_is_a_net_flow(conn: sqlite3.Connection) -> None:
    assert not shown(conn, "category", categories.GROUP_FOOD).net
    assert not shown(conn, "merchant", "Coop Bern").net


@pytest.mark.parametrize("owner", [OWNER, None])
@pytest.mark.parametrize("name", ["KONSUM ZUERICH", "Coop Bern", "Anna Meier", "Migros"])
def test_the_transactions_of_a_merchant_add_up_to_what_the_cash_flow_spent_there(
    conn: sqlite3.Connection, name: str, owner: str | None
) -> None:
    first, last = date(2025, 9, 1), date(2026, 7, 31)
    listed = query.run(conn, query.Filter(first=first, last=last, owner=owner, merchant=name))
    flow = spending.run(conn, first=first, last=last, owner=owner, currency="CHF")
    spent = {merchant.name: merchant.spent for merchant in flow.merchants}
    # Migros names the salary and the trade only, which are not spent; Anna Meier was paid by
    # Lukas, which is not spent for both together.
    expected = [("CHF", -spent[name])] if name in spent else []
    assert [(each.currency, each.total) for each in listed.totals] == expected


def test_both_people_need_twelve_months_each_for_a_usual_month(conn: sqlite3.Connection) -> None:
    found = shown(conn, "merchant", "Konsum Zuerich", owner=None)
    assert amounts(found)[-2] == Decimal(140)  # Anna's 60 in July too
    assert found.usual is None
    # Both people's rows of an account of that name, and still no usual month.
    flow = shown(conn, "account", "Migros", owner=None)
    assert amounts(flow)[-2] == amounts(shown(conn, "account", "Migros"))[-2] - 60
    assert flow.usual is None
    both = context.balance(conn, "Migros", currency="CHF")
    alone = context.balance(conn, "Migros", owner=OWNER, currency="CHF")
    assert both is not None
    assert alone is not None
    assert both - alone == Decimal(-60)


def test_a_name_the_database_does_not_have_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(query.QueryError, match="no category named 'Alimentar'"):
        shown(conn, "category", "Alimentar")
    with pytest.raises(query.QueryError, match="no account named 'IBKR USD' of Anna"):
        shown(conn, "account", "IBKR USD", owner=PARTNER)
    with pytest.raises(ValueError, match="'shop' is not one of category, merchant, account"):
        shown(conn, "shop", "Coop")
    with pytest.raises(MissingRateError, match="GBP"):
        context.run(conn, "category", categories.GROUP_FOOD, owner=OWNER, currency="GBP")


def test_an_exchange_nets_to_its_spread_and_trading_stays_inside() -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    # An account holds one currency: an exchange is a row out of one and a row into another.
    francs = {
        "account": "Revolut CHF",
        "source_file": "revolut.csv",
        "category": categories.buy("EUR"),
    }
    euros = francs | {"account": "Revolut EUR", "currency": "EUR", "source_file": "eur.csv"}
    out = [txn("-1000", date=date(2026, 7, 3), source_ref="1", kind=Kind.FX, **francs)]
    rows = [
        txn("1050", date=date(2026, 7, 3), source_ref="2", kind=Kind.FX, **euros),
        # The results of trading stay inside the account.
        txn(
            "-75",
            date=date(2026, 7, 9),
            source_ref="3",
            kind=Kind.TRADING,
            **euros | {"category": categories.TRADING},
        ),
    ]
    july_days = (date(2026, 7, 1), date(2026, 7, 31))
    close(connection, OWNER, july_days, july_days[1], ("revolut", out), ("eur", rows))
    store.set_rate(connection, date(2026, 7, 1), "EUR", Decimal("0.95"), source="fetched:yahoo")

    def july(account: str) -> Decimal:
        found = context.run(connection, "account", account, owner=OWNER, currency="CHF")
        assert found.this_month is not None
        return found.this_month

    assert (july("Revolut CHF"), july("Revolut EUR")) == (Decimal(-1000), Decimal("997.50"))
    # Both together: the spread, 1050 euros at 0.95 for 1000 francs.
    assert july("Revolut CHF") + july("Revolut EUR") == Decimal("-2.50")
    connection.close()


def test_an_account_net_flow_leaves_out_what_its_money_earned_or_cost() -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    broker = {"account": "IBKR CHF", "source_file": "ibkr.csv", "date": date(2026, 7, 10)}
    rows = [
        # Money put in: the only row that counts.
        txn(
            "2000",
            source_ref="1",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
            **broker,
        ),
        # What the money earned or cost is a return, not money put in or taken out.
        txn("40", source_ref="2", kind=Kind.DIVIDEND, category=categories.DIVIDENDS, **broker),
        txn(
            "-6",
            source_ref="3",
            kind=Kind.TAX,
            category=categories.WITHHOLDING_TAX,
            **broker,
        ),
        txn("12", source_ref="4", kind=Kind.INTEREST, category=categories.INTEREST, **broker),
        txn("-3", source_ref="5", kind=Kind.INTEREST, category=categories.INTEREST, **broker),
        txn("-2", source_ref="6", kind=Kind.COMMISSION, category=categories.FEES, **broker),
        # A bill's principal repaid stays inside the account, like the bill bought.
        txn(
            "990",
            source_ref="7",
            kind=Kind.INCOME,
            category=categories.INVESTMENTS,
            **broker,
        ),
    ]
    july_days = (date(2026, 7, 1), date(2026, 7, 31))
    close(connection, OWNER, july_days, july_days[1], ("ibkr", rows))
    found = context.run(connection, "account", "IBKR CHF", owner=OWNER, currency="CHF")
    assert found.this_month == Decimal(2000)
    connection.close()


def test_nothing_committed_has_no_months() -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    found = context.run(connection, "merchant", "Coop", currency="CHF")
    assert (
        found.months,
        found.usual,
        found.this_month,
        found.partial,
        found.earned,
        found.transactions,
        found.total_transactions,
    ) == (
        (),
        None,
        None,
        False,
        False,
        (),
        0,
    )
    as_income = context.run(connection, "merchant", "Coop", currency="CHF", side="income")
    assert (
        as_income.months,
        as_income.usual,
        as_income.earned,
        as_income.transactions,
        as_income.total_transactions,
    ) == ((), None, True, (), 0)
    category = context.run(connection, "category", categories.INTEREST_CHARGED, currency="CHF")
    assert (category.transactions, category.total_transactions) == (None, None)
    connection.close()


def test_income_payer_merchant_context_and_dual_side_disambiguation() -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    span = (date(2025, 7, 1), date(2026, 8, 31))
    rows = [
        *(
            txn(
                "4200",
                date=date(2025 + (6 + n) // 12, (6 + n) % 12 + 1, 25),
                source_ref=f"sal{n}",
                kind=Kind.INCOME,
                category=categories.SALARY,
                counterparty="ACME SWITZERLAND GMBH" if n == 13 else "Acme Switzerland GmbH",
            )
            for n in range(14)
        ),
        # A counterparty with both an expense and an income row.
        txn(
            "-85",
            date=date(2026, 8, 5),
            source_ref="dual_exp",
            kind=Kind.EXPENSE,
            category=categories.GROCERIES,
            counterparty="Hybrid Co",
        ),
        txn(
            "300",
            date=date(2026, 8, 12),
            source_ref="dual_inc",
            kind=Kind.INCOME,
            category=categories.SALARY,
            counterparty="Hybrid Co",
        ),
    ]
    close(connection, OWNER, span, span[1], ("migros", rows))

    # Income-only payer defaults to earned=True and folds whitespace/case, keeping last name.
    payer = context.run(
        connection, "merchant", "acme   switzerland  gmbh", owner=OWNER, currency="CHF"
    )
    assert (payer.earned, payer.name, payer.this_month, payer.usual, payer.merchants) == (
        True,
        "ACME SWITZERLAND GMBH",
        Decimal("4200.00"),
        Decimal("4200.00"),
        None,
    )
    assert payer.total_transactions == 14
    assert payer.transactions is not None
    assert len(payer.transactions) == context.TRANSACTIONS
    assert (payer.transactions[0].date, payer.transactions[0].amount) == (
        date(2026, 8, 25),
        Decimal(4200),
    )
    assert amounts(payer)[-14:] == [Decimal("4200.00")] * 14

    # Explicit side="expenses" on an income-only payer forces spending view (0).
    payer_exp = context.run(
        connection,
        "merchant",
        "ACME SWITZERLAND GMBH",
        owner=OWNER,
        currency="CHF",
        side="expenses",
    )
    assert (
        payer_exp.earned,
        payer_exp.this_month,
        payer_exp.transactions,
        payer_exp.total_transactions,
    ) == (False, Decimal("0.00"), (), 0)

    # Dual-side merchant keeps spending default when side is omitted, and respects explicit side.
    dual_default = context.run(connection, "merchant", "Hybrid Co", owner=OWNER, currency="CHF")
    assert (dual_default.earned, dual_default.this_month, dual_default.total_transactions) == (
        False,
        Decimal("85.00"),
        1,
    )
    assert dual_default.transactions is not None
    assert [(row.date, row.amount) for row in dual_default.transactions] == [
        (date(2026, 8, 5), Decimal(-85))
    ]

    dual_income = context.run(
        connection, "merchant", "Hybrid Co", owner=OWNER, currency="CHF", side="income"
    )
    assert (dual_income.earned, dual_income.this_month, dual_income.total_transactions) == (
        True,
        Decimal("300.00"),
        1,
    )
    assert dual_income.transactions is not None
    assert [(row.date, row.amount) for row in dual_income.transactions] == [
        (date(2026, 8, 12), Decimal(300))
    ]

    dual_expense = context.run(
        connection, "merchant", "Hybrid Co", owner=OWNER, currency="CHF", side="expenses"
    )
    assert (dual_expense.earned, dual_expense.this_month, dual_expense.total_transactions) == (
        False,
        Decimal("85.00"),
        1,
    )

    # Unknown merchant with explicit side="income" returns earned=True and zero months.
    nobody = context.run(
        connection, "merchant", "Nowhere", owner=OWNER, currency="CHF", side="income"
    )
    assert (
        nobody.earned,
        nobody.name,
        set(amounts(nobody)),
        nobody.transactions,
        nobody.total_transactions,
    ) == (
        True,
        "Nowhere",
        {Decimal("0.00")},
        (),
        0,
    )
    connection.close()


def test_side_disambiguates_a_dual_side_category() -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    july = (date(2026, 7, 1), date(2026, 7, 31))
    rows = [
        txn(
            "-75",
            date=date(2026, 7, 4),
            source_ref="1",
            kind=Kind.EXPENSE,
            category=categories.UNSORTED,
            counterparty="Mystery Shop",
        ),
        txn(
            "120",
            date=date(2026, 7, 12),
            source_ref="2",
            kind=Kind.INCOME,
            category=categories.UNSORTED,
            counterparty="Mystery Payer",
        ),
    ]
    close(connection, OWNER, july, july[1], ("migros", rows))

    # Default keeps existing income-side precedence for keys present on both sides.
    default = context.run(connection, "category", categories.UNSORTED, owner=OWNER, currency="CHF")
    assert (default.earned, default.this_month) == (True, Decimal("120.00"))

    as_expense = context.run(
        connection, "category", categories.UNSORTED, owner=OWNER, currency="CHF", side="expenses"
    )
    assert (as_expense.earned, as_expense.this_month) == (False, Decimal("75.00"))
    assert as_expense.merchants == (Merchant("Mystery Shop", Decimal("75.00"), 1),)

    as_income = context.run(
        connection, "category", categories.UNSORTED, owner=OWNER, currency="CHF", side="income"
    )
    assert (as_income.earned, as_income.this_month) == (True, Decimal("120.00"))
    assert as_income.merchants == (Merchant("Mystery Payer", Decimal("120.00"), 1),)

    with pytest.raises(ValueError, match="'transfers' is not one of expenses, income"):
        context.run(
            connection,
            "category",
            categories.UNSORTED,
            owner=OWNER,
            currency="CHF",
            side="transfers",
        )
    connection.close()


def test_merchant_transactions_respect_household_scope_cap_and_ordering(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Household scope includes partner rows and excludes inter-person transfers.
    household = shown(conn, "merchant", "Konsum Zuerich", owner=None)
    assert household.total_transactions == 26
    assert household.transactions is not None
    assert [(row.date, row.amount, row.owner) for row in household.transactions[:3]] == [
        (date(2026, 8, 5), Decimal(-100), OWNER),
        (date(2026, 7, 12), Decimal(-60), PARTNER),
        (date(2026, 7, 9), Decimal(20), OWNER),
    ]

    partner_single = shown(conn, "merchant", "Anna Meier", owner=OWNER)
    assert partner_single.total_transactions == 1
    assert partner_single.transactions is not None
    assert partner_single.transactions[0].amount == Decimal(-200)

    partner_household = shown(conn, "merchant", "Anna Meier", owner=None)
    assert (partner_household.transactions, partner_household.total_transactions) == ((), 0)

    monkeypatch.setattr(context, "TRANSACTIONS", 3)
    capped = shown(conn, "merchant", "Konsum Zuerich", owner=OWNER)
    assert capped.total_transactions == 25
    assert capped.transactions is not None
    assert len(capped.transactions) == 3


def test_merchant_transactions_exclude_staged_and_break_same_day_ties() -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    july = (date(2026, 7, 1), date(2026, 7, 31))
    committed = [
        txn(
            "-10",
            date=date(2026, 7, 10),
            booking_date=date(2026, 7, 11),
            source_ref="earlier_booking",
            counterparty="Corner Cafe",
        ),
        txn(
            "-20",
            date=date(2026, 7, 10),
            booking_date=date(2026, 7, 12),
            source_ref="later_booking",
            counterparty="Corner Cafe",
        ),
    ]
    close(connection, OWNER, july, july[1], ("migros", committed))
    # Stage a newer August row without committing it: must not appear in context transactions.
    staged = txn(
        "-99",
        date=date(2026, 8, 2),
        booking_date=date(2026, 8, 2),
        source_ref="staged_aug",
        counterparty="Corner Cafe",
        source_file="migros_aug.csv",
    )
    stage_rows(
        connection,
        OWNER,
        (date(2026, 8, 1), date(2026, 8, 31)),
        ("migros", [staged]),
        opening="-30",
    )

    found = context.run(connection, "merchant", "Corner Cafe", owner=OWNER, currency="CHF")
    assert found.total_transactions == 2
    assert found.transactions is not None
    assert [(row.date, row.booking_date, row.amount) for row in found.transactions] == [
        (date(2026, 7, 10), date(2026, 7, 12), Decimal(-20)),
        (date(2026, 7, 10), date(2026, 7, 11), Decimal(-10)),
    ]
    connection.close()


def test_scoped_category_returns_period_summary_leaves_payees_and_sorted_transactions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    span = (date(2024, 1, 1), date(2026, 8, 20))
    rows: list[Transaction] = []
    for yr in (2024, 2025, 2026):
        last_m = 8 if yr == 2026 else 12
        for m in range(1, last_m + 1):
            rent = "-1600" if yr == 2026 else "-1500"
            rows.append(
                txn(
                    rent,
                    date=date(yr, m, 1),
                    source_ref=f"rent_{yr}_{m}",
                    category=categories.RENT,
                    counterparty=LANDLORD,
                )
            )
            rows.append(
                txn(
                    "-120",
                    date=date(yr, m, 10),
                    source_ref=f"util_{yr}_{m}",
                    category=categories.UTILITIES,
                    counterparty="EWZ Strom",
                )
            )
    # One-off 2024 household expense outside 2026 YTD, plus a USD household purchase in 2026.
    rows.append(
        txn(
            "-2000",
            date=date(2024, 6, 15),
            source_ref="old_sofa",
            category=categories.HOUSEHOLD,
            counterparty="Old Furniture",
        )
    )
    rows.append(
        txn(
            "-500",
            date=date(2026, 5, 12),
            source_ref="usd_lamp",
            category=categories.HOUSEHOLD,
            counterparty="US Home Store",
            account="Revolut USD",
            currency="USD",
            source_file="rev_usd.tsv",
        )
    )
    rows.append(
        txn(
            "-450",
            date=date(2026, 5, 14),
            source_ref="chf_chair",
            category=categories.HOUSEHOLD,
            counterparty="Swiss Home Store",
        )
    )
    # Self-leaf category (Eating out) and same-key group with sibling (Gifts -> Gifts + Donations).
    rows.append(
        txn(
            "-80",
            date=date(2026, 4, 3),
            source_ref="dinner",
            category=categories.EATING_OUT,
            counterparty="Bistro Central",
        )
    )
    rows.append(
        txn(
            "-90",
            date=date(2026, 4, 4),
            source_ref="gift1",
            category=categories.GIFTS,
            counterparty="Bookshop",
        )
    )
    rows.append(
        txn(
            "-50",
            date=date(2026, 4, 5),
            source_ref="don1",
            category=categories.DONATIONS,
            counterparty="Red Cross",
        )
    )
    migros = [r for r in rows if r.account == "Migros"]
    rev = [r for r in rows if r.account == "Revolut USD"]
    close(connection, OWNER, span, span[1], ("migros", migros), ("revolut", rev))
    store.set_rate(connection, date(2024, 1, 1), "USD", Decimal("0.80"), source="fetched:yahoo")

    ytd = context.run(
        connection,
        "category",
        categories.GROUP_HOME,
        owner=OWNER,
        currency="CHF",
        first=date(2026, 1, 1),
        sort="largest",
    )
    # 8 * 1600 (12800) + 8 * 120 (960) + 500*0.80 (400) + 450 = 14610 across 18 rows.
    # Prior year 2025-01-01..2025-08-20: 8 * (1500 + 120) = 12960. Usual (2025 median): 1620.
    assert ytd.range_first == date(2026, 1, 1)
    assert ytd.range_last == date(2026, 8, 20)
    assert ytd.period == PeriodSummary(
        first=date(2026, 1, 1),
        last=date(2026, 8, 20),
        total=Decimal("14610.00"),
        count=18,
        monthly=Decimal("1826.25"),
        usual=Decimal("1620.00"),
        year_before=Decimal("12960.00"),
    )
    assert ytd.leaves == (
        Leaf(categories.RENT, 8, Decimal("12800.00")),
        Leaf(categories.UTILITIES, 8, Decimal("960.00")),
        Leaf(categories.HOUSEHOLD, 2, Decimal("850.00")),
    )
    # Period merchants exclude 2024's "Old Furniture".
    assert [m.name for m in ytd.merchants or ()] == [
        "Hans Muster",
        "EWZ Strom",
        "Swiss Home Store",
        "US Home Store",
    ]
    assert ytd.total_transactions == 18
    assert ytd.transactions is not None
    assert len(ytd.transactions) == 18
    # Largest sort: 8 rents (1600 CHF, newest first), 450 CHF, -500 USD (= 400 CHF), then 120 CHF.
    assert [(r.date, r.amount, r.currency) for r in ytd.transactions[:11]] == [
        *((date(2026, m, 1), Decimal(-1600), "CHF") for m in range(8, 0, -1)),
        (date(2026, 5, 14), Decimal(-450), "CHF"),
        (date(2026, 5, 12), Decimal(-500), "USD"),
        (date(2026, 8, 10), Decimal(-120), "CHF"),
    ]

    # Latest sort orders strictly by date DESC.
    ytd_latest = context.run(
        connection,
        "category",
        categories.GROUP_HOME,
        owner=OWNER,
        currency="CHF",
        first=date(2026, 1, 1),
        sort="latest",
    )
    assert ytd_latest.transactions is not None
    assert [(r.date, r.amount) for r in ytd_latest.transactions[:3]] == [
        (date(2026, 8, 10), Decimal(-120)),
        (date(2026, 8, 1), Decimal(-1600)),
        (date(2026, 7, 10), Decimal(-120)),
    ]

    # Cap at PERIOD_TRANSACTIONS (with boundary tie handling).
    monkeypatch.setattr(context, "PERIOD_TRANSACTIONS", 3)
    capped = context.run(
        connection,
        "category",
        categories.GROUP_HOME,
        owner=OWNER,
        currency="CHF",
        first=date(2026, 1, 1),
        sort="largest",
    )
    assert capped.total_transactions == 18
    assert capped.transactions is not None
    assert [(r.date, r.amount) for r in capped.transactions] == [
        (date(2026, 8, 1), Decimal(-1600)),
        (date(2026, 7, 1), Decimal(-1600)),
        (date(2026, 6, 1), Decimal(-1600)),
    ]

    # Single self-leaf category omits leaves; leaf Rent omits leaves; multi-leaf Gifts keeps both.
    eating = context.run(
        connection,
        "category",
        categories.EATING_OUT,
        owner=OWNER,
        currency="CHF",
        first=date(2026, 1, 1),
    )
    assert eating.leaves is None
    rent_only = context.run(
        connection,
        "category",
        categories.RENT,
        owner=OWNER,
        currency="CHF",
        first=date(2026, 1, 1),
    )
    assert rent_only.leaves is None
    gifts = context.run(
        connection,
        "category",
        categories.GROUP_GIFTS,
        owner=OWNER,
        currency="CHF",
        first=date(2026, 1, 1),
    )
    assert gifts.leaves == (
        Leaf(categories.GIFTS, 1, Decimal("90.00")),
        Leaf(categories.DONATIONS, 1, Decimal("50.00")),
    )
    connection.close()


def test_scoped_merchant_fixes_all_time_count_mismatch_and_anchors_older_years() -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    # 56-month history: Jan 2022 through Aug 20, 2026 (partial final month).
    span = (date(2022, 1, 1), date(2026, 8, 20))
    rows: list[Transaction] = []
    for yr in range(2022, 2027):
        last_m = 8 if yr == 2026 else 12
        for m in range(1, last_m + 1):
            amount = f"-{100 + (yr - 2022) * 10}"
            rows.append(
                txn(
                    amount,
                    date=date(yr, m, 5),
                    source_ref=f"shop_{yr}_{m}",
                    counterparty=SHOP,
                )
            )
    close(connection, OWNER, span, span[1], ("migros", rows))

    # Scoped to 2023: only the 12 rows of 2023 (not all 56), chart anchored to 2022-07..2024-06.
    y2023 = context.run(
        connection,
        "merchant",
        "konsum zuerich",
        owner=OWNER,
        currency="CHF",
        first=date(2023, 1, 1),
        last=date(2023, 12, 31),
        sort="largest",
    )
    assert y2023.name == "KONSUM ZUERICH"
    assert y2023.total_transactions == 12
    assert y2023.transactions is not None
    assert len(y2023.transactions) == 12
    assert all(r.date.year == 2023 for r in y2023.transactions)
    assert y2023.period == PeriodSummary(
        first=date(2023, 1, 1),
        last=date(2023, 12, 31),
        total=Decimal("1320.00"),
        count=12,
        monthly=Decimal("110.00"),
        usual=Decimal("100.00"),
        year_before=Decimal("1200.00"),
    )
    assert len(y2023.months) == 24
    assert (y2023.months[0].first, y2023.months[-1].first) == (date(2022, 7, 1), date(2024, 6, 1))
    assert y2023.partial is False  # completed past month, never dashed

    # Earliest year (2022): chart clamps to earliest month 2022-01..2023-12 (no empty left pad).
    y2022 = context.run(
        connection,
        "merchant",
        "konsum zuerich",
        owner=OWNER,
        currency="CHF",
        first=date(2022, 1, 1),
        last=date(2022, 12, 31),
    )
    assert (y2022.months[0].first, y2022.months[-1].first) == (date(2022, 1, 1), date(2023, 12, 1))
    assert y2022.period is not None
    assert (y2022.period.usual, y2022.period.year_before) == (None, None)

    # All (> 24 months): expands chart to full 56-month span and keeps partial=True on Aug 2026.
    all_span = context.run(
        connection,
        "merchant",
        "konsum zuerich",
        owner=OWNER,
        currency="CHF",
        first=date(2022, 1, 1),
    )
    assert len(all_span.months) == 56
    assert (all_span.months[0].first, all_span.months[-1].first) == (
        date(2022, 1, 1),
        date(2026, 8, 1),
    )
    assert all_span.partial is True
    assert all_span.total_transactions == 56
    assert all_span.transactions is not None
    assert len(all_span.transactions) == context.PERIOD_TRANSACTIONS

    # Spans outside history stay non-inverted with zero totals and preserve canonical name.
    before = context.run(
        connection,
        "merchant",
        "konsum zuerich",
        owner=OWNER,
        currency="CHF",
        last=date(2020, 6, 30),
    )
    assert (before.name, before.range_first, before.range_last, before.total_transactions) == (
        "KONSUM ZUERICH",
        date(2020, 6, 30),
        date(2020, 6, 30),
        0,
    )
    assert before.period is not None
    assert before.period.total == Decimal("0.00")

    after = context.run(
        connection,
        "merchant",
        "konsum zuerich",
        owner=OWNER,
        currency="CHF",
        first=date(2028, 1, 1),
    )
    assert (after.range_first, after.range_last, after.total_transactions) == (
        date(2028, 1, 1),
        date(2028, 1, 1),
        0,
    )

    # Scoped account anchors chart without failing or emitting category-only period fields.
    acct = context.run(
        connection,
        "account",
        "Migros",
        owner=OWNER,
        currency="CHF",
        first=date(2023, 1, 1),
        last=date(2023, 12, 31),
    )
    assert (acct.months[0].first, acct.months[-1].first, acct.period, acct.leaves) == (
        date(2022, 7, 1),
        date(2024, 6, 1),
        None,
        None,
    )
    connection.close()


def test_dual_side_flag_excludes_investing_and_validates_sort_and_range() -> None:
    connection = db.connect(":memory:")
    db.migrate(connection, CLOSED_AT)
    july = (date(2026, 7, 1), date(2026, 7, 31))
    rows = [
        txn(
            "-40",
            date=date(2026, 7, 3),
            source_ref="u1",
            kind=Kind.EXPENSE,
            category=categories.UNSORTED,
            counterparty="Unsorted Shop",
        ),
        txn(
            "95",
            date=date(2026, 7, 4),
            source_ref="u2",
            kind=Kind.INCOME,
            category=categories.UNSORTED,
            counterparty="Unsorted Payer",
        ),
        txn(
            "-30",
            date=date(2026, 7, 5),
            source_ref="t1",
            kind=Kind.TRADING,
            category=categories.TRADING,
            counterparty="IBKR",
        ),
        txn(
            "110",
            date=date(2026, 7, 6),
            source_ref="t2",
            kind=Kind.TRADING,
            category=categories.TRADING,
            counterparty="IBKR",
        ),
    ]
    close(connection, OWNER, july, july[1], ("migros", rows))

    unsorted_exp = context.run(
        connection,
        "category",
        categories.UNSORTED,
        owner=OWNER,
        currency="CHF",
        side="expenses",
        first=july[0],
        last=july[1],
    )
    assert unsorted_exp.dual_side is True
    assert unsorted_exp.period is not None
    assert unsorted_exp.period.total == Decimal("40.00")
    assert unsorted_exp.transactions is not None
    assert [r.amount for r in unsorted_exp.transactions] == [Decimal(-40)]

    unsorted_inc = context.run(
        connection,
        "category",
        categories.UNSORTED,
        owner=OWNER,
        currency="CHF",
        side="income",
        first=july[0],
        last=july[1],
    )
    assert unsorted_inc.dual_side is True
    assert unsorted_inc.period is not None
    assert unsorted_inc.period.total == Decimal("95.00")
    assert unsorted_inc.transactions is not None
    assert [r.amount for r in unsorted_inc.transactions] == [Decimal(95)]

    # Trading is investing: dual_side is False and income counts both gains and losses net (+80).
    trading = context.run(
        connection,
        "category",
        categories.TRADING,
        owner=OWNER,
        currency="CHF",
        side="income",
        first=july[0],
        last=july[1],
    )
    assert trading.dual_side is False
    assert trading.period is not None
    assert trading.period.total == Decimal("80.00")
    assert trading.total_transactions == 2

    with pytest.raises(ValueError, match="'smallest' is not one of latest, largest"):
        context.run(connection, "category", categories.UNSORTED, sort="smallest")
    with pytest.raises(ValueError, match="'from' must not be after 'to'"):
        context.run(
            connection,
            "category",
            categories.UNSORTED,
            first=date(2026, 8, 1),
            last=date(2026, 7, 1),
        )
    connection.close()
