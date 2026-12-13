"""The price step of month close, with a source that never connects."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest

from scrooge import marketdata, staging
from scrooge.marketdata import LogosFetched, Refreshed
from scrooge.models import CashBalance, Holding, OptionContract, SecurityTrade, TypedHolding
from scrooge.prices import Dividend, FetchedLogo, LogoTarget, Split
from scrooge.storage import db, logos, store
from tests.fakes import FakeLogoSource, FakeMaturities, FakeSource
from tests.storage.helpers import AUGUST, SEPTEMBER, batch, rows, statement, trade

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
LATER = datetime(2026, 10, 9, 8, 0, tzinfo=UTC)
END = date(2026, 9, 30)


def day(n: int, month: int = 9) -> date:
    return date(2026, month, n)


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, NOW)
    yield connection
    connection.close()


def hold(conn: sqlite3.Connection, *trades: SecurityTrade) -> None:
    """Stage an IBKR statement with these trades (their cash is not the point here)."""
    total = sum((row.amount for row in trades), start=trades[0].amount * 0)
    balance = CashBalance("IBKR USD", "USD", total * 0, total)
    staging.stage(conn, batch(statement("ibkr", trades, [balance])), NOW)


def bought(ticker: str, quantity: str, on: date, **fields: object) -> SecurityTrade:
    return trade("0", ticker, quantity, date=on, source_ref=f"{ticker}{on}{quantity}", **fields)


def closes(conn: sqlite3.Connection) -> list[tuple[object, ...]]:
    return rows(
        conn,
        "SELECT i.symbol, p.date, p.close, p.source, p.fetched_at FROM prices p "
        "JOIN instruments i ON i.id = p.instrument_id ORDER BY i.symbol, p.date",
    )


def shares(source: FakeSource) -> list[str]:
    """The symbols asked for that are not exchange rates, in the order asked."""
    return [symbol for symbol, _, _ in source.asked if not symbol.endswith("=X")]


WEEK = [(day(14), "50.5"), (day(15), "51"), (day(16), "52.25"), (day(30), "55")]
USD = [(day(1), "0.8"), (day(30), "0.81")]


def test_closes_of_what_is_held_and_rates_of_every_currency_are_stored(
    conn: sqlite3.Connection,
) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD, "EURCHF=X": [(day(30), "0.95")]})
    done = marketdata.refresh(conn, source, through=END, now=NOW, currencies=["EUR"])
    assert done == Refreshed(closes=4, rates=3, splits=0, problems=())
    stamp = "2026-10-06T12:00:00+00:00"
    assert closes(conn) == [
        ("WIDG", "2026-09-14", "50.5", "fetched:fake", stamp),
        ("WIDG", "2026-09-15", "51", "fetched:fake", stamp),
        ("WIDG", "2026-09-16", "52.25", "fetched:fake", stamp),
        ("WIDG", "2026-09-30", "55", "fetched:fake", stamp),
    ]
    assert rows(conn, "SELECT currency, date, rate_to_chf, source FROM fx_rates ORDER BY 1, 2") == [
        ("EUR", "2026-09-30", "0.95", "fetched:fake"),
        ("USD", "2026-09-01", "0.8", "fetched:fake"),
        ("USD", "2026-09-30", "0.81", "fetched:fake"),
    ]
    # asked from a few days before the first day held, so that it has a close behind it
    assert ("WIDG", day(15) - timedelta(days=10), END) in source.asked
    assert rows(conn, "SELECT symbol, price_symbol FROM instruments") == [("WIDG", "WIDG")]


def test_what_is_stored_is_never_fetched_again(conn: sqlite3.Connection) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    source = FakeSource({"WIDG": WEEK[:3], "USDCHF=X": USD[:1]})
    marketdata.refresh(conn, source, through=day(20), now=NOW)
    # The source now gives another close for a day already stored, and newer days.
    again = FakeSource({"WIDG": [(day(16), "99"), *WEEK[3:]], "USDCHF=X": USD})
    done = marketdata.refresh(conn, again, through=END, now=LATER)
    assert done == Refreshed(closes=1, rates=1, splits=0, problems=())
    assert again.asked == [("WIDG", day(17), END), ("USDCHF=X", day(2), END)]
    stored = {(row[1], row[2], row[4]) for row in closes(conn)}
    assert ("2026-09-16", "52.25", "2026-10-06T12:00:00+00:00") in stored
    assert ("2026-09-30", "55", "2026-10-09T08:00:00+00:00") in stored
    # Up to date: nothing is asked for at all.
    idle = FakeSource()
    assert marketdata.refresh(conn, idle, through=END, now=LATER) == Refreshed(0, 0, 0, ())
    assert idle.asked == []


def test_an_instrument_sold_needs_no_close_after_the_last_of_it_went(
    conn: sqlite3.Connection,
) -> None:
    hold(conn, bought("WIDG", "10", day(3)), bought("WIDG", "-10", day(16)))
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD})
    marketdata.refresh(conn, source, through=END, now=NOW)
    assert source.asked[0] == ("WIDG", day(3) - timedelta(days=10), day(16))
    assert [row[1] for row in closes(conn)] == ["2026-09-14", "2026-09-15", "2026-09-16"]


def test_bills_and_instruments_never_held_are_not_fetched(conn: sqlite3.Connection) -> None:
    bill = bought("912797ZZ1", "10000", day(9), asset_tab="Bonds", maturity=date(2026, 12, 24))
    opt = bought(
        "NQ 16OCT26 21500 P",
        "-1",
        day(10),
        asset_tab="Options",
        option=OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20)),
        position_effect="open",
    )
    hold(conn, bill, opt, bought("WIDG", "10", day(15)), bought("WIDG", "-10", day(15)))
    conn.execute("INSERT INTO instruments (symbol, type, currency) VALUES ('ACME', 'stock', 'USD')")
    source = FakeSource({"USDCHF=X": USD})
    assert marketdata.refresh(conn, source, through=END, now=NOW).problems == ()
    assert [symbol for symbol, _, _ in source.asked] == ["USDCHF=X"]


def test_what_is_bought_after_the_last_day_wanted_is_left_for_later(
    conn: sqlite3.Connection,
) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD})
    marketdata.refresh(conn, source, through=day(10), now=NOW)
    assert [symbol for symbol, _, _ in source.asked] == ["USDCHF=X"]


def test_a_typed_symbol_wins_over_the_one_found_before(conn: sqlite3.Connection) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    source = FakeSource({"WIDG.SW": WEEK[:2], "WIDG.DE": WEEK, "USDCHF=X": USD})
    marketdata.refresh(conn, source, through=day(15), now=NOW, symbols={"WIDG": "WIDG.SW"})
    assert rows(conn, "SELECT price_symbol FROM instruments") == [("WIDG.SW",)]
    # Later runs keep using it without being told ...
    marketdata.refresh(conn, source, through=day(16), now=NOW, symbols={"WIDG": ""})
    assert shares(source)[-1] == "WIDG.SW"
    # ... until another one is typed.
    marketdata.refresh(conn, source, through=END, now=NOW, symbols={"WIDG": "WIDG.DE"})
    assert shares(source)[-1] == "WIDG.DE"
    assert rows(conn, "SELECT price_symbol FROM instruments") == [("WIDG.DE",)]


def test_a_fund_named_by_its_isin_is_looked_up(conn: sqlite3.Connection) -> None:
    fund = bought("CH0000000001", "2.5", day(15), asset_tab="Funds", currency="CHF")
    staging.stage(
        conn,
        batch(
            statement(
                "finpension", [fund], [CashBalance("IBKR USD", "CHF", fund.amount, fund.amount)]
            )
        ),
        NOW,
    )
    source = FakeSource(
        {"0P0000WIDG.SW": WEEK},
        currencies={"0P0000WIDG.SW": "CHF"},
        isins={"CH0000000001": "0P0000WIDG.SW"},
    )
    assert marketdata.refresh(conn, source, through=END, now=NOW).closes == 4
    assert rows(conn, "SELECT price_symbol FROM instruments") == [("0P0000WIDG.SW",)]
    assert closes(conn)[0][:3] == ("CH0000000001", "2026-09-14", "50.5")


def test_what_cannot_be_fetched_is_reported_and_the_rest_is_stored(
    conn: sqlite3.Connection,
) -> None:
    fund = bought("CH0000000001", "2.5", day(15), asset_tab="Funds")
    hold(
        conn,
        bought("WIDG", "10", day(15)),
        bought("ACME", "1", day(15)),
        bought("LSEX", "1", day(15)),
        bought("NEWX", "1", day(15)),
        fund,
    )
    source = FakeSource(
        {"WIDG": WEEK, "LSEX": WEEK, "NEWX": [], "USDCHF=X": USD, "GBPCHF=X": [(day(1), "1.1")]},
        currencies={"LSEX": "GBp", "USDCHF=X": "CHF", "GBPCHF=X": "USD"},
    )
    done = marketdata.refresh(conn, source, through=END, now=NOW, currencies=["GBP", "JPY", "CHF"])
    assert done.closes == 4
    assert done.rates == 2
    assert done.problems == (
        "ACME: no prices (ACME: No data found)",
        "LSEX: LSEX is quoted in GBp, not in USD: set its price_symbol in instruments.yaml",
        "NEWX: NEWX has no close since 2026-09-05",
        "CH0000000001: no prices (the price source does not know the ISIN CH0000000001)",
        "GBP: GBPCHF=X is quoted in USD, not in CHF",
        "JPY: no rates (JPYCHF=X: No data found)",
    )
    assert {row[0] for row in closes(conn)} == {"WIDG"}
    assert rows(conn, "SELECT DISTINCT currency FROM fx_rates") == [("USD",)]


def test_splits_are_stored_once(conn: sqlite3.Connection) -> None:
    hold(conn, bought("WIDG", "10", day(3)))
    split = Split(day(10), 4, 1)
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD}, splits={"WIDG": [split]})
    assert marketdata.refresh(conn, source, through=day(20), now=NOW).splits == 1
    assert marketdata.refresh(conn, source, through=END, now=LATER).splits == 0
    assert rows(conn, "SELECT date, numerator, denominator FROM splits") == [("2026-09-10", 4, 1)]


def test_dividends_are_stored_once_and_backfilled_when_closes_predate_dividend_tracking(
    conn: sqlite3.Connection,
) -> None:
    hold(conn, bought("WIDG", "10", day(3)))
    divs = [Dividend(day(15), D("0.42")), Dividend(day(29), D("0.45"))]
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD}, dividends={"WIDG": divs})
    first_run = marketdata.refresh(conn, source, through=day(20), now=NOW)
    assert first_run.dividends == 1
    second_run = marketdata.refresh(conn, source, through=END, now=LATER)
    assert second_run.dividends == 1
    assert marketdata.refresh(conn, source, through=END, now=LATER).dividends == 0
    assert rows(conn, "SELECT date, amount FROM dividends ORDER BY date") == [
        ("2026-09-15", "0.42"),
        ("2026-09-29", "0.45"),
    ]

    conn.execute("DELETE FROM dividends")
    conn.execute("DELETE FROM asked_from WHERE series LIKE 'dividend:%'")
    backfill = FakeSource(
        {"WIDG": [(day(15), "999"), *WEEK], "USDCHF=X": USD},
        dividends={"WIDG": divs},
    )
    done = marketdata.refresh(conn, backfill, through=END, now=LATER)
    assert (done.closes, done.dividends) == (0, 2)
    assert dict(rows(conn, "SELECT date, close FROM prices"))["2026-09-15"] == "51"
    idle = FakeSource()
    assert marketdata.refresh(conn, idle, through=END, now=LATER) == Refreshed(0, 0, 0, ())
    assert idle.asked == []

    inst_id = int(conn.execute("SELECT id FROM instruments WHERE symbol = 'WIDG'").fetchone()[0])
    conn.execute("DELETE FROM dividends WHERE date = '2026-09-15'")
    conn.execute("DELETE FROM asked_from WHERE series = ?", (f"dividend:{inst_id}",))
    store.set_asked_from(conn, f"dividend:{inst_id}", "fetched:fake", day(25))
    earlier = marketdata.refresh(conn, backfill, through=END, now=LATER)
    assert earlier.dividends == 1
    assert rows(conn, "SELECT date, amount FROM dividends ORDER BY date") == [
        ("2026-09-15", "0.42"),
        ("2026-09-29", "0.45"),
    ]


def test_an_empty_database_asks_for_nothing(conn: sqlite3.Connection) -> None:
    source = FakeSource()
    done = marketdata.refresh(conn, source, through=END, now=NOW, currencies=["EUR"])
    assert done == Refreshed(0, 0, 0, ())
    assert source.asked == []


def test_shares_held_from_before_the_history_starts_are_priced(conn: sqlite3.Connection) -> None:
    base = statement("ibkr", [], [CashBalance("IBKR USD", "USD", D(0), D(0))], month=SEPTEMBER)
    held = (Holding("IBKR USD", "WIDG", "USD", D(10), D(55), D(550), "ETFs"),)
    staging.stage(
        conn, batch(replace(base, extraction=replace(base.extraction, holdings=held))), NOW
    )
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD})
    marketdata.refresh(conn, source, through=date(2026, 10, 5), now=NOW)
    # Held when the statement begins: priced from its first day.
    assert source.asked[0] == ("WIDG", SEPTEMBER - timedelta(days=10), date(2026, 10, 5))


def test_a_statement_that_says_none_was_held_yet_is_not_the_first_day(
    conn: sqlite3.Connection,
) -> None:
    cash = [CashBalance("IBKR USD", "USD", D(0), D(0))]
    before = statement("ibkr", [], cash, filename="august.csv", month=AUGUST)
    nothing = replace(before, extraction=replace(before.extraction, holdings=()))
    staging.stage(conn, batch(nothing, month=AUGUST), NOW)
    after = statement("ibkr", [bought("WIDG", "10", day(15))], cash)
    held = (Holding("IBKR USD", "WIDG", "USD", D(10), D(55), D(550), "ETFs"),)
    staging.stage(
        conn, batch(replace(after, extraction=replace(after.extraction, holdings=held))), NOW
    )
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD})
    marketdata.refresh(conn, source, through=END, now=NOW)
    assert source.asked[0] == ("WIDG", day(15) - timedelta(days=10), END)


def test_a_range_the_source_has_nothing_for_is_not_asked_again(conn: sqlite3.Connection) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    late = [(day(28), "54"), (day(30), "55")]
    rates = [(day(28), "0.8"), (day(30), "0.81")]
    marketdata.refresh(conn, FakeSource({"WIDG": late, "USDCHF=X": rates}), through=END, now=NOW)
    # Nothing new was imported: the days before the first close are not wanted again.
    idle = FakeSource()
    done = marketdata.refresh(conn, idle, through=END, now=LATER)
    assert idle.asked == []
    assert done == Refreshed(0, 0, 0, ())


def test_days_before_the_first_stored_are_fetched_when_older_history_is_imported(
    conn: sqlite3.Connection,
) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    marketdata.refresh(conn, FakeSource({"WIDG": WEEK, "USDCHF=X": USD}), through=END, now=NOW)
    # A statement of July now says the shares were bought then.
    cash = [CashBalance("IBKR USD", "USD", D(0), D(0))]
    july = date(2026, 7, 1)
    older = statement(
        "ibkr",
        [bought("WIDG", "5", day(20, 7), source_file="j.csv")],
        cash,
        filename="j.csv",
        month=july,
    )
    staging.stage(conn, batch(older, month=july), NOW)
    early = [(day(20, 7), "40"), (day(21, 7), "41")]
    split = [Split(day(10, 8), 2, 1)]
    source = FakeSource(
        {
            "WIDG": [*early, (day(14), "99")],
            "USDCHF=X": [(day(1, 7), "0.78"), (day(20, 7), "0.79"), *USD],
        },
        splits={"WIDG": split},
    )
    done = marketdata.refresh(conn, source, through=date(2026, 10, 5), now=LATER)
    # Only the days not stored are asked for: those before, and those since.
    assert source.asked == [
        ("WIDG", day(10, 7), day(4)),
        ("WIDG", date(2026, 10, 1), date(2026, 10, 5)),
        ("USDCHF=X", date(2026, 6, 20), day(20, 8)),  # the July statement opens on 30 June
        ("USDCHF=X", date(2026, 10, 1), date(2026, 10, 5)),
    ]
    assert done == Refreshed(closes=2, rates=2, splits=1, problems=())  # the split of both, once
    assert [row[1] for row in closes(conn)][:3] == ["2026-07-20", "2026-07-21", "2026-09-14"]
    idle = FakeSource()
    marketdata.refresh(conn, idle, through=END, now=LATER)
    assert idle.asked == []  # the days before are not asked for twice


def test_benchmarks_are_fetched_from_the_first_day_and_kept_as_instruments(
    conn: sqlite3.Connection,
) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    first = store.first_day(conn)
    assert first is not None
    source = FakeSource({"WIDG": WEEK, "VT": WEEK, "USDCHF=X": USD})
    done = marketdata.refresh(conn, source, through=day(20), now=NOW, benchmarks=["VT", "VT"])
    assert done == Refreshed(closes=6, rates=1, splits=0, problems=())
    assert shares(source) == ["WIDG", "VT"]  # once, however often it is named
    assert ("VT", first - timedelta(days=10), day(20)) in source.asked
    assert rows(conn, "SELECT symbol, type, currency, price_symbol FROM instruments") == [
        ("WIDG", "etf", "USD", "WIDG"),
        ("VT", "etf", "USD", "VT"),
    ]
    # Next time it is an instrument like any other: only the days since are asked for.
    again = FakeSource({"VT": WEEK, "WIDG": WEEK, "USDCHF=X": USD})
    marketdata.refresh(conn, again, through=END, now=LATER, benchmarks=["VT"])
    assert ("VT", day(17), END) in again.asked  # after the last close stored
    assert [row[1] for row in closes(conn) if row[0] == "VT"][-1] == "2026-09-30"


def test_a_benchmark_held_is_fetched_once_over_the_days_of_both(
    conn: sqlite3.Connection,
) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    first = store.first_day(conn)
    assert first is not None
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD})
    marketdata.refresh(conn, source, through=END, now=NOW, benchmarks=["WIDG"])
    assert shares(source) == ["WIDG"]
    assert source.asked[0] == ("WIDG", first - timedelta(days=10), END)
    assert rows(conn, "SELECT count(*) FROM instruments") == [(1,)]


def test_a_benchmark_the_source_has_nothing_for_is_reported_and_not_kept(
    conn: sqlite3.Connection,
) -> None:
    hold(conn, bought("WIDG", "10", day(15)))
    source = FakeSource({"WIDG": WEEK, "EMPTY": [], "USDCHF=X": USD})
    done = marketdata.refresh(conn, source, through=END, now=NOW, benchmarks=["NOPE", "EMPTY"])
    first = store.first_day(conn)
    assert first is not None
    assert done.problems == (
        "NOPE: no prices (NOPE: No data found)",
        f"EMPTY: EMPTY has no close since {first - timedelta(days=10)}",
    )
    assert rows(conn, "SELECT symbol FROM instruments") == [("WIDG",)]


def test_benchmarks_are_not_fetched_before_anything_is_known(conn: sqlite3.Connection) -> None:
    source = FakeSource({"VT": WEEK})
    assert marketdata.refresh(conn, source, through=END, now=NOW, benchmarks=["VT"]).closes == 0
    hold(conn, bought("WIDG", "10", day(15)))
    marketdata.refresh(conn, source, through=date(2026, 8, 1), now=NOW, benchmarks=["VT"])
    assert source.asked == []


def test_maturities_are_looked_up_and_the_unknown_bills_named() -> None:
    source = FakeMaturities({"912797XX3": date(2026, 11, 27)})
    looked = marketdata.maturities(source, {"912797ZZ1", "912797XX3"})
    assert looked.found == {"912797XX3": date(2026, 11, 27)}
    assert looked.unknown == ("912797ZZ1",)
    assert source.asked == ["912797XX3", "912797ZZ1"]


def test_stale_lists_what_is_held_or_counted_in_without_a_close_or_rate_of_the_last_week(
    conn: sqlite3.Connection,
) -> None:
    assert marketdata.stale(conn, day(30), ["EUR"]) == []  # nothing known: nothing to value
    bill = bought("912797ZZ1", "10000", day(3), asset_tab="Bonds", maturity=date(2026, 12, 24))
    gone = [bought("GONE", "10", day(3)), bought("GONE", "-10", day(4))]
    hold(conn, bought("WIDG", "10", day(3)), bought("ACME", "5", day(3)), *gone, bill)
    source = FakeSource({"WIDG": WEEK, "ACME": WEEK[:3], "USDCHF=X": USD})
    marketdata.refresh(conn, source, through=END, now=NOW)
    # Yesterday is 30 September: ACME's newest close, of the 16th, is more than a week before;
    # GONE was sold, a bill has no close, and EUR has never been fetched.
    assert marketdata.stale(conn, date(2026, 10, 1), ["EUR"]) == [
        "ACME: the newest close is of 2026-09-16",
        "EUR: no rate stored",
    ]
    # A week later nothing is new: everything held is behind, and so is every rate.
    assert marketdata.stale(conn, date(2026, 10, 9)) == [
        "WIDG: the newest close is of 2026-09-30",
        "ACME: the newest close is of 2026-09-16",
        "USD: the newest rate is of 2026-09-30",
    ]
    assert "GONE: no close stored" not in marketdata.stale(conn, date(2026, 10, 9))


def test_unpriced_instruments_are_skipped_by_refresh_and_stale(conn: sqlite3.Connection) -> None:
    fund = bought("CH0000000001", "2.5", day(15), asset_tab="Funds")
    hold(
        conn,
        bought("WIDG", "10", day(15)),
        bought("ACME.RTS", "100", day(15), asset_tab="Stocks"),
        fund,
    )
    source = FakeSource({"WIDG": WEEK, "USDCHF=X": USD})
    done = marketdata.refresh(
        conn,
        source,
        through=END,
        now=NOW,
        unpriced={"ACME.RTS", "CH0000000001"},
    )
    assert done == Refreshed(closes=4, rates=2, splits=0, problems=())
    assert shares(source) == ["WIDG"]
    assert marketdata.stale(conn, date(2026, 10, 1), unpriced={"ACME.RTS", "CH0000000001"}) == []


def test_closed_zero_valued_instruments_are_automatically_skipped(
    conn: sqlite3.Connection,
) -> None:
    # Closed zero-valued rights held across August and closed in September:
    # Aug statement grants 100 ACME.RTS at 0 price/cost and prints a 0 price/value open position;
    # Sep statement expires them (-100) at 0 price/cost.
    cash = [CashBalance("IBKR USD", "USD", D(0), D(0))]
    aug_grant = bought(
        "ACME.RTS", "100", day(20, 8), asset_tab="Stocks", price=D(0), source_file="aug.csv"
    )
    aug_base = statement("ibkr", [aug_grant], cash, filename="aug.csv", month=AUGUST)
    aug_held = (Holding("IBKR USD", "ACME.RTS", "USD", D(100), D(0), D(0), "Stocks"),)
    staging.stage(
        conn,
        batch(
            replace(aug_base, extraction=replace(aug_base.extraction, holdings=aug_held)),
            month=AUGUST,
        ),
        NOW,
    )
    sep_expire = bought(
        "ACME.RTS", "-100", day(10, 9), asset_tab="Stocks", price=D(0), source_file="sep.csv"
    )
    sep_still_held_zero = bought(
        "OPEN.RTS", "50", day(10, 9), asset_tab="Stocks", price=D(0), source_file="sep.csv"
    )
    sep_nonzero_price = bought(
        "SOLD", "10", day(5, 9), asset_tab="Stocks", price=D(10), source_file="sep.csv"
    )
    sep_nonzero_price_close = bought(
        "SOLD", "-10", day(12, 9), asset_tab="Stocks", price=D(10), source_file="sep.csv"
    )
    sep_inkind = bought(
        "INKD", "10", day(5, 9), asset_tab="Stocks", price=None, source_file="sep.csv"
    )
    sep_inkind_close = bought(
        "INKD", "-10", day(12, 9), asset_tab="Stocks", price=D(0), source_file="sep.csv"
    )
    sep_nonzero_cost = trade(
        "-5",
        "COST",
        "10",
        date=day(5, 9),
        asset_tab="Stocks",
        price=D(0),
        source_file="sep.csv",
        source_ref="COST1",
    )
    sep_nonzero_cost_close = trade(
        "5",
        "COST",
        "-10",
        date=day(12, 9),
        asset_tab="Stocks",
        price=D(0),
        source_file="sep.csv",
        source_ref="COST2",
    )
    sep_txns = [
        sep_expire,
        sep_still_held_zero,
        sep_nonzero_price,
        sep_nonzero_price_close,
        sep_inkind,
        sep_inkind_close,
        sep_nonzero_cost,
        sep_nonzero_cost_close,
    ]
    sep_base = statement("ibkr", sep_txns, cash, filename="sep.csv", month=SEPTEMBER)
    sep_held = (Holding("IBKR USD", "OPEN.RTS", "USD", D(50), D(0), D(0), "Stocks"),)
    staging.stage(
        conn,
        batch(replace(sep_base, extraction=replace(sep_base.extraction, holdings=sep_held))),
        NOW,
    )

    # Also a closed instrument with a non-zero statement position and a closed instrument with a
    # manual (typed) position must NOT be skipped.
    owner = store.ensure_owner(conn, "Lukas")
    manual_acct = store.ensure_account(
        conn, owner, name="Manual", kind="manual", currency="USD", source=None
    )
    store.set_typed_holding(
        conn, manual_acct, day(5, 9), TypedHolding("MANU", D(10), "USD", "Stocks")
    )
    store.set_typed_holding(
        conn, manual_acct, day(12, 9), TypedHolding("MANU", D(0), "USD", "Stocks")
    )
    # Non-zero statement position on a closed zero-trade instrument:
    stmt_acct = store.ensure_account(
        conn, owner, name="Other", kind="broker_cash", currency="USD", source="ibkr"
    )
    stmt_file = store.statement_files(conn)[0].id
    store.set_holding(
        conn,
        stmt_acct,
        day(5, 9),
        Holding("Other", "STMT", "USD", D(10), D(1), D(10), "Stocks"),
        stmt_file,
    )
    store.set_holding(
        conn,
        stmt_acct,
        day(12, 9),
        Holding("Other", "STMT", "USD", D(0), D(0), D(0), "Stocks"),
        stmt_file,
    )

    full_month = [(day(5), "50"), (day(12), "51"), *WEEK]
    source = FakeSource(
        {
            "OPEN.RTS": full_month,
            "SOLD": full_month,
            "INKD": full_month,
            "COST": full_month,
            "MANU": full_month,
            "STMT": full_month,
            "USDCHF=X": USD,
        }
    )
    done = marketdata.refresh(conn, source, through=END, now=NOW)
    assert done.problems == ()
    fetched_symbols = set(shares(source))
    assert "ACME.RTS" not in fetched_symbols
    assert fetched_symbols == {"OPEN.RTS", "SOLD", "INKD", "COST", "MANU", "STMT"}
    assert "ACME.RTS: no close stored" not in marketdata.stale(conn, date(2026, 10, 1))

    # A closed zero-valued instrument configured as an active benchmark is widened to
    # last == through and continues to be fetched unless marked unpriced.
    bench_source = FakeSource({"ACME.RTS": WEEK, "USDCHF=X": USD})
    bench_done = marketdata.refresh(
        conn, bench_source, through=END, now=NOW, benchmarks=["ACME.RTS"]
    )
    assert bench_done.problems == ()
    assert shares(bench_source) == ["ACME.RTS"]

    # When marked unpriced, even a benchmark-matching instrument is skipped.
    skip_bench_source = FakeSource(
        {"OPEN.RTS": [(date(2026, 10, 5), "55")], "USDCHF=X": [(date(2026, 10, 5), "0.81")]}
    )
    skip_bench_done = marketdata.refresh(
        conn,
        skip_bench_source,
        through=date(2026, 10, 5),
        now=LATER,
        benchmarks=["ACME.RTS"],
        unpriced={"ACME.RTS"},
    )
    assert skip_bench_done.problems == ()
    assert "ACME.RTS" not in shares(skip_bench_source)


# ---------------------------------------------------------------- logo fetching

SVG_A = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0"/></svg>'
SVG_B = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 2"><path d="M1 1"/></svg>'
PNG_A = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def test_fetch_logos_populates_missing_skips_bills_benchmarks_and_existing(
    conn: sqlite3.Connection,
) -> None:
    bill = bought("912797ZZ1", "10000", day(9), asset_tab="Bonds", maturity=date(2026, 12, 24))
    opt = bought(
        "NQ 16OCT26 21500 P",
        "-1",
        day(9),
        asset_tab="Options",
        option=OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20)),
    )
    # Multi-currency duplicate symbol WIDG (USD without name, EUR with name & price_symbol)
    widg_usd = bought("WIDG", "5", day(10), currency="USD", asset_tab="ETFs")
    widg_eur = bought(
        "WIDG",
        "2",
        day(11),
        account="IBKR EUR",
        currency="EUR",
        asset_tab="ETFs",
        name="Widget World ETF",
    )
    gadg = bought("GADG", "1", day(12), currency="USD", asset_tab="Stocks", name="Gadget Corp")
    kept = bought("KEPT", "1", day(12), currency="USD", asset_tab="Stocks", name="Kept Co")
    hold(conn, bill, opt, widg_usd, gadg, kept)
    staging.stage(
        conn,
        batch(statement("ibkr", [widg_eur], [CashBalance("IBKR EUR", "EUR", D(0), D(0))])),
        NOW,
    )

    # Set price_symbol on second WIDG row and create a benchmark-only row (never held/traded)
    widg_eur_id = conn.execute(
        "SELECT id FROM instruments WHERE symbol = 'WIDG' AND currency = 'EUR'"
    ).fetchone()[0]
    store.set_price_symbol(conn, int(widg_eur_id), "WIDG.DE")
    store.ensure_currency(conn, "USD")
    store.instrument_id(conn, "BENCH", "ETFs", "USD", name="Benchmark Only")
    logos.add(conn, "KEPT", SVG_A, "manual.svg", NOW)

    source = FakeLogoSource(
        {"WIDG": FetchedLogo(PNG_A, "elbstream"), "KEPT": SVG_B, "BENCH": SVG_B},
        provider="fake",
    )
    done = marketdata.fetch_logos(conn, source, now=LATER, symbols={"GADG": "GADG.US"})
    assert done == LogosFetched(fetched=("WIDG",), not_found=("GADG",), errors=())
    assert [target.symbol for target in source.asked] == ["GADG", "WIDG"]
    assert source.asked[0] == LogoTarget("GADG", "GADG.US", "Gadget Corp", "stock")
    assert source.asked[1] == LogoTarget("WIDG", "WIDG.DE", "Widget World ETF", "etf")

    assert rows(conn, "SELECT symbol, source FROM logos ORDER BY symbol") == [
        ("KEPT", "manual.svg"),
        ("WIDG", "fetched:elbstream"),
    ]
    kept_logo = store.logo(conn, "KEPT")
    assert kept_logo is not None
    assert kept_logo.image == SVG_A


def test_fetch_logos_fails_softly_per_symbol_and_handles_concurrent_upload(
    conn: sqlite3.Connection,
) -> None:
    hold(
        conn,
        bought("GOOD", "1", day(10), asset_tab="Stocks"),
        bought("BADB", "1", day(10), asset_tab="Stocks"),
        bought("DOWN", "1", day(10), asset_tab="Stocks"),
        bought("RACE", "1", day(10), asset_tab="Stocks"),
    )

    def upload_during_lookup(target: LogoTarget) -> None:
        if target.symbol == "RACE":
            logos.add(conn, "RACE", SVG_A, "concurrent.svg", NOW)

    source = FakeLogoSource(
        {"GOOD": SVG_B, "BADB": b"not a logo", "RACE": SVG_B},
        failing={"DOWN": "timed out"},
        provider="parqet",
        on_lookup=upload_during_lookup,
    )
    done = marketdata.fetch_logos(conn, source, now=LATER)
    assert done.fetched == ("GOOD",)
    assert done.not_found == ()
    assert len(done.errors) == 2
    assert any(err.startswith("BADB:") and "neither a PNG nor an SVG" in err for err in done.errors)
    assert any(err == "DOWN: timed out" for err in done.errors)

    # Manual concurrent upload won and was not overwritten; GOOD was stored.
    race_logo = store.logo(conn, "RACE")
    assert race_logo is not None
    assert race_logo.image == SVG_A
    good_logo = store.logo(conn, "GOOD")
    assert good_logo is not None
    assert good_logo.image == SVG_B


def test_fetch_logos_single_symbol_refreshes_preserves_on_miss_and_refuses_unknown(
    conn: sqlite3.Connection,
) -> None:
    bill = bought("912797ZZ1", "10000", day(9), asset_tab="Bonds", maturity=date(2026, 12, 24))
    hold(conn, bill, bought("WIDG", "1", day(10), asset_tab="Stocks"))
    logos.add(conn, "WIDG", SVG_A, "manual.svg", NOW)

    # Miss on single-symbol refresh keeps existing logo untouched.
    miss = marketdata.fetch_logos(conn, FakeLogoSource({}), now=LATER, symbol="WIDG")
    assert miss == LogosFetched(fetched=(), not_found=("WIDG",), errors=())
    widg = store.logo(conn, "WIDG")
    assert widg is not None
    assert widg.image == SVG_A

    # Hit replaces existing logo with fetched one.
    hit = marketdata.fetch_logos(
        conn, FakeLogoSource({"WIDG": SVG_B}, provider="elbstream"), now=LATER, symbol="WIDG"
    )
    assert hit == LogosFetched(fetched=("WIDG",), not_found=(), errors=())
    widg_after = store.logo(conn, "WIDG")
    assert widg_after is not None
    assert widg_after.image == SVG_B
    assert rows(conn, "SELECT source FROM logos WHERE symbol = 'WIDG'") == [("fetched:elbstream",)]

    # Unknown symbol or bill symbol raises LogoError.
    with pytest.raises(logos.LogoError, match="NOPE: no instrument has this symbol"):
        marketdata.fetch_logos(conn, FakeLogoSource({}), now=LATER, symbol="NOPE")
    with pytest.raises(logos.LogoError, match="912797ZZ1: no instrument has this symbol"):
        marketdata.fetch_logos(conn, FakeLogoSource({}), now=LATER, symbol="912797ZZ1")


# ---------------------------------------------------------------- freshness


def test_freshness_tracks_newest_market_day_stale_missing_and_unpriced(
    conn: sqlite3.Connection,
) -> None:
    # Empty DB: no prices/rates yet, and nothing held so not stale.
    assert store.newest_market_day(conn) is None
    empty = marketdata.freshness(conn, date(2026, 10, 1), currencies=("EUR", "USD"))
    assert empty == marketdata.Freshness(latest_day=None, problems=())
    assert empty.stale is False

    # After importing a holding without prices or FX rates: latest_day is None and stale is True.
    hold(conn, bought("WIDG", "10", day(15), currency="USD", asset_tab="ETFs"))
    missing = marketdata.freshness(conn, date(2026, 10, 1), currencies=("EUR", "USD"))
    assert missing.latest_day is None
    assert missing.stale is True
    assert missing.problems == (
        "WIDG: no close stored",
        "EUR: no rate stored",
        "USD: no rate stored",
    )

    # Only prices stored (no fx_rates yet): newest_market_day picks up the close date.
    widg_id = store.instruments(conn)[0].id
    store.add_price(
        conn,
        widg_id,
        date(2026, 9, 25),
        D(50),
        source="fetched:fake",
        fetched_at="2026-09-25T00:00:00Z",
    )
    assert store.newest_market_day(conn) == date(2026, 9, 25)

    # Refreshing closes and FX rates up to yesterday clears stale problems.
    source = FakeSource(
        {
            "WIDG": [(day(15), "50"), (day(30), "55")],
            "EURCHF=X": [(day(15), "0.94"), (day(30), "0.95")],
            "USDCHF=X": [(day(15), "0.80"), (day(30), "0.81")],
        }
    )
    done = marketdata.refresh(
        conn, source, through=date(2026, 9, 30), now=NOW, currencies=("EUR", "USD")
    )
    assert done.problems == ()
    assert store.newest_market_day(conn) == date(2026, 9, 30)
    fresh = marketdata.freshness(conn, date(2026, 10, 1), currencies=("EUR", "USD"))
    assert fresh == marketdata.Freshness(latest_day=date(2026, 9, 30), problems=())
    assert fresh.stale is False

    # Advancing the clock past STALE (>7 days behind yesterday) flags every series as stale.
    aged = marketdata.freshness(conn, date(2026, 10, 9), currencies=("EUR", "USD"))
    assert aged.latest_day == date(2026, 9, 30)
    assert aged.stale is True
    assert aged.problems == (
        "WIDG: the newest close is of 2026-09-30",
        "EUR: the newest rate is of 2026-09-30",
        "USD: the newest rate is of 2026-09-30",
    )

    # Mixed freshness: existing FX/ETF are current, newly imported ticker has no close yet.
    new_buy = trade(
        "0",
        "NEWX",
        "2",
        date=date(2026, 10, 1),
        currency="USD",
        asset_tab="Stocks",
        source_file="oct.csv",
        source_ref="NEWX1",
    )
    oct_stmt = statement(
        "ibkr",
        [new_buy],
        [CashBalance("IBKR USD", "USD", D(0), D(0))],
        filename="oct.csv",
        month=date(2026, 10, 1),
    )
    staging.stage(conn, batch(oct_stmt), LATER)
    mixed = marketdata.freshness(conn, date(2026, 10, 2), currencies=("EUR", "USD"))
    assert mixed.latest_day == date(2026, 9, 30)
    assert mixed.stale is True
    assert mixed.problems == ("NEWX: no close stored",)

    # Marking NEWX unpriced excludes it from freshness just like doctor._prices.
    opted_out = marketdata.freshness(
        conn, date(2026, 10, 2), currencies=("EUR", "USD"), unpriced={"NEWX"}
    )
    assert opted_out == marketdata.Freshness(latest_day=date(2026, 9, 30), problems=())
    assert opted_out.stale is False


def test_refresh_persists_market_refresh_state_for_empty_success_and_errors(
    conn: sqlite3.Connection,
) -> None:
    # Empty DB records zero counts and no error.
    marketdata.refresh(conn, FakeSource(), through=END, now=NOW)
    assert store.read_market_refresh_state(conn) == store.MarketRefreshState(
        last_checked_at="2026-10-06T12:00:00Z",
        last_succeeded_at="2026-10-06T12:00:00Z",
        last_error=None,
        last_closes=0,
        last_rates=0,
        last_splits=0,
        last_dividends=0,
    )

    # Full success records closes, rates, splits, and dividends.
    hold(conn, bought("WIDG", "10", day(15)))
    ok_source = FakeSource(
        {"WIDG": WEEK, "USDCHF=X": USD},
        splits={"WIDG": [Split(day(20), 2, 1)]},
        dividends={"WIDG": [Dividend(day(25), D("0.50"))]},
    )
    marketdata.refresh(conn, ok_source, through=END, now=NOW)
    assert store.read_market_refresh_state(conn) == store.MarketRefreshState(
        last_checked_at="2026-10-06T12:00:00Z",
        last_succeeded_at="2026-10-06T12:00:00Z",
        last_error=None,
        last_closes=4,
        last_rates=2,
        last_splits=1,
        last_dividends=1,
    )

    # Single-problem failure records exact error and preserves prior last_succeeded_at.
    marketdata.refresh(conn, FakeSource(), through=END, now=LATER, currencies=["EUR"])
    state_one = store.read_market_refresh_state(conn)
    assert state_one == store.MarketRefreshState(
        last_checked_at="2026-10-09T08:00:00Z",
        last_succeeded_at="2026-10-06T12:00:00Z",
        last_error="EUR: no rates (EURCHF=X: No data found)",
        last_closes=0,
        last_rates=0,
        last_splits=0,
        last_dividends=0,
    )

    # Multi-problem failure stores a concise summary with "(+N more)".
    later2 = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)
    marketdata.refresh(conn, FakeSource(), through=END, now=later2, currencies=["EUR", "GBP"])
    state_multi = store.read_market_refresh_state(conn)
    assert state_multi is not None
    assert state_multi.last_checked_at == "2026-10-10T09:00:00Z"
    assert state_multi.last_succeeded_at == "2026-10-06T12:00:00Z"
    assert state_multi.last_error == "EUR: no rates (EURCHF=X: No data found) (+1 more)"
