"""The first page's figures: net worth on the last day, its parts, and the largest holdings."""

import sqlite3
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest

from scrooge import networth, overview, portfolio, query
from scrooge.models import Kind
from scrooge.networth import BILLS, CARD, CASH, ETFS, FROZEN, LIQUID, STOCKS, MissingRateError
from scrooge.overview import CashPart, Change, Holding, Overview, Part, Rest
from scrooge.storage import db
from tests.storage.helpers import OWNER, PARTNER
from tests.test_networth import (
    DEPOSIT,
    NOW,
    account,
    bill,
    bought,
    close,
    day,
    deposit_and_pensions,
    ibkr,
    price,
    rate,
    spent,
)
from tests.test_portfolio import family, type_shares

D = Decimal
HUNDRED = D("100.00")


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, NOW)
    yield connection
    connection.close()


def household(conn: sqlite3.Connection) -> None:
    """September 2026 for both; a dollar and a euro are 0.80 francs.

    Lukas has a bank account, a card he owes 120 francs on, and a broker with an ETF, a share
    and a bill; Anna holds the same ETF at two brokers.
    """
    debit = spent("-300", day(5), kind=Kind.INTERNAL, category="")
    payment = spent("300", day(6), account="Swisscard", kind=Kind.INTERNAL, category="")
    purchase = spent("-120", day(12), account="Swisscard")
    close(
        conn,
        account("migros", "Migros", "CHF", "1000", debit),
        account("swisscard", "Swisscard", "CHF", "-300", payment, purchase),
        ibkr(
            bought("WIDG", "10", "-500", day(15)),
            bought("GADG", "3", "-900", day(16), asset_tab="Stocks"),
            bill("10000", "-9850", day(15)),
            opening="20000",
        ),
    )
    close(
        conn,
        ibkr(bought("WIDG", "7", "-350", day(10))),
        account(
            "revolut",
            "Revolut USD",
            "USD",
            "100",
            bought("WIDG", "1", "-50", day(10), account="Revolut USD"),
        ),
        owner=PARTNER,
    )
    conn.execute("UPDATE instruments SET name = 'Widget Index Fund' WHERE symbol = 'WIDG'")
    price(conn, "WIDG", day(30), "50")
    price(conn, "GADG", day(30), "300")
    rate(conn, "USD", day(1), "0.8")
    rate(conn, "EUR", day(1), "0.8")


def test_nothing_committed_is_nothing_to_show(conn: sqlite3.Connection) -> None:
    shown = overview.run(conn, currency="CHF")
    assert shown == Overview(
        "CHF", None, D(0), (), (), (), (), (), None, Part("", D(0), None), shown.worth
    )
    assert shown.worth == networth.NetWorth("CHF", (), (), ())


def test_a_person_with_only_typed_figures_has_an_overview(conn: sqlite3.Connection) -> None:
    close(conn, account("migros", "Migros", "CHF", "1000"))
    type_shares(conn, PARTNER)
    shown = overview.run(conn, owner=PARTNER, currency="CHF")
    assert (shown.total, shown.through) == (D("27.00"), day(1))
    assert overview.run(conn, currency="CHF").through == day(1)


def test_when_nobody_has_statements_the_typed_figures_are_the_overview(
    conn: sqlite3.Connection,
) -> None:
    type_shares(conn, OWNER)
    shown = overview.run(conn, currency="CHF")
    assert (shown.total, shown.through) == (D("27.00"), day(1))


def test_an_unknown_person_is_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(query.QueryError, match="Nobody"):
        overview.run(conn, owner="Nobody")


def test_a_currency_without_a_rate_is_refused(conn: sqlite3.Connection) -> None:
    close(conn, account("migros", "Migros", "CHF", "1000"))
    with pytest.raises(MissingRateError, match="EUR"):
        overview.run(conn)


def test_everyone_s_net_worth_is_cut_by_kind_by_person_and_by_holding(
    conn: sqlite3.Connection,
) -> None:
    household(conn)
    shown = overview.run(conn, currency="USD")
    assert (shown.currency, shown.day, shown.total) == ("USD", day(30), D("30847.50"))
    # In the order the chart stacks them; each with what it was 30 days and a year before.
    assert shown.assets == (
        Part(CASH, D("19325.00"), D("62.65"), (D("31350.00"), None)),
        Part(BILLS, D("9872.50"), D("32.00"), (D("0.00"), None)),
        Part(ETFS, D("900.00"), D("2.92"), (D("0.00"), None)),
        Part(STOCKS, D("900.00"), D("2.92"), (D("0.00"), None)),
        Part(CARD, D("-150.00"), D("-0.49"), (D("-375.00"), None)),  # owed: a negative share
    )
    assert shown.people == (
        Part(PARTNER, D("10100.00"), D("32.74"), (D("10100.00"), None)),
        Part(OWNER, D("20747.50"), D("67.26"), (D("20875.00"), None)),
    )
    assert shown.top == (
        Holding(
            "912797ZZ1",
            "",
            BILLS,
            D("9872.50"),
            D("32.00"),
            currency="USD",
            type="bill",
            maturity=date(2026, 12, 24),
        ),
        Holding(
            "GADG", "", STOCKS, D("900.00"), D("2.92"), currency="USD", type="stock"
        ),  # worth the same: by symbol
        # Lukas's ten and Anna's eight at two brokers: one row
        Holding(
            "WIDG", "Widget Index Fund", ETFS, D("900.00"), D("2.92"), currency="USD", type="etf"
        ),
    )
    assert shown.rest is None
    assert shown.securities == Part("Securities", D("11672.50"), D("37.84"))
    # The ring: what is held without the card, shares of its 30,997.50 that add up to 100.
    assert shown.held == (
        Part(CASH, D("19325.00"), D("62.35")),
        Part(BILLS, D("9872.50"), D("31.85")),
        Part(ETFS, D("900.00"), D("2.90")),
        Part(STOCKS, D("900.00"), D("2.90")),
    )


def test_net_worth_is_set_against_what_it_was_as_far_back_as_the_history_goes(
    conn: sqlite3.Connection,
) -> None:
    household(conn)
    month, year = overview.run(conn, currency="USD").changes
    # On 31 August: 1000 francs, 300 owed on the card, and 30,100 dollars at the brokers.
    assert month == Change(30, D("30975.00"), D("-127.50"), D("-0.41"))
    assert year == Change(365, None, None, None)


def test_one_person_is_not_cut_by_person(conn: sqlite3.Connection) -> None:
    household(conn)
    hers = overview.run(conn, owner=PARTNER, currency="CHF")
    assert hers.total == D("8080.00")
    assert hers.people == ()
    assert hers.assets == (
        Part(CASH, D("7760.00"), D("96.04"), (D("8080.00"), None)),
        Part(ETFS, D("320.00"), D("3.96"), (D("0.00"), None)),
    )
    assert hers.top == (
        Holding(
            "WIDG", "Widget Index Fund", ETFS, D("320.00"), D("3.96"), currency="USD", type="etf"
        ),
    )


def test_everyone_is_not_cut_by_person_when_they_are_one(conn: sqlite3.Connection) -> None:
    close(conn, account("migros", "Migros", "CHF", "1000"))
    shown = overview.run(conn, currency="CHF")
    assert shown.people == ()
    assert shown.assets == (Part(CASH, D("1000.00"), HUNDRED, (D("1000.00"), None)),)
    assert (shown.top, shown.rest) == ((), None)
    assert shown.securities == Part("Securities", D(0), D("0.00"))


def test_the_holdings_beyond_the_largest_are_one_line(conn: sqlite3.Connection) -> None:
    household(conn)
    shown = overview.run(conn, currency="USD", top=1)
    assert [holding.symbol for holding in shown.top] == ["912797ZZ1"]
    assert shown.rest == Rest(2, D("1800.00"), D("5.84"))
    assert overview.run(conn, currency="USD", top=3).rest is None
    assert overview.TOP == 10


def test_holdings_below_one_percent_are_folded_into_rest_without_crowding_larger_positions(
    conn: sqlite3.Connection,
) -> None:
    # Total net worth = 10,000 USD:
    # BIG (+2000, +20%), TINY_POS (+50, +0.5%), TINY_NEG (-40, -0.4%), BIG_NEG (-200, -2.0%).
    close(
        conn,
        ibkr(
            bought("BIG", "20", "-2000", day(15)),
            bought("TINY_POS", "1", "-50", day(15), asset_tab="Stocks"),
            bought("TINY_NEG", "-1", "40", day(15), asset_tab="Stocks"),
            bought("BIG_NEG", "-2", "200", day(15), asset_tab="Stocks"),
            opening="10000",
        ),
    )
    price(conn, "BIG", day(30), "100")
    price(conn, "TINY_POS", day(30), "50")
    price(conn, "TINY_NEG", day(30), "40")
    price(conn, "BIG_NEG", day(30), "100")
    shown = overview.run(conn, currency="USD", top=2)
    assert shown.total == D("10000.00")
    # Sub-1% rows do not crowd out BIG_NEG (-2.00%) even when top=2.
    assert [(h.symbol, h.value, h.share) for h in shown.top] == [
        ("BIG", D("2000.00"), D("20.00")),
        ("BIG_NEG", D("-200.00"), D("-2.00")),
    ]
    assert shown.rest == Rest(2, D("10.00"), D("0.10"))
    assert sum(h.value for h in shown.top) + shown.rest.value == shown.securities.value
    assert sum(h.share or 0 for h in shown.top) + (shown.rest.share or 0) == shown.securities.share


def test_holdings_fall_back_when_every_holding_is_below_one_percent(
    conn: sqlite3.Connection,
) -> None:
    # Total net worth = 10,000 USD; both holdings are <1% (+0.60% and +0.30%).
    close(
        conn,
        ibkr(
            bought("SMAL", "1", "-60", day(15)),
            bought("TINY", "1", "-30", day(15), asset_tab="Stocks"),
            opening="10000",
        ),
    )
    price(conn, "SMAL", day(30), "60")
    price(conn, "TINY", day(30), "30")
    shown = overview.run(conn, currency="USD")
    assert [(h.symbol, h.share) for h in shown.top] == [
        ("SMAL", D("0.60")),
        ("TINY", D("0.30")),
    ]
    assert shown.rest is None
    # Top limit still applies on the all-<1% fallback.
    capped = overview.run(conn, currency="USD", top=1)
    assert [h.symbol for h in capped.top] == ["SMAL"]
    assert capped.rest == Rest(1, D("30.00"), D("0.30"))


def test_what_is_worth_nothing_on_the_last_day_is_not_listed(conn: sqlite3.Connection) -> None:
    close(
        conn,
        ibkr(bought("WIDG", "10", "-500", day(15)), bought("WIDG", "-10", "520", day(20))),
    )
    shown = overview.run(conn, currency="USD")
    assert [(part.name, part.value) for part in shown.assets] == [(CASH, D("10020.00"))]
    assert shown.held == (Part(CASH, D("10020.00"), HUNDRED),)
    assert shown.top == ()


def test_a_net_worth_that_is_not_above_zero_has_no_shares_and_no_percent(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        account(
            "swisscard", "Swisscard", "CHF", "-300", spent("-120", day(12), account="Swisscard")
        ),
        ibkr(bought("WIDG", "2", "-100", day(15)), opening="100"),
    )
    rate(conn, "USD", day(1), "0.8")
    shown = overview.run(conn, currency="USD")
    assert shown.total == D("-425.00")
    assert shown.assets == (
        Part(ETFS, D("100.00"), None, (D("0.00"), None)),
        Part(CARD, D("-525.00"), None, (D("-375.00"), None)),
    )
    # What is held is above zero whatever is owed: it has its shares.
    assert shown.held == (Part(ETFS, D("100.00"), HUNDRED),)
    assert shown.top == (Holding("WIDG", "", ETFS, D("100.00"), None, currency="USD", type="etf"),)
    assert shown.securities == Part("Securities", D("100.00"), None)
    assert overview.run(conn, currency="USD", top=0).rest == Rest(1, D("100.00"), None)
    # 31 August: 300 francs owed and 100 dollars, less than nothing to take a percent of.
    assert shown.changes[0] == Change(30, D("-275.00"), D("-150.00"), None)


def assert_share(share: Decimal | None, value: Decimal, whole: Decimal) -> None:
    """`share` is `value` in percent of `whole`, to the cent: shared out so that the parts add
    up to 100, so a part may be a cent off its own rounding but never more."""
    assert share is not None
    assert abs(share - value * 100 / whole) <= D("0.01")


def test_the_shares_are_worked_out_by_hand_and_add_up_to_a_hundred(
    conn: sqlite3.Connection,
) -> None:
    """Figures from the fixture's own prices: ETFs 18 WIDG at 50 and 20 BOLT at 25, stocks 3
    GADG at 301.3 and 20 SPRK at 20.07, the bill 9,872.50, and what is left in cash."""
    family(conn)
    shown = overview.run(conn, currency="USD", top=1)
    etfs, stocks, bills = D(18 * 50 + 20 * 25), D("3") * D("301.3") + 20 * D("20.07"), D("9872.50")
    cash = D("1000") / D("0.8317") + D(8150) + D(9700)  # Migros in francs, then both IBKRs
    total = (cash + bills + etfs + stocks).quantize(D("0.01"))
    assert (etfs, stocks) == (D(1400), D("1305.30"))
    assert total == shown.total == D("31630.16")
    # Each over 31,630.16, to two places, adding up to exactly 100.
    assert [(p.name, p.share) for p in shown.assets] == [
        (CASH, D("60.23")),  # 19052.36 / 31630.16 = 0.60233
        (BILLS, D("31.21")),  # 9872.50 / 31630.16 = 0.31213
        (ETFS, D("4.43")),  # 1400 / 31630.16 = 0.04426
        (STOCKS, D("4.13")),  # 1305.30 / 31630.16 = 0.04127
    ]
    assert sum(p.share or 0 for p in shown.assets) == HUNDRED
    # Nothing is owed: what is held is all of it, with the same shares.
    assert [(p.name, p.share) for p in shown.held] == [(p.name, p.share) for p in shown.assets]
    assert [(p.name, p.value, p.share) for p in shown.people] == [
        (PARTNER, D("10100.00"), D("31.93")),  # 10100 / 31630.16 = 0.31931
        (OWNER, D("21530.16"), D("68.07")),  # 21530.16 / 31630.16 = 0.68069
    ]
    assert shown.securities.share == D("39.77")  # (9872.50 + 1400 + 1305.30) / 31630.16
    # The same shares in francs: every line moves by the one rate.
    in_francs = overview.run(conn, currency="CHF")
    assert [p.share for p in in_francs.assets] == [p.share for p in shown.assets]


@pytest.mark.parametrize("owner", [None, OWNER, PARTNER])
@pytest.mark.parametrize("currency", ["EUR", "CHF", "USD"])
def test_the_figures_are_those_of_net_worth_and_of_the_holdings_page(
    conn: sqlite3.Connection, owner: str | None, currency: str
) -> None:
    family(conn)
    shown = overview.run(conn, owner=owner, currency=currency, top=1)
    worth = networth.run(conn, owner=owner, currency=currency)
    held = portfolio.run(conn, owner=owner, currency=currency)
    assert (shown.day, shown.total) == (worth.days[-1], worth.total[-1])
    assert sum(part.value for part in shown.assets) == shown.total
    assert sum(part.share or 0 for part in shown.assets) == HUNDRED
    assert [part.name for part in shown.assets] == [
        asset for asset in networth.STACK if asset in worth.by("asset")
    ]
    positive = [part for part in shown.assets if part.value > 0]
    assert [(part.name, part.value) for part in shown.held] == [
        (part.name, part.value) for part in positive
    ]
    held_total = sum((part.value for part in positive), D(0))
    for part in shown.held:
        assert part.then == ()
        assert_share(part.share, part.value, held_total)
    assert sum(part.share or 0 for part in shown.held) == HUNDRED
    for part in shown.assets:
        assert_share(part.share, part.value, shown.total)
    assert shown.worth == worth
    if owner is None:
        assert sum(part.value for part in shown.people) == shown.total
        assert sum(part.share or 0 for part in shown.people) == HUNDRED
        for person in shown.people:
            assert_share(person.share, person.value, shown.total)
    rest = shown.rest or Rest(0, D(0), D(0))
    assert (shown.rest is None) == (owner == PARTNER)  # she holds one instrument only
    listed = sum(holding.value for holding in shown.top) + rest.value
    assert listed == shown.securities.value == held.total
    shares = sum(holding.share or 0 for holding in shown.top) + (rest.share or 0)
    assert shares == shown.securities.share
    assert_share(shown.securities.share, held.total, shown.total)
    for holding in shown.top:
        assert_share(holding.share, holding.value, shown.total)
    assert len(shown.top) + rest.count == len({p.symbol for p in held.positions})


def test_liquidity_cuts_net_worth_into_liquid_and_frozen_in_order(
    conn: sqlite3.Connection,
) -> None:
    deposit_and_pensions(conn)
    shown = overview.run(conn, currency="CHF", frozen=(DEPOSIT,))
    assert [part.name for part in shown.liquidity] == [LIQUID, FROZEN]
    liquid, frozen = shown.liquidity
    assert (liquid.value, frozen.value) == (D("1890.55"), D("23500.00"))
    assert sum(part.share or 0 for part in shown.liquidity) == HUNDRED
    assert [part.name for part in overview.positive(shown.liquidity)] == [LIQUID, FROZEN]
    assert sum(part.share or 0 for part in overview.positive(shown.liquidity)) == HUNDRED
    # Without `frozen` configured, the rent deposit stays liquid and only pensions are frozen.
    unfrozen = overview.run(conn, currency="CHF")
    assert [(p.name, p.value) for p in unfrozen.liquidity] == [
        (LIQUID, D("4890.55")),
        (FROZEN, D("20500.00")),
    ]


def test_cash_breaks_down_cash_by_native_currency_largest_first(
    conn: sqlite3.Connection,
) -> None:
    # CHF (1200) > USD (1000 * 0.8 = 800 CHF) > EUR (500 * 0.9 = 450 CHF);
    # GBP balances cancel to zero and are omitted; card & pillar 3a are not counted as cash.
    close(
        conn,
        account("migros", "Migros CHF", "CHF", "1000"),
        account("migros", "Savings CHF", "CHF", "200"),
        account("revolut", "Revolut USD", "USD", "1000"),
        account("revolut", "Revolut EUR", "EUR", "500"),
        account("revolut", "Revolut GBP A", "GBP", "250"),
        account("revolut", "Revolut GBP B", "GBP", "-250"),
        account("swisscard", "Swisscard", "CHF", "-300"),
        account("finpension", "Pillar 3a", "CHF", "500"),
    )
    rate(conn, "USD", day(1), "0.8")
    rate(conn, "EUR", day(1), "0.9")
    rate(conn, "GBP", day(1), "1.1")
    shown = overview.run(conn, currency="CHF")
    assert shown.cash == (
        CashPart("CHF", D("1200.00"), D("1200.00"), D("48.98")),
        CashPart("USD", D("1000.00"), D("800.00"), D("32.65")),
        CashPart("EUR", D("500.00"), D("450.00"), D("18.37")),
    )
    assert sum(part.share or 0 for part in shown.cash) == HUNDRED


def test_cash_handles_negative_and_empty_cash_balances(conn: sqlite3.Connection) -> None:
    # Only securities (no cash accounts): cash breakdown is empty.
    type_shares(conn, OWNER)
    assert overview.run(conn, currency="CHF").cash == ()

    # Mixed positive EUR (+100 -> 90 CHF) and larger negative USD (-500 -> -400 CHF):
    # total cash is negative so shares are None, and positive currency sorts first.
    close(
        conn,
        account("revolut", "Revolut EUR", "EUR", "100"),
        account("revolut", "Revolut USD", "USD", "-500"),
    )
    rate(conn, "EUR", day(1), "0.9")
    rate(conn, "USD", day(1), "0.8")
    shown = overview.run(conn, currency="CHF")
    assert shown.cash == (
        CashPart("EUR", D("100.00"), D("90.00"), None),
        CashPart("USD", D("-500.00"), D("-400.00"), None),
    )


def test_cash_omits_sub_cent_native_balances(conn: sqlite3.Connection) -> None:
    close(
        conn,
        account("migros", "Migros CHF", "CHF", "1000"),
        account("revolut", "Revolut EUR", "EUR", "0.004"),
        account("revolut", "Revolut USD", "USD", "-0.004"),
    )
    rate(conn, "EUR", day(1), "0.9")
    rate(conn, "USD", day(1), "0.8")
    shown = overview.run(conn, currency="CHF")
    assert shown.cash == (CashPart("CHF", D("1000.00"), D("1000.00"), HUNDRED),)


def test_cash_handles_all_negative_balances(conn: sqlite3.Connection) -> None:
    close(
        conn,
        account("revolut", "Revolut EUR", "EUR", "-50"),
        account("revolut", "Revolut USD", "USD", "-200"),
    )
    rate(conn, "EUR", day(1), "0.9")
    rate(conn, "USD", day(1), "0.8")
    shown = overview.run(conn, currency="CHF")
    assert shown.cash == (
        CashPart("EUR", D("-50.00"), D("-45.00"), None),
        CashPart("USD", D("-200.00"), D("-160.00"), None),
    )
