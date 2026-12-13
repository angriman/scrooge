"""User-supplied manual cost basis overrides per held position.

A manual cost basis lets a user supply or correct the total cost (or average cost per share) of an
instrument held in an account, for example when shares were already held before the earliest
imported statement, entered via `scrooge position`, or transferred in kind without a price.
Overrides are keyed on `(account_id, instrument_id)` so re-importing statements preserves them.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from scrooge import classification, staging, typed
from scrooge.models import TypedHolding
from scrooge.storage import db, holdings, money, store

Basis = Literal["total", "per_share"]
Scope = store.CostScope
Status = Literal["held", "closed", "hidden"]
BASES: tuple[Basis, ...] = ("total", "per_share")
SCOPES: tuple[Scope, ...] = ("position", "opening")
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
    scope: Scope = "position"


@dataclass(frozen=True, slots=True)
class InlineCost:
    """Optional manual cost basis supplied alongside a typed position."""

    amount: str | Decimal
    basis: Basis = "total"
    currency: str | None = None
    day: date | None = None
    note: str = ""


@dataclass(frozen=True, slots=True)
class DetailedEntry:
    """One manual cost basis override enriched with instrument metadata and holding status."""

    owner: str
    account: str
    symbol: str
    name: str
    ticker: str | None
    kind: str
    currency: str
    cost: Decimal
    day: date | None
    note: str
    status: Status
    quantity: Decimal | None
    scope: Scope = "position"
    opening_quantity: Decimal | None = None
    has_trades: bool = False


def validate_inputs(  # noqa: PLR0913  # domain fields of a manual cost basis entry
    *,
    amount: str | Decimal,
    basis: Basis = "total",
    scope: Scope = "position",
    day: date | None = None,
    note: str = "",
    now: datetime,
    qty: Decimal | None = None,
) -> tuple[Decimal, str]:
    """Validate manual cost basis inputs before writing; returns `(parsed_amount, cleaned_note)`."""
    if basis not in BASES:
        msg = f"{basis!r} is not a valid cost basis mode (use 'total' or 'per_share')"
        raise CostBasisError(msg)
    if scope not in SCOPES:
        msg = f"{scope!r} is not a valid cost basis scope (use 'position' or 'opening')"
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
    if qty is not None:
        if basis == "per_share":
            _resolve_per_share(parsed, qty=qty)
        else:
            _check_total_bounds(parsed, qty=qty)
    return parsed, cleaned_note


def _apply_cost(  # noqa: PLR0913  # domain fields of a manual cost basis entry
    conn: sqlite3.Connection,
    *,
    owner: str,
    account: str,
    symbol: str,
    amount: str | Decimal,
    currency: str | None = None,
    basis: Basis = "total",
    scope: Scope = "position",
    day: date | None = None,
    note: str = "",
    now: datetime,
) -> Entry:
    """Validate and upsert a manual cost basis within the caller's active transaction."""
    parsed, cleaned_note = validate_inputs(
        amount=amount, basis=basis, scope=scope, day=day, note=note, now=now
    )
    owner_id, owner_name, account_name, acct = _account(conn, owner, account)
    inst = _instrument(conn, symbol, currency)
    held = _holding(conn, owner_id, acct.id, inst.id)
    if scope == "opening":
        anchor = None if held is None else held.opening_anchor
        if anchor is None:
            msg = (
                f"{inst.symbol} in {account_name} has no pre-history opening shares; "
                "use entire-position cost basis instead"
            )
            raise CostBasisError(msg)
        qty: Decimal | None = anchor.quantity
    else:
        qty = None if held is None else (held.steps[-1].quantity if held.steps else held.opening)
    total = _resolve_total(parsed, basis=basis, inst=inst, qty=qty)
    store.set_position_cost(
        conn,
        acct.id,
        inst.id,
        cost=total,
        currency=inst.currency,
        day=day,
        note=cleaned_note,
        updated_at=db.timestamp(now),
        scope=scope,
    )
    return Entry(
        owner=owner_name,
        account=account_name,
        symbol=inst.symbol,
        currency=inst.currency,
        cost=total.normalize() + Decimal(0),
        day=day,
        note=cleaned_note,
        scope=scope,
    )


def set_cost(  # noqa: PLR0913  # domain fields of a manual cost basis entry
    conn: sqlite3.Connection,
    *,
    owner: str,
    account: str,
    symbol: str,
    amount: str | Decimal,
    currency: str | None = None,
    basis: Basis = "total",
    scope: Scope = "position",
    day: date | None = None,
    note: str = "",
    now: datetime,
) -> Entry:
    """Store or update the manual cost basis for `(owner, account, symbol[, currency])`."""
    with db.transaction(conn):
        return _apply_cost(
            conn,
            owner=owner,
            account=account,
            symbol=symbol,
            amount=amount,
            currency=currency,
            basis=basis,
            scope=scope,
            day=day,
            note=note,
            now=now,
        )


def _check_inline_cost_currency(currency: str | None, holding: TypedHolding) -> None:
    if currency is None or not currency.strip():
        return
    try:
        code = typed.currency_code(currency.strip())
    except staging.StagingError as exc:
        raise CostBasisError(str(exc)) from None
    if code != holding.currency:
        msg = f"{holding.symbol} is in {holding.currency}, not {code}"
        raise CostBasisError(msg)


def set_typed_position(  # noqa: PLR0913  # typed target, holding, instruments file, clock, cost
    conn: sqlite3.Connection,
    *,
    where: typed.Where,
    holding: TypedHolding,
    instruments_file: Path,
    now: datetime,
    cost: InlineCost | None = None,
) -> tuple[TypedHolding, Entry | None]:
    """Record a typed position and optional manual cost basis in a single transaction."""
    kept = typed.prepare_position(where, holding, now.date(), instruments_file)
    if cost is not None:
        _check_inline_cost_currency(cost.currency, kept)
        validate_inputs(
            amount=cost.amount,
            basis=cost.basis,
            day=cost.day,
            note=cost.note,
            now=now,
            qty=kept.quantity,
        )
    with db.transaction(conn):
        staging.apply_typed_holding(
            conn, owner=where.owner, account=where.account, day=where.day, holding=kept
        )
        entry = (
            None
            if cost is None
            else _apply_cost(
                conn,
                owner=where.owner,
                account=where.account,
                symbol=kept.symbol,
                amount=cost.amount,
                currency=kept.currency,
                basis=cost.basis,
                day=cost.day,
                note=cost.note,
                now=now,
            )
        )
    return kept, entry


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
        scope=found.scope,
    )


def _resolve_owner_id(conn: sqlite3.Connection, owner: str | None) -> int | None:
    if owner is None:
        return None
    owner_id = store.owner_id(conn, owner)
    if owner_id is None:
        msg = f"no owner named {owner!r}"
        raise CostBasisError(msg)
    return owner_id


def list_costs(conn: sqlite3.Connection, *, owner: str | None = None) -> tuple[Entry, ...]:
    """Every manual cost basis override of `owner` (or everyone), sorted by owner/account/symbol."""
    owner_id = _resolve_owner_id(conn, owner)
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
            scope=r.scope,
        )
        for r in rows
    )


def _position_status(
    *, account_closed: bool, kind: str, qty: Decimal | None, show_options: bool
) -> Status:
    if account_closed or qty is None or qty == 0:
        return "closed"
    if kind == "option" and not show_options:
        return "hidden"
    return "held"


def _traded_positions(conn: sqlite3.Connection, owner_id: int | None) -> set[tuple[int, int]]:
    rows = conn.execute(
        "SELECT DISTINCT t.account_id, tr.instrument_id "  # noqa: S608  # fixed SQL condition from store.committed_or_typed
        "FROM trades tr JOIN transactions t ON t.id = tr.transaction_id "
        "JOIN accounts a ON a.id = t.account_id "
        f"WHERE {store.committed_or_typed('t.statement_file_id')} "
        "AND a.owner_id = coalesce(?, a.owner_id)",
        (owner_id,),
    )
    return {(int(row[0]), int(row[1])) for row in rows}


def list_detailed_costs(
    conn: sqlite3.Connection,
    *,
    owner: str | None = None,
    entries: Mapping[str, classification.Instrument] | None = None,
    show_options: bool = True,
) -> tuple[DetailedEntry, ...]:
    """Every manual cost basis override enriched with ticker, instrument info, and status."""
    owner_id = _resolve_owner_id(conn, owner)
    rows = store.list_position_costs(conn, owner_id)
    if not rows:
        return ()
    by_key = {
        (h.account_id, h.instrument_id): h
        for h in holdings.held(conn, owner_id=owner_id, committed=True)
    }
    traded = _traded_positions(conn, owner_id)
    detailed: list[DetailedEntry] = []
    for r in rows:
        key = (r.account_id, r.instrument_id)
        h = by_key.get(key)
        qty = None if h is None else (h.steps[-1].quantity if h.steps else h.opening)
        opening_qty = None if h is None or h.opening_anchor is None else h.opening_anchor.quantity
        item = entries.get(r.symbol) if entries else None
        ticker = item.ticker or None if item is not None else None
        detailed.append(
            DetailedEntry(
                owner=r.owner,
                account=r.account,
                symbol=r.symbol,
                name=r.name,
                ticker=ticker,
                kind=r.kind,
                currency=r.currency,
                cost=r.cost,
                day=r.day,
                note=r.note,
                status=_position_status(
                    account_closed=r.account_closed,
                    kind=r.kind,
                    qty=qty,
                    show_options=show_options,
                ),
                quantity=qty,
                scope=r.scope,
                opening_quantity=opening_qty,
                has_trades=key in traded,
            )
        )
    return tuple(detailed)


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


def _holding(
    conn: sqlite3.Connection, owner_id: int, account_id: int, instrument_id: int
) -> holdings.Holding | None:
    """Committed/typed holding timeline for `(account_id, instrument_id)`, or None if unknown."""
    for held in holdings.held(conn, owner_id=owner_id, committed=True):
        if held.account_id == account_id and held.instrument_id == instrument_id:
            return held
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


def _resolve_per_share(amount: Decimal, *, qty: Decimal | None) -> Decimal:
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


def _resolve_total(
    amount: Decimal, *, basis: Basis, inst: store.Instrument, qty: Decimal | None
) -> Decimal:
    if basis == "per_share":
        if inst.type == "option":
            msg = "enter total cost for option contracts"
            raise CostBasisError(msg)
        return _resolve_per_share(amount, qty=qty)
    _check_total_bounds(amount, qty=qty)
    return amount
