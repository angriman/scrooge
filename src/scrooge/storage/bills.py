"""Split what a bill pays back into cost and interest, first in, first out (D13).

A bill sold, and at Tastytrade also a bill that matures, comes out of the extractor whole, as
`Investments`. With the purchases in the database the cost of the lots it closes is known:
the row keeps that cost, and the rest becomes a row of its own under `Interest`. An IBKR
maturity is the exception: its extractor has split it already, from the profit the statement
prints. It closes its lots here like any other disposal, and is otherwise left alone.

The split is derived data. `split` first undoes every earlier split of the owner and then
redoes them all, so importing an earlier month later corrects the months after it.
"""

from __future__ import annotations

import sqlite3
from collections import deque
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from itertools import groupby
from typing import TypeVar

from scrooge.categories import INTEREST
from scrooge.storage import store
from scrooge.validation import MissingLotsError

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class Event:
    """A purchase (`quantity` > 0, `cost_nano` paid) or a disposal (`quantity` < 0).

    For options (`allow_short=True`), negative `quantity` with `effect != "close"` opens a short
    lot (`cost_nano` <= 0, credit received) and positive `quantity` closes it; `effect == "close"`
    never opens a phantom opposite lot when no matching open lot exists.
    """

    txn_id: str
    quantity: Decimal
    cost_nano: int = 0
    effect: str = ""


def fifo_costs(events: Iterable[Event], *, allow_short: bool = False) -> dict[str, int | None]:
    """What each disposal's lots cost, oldest lots first; None where lots are missing.

    A lot closed in part gives up its cost in proportion, rounded to the billionth; the rest
    stays with the lot, so the costs handed out never add up to more or less than was paid.
    """
    return _fifo(events, allow_short=allow_short)[0]


def open_lots(
    events: Iterable[Event], *, allow_short: bool = False
) -> list[tuple[str, Decimal, int]]:
    """The lots still held after `events`, oldest first: (purchase, quantity left, cost left)."""
    return [
        (str(bought), Decimal(left), int(paid))
        for bought, left, paid in _fifo(events, allow_short=allow_short)[1]
    ]


def order_day(
    trades: Sequence[_T],
    carried: Decimal,
    *,
    quantity: Callable[[_T], Decimal],
    effect: Callable[[_T], str],
    allow_short: bool,
) -> tuple[list[_T], Decimal]:
    """Order one day's trades of an instrument given `carried` inventory entering the day.

    When `allow_short` is false, buys precede sells. Otherwise, same-side opens precede
    opposite-side closes so carried inventory is closed before opening on the opposite side,
    and flat days put opens before closes unless an explicit close exceeds same-day opens.
    Returns `(ordered, next_carried)`.
    """
    if not allow_short:
        return sorted(trades, key=lambda item: quantity(item) < 0), carried
    open_pos: list[_T] = []
    close_neg: list[_T] = []
    open_neg: list[_T] = []
    close_pos: list[_T] = []
    for item in trades:
        qty, eff = quantity(item), effect(item)
        if qty > 0:
            (close_pos if eff == "close" else open_pos).append(item)
        else:
            (close_neg if eff == "close" else open_neg).append(item)
    short_first = carried < 0 or (
        carried == 0
        and sum((quantity(i) for i in close_pos), Decimal(0))
        > -sum((quantity(i) for i in open_neg), Decimal(0))
    )
    ordered = (
        [*open_neg, *close_pos, *open_pos, *close_neg]
        if short_first
        else [*open_pos, *close_neg, *open_neg, *close_pos]
    )
    return ordered, _advance_carried(ordered, carried, quantity=quantity, effect=effect)


def _advance_carried(
    ordered: Sequence[_T],
    carried: Decimal,
    *,
    quantity: Callable[[_T], Decimal],
    effect: Callable[[_T], str],
) -> Decimal:
    for item in ordered:
        qty, eff = quantity(item), effect(item)
        if eff == "close" and ((qty > 0 and carried + qty > 0) or (qty < 0 and carried + qty < 0)):
            carried = Decimal(0)
        else:
            carried += qty
    return carried


def order_trades(
    trades: Sequence[_T],
    *,
    day: Callable[[_T], date],
    quantity: Callable[[_T], Decimal],
    effect: Callable[[_T], str],
    allow_short: bool,
) -> list[_T]:
    """Order one instrument's trades across days with carried-inventory intraday ordering."""
    carried = Decimal(0)
    ordered: list[_T] = []
    for _, group in groupby(sorted(trades, key=day), key=day):
        day_ordered, carried = order_day(
            list(group), carried, quantity=quantity, effect=effect, allow_short=allow_short
        )
        ordered.extend(day_ordered)
    return ordered


def _consume(lots: deque[list[Decimal | int | str]], needed: Decimal) -> tuple[Decimal, int]:
    """Close up to `needed` (positive) from the oldest lots; returns `(remaining, cost_nano)`."""
    cost = 0
    while needed and lots:
        _, left_raw, paid_raw = lots[0]
        left, paid = Decimal(left_raw), int(paid_raw)
        abs_left = abs(left)
        taken = min(needed, abs_left)
        share = int((Decimal(paid) * taken / abs_left).to_integral_value(ROUND_HALF_EVEN))
        rem = abs_left - taken
        if rem == 0:
            lots.popleft()
        else:
            lots[0][1:] = [rem if left > 0 else -rem, paid - share]
        needed -= taken
        cost += share
    return needed, cost


def _fifo(
    events: Iterable[Event], *, allow_short: bool = False
) -> tuple[dict[str, int | None], deque[list[Decimal | int | str]]]:
    lots: deque[list[Decimal | int | str]] = deque()  # [txn_id, signed quantity left, cost left]
    costs: dict[str, int | None] = {}
    for event in events:
        if not allow_short:
            if event.quantity > 0:
                lots.append([event.txn_id, event.quantity, event.cost_nano])
                continue
            needed, cost = _consume(lots, -event.quantity)
            costs[event.txn_id] = None if needed else cost
            continue
        same_side = bool(lots) and (event.quantity > 0) == (Decimal(lots[0][1]) > 0)
        if not lots or same_side:
            if event.effect == "close":
                costs[event.txn_id] = None
            else:
                lots.append([event.txn_id, event.quantity, event.cost_nano])
            continue
        needed, cost = _consume(lots, abs(event.quantity))
        if needed and event.effect != "close":
            sign = Decimal(1) if event.quantity > 0 else Decimal(-1)
            rem_cost = int(
                (Decimal(event.cost_nano) * needed / abs(event.quantity)).to_integral_value(
                    ROUND_HALF_EVEN
                )
            )
            lots.append([event.txn_id, sign * needed, rem_cost])
            costs[event.txn_id] = None
        else:
            costs[event.txn_id] = None if needed else cost
    return costs, lots


def split(
    conn: sqlite3.Connection, owner: int, *, file_ids: Collection[int] | None = None
) -> list[MissingLotsError]:
    """Redo the interest split of every bill disposal of `owner` (or only committed statements and
    `file_ids` when given); returns those it could not do."""
    _undo(conn, owner, file_ids=file_ids)
    interest = conn.execute(
        "SELECT id FROM categories WHERE side = 'income' AND key = ?", (INTEREST,)
    ).fetchone()[0]
    missing_lots: list[MissingLotsError] = []
    for row, cost in _disposals(conn, owner, file_ids=file_ids):
        if cost is None:
            missing_lots.append(_missing(row))
        elif cost != row["amount_nano"]:
            _split_off(conn, row["id"], cost, row["amount_nano"] - cost, interest)
    return missing_lots


def missing(
    conn: sqlite3.Connection, owner: int, *, file_ids: Collection[int] | None = None
) -> list[MissingLotsError]:
    """The bill disposals of `owner` that `split` cannot do. Changes nothing."""
    return [
        _missing(row) for row, cost in _disposals(conn, owner, file_ids=file_ids) if cost is None
    ]


def _missing(row: sqlite3.Row) -> MissingLotsError:
    return MissingLotsError(row["account"], row["symbol"], date.fromisoformat(row["date"]))


def _disposals(
    conn: sqlite3.Connection, owner: int, *, file_ids: Collection[int] | None = None
) -> list[tuple[sqlite3.Row, int | None]]:
    """Every bill disposal of the owner with what its lots cost; None where lots are missing."""
    found: list[tuple[sqlite3.Row, int | None]] = []
    for _, rows in groupby(
        _bill_trades(conn, owner, file_ids=file_ids), key=lambda r: (r["account"], r["symbol"])
    ):
        history = list(rows)
        costs = fifo_costs(
            Event(r["id"], Decimal(r["quantity"]), int(r["cost_nano"])) for r in history
        )
        found += [(row, costs[row["id"]]) for row in history if row["id"] in costs and row["whole"]]
    return found


def _undo(conn: sqlite3.Connection, owner: int, *, file_ids: Collection[int] | None = None) -> None:
    scope, args = store.file_scope("part.statement_file_id", file_ids, include_null=True)
    parts = (
        "FROM transactions part JOIN accounts a ON a.id = part.account_id "
        f"WHERE a.owner_id = ? {scope}AND part.split_of"
    )
    conn.execute(
        "UPDATE transactions SET amount_nano = amount_nano + "  # noqa: S608  # `parts` contains fixed SQL and "?" marks
        f"(SELECT part.amount_nano {parts} = transactions.id) "
        f"WHERE id IN (SELECT part.split_of {parts} IS NOT NULL)",
        (owner, *args, owner, *args),
    )
    del_scope, del_args = store.file_scope("statement_file_id", file_ids, include_null=True)
    conn.execute(
        "DELETE FROM transactions WHERE split_of IS NOT NULL "  # noqa: S608  # only fixed SQL and "?" marks are interpolated
        f"{del_scope}AND account_id IN (SELECT id FROM accounts WHERE owner_id = ?)",
        (*del_args, owner),
    )


def _bill_trades(
    conn: sqlite3.Connection, owner: int, *, file_ids: Collection[int] | None = None
) -> Sequence[sqlite3.Row]:
    """Every bill trade of the owner, in the order lots open and close.

    `whole` is false for a maturity its statement has already split into cost and interest.
    """
    scope, args = store.file_scope("t.statement_file_id", file_ids, include_null=True)
    return conn.execute(
        "SELECT t.id, a.name AS account, i.symbol, t.date, t.amount_nano, "  # noqa: S608  # only fixed SQL and "?" marks are interpolated
        "tr.quantity, tr.cost_nano, "
        "NOT (t.kind = 'income' AND coalesce(f.source, '') = 'ibkr') AS whole "
        "FROM trades tr JOIN transactions t ON t.id = tr.transaction_id "
        "JOIN accounts a ON a.id = t.account_id JOIN instruments i ON i.id = tr.instrument_id "
        "LEFT JOIN statement_files f ON f.id = t.statement_file_id "
        f"WHERE a.owner_id = ? AND i.type = 'bill' {scope}"
        # on one day, purchases come before disposals
        "ORDER BY a.name, i.symbol, t.date, tr.quantity LIKE '-%', t.id",
        (owner, *args),
    ).fetchall()


def _split_off(
    conn: sqlite3.Connection, txn_id: str, cost: int, interest: int, category: int
) -> None:
    conn.execute("UPDATE transactions SET amount_nano = ? WHERE id = ?", (cost, txn_id))
    conn.execute(
        "INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency, "
        "description, counterparty, kind, category_id, category_source, counterparty_owner_id, "
        "statement_file_id, source_ref, confidence, split_of) "
        "SELECT id || ':interest', account_id, date, booking_date, ?, currency, "
        "description || ' (interest)', counterparty, 'interest', ?, 'rule', NULL, "
        "statement_file_id, source_ref || ':interest', confidence, id "
        "FROM transactions WHERE id = ?",
        (interest, category, txn_id),
    )
