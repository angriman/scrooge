"""What each account held of each instrument on any day, and whether the statements agree.

The quantity held is derived: the trades and the shares moved in kind add up, a split
multiplies what is held on its day, and a statement that prints its holdings is a known point.
From a known point the quantity runs forward with what was booked since; before the first one
it runs backward, so that a history which starts with shares already held is right too. What
was held when an account's statements begin counts from their first day (decided
2026-11-22): a share kept all through a yearly statement, never traded, is held all year, not
only from the day the statement prints it. A
statement that prints something else than what the rows before it lead to is a mismatch: a
missing statement, or a split that is not stored yet.

Nothing here is stored (migration 0001: nothing computable is), and nothing here writes.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import groupby

from scrooge.storage.bills import order_day
from scrooge.storage.store import file_scope
from scrooge.validation import HoldingsMismatchError


def _scope(
    file: str, *, committed: bool, file_ids: Collection[int] | None
) -> tuple[str, tuple[int, ...]]:
    """The condition and parameters keeping committed statements (plus `file_ids` when given),
    and those typed by hand. `file` is the column naming the row's statement."""
    return file_scope(file, () if committed else file_ids, include_null=True)


# On one day: a split comes first (it applies to what was held overnight), then what was
# booked that day, then what a statement says was held at its end, then what was typed.
_SPLIT, _TRADE, _PRINTED, _TYPED = 0, 1, 2, 3
_KNOWN = (_PRINTED, _TYPED)  # what says the quantity held, rather than moving it


@dataclass(frozen=True, slots=True)
class Change:
    """Something that moves the quantity held on `day`. `kind` is one of the three above:
    a split multiplies by `amount` and divides by `per` (kept apart: one for three is no
    exact decimal), a trade adds `amount`, a statement says it is the quantity, and so does a
    quantity typed by hand (`scrooge position`), which is never a mismatch: it is what was
    held from then on."""

    day: date
    kind: int
    amount: Decimal
    per: Decimal = Decimal(1)
    effect: str = ""


@dataclass(frozen=True, slots=True)
class Step:
    """`quantity` is held from the end of `day` until the next step."""

    day: date
    quantity: Decimal


@dataclass(frozen=True, slots=True)
class Mismatch:
    """A statement printed `printed` for the end of `day`; the rows before lead to `derived`."""

    day: date
    printed: Decimal
    derived: Decimal


@dataclass(frozen=True, slots=True)
class OpeningAnchor:
    """Pre-history shares entering an account's imported timeline, before splits on/after `day`."""

    day: date
    quantity: Decimal


@dataclass(frozen=True, slots=True)
class Holding:
    """One instrument in one account over time."""

    account_id: int
    instrument_id: int
    opening: Decimal  # held before the first step: zero unless the history starts later
    steps: tuple[Step, ...]  # one per day on which something changed, oldest first
    mismatches: tuple[Mismatch, ...]
    opening_anchor: OpeningAnchor | None = None

    def on(self, day: date) -> Decimal:
        """What was held at the end of `day`.

        Before the first step it is `opening`, also for days before the account's statements
        begin: what was held then is not known, and net worth counts nothing for them (it
        starts at the first step). Nothing reads it there today.
        """
        quantity = self.opening
        for step in self.steps:
            if step.day > day:
                break
            quantity = step.quantity
        return quantity


def _order_changes(changes: Iterable[Change]) -> list[Change]:
    """Order changes by day and kind, ordering intraday trades using carried inventory."""
    by_day = sorted(changes, key=lambda change: (change.day, change.kind))
    ordered: list[Change] = []
    carried = Decimal(0)
    for _, group in groupby(by_day, key=lambda change: change.day):
        day_changes = list(group)
        splits = [c for c in day_changes if c.kind == _SPLIT]
        trades = [c for c in day_changes if c.kind == _TRADE]
        known = [c for c in day_changes if c.kind in _KNOWN]
        for split in splits:
            carried = carried * split.amount / split.per
            ordered.append(split)
        if trades:
            day_trades, carried = order_day(
                trades,
                carried,
                quantity=lambda c: c.amount,
                effect=lambda c: c.effect,
                allow_short=True,
            )
            ordered.extend(day_trades)
        for point in known:
            carried = point.amount
            ordered.append(point)
    return ordered


def timeline(changes: Iterable[Change]) -> tuple[Decimal, list[Step], list[Mismatch]]:
    """The quantity held after each day of `changes`: (opening, steps, mismatches).

    Every statement after the first is checked against what the changes before it lead to,
    and the quantity goes on from what it prints.
    """
    ordered = _order_changes(changes)
    quantity = _opening(ordered)
    opening = quantity
    steps: list[Step] = []
    mismatches: list[Mismatch] = []
    for change in ordered:
        if change.kind == _SPLIT:
            quantity = quantity * change.amount / change.per
        elif change.kind == _TRADE:
            quantity += change.amount
        elif change.kind == _TYPED:
            quantity = change.amount
        else:
            if quantity != change.amount:
                mismatches.append(Mismatch(change.day, change.amount, quantity))
            quantity = change.amount
        if steps and steps[-1].day == change.day:
            steps[-1] = Step(change.day, quantity)
        else:
            steps.append(Step(change.day, quantity))
    return opening, steps, mismatches


def _opening(ordered: Sequence[Change]) -> Decimal:
    """What must have been held before the first change for the first statement to be right.

    When no statement prints the holdings, infers opening inventory only when an explicit
    closing trade closes more contracts/shares than were opened since history began.
    """
    first = next((n for n, change in enumerate(ordered) if change.kind in _KNOWN), None)
    if first is None:
        return _inferred_opening(ordered)
    quantity = ordered[first].amount
    for change in reversed(ordered[:first]):
        if change.kind == _SPLIT:
            quantity = quantity * change.per / change.amount
        else:
            quantity -= change.amount
    return quantity


def _inferred_opening(ordered: Sequence[Change]) -> Decimal:
    """Opening quantity implied by explicit closing trades in an unprinted-holdings account."""
    opening = Decimal(0)
    quantity = Decimal(0)
    scale_num = Decimal(1)
    scale_den = Decimal(1)
    for change in ordered:
        if change.kind == _SPLIT:
            quantity = quantity * change.amount / change.per
            scale_num *= change.amount
            scale_den *= change.per
            continue
        if change.effect == "close" and (
            (change.amount > 0 and quantity + change.amount > 0)
            or (change.amount < 0 and quantity + change.amount < 0)
        ):
            opening -= (quantity + change.amount) * scale_den / scale_num
            quantity = Decimal(0)
            continue
        quantity += change.amount
    return opening


def held(
    conn: sqlite3.Connection,
    *,
    owner_id: int | None = None,
    committed: bool = False,
    file_ids: Collection[int] | None = None,
) -> list[Holding]:
    """Every instrument of every account of `owner_id` (or of everyone) over time.

    With `committed`, only what committed statements book or print is read; with `file_ids`,
    only committed statements and `file_ids` are read.
    """
    changes: dict[tuple[int, int], list[Change]] = defaultdict(list)
    trade_scope, trade_args = _scope("t.statement_file_id", committed=committed, file_ids=file_ids)
    for account, instrument, day, quantity, effect in conn.execute(
        "SELECT t.account_id, tr.instrument_id, t.booking_date, tr.quantity, tr.position_effect "
        "FROM trades tr JOIN transactions t ON t.id = tr.transaction_id "
        "JOIN accounts a ON a.id = t.account_id "
        "WHERE a.owner_id = coalesce(?, a.owner_id) " + trade_scope,
        (owner_id, *trade_args),
    ):
        changes[account, instrument].append(
            Change(date.fromisoformat(day), _TRADE, Decimal(quantity), effect=str(effect))
        )
    for account, instrument, day, quantity, fed in conn.execute(
        "SELECT p.account_id, p.instrument_id, p.date, p.quantity, a.source IS NOT NULL "
        "FROM positions p JOIN accounts a ON a.id = p.account_id "
        "WHERE p.source = 'manual' AND a.owner_id = coalesce(?, a.owner_id)",
        (owner_id,),
    ):
        # Typed for one instrument: it says nothing of the account's others. In an account an
        # export feeds, it is a known point the rows must agree with, as a printed one is.
        kind = _PRINTED if fed else _TYPED
        changes[account, instrument].append(
            Change(date.fromisoformat(day), kind, Decimal(quantity))
        )
    printed = _printed(conn, owner_id, committed=committed, file_ids=file_ids)
    for (account, day), quantities in printed.items():
        # A statement that prints its holdings says of everything else that none was held.
        instruments = {i for a, i in changes if a == account} | quantities.keys()
        for instrument in instruments:
            quantity = quantities.get(instrument, Decimal(0))
            if quantity is not None:
                changes[account, instrument].append(Change(day, _PRINTED, quantity))
    splits: dict[int, list[Change]] = defaultdict(list)
    for instrument, day, numerator, denominator in conn.execute(
        "SELECT instrument_id, date, numerator, denominator FROM splits"
    ):
        splits[instrument].append(
            Change(date.fromisoformat(day), _SPLIT, Decimal(numerator), Decimal(denominator))
        )
    option_ids = {
        int(row[0]) for row in conn.execute("SELECT id FROM instruments WHERE type = 'option'")
    }
    starts = _first_days(conn, owner_id, committed=committed, file_ids=file_ids)
    holdings: list[Holding] = []
    for (account, instrument), moves in sorted(changes.items()):
        inst_splits = splits.get(instrument, [])
        opening, steps, mismatches = timeline([*moves, *inst_splits])
        start = starts.get(account)
        is_option = instrument in option_ids
        carried_opening = opening != 0 if is_option else opening > 0
        if carried_opening and start is not None:
            # Held when the account's statements begin: known from their first day, not only
            # from the first trade or the day a statement prints it.
            steps = _from(start, opening, steps)
        anchor = _opening_anchor(moves, inst_splits, start, is_option=is_option)
        holdings.append(
            Holding(account, instrument, opening, tuple(steps), tuple(mismatches), anchor)
        )
    return holdings


def _opening_anchor(
    moves: Sequence[Change],
    inst_splits: Sequence[Change],
    start: date | None,
    *,
    is_option: bool,
) -> OpeningAnchor | None:
    """Pre-history quantity entering a statement-fed account's timeline, ignoring pre-cutoff
    splits so non-terminating split ratios (e.g. 3:2) never corrupt the opening share count."""
    if start is None:
        return None
    cutoff = min((start, *(m.day for m in moves)))
    post_splits = [s for s in inst_splits if s.day >= cutoff]
    qty, _, _ = timeline([*moves, *post_splits])
    if qty != 0 if is_option else qty > 0:
        return OpeningAnchor(cutoff, qty)
    return None


def _from(start: date, opening: Decimal, steps: list[Step]) -> list[Step]:
    """`steps` from `start` on, the first one what was held that day: a split stored for a
    day before the account's statements is in it, not a step of its own before them."""
    before = [step for step in steps if step.day < start]
    after = [step for step in steps if step.day >= start]
    if after and after[0].day == start:
        return after
    return [Step(start, before[-1].quantity if before else opening), *after]


def _first_days(
    conn: sqlite3.Connection,
    owner_id: int | None,
    *,
    committed: bool,
    file_ids: Collection[int] | None = None,
) -> dict[int, date]:
    """account -> the first day its statements cover; none for an account only ever typed."""
    scope, args = _scope("f.id", committed=committed, file_ids=file_ids)
    rows = conn.execute(
        "SELECT s.account_id, min(f.period_start) FROM statement_accounts s "  # noqa: S608  # only fixed SQL and "?" marks are interpolated
        "JOIN statement_files f ON f.id = s.statement_file_id "
        "WHERE f.owner_id = coalesce(?, f.owner_id) " + scope + "GROUP BY s.account_id",
        (owner_id, *args),
    )
    return {int(account): date.fromisoformat(day) for account, day in rows}


def _printed(
    conn: sqlite3.Connection,
    owner_id: int | None,
    *,
    committed: bool,
    file_ids: Collection[int] | None = None,
) -> dict[tuple[int, date], dict[int, Decimal | None]]:
    """(account, day) -> what each statement that prints its holdings says was held.

    The accounts of a statement are those it gives a balance for, and those it says hold
    something. None stands for a quantity that says nothing: it includes shares not yet
    vested.
    """
    printed: dict[tuple[int, date], dict[int, Decimal | None]] = {}
    file_cond, file_args = _scope("f.id", committed=committed, file_ids=file_ids)
    for account, day in conn.execute(
        "SELECT DISTINCT b.account_id, f.period_end FROM statement_files f "  # noqa: S608  # only fixed SQL and "?" marks are interpolated
        "JOIN balances b ON b.statement_file_id = f.id AND b.date = f.period_end "
        "JOIN accounts a ON a.id = b.account_id "
        "WHERE f.holdings = 'printed' AND a.owner_id = coalesce(?, a.owner_id) " + file_cond,
        (owner_id, *file_args),
    ):
        printed[account, date.fromisoformat(day)] = {}
    pos_cond, pos_args = _scope("p.statement_file_id", committed=committed, file_ids=file_ids)
    for account, day, instrument, quantity, unvested in conn.execute(
        "SELECT p.account_id, p.date, p.instrument_id, p.quantity, p.unvested FROM positions p "  # noqa: S608  # only fixed SQL and "?" marks are interpolated
        "JOIN accounts a ON a.id = p.account_id "
        "WHERE p.source = 'statement' AND a.owner_id = coalesce(?, a.owner_id) " + pos_cond,
        (owner_id, *pos_args),
    ):
        known = None if unvested else Decimal(quantity)
        printed.setdefault((account, date.fromisoformat(day)), {})[instrument] = known
    return printed


def check(
    conn: sqlite3.Connection, owner_id: int, *, file_ids: Collection[int] | None = None
) -> list[HoldingsMismatchError]:
    """Where a statement of the owner prints other holdings than the rows before it lead to."""
    accounts = dict(conn.execute("SELECT id, name FROM accounts").fetchall())
    symbols = dict(conn.execute("SELECT id, symbol FROM instruments").fetchall())
    return [
        HoldingsMismatchError(
            accounts[holding.account_id],
            symbols[holding.instrument_id],
            mismatch.day,
            mismatch.printed,
            mismatch.derived,
        )
        for holding in held(conn, owner_id=owner_id, file_ids=file_ids)
        for mismatch in holding.mismatches
    ]
