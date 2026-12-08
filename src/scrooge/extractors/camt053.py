"""ISO 20022 camt.053 bank statement (XML) -> normalized transactions.

Swiss banks export account statements as camt.053 following the SIX "Swiss Payment Standards"
profile (UBS, PostFinance, the cantonal banks, Raiffeisen, Migros Bank, Valiant, Swissquote and
others), in any version from `camt.053.001.02` on. Tags are matched by their local name, so
every version reads alike.

A file holds one `Stmt` per account and period. Its `Bal` entries give the opening (`OPBD`, or
`PRCD` where a bank prints that instead) and the closing (`CLBD`) booked balance, and every
`Ntry` is one booking, signed by its `CdtDbtInd`. Only booked entries count (`Sts` `BOOK`):
pending and informational ones are left out, as the balances leave them out. An entry that
books a batch (several `TxDtls`) becomes one row per payment when their amounts add up to the
entry's, and stays one row otherwise (charges taken from the batch, amounts not given).

An account is named by the last four characters of its IBAN and its currency, `Bank 0009 CHF`:
the file does not name the bank reliably. `account_labels` in `scrooge.yaml` gives it a name by
its IBAN ("UBS" for `UBS CHF`) when the file holds that one IBAN. Several `Stmt` of one account
(daily statements) are one account: each must add up and follow the one before, and their
first opening and last closing are the balances checked by the import. Every account in a file
must cover the same days.

`date` is the value date (`ValDt`), when the money really moved, and `booking_date` the day the
bank booked it (`BookgDt`), always inside the statement period.

The approach (one `Stmt` per account, `Ntry` and `TxDtls`, the parties by side, `NOTPROVIDED`)
follows stoic-budget (MIT), camt-format.util.ts; the code is written anew.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from scrooge.categories import FEES, INTEREST, SALARY, WITHDRAWALS
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors.common import month_start, parse_iso_date
from scrooge.extractors.source import Source
from scrooge.models import CashBalance, Extraction, Kind, Transaction

_NAMESPACE = re.compile(r"\{urn:iso:std:iso:20022:tech:xsd:camt\.053\.001\.\d{2}\}")
_AMOUNT = re.compile(r"\d+(?:\.\d+)?")
_CURRENCY = re.compile(r"[A-Z]{3}")
# What a document may not declare: a DTD could expand entities without end.
_DECLARATIONS = ("<!DOCTYPE", "<!ENTITY")
_BOOKED = "BOOK"
_NOT_BOOKED = frozenset({"PDNG", "INFO", "FUTR"})
_OPENING = ("OPBD", "PRCD")  # opening booked, or the previous closing booked where it stands
_CLOSING = "CLBD"
_UNKNOWN = "NOTPROVIDED"  # what a bank prints in a reference it does not have
# Bank transaction sub-family codes (ISO 20022 external code list) that say what a row is.
_BY_CODE: dict[str, tuple[Kind, str]] = {
    "CHRG": (Kind.COMMISSION, FEES),
    "COMM": (Kind.COMMISSION, FEES),
    "FEES": (Kind.COMMISSION, FEES),
    "INTR": (Kind.INTEREST, INTEREST),
}


@dataclass(frozen=True, slots=True)
class _Statement:
    """One `Stmt`: an account, the days it covers, its balances and its booked rows."""

    number: int
    iban: str
    account: str
    currency: str
    start: date
    end: date
    opening: Decimal
    closing: Decimal
    transactions: tuple[Transaction, ...]


@dataclass(frozen=True, slots=True)
class _Booking:
    """What one entry is: its dates, codes and text, shared by the rows of a batch."""

    account: str
    currency: str
    day: date
    booked: date
    codes: tuple[str, ...]
    info: str


def recognises(text: str) -> bool:
    """A camt.053 document: a `Document` whose child is a `BkToCstmrStmt`, in its namespace.

    camt.052 (intraday reports) and camt.054 (notifications) have other children: not claimed.
    """
    if not text.lstrip("﻿ \t\r\n").startswith("<"):
        return False
    try:
        root = _parse(text)
    except ExtractionError:
        return False
    namespace = _NAMESPACE.match(root.tag)
    if namespace is None or root.tag[namespace.end() :] != "Document":
        return False
    return any(child.tag == f"{namespace[0]}BkToCstmrStmt" for child in root)


def extract(content: str, source_file: str) -> Extraction:
    """Parse the text of one camt.053 file: every `Stmt` it holds, whatever days they cover."""
    root = _parse(content)
    for element in root.iter():
        element.tag = element.tag.rpartition("}")[2]
    found = root.findall("BkToCstmrStmt/Stmt")
    if not found:
        msg = "camt.053: no statement (Stmt) in the file"
        raise ExtractionError(msg)
    statements = [_statement(stmt, n, source_file) for n, stmt in enumerate(found, start=1)]
    accounts: dict[tuple[str, str], list[_Statement]] = {}
    for statement in statements:
        accounts.setdefault((statement.account, statement.currency), []).append(statement)

    balances: list[CashBalance] = []
    transactions: list[Transaction] = []
    spans: set[tuple[date, date]] = set()
    for (account, currency), parts in accounts.items():
        ordered = _chained(sorted(parts, key=lambda s: (s.start, s.end, s.number)))
        balances.append(CashBalance(account, currency, ordered[0].opening, ordered[-1].closing))
        transactions.extend(txn for part in ordered for txn in part.transactions)
        spans.add((ordered[0].start, max(part.end for part in ordered)))
    if len(spans) > 1:
        covered = ", ".join(f"{first} to {last}" for first, last in sorted(spans))
        msg = f"camt.053: the accounts cover different days ({covered}): export them apart"
        raise ExtractionError(msg)
    ((first, last),) = spans
    ibans = {statement.iban for statement in statements}
    return Extraction(
        month=month_start(first),
        start=first,
        end=last,
        transactions=tuple(transactions),
        balances=tuple(balances),
        account_id=ibans.pop() if len(ibans) == 1 else "",
    )


def _parse(text: str) -> ET.Element:
    """The document's root element. A DTD is refused: nothing in camt.053 needs one."""
    if any(declaration in text for declaration in _DECLARATIONS):
        msg = "camt.053: the file declares a DTD or entities, which a statement never does"
        raise ExtractionError(msg)
    try:
        return ET.fromstring(text.lstrip("﻿ \t\r\n"))  # noqa: S314  # no DTD, checked above
    except ET.ParseError as exc:
        msg = f"camt.053: not well-formed XML ({exc})"
        raise ExtractionError(msg) from None


def _chained(parts: list[_Statement]) -> list[_Statement]:
    """The statements of one account, oldest first, each added up and following the last."""
    if len(parts) == 1:
        return parts  # its own sum is checked by the import against the balances returned
    for before, part in zip([None, *parts], parts, strict=False):
        moved = sum((txn.amount for txn in part.transactions), Decimal(0))
        if part.opening + moved != part.closing:
            msg = (
                f"camt.053 statement {part.number} ({part.account}): closing balance "
                f"{part.closing}, but opening {part.opening} + bookings = {part.opening + moved}"
            )
            raise ExtractionError(msg)
        if before is not None and before.closing != part.opening:
            msg = (
                f"camt.053 statement {part.number} ({part.account}): opening balance "
                f"{part.opening} does not follow the closing {before.closing} of statement "
                f"{before.number}"
            )
            raise ExtractionError(msg)
    return parts


def _statement(stmt: ET.Element, n: int, source_file: str) -> _Statement:
    iban = _text(stmt, "Acct/Id/IBAN").replace(" ", "") or _text(stmt, "Acct/Id/Othr/Id")
    if not iban:
        msg = f"camt.053 statement {n}: no account number (Acct/Id)"
        raise ExtractionError(msg)
    opening, closing = _balances(stmt, n)
    currency = _text(stmt, "Acct/Ccy") or closing[1]
    for (amount, code), what in ((opening, "opening"), (closing, "closing")):
        if code != currency:
            msg = f"camt.053 statement {n}: {what} balance {amount} {code} on a {currency} account"
            raise ExtractionError(msg)
    start, end = _period(stmt, n)
    account = f"Bank {iban[-4:]} {currency}"
    rows: list[Transaction] = []
    for m, entry in enumerate(stmt.findall("Ntry"), start=1):
        where = f"camt.053 statement {n} entry {m}"
        if not _is_booked(entry, where):
            continue
        booking = _booking(entry, account, currency, (start, end), where)
        rows.extend(_rows(entry, booking, f"{n}.{m}", source_file, where))
    return _Statement(n, iban, account, currency, start, end, opening[0], closing[0], tuple(rows))


def _balances(stmt: ET.Element, n: int) -> tuple[tuple[Decimal, str], tuple[Decimal, str]]:
    """The opening and closing booked balances, each with its currency."""
    found: dict[str, list[tuple[Decimal, str]]] = {}
    for balance in stmt.findall("Bal"):
        code = _text(balance, "Tp/CdOrPrtry/Cd")
        found.setdefault(code, []).append(_money(balance, f"camt.053 statement {n} {code}"))
    opening = next((found[code] for code in _OPENING if code in found), [])
    closing = found.get(_CLOSING, [])
    if len(opening) != 1 or len(closing) != 1:
        msg = (
            f"camt.053 statement {n}: expected one opening (OPBD) and one closing (CLBD) "
            f"balance, found {len(opening)} and {len(closing)}"
        )
        raise ExtractionError(msg)
    return opening[0], closing[0]


def _period(stmt: ET.Element, n: int) -> tuple[date, date]:
    """The days the statement covers: `FrToDt`, or else the days of its two balances."""
    span = stmt.find("FrToDt")
    if span is not None:
        first = parse_iso_date(_text(span, "FrDtTm"), f"camt.053 statement {n} FrDtTm")
        last = parse_iso_date(_text(span, "ToDtTm"), f"camt.053 statement {n} ToDtTm")
    else:
        days: dict[str, date] = {}
        for balance in stmt.findall("Bal"):
            code = _text(balance, "Tp/CdOrPrtry/Cd")
            days[code] = _day(balance, "Dt", f"camt.053 statement {n} {code} date")
        first = next(days[code] for code in _OPENING if code in days)
        last = days[_CLOSING]
    if last < first:
        msg = f"camt.053 statement {n}: its period ends before it starts: {first} to {last}"
        raise ExtractionError(msg)
    return first, last


def _is_booked(entry: ET.Element, where: str) -> bool:
    """Whether the entry is booked: `<Sts>BOOK</Sts>`, or `<Sts><Cd>BOOK</Cd></Sts>` (v8 on)."""
    status = _text(entry, "Sts/Cd") or _text(entry, "Sts")
    if status == _BOOKED:
        return True
    if status in _NOT_BOOKED:
        return False
    msg = f"{where}: unknown status {status!r}"
    raise UnsupportedStatementError(msg)


def _booking(
    entry: ET.Element, account: str, currency: str, period: tuple[date, date], where: str
) -> _Booking:
    booked = _day(entry, "BookgDt", f"{where} BookgDt")
    if not period[0] <= booked <= period[1]:
        msg = f"{where}: booked on {booked}, outside the statement ({period[0]} to {period[1]})"
        raise ExtractionError(msg)
    valued = entry.find("ValDt")
    day = booked if valued is None else _day(entry, "ValDt", f"{where} ValDt")
    return _Booking(account, currency, day, booked, _codes(entry), _text(entry, "AddtlNtryInf"))


def _rows(
    entry: ET.Element, booking: _Booking, ref: str, source_file: str, where: str
) -> list[Transaction]:
    """The entry's one row, or one per payment of a batch whose amounts add up to it."""
    amount = _signed(entry, booking.currency, where)
    details = entry.findall("NtryDtls/TxDtls")
    parts = _split(details, amount, booking.currency)
    if parts is not None:
        return [
            _row(booking, detail, part, f"{ref}.{k}", source_file, batched=True)
            for k, (detail, part) in enumerate(zip(details, parts, strict=True), start=1)
        ]
    detail = details[0] if len(details) == 1 else None
    return [_row(booking, detail, amount, ref, source_file, batched=False)]


def _split(details: list[ET.Element], total: Decimal, currency: str) -> list[Decimal] | None:
    """The signed amounts of a batch's payments, when there are several and they add up."""
    if len(details) < 2:
        return None
    parts: list[Decimal] = []
    for detail in details:
        part = _part(detail, total, currency)
        if part is None:
            return None
        parts.append(part)
    return parts if sum(parts, Decimal(0)) == total else None


def _part(detail: ET.Element, total: Decimal, currency: str) -> Decimal | None:
    """The signed amount of one payment of a batch, in the account's currency, or None."""
    amount = detail.find("Amt")
    if amount is None:
        amount = detail.find("AmtDtls/TxAmt/Amt")
    if amount is None or amount.get("Ccy") != currency:
        return None
    text = (amount.text or "").strip()
    if not _AMOUNT.fullmatch(text):
        return None
    side = _text(detail, "CdtDbtInd")
    negative = side == "DBIT" if side else total < 0
    return -Decimal(text) if negative else Decimal(text)


def _row(  # noqa: PLR0913  # the entry, the payment and where the row comes from
    booking: _Booking,
    detail: ET.Element | None,
    amount: Decimal,
    ref: str,
    source_file: str,
    *,
    batched: bool,
) -> Transaction:
    """One row: the entry's text, or a batch payment's own text (the entry's if it has none)."""
    codes, counterparty, texts = booking.codes, "", [booking.info]
    if detail is not None:
        codes = _codes(detail) or codes
        counterparty = _counterparty(detail, outgoing=amount < 0)
        own = [_text(detail, "AddtlTxInf"), _purpose(detail)]
        texts = own if batched and any(own) else [booking.info, *own]
    parts = [text for text in dict.fromkeys(texts) if text]
    description = " | ".join(parts) or counterparty or "/".join(codes) or "Bank booking"
    kind, category = _classify(codes, amount)
    return Transaction(
        date=booking.day,
        account=booking.account,
        amount=amount,
        currency=booking.currency,
        description=description,
        kind=kind,
        source_file=source_file,
        source_ref=ref,
        counterparty=counterparty or (parts[0] if parts else ""),
        category=category,
        booking_date=booking.booked,
    )


def _classify(codes: tuple[str, ...], amount: Decimal) -> tuple[Kind, str]:
    """What the bank transaction code says the row is; else an expense or income, for rules."""
    sub = codes[-1] if codes else ""
    if sub in _BY_CODE:
        return _BY_CODE[sub]
    if sub == "CWDL":  # cash withdrawal; one given back has no fixed category: review
        return Kind.TRANSFER, WITHDRAWALS if amount < 0 else ""
    if sub == "SALA" and amount > 0:
        return Kind.INCOME, SALARY
    return (Kind.EXPENSE if amount < 0 else Kind.INCOME), ""


def _codes(element: ET.Element) -> tuple[str, ...]:
    """The ISO bank transaction code: domain, family and sub-family (`PMNT/ICDT/STDO`)."""
    domain = element.find("BkTxCd/Domn")
    if domain is None:
        return ()
    found = (_text(domain, "Cd"), _text(domain, "Fmly/Cd"), _text(domain, "Fmly/SubFmlyCd"))
    return tuple(code for code in found if code)


def _counterparty(detail: ET.Element, *, outgoing: bool) -> str:
    """Who was paid (outgoing) or who paid: the creditor or the debtor, else the ultimate one."""
    party, ultimate = ("Cdtr", "UltmtCdtr") if outgoing else ("Dbtr", "UltmtDbtr")
    for role in (party, ultimate):
        for path in (f"RltdPties/{role}/Nm", f"RltdPties/{role}/Pty/Nm"):  # v8 adds `Pty`
            name = _text(detail, path)
            if name:
                return name
    return ""


def _purpose(detail: ET.Element) -> str:
    """The unstructured remittance text, its lines joined; references the bank lacks dropped."""
    lines = (" ".join((line.text or "").split()) for line in detail.findall("RmtInf/Ustrd"))
    return " ".join(line for line in lines if line and line != _UNKNOWN)


def _signed(entry: ET.Element, currency: str, where: str) -> Decimal:
    amount, code = _money(entry, where)
    if code != currency:
        msg = f"{where}: amount {amount} {code} on a {currency} account"
        raise ExtractionError(msg)
    return amount


def _money(element: ET.Element, where: str) -> tuple[Decimal, str]:
    """`Amt` with its `Ccy`, signed by `CdtDbtInd`: a debit is negative."""
    amount = element.find("Amt")
    text = "" if amount is None else (amount.text or "").strip()
    code = "" if amount is None else amount.get("Ccy", "")
    if not _AMOUNT.fullmatch(text) or not _CURRENCY.fullmatch(code):
        msg = f"{where}: cannot read amount {text!r} {code!r}"
        raise ExtractionError(msg)
    side = _text(element, "CdtDbtInd")
    if side not in {"CRDT", "DBIT"}:
        msg = f"{where}: credit or debit (CdtDbtInd) is {side!r}"
        raise ExtractionError(msg)
    value = Decimal(text)
    return (-value if side == "DBIT" else value), code


def _day(element: ET.Element, path: str, what: str) -> date:
    """The day of a date choice: `<Dt>` or `<DtTm>` (its date part, as printed)."""
    return parse_iso_date(_text(element, f"{path}/Dt") or _text(element, f"{path}/DtTm"), what)


def _text(element: ET.Element, path: str) -> str:
    found = element.find(path)
    return "" if found is None else " ".join((found.text or "").split())


SOURCE = Source(
    name="camt053",
    label="camt.053 bank statement (XML)",
    reads="text",
    group="bank",
    formats=("XML",),
    recognises=recognises,
    extract=extract,
    note_key="camt053",
)
