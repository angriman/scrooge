"""What each holding returned: over a range and since bought, realised, unrealised and paid."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from scrooge import categories, costbasis, holding_returns, networth, portfolio
from scrooge.holding_returns import Period, Returns
from scrooge.models import Holding, Kind, OptionContract
from scrooge.performance import instrument_ranges
from scrooge.storage import db, store
from tests.storage.helpers import OCTOBER, OWNER, PARTNER
from tests.test_networth import (
    NOW,
    account,
    bought,
    close,
    day,
    ibkr,
    moved,
    plan,
    price,
    rate,
    spent,
)

D = Decimal
USD = {"account": "IBKR USD", "currency": "USD"}


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, NOW)
    yield connection
    connection.close()


def returned(conn: sqlite3.Connection, currency: str = "USD") -> holding_returns.Found:
    valued = networth.value(conn, None)
    held = portfolio.positions_of(conn, valued, currency)
    return holding_returns.run(conn, valued, held)


def only(found: holding_returns.Found, symbol: str = "WIDG") -> Returns:
    [returns] = [r for (name, _, _), r in found.holdings.items() if name == symbol]
    return returns


def test_shares_in_transit_to_another_account_return_nothing_where_they_left(
    conn: sqlite3.Connection,
) -> None:
    close(conn, plan(moved("-10", day(20), "Stock plan")), ibkr(moved("10", day(22))))
    price(conn, "WIDG", day(10), "50")
    found = returned(conn)
    # 10 of 10.5 WIDG leave the plan on the 20th and arrive at the broker on the 22nd, the
    # price standing still: no position made or lost anything.
    alls = {p.account: r.periods["all"] for p, r in found.positions.items()}
    assert {a: (q.percent, q.amount) if q else None for a, q in alls.items()} == {
        "Stock plan": (D(0), D(0)),
        "IBKR USD": (D(0), D(0)),
    }


def test_a_holding_bought_this_month_has_a_return_since_bought_only(
    conn: sqlite3.Connection,
) -> None:
    close(conn, ibkr(bought("WIDG", "10", "-500", day(10))))
    price(conn, "WIDG", day(10), "50")
    price(conn, "WIDG", day(20), "55")
    returns = only(returned(conn))
    # 500 paid at the start of the 10th, worth 550 from the 20th.
    assert returns.periods == {
        "1m": None,
        "ytd": None,
        "1y": None,
        "all": Period(day(10), D("10.00"), D("50.00")),
    }
    assert (returns.realised, returns.unrealised) == (D(0), D("50.00"))
    assert (returns.dividends, returns.tax) == (D(0), D(0))
    # Nothing sold: nothing could be realised, and it is no sale that realised nothing.
    assert (returns.sold, returns.too_small) == (False, False)


def test_a_partial_sale_and_a_dividend_are_taken_out_of_the_holding(
    conn: sqlite3.Connection,
) -> None:
    rows = (
        bought("WIDG", "10", "-1000", day(10)),
        bought("WIDG", "-4", "480", day(20)),
        spent(
            "12",
            day(25),
            kind=Kind.DIVIDEND,
            category=categories.DIVIDENDS,
            counterparty="WIDG",
            **USD,
        ),
        spent(
            "-2",
            day(25),
            kind=Kind.TAX,
            category=categories.WITHHOLDING_TAX,
            counterparty="WIDG",
            **USD,
        ),
        # Another holding's dividend is not this one's.
        spent(
            "7",
            day(26),
            kind=Kind.DIVIDEND,
            category=categories.DIVIDENDS,
            counterparty="ACME",
            **USD,
        ),
    )
    close(conn, ibkr(*rows))
    for on, close_ in (
        (day(10), "100"),
        (day(20), "120"),
        (day(1, 10), "125"),
        (day(31, 10), "130"),
    ):
        price(conn, "WIDG", on, close_)
    returns = only(returned(conn))
    # 1000 in on the 10th; the 20th returns (720 + 480) / 1000; the 25th takes 10 out of 720;
    # 750 on 1 October, 780 on the 31st: 1.2 x 730/720 x 750/720 x 1.04 = 1.318055...
    since = returns.periods["all"]
    assert since == Period(day(10), D("31.81"), D("270.00"))
    # The past month, from the end of 1 October: 750 to 780.
    assert returns.periods["1m"] == Period(day(2, 10), D("4.00"), D("30.00"))
    assert returns.periods["ytd"] is None
    # 480 for 4 shares that cost 400; 6 at 130 that cost 600; 12 paid, 2 withheld: 270.
    assert (returns.realised, returns.unrealised) == (D("80.00"), D("180.00"))
    assert returns.sold
    assert (returns.dividends, returns.tax) == (D("12.00"), D("-2.00"))


def test_a_split_changes_the_lots_and_not_the_return(conn: sqlite3.Connection) -> None:
    close(
        conn,
        ibkr(bought("WIDG", "10", "-2000", day(3)), bought("WIDG", "-20", "1100", day(20))),
    )
    price(conn, "WIDG", day(9), "200")
    price(conn, "WIDG", day(10), "50.5")
    price(conn, "WIDG", day(20), "55")
    instrument = conn.execute("SELECT id FROM instruments").fetchone()[0]
    store.add_split(conn, instrument, day(10), 4, 1)
    returns = only(returned(conn))
    # 2000 to 2020 on the day of the split, then (1100 + 1100) / 2020: 10% in all.
    assert returns.periods["all"] == Period(day(3), D("10.00"), D("200.00"))
    # 20 of the 40 shares the 10 became, for 1100: half the lots, 1000.
    assert (returns.realised, returns.unrealised) == (D("100.00"), D("100.00"))


def test_a_sale_realises_at_its_own_rate_and_the_lots_at_theirs(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(bought("WIDG", "10", "-1000", day(10)), bought("WIDG", "-5", "500", day(20))),
    )
    price(conn, "WIDG", day(10), "100")
    rate(conn, "USD", day(10), "0.9")
    rate(conn, "USD", day(20), "0.8")
    returns = only(returned(conn, "CHF"))
    # 400 francs for shares that cost 450.
    assert returns.realised == D("-50.00")
    # Through a rate that divides into no exact decimal: 400 / 0.7 - 450 / 0.7.
    rate(conn, "EUR", day(1), "0.7")
    assert only(returned(conn, "EUR")).realised == D("-71.43")


def test_a_holding_in_two_accounts_is_measured_together_and_each_on_its_own(
    conn: sqlite3.Connection,
) -> None:
    close(conn, ibkr(bought("WIDG", "10", "-1000", day(10))))
    close(conn, ibkr(bought("WIDG", "10", "-1100", day(15))), owner=PARTNER)
    price(conn, "WIDG", day(10), "100")
    price(conn, "WIDG", day(15), "110")
    price(conn, "WIDG", day(30), "121")
    found = returned(conn)
    by_owner = {p.owner: r.periods["all"] for p, r in found.positions.items()}
    assert by_owner == {
        OWNER: Period(day(10), D("21.00"), D("210.00")),
        PARTNER: Period(day(15), D("10.00"), D("110.00")),
    }
    # 1000 to 1100, then 2200 on 2100 put in, then 10%: 1.1/1.05 x 1.1.
    assert only(found).periods["all"] == Period(day(10), D("15.24"), D("320.00"))


def test_shares_held_when_the_history_starts_count_from_then_and_realise_nothing_known(
    conn: sqlite3.Connection,
) -> None:
    base = ibkr(bought("WIDG", "-4", "240", day(20)))
    # The statement prints the 6 left at its end, at a close of 60.
    held = (Holding("IBKR USD", "WIDG", "USD", D(6), D(60), D(360), "ETFs"),)
    close(conn, replace(base, extraction=replace(base.extraction, holdings=held)))
    price(conn, "WIDG", day(1), "50")
    price(conn, "WIDG", day(20), "60")
    returns = only(returned(conn))
    # The 10 shares come in at the close of the 1st, 500, and earn from the 2nd; 4 sold for
    # 240 on the 20th and 6 left at 60: (360 + 240) / 500.
    assert returns.periods["all"] == Period(day(2), D("20.00"), D("100.00"))
    assert (returns.realised, returns.unrealised) == (None, None)


def test_shares_moved_in_kind_come_in_at_the_close_of_their_day(
    conn: sqlite3.Connection,
) -> None:
    moved = bought("WIDG", "10", "0", day(15), kind=Kind.TRANSFER, category=categories.OWN_TRANSFER)
    close(conn, ibkr(moved))
    price(conn, "WIDG", day(15), "52")
    price(conn, "WIDG", day(20), "57.2")
    returns = only(returned(conn))
    # They came at the end of the 15th, worth 520: the return counts from the 16th.
    assert returns.periods["all"] == Period(day(16), D("10.00"), D("52.00"))


def test_a_holding_never_worth_a_hundred_francs_is_too_small_for_a_return(
    conn: sqlite3.Connection,
) -> None:
    # 5 shares at 16 dollars, 0.8 francs each: 64 francs, below the floor every day.
    close(conn, ibkr(bought("TINY", "5", "-80", day(10))))
    price(conn, "TINY", day(10), "16")
    price(conn, "TINY", day(20), "18")
    rate(conn, "USD", day(1), "0.8")
    returns = only(returned(conn), "TINY")
    assert set(returns.periods.values()) == {None}
    assert returns.too_small
    assert returns.unrealised == D("10.00")  # the gain is still known
    # One worth more is not too small, even with no range it was held through but since bought.
    close(
        conn,
        ibkr(bought("WIDG", "10", "-500", day(10, 10)), opening="9920", month=OCTOBER),
        month=OCTOBER,
    )
    price(conn, "WIDG", day(10, 10), "50")
    assert not only(returned(conn)).too_small


def test_nothing_held_has_no_returns(conn: sqlite3.Connection) -> None:
    assert returned(conn) == holding_returns.Found()
    series = networth.Series(OWNER, 1, "ETFs", "USD", [D(0), D(0)], instrument_id=1)
    found = instrument_ranges(
        [series], [], [day(1), day(2)], ("1m", "all"), currency="USD", rates={}
    )
    assert found == {"1m": None, "all": None}


def test_short_option_open_close_expiration_and_pre_history_realised(
    conn: sqlite3.Connection,
) -> None:
    short_open = OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20))
    short_part = OptionContract("NQ", date(2026, 10, 16), D(22000), "put", D(20))
    pre_hist = OptionContract("DAX", date(2026, 10, 16), D(23000), "put", D(5))

    rows = (
        # Purely open short option: credit 910, now worth -805 -> unrealised +105, sold=False.
        bought(
            "NQ 16OCT26 21500 P",
            "-1",
            "910",
            day(10),
            price=D("45.5"),
            asset_tab="Options",
            option=short_open,
            position_effect="open",
        ),
        # Short 2 @ 85.5 (+3420), close 1 @ 40.25 (-805) -> realised +905, 1 still open @ 40.25.
        bought(
            "NQ 16OCT26 22000 P",
            "-2",
            "3420",
            day(10),
            price=D("85.5"),
            asset_tab="Options",
            option=short_part,
            position_effect="open",
        ),
        bought(
            "NQ 16OCT26 22000 P",
            "1",
            "-805",
            day(20),
            price=D("40.25"),
            asset_tab="Options",
            option=short_part,
            position_effect="close",
        ),
        # Pre-history short option partially bought to close without opening lot: realised=None.
        bought(
            "DAX 16OCT26 23000 P",
            "1",
            "-100",
            day(18),
            price=D("20"),
            asset_tab="Options",
            option=pre_hist,
            position_effect="close",
        ),
    )
    base = ibkr(*rows)
    held = (
        Holding(
            "IBKR USD",
            "NQ 16OCT26 21500 P",
            "USD",
            D(-1),
            D("40.25"),
            D(-805),
            "Options",
            option=short_open,
        ),
        Holding(
            "IBKR USD",
            "NQ 16OCT26 22000 P",
            "USD",
            D(-1),
            D("40.25"),
            D(-805),
            "Options",
            option=short_part,
        ),
        Holding(
            "IBKR USD",
            "DAX 16OCT26 23000 P",
            "USD",
            D(-1),
            D("15"),
            D(-75),
            "Options",
            option=pre_hist,
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=held)))
    found = returned(conn)

    open_ret = only(found, "NQ 16OCT26 21500 P")
    assert (open_ret.sold, open_ret.realised, open_ret.unrealised) == (False, D(0), D("105.00"))

    part_ret = only(found, "NQ 16OCT26 22000 P")
    assert (part_ret.sold, part_ret.realised, part_ret.unrealised) == (
        True,
        D("905.00"),
        D("905.00"),
    )

    pre_ret = only(found, "DAX 16OCT26 23000 P")
    assert (pre_ret.sold, pre_ret.realised, pre_ret.unrealised) == (True, None, None)


def test_option_worthless_expiration_and_intraday_round_trip_realised(
    conn: sqlite3.Connection,
) -> None:
    opt = OptionContract("ACME", date(2026, 9, 18), D(100), "put", D(100))
    # Same-day short open + close (+200 credit, -50 debit -> +150), plus a second short open
    # that stays open at month end so the holding is in `returned(conn)` for verification.
    rows = (
        bought(
            "ACME 18SEP26 100 P",
            "-1",
            "200",
            day(10),
            price=D("2"),
            asset_tab="Options",
            option=opt,
            position_effect="open",
        ),
        bought(
            "ACME 18SEP26 100 P",
            "1",
            "-50",
            day(10),
            price=D("0.5"),
            asset_tab="Options",
            option=opt,
            position_effect="close",
        ),
        # Second contract opened and expires worthless at 0 (realises full +300 credit).
        bought(
            "ACME 18SEP26 100 P",
            "-1",
            "300",
            day(15),
            price=D("3"),
            asset_tab="Options",
            option=opt,
            position_effect="open",
        ),
        bought(
            "ACME 18SEP26 100 P",
            "1",
            "0",
            day(18),
            price=D("0"),
            asset_tab="Options",
            option=opt,
            position_effect="close",
        ),
        # Re-opened so the instrument is held at period end and appears in `holding_returns`.
        bought(
            "ACME 18SEP26 100 P",
            "-1",
            "250",
            day(25),
            price=D("2.5"),
            asset_tab="Options",
            option=opt,
            position_effect="open",
        ),
    )
    base = ibkr(*rows)
    held = (
        Holding(
            "IBKR USD", "ACME 18SEP26 100 P", "USD", D(-1), D("2"), D(-200), "Options", option=opt
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=held)))
    ret = only(returned(conn), "ACME 18SEP26 100 P")
    assert ret.sold
    assert ret.realised == D("450.00")  # +150 intraday + +300 expired worthless
    assert ret.unrealised == D("50.00")  # 250 credit vs -200 mark


def test_same_day_close_and_flip_to_opposite_side_preserves_quantity_cost_and_pnl(
    conn: sqlite3.Connection,
) -> None:
    opt = OptionContract("ACME", date(2026, 10, 16), D(100), "put", D(100))
    # Unprinted-holdings account (Tastytrade): Day 1 BTO +1 @ 5 (-500),
    # Day 10 STC -1 @ 8 (+800, close) + STO -1 @ 7 (+700, open).
    tt_rows = (
        replace(
            bought(
                "ACME 16OCT26 100 P",
                "1",
                "-500",
                day(1),
                price=D("5"),
                asset_tab="Options",
                option=opt,
                position_effect="open",
                account="Tastytrade",
            ),
            source_ref="tt-bto",
        ),
        replace(
            bought(
                "ACME 16OCT26 100 P",
                "-1",
                "700",
                day(10),
                price=D("7"),
                asset_tab="Options",
                option=opt,
                position_effect="open",
                account="Tastytrade",
            ),
            source_ref="tt-sto",
        ),
        replace(
            bought(
                "ACME 16OCT26 100 P",
                "-1",
                "800",
                day(10),
                price=D("8"),
                asset_tab="Options",
                option=opt,
                position_effect="close",
                account="Tastytrade",
            ),
            source_ref="tt-stc",
        ),
    )
    close(conn, account("tastytrade", "Tastytrade", "USD", "5000", *tt_rows))
    price(conn, "ACME 16OCT26 100 P", day(30), "6", source="manual")

    valued = networth.value(conn, None)
    held = portfolio.positions_of(conn, valued, "USD")
    [pos] = held.positions
    assert (pos.quantity, pos.value_native, pos.cost_native, pos.gain_native) == (
        D(-1),
        D("-600.00"),
        D("-700.00"),
        D("100.00"),
    )
    ret = only(holding_returns.run(conn, valued, held), "ACME 16OCT26 100 P")
    assert (ret.sold, ret.realised, ret.unrealised) == (True, D("300.00"), D("100.00"))

    # Printed-holdings account (IBKR): mirror short-to-long flip on Day 10.
    opt2 = OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20))
    ib_rows = (
        replace(
            bought(
                "NQ 16OCT26 21500 P",
                "-1",
                "800",
                day(1),
                price=D("40"),
                asset_tab="Options",
                option=opt2,
                position_effect="open",
            ),
            source_ref="ib-sto",
        ),
        replace(
            bought(
                "NQ 16OCT26 21500 P",
                "1",
                "-600",
                day(10),
                price=D("30"),
                asset_tab="Options",
                option=opt2,
                position_effect="open",
            ),
            source_ref="ib-bto",
        ),
        replace(
            bought(
                "NQ 16OCT26 21500 P",
                "1",
                "-500",
                day(10),
                price=D("25"),
                asset_tab="Options",
                option=opt2,
                position_effect="close",
            ),
            source_ref="ib-btc",
        ),
    )
    base = ibkr(*ib_rows)
    printed = (
        Holding(
            "IBKR USD", "NQ 16OCT26 21500 P", "USD", D(1), D("35"), D(700), "Options", option=opt2
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)), owner=PARTNER)

    valued_all = networth.value(conn, PARTNER)
    held_all = portfolio.positions_of(conn, valued_all, "USD")
    [ib_pos] = held_all.positions
    assert (ib_pos.quantity, ib_pos.value_native, ib_pos.cost_native, ib_pos.gain_native) == (
        D(1),
        D("700.00"),
        D("600.00"),
        D("100.00"),
    )
    ib_ret = only(holding_returns.run(conn, valued_all, held_all), "NQ 16OCT26 21500 P")
    assert (ib_ret.sold, ib_ret.realised, ib_ret.unrealised) == (True, D("300.00"), D("100.00"))


def test_opening_cost_basis_computes_realised_and_unrealised_gains_with_fx_and_splits(
    conn: sqlite3.Connection,
) -> None:
    # 100 opening ACME at $10,000 ($100/sh), sell 40 at $140 ($5,600), buy 20 at $150 ($3,000)
    # Remaining: 60 opening ($6,000) + 20 bought ($3,000) = $9,000; worth 80 * $160 = $12,800
    base = ibkr(
        bought("ACME", "-40", "5600", day(10), asset_tab="Stocks"),
        bought("ACME", "20", "-3000", day(15), asset_tab="Stocks"),
    )
    printed = (Holding("IBKR USD", "ACME", "USD", D(80), D(160), D(12800), "Stocks"),)
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))
    price(conn, "ACME", day(1), "120")
    price(conn, "ACME", day(10), "140")
    price(conn, "ACME", day(15), "150")
    price(conn, "ACME", day(30), "160")
    rate(conn, "USD", date(2025, 1, 10), "0.70")
    rate(conn, "USD", day(1), "0.80")
    rate(conn, "USD", day(10), "0.85")
    rate(conn, "USD", day(15), "0.90")
    rate(conn, "USD", day(30), "0.95")

    # Static 'position' override leaves realised unknown for pre-history sale
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="ACME",
        amount="9000",
        scope="position",
        now=NOW,
    )
    static_ret = only(returned(conn, "USD"), "ACME")
    assert (static_ret.sold, static_ret.realised, static_ret.unrealised) == (
        True,
        None,
        D("3800.00"),
    )

    # Opening cost basis with date BEFORE valued.days[0]:
    # USD: 40 sold for $5,600 vs $4,000 opening cost -> realised +$1,600; unrealised +$3,800
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="ACME",
        amount="10000",
        scope="opening",
        day=date(2025, 1, 10),
        now=NOW,
    )
    usd_ret = only(returned(conn, "USD"), "ACME")
    assert (usd_ret.sold, usd_ret.realised, usd_ret.unrealised) == (
        True,
        D("1600.00"),
        D("3800.00"),
    )

    # CHF with opening date BEFORE days[0] (rate 0.70):
    # Proceeds: 5600 * 0.85 = 4760 CHF; 40 opening: 4000 * 0.70 = 2800 CHF -> +1960 CHF
    chf_before = only(returned(conn, "CHF"), "ACME")
    assert chf_before.realised == D("1960.00")

    # CHF with opening date INSIDE days (day(1), rate 0.80):
    # 4760 - 4000 * 0.80 = 4760 - 3200 = +1560 CHF
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="ACME",
        amount="10000",
        scope="opening",
        day=day(1),
        now=NOW,
    )
    assert only(returned(conn, "CHF"), "ACME").realised == D("1560.00")

    # CHF with opening date None (uses valuation-day rate 0.95):
    # 4760 - 4000 * 0.95 = 4760 - 3800 = +960 CHF
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="ACME",
        amount="10000",
        scope="opening",
        day=None,
        now=NOW,
    )
    assert only(returned(conn, "CHF"), "ACME").realised == D("960.00")


def test_opening_cost_basis_realised_handles_post_anchor_split_and_short_option(
    conn: sqlite3.Connection,
) -> None:
    # 100 opening -> 2:1 split on day(5) -> 200 shares ($10,000 = $50/sh) -> sell 50 at $70 ($3,500)
    # Realised: 3500 - 2500 = +1000; 150 left cost $7,500, worth $12,000 -> unrealised +4500
    base = ibkr(bought("ACME", "-50", "3500", day(15), asset_tab="Stocks"))
    printed = (Holding("IBKR USD", "ACME", "USD", D(150), D(80), D(12000), "Stocks"),)
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))
    inst_id = conn.execute("SELECT id FROM instruments WHERE symbol = 'ACME'").fetchone()[0]
    store.add_split(conn, inst_id, date(2025, 1, 1), 3, 2)  # pre-anchor: ignored
    store.add_split(conn, inst_id, day(5), 2, 1)  # post-anchor: splits opening lot
    price(conn, "ACME", day(1), "120")
    price(conn, "ACME", day(5), "65")
    price(conn, "ACME", day(15), "70")
    price(conn, "ACME", day(30), "80")
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="ACME",
        amount="10000",
        scope="opening",
        now=NOW,
    )
    ret = only(returned(conn, "USD"), "ACME")
    assert (ret.sold, ret.realised, ret.unrealised) == (True, D("1000.00"), D("4500.00"))

    # Short option opening credit: 2 short contracts opened pre-history for -$2,000 credit,
    # 1 closed for $600 -> realised +400; 1 left at -$500 -> unrealised +500
    opt = OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20))
    opt_base = ibkr(
        bought(
            "NQ 16OCT26 21500 P",
            "1",
            "-600",
            day(10),
            price=D(30),
            asset_tab="Options",
            option=opt,
            position_effect="close",
        )
    )
    opt_printed = (
        Holding(
            "IBKR USD", "NQ 16OCT26 21500 P", "USD", D(-1), D(25), D(-500), "Options", option=opt
        ),
    )
    close(
        conn,
        replace(opt_base, extraction=replace(opt_base.extraction, holdings=opt_printed)),
        owner=PARTNER,
    )
    costbasis.set_cost(
        conn,
        owner=PARTNER,
        account="IBKR USD",
        symbol="NQ 16OCT26 21500 P",
        amount="-2000",
        scope="opening",
        now=NOW,
    )
    opt_ret = only(returned(conn, "USD"), "NQ 16OCT26 21500 P")
    assert (opt_ret.sold, opt_ret.realised, opt_ret.unrealised) == (True, D("400.00"), D("500.00"))
