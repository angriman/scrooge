from datetime import date
from decimal import Decimal

import pytest

from scrooge import categories
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors import wise
from scrooge.models import CashBalance, Extraction, Kind
from scrooge.validation import check_balances
from tests.extractors.golden import FIXTURES, assert_matches_golden

CSV = (FIXTURES / "wise" / "eur.csv").read_text(encoding="utf-8")
HEADER = CSV.splitlines()[0]
LEGACY_HEADER = (
    "TransferWise ID,Date,Amount,Currency,Description,Payment Reference,Running Balance,"
    "Exchange From,Exchange To,Exchange Rate,Payer Name,Payee Name,Payee Account Number,"
    "Merchant,Card Last Four Digits,Card Holder Full Name,Attachment,Note,Total fees"
)


@pytest.fixture(scope="module")
def result() -> Extraction:
    return wise.extract(CSV, source_file="eur.csv")


def _row(result: Extraction, ref: str) -> tuple[date, Decimal, Kind, str]:
    txn = next(t for t in result.transactions if t.source_ref == ref)
    return txn.booking_date, txn.amount, txn.kind, txn.category


def test_matches_golden_file(result: Extraction) -> None:
    assert_matches_golden(result, "wise")


def test_balances_and_period_follow_the_running_balance(result: Extraction) -> None:
    assert result.month == date(2026, 9, 1)
    assert result.period == (date(2026, 9, 2), date(2026, 9, 25))
    assert result.balances == (
        CashBalance("Wise EUR", "EUR", Decimal("500.00"), Decimal("650.00")),
    )
    check_balances(result)


def test_deterministic_categories(result: Extraction) -> None:
    assert _row(result, "11") == (
        date(2026, 9, 2),
        Decimal("300.00"),
        Kind.TRANSFER,
        categories.OWN_TRANSFER,
    )
    assert _row(result, "8") == (
        date(2026, 9, 9),
        Decimal("-50.00"),
        Kind.TRANSFER,
        categories.WITHDRAWALS,
    )
    assert _row(result, "7") == (
        date(2026, 9, 12),
        Decimal("-100.00"),
        Kind.FX,
        categories.buy("USD"),
    )
    assert _row(result, "7:fee") == (
        date(2026, 9, 12),
        Decimal("-0.45"),
        Kind.COMMISSION,
        categories.FEES,
    )
    assert _row(result, "3") == (
        date(2026, 9, 20),
        Decimal("1.85"),
        Kind.INTEREST,
        categories.INTEREST,
    )
    assert _row(result, "2") == (
        date(2026, 9, 22),
        Decimal("0.95"),
        Kind.INCOME,
        categories.CASHBACK,
    )


def test_card_transfers_and_refunds_are_left_for_rules(result: Extraction) -> None:
    assert _row(result, "10")[2:] == (Kind.EXPENSE, "")
    assert _row(result, "6")[2:] == (Kind.INCOME, "")
    assert _row(result, "5")[2:] == (Kind.EXPENSE, "")
    assert _row(result, "5:fee")[1:] == (Decimal("-0.50"), Kind.COMMISSION, categories.FEES)
    assert _row(result, "4")[2:] == (Kind.INCOME, "")


def test_cross_currency_card_purchase_stays_an_expense_and_splits_fee() -> None:
    row = (
        'CARD-20001,10-09-2026,"10-09-2026 12:00:00.000",-50.30,EUR,'
        '"Card transaction of 55.00 USD issued by Bookshop NYC",,449.70,EUR,USD,1.1000,,,,'
        '"Bookshop NYC",4321,"Lukas Meier",,,0.30,55.00,DEBIT,CARD'
    )
    extracted = wise.extract(f"{HEADER}\n{row}\n", source_file="eur.csv")
    check_balances(extracted)
    assert extracted.balances == (
        CashBalance("Wise EUR", "EUR", Decimal("500.00"), Decimal("449.70")),
    )
    assert [(t.amount, t.kind, t.category, t.counterparty) for t in extracted.transactions] == [
        (Decimal("-50.00"), Kind.EXPENSE, "", "Bookshop NYC"),
        (Decimal("-0.30"), Kind.COMMISSION, categories.FEES, "Bookshop NYC"),
    ]


def test_standalone_fee_and_fee_details_type() -> None:
    rows = (
        'FEE-2,12-09-2026,"12-09-2026 09:00:00.000",-3.50,EUR,'
        '"Card order fee",,95.00,,,,,,,,,,,,3.50,,DEBIT,CARD_ORDER_CHECKOUT\n'
        'FEE-1,10-09-2026,"10-09-2026 09:00:00.000",-1.50,EUR,'
        '"Monthly balance fee",,98.50,,,,,,,,,,,,0.00,,DEBIT,ACCRUAL_CHARGE'
    )
    extracted = wise.extract(f"{HEADER}\n{rows}\n", source_file="eur.csv")
    check_balances(extracted)
    got = [
        (t.source_ref, t.amount, t.kind, t.category, t.description) for t in extracted.transactions
    ]
    assert got == [
        ("2", Decimal("-1.50"), Kind.COMMISSION, categories.FEES, "Monthly balance fee"),
        ("1:fee", Decimal("-3.50"), Kind.COMMISSION, categories.FEES, "Card order fee"),
    ]


def test_conversion_to_chf_and_other_currencies() -> None:
    rows = (
        'CONVERSION-2,12-09-2026,"12-09-2026 10:00:00.000",-20.00,EUR,'
        '"Converted to GBP",,80.00,EUR,GBP,0.85,,,,,,,,,0.00,17.00,DEBIT,CONVERSION\n'
        'CONVERSION-1,11-09-2026,"11-09-2026 10:00:00.000",-50.00,EUR,'
        '"Converted to CHF",,100.00,EUR,CHF,0.95,,,,,,,,,0.00,47.50,DEBIT,CONVERSION'
    )
    extracted = wise.extract(f"{HEADER}\n{rows}\n", source_file="eur.csv")
    check_balances(extracted)
    assert [(t.kind, t.category) for t in extracted.transactions] == [
        (Kind.FX, categories.OWN_TRANSFER),
        (Kind.FX, ""),
    ]


def test_legacy_nineteen_column_export_without_details_type() -> None:
    rows = (
        'FEE-1,15-09-2026,-2.00,EUR,"Account fee",,528.00,,,,,,,,,,,,0.00\n'
        'BALANCE-2,14-09-2026,-50.00,EUR,"Converted to EUR",,530.00,CHF,EUR,1.06,,,,,,,,,,0.00\n'
        'CARD-2,13-09-2026,-40.00,EUR,"Cash withdrawal at Kiosk",,580.00,,,,,,,'
        '"Kiosk",4321,"Lukas Meier",,,0.00\n'
        'CARD-1,12-09-2026,-10.00,EUR,"Card payment",,620.00,,,,,,,'
        '"Bakery",4321,"Lukas Meier",,,\n'
        'TRANSFER-1,11-09-2026,130.00,EUR,"","Invoice 7",630.00,,,,"Acme AG",,,,,,,,0.00'
    )
    extracted = wise.extract(f"\ufeff{LEGACY_HEADER}\n{rows}\n", source_file="legacy.csv")
    check_balances(extracted)
    got = [(t.kind, t.category, t.description, t.counterparty) for t in extracted.transactions]
    assert got == [
        (Kind.INCOME, "", "Invoice 7", "Acme AG"),
        (Kind.EXPENSE, "", "Card payment", "Bakery"),
        (Kind.TRANSFER, categories.WITHDRAWALS, "Cash withdrawal at Kiosk", "Kiosk"),
        (Kind.FX, categories.buy("EUR"), "Converted to EUR", "Converted to EUR"),
        (Kind.COMMISSION, categories.FEES, "Account fee", "Account fee"),
    ]


def test_empty_description_falls_back_to_counterparty() -> None:
    row = (
        'TRANSFER-1,11-09-2026,"11-09-2026 09:00:00.000",-25.00,EUR,"",,75.00,,,,,'
        '"Landlord AG",,,,,,,0.00,,DEBIT,TRANSFER'
    )
    extracted = wise.extract(f"{HEADER}\n{row}\n", source_file="eur.csv")
    assert [(t.description, t.counterparty) for t in extracted.transactions] == [
        ("Landlord AG", "Landlord AG")
    ]


def test_atm_details_type_is_withdrawal() -> None:
    row = (
        'CARD-9,11-09-2026,"11-09-2026 09:00:00.000",-40.00,EUR,"ATM withdrawal",,60.00,,,,,,,'
        '"Bank ATM",4321,"Lukas Meier",,,0.00,,DEBIT,ATM_WITHDRAWAL'
    )
    extracted = wise.extract(f"{HEADER}\n{row}\n", source_file="eur.csv")
    assert [(t.kind, t.category) for t in extracted.transactions] == [
        (Kind.TRANSFER, categories.WITHDRAWALS)
    ]


@pytest.mark.parametrize(
    ("content", "error", "message"),
    [
        (f"{HEADER}\n", ExtractionError, "has no rows"),
        (CSV.replace("650.00", "650.01"), ExtractionError, "does not follow"),
        (CSV.replace('"Running Balance"', '"Saldo"'), ExtractionError, "missing column"),
        (CSV.replace("25-09-2026", "2026-09-25", 1), ExtractionError, "cannot read date"),
        (CSV.replace("25-09-2026", "31-02-2026", 1), ExtractionError, "cannot read date"),
        (CSV.replace(",EUR,", ",EURO,", 1), ExtractionError, "invalid currency"),
        (CSV.replace(",0.50,,DEBIT", ",-0.50,,DEBIT"), ExtractionError, "negative fee"),
        (CSV.replace(",DEBIT,CARD", ",CREDIT,CARD", 1), ExtractionError, "disagrees with amount"),
        (CSV.replace(",DEBIT,CARD", ",PENDING,CARD", 1), UnsupportedStatementError, "PENDING"),
        (
            CSV.replace(",BALANCE_CASHBACK", ",INVESTMENT_TRADE_ORDER"),
            UnsupportedStatementError,
            "INVESTMENT_TRADE_ORDER",
        ),
        (
            f"{LEGACY_HEADER}\nMYSTERY-1,11-09-2026,-5.00,EUR,Other,,95.00,,,,,,,,,,,,0.00\n",
            UnsupportedStatementError,
            "MYSTERY-1",
        ),
    ],
)
def test_malformed_and_unsupported_statements_raise(
    content: str, error: type[Exception], message: str
) -> None:
    assert content != CSV
    with pytest.raises(error, match=message):
        wise.extract(content, source_file="eur.csv")
