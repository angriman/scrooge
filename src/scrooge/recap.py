"""One month at a glance, for the first page: how net worth moved over it, and why.

Net worth on the eve of the month and on its last day (the last day there is, while the
month is not over); what came in and what was spent, as `savings` counts them (income less
spending is what was saved); and the rest of the move, `other`: what markets did to what is
held, and whatever moved net worth without being income or spending on a statement, such as
a pension fund's contributions taken from the salary before it is paid, or exchange rates.
What accounts brought into view when they first counted within the month (`arrived`,
`networth.NetWorth.arrivals`) is apart: it was neither earned nor made.
Spending is by category, each against its usual month (`spending`: the median month of the
twelve before).

Which month: the one asked for, else the last month every monthly account's statements
cover (`months.covered`, a broker's currencies as one account: `together`), so that a month
still missing a statement is not shown as if it were complete. Nothing here is stored and
nothing here writes.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from scrooge import (
    analysis,
    cashflow,
    income,
    months,
    networth,
    savings,
    spending,
    together,
    typed,
)
from scrooge.cashflow import Grouping
from scrooge.extractors.common import month_end

_TENTH = Decimal("0.1")


@dataclass(frozen=True, slots=True)
class Category:
    """What was spent in one top-level category in the month, and in its usual month."""

    name: str
    spent: Decimal
    usual: Decimal | None  # None: no month before it to compare with

    @property
    def against_usual(self) -> Decimal | None:
        """How much more (less, when negative) was spent than usual, in percent of the usual
        month; None when nothing is usually spent there."""
        if not self.usual or self.usual <= 0:
            return None
        return ((self.spent - self.usual) * 100 / self.usual).quantize(_TENTH)


@dataclass(frozen=True, slots=True)
class Recap:
    currency: str
    month: date  # its first day
    last: date  # its last day, or the last day there is while it is not over
    before: Decimal | None  # net worth on `before_day`; None: before the history
    after: Decimal  # net worth on `last`
    income: Decimal
    work: Decimal  # the income from work, the salary
    spent: Decimal  # money out, less what came back
    arrived: Decimal  # what accounts held on the day they first counted, within the month
    rate: Decimal | None  # what was saved, as a part of income; None below savings.FLOOR
    rate_year: Decimal | None  # the same, over the twelve months ending with the month
    rate_salary: Decimal | None  # what was saved, as a part of the salary; None below savings.FLOOR
    rate_salary_year: Decimal | None  # the same, over the twelve months ending with the month
    categories: tuple[Category, ...]  # the largest first
    missing: tuple[months.Coverage, ...]  # monthly accounts whose statements end before `last`
    earlier: date | None  # the month before, when the history reaches it (None for YTD)
    later: date | None  # the month after, when there is one (None for YTD)
    ytd: bool = False  # True for year-to-date recap instead of a single month
    months: int = 1  # calendar months covered (1 for a month; 1..12 for YTD)
    before_day: date | None = None  # eve of the period, or first day of history in mid-year YTD
    first_month: date | None = None  # earliest selectable month in this scope (its first day)
    last_month: date | None = None  # latest selectable month in this scope (its first day)

    @property
    def over(self) -> bool:
        """Whether the period's ending month has ended: until then, its figures are so far."""
        return self.last == month_end(self.last)

    @property
    def saved(self) -> Decimal:
        return self.income - self.spent

    @property
    def moved(self) -> Decimal | None:
        """How much net worth moved over the month; None when the history starts within it."""
        return None if self.before is None else self.after - self.before

    @property
    def other(self) -> Decimal | None:
        """What moved net worth besides what was saved and what arrived: markets, and what is
        not income or spending on a statement."""
        moved = self.moved
        return None if moved is None else moved - self.saved - self.arrived


def _previous(month: date) -> date:
    return (month - timedelta(days=1)).replace(day=1)


def _next(month: date) -> date:
    return month_end(month) + timedelta(days=1)


def _complete(covered: date | None, first: date, latest: date) -> date:
    """The last month every monthly account covers to its end; `latest` when none does."""
    if covered is None:
        return latest
    month = covered.replace(day=1)
    complete = month if covered == month_end(month) else _previous(month)
    return complete if complete >= first else latest


def _latest_day(
    conn: sqlite3.Connection,
    owner: str | None,
    lines: Sequence[months.Coverage],
    fallback: date,
) -> date:
    """The latest day covered by committed statements or typed figures; `fallback` if none."""
    days = [line.committed for line in lines if line.committed is not None]
    days.extend(figure.day for figures in typed.figures(conn, owner).values() for figure in figures)
    return min(max(days, default=fallback), fallback)


def _missing(lines: Sequence[months.Coverage], last: date) -> tuple[months.Coverage, ...]:
    """Monthly accounts whose statements end before `last` and before closure."""
    return tuple(
        line
        for line in lines
        if months.monthly(line)
        and line.committed
        and line.committed < last
        and (line.closed is None or line.committed < line.closed)
    )


def _categories(spent: spending.Spending, month_count: int) -> tuple[Category, ...]:
    """Spending categories with usual scaled to `month_count` calendar months."""
    return tuple(
        Category(
            category.name,
            category.spent,
            None if category.usual is None else category.usual * month_count,
        )
        for category in spent.categories
    )


def _on(worth: networth.NetWorth, day: date) -> Decimal | None:
    """Net worth on `day`; None before the history starts."""
    index = (day - worth.days[0]).days
    return worth.total[index] if index >= 0 else None


def run(
    conn: sqlite3.Connection,
    *,
    owner: str | None = None,
    currency: str = networth.DEFAULT_CURRENCY,
    month: date | None = None,
    ytd: bool = False,
) -> Recap | None:
    """The month of `month` (any day of it), else the last complete one (or year-to-date when
    `ytd` is true), for `owner` or for everyone, in `currency`; None when nothing is committed.
    A month outside the history is the nearest one in it."""
    worth = networth.run(conn, owner=owner, currency=currency)
    return from_worth(conn, worth, owner=owner, month=month, ytd=ytd)


def from_worth(  # noqa: PLR0913  # connection, net worth, owner/period, and optional cached inputs
    conn: sqlite3.Connection,
    worth: networth.NetWorth,
    *,
    owner: str | None = None,
    month: date | None = None,
    ytd: bool = False,
    counted_rows: Sequence[cashflow.Counted] | None = None,
    market: networth.MarketData | None = None,
) -> Recap | None:
    """`run` reusing an already-computed `worth` (`worth.currency` sets the currency)."""
    currency = worth.currency
    if not worth.days:
        return None
    lines = together.lines(conn, owner)
    first = worth.days[0].replace(day=1)
    latest = max(first, _latest_day(conn, owner, lines, worth.days[-1]).replace(day=1))
    if ytd:
        shown = date(latest.year, 1, 1)
        last = min(month_end(latest), worth.days[-1])
        earlier = later = None
    else:
        earliest = analysis.since(conn, owner) or first
        asked = (
            month.replace(day=1) if month else _complete(months.covered(lines), earliest, latest)
        )
        shown = min(max(asked, first), latest)
        last = min(month_end(shown), worth.days[-1])
        earlier = _previous(shown) if shown > first else None
        later = _next(shown) if shown < latest else None
    month_count = analysis.months(shown, last)
    counted = cashflow.counted(conn, owner) if counted_rows is None else counted_rows
    relevant = [row for row in counted if income.is_income(row) or spending.is_spent(row)]
    prepared = analysis.prepare(
        conn, relevant, currency, analysis.through(conn, owner), market=market
    )
    saved = savings.run(
        conn,
        first=shown,
        last=last,
        owner=owner,
        grouping=Grouping.MONTH,
        currency=currency,
        prepared=prepared,
    )
    spent = spending.run(
        conn,
        first=shown,
        last=last,
        owner=owner,
        grouping=Grouping.MONTH,
        currency=currency,
        prepared=prepared,
    )
    totals = saved.totals or savings.Totals(Decimal(0), Decimal(0), Decimal(0))
    eve = shown - timedelta(days=1)
    before = _on(worth, eve)
    before_day: date | None = eve if before is not None else None
    if ytd and before is None:
        # History starts within the current year (even on Jan 1 without prior-year Dec 31):
        # start the YTD bridge from the first recorded day so the waterfall still reconciles
        # (`worth.arrived[0]` is 0, and later arrivals within the year remain in `arrived`).
        before_day = worth.days[0]
        before = worth.total[0]
    return Recap(
        currency=currency,
        month=shown,
        last=last,
        before=before,
        after=worth.total[(last - worth.days[0]).days],
        income=totals.income,
        work=totals.work,
        spent=totals.spent,
        arrived=sum(
            worth.arrived[max(0, (shown - worth.days[0]).days) : (last - worth.days[0]).days + 1],
            Decimal(0),
        ),
        rate=totals.rate,
        rate_year=saved.periods[-1].rate if saved.periods else None,
        rate_salary=totals.rate_salary,
        rate_salary_year=saved.periods[-1].rate_salary if saved.periods else None,
        categories=_categories(spent, month_count),
        missing=_missing(lines, last),
        earlier=earlier,
        later=later,
        ytd=ytd,
        months=month_count,
        before_day=before_day,
        first_month=first,
        last_month=latest,
    )
