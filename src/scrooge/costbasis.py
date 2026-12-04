"""User-supplied manual cost basis overrides per held position.

A manual cost basis lets a user supply or correct the total cost (or average cost per share) of an
instrument held in an account, for example when shares were already held before the earliest
imported statement, entered via `scrooge position`, or transferred in kind without a price.
Overrides are keyed on `(account_id, instrument_id)` so re-importing statements preserves them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Literal

from scrooge import staging, typed
from scrooge.storage import db, holdings, money, store

Basis = Literal["total", "per_share"]
BASES: tuple[Basis, ...] = ("total", "per_share")
MAX_NOTE = 500
_NANO = Decimal("1e-9")


class CostBasisError(staging.StagingError):
    """A manual cost basis could not be set, read, or cleared as asked."""


@dataclass(frozen=True, slots=True)
class Entry:
    """One stored manual cost basis override."""

    owner: str
    account: str
    symbol: str
    currency: str
    cost: Decimal
    day: date | None
    note: str


def validate_inputs(  # noqa: PLR0913  # domain fields of a manual cost basis entry
    *,
    amount: str | Decimal,
    basis: Basis = "total",
    day: date | None = None,
    note: str = "",
    now: datetime,
    qty: Decimal | None = None,
) -> tuple[Decimal, str]:
    """Validate manual cost basis inputs before writing; returns `(parsed_amount, cleaned_note)`."""
    if basis not in BASES:
        msg = f"{basis!r} is not a valid cost basis mode (use 'total' or 'per_share')"
        raise CostBasisError(msg)
    today = now.date()
    if day is not None and day > today:
        msg = f"{day} is after today ({today}): use a date on or before today"
        raise CostBasisError(msg)
    cleaned_note = note.strip()
    if len(cleaned_note) > MAX_NOTE:
        msg = f"note is too long (at most {MAX_NOTE} characters)"
        raise CostBasisError(msg)
    parsed = _parse_decimal(amount)
    if basis == "total" and qty is not None:
        _check_total_bounds(parsed, qty=qty)
    return parsed, cleaned_note


def set_cost(  # noqa: PLR0913  # domain fields of a manual cost basis entry
    conn: sqlite3.Connection,
    *,
    owner: str,
    account: str,
    symbol: str,
    amount: str | Decimal,
    currency: str | None = None,
    basis: Basis = "total",
    day: date | None = None,
    note: str = "",
    now: datetime,
) -> Entry:
    """Store or update the manual cost basis for `(owner, account, symbol[, currency])`."""
    parsed, cleaned_note = validate_inputs(amount=amount, basis=basis, day=day, note=note, now=now)
    owner_id, owner_name, account_name, acct = _account(conn, owner, account)
    inst = _instrument(conn, symbol, currency)
    qty = _held_quantity(conn, owner_id, acct.id, inst.id)
    total = _resolve_total(parsed, basis=basis, inst=inst, qty=qty)
    with db.transaction(conn):
        store.set_position_cost(
            conn,
            acct.id,
            inst.id,
            cost=total,
            currency=inst.currency,
            day=day,
            note=cleaned_note,
            updated_at=db.timestamp(now),
        )
    return Entry(
        owner=owner_name,
        account=account_name,
        symbol=inst.symbol,
        currency=inst.currency,
        cost=total.normalize() + Decimal(0),
        day=day,
        note=cleaned_note,
    )


def clear_cost(
    conn: sqlite3.Connection,
    *,
    owner: str,
    account: str,
    symbol: str,
    currency: str | None = None,
) -> tuple[str, str]:
    """Remove the manual cost basis override for `(owner, account, symbol[, currency])`.

    Returns `(symbol, currency)` of the cleared instrument; raises `CostBasisError` when none
    was set.
    """
    _, owner_name, account_name, acct = _account(conn, owner, account)
    inst = _instrument(conn, symbol, currency)
    with db.transaction(conn):
        removed = store.remove_position_cost(conn, acct.id, inst.id)
    if not removed:
        msg = f"no manual cost basis is set for {inst.symbol} in {account_name} of {owner_name}"
        raise CostBasisError(msg)
    return inst.symbol, inst.currency


def get_cost(
    conn: sqlite3.Connection,
    *,
    owner: str,
    account: str,
    symbol: str,
    currency: str | None = None,
) -> Entry | None:
    """The manual cost basis override for `(owner, account, symbol[, currency])`, or None."""
    _, owner_name, account_name, acct = _account(conn, owner, account)
    inst = _instrument(conn, symbol, currency)
    found = store.position_cost(conn, acct.id, inst.id)
    if found is None:
        return None
    return Entry(
        owner=owner_name,
        account=account_name,
        symbol=inst.symbol,
        currency=found.currency,
        cost=found.cost,
        day=found.day,
        note=found.note,
    )


def list_costs(conn: sqlite3.Connection, *, owner: str | None = None) -> tuple[Entry, ...]:
    """Every manual cost basis override of `owner` (or everyone), sorted by owner/account/symbol."""
    owner_id: int | None = None
    if owner is not None:
        owner_id = store.owner_id(conn, owner)
        if owner_id is None:
            msg = f"no owner named {owner!r}"
            raise CostBasisError(msg)
    rows = store.list_position_costs(conn, owner_id)
    return tuple(
        Entry(
            owner=r.owner,
            account=r.account,
            symbol=r.symbol,
            currency=r.currency,
            cost=r.cost,
            day=r.day,
            note=r.note,
        )
        for r in rows
    )


def _account(
    conn: sqlite3.Connection, owner: str, name: str
) -> tuple[int, str, str, store.Account]:
    cleaned_owner = owner.strip()
    cleaned_account = name.strip()
    owner_id = store.owner_id(conn, cleaned_owner) if cleaned_owner else None
    found = None if owner_id is None else store.account_of(conn, owner_id, cleaned_account)
    if owner_id is None or found is None:
        msg = f"{cleaned_owner or 'nobody'} has no account {cleaned_account!r}"
        raise CostBasisError(msg)
    return owner_id, cleaned_owner, cleaned_account, found


def _instrument(conn: sqlite3.Connection, symbol: str, currency: str | None) -> store.Instrument:
    cleaned = symbol.strip()
    if not cleaned:
        msg = "say which instrument"
        raise CostBasisError(msg)
    matches = store.instruments_by_symbol(conn, cleaned)
    if not matches and cleaned != cleaned.upper():
        matches = store.instruments_by_symbol(conn, cleaned.upper())
    if currency is not None and currency.strip():
        code = typed.currency_code(currency.strip())
        filtered = [inst for inst in matches if inst.currency == code]
        if not filtered:
            if matches:
                known = ", ".join(inst.currency for inst in matches)
                msg = f"{matches[0].symbol} is in {known}, not {code}"
            else:
                msg = f"no instrument {cleaned!r} in {code}"
            raise CostBasisError(msg)
        return filtered[0]
    if not matches:
        msg = f"no instrument named {cleaned!r}"
        raise CostBasisError(msg)
    if len(matches) > 1:
        known = ", ".join(inst.currency for inst in matches)
        msg = f"{matches[0].symbol} exists in multiple currencies ({known}): specify the currency"
        raise CostBasisError(msg)
    return matches[0]


def _held_quantity(
    conn: sqlite3.Connection, owner_id: int, account_id: int, instrument_id: int
) -> Decimal | None:
    """Latest committed/typed held quantity of `(account_id, instrument_id)`, or None if unknown."""
    for held in holdings.held(conn, owner_id=owner_id, committed=True):
        if held.account_id == account_id and held.instrument_id == instrument_id:
            return held.steps[-1].quantity if held.steps else held.opening
    return None


def _parse_decimal(raw: str | Decimal) -> Decimal:
    if isinstance(raw, Decimal):
        value = raw
    else:
        text = raw.strip()
        try:
            value = Decimal(text)
        except InvalidOperation:
            value = Decimal("NaN")
    if not value.is_finite():
        msg = f"{raw!r} is not a valid amount like 1234.56"
        raise CostBasisError(msg)
    return value


def _check_total_bounds(amount: Decimal, *, qty: Decimal | None) -> None:
    if not money.fits(amount):
        msg = f"{amount} is too large to store"
        raise CostBasisError(msg)
    try:
        money.to_nano(amount)
    except money.PrecisionError as exc:
        raise CostBasisError(str(exc)) from None
    if (qty is None or qty >= 0) and amount < 0:
        msg = "cost basis cannot be negative for a long position"
        raise CostBasisError(msg)


def _resolve_total(
    amount: Decimal, *, basis: Basis, inst: store.Instrument, qty: Decimal | None
) -> Decimal:
    if basis == "per_share":
        if inst.type == "option":
            msg = "enter total cost for option contracts"
            raise CostBasisError(msg)
        if qty is None or qty <= 0:
            msg = "average cost per share requires a positive held quantity"
            raise CostBasisError(msg)
        if amount < 0:
            msg = "average cost per share cannot be negative"
            raise CostBasisError(msg)
        total = (amount * qty).quantize(_NANO, rounding=ROUND_HALF_EVEN)
        if not money.fits(total):
            msg = "total cost is too large to store"
            raise CostBasisError(msg)
        return total
    _check_total_bounds(amount, qty=qty)
    return amount
