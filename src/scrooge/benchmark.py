"""Baselines and model portfolios to compare investment returns against.

Each baseline is either a single market ETF or a weighted multi-asset portfolio (rebalanced at the
start of each calendar year). Stored daily closes, splits, and cash dividends (`scrooge prices`)
are combined into a split- and dividend-reinvested total-return series in the requested currency,
and the portfolio's starting value and daily external flows are simulated into the baseline.
Nothing here is stored and nothing here writes.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from scrooge import networth, query

KIND_ASSET = "asset"
KIND_PORTFOLIO = "portfolio"
KIND_CUSTOM = "custom"
_CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class BaselineSpec:
    """Definition of a selectable baseline: a single ETF or a weighted multi-asset basket."""

    key: str
    kind: str
    weights: tuple[tuple[str, Decimal], ...]

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(symbol for symbol, _ in self.weights)


PRESETS: tuple[BaselineSpec, ...] = (
    BaselineSpec("sp500", KIND_ASSET, (("VOO", Decimal(1)),)),
    BaselineSpec("nasdaq", KIND_ASSET, (("QQQ", Decimal(1)),)),
    BaselineSpec("msci_world", KIND_ASSET, (("URTH", Decimal(1)),)),
    BaselineSpec("all_world", KIND_ASSET, (("VT", Decimal(1)),)),
    BaselineSpec("gold", KIND_ASSET, (("GLD", Decimal(1)),)),
    BaselineSpec("tbills", KIND_ASSET, (("BIL", Decimal(1)),)),
    BaselineSpec("global_bonds", KIND_ASSET, (("BNDW", Decimal(1)),)),
    BaselineSpec(
        "60_40",
        KIND_PORTFOLIO,
        (("URTH", Decimal("0.60")), ("BNDW", Decimal("0.40"))),
    ),
    BaselineSpec(
        "80_20",
        KIND_PORTFOLIO,
        (("URTH", Decimal("0.80")), ("BNDW", Decimal("0.20"))),
    ),
    BaselineSpec(
        "permanent",
        KIND_PORTFOLIO,
        (
            ("VOO", Decimal("0.25")),
            ("TLT", Decimal("0.25")),
            ("GLD", Decimal("0.25")),
            ("BIL", Decimal("0.25")),
        ),
    ),
)

PRESET_BY_KEY: Mapping[str, BaselineSpec] = {spec.key: spec for spec in PRESETS}
DEFAULT: tuple[str, ...] = (
    "VT",
    "VOO",
    "QQQ",
    "URTH",
    "GLD",
    "BIL",
    "BNDW",
    "TLT",
)


class BenchmarkError(Exception):
    """No close of a benchmark is stored for the days it is wanted."""


@dataclass(frozen=True, slots=True)
class Benchmark:
    """What holding a benchmark returned over the range, in percent."""

    symbol: str
    returned: Decimal


@dataclass(frozen=True, slots=True)
class Followed:
    """A benchmark over a range: its return, simulated worth, cumulative gain, and TWR % lines."""

    benchmark: Benchmark
    values: tuple[Decimal, ...]
    gains: tuple[Decimal, ...] = ()
    kind: str = KIND_CUSTOM
    returns: tuple[Decimal | None, ...] = ()


def available(extra_symbols: Sequence[str] = ()) -> tuple[BaselineSpec, ...]:
    """Built-in presets followed by any extra configured ticker symbols."""
    covered = {sym for spec in PRESETS for sym, _ in spec.weights}
    extras: list[BaselineSpec] = []
    seen = set(covered)
    for raw in extra_symbols:
        symbol = raw.strip().upper()
        if symbol and symbol not in seen and symbol.lower() not in PRESET_BY_KEY:
            seen.add(symbol)
            extras.append(BaselineSpec(symbol, KIND_CUSTOM, ((symbol, Decimal(1)),)))
    return (*PRESETS, *extras)


def resolve(token: str) -> BaselineSpec:
    """Turn a preset key or ticker symbol into its `BaselineSpec`."""
    cleaned = token.strip()
    preset = PRESET_BY_KEY.get(cleaned.lower())
    if preset is not None:
        return preset
    symbol = cleaned.upper()
    return BaselineSpec(symbol, KIND_CUSTOM, ((symbol, Decimal(1)),))


def validate_requested(
    conn: sqlite3.Connection,
    requested: Sequence[str],
    extra_symbols: Collection[str] = (),
) -> tuple[str, ...]:
    """Normalize and validate requested baseline keys against presets, config, and DB."""
    if not requested:
        return ()
    known_custom = {sym.strip().upper() for sym in extra_symbols if sym.strip()}
    rows = conn.execute(
        "SELECT symbol, price_symbol FROM instruments WHERE type IN ('etf', 'stock', 'fund')"
    ).fetchall()
    for sym, price_sym in rows:
        known_custom.add(str(sym).upper())
        if price_sym:
            known_custom.add(str(price_sym).upper())
    normalized: list[str] = []
    for raw in requested:
        cleaned = raw.strip()
        lower = cleaned.lower()
        if lower in PRESET_BY_KEY:
            normalized.append(lower)
            continue
        upper = cleaned.upper()
        if upper in known_custom:
            normalized.append(upper)
            continue
        msg = f"No baseline named {cleaned!r}"
        raise query.QueryError(msg)
    return tuple(dict.fromkeys(normalized))


def follow(  # noqa: PLR0913  # which benchmark, over which days, with what money, in what
    conn: sqlite3.Connection,
    symbol: str | BaselineSpec,
    days: Sequence[date],
    money: Sequence[Decimal],
    *,
    currency: str,
    late: Sequence[Decimal] = (),
    start: int = 0,
    rates: Mapping[str, Sequence[Decimal]] | None = None,
) -> Followed:
    """Follow `symbol` (a preset key, `BaselineSpec`, or ticker) over `days` in `currency`."""
    spec = symbol if isinstance(symbol, BaselineSpec) else resolve(symbol)
    fx = networth.rates_on(conn, days) if rates is None else rates
    leg_prices = [_leg_series(conn, leg_sym, days, currency, fx) for leg_sym, _ in spec.weights]
    weights = [weight for _, weight in spec.weights]
    values, gains = _simulate(leg_prices, weights, days, money, late)
    returned, returns = _twr_series(leg_prices, weights, days, start)
    return Followed(Benchmark(spec.key, returned), values, gains, spec.kind, returns)


def _leg_series(
    conn: sqlite3.Connection,
    symbol: str,
    days: Sequence[date],
    currency: str,
    rates: Mapping[str, Sequence[Decimal]],
) -> list[Decimal]:
    found = conn.execute(
        "SELECT id, currency FROM instruments "
        "WHERE upper(?) IN (upper(symbol), upper(price_symbol)) "
        "AND type IN ('etf', 'stock', 'fund') ORDER BY id LIMIT 1",
        (symbol,),
    ).fetchone()
    if found is None:
        msg = "no close of it is stored"
        raise BenchmarkError(msg)
    closes = _closes(conn, int(found[0]), days[-1])
    if not closes or closes[0][0] > days[0]:
        msg = f"no close of it is stored on or before {days[0]}"
        raise BenchmarkError(msg)
    if closes[-1][0] <= days[0]:
        msg = f"no close of it is stored after {days[0]}"
        raise BenchmarkError(msg)
    native = networth.carried(closes, days)
    return networth.convert(native, str(found[1]), currency, rates)


def _simulate(
    leg_prices: Sequence[Sequence[Decimal]],
    weights: Sequence[Decimal],
    days: Sequence[date],
    money: Sequence[Decimal],
    late: Sequence[Decimal],
) -> tuple[tuple[Decimal, ...], tuple[Decimal, ...]]:
    units = [Decimal(0)] * len(weights)
    net_put_in = Decimal(0)
    values: list[Decimal] = []
    gains: list[Decimal] = []
    multi = len(weights) > 1
    for at, amount in enumerate(money):
        if multi and at > 0 and days[at].year != days[at - 1].year:
            units = _rebalance(units, weights, leg_prices, at - 1)
        at_close = late[at] if at and late else Decimal(0)
        early = amount - at_close
        prev = max(at - 1, 0)
        if early > 0:
            net_put_in += early
            units = [
                u + (early * w) / p[prev]
                for u, w, p in zip(units, weights, leg_prices, strict=True)
            ]
        else:
            at_close += early
        units, end_delta = _apply_close_flow(units, weights, leg_prices, at, at_close)
        net_put_in += end_delta
        worth = sum((u * p[at] for u, p in zip(units, leg_prices, strict=True)), Decimal(0))
        values.append(worth.quantize(_CENT) + 0)
        gains.append((worth - net_put_in).quantize(_CENT) + 0)
    return tuple(values), tuple(gains)


def _rebalance(
    units: list[Decimal],
    weights: Sequence[Decimal],
    leg_prices: Sequence[Sequence[Decimal]],
    price_idx: int,
) -> list[Decimal]:
    worth = sum((u * p[price_idx] for u, p in zip(units, leg_prices, strict=True)), Decimal(0))
    if worth <= 0:
        return units
    return [(worth * w) / p[price_idx] for w, p in zip(weights, leg_prices, strict=True)]


def _apply_close_flow(
    units: list[Decimal],
    weights: Sequence[Decimal],
    leg_prices: Sequence[Sequence[Decimal]],
    at: int,
    at_close: Decimal,
) -> tuple[list[Decimal], Decimal]:
    if at_close > 0:
        updated = [
            u + (at_close * w) / p[at] for u, w, p in zip(units, weights, leg_prices, strict=True)
        ]
        return updated, at_close
    if at_close < 0:
        worth = sum((u * p[at] for u, p in zip(units, leg_prices, strict=True)), Decimal(0))
        if worth <= -at_close:
            return [Decimal(0)] * len(weights), -worth
        scale = (worth + at_close) / worth
        return [u * scale for u in units], at_close
    return units, Decimal(0)


def _twr_series(
    leg_prices: Sequence[Sequence[Decimal]],
    weights: Sequence[Decimal],
    days: Sequence[date],
    start: int,
) -> tuple[Decimal, tuple[Decimal | None, ...]]:
    series: list[Decimal | None] = [None] * start
    units = [w / p[start] for w, p in zip(weights, leg_prices, strict=True)]
    multi = len(weights) > 1
    last = Decimal("0.00")
    series.append(last)
    for at in range(start + 1, len(days)):
        if multi and days[at].year != days[at - 1].year:
            units = _rebalance(units, weights, leg_prices, at - 1)
        worth = sum((u * p[at] for u, p in zip(units, leg_prices, strict=True)), Decimal(0))
        last = ((worth - 1) * 100).quantize(_CENT) + 0
        series.append(last)
    return last, tuple(series)


def _split_factor(on: date, splits: Sequence[tuple[date, int, int]]) -> Decimal:
    factor = Decimal(1)
    for split_day, numerator, denominator in splits:
        if split_day <= on:
            factor = factor * numerator / denominator
    return factor


def _closes(conn: sqlite3.Connection, instrument: int, last: date) -> list[tuple[date, Decimal]]:
    """Total-return close series up to `last`, adjusted for splits and reinvested cash dividends."""
    splits = [
        (date.fromisoformat(s_day), int(num), int(den))
        for s_day, num, den in conn.execute(
            "SELECT date, numerator, denominator FROM splits WHERE instrument_id = ? ORDER BY date",
            (instrument,),
        )
    ]
    dividends = [
        (date.fromisoformat(d_day), Decimal(amount))
        for d_day, amount in conn.execute(
            "SELECT date, amount FROM dividends WHERE instrument_id = ? ORDER BY date",
            (instrument,),
        )
    ]
    best: dict[date, Decimal] = {}
    for day_text, close in conn.execute(
        "SELECT date, close FROM prices WHERE instrument_id = ? AND date <= ? "
        "ORDER BY date, source <> 'manual'",
        (instrument, last.isoformat()),
    ):
        best.setdefault(date.fromisoformat(day_text), Decimal(close))
    if not best:
        return []
    first_day = next(iter(best))
    reinvest = Decimal(1)
    div_idx = 0
    found: list[tuple[date, Decimal]] = []
    for day, close in best.items():
        adj_close = close * _split_factor(day, splits)
        while div_idx < len(dividends) and dividends[div_idx][0] <= day:
            div_day, div_amount = dividends[div_idx]
            if div_day > first_day and adj_close > 0:
                adj_div = div_amount * _split_factor(div_day, splits)
                reinvest *= Decimal(1) + adj_div / adj_close
            div_idx += 1
        found.append((day, adj_close * reinvest))
    return found
