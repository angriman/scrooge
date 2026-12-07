"""What was saved: income less what was spent, the savings rate, and the analysis page's
headline figures (plan decision 34).

Income is the income view's, spending the spending view's: in one person's view what the
other person paid lowers what was spent, so that the two people's savings add up to the
family's. What a pension fund takes from the salary before it is paid is not seen: salary
is counted as it arrives.

The savings rate of a period is that of the twelve months ending with it, on the same terms
as the employer's share of income. Beside the rate on income there is the rate on salary,
cash salary alone (excluding RSU / stock vesting): what was saved as a part of cash salary. A
period where next to nothing came in (less than `FLOOR` francs, converted into the currency
asked for) has no rate: dividing a month's spending by a few francs of interest gives thousands
of percent.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from scrooge import analysis, categories, income, networth, spending
from scrooge.analysis import CENT, Converted
from scrooge.cashflow import Counted, Grouping
from scrooge.networth import BASE, DEFAULT_CURRENCY, rates_on

# Below this many francs coming in, saved ÷ income says nothing: a few francs of interest
# against a month's spending turns into thousands of percent. In francs, the currency every
# rate is stored against, converted into the currency asked for so that the same periods have
# a rate whatever the currency. Without a rate for that currency, 100 of it.
FLOOR = Decimal(100)


@dataclass(frozen=True, slots=True)
class Totals:
    income: Decimal
    spent: Decimal  # money out, less what came back
    work: Decimal  # cash salary (excluding RSU / stock vesting)
    floor: Decimal = FLOOR  # least income (or salary) for a rate; in the same currency

    @property
    def saved(self) -> Decimal:
        return self.income - self.spent

    @property
    def rate(self) -> Decimal | None:
        """What was saved, as a part of income; None when less than `floor` came in."""
        return analysis.share(self.saved, self.income) if self.income >= self.floor else None

    @property
    def rate_salary(self) -> Decimal | None:
        """What was saved, as a part of cash salary (excluding RSU / stock vesting); None when
        less than `floor` came from salary."""
        return analysis.share(self.saved, self.work) if self.work >= self.floor else None

    @property
    def from_work(self) -> Decimal | None:
        return analysis.share(self.work, self.income)


@dataclass(frozen=True, slots=True)
class Period:
    name: str
    first: date
    last: date
    totals: Totals
    rate: Decimal | None  # the savings rate of the twelve months ending with it
    rate_salary: Decimal | None  # the same, on the salary of those twelve months


@dataclass(frozen=True, slots=True)
class Savings:
    currency: str
    first: date | None  # the range shown; None: nothing to show
    last: date | None
    totals: Totals | None  # of the range
    year_before: Totals | None  # of the same range a year earlier, when it is known
    periods: tuple[Period, ...]
    through: date | None


def counts(row: Counted) -> bool:
    """Whether `row` is counted toward income or spending."""
    return income.is_income(row) or spending.is_spent(row)


def totals(rows: Sequence[Converted], floor: Decimal = FLOOR) -> Totals:
    """Income, net spending (after paid back), and cash salary over `rows`."""
    earned = spent = work = Decimal(0)
    for each in rows:
        if income.is_income(each.row):
            earned += each.amount
            if each.row.leaf == categories.SALARY:
                work += each.amount
        else:
            spent -= each.amount
    return Totals(earned.quantize(CENT), spent.quantize(CENT), work.quantize(CENT), floor)


def floors(
    conn: sqlite3.Connection,
    currency: str,
    days: Sequence[date],
    *,
    market: networth.MarketData | None = None,
) -> dict[date, Decimal]:
    """`FLOOR` francs in `currency` on each day; `FLOOR` of `currency` without a rate."""
    unique = sorted(set(days))
    if currency == BASE:
        return dict.fromkeys(unique, FLOOR)
    francs = rates_on(conn, unique, market=market).get(currency)
    if not francs:
        return dict.fromkeys(unique, FLOOR)
    return {day: (FLOOR / rate).quantize(CENT) for day, rate in zip(unique, francs, strict=True)}


def run(  # noqa: PLR0913  # the range, whose, how grouped, in what
    conn: sqlite3.Connection,
    *,
    first: date | None = None,
    last: date | None = None,
    owner: str | None = None,
    grouping: Grouping = Grouping.MONTH,
    currency: str = DEFAULT_CURRENCY,
    prepared: analysis.Prepared | None = None,
) -> Savings:
    """What was earned, spent and saved from `first` to `last`, both included, by `owner`
    or by everyone, in `currency`, ranges filled in as for income."""
    found = (
        analysis.rows(conn, owner, currency, counts)
        if prepared is None
        else prepared.select(counts)
    )
    span = found.span(first, last)
    if span is None:
        return Savings(currency, None, None, None, None, (), found.through)
    grouped = list(found.by_period(span, grouping))
    windows = [analysis.window(span, days) for _, days, _ in grouped]
    before = span.year_before()
    days = [
        span.end,
        *(min(days[1], span.end) for _, days, _ in grouped),
        *(window[1] for window in windows if window is not None),
        *(() if before is None else (before[1],)),
    ]
    floor = floors(conn, currency, days, market=None if prepared is None else prepared.market)
    periods = []
    for (name, period_days, inside), window in zip(grouped, windows, strict=True):
        year = None if window is None else totals(found.between(*window), floor[window[1]])
        periods.append(
            Period(
                name,
                *period_days,
                totals(inside, floor[min(period_days[1], span.end)]),
                None if year is None else year.rate,
                None if year is None else year.rate_salary,
            )
        )
    return Savings(
        currency,
        span.start,
        span.end,
        totals(found.between(span.start, span.end), floor[span.end]),
        None if before is None else totals(found.between(*before), floor[before[1]]),
        tuple(periods),
        span.through,
    )
