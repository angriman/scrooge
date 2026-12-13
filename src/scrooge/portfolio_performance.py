"""Portfolio performance over a range, broken down by account or by holding/return source."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import ROUND_FLOOR, Decimal

from scrooge import benchmark, categories, closing, networth, payouts, query
from scrooge.models import CERTIFICATE_SOURCES
from scrooge.networth import (
    BILLS,
    CARD,
    DEFAULT_CURRENCY,
    ETFS,
    OPTIONS,
    PENSION,
    PILLAR2,
    STOCKS,
    MissingRateError,
    Series,
    Valued,
    closes_on,
    convert,
    rates_on,
    shared_out,
)
from scrooge.performance import (
    DEFAULT_RANGE,
    Days,
    Point,
    Prepared,
    contribution_weights,
    contributions,
    floors,
    measure,
    on_day,
    range_bounds,
    sampled,
    time_weighted_series,
    twr_and_series,
)
from scrooge.storage.bills import Event, fifo_costs
from scrooge.storage.money import from_nano

INVESTMENT = "investment"
PILLAR3A = "pillar3a"
PILLAR2_KIND = "pillar2"
BANK = "bank"
CARD_KIND = "card"
ACCOUNT_KINDS = (INVESTMENT, PILLAR3A, BANK, PILLAR2_KIND, CARD_KIND)
DEFAULT_INCLUDED = frozenset({INVESTMENT, PILLAR3A})

SLICE_ACCOUNT = "account"
SLICE_HOLDING = "holding"
SLICE_BILLS = "bills"
SLICE_TRADING = "trading"
SLICE_INTEREST = "interest"
SLICE_FEES = "fees"
SLICE_CASH = "cash"
SLICE_OTHERS = "others"
_DROPPABLE_ZERO_SLICES = frozenset({SLICE_CASH, SLICE_INTEREST, SLICE_FEES})

ALL_ACCOUNTS = "*"
DEFAULT_TOP = 5
MAX_TOP = 50

_CENT = Decimal("0.01")
_ZERO = Decimal("0.00")
_ONE_DAY = timedelta(days=1)
_BROKERS = frozenset({"broker_cash", "broker_securities"})
_PENSION_SOURCE = "finpension"
_BILLS_TYPES = frozenset({"bill", "bond"})
_ASSET_BY_TYPE = {
    "etf": ETFS,
    "stock": STOCKS,
    "bill": BILLS,
    "bond": BILLS,
    "fund": PENSION,
    "option": OPTIONS,
}
_INVESTING_KEYS = (categories.GROUP_INVESTMENTS, categories.INVESTMENTS, categories.TRADING)


@dataclass(frozen=True, slots=True)
class SubAccountChoice:
    key: str
    name: str
    currency: str | None
    included: bool


@dataclass(frozen=True, slots=True)
class AccountChoice:
    key: str
    owner: str
    name: str
    accounts: tuple[str, ...]
    kind: str
    default_included: bool
    included: bool
    sub_accounts: tuple[SubAccountChoice, ...] = ()


@dataclass(frozen=True, slots=True)
class Totals:
    start: Decimal
    end: Decimal
    net_flows: Decimal
    gain: Decimal
    twr: Decimal | None
    mwr: Decimal | None
    a_year: bool = False
    since: date | None = None


@dataclass(frozen=True, slots=True)
class Slice:
    key: str
    kind: str
    name: str
    gain: Decimal
    values: tuple[Decimal, ...]
    symbol: str | None = None
    asset: str | None = None
    currency: str | None = None
    owner: str | None = None
    twr: Decimal | None = None
    twr_since: date | None = None
    returns: tuple[Decimal | None, ...] = ()
    # cumulative percentage points of the portfolio's time-weighted return, day by day: those
    # of every slice of a breakdown add up to the portfolio's return
    contributions: tuple[Decimal, ...] = ()


@dataclass(frozen=True, slots=True)
class Baseline:
    key: str
    kind: str
    returned: Decimal
    gain: Decimal
    end: Decimal
    values: tuple[Decimal, ...]
    returns: tuple[Decimal | None, ...] = ()


@dataclass(frozen=True, slots=True)
class PortfolioPerformance:
    currency: str
    range: str
    first: date | None
    base: date | None
    last: date | None
    through: date | None
    accounts: tuple[AccountChoice, ...]
    totals: Totals | None
    values: tuple[Decimal, ...]
    by_account: tuple[Slice, ...]
    by_holding: tuple[Slice, ...]
    baselines: tuple[Baseline, ...] = ()
    missing_baselines: tuple[str, ...] = ()
    available_baselines: tuple[benchmark.BaselineSpec, ...] = ()
    notes: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    left_out: tuple[str, ...] = ()
    returns: tuple[Decimal | None, ...] = ()
    history_first: date | None = None
    history_last: date | None = None
    series: tuple[Point, ...] = ()


@dataclass(frozen=True, slots=True)
class _AccountRow:
    id: int
    owner: str
    name: str
    kind: str
    currency: str | None
    source: str | None
    closed: date | None = None


@dataclass(frozen=True, slots=True)
class _Flow:
    day: date
    currency: str
    amount: Decimal
    at_close: bool = False


@dataclass(frozen=True, slots=True)
class _Instrument:
    id: int
    symbol: str
    name: str
    kind: str
    currency: str
    multiplier: Decimal = Decimal(1)
    underlying: str | None = None

    @property
    def holding(self) -> str:
        """The symbol this instrument counts under in the breakdown by holding: an option under
        its underlying, so the legs of a spread net out and a lone LEAP still shows on its own."""
        if self.kind != "option" or not self.underlying:
            return self.symbol
        return _future_root(self.underlying)


# A futures contract as some brokers name an option's underlying: `/ESZ6` is `ES` for December.
_FUTURE_CONTRACT = re.compile(r"/([A-Z0-9]+?)[FGHJKMNQUVXZ]\d{1,2}")


def _future_root(underlying: str) -> str:
    """`ES` for `/ESZ6` or `ES`, so options on one future count together whatever the month
    and whichever broker held them."""
    contract = _FUTURE_CONTRACT.fullmatch(underlying)
    return contract.group(1) if contract else underlying.removeprefix("/")


@dataclass(frozen=True, slots=True)
class _Span:
    valued: Valued
    accounts: Mapping[int, _AccountRow]
    rates: Mapping[str, Sequence[Decimal]]
    currency: str
    start: int
    stop: int
    first: date
    last: date
    floor: Sequence[Decimal]
    range_: str = DEFAULT_RANGE
    wanted_baselines: tuple[str, ...] = ()
    offered_baselines: tuple[benchmark.BaselineSpec, ...] = ()
    conflicts: frozenset[tuple[str, str]] = frozenset()
    market: networth.MarketData | None = None


@dataclass(frozen=True, slots=True)
class _SecurityBuckets:
    instruments: Mapping[int, _Instrument]
    holding_series: dict[tuple[str, str, str], list[Series]]
    holding_flows: dict[tuple[str, str, str], list[_Flow]]
    bill_flows: list[_Flow]
    bill_interest_ids: set[str] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class _ExactSlice:
    key: str
    kind: str
    name: str
    exact: list[Decimal]
    symbol: str | None = None
    asset: str | None = None
    currency: str | None = None
    owner: str | None = None
    twr: Decimal | None = None
    twr_since: date | None = None
    returns: tuple[Decimal | None, ...] = ()


def top_slices(slices: Sequence[Slice], top: int = DEFAULT_TOP) -> tuple[Slice, ...]:
    """Keep the `top` slices with the largest absolute gain and sum the rest into `Others`."""
    limit = max(1, top)
    if len(slices) <= limit:
        return tuple(slices)
    kept = slices[:limit]
    rest = slices[limit:]
    combined = tuple(
        sum(day_values, Decimal(0)).quantize(_CENT)
        for day_values in zip(*(item.values for item in rest), strict=True)
    )
    added = tuple(
        sum(day_points, Decimal(0)).quantize(_CENT)
        for day_points in zip(*(item.contributions for item in rest), strict=True)
    )
    others = Slice(
        key=SLICE_OTHERS,
        kind=SLICE_OTHERS,
        name="Others",
        gain=combined[-1] if combined else _ZERO,
        values=combined,
        contributions=added,
    )
    return (*kept, others)


@dataclass(frozen=True, slots=True)
class Spec:
    """Parameters for a `portfolio_performance` query."""

    currency: str = DEFAULT_CURRENCY
    range_: str = DEFAULT_RANGE
    selected: Collection[str] | None = None
    compare: Sequence[str] = ()
    extra_benchmarks: Sequence[str] = ()


def run(  # noqa: PLR0913  # who, in what currency, over what range, accounts and baselines
    conn: sqlite3.Connection,
    *,
    owner: str | None = None,
    currency: str = DEFAULT_CURRENCY,
    range_: str = DEFAULT_RANGE,
    selected: Collection[str] | None = None,
    compare: Sequence[str] = (),
    extra_benchmarks: Sequence[str] = (),
) -> PortfolioPerformance:
    """Measure portfolio cumulative gain and returns over `range_`, by account and by holding."""
    benchmark.validate_requested(conn, compare, extra_benchmarks)
    return from_valued(
        conn,
        Prepared(networth.value(conn, owner)),
        Spec(currency, range_, selected, compare, extra_benchmarks),
    )


def from_valued(
    conn: sqlite3.Connection,
    prepared: Prepared,
    spec: Spec,
) -> PortfolioPerformance:
    """`run` reusing a pre-computed `Prepared` valuation and FX rates."""
    offered = benchmark.available(spec.extra_benchmarks)
    wanted_baselines = benchmark.validate_requested(conn, spec.compare, spec.extra_benchmarks)
    valued = prepared.valued
    all_accounts = _load_accounts(conn)
    conflicts = _conflicting_stems(conn, all_accounts)
    known_keys = _all_account_keys(all_accounts, conflicts)
    if spec.selected is not None and ALL_ACCOUNTS not in spec.selected:
        _validate_selected(spec.selected, known_keys)
    if valued is None:
        return PortfolioPerformance(
            spec.currency,
            spec.range_,
            None,
            None,
            None,
            None,
            (),
            None,
            (),
            (),
            (),
            available_baselines=offered,
        )
    grouped = _group_accounts(all_accounts, valued.series, conflicts)
    if not grouped:
        return PortfolioPerformance(
            spec.currency,
            spec.range_,
            None,
            None,
            None,
            None,
            (),
            None,
            (),
            (),
            (),
            available_baselines=offered,
        )
    days = valued.days
    latest_rates = (
        {currency: values[-1] for currency, values in prepared.rates.items()}
        if prepared.rates is not None
        else {
            currency: values[0]
            for currency, values in rates_on(conn, [days[-1]], market=prepared.market).items()
        }
    )
    choices, active_groups = _resolve_choices(
        grouped, all_accounts, valued.series, spec.selected, latest_rates
    )
    bounds = range_bounds(spec.range_, days[0], days[-1])
    through = _covered_through(valued, active_groups)
    if not active_groups or bounds is None:
        base = None if bounds is None else bounds[0]
        return PortfolioPerformance(
            currency=spec.currency,
            range=spec.range_,
            first=None if base is None else base + _ONE_DAY,
            base=base,
            last=None if bounds is None else bounds[1],
            through=through,
            accounts=choices,
            totals=None,
            values=(),
            by_account=(),
            by_holding=(),
            available_baselines=offered,
            history_first=days[0],
            history_last=days[-1],
        )
    base, last_day = bounds
    first = base + _ONE_DAY
    start = (base - days[0]).days
    stop = (last_day - days[0]).days + 1
    rates = (
        rates_on(conn, days, market=prepared.market) if prepared.rates is None else prepared.rates
    )
    span = _Span(
        valued=valued,
        accounts=all_accounts,
        rates=rates,
        currency=spec.currency,
        start=start,
        stop=stop,
        first=first,
        last=last_day,
        floor=floors(spec.currency, rates, days).slice(start, stop).values,
        range_=spec.range_,
        wanted_baselines=wanted_baselines,
        offered_baselines=offered,
        conflicts=frozenset(conflicts),
        market=prepared.market,
    )
    return _compute(conn, span, choices, active_groups)


def _load_accounts(conn: sqlite3.Connection) -> dict[int, _AccountRow]:
    rows = conn.execute(
        "SELECT a.id, o.name, a.name, a.kind, a.currency, a.source, a.closed_on "
        "FROM accounts a JOIN owners o ON o.id = a.owner_id ORDER BY a.id"
    )
    return {
        int(r[0]): _AccountRow(
            int(r[0]),
            str(r[1]),
            str(r[2]),
            str(r[3]),
            r[4],
            r[5],
            None if r[6] is None else date.fromisoformat(str(r[6])),
        )
        for r in rows
    }


def _raw_stem(account: _AccountRow, raw_names: set[tuple[str, str]]) -> str | None:
    if account.source is not None and account.currency:
        suffix = f" {account.currency}"
        if account.name.endswith(suffix):
            stem = account.name.removesuffix(suffix)
            if (account.owner, stem) not in raw_names:
                return stem
    return None


def _conflicting_stems(
    conn: sqlite3.Connection, accounts: Mapping[int, _AccountRow]
) -> set[tuple[str, str]]:
    """`(owner, stem)` pairs whose currency-suffixed accounts carry conflicting non-empty
    `statement_files.account_number`s (e.g. distinct bank IBANs) and must stay apart."""
    rows = conn.execute(
        "SELECT DISTINCT a.id, f.account_number "
        "FROM statement_accounts s JOIN statement_files f ON f.id = s.statement_file_id "
        "JOIN accounts a ON a.id = s.account_id WHERE f.account_number <> ''"
    ).fetchall()
    raw_names = {(row.owner, row.name) for row in accounts.values()}
    by_stem: dict[tuple[str, str], set[str]] = defaultdict(set)
    for account_id, number in rows:
        acct = accounts.get(int(account_id))
        stem = None if acct is None else _raw_stem(acct, raw_names)
        if acct is not None and stem is not None:
            by_stem[acct.owner, stem].add(str(number))
    return {pair for pair, nums in by_stem.items() if len(nums) > 1}


def _holder_name(
    account: _AccountRow,
    raw_names: set[tuple[str, str]],
    conflicts: Collection[tuple[str, str]] = (),
) -> str:
    stem = _raw_stem(account, raw_names)
    if stem is not None and (account.owner, stem) not in conflicts:
        return stem
    return account.name


def _all_account_keys(
    accounts: Mapping[int, _AccountRow],
    conflicts: Collection[tuple[str, str]] = (),
) -> set[str]:
    raw_names = {(row.owner, row.name) for row in accounts.values()}
    keys: set[str] = set()
    by_stem: dict[str, set[str]] = defaultdict(set)
    by_name: dict[str, set[str]] = defaultdict(set)
    for row in accounts.values():
        stem = _holder_name(row, raw_names, conflicts)
        keys.add(f"{row.owner}:{stem}")
        keys.add(f"{row.owner}:{row.name}")
        by_stem[stem].add(row.owner)
        by_name[row.name].add(row.owner)
    for stem, owners in by_stem.items():
        if len(owners) == 1:
            keys.add(stem)
    for name, owners in by_name.items():
        if len(owners) == 1:
            keys.add(name)
    return keys


def _validate_selected(selected: Collection[str], known_keys: set[str]) -> None:
    for token in selected:
        if token not in known_keys:
            msg = f"No account named {token!r}"
            raise query.QueryError(msg)


def _group_accounts(
    accounts: Mapping[int, _AccountRow],
    series: Sequence[Series],
    conflicts: Collection[tuple[str, str]] = (),
) -> dict[tuple[str, str], list[int]]:
    raw_names = {(row.owner, row.name) for row in accounts.values()}
    seen_ids = sorted({each.account_id for each in series if each.account_id in accounts})
    grouped: dict[tuple[str, str], list[int]] = defaultdict(list)
    for account_id in seen_ids:
        row = accounts[account_id]
        grouped[row.owner, _holder_name(row, raw_names, conflicts)].append(account_id)
    return grouped


def _account_kind(
    members: Sequence[int],
    accounts: Mapping[int, _AccountRow],
    by_account: Mapping[int, list[Series]],
) -> str:
    assets = {each.asset for member in members for each in by_account.get(member, ())}
    has_security = any(
        each.instrument_id is not None for member in members for each in by_account.get(member, ())
    )
    if PILLAR2 in assets or any(accounts[m].source in CERTIFICATE_SOURCES for m in members):
        return PILLAR2_KIND
    if CARD in assets or any(accounts[m].kind == "card" for m in members):
        return CARD_KIND
    if PENSION in assets or any(accounts[m].source == _PENSION_SOURCE for m in members):
        return PILLAR3A
    if has_security or any(accounts[m].kind in _BROKERS for m in members):
        return INVESTMENT
    return BANK


def _holds_zero_or_dust(series_list: Sequence[Series], rates: Mapping[str, Decimal]) -> bool:
    return all(
        closing.is_dust(each.values[-1], each.currency, rate_to_chf=rates.get(each.currency))
        if each.instrument_id is None
        else each.values[-1] == 0
        for each in series_list
    )


def _visible_sub_accounts(
    ordered: Sequence[int],
    accounts: Mapping[int, _AccountRow],
    by_account: Mapping[int, Sequence[Series]],
    active_set: Collection[int],
    rates: Mapping[str, Decimal],
) -> list[int]:
    if not any(accounts[m].closed is None for m in ordered):
        return list(ordered)
    partial = len(active_set) < len(ordered)
    return [
        m
        for m in ordered
        if accounts[m].closed is None
        or not _holds_zero_or_dust(by_account.get(m, ()), rates)
        or (partial and m in active_set)
    ]


def _resolve_choices(
    grouped: Mapping[tuple[str, str], list[int]],
    accounts: Mapping[int, _AccountRow],
    series: Sequence[Series],
    selected: Collection[str] | None,
    rates: Mapping[str, Decimal],
) -> tuple[tuple[AccountChoice, ...], list[tuple[AccountChoice, list[int]]]]:
    by_account: dict[int, list[Series]] = defaultdict(list)
    for each in series:
        by_account[each.account_id].append(each)
    matched = _matched_members(grouped, accounts, selected)
    provisional: list[tuple[AccountChoice, AccountChoice, list[int]]] = []
    for (acct_owner, name), members in grouped.items():
        ordered = sorted(members, key=lambda m: accounts[m].name)
        kind = _account_kind(ordered, accounts, by_account)
        default_in = kind in DEFAULT_INCLUDED
        key = f"{acct_owner}:{name}"
        if matched is None:
            active_members = ordered if default_in else []
        else:
            active_members = [m for m in ordered if m in matched]
        active_set = set(active_members)
        visible = _visible_sub_accounts(ordered, accounts, by_account, active_set, rates)
        sub_accounts = (
            tuple(
                SubAccountChoice(
                    key=f"{acct_owner}:{accounts[m].name}",
                    name=accounts[m].name,
                    currency=accounts[m].currency,
                    included=m in active_set,
                )
                for m in visible
            )
            if len(visible) > 1
            else ()
        )
        choice = AccountChoice(
            key=key,
            owner=acct_owner,
            name=name,
            accounts=tuple(accounts[m].name for m in ordered),
            kind=kind,
            default_included=default_in,
            included=bool(active_members),
            sub_accounts=sub_accounts,
        )
        if len(ordered) > 1 and len(active_members) == 1:
            only = accounts[active_members[0]]
            slice_choice = replace(
                choice, key=f"{acct_owner}:{only.name}", name=only.name, accounts=(only.name,)
            )
        else:
            slice_choice = choice
        provisional.append((choice, slice_choice, active_members))
    provisional.sort(
        key=lambda item: (
            not item[0].default_included,
            ACCOUNT_KINDS.index(item[0].kind),
            item[0].owner,
            item[0].name,
        )
    )
    choices = tuple(choice for choice, _, _ in provisional)
    active = [(slice_choice, members) for _, slice_choice, members in provisional if members]
    return choices, active


def _matched_members(
    grouped: Mapping[tuple[str, str], list[int]],
    accounts: Mapping[int, _AccountRow],
    selected: Collection[str] | None,
) -> set[int] | None:
    if selected is None:
        return None
    if ALL_ACCOUNTS in selected:
        return {m for members in grouped.values() for m in members}
    if not selected:
        return set()
    stem_owners: dict[str, set[str]] = defaultdict(set)
    name_owners: dict[str, set[str]] = defaultdict(set)
    for (acct_owner, name), members in grouped.items():
        stem_owners[name].add(acct_owner)
        for m in members:
            name_owners[accounts[m].name].add(acct_owner)
    matched: set[int] = set()
    for (acct_owner, name), members in grouped.items():
        key = f"{acct_owner}:{name}"
        if key in selected or (name in selected and len(stem_owners[name]) == 1):
            matched.update(members)
            continue
        for m in members:
            m_name = accounts[m].name
            m_key = f"{acct_owner}:{m_name}"
            if m_key in selected or (m_name in selected and len(name_owners[m_name]) == 1):
                matched.add(m)
    return matched or None


def _covered_through(valued: Valued, active: Sequence[tuple[AccountChoice, list[int]]]) -> date:
    owners = {choice.owner for choice, _ in active if choice.owner in valued.through}
    if not owners:
        return valued.covered
    return min(valued.through[name] for name in owners)


def _compute(
    conn: sqlite3.Connection,
    span: _Span,
    choices: tuple[AccountChoice, ...],
    active_groups: Sequence[tuple[AccountChoice, list[int]]],
) -> PortfolioPerformance:
    days = span.valued.days
    ext_flows = _external_flows(conn, active_groups, days, span_market=span.market)
    by_account_series: dict[int, list[Series]] = defaultdict(list)
    for each in span.valued.series:
        by_account_series[each.account_id].append(each)
    measured_accounts: list[tuple[AccountChoice, list[int], Days]] = []
    missing: set[str] = set()
    left_out: list[str] = []
    for choice, members in active_groups:
        try:
            daily = _daily_worth(members, by_account_series, ext_flows, span)
        except MissingRateError as exc:
            missing.add(str(exc))
            left_out.append(f"{choice.name} ({choice.owner})")
            continue
        measured_accounts.append((choice, members, daily.slice(span.start, span.stop)))
    through = _covered_through(
        span.valued, [(c, m) for c, m, _ in measured_accounts] or active_groups
    )
    base = span.first - _ONE_DAY
    if not measured_accounts:
        return PortfolioPerformance(
            currency=span.currency,
            range=span.range_,
            first=span.first,
            base=base,
            last=span.last,
            through=through,
            accounts=choices,
            totals=None,
            values=(),
            by_account=(),
            by_holding=(),
            available_baselines=span.offered_baselines,
            missing=tuple(sorted(missing)),
            left_out=tuple(left_out),
            history_first=days[0],
            history_last=days[-1],
        )
    every = _sum_days([daily for _, _, daily in measured_accounts])
    exact_total = _cumulative_gains(every)
    rounded_total = tuple(val.quantize(_CENT) + 0 for val in exact_total)
    raw_totals = measure(every.values, every.flows, span.first, late=every.late, floor=span.floor)
    daily_returns = time_weighted_series(
        every.values, every.flows, late=every.late, floor=span.floor
    )
    totals = Totals(
        start=raw_totals.start.quantize(_CENT) + 0,
        end=raw_totals.end.quantize(_CENT) + 0,
        net_flows=raw_totals.net_flows.quantize(_CENT) + 0,
        gain=rounded_total[-1],
        twr=raw_totals.twr,
        mwr=raw_totals.mwr,
        a_year=raw_totals.a_year,
        since=raw_totals.since,
    )
    range_days = [base, *days[span.start + 1 : span.stop]]
    baselines, missing_baselines = _compute_baselines(conn, span, range_days, every, totals)
    series = _build_series(range_days, every, daily_returns, baselines)
    weights = contribution_weights(every.values, every.flows, late=every.late, floor=span.floor)
    account_slices = _build_account_slices(measured_accounts, span, weights, daily_returns)
    kept_ids = {member for _, members, _ in measured_accounts for member in members}
    holding_slices = _build_holding_slices(
        conn, span, kept_ids, exact_total, weights, daily_returns=daily_returns
    )
    notes = _pillar2_notes(measured_accounts)
    return PortfolioPerformance(
        currency=span.currency,
        range=span.range_,
        first=span.first,
        base=base,
        last=span.last,
        through=through,
        accounts=choices,
        totals=totals,
        values=rounded_total,
        by_account=account_slices,
        by_holding=holding_slices,
        baselines=baselines,
        missing_baselines=missing_baselines,
        available_baselines=span.offered_baselines,
        notes=notes,
        missing=tuple(sorted(missing)),
        left_out=tuple(left_out),
        returns=daily_returns,
        history_first=days[0],
        history_last=days[-1],
        series=series,
    )


def _build_series(
    range_days: Sequence[date],
    every: Days,
    daily_returns: Sequence[Decimal | None],
    baselines: Sequence[Baseline],
) -> tuple[Point, ...]:
    invested = every.values[0]
    points: list[Point] = []
    for at, day in enumerate(range_days):
        if at:
            invested += every.flows[at]
        bench_returns = tuple(item.returns[at] for item in baselines)
        points.append(
            Point(
                day=day,
                value=every.values[at].quantize(_CENT) + 0,
                invested=invested.quantize(_CENT) + 0,
                benchmarks=(),
                twr=daily_returns[at],
                benchmark_returns=bench_returns,
            )
        )
    return sampled(points)


def _compute_baselines(
    conn: sqlite3.Connection,
    span: _Span,
    range_days: Sequence[date],
    every: Days,
    totals: Totals,
) -> tuple[tuple[Baseline, ...], tuple[str, ...]]:
    if not span.wanted_baselines:
        return (), ()
    twr_start = 0 if totals.since is None else (totals.since - range_days[0]).days - 1
    fx = (
        {
            code: [vals[span.start], *vals[span.start + 1 : span.stop]]
            for code, vals in span.rates.items()
        }
        if span.start >= 0
        else rates_on(conn, range_days, market=span.market)
    )
    money = [every.values[0], *every.flows[1:]]
    found: list[Baseline] = []
    missing: list[str] = []
    for key in span.wanted_baselines:
        spec = benchmark.resolve(key)
        try:
            followed = benchmark.follow(
                conn,
                spec,
                range_days,
                money,
                currency=span.currency,
                late=every.late,
                start=twr_start,
                rates=fx,
            )
        except (benchmark.BenchmarkError, MissingRateError):
            missing.append(spec.key)
            continue
        found.append(
            Baseline(
                key=spec.key,
                kind=spec.kind,
                returned=followed.benchmark.returned,
                gain=followed.gains[-1],
                end=followed.values[-1],
                values=followed.gains,
                returns=followed.returns,
            )
        )
    return tuple(found), tuple(missing)


def _pillar2_notes(
    measured_accounts: Sequence[tuple[AccountChoice, list[int], Days]],
) -> tuple[str, ...]:
    pillar2 = [choice.name for choice, _, _ in measured_accounts if choice.kind == PILLAR2_KIND]
    if not pillar2:
        return ()
    note = (
        "Pillar 2 certificates do not separate contributions from interest: "
        "certificate balance changes are excluded as flows."
    )
    return (note,)


def _external_flows(
    conn: sqlite3.Connection,
    active_groups: Sequence[tuple[AccountChoice, list[int]]],
    days: Sequence[date],
    *,
    span_market: networth.MarketData | None = None,
) -> dict[int, list[_Flow]]:
    ids = {member for _, members in active_groups for member in members}
    if not ids:
        return {}
    encoded_ids = json.dumps(sorted(ids))
    fed_rows = conn.execute(
        "SELECT DISTINCT t.account_id FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id "
        "JOIN statement_files f ON f.id = t.statement_file_id "
        "WHERE t.account_id IN (SELECT value FROM json_each(?)) "
        "AND f.committed_at IS NOT NULL AND f.source IS NOT a.source",
        (encoded_ids,),
    )
    fed_by_another = {int(r[0]) for r in fed_rows}
    rows = conn.execute(
        "SELECT t.account_id, t.booking_date, t.currency, t.amount_nano, t.kind "
        "FROM transactions t "
        "LEFT JOIN categories c ON c.id = t.category_id "
        "LEFT JOIN categories p ON p.id = c.parent_id "
        "WHERE t.account_id IN (SELECT value FROM json_each(?)) "
        "AND t.booking_date BETWEEN ? AND ? "
        "AND (t.statement_file_id IS NULL OR EXISTS ("
        "SELECT 1 FROM statement_files sf WHERE sf.id = t.statement_file_id "
        "AND sf.committed_at IS NOT NULL)) "
        "AND t.amount_nano <> 0 "
        "AND (t.kind IN ('transfer', 'internal', 'fx') OR (t.kind IN ('income', 'expense') "
        "AND coalesce(p.key, c.key, '') NOT IN (?, ?, ?)))",
        (encoded_ids, days[0].isoformat(), days[-1].isoformat(), *_INVESTING_KEYS),
    ).fetchall()
    member_holder = {member: choice.key for choice, members in active_groups for member in members}
    fx_signs: dict[tuple[str, str], set[bool]] = defaultdict(set)
    for account_id, day_text, _, nano, kind in rows:
        if kind == "fx":
            fx_signs[member_holder[int(account_id)], str(day_text)].add(int(nano) > 0)
    found: dict[int, list[_Flow]] = defaultdict(list)
    for account_id, day_text, row_currency, nano, kind in rows:
        acct = int(account_id)
        if kind == "internal" and acct in fed_by_another:
            continue
        if kind == "fx" and len(fx_signs[member_holder[acct], str(day_text)]) > 1:
            continue
        found[acct].append(_Flow(date.fromisoformat(day_text), str(row_currency), from_nano(nano)))
    _add_in_kind_flows(conn, encoded_ids, days, found, market=span_market)
    _add_pillar2_step_flows(conn, active_groups, days, found)
    return found


def _add_in_kind_flows(
    conn: sqlite3.Connection,
    encoded_ids: str,
    days: Sequence[date],
    found: dict[int, list[_Flow]],
    *,
    market: networth.MarketData | None = None,
) -> None:
    moved = conn.execute(
        "SELECT t.account_id, t.booking_date, tr.instrument_id, i.currency, tr.quantity, "
        "tr.cost_nano, i.multiplier FROM trades tr "
        "JOIN transactions t ON t.id = tr.transaction_id "
        "JOIN instruments i ON i.id = tr.instrument_id "
        "WHERE t.account_id IN (SELECT value FROM json_each(?)) "
        "AND t.booking_date BETWEEN ? AND ? AND t.kind = 'transfer' "
        "AND (t.statement_file_id IS NULL OR EXISTS ("
        "SELECT 1 FROM statement_files sf WHERE sf.id = t.statement_file_id "
        "AND sf.committed_at IS NOT NULL))",
        (encoded_ids, days[0].isoformat(), days[-1].isoformat()),
    ).fetchall()
    when = sorted({date.fromisoformat(r[1]) for r in moved})
    closes = closes_on(conn, when, market=market) if when else {}
    when_index = {d: idx for idx, d in enumerate(when)}
    for account_id, day_text, instrument_id, inst_currency, quantity, cost_nano, mult in moved:
        booked = date.fromisoformat(day_text)
        on = closes.get(int(instrument_id))
        multiplier = Decimal(mult) if mult is not None else Decimal(1)
        worth = (
            Decimal(quantity) * multiplier * on[when_index[booked]] if on else from_nano(cost_nano)
        )
        found[int(account_id)].append(_Flow(booked, str(inst_currency), worth, True))


def _add_pillar2_step_flows(
    conn: sqlite3.Connection,
    active_groups: Sequence[tuple[AccountChoice, list[int]]],
    days: Sequence[date],
    found: dict[int, list[_Flow]],
) -> None:
    pillar2_ids = sorted(
        member
        for choice, members in active_groups
        if choice.kind == PILLAR2_KIND
        for member in members
    )
    if not pillar2_ids:
        return
    rows = conn.execute(
        "SELECT b.account_id, b.date, a.currency, b.amount_nano "
        "FROM balances b JOIN accounts a ON a.id = b.account_id "
        "WHERE b.account_id IN (SELECT value FROM json_each(?)) "
        "AND (b.statement_file_id IS NULL OR EXISTS ("
        "SELECT 1 FROM statement_files sf WHERE sf.id = b.statement_file_id "
        "AND sf.committed_at IS NOT NULL)) "
        "ORDER BY b.account_id, b.date",
        (json.dumps(pillar2_ids),),
    )
    prev_by_acct: dict[int, int] = {}
    for account_id, day_text, currency, nano in rows:
        acct = int(account_id)
        amount_nano = int(nano)
        on = date.fromisoformat(day_text)
        if acct in prev_by_acct and days[0] <= on <= days[-1]:
            delta = amount_nano - prev_by_acct[acct]
            if delta:
                found[acct].append(_Flow(on, str(currency), from_nano(delta), True))
        prev_by_acct[acct] = amount_nano


def _daily_worth(
    members: Sequence[int],
    series: Mapping[int, Sequence[Series]],
    flows: Mapping[int, Sequence[_Flow]],
    span: _Span,
) -> Days:
    days = span.valued.days
    values = [Decimal(0)] * len(days)
    put_in = [Decimal(0)] * len(days)
    late = [Decimal(0)] * len(days)
    for account_id in members:
        for each in series.get(account_id, ()):
            converted = convert(each.values, each.currency, span.currency, span.rates)
            values = [a + b for a, b in zip(values, converted, strict=True)]
            if each.arrival is not None and each.arrival[0] >= days[0]:
                at = (each.arrival[0] - days[0]).days
                amount = on_day(each.arrival[1], each.currency, span.currency, span.rates, at)
                put_in[at] += amount
                if each.instrument_id is not None:
                    late[at] += amount
        for flow in flows.get(account_id, ()):
            at = (flow.day - days[0]).days
            amount = on_day(flow.amount, flow.currency, span.currency, span.rates, at)
            put_in[at] += amount
            if flow.at_close:
                late[at] += amount
    return Days(values, put_in, late)


def _sum_days(items: Sequence[Days]) -> Days:
    return Days(
        [sum(col, Decimal(0)) for col in zip(*(d.values for d in items), strict=True)],
        [sum(col, Decimal(0)) for col in zip(*(d.flows for d in items), strict=True)],
        [sum(col, Decimal(0)) for col in zip(*(d.late for d in items), strict=True)],
    )


def _cumulative_gains(daily: Days) -> list[Decimal]:
    base_worth = daily.values[0]
    net_flow = Decimal(0)
    gains = [Decimal(0)]
    for idx in range(1, len(daily.values)):
        net_flow += daily.flows[idx]
        gains.append(daily.values[idx] - base_worth - net_flow)
    return gains


def _build_account_slices(
    measured_accounts: Sequence[tuple[AccountChoice, list[int], Days]],
    span: _Span,
    weights: Sequence[Decimal],
    daily_returns: Sequence[Decimal | None] | None = None,
) -> tuple[Slice, ...]:
    exact_items: list[_ExactSlice] = []
    for choice, _, daily in measured_accounts:
        is_pillar2 = choice.kind == PILLAR2_KIND
        twr, twr_since, slice_returns = (
            (None, None, ())
            if is_pillar2
            else twr_and_series(
                daily.values, daily.flows, span.first, late=daily.late, floor=span.floor
            )
        )
        exact_items.append(
            _ExactSlice(
                key=choice.key,
                kind=SLICE_ACCOUNT,
                name=choice.name,
                owner=choice.owner,
                exact=_cumulative_gains(daily),
                twr=twr,
                twr_since=twr_since,
                returns=slice_returns,
            )
        )
    return _finalize_slices(exact_items, weights, drop_zero_cash=False, daily_returns=daily_returns)


def _build_holding_slices(  # noqa: PLR0913  # valuation context, kept accounts, totals, weights and returns
    conn: sqlite3.Connection,
    span: _Span,
    kept_ids: set[int],
    exact_total: Sequence[Decimal],
    weights: Sequence[Decimal],
    *,
    daily_returns: Sequence[Decimal | None] | None = None,
) -> tuple[Slice, ...]:
    instruments = _load_instruments(conn)
    holding_series, bill_series = _partition_security_series(span, kept_ids, instruments)
    holding_flows, bill_flows, bill_interest_ids = _security_flows(
        conn, span, kept_ids, instruments, holding_series
    )
    exact_items: list[_ExactSlice] = []
    measured: dict[str, Days] = {}  # by slice key: returns are worked out only for those kept
    for (symbol, inst_currency, asset), item_series in sorted(holding_series.items()):
        daily = _series_days(item_series, holding_flows[symbol, inst_currency, asset], span)
        if not _has_range_activity(daily):
            continue
        key = f"holding:{symbol}:{inst_currency}:{asset}"
        measured[key] = daily
        exact_items.append(
            _ExactSlice(
                key=key,
                kind=SLICE_HOLDING,
                name=_instrument_label(instruments, symbol, inst_currency, asset),
                symbol=symbol,
                asset=asset,
                currency=inst_currency,
                exact=_cumulative_gains(daily),
            )
        )
    if bill_series or bill_flows:
        daily_bills = _series_days(bill_series, bill_flows, span)
        if _has_range_activity(daily_bills):
            measured[SLICE_BILLS] = daily_bills
            exact_items.append(
                _ExactSlice(
                    key=SLICE_BILLS,
                    kind=SLICE_BILLS,
                    name=BILLS,
                    asset=BILLS,
                    exact=_cumulative_gains(daily_bills),
                )
            )
    trading_exact, interest_exact, fees_exact = _transaction_gains(
        conn, span, kept_ids, bill_interest_ids
    )
    for kind, name, exact in (
        (SLICE_TRADING, "Trading", trading_exact),
        (SLICE_INTEREST, "Interest", interest_exact),
        (SLICE_FEES, "Fees", fees_exact),
    ):
        if any(exact):
            exact_items.append(_ExactSlice(key=kind, kind=kind, name=name, exact=exact))
    non_cash = (
        [
            sum(day_vals, Decimal(0))
            for day_vals in zip(*(item.exact for item in exact_items), strict=True)
        ]
        if exact_items
        else [Decimal(0)] * len(exact_total)
    )
    cash_exact = [tot - part for tot, part in zip(exact_total, non_cash, strict=True)]
    if any(cash_exact):
        exact_items.append(
            _ExactSlice(
                key=SLICE_CASH,
                kind=SLICE_CASH,
                name="Cash & FX",
                exact=cash_exact,
            )
        )
    folded = _fold_others(exact_items, MAX_TOP)
    kept = [_with_returns(item, measured.get(item.key), span) for item in folded]
    return _finalize_slices(kept, weights, drop_zero_cash=True, daily_returns=daily_returns)


def _fold_others(items: Sequence[_ExactSlice], limit: int) -> list[_ExactSlice]:
    """The `limit` slices that gained or lost the most, and the rest summed into one `Others`:
    the chart never shows more, and a long range can hold a thousand short-lived holdings
    (option contracts), each with a value for every day."""
    if len(items) <= limit:
        return list(items)
    ranked = sorted(items, key=lambda item: (-abs(item.exact[-1]), -item.exact[-1], item.key))
    rest = ranked[limit:]
    others = _ExactSlice(
        key=SLICE_OTHERS,
        kind=SLICE_OTHERS,
        name="Others",
        exact=[
            sum(day_vals, Decimal(0)) for day_vals in zip(*(r.exact for r in rest), strict=True)
        ],
    )
    return [*ranked[:limit], others]


def _with_returns(item: _ExactSlice, daily: Days | None, span: _Span) -> _ExactSlice:
    """`item` with its time-weighted return over the range and day by day, when `daily` (its
    worth and flows) is known."""
    if daily is None:
        return item
    twr, since, returns = twr_and_series(
        daily.values, daily.flows, span.first, late=daily.late, floor=span.floor
    )
    return replace(item, twr=twr, twr_since=since, returns=returns)


def _load_instruments(conn: sqlite3.Connection) -> dict[int, _Instrument]:
    rows = conn.execute(
        "SELECT id, symbol, name, type, currency, multiplier, underlying FROM instruments"
    )
    return {
        int(r[0]): _Instrument(
            int(r[0]),
            str(r[1]),
            str(r[2]),
            str(r[3]),
            str(r[4]),
            Decimal(r[5]) if r[5] is not None else Decimal(1),
            str(r[6]) if r[6] is not None else None,
        )
        for r in rows
    }


def _instrument_label(
    instruments: Mapping[int, _Instrument], symbol: str, inst_currency: str, asset: str
) -> str:
    if asset == OPTIONS:
        return f"{symbol} options"
    for inst in instruments.values():
        if inst.symbol == symbol and inst.currency == inst_currency and inst.name:
            return inst.name
    return symbol


def _partition_security_series(
    span: _Span, kept_ids: set[int], instruments: Mapping[int, _Instrument]
) -> tuple[dict[tuple[str, str, str], list[Series]], list[Series]]:
    holdings: dict[tuple[str, str, str], list[Series]] = defaultdict(list)
    bills: list[Series] = []
    for each in span.valued.series:
        if each.instrument_id is None or each.account_id not in kept_ids:
            continue
        inst = instruments[each.instrument_id]
        if inst.kind in _BILLS_TYPES:
            bills.append(each)
        else:
            holdings[inst.holding, each.currency, each.asset].append(each)
    return holdings, bills


def _security_flows(
    conn: sqlite3.Connection,
    span: _Span,
    kept_ids: set[int],
    instruments: Mapping[int, _Instrument],
    holding_series: dict[tuple[str, str, str], list[Series]],
) -> tuple[dict[tuple[str, str, str], list[_Flow]], list[_Flow], set[str]]:
    days = span.valued.days
    encoded_ids = json.dumps(sorted(kept_ids))
    trade_rows = conn.execute(
        "SELECT t.id, t.account_id, tr.instrument_id, t.booking_date, tr.quantity, "
        "tr.cost_nano, t.kind = 'transfer' "
        "FROM trades tr JOIN transactions t ON t.id = tr.transaction_id "
        "WHERE t.account_id IN (SELECT value FROM json_each(?)) "
        "AND t.booking_date BETWEEN ? AND ? "
        "AND (t.statement_file_id IS NULL OR EXISTS ("
        "SELECT 1 FROM statement_files sf WHERE sf.id = t.statement_file_id "
        "AND sf.committed_at IS NOT NULL)) "
        "ORDER BY t.booking_date, tr.quantity LIKE '-%', t.id",
        (encoded_ids, days[0].isoformat(), days[-1].isoformat()),
    ).fetchall()
    unlotted_bills = _unlotted_bill_disposals(trade_rows, instruments)
    when = sorted({date.fromisoformat(r[3]) for r in trade_rows if r[6]})
    closes = closes_on(conn, when, market=span.market) if when else {}
    when_index = {d: idx for idx, d in enumerate(when)}
    holding_flows: dict[tuple[str, str, str], list[_Flow]] = defaultdict(list)
    bill_flows: list[_Flow] = []
    for txn_id, account_id, inst_id, day_text, qty, cost_nano, in_kind in trade_rows:
        acct = span.accounts[int(account_id)]
        booked = date.fromisoformat(day_text)
        if booked > span.valued.through.get(acct.owner, days[-1]):
            continue
        inst = instruments[int(inst_id)]
        if str(txn_id) in unlotted_bills:
            continue
        on = closes.get(inst.id) if in_kind else None
        worth = (
            Decimal(qty) * inst.multiplier * on[when_index[booked]] if on else from_nano(cost_nano)
        )
        flow = _Flow(booked, inst.currency, worth, bool(in_kind))
        if inst.kind in _BILLS_TYPES:
            bill_flows.append(flow)
        else:
            asset = PENSION if acct.source == _PENSION_SOURCE else _ASSET_BY_TYPE[inst.kind]
            key = (inst.holding, inst.currency, asset)
            holding_series.setdefault(key, [])
            holding_flows[key].append(flow)
    buckets = _SecurityBuckets(instruments, holding_series, holding_flows, bill_flows)
    _add_payout_flows(conn, span, kept_ids, buckets, unlotted_bills)
    return holding_flows, bill_flows, buckets.bill_interest_ids


def _unlotted_bill_disposals(
    trade_rows: Sequence[sqlite3.Row], instruments: Mapping[int, _Instrument]
) -> set[str]:
    events_by_pos: dict[tuple[int, int], list[Event]] = defaultdict(list)
    for txn_id, account_id, inst_id, _, qty, cost_nano, _ in trade_rows:
        if instruments[int(inst_id)].kind in _BILLS_TYPES:
            events_by_pos[int(account_id), int(inst_id)].append(
                Event(str(txn_id), Decimal(qty), int(cost_nano))
            )
    unlotted: set[str] = set()
    for events in events_by_pos.values():
        for txn_id, cost in fifo_costs(events).items():
            if cost is None:
                unlotted.add(txn_id)
    return unlotted


def _add_payout_flows(
    conn: sqlite3.Connection,
    span: _Span,
    kept_ids: set[int],
    buckets: _SecurityBuckets,
    unlotted_bills: set[str],
) -> None:
    days = span.valued.days
    named = payouts.named_instruments(conn)
    raw_names = {(row.owner, row.name) for row in span.accounts.values()}
    by_acct, by_holder = _holding_lookup(span, raw_names, buckets, kept_ids)
    lotted_bill_accts = _lotted_bill_accounts(conn, kept_ids, unlotted_bills)
    bill_symbols = {
        inst.symbol.upper() for inst in buckets.instruments.values() if inst.kind in _BILLS_TYPES
    }
    encoded_ids = json.dumps(sorted(kept_ids))
    rows = conn.execute(
        "SELECT t.id, t.account_id, t.booking_date, t.currency, t.amount_nano, t.counterparty, "
        "c.key, t.split_of IS NOT NULL "
        "FROM transactions t JOIN categories c ON c.id = t.category_id "
        "WHERE t.account_id IN (SELECT value FROM json_each(?)) "
        "AND t.booking_date BETWEEN ? AND ? "
        "AND c.key IN (?, ?, ?) "
        "AND (t.statement_file_id IS NULL OR EXISTS ("
        "SELECT 1 FROM statement_files sf WHERE sf.id = t.statement_file_id "
        "AND sf.committed_at IS NOT NULL))",
        (
            encoded_ids,
            days[0].isoformat(),
            days[-1].isoformat(),
            categories.DIVIDENDS,
            categories.WITHHOLDING_TAX,
            categories.INTEREST,
        ),
    )
    for txn_id, account_id, day_text, row_ccy, nano, counterparty, cat_key, is_split in rows:
        acct = span.accounts[int(account_id)]
        booked = date.fromisoformat(day_text)
        if booked > span.valued.through.get(acct.owner, days[-1]):
            continue
        ccy = str(row_ccy)
        if ccy != span.currency and not {ccy, span.currency} <= span.rates.keys():
            continue
        matched_symbol = payouts.holding_of(str(counterparty or ""), named)
        if not matched_symbol:
            continue
        amount = from_nano(nano)
        if cat_key == categories.INTEREST:
            if (
                not is_split
                and amount > 0
                and matched_symbol in bill_symbols
                and (acct.id, matched_symbol, booked) in lotted_bill_accts
            ):
                buckets.bill_flows.append(_Flow(booked, ccy, -amount))
                buckets.bill_interest_ids.add(str(txn_id))
            continue
        holder = (acct.owner, _holder_name(acct, raw_names, span.conflicts))
        targets = by_acct.get((acct.id, matched_symbol)) or by_holder.get((holder, matched_symbol))
        if targets:
            buckets.holding_flows[targets[0]].append(_Flow(booked, ccy, -amount))


def _lotted_bill_accounts(
    conn: sqlite3.Connection, kept_ids: set[int], unlotted_bills: set[str]
) -> set[tuple[int, str, date]]:
    rows = conn.execute(
        "SELECT t.id, t.account_id, i.symbol, t.booking_date "
        "FROM trades tr JOIN transactions t ON t.id = tr.transaction_id "
        "JOIN instruments i ON i.id = tr.instrument_id "
        "WHERE t.account_id IN (SELECT value FROM json_each(?)) "
        "AND i.type IN ('bill', 'bond') AND tr.quantity LIKE '-%'",
        (json.dumps(sorted(kept_ids)),),
    )
    return {
        (int(acct_id), str(symbol).upper(), date.fromisoformat(day_text))
        for txn_id, acct_id, symbol, day_text in rows
        if str(txn_id) not in unlotted_bills
    }


def _holding_lookup(
    span: _Span,
    raw_names: set[tuple[str, str]],
    buckets: _SecurityBuckets,
    kept_ids: set[int],
) -> tuple[
    dict[tuple[int, str], list[tuple[str, str, str]]],
    dict[tuple[tuple[str, str], str], list[tuple[str, str, str]]],
]:
    by_acct: dict[tuple[int, str], list[tuple[str, str, str]]] = defaultdict(list)
    by_holder: dict[tuple[tuple[str, str], str], list[tuple[str, str, str]]] = defaultdict(list)
    for key, series_list in buckets.holding_series.items():
        if key[2] == OPTIONS:
            continue  # a dividend of `ACME` is the shares', never its options'
        symbol_upper = key[0].upper()
        seen_accts = {s.account_id for s in series_list}
        for acct_id in seen_accts:
            acct = span.accounts[acct_id]
            by_acct[acct_id, symbol_upper].append(key)
            holder = (acct.owner, _holder_name(acct, raw_names, span.conflicts))
            if key not in by_holder[holder, symbol_upper]:
                by_holder[holder, symbol_upper].append(key)
        if not seen_accts and key in buckets.holding_flows:
            for acct_id in kept_ids:
                acct = span.accounts[acct_id]
                holder = (acct.owner, _holder_name(acct, raw_names, span.conflicts))
                if key not in by_holder[holder, symbol_upper]:
                    by_holder[holder, symbol_upper].append(key)
    return by_acct, by_holder


def _series_days(series_list: Sequence[Series], flow_list: Sequence[_Flow], span: _Span) -> Days:
    """What one holding is worth and what went in and out of it over the range, as
    `_daily_worth(...).slice(span.start, span.stop)` has it, converting only the days of the
    range that held something: one of a thousand holdings is a few days of a history of years."""
    days = span.valued.days
    lo, stop = max(span.start, 0), min(span.stop, len(days))
    values = [Decimal(0)] * (stop - lo)
    put_in = [Decimal(0)] * (stop - lo)
    late = [Decimal(0)] * (stop - lo)
    for each in series_list:
        window = each.values[lo:stop]
        if any(window):
            wanted = (each.currency, span.currency)
            rates = {code: span.rates[code][lo:stop] for code in wanted if code in span.rates}
            converted = convert(window, each.currency, span.currency, rates)
            values = [a + b for a, b in zip(values, converted, strict=True)]
        if each.arrival is not None and lo <= (each.arrival[0] - days[0]).days < stop:
            at = (each.arrival[0] - days[0]).days
            amount = on_day(each.arrival[1], each.currency, span.currency, span.rates, at)
            put_in[at - lo] += amount
            late[at - lo] += amount  # every series here is a holding's: moved in at the close
    for flow in flow_list:
        at = (flow.day - days[0]).days
        if lo <= at < stop:
            amount = on_day(flow.amount, flow.currency, span.currency, span.rates, at)
            put_in[at - lo] += amount
            if flow.at_close:
                late[at - lo] += amount
    return Days(values, put_in, late).slice(span.start - lo)


def _has_range_activity(daily: Days) -> bool:
    return any(daily.values) or any(daily.flows[1:])


def _cumulative(daily: Sequence[Decimal]) -> list[Decimal]:
    result = [Decimal(0)]
    running = Decimal(0)
    for idx in range(1, len(daily)):
        running += daily[idx]
        result.append(running)
    return result


def _transaction_gains(
    conn: sqlite3.Connection,
    span: _Span,
    kept_ids: set[int],
    bill_interest_ids: set[str],
) -> tuple[list[Decimal], list[Decimal], list[Decimal]]:
    days = span.valued.days
    first_in_range = span.first
    length = (span.last - (first_in_range - _ONE_DAY)).days + 1
    if not kept_ids:
        return [Decimal(0)] * length, [Decimal(0)] * length, [Decimal(0)] * length
    encoded_ids = json.dumps(sorted(kept_ids))
    rows = conn.execute(
        "SELECT t.id, t.account_id, t.booking_date, t.currency, t.amount_nano, t.kind "
        "FROM transactions t "
        "LEFT JOIN categories c ON c.id = t.category_id "
        "LEFT JOIN categories p ON p.id = c.parent_id "
        "WHERE t.account_id IN (SELECT value FROM json_each(?)) "
        "AND t.booking_date BETWEEN ? AND ? "
        "AND t.amount_nano <> 0 "
        "AND ("
        "t.kind = 'trading' "
        "OR (t.kind IN ('income', 'expense') AND coalesce(p.key, c.key, '') = ?) "
        "OR (t.kind = 'interest' AND t.split_of IS NULL) "
        "OR t.kind = 'commission'"
        ") "
        "AND (t.statement_file_id IS NULL OR EXISTS ("
        "SELECT 1 FROM statement_files sf WHERE sf.id = t.statement_file_id "
        "AND sf.committed_at IS NOT NULL))",
        (encoded_ids, first_in_range.isoformat(), span.last.isoformat(), categories.TRADING),
    )
    daily_trading = [Decimal(0)] * length
    daily_interest = [Decimal(0)] * length
    daily_fees = [Decimal(0)] * length
    for txn_id, account_id, day_text, row_ccy, nano, kind in rows:
        if kind == "interest" and str(txn_id) in bill_interest_ids:
            continue
        acct = span.accounts[int(account_id)]
        booked = date.fromisoformat(day_text)
        if booked > span.valued.through.get(acct.owner, days[-1]):
            continue
        ccy = str(row_ccy)
        if ccy != span.currency and not {ccy, span.currency} <= span.rates.keys():
            continue
        rate_idx = (booked - days[0]).days
        range_idx = (booked - first_in_range).days + 1
        converted = on_day(from_nano(nano), ccy, span.currency, span.rates, rate_idx)
        if kind == "interest":
            daily_interest[range_idx] += converted
        elif kind == "commission":
            daily_fees[range_idx] += converted
        else:
            daily_trading[range_idx] += converted
    return (
        _cumulative(daily_trading),
        _cumulative(daily_interest),
        _cumulative(daily_fees),
    )


def _share_day(exact: list[Decimal], target: Decimal | None) -> list[Decimal]:
    if target is None:
        return shared_out(exact, _CENT)
    parts = [value.quantize(_CENT, rounding=ROUND_FLOOR) for value in exact]
    missing = int((target - sum(parts, Decimal(0))) / _CENT)
    lost_most = sorted(range(len(exact)), key=lambda n: parts[n] - exact[n])
    for n in lost_most[:missing]:
        parts[n] += _CENT
    return parts


def _shared_by_day(
    per_item: Sequence[Sequence[Decimal]],
    targets: Sequence[Decimal | None] | None = None,
) -> list[tuple[Decimal, ...]]:
    """Each item's figures to the cent, shared out day by day so that they add up to the
    rounded total of the day."""
    by_day = [
        _share_day(list(day_values), None if targets is None else (targets[idx] or _ZERO))
        for idx, day_values in enumerate(zip(*per_item, strict=True))
    ]
    return list(zip(*by_day, strict=True))


def _finalize_slices(
    items: Sequence[_ExactSlice],
    weights: Sequence[Decimal],
    *,
    drop_zero_cash: bool,
    daily_returns: Sequence[Decimal | None] | None = None,
) -> tuple[Slice, ...]:
    if not items:
        return ()
    per_slice = _shared_by_day([item.exact for item in items])
    points = _shared_by_day([contributions(item.exact, weights) for item in items], daily_returns)
    slices: list[Slice] = []
    for item, values, added in zip(items, per_slice, points, strict=True):
        if (
            drop_zero_cash
            and item.kind in _DROPPABLE_ZERO_SLICES
            and not any(values)
            and not any(added)
        ):
            continue
        normalized = tuple(v + 0 for v in values)
        slices.append(
            Slice(
                key=item.key,
                kind=item.kind,
                name=item.name,
                gain=normalized[-1],
                values=normalized,
                symbol=item.symbol,
                asset=item.asset,
                currency=item.currency,
                owner=item.owner,
                twr=item.twr,
                twr_since=item.twr_since,
                returns=item.returns,
                contributions=tuple(point + 0 for point in added),
            )
        )
    slices.sort(key=lambda s: (s.kind == SLICE_OTHERS, -abs(s.gain), -s.gain, s.key))
    return tuple(slices)
