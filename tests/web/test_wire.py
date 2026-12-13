"""The one way the pages and the JSON take a currency that has no stored rate: the figure
is left out, the reason is said, and nothing else is lost. And a person as the JSON sends them."""

from datetime import date
from decimal import Decimal

import pytest

from scrooge import build, categories, months, networth, portfolio, query
from scrooge.web import wire


def test_the_figure_is_returned_and_nothing_is_said() -> None:
    errors: list[str] = []
    assert wire.unless_rate_missing(errors, lambda: 42, None) == 42
    assert errors == []


def test_a_missing_rate_gives_the_fallback_and_one_sentence() -> None:
    errors = ["Earlier."]

    def worth() -> int:
        raise networth.MissingRateError("no rate is stored for JPY")

    assert wire.unless_rate_missing(errors, worth, None) is None
    assert errors == ["Earlier.", "No rate is stored for JPY."]


def test_any_other_error_is_not_swallowed() -> None:
    def broken() -> int:
        raise ValueError("a bug")

    with pytest.raises(ValueError, match="a bug"):
        wire.unless_rate_missing([], broken, None)


def test_build_info_is_serialized_with_and_without_sha() -> None:
    assert wire.build(build.Info(version="0.1.0", sha="ccfa0c1", date="2026-11-30")) == {
        "version": "0.1.0",
        "sha": "ccfa0c1",
        "date": "2026-11-30",
    }
    assert wire.build(build.Info(version="0.1.0", sha=None, date="2026-11-30")) == {
        "version": "0.1.0",
        "sha": None,
        "date": "2026-11-30",
    }


def test_a_person_is_sent_without_a_day_covered_unless_one_is_given() -> None:
    anna = query.Person("Anna", committed=0, first=None, last=None, staged=0, transactions=0)
    assert wire.person(anna)["covered"] is None
    assert wire.person(anna, date(2026, 9, 30))["covered"] == "2026-09-30"


def test_parts_of_a_whole_are_sent_in_whole_percents_that_add_up() -> None:
    # 48.5% and 51.5% each rounded would be 49% and 52%.
    assert wire.whole_percents([Decimal("0.485"), Decimal("0.515")]) == ["49", "51"]
    # A part below zero: the others add up to more than 100, all of them to 100.
    assert wire.whole_percents([Decimal("-0.070575"), Decimal("1.070575")]) == ["-7", "107"]
    assert wire.whole_percents([None, None]) == [None, None]


def test_parts_of_a_whole_are_sent_to_the_tenth_rounded_once_and_adding_up() -> None:
    # Sent to the hundredth, 48.449 would be 48.45 and the app's tenth 48.5: rounded twice.
    # And 48.5 with 51.6 is 100.1.
    whole = Decimal(100)
    assert wire.tenths([Decimal("48.449"), Decimal("51.551")], whole) == ["48.4", "51.6"]
    # What is owed is below zero: the others add up to more than 100, all of them to 100.
    assert wire.tenths([Decimal(-70), Decimal(1070)], Decimal(1000)) == ["-7.0", "107.0"]
    assert wire.tenths([Decimal(1), Decimal(2)], Decimal(3)) == ["33.3", "66.7"]
    assert wire.tenths([Decimal(5)], Decimal(0)) == [None]
    assert wire.tenths([Decimal(5), Decimal(-10)], Decimal(-5)) == [None, None]


def test_securities_worth_nothing_in_all_have_shares_of_zero() -> None:
    held = portfolio.Portfolio("CHF", None, (), ())
    sent = wire.holdings(held)
    assert sent["holdings"] == []
    assert sent["spread"] == {by: [] for by in portfolio.SPREADS}
    assert wire._of_securities([Decimal(5), Decimal(-5)], Decimal(0)) == ["0", "0"]


def test_position_and_holding_wire_include_cost_source_date_and_note() -> None:
    pos = portfolio.Position(
        owner="Lukas",
        account="IBKR USD",
        symbol="WIDG",
        name="Widget",
        type="etf",
        asset=networth.ETFS,
        currency="USD",
        quantity=Decimal(10),
        price=Decimal(55),
        price_day=date(2026, 9, 30),
        price_is_trade=False,
        maturity=None,
        value_native=Decimal("550.00"),
        value=Decimal("440.00"),
        cost_native=Decimal("500.00"),
        gain_native=Decimal("50.00"),
        cost=Decimal("400.00"),
        gain=Decimal("40.00"),
        cost_source="manual",
        cost_scope="opening",
        cost_date=date(2025, 6, 1),
        cost_note="opening lot",
        opening_quantity=Decimal(6),
        manual_cost_native=Decimal(300),
        has_trades=True,
    )
    held = portfolio.Portfolio("CHF", date(2026, 9, 30), (pos,), ())
    sent = wire.holdings(held)
    holdings_list = sent["holdings"]
    assert isinstance(holdings_list, list)
    [item] = holdings_list
    assert item["cost_source"] == "manual"
    assert item["cost_scope"] == "opening"
    [wired_pos] = item["positions"]
    assert wired_pos["cost_source"] == "manual"
    assert wired_pos["cost_scope"] == "opening"
    assert wired_pos["cost_date"] == "2025-06-01"
    assert wired_pos["cost_note"] == "opening lot"
    assert wired_pos["opening_quantity"] == "6"
    assert wired_pos["manual_cost_native"] == "300"
    assert wired_pos["has_trades"] is True


def test_transaction_total_serializes_exact_in_out_and_net() -> None:
    found = query.Sum(
        "",
        "CHF",
        5,
        Decimal("20.05"),
        money_in=Decimal("1500.25"),
        money_out=Decimal("-1480.20"),
    )
    assert wire.transaction_total(found) == {
        "currency": "CHF",
        "count": 5,
        "total": "20.05",
        "money_in": "1500.25",
        "money_out": "-1480.20",
        "cashflow_in": "1500.25",
        "cashflow_out": "-1480.20",
        "transfer_in": "0",
        "transfer_out": "0",
        "transfers": "0",
        "transfer_count": 0,
    }

    with_transfers = query.Sum(
        "",
        "CHF",
        7,
        Decimal("450.05"),
        money_in=Decimal("2500.25"),
        money_out=Decimal("-2050.20"),
        transfer_in=Decimal("1000.00"),
        transfer_out=Decimal("-570.00"),
        transfer_count=2,
    )
    assert wire.transaction_total(with_transfers) == {
        "currency": "CHF",
        "count": 7,
        "total": "450.05",
        "money_in": "2500.25",
        "money_out": "-2050.20",
        "cashflow_in": "1500.25",
        "cashflow_out": "-1480.20",
        "transfer_in": "1000.00",
        "transfer_out": "-570.00",
        "transfers": "430.00",
        "transfer_count": 2,
    }


def test_account_wire_includes_quiet_and_monthly_cadence() -> None:
    monthly_bank = months.Coverage("Lukas", "Migros", "migros", date(2026, 9, 30), None)
    quiet_bank = months.Coverage("Lukas", "Revolut", "revolut", date(2026, 2, 28), None, quiet=True)
    slower_source = months.Coverage("Anna", "Finpension 3a", "finpension", date(2025, 6, 30), None)

    assert wire.account(monthly_bank) == {
        "owner": "Lukas",
        "account": "Migros",
        "label": "Migros Bank account statement",
        "committed": "2026-09-30",
        "quiet": False,
        "monthly": True,
    }
    assert wire.account(quiet_bank) == {
        "owner": "Lukas",
        "account": "Revolut",
        "label": "Revolut account statement",
        "committed": "2026-02-28",
        "quiet": True,
        "monthly": False,
    }
    assert wire.account(slower_source) == {
        "owner": "Anna",
        "account": "Finpension 3a",
        "label": "finpension pillar 3a transactions",
        "committed": "2025-06-30",
        "quiet": False,
        "monthly": False,
    }


def test_choices_wire_includes_leaf_sides_and_localized_groups() -> None:
    found_en = query.Choices(
        accounts=("Migros",),
        categories=(
            (categories.GROUP_HOME, (categories.GROUP_HOME, categories.RENT)),
            (query.HEADINGS["income"], (categories.SALARY,)),
            (query.HEADINGS["transfer"], (categories.OWN_TRANSFER,)),
        ),
        leaves=(
            (categories.GROUP_HOME, (categories.RENT, categories.UTILITIES)),
            (query.HEADINGS["income"], (categories.SALARY,)),
            (query.HEADINGS["transfer"], (categories.OWN_TRANSFER,)),
        ),
        groups=(categories.GROUP_HOME, categories.GROUP_FOOD),
        label=categories.Labels(language="en"),
        account_groups=(query.AccountGroup("Migros", ("Migros",)),),
    )
    wired_en = wire.choices(found_en)
    assert wired_en["accounts"] == ["Migros"]
    assert wired_en["account_groups"] == [{"name": "Migros", "parts": ["Migros"]}]
    assert wired_en["categories"] == [
        {"heading": "Home", "names": ["Home", "Rent"]},
        {"heading": "Income", "names": ["Salary"]},
        {"heading": "Transfer", "names": ["Own transfer"]},
    ]
    assert wired_en["leaves"] == [
        {"heading": "Home", "side": "expenses", "names": ["Rent", "Utilities"]},
        {"heading": "Income", "side": "income", "names": ["Salary"]},
        {"heading": "Transfer", "side": "transfer", "names": ["Own transfer"]},
    ]
    assert wired_en["groups"] == ["Home", "Food"]

    found_it = query.Choices(
        accounts=found_en.accounts,
        categories=found_en.categories,
        leaves=found_en.leaves,
        groups=found_en.groups,
        label=categories.Labels(language="it"),
        account_groups=found_en.account_groups,
    )
    wired_it = wire.choices(found_it)
    assert wired_it["leaves"] == [
        {"heading": "Casa", "side": "expenses", "names": ["Affitto", "Utenze"]},
        {"heading": "Income", "side": "income", "names": ["Stipendio"]},
        {"heading": "Transfer", "side": "transfer", "names": ["Giroconto"]},
    ]
    assert wired_it["groups"] == ["Casa", "Alimentari"]
