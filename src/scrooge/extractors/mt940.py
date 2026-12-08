"""SWIFT MT940 bank statement (the text export of many Swiss and German banks) -> transactions.

A file holds one or more statements, each a run of tagged fields: `:20:` its reference, `:25:`
the account, `:28C:` its number (and page), `:60F:`/`:60M:` the opening balance, then one
`:61:` per booking with an optional `:86:` of text, `:62F:`/`:62M:` the closing balance and
the available balances `:64:`/`:65:`, which are not booked. A statement may come in a SWIFT
envelope (`{1:...}{2:...}{4:` ... `-}`) or end with a `-` line.

Every statement must add up on its own (opening + bookings = closing), and the statements of
one currency must follow each other (each opening balance is the closing balance before it):
a statement split into pages (`:62M:`, then `:60M:`) is checked page by page. A file covers one
account (`:25:`), in one currency or more; a file of several accounts is refused, so that
`account_labels` in `scrooge.yaml` renames every statement of an account alike.

`date` is the value date of a `:61:`, `booking_date` its entry date (the value date when it has
none), which must lie inside its statement. The period begins the day after the first opening
balance's date (SWIFT dates it like the closing balance before it), or on that day when an
entry is booked on it (as banks do that date it on the first day of their period).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

from scrooge.categories import FEES, INTEREST
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors.common import month_start
from scrooge.extractors.source import Source
from scrooge.models import CashBalance, Extraction, Kind, Transaction

_CENTURY = 2000  # of the two-digit years MT940 prints
# A SWIFT envelope before the text block: `{1:...}{2:...}{3:{...}}{4:` on one line.
_ENVELOPE = re.compile(r"^\{1:[^\n]*?\{4:", re.MULTILINE)
_HEAD = re.compile(r"\A\s*(?:\{1:[^\n]*?\{4:\s*)?:20:")
_ACCOUNT_TAG = re.compile(r"^:25P?:", re.MULTILINE)
_OPENING_TAG = re.compile(r"^:60[FM]:", re.MULTILINE)
_CLOSING_TAG = re.compile(r"^:62[FM]:", re.MULTILINE)
_TAG = re.compile(r":(\d{2}[A-Z]?):")
# The end of a message once its closing balance is read: `-`, or `-}` and the SWIFT trailer.
_END = re.compile(r"-(?:\}.*)?")
_BALANCE = re.compile(r"(?P<mark>[CD])(?P<day>\d{6})(?P<currency>[A-Z]{3})(?P<amount>\d+,\d*)")
_LINE = re.compile(
    r"(?P<value>\d{6})(?P<entry>\d{4})?(?P<mark>RC|RD|C|D)(?P<funds>[A-Z])?"
    r"(?P<amount>\d+,\d*)(?P<type>[NSF][A-Z0-9]{3})(?P<ref>.*?)(?://(?P<bank>.*))?"
)
_IBAN = re.compile(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}")
_IBAN_MODULUS = 97
# A structured `:86:` (German banks): a three-digit business code, then `?NN` subfields.
_STRUCTURED = re.compile(r"(?:\d{3})?\?\d{2}")
_SUBFIELD = re.compile(r"\?(\d{2})")
_PURPOSE = (*(str(n) for n in range(20, 30)), "60", "61", "62", "63")
_NAME = ("32", "33")
_SUBFIELD_WIDTH = 27  # a subfield this long was cut there: the next one goes on without a space
_NO_REFERENCE = "NONREF"
_SIGNS = {"C": 1, "D": -1, "RC": -1, "RD": 1}  # a reversed credit takes the money out again
# Transaction types (after N, S or F) whose kind does not depend on rules.
_BY_TYPE = {
    "CHG": (Kind.COMMISSION, FEES),
    "COM": (Kind.COMMISSION, FEES),
    "INT": (Kind.INTEREST, INTEREST),
}
_HEADER_TAGS = frozenset({"20", "21", "25", "25P", "28", "28C"})
_OPENING_TAGS = frozenset({"60F", "60M"})
_CLOSING_TAGS = frozenset({"62F", "62M"})
_AVAILABLE_TAGS = frozenset({"64", "65"})


@dataclass(frozen=True, slots=True)
class _Field:
    tag: str
    lines: list[str]  # the text after the tag, then every line that goes on it
    at: int  # line number in the file


@dataclass(frozen=True, slots=True)
class _Balance:
    day: date
    currency: str
    amount: Decimal


@dataclass(frozen=True, slots=True)
class _Info:
    """What the `:86:` of a booking says: its text, and whom it was with when it says so."""

    description: str = ""
    counterparty: str = ""


@dataclass(frozen=True, slots=True)
class _Line:
    value: date
    booked: date
    amount: Decimal
    code: str  # the transaction type, without its first letter (N, S or F)
    reference: str
    supplementary: str
    funds: str  # the third letter of the currency, when the line prints it
    at: int
    info: _Info = _Info()


@dataclass(slots=True)
class _Draft:
    """A statement while its fields are read."""

    number: int  # its place in the file, from 1
    reference: str = ""
    account: str = ""
    opening: _Balance | None = None
    closing: _Balance | None = None
    lines: list[_Line] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"MT940 statement {self.number} ({self.reference})"


@dataclass(frozen=True, slots=True)
class _Statement:
    """A statement with all it must have."""

    name: str
    number: int
    account: str
    opening: _Balance
    closing: _Balance
    lines: tuple[_Line, ...]


def extract(content: str, source_file: str) -> Extraction:
    """Parse the text of an MT940 file: every statement of its one account."""
    statements = [_statement(n, fields) for n, fields in enumerate(_messages(content), start=1)]
    accounts = sorted({s.account for s in statements})
    if len(accounts) > 1:
        msg = f"MT940 file of several accounts ({', '.join(accounts)}): export one per file"
        raise UnsupportedStatementError(msg)
    account_id = _account_number(accounts[0])
    tail = re.sub(r"[^A-Za-z0-9]", "", account_id)[-4:]
    chains: dict[str, list[_Statement]] = defaultdict(list)
    for statement in statements:
        _check_adds_up(statement)
        chains[statement.closing.currency].append(statement)

    transactions: list[Transaction] = []
    balances: list[CashBalance] = []
    for currency, chain in chains.items():
        _check_chain(chain)
        name = f"MT940 {tail} {currency}"
        opening, closing = chain[0].opening.amount, chain[-1].closing.amount
        balances.append(CashBalance(name, currency, opening, closing))
        transactions.extend(
            _transaction(line, name, currency, source_file, f"{s.number}:{n}")
            for s in chain
            for n, line in enumerate(s.lines, start=1)
        )
    start, end = _period(statements)
    return Extraction(
        month=month_start(start),
        start=start,
        end=end,
        transactions=tuple(transactions),
        balances=tuple(balances),
        account_id=account_id,
    )


def recognises(text: str) -> bool:
    """An MT940 file begins with `:20:` (in a SWIFT envelope or not) and has the fields of an
    account, an opening and a closing balance at the start of a line."""
    text = text.removeprefix("﻿")
    return _HEAD.match(text) is not None and all(
        tag.search(text) for tag in (_ACCOUNT_TAG, _OPENING_TAG, _CLOSING_TAG)
    )


def _messages(content: str) -> list[list[_Field]]:
    """The fields of each statement, in the order of the file: a `:20:` begins one.

    A line that is no tag goes on the field above it, except blank lines and a `-` (or `-}`)
    line after the closing balance, which ends the message. Ending a message only after its
    closing balance is adapted from stoic-budget (MIT), statement-formats.util.ts.
    """
    text = _ENVELOPE.sub("", content.removeprefix("﻿"))
    messages: list[list[_Field]] = []
    current: _Field | None = None
    for at, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        tag = _TAG.match(line)
        if tag is not None:
            current = _Field(tag[1], [line[tag.end() :]], at)
            if current.tag == "20":
                messages.append([])
            if not messages:
                msg = f"MT940 line {at}: field :{current.tag}: before the first :20:"
                raise ExtractionError(msg)
            messages[-1].append(current)
        elif not line:
            continue
        elif current is not None and _END.fullmatch(line) and _closed(messages[-1]):
            current = None
        elif current is not None:
            current.lines.append(line)
        elif not line.startswith("{"):  # past the end of a message: only its SWIFT blocks
            msg = f"MT940 line {at}: text outside any field: {line!r}"
            raise ExtractionError(msg)
    if not messages:
        msg = "MT940 file has no statement (no :20: field)"
        raise ExtractionError(msg)
    return messages


def _closed(fields: list[_Field]) -> bool:
    return any(item.tag in _CLOSING_TAGS for item in fields)


def _statement(number: int, fields: list[_Field]) -> _Statement:
    """One statement from its fields, which must come in the order MT940 gives them."""
    statement = _Draft(number)
    before = ""  # the tag before: a `:86:` right after a `:61:` is that booking's
    for item in fields:
        tag = item.tag
        if tag in _HEADER_TAGS:
            _header(statement, item)
        elif tag in _OPENING_TAGS:
            _expect(statement.opening is None and not statement.lines, statement, item)
            statement.opening = _balance(item)
        elif tag == "61":
            _expect(statement.opening is not None and statement.closing is None, statement, item)
            statement.lines.append(_line(item))
        elif tag == "86" and before == "61":
            statement.lines[-1] = replace(statement.lines[-1], info=_information(item.lines))
        elif tag == "86" or tag in _AVAILABLE_TAGS:  # of the whole statement: nothing to book
            _expect(statement.closing is not None, statement, item)
        elif tag in _CLOSING_TAGS:
            _expect(statement.opening is not None and statement.closing is None, statement, item)
            statement.closing = _balance(item)
        else:
            msg = f"{statement.name}: field :{tag}: (line {item.at}) is not supported"
            raise UnsupportedStatementError(msg)
        before = tag
    opening, closing = statement.opening, statement.closing
    if not statement.account or opening is None or closing is None:
        msg = f"{statement.name}: no account (:25:) or no closing balance (:62F:)"
        raise ExtractionError(msg)
    return _Statement(
        statement.name, number, statement.account, opening, closing, tuple(statement.lines)
    )


def _header(statement: _Draft, item: _Field) -> None:
    text = item.lines[0].strip()
    if item.tag == "20":
        statement.reference = text
    elif item.tag in {"25", "25P"}:
        _expect(not statement.account and bool(text), statement, item)
        statement.account = text


def _expect(ok: bool, statement: _Draft, item: _Field) -> None:
    if not ok:
        msg = f"{statement.name}: field :{item.tag}: (line {item.at}) is out of place"
        raise ExtractionError(msg)


def _balance(item: _Field) -> _Balance:
    text = "".join(part.strip() for part in item.lines)
    found = _BALANCE.fullmatch(text)
    if found is None:
        msg = f"MT940 line {item.at}: cannot read balance :{item.tag}:{text}"
        raise ExtractionError(msg)
    amount = _amount(found["amount"])
    return _Balance(
        _date(found["day"], item.at),
        found["currency"],
        -amount if found["mark"] == "D" else amount,
    )


def _line(item: _Field) -> _Line:
    found = _LINE.fullmatch(item.lines[0].strip())
    if found is None:
        msg = f"MT940 line {item.at}: cannot read statement line :61:{item.lines[0]}"
        raise ExtractionError(msg)
    value = _date(found["value"], item.at)
    entry = found["entry"]
    return _Line(
        value=value,
        booked=_entry_date(value, entry, item.at) if entry else value,
        amount=_SIGNS[found["mark"]] * _amount(found["amount"]),
        code=found["type"][1:],
        reference=found["ref"].strip(),
        supplementary=" ".join(" ".join(item.lines[1:]).split()),
        funds=found["funds"] or "",
        at=item.at,
    )


def _amount(text: str) -> Decimal:
    """`1250,` or `1250,40`: MT940 always writes a decimal comma, and no thousands separator."""
    whole, _, cents = text.partition(",")
    return Decimal(f"{whole}.{cents}" if cents else whole)


def _date(text: str, at: int) -> date:
    """Read `YYMMDD`."""
    try:
        return date(_CENTURY + int(text[:2]), int(text[2:4]), int(text[4:]))
    except ValueError:
        msg = f"MT940 line {at}: cannot read date {text!r}"
        raise ExtractionError(msg) from None


def _entry_date(value: date, entry: str, at: int) -> date:
    """The entry date `MMDD` in the year that puts it nearest its value date: `0102` on a value
    date of 31 December is booked in the year after, `1231` on one of 2 January in the year
    before."""
    candidates: list[date] = []
    for year in (value.year - 1, value.year, value.year + 1):
        try:
            candidates.append(date(year, int(entry[:2]), int(entry[2:])))
        except ValueError:
            continue
    if not candidates:
        msg = f"MT940 line {at}: cannot read entry date {entry!r}"
        raise ExtractionError(msg)
    return min(candidates, key=lambda day: abs(day - value))


def _information(lines: list[str]) -> _Info:
    """What a `:86:` says: free text, its lines joined; or `?NN` subfields, of which the posting
    text (`?00`) and purpose (`?20` to `?29`, `?60` to `?63`) describe the booking and the
    name (`?32`, `?33`) is whom it was with. The lines of subfields are cut anywhere."""
    joined = "".join(lines)
    if _STRUCTURED.match(joined) is None:
        return _Info(" ".join(" ".join(lines).split()), " ".join(lines[0].split()))
    pieces = _SUBFIELD.split(joined)
    subfields = dict(zip(pieces[1::2], pieces[2::2], strict=True))
    posting = " ".join(subfields.get("00", "").split())
    purpose = _continued(subfields.get(code, "") for code in _PURPOSE)
    name = _continued(subfields.get(code, "") for code in _NAME)
    return _Info(" | ".join(part for part in (posting, purpose) if part), name)


def _continued(parts: Iterable[str]) -> str:
    """Subfields as one text: a full one was cut where it ends, a shorter one ends a word."""
    text = previous = ""
    for part in parts:
        if part:
            gap = "" if not text or len(previous) >= _SUBFIELD_WIDTH else " "
            text, previous = text + gap + part, part
    return " ".join(text.split())


def _check_adds_up(statement: _Statement) -> None:
    """The statement's bookings lead from its opening balance to its closing balance."""
    opening, closing = statement.opening, statement.closing
    if opening.currency != closing.currency:
        msg = f"{statement.name}: opens in {opening.currency} and closes in {closing.currency}"
        raise ExtractionError(msg)
    if closing.day < opening.day:
        msg = f"{statement.name}: closes on {closing.day}, before it opens on {opening.day}"
        raise ExtractionError(msg)
    for line in statement.lines:
        _check_line(statement, line, opening, closing)
    reached = opening.amount + sum((line.amount for line in statement.lines), Decimal(0))
    if reached != closing.amount:
        msg = (
            f"{statement.name}: closing balance {closing.amount} {closing.currency}, but "
            f"opening {opening.amount} + bookings = {reached} (off by {reached - closing.amount})"
        )
        raise ExtractionError(msg)


def _check_line(statement: _Statement, line: _Line, opening: _Balance, closing: _Balance) -> None:
    if line.funds and line.funds != opening.currency[2]:
        msg = f"MT940 line {line.at}: funds code {line.funds} is not of {opening.currency}"
        raise ExtractionError(msg)
    if not opening.day <= line.booked <= closing.day:
        msg = (
            f"MT940 line {line.at}: booked on {line.booked}, outside {statement.name} "
            f"({opening.day} to {closing.day})"
        )
        raise ExtractionError(msg)


def _check_chain(chain: list[_Statement]) -> None:
    """Each statement of one currency opens with the balance the one before it closed with."""
    for earlier, later in pairwise(chain):
        closed, opened = earlier.closing, later.opening
        if opened.amount != closed.amount or opened.day < closed.day:
            msg = (
                f"{later.name} opens with {opened.amount} {opened.currency} on {opened.day}, "
                f"but {earlier.name} closed with {closed.amount} on {closed.day}: a statement "
                "in between is missing, or they are out of order"
            )
            raise ExtractionError(msg)


def _period(statements: list[_Statement]) -> tuple[date, date]:
    """From the day after the earliest opening balance (that day, when something is booked on
    it) to the latest closing balance."""
    opened = min(s.opening.day for s in statements)
    booked = [line.booked for s in statements for line in s.lines]
    start = min([opened + timedelta(days=1), *booked])
    return start, max(s.closing.day for s in statements)


def _account_number(account: str) -> str:
    """The account of `:25:` without spaces: the IBAN after a bank code and a slash (checked),
    else the field as it is (`BLZ/account`)."""
    compact = account.replace(" ", "")
    iban = compact.rpartition("/")[2]
    if _IBAN.fullmatch(iban) is None:
        return compact
    digits = "".join(str(int(char, 36)) for char in iban[4:] + iban[:4])
    if int(digits) % _IBAN_MODULUS != 1:
        msg = f"MT940 account {account!r}: not a valid IBAN (wrong check digits)"
        raise ExtractionError(msg)
    return iban


def _transaction(
    line: _Line, account: str, currency: str, source_file: str, ref: str
) -> Transaction:
    description = line.info.description or line.supplementary or _reference(line) or line.code
    by_sign = (Kind.EXPENSE if line.amount < 0 else Kind.INCOME, "")
    kind, category = _BY_TYPE.get(line.code, by_sign)
    return Transaction(
        date=line.value,
        account=account,
        amount=line.amount,
        currency=currency,
        description=description,
        kind=kind,
        source_file=source_file,
        source_ref=ref,
        counterparty=line.info.counterparty or description,
        category=category,
        booking_date=line.booked,
    )


def _reference(line: _Line) -> str:
    return "" if line.reference.upper() == _NO_REFERENCE else line.reference


SOURCE = Source(
    name="mt940",
    label="MT940 bank statement",
    reads="text",
    group="bank",
    formats=("MT940",),
    recognises=recognises,
    extract=extract,
    fallback_encoding="cp1252",
    note_key="mt940",
)
