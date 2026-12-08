"""Tastytrade Transactions CSV -> normalized transactions (D1).

One row per fill or cash movement, newest first, all in USD. The export prints no balances, so
the control total is the sum of the `Total` column. `Value` is rounded independently of `Total`
on share trades (off by a cent), so the trade amount is `Total` minus commissions and fees.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from scrooge.categories import DIVIDENDS, FEES, INTEREST, INVESTMENTS, TRADING
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors.common import (
    day_span,
    month_start,
    parse_decimal,
    parse_iso_date,
    parse_us_date,
    read_table,
)
from scrooge.extractors.source import Source, starts_with
from scrooge.models import (
    ControlTotal,
    Extraction,
    Kind,
    OptionContract,
    SecurityTrade,
    Transaction,
)

ACCOUNT = "Tastytrade"
CURRENCY = "USD"

_COLUMNS = (
    "Date",
    "Type",
    "Sub Type",
    "Action",
    "Symbol",
    "Instrument Type",
    "Description",
    "Value",
    "Quantity",
    "Average Price",
    "Commissions",
    "Fees",
    "Multiplier",
    "Underlying Symbol",
    "Expiration Date",
    "Strike Price",
    "Call or Put",
    "Total",
    "Currency",
)
_ROUNDING = Decimal("0.01")
# Shares, ETFs, T-bills, and options are investments (D11), not trading P/L.
_T_BILL = "Fixed Income Security"
_OPTION_TYPES = frozenset({"Equity Option", "Future Option"})
_OPTION_CLOSE_SUBTYPES = frozenset({"Expiration", "Assignment", "Exercise"})
_SECURITIES = frozenset({"Equity", _T_BILL, *_OPTION_TYPES})
_MONEY_MOVEMENTS = {
    "Mark to Market": (Kind.TRADING, TRADING),
    "Credit Interest": (Kind.INTEREST, INTEREST),
    "Debit Interest": (Kind.INTEREST, INTEREST),
    "Dividend": (Kind.DIVIDEND, DIVIDENDS),
    "Balance Adjustment": (Kind.COMMISSION, FEES),  # regulatory fee adjustments
    "Deposit": (Kind.TRANSFER, ""),  # wires in: the category is left for review
    "Withdrawal": (Kind.TRANSFER, ""),
}
# A fill is described as "Bought ..." or "Sold ...", whether it opens or closes a position:
# the action says which, in the words the export itself uses for a future ("Buy to Open 1 ...").
_FILLS = {
    "BUY_TO_OPEN": ("Bought ", "Buy to Open "),
    "BUY_TO_CLOSE": ("Bought ", "Buy to Close "),
    "SELL_TO_OPEN": ("Sold ", "Sell to Open "),
    "SELL_TO_CLOSE": ("Sold ", "Sell to Close "),
}


def extract(content: str, source_file: str) -> Extraction:
    """Parse the text of a Tastytrade Transactions CSV, whatever period it covers."""
    rows = read_table(content, ",", _COLUMNS, "Tastytrade")
    transactions: list[Transaction] = []
    total = Decimal(0)
    for n, row in enumerate(rows, start=1):
        if row["Currency"] != CURRENCY:
            msg = f"Tastytrade row {n}: unsupported currency {row['Currency']!r}"
            raise UnsupportedStatementError(msg)
        cash = _amount(row["Total"], "Total")
        charges = _amount(row["Commissions"], "Commissions") + _amount(row["Fees"], "Fees")
        gross = cash - charges
        if abs(gross - _amount(row["Value"], "Value")) > _ROUNDING:
            msg = f"Tastytrade row {n}: Value + Commissions + Fees does not match Total {cash}"
            raise ExtractionError(msg)
        total += cash
        kind, category = _classify(row, n)
        option_close = (
            row["Instrument Type"] in _OPTION_TYPES and row["Sub Type"] in _OPTION_CLOSE_SUBTYPES
        )
        if kind is Kind.SECURITY_TRADE and gross == 0 and not option_close:
            _refuse_in_kind_move(row, n)
        day = parse_iso_date(row["Date"], "Tastytrade Date")
        for ref, amount, leg_kind, leg_category in (
            (str(n), gross, kind, category),
            (f"{n}:fees", charges, Kind.COMMISSION, FEES),
        ):
            emit_zero_option = leg_kind is Kind.SECURITY_TRADE and option_close
            if amount != 0 or emit_zero_option:  # futures opens move no cash
                txn = Transaction(
                    date=day,
                    account=ACCOUNT,
                    amount=amount,
                    currency=CURRENCY,
                    description=_description(row),
                    kind=leg_kind,
                    source_file=source_file,
                    source_ref=ref,
                    counterparty=row["Underlying Symbol"] or row["Symbol"],
                    category=leg_category,
                )
                # A maturity is income, not a trade for the asset tabs, but it does end the
                # holding: it carries the bill and the quantity like a sale.
                is_trade = leg_kind is Kind.SECURITY_TRADE or (
                    leg_kind is Kind.INCOME and _is_maturity(row)
                )
                transactions.append(_security_trade(txn, row, n) if is_trade else txn)
    first, last = day_span(
        (parse_iso_date(row["Date"], "Tastytrade Date") for row in rows), "Tastytrade export"
    )
    return Extraction(
        month=month_start(first),
        start=first,
        transactions=tuple(transactions),
        controls=(ControlTotal(ACCOUNT, CURRENCY, total),),
        end=last,
    )


def _description(row: dict[str, str]) -> str:
    """The export's description, a fill's naming what it does to the position."""
    printed, named = _FILLS.get(row["Action"], ("", ""))
    text = row["Description"]
    if printed and text.startswith(printed):
        return named + text.removeprefix(printed)
    return text


def _amount(text: str, what: str) -> Decimal:
    return Decimal(0) if text == "--" else parse_decimal(text, f"Tastytrade {what}")


def _option_contract(row: dict[str, str], n: int) -> OptionContract:
    underlying = row["Underlying Symbol"].strip() or row.get("Root Symbol", "").strip()
    if not underlying:
        msg = f"Tastytrade row {n}: option has no underlying symbol"
        raise ExtractionError(msg)
    expiry = parse_us_date(row["Expiration Date"], "Tastytrade Expiration Date")
    strike = parse_decimal(row["Strike Price"], "Tastytrade Strike Price")
    side = row["Call or Put"].strip().lower()
    if side not in {"call", "put"}:
        msg = f"Tastytrade row {n}: invalid option type {row['Call or Put']!r}"
        raise ExtractionError(msg)
    multiplier = parse_decimal(row["Multiplier"], "Tastytrade Multiplier")
    if multiplier <= 0:
        msg = f"Tastytrade row {n}: invalid option multiplier {row['Multiplier']!r}"
        raise ExtractionError(msg)
    put_call: Literal["call", "put"] = "call" if side == "call" else "put"
    return OptionContract(underlying, expiry, strike, put_call, multiplier)


def _position_effect(action: str) -> Literal["", "open", "close"]:
    if action.endswith("_TO_OPEN"):
        return "open"
    if action.endswith("_TO_CLOSE"):
        return "close"
    return ""


def _security_trade(txn: Transaction, row: dict[str, str], n: int) -> SecurityTrade:
    """A share, ETF, T-bill, or option trade, in the asset tabs' terms (D11).

    T-bills are quoted per 1000 of face value ("Bought 10 ... @ 985.10"): quantity becomes the
    face value and price the % of face, as on IBKR. Options quote `Average Price` per contract
    (already scaled by `Multiplier` for equity options), so `price` is divided by `multiplier`
    to satisfy `quantity * multiplier * price == abs(cost)` uniformly.
    """
    action = row["Action"]
    if not action.startswith(("BUY", "SELL")):
        msg = f"Tastytrade row {n}: cannot tell buy from sell in action {action!r}"
        raise ExtractionError(msg)
    quantity = parse_decimal(row["Quantity"], "Tastytrade Quantity")
    price = abs(parse_decimal(row["Average Price"], "Tastytrade Average Price"))
    bill = row["Instrument Type"] == _T_BILL
    option = _option_contract(row, n) if row["Instrument Type"] in _OPTION_TYPES else None
    if bill:
        quantity, price = quantity * 1000, price / 10
        asset_tab = "Bonds"
    elif option is not None:
        price = (price / option.multiplier).normalize() + Decimal(0) if price != 0 else Decimal(0)
        asset_tab = "Options"
    else:
        asset_tab = ""
    return SecurityTrade.from_transaction(
        txn,
        ticker=row["Symbol"],
        quantity=quantity if action.startswith("BUY") else -quantity,
        price=price,
        cost=-txn.amount,
        asset_tab=asset_tab,
        maturity=txn.date if _is_maturity(row) else None,
        option=option,
        position_effect=_position_effect(action),
    )


def _refuse_in_kind_move(row: dict[str, str], n: int) -> None:
    """Refuse shares or bills that move without cash, so that no holding is lost in silence.

    A split changes the quantity held but moves nothing from or to the account, and is left
    out like the other rows without cash. Any other row of a share or bill with no value (an
    ACAT transfer in or out, a symbol change) changes what the account holds, which this
    export gives no price or cost for: it is refused, never dropped.
    """
    if "split" in row["Sub Type"].lower():
        return
    msg = (
        f"Tastytrade row {n}: {row['Symbol']} moved without cash "
        f"({row['Type']!r} / {row['Sub Type']!r}, quantity {row['Quantity']}): "
        "shares moved in kind are not supported"
    )
    raise UnsupportedStatementError(msg)


def _is_maturity(row: dict[str, str]) -> bool:
    return row["Instrument Type"] == _T_BILL and row["Sub Type"] == "Maturity"


def _classify(row: dict[str, str], n: int) -> tuple[Kind, str]:
    if row["Type"] in {"Trade", "Receive Deliver"}:
        if row["Instrument Type"] in _SECURITIES:
            # Principal back. The export has no cost to split the interest out (D13): the
            # database does it from the stored purchases.
            if row["Sub Type"] == "Maturity":
                return Kind.INCOME, INVESTMENTS
            return Kind.SECURITY_TRADE, INVESTMENTS
        return Kind.TRADING, TRADING
    if row["Type"] == "Money Movement" and row["Sub Type"] in _MONEY_MOVEMENTS:
        if row["Sub Type"] == "Deposit" and row["Instrument Type"] == "Equity":
            return Kind.DIVIDEND, DIVIDENDS  # small fund distributions arrive as "Deposit"
        return _MONEY_MOVEMENTS[row["Sub Type"]]
    msg = f"Tastytrade row {n}: unsupported row type {row['Type']!r} / {row['Sub Type']!r}"
    raise UnsupportedStatementError(msg)


SOURCE = Source(
    name="tastytrade",
    label="Tastytrade transactions",
    reads="text",
    group="broker",
    formats=("CSV",),
    recognises=starts_with("Date,Type,Sub Type,"),
    extract=extract,
    note_key="tastytrade",
)
