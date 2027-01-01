import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import categories
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors import ibkr
from scrooge.models import (
    CashBalance,
    Extraction,
    Holding,
    Kind,
    OptionContract,
    PrintedValue,
    Rate,
    SecurityTrade,
)
from scrooge.validation import MissingBalanceError, check_balances
from tests.extractors.golden import assert_matches_golden

FIXTURES = Path(__file__).parents[1] / "fixtures" / "ibkr"
CSV = (FIXTURES / "activity.csv").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def result() -> Extraction:
    return ibkr.extract(CSV, source_file="activity.csv")


def _totals(result: Extraction, kind: Kind) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for txn in result.transactions:
        if txn.kind is kind:
            totals[txn.currency] += txn.amount
    return dict(totals)


def test_matches_golden_file(result: Extraction) -> None:
    assert_matches_golden(result, "ibkr")


def test_a_statement_of_several_months_covers_them_all() -> None:
    longer = ibkr.extract(CSV.replace("September 1, 2026 -", "July 1, 2026 -"), "year.csv")
    assert longer.period == (date(2026, 7, 1), date(2026, 9, 30))
    check_balances(longer)


def test_a_period_that_starts_and_ends_inside_a_month_is_kept_exactly() -> None:
    odd = CSV.replace("September 1, 2026 - September 30, 2026", "August 20, 2026 - October 3, 2026")
    assert odd != CSV
    part = ibkr.extract(odd, "part.csv")
    assert part.period == (date(2026, 8, 20), date(2026, 10, 3))
    assert part.month == date(2026, 8, 1)
    check_balances(part)


def test_month_is_the_first_day_of_the_statement_period(result: Extraction) -> None:
    assert result.month == date(2026, 9, 1)


def test_balances_come_from_the_cash_report(result: Extraction) -> None:
    assert result.balances == (
        CashBalance("IBKR CHF", "CHF", Decimal(1200), Decimal("1696.64875")),
        CashBalance("IBKR EUR", "EUR", Decimal(500), Decimal("249.2")),
        CashBalance("IBKR USD", "USD", Decimal(12500), Decimal("10261.84")),
    )


def test_every_account_reconciles_to_the_closing_cash(result: Extraction) -> None:
    check_balances(result)


# Known totals below are the statement's own Cash Report lines, per currency.


def test_commission_totals_match_cash_report(result: Extraction) -> None:
    assert _totals(result, Kind.COMMISSION) == {
        "CHF": Decimal("-3.35125"),  # Commissions -2 + Other Fees -1.25 + Sales Tax -0.10125
        "EUR": Decimal("-6.8"),
        "USD": Decimal("-12.73"),  # Commissions -13.2 + CAT fee refund 0.47 (under Deposits)
    }


def test_dividends_include_payments_in_lieu(result: Extraction) -> None:
    # Cash Report: Dividends 10 + Payment In Lieu of Dividends 4.2
    assert _totals(result, Kind.DIVIDEND) == {"USD": Decimal("14.2")}


def test_withholding_tax_and_interest_match_cash_report(result: Extraction) -> None:
    assert _totals(result, Kind.TAX) == {"USD": Decimal("-2.13")}
    # Broker interest 12.9 + T-bill maturity interest 120.4 (inside Trades (Sales))
    assert _totals(result, Kind.INTEREST) == {"USD": Decimal("133.3")}


def test_trade_cash_flows_match_cash_report(result: Extraction) -> None:
    # Cash Report: futures Cash Settling MTM 50 is Trading; stocks/bills/options are investments.
    assert _totals(result, Kind.TRADING) == {"USD": Decimal(50)}
    assert _totals(result, Kind.SECURITY_TRADE) == {
        "USD": Decimal("-10650.5"),
        "EUR": Decimal(156),
    }
    assert _totals(result, Kind.FX) == {"CHF": Decimal(-2500), "USD": Decimal(3125)}


def test_transfers_match_cash_report(result: Extraction) -> None:
    assert _totals(result, Kind.TRANSFER) == {
        "CHF": Decimal(3000),
        "EUR": Decimal(-400),
        "USD": Decimal("25.1"),  # Deposits 0.1 + Account Transfers 25
    }


def test_income_is_t_bill_principal_and_the_referral_credit(result: Extraction) -> None:
    assert _totals(result, Kind.INCOME) == {"USD": Decimal("5079.6")}  # 4879.6 + 200


def test_security_trades_carry_asset_tab_fields(result: Extraction) -> None:
    trades = [
        t
        for t in result.transactions
        if isinstance(t, SecurityTrade) and t.kind is Kind.SECURITY_TRADE
    ]
    assert [(t.ticker, t.date, t.quantity, t.price, t.cost, t.currency) for t in trades] == [
        ("ACME", date(2026, 9, 15), Decimal(20), Decimal("112.4"), Decimal(2248), "USD"),
        ("WIDG", date(2026, 9, 23), Decimal(-10), Decimal("54.25"), Decimal("-542.5"), "USD"),
        ("NQ 11SEP26 21000 P", date(2026, 9, 11), Decimal(1), Decimal(0), Decimal(0), "USD"),
        (
            "NQ 16OCT26 22000 P",
            date(2026, 9, 16),
            Decimal(-1),
            Decimal("85.5"),
            Decimal(-1710),
            "USD",
        ),
        (
            "NQ 16OCT26 22000 P",
            date(2026, 9, 29),
            Decimal(1),
            Decimal("40.25"),
            Decimal(805),
            "USD",
        ),
        ("DAX 18SEP26 23000 P", date(2026, 9, 18), Decimal(2), Decimal(0), Decimal(0), "EUR"),
        (
            "DAX 16OCT26 22500 P",
            date(2026, 9, 8),
            Decimal(-2),
            Decimal("41.2"),
            Decimal(-412),
            "EUR",
        ),
        (
            "DAX 16OCT26 22000 P",
            date(2026, 9, 8),
            Decimal(2),
            Decimal("25.6"),
            Decimal(256),
            "EUR",
        ),
        ("912797ZZ1", date(2026, 9, 9), Decimal(10000), Decimal("98.5"), Decimal(9850), "USD"),
    ]
    assert {t.account for t in trades} == {"IBKR USD", "IBKR EUR"}
    # D12: the tab comes from the instrument's type, not from IBKR's "Stocks" asset class
    assert [t.asset_tab for t in trades] == [
        "Stocks",
        "ETFs",
        "Options",
        "Options",
        "Options",
        "Options",
        "Options",
        "Options",
        "Bonds",
    ]
    assert {t.category for t in trades} == {categories.INVESTMENTS}


def test_long_asset_category_labels_are_read_as_their_short_form(result: Extraction) -> None:
    # 2023-24 statements append " - Held with Interactive Brokers (U.K.) Limited carried by ..."
    trades = {t.ticker: t for t in result.transactions if isinstance(t, SecurityTrade)}
    assert trades["WIDG"].kind is Kind.SECURITY_TRADE


@pytest.mark.parametrize(
    ("code", "described"),
    [
        ("O", "Buy to Open 20 ACME @ 112.4"),
        ("O;P", "Buy to Open 20 ACME @ 112.4"),  # a partial fill still opens
        ("A;C", "Buy to Close 20 ACME @ 112.4"),
        ("C;O", "Buy to Close and Open 20 ACME @ 112.4"),  # through zero: short to long
        ("", "Buy 20 ACME @ 112.4"),  # the statement does not say
    ],
)
def test_a_trade_says_whether_it_opens_or_closes(code: str, described: str) -> None:
    printed = ",-2248,-1,2249,0,0,0,O\n"
    assert CSV.count(printed) == 1
    content = CSV.replace(printed, f",-2248,-1,2249,0,0,0,{code}\n")
    trades = {
        t.ticker: t
        for t in ibkr.extract(content, source_file="a.csv").transactions
        if isinstance(t, SecurityTrade)
    }
    assert trades["ACME"].description == described


def test_t_bill_purchase_is_a_security_trade_with_its_maturity(result: Extraction) -> None:
    bill = next(t for t in result.transactions if isinstance(t, SecurityTrade) and t.maturity)
    assert (bill.ticker, bill.maturity, bill.amount) == (
        "912797ZZ1",
        date(2026, 12, 24),
        Decimal(-9850),
    )
    assert bill.description == "Buy to Open 10000 912797ZZ1 @ 98.5"
    assert bill.category == categories.INVESTMENTS


def test_maturity_splits_into_principal_and_interest_on_the_ibkr_basis(
    result: Extraction,
) -> None:
    # D13: principal = proceeds - realized P/L (IBKR's basis, buy commission included)
    rows = [t for t in result.transactions if t.source_ref.startswith("Corporate Actions:")]
    assert [(t.date, t.amount, t.kind, t.category, t.counterparty) for t in rows] == [
        (date(2026, 9, 17), Decimal("4879.6"), Kind.INCOME, categories.INVESTMENTS, "912797YY2"),
        (date(2026, 9, 17), Decimal("120.4"), Kind.INTEREST, categories.INTEREST, "912797YY2"),
    ]


def test_t_bill_maturity_ends_the_holding(result: Extraction) -> None:
    principal = next(
        t for t in result.transactions if t.source_ref == "Corporate Actions:1:principal"
    )
    assert isinstance(principal, SecurityTrade)
    # The face repaid; the bill is not among the statement's instruments, so its maturity
    # is the one its description prints.
    assert (principal.ticker, principal.quantity, principal.asset_tab, principal.maturity) == (
        "912797YY2",
        Decimal(-5000),
        "Bonds",
        date(2026, 9, 17),
    )
    assert principal.cost == Decimal("-4879.6")


def test_t_bill_maturity_takes_the_maturity_the_statement_lists() -> None:
    listed = CSV.replace(
        "Treasury Bills,912797ZZ1,B 12/24/26,1002,US912797ZZ11,BILL,,1,2026-12-24,",
        "Treasury Bills,912797ZZ1,B 12/24/26,1002,US912797ZZ11,BILL,,1,2026-12-24,\n"
        "Financial Instrument Information,Data,Treasury Bills,912797YY2,B 09/18/26,1005,"
        "US912797YY23,BILL,,1,2026-09-18,",
    )
    principal = next(
        t
        for t in ibkr.extract(listed, "activity.csv").transactions
        if t.source_ref == "Corporate Actions:1:principal"
    )
    assert isinstance(principal, SecurityTrade)
    assert principal.maturity == date(2026, 9, 18)


def test_t_bill_maturity_without_profit_has_no_interest_row() -> None:
    flat = CSV.replace('US912797YY23)",-5000,5000,0,120.4,', 'US912797YY23)",-5000,5000,0,0,')
    rows = [
        t
        for t in ibkr.extract(flat, "activity.csv").transactions
        if t.source_ref.startswith("Corporate Actions:")
    ]
    assert [(t.amount, t.kind) for t in rows] == [(Decimal(5000), Kind.INCOME)]


def test_zero_cash_corporate_actions_are_skipped(result: Extraction) -> None:
    assert not any("Split" in t.description for t in result.transactions)


def test_rights_issue_and_delisted_corporate_actions_update_holdings() -> None:
    content = CSV.replace(
        "Corporate Actions,Data,Total,,,,,,5000,0,120.4,",
        'Corporate Actions,Data,Stocks,USD,2026-09-18,"2026-09-17, 20:25:00",'
        '"ACME(US0000000001) Subscribable Rights Issue  1 for 1 '
        '(ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",20,0,0,0,\n'
        'Corporate Actions,Data,Stocks,USD,2026-09-24,"2026-09-23, 20:25:00",'
        '"(US000RGT0001) Delisted (ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",-20,0,0,0,\n'
        'Corporate Actions,Data,Stocks,USD,2026-09-25,"2026-09-24, 20:25:00",'
        '"ACME(US0000000001) Split 2 for 1 (ACME, ACME CORP, US0000000001)",20,0,0,0,\n'
        'Corporate Actions,Data,Stocks,USD,2026-09-25,"2026-09-24, 20:25:00",'
        '"(US000RGT0001) Delisted (ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",0,0,0,0,\n'
        "Corporate Actions,Data,Total,,,,,,5000,0,120.4,",
    ).replace(
        "Stocks,ACME,ACME CORP,1001,US0000000001,ACME,NYSE,1,COMMON,",
        "Stocks,ACME,ACME CORP,1001,US0000000001,ACME,NYSE,1,COMMON,\n"
        "Financial Instrument Information,Data,Stocks,ACME.RTS,ACME CORP - RIGHTS,1009,"
        "US000RGT0001,,NYSE,1,RIGHT,",
    )
    extracted = ibkr.extract(content, "rights.csv")
    check_balances(extracted)
    actions = [
        t for t in extracted.transactions if isinstance(t, SecurityTrade) and t.ticker == "ACME.RTS"
    ]
    assert [
        (t.date, t.quantity, t.amount, t.price, t.cost, t.asset_tab, t.description) for t in actions
    ] == [
        (
            date(2026, 9, 18),
            Decimal(20),
            Decimal(0),
            Decimal(0),
            Decimal(0),
            "Stocks",
            "Subscribable Rights Issue: 20 ACME.RTS",
        ),
        (
            date(2026, 9, 24),
            Decimal(-20),
            Decimal(0),
            Decimal(0),
            Decimal(0),
            "Stocks",
            "Delisted: 20 ACME.RTS",
        ),
    ]
    assert not any("Split" in t.description for t in extracted.transactions)


def _with_corpact_right(
    *,
    corp_actions: str = "",
    open_positions: str = "",
    trades: str = "",
    info_symbol: str = "ACME.RTS",
    info_category: str = "Stocks",
    cash_delta: Decimal = Decimal(0),
) -> str:
    content = CSV.replace(
        "Stocks,ACME,ACME CORP,1001,US0000000001,ACME,NYSE,1,COMMON,",
        "Stocks,ACME,ACME CORP,1001,US0000000001,ACME,NYSE,1,COMMON,\n"
        f"Financial Instrument Information,Data,{info_category},{info_symbol},"
        "ACME CORP - RIGHTS,1009,US000RGT0001,,CORPACT,1,RIGHT,",
    )
    if corp_actions:
        content = content.replace(
            "Corporate Actions,Data,Total,,,,,,5000,0,120.4,",
            f"{corp_actions}Corporate Actions,Data,Total,,,,,,5000,0,120.4,",
        )
    if open_positions:
        content = content.replace(
            "Open Positions,Total,,Stocks - Held with Interactive Brokers (U.K.) Limited "
            "carried by Interactive Brokers LLC,USD,,,,,3270.5,,3283.5,13,,",
            f"{open_positions}"
            "Open Positions,Total,,Stocks - Held with Interactive Brokers (U.K.) Limited "
            "carried by Interactive Brokers LLC,USD,,,,,3270.5,,3283.5,13,,",
        )
    if trades:
        content = content.replace(
            "Trades,Total,,Stocks,USD,,,,,,-1705.5,-2.02,,0,,0,",
            f"{trades}Trades,Total,,Stocks,USD,,,,,,-1705.5,-2.02,,0,,0,",
        )
    if cash_delta != 0:
        ending = Decimal("10261.84") + cash_delta
        sec = Decimal("10211.84") + cash_delta
        content = content.replace(
            "Cash Report,Data,Ending Cash,USD,10261.84,10211.84,50",
            f"Cash Report,Data,Ending Cash,USD,{ending},{sec},50",
        )
    return content


def test_untraded_zero_value_corpact_rights_are_skipped_same_period() -> None:
    content = _with_corpact_right(
        corp_actions=(
            'Corporate Actions,Data,Stocks,USD,2026-09-18,"2026-09-17, 20:25:00",'
            '"ACME(US0000000001) Subscribable Rights Issue  1 for 1 '
            '(ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",20,0,0,0,\n'
            'Corporate Actions,Data,Stocks,USD,2026-09-24,"2026-09-23, 20:25:00",'
            '"(US000RGT0001) Delisted (ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",-20,0,0,0,\n'
        ),
        info_category=(
            "Stocks - Held with Interactive Brokers (U.K.) Limited carried by "
            "Interactive Brokers LLC"
        ),
    )
    extracted = ibkr.extract(content, "corpact_same_period.csv")
    check_balances(extracted)
    assert not any(
        isinstance(t, SecurityTrade) and t.ticker == "ACME.RTS" for t in extracted.transactions
    )
    assert extracted.holdings is not None
    assert not any(h.ticker == "ACME.RTS" for h in extracted.holdings)
    assert not any("Split" in t.description for t in extracted.transactions)


def test_untraded_zero_value_corpact_rights_spanning_period_end_are_skipped() -> None:
    # Month 1: issued and held at period-end with Close Price = 0 and Value = 0.
    # A non-zero Lot row is ignored because only Summary rows represent open holdings.
    month1 = _with_corpact_right(
        corp_actions=(
            'Corporate Actions,Data,Stocks,USD,2026-09-18,"2026-09-17, 20:25:00",'
            '"ACME(US0000000001) Subscribable Rights Issue  1 for 1 '
            '(ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",20,0,0,0,\n'
        ),
        open_positions=(
            "Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0,0,0,0,\n"
            "Open Positions,Data,Lot,Stocks,USD,ACME.RTS,20,1,0,0,0.5,10,10,0,\n"
        ),
    )
    extracted1 = ibkr.extract(month1, "corpact_month1.csv")
    check_balances(extracted1)
    assert not any(
        isinstance(t, SecurityTrade) and t.ticker == "ACME.RTS" for t in extracted1.transactions
    )
    assert extracted1.holdings is not None
    assert not any(h.ticker == "ACME.RTS" for h in extracted1.holdings)

    # Month 2: expires and is delisted with no Trades and no Open Positions row.
    month2 = _with_corpact_right(
        corp_actions=(
            'Corporate Actions,Data,Stocks,USD,2026-09-24,"2026-09-23, 20:25:00",'
            '"(US000RGT0001) Delisted (ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",-20,0,0,0,\n'
        ),
    )
    extracted2 = ibkr.extract(month2, "corpact_month2.csv")
    check_balances(extracted2)
    assert not any(
        isinstance(t, SecurityTrade) and t.ticker == "ACME.RTS" for t in extracted2.transactions
    )
    assert extracted2.holdings is not None
    assert not any(h.ticker == "ACME.RTS" for h in extracted2.holdings)


def test_traded_corpact_rights_are_kept() -> None:
    content = _with_corpact_right(
        corp_actions=(
            'Corporate Actions,Data,Stocks,USD,2026-09-18,"2026-09-17, 20:25:00",'
            '"ACME(US0000000001) Subscribable Rights Issue  1 for 1 '
            '(ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",20,0,0,0,\n'
        ),
        trades=(
            'Trades,Data,Order,Stocks,USD,ACME.RTS,"2026-09-20, 11:00:00",'
            "-20,1.5,1.5,30,-1,0,29,0,0,C\n"
        ),
        cash_delta=Decimal(29),
    )
    extracted = ibkr.extract(content, "corpact_traded.csv")
    check_balances(extracted)
    trades = [
        t for t in extracted.transactions if isinstance(t, SecurityTrade) and t.ticker == "ACME.RTS"
    ]
    assert [(t.quantity, t.amount, t.asset_tab, t.description) for t in trades] == [
        (Decimal(-20), Decimal(30), "Stocks", "Sell to Close 20 ACME.RTS @ 1.5"),
        (Decimal(20), Decimal(0), "Stocks", "Subscribable Rights Issue: 20 ACME.RTS"),
    ]


@pytest.mark.parametrize(
    ("open_positions", "expected_prices_values"),
    [
        (
            "Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0.5,10,10,0,\n",
            [(Decimal("0.5"), Decimal(10))],
        ),
        (
            "Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0.05,0,0,0,\n",
            [(Decimal("0.05"), Decimal(0))],
        ),
        (
            "Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0,1,1,0,\n",
            [(Decimal(0), Decimal(1))],
        ),
        (
            (
                "Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0,0,0,0,\n"
                "Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0.5,10,10,0,\n"
            ),
            [(Decimal(0), Decimal(0)), (Decimal("0.5"), Decimal(10))],
        ),
    ],
)
def test_valued_corpact_rights_in_open_positions_are_kept(
    open_positions: str, expected_prices_values: list[tuple[Decimal, Decimal]]
) -> None:
    content = _with_corpact_right(
        corp_actions=(
            'Corporate Actions,Data,Stocks,USD,2026-09-18,"2026-09-17, 20:25:00",'
            '"ACME(US0000000001) Subscribable Rights Issue  1 for 1 '
            '(ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",20,0,0,0,\n'
        ),
        open_positions=open_positions,
    )
    extracted = ibkr.extract(content, "corpact_valued.csv")
    check_balances(extracted)
    actions = [
        t for t in extracted.transactions if isinstance(t, SecurityTrade) and t.ticker == "ACME.RTS"
    ]
    assert [(t.quantity, t.asset_tab, t.description) for t in actions] == [
        (Decimal(20), "Stocks", "Subscribable Rights Issue: 20 ACME.RTS")
    ]
    assert extracted.holdings is not None
    holdings = [h for h in extracted.holdings if h.ticker == "ACME.RTS"]
    assert [(h.price, h.value, h.asset_tab) for h in holdings] == [
        (price, value, "Stocks") for price, value in expected_prices_values
    ]


def test_delisted_common_stock_still_emits_zero_cash_closing_trade() -> None:
    content = _with_corp_action(
        'Corporate Actions,Data,Stocks,USD,2026-09-24,"2026-09-23, 20:25:00",'
        '"(US0000000001) Delisted (ACME, ACME CORP, US0000000001)",-20,0,0,0,'
    )
    extracted = ibkr.extract(content, "delisted_common.csv")
    check_balances(extracted)
    [delisted] = [
        t
        for t in extracted.transactions
        if isinstance(t, SecurityTrade) and t.description.startswith("Delisted:")
    ]
    assert (delisted.ticker, delisted.quantity, delisted.amount, delisted.asset_tab) == (
        "ACME",
        Decimal(-20),
        Decimal(0),
        "Stocks",
    )
    assert delisted.description == "Delisted: 20 ACME"


def test_corpact_rights_aliases_and_error_cases() -> None:
    # Comma-separated aliases in Financial Instrument Information: untraded & zero-value skipped.
    skipped_alias = _with_corpact_right(
        info_symbol='"ACME.RTS, ACME.RT"',
        corp_actions=(
            'Corporate Actions,Data,Stocks,USD,2026-09-18,"2026-09-17, 20:25:00",'
            '"ACME(US0000000001) Subscribable Rights Issue  1 for 1 '
            '(ACME.RT, ACME, INC. - RIGHTS, US000RGT0001)",20,0,0,0,\n'
        ),
        open_positions="Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0,0,0,0,\n",
    )
    extracted_skipped = ibkr.extract(skipped_alias, "alias_skipped.csv")
    check_balances(extracted_skipped)
    assert not any(
        isinstance(t, SecurityTrade) and t.ticker in {"ACME.RTS", "ACME.RT"}
        for t in extracted_skipped.transactions
    )
    assert extracted_skipped.holdings is not None
    assert not any(h.ticker in {"ACME.RTS", "ACME.RT"} for h in extracted_skipped.holdings)

    # When one alias is valued in Open Positions, the corporate action on the other alias is kept.
    kept_alias = _with_corpact_right(
        info_symbol='"ACME.RTS, ACME.RT"',
        corp_actions=(
            'Corporate Actions,Data,Stocks,USD,2026-09-18,"2026-09-17, 20:25:00",'
            '"ACME(US0000000001) Subscribable Rights Issue  1 for 1 '
            '(ACME.RT, ACME, INC. - RIGHTS, US000RGT0001)",20,0,0,0,\n'
        ),
        open_positions="Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0.5,10,10,0,\n",
    )
    extracted_kept = ibkr.extract(kept_alias, "alias_kept.csv")
    check_balances(extracted_kept)
    assert any(
        isinstance(t, SecurityTrade) and t.ticker == "ACME.RT" for t in extracted_kept.transactions
    )
    assert extracted_kept.holdings is not None
    assert any(h.ticker == "ACME.RTS" for h in extracted_kept.holdings)

    # Malformed Close Price / Value on a Summary CORPACT row still raises ExtractionError.
    bad_price = _with_corpact_right(
        open_positions="Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,abc,0,0,0,\n"
    )
    with pytest.raises(ExtractionError, match="Open Positions close price"):
        ibkr.extract(bad_price, "bad_price.csv")

    bad_value = _with_corpact_right(
        open_positions="Open Positions,Data,Summary,Stocks,USD,ACME.RTS,20,1,0,0,0,abc,0,0,\n"
    )
    with pytest.raises(ExtractionError, match="Open Positions value"):
        ibkr.extract(bad_value, "bad_value.csv")

    # Non-zero proceeds on a CORPACT right corporate action still raises UnsupportedStatementError.
    cash_corpact = _with_corpact_right(
        corp_actions=(
            'Corporate Actions,Data,Stocks,USD,2026-09-24,"2026-09-23, 20:25:00",'
            '"(US000RGT0001) Delisted (ACME.RTS, ACME, INC. - RIGHTS, US000RGT0001)",-20,5,0,0,\n'
        )
    )
    with pytest.raises(UnsupportedStatementError, match="unsupported corporate action"):
        ibkr.extract(cash_corpact, "cash_corpact.csv")


def test_shares_moved_in_change_the_quantity_held_and_no_cash(result: Extraction) -> None:
    [moved] = [t for t in result.transactions if t.source_ref.startswith("Transfers:")]
    assert isinstance(moved, SecurityTrade)
    assert (moved.kind, moved.category, moved.amount) == (
        Kind.TRANSFER,
        categories.OWN_TRANSFER,
        Decimal(0),
    )
    assert (moved.date, moved.account, moved.ticker) == (date(2026, 9, 29), "IBKR USD", "GOOG")
    # What the shares were worth that day is their cost; the price follows from it.
    assert (moved.quantity, moved.cost, moved.price) == (
        Decimal(5),
        Decimal("1021.50"),
        Decimal("204.3"),
    )
    assert str(moved.price) == "204.3"
    assert moved.asset_tab == "Stocks"


def test_shares_moved_out_carry_a_negative_quantity() -> None:
    out = CSV.replace("2026-09-29,FOP,In,--,MS-XXXXXX-00,5,", "2026-09-29,Internal,Out,--,U2,-5,")
    out = out.replace('"1,021.50",0.00,0.00', '"-1,021.50",0.00,0.00')
    [moved] = [
        t
        for t in ibkr.extract(out, "activity.csv").transactions
        if t.source_ref.startswith("Transfers:")
    ]
    assert isinstance(moved, SecurityTrade)
    assert (moved.quantity, moved.cost, moved.price) == (
        Decimal(-5),
        Decimal("-1021.50"),
        Decimal("204.3"),
    )
    assert moved.description == "Transfer out: 5 GOOG"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("USD,GOOG,2026-09-29,FOP,In,--,MS-XXXXXX-00,5,", "USD,GOOG,2026-09-29,FOP,In,--,MS,0,"),
        (
            "carried by Interactive Brokers LLC,USD,GOOG,2026-09-29",
            "carried by Interactive Brokers LLC,USD,GOOG 16OCT26 200 C,2026-09-29",
        ),
    ],
)
def test_a_transfer_of_nothing_or_of_something_else_than_shares_is_refused(
    old: str, new: str
) -> None:
    changed = CSV.replace(old, new)
    if "16OCT26" in new:
        changed = changed.replace(
            "Transfers,Data,Stocks - Held with Interactive Brokers (U.K.) Limited carried by "
            "Interactive Brokers LLC",
            "Transfers,Data,Equity and Index Options",
        )
    with pytest.raises(UnsupportedStatementError, match="unsupported transfer"):
        ibkr.extract(changed, "activity.csv")


def test_holdings_are_the_shares_and_bills_of_open_positions(result: Extraction) -> None:
    # Summary rows of stocks, options, and bills are kept; lot rows are skipped.
    assert result.holdings == (
        Holding("IBKR USD", "ACME", "USD", Decimal(20), Decimal("113.1"), Decimal(2262), "Stocks"),
        Holding(
            "IBKR USD", "GOOG", "USD", Decimal(5), Decimal("204.3"), Decimal("1021.5"), "Stocks"
        ),
        Holding(
            "IBKR USD",
            "NQ 16OCT26 21500 P",
            "USD",
            Decimal(-1),
            Decimal("40.25"),
            Decimal(-805),
            "Options",
            option=OptionContract("NQ", date(2026, 10, 16), Decimal(21500), "put", Decimal(20)),
        ),
        Holding(
            "IBKR EUR",
            "DAX 16OCT26 22500 P",
            "EUR",
            Decimal(-2),
            Decimal(36),
            Decimal(-360),
            "Options",
            option=OptionContract("DAX", date(2026, 10, 16), Decimal(22500), "put", Decimal(5)),
        ),
        Holding(
            "IBKR EUR",
            "DAX 16OCT26 22000 P",
            "EUR",
            Decimal(2),
            Decimal(22),
            Decimal(220),
            "Options",
            option=OptionContract("DAX", date(2026, 10, 16), Decimal(22000), "put", Decimal(5)),
        ),
        Holding(
            "IBKR USD", "912797ZZ1", "USD", Decimal(10000), Decimal("98.71"), Decimal(9871), "Bonds"
        ),
    )


# An account that holds only shares moved in: its Cash Report lists no currency at all.
CASHLESS = """\
Statement,Header,Field Name,Field Value
Statement,Data,Period,"October 1, 2026 - October 31, 2026"
Account Information,Header,Field Name,Field Value
Account Information,Data,Account,U87654321
Account Information,Data,Base Currency,CHF
Cash Report,Header,Currency Summary,Currency,Total,Securities,Futures,
Cash Report,Data,Starting Cash,Base Currency Summary,0,0,0,
Cash Report,Data,Ending Cash,Base Currency Summary,0,0,0,
Cash Report,Data,Ending Settled Cash,Base Currency Summary,0,0,0,
Transfers,Header,Asset Category,Currency,Symbol,Date,Type,Direction,Xfer Company,Xfer Account,\
Qty,Xfer Price,Market Value,Realized P/L,Cash Amount,Code
Transfers,Data,Stocks,USD,GOOG,2026-10-07,FOP,In,--,MS-XXXXXX-00,4,--,"812.40",0.00,0.00,
Transfers,Data,Total,,,,,,,,,,812.4,0,0,
"""


def test_a_currency_the_cash_report_leaves_out_holds_no_cash() -> None:
    # IBKR lists every currency with cash; shares moved in without cash leave it at 0.
    cashless = ibkr.extract(CASHLESS, "cashless.csv")
    assert cashless.balances == (CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0)),)
    [moved] = cashless.transactions
    assert (moved.account, moved.amount) == ("IBKR USD", Decimal(0))
    check_balances(cashless)


def test_cash_in_a_currency_the_cash_report_leaves_out_is_still_refused() -> None:
    paid = CASHLESS + (
        "Dividends,Header,Currency,Date,Description,Amount\n"
        "Dividends,Data,USD,2026-10-15,GOOG(US0000000003) Cash Dividend USD 0.21 per Share,0.84\n"
    )
    extraction = ibkr.extract(paid, "cashless.csv")
    assert extraction.balances == ()
    with pytest.raises(MissingBalanceError, match="IBKR USD"):
        check_balances(extraction)


def test_a_statement_without_open_positions_holds_nothing() -> None:
    lines = [line for line in CSV.splitlines() if not line.startswith("Open Positions,")]
    assert ibkr.extract("\n".join(lines), "activity.csv").holdings == ()


def test_printed_values_are_the_lines_of_net_asset_value(result: Extraction) -> None:
    assert result.values == (
        PrintedValue("Cash", "CHF", Decimal("5986.2")),
        PrintedValue("Stock", "CHF", Decimal("2626.8")),
        PrintedValue("Options", "CHF", Decimal(-777)),
        PrintedValue("Bonds", "CHF", Decimal("7896.8")),
        PrintedValue("Total", "CHF", Decimal("15732.8")),
    )


def test_rates_are_the_closing_prices_of_the_other_currencies(result: Extraction) -> None:
    assert result.rates == (
        Rate("EUR", "CHF", Decimal("0.95")),
        Rate("USD", "CHF", Decimal("0.8")),
    )


def test_a_futures_round_trip_books_its_result_once_on_the_closing_trade(
    result: Extraction,
) -> None:
    # Sold at a notional 34000 and bought back at 33950: the 50 are the Cash Settling MTM.
    futures = [t for t in result.transactions if "MESZ6" in t.description]
    assert [(t.date, t.amount, t.kind) for t in futures] == [
        (date(2026, 9, 21), Decimal("-0.62"), Kind.COMMISSION),
        (date(2026, 9, 22), Decimal(50), Kind.TRADING),
        (date(2026, 9, 22), Decimal("-0.62"), Kind.COMMISSION),
    ]
    assert futures[1].description == "Buy to Close 1 MESZ6 @ 6790: position closed"


def test_a_futures_position_closed_in_parts_is_booked_when_the_last_part_goes() -> None:
    opened = 'Trades,Data,Order,Futures,USD,MESZ6,"2026-09-21, 15:00:00",-1,6800,6795,34000,'
    twice = CSV.replace(opened, opened.replace(",-1,6800,6795,34000,", ",-2,6800,6795,68000,"))
    closed = 'Trades,Data,Order,Futures,USD,MESZ6,"2026-09-22, 15:30:00",1,6790,6792,-33950,'
    rest = closed.replace("2026-09-22, 15:30:00", "2026-09-24, 10:00:00").replace(
        ",1,6790,6792,-33950,", ",1,6780,6792,-33900,"
    )
    line = next(row for row in CSV.splitlines() if row.startswith(closed))
    twice = twice.replace(line, f"{line}\n{line.replace(closed, rest)}")
    futures = [
        t
        for t in ibkr.extract(twice, "activity.csv").transactions
        if "MESZ6" in t.description and t.kind is Kind.TRADING
    ]
    assert [(t.date, t.amount) for t in futures] == [(date(2026, 9, 24), Decimal(150))]


def test_a_futures_position_the_trades_leave_open_is_refused() -> None:
    closed = 'Trades,Data,Order,Futures,USD,MESZ6,"2026-09-22, 15:30:00",1,6790,'
    lines = [row for row in CSV.splitlines() if not row.startswith(closed)]
    with pytest.raises(UnsupportedStatementError, match="futures MESZ6 are never closed"):
        ibkr.extract("\n".join(lines), "activity.csv")


def test_vat_on_market_data_is_a_commission(result: Extraction) -> None:
    vat = [t for t in result.transactions if t.source_ref.startswith("GST/VAT Details:")]
    assert sum(t.amount for t in vat) == Decimal("-0.10125")
    assert {(t.account, t.kind, t.category) for t in vat} == {
        ("IBKR CHF", Kind.COMMISSION, categories.FEES)
    }


def test_referral_credit_is_income_for_review_and_fee_reversals_stay_commissions(
    result: Extraction,
) -> None:
    credit = next(t for t in result.transactions if t.description.startswith("REFERRER"))
    assert (credit.amount, credit.kind, credit.category) == (Decimal(200), Kind.INCOME, "")
    reversal = next(t for t in result.transactions if t.description.startswith("cancel["))
    assert (reversal.kind, reversal.category) == (Kind.COMMISSION, categories.FEES)


def test_commission_refund_under_deposits_is_a_commission(result: Extraction) -> None:
    refund = next(t for t in result.transactions if t.description.startswith("Commission Adj"))
    assert (refund.amount, refund.kind, refund.category) == (
        Decimal("0.47"),
        Kind.COMMISSION,
        categories.FEES,
    )


SETTLED = CSV.replace(
    # The Cash Report's Ending Cash moves by what the two sections add: -500 and -0.966.
    "Cash Report,Data,Ending Cash,USD,10261.84,10211.84,50",
    "Cash Report,Data,Ending Cash,USD,9760.874,9710.874,50",
) + (
    "Option Cash Settlements,Header,Currency,Date,Description,Amount\n"
    'Option Cash Settlements,Data,USD,"2026-09-14, 16:20:00",Exercise ( SPXW 14SEP26 6960 C ),482\n'
    'Option Cash Settlements,Data,USD,"2026-09-14, 16:20:00",'
    "Assignment ( SPXW 14SEP26 6955 C ),-982\n"
    "Option Cash Settlements,Data,Total,,,-500\n"
    "Option Cash Settlements,Data,Total in CHF,,,-400\n"
    "Commission Adjustments,Header,Currency,Date,Description,Amount,Code\n"
    "Commission Adjustments,Data,USD,2026-09-04,Commission Computed After Trade Reported (BE),"
    "-0.966,\n"
    "Commission Adjustments,Data,Total,,,-0.966,\n"
    "Commission Adjustments,Data,Total in CHF,,,-0.78,\n"
)


def test_cash_settled_options_are_trading_and_late_commissions_commissions() -> None:
    settled = ibkr.extract(SETTLED, "settled.csv")
    new = [t for t in settled.transactions if t.source_ref.startswith(("Option", "Commission"))]
    assert [(t.date, t.amount, t.kind, t.category) for t in new] == [
        (date(2026, 9, 4), Decimal("-0.966"), Kind.COMMISSION, categories.FEES),
        (date(2026, 9, 14), Decimal(482), Kind.TRADING, categories.TRADING),
        (date(2026, 9, 14), Decimal(-982), Kind.TRADING, categories.TRADING),
    ]
    check_balances(settled)


def test_late_commission_dated_before_the_period_is_booked_on_its_first_day() -> None:
    late = SETTLED.replace(
        "Commission Adjustments,Data,USD,2026-09-04,", "Commission Adjustments,Data,USD,2026-08-31,"
    )
    rows = ibkr.extract(late, "late.csv").transactions
    [commission] = [t for t in rows if t.source_ref.startswith("Commission")]
    assert (commission.date, commission.booking_date) == (date(2026, 8, 31), date(2026, 9, 1))


def test_expired_options_emit_zero_amount_closing_security_trades(result: Extraction) -> None:
    expired = [
        t
        for t in result.transactions
        if isinstance(t, SecurityTrade) and t.option is not None and t.amount == 0
    ]
    assert [(t.ticker, t.quantity, t.price, t.position_effect) for t in expired] == [
        ("NQ 11SEP26 21000 P", Decimal(1), Decimal(0), "close"),
        ("DAX 18SEP26 23000 P", Decimal(2), Decimal(0), "close"),
    ]


def test_forex_trade_books_both_legs_and_its_commission_in_chf(result: Extraction) -> None:
    fx = [t for t in result.transactions if t.kind is Kind.FX]
    assert [(t.account, t.amount, t.currency, t.category) for t in fx] == [
        ("IBKR CHF", Decimal(-2500), "CHF", categories.buy("USD")),
        ("IBKR USD", Decimal(3125), "USD", categories.buy("USD")),
    ]
    commission = next(t for t in result.transactions if t.description.endswith("CHF.USD"))
    assert (commission.account, commission.currency) == ("IBKR CHF", "CHF")


def test_deterministic_categories(result: Extraction) -> None:
    expected = {
        Kind.TRADING: categories.TRADING,
        Kind.COMMISSION: categories.FEES,
        Kind.DIVIDEND: categories.DIVIDENDS,
        Kind.TAX: categories.WITHHOLDING_TAX,
        Kind.INTEREST: categories.INTEREST,
    }
    pairs = {(t.kind, t.category) for t in result.transactions if t.kind in expected}
    assert pairs == set(expected.items())  # every row, not just one per kind


def test_transfer_categories_follow_description_and_sign(result: Extraction) -> None:
    by_amount = {t.amount: t.category for t in result.transactions if t.kind is Kind.TRANSFER}
    assert by_amount[Decimal(3000)] == categories.IBKR_TOP_UP
    assert by_amount[Decimal(-400)] == categories.WITHDRAWALS
    # Not deterministic: left blank for user review
    assert by_amount[Decimal(25)] == ""
    assert by_amount[Decimal("0.1")] == ""


def test_dividend_counterparty_is_the_ticker(result: Extraction) -> None:
    tickers = {t.counterparty for t in result.transactions if t.kind in {Kind.DIVIDEND, Kind.TAX}}
    assert tickers == {"ACME", "WIDG"}


def test_every_row_has_a_unique_source_ref_and_the_source_file(result: Extraction) -> None:
    refs = [t.source_ref for t in result.transactions]
    assert len(refs) == len(set(refs))
    assert {t.source_file for t in result.transactions} == {"activity.csv"}


def test_all_dates_fall_inside_the_statement_month(result: Extraction) -> None:
    assert all(date(2026, 9, 1) <= t.date <= date(2026, 9, 30) for t in result.transactions)


def test_rerunning_gives_identical_output(result: Extraction) -> None:
    assert ibkr.extract(CSV, source_file="activity.csv") == result


def test_utf8_bom_is_ignored(result: Extraction) -> None:
    assert ibkr.extract("\ufeff" + CSV, source_file="activity.csv") == result


def test_blank_lines_are_ignored(result: Extraction) -> None:
    spaced = CSV.replace("Trades,Header", "\n\nTrades,Header", 1)
    assert ibkr.extract(spaced, source_file="activity.csv") == result


# ---------------------------------------------------------------- failures must be loud


def _without(prefix: str) -> str:
    return "\n".join(line for line in CSV.splitlines() if not line.startswith(prefix)) + "\n"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (CSV.replace("September 1, 2026", "October 2, 2026"), "ends before it starts"),
        (CSV.replace("September 1, 2026 - ", "September 1, 2026 to "), "period"),
        (CSV.replace("September 1, 2026", "Septembre 1, 2026"), "period"),
        (_without("Statement,Data,Period"), "period"),
        (_without("Cash Report,"), "cash report"),
        (_without("Cash Report,Data,Ending Cash,EUR"), "Ending Cash"),
        (_without("Cash Report,Data,Starting Cash,USD"), "Starting Cash"),
        (CSV.replace("2026-09-15, 10:31:07", "2026-10-15, 10:31:07"), "outside"),
        (CSV.replace(",-2248,", ",abc,"), "amount"),
        (CSV.replace(",Order,Stocks,", ",ClosedLot,Stocks,"), "discriminator"),
        (CSV.replace("T. Price", "Trade Price"), "no column 'T. Price'"),
        (CSV.replace("Comm/Fee", "Fee"), "no commission column"),
        (CSV.replace("CHF.USD", "CHF.EUR"), "quote currency"),
        (CSV.replace(",2026-09-25,ACME(", ",25.09.2026,ACME("), "date"),
        (_without("Financial Instrument Information,Data,Treasury"), "no maturity for 912797ZZ1"),
        (CSV.replace(",1,2026-12-24,", ",1,24.12.2026,"), "date"),
        (_without("Mark-to-Market Performance Summary,Data,Futures"), "no Mark-to-Market row"),
    ],
)
def test_malformed_statements_raise(content: str, message: str) -> None:
    with pytest.raises(ExtractionError, match=f"(?i){message}"):
        ibkr.extract(content, source_file="activity.csv")


def test_data_row_without_header_raises() -> None:
    with pytest.raises(ExtractionError, match="header"):
        ibkr.extract("Trades,Data,Order,Stocks\n", source_file="x.csv")


@pytest.mark.parametrize("category", ["Bonds", "Warrants", "CFDs"])
def test_unsupported_asset_categories_fail_instead_of_guessing(category: str) -> None:
    content = CSV.replace(",Order,Stocks,", f",Order,{category},")
    with pytest.raises(UnsupportedStatementError, match=category):
        ibkr.extract(content, source_file="activity.csv")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        # Daily MTM cash isn't itemised, so a position held across month end can't be booked.
        (CSV.replace("Futures,MESZ6,0,0,", "Futures,MESZ6,1,0,"), "open across"),
        (CSV.replace("Futures,MESZ6,0,0,", "Futures,MESZ6,0,1,"), "open across"),
        (
            CSV.replace(
                "Treasury Bills - Held with Interactive Brokers (U.K.) Limited carried by "
                "Interactive Brokers LLC,USD,2026-09-17",
                "Bonds,USD,2026-09-17",
            ),
            "unsupported corporate action",
        ),
        (CSV.replace("Treasury Bill Maturity", "Tender Offer"), "unsupported corporate action"),
        (CSV.replace(',--,"1,021.50",0.00,0.00,', ',--,"1,021.50",0.00,-12.00,'), "cash"),
    ],
)
def test_unsupported_cash_movements_fail_instead_of_guessing(content: str, message: str) -> None:
    assert content != CSV
    with pytest.raises(UnsupportedStatementError, match=f"(?i){message}"):
        ibkr.extract(content, source_file="activity.csv")


def test_sales_tax_comes_from_the_cash_report_without_a_vat_section(result: Extraction) -> None:
    content = _without("GST/VAT Details,")
    fallback = ibkr.extract(content, source_file="activity.csv")
    check_balances(fallback)
    tax = [t for t in fallback.transactions if t.source_ref.startswith("Cash Report:")]
    assert [(t.date, t.account, t.amount, t.kind, t.category) for t in tax] == [
        (date(2026, 9, 30), "IBKR CHF", Decimal("-0.10125"), Kind.COMMISSION, categories.FEES)
    ]
    assert not any(t.source_ref.startswith("GST/VAT") for t in fallback.transactions)
    assert not any(t.source_ref.startswith("Cash Report:") for t in result.transactions)


@pytest.mark.parametrize(
    ("old", "new", "ref", "original"),
    [
        # FX executed after IBKR's 17:00 ET roll belongs to the next trade date
        ('"2026-09-12, 09:42:07"', '"2026-08-31, 20:41:16"', "Trades:6:base", "2026-08-31"),
        # Late dividend payouts and reclassifications keep the original payment date
        (
            "Dividends,Data,USD,2026-09-25,ACME(US0000000001)",
            "Dividends,Data,USD,2026-08-31,ACME(US0000000001)",
            "Dividends:1",
            "2026-08-31",
        ),
        # Withholding tax corrections keep the original payment date
        (
            "USD,2026-09-26,WIDG(US0000000002) Payment in Lieu of Dividend - US Tax",
            "USD,2026-08-14,WIDG(US0000000002) Payment in Lieu of Dividend - US Tax",
            "Withholding Tax:2",
            "2026-08-14",
        ),
    ],
)
def test_backdated_fx_dividends_and_withholding_tax_are_booked_on_the_first_day(
    old: str, new: str, ref: str, original: str
) -> None:
    content = CSV.replace(old, new)
    assert content != CSV
    shifted = ibkr.extract(content, source_file="activity.csv")
    check_balances(shifted)
    row = next(t for t in shifted.transactions if t.source_ref == ref)
    assert row.booking_date == date(2026, 9, 1)
    assert row.date == date.fromisoformat(original)  # D19: the day IBKR prints
    assert row.description.endswith(f"(dated {original})")


def test_backdated_rows_in_other_sections_still_raise() -> None:
    content = CSV.replace("2026-09-15, 10:31:07", "2026-08-15, 10:31:07")
    with pytest.raises(ExtractionError, match=r"Trades:1: .*outside"):
        ibkr.extract(content, source_file="activity.csv")


def test_dividends_after_the_period_still_raise() -> None:
    content = CSV.replace(
        "Dividends,Data,USD,2026-09-25,ACME(US0000000001)",
        "Dividends,Data,USD,2026-10-01,ACME(US0000000001)",
    )
    with pytest.raises(ExtractionError, match=r"Dividends:1: .*outside"):
        ibkr.extract(content, source_file="activity.csv")


def test_stock_of_an_unlisted_type_gets_no_asset_tab() -> None:
    content = CSV.replace("WIDG,ARCA,1,ETF,", "WIDG,ARCA,1,WARRANT,")
    assert content != CSV
    trades = [
        t
        for t in ibkr.extract(content, source_file="activity.csv").transactions
        if isinstance(t, SecurityTrade)
    ]
    assert [(t.ticker, t.asset_tab) for t in trades[:2]] == [("ACME", "Stocks"), ("WIDG", "")]


def test_converting_back_into_francs_is_a_move_between_own_accounts() -> None:
    content = CSV.replace(
        'CHF.USD,"2026-09-12, 09:42:07","-2,500"', 'CHF.USD,"2026-09-12, 09:42:07","2,500"'
    )
    assert content != CSV
    fx = [t for t in ibkr.extract(content, "a.csv").transactions if t.kind is Kind.FX]
    assert {t.category for t in fx} == {categories.OWN_TRANSFER}


GRANTS = (
    "Grant Activity,Header,Symbol,Report Date,Description,Award Date,Vesting Date,Quantity,"
    "Price,Value\n"
    "Grant Activity,Data,ACME,2026-09-03,Stock Award Grant for Cash Deposit,2026-09-03,"
    "2027-09-03,0.5,100,50\n"
    "Grant Activity,Data,ACME,2026-09-04,Stock Award Return for Cash Withdrawal,2026-09-03,"
    "2027-09-03,-0.1,101,-10.1\n"
    "Grant Activity,Data,ACME,2026-09-10,Stock Award Vesting,2025-09-09,2026-09-09,1.25,"
    "110.5,138.125\n"
    "Grant Activity,Data,Total,,,,,1.65,,178.025\n"
    "Grant Activity,Data,Total in CHF,,,,,1.65,,142.42\n"
)


def test_awarded_shares_come_in_when_they_vest_at_what_they_were_worth(result: Extraction) -> None:
    with_grants = ibkr.extract(CSV + GRANTS, source_file="activity.csv")
    check_balances(with_grants)  # no cash moves
    extra = [t for t in with_grants.transactions if t not in result.transactions]
    assert len(extra) == 1
    vest = extra[0]
    assert isinstance(vest, SecurityTrade)
    assert (vest.ticker, vest.quantity, vest.price, vest.cost) == (
        "ACME",
        Decimal("1.25"),
        Decimal("110.5"),
        Decimal("138.125"),
    )
    assert (vest.date, vest.account, vest.amount, vest.asset_tab) == (
        date(2026, 9, 10),
        "IBKR USD",
        Decimal(0),
        "Stocks",
    )
    assert vest.description == "Stock Award Vesting: 1.25 ACME @ 110.5"
    assert (vest.kind, vest.category, vest.source_ref) == (
        Kind.SECURITY_TRADE,
        categories.INVESTMENTS,
        "Grant Activity:3",
    )


def test_option_cash_settlement_folds_into_matching_zero_proceeds_closeout() -> None:
    content = (
        CSV.replace(
            "Cash Report,Data,Ending Cash,USD,10261.84,10211.84,50",
            "Cash Report,Data,Ending Cash,USD,10743.84,10693.84,50",
        )
        + "Financial Instrument Information,Header,Asset Category,Symbol,Description,Conid,"
        "Security ID,Underlying,Listing Exch,Multiplier,Type,Code\n"
        "Financial Instrument Information,Data,Equity and Index Options,SPXW 14SEP26 6960 C,"
        "SPXW 14SEP26 6960 C,2001,,SPX,CBOE,100,C,\n"
        "Trades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,Quantity,"
        "T. Price,C. Price,Proceeds,Comm/Fee,Basis,Realized P/L,Realized P/L %,MTM P/L,Code\n"
        "Trades,Data,Order,Equity and Index Options,USD,SPXW 14SEP26 6960 C,"
        '"2026-09-14, 16:20:00",-1,0,0,0,0,0,0,0,0,C;Ex\n'
        "Option Cash Settlements,Header,Currency,Date,Description,Amount\n"
        'Option Cash Settlements,Data,USD,"2026-09-14, 16:20:00",'
        "Exercise ( SPXW 14SEP26 6960 C ),482\n"
        "Option Cash Settlements,Data,Total,,,482\n"
    )
    extracted = ibkr.extract(content, "cashsettle.csv")
    check_balances(extracted)
    [closed] = [
        t
        for t in extracted.transactions
        if isinstance(t, SecurityTrade) and t.ticker == "SPXW 14SEP26 6960 C"
    ]
    assert (closed.amount, closed.cost, closed.price, closed.position_effect) == (
        Decimal(482),
        Decimal(-482),
        Decimal("4.82"),
        "close",
    )
    assert closed.option == OptionContract(
        "SPXW", date(2026, 9, 14), Decimal(6960), "call", Decimal(100)
    )
    assert not any(
        t.source_ref.startswith("Option Cash Settlements") for t in extracted.transactions
    )


def test_ibkr_occ_option_symbol_and_fallback_multipliers_and_refusals() -> None:
    occ_trade = (
        "Trades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,Quantity,"
        "T. Price,C. Price,Proceeds,Comm/Fee,Basis,Realized P/L,Realized P/L %,MTM P/L,Code\n"
        "Trades,Data,Order,Equity and Index Options,USD,ACME  261016C00175500,"
        '"2026-09-15, 16:00:00",1,0,0,0,0,0,0,0,0,C;Ep\n'
    )
    extracted = ibkr.extract(CSV + occ_trade, "occ.csv")
    [opt_trade] = [
        t
        for t in extracted.transactions
        if isinstance(t, SecurityTrade) and t.ticker == "ACME  261016C00175500"
    ]
    assert opt_trade.option == OptionContract(
        "ACME", date(2026, 10, 16), Decimal("175.5"), "call", Decimal(100)
    )

    bad = CSV.replace("NQ 16OCT26 21500 P", "BAD_OPTION_SYM")
    with pytest.raises(ExtractionError, match="cannot parse option symbol"):
        ibkr.extract(bad, "bad.csv")

    bad_mult = CSV.replace("NQ 16OCT26 21500 P,-1,20,", "NQ 16OCT26 21500 P,-1,0,")
    with pytest.raises(ExtractionError, match="invalid option multiplier"):
        ibkr.extract(bad_mult, "bad_mult.csv")


def test_an_unknown_grant_activity_is_refused() -> None:
    content = CSV + GRANTS.replace("Stock Award Vesting", "Stock Award Forfeiture")
    with pytest.raises(UnsupportedStatementError, match="Stock Award Forfeiture"):
        ibkr.extract(content, source_file="activity.csv")


def test_ibkr_monthly_futures_option_symbol_uses_instrument_expiry_and_multiplier() -> None:
    trade = (
        "Trades,Header,DataDiscriminator,Asset Category,Currency,Symbol,Date/Time,Quantity,"
        "T. Price,C. Price,Proceeds,Comm/Fee,Basis,Realized P/L,Realized P/L %,MTM P/L,Code\n"
        "Trades,Data,Order,Options On Futures,USD,XX DEC26 100 P,"
        '"2026-09-15, 16:00:00",-1,0.25,0.25,250,-1.5,-248.5,0,0,0,O\n'
    )
    info = (
        "Financial Instrument Information,Header,Asset Category,Symbol,Description,Conid,"
        "Underlying,Listing Exch,Multiplier,Expiry,Delivery Month,Type,Strike,Code\n"
        "Financial Instrument Information,Data,Options On Futures,OXXZ6 P1000,XX DEC26 100 P,"
        '999999,XXZ6,CBOT,"1,000",2026-11-20,2026-12,P,100,\n'
    )
    with_info = ibkr.extract(CSV + trade + info, "monthly.csv")
    [opt] = [
        t
        for t in with_info.transactions
        if isinstance(t, SecurityTrade) and t.ticker == "XX DEC26 100 P"
    ]
    assert opt.option == OptionContract(
        "XX", date(2026, 11, 20), Decimal(100), "put", Decimal(1000)
    )

    without_info = ibkr.extract(CSV + trade, "monthly_no_info.csv")
    [fallback] = [
        t
        for t in without_info.transactions
        if isinstance(t, SecurityTrade) and t.ticker == "XX DEC26 100 P"
    ]
    assert fallback.option == OptionContract(
        "XX", date(2026, 12, 1), Decimal(100), "put", Decimal(1000)
    )


def _with_corp_action(row: str, *, extra: str = "") -> str:
    return (
        CSV.replace(
            "Corporate Actions,Data,Total,,,,,,5000,0,120.4,",
            f"{row}\nCorporate Actions,Data,Total,,,,,,5000,0,120.4,",
        )
        + extra
    )


def _split_legs(extracted: Extraction) -> list[SecurityTrade]:
    return [
        t
        for t in extracted.transactions
        if isinstance(t, SecurityTrade) and t.description.startswith("Split ")
    ]


@pytest.mark.parametrize(
    ("action_desc", "qty", "expected_close", "expected_open"),
    [
        (
            "ACME(US0000000001) Split 8 for 1 (ACME  261120P00100000, ACME 20NOV26 100 P, )",
            "-7",
            (
                "ACME 20NOV26 800 P",
                Decimal(1),
                "Split 8 for 1 close: 1 ACME 20NOV26 800 P",
                OptionContract("ACME", date(2026, 11, 20), Decimal(800), "put", Decimal(100)),
            ),
            (
                "ACME 20NOV26 100 P",
                Decimal(-8),
                "Split 8 for 1 open: 8 ACME 20NOV26 100 P",
                OptionContract("ACME", date(2026, 11, 20), Decimal(100), "put", Decimal(100)),
            ),
        ),
        (
            "ACME(US0000000001) Split 2 for 1 (ACME  261016C00120000, ACME 16OCT26 120 C, )",
            "2",
            (
                "ACME 16OCT26 240 C",
                Decimal(-2),
                "Split 2 for 1 close: 2 ACME 16OCT26 240 C",
                OptionContract("ACME", date(2026, 10, 16), Decimal(240), "call", Decimal(100)),
            ),
            (
                "ACME 16OCT26 120 C",
                Decimal(4),
                "Split 2 for 1 open: 4 ACME 16OCT26 120 C",
                OptionContract("ACME", date(2026, 10, 16), Decimal(120), "call", Decimal(100)),
            ),
        ),
        (
            "ACME(US0000000001) Split 8 for 1 (ACME  261120P00106250, ACME 20NOV26 106.25 P, )",
            "-7",
            (
                "ACME 20NOV26 850 P",
                Decimal(1),
                "Split 8 for 1 close: 1 ACME 20NOV26 850 P",
                OptionContract("ACME", date(2026, 11, 20), Decimal(850), "put", Decimal(100)),
            ),
            (
                "ACME 20NOV26 106.25 P",
                Decimal(-8),
                "Split 8 for 1 open: 8 ACME 20NOV26 106.25 P",
                OptionContract("ACME", date(2026, 11, 20), Decimal("106.25"), "put", Decimal(100)),
            ),
        ),
        (
            "ACME(US0000000001) Split 3 for 2 (ACME  260908C00100000, ACME 8SEP26 100 C, )",
            "1",
            (
                "ACME 08SEP26 150 C",
                Decimal(-2),
                "Split 3 for 2 close: 2 ACME 08SEP26 150 C",
                OptionContract("ACME", date(2026, 9, 8), Decimal(150), "call", Decimal(100)),
            ),
            (
                "ACME 8SEP26 100 C",
                Decimal(3),
                "Split 3 for 2 open: 3 ACME 8SEP26 100 C",
                OptionContract("ACME", date(2026, 9, 8), Decimal(100), "call", Decimal(100)),
            ),
        ),
        (
            "ACME(US0000000001) Split 1 for 2 (ACME  261016C00200000, ACME 16OCT26 200 C, )",
            "-2",
            (
                "ACME 16OCT26 100 C",
                Decimal(-4),
                "Split 1 for 2 close: 4 ACME 16OCT26 100 C",
                OptionContract("ACME", date(2026, 10, 16), Decimal(100), "call", Decimal(100)),
            ),
            (
                "ACME 16OCT26 200 C",
                Decimal(2),
                "Split 1 for 2 open: 2 ACME 16OCT26 200 C",
                OptionContract("ACME", date(2026, 10, 16), Decimal(200), "call", Decimal(100)),
            ),
        ),
        (
            "ACME(US0000000001) Split 1 for 10 (ACME  261016C00101000, ACME 16OCT26 101 C, )",
            "-9",
            (
                "ACME 16OCT26 10.1 C",
                Decimal(-10),
                "Split 1 for 10 close: 10 ACME 16OCT26 10.1 C",
                OptionContract("ACME", date(2026, 10, 16), Decimal("10.1"), "call", Decimal(100)),
            ),
            (
                "ACME 16OCT26 101 C",
                Decimal(1),
                "Split 1 for 10 open: 1 ACME 16OCT26 101 C",
                OptionContract("ACME", date(2026, 10, 16), Decimal(101), "call", Decimal(100)),
            ),
        ),
        (
            "ACME(US0000000001) Split 2 for 1 (ACME  260908C00120000, )",
            "-1",
            (
                "ACME 08SEP26 240 C",
                Decimal(1),
                "Split 2 for 1 close: 1 ACME 08SEP26 240 C",
                OptionContract("ACME", date(2026, 9, 8), Decimal(240), "call", Decimal(100)),
            ),
            (
                "ACME  260908C00120000",
                Decimal(-2),
                "Split 2 for 1 open: 2 ACME  260908C00120000",
                OptionContract("ACME", date(2026, 9, 8), Decimal(120), "call", Decimal(100)),
            ),
        ),
    ],
)
def test_option_split_corporate_actions_emit_close_and_open_legs(
    action_desc: str,
    qty: str,
    expected_close: tuple[str, Decimal, str, OptionContract],
    expected_open: tuple[str, Decimal, str, OptionContract],
) -> None:
    row = (
        f'Corporate Actions,Data,Equity and Index Options,USD,2026-09-14,"2026-09-11, 20:25:00",'
        f'"{action_desc}",{qty},0,0,0,'
    )
    extracted = ibkr.extract(_with_corp_action(row), "split.csv")
    check_balances(extracted)
    close_leg, open_leg = _split_legs(extracted)
    assert (
        close_leg.ticker,
        close_leg.quantity,
        close_leg.description,
        close_leg.option,
    ) == expected_close
    assert (
        open_leg.ticker,
        open_leg.quantity,
        open_leg.description,
        open_leg.option,
    ) == expected_open
    assert (close_leg.position_effect, open_leg.position_effect) == ("close", "open")
    assert (close_leg.source_ref, open_leg.source_ref) == (
        "Corporate Actions:3:close",
        "Corporate Actions:3:open",
    )
    for leg in (close_leg, open_leg):
        assert (leg.date, leg.account, leg.currency, leg.amount, leg.price, leg.cost) == (
            date(2026, 9, 14),
            "IBKR USD",
            "USD",
            Decimal(0),
            Decimal(0),
            Decimal(0),
        )
        assert (leg.kind, leg.category, leg.asset_tab) == (
            Kind.SECURITY_TRADE,
            categories.INVESTMENTS,
            "Options",
        )


def test_option_split_inherits_monthly_futures_format_and_instrument_multipliers() -> None:
    row = (
        "Corporate Actions,Data,Options On Futures - Held with Interactive Brokers,USD,"
        '2026-09-14,"2026-09-11, 20:25:00",'
        '"XX Split 2 for 1 (OXXZ6 P1000, XX DEC26 100 P, )",-1,0,0,0,'
    )
    info = (
        "Financial Instrument Information,Header,Asset Category,Symbol,Description,Conid,"
        "Underlying,Listing Exch,Multiplier,Expiry,Delivery Month,Type,Strike,Code\n"
        "Financial Instrument Information,Data,Options On Futures,OXXZ6 P1000,XX DEC26 100 P,"
        '999999,XXZ6,CBOT,"1,000",2026-11-20,2026-12,P,100,\n'
        "Financial Instrument Information,Data,Options On Futures,OXXZ6 P2000,XX DEC26 200 P,"
        '999998,XXZ6,CBOT,"500",2026-11-20,2026-12,P,200,\n'
    )
    extracted = ibkr.extract(_with_corp_action(row, extra=info), "fut_split.csv")
    check_balances(extracted)
    close_leg, open_leg = _split_legs(extracted)
    assert close_leg.ticker == "XX DEC26 200 P"
    assert open_leg.ticker == "XX DEC26 100 P"
    assert close_leg.option == OptionContract(
        "XX", date(2026, 11, 20), Decimal(200), "put", Decimal(500)
    )
    assert open_leg.option == OptionContract(
        "XX", date(2026, 11, 20), Decimal(100), "put", Decimal(1000)
    )


@pytest.mark.parametrize(
    "row",
    [
        # Zero-quantity option split is skipped without emitting 0-quantity trades.
        (
            'Corporate Actions,Data,Equity and Index Options,USD,2026-09-14,"2026-09-11, 20:25:00",'
            '"ACME(US0000000001) Split 2 for 1 (ACME  261016C00120000, ACME 16OCT26 120 C, )",'
            "0,0,0,0,"
        ),
        # Non-split zero-proceeds option corporate action is skipped.
        (
            'Corporate Actions,Data,Equity and Index Options,USD,2026-09-14,"2026-09-11, 20:25:00",'
            '"ACME(US0000000001) Symbol Change (ACME  261016C00120000, ACME 16OCT26 120 C, )",'
            "0,0,0,0,"
        ),
        # Zero-proceeds corporate action on an unrelated category is skipped.
        ('Corporate Actions,Data,Bonds,USD,2026-09-14,"2026-09-11, 20:25:00","BOND Note",0,0,0,0,'),
    ],
)
def test_zero_quantity_and_non_split_option_corporate_actions_are_skipped(row: str) -> None:
    extracted = ibkr.extract(_with_corp_action(row), "noop.csv")
    check_balances(extracted)
    assert _split_legs(extracted) == []


@pytest.mark.parametrize(
    ("action_desc", "qty", "proceeds", "exc", "match"),
    [
        (
            "ACME(US0000000001) Split 1 for 1 (ACME  261016C00120000, ACME 16OCT26 120 C, )",
            "-1",
            "0",
            UnsupportedStatementError,
            "unsupported option split",
        ),
        (
            "ACME(US0000000001) Split 0 for 1 (ACME  261016C00120000, ACME 16OCT26 120 C, )",
            "-1",
            "0",
            UnsupportedStatementError,
            "unsupported option split",
        ),
        (
            "ACME(US0000000001) Split 2 for 0 (ACME  261016C00120000, ACME 16OCT26 120 C, )",
            "-1",
            "0",
            UnsupportedStatementError,
            "unsupported option split",
        ),
        (
            "ACME(US0000000001) Split 2 for 1 without parens",
            "-1",
            "0",
            UnsupportedStatementError,
            "unsupported option split",
        ),
        (
            "ACME(US0000000001) Split 3 for 1 (ACME  261016C00120000, ACME 16OCT26 120 C, )",
            "-1",
            "0",
            UnsupportedStatementError,
            "whole contracts",
        ),
        (
            "ACME(US0000000001) Split 1 for 3 (ACME  261016C00100000, ACME 16OCT26 100 C, )",
            "-2",
            "0",
            UnsupportedStatementError,
            "exact decimal",
        ),
        (
            "ACME(US0000000001) Split 2 for 1 (ACME 32OCT26 120 C, ACME 16FOO26 120 C, BAD)",
            "-1",
            "0",
            ExtractionError,
            "cannot parse option symbol",
        ),
        (
            "ACME(US0000000001) Split 2 for 1 (ACME  261016C00120000, ACME 16OCT26 120 C, )",
            "-1",
            "12.50",
            UnsupportedStatementError,
            "unsupported corporate action",
        ),
    ],
)
def test_invalid_or_unsupported_option_splits_raise(
    action_desc: str,
    qty: str,
    proceeds: str,
    exc: type[Exception],
    match: str,
) -> None:
    row = (
        f'Corporate Actions,Data,Equity and Index Options,USD,2026-09-14,"2026-09-11, 20:25:00",'
        f'"{action_desc}",{qty},{proceeds},0,0,'
    )
    with pytest.raises(exc, match=match):
        ibkr.extract(_with_corp_action(row), "bad_split.csv")


# ------------------------------------------------------------------ combined statements

PERIOD = "September 1, 2026 - September 30, 2026"
OTHER = CSV.replace("U12345678", "U87654321")
NAV = ("9042.5", "15732.8")  # the total Net Asset Value the fixture prints, prior and current


def combined(
    *parts: str,
    summary: tuple[tuple[str, str, str], ...] = (
        ("U12345678", *NAV),
        ("U87654321", *NAV),
    ),
    period: str = PERIOD,
) -> str:
    """A combined statement: a cover listing `summary` (account, prior, current NAV), then
    `parts` (the fixture as both invented accounts by default)."""
    rows = "".join(
        f"Account Summary,Data,CHF,{account},,Lukas Meier,{prior},{current},1%\n"
        for account, prior, current in summary
    )
    cover = (
        "Statement,Header,Field Name,Field Value\n"
        f'Statement,Data,Period,"{period}"\n'
        "Account Summary,Header,Currency,Account,Account Alias,Name,Prior NAV,Current NAV,TWR\n"
        f"{rows}Account Summary,Data,Total,,,,1,2,\n"
    )
    return cover + "".join(parts or (CSV, OTHER))


def test_the_statement_of_one_account_is_not_split() -> None:
    assert ibkr.split(CSV) == ()
    assert ibkr.SOURCE.splits is ibkr.split


def test_a_combined_statement_splits_into_one_whole_statement_per_account() -> None:
    parts = ibkr.split("\ufeff" + combined())
    assert parts == (("U12345678", CSV), ("U87654321", OTHER))
    for account, text in parts:
        extraction = ibkr.extract(text, f"{account}.csv")
        assert extraction.account_id == account
        check_balances(extraction)


def test_a_statement_that_prints_no_net_asset_value_has_none_to_check() -> None:
    lines = OTHER.splitlines(keepends=True)
    bare = "".join(line for line in lines if "Net Asset Value" not in line)
    text = combined(CSV, bare, summary=(("U12345678", *NAV), ("U87654321", "1", "2")))
    assert ibkr.split(text) == (("U12345678", CSV), ("U87654321", bare))


def test_a_combined_statement_is_never_read_as_one() -> None:
    with pytest.raises(ExtractionError, match="several accounts"):
        ibkr.extract(combined(), "combined.csv")


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (CSV + OTHER, "no Account Summary"),
        (combined(summary=(("U12345678", *NAV),)), "Account Summary lists U12345678"),
        (combined(CSV, CSV), "statements of U12345678, U12345678"),
        (combined(OTHER, CSV), "statements of U87654321, U12345678"),
        (combined(summary=(("U1", "1", "2"), ("U1", "1", "2"))), "listed twice"),
        (combined(summary=(("../x", "1", "2"), ("U2", "1", "2"))), "no account number"),
        (combined(period="sometime"), "cannot read statement period"),
        (combined(CSV, OTHER.replace("Data,Account,", "Data,Acct,")), "names no account"),
        (
            combined(CSV, OTHER.replace("September 30", "September 29")),
            "statement of U87654321 is not of the period",
        ),
        (
            combined(summary=(("U12345678", *NAV), ("U87654321", "9042.5", "15732.9"))),
            (
                "U87654321 prints a Net Asset Value of 9042.5 to 15732.8, its Account Summary "
                "9042.5 to 15732.9"
            ),
        ),
    ],
)
def test_statements_that_do_not_add_up_to_their_cover_are_refused(text: str, problem: str) -> None:
    with pytest.raises(ExtractionError, match=re.escape(problem)):
        ibkr.split(text)
