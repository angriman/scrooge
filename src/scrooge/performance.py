"""What the investments returned over a range, and how much of their change was money put in:
the performance view of the investments page.

**The portfolio** is the investment accounts: every broker's account (IBKR, Tastytrade, the
stock-plan accounts at Morgan Stanley and Schwab) and every other account that holds
securities, each with its cash. The pension funds (Pillar 3a at Finpension, a second-pillar
fund) are left out, and so is the card. The accounts of one person at one broker that differ
only by their currency (`IBKR CHF`, `IBKR USD`) are one account here, `IBKR`: an exchange
moves money between them and is no money put in. What an account is worth each day is what
net worth counts for it (`networth.value`): its cash and what it holds at the day's close.

**Money put in or taken out** (the external flows) is what moved into or out of those accounts
from outside them, on the day it was booked, as net worth books it:

- a row of kind `transfer`: a deposit, a withdrawal, a move between a person's own accounts,
  the proceeds a stock plan pays out;
- a row of kind `income` or `expense` outside the investing categories (`Investments`,
  `Trading`): shares a plan vests as salary, a referral bonus, a bill paid from the account.
  A bill's principal repaid is investing, and stays inside;
- shares moved in or out in kind (from another broker, a plan's shares withdrawn to IBKR):
  what they are worth at the close they are valued at that day, or what the statement says
  they were worth when no close is known. Shares in transit to another account of the person
  leave on the day they arrive, as net worth counts them;
- what an account brings when it comes into view: the cash its first statement opens with,
  and the shares held when its history starts (`networth.Series.arrival`). It was not earned
  over the range.

Everything else is part of the return: dividends, interest, fees and commissions, tax
withheld, the results of trading, securities bought and sold and exchanges inside an account,
and every change of a price.

Everything is converted into the currency asked for at the rate of each day: what the
accounts are worth, and each flow at the rate of its own day. So a move of the exchange rates
is part of the return in that currency: shares in dollars that stand still have returned
something in francs when the dollar rose. An account with anything in a currency no rate is
stored for is left out, and said to be, rather than leaving the page empty.

**The time-weighted return** links the return of every day of the range. Cash that comes in
on a day comes at its start and earns that day. What goes out goes at its end and earned that
day first, and so does what comes in valued at the day's close (shares moved in in kind, the
shares an account brings when it comes into view): it was worth that at the end of the day,
and made nothing on it for the account. The day returns its worth at the end, less what came
at its end, over its worth the day before with what came at its start. Flows within a day are
netted first, so money moved between two accounts counted together on one day moves nothing.
It measures the investments, not when money went in. A day before any money is put in, or that
starts with less than 100 francs invested (`FLOOR`, in the currency asked for at the day's
rate, so that every currency leaves out the same days), or that ends with less than nothing,
is no day of return (`time_weighted`); the day the return is measured from is said when it is
not the range's first.

**The money-weighted return** is the rate at which the value the range starts with and every
flow, dated as above, grow into the value it ends with (an internal rate of return of dated
flows, XIRR): it measures what the money put in earned, when it was put in. Over a range of a
year or more it is a rate a year; over a shorter one it is the rate over the range, as a rate
a year would make a few good weeks look like a fortune. **The gain** is the value at the end
less that at the start and less the money put in. Nothing here is stored and nothing here
writes.
"""

from __future__ import annotations

import json
import math
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from scrooge import benchmark, networth
from scrooge.cashflow import _INVESTING
from scrooge.networth import CARD, PENSION, PILLAR2, MissingRateError, Series, convert, rates_on
from scrooge.storage.money import from_nano
from scrooge.storage.store import committed_or_typed, marks

RANGES = ("1m", "6m", "ytd", "1y", "all")  # shared named ranges across the app
DEFAULT_RANGE = "ytd"
# How many days before the last day a range starts from, as the overview counts them.
_BACK = {"1m": 30, "6m": 183, "1y": 365}


def is_year(value: str) -> bool:
    """Whether `value` is a four-digit calendar year like `'2025'`."""
    return len(value) == 4 and value.isascii() and value.isdecimal() and int(value) >= 1000


def is_range(value: str) -> bool:
    """Whether `value` is a named range (`RANGES`) or a four-digit calendar year."""
    return value in RANGES or is_year(value)


WEEKLY_AFTER = 400  # days: a longer range is drawn one point a week
_BROKERS = ("broker_cash", "broker_securities")  # the kinds of account a broker feeds
_LEFT_OUT = frozenset({PENSION, PILLAR2, CARD})  # an account with these is no investment
_CENT = Decimal("0.01")
# Below this many francs invested a day has nothing to return on: a few francs left in an
# emptied account that a late dividend doubles say nothing of the investments. In francs, the
# currency every rate is stored against, converted at each day's rate into the one asked for:
# the same days count whatever the currency. Without a rate for that currency, 100 of it.
FLOOR = Decimal(100)
_ONE_DAY = timedelta(days=1)
_YEAR = 365  # days: a range at least this long has its money-weighted return a year
# The rates a money-weighted return is looked for between: from all but everything lost up to
# a billion times what was put in; beyond these there is none to give.
_LOWEST, _HIGHEST = -0.999999, 1e9


@dataclass(frozen=True, slots=True)
class Measured:
    """What one account, or several together, did over a range, in one currency."""

    start: Decimal  # worth at the end of the day before the range
    end: Decimal  # worth at the end of its last day
    net_flows: Decimal  # money put in, less what was taken out
    twr: Decimal | None  # time-weighted, in percent over the range; None: nothing was invested
    mwr: Decimal | None  # money-weighted, in percent; None: there is no such rate
    a_year: bool = False  # `mwr` is a rate a year (a range of a year or more), else over it
    # The first day the time-weighted return counts, when it is after the range's first day;
    # None: it counts from the first day, or not at all.
    since: date | None = None

    @property
    def gain(self) -> Decimal:
        """What the investments made: the change that is not money put in or taken out."""
        return self.end - self.start - self.net_flows


@dataclass(frozen=True, slots=True)
class Point:
    """One day of the chart: worth, money put in, and cumulative time-weighted returns."""

    day: date
    value: Decimal
    invested: Decimal  # the value at the start of the range and the net flows since
    benchmarks: tuple[Decimal, ...] = ()  # the line of each of `Performance.benchmarks`
    twr: Decimal | None = None  # cumulative TWR in percent; None before start
    benchmark_returns: tuple[Decimal | None, ...] = ()  # cumulative TWR % of each benchmark


@dataclass(frozen=True, slots=True)
class Holder:
    """An investment account as a person thinks of it: one broker's accounts in every
    currency together."""

    owner: str
    name: str
    accounts: tuple[str, ...]  # the accounts it is made of, as stored
    measured: Measured


@dataclass(frozen=True, slots=True)
class Performance:
    currency: str
    range: str  # one of RANGES or a calendar year
    first: date | None  # the first day of the range; None: no investment account or no overlap
    last: date | None
    totals: Measured | None
    points: tuple[Point, ...]  # from the day before the range, oldest first; weekly if long
    holders: tuple[Holder, ...]  # by owner, then the largest at the end first
    missing: tuple[str, ...] = ()  # why accounts were left out: a currency without a rate
    left_out: tuple[str, ...] = ()  # those accounts, named with their owner
    benchmarks: tuple[benchmark.Benchmark, ...] = ()  # what holding each returned instead
    unbenchmarked: tuple[str, ...] = ()  # why a benchmark asked for is left out
    missing_benchmarks: tuple[str, ...] = ()  # symbols of benchmarks asked for and left out
    available_baselines: tuple[benchmark.BaselineSpec, ...] = benchmark.PRESETS
    history_first: date | None = None  # full investment history start, even when range has none
    history_last: date | None = None  # full investment history end, even when range has none


# ---------------------------------------------------------------------------- rates of return


def _link_returns(
    values: Sequence[Decimal],
    flows: Sequence[Decimal],
    *,
    late: Sequence[Decimal] = (),
    floor: Sequence[Decimal] = (),
) -> tuple[Decimal, int, tuple[Decimal | None, ...], tuple[Decimal, ...]]:
    put_in, started = values[0], values[0] > 0
    grown, since = Decimal(1), 0
    series: list[Decimal | None] = [None] * len(values)
    weights = [Decimal(0)] * len(values)
    for day in range(1, len(values)):
        flow = flows[day]
        at_close = late[day] if late else Decimal(0)
        put_in += flow
        started = started or put_in > 0
        cash = flow - at_close
        invested = values[day - 1] + max(cash, Decimal(0))
        if started and invested >= (floor[day] if floor else FLOOR) and values[day] >= 0:
            weights[day] = grown / invested
            grown *= (values[day] - min(cash, Decimal(0)) - at_close) / invested
            if not since:
                since = day
                series[day - 1] = Decimal("0.00")
        if since:
            series[day] = _percent(grown - 1)
    return grown - 1, since, tuple(series), tuple(weights)


def time_weighted(
    values: Sequence[Decimal],
    flows: Sequence[Decimal],
    *,
    late: Sequence[Decimal] = (),
    floor: Sequence[Decimal] = (),
) -> tuple[Decimal, int] | None:
    """The return over the days of `values`, linked day by day, as a fraction, and the first
    day it counts.

    `values[0]` is the worth before the first day; `values[n]` is the worth at the end of day
    n and `flows[n]` the money that day put in, less what it took out (`flows[0]` is not read).
    `late[n]` is the part of `flows[n]` valued at the day's close (none when it is empty): it
    comes at the end of the day. Of the rest, what comes in comes at the start of the day and
    what goes out at its end. `floor[n]` is the least day n must start with (`FLOOR` each day
    when it is empty).

    Some days are left out, as no day of return. Those before any money is put in (the start
    value and the flows so far add up to nothing): what an account makes before the deposit
    that pays for it (a bill bought first, an export that reaches back only so far) is made on
    money the history does not show. A day that starts with less than its floor: there is next
    to nothing to return on. A day that ends with less than nothing: losing more than was
    invested says that money put in is missing, not what was returned. None when every day is
    left out.
    """
    returned, since, _, _ = _link_returns(values, flows, late=late, floor=floor)
    return (returned, since) if since else None


def time_weighted_series(
    values: Sequence[Decimal],
    flows: Sequence[Decimal],
    *,
    late: Sequence[Decimal] = (),
    floor: Sequence[Decimal] = (),
) -> tuple[Decimal | None, ...]:
    """Cumulative time-weighted return in percent on each day of `values`, linked identically to
    `time_weighted`: None before `since - 1`, `0.00` at `since - 1`, and carried forward across
    any later skipped day."""
    _, _, series, _ = _link_returns(values, flows, late=late, floor=floor)
    return series


def contribution_weights(
    values: Sequence[Decimal],
    flows: Sequence[Decimal],
    *,
    late: Sequence[Decimal] = (),
    floor: Sequence[Decimal] = (),
) -> tuple[Decimal, ...]:
    """What a unit of gain on each day of `values` adds to the return linked as in
    `time_weighted`, as a fraction: the growth before the day over the money the day starts
    with, and nothing on a day left out.

    The gains of the parts of `values` on a day, each times that day's weight and added up
    over the days, are what each part contributed to the return: together they make all of it.
    """
    return _link_returns(values, flows, late=late, floor=floor)[3]


def contributions(gains: Sequence[Decimal], weights: Sequence[Decimal]) -> list[Decimal]:
    """Cumulative contribution in percent, day by day, of a part whose cumulative gain is
    `gains`, unrounded: each day's gain times its weight from `contribution_weights`."""
    running = Decimal(0)
    added = [running]
    for day in range(1, len(gains)):
        running += (gains[day] - gains[day - 1]) * weights[day] * 100
        added.append(running)
    return added


def twr_and_series(
    values: Sequence[Decimal],
    flows: Sequence[Decimal],
    first: date,
    *,
    late: Sequence[Decimal] = (),
    floor: Sequence[Decimal] = (),
) -> tuple[Decimal | None, date | None, tuple[Decimal | None, ...]]:
    """Return `(twr, since, series)` from a single `_link_returns` pass."""
    returned, since_idx, series, _ = _link_returns(values, flows, late=late, floor=floor)
    if not since_idx:
        return None, None, series
    since_day = first + timedelta(days=since_idx - 1) if since_idx > 1 else None
    return _percent(returned), since_day, series


def money_weighted(dated: Sequence[tuple[int, Decimal]], period: int = _YEAR) -> Decimal | None:
    """The rate over `period` days at which `dated`, amounts on days counted from the first,
    add up to nothing: what goes in is negative, what comes out positive. None when there is
    no such rate between all lost and a billion times over, or nothing ever moves.

    Found by halving the interval it lies in, which always converges once it is bracketed.
    """
    flows = [(days / period, float(amount)) for days, amount in dated if amount]
    if not flows or max(periods for periods, _ in flows) <= 0:
        return None

    def worth(rate: float) -> float:
        grown = math.log1p(rate)
        return sum(amount * math.exp(-periods * grown) for periods, amount in flows)

    low, high = _LOWEST, 1.0
    while worth(low) * worth(high) > 0:
        if high >= _HIGHEST:
            return None
        high = min(high * 10, _HIGHEST)
    at_low = worth(low)
    for _ in range(200):
        middle = (low + high) / 2
        at_middle = worth(middle)
        if at_middle == 0 or high - low < 1e-12:
            break
        if (at_middle > 0) == (at_low > 0):
            low, at_low = middle, at_middle
        else:
            high = middle
    return Decimal(repr((low + high) / 2))


def measure(
    values: Sequence[Decimal],
    flows: Sequence[Decimal],
    first: date,
    *,
    late: Sequence[Decimal] = (),
    floor: Sequence[Decimal] = (),
) -> Measured:
    """Start, end, money put in, and both returns of `values` and `flows`, read as for
    `time_weighted`; `first` is the day of `values[1]`. The money-weighted return counts the
    start value put in before the first day, cash in at the start of its day (the end of the
    day before), money out and what comes in at the close at the end of its day, and the end
    value taken out at the end of the last; a rate a year over a year or more, over the range
    otherwise."""
    start, end = values[0], values[-1]
    days = len(values) - 1
    net = sum(flows[1:], Decimal(0))
    dated = [(0, -start)]
    for day in range(1, days + 1):
        at_close = late[day] if late else Decimal(0)
        cash = flows[day] - at_close
        dated += [(day - 1, -max(cash, Decimal(0))), (day, -min(cash, Decimal(0)) - at_close)]
    dated.append((days, end))
    linked = time_weighted(values, flows, late=late, floor=floor)
    a_year = days >= _YEAR
    mwr = money_weighted(dated, _YEAR if a_year else days) if days else None
    return Measured(
        start,
        end,
        net,
        None if linked is None else _percent(linked[0]),
        None if mwr is None else _percent(mwr),
        a_year,
        first + timedelta(days=linked[1] - 1) if linked and linked[1] > 1 else None,
    )


def _percent(fraction: Decimal) -> Decimal:
    """`fraction` in percent to the cent; never -0.00."""
    return (fraction * 100).quantize(_CENT) + 0


def base_day(range_: str, first: date, last: date) -> date:
    """The day whose end a range starts from: so many days before `last` as the overview
    counts them, New Year's Eve for the year to date or a calendar year, and never before the
    day before `first`, from which all of the history starts with nothing."""
    before = first - _ONE_DAY
    if range_ == "all":
        return before
    if range_ == "ytd":
        return max(date(last.year - 1, 12, 31), before)
    if is_year(range_):
        return max(date(int(range_) - 1, 12, 31), before)
    return max(last - timedelta(days=_BACK[range_]), before)


def range_bounds(range_: str, first: date, last: date) -> tuple[date, date] | None:
    """The `(base, end)` days of `range_` within history `first..last`: `base` is the day whose
    end the range starts from (at earliest `first - 1 day`) and `end` is its last day. Returns
    None when a calendar year does not overlap `first..last`."""
    if is_year(range_):
        year = int(range_)
        year_first, year_last = date(year, 1, 1), date(year, 12, 31)
        if year_last < first or year_first > last:
            return None
        return max(date(year - 1, 12, 31), first - _ONE_DAY), min(year_last, last)
    return base_day(range_, first, last), last


def sampled(points: Sequence[Point]) -> tuple[Point, ...]:
    """`points`, or for a long range its first and one a week ending with the last."""
    if len(points) <= WEEKLY_AFTER:
        return tuple(points)
    weekly = points[len(points) - 1 :: -7][::-1]
    return (points[0], *weekly) if weekly[0] is not points[0] else tuple(weekly)


# ------------------------------------------------------------------------------- accounts


@dataclass(frozen=True, slots=True)
class _Account:
    id: int
    owner: str
    name: str
    kind: str
    currency: str | None
    source: str | None


def _holder_name(account: _Account) -> str:
    """The name of the account without the currency it ends with: `IBKR` for `IBKR USD`."""
    suffix = f" {account.currency}"
    if account.source is not None and account.currency and account.name.endswith(suffix):
        return account.name.removesuffix(suffix)
    return account.name


def _invested(
    accounts: Mapping[int, _Account], series: Sequence[Series]
) -> dict[tuple[str, str], list[int]]:
    """(owner, name) -> the accounts of the portfolio that make one holder, by id."""
    held: dict[int, set[str]] = defaultdict(set)
    securities = set()
    for each in series:
        held[each.account_id].add(each.asset)
        if each.instrument_id is not None:
            securities.add(each.account_id)
    holders: dict[tuple[str, str], list[int]] = defaultdict(list)
    for account_id, assets in held.items():
        account = accounts[account_id]
        if assets & _LEFT_OUT:
            continue
        if account.kind in _BROKERS or account_id in securities:
            holders[account.owner, _holder_name(account)].append(account_id)
    return holders


@dataclass(frozen=True, slots=True)
class _Flow:
    day: date
    currency: str
    amount: Decimal  # put in; negative when taken out
    at_close: bool = False  # valued at the close of its day: it comes at the day's end


@dataclass(frozen=True, slots=True)
class Days:
    """What a holder is worth at the end of each day, and what came in and went out, in the
    currency asked for: one per day, the first that before the range. Shared with `pensions`,
    which measures a 3a account as one."""

    values: list[Decimal]
    flows: list[Decimal]
    late: list[Decimal]  # the part of `flows` valued at the day's close

    def slice(self, start: int, stop: int | None = None) -> Days:
        """From the `start`th day up to `stop` (exclusive); from a day before the first, that
        held nothing, when `start` is negative."""
        if start < 0:
            return Days(
                *([Decimal(0), *part[:stop]] for part in (self.values, self.flows, self.late))
            )
        return Days(self.values[start:stop], self.flows[start:stop], self.late[start:stop])

    def after(self, start: int) -> Days:
        """From the `start`th day; from a day before the first, that held nothing, when it is
        negative."""
        return self.slice(start)


def external_flows(
    conn: sqlite3.Connection,
    ids: set[int],
    days: Sequence[date],
    *,
    market: networth.MarketData | None = None,
) -> dict[int, list[_Flow]]:
    """account -> each row of the accounts `ids` within `days` that is money put in or taken
    out, and each move of shares in kind, valued (see the module). Shared with `pensions`.

    A committed row always has a category (a row waiting for one holds its month back), so an
    income or an expense is investing or not by its category; one typed without a category is
    money from outside."""
    within = (json.dumps(sorted(ids)), days[0].isoformat(), days[-1].isoformat())
    accounts = "t.account_id IN (SELECT value FROM json_each(?)) AND t.booking_date BETWEEN ? AND ?"
    found: dict[int, list[_Flow]] = defaultdict(list)
    rows = conn.execute(
        "SELECT t.account_id, t.booking_date, t.currency, t.amount_nano FROM transactions t "  # noqa: S608  # only "?" marks and the fixed conditions above and of `store.committed_or_typed` are interpolated
        "LEFT JOIN categories c ON c.id = t.category_id "
        "LEFT JOIN categories p ON p.id = c.parent_id "
        f"WHERE {accounts} AND {committed_or_typed('t.statement_file_id')} "
        "AND t.amount_nano <> 0 AND (t.kind = 'transfer' OR (t.kind IN ('income', 'expense') "
        f"AND coalesce(p.key, c.key, '') NOT IN ({marks(len(_INVESTING))})))",
        (*within, *sorted(_INVESTING)),
    )
    for account, day, currency, nano in rows:
        found[account].append(_Flow(date.fromisoformat(day), str(currency), from_nano(nano)))
    moved = conn.execute(
        "SELECT t.account_id, t.booking_date, tr.instrument_id, i.currency, tr.quantity, "  # noqa: S608  # only "?" marks and the fixed conditions above and of `store.committed_or_typed` are interpolated
        "tr.cost_nano, i.multiplier, t.id FROM trades tr "
        "JOIN transactions t ON t.id = tr.transaction_id "
        "JOIN instruments i ON i.id = tr.instrument_id "
        f"WHERE {accounts} AND t.kind = 'transfer' AND {committed_or_typed('t.statement_file_id')}",
        within,
    ).fetchall()
    # Shares in transit leave when they arrive elsewhere, as net worth counts them.
    arrives = networth.transit_arrivals(conn, market)
    moves = [
        (account, arrives.get(txn, date.fromisoformat(day)), *rest)
        for account, day, *rest, txn in moved
    ]
    moves = [move for move in moves if move[1] <= days[-1]]
    when = sorted({move[1] for move in moves})
    closes = networth.closes_on(conn, when, market=market) if when else {}
    for account, day, instrument, currency, quantity, cost, mult in moves:
        on = closes.get(instrument)
        at = when.index(day)
        multiplier = Decimal(mult) if mult is not None else Decimal(1)
        worth = Decimal(quantity) * multiplier * on[at] if on else from_nano(cost)
        found[account].append(_Flow(day, str(currency), worth, True))
    return found


# -------------------------------------------------------------------------------- results


@dataclass(frozen=True, slots=True)
class Prepared:
    """Pre-computed valuation and optional daily rates/market data shared across views."""

    valued: networth.Valued | None
    rates: Mapping[str, Sequence[Decimal]] | None = None
    market: networth.MarketData | None = None


def run(  # noqa: PLR0913  # who, in what currency, over what range, and which baselines
    conn: sqlite3.Connection,
    *,
    owner: str | None = None,
    currency: str = networth.DEFAULT_CURRENCY,
    range_: str = DEFAULT_RANGE,
    benchmarks: Sequence[str] = (),
    extra_benchmarks: Sequence[str] = (),
) -> Performance:
    """What the investment accounts of `owner`, or of everyone, returned over `range_` (one of
    RANGES, ending with the last day net worth is known for), in `currency`; and beside them
    the `benchmarks`, by symbol or preset key (`benchmark.follow`)."""
    return from_valued(
        conn,
        Prepared(networth.value(conn, owner)),
        currency=currency,
        range_=range_,
        baselines=(benchmarks, extra_benchmarks),
    )


def from_valued(
    conn: sqlite3.Connection,
    prepared: Prepared,
    *,
    currency: str = networth.DEFAULT_CURRENCY,
    range_: str = DEFAULT_RANGE,
    baselines: tuple[Sequence[str], Sequence[str]] = ((), ()),
) -> Performance:
    """`run` reusing a pre-computed `Prepared` valuation and FX rates."""
    benchmarks, extra_benchmarks = baselines
    offered = benchmark.available(extra_benchmarks)
    valued = prepared.valued
    accounts = {
        int(r[0]): _Account(int(r[0]), str(r[1]), str(r[2]), str(r[3]), r[4], r[5])
        for r in conn.execute(
            "SELECT a.id, o.name, a.name, a.kind, a.currency, a.source FROM accounts a "
            "JOIN owners o ON o.id = a.owner_id"
        )
    }
    holders = {} if valued is None else _invested(accounts, valued.series)
    if valued is None or not holders:
        return Performance(currency, range_, None, None, None, (), (), available_baselines=offered)
    days = valued.days
    bounds = range_bounds(range_, days[0], days[-1])
    if bounds is None:
        return Performance(
            currency,
            range_,
            None,
            None,
            None,
            (),
            (),
            available_baselines=offered,
            history_first=days[0],
            history_last=days[-1],
        )
    base, last_day = bounds
    start = (base - days[0]).days
    stop = (last_day - days[0]).days + 1
    rates = (
        rates_on(conn, days, market=prepared.market) if prepared.rates is None else prepared.rates
    )
    flows = external_flows(
        conn,
        {i for members in holders.values() for i in members},
        days,
        market=prepared.market,
    )
    by_account: dict[int, list[Series]] = defaultdict(list)
    for each in valued.series:
        by_account[each.account_id].append(each)
    measured: list[tuple[tuple[str, str], list[int], Days]] = []
    missing: set[str] = set()
    left_out: list[str] = []
    for key, members in sorted(holders.items()):
        try:
            daily = daily_worth(members, by_account, flows, days, currency=currency, rates=rates)
        except MissingRateError as exc:
            missing.add(str(exc))
            left_out.append(f"{key[1]} ({key[0]})")
            continue
        measured.append((key, members, daily.slice(start, stop)))
    found = Performance(
        currency,
        range_,
        base + _ONE_DAY,
        last_day,
        None,
        (),
        (),
        tuple(sorted(missing)),
        tuple(left_out),
        available_baselines=offered,
        history_first=days[0],
        history_last=days[-1],
    )
    if not measured:
        return found
    every = Days(*(_added(getattr(m[2], part) for m in measured) for part in Days.__slots__))
    total, put = every.values, every.flows
    floor = floors(currency, rates, days).slice(start, stop).values
    totals = _rounded(_measure(every, base + _ONE_DAY, floor))
    range_days = [base, *days[start + 1 : stop]]
    range_fx = (
        {code: [vals[start], *vals[start + 1 : stop]] for code, vals in rates.items()}
        if start >= 0
        else (rates_on(conn, range_days, market=prepared.market) if benchmarks else {})
    )
    followed, unbenchmarked, missing_benchmarks = _followed(
        conn, benchmarks, range_days, every, totals=totals, currency=currency, fx=range_fx
    )
    twr_series = time_weighted_series(every.values, every.flows, late=every.late, floor=floor)
    invested, points = total[0], []
    for at, day in enumerate(range_days):
        if at:
            invested += put[at]
        lines = tuple(each.values[at] for each in followed)
        bench_returns = tuple(each.returns[at] for each in followed)
        points.append(
            Point(
                day,
                total[at].quantize(_CENT),
                invested.quantize(_CENT),
                lines,
                twr_series[at],
                bench_returns,
            )
        )
    rows = [
        Holder(
            owner_,
            name,
            tuple(sorted(accounts[i].name for i in members)),
            _rounded(_measure(daily, base + _ONE_DAY, floor)),
        )
        for (owner_, name), members, daily in measured
    ]
    rows.sort(key=lambda row: (row.owner, -row.measured.end, row.name))
    return replace(
        found,
        totals=totals,
        points=sampled(points),
        holders=tuple(rows),
        benchmarks=tuple(each.benchmark for each in followed),
        unbenchmarked=tuple(unbenchmarked),
        missing_benchmarks=tuple(missing_benchmarks),
    )


def _followed(  # noqa: PLR0913  # the benchmarks, and the days and money of the range
    conn: sqlite3.Connection,
    symbols: Sequence[str],
    days: Sequence[date],
    every: Days,
    *,
    totals: Measured,
    currency: str,
    fx: Mapping[str, Sequence[Decimal]] | None = None,
) -> tuple[list[benchmark.Followed], list[str], list[str]]:
    """Each benchmark over the range's `days`, its return counted from where the time-weighted
    return is; why each one that cannot be is left out; and those symbols."""
    start = 0 if totals.since is None else (totals.since - days[0]).days - 1
    resolved_fx = (rates_on(conn, days) if symbols else {}) if fx is None else fx
    followed: list[benchmark.Followed] = []
    unbenchmarked: list[str] = []
    missing_benchmarks: list[str] = []
    for symbol in symbols:
        spec = benchmark.resolve(symbol)
        try:
            followed.append(
                benchmark.follow(
                    conn,
                    spec,
                    days,
                    [every.values[0], *every.flows[1:]],
                    currency=currency,
                    late=every.late,
                    start=start,
                    rates=resolved_fx,
                )
            )
        except (benchmark.BenchmarkError, MissingRateError) as exc:
            unbenchmarked.append(f"{spec.key} is left out: {exc}")
            missing_benchmarks.append(spec.key)
    return followed, unbenchmarked, missing_benchmarks


def _rounded(measured: Measured) -> Measured:
    """`measured` with its amounts to the cent."""
    return replace(
        measured,
        start=measured.start.quantize(_CENT),
        end=measured.end.quantize(_CENT),
        net_flows=measured.net_flows.quantize(_CENT),
    )


def _measure(daily: Days, first: date, floor: Sequence[Decimal]) -> Measured:
    return measure(daily.values, daily.flows, first, late=daily.late, floor=floor)


def _added(parts: Iterable[Sequence[Decimal]]) -> list[Decimal]:
    return [sum(day, Decimal(0)) for day in zip(*parts, strict=True)]


def floors(currency: str, rates: Mapping[str, Sequence[Decimal]], days: Sequence[date]) -> Days:
    """`FLOOR` francs in `currency` on each day, as the values of `Days` (to cut it to the
    range as they are); 100 of `currency` a day without a rate for it. Shared with `pensions`,
    so that the same days count."""
    francs = rates.get(currency) or [Decimal(1)] * len(days)  # francs per unit
    floor = [FLOOR / rate for rate in francs]
    return Days(floor, list(floor), list(floor))


def daily_worth(  # noqa: PLR0913  # the accounts, what they are made of, and how to convert them
    members: Sequence[int],
    series: Mapping[int, Sequence[Series]],
    flows: Mapping[int, Sequence[_Flow]],
    days: Sequence[date],
    *,
    currency: str,
    rates: Mapping[str, Sequence[Decimal]],
) -> Days:
    """What the accounts are worth at the end of each day, and the money put in that day, in
    `currency`. Cash an account brings when it comes into view is there before the day's rows;
    the shares it brings are valued at the day's close. Shared with `pensions`."""
    values = [Decimal(0)] * len(days)
    put_in = [Decimal(0)] * len(days)
    late = [Decimal(0)] * len(days)
    for account in members:
        for each in series.get(account, ()):
            converted = convert(each.values, each.currency, currency, rates)
            values = [a + b for a, b in zip(values, converted, strict=True)]
            if each.arrival is not None and each.arrival[0] >= days[0]:
                at = (each.arrival[0] - days[0]).days
                amount = on_day(each.arrival[1], each.currency, currency, rates, at)
                put_in[at] += amount
                if each.instrument_id is not None:
                    late[at] += amount
        for flow in flows.get(account, ()):
            at = (flow.day - days[0]).days
            amount = on_day(flow.amount, flow.currency, currency, rates, at)
            put_in[at] += amount
            if flow.at_close:
                late[at] += amount
    return Days(values, put_in, late)


def on_day(
    amount: Decimal, currency: str, into: str, rates: Mapping[str, Sequence[Decimal]], at: int
) -> Decimal:
    """`amount` of `currency` in `into` at the rate of the `at`th day."""
    that_day = {code: values[at : at + 1] for code, values in rates.items()}
    return convert([amount], currency, into, that_day)[0]


# --------------------------------------------------------------------------- one instrument


def instrument_ranges(  # noqa: PLR0913  # the shares, what moved, the ranges, how to convert
    series: Sequence[Series],
    moved: Iterable[tuple[date, str, Decimal, bool]],
    days: Sequence[date],
    ranges: Sequence[str],
    *,
    currency: str,
    rates: Mapping[str, Sequence[Decimal]],
    floor_days: Days | None = None,
) -> dict[str, Measured | None]:
    """What the shares of `series` (one instrument, in one account or several) returned over
    each of `ranges` (of RANGES) ending with the last of `days`, in `currency`: measured as an
    account is, the shares being all it holds.

    `moved` is what was put into them or taken out of them: the day, the currency, the amount
    (negative when taken out) and whether it is valued at the day's close. What the shares
    bring when they come into view comes at the close, as for an account. A range other than
    `all` is None unless the shares were held through all of it, worth something at the end
    of the day before it and counting from its first day: a return over a part of it would
    read as one over all of it. `all` runs from the day before anything was first held or
    moved, and is None when no day ever counts. Here `since` is always the first day the
    time-weighted return counts; `mwr` is left None.
    """
    flows = {0: [_Flow(*each) for each in moved]}
    daily = daily_worth([0], {0: series}, flows, days, currency=currency, rates=rates)
    floor = floors(currency, rates, days) if floor_days is None else floor_days
    active = next(
        (
            n
            for n, (worth, put) in enumerate(zip(daily.values, daily.flows, strict=True))
            if worth or put
        ),
        0,
    )
    found: dict[str, Measured | None] = {}
    for range_ in ranges:
        start = (base_day(range_, days[0], days[-1]) - days[0]).days
        if range_ == "all":
            start = max(start, active - 1)
        part, first = daily.after(start), days[0] + timedelta(days=start + 1)
        if range_ != "all" and part.values[0] <= 0:
            found[range_] = None
            continue
        linked = time_weighted(
            part.values, part.flows, late=part.late, floor=floor.after(start).values
        )
        if linked is not None and (range_ == "all" or linked[1] == 1):
            found[range_] = Measured(
                part.values[0].quantize(_CENT),
                part.values[-1].quantize(_CENT),
                sum(part.flows[1:], Decimal(0)).quantize(_CENT),
                _percent(linked[0]),
                None,
                since=first + timedelta(days=linked[1] - 1),
            )
        else:
            found[range_] = None
    return found
