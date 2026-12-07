from datetime import date
from decimal import Decimal

import pytest

from scrooge import categories
from scrooge.cashflow import Grouping
from scrooge.models import Kind
from scrooge.query import Filter
from scrooge.web import forms

NOT_A_DAY = "is not a day, a month or a year like 2025-05-17 or 2025-05."


def test_nothing_asked_is_the_empty_filter() -> None:
    assert forms.transactions_filter({}) == forms.Parsed(Filter(), ())
    blank = dict.fromkeys(
        ["from", "to", "owner", "account", "category", "kind", "direction", "min"], " "
    )
    assert forms.transactions_filter(blank) == forms.Parsed(Filter(), ())


def test_every_field_is_read() -> None:
    params = {
        "from": "2025-05",
        "to": "2025-05",
        "booking": "1",
        "owner": "Lukas",
        "account": "Migros",
        "category": categories.EATING_OUT,
        "kind": "expense",
        "direction": "out",
        "min": "10",
        "max": "1'250.50",
        "text": " konsum ",
        "merchant": " Trattoria Ölberg ",
        "exclude_transfers": "1",
    }
    assert forms.transactions_filter(params) == forms.Parsed(
        Filter(
            first=date(2025, 5, 1),
            last=date(2025, 5, 31),
            booking=True,
            owner="Lukas",
            account="Migros",
            category=categories.EATING_OUT,
            kind=Kind.EXPENSE,
            at_least=Decimal(10),
            at_most=Decimal("1250.50"),
            text="konsum",
            merchant="Trattoria Ölberg",
            direction="out",
            exclude_transfers=True,
        ),
        (),
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", True),
        ("true", True),
        (" TRUE ", True),
        ("yes", True),
        ("0", False),
        ("false", False),
        (" FALSE ", False),
        ("no", False),
        ("off", False),
        ("", False),
        ("   ", False),
    ],
)
def test_exclude_transfers_flag_parses_truthy_and_falsy_values(raw: str, expected: bool) -> None:
    assert forms.transactions_filter({"exclude_transfers": raw}) == forms.Parsed(
        Filter(exclude_transfers=expected), ()
    )


def test_direction_is_normalized_and_validated() -> None:
    assert forms.transactions_filter({"direction": "in"}) == forms.Parsed(
        Filter(direction="in"), ()
    )
    assert forms.transactions_filter({"direction": " IN "}) == forms.Parsed(
        Filter(direction="in"), ()
    )
    assert forms.transactions_filter({"direction": "out"}) == forms.Parsed(
        Filter(direction="out"), ()
    )
    refused = forms.transactions_filter({"direction": "both"})
    assert refused == forms.Parsed(Filter(), ("'both' is not in or out.",))


def test_several_kinds_are_read_apart_by_commas() -> None:
    parsed = forms.transactions_filter({"kind": "dividend, tax,interest"})
    assert parsed == forms.Parsed(Filter(kinds=(Kind.DIVIDEND, Kind.TAX, Kind.INTEREST)), ())
    refused = forms.transactions_filter({"kind": "dividend,gift"})
    assert refused.wanted == Filter(kind=Kind.DIVIDEND)
    assert refused.errors == ("'gift' is not a kind of transaction.",)


def test_a_kind_of_account_is_read_by_its_name() -> None:
    parsed = forms.transactions_filter({"accounts": "broker"})
    assert parsed == forms.Parsed(Filter(account_kinds=("broker_cash", "broker_securities")), ())
    refused = forms.transactions_filter({"accounts": "savings"})
    assert refused.wanted == Filter()
    assert refused.errors == ("'savings' is not broker, bank or card accounts.",)


def test_a_year_or_a_day_works_as_either_end_and_a_size_has_no_sign() -> None:
    parsed = forms.transactions_filter({"from": "2025", "to": "2026-02-03", "min": "-1,000"})
    assert parsed.wanted == Filter(date(2025, 1, 1), date(2026, 2, 3), at_least=Decimal(1000))


@pytest.mark.parametrize(
    ("params", "error"),
    [
        ({"from": "May"}, f"'May' {NOT_A_DAY}"),
        ({"to": "2025-13"}, f"'2025-13' {NOT_A_DAY}"),
        ({"kind": "gift"}, "'gift' is not a kind of transaction."),
        ({"min": "a lot"}, "'a lot' is not an amount like 1234.56."),
        ({"max": "NaN"}, "'NaN' is not an amount like 1234.56."),
        ({"max": "Infinity"}, "'Infinity' is not an amount like 1234.56."),
        ({"min": "1e30"}, "'1e30' is not an amount like 1234.56."),
        ({"max": "1E+400000"}, "'1E+400000' is not an amount like 1234.56."),
        ({"min": "-9223372036.9"}, "'-9223372036.9' is not an amount like 1234.56."),
    ],
)
def test_a_field_that_cannot_be_read_is_reported_and_left_unset(
    params: dict[str, str], error: str
) -> None:
    assert forms.transactions_filter(params) == forms.Parsed(Filter(), (error,))


def test_the_largest_amount_the_database_holds_is_still_an_amount() -> None:
    parsed = forms.transactions_filter({"min": "9223372036.854775807"})
    assert parsed == forms.Parsed(Filter(at_least=Decimal("9223372036.854775807")), ())


def test_a_cash_flow_range_is_by_month_unless_asked() -> None:
    everything = forms.CashFlowRange(None, None, None, Grouping.MONTH, ())
    assert forms.cashflow_range({}) == everything
    assert forms.cashflow_range({"by": " ", "from": ""}) == everything
    asked = {"from": "2025", "to": "2026-03", "owner": "Lukas", "by": "quarter"}
    assert forms.cashflow_range(asked) == forms.CashFlowRange(
        date(2025, 1, 1), date(2026, 3, 31), "Lukas", Grouping.QUARTER, ()
    )


def test_a_cash_flow_range_that_cannot_be_read_is_reported() -> None:
    parsed = forms.cashflow_range({"from": "May", "by": "decade"})
    assert parsed == forms.CashFlowRange(
        None,
        None,
        None,
        Grouping.MONTH,
        ("'decade' is not week, month, quarter or year.", f"'May' {NOT_A_DAY}"),
    )


def test_holdings_are_shown_in_euros_unless_asked() -> None:
    assert forms.holdings_view({}) == forms.HoldingsView(None, "EUR", ())
    asked = {"owner": " Lukas ", "currency": "chf", "by": "asset"}
    assert forms.holdings_view(asked) == forms.HoldingsView("Lukas", "CHF", ())


def test_a_currency_holdings_cannot_be_shown_in_is_reported() -> None:
    assert forms.holdings_view({"currency": "xau"}) == forms.HoldingsView(
        None, "EUR", ("'XAU' is not one of EUR, CHF, USD, GBP, JPY.",)
    )


def test_net_worth_is_in_euros_and_by_asset_type_unless_asked() -> None:
    assert forms.networth_view({}) == forms.NetWorthView(None, "EUR", "asset", ())
    asked = {"owner": " Lukas ", "currency": "chf", "by": "total"}
    assert forms.networth_view(asked) == forms.NetWorthView("Lukas", "CHF", "total", ())
    assert forms.networth_view({"by": " "}).by == "asset"


def test_a_breakdown_that_cannot_be_read_is_reported_and_asset_type_shown() -> None:
    assert forms.networth_view({"by": "shape"}) == forms.NetWorthView(
        None, "EUR", "asset", ("'shape' is not total, asset, owner or liquidity.",)
    )


def test_a_context_is_of_exactly_one_category_merchant_or_account() -> None:
    asked = forms.context_view({"merchant": " Trattoria ", "owner": "Anna", "text": "x"})
    assert asked == forms.ContextView("Anna", "EUR", "merchant", "Trattoria", ())
    assert forms.context_view({"account": "Migros", "currency": "chf"}).currency == "CHF"
    scoped = forms.context_view(
        {"category": categories.GROUP_HOME, "from": "2025", "to": "2025-06", "sort": "LARGEST"}
    )
    assert scoped == forms.ContextView(
        None,
        "EUR",
        "category",
        categories.GROUP_HOME,
        (),
        first=date(2025, 1, 1),
        last=date(2025, 6, 30),
        sort="largest",
    )
    for params in ({}, {"category": " "}, {"category": categories.GROUP_HOME, "account": "Migros"}):
        refused = forms.context_view(params)
        assert (refused.kind, refused.name) == ("", "")
        assert refused.errors == ("Ask for exactly one of category, merchant and account.",)
    inverted = forms.context_view(
        {"category": categories.GROUP_HOME, "from": "2026-02", "to": "2025-12"}
    )
    assert (inverted.first, inverted.last, inverted.errors) == (
        None,
        None,
        ("'from' must not be after 'to'.",),
    )
    bad_sort = forms.context_view({"category": categories.GROUP_HOME, "sort": "oldest"})
    assert (bad_sort.sort, bad_sort.errors) == (
        "latest",
        ("'oldest' is not latest or largest.",),
    )


def test_performance_is_over_the_year_to_date_unless_another_range_is_asked() -> None:
    assert forms.performance_view({}) == forms.PerformanceView(None, "EUR", "ytd", ())
    for asked_raw, expected in (
        ("1m", "1m"),
        ("6M", "6m"),
        ("1y", "1y"),
        ("ytd", "ytd"),
        ("2025", "2025"),
        ("ALL", "all"),
    ):
        asked = forms.performance_view({"owner": "Anna", "currency": "usd", "range": asked_raw})
        assert asked == forms.PerformanceView("Anna", "USD", expected, ())
    for bad in ("3m", "3y", "5y", "0000"):
        wrong = forms.performance_view({"range": bad})
        assert (wrong.range, wrong.errors) == (
            "ytd",
            (f"'{bad}' is not one of 1m, 6m, ytd, 1y, all or a year.",),
        )
        bad_analysis = forms.analysis_view({"range": bad})
        assert (bad_analysis.range, bad_analysis.errors) == (
            None,
            (f"'{bad}' is not one of 1m, 6m, ytd, 1y, all or a year.",),
        )
    assert forms.analysis_view({"range": "2025"}).range == "2025"
    assert forms.analysis_view({"range": "6M"}).range == "6m"


def test_compare_view_validates_owner_currency_and_align() -> None:
    assert forms.compare_view({}) == forms.CompareView(None, "EUR", None, ())
    assert forms.compare_view({"owner": " Lukas ", "currency": "chf", "align": "FULL"}) == (
        forms.CompareView("Lukas", "CHF", "full", ())
    )
    assert forms.compare_view({"align": "ytd"}).align == "ytd"
    bad = forms.compare_view({"currency": "xau", "align": "quarter"})
    assert bad == forms.CompareView(
        None,
        "EUR",
        None,
        ("'XAU' is not one of EUR, CHF, USD, GBP, JPY.", "'quarter' is not ytd or full."),
    )


def test_portfolio_performance_reads_account_selection() -> None:
    assert forms.portfolio_performance_view({}) == forms.PortfolioPerformanceView(
        None, "EUR", "ytd", None, ()
    )
    assert forms.portfolio_performance_view({"accounts": "*"}) == forms.PortfolioPerformanceView(
        None, "EUR", "ytd", ("*",), ()
    )
    assert forms.portfolio_performance_view({"accounts": "none"}) == forms.PortfolioPerformanceView(
        None, "EUR", "ytd", (), ()
    )
    chosen = forms.portfolio_performance_view(
        {"accounts": " Lukas:IBKR | Anna:Tastytrade ", "compare": " sp500 | 60_40 | sp500 "}
    )
    assert chosen.selected == ("Lukas:IBKR", "Anna:Tastytrade")
    assert chosen.compare == ("sp500", "60_40")
    perf_compare = forms.performance_view({"compare": "gold|tbills, sp500, gold"})
    assert perf_compare.compare == ("gold", "tbills", "sp500")
