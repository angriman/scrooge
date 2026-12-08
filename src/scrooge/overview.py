"""The first page: net worth on the last day, what it is made of, and the largest holdings.

Nothing is worked out here that `networth` and `portfolio` do not already say: everything
is valued once (`networth.value`), and the figures are the last day of the one and the
positions of the other, cut and added up for one screen. Nothing here is stored and nothing
here writes.

**Shares are of net worth**, in percent to two decimals, shared out like the cents of
`portfolio` so that those of the kinds of asset, and those of the people, add up to exactly
100. What is owed (the card) is a negative line and has a negative share: the others then
add up to more than 100, and all of them to 100. When net worth is not above zero a share
says nothing, and there is none (None).

**A holding** is one instrument (its symbol and its currency) in one line of net worth,
whoever holds it and in whichever account: the same ETF at two brokers, or of two people,
is one row. Only the largest `TOP` are listed; `Overview.rest` is what the others add up
to, so that the two together are `portfolio`'s total of all securities.

**What is held** (`Overview.held`, the ring of the page) is every kind of asset above zero,
each with its share of their sum and not of net worth: shares of a whole that add up to
exactly 100. What is owed is not in it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from scrooge import networth, portfolio

TOP = 10  # how many holdings are listed
MIN_HOLDING_SHARE = Decimal(1)  # hide holdings below 1% of net worth unless all are below it
SPANS = (30, 365)  # the days back that net worth is compared with
_CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class Change:
    """Net worth against what it was `days` before the last day."""

    days: int
    before: Decimal | None  # None: the history is shorter than that
    amount: Decimal | None  # the last day less `before`
    percent: Decimal | None  # `amount` in percent of `before`; None unless that is above zero


@dataclass(frozen=True, slots=True)
class Part:
    """What one kind of asset, liquidity bucket, or person adds to net worth on the last day."""

    name: str
    value: Decimal
    share: Decimal | None  # of net worth, in percent (see the module)
    then: tuple[Decimal | None, ...] = ()  # one for each of `SPANS`; None: before the history


@dataclass(frozen=True, slots=True)
class CashPart:
    """What cash in one native currency adds to total cash on the last day."""

    name: str  # currency ISO code
    native: Decimal  # balance in its own currency, to the cent
    value: Decimal  # converted to `Overview.currency`, shared out to the cent
    share: Decimal | None  # of total cash, in percent; None unless total cash > 0


@dataclass(frozen=True, slots=True)
class Holding:
    """One instrument, in every account of everyone shown."""

    symbol: str
    name: str  # empty when none is stored
    asset: str  # the line of net worth it is part of
    value: Decimal
    share: Decimal | None  # of net worth, in percent
    currency: str = ""
    type: str = ""  # of the instrument: etf, stock, fund, bill or bond
    maturity: date | None = None  # bills and bonds


@dataclass(frozen=True, slots=True)
class Rest:
    """The holdings that are not among the largest."""

    count: int
    value: Decimal
    share: Decimal | None


@dataclass(frozen=True, slots=True)
class Overview:
    currency: str
    day: date | None  # the last day of `networth.run` for the same people; None: no such day
    total: Decimal  # net worth on `day`
    changes: tuple[Change, ...]  # one for each of `SPANS`
    assets: tuple[Part, ...]  # in the order of `networth.STACK`; those worth nothing are absent
    held: tuple[Part, ...]  # those of `assets` above zero, with shares of what is held
    people: tuple[Part, ...]  # by name; empty unless everyone is shown and they are several
    top: tuple[Holding, ...]  # by value (largest first), then symbol
    rest: Rest | None  # None: `top` is all of them
    securities: Part  # every holding together: `portfolio.Portfolio.total`
    worth: networth.NetWorth  # every day, of which the figures above are the last
    # the earliest last day the statements of those shown cover: what they held then is
    # valued on `day` at the latest closes (`networth.value`); None: no such day
    through: date | None = None
    liquidity: tuple[Part, ...] = ()  # in the order of `networth.LIQUIDITY`; zero absent
    cash: tuple[CashPart, ...] = ()  # by native currency, largest converted first; zero absent


def _shares(values: list[Decimal], total: Decimal) -> list[Decimal | None]:
    """Each value's part of `total` in percent; they add up to that of their sum."""
    if total <= 0:
        return [None] * len(values)
    return [*portfolio.shared_out([value * 100 / total for value in values])]


def _added(shares: list[Decimal | None]) -> Decimal | None:
    known = [share for share in shares if share is not None]
    return sum(known, Decimal(0)) if len(known) == len(shares) else None


def _parts(lines: dict[str, tuple[Decimal, ...]], total: Decimal) -> tuple[Part, ...]:
    last = {name: values[-1] for name, values in sorted(lines.items()) if values[-1]}
    shares = _shares(list(last.values()), total)
    return tuple(
        Part(name, value, share, tuple(networth.before(lines[name], days) for days in SPANS))
        for (name, value), share in zip(last.items(), shares, strict=True)
    )


def positive(parts: Sequence[Part]) -> tuple[Part, ...]:
    """Those of `parts` above zero, with shares of their own sum."""
    above = [part for part in parts if part.value > 0]
    shares = _shares(
        [part.value for part in above], sum((part.value for part in above), Decimal(0))
    )
    return tuple(
        Part(part.name, part.value, share) for part, share in zip(above, shares, strict=True)
    )


def _cash_parts(
    valued: networth.Valued,
    currency: str,
    rates: Mapping[str, Sequence[Decimal]],
) -> tuple[CashPart, ...]:
    """Cash on the last day by native currency, largest first in `currency`."""
    native: dict[str, Decimal] = {}
    for series in valued.series:
        if series.asset == networth.CASH:
            native[series.currency] = native.get(series.currency, Decimal(0)) + series.values[-1]
    nonzero = {code: amount for code, amount in native.items() if amount.quantize(_CENT)}
    if not nonzero:
        return ()
    last = {code: values[-1:] for code, values in rates.items()}
    exact = {
        code: networth.convert([amount], code, currency, last)[0]
        for code, amount in nonzero.items()
    }
    codes = sorted(nonzero, key=lambda code: (-exact[code], code))
    values = networth.shared_out([exact[code] for code in codes], _CENT)
    shares = _shares(values, sum(values, Decimal(0)))
    return tuple(
        CashPart(code, nonzero[code].quantize(_CENT), value, share)
        for code, value, share in zip(codes, values, shares, strict=True)
    )


def _change(total: tuple[Decimal, ...], days: int) -> Change:
    before = networth.before(total, days)
    if before is None:
        return Change(days, None, None, None)
    amount = total[-1] - before
    percent = (amount * 100 / before).quantize(_CENT) if before > 0 else None
    return Change(days, before, amount, percent)


def _holdings(
    held: portfolio.Portfolio, total: Decimal, top: int
) -> tuple[tuple[Holding, ...], Rest | None, Part]:
    """The largest `top` holdings, what is left, and every security together."""
    sums: dict[tuple[str, str, str], Decimal] = {}
    names: dict[tuple[str, str, str], str] = {}
    types: dict[tuple[str, str, str], str] = {}
    maturities: dict[tuple[str, str, str], date | None] = {}
    for position in held.positions:
        key = (position.symbol, position.currency, position.asset)
        sums[key] = sums.get(key, Decimal(0)) + position.value
        names[key] = names.get(key) or position.name
        types[key] = types.get(key) or position.type
        maturities[key] = maturities.get(key) or position.maturity
    largest = sorted(sums, key=lambda key: (-sums[key], key))
    # What is no security is shared out with them, so that every share is of net worth.
    *shares, _ = _shares([*(sums[key] for key in largest), total - held.total], total)
    holdings = [
        Holding(
            key[0],
            names[key],
            key[2],
            sums[key],
            share,
            currency=key[1],
            type=types[key],
            maturity=maturities[key],
        )
        for key, share in zip(largest, shares, strict=True)
    ]
    significant = [
        holding
        for holding in holdings
        if holding.share is None or abs(holding.share) >= MIN_HOLDING_SHARE
    ]
    pool = significant or holdings
    listed = pool[:top]
    listed_ids = {id(holding) for holding in listed}
    cut = [holding for holding in holdings if id(holding) not in listed_ids]
    rest = (
        Rest(
            len(cut),
            sum((holding.value for holding in cut), Decimal(0)),
            _added([holding.share for holding in cut]),
        )
        if cut
        else None
    )
    return tuple(listed), rest, Part("Securities", held.total, _added(shares))


def from_worth(
    conn: sqlite3.Connection,
    valued: networth.Valued,
    worth: networth.NetWorth,
    rates: Mapping[str, Sequence[Decimal]],
    *,
    top: int = TOP,
) -> Overview:
    """Build `Overview` from already-computed `valued`, `worth`, and `rates`."""
    currency = worth.currency
    held = portfolio.positions_with_rates(conn, valued, currency, rates)
    total = worth.total[-1]
    people = _parts(worth.by("owner"), total)
    largest, rest, securities = _holdings(held, total, top)
    by_asset = sorted(_parts(worth.by("asset"), total), key=lambda p: networth.STACK.index(p.name))
    by_liquidity = sorted(
        _parts(worth.by("liquidity"), total), key=lambda p: networth.LIQUIDITY.index(p.name)
    )
    return Overview(
        currency=currency,
        day=worth.days[-1],
        total=total,
        changes=tuple(_change(worth.total, days) for days in SPANS),
        assets=tuple(by_asset),
        held=positive(by_asset),
        people=people if len(people) > 1 else (),
        top=largest,
        rest=rest,
        securities=securities,
        worth=worth,
        through=valued.covered,
        liquidity=tuple(by_liquidity),
        cash=_cash_parts(valued, currency, rates),
    )


def empty(conn: sqlite3.Connection, currency: str = networth.DEFAULT_CURRENCY) -> Overview:
    """An empty overview in `currency` when nothing is committed for the requested scope."""
    worth = networth.worth_of(conn, None, currency)
    nothing = Part("", Decimal(0), None)
    return Overview(currency, None, Decimal(0), (), (), (), (), (), None, nothing, worth)


def run(
    conn: sqlite3.Connection,
    *,
    owner: str | None = None,
    currency: str = networth.DEFAULT_CURRENCY,
    top: int = TOP,
    frozen: Collection[networth.FrozenAccount] = (),
) -> Overview:
    """Net worth of `owner`, or of everyone, on the last day, and the `top` largest holdings."""
    valued = networth.value(conn, owner)
    if valued is None:
        return empty(conn, currency)
    rates = networth.rates_on(conn, valued.days)
    worth = networth.worth_of(conn, valued, currency, rates, frozen=frozen)
    return from_worth(conn, valued, worth, rates, top=top)
