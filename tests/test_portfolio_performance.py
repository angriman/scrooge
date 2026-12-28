"""Portfolio performance over a range, with account selection and holding/account breakdowns."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from scrooge import (
    categories,
    closing,
    networth,
    performance,
    portfolio_performance,
    query,
    staging,
)
from scrooge.models import CashBalance, Holding, Kind, OptionContract, SecurityTrade, Transaction
from scrooge.networth import ETFS
from scrooge.portfolio_performance import (
    ALL_ACCOUNTS,
    BANK,
    CARD_KIND,
    INVESTMENT,
    PILLAR2_KIND,
    PILLAR3A,
    SLICE_BILLS,
    SLICE_CASH,
    SLICE_FEES,
    SLICE_HOLDING,
    SLICE_INTEREST,
    SLICE_OTHERS,
    SLICE_TRADING,
    top_slices,
)
from scrooge.storage import db
from tests.storage.helpers import OWNER, PARTNER, SEPTEMBER, certificate, certified, statement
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


def option_trade(amount: str, on: date, symbol: str = "WIDG") -> Transaction:
    return spent(
        amount,
        on,
        account="IBKR USD",
        currency="USD",
        kind=Kind.TRADING,
        category=categories.TRADING,
        counterparty=symbol,
    )


def bill_buy(cusip: str, face: str, cost: str, maturity: date, on: date) -> SecurityTrade:
    base = spent(
        f"-{cost}",
        on,
        account="IBKR USD",
        currency="USD",
        kind=Kind.SECURITY_TRADE,
        category=categories.INVESTMENTS,
    )
    return SecurityTrade.from_transaction(
        base,
        ticker=cusip,
        quantity=D(face),
        price=D("98"),
        cost=D(cost),
        asset_tab="Bonds",
        maturity=maturity,
    )


def ibkr_bill_maturity(
    cusip: str, face: str, principal: str, interest: str, on: date
) -> tuple[Transaction, ...]:
    prin_txn = spent(
        principal,
        on,
        account="IBKR USD",
        currency="USD",
        kind=Kind.INCOME,
        category=categories.INVESTMENTS,
        counterparty=cusip,
    )
    trade = SecurityTrade.from_transaction(
        prin_txn,
        ticker=cusip,
        quantity=-D(face),
        price=D("100"),
        cost=-D(principal),
        asset_tab="Bonds",
        maturity=on,
    )
    int_txn = spent(
        interest,
        on,
        account="IBKR USD",
        currency="USD",
        kind=Kind.INTEREST,
        category=categories.INTEREST,
        counterparty=cusip,
    )
    return (trade, int_txn)


def test_empty_database_returns_empty_portfolio_performance(conn: sqlite3.Connection) -> None:
    shown = portfolio_performance.run(conn, currency="CHF")
    assert shown.first is None
    assert shown.totals is None
    assert shown.accounts == ()
    assert shown.values == ()
    assert shown.returns == ()
    assert shown.by_account == ()
    assert shown.by_holding == ()


def test_default_selection_includes_investments_and_pillar3a_and_excludes_bank_card_pillar2(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(
            deposit("5000", day(10)),
            bought("WIDG", "10", "-500", day(12)),
            option_trade("150", day(18)),
        ),
        account(
            "finpension",
            "Pillar 3a",
            "CHF",
            "4000",
            bought(
                "CH0000000011",
                "2",
                "-2000",
                day(10),
                account="Pillar 3a",
                currency="CHF",
                asset_tab="Funds",
            ),
        ),
        account("migros", "Migros", "CHF", "2000", spent("-100", day(14))),
        account(
            "swisscard",
            "Swisscard",
            "CHF",
            "0",
            spent("-80", day(15), account="Swisscard", currency="CHF"),
        ),
    )
    staging.stage(conn, certified(certificate(day(15), "25000")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    price(conn, "WIDG", day(12), "50")
    price(conn, "WIDG", day(25), "60")
    price(conn, "CH0000000011", day(10), "1000")
    price(conn, "CH0000000011", day(25), "1100")
    rate(conn, "USD", day(1, 8), "1.00")

    shown = portfolio_performance.run(conn, currency="CHF", range_="all")
    by_kind = {
        choice.name: (choice.kind, choice.default_included, choice.included)
        for choice in shown.accounts
    }
    assert by_kind == {
        "IBKR": (INVESTMENT, True, True),
        "Pillar 3a": (PILLAR3A, True, True),
        "Migros": (BANK, False, False),
        "Pillar 2 AXA": (PILLAR2_KIND, False, False),
        "Swisscard": (CARD_KIND, False, False),
    }
    assert shown.totals is not None
    assert shown.totals.gain == D("450.00")
    assert shown.values[0] == D("0.00")
    assert shown.values[-1] == D("450.00")
    assert {s.name: s.gain for s in shown.by_account} == {
        "IBKR": D("250.00"),
        "Pillar 3a": D("200.00"),
    }
    assert {s.key: s.gain for s in shown.by_holding} == {
        "holding:CH0000000011:CHF:Pillar 3a": D("200.00"),
        SLICE_TRADING: D("150.00"),
        "holding:WIDG:USD:ETFs": D("100.00"),
    }
    assert shown.notes == ()


def test_shares_in_transit_between_own_accounts_make_no_return_on_any_slice(
    conn: sqlite3.Connection,
) -> None:
    close(conn, plan(moved("-10", day(20), "Stock plan")), ibkr(moved("10", day(22))))
    price(conn, "WIDG", day(10), "50")
    shown = portfolio_performance.run(conn, currency="USD", range_="all")
    assert shown.totals is not None
    assert (shown.totals.gain, shown.totals.twr) == (D(0), D(0))
    slices = [*shown.by_account, *shown.by_holding]
    assert {s.key: (s.gain, s.twr or D(0)) for s in slices} == {s.key: (D(0), D(0)) for s in slices}


def test_holding_and_account_slices_sum_exactly_to_total_every_day(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(
            bought("WIDG", "10", "-1000", day(5)),
            bought("ACME", "20", "-2000", day(6)),
            bought("ACME", "-20", "1850", day(18)),
            bought("DAYT", "5", "-500", day(11)),
            bought("DAYT", "-5", "540", day(11)),
            bill_buy("912797AA1", "1000", "980", day(24), day(4)),
            *ibkr_bill_maturity("912797AA1", "1000", "980", "20", day(24)),
            option_trade("240", day(12)),
            option_trade("-60", day(19)),
            spent(
                "25",
                day(20),
                account="IBKR USD",
                currency="USD",
                kind=Kind.DIVIDEND,
                category=categories.DIVIDENDS,
                counterparty="WIDG",
            ),
            spent(
                "-3.75",
                day(20),
                account="IBKR USD",
                currency="USD",
                kind=Kind.TAX,
                category=categories.WITHHOLDING_TAX,
                counterparty="WIDG",
            ),
            spent(
                "-4.50",
                day(12),
                account="IBKR USD",
                currency="USD",
                kind=Kind.COMMISSION,
                category=categories.FEES,
            ),
        ),
    )
    price(conn, "WIDG", day(5), "100")
    price(conn, "WIDG", day(25), "112")
    price(conn, "ACME", day(6), "100")
    price(conn, "ACME", day(18), "92.50")
    rate(conn, "USD", day(1, 8), "0.88")
    rate(conn, "USD", day(22), "0.91")

    shown = portfolio_performance.run(conn, currency="CHF", range_="all")
    assert shown.totals is not None
    for idx, day_total in enumerate(shown.values):
        assert sum((s.values[idx] for s in shown.by_account), D(0)) == day_total
        assert sum((s.values[idx] for s in shown.by_holding), D(0)) == day_total

    kinds = {s.kind for s in shown.by_holding}
    assert {SLICE_HOLDING, SLICE_BILLS, SLICE_TRADING, SLICE_FEES, SLICE_CASH} <= kinds
    assert SLICE_INTEREST not in kinds
    by_kind = {s.kind: s for s in shown.by_holding if s.kind != SLICE_HOLDING}
    assert by_kind[SLICE_FEES].gain == D("-3.96")
    assert by_kind[SLICE_FEES].name == "Fees"
    assert by_kind[SLICE_CASH].name == "Cash & FX"
    assert any(s.symbol == "ACME" and s.gain < 0 for s in shown.by_holding)
    assert any(s.symbol == "DAYT" and s.gain > 0 for s in shown.by_holding)

    assert len(shown.returns) == len(shown.values)
    assert shown.returns[-1] == shown.totals.twr
    for idx, returned in enumerate(shown.returns):
        assert sum((s.contributions[idx] for s in shown.by_holding), D(0)) == (returned or D(0))
    for acct_slice in shown.by_account:
        assert len(acct_slice.returns) == len(shown.values)
        assert acct_slice.returns[-1] == acct_slice.twr
    for item in shown.by_holding:
        if item.kind in (SLICE_HOLDING, SLICE_BILLS):
            assert len(item.returns) == len(shown.values)
            assert item.returns[-1] == item.twr
        else:
            assert item.returns == ()


def test_selecting_specific_accounts_or_all_accounts_filters_portfolio(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(option_trade("300", day(10))),
        account(
            "migros",
            "Migros",
            "CHF",
            "5000",
            spent(
                "12",
                day(20),
                account="Migros",
                currency="CHF",
                kind=Kind.INTEREST,
                category=categories.INTEREST,
            ),
            spent(
                "-400",
                day(22),
                account="Migros",
                currency="CHF",
                kind=Kind.INTERNAL,
            ),
        ),
    )
    close(
        conn,
        account(
            "tastytrade",
            "Tastytrade",
            "USD",
            "2000",
            spent(
                "-90",
                day(15),
                account="Tastytrade",
                currency="USD",
                kind=Kind.TRADING,
                category=categories.TRADING,
            ),
        ),
        owner=PARTNER,
    )
    staging.stage(conn, certified(certificate(day(10), "20000")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    rate(conn, "USD", day(1, 8), "1.00")

    ibkr_only = portfolio_performance.run(
        conn, currency="CHF", range_="all", selected={f"{OWNER}:IBKR"}
    )
    assert ibkr_only.totals is not None
    assert ibkr_only.totals.gain == D("300.00")
    assert [s.name for s in ibkr_only.by_account] == ["IBKR"]

    partner_fallback = portfolio_performance.run(
        conn, owner=PARTNER, currency="CHF", range_="all", selected={f"{OWNER}:IBKR"}
    )
    assert partner_fallback.totals is not None
    assert partner_fallback.totals.gain == D("-90.00")

    everyone_all = portfolio_performance.run(
        conn, currency="CHF", range_="all", selected={ALL_ACCOUNTS}
    )
    assert everyone_all.totals is not None
    assert everyone_all.totals.gain == D("222.00")
    assert len(everyone_all.notes) == 1

    none_chosen = portfolio_performance.run(conn, currency="CHF", range_="all", selected=set())
    assert none_chosen.totals is None
    assert len(none_chosen.accounts) == 4

    with pytest.raises(query.QueryError, match="No account named"):
        portfolio_performance.run(conn, currency="CHF", selected={"Unknown"})


def test_missing_exchange_rate_leaves_out_affected_account_without_failing(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(option_trade("120", day(10))),
        account("finpension", "Pillar 3a", "CHF", "4000"),
    )
    shown = portfolio_performance.run(conn, currency="CHF", range_="all")
    assert shown.totals is not None
    assert shown.totals.gain == D("0.00")
    assert shown.left_out == (f"IBKR ({OWNER})",)
    assert len(shown.missing) == 1


def test_top_slices_ranks_by_largest_magnitude_and_aggregates_others(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(
            bought("AAA", "10", "-1000", day(5)),
            bought("BBB", "10", "-1000", day(5)),
            bought("CCC", "10", "-1000", day(5)),
            option_trade("-450", day(12)),
        ),
    )
    for ticker, end_price in (("AAA", "130"), ("BBB", "105"), ("CCC", "98")):
        price(conn, ticker, day(5), "100")
        price(conn, ticker, day(25), end_price)

    shown = portfolio_performance.run(conn, currency="USD", range_="all")
    assert [s.symbol or s.kind for s in shown.by_holding] == [
        SLICE_TRADING,
        "AAA",
        "BBB",
        "CCC",
    ]
    cut = top_slices(shown.by_holding, top=2)
    assert [s.symbol or s.kind for s in cut] == [SLICE_TRADING, "AAA", SLICE_OTHERS]
    assert cut[-1].gain == D("30.00")
    assert cut[-1].returns == ()
    for idx, total_val in enumerate(shown.values):
        assert sum((s.values[idx] for s in cut), D(0)) == total_val


def test_slice_contributions_add_up_to_the_portfolio_return(conn: sqlite3.Connection) -> None:
    close(
        conn,
        ibkr(
            deposit("5000", day(1)),
            bought("AAA", "10", "-1000", day(5)),
            bought("BBB", "10", "-1000", day(5)),
            deposit("2000", day(15)),
            bought("CCC", "10", "-1000", day(16)),
            option_trade("-450", day(12)),
        ),
    )
    for ticker, start_price, end_price in (
        ("AAA", "100", "130"),
        ("BBB", "100", "105"),
        ("CCC", "100", "98"),
    ):
        price(conn, ticker, day(5), start_price)
        price(conn, ticker, day(20), end_price)

    shown = portfolio_performance.run(conn, currency="USD", range_="all")
    assert shown.totals is not None
    assert shown.totals.twr is not None
    for breakdown in (shown.by_holding, shown.by_account, top_slices(shown.by_holding, top=2)):
        for idx, returned in enumerate(shown.returns):
            added = sum((s.contributions[idx] for s in breakdown), D(0))
            assert added == (returned or D(0))
    points = {s.symbol or s.kind: s.contributions[-1] for s in shown.by_holding}
    assert points["AAA"] > points["BBB"] > 0 > points["CCC"]
    assert points[SLICE_TRADING] < 0


def test_holdings_past_the_most_the_chart_shows_come_summed_into_others(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    close(
        conn,
        ibkr(
            bought("AAA", "10", "-1000", day(5)),
            bought("BBB", "10", "-1000", day(5)),
            bought("CCC", "10", "-1000", day(5)),
            option_trade("-450", day(12)),
        ),
    )
    for ticker, end_price in (("AAA", "130"), ("BBB", "105"), ("CCC", "98")):
        price(conn, ticker, day(5), "100")
        price(conn, ticker, day(25), end_price)
    every = portfolio_performance.run(conn, currency="USD", range_="all")

    monkeypatch.setattr(portfolio_performance, "MAX_TOP", 2)
    shown = portfolio_performance.run(conn, currency="USD", range_="all")

    assert [s.symbol or s.kind for s in shown.by_holding] == [SLICE_TRADING, "AAA", SLICE_OTHERS]
    kept = shown.by_holding[1]
    assert kept == every.by_holding[1]
    assert kept.twr is not None
    assert kept.returns
    others = shown.by_holding[-1]
    assert others.gain == D("30.00")
    assert (others.twr, others.returns) == (None, ())
    assert (shown.totals, shown.values, shown.returns) == (
        every.totals,
        every.values,
        every.returns,
    )
    for idx, total_val in enumerate(shown.values):
        assert sum((s.values[idx] for s in shown.by_holding), D(0)) == total_val


def test_pre_history_bill_unpaired_fx_and_pillar2_certificate_steps(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(
            bill_buy("912797ZZ1", "1000", "990", day(30), day(1)),
            *ibkr_bill_maturity("912797YY2", "5000", "4900", "100", day(15)),
        ),
        account(
            "revolut",
            "Revolut CHF",
            "CHF",
            "1000",
            spent(
                "-50",
                day(10),
                account="Revolut CHF",
                currency="CHF",
                kind=Kind.FX,
                category=categories.buy("EUR"),
            ),
            spent(
                "-0.50",
                day(10),
                account="Revolut CHF",
                currency="CHF",
                kind=Kind.COMMISSION,
                category=categories.FEES,
            ),
        ),
    )
    staging.stage(conn, certified(certificate(day(5), "30000")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    staging.stage(conn, certified(certificate(day(20), "35000")), NOW)
    staging.commit(conn, owner=OWNER, now=NOW)
    rate(conn, "USD", day(1, 8), "1.00")

    shown = portfolio_performance.run(conn, currency="CHF", range_="all", selected={ALL_ACCOUNTS})
    by_acct = {s.name: (s.gain, s.twr) for s in shown.by_account}
    assert by_acct["Revolut"] == (D("-0.50"), D("-0.05"))
    assert by_acct["Pillar 2 AXA"] == (D("0.00"), None)
    by_acct_slice = {s.name: s for s in shown.by_account}
    assert by_acct_slice["Revolut"].returns[-1] == D("-0.05")
    assert by_acct_slice["Pillar 2 AXA"].returns == ()

    bills_slice = next(s for s in shown.by_holding if s.kind == SLICE_BILLS)
    assert D("9.00") < bills_slice.gain <= D("10.00")
    assert bills_slice.twr is not None
    assert bills_slice.twr < D("2.00")
    assert len(bills_slice.returns) == len(shown.values)
    assert bills_slice.returns[-1] == bills_slice.twr

    by_kind = {s.kind: s for s in shown.by_holding}
    assert by_kind[SLICE_INTEREST].gain == D("100.00")
    assert by_kind[SLICE_INTEREST].returns == ()
    assert by_kind[SLICE_FEES].gain == D("-0.50")
    assert by_kind[SLICE_FEES].returns == ()


def test_baselines_are_off_by_default_and_simulate_selected_account_flows_when_chosen(
    conn: sqlite3.Connection,
) -> None:
    close(conn, ibkr(deposit("1000", day(10)), option_trade("250", day(20))))
    for sym, start_p, end_p in (
        ("VOO", "100", "110"),
        ("URTH", "100", "120"),
        ("BNDW", "100", "105"),
    ):
        conn.execute(
            "INSERT INTO instruments (symbol, type, currency, price_symbol) "
            "VALUES (?, 'etf', 'USD', ?)",
            (sym, sym),
        )
        price(conn, sym, day(28, 8), start_p)
        price(conn, sym, day(30), end_p)

    by_default = portfolio_performance.run(
        conn, currency="USD", range_="1m", extra_benchmarks=("CHSPI.SW",)
    )
    assert by_default.baselines == ()
    assert by_default.missing_baselines == ()
    assert any(spec.key == "CHSPI.SW" for spec in by_default.available_baselines)

    compared = portfolio_performance.run(
        conn,
        currency="USD",
        range_="1m",
        compare=("sp500", "60_40", "nasdaq", "chspi.sw"),
        extra_benchmarks=("CHSPI.SW",),
    )
    assert [b.key for b in compared.baselines] == ["sp500", "60_40"]
    assert compared.missing_baselines == ("nasdaq", "CHSPI.SW")
    sp500, sixty_forty = compared.baselines
    assert sp500.values[0] == D("0.00")
    assert sp500.gain == D("1100.00")
    assert sp500.end == D("12100.00")
    assert sp500.returned == D("10.00")
    assert len(sp500.returns) == len(compared.values)
    assert sp500.returns[-1] == sp500.returned
    assert sixty_forty.gain == D("1540.00")
    assert sixty_forty.returned == D("14.00")
    assert len(sixty_forty.returns) == len(compared.values)
    assert sixty_forty.returns[-1] == sixty_forty.returned

    with pytest.raises(query.QueryError, match="No baseline named"):
        portfolio_performance.run(conn, currency="USD", compare=("unknown_index",))


def test_calendar_year_bounds_gains_and_trading_and_handles_out_of_history(
    conn: sqlite3.Connection,
) -> None:
    jul_2025 = date(2025, 7, 1)
    sep_2026 = date(2026, 9, 1)
    close(
        conn,
        ibkr(
            bought("AAA", "10", "-1000", date(2025, 7, 10)),
            option_trade("120", date(2025, 7, 20)),
            month=jul_2025,
        ),
        month=jul_2025,
    )
    close(
        conn,
        ibkr(
            option_trade("500", date(2026, 9, 12)),
            opening="9120",
            month=sep_2026,
        ),
        month=sep_2026,
    )
    price(conn, "AAA", date(2025, 7, 10), "100")
    price(conn, "AAA", date(2025, 12, 31), "110")
    price(conn, "AAA", date(2026, 9, 30), "140")

    y2025 = portfolio_performance.run(conn, currency="USD", range_="2025")
    assert (y2025.first, y2025.last) == (date(2025, 6, 30), date(2025, 12, 31))
    assert y2025.totals is not None
    # 10 shares +100 + 2025 trading +120 = +220 (excludes 2026 price move and 2026 trading +500).
    assert y2025.totals.gain == D("220.00")
    by_key = {s.key: s.gain for s in y2025.by_holding}
    assert by_key[SLICE_TRADING] == D("120.00")
    assert len(y2025.values) == (date(2025, 12, 31) - date(2025, 6, 29)).days + 1

    y2024 = portfolio_performance.run(conn, currency="USD", range_="2024")
    assert (y2024.first, y2024.last, y2024.totals, y2024.values) == (None, None, None, ())
    assert y2024.accounts  # account choices remain available even when range has no overlap


def test_options_realised_and_mtm_pnl_fold_into_trading_with_futures(
    conn: sqlite3.Connection,
) -> None:
    open_opt = OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20))
    closed_opt = OptionContract("/NQZ6", date(2026, 10, 16), D(22000), "put", D(20))
    rows = (
        bought(
            "NQ 16OCT26 21500 P",
            "-1",
            "910",
            day(10),
            price=D("45.5"),
            asset_tab="Options",
            option=open_opt,
            position_effect="open",
        ),
        bought(
            "NQ 16OCT26 22000 P",
            "-1",
            "1710",
            day(12),
            price=D("85.5"),
            asset_tab="Options",
            option=closed_opt,
            position_effect="open",
        ),
        bought(
            "NQ 16OCT26 22000 P",
            "1",
            "-805",
            day(20),
            price=D("40.25"),
            asset_tab="Options",
            option=closed_opt,
            position_effect="close",
        ),
        option_trade("50", day(22), symbol="MESZ6"),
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
            option=open_opt,
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=held)))

    perf = portfolio_performance.run(conn, currency="USD", range_="all")
    assert perf.totals is not None
    assert perf.totals.gain == D("1060.00")
    by_key = {s.key: s for s in perf.by_holding}
    assert set(by_key) == {SLICE_TRADING}
    trading = by_key[SLICE_TRADING]
    assert (trading.kind, trading.name, trading.gain) == (SLICE_TRADING, "Trading", D("1060.00"))
    assert (trading.twr, trading.twr_since, trading.returns) == (None, None, ())
    assert trading.contributions[-1] == perf.totals.twr
    assert all(not s.key.endswith(":Options") for s in perf.by_holding)
    assert SLICE_CASH not in by_key
    for idx, day_total in enumerate(perf.values):
        assert sum((s.values[idx] for s in perf.by_holding), D(0)) == day_total
        assert sum((s.contributions[idx] for s in perf.by_holding), D(0)) == (
            perf.returns[idx] or D(0)
        )


def test_options_count_apart_from_the_shares_of_their_underlying_and_its_dividends(
    conn: sqlite3.Connection,
) -> None:
    put = OptionContract("WIDG", date(2026, 10, 16), D(90), "put", D(100))
    sold = {"asset_tab": "Options", "option": put}
    close(
        conn,
        ibkr(
            bought("WIDG 16OCT26 90 P", "-1", "300", day(3), position_effect="open", **sold),
            bought("WIDG 16OCT26 90 P", "1", "-100", day(15), position_effect="close", **sold),
            bought("WIDG", "10", "-1000", day(5)),
            spent(
                "25",
                day(20),
                account="IBKR USD",
                currency="USD",
                kind=Kind.DIVIDEND,
                category=categories.DIVIDENDS,
                counterparty="WIDG",
            ),
        ),
    )
    price(conn, "WIDG", day(5), "100")
    price(conn, "WIDG", day(25), "110")

    perf = portfolio_performance.run(conn, currency="USD", range_="all")

    by_key = {s.key: s for s in perf.by_holding}
    assert set(by_key) == {f"holding:WIDG:USD:{ETFS}", SLICE_TRADING}
    assert by_key[f"holding:WIDG:USD:{ETFS}"].gain == D("125.00")
    trading = by_key[SLICE_TRADING]
    assert (trading.name, trading.gain) == ("Trading", D("200.00"))
    assert (trading.twr, trading.twr_since, trading.returns) == (None, None, ())
    for idx, day_total in enumerate(perf.values):
        assert sum((s.values[idx] for s in perf.by_holding), D(0)) == day_total
        assert sum((s.contributions[idx] for s in perf.by_holding), D(0)) == (
            perf.returns[idx] or D(0)
        )


def test_option_open_across_range_start_attributes_in_range_pnl_to_trading(
    conn: sqlite3.Connection,
) -> None:
    aug = date(2026, 8, 1)
    short_put = OptionContract("ACME", date(2026, 10, 16), D(100), "put", D(100))
    long_call = OptionContract("ACME", date(2026, 11, 20), D(120), "call", D(100))
    expired_call = OptionContract("ZETA", date(2026, 9, 18), D(80), "call", D(100))
    aug_stmt = ibkr(
        bought(
            "ACME 16OCT26 100 P",
            "-1",
            "500",
            day(10, 8),
            price=D("5"),
            asset_tab="Options",
            option=short_put,
            position_effect="open",
        ),
        bought(
            "ZETA 18SEP26 80 C",
            "-1",
            "120",
            day(15, 8),
            price=D("1.2"),
            asset_tab="Options",
            option=expired_call,
            position_effect="open",
        ),
        opening="5000",
        month=aug,
    )
    aug_held = (
        Holding(
            "IBKR USD",
            "ACME 16OCT26 100 P",
            "USD",
            D(-1),
            D("3.5"),
            D(-350),
            "Options",
            option=short_put,
        ),
        Holding(
            "IBKR USD",
            "ZETA 18SEP26 80 C",
            "USD",
            D(-1),
            D("0.8"),
            D(-80),
            "Options",
            option=expired_call,
        ),
    )
    close(
        conn,
        replace(aug_stmt, extraction=replace(aug_stmt.extraction, holdings=aug_held)),
        month=aug,
    )

    transfer_in = SecurityTrade.from_transaction(
        spent(
            "0",
            day(12),
            account="IBKR USD",
            currency="USD",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
        ticker="ACME 20NOV26 120 C",
        quantity=D("1"),
        price=D("4"),
        cost=D("400"),
        asset_tab="Options",
        option=long_call,
    )
    sep_stmt = ibkr(
        bought(
            "ACME 16OCT26 100 P",
            "1",
            "-150",
            day(10),
            price=D("1.5"),
            asset_tab="Options",
            option=short_put,
            position_effect="close",
        ),
        bought(
            "ZETA 18SEP26 80 C",
            "1",
            "0",
            day(18),
            price=D("0"),
            asset_tab="Options",
            option=expired_call,
            position_effect="close",
        ),
        transfer_in,
        option_trade("-30", day(20), symbol="MESZ6"),
        opening="5620",
    )
    sep_held = (
        Holding(
            "IBKR USD",
            "ACME 20NOV26 120 C",
            "USD",
            D(1),
            D("5.2"),
            D(520),
            "Options",
            option=long_call,
        ),
    )
    close(conn, replace(sep_stmt, extraction=replace(sep_stmt.extraction, holdings=sep_held)))
    price(conn, "ACME 20NOV26 120 C", day(12), "4.0")

    perf = portfolio_performance.run(conn, currency="USD", range_="1m")
    assert perf.totals is not None
    # In-range gains:
    # - Short put marked -350 on Aug 31, closed for -150 on Sep 10 -> +200
    # - Short call marked -80 on Aug 31, expired at 0 on Sep 18 -> +80
    # - Long call transferred in at 400 on Sep 12, marked 520 on Sep 30 -> +120
    # - Futures Kind.TRADING -> -30
    assert perf.totals.gain == D("370.00")
    by_key = {s.key: s for s in perf.by_holding}
    assert set(by_key) == {SLICE_TRADING}
    trading = by_key[SLICE_TRADING]
    assert (trading.name, trading.gain) == ("Trading", D("370.00"))
    assert (trading.twr, trading.twr_since, trading.returns) == (None, None, ())
    assert SLICE_CASH not in by_key
    for idx, day_total in enumerate(perf.values):
        assert sum((s.values[idx] for s in perf.by_holding), D(0)) == day_total
        assert sum((s.contributions[idx] for s in perf.by_holding), D(0)) == (
            perf.returns[idx] or D(0)
        )


def test_multi_currency_sub_accounts_selection_slice_naming_and_fx_flows(
    conn: sqlite3.Connection,
) -> None:
    # Revolut CHF and Revolut EUR open in Aug with 1000 each, then do an FX exchange on Sep 10:
    # CHF: starts 1000, sends -100 CHF (kind=fx) -> ends 900.
    # EUR: starts 1000, receives +100 EUR (kind=fx) -> ends 1100.
    # EUR/CHF rate moves from 0.90 to 1.00 on Sep 20 -> EUR gains +110 CHF over September.
    aug = date(2026, 8, 1)
    close(
        conn,
        account("revolut", "Revolut CHF", "CHF", "1000", month=aug),
        account("revolut", "Revolut EUR", "EUR", "1000", month=aug),
        month=aug,
    )
    chf_fx = Transaction(
        date=day(10),
        booking_date=day(10),
        amount=D("-100"),
        currency="CHF",
        description="FX to EUR",
        counterparty="Revolut",
        account="Revolut CHF",
        kind=Kind.FX,
        category=categories.OWN_TRANSFER,
        source_file="rev_chf.tsv",
        source_ref="fx1",
    )
    eur_fx = Transaction(
        date=day(10),
        booking_date=day(10),
        amount=D("100"),
        currency="EUR",
        description="FX from CHF",
        counterparty="Revolut",
        account="Revolut EUR",
        kind=Kind.FX,
        category=categories.OWN_TRANSFER,
        source_file="rev_eur.tsv",
        source_ref="fx2",
    )
    close(
        conn,
        account("revolut", "Revolut CHF", "CHF", "1000", chf_fx, month=SEPTEMBER),
        account("revolut", "Revolut EUR", "EUR", "1000", eur_fx, month=SEPTEMBER),
        month=SEPTEMBER,
    )
    rate(conn, "EUR", day(1, 8), "0.90")
    rate(conn, "EUR", day(20), "1.00")

    # Selecting parent `Lukas:Revolut` includes both sub-accounts and cancels paired FX internally.
    both = portfolio_performance.run(
        conn, currency="CHF", range_="1m", selected={f"{OWNER}:Revolut"}
    )
    rev_choice = next(c for c in both.accounts if c.name == "Revolut")
    assert [(s.name, s.currency, s.included) for s in rev_choice.sub_accounts] == [
        ("Revolut CHF", "CHF", True),
        ("Revolut EUR", "EUR", True),
    ]
    assert both.totals is not None
    # Start: 1000 CHF + 1000*0.90 = 1900; End: 900 CHF + 1100*1.00 = 2000; FX net_flows = 0.
    assert (both.totals.start, both.totals.end, both.totals.net_flows, both.totals.gain) == (
        D("1900.00"),
        D("2000.00"),
        D("0.00"),
        D("100.00"),
    )
    assert [(s.key, s.name) for s in both.by_account] == [(f"{OWNER}:Revolut", "Revolut")]

    # Selecting ONLY `Lukas:Revolut EUR` marks CHF unchecked, names slice `Revolut EUR`, and
    # counts the +100 EUR FX leg as an external inflow (+90 CHF at Sep 10 rate 0.90).
    eur_only = portfolio_performance.run(
        conn, currency="CHF", range_="1m", selected={f"{OWNER}:Revolut EUR"}
    )
    rev_partial = next(c for c in eur_only.accounts if c.name == "Revolut")
    assert [(s.name, s.included) for s in rev_partial.sub_accounts] == [
        ("Revolut CHF", False),
        ("Revolut EUR", True),
    ]
    assert eur_only.totals is not None
    # Start: 900 CHF, inflow: +90 CHF (100 EUR @ 0.90), End: 1100 CHF -> gain: +110 CHF.
    assert (
        eur_only.totals.start,
        eur_only.totals.end,
        eur_only.totals.net_flows,
        eur_only.totals.gain,
    ) == (D("900.00"), D("1100.00"), D("90.00"), D("110.00"))
    assert [(s.key, s.name) for s in eur_only.by_account] == [
        (f"{OWNER}:Revolut EUR", "Revolut EUR")
    ]

    # Bare unambiguous sub-account name also works; unknown sub-account raises QueryError.
    bare = portfolio_performance.run(conn, currency="CHF", range_="1m", selected={"Revolut CHF"})
    assert [(s.key, s.name) for s in bare.by_account] == [(f"{OWNER}:Revolut CHF", "Revolut CHF")]
    assert bare.totals is not None
    assert (bare.totals.net_flows, bare.totals.gain) == (D("-100.00"), D("0.00"))

    with pytest.raises(query.QueryError, match="No account named 'Lukas:Revolut JPY'"):
        portfolio_performance.run(
            conn, currency="CHF", range_="1m", selected={f"{OWNER}:Revolut JPY"}
        )


def test_series_and_history_bounds_cover_normal_delayed_sampled_empty_and_out_of_range(
    conn: sqlite3.Connection,
) -> None:
    # Start in early 2025 with small cash (below FLOOR), then deposit and buy later in 2026
    # so the full span exceeds WEEKLY_AFTER (400 days) and delayed TWR is exercised.
    early = date(2025, 1, 1)
    close(
        conn,
        ibkr(opening="50", month=early),
        month=early,
    )
    close(
        conn,
        ibkr(
            deposit("1000", day(10)),
            bought("WIDG", "10", "-1000", day(10)),
            opening="50",
            month=SEPTEMBER,
        ),
        month=SEPTEMBER,
    )
    price(conn, "WIDG", day(10), "100")
    price(conn, "WIDG", day(25), "115")
    conn.execute(
        "INSERT INTO instruments (symbol, type, currency, price_symbol) "
        "VALUES ('VOO', 'etf', 'USD', 'VOO')"
    )
    price(conn, "VOO", date(2024, 12, 30), "100")
    price(conn, "VOO", day(9), "100")
    price(conn, "VOO", day(30), "110")

    # 1. Normal 1m range with delayed TWR (starts on Sep 10) and benchmark returns.
    month_view = portfolio_performance.run(conn, currency="USD", range_="1m", compare=("sp500",))
    assert month_view.history_first == date(2024, 12, 31)
    assert month_view.history_last == date(2026, 9, 30)
    assert month_view.totals is not None
    assert month_view.totals.since == day(10)
    assert len(month_view.series) == len(month_view.values)
    assert month_view.series[0].day == month_view.base
    assert month_view.series[-1].day == month_view.last
    assert month_view.series[0].value == month_view.totals.start
    assert month_view.series[-1].value == month_view.totals.end
    assert month_view.series[-1].invested == month_view.totals.start + month_view.totals.net_flows
    assert month_view.series[-1].value - month_view.series[-1].invested == month_view.totals.gain
    assert month_view.series[0].twr is None
    assert month_view.series[-1].twr == month_view.totals.twr
    assert month_view.series[-1].benchmarks == ()
    assert month_view.series[-1].benchmark_returns == (month_view.baselines[0].returned,)

    # 2. Long range (`all`, > 400 days) samples weekly while keeping first and last endpoints.
    long_view = portfolio_performance.run(conn, currency="USD", range_="all", compare=("sp500",))
    assert long_view.totals is not None
    assert len(long_view.values) > 400
    assert len(long_view.series) < len(long_view.values)
    assert long_view.series[0].day == long_view.base
    assert long_view.series[-1].day == long_view.last
    assert long_view.series[-1].value == long_view.totals.end
    assert long_view.series[-1].twr == long_view.totals.twr
    assert long_view.series[-1].benchmark_returns == (long_view.baselines[0].returned,)

    # 3. Out-of-range calendar year preserves history_first/history_last with empty series.
    out_of_range = portfolio_performance.run(conn, currency="USD", range_="2023")
    assert out_of_range.totals is None
    assert out_of_range.series == ()
    assert out_of_range.history_first == date(2024, 12, 31)
    assert out_of_range.history_last == date(2026, 9, 30)

    # 4. Empty account selection (`accounts='none'`) preserves history bounds and empty series.
    none_selected = portfolio_performance.run(conn, currency="USD", range_="1m", selected=set())
    assert none_selected.totals is None
    assert none_selected.series == ()
    assert none_selected.history_first == date(2024, 12, 31)
    assert none_selected.history_last == date(2026, 9, 30)


def test_portfolio_performance_edge_cases_and_fallbacks(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. top_slices returns input unchanged when len(slices) <= limit.
    s1 = portfolio_performance.Slice("k1", "holding", "K1", D("10"), (D("0"), D("10")))
    assert portfolio_performance.top_slices([s1], top=5) == (s1,)

    # 2. _finalize_slices drops zero cash, interest, and fees slices when drop_zero_cash=True.
    zero_slices = [
        portfolio_performance._ExactSlice(key=kind, kind=kind, name=kind, exact=[D("0"), D("0")])
        for kind in (SLICE_CASH, SLICE_INTEREST, SLICE_FEES)
    ]
    assert (
        portfolio_performance._finalize_slices(zero_slices, [D("0"), D("0")], drop_zero_cash=True)
        == ()
    )

    # 3. _raw_stem / _conflicting_stems handle source=None and duplicate raw stem names.
    a_no_src = portfolio_performance._AccountRow(1, OWNER, "IBKR USD", "broker", "USD", None)
    a_stem = portfolio_performance._AccountRow(2, OWNER, "IBKR", "broker", "CHF", "ibkr")
    a_suffixed = portfolio_performance._AccountRow(3, OWNER, "IBKR USD", "broker", "USD", "ibkr")
    raw_names = {(OWNER, "IBKR"), (OWNER, "IBKR USD")}
    assert portfolio_performance._raw_stem(a_no_src, raw_names) is None
    assert portfolio_performance._raw_stem(a_suffixed, raw_names) is None
    assert portfolio_performance._raw_stem(a_stem, raw_names) is None

    # 4. _external_flows returns {} when active_groups has no member IDs.
    assert portfolio_performance._external_flows(conn, [], [day(1)]) == {}

    # 5. Missing FX rate for every active account yields totals=None and left_out populated.
    close(
        conn,
        ibkr(
            deposit("1000", day(5)),
            bought("WIDG", "10", "-1000", day(5)),
            opening="0",
            month=SEPTEMBER,
        ),
        month=SEPTEMBER,
    )
    price(conn, "WIDG", day(5), "100")
    price(conn, "WIDG", day(30), "110")
    no_fx = portfolio_performance.run(conn, currency="EUR", range_="1m")
    assert no_fx.totals is None
    assert no_fx.missing
    assert no_fx.left_out

    # 6. Empty grouped accounts returns empty PortfolioPerformance even when networth is set.
    monkeypatch.setattr(portfolio_performance, "_group_accounts", lambda *_a: [])
    empty_grouped = portfolio_performance.run(conn, currency="USD", range_="1m")
    assert empty_grouped.totals is None
    assert empty_grouped.accounts == ()
    monkeypatch.undo()

    # 7. _daily_worth marks instrument arrivals on or after days[0] as late flows.
    span_days = (day(1), day(2))
    valued = networth.Valued(
        days=span_days,
        series=(),
        notes=(),
        security_notes=(),
        through={OWNER: day(2)},
    )
    span = portfolio_performance._Span(
        valued=valued,
        accounts={},
        rates={},
        currency="USD",
        start=0,
        stop=2,
        first=day(1),
        last=day(2),
        floor=[D("100"), D("100")],
    )
    inst_series = networth.Series(
        owner=OWNER,
        account_id=1,
        asset="Stocks",
        currency="USD",
        values=[D("0"), D("100")],
        instrument_id=42,
        arrival=(day(2), D("100")),
    )
    daily = portfolio_performance._daily_worth([1], {1: [inst_series]}, {}, span)
    assert daily.late == [D("0"), D("100")]

    # 8. _holding_lookup handles multiple accounts of the same holder and flow-only holdings.
    span_with_accts = portfolio_performance._Span(
        valued=valued,
        accounts={1: a_suffixed, 2: a_stem},
        rates={},
        currency="USD",
        start=0,
        stop=2,
        first=day(1),
        last=day(2),
        floor=[D("100"), D("100")],
    )
    h_key1 = ("WIDG", "USD", "Stocks")
    h_key2 = ("FLOW", "USD", "Stocks")
    buckets = portfolio_performance._SecurityBuckets(
        instruments={},
        holding_series={
            h_key1: [
                inst_series,
                networth.Series(OWNER, 2, "Stocks", "USD", [D("0"), D("0")]),
            ],
            h_key2: [],
        },
        holding_flows={h_key2: [portfolio_performance._Flow(day(1), "USD", D("10"))]},
        bill_flows=[],
    )
    by_acct, by_holder = portfolio_performance._holding_lookup(
        span_with_accts, {(OWNER, "IBKR"), (OWNER, "IBKR USD")}, buckets, {1, 2}
    )
    assert by_acct[1, "WIDG"] == [h_key1]
    assert (OWNER, "IBKR USD") in {h for h, _ in by_holder}

    # 9. _build_holding_slices skips inactive holdings and inactive bill series.
    inactive_res = portfolio_performance._build_holding_slices(
        conn,
        span_with_accts,
        kept_ids=set(),
        exact_total=[D("0"), D("0")],
        weights=[D("0"), D("0")],
    )
    assert inactive_res == ()


@pytest.mark.parametrize(("start", "stop"), [(-1, 4), (0, 4), (1, 4), (2, 3), (3, 4)])
def test_a_holding_over_the_range_is_what_its_every_day_has_in_the_range(
    start: int, stop: int
) -> None:
    span_days = (day(1), day(2), day(3), day(4))
    span = portfolio_performance._Span(
        valued=networth.Valued(
            days=span_days, series=(), notes=(), security_notes=(), through={OWNER: day(4)}
        ),
        accounts={},
        rates={"CHF": [D(1)] * 4, "EUR": [D("1.1"), D("1.2"), D("1.0"), D("0.9")]},
        currency="CHF",
        start=start,
        stop=stop,
        first=day(1),
        last=day(4),
        floor=[D(100)] * 4,
    )

    def held(values: list[str], arrival: tuple[date, Decimal] | None) -> networth.Series:
        return networth.Series(
            owner=OWNER,
            account_id=1,
            asset="Stocks",
            currency="EUR",
            values=[D(value) for value in values],
            instrument_id=7,
            arrival=arrival,
        )

    series = [
        held(["0", "0", "50", "60"], (day(3), D("50"))),  # moved in during the range
        held(["30", "0", "0", "0"], None),  # held only before most ranges
    ]
    flows = [
        portfolio_performance._Flow(day(1), "EUR", D("30")),
        portfolio_performance._Flow(day(2), "EUR", D("-31"), at_close=True),
        portfolio_performance._Flow(day(4), "CHF", D("5")),
    ]

    every = portfolio_performance._daily_worth([0], {0: series}, {0: flows}, span)
    assert portfolio_performance._series_days(series, flows, span) == every.slice(start, stop)


def test_interest_and_fees_slices_net_exclude_bill_splits_and_external_flows(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    tasty_buy = SecurityTrade.from_transaction(
        spent(
            "-985",
            day(3),
            account="Tastytrade",
            currency="USD",
            kind=Kind.SECURITY_TRADE,
            category=categories.INVESTMENTS,
            source_file="tasty.csv",
        ),
        ticker="912797TT1",
        quantity=D("1000"),
        price=D("98.5"),
        cost=D("985"),
        asset_tab="Bonds",
        maturity=day(16),
    )
    tasty_mat = SecurityTrade.from_transaction(
        spent(
            "1000",
            day(16),
            account="Tastytrade",
            currency="USD",
            kind=Kind.SECURITY_TRADE,
            category=categories.INVESTMENTS,
            counterparty="912797TT1",
            source_file="tasty.csv",
        ),
        ticker="912797TT1",
        quantity=D("-1000"),
        price=D("100"),
        cost=D("-1000"),
        asset_tab="Bonds",
        maturity=day(16),
    )
    close(
        conn,
        ibkr(
            bill_buy("912797AA1", "1000", "980", day(14), day(2)),
            *ibkr_bill_maturity("912797AA1", "1000", "980", "20", day(14)),
            *ibkr_bill_maturity("912797UN1", "500", "488", "12", day(15)),
            spent(
                "30",
                day(6),
                account="IBKR USD",
                currency="USD",
                kind=Kind.INTEREST,
                category=categories.INTEREST,
            ),
            spent(
                "-7.50",
                day(18),
                account="IBKR USD",
                currency="USD",
                kind=Kind.INTEREST,
                category=categories.INTEREST,
            ),
            spent(
                "-4",
                day(8),
                account="IBKR USD",
                currency="USD",
                kind=Kind.COMMISSION,
                category=categories.FEES,
            ),
            spent(
                "1.25",
                day(20),
                account="IBKR USD",
                currency="USD",
                kind=Kind.COMMISSION,
                category=categories.FEES,
            ),
            spent(
                "50",
                day(10),
                account="IBKR USD",
                currency="USD",
                kind=Kind.INCOME,
                category=categories.INTEREST,
            ),
            spent(
                "-25",
                day(12),
                account="IBKR USD",
                currency="USD",
                kind=Kind.EXPENSE,
                category=categories.FEES,
            ),
        ),
        account("tastytrade", "Tastytrade", "USD", "2000", tasty_buy, tasty_mat),
    )
    split_count = conn.execute(
        "SELECT count(*) FROM transactions WHERE split_of IS NOT NULL AND kind = 'interest'"
    ).fetchone()[0]
    assert split_count == 1

    rate(conn, "USD", day(1, 8), "0.90")
    rate(conn, "USD", day(22), "0.95")

    shown = portfolio_performance.run(conn, currency="CHF", range_="all")
    assert shown.totals is not None
    by_kind = {s.kind: s for s in shown.by_holding}
    assert {SLICE_BILLS, SLICE_INTEREST, SLICE_FEES, SLICE_CASH} == set(by_kind)

    assert by_kind[SLICE_INTEREST].name == "Interest"
    assert by_kind[SLICE_INTEREST].gain == D("31.05")
    assert (by_kind[SLICE_INTEREST].twr, by_kind[SLICE_INTEREST].twr_since) == (None, None)
    assert by_kind[SLICE_INTEREST].returns == ()

    assert by_kind[SLICE_FEES].name == "Fees"
    assert by_kind[SLICE_FEES].gain == D("-2.48")
    assert (by_kind[SLICE_FEES].twr, by_kind[SLICE_FEES].twr_since) == (None, None)
    assert by_kind[SLICE_FEES].returns == ()

    assert by_kind[SLICE_CASH].name == "Cash & FX"
    assert by_kind[SLICE_CASH].gain > 0
    assert by_kind[SLICE_CASH].returns == ()

    assert by_kind[SLICE_BILLS].gain == D("31.50")

    for idx, day_total in enumerate(shown.values):
        assert sum((s.values[idx] for s in shown.by_holding), D(0)) == day_total
        assert sum((s.contributions[idx] for s in shown.by_holding), D(0)) == (
            shown.returns[idx] or D(0)
        )

    monkeypatch.setattr(portfolio_performance, "MAX_TOP", 2)
    folded = portfolio_performance.run(conn, currency="CHF", range_="all")
    assert any(s.kind == SLICE_OTHERS for s in folded.by_holding)
    for idx, day_total in enumerate(folded.values):
        assert sum((s.values[idx] for s in folded.by_holding), D(0)) == day_total
        assert sum((s.contributions[idx] for s in folded.by_holding), D(0)) == (
            folded.returns[idx] or D(0)
        )


def test_offsetting_and_sub_cent_interest_and_fees_slices_behave_cleanly(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(
            spent(
                "10",
                day(5),
                account="IBKR USD",
                currency="USD",
                kind=Kind.INTEREST,
                category=categories.INTEREST,
            ),
            spent(
                "-10",
                day(15),
                account="IBKR USD",
                currency="USD",
                kind=Kind.INTEREST,
                category=categories.INTEREST,
            ),
            spent(
                "-0.001",
                day(10),
                account="IBKR USD",
                currency="USD",
                kind=Kind.COMMISSION,
                category=categories.FEES,
            ),
        ),
    )
    shown = portfolio_performance.run(conn, currency="USD", range_="all")
    by_kind = {s.kind: s for s in shown.by_holding}
    assert SLICE_INTEREST in by_kind
    assert by_kind[SLICE_INTEREST].gain == D("0.00")
    assert any(v == D("10.00") for v in by_kind[SLICE_INTEREST].values)
    assert SLICE_FEES not in by_kind
    assert SLICE_CASH not in by_kind
    for idx, day_total in enumerate(shown.values):
        assert sum((s.values[idx] for s in shown.by_holding), D(0)) == day_total
        assert sum((s.contributions[idx] for s in shown.by_holding), D(0)) == (
            shown.returns[idx] or D(0)
        )


def test_transaction_gains_skips_after_through_missing_fx_and_empty_kept_ids(
    conn: sqlite3.Connection,
) -> None:
    close(
        conn,
        ibkr(
            spent(
                "15",
                day(5),
                account="IBKR USD",
                currency="USD",
                kind=Kind.INTEREST,
                category=categories.INTEREST,
            ),
            spent(
                "-3",
                day(25),
                account="IBKR USD",
                currency="USD",
                kind=Kind.COMMISSION,
                category=categories.FEES,
            ),
        ),
    )
    accounts = portfolio_performance._load_accounts(conn)
    acct_id = next(iter(accounts))
    span_days = tuple(day(d) for d in range(1, 31))
    valued = networth.Valued(
        days=span_days,
        series=(),
        notes=(),
        security_notes=(),
        through={OWNER: day(10)},
    )
    span_no_fx = portfolio_performance._Span(
        valued=valued,
        accounts=accounts,
        rates={},
        currency="CHF",
        start=-1,
        stop=30,
        first=day(1),
        last=day(30),
        floor=[D(100)] * 30,
    )
    assert portfolio_performance._transaction_gains(conn, span_no_fx, set(), set()) == (
        [D(0)] * 31,
        [D(0)] * 31,
        [D(0)] * 31,
    )
    tr, intr, fees = portfolio_performance._transaction_gains(conn, span_no_fx, {acct_id}, set())
    assert not any(tr)
    assert not any(intr)
    assert not any(fees)

    span_usd = replace(span_no_fx, currency="USD")
    tr, intr, fees = portfolio_performance._transaction_gains(conn, span_usd, {acct_id}, set())
    assert not any(tr)
    assert intr[-1] == D("15")
    assert not any(fees)


def test_closed_zero_balance_sub_account_is_hidden_from_picker_without_distorting_history(
    conn: sqlite3.Connection,
) -> None:
    # Lukas has IBKR CHF, IBKR USD, and IBKR JPY; converts USD -> JPY on day 5, holds JPY through
    # an FX move, and converts JPY -> USD back on day 20 leaving IBKR JPY at 0.00.
    ibkr_file = "IBKR 2026-09.csv"
    rows = (
        spent(
            "1000",
            day(1),
            account="IBKR CHF",
            currency="CHF",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
            source_file=ibkr_file,
        ),
        spent(
            "-1000", day(5), account="IBKR USD", currency="USD", kind=Kind.FX, source_file=ibkr_file
        ),
        spent(
            "100000",
            day(5),
            account="IBKR JPY",
            currency="JPY",
            kind=Kind.FX,
            source_file=ibkr_file,
        ),
        spent(
            "-100000",
            day(20),
            account="IBKR JPY",
            currency="JPY",
            kind=Kind.FX,
            source_file=ibkr_file,
        ),
        spent(
            "1050", day(20), account="IBKR USD", currency="USD", kind=Kind.FX, source_file=ibkr_file
        ),
    )
    balances = [
        CashBalance("IBKR CHF", "CHF", D("1000"), D("2000")),
        CashBalance("IBKR USD", "USD", D("5000"), D("5050")),
        CashBalance("IBKR JPY", "JPY", D("0"), D("0")),
    ]
    close(conn, statement("ibkr", rows, balances, filename=ibkr_file, month=SEPTEMBER))
    rate(conn, "USD", day(1, 8), "0.90")
    rate(conn, "JPY", day(1, 8), "0.009")
    rate(conn, "JPY", day(12), "0.0095")

    before_default = portfolio_performance.run(conn, currency="CHF", range_="all")
    before_parent = portfolio_performance.run(
        conn, currency="CHF", range_="all", selected={f"{OWNER}:IBKR"}
    )
    assert [s.name for s in before_default.accounts[0].sub_accounts] == [
        "IBKR CHF",
        "IBKR JPY",
        "IBKR USD",
    ]

    closing.close(conn, owner=OWNER, account="IBKR JPY", day=day(30))

    after_default = portfolio_performance.run(conn, currency="CHF", range_="all")
    after_parent = portfolio_performance.run(
        conn, currency="CHF", range_="all", selected={f"{OWNER}:IBKR"}
    )
    assert [s.name for s in after_default.accounts[0].sub_accounts] == ["IBKR CHF", "IBKR USD"]
    assert [s.name for s in after_parent.accounts[0].sub_accounts] == ["IBKR CHF", "IBKR USD"]
    # Historical valuation, returns, flows, and slices remain bit-for-bit identical.
    assert after_default.totals == before_default.totals
    assert after_default.values == before_default.values
    assert after_default.returns == before_default.returns
    assert after_default.by_account == before_default.by_account
    assert after_default.by_holding == before_default.by_holding
    assert after_parent.totals == before_parent.totals
    assert after_parent.values == before_parent.values

    # Explicit partial URL targeting the closed sub-account keeps it visible as checked.
    explicit_jpy = portfolio_performance.run(
        conn, currency="CHF", range_="all", selected={f"{OWNER}:IBKR JPY"}
    )
    assert [(s.name, s.included) for s in explicit_jpy.accounts[0].sub_accounts] == [
        ("IBKR CHF", False),
        ("IBKR JPY", True),
        ("IBKR USD", False),
    ]
    assert [s.name for s in explicit_jpy.by_account] == ["IBKR JPY"]


def test_single_remaining_open_sub_account_omits_dropdown_and_all_closed_keeps_subs(
    conn: sqlite3.Connection,
) -> None:
    balances = [
        CashBalance("IBKR USD", "USD", D("1000"), D("1000")),
        CashBalance("IBKR JPY", "JPY", D("0"), D("0")),
        CashBalance("Old CHF", "CHF", D("0"), D("0")),
        CashBalance("Old EUR", "EUR", D("0"), D("0")),
    ]
    close(
        conn,
        statement("ibkr", (), balances[:2], filename="IBKR 2026-09.csv", month=SEPTEMBER),
        statement("revolut", (), balances[2:], filename="Old 2026-09.csv", month=SEPTEMBER),
    )
    rate(conn, "USD", day(1, 8), "0.90")
    rate(conn, "JPY", day(1, 8), "0.006")
    rate(conn, "EUR", day(1, 8), "0.95")

    closing.close(conn, owner=OWNER, account="IBKR JPY", day=day(30))
    closing.close_all(conn, owner=OWNER, accounts=("Old CHF", "Old EUR"), day=day(30))

    shown = portfolio_performance.run(conn, currency="CHF", range_="all")
    by_name = {c.name: c for c in shown.accounts}
    # Only 1 open sub-account remains under IBKR: omit single-child dropdown.
    assert by_name["IBKR"].sub_accounts == ()
    assert by_name["IBKR"].accounts == ("IBKR JPY", "IBKR USD")
    # All sub-accounts of Old are closed: keep them selectable under Old.
    assert [s.name for s in by_name["Old"].sub_accounts] == ["Old CHF", "Old EUR"]


def test_closed_dust_sub_account_is_hidden_while_closed_non_dust_stays_visible(
    conn: sqlite3.Connection,
) -> None:
    ibkr_file = "IBKR 2026-09.csv"
    rows = (
        spent(
            "1000",
            day(1),
            account="IBKR CHF",
            currency="CHF",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
            source_file=ibkr_file,
        ),
        spent(
            "-1000", day(5), account="IBKR USD", currency="USD", kind=Kind.FX, source_file=ibkr_file
        ),
        spent(
            "100001",
            day(5),
            account="IBKR JPY",
            currency="JPY",
            kind=Kind.FX,
            source_file=ibkr_file,
        ),
        spent(
            "-100000",
            day(20),
            account="IBKR JPY",
            currency="JPY",
            kind=Kind.FX,
            source_file=ibkr_file,
        ),
        spent(
            "1050", day(20), account="IBKR USD", currency="USD", kind=Kind.FX, source_file=ibkr_file
        ),
    )
    balances = [
        CashBalance("IBKR CHF", "CHF", D("1000"), D("2000")),
        CashBalance("IBKR USD", "USD", D("5000"), D("5050")),
        CashBalance("IBKR JPY", "JPY", D("0"), D("1")),
        CashBalance("IBKR EUR", "EUR", D("0.04"), D("0.04")),
    ]
    close(conn, statement("ibkr", rows, balances, filename=ibkr_file, month=SEPTEMBER))
    rate(conn, "USD", day(1, 8), "0.90")
    rate(conn, "JPY", day(1, 8), "0.006")
    rate(conn, "EUR", day(1, 8), "0.95")

    before = portfolio_performance.run(conn, currency="CHF", range_="all")
    assert [s.name for s in before.accounts[0].sub_accounts] == [
        "IBKR CHF",
        "IBKR EUR",
        "IBKR JPY",
        "IBKR USD",
    ]

    closing.close(conn, owner=OWNER, account="IBKR JPY", day=day(30), allow_dust=True)
    closing.close(conn, owner=OWNER, account="IBKR EUR", day=day(30), allow_dust=True)

    after = portfolio_performance.run(conn, currency="CHF", range_="all")
    assert [s.name for s in after.accounts[0].sub_accounts] == ["IBKR CHF", "IBKR USD"]
    assert after.totals == before.totals
    assert after.values == before.values
    assert after.returns == before.returns

    explicit = portfolio_performance.run(
        conn, currency="CHF", range_="all", selected={f"{OWNER}:IBKR JPY"}
    )
    assert [(s.name, s.included) for s in explicit.accounts[0].sub_accounts] == [
        ("IBKR CHF", False),
        ("IBKR JPY", True),
        ("IBKR USD", False),
    ]

    valued = networth.value(conn, None)
    assert valued is not None
    pre_rates = networth.rates_on(conn, valued.days)
    reused = portfolio_performance.from_valued(
        conn,
        performance.Prepared(valued, rates=pre_rates),
        portfolio_performance.Spec(currency="CHF", range_="all"),
    )
    assert [s.name for s in reused.accounts[0].sub_accounts] == ["IBKR CHF", "IBKR USD"]

    rate(conn, "EUR", day(1, 10), "1.50")
    after_fx = portfolio_performance.run(conn, currency="CHF", range_="all")
    assert [s.name for s in after_fx.accounts[0].sub_accounts] == [
        "IBKR CHF",
        "IBKR EUR",
        "IBKR USD",
    ]
