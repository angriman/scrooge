"""What the investments returned over a range, and how much of the change was money put in."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

import pytest

from scrooge import categories, performance
from scrooge.models import Holding, Kind, Transaction
from scrooge.performance import (
    Point,
    base_day,
    measure,
    money_weighted,
    range_bounds,
    sampled,
    time_weighted,
    time_weighted_series,
    twr_and_series,
)
from scrooge.storage import db
from tests.storage.helpers import AUGUST, OWNER, PARTNER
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


def values(*amounts: int) -> list[Decimal]:
    return [D(amount) for amount in amounts]


# ---------------------------------------------------------------------- rates of return


FIRST = date(2026, 9, 1)  # the first day of the ranges below, `values[1]`


def measured(worth: list[Decimal], flows: list[Decimal]) -> performance.Measured:
    return measure(worth, flows, FIRST)


def test_without_flows_the_time_weighted_return_is_the_simple_return() -> None:
    worth = values(1000, 1100, 1045, 1210)
    assert time_weighted(worth, values(0, 0, 0, 0)) == (D("0.21"), 1)
    found = measured(worth, values(0, 0, 0, 0))
    assert (found.net_flows, found.gain, found.twr, found.since) == (D(0), D(210), D("21.00"), None)


def test_a_deposit_comes_at_the_start_of_its_day_and_earns_from_then() -> None:
    # 10% on the first day; 1000 put in, 2200 out of 2100 on the second; 5% on the third.
    worth, flows = values(1000, 1100, 2200, 2310), values(0, 0, 1000, 0)
    found = measured(worth, flows)
    assert (found.start, found.end, found.net_flows) == (D(1000), D(2310), D(1000))
    assert found.gain == D(310)
    assert found.twr == D("21.00")  # 1.1 x 22/21 x 1.05
    # 310 on 1000 for three days and on 1000 more for two: less than 21% over the range,
    # more than 310 on the 2000 there was at the end.
    assert found.mwr is not None
    assert not found.a_year
    assert D("15.5") < found.mwr < D(21)


def test_a_withdrawal_goes_at_the_end_of_its_day_and_earns_that_day() -> None:
    # 20% on the first day; 600 taken out on a day nothing moves; 10% on the third.
    found = measured(values(1000, 1200, 600, 660), values(0, 0, -600, 0))
    assert (found.net_flows, found.gain, found.twr) == (D(-600), D(260), D("32.00"))
    # A quarter taken out on a day that loses 2%: the day returns -2%, not more.
    assert time_weighted(values(1000, 730), values(0, -250)) == (D("-0.02"), 1)


def test_a_holding_moved_out_whole_returns_what_its_day_did() -> None:
    # 100 shares at 50 and 30 cents of cash; moved out in kind at the next close of 49, the
    # cents stay behind and earn nothing.
    worth = [D("5000.30"), D("0.30"), D("0.30")]
    found = measured(worth, [D(0), D(-4900), D(0)])
    assert (found.net_flows, found.gain) == (D(-4900), D(-100))
    assert found.twr == D("-2.00")


def test_money_coming_in_later_does_not_hide_what_was_made_before() -> None:
    found = measured(values(5000, 6500, 606500), values(0, 0, 600000))
    assert found.twr == D("30.00")


def test_a_range_that_starts_with_nothing_counts_from_the_first_money_put_in() -> None:
    found = measured(values(0, 0, 1000, 1100), values(0, 0, 1000, 0))
    assert (found.start, found.net_flows, found.gain) == (D(0), D(1000), D(100))
    assert (found.twr, found.since) == (D("10.00"), date(2026, 9, 2))
    assert time_weighted(values(0, 0, 0), values(0, 0, 0)) is None
    nothing = measured(values(0, 0), values(0, 0))
    assert nothing == performance.Measured(D(0), D(0), D(0), None, None)


def test_a_day_that_starts_with_less_than_nothing_is_no_day_of_return() -> None:
    # 1000 owed, 1500 put in: the 500 left grows by 10%.
    assert time_weighted(values(-1000, 500, 550), values(0, 1500, 0)) == (D("0.1"), 1)


def test_what_is_made_before_any_money_is_put_in_is_no_return() -> None:
    # A bill bought before the deposit that pays for it: a few cents a day on nothing, then
    # 1000 put in that earns 5%.
    worth = [D(0), D(2), D(4), D(1002), D("1052.10")]
    flows = values(0, 0, 0, 998, 0)
    found = measured(worth, flows)
    assert (found.twr, found.since) == (D("5.00"), date(2026, 9, 3))
    assert found.gain == D("54.10")


def test_a_day_on_next_to_nothing_or_ending_below_nothing_is_no_day_of_return() -> None:
    # All but 5 taken out on a day nothing moves; then a late dividend of 50 lands on them:
    # +1000% on 5 francs says nothing of the investments.
    found = measured(values(1000, 1100, 5, 55), values(0, 0, -1095, 0))
    assert (found.twr, found.gain) == (D("10.00"), D(150))
    # Below the floor of the day, which the currency asked for sets: with a floor of 1 the
    # dividend's day counts, 1.1 x 11.
    assert time_weighted(
        values(1000, 1100, 5, 55), values(0, 0, -1095, 0), floor=values(0, 1, 1, 1)
    ) == (D("11.1"), 1)
    # Losing more than there was: money put in is missing, not a return of -300%.
    assert time_weighted(values(1000, 1100, -2200), values(0, 0, 0)) == (D("0.1"), 1)


def test_what_comes_in_at_the_close_comes_at_the_end_of_its_day() -> None:
    # 1000 of shares gain 5% on the day 50,000 of shares come in, valued at that day's close.
    worth, flows = values(1000, 51050), values(0, 50000)
    found = measure(worth, flows, FIRST, late=flows)
    assert (found.twr, found.gain) == (D("5.00"), D(50))
    # The same 50,000 in cash, at the start of the day, would have earned the day as well.
    assert measured(worth, flows).twr == D("0.10")
    # 5% in a day, over the day: the money-weighted return agrees.
    assert found.mwr == D("5.00")


def test_the_money_weighted_return_is_over_the_range_until_it_lasts_a_year() -> None:
    # 3% over 30 days stays 3%: a year at that pace would read as 43%.
    month = measured([D(1000), *[D(1000)] * 29, D(1030)], [D(0)] * 31)
    assert (month.mwr, month.a_year) == (D("3.00"), False)
    year = measured([D(1000), *[D(1000)] * 364, D(1100)], [D(0)] * 366)
    assert (year.mwr, year.a_year) == (D("10.00"), True)


@pytest.mark.parametrize(
    ("dated", "rate"),
    [
        ([(0, -1000), (365, 1100)], "0.1"),
        ([(0, -1000), (365, 500)], "-0.5"),
        # 1000 for two years and 1000 for one, both at 10%: 1210 + 1100.
        ([(0, -1000), (365, -1000), (730, 2310)], "0.1"),
        # Money taken out halfway: 1000 grows to 1100, 550 leaves, 550 grows to 605.
        ([(0, -1000), (365, 550), (730, 605)], "0.1"),
    ],
)
def test_the_money_weighted_return_converges_on_the_rate_a_year(
    dated: list[tuple[int, int]], rate: str
) -> None:
    found = money_weighted([(days, D(amount)) for days, amount in dated], 365)
    assert found is not None
    assert abs(found - D(rate)) < D("1e-9")


@pytest.mark.parametrize(
    "dated",
    [
        [],
        [(0, 0), (365, 0)],
        [(0, 1000), (365, 100)],  # only money out: no rate makes it nothing
        [(0, -1000), (0, 1000)],  # no time passes
        [(0, -1000), (1, 2000)],  # doubled in a day: more than a billion times a year
    ],
)
def test_without_a_rate_to_find_the_money_weighted_return_is_none(
    dated: list[tuple[int, int]],
) -> None:
    assert money_weighted([(days, D(amount)) for days, amount in dated]) is None


def test_a_range_starts_so_many_days_back_and_never_before_the_history() -> None:
    first, last = date(2025, 3, 1), date(2026, 9, 30)
    assert base_day("1m", first, last) == date(2026, 8, 31)
    assert base_day("6m", first, last) == date(2026, 3, 31)
    assert base_day("1y", first, last) == date(2025, 9, 30)
    assert base_day("ytd", first, last) == date(2025, 12, 31)
    assert base_day("all", first, last) == date(2025, 2, 28)
    assert base_day("ytd", date(2026, 5, 1), last) == date(2026, 4, 30)
    assert base_day("2025", date(2024, 6, 1), last) == date(2024, 12, 31)
    assert base_day("2025", first, last) == date(2025, 2, 28)
    assert range_bounds("6m", first, last) == (date(2026, 3, 31), last)
    assert range_bounds("2025", date(2024, 6, 1), last) == (date(2024, 12, 31), date(2025, 12, 31))
    assert range_bounds("2025", first, last) == (date(2025, 2, 28), date(2025, 12, 31))
    assert range_bounds("2024", first, last) is None
    assert range_bounds("2027", first, last) is None


def test_a_long_range_is_drawn_one_point_a_week_up_to_its_last_day() -> None:
    first = date(2025, 1, 1)
    points = [Point(first + timedelta(days=n), D(n), D(0)) for n in range(500)]
    weekly = sampled(points)
    assert weekly[0] == points[0]
    assert weekly[-1] == points[-1]
    assert {(b.day - a.day).days for a, b in pairwise(weekly[1:])} == {7}
    assert sampled(points[:30]) == tuple(points[:30])


# ---------------------------------------------------------------------------- accounts


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, NOW)
    yield connection
    connection.close()


def deposit(amount: str, on: date, **fields: object) -> Transaction:
    fields.setdefault("account", "IBKR USD")
    fields.setdefault("currency", "USD")
    return spent(amount, on, kind=Kind.TRANSFER, category=categories.OWN_TRANSFER, **fields)


def test_money_put_in_is_set_apart_from_what_the_investments_made(
    conn: sqlite3.Connection,
) -> None:
    rows = (
        deposit("5000", day(10)),
        bought("WIDG", "10", "-500", day(15)),
        spent(
            "20",
            day(20),
            account="IBKR USD",
            currency="USD",
            kind=Kind.DIVIDEND,
            category=categories.DIVIDENDS,
        ),
    )
    close(
        conn,
        ibkr(*rows),
        account("migros", "Migros", "CHF", "1000", spent("-200", day(12))),
        account("finpension", "Pillar 3a", "CHF", "3000"),
    )
    price(conn, "WIDG", day(15), "50")
    price(conn, "WIDG", day(25), "55")
    shown = performance.run(conn, currency="USD", range_="all")
    assert (shown.first, shown.last) == (day(31, 8), day(30))
    totals = shown.totals
    assert totals is not None
    # The 10000 the account opens with on the eve of its statement, and the 5000 deposited.
    assert (totals.start, totals.net_flows, totals.end) == (D(0), D(15000), D("15070.00"))
    assert totals.gain == D("70.00")  # the dividend and the rise of the shares
    assert totals.twr == D("0.47")  # 15070 / 15000
    assert totals.mwr is not None
    assert totals.mwr > 0
    # Neither the bank account nor the pension fund is an investment account.
    assert [(row.owner, row.name, row.accounts) for row in shown.holders] == [
        (OWNER, "IBKR", ("IBKR USD",))
    ]
    assert shown.points[0] == Point(day(30, 8), D(0), D(0), twr=D("0.00"))
    assert shown.points[1] == Point(day(31, 8), D("10000.00"), D("10000.00"), twr=D("0.00"))
    assert shown.points[-1] == Point(day(30), D("15070.00"), D("15000.00"), twr=D("0.47"))
    assert (shown.missing, shown.left_out) == ((), ())


def test_a_range_starts_from_what_was_held_on_the_day_before_it(
    conn: sqlite3.Connection,
) -> None:
    close(conn, ibkr(deposit("5000", day(10)), bought("WIDG", "100", "-5000", day(10))))
    price(conn, "WIDG", day(10), "50")
    price(conn, "WIDG", day(30), "60")
    price(conn, "WIDG", day(31, 10), "66")
    shown = performance.run(conn, currency="USD", range_="1m")
    assert (shown.first, shown.last) == (day(2, 10), day(31, 10))  # 30 days back
    totals = shown.totals
    assert totals is not None
    assert (totals.start, totals.end, totals.net_flows) == (D(16000), D(16600), D(0))
    assert totals.twr == D("3.75")


def test_shares_vested_as_salary_are_money_put_in_and_a_bill_repaid_is_not(
    conn: sqlite3.Connection,
) -> None:
    plan = {"account": "IBKR USD", "currency": "USD"}
    rows = (
        spent("1000", day(5), kind=Kind.INCOME, category=categories.SALARY, **plan),
        bought("ACME", "10", "-1000", day(5), asset_tab="Stocks"),
        spent("990", day(8), kind=Kind.INCOME, category=categories.INVESTMENTS, **plan),
        spent("-30", day(9), kind=Kind.COMMISSION, category=categories.FEES, **plan),
    )
    close(conn, ibkr(*rows, opening="0"))
    price(conn, "ACME", day(5), "100")
    shown = performance.run(conn, currency="USD", range_="all")
    assert shown.totals is not None
    assert shown.totals.net_flows == D(1000)
    assert shown.totals.gain == D(960)  # what came back from the bill, less the commission


def test_shares_moved_in_kind_are_money_put_in_at_the_close_of_their_day(
    conn: sqlite3.Connection,
) -> None:
    moved = bought("WIDG", "10", "0", day(15), kind=Kind.TRANSFER, category=categories.OWN_TRANSFER)
    close(conn, ibkr(moved, opening="0"))
    price(conn, "WIDG", day(15), "52")
    price(conn, "WIDG", day(20), "57.2")
    shown = performance.run(conn, currency="USD", range_="all")
    assert shown.totals is not None
    assert (shown.totals.net_flows, shown.totals.gain) == (D(520), D(52))
    assert shown.totals.twr == D("10.00")


def test_shares_in_transit_between_own_accounts_are_no_flow_and_no_return(
    conn: sqlite3.Connection,
) -> None:
    # 10 of 10.5 WIDG leave the plan on the 20th and arrive at the broker on the 22nd; the
    # price stands still, so nothing is made; only the opening cash came in from outside.
    close(conn, plan(moved("-10", day(20), "Stock plan")), ibkr(moved("10", day(22))))
    price(conn, "WIDG", day(10), "50")
    shown = performance.run(conn, currency="USD", range_="all")
    assert shown.totals is not None
    assert (shown.totals.net_flows, shown.totals.gain, shown.totals.twr) == (D(11000), D(0), D(0))


def test_shares_moved_in_on_a_day_they_rise_do_not_hide_what_the_others_made(
    conn: sqlite3.Connection,
) -> None:
    # 10 WIDG held from the 10th; 1000 more moved in on the 20th, when WIDG rises 5%.
    rows = (
        bought("WIDG", "10", "-1000", day(10)),
        bought("WIDG", "1000", "0", day(20), kind=Kind.TRANSFER, category=categories.OWN_TRANSFER),
    )
    close(conn, ibkr(*rows, opening="1000"))
    price(conn, "WIDG", day(10), "100")
    price(conn, "WIDG", day(20), "105")
    shown = performance.run(conn, currency="USD", range_="all")
    assert shown.totals is not None
    assert (shown.totals.net_flows, shown.totals.gain) == (D(106000), D(50))
    assert shown.totals.twr == D("5.00")


def test_the_shares_an_account_comes_into_view_with_come_at_the_close(
    conn: sqlite3.Connection,
) -> None:
    close(conn, account("revolut", "Revolut USD", "USD", "100", month=AUGUST), month=AUGUST)
    base = ibkr()
    held = (Holding("IBKR USD", "WIDG", "USD", D(10), D(55), D(550), "ETFs"),)
    close(conn, replace(base, extraction=replace(base.extraction, holdings=held)))
    price(conn, "WIDG", day(1), "55")
    price(conn, "WIDG", day(2), "60.5")
    shown = performance.run(conn, currency="USD", range_="all")
    assert shown.totals is not None
    # The cash on the eve of the statement, the shares at the close of its first day; the
    # statement's own close of 55 on its last day takes back the rise between.
    assert (shown.totals.net_flows, shown.totals.gain) == (D(10550), D(0))
    assert shown.totals.twr == D("0.00")
    points = {point.day: point for point in shown.points}
    assert points[day(2)].value - points[day(2)].invested == D(55)


def test_every_currency_leaves_out_the_same_days(conn: sqlite3.Connection) -> None:
    # An account emptied but for 5 francs, on which a late dividend of 50 lands.
    plan = {"account": "Tastytrade", "currency": "CHF"}
    rows = (
        deposit("-995", day(10), **plan),
        spent("50", day(20), kind=Kind.DIVIDEND, category=categories.DIVIDENDS, **plan),
    )
    close(conn, account("tastytrade", "Tastytrade", "CHF", "1000", *rows))
    rate(conn, "JPY", day(1), "0.0055")  # 5 francs are 909 yen
    francs = performance.run(conn, currency="CHF", range_="all").totals
    yen = performance.run(conn, currency="JPY", range_="all").totals
    assert francs is not None
    assert yen is not None
    assert (francs.twr, yen.twr) == (D("0.00"), D("0.00"))


def test_a_broker_s_accounts_in_each_currency_are_one_and_an_exchange_moves_nothing(
    conn: sqlite3.Connection,
) -> None:
    fx = {"kind": Kind.FX, "category": categories.OWN_TRANSFER}
    close(
        conn,
        ibkr(spent("-1000", day(10), account="IBKR USD", currency="USD", **fx)),
        account(
            "ibkr",
            "IBKR CHF",
            "CHF",
            "0",
            spent("900", day(10), account="IBKR CHF", currency="CHF", **fx),
        ),
    )
    rate(conn, "USD", day(1), "0.9")
    shown = performance.run(conn, currency="CHF", range_="all")
    assert [(row.name, row.accounts) for row in shown.holders] == [
        ("IBKR", ("IBKR CHF", "IBKR USD"))
    ]
    assert shown.totals is not None
    assert (shown.totals.net_flows, shown.totals.gain) == (D(9000), D(0))


def test_a_currency_without_a_rate_leaves_its_accounts_out_and_not_the_others(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(),
        account("tastytrade", "Tastytrade", "CHF", "2000"),
    )
    shown = performance.run(conn, currency="CHF", range_="all")
    assert shown.missing == ("no exchange rate is stored for USD",)
    assert shown.left_out == (f"IBKR ({OWNER})",)
    assert [row.name for row in shown.holders] == ["Tastytrade"]
    nothing = performance.run(conn, currency="EUR", range_="all")
    assert (nothing.totals, nothing.holders, nothing.points) == (None, (), ())
    assert len(nothing.left_out) == 2


def test_each_person_and_both_together(conn: sqlite3.Connection) -> None:
    close(conn, ibkr())
    close(conn, ibkr(opening="500", month=AUGUST), owner=PARTNER, month=AUGUST)
    close(conn, ibkr(opening="500"), owner=PARTNER)
    both = performance.run(conn, currency="USD", range_="all")
    assert [(row.owner, row.measured.end) for row in both.holders] == [
        (PARTNER, D("500.00")),
        (OWNER, D("10000.00")),
    ]
    assert both.totals is not None
    assert both.totals.end == D("10500.00")
    alone = performance.run(conn, owner=PARTNER, currency="USD", range_="all")
    assert [row.owner for row in alone.holders] == [PARTNER]


def test_money_one_person_gives_the_other_moves_nothing_for_both_together(
    conn: sqlite3.Connection,
) -> None:
    close(conn, ibkr(deposit("-1000", day(10)), bought("WIDG", "10", "-500", day(15))))
    close(conn, ibkr(opening="500", month=AUGUST), owner=PARTNER, month=AUGUST)
    close(conn, ibkr(deposit("1000", day(10)), opening="500"), owner=PARTNER)
    price(conn, "WIDG", day(15), "50")
    price(conn, "WIDG", day(25), "55")
    both = performance.run(conn, currency="USD", range_="1m")
    assert both.totals is not None
    assert (both.totals.start, both.totals.net_flows, both.totals.gain) == (
        D("10500.00"),
        D("0.00"),
        D("50.00"),
    )
    assert both.totals.twr == D("0.48")  # 50 on 10500
    assert [(row.owner, row.measured.net_flows) for row in both.holders] == [
        (PARTNER, D("1000.00")),
        (OWNER, D("-1000.00")),
    ]
    alone = performance.run(conn, owner=OWNER, currency="USD", range_="1m")
    assert alone.totals is not None
    assert (alone.totals.net_flows, alone.totals.gain) == (D("-1000.00"), D("50.00"))
    assert alone.totals.twr == D("0.56")  # the 1000 leaves at the end of its day: 50 on 9000


def test_without_investment_accounts_there_is_nothing_to_measure(
    conn: sqlite3.Connection,
) -> None:
    assert performance.run(conn) == performance.Performance("EUR", "ytd", None, None, None, (), ())
    close(conn, account("migros", "Migros", "CHF", "1000"))
    assert performance.run(conn, currency="CHF").holders == ()


def test_calendar_year_range_slices_both_ends_and_handles_out_of_history(
    conn: sqlite3.Connection,
) -> None:
    jul_2025 = date(2025, 7, 1)
    close(
        conn,
        ibkr(bought("WIDG", "10", "-500", date(2025, 7, 15)), month=jul_2025),
        month=jul_2025,
    )
    close(conn, ibkr(opening="9500", month=date(2026, 9, 1)), month=date(2026, 9, 1))
    price(conn, "WIDG", date(2025, 7, 15), "50")
    price(conn, "WIDG", date(2025, 12, 31), "60")
    price(conn, "WIDG", date(2026, 9, 30), "80")

    y2025 = performance.run(conn, currency="USD", range_="2025")
    assert (y2025.first, y2025.last) == (date(2025, 6, 30), date(2025, 12, 31))
    assert (y2025.history_first, y2025.history_last) == (date(2025, 6, 30), date(2026, 9, 30))
    assert y2025.totals is not None
    # Gain in 2025 stops at Dec 31 (10 shares * (60 - 50) = 100), not Sep 2026 (300).
    assert y2025.totals.gain == D("100.00")
    assert y2025.points[-1].day == date(2025, 12, 31)

    y2024 = performance.run(conn, currency="USD", range_="2024")
    assert (y2024.first, y2024.last, y2024.totals, y2024.points) == (None, None, None, ())
    assert (y2024.history_first, y2024.history_last) == (date(2025, 6, 30), date(2026, 9, 30))


def test_time_weighted_series_links_daily_returns_handles_late_start_and_skips() -> None:
    # Constant value and simple multi-day returns match time_weighted().
    assert time_weighted_series(values(1000, 1000, 1000), values(0, 0, 0)) == (
        D("0.00"),
        D("0.00"),
        D("0.00"),
    )
    worth = values(1000, 1100, 2200, 2310)
    flows = values(0, 0, 1000, 0)
    assert time_weighted_series(worth, flows) == (D("0.00"), D("10.00"), D("15.24"), D("21.00"))
    # Shares arriving at the close earn nothing on arrival day.
    assert time_weighted_series(values(1000, 51050), values(0, 50000), late=values(0, 50000)) == (
        D("0.00"),
        D("5.00"),
    )
    # Delayed TWR start: None before `since - 1`, 0.00 at `since - 1`, then linked returns.
    assert time_weighted_series(values(0, 0, 1000, 1100), values(0, 0, 1000, 0)) == (
        None,
        D("0.00"),
        D("0.00"),
        D("10.00"),
    )
    # Skipped day after start carries forward the cumulative return.
    assert time_weighted_series(values(1000, 1100, 5, 55), values(0, 0, -1095, 0)) == (
        D("0.00"),
        D("10.00"),
        D("10.00"),
        D("10.00"),
    )
    # Below floor throughout: all None.
    assert time_weighted_series(values(0, 50, 50), values(0, 50, 0)) == (None, None, None)


def test_sampled_preserves_cumulative_twr_and_benchmark_returns_over_long_range() -> None:
    first = date(2025, 1, 1)
    points = [
        Point(
            first + timedelta(days=n),
            D(1000 + n),
            D(1000),
            (D(1000 + 2 * n),),
            D(n) / D(10),
            (D(n) / D(5),),
        )
        for n in range(450)
    ]
    weekly = sampled(points)
    assert weekly[0] == points[0]
    assert weekly[-1] == points[-1]
    assert weekly[-1].twr == D("44.9")
    assert weekly[-1].benchmark_returns == (D("89.8"),)


def test_twr_and_series_matches_measure_and_time_weighted_series() -> None:
    first = date(2026, 9, 1)
    vals = values(0, 0, 1000, 1100)
    flws = values(0, 0, 1000, 0)
    twr, since, series = twr_and_series(vals, flws, first)
    measured = measure(vals, flws, first)
    assert (twr, since, series) == (
        measured.twr,
        measured.since,
        time_weighted_series(vals, flws),
    )
    assert twr_and_series(values(0, 50, 50), values(0, 50, 0), first) == (
        None,
        None,
        (None, None, None),
    )
