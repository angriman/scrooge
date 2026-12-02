"""IBKR Activity Statement (CSV) -> normalized transactions.

The CSV is a stack of sections, each `<Section>,<Header|Data|SubTotal|Total|Notes>,...`, and a
section may repeat its header with different columns (Trades does, once per asset class).
Reconciliation targets come from the Cash Report (trade-date basis, `Total` column).
Older statements suffix asset categories with " - Held with ... carried by ...".
"""

from __future__ import annotations

import calendar
import csv
import io
import re
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Literal

from scrooge.categories import (
    DIVIDENDS,
    FEES,
    IBKR_TOP_UP,
    INTEREST,
    INVESTMENTS,
    OWN_TRANSFER,
    TRADING,
    WITHDRAWALS,
    WITHHOLDING_TAX,
)
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors.common import fx_category, month_start, parse_decimal, parse_iso_date
from scrooge.extractors.source import Source, starts_with
from scrooge.models import (
    CashBalance,
    Extraction,
    Holding,
    Kind,
    OptionContract,
    PrintedValue,
    Rate,
    SecurityTrade,
    Transaction,
)


class _Row(dict[str, str]):
    """One data row keyed by its section's header. A missing column is a format error."""

    def __init__(self, section: str, header: list[str], cells: list[str]) -> None:
        super().__init__(zip(header, cells, strict=False))
        self.section = section

    def __missing__(self, column: str) -> str:
        msg = f"{self.section}: no column {column!r}"
        raise ExtractionError(msg)

    def is_total(self) -> bool:
        # Total rows put "Total..." in the first column (Currency, or Subtitle for Fees).
        return next(iter(self.values()), "").startswith("Total")


_Sections = dict[str, list[_Row]]

_PERIOD = re.compile(r"(\w+) (\d{1,2}), (\d{4}) - (\w+) (\d{1,2}), (\d{4})")
_MONTHS = {name: number for number, name in enumerate(calendar.month_name) if name}
_MONTH_ABBR = {name.upper(): number for number, name in enumerate(calendar.month_abbr) if name}
_OPTION_CATEGORIES = {"Options On Futures", "Equity and Index Options"}
_IBKR_OPTION = re.compile(r"^(.+?)\s+(?:(\d{1,2}))?([A-Z]{3})(\d{2})\s+(\d+(?:\.\d+)?)\s+([CP])$")
_OCC_OPTION = re.compile(r"^([A-Z0-9./]+?)\s*(\d{2})(\d{2})(\d{2})([CP])(\d{8})$")
_OPTION_SPLIT = re.compile(
    r"Split\s+(\d+(?:\.\d+)?)\s+for\s+(\d+(?:\.\d+)?)\s+\([^,]+,\s*([^,]+?),"
)
_CASH_SETTLE_SYMBOL = re.compile(r"\(\s*(.+?)\s*\)")
# Shares promised and taken back before they vest never were in the account.
_UNVESTED_GRANTS = ("Stock Award Grant", "Stock Award Return")
_STOCK_TABS = {
    "ETF": "ETFs",
    "COMMON": "Stocks",
    "ADR": "Stocks",
    "REIT": "Stocks",
    "RIGHT": "Stocks",
}
_HELD_CATEGORIES = {"Stocks", "Treasury Bills", *_OPTION_CATEGORIES}  # what counts as an asset
_PRICE_STEP = Decimal("0.000001")  # a transfer prints its value, not its price
_T_BILL_MATURITY = re.compile(r"Treasury Bill Maturity \((\w+), B (\d\d)/(\d\d)/(\d\d),")
_STOCK_CORP_ACTION = re.compile(r"(Subscribable Rights Issue|Delisted)\b.*\(([^,()]+),[^()]*\)\s*$")


def extract(content: str, source_file: str) -> Extraction:
    """Parse the text of an IBKR Activity Statement CSV."""
    sections = _read_sections(content.removeprefix("\ufeff"))
    start, end = _period(_fields(sections, "Statement"))
    info_rows = sections.get("Financial Instrument Information", [])
    pos_rows = sections.get("Open Positions", [])
    trade_rows = sections.get("Trades", [])
    opt_by_symbol, opt_by_underlying = _option_multipliers(info_rows, pos_rows, trade_rows)
    opt_expiries = _option_expiries(info_rows)
    instruments = _Instruments(
        maturities=_maturities(info_rows),
        asset_tabs=_asset_tabs(info_rows),
        futures=_futures_positions(sections.get("Mark-to-Market Performance Summary", [])),
        opt_by_symbol=opt_by_symbol,
        opt_by_underlying=opt_by_underlying,
        opt_expiries=opt_expiries,
    )
    parser = _Parser(source_file, start, end, instruments)

    transactions: list[Transaction] = []
    transactions += parser.deposits_withdrawals(sections.get("Deposits & Withdrawals", []))
    transactions += parser.trades(trade_rows)
    transactions += parser.corporate_actions(sections.get("Corporate Actions", []))
    transactions += parser.grants(sections.get("Grant Activity", []))
    transactions += parser.transfers(sections.get("Transfers", []))
    transactions += parser.dividends(sections.get("Dividends", []))
    transactions += parser.cash_items(
        "Withholding Tax",
        sections.get("Withholding Tax", []),
        Kind.TAX,
        WITHHOLDING_TAX,
        backdated=True,  # corrections keep the original payment date
    )
    transactions += parser.cash_items(
        "Interest", sections.get("Interest", []), Kind.INTEREST, INTEREST
    )
    transactions += parser.fees(sections.get("Fees", []))
    # Commissions charged after the trade was reported (refunds come under Deposits instead).
    transactions += parser.cash_items(
        "Commission Adjustments",
        sections.get("Commission Adjustments", []),
        Kind.COMMISSION,
        FEES,
        backdated=True,  # a trade of the last day of the previous period keeps its date
    )
    # Cash-settled index options (SPX) exercised or assigned: fold into matching 0-proceeds
    # Trades closeouts when present, otherwise book as standalone Trading cash items.
    transactions += parser.option_cash_settlements(
        sections.get("Option Cash Settlements", []), transactions
    )
    if "GST/VAT Details" in sections:
        transactions += parser.vat(sections["GST/VAT Details"])
    else:  # yearly exports itemise no VAT, only the Cash Report total
        transactions += parser.sales_tax(sections.get("Cash Report", []))
    balances = _balances(sections.get("Cash Report", []))
    balances += _without_cash(transactions, balances)
    account = _fields(sections, "Account Information")
    base = account.get("Base Currency", "")
    return Extraction(
        month=month_start(start),
        start=start,
        transactions=tuple(transactions),
        balances=balances,
        end=end,
        account_id=account.get("Account", ""),
        holdings=_holdings(pos_rows, instruments),
        values=_values(sections.get("Net Asset Value", []), base),
        rates=_rates(sections.get("Forex Balances", []), base),
    )


# ------------------------------------------------------------------ CSV plumbing


def _read_sections(content: str) -> _Sections:
    sections: _Sections = {}
    headers: dict[str, list[str]] = {}
    for row in csv.reader(io.StringIO(content)):
        if len(row) < 2:
            continue
        name, row_type, cells = row[0], row[1], row[2:]
        if row_type == "Header":
            headers[name] = cells
        elif row_type == "Data":
            if name not in headers:
                msg = f"{name}: data row before any header row"
                raise ExtractionError(msg)
            sections.setdefault(name, []).append(_Row(name, headers[name], cells))
    return sections


def _fields(sections: _Sections, name: str) -> dict[str, str]:
    return {row["Field Name"]: row["Field Value"] for row in sections.get(name, [])}


def _period(statement: dict[str, str]) -> tuple[date, date]:
    text = statement.get("Period", "")
    match = _PERIOD.fullmatch(text)
    if not match or match[1] not in _MONTHS or match[4] not in _MONTHS:
        msg = f"cannot read statement period {text!r}"
        raise ExtractionError(msg)
    start = date(int(match[3]), _MONTHS[match[1]], int(match[2]))
    end = date(int(match[6]), _MONTHS[match[4]], int(match[5]))
    if end < start:
        msg = f"statement period ends before it starts: {text!r}"
        raise ExtractionError(msg)
    return start, end


def _balances(rows: list[_Row]) -> tuple[CashBalance, ...]:
    if not rows:
        msg = "statement has no Cash Report section"
        raise ExtractionError(msg)
    opening: dict[str, Decimal] = {}
    closing: dict[str, Decimal] = {}
    for row in rows:
        currency = row["Currency"]
        if currency == "Base Currency Summary":
            continue
        target = {"Starting Cash": opening, "Ending Cash": closing}.get(row["Currency Summary"])
        if target is not None:
            target[currency] = parse_decimal(row["Total"], f"Cash Report {row['Currency Summary']}")
    for label, found in (("Starting Cash", opening), ("Ending Cash", closing)):
        missing = (opening.keys() | closing.keys()) - found.keys()
        if missing:
            msg = f"Cash Report has no {label} for {sorted(missing)}"
            raise ExtractionError(msg)
    return tuple(
        CashBalance(_account(ccy), ccy, opening[ccy], closing[ccy]) for ccy in sorted(opening)
    )


def _without_cash(
    transactions: list[Transaction], balances: tuple[CashBalance, ...]
) -> tuple[CashBalance, ...]:
    """The currencies the Cash Report leaves out, held at 0 when nothing in them moves cash.

    IBKR lists every currency that has cash, so one only shares were moved in (or out) of
    had none on either day. Any cash booked in a currency left out stays without a balance,
    for reconciliation to refuse.
    """
    listed = {balance.currency for balance in balances}
    left_out = {txn.currency for txn in transactions} - listed
    cashless = sorted(
        currency
        for currency in left_out
        if all(txn.amount == 0 for txn in transactions if txn.currency == currency)
    )
    return tuple(CashBalance(_account(ccy), ccy, Decimal(0), Decimal(0)) for ccy in cashless)


def _account(currency: str) -> str:
    return f"IBKR {currency}"


def _asset_category(row: _Row) -> str:
    return row["Asset Category"].partition(" - Held with ")[0]


def _maturities(rows: list[_Row]) -> dict[str, date]:
    return {
        row["Symbol"]: parse_iso_date(row["Maturity"], "Financial Instrument Information")
        for row in rows
        if _asset_category(row) == "Treasury Bills"
    }


def _asset_tabs(rows: list[_Row]) -> dict[str, str]:
    """Stock symbol -> asset tab. IBKR files ETFs under "Stocks" but gives the type here (D12).

    A symbol with aliases is listed as "B26A, CEBE". Types other than ETF and COMMON are left
    out: such trades need an `instruments.yaml` entry.
    """
    tabs: dict[str, str] = {}
    for row in rows:
        tab = _STOCK_TABS.get(row["Type"]) if _asset_category(row) == "Stocks" else None
        if tab:
            tabs.update(dict.fromkeys(row["Symbol"].split(", "), tab))
    return tabs


def _parse_option_symbol(
    symbol: str, expiry_override: date | None = None
) -> tuple[str, date, Decimal, Literal["call", "put"]]:
    """Parse IBKR option symbol (`NQ 16OCT26 21500 P`, `ZB DEC26 104 P`, or OCC)."""
    text = symbol.strip()
    found = _IBKR_OPTION.fullmatch(text)
    if found is not None:
        month = _MONTH_ABBR.get(found[3])
        if month is not None:
            try:
                day_of_month = int(found[2]) if found[2] else 1
                expiry = expiry_override or date(2000 + int(found[4]), month, day_of_month)
            except ValueError:
                pass
            else:
                side: Literal["call", "put"] = "call" if found[6] == "C" else "put"
                return found[1].strip(), expiry, Decimal(found[5]), side
    occ = _OCC_OPTION.fullmatch(text)
    if occ is not None:
        try:
            expiry = expiry_override or date(2000 + int(occ[2]), int(occ[3]), int(occ[4]))
        except ValueError:
            pass
        else:
            strike = (Decimal(int(occ[6])) / Decimal(1000)).normalize() + Decimal(0)
            side = "call" if occ[5] == "C" else "put"
            return occ[1].strip(), expiry, strike, side
    msg = f"cannot parse option symbol {symbol!r}"
    raise ExtractionError(msg)


def _option_expiries(info_rows: list[_Row]) -> dict[str, date]:
    """Collect option expiry dates from Financial Instrument Information by Symbol/Description."""
    expiries: dict[str, date] = {}
    for row in info_rows:
        if _asset_category(row) not in _OPTION_CATEGORIES:
            continue
        raw = row.get("Expiry", "").strip()
        if not raw:
            continue
        expiry = parse_iso_date(raw, "Financial Instrument Information expiry")
        expiries[row["Symbol"]] = expiry
        desc = row.get("Description", "").strip()
        if desc:
            expiries[desc] = expiry
    return expiries


def _add_info_multipliers(
    rows: list[_Row], by_symbol: dict[str, Decimal], by_underlying: dict[str, Decimal]
) -> None:
    for row in rows:
        if _asset_category(row) not in _OPTION_CATEGORIES:
            continue
        raw = row.get("Multiplier", "").strip()
        if not raw:
            continue
        mult = parse_decimal(raw, "Financial Instrument Information multiplier")
        if mult > 0:
            by_symbol[row["Symbol"]] = mult
            desc = row.get("Description", "").strip()
            if desc:
                by_symbol[desc] = mult
            underlying = row.get("Underlying", "").strip()
            if underlying:
                by_underlying[underlying] = mult


def _add_pos_multipliers(
    rows: list[_Row], by_symbol: dict[str, Decimal], by_underlying: dict[str, Decimal]
) -> None:
    for row in rows:
        if row["DataDiscriminator"] != "Summary" or _asset_category(row) not in _OPTION_CATEGORIES:
            continue
        mult = parse_decimal(row["Mult"], "Open Positions multiplier")
        if mult > 0:
            symbol = row["Symbol"]
            by_symbol.setdefault(symbol, mult)
            underlying, _, _, _ = _parse_option_symbol(symbol)
            by_underlying.setdefault(underlying, mult)


def _add_trade_multipliers(
    rows: list[_Row], by_symbol: dict[str, Decimal], by_underlying: dict[str, Decimal]
) -> None:
    for row in rows:
        if row["DataDiscriminator"] != "Order" or _asset_category(row) not in _OPTION_CATEGORIES:
            continue
        qty = parse_decimal(row["Quantity"], "Trades quantity")
        price = parse_decimal(row["T. Price"], "Trades price")
        proceeds = parse_decimal(row["Proceeds"], "Trades proceeds")
        if qty != 0 and price != 0 and proceeds != 0:
            mult = (abs(proceeds) / (abs(qty) * abs(price))).quantize(_PRICE_STEP).normalize()
            mult = mult + Decimal(0)
            if mult > 0:
                symbol = row["Symbol"]
                by_symbol.setdefault(symbol, mult)
                underlying, _, _, _ = _parse_option_symbol(symbol)
                by_underlying.setdefault(underlying, mult)


def _option_multipliers(
    info_rows: list[_Row], pos_rows: list[_Row], trade_rows: list[_Row]
) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """Collect option multipliers per symbol and per underlying from statement sections."""
    by_symbol: dict[str, Decimal] = {}
    by_underlying: dict[str, Decimal] = {}
    _add_info_multipliers(info_rows, by_symbol, by_underlying)
    _add_pos_multipliers(pos_rows, by_symbol, by_underlying)
    _add_trade_multipliers(trade_rows, by_symbol, by_underlying)
    return by_symbol, by_underlying


def _option_contract(
    symbol: str,
    category: str,
    mult: Decimal | None,
    instruments: _Instruments,
) -> OptionContract:
    underlying, expiry, strike, put_call = _parse_option_symbol(
        symbol, instruments.opt_expiries.get(symbol)
    )
    resolved = mult
    if resolved is None:
        resolved = instruments.opt_by_symbol.get(symbol)
    if resolved is None:
        resolved = instruments.opt_by_underlying.get(underlying)
    if resolved is None:
        resolved = Decimal(100) if category == "Equity and Index Options" else Decimal(1)
    if resolved <= 0:
        msg = f"invalid option multiplier {resolved} for {symbol!r}"
        raise ExtractionError(msg)
    return OptionContract(underlying, expiry, strike, put_call, resolved)


def _position_effect(code: str) -> Literal["", "open", "close"]:
    codes = set(code.split(";"))
    if "O" in codes and "C" not in codes:
        return "open"
    if codes & {"C", "Ep", "Ex", "A"} and "O" not in codes:
        return "close"
    return ""


def _holdings(rows: list[_Row], instruments: _Instruments) -> tuple[Holding, ...]:
    """Shares, ETFs, bills, and options held at the end of the period. Futures settle daily
    and are left out; a statement without the section holds nothing.

    Shares awarded are listed from the day they are granted, in lots that say when they vest.
    """
    awarded = {row["Symbol"] for row in rows if "(Vesting:" in row.get("Open", "")}
    held: list[Holding] = []
    for row in rows:
        category = _asset_category(row)
        if row["DataDiscriminator"] != "Summary" or category not in _HELD_CATEGORIES:
            continue
        bill = category == "Treasury Bills"
        is_option = category in _OPTION_CATEGORIES
        # A bill is listed as "<CUSIP> - <description>".
        symbol = row["Symbol"].split(maxsplit=1)[0] if bill else row["Symbol"]
        option: OptionContract | None = None
        if is_option:
            mult = parse_decimal(row["Mult"], "Open Positions multiplier")
            option = _option_contract(symbol, category, mult, instruments)
            tab = "Options"
        elif bill:
            tab = "Bonds"
        else:
            tab = instruments.asset_tabs.get(symbol, "")
        held.append(
            Holding(
                account=_account(row["Currency"]),
                ticker=symbol,
                currency=row["Currency"],
                quantity=parse_decimal(row["Quantity"], "Open Positions quantity"),
                price=parse_decimal(row["Close Price"], "Open Positions close price"),
                value=parse_decimal(row["Value"], "Open Positions value"),
                asset_tab=tab,
                unvested=symbol in awarded,
                option=option,
            )
        )
    return tuple(held)


def _values(rows: list[_Row], base: str) -> tuple[PrintedValue, ...]:
    """The lines of Net Asset Value, in the account's base currency. The section also holds
    the rate of return, under a header of its own: those rows have no total."""
    return tuple(
        PrintedValue(
            row["Asset Class"].strip(),
            base,
            parse_decimal(row["Current Total"], "Net Asset Value"),
        )
        for row in rows
        if "Current Total" in row
    )


def _rates(rows: list[_Row], base: str) -> tuple[Rate, ...]:
    """The closing rate of every currency the account holds cash in, from Forex Balances."""
    return tuple(
        Rate(row["Description"], base, parse_decimal(row["Close Price"], "Forex Balances rate"))
        for row in rows
        if not row.is_total() and row["Description"] != base
    )


def _futures_positions(rows: list[_Row]) -> dict[str, tuple[Decimal, Decimal]]:
    """Futures symbol -> (prior, current) quantity, from the Mark-to-Market summary."""
    return {
        row["Symbol"]: (
            parse_decimal(row["Prior Quantity"], "Mark-to-Market prior quantity"),
            parse_decimal(row["Current Quantity"], "Mark-to-Market current quantity"),
        )
        for row in rows
        if _asset_category(row) == "Futures"
    }


# ------------------------------------------------------------------ section parsers


@dataclass(frozen=True, slots=True)
class _Instruments:
    """What the statement's reference sections say about the traded instruments."""

    maturities: dict[str, date]
    asset_tabs: dict[str, str]
    futures: dict[str, tuple[Decimal, Decimal]]
    opt_by_symbol: dict[str, Decimal]
    opt_by_underlying: dict[str, Decimal]
    opt_expiries: dict[str, date]


class _Parser:
    def __init__(self, source_file: str, start: date, end: date, instruments: _Instruments) -> None:
        self._source_file = source_file
        self._start = start
        self._end = end
        self._instruments = instruments
        self._maturities = instruments.maturities
        self._asset_tabs = instruments.asset_tabs
        self._futures = instruments.futures
        # symbol -> (contracts held, notional value so far) of positions not yet closed
        self._open_futures: dict[str, tuple[Decimal, Decimal]] = {}

    def _txn(  # noqa: PLR0913  # builder mirroring the Transaction fields it fills
        self,
        *,
        day: date,
        currency: str,
        amount: Decimal,
        description: str,
        kind: Kind,
        category: str,
        ref: str,
        counterparty: str = "",
        backdated: bool = False,
    ) -> Transaction:
        booked = self._in_period(day, ref, backdated=backdated)
        if booked != day:
            description = f"{description} (dated {day})"
        return Transaction(
            date=day,
            account=_account(currency),
            amount=amount,
            currency=currency,
            description=description,
            kind=kind,
            source_file=self._source_file,
            source_ref=ref,
            counterparty=counterparty,
            category=category,
            booking_date=booked,
        )

    def _in_period(self, day: date, ref: str, *, backdated: bool = False) -> date:
        # Some rows IBKR books in this period still carry an earlier date: those are booked
        # on the first day of the period when the caller allows it.
        if backdated and day < self._start:
            return self._start
        if not self._start <= day <= self._end:
            msg = f"{ref}: {day} is outside the statement period {self._start} to {self._end}"
            raise ExtractionError(msg)
        return day

    def deposits_withdrawals(self, rows: list[_Row]) -> list[Transaction]:
        out: list[Transaction] = []
        for n, row in enumerate(rows, start=1):
            if row.is_total():
                continue
            amount = parse_decimal(row["Amount"], "Deposits & Withdrawals")
            description = row["Description"]
            kind, category = Kind.TRANSFER, ""
            if description.startswith("Electronic Fund Transfer") and amount > 0:
                category = IBKR_TOP_UP
            elif description.startswith("Disbursement") and amount < 0:
                category = WITHDRAWALS
            elif description.startswith("Commission Adjustment"):  # e.g. CAT fee refund
                kind, category = Kind.COMMISSION, FEES
            out.append(
                self._txn(
                    day=parse_iso_date(row["Settle Date"], "Deposits & Withdrawals"),
                    currency=row["Currency"],
                    amount=amount,
                    description=description,
                    kind=kind,
                    category=category,
                    ref=f"Deposits & Withdrawals:{n}",
                )
            )
        return out

    def cash_items(
        self,
        section: str,
        rows: list[_Row],
        kind: Kind,
        category: str,
        *,
        backdated: bool = False,
    ) -> list[Transaction]:
        out: list[Transaction] = []
        for n, row in enumerate(rows, start=1):
            if row.is_total():
                continue
            description = row["Description"]
            ticker = re.match(r"(\S+?)\(", description)
            out.append(
                self._txn(
                    day=parse_iso_date(row["Date"], section),
                    currency=row["Currency"],
                    amount=parse_decimal(row["Amount"], section),
                    description=description,
                    kind=kind,
                    category=category,
                    ref=f"{section}:{n}",
                    counterparty=ticker[1] if ticker else "",
                    backdated=backdated,
                )
            )
        return out

    def fees(self, rows: list[_Row]) -> list[Transaction]:
        # Positive rows are fee reversals or waivers (same description as the charge), except
        # referral bonuses: those are income, left for review.
        return [
            replace(txn, kind=Kind.INCOME, category="")
            if txn.description.startswith("REFERRER CREDIT")
            else txn
            for txn in self.cash_items("Fees", rows, Kind.COMMISSION, FEES)
        ]

    def vat(self, rows: list[_Row]) -> list[Transaction]:
        # VAT on market data fees; reversals carry the opposite sign. Totals are `Total` rows.
        out: list[Transaction] = []
        for n, row in enumerate(rows, start=1):
            out.append(
                self._txn(
                    day=parse_iso_date(row["Date"], "GST/VAT Details"),
                    currency=row["Currency"],
                    amount=parse_decimal(row["GST/VAT"], "GST/VAT Details"),
                    description=f"VAT {row['Description'].strip()}",
                    kind=Kind.COMMISSION,
                    category=FEES,
                    ref=f"GST/VAT Details:{n}",
                )
            )
        return out

    def sales_tax(self, rows: list[_Row]) -> list[Transaction]:
        # The Base Currency Summary block labels its Sales Tax line with the base currency, so
        # only lines inside their own currency's block (after its Starting Cash) count.
        out: list[Transaction] = []
        block = ""
        for row in rows:
            currency = row["Currency"]
            if row["Currency Summary"] == "Starting Cash":
                block = currency
            elif row["Currency Summary"] == "Sales Tax" and currency == block:
                out.append(
                    self._txn(
                        day=self._end,
                        currency=currency,
                        amount=parse_decimal(row["Total"], "Cash Report Sales Tax"),
                        description="Sales Tax (VAT on fees)",
                        kind=Kind.COMMISSION,
                        category=FEES,
                        ref=f"Cash Report:Sales Tax:{currency}",
                    )
                )
        return out

    def corporate_actions(self, rows: list[_Row]) -> list[Transaction]:
        out: list[Transaction] = []
        for n, row in enumerate(rows, start=1):
            if row.is_total():
                continue
            description = row["Description"]
            proceeds = parse_decimal(row["Proceeds"], "Corporate Actions proceeds")
            ref = f"Corporate Actions:{n}"
            if proceeds == 0:
                if _asset_category(row) in _OPTION_CATEGORIES:
                    out += self._option_split(row, description, ref)
                elif action := self._stock_corporate_action(row, description, ref):
                    out.append(action)
                continue
            match = _T_BILL_MATURITY.search(description)
            if _asset_category(row) != "Treasury Bills" or not match:
                msg = f"Corporate Actions row {n}: unsupported corporate action {description!r}"
                raise UnsupportedStatementError(msg)
            out += self._t_bill_maturity(row, match, proceeds, ref)
        return out

    def _stock_corporate_action(
        self, row: _Row, description: str, ref: str
    ) -> SecurityTrade | None:
        # Splits are handled via market-data split factors; rights issues and delistings
        # create or extinguish shares directly and must change the holding quantity.
        if _asset_category(row) != "Stocks":
            return None
        found = _STOCK_CORP_ACTION.search(description)
        if not found:
            return None
        quantity = parse_decimal(row["Quantity"], "Corporate Actions quantity")
        if quantity == 0:
            return None
        kind_label, symbol = found[1], found[2].strip()
        currency = row["Currency"]
        return SecurityTrade(
            date=self._in_period(parse_iso_date(row["Report Date"], "Corporate Actions"), ref),
            account=_account(currency),
            amount=Decimal(0),
            currency=currency,
            description=f"{kind_label}: {format(abs(quantity), 'f')} {symbol}",
            kind=Kind.SECURITY_TRADE,
            source_file=self._source_file,
            source_ref=ref,
            category=INVESTMENTS,
            ticker=symbol,
            quantity=quantity,
            price=Decimal(0),
            cost=Decimal(0),
            asset_tab=self._asset_tabs.get(symbol, ""),
        )

    def _option_split(self, row: _Row, description: str, ref: str) -> list[SecurityTrade]:
        match = _OPTION_SPLIT.search(description)
        if not match:
            return []
        delta = parse_decimal(row["Quantity"], "Corporate Actions quantity")
        new_ratio, old_ratio = Decimal(match[1]), Decimal(match[2])
        if delta == 0 or new_ratio == old_ratio:
            return []
        post_symbol = match[3].strip()
        found = _IBKR_OPTION.fullmatch(post_symbol)
        if found is None:
            return []
        pre_strike = (Decimal(found[5]) * new_ratio / old_ratio).normalize() + Decimal(0)
        pre_symbol = (
            f"{found[1].strip()} {found[2] or ''}{found[3]}{found[4]}"
            f" {format(pre_strike, 'f')} {found[6]}"
        )
        known = self._instruments.opt_by_symbol
        if pre_symbol not in known and post_symbol not in known:
            return []
        pre_qty = delta / (new_ratio / old_ratio - 1)
        post_qty = pre_qty + delta
        day = self._in_period(parse_iso_date(row["Report Date"], "Corporate Actions"), ref)
        category = _asset_category(row)
        currency = row["Currency"]
        legs: tuple[tuple[str, str, Decimal, Literal["open", "close"]], ...] = (
            ("pre", pre_symbol, -pre_qty, "close"),
            ("post", post_symbol, post_qty, "open"),
        )
        return [
            SecurityTrade(
                date=day,
                account=_account(currency),
                amount=Decimal(0),
                currency=currency,
                description=f"Split {match[1]} for {match[2]}: {pre_symbol} -> {post_symbol}",
                kind=Kind.SECURITY_TRADE,
                source_file=self._source_file,
                source_ref=f"{ref}:{leg}",
                category=INVESTMENTS,
                ticker=ticker,
                quantity=qty,
                price=Decimal(0),
                cost=Decimal(0),
                asset_tab="Options",
                option=_option_contract(ticker, category, None, self._instruments),
                position_effect=effect,
            )
            for leg, ticker, qty, effect in legs
        ]

    def grants(self, rows: list[_Row]) -> list[Transaction]:
        """Shares the broker awards (for a deposit) come into the account the day they vest.

        No cash moves. What they were worth that day is their cost, so that a later sale
        does not show the whole proceeds as a gain. Vesting rows count the shares as they are
        after any split in between, so the split of unvested shares needs no row of its own.
        """
        out: list[Transaction] = []
        for n, row in enumerate(rows, start=1):
            description = row["Description"]
            if row.is_total() or description.startswith(_UNVESTED_GRANTS):
                continue
            if description != "Stock Award Vesting":
                msg = f"Grant Activity row {n}: unsupported grant activity {description!r}"
                raise UnsupportedStatementError(msg)
            symbol = row["Symbol"]
            quantity = parse_decimal(row["Quantity"], "Grant Activity quantity")
            price = parse_decimal(row["Price"], "Grant Activity price")
            ref = f"Grant Activity:{n}"
            # The statement says nowhere which currency the award is in: the broker's own.
            out.append(
                SecurityTrade(
                    date=self._in_period(parse_iso_date(row["Report Date"], "Grant Activity"), ref),
                    account=_account("USD"),
                    amount=Decimal(0),
                    currency="USD",
                    description=f"{description}: {format(quantity, 'f')} {symbol} "
                    f"@ {format(price, 'f')}",
                    kind=Kind.SECURITY_TRADE,
                    source_file=self._source_file,
                    source_ref=ref,
                    category=INVESTMENTS,
                    ticker=symbol,
                    quantity=quantity,
                    price=price,
                    cost=parse_decimal(row["Value"], "Grant Activity value"),
                    asset_tab=self._asset_tabs.get(symbol, ""),
                )
            )
        return out

    def _t_bill_maturity(
        self, row: _Row, bill: re.Match[str], proceeds: Decimal, ref: str
    ) -> list[Transaction]:
        # D13 on IBKR's basis: principal = proceeds - realized P/L (FIFO cost incl. the buy
        # commission), interest = realized P/L. Dated on the report date, when the cash
        # arrives. The principal ends the holding: it carries the bill and the face repaid.
        cusip = bill[1]
        printed = date(2000 + int(bill[4]), int(bill[2]), int(bill[3]))
        interest = parse_decimal(row["Realized P/L"], "Corporate Actions realized P/L")
        day = parse_iso_date(row["Report Date"], "Corporate Actions")
        principal = self._txn(
            day=day,
            currency=row["Currency"],
            amount=proceeds - interest,
            description=f"T-bill {cusip} maturity: principal",
            kind=Kind.INCOME,
            category=INVESTMENTS,
            ref=f"{ref}:principal",
            counterparty=cusip,
        )
        quantity = parse_decimal(row["Quantity"], "Corporate Actions quantity")
        legs: list[Transaction] = [
            SecurityTrade.from_transaction(
                principal,
                ticker=cusip,
                quantity=quantity,
                price=Decimal(100),
                cost=-principal.amount,
                asset_tab="Bonds",
                maturity=self._maturities.get(cusip, printed),
            )
        ]
        if interest != 0:
            legs.append(
                self._txn(
                    day=day,
                    currency=row["Currency"],
                    amount=interest,
                    description=f"T-bill {cusip} maturity: interest",
                    kind=Kind.INTEREST,
                    category=INTEREST,
                    ref=f"{ref}:interest",
                    counterparty=cusip,
                )
            )
        return legs

    def transfers(self, rows: list[_Row]) -> list[Transaction]:
        """Shares moved in or out in kind: from another broker, or between one's own accounts.

        No cash moves and nothing is bought or sold: only the quantity held changes. What
        the shares were worth that day is their cost, as for a vesting.
        """
        out: list[Transaction] = []
        for n, row in enumerate(rows, start=1):
            if row.is_total():
                continue
            symbol = row["Symbol"]
            cash = parse_decimal(row["Cash Amount"], "Transfers cash amount")
            if cash != 0:
                msg = f"Transfers row {n}: transfer of {symbol} moves cash {cash}"
                raise UnsupportedStatementError(msg)
            quantity = parse_decimal(row["Qty"], "Transfers quantity")
            if _asset_category(row) != "Stocks" or quantity == 0:
                msg = f"Transfers row {n}: unsupported transfer of {symbol}"
                raise UnsupportedStatementError(msg)
            value = parse_decimal(row["Market Value"], "Transfers market value")
            currency = row["Currency"]
            ref = f"Transfers:{n}"
            out.append(
                SecurityTrade(
                    date=self._in_period(parse_iso_date(row["Date"], "Transfers"), ref),
                    account=_account(currency),
                    amount=Decimal(0),
                    currency=currency,
                    description=f"Transfer {row['Direction'].lower()}: "
                    f"{format(abs(quantity), 'f')} {symbol}",
                    kind=Kind.TRANSFER,
                    source_file=self._source_file,
                    source_ref=ref,
                    counterparty=row["Xfer Account"],
                    category=OWN_TRANSFER,
                    ticker=symbol,
                    quantity=quantity,
                    # + 0: plain digits, no exponent
                    price=(value / quantity).quantize(_PRICE_STEP).normalize() + Decimal(0),
                    cost=value,
                    asset_tab=self._asset_tabs.get(symbol, ""),
                )
            )
        return out

    def dividends(self, rows: list[_Row]) -> list[Transaction]:
        # Payments in lieu of dividends are booked as dividends too; late payouts and
        # reclassifications keep the original payment date.
        return self.cash_items("Dividends", rows, Kind.DIVIDEND, DIVIDENDS, backdated=True)

    def trades(self, rows: list[_Row]) -> list[Transaction]:
        out: list[Transaction] = []
        for n, row in enumerate(rows, start=1):
            if row["DataDiscriminator"] != "Order":
                msg = f"Trades row {n}: unexpected discriminator {row['DataDiscriminator']!r}"
                raise ExtractionError(msg)
            category = _asset_category(row)
            ref = f"Trades:{n}"
            if category == "Stocks":
                out.append(self._security_trade(row, ref, row["Symbol"]))
            elif category == "Treasury Bills":
                out.append(self._t_bill_trade(row, ref))
            elif category == "Futures":
                out += self._futures_trade(row, ref)
            elif category in _OPTION_CATEGORIES:
                out += self._option_trade(row, ref)
            elif category == "Forex":
                out += self._forex_trade(row, ref)
            else:
                msg = f"Trades row {n}: unsupported asset category {category!r}"
                raise UnsupportedStatementError(msg)
            out += self._commission(row, ref, backdated=category == "Forex")
        if self._open_futures:
            msg = f"Trades: futures {', '.join(sorted(self._open_futures))} are never closed"
            raise UnsupportedStatementError(msg)
        return out

    def _commission(self, row: _Row, ref: str, *, backdated: bool) -> list[Transaction]:
        # Forex rows label the column "Comm in <base ccy>": the fee is charged in that currency.
        column = next((key for key in row if key.startswith("Comm")), None)
        if column is None:
            msg = f"Trades {ref}: no commission column"
            raise ExtractionError(msg)
        currency = column.removeprefix("Comm in ") if column.startswith("Comm in ") else None
        amount = parse_decimal(row[column], "commission")
        if amount == 0:
            return []
        return [
            self._txn(
                day=parse_iso_date(row["Date/Time"], "Trades"),
                currency=currency or row["Currency"],
                amount=amount,
                description=f"Commission {row['Symbol']}",
                kind=Kind.COMMISSION,
                category=FEES,
                ref=f"{ref}:comm",
                backdated=backdated,
            )
        ]

    def _t_bill_trade(self, row: _Row, ref: str) -> SecurityTrade:
        # Symbol is "<CUSIP> <yield>%"; quantity is face value, price is % of face.
        cusip = row["Symbol"].split(maxsplit=1)[0]
        maturity = self._maturities.get(cusip)
        if maturity is None:
            msg = f"Trades {ref}: no maturity for {cusip} in Financial Instrument Information"
            raise ExtractionError(msg)
        return self._security_trade(row, ref, cusip, maturity)

    def _security_trade(
        self, row: _Row, ref: str, symbol: str, maturity: date | None = None
    ) -> SecurityTrade:
        quantity = parse_decimal(row["Quantity"], "Trades quantity")
        price = parse_decimal(row["T. Price"], "Trades price")
        proceeds = parse_decimal(row["Proceeds"], "Trades proceeds")
        return SecurityTrade(
            date=self._in_period(parse_iso_date(row["Date/Time"], "Trades"), ref),
            account=_account(row["Currency"]),
            amount=proceeds,
            currency=row["Currency"],
            description=_describe(quantity, symbol, price, row["Code"]),
            kind=Kind.SECURITY_TRADE,
            source_file=self._source_file,
            source_ref=ref,
            category=INVESTMENTS,
            ticker=symbol,
            quantity=quantity,
            price=price,
            cost=-proceeds,
            asset_tab="Bonds" if maturity else self._asset_tabs.get(symbol, ""),
            maturity=maturity,
            position_effect=_position_effect(row["Code"]),
        )

    def _futures_trade(self, row: _Row, ref: str) -> list[Transaction]:
        # Futures settle daily (Cash Settling MTM), which the statement doesn't itemise. For a
        # position flat at both ends of the period the notional values net to that cash. No
        # trade moves its notional value, though: what a position made or lost is booked
        # once, on the trade that closes it, so that no day shows cash that never was there.
        symbol = row["Symbol"]
        position = self._futures.get(symbol)
        if position is None:
            msg = f"Trades {ref}: no Mark-to-Market row for futures {symbol}"
            raise ExtractionError(msg)
        if any(position):
            msg = f"Trades {ref}: futures {symbol} is open across the statement period boundary"
            raise UnsupportedStatementError(msg)
        quantity = parse_decimal(row["Quantity"], "Trades quantity")
        price = parse_decimal(row["T. Price"], "Trades price")
        held, notional = self._open_futures.get(symbol, (Decimal(0), Decimal(0)))
        held += quantity
        notional += parse_decimal(row["Notional Value"], "Trades notional value")
        self._open_futures[symbol] = (held, notional)
        if held != 0:
            return []
        del self._open_futures[symbol]
        described = _describe(quantity, symbol, price, row["Code"])
        return [
            self._txn(
                day=parse_iso_date(row["Date/Time"], "Trades"),
                currency=row["Currency"],
                amount=notional,
                description=f"{described}: position closed",
                kind=Kind.TRADING,
                category=TRADING,
                ref=ref,
            )
        ]

    def _option_trade(self, row: _Row, ref: str) -> list[Transaction]:
        symbol = row["Symbol"]
        category = _asset_category(row)
        quantity = parse_decimal(row["Quantity"], "Trades quantity")
        price = parse_decimal(row["T. Price"], "Trades price")
        proceeds = parse_decimal(row["Proceeds"], "Trades proceeds")
        option = _option_contract(symbol, category, None, self._instruments)
        return [
            SecurityTrade(
                date=self._in_period(parse_iso_date(row["Date/Time"], "Trades"), ref),
                account=_account(row["Currency"]),
                amount=proceeds,
                currency=row["Currency"],
                description=_describe(quantity, symbol, price, row["Code"]),
                kind=Kind.SECURITY_TRADE,
                source_file=self._source_file,
                source_ref=ref,
                category=INVESTMENTS,
                ticker=symbol,
                quantity=quantity,
                price=price,
                cost=-proceeds,
                asset_tab="Options",
                option=option,
                position_effect=_position_effect(row["Code"]),
            )
        ]

    def option_cash_settlements(
        self, rows: list[_Row], transactions: list[Transaction]
    ) -> list[Transaction]:
        """Fold cash-settled option exercise/assignment cash into matching 0-proceeds Trades
        closeouts when present; keep standalone settlements as `Kind.TRADING`."""
        unmatched: list[Transaction] = []
        matched_indices: set[int] = set()
        for n, row in enumerate(rows, start=1):
            if row.is_total():
                continue
            day = parse_iso_date(row["Date"], "Option Cash Settlements")
            currency = row["Currency"]
            amount = parse_decimal(row["Amount"], "Option Cash Settlements")
            description = row["Description"]
            found_sym = _CASH_SETTLE_SYMBOL.search(description)
            symbol = found_sym[1].strip() if found_sym else ""
            target = next(
                (
                    idx
                    for idx, txn in enumerate(transactions)
                    if idx not in matched_indices
                    and isinstance(txn, SecurityTrade)
                    and txn.option is not None
                    and txn.ticker == symbol
                    and txn.currency == currency
                    and txn.date == day
                    and txn.amount == 0
                    and txn.position_effect == "close"
                ),
                None,
            )
            if target is not None:
                trade = transactions[target]
                if isinstance(trade, SecurityTrade) and trade.option is not None:
                    denom = abs(trade.quantity) * trade.option.multiplier
                    price = (abs(amount) / denom).quantize(_PRICE_STEP).normalize() + Decimal(0)
                    transactions[target] = replace(trade, amount=amount, cost=-amount, price=price)
                    matched_indices.add(target)
                    continue
            ticker = re.match(r"(\S+?)\(", description)
            unmatched.append(
                self._txn(
                    day=day,
                    currency=currency,
                    amount=amount,
                    description=description,
                    kind=Kind.TRADING,
                    category=TRADING,
                    ref=f"Option Cash Settlements:{n}",
                    counterparty=ticker[1] if ticker else "",
                    backdated=True,
                )
            )
        return unmatched

    def _forex_trade(self, row: _Row, ref: str) -> list[Transaction]:
        base, _, quote = row["Symbol"].partition(".")
        if quote != row["Currency"]:
            msg = f"Trades {ref}: quote currency of {row['Symbol']} is not {row['Currency']}"
            raise ExtractionError(msg)
        day = parse_iso_date(row["Date/Time"], "Trades")
        quantity = parse_decimal(row["Quantity"], "Trades quantity")
        proceeds = parse_decimal(row["Proceeds"], "Trades proceeds")
        bought = base if quantity > 0 else quote
        category = fx_category(bought)
        price = parse_decimal(row["T. Price"], "FX price")
        description = f"FX {row['Symbol']} @ {format(price, 'f')}"
        return [
            self._txn(
                day=day,
                currency=currency,
                amount=amount,
                description=description,
                kind=Kind.FX,
                category=category,
                ref=f"{ref}:{leg}",
                backdated=True,  # executed after IBKR's 17:00 ET roll: next period's trade date
            )
            for leg, currency, amount in (("base", base, quantity), ("quote", quote, proceeds))
        ]


def _describe(quantity: Decimal, symbol: str, price: Decimal, code: str) -> str:
    """ "Buy to Open 1 X @ 2.5": the side, and what the Code column says it does to the position.

    `O` opens and `C` closes; a fill through zero has both, and the other codes (`P` partial,
    `A` assignment, `Ep` expired...) say nothing about it.
    """
    side = "Buy" if quantity > 0 else "Sell"
    codes = set(code.split(";"))
    effect = " and ".join(word for mark, word in (("C", "Close"), ("O", "Open")) if mark in codes)
    if effect:
        side = f"{side} to {effect}"
    return f"{side} {format(abs(quantity), 'f')} {symbol} @ {format(price, 'f')}"


SOURCE = Source(
    name="ibkr",
    label="IBKR activity statement",
    reads="text",
    recognises=starts_with("Statement,Header,"),
    extract=extract,
)
