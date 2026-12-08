"""Income against expenses, period by period: what the cash-flow page shows.

Only committed months are read. A row counts on the day it really happened, on the side of
its category: `income` is income, `expenses` an expense, so a refund lowers the expenses of its
category. Interest charged (a row of Interest below nothing) is what an account cost: an
expense of Banking, under a leaf of its own, never income lowered (plan decision 52). Buying
and selling securities and the results of trading are neither: they are investing, kept apart
so that a bill bought and repaid does not swamp the rest (decided 2026-10-08). Moves between a
person's own accounts and currency exchanges are never counted; what the two people pay each
other is counted for one person and left out for both together (plan 7.1). Amounts stay in
their own currency: nothing is converted here.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from scrooge import categories, query
from scrooge.extractors.common import month_end
from scrooge.models import Kind
from scrooge.storage import store
from scrooge.storage.money import from_nano

INCOME, EXPENSES, INVESTING = "income", "expenses", "investing"
_SHOWN = (INCOME, INVESTING, EXPENSES)  # the order the sides are shown in
# The leaves, on either side of the taxonomy, that are investing (security principal and trading).
_INVESTING = frozenset({categories.INVESTMENTS, categories.TRADING})
# Account kinds fed by a broker and the Banking leaves that count as investment costs on them
# (matching `costs.py`): withholding tax is an investment cost regardless of account kind.
_BROKERS = frozenset(query.ACCOUNTS["broker"])
_BROKER_COSTS = frozenset({categories.FEES, categories.INTEREST_CHARGED})
# Money that only changes place: stored and listed, never income or an expense.
_NOT_COUNTED = (Kind.TRANSFER, Kind.FX, Kind.INTERNAL)
_KINDS = {kind.value: kind for kind in Kind}


class Grouping(StrEnum):
    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"
    YEAR = "year"


@dataclass(frozen=True, slots=True)
class Line:
    """What one top-level category adds up to in one period and one currency."""

    period: str
    currency: str
    side: str  # INCOME, EXPENSES or INVESTING
    category: str
    count: int
    total: Decimal  # signed: expenses are negative


@dataclass(frozen=True, slots=True)
class Balance:
    """One period in one currency. `expenses` is negative, as stored."""

    period: str
    currency: str
    income: Decimal
    expenses: Decimal
    investing: Decimal  # what went into securities (negative) or came back out of them

    @property
    def net(self) -> Decimal:
        """Income less expenses: what was left to save or invest."""
        return self.income + self.expenses


@dataclass(frozen=True, slots=True)
class CashFlow:
    # By period, currency, side (income first) and category, in the taxonomy's order.
    lines: tuple[Line, ...]
    balances: tuple[Balance, ...]  # by period and currency; periods without rows are absent
    totals: tuple[Line, ...]  # the lines of the whole range: their period is ""


def period(day: date, grouping: Grouping) -> str:
    """`2025-W18`, `2025-05`, `2025-Q2` or `2025`. A week belongs to its ISO year."""
    if grouping is Grouping.WEEK:
        year, week, _ = day.isocalendar()
        return f"{year}-W{week:02}"
    if grouping is Grouping.MONTH:
        return f"{day:%Y-%m}"
    if grouping is Grouping.QUARTER:
        return f"{day.year}-Q{(day.month + 2) // 3}"
    return f"{day.year}"


def days(name: str) -> tuple[date, date]:
    """The first and last day of a period named by `period`."""
    year, _, part = name.partition("-")
    if part.startswith("W"):
        return (
            date.fromisocalendar(int(year), int(part[1:]), 1),
            date.fromisocalendar(int(year), int(part[1:]), 7),
        )
    if part.startswith("Q"):
        last = int(part[1:]) * 3
        return date(int(year), last - 2, 1), month_end(date(int(year), last, 1))
    return query.span(name)


@dataclass(frozen=True, slots=True)
class Counted:
    """A row the cash-flow page counts: neither a move between one's own accounts nor an
    exchange. `side` is that of its category, `top` the top-level category of its leaf; for
    interest charged (`categories.charged`) an expense, of Banking, leaf `INTEREST_CHARGED`."""

    day: date
    owner: str
    account: str
    kind: Kind
    currency: str
    side: str  # INCOME or EXPENSES
    top: str
    leaf: str
    amount_nano: int  # signed, in `currency`
    counterparty: str
    counterparty_owner: str | None  # the other person, when they are the counterparty
    id: str  # of the transaction: the transactions page lists the rows a figure adds up
    account_kind: str = ""  # accounts.kind (e.g. "bank", "broker_cash")

    @property
    def investing(self) -> bool:
        return self.leaf in _INVESTING

    @property
    def investment_cost(self) -> bool:
        """Whether this row is a cost of investing (`costs.py`): tax withheld from investment
        payouts (on any account), or fees / debit interest charged on a broker account. Like
        trading P&L, these reduce net investment income rather than counting as living spending."""
        if self.leaf == categories.WITHHOLDING_TAX:
            return True
        return self.leaf in _BROKER_COSTS and self.account_kind in _BROKERS


def counted(
    conn: sqlite3.Connection,
    owner: str | None = None,
    *,
    known_owners: Collection[str] = (),
) -> list[Counted]:
    """Every committed row of `owner` (of everyone) that counts, oldest first. For everyone,
    what the two paid each other is left out; for one person it is there, and marked."""
    query.check_names(conn, query.Filter(owner=owner), known_owners=known_owners)
    kinds = {
        (str(whose), str(name)): str(kind)
        for whose, name, kind in conn.execute(
            "SELECT o.name, a.name, a.kind FROM accounts a JOIN owners o ON o.id = a.owner_id"
        )
    }
    found = conn.execute(
        "SELECT date, owner, account, kind, currency, category_side, "  # noqa: S608  # only "?" marks are interpolated
        "coalesce(category_parent, category), category, amount_nano, counterparty, "
        f"counterparty_owner, id FROM committed_transactions "
        f"WHERE kind NOT IN ({store.marks(len(_NOT_COUNTED))}) AND category_side <> 'transfer' "
        # One person: their rows. Everyone: all but what the two paid each other.
        "AND CASE WHEN ? IS NULL THEN counterparty_owner IS NULL ELSE owner = ? END "
        "ORDER BY date, id",
        (*(kind.value for kind in _NOT_COUNTED), owner, owner),
    ).fetchall()
    seen_days: dict[str, date] = {}
    counted_rows: list[Counted] = []
    for r in found:
        d_str = str(r[0])
        day = seen_days.get(d_str)
        if day is None:
            day = date.fromisoformat(d_str)
            seen_days[d_str] = day
        side, top, leaf, nano = r[5], r[6], r[7], r[8]
        if categories.charged(leaf, nano):
            side, top, leaf = EXPENSES, categories.GROUP_BANKING, categories.INTEREST_CHARGED
        counted_rows.append(
            Counted(
                day,
                r[1],
                r[2],
                _KINDS[r[3]],
                r[4],
                side,
                top,
                leaf,
                nano,
                r[9],
                r[10],
                r[11],
                kinds.get((str(r[1]), str(r[2])), ""),
            )
        )
    return counted_rows


def run(  # noqa: PLR0913  # the range, whose, how grouped, and optional pre-read rows
    conn: sqlite3.Connection,
    *,
    first: date | None = None,
    last: date | None = None,
    owner: str | None = None,
    grouping: Grouping = Grouping.MONTH,
    rows: Sequence[Counted] | None = None,
) -> CashFlow:
    """Income and expenses from `first` to `last`, both included, of `owner` or of everyone."""
    sums: dict[tuple[str, str, str, str], tuple[int, int]] = {}
    for row in counted(conn, owner) if rows is None else rows:
        if (first and row.day < first) or (last and row.day > last):
            continue
        # Investing is named by the leaf, which is the same whether money went in or came out.
        # Investment costs (withholding tax, broker fees and broker debit interest) reduce income.
        if row.investing:
            where, category = INVESTING, row.leaf
        elif row.investment_cost:
            where, category = INCOME, row.leaf
        else:
            where, category = row.side, row.top
        for name in (period(row.day, grouping), ""):
            key = (name, row.currency, where, category)
            count, total = sums.get(key, (0, 0))
            sums[key] = (count + 1, total + row.amount_nano)
    ranks = store.category_ranks(conn)

    def placed(key: tuple[str, str, str, str]) -> tuple[str, str, int, int]:
        name, currency, where, category = key
        if where == INVESTING:  # a leaf, of the expenses first: where the taxonomy puts it
            return name, currency, _SHOWN.index(where), ranks.leaf(category, EXPENSES, INCOME)
        if where == INCOME:
            return name, currency, _SHOWN.index(where), ranks.leaf(category, INCOME, EXPENSES)
        return name, currency, _SHOWN.index(where), ranks.top(category, where)

    every = [Line(*key, sums[key][0], from_nano(sums[key][1])) for key in sorted(sums, key=placed)]
    lines = tuple(line for line in every if line.period)
    sides: dict[tuple[str, str], dict[str, Decimal]] = {}
    for line in lines:
        totals = sides.setdefault((line.period, line.currency), {})
        totals[line.side] = totals.get(line.side, Decimal(0)) + line.total
    balances = tuple(
        Balance(*key, *(totals.get(side, Decimal(0)) for side in (INCOME, EXPENSES, INVESTING)))
        for key, totals in sides.items()
    )
    return CashFlow(lines, balances, tuple(line for line in every if not line.period))
