"""Margin borrowing and debit interest on broker accounts: the `Margin & Debt` card on
Investments → Holdings.

**Scope**: broker accounts only (`accounts.kind IN ('broker_cash', 'broker_securities')`, i.e.
`query.ACCOUNTS["broker"]`), excluding Pillar 3a pension accounts (`networth.PENSION`,
`networth.PILLAR2`), credit cards, and bank overdrafts.

**Per-currency measurement**: margin debt is measured separately on each broker cash sub-account
as `max(0, -balance)` so positive cash in one currency (e.g. `+USD`) never masks margin debt in
another (e.g. `-CHF`). For net broker equity (`gross_securities + net_broker_cash`), cash is
summed with its sign.

**Effective annualized borrowing rate (APR)**:
    `APR = (interest_paid / sum(daily_debt_balance)) * 365`
computed in native currency per `(owner, account, currency)` row (no FX distortion) and in the
display currency for the blended portfolio rate. Each owner's denominator window is capped at
`min(window_end, valued.through[owner])` so post-statement carried valuation days do not dilute
APR before the next statement arrives. When the active range is shorter than 60 days (e.g. `1m`
or early `ytd`), monthly debit interest billed in arrears would distort the rate, so APR falls
back to the trailing 12M window (`apr_trailing = True`).

Nothing here is stored and nothing here writes.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from scrooge import cashflow, categories, networth, performance, query
from scrooge.networth import (
    DEFAULT_CURRENCY,
    PENSION,
    PILLAR2,
    MissingRateError,
    Series,
    convert,
    rates_on,
)
from scrooge.storage.money import from_nano

_BROKERS = query.ACCOUNTS["broker"]
_PENSION_ASSETS = frozenset({PENSION, PILLAR2})
_PENSION_SOURCE = "finpension"
_CENT = Decimal("0.01")
_ZERO = Decimal(0)
_ONE_DAY = timedelta(days=1)
_YEAR_DAYS = Decimal(365)
SHORT_RANGE_DAYS = 60  # below this many days, APR falls back to trailing 12M


@dataclass(frozen=True, slots=True)
class DailyPoint:
    """Total broker margin debt in the display currency on one day."""

    day: date
    debt: Decimal  # >= 0, to the cent


@dataclass(frozen=True, slots=True)
class MonthlyInterest:
    """Gross broker debit interest paid in one calendar month (`YYYY-MM`)."""

    month: str
    interest: Decimal  # >= 0, to the cent


@dataclass(frozen=True, slots=True)
class AccountDebt:
    """Margin debt and debit interest of one `(owner, account, currency)` sub-account."""

    owner: str
    account: str
    currency: str
    current_debt_native: Decimal  # as of range end, >= 0, to the cent
    current_debt: Decimal  # in display currency as of range end, >= 0, to the cent
    interest_native: Decimal  # gross range debit interest in native currency, >= 0, to the cent
    interest: Decimal  # gross range debit interest in display currency, >= 0, to the cent
    apr: Decimal | None  # unrounded fraction in native currency; None when debt-days <= 0
    apr_trailing: bool = False  # True when APR fell back to trailing 12M


@dataclass(frozen=True, slots=True)
class Debt:
    """Margin debt, leverage, gross debit interest, and effective APR over a range."""

    currency: str
    range: str
    first: date | None
    last: date | None
    current_debt: Decimal
    gross_securities: Decimal
    net_broker_cash: Decimal
    net_broker_equity: Decimal
    ltv: Decimal | None  # unrounded fraction: current_debt / gross_securities
    leverage: Decimal | None  # unrounded ratio: gross_securities / net_broker_equity
    interest_paid: Decimal  # gross debit interest over [first, last], >= 0, to the cent
    interest_trailing_12m: Decimal  # gross debit interest over trailing 12M, >= 0, to the cent
    apr: Decimal | None  # unrounded fraction: blended display-currency effective APR
    apr_trailing: bool
    daily: tuple[DailyPoint, ...]
    months: tuple[MonthlyInterest, ...]
    accounts: tuple[AccountDebt, ...]
    active: bool
    missing: tuple[str, ...] = ()
    left_out: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _BrokerAccount:
    id: int
    owner: str
    name: str
    source: str | None


@dataclass(frozen=True, slots=True)
class _Window:
    first: date
    last: date
    start_idx: int
    last_idx: int
    t_first: date
    apr_first: date
    apr_trailing: bool


@dataclass(frozen=True, slots=True)
class _Context:
    conn: sqlite3.Connection
    currency: str
    days: Sequence[date]
    window: _Window
    through: Mapping[str, date]
    rates: Mapping[str, Sequence[Decimal]]
    market: networth.MarketData | None


@dataclass(frozen=True, slots=True)
class _InterestSummary:
    by_sub: dict[tuple[str, str, str], list[tuple[date, Decimal, Decimal]]]
    by_month: dict[str, Decimal]
    range_total: Decimal
    trailing_total: Decimal
    apr_total: Decimal


def _empty(
    currency: str,
    range_: str,
    *,
    first: date | None = None,
    last: date | None = None,
) -> Debt:
    zero = _ZERO.quantize(_CENT)
    return Debt(
        currency=currency,
        range=range_,
        first=first,
        last=last,
        current_debt=zero,
        gross_securities=zero,
        net_broker_cash=zero,
        net_broker_equity=zero,
        ltv=None,
        leverage=None,
        interest_paid=zero,
        interest_trailing_12m=zero,
        apr=None,
        apr_trailing=False,
        daily=(),
        months=(),
        accounts=(),
        active=False,
    )


def _broker_accounts(conn: sqlite3.Connection) -> dict[int, _BrokerAccount]:
    """Brokerage accounts (excluding Finpension Pillar 3a) keyed by account id."""
    rows = conn.execute(
        "SELECT a.id, o.name, a.name, a.source FROM accounts a "
        "JOIN owners o ON o.id = a.owner_id WHERE a.kind IN (?, ?)",
        _BROKERS,
    ).fetchall()
    return {
        int(r[0]): _BrokerAccount(int(r[0]), str(r[1]), str(r[2]), r[3])
        for r in rows
        if r[3] != _PENSION_SOURCE
    }


def _months_between(first: date, last: date) -> list[str]:
    """Every `YYYY-MM` calendar month overlapping `[first, last]`, oldest first."""
    months: list[str] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _apr(interest: Decimal, debt_days: Decimal) -> Decimal | None:
    return None if debt_days <= 0 else (interest / debt_days) * _YEAR_DAYS


def _convert_day(ctx: _Context, amount: Decimal, src_currency: str, day: date) -> Decimal:
    if src_currency == ctx.currency:
        return amount
    if ctx.days[0] <= day <= ctx.days[-1]:
        return performance.on_day(
            amount, src_currency, ctx.currency, ctx.rates, (day - ctx.days[0]).days
        )
    extra = rates_on(ctx.conn, [day], market=ctx.market)
    return convert([amount], src_currency, ctx.currency, extra)[0]


def _owner_apr_stop(ctx: _Context, owner: str) -> int:
    """Exclusive index in `ctx.days` for `owner`'s APR denominator, capped at `through[owner]`."""
    cap_day = min(ctx.window.last, ctx.through.get(owner, ctx.window.last))
    if cap_day < ctx.window.apr_first:
        return 0
    return (cap_day - ctx.days[0]).days + 1


def _sub_account_metrics(
    ctx: _Context,
    key: tuple[str, str, str],
    cash_series: Sequence[Series],
    interest_rows: Sequence[tuple[date, Decimal, Decimal]],
) -> tuple[list[Decimal], Decimal, Decimal, AccountDebt | None]:
    """Compute display-currency daily debt, APR denominator, current cash, and `AccountDebt`."""
    owner, account_name, native_ccy = key
    window = ctx.window
    native_bal = [_ZERO] * len(ctx.days)
    for s in cash_series:
        native_bal = [a + b for a, b in zip(native_bal, s.values, strict=True)]
    native_debt = [max(_ZERO, -bal) for bal in native_bal]
    converted_debt = convert(native_debt, native_ccy, ctx.currency, ctx.rates)
    current_cash_display = (
        performance.on_day(
            native_bal[window.last_idx], native_ccy, ctx.currency, ctx.rates, window.last_idx
        )
        if cash_series
        else _ZERO
    )

    apr_start = (window.apr_first - ctx.days[0]).days
    apr_stop = _owner_apr_stop(ctx, owner)
    native_debt_days = (
        sum(native_debt[apr_start:apr_stop], _ZERO) if apr_stop > apr_start else _ZERO
    )
    display_debt_days = (
        sum(converted_debt[apr_start:apr_stop], _ZERO) if apr_stop > apr_start else _ZERO
    )

    range_native = range_display = trailing_native = apr_native = _ZERO
    for row_day, native_amt, display_amt in interest_rows:
        if window.first <= row_day <= window.last:
            range_native += native_amt
            range_display += display_amt
        if window.t_first <= row_day <= window.last:
            trailing_native += native_amt
        if window.apr_first <= row_day <= window.last:
            apr_native += native_amt

    cur_native_q = native_debt[window.last_idx].quantize(_CENT)
    range_native_q = range_native.quantize(_CENT)
    had_range_debt = any(
        d.quantize(_CENT) > 0 for d in converted_debt[window.start_idx : window.last_idx + 1]
    )
    row: AccountDebt | None = None
    if (
        cur_native_q > 0
        or had_range_debt
        or range_native_q > 0
        or trailing_native.quantize(_CENT) > 0
    ):
        row = AccountDebt(
            owner=owner,
            account=account_name,
            currency=native_ccy,
            current_debt_native=cur_native_q,
            current_debt=converted_debt[window.last_idx].quantize(_CENT),
            interest_native=range_native_q,
            interest=range_display.quantize(_CENT),
            apr=_apr(apr_native, native_debt_days),
            apr_trailing=window.apr_trailing,
        )
    return converted_debt, display_debt_days, current_cash_display, row


def _collect_interest(
    ctx: _Context,
    counted_rows: Sequence[cashflow.Counted],
    broker_names: set[tuple[str, str]],
    owners_in_view: set[str],
    issues: tuple[set[str], set[str]],
) -> _InterestSummary:
    """Group convertible broker debit interest by sub-account, month, range, trailing, and APR."""
    missing, left_out = issues
    window = ctx.window
    by_sub: dict[tuple[str, str, str], list[tuple[date, Decimal, Decimal]]] = defaultdict(list)
    by_month: dict[str, Decimal] = defaultdict(lambda: _ZERO)
    range_total = trailing_total = apr_total = _ZERO
    earliest = min(window.first, window.t_first)

    for row in counted_rows:
        if (
            row.leaf != categories.INTEREST_CHARGED
            or (row.owner, row.account) not in broker_names
            or row.owner not in owners_in_view
            or row.day < earliest
            or row.day > window.last
        ):
            continue
        native_amt = -from_nano(row.amount_nano)
        if native_amt <= 0:
            continue
        try:
            display_amt = _convert_day(ctx, native_amt, row.currency, row.day)
        except MissingRateError as exc:
            missing.add(str(exc))
            left_out.add(f"{row.account} ({row.owner})")
            continue
        by_sub[row.owner, row.account, row.currency].append((row.day, native_amt, display_amt))
        if window.first <= row.day <= window.last:
            range_total += display_amt
            by_month[f"{row.day:%Y-%m}"] += display_amt
        if window.t_first <= row.day <= window.last:
            trailing_total += display_amt
        if window.apr_first <= row.day <= window.last:
            apr_total += display_amt
    return _InterestSummary(by_sub, by_month, range_total, trailing_total, apr_total)


def _split_series(
    ctx: _Context,
    series: Sequence[Series],
    brokers: Mapping[int, _BrokerAccount],
    issues: tuple[set[str], set[str]],
) -> tuple[dict[tuple[str, str, str], list[Series]], Decimal]:
    """Group broker cash series by `(owner, account, currency)` and sum gross securities at end."""
    missing, left_out = issues
    cash_by_sub: dict[tuple[str, str, str], list[Series]] = defaultdict(list)
    gross_securities = _ZERO
    last_idx = ctx.window.last_idx
    for s in series:
        acct = brokers.get(s.account_id)
        if acct is None or s.asset in _PENSION_ASSETS:
            continue
        if s.instrument_id is None:
            cash_by_sub[acct.owner, acct.name, s.currency].append(s)
            continue
        try:
            gross_securities += performance.on_day(
                s.values[last_idx], s.currency, ctx.currency, ctx.rates, last_idx
            )
        except MissingRateError as exc:
            missing.add(str(exc))
            left_out.add(f"{acct.name} ({acct.owner})")
    return cash_by_sub, gross_securities


def _build_window(days: Sequence[date], range_: str) -> _Window | None:
    bounds = performance.range_bounds(range_, days[0], days[-1])
    if bounds is None:
        return None
    base, last = bounds
    first = base + _ONE_DAY
    t_bounds = performance.range_bounds("1y", days[0], last)
    t_first = first if t_bounds is None else t_bounds[0] + _ONE_DAY
    apr_trailing = (last - first).days + 1 < SHORT_RANGE_DAYS
    return _Window(
        first=first,
        last=last,
        start_idx=(first - days[0]).days,
        last_idx=(last - days[0]).days,
        t_first=t_first,
        apr_first=t_first if apr_trailing else first,
        apr_trailing=apr_trailing,
    )


def run(
    conn: sqlite3.Connection,
    *,
    owner: str | None = None,
    currency: str = DEFAULT_CURRENCY,
    range_: str = performance.DEFAULT_RANGE,
) -> Debt:
    """Broker margin debt, leverage, gross debit interest, and effective APR over `range_`."""
    return from_valued(
        conn,
        performance.Prepared(networth.value(conn, owner)),
        currency=currency,
        range_=range_,
    )


def from_valued(
    conn: sqlite3.Connection,
    prepared: performance.Prepared,
    *,
    currency: str = DEFAULT_CURRENCY,
    range_: str = performance.DEFAULT_RANGE,
    counted_rows: Sequence[cashflow.Counted] | None = None,
) -> Debt:
    """`run` reusing a pre-computed `performance.Prepared` valuation and FX rates."""
    valued = prepared.valued
    if valued is None:
        return _empty(currency, range_)
    days = valued.days
    window = _build_window(days, range_)
    if window is None:
        return _empty(currency, range_)

    brokers = _broker_accounts(conn)
    if not brokers:
        return _empty(currency, range_, first=window.first, last=window.last)

    rates = (
        rates_on(conn, days, market=prepared.market) if prepared.rates is None else prepared.rates
    )
    ctx = _Context(conn, currency, days, window, valued.through, rates, prepared.market)
    issues: tuple[set[str], set[str]] = (set(), set())
    cash_by_sub, gross_securities = _split_series(ctx, valued.series, brokers, issues)
    rows = cashflow.counted(conn) if counted_rows is None else counted_rows
    broker_names = {(acct.owner, acct.name) for acct in brokers.values()}
    owners_in_view = set(valued.through)
    interest = _collect_interest(ctx, rows, broker_names, owners_in_view, issues)

    daily_debt_exact = [_ZERO] * len(days)
    net_broker_cash = portfolio_debt_days = _ZERO
    account_rows: list[AccountDebt] = []
    missing, left_out = issues
    for sub_key in sorted(set(cash_by_sub) | set(interest.by_sub)):
        try:
            converted_debt, sub_debt_days, sub_cash, row = _sub_account_metrics(
                ctx, sub_key, cash_by_sub.get(sub_key, ()), interest.by_sub.get(sub_key, ())
            )
        except MissingRateError as exc:
            missing.add(str(exc))
            left_out.add(f"{sub_key[1]} ({sub_key[0]})")
            continue
        daily_debt_exact = [a + b for a, b in zip(daily_debt_exact, converted_debt, strict=True)]
        net_broker_cash += sub_cash
        portfolio_debt_days += sub_debt_days
        if row is not None:
            account_rows.append(row)

    daily = tuple(
        DailyPoint(days[i], daily_debt_exact[i].quantize(_CENT))
        for i in range(window.start_idx, window.last_idx + 1)
    )
    months = tuple(
        MonthlyInterest(m, interest.by_month.get(m, _ZERO).quantize(_CENT))
        for m in _months_between(window.first, window.last)
    )
    current_debt_exact = daily_debt_exact[window.last_idx]
    net_equity_exact = gross_securities + net_broker_cash
    current_debt = current_debt_exact.quantize(_CENT)
    interest_paid = interest.range_total.quantize(_CENT)
    interest_trailing = interest.trailing_total.quantize(_CENT)
    active = (
        current_debt > 0
        or any(point.debt > 0 for point in daily)
        or interest_paid > 0
        or interest_trailing > 0
    )
    account_rows.sort(key=lambda r: (-r.current_debt, -r.interest, r.owner, r.account, r.currency))
    return Debt(
        currency=currency,
        range=range_,
        first=window.first,
        last=window.last,
        current_debt=current_debt,
        gross_securities=gross_securities.quantize(_CENT),
        net_broker_cash=net_broker_cash.quantize(_CENT),
        net_broker_equity=net_equity_exact.quantize(_CENT),
        ltv=current_debt_exact / gross_securities if gross_securities > 0 else None,
        leverage=(
            gross_securities / net_equity_exact
            if gross_securities > 0 and net_equity_exact > 0
            else None
        ),
        interest_paid=interest_paid,
        interest_trailing_12m=interest_trailing,
        apr=_apr(interest.apr_total, portfolio_debt_days),
        apr_trailing=window.apr_trailing,
        daily=daily,
        months=months,
        accounts=tuple(account_rows),
        active=active,
        missing=tuple(sorted(missing)),
        left_out=tuple(sorted(left_out)),
    )
