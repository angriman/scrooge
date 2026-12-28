"""What each holding returned: over the past month, this year, the past year and since it was
bought, what its sales realised, and what it paid. The rows of the holdings view open to it.

**A holding's return is measured as an account's is** (`performance`), the shares being all
it holds: what they are worth each day is what net worth counts for them (the quantity held
at the day's close, converted at the day's rate), and the money put into them or taken out of
them is what was paid for them and what they were sold for, on the day the trade was booked.
Cash paid for shares comes at the start of its day and earns that day (from the price paid to
the close); what a sale brings goes at its end. Shares moved in or out in kind are valued at
the close of their day, or at what the statement says they were worth when no close is
known, and come at its end, as do the shares held when the history starts. Shares in transit
to another account of the same person leave on the day they arrive, as net worth counts
them. **A dividend**, less the tax withheld from it, is taken out of the holding at the end of
the day it is booked: the return is a total return, dividends included, and not only the
change of the price. A dividend is the holding's when it is booked in the account that holds
it and its counterparty names the instrument, as the income view groups them (`payouts`).

The return is the time-weighted one, in percent over the range, and the amount the gain:
the worth at the end, less that at the start, less what was put in. A range other than since
bought is shown only for a holding held through all of it; one bought since has no return
over it, rather than one over a part of it that would read as one over all of it. Since
bought runs from the first day anything was held, which is the day the history starts for
shares already held then. A day that starts with less than 100 francs in the holding counts
for nothing (`performance.FLOOR`), as for an account: a holding that never had that much has
no return at all, and is said to be too small for one.

**Realised** is what the sales brought less what the lots they closed cost, first in, first
out, each lot at the rate of the day it was bought and each sale at the rate of its own day,
as `portfolio` counts the cost of the lots still held; shares moved out in kind realise
nothing. Not known when the lots a sale closed are not known (the history starts with shares
already held, or they came in without a price); nothing when nothing was ever sold, which is
said apart from a sale that realised nothing. **Unrealised** is the gain of `portfolio`:
what is held less what its lots cost.

A holding is one instrument in every account together, and only the positions held on the
last day count: a position sold out in another account is not listed, and neither are its
returns. Nothing here is stored and nothing here writes.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from scrooge import networth
from scrooge.categories import DIVIDENDS, WITHHOLDING_TAX
from scrooge.networth import LotTrade, Series, rates_on
from scrooge.payouts import holding_of, named_instruments
from scrooge.performance import Days, floors, instrument_ranges, on_day
from scrooge.portfolio import OpeningLot, Portfolio, Position, Split, lot_events, splits_through
from scrooge.storage import store
from scrooge.storage.bills import Event, fifo_costs, order_trades
from scrooge.storage.money import from_nano, to_nano
from scrooge.storage.store import committed_or_typed

PERIODS = ("1m", "ytd", "1y", "all")  # `all`: since bought
_CENT = Decimal("0.01")
_NANO = Decimal("1e-9")  # what a lot's cost is kept to, as `storage.bills` keeps it
_Moved = tuple[date, str, Decimal, bool]  # as `performance.instrument_ranges` reads it
_Key = tuple[str, str, str, str, str]  # owner, account, symbol, currency, asset


@dataclass(frozen=True, slots=True)
class Period:
    """What a holding returned over one of PERIODS."""

    first: date  # the first day counted
    percent: Decimal  # time-weighted, over the range
    amount: Decimal  # the gain, in the currency asked for


@dataclass(frozen=True, slots=True)
class Returns:
    """What one position, or one holding in every account, returned, in the currency asked
    for, to the cent."""

    periods: dict[str, Period | None]  # by PERIODS; None: not held through all of it
    realised: Decimal | None  # None: the lots of a sale are not known
    unrealised: Decimal | None  # None: the cost of what is held is not known
    dividends: Decimal  # received, before tax
    tax: Decimal  # withheld from them: negative, as stored
    sold: bool = False  # anything of it was ever sold: else nothing could be realised
    # Held, yet no day ever counts: it never started a day with `performance.FLOOR` francs
    # in it, so no range has a return (rather than one it was not held through)
    too_small: bool = False


@dataclass(frozen=True, slots=True)
class Found:
    positions: dict[Position, Returns] = field(default_factory=dict)
    # by symbol, currency and kind of asset, as `Portfolio.holdings` groups the positions
    holdings: dict[tuple[str, str, str], Returns] = field(default_factory=dict)


@dataclass(slots=True)
class _Of:
    """What one position is made of."""

    series: list[Series] = field(default_factory=list)
    moved: list[_Moved] = field(default_factory=list)
    realised: Decimal | None = Decimal(0)
    sold: bool = False
    dividends: Decimal = Decimal(0)
    tax: Decimal = Decimal(0)


@dataclass(frozen=True, slots=True)
class _Trade:
    account: int
    instrument: int
    lot: LotTrade
    in_kind: bool  # moved in or out in kind: no money changed hands
    is_option: bool = False
    multiplier: Decimal = Decimal(1)


def _moves(
    conn: sqlite3.Connection,
    trades: Sequence[_Trade],
    days: Sequence[date],
    market: networth.MarketData | None,
) -> Callable[[Sequence[_Trade]], list[tuple[date, Decimal, bool]]]:
    """What each of a position's trades moved, on its day: its cost, or for shares moved in
    kind their worth at that day's close. Shares in transit leave when they arrive elsewhere,
    as net worth counts them; what arrives after `days` is left out."""
    arrives = networth.transit_arrivals(conn, market)

    def moved_on(trade: _Trade) -> date:
        return arrives.get(trade.lot.event.txn_id, trade.lot.day)

    when = sorted({moved_on(t) for t in trades if t.in_kind and moved_on(t) <= days[-1]})
    closes = networth.closes_on(conn, when, market=market) if when else {}

    def of(its: Sequence[_Trade]) -> list[tuple[date, Decimal, bool]]:
        found = []
        for trade in its:
            day = moved_on(trade)
            if day > days[-1]:
                continue
            on = closes.get(trade.instrument) if trade.in_kind else None
            worth = (
                Decimal(trade.lot.event.quantity) * trade.multiplier * on[when.index(day)]
                if on
                else from_nano(trade.lot.event.cost_nano)
            )
            found.append((day, worth, trade.in_kind))
        return found

    return of


def run(
    conn: sqlite3.Connection,
    valued: networth.Valued | None,
    held: Portfolio,
    *,
    rates: Mapping[str, Sequence[Decimal]] | None = None,
    market: networth.MarketData | None = None,
) -> Found:
    """What each position of `held`, and each holding, returned (see the module); `valued` is
    what `held` was worked out from."""
    if valued is None or held.day is None:
        return Found()
    days, currency = valued.days, held.currency
    resolved_rates = rates_on(conn, days, market=market) if rates is None else rates
    accounts = store.account_names(conn)
    symbols = store.symbols(conn)
    positions = {(p.owner, p.account, p.symbol, p.currency, p.asset): p for p in held.positions}
    made_of: dict[_Key, _Of] = defaultdict(_Of)
    ids: dict[tuple[int, int], _Key] = {}
    for each in valued.series:
        if each.instrument_id is None:
            continue
        key = (
            each.owner,
            accounts[each.account_id],
            symbols[each.instrument_id],
            each.currency,
            each.asset,
        )
        if key in positions:
            made_of[key].series.append(each)
            ids[each.account_id, each.instrument_id] = key
    trades = _trades(conn, days)
    splits = splits_through(conn, days[-1])
    by_position: dict[_Key, list[_Trade]] = defaultdict(list)
    for trade in trades:
        if (trade.account, trade.instrument) in ids:
            by_position[ids[trade.account, trade.instrument]].append(trade)
    moves = _moves(conn, [t for t in trades if (t.account, t.instrument) in ids], days, market)
    opening_lots = _opening_lots(valued, ids, store.position_costs(conn))
    extra_days = sorted(
        {
            lot.rate_day
            for key, lot in opening_lots.items()
            if key in by_position
            and lot.rate_day is not None
            and (lot.rate_day < days[0] or lot.rate_day > days[-1])
        }
    )
    extra_rates = rates_on(conn, extra_days, market=market) if extra_days else {}
    extra = (extra_rates, {d: n for n, d in enumerate(extra_days)})
    for key, its in by_position.items():
        of, native = made_of[key], key[3]
        of.moved.extend((day, native, worth, in_kind) for day, worth, in_kind in moves(its))
        of.realised, of.sold = _realised(
            its,
            splits[its[0].instrument],
            days,
            native,
            currency=currency,
            rates=resolved_rates,
            opening=opening_lots.get(key),
            extra=extra,
        )
    _paid(conn, days, made_of, currency, resolved_rates)
    floor = floors(currency, resolved_rates, days)
    found = Found()
    for key, of in made_of.items():
        position = positions[key]
        found.positions[position] = _returns(
            [of], position.gain, days, currency=currency, rates=resolved_rates, floor=floor
        )
    for holding in held.holdings:
        parts = [
            made_of[key]
            for key in made_of
            if (key[2], key[3], key[4]) == (holding.symbol, holding.currency, holding.asset)
        ]
        found.holdings[holding.symbol, holding.currency, holding.asset] = _returns(
            parts, holding.gain, days, currency=currency, rates=resolved_rates, floor=floor
        )
    return found


def _returns(  # noqa: PLR0913  # positions, unrealised gain, days, currency, rates, and shared floor
    parts: Sequence[_Of],
    unrealised: Decimal | None,
    days: Sequence[date],
    *,
    currency: str,
    rates: Mapping[str, Sequence[Decimal]],
    floor: Days | None = None,
) -> Returns:
    """The returns of the positions `parts` together."""
    measured = instrument_ranges(
        [each for part in parts for each in part.series],
        [each for part in parts for each in part.moved],
        days,
        PERIODS,
        currency=currency,
        rates=rates,
        floor_days=floor,
    )
    periods = {
        name: None
        if found is None or found.twr is None
        else Period(found.since or days[0], found.twr, found.gain)
        for name, found in measured.items()
    }
    realised = [part.realised for part in parts]
    return Returns(
        periods,
        None if None in realised else _cents(sum((r or Decimal(0) for r in realised), Decimal(0))),
        unrealised,
        _cents(sum((part.dividends for part in parts), Decimal(0))),
        _cents(sum((part.tax for part in parts), Decimal(0))),
        sold=any(part.sold for part in parts),
        too_small=periods["all"] is None
        and any(each.values[-1] > 0 for part in parts for each in part.series),
    )


def _cents(amount: Decimal) -> Decimal:
    return amount.quantize(_CENT) + 0


def _trades(conn: sqlite3.Connection, days: Sequence[date]) -> list[_Trade]:
    """Every committed trade booked within `days`, ordered per position as lots close."""
    rows = conn.execute(
        "SELECT t.account_id, tr.instrument_id, t.booking_date, t.id, tr.quantity, tr.cost_nano, "  # noqa: S608  # only "?" marks and the fixed condition of `store.committed_or_typed` are interpolated
        "tr.price IS NOT NULL, t.kind = 'transfer', tr.position_effect, i.type = 'option', "
        "i.multiplier "
        "FROM trades tr JOIN transactions t ON t.id = tr.transaction_id "
        "JOIN instruments i ON i.id = tr.instrument_id "
        f"WHERE {committed_or_typed('t.statement_file_id')} AND t.booking_date BETWEEN ? AND ? "
        "ORDER BY t.booking_date, t.id",
        (days[0].isoformat(), days[-1].isoformat()),
    )
    grouped: dict[tuple[int, int], list[_Trade]] = defaultdict(list)
    for acct, inst, day, txn, qty, cost, priced, in_kind, effect, is_opt, mult in rows:
        grouped[int(acct), int(inst)].append(
            _Trade(
                int(acct),
                int(inst),
                LotTrade(
                    date.fromisoformat(day),
                    Event(str(txn), Decimal(qty), int(cost), str(effect)),
                    bool(priced),
                ),
                bool(in_kind),
                bool(is_opt),
                Decimal(mult) if mult is not None else Decimal(1),
            )
        )
    ordered: list[_Trade] = []
    for items in grouped.values():
        ordered.extend(
            order_trades(
                items,
                day=lambda trade: trade.lot.day,
                quantity=lambda trade: trade.lot.event.quantity,
                effect=lambda trade: trade.lot.event.effect,
                allow_short=items[0].is_option,
            )
        )
    return ordered


def _opening_lots(
    valued: networth.Valued,
    ids: Mapping[tuple[int, int], _Key],
    manual_costs: Mapping[tuple[int, int], store.ManualCost],
) -> dict[_Key, OpeningLot]:
    """Opening FIFO lots for positions with a `scope='opening'` manual cost basis."""
    found: dict[_Key, OpeningLot] = {}
    for each in valued.series:
        if each.instrument_id is None or each.opening_anchor is None:
            continue
        pair = (each.account_id, each.instrument_id)
        key = ids.get(pair)
        override = manual_costs.get(pair)
        if key is not None and override is not None and override.scope == "opening":
            found[key] = OpeningLot(
                each.opening_anchor.day,
                each.opening_anchor.quantity,
                to_nano(override.cost),
                override.day,
            )
    return found


def _opening_cost_in_currency(  # noqa: PLR0913  # amount, rate day, timeline, currencies, rate tables
    amount: Decimal,
    rate_day: date | None,
    days: Sequence[date],
    native: str,
    *,
    currency: str,
    rates: Mapping[str, Sequence[Decimal]],
    extra: tuple[Mapping[str, Sequence[Decimal]], Mapping[date, int]],
) -> Decimal:
    if rate_day is None:
        return on_day(amount, native, currency, rates, len(days) - 1)
    if days[0] <= rate_day <= days[-1]:
        return on_day(amount, native, currency, rates, (rate_day - days[0]).days)
    extra_rates, extra_index = extra
    return on_day(amount, native, currency, extra_rates, extra_index[rate_day])


def _realised(  # noqa: PLR0913  # trades, splits, timeline, conversion rates, and optional opening lot
    trades: Sequence[_Trade],
    splits: Sequence[Split],
    days: Sequence[date],
    native: str,
    *,
    currency: str,
    rates: Mapping[str, Sequence[Decimal]],
    opening: OpeningLot | None = None,
    extra: tuple[Mapping[str, Sequence[Decimal]], Mapping[date, int]] = ({}, {}),
) -> tuple[Decimal | None, bool]:
    """What the closing trades of `trades` brought less what their lots cost, first in first out,
    in `currency`, and whether anything was ever closed (sold/covered/expired)."""
    lots = [trade.lot for trade in trades]
    events, _ = lot_events(lots, splits, days[-1], opening=opening)
    allow_short = any(trade.is_option for trade in trades)
    converted: list[Event] = []
    at_cost: dict[str, Decimal] = {}
    if opening is not None:
        open_event = events[0]
        open_at = _opening_cost_in_currency(
            from_nano(open_event.cost_nano),
            opening.rate_day,
            days,
            native,
            currency=currency,
            rates=rates,
            extra=extra,
        )
        at_cost[open_event.txn_id] = open_at
        converted.append(
            Event(
                open_event.txn_id,
                open_event.quantity,
                to_nano(open_at.quantize(_NANO)),
                open_event.effect,
            )
        )
    trade_events = events[1:] if opening is not None else events
    for trade, event in zip(trades, trade_events, strict=True):
        at = on_day(
            from_nano(event.cost_nano), native, currency, rates, (trade.lot.day - days[0]).days
        )
        at_cost[event.txn_id] = at
        converted.append(
            Event(event.txn_id, event.quantity, to_nano(at.quantize(_NANO)), event.effect)
        )
    costs = fifo_costs(converted, allow_short=allow_short)
    closed = [
        (trade, event)
        for trade, event in zip(trades, trade_events, strict=True)
        if event.txn_id in costs and not trade.in_kind
    ]
    if not closed:
        return Decimal(0), False
    unpriced_open = any(
        not trade.lot.priced
        for trade, event in zip(trades, trade_events, strict=True)
        if event.txn_id not in costs
    )
    if unpriced_open:
        return None, True
    realised = Decimal(0)
    for _, event in closed:
        cost = costs[event.txn_id]
        if cost is None:
            return None, True
        proceeds = -at_cost[event.txn_id]
        realised += proceeds - from_nano(cost)
    return realised, True


def _paid(
    conn: sqlite3.Connection,
    days: Sequence[date],
    made_of: Mapping[_Key, _Of],
    currency: str,
    rates: Mapping[str, Sequence[Decimal]],
) -> None:
    """Add to each position what it paid: the dividends booked in its account whose
    counterparty names its instrument, and the tax withheld from them; each is also taken out
    of it at the end of its day. A row in a currency without a rate is left out."""
    named = named_instruments(conn)
    by_account: dict[tuple[str, str], list[_Key]] = defaultdict(list)
    for key in made_of:
        by_account[key[0], key[1]].append(key)
    rows = conn.execute(
        "SELECT owner, account, booking_date, currency, amount_nano, counterparty, category "
        "FROM committed_transactions WHERE category IN (?, ?) AND booking_date BETWEEN ? AND ?",
        (DIVIDENDS, WITHHOLDING_TAX, days[0].isoformat(), days[-1].isoformat()),
    )
    for owner, account, day, row_currency, nano, counterparty, category in rows:
        names = holding_of(str(counterparty or ""), named)
        keys = [key for key in by_account.get((owner, account), []) if key[2].upper() == names]
        if not keys or (row_currency != currency and not {row_currency, currency} <= rates.keys()):
            continue
        of = made_of[keys[0]]
        on = date.fromisoformat(day)
        amount = from_nano(nano)
        at = on_day(amount, str(row_currency), currency, rates, (on - days[0]).days)
        if category == WITHHOLDING_TAX:
            of.tax += at
        else:
            of.dividends += at
        of.moved.append((on, str(row_currency), -amount, False))
