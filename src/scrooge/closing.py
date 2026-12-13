"""Closing an account: a bank account closed, a pension fund left (decided 2026-11-25, plan
decision 51).

A closed account keeps its history: its rows, its balances and what it held count in net
worth, the charts and the transactions as before. The pages list it apart, under closed
accounts, and it is never behind (`months.behind`): no statement of it is missing.

It is closed on a day it held nothing at the end of: no cash and no shares, as net worth
counts them from what is committed and typed. A pension fund left without a certificate that
says so takes a zero typed for that day first (`scrooge balance`, plan decision 39). After that
day nothing may be booked, stated or typed for it but none (`staging.refuse_after_closing`),
until it is opened again.

An account still open can be quiet instead: used now and then, not every month, such as a
second currency or a savings pot. Its statements end on its last row, so a quiet stretch leaves
nothing newer to import: it is behind only after `months.QUIET` days, and the day every
statement is in does not wait for it (`months.monthly`).
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_right
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from scrooge import networth, staging, together
from scrooge.storage import db, holdings, store

DUST_CHF = Decimal("0.05")
_CENT = Decimal("0.01")


class ClosingError(staging.StagingError):
    """The account cannot be closed or opened again as asked."""


class DustBalanceError(ClosingError):
    """The account holds only negligible cash dust on the closing day."""


def is_dust(
    amount: Decimal,
    currency: str,
    *,
    rate_to_chf: Decimal | None = None,
) -> bool:
    """Whether `amount` in `currency` is zero or negligible cash dust (at most `DUST_CHF`)."""
    if amount == 0:
        return True
    if currency == networth.BASE:
        return abs(amount) <= DUST_CHF
    if rate_to_chf is not None and rate_to_chf > 0:
        return abs(amount * rate_to_chf) <= DUST_CHF
    return abs(amount) <= DUST_CHF


def close(
    conn: sqlite3.Connection,
    *,
    owner: str,
    account: str,
    day: date,
    allow_dust: bool = False,
) -> None:
    """Close `account` of `owner` on `day`, refused unless it held nothing at the end of it
    (or only negligible cash dust with `allow_dust=True`) and nothing is booked, stated or typed
    for it after; closing a closed account moves the day."""
    close_all(conn, owner=owner, accounts=[account], day=day, allow_dust=allow_dust)


def close_all(
    conn: sqlite3.Connection,
    *,
    owner: str,
    accounts: Sequence[str],
    day: date,
    allow_dust: bool = False,
) -> None:
    """`close` for each of `accounts` in one transaction: all are closed, or none is."""
    with db.transaction(conn):
        dust_error: DustBalanceError | None = None
        for account in accounts:
            try:
                _close(conn, owner, account, day, allow_dust=allow_dust)
            except DustBalanceError as exc:
                if dust_error is None:
                    dust_error = exc
        if dust_error is not None:
            raise dust_error


def _close(
    conn: sqlite3.Connection,
    owner: str,
    account: str,
    day: date,
    *,
    allow_dust: bool = False,
) -> None:
    owner_id, found = _account(conn, owner, account)
    if store.has_staged(conn, found.id):
        msg = f"{account} of {owner} has statements staged: commit or discard them first"
        raise ClosingError(msg)
    store.set_closed(conn, found.id, day)
    staging.refuse_after_closing(conn, owner_id, "close it on a later day")
    held = _held_on(conn, owner, owner_id, found.id, day)
    if held.non_dust or (held.dust and not allow_dust):
        typed = (
            ", or type the zero its fund shows ('scrooge balance')"
            if found.kind == "manual"
            else ""
        )
        if held.non_dust:
            msg = (
                f"{account} of {owner} held {held.non_dust[0]} at the end of {day}: close it on "
                f"a day it held nothing{typed}"
            )
            raise ClosingError(msg)
        msg = (
            f"{account} of {owner} held {held.dust[0]} at the end of {day}: close it on a day it "
            f"held nothing{typed}, or allow dust ('scrooge close --allow-dust')"
        )
        raise DustBalanceError(msg)


def reopen(conn: sqlite3.Connection, *, owner: str, account: str) -> date:
    """Open a closed account again; returns the day it had been closed."""
    with db.transaction(conn):
        return _reopen(conn, owner, account)


def reopen_all(conn: sqlite3.Connection, *, owner: str, accounts: Sequence[str]) -> None:
    """Open each of `accounts` that is closed again, in one transaction; refused when none is."""
    with db.transaction(conn):
        shut = [a for a in accounts if _account(conn, owner, a)[1].closed is not None]
        if not shut:
            msg = f"{accounts[0]} of {owner} is not closed"
            raise ClosingError(msg)
        for account in shut:
            _reopen(conn, owner, account)


def _reopen(conn: sqlite3.Connection, owner: str, account: str) -> date:
    _, found = _account(conn, owner, account)
    if found.closed is None:
        msg = f"{account} of {owner} is not closed"
        raise ClosingError(msg)
    store.set_closed(conn, found.id, None)
    return found.closed


def quiet(conn: sqlite3.Connection, *, owner: str, accounts: Sequence[str], on: bool) -> None:
    """Mark each of `accounts` of `owner` as quiet (`on`) or as expected every month again, in
    one transaction; refused when none of them would change."""
    with db.transaction(conn):
        found = [_account(conn, owner, account) for account in accounts]
        changed = [account for _, account in found if account.quiet != on]
        if not changed:
            said = "quiet already" if on else "not quiet"
            msg = f"{accounts[0]} of {owner} is {said}"
            raise ClosingError(msg)
        for account in changed:
            store.set_quiet(conn, account.id, on)


def booked_as(conn: sqlite3.Connection, owner: str, account: str) -> tuple[str, ...]:
    """The accounts the books keep what the accounts page lists as `account`: a service's
    currencies together (`together.service_rows`), the account itself alone otherwise."""
    found = [
        part
        for row in together.service_rows(conn, owner)
        if row.line.account == account
        for part in row.parts
    ]
    return tuple(dict.fromkeys(found)) or (account,)


def _account(conn: sqlite3.Connection, owner: str, name: str) -> tuple[int, store.Account]:
    owner_id = store.owner_id(conn, owner)
    found = None if owner_id is None else store.account_of(conn, owner_id, name)
    if owner_id is None or found is None:
        msg = f"{owner} has no account {name!r}"
        raise ClosingError(msg)
    return owner_id, found


def _format_cash(amount: Decimal, currency: str) -> str:
    if amount.quantize(_CENT) == 0:
        return f"{amount.normalize():f} {currency}"
    return f"{amount:,.2f} {currency}"


class _Held(NamedTuple):
    non_dust: list[str]
    dust: list[str]


def _held_on(conn: sqlite3.Connection, owner: str, owner_id: int, account: int, day: date) -> _Held:
    non_dust: list[str] = []
    dust: list[str] = []
    valued = networth.value(conn, owner)
    index = -1 if valued is None else bisect_right(valued.days, day) - 1
    if valued is not None and index >= 0:
        cash = [
            (series.values[index], series.currency)
            for series in valued.series
            if series.account_id == account
            and series.instrument_id is None
            and series.values[index]
        ]
        rates = networth.rates_on(conn, [day]) if cash else {}
        for amount, currency in cash:
            cur_rates = rates.get(currency)
            rate = cur_rates[0] if cur_rates else None
            bucket = dust if is_dust(amount, currency, rate_to_chf=rate) else non_dust
            bucket.append(_format_cash(amount, currency))
    symbols = store.symbols(conn)
    non_dust += [
        f"{holding.on(day).normalize():f} {symbols[holding.instrument_id]}"
        for holding in holdings.held(conn, owner_id=owner_id)
        if holding.account_id == account and holding.on(day)
    ]
    return _Held(non_dust, dust)
