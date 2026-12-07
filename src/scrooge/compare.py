"""Multi-year cash flow comparison: headline totals, monthly/cumulative pace, income sources,
and spending categories (with subcategories) aligned either to the same YTD cutoff or full
calendar years, computed in a single FX-conversion pass so every figure reconciles verbatim
with Cash Flow Overview (`savings`, `income`, and `spending`).
"""

from __future__ import annotations

import calendar
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from scrooge import analysis, cashflow, income, networth, query, savings, spending
from scrooge.analysis import CENT, Converted
from scrooge.networth import DEFAULT_CURRENCY
from scrooge.storage import store

ALIGNS = ("ytd", "full")
Align = Literal["ytd", "full"]

_ZERO = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class MonthPoint:
    """One calendar month inside a year, with both monthly and cumulative year-to-date figures."""

    month: int  # 1..12
    income: Decimal
    spent: Decimal  # net after paid_back
    saved: Decimal
    cum_income: Decimal
    cum_spent: Decimal
    cum_saved: Decimal


@dataclass(frozen=True, slots=True)
class YearSummary:
    """One calendar year's headline figures, income groups, and monthly pace."""

    year: int
    first: date
    last: date
    months: int
    partial: bool
    totals: savings.Totals
    paid_back: Decimal
    income_groups: dict[str, Decimal]  # every one of `income.GROUPS`, in order
    monthly: tuple[MonthPoint, ...]


@dataclass(frozen=True, slots=True)
class Cell:
    """What one category or source adds up to in a single year."""

    amount: Decimal
    count: int


@dataclass(frozen=True, slots=True)
class IncomeSource:
    """One income leaf across all compared years, grouped under `income.GROUPS`."""

    group: str
    leaf: str
    years: dict[int, Cell]  # every year in `Compare.years`


@dataclass(frozen=True, slots=True)
class SpendingLeaf:
    """One expense subcategory across all compared years."""

    leaf: str
    years: dict[int, Cell]  # every year in `Compare.years`


@dataclass(frozen=True, slots=True)
class SpendingCategory:
    """One top-level expense category across all compared years, with its subcategories."""

    top: str
    years: dict[int, Cell]  # every year in `Compare.years`
    leaves: tuple[SpendingLeaf, ...]


@dataclass(frozen=True, slots=True)
class Compare:
    """Everything the Cash Flow Compare view shows for `owner` (or everyone) in `currency`."""

    currency: str
    align: Align
    default_align: Align
    through: date | None
    cutoff: tuple[int, int] | None  # (month, day) of `through` when history is committed
    years: tuple[YearSummary, ...]
    income_sources: tuple[IncomeSource, ...]
    spending_categories: tuple[SpendingCategory, ...]


def _cent(value: Decimal) -> Decimal:
    return value.quantize(CENT) + Decimal(0)


def _cutoff(year: int, through: date) -> date:
    """The same month/day of `through` in `year`, mapping the last day of February across leap
    and non-leap years (matching `analysis.year_before`)."""
    if through.month == 2 and through.day == calendar.monthrange(through.year, 2)[1]:
        return date(year, 2, calendar.monthrange(year, 2)[1])
    day = min(through.day, calendar.monthrange(year, through.month)[1])
    return date(year, through.month, day)


def _year_spans(earliest: date, through: date, align: Align) -> list[tuple[int, date, date]]:
    """Chronological `(year, first, last)` spans clamped to `[earliest, through]`, skipping years
    that start after the YTD cutoff."""
    spans: list[tuple[int, date, date]] = []
    for year in range(earliest.year, through.year + 1):
        nominal_first = date(year, 1, 1)
        nominal_last = date(year, 12, 31) if align == "full" else _cutoff(year, through)
        first = max(nominal_first, earliest)
        last = min(nominal_last, through)
        if first <= last:
            spans.append((year, first, last))
    return spans


def _monthly_series(rows: Sequence[Converted], first: date, last: date) -> tuple[MonthPoint, ...]:
    """Monthly and exact cumulative YTD income/spent/saved for each calendar month in
    `first..last`."""
    inc_by_month: dict[int, Decimal] = defaultdict(Decimal)
    spent_by_month: dict[int, Decimal] = defaultdict(Decimal)
    for each in rows:
        if income.is_income(each.row):
            inc_by_month[each.day.month] += each.amount
        else:
            spent_by_month[each.day.month] -= each.amount
    points: list[MonthPoint] = []
    running_inc = Decimal(0)
    running_spent = Decimal(0)
    for month_num in range(first.month, last.month + 1):
        raw_inc = inc_by_month[month_num]
        raw_spent = spent_by_month[month_num]
        running_inc += raw_inc
        running_spent += raw_spent
        m_inc = _cent(raw_inc)
        m_spent = _cent(raw_spent)
        c_inc = _cent(running_inc)
        c_spent = _cent(running_spent)
        points.append(
            MonthPoint(
                month=month_num,
                income=m_inc,
                spent=m_spent,
                saved=m_inc - m_spent,
                cum_income=c_inc,
                cum_spent=c_spent,
                cum_saved=c_inc - c_spent,
            )
        )
    return tuple(points)


def _summarize_year(
    year: int,
    first: date,
    last: date,
    rows: Sequence[Converted],
    floor: Decimal,
) -> YearSummary:
    group_sums = dict.fromkeys(income.GROUPS, Decimal(0))
    returned = Decimal(0)
    for each in rows:
        if income.is_income(each.row):
            group_sums[income.group(each.row)] += each.amount
        elif spending.paid_back(each.row):
            returned += each.amount
    partial = first > date(year, 1, 1) or last < date(year, 12, 31)
    return YearSummary(
        year=year,
        first=first,
        last=last,
        months=analysis.months(first, last),
        partial=partial,
        totals=savings.totals(rows, floor),
        paid_back=_cent(returned),
        income_groups={name: _cent(total) for name, total in group_sums.items()},
        monthly=_monthly_series(rows, first, last),
    )


def _cell_map(year_nums: Sequence[int], entries: dict[int, tuple[int, Decimal]]) -> dict[int, Cell]:
    return {
        year: Cell(_cent(entries[year][1]), entries[year][0]) if year in entries else Cell(_ZERO, 0)
        for year in year_nums
    }


def _income_sources(
    by_year: Sequence[tuple[int, Sequence[Converted]]],
    ranks: store.Ranks,
) -> tuple[IncomeSource, ...]:
    sums: dict[tuple[str, str], dict[int, tuple[int, Decimal]]] = defaultdict(dict)
    for year, rows in by_year:
        for each in rows:
            if not income.is_income(each.row):
                continue
            key = (income.group(each.row), each.row.leaf)
            count, total = sums[key].get(year, (0, Decimal(0)))
            sums[key][year] = (count + 1, total + each.amount)
    year_nums = [year for year, _ in by_year]
    sources = [
        IncomeSource(group, leaf, _cell_map(year_nums, entries))
        for (group, leaf), entries in sums.items()
    ]
    sources.sort(
        key=lambda src: (
            income.GROUPS.index(src.group),
            -sum((cell.amount for cell in src.years.values()), Decimal(0)),
            ranks.leaf(src.leaf, cashflow.INCOME),
        )
    )
    return tuple(sources)


def _spending_categories(
    by_year: Sequence[tuple[int, Sequence[Converted]]],
    ranks: store.Ranks,
) -> tuple[SpendingCategory, ...]:
    top_sums: dict[str, dict[int, tuple[int, Decimal]]] = defaultdict(dict)
    leaf_sums: dict[str, dict[str, dict[int, tuple[int, Decimal]]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    for year, rows in by_year:
        for each in rows:
            if not spending.is_expense(each.row):
                continue
            top, leaf = each.row.top, each.row.leaf
            t_count, t_total = top_sums[top].get(year, (0, Decimal(0)))
            top_sums[top][year] = (t_count + 1, t_total - each.amount)
            l_count, l_total = leaf_sums[top][leaf].get(year, (0, Decimal(0)))
            leaf_sums[top][leaf][year] = (l_count + 1, l_total - each.amount)
    year_nums = [year for year, _ in by_year]
    result: list[SpendingCategory] = []
    for top, entries in top_sums.items():
        leaves = [
            SpendingLeaf(leaf, _cell_map(year_nums, leaf_entries))
            for leaf, leaf_entries in leaf_sums[top].items()
        ]
        leaves.sort(
            key=lambda item: (
                -sum((cell.amount for cell in item.years.values()), Decimal(0)),
                ranks.leaf(item.leaf, cashflow.EXPENSES),
            )
        )
        result.append(SpendingCategory(top, _cell_map(year_nums, entries), tuple(leaves)))
    result.sort(
        key=lambda cat: (
            -sum((cell.amount for cell in cat.years.values()), Decimal(0)),
            ranks.top(cat.top, cashflow.EXPENSES),
        )
    )
    return tuple(result)


def run(  # noqa: PLR0913  # owner, currency, alignment, and optional cached inputs
    conn: sqlite3.Connection,
    *,
    owner: str | None = None,
    currency: str = DEFAULT_CURRENCY,
    align: str | None = None,
    counted_rows: Sequence[cashflow.Counted] | None = None,
    market: networth.MarketData | None = None,
) -> Compare:
    """Compare every committed calendar year of `owner` (or everyone) in `currency`, aligned to
    either the same YTD cutoff (`ytd`) or full calendar years (`full`). Defaults to `ytd` when
    the latest committed year is partial and `full` when it ends on December 31."""
    if align is not None and align not in ALIGNS:
        msg = f"{align!r} is not {' or '.join(ALIGNS)}"
        raise ValueError(msg)
    query.check_names(conn, query.Filter(owner=owner))
    through = analysis.through(conn, owner)
    earliest = analysis.since(conn, owner)
    default_align: Align = (
        "full" if through is None or through == date(through.year, 12, 31) else "ytd"
    )
    chosen_align: Align = default_align if align is None else ("ytd" if align == "ytd" else "full")
    cutoff = None if through is None else (through.month, through.day)
    if through is None or earliest is None:
        return Compare(currency, chosen_align, default_align, through, cutoff, (), (), ())

    counted = cashflow.counted(conn, owner) if counted_rows is None else counted_rows
    prepared = analysis.prepare(conn, counted, currency, through, market=market)
    found = prepared.select(savings.counts)
    if not any(each.day <= through for each in found.rows):
        return Compare(currency, chosen_align, default_align, through, cutoff, (), (), ())

    spans = _year_spans(earliest, through, chosen_align)
    if not spans:
        return Compare(currency, chosen_align, default_align, through, cutoff, (), (), ())

    floor_by_day = savings.floors(
        conn, currency, [last for _, _, last in spans], market=prepared.market
    )
    sliced = [(year, first, last, found.between(first, last)) for year, first, last in spans]
    years = tuple(
        _summarize_year(year, first, last, rows, floor_by_day[last])
        for year, first, last, rows in sliced
    )
    by_year = [(year, rows) for year, _, _, rows in sliced]
    ranks = store.category_ranks(conn)
    return Compare(
        currency=currency,
        align=chosen_align,
        default_align=default_align,
        through=through,
        cutoff=cutoff,
        years=years,
        income_sources=_income_sources(by_year, ranks),
        spending_categories=_spending_categories(by_year, ranks),
    )
