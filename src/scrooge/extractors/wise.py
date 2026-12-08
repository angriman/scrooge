"""Wise (TransferWise) account statement CSV -> normalized transactions.

Wise exports one CSV per currency balance, with rows ordered newest first and `Running Balance`
holding the balance after each row. Unlike Revolut, `Amount` is already the net cash change
(`before + Amount == Running Balance`) and `Total fees` is the fee already included in it. When
`Total fees` is positive, the row is split into principal (`Amount + Total fees`) and a separate
commission row (`-Total fees`) so their sum stays exact and fees surface under Banking -> Fees.

Header-only exports (a currency balance with no activity in the period) carry no currency, dates
or balance in their content and are refused without blocking sibling currency files in the same
import.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from scrooge.categories import CASHBACK, FEES, INTEREST, OWN_TRANSFER, WITHDRAWALS
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors.common import day_span, fx_category, month_start, parse_decimal, read_table
from scrooge.extractors.source import Source, starts_with
from scrooge.models import CashBalance, Extraction, Kind, Transaction

_COLUMNS = (
    "TransferWise ID",
    "Date",
    "Amount",
    "Currency",
    "Description",
    "Running Balance",
    "Exchange From",
    "Exchange To",
    "Payer Name",
    "Payee Name",
    "Merchant",
    "Total fees",
)
_DATE = re.compile(r"(\d{2})-(\d{2})-(\d{4})")
_CURRENCY = re.compile(r"[A-Z]{3}")
_ATM = re.compile(r"(?:ATM )?Cash withdrawal\b", re.IGNORECASE)
_TXN_TYPES = frozenset({"DEBIT", "CREDIT"})
_CONVERSION_TYPES = frozenset({"CONVERSION", "INCOMING_CROSS_BALANCE", "OUTGOING_CROSS_BALANCE"})
_FIXED_DETAILS: dict[str, tuple[Kind, str]] = {
    "ATM_WITHDRAWAL": (Kind.TRANSFER, WITHDRAWALS),
    "CASH_WITHDRAWAL": (Kind.TRANSFER, WITHDRAWALS),
    "MONEY_ADDED": (Kind.TRANSFER, OWN_TRANSFER),
    "INTEREST": (Kind.INTEREST, INTEREST),
    "BALANCE_INTEREST": (Kind.INTEREST, INTEREST),
    "CASHBACK": (Kind.INCOME, CASHBACK),
    "BALANCE_CASHBACK": (Kind.INCOME, CASHBACK),
    "CARD_CASHBACK": (Kind.INCOME, CASHBACK),
    "FEE": (Kind.COMMISSION, FEES),
    "ACCRUAL_CHARGE": (Kind.COMMISSION, FEES),
}
_FLOW_TYPES = frozenset(
    {
        "CARD",
        "CARD_REFUND",
        "CARD_ORDER_CHECKOUT",
        "TRANSFER",
        "DIRECT_DEBIT",
        "DEPOSIT",
        "DEPOSIT_RETURN",
        "BALANCE_ADJUSTMENT",
        "ACQUIRING_PAYMENT",
    }
)
_LEGACY_FLOW_PREFIXES = frozenset({"TRANSFER", "DEPOSIT", "DIRECT_DEBIT", "BALANCE"})


def extract(content: str, source_file: str) -> Extraction:
    """Parse the text of one Wise balance statement CSV, whatever period it covers."""
    rows = read_table(content, ",", _COLUMNS, "Wise")
    if not rows:
        msg = "Wise statement has no rows"
        raise ExtractionError(msg)

    # Wise exports rows newest first; walk oldest first so every running balance chains forward.
    numbered = list(reversed(list(enumerate(rows, start=1))))
    days = [_parse_date(row["Date"], n) for n, row in numbered]
    first, last = day_span(days, "Wise statement")

    transactions: list[Transaction] = []
    opening: dict[str, Decimal] = {}
    balance: dict[str, Decimal] = {}
    for (n, row), day in zip(numbered, days, strict=True):
        currency = _currency(row["Currency"], n)
        account = f"Wise {currency}"
        amount = parse_decimal(row["Amount"], "Wise Amount")
        _check_txn_type(row, amount, n)
        after = parse_decimal(row["Running Balance"], "Wise Running Balance")
        fee = _parse_fee(row["Total fees"], n)
        before = balance.get(currency, opening.setdefault(currency, after - amount))
        if before + amount != after:
            msg = f"Wise row {n}: balance {after} does not follow {before} {amount:+}"
            raise ExtractionError(msg)
        balance[currency] = after

        description = _description(row, amount)
        counterparty = _counterparty(row, amount)
        principal = amount + fee
        classified = _classify(row, principal or amount, description, n)
        fee_desc = description if principal == 0 else f"Fee: {description}"
        for ref, value, (kind, category), text in (
            (str(n), principal, classified, description),
            (f"{n}:fee", -fee, (Kind.COMMISSION, FEES), fee_desc),
        ):
            if value != 0:
                transactions.append(
                    Transaction(
                        date=day,
                        account=account,
                        amount=value,
                        currency=currency,
                        description=text,
                        kind=kind,
                        source_file=source_file,
                        source_ref=ref,
                        counterparty=counterparty,
                        category=category,
                    )
                )

    return Extraction(
        month=month_start(first),
        start=first,
        transactions=tuple(transactions),
        balances=tuple(
            CashBalance(f"Wise {currency}", currency, opened, balance[currency])
            for currency, opened in opening.items()
        ),
        end=last,
    )


def _parse_date(text: str, n: int) -> date:
    """Read `DD-MM-YYYY`."""
    match = _DATE.fullmatch(text.strip())
    if match is not None:
        try:
            return date(int(match[3]), int(match[2]), int(match[1]))
        except ValueError:
            pass
    msg = f"Wise row {n}: cannot read date {text!r}"
    raise ExtractionError(msg)


def _currency(text: str, n: int) -> str:
    code = text.strip()
    if not _CURRENCY.fullmatch(code):
        msg = f"Wise row {n}: invalid currency {text!r}"
        raise ExtractionError(msg)
    return code


def _parse_fee(text: str, n: int) -> Decimal:
    if not text.strip():
        return Decimal(0)
    fee = parse_decimal(text, "Wise Total fees")
    if fee < 0:
        msg = f"Wise row {n}: negative fee {fee}"
        raise ExtractionError(msg)
    return fee


def _check_txn_type(row: dict[str, str], amount: Decimal, n: int) -> None:
    txn_type = row.get("Transaction Type", "").strip().upper()
    if not txn_type:
        return
    if txn_type not in _TXN_TYPES:
        msg = f"Wise row {n}: unsupported transaction type {row['Transaction Type']!r}"
        raise UnsupportedStatementError(msg)
    if (txn_type == "DEBIT" and amount > 0) or (txn_type == "CREDIT" and amount < 0):
        msg = f"Wise row {n}: {txn_type} disagrees with amount {amount}"
        raise ExtractionError(msg)


def _counterparty(row: dict[str, str], amount: Decimal) -> str:
    merchant = row["Merchant"].strip()
    if merchant:
        return merchant
    primary, secondary = (
        ("Payee Name", "Payer Name") if amount < 0 else ("Payer Name", "Payee Name")
    )
    return row[primary].strip() or row[secondary].strip() or row["Description"].strip()


def _description(row: dict[str, str], amount: Decimal) -> str:
    text = row["Description"].strip()
    ref = row.get("Payment Reference", "").strip()
    if ref and ref not in text:
        return f"{text} | {ref}" if text else ref
    return text or _counterparty(row, amount)


def _classify(row: dict[str, str], amount: Decimal, description: str, n: int) -> tuple[Kind, str]:
    by_sign = (Kind.EXPENSE if amount < 0 else Kind.INCOME, "")
    details = row.get("Transaction Details Type", "").strip().upper()
    if details:
        return _classify_details(details, row, description, by_sign, n)
    return _classify_legacy(row, description, by_sign, n)


def _classify_details(
    details: str,
    row: dict[str, str],
    description: str,
    by_sign: tuple[Kind, str],
    n: int,
) -> tuple[Kind, str]:
    if details in _CONVERSION_TYPES:
        return Kind.FX, fx_category(row["Exchange To"].strip())
    if details == "CARD" and _ATM.match(description):
        return Kind.TRANSFER, WITHDRAWALS
    if details in _FIXED_DETAILS:
        return _FIXED_DETAILS[details]
    if details in _FLOW_TYPES:
        return by_sign
    msg = f"Wise row {n}: unsupported transaction details type {row['Transaction Details Type']!r}"
    raise UnsupportedStatementError(msg)


def _classify_legacy(
    row: dict[str, str],
    description: str,
    by_sign: tuple[Kind, str],
    n: int,
) -> tuple[Kind, str]:
    prefix = row["TransferWise ID"].strip().partition("-")[0].upper()
    if prefix == "CONVERSION" or (
        prefix == "BALANCE" and row["Exchange From"].strip() and row["Exchange To"].strip()
    ):
        return Kind.FX, fx_category(row["Exchange To"].strip())
    if prefix == "CARD":
        return (Kind.TRANSFER, WITHDRAWALS) if _ATM.match(description) else by_sign
    if prefix == "FEE":
        return Kind.COMMISSION, FEES
    if prefix in _LEGACY_FLOW_PREFIXES:
        return by_sign
    msg = f"Wise row {n}: unsupported transaction {row['TransferWise ID']!r}"
    raise UnsupportedStatementError(msg)


SOURCE = Source(
    name="wise",
    label="Wise account statement",
    reads="text",
    group="bank",
    formats=("CSV",),
    recognises=starts_with('"TransferWise ID",', "TransferWise ID,"),
    extract=extract,
)
