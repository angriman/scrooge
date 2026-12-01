from datetime import date
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from scrooge.storage.bills import Event, fifo_costs, open_lots, order_day, order_trades


def test_the_oldest_lots_are_closed_first() -> None:
    events = [
        Event("buy-1", Decimal(5000), 4_950_000_000),
        Event("buy-2", Decimal(5000), 4_960_000_000),
        Event("sale", Decimal(-3000)),
        Event("maturity", Decimal(-7000)),
    ]
    assert fifo_costs(events) == {"sale": 2_970_000_000, "maturity": 6_940_000_000}


def test_a_disposal_without_enough_lots_has_no_cost() -> None:
    events = [Event("buy", Decimal(5000), 4_950_000_000), Event("maturity", Decimal(-10000))]
    assert fifo_costs(events) == {"maturity": None}
    assert fifo_costs([Event("sale", Decimal(-1))]) == {"sale": None}


def test_a_lot_closed_in_parts_never_gives_up_more_or_less_than_it_cost() -> None:
    events = [Event("buy", Decimal(3), 1_000_000)] + [Event(f"s{n}", Decimal(-1)) for n in range(3)]
    costs = fifo_costs(events)
    assert costs == {"s0": 333_333, "s1": 333_334, "s2": 333_333}  # half-even, then the rest


LOTS = st.lists(
    st.tuples(st.integers(1, 50), st.integers(1, 10_000_000_000)), min_size=1, max_size=6
)


@given(LOTS, st.data())
def test_costs_handed_out_plus_what_is_left_equal_what_was_paid(
    lots: list[tuple[int, int]], data: st.DataObject
) -> None:
    held = sum(quantity for quantity, _ in lots)
    sales: list[int] = []
    while held and len(sales) < 8:
        sales.append(data.draw(st.integers(1, held)))
        held -= sales[-1]
    events = [Event(f"buy{n}", Decimal(q), cost) for n, (q, cost) in enumerate(lots)]
    events += [Event(f"sale{n}", Decimal(-q)) for n, q in enumerate(sales)]
    events.append(Event("rest", Decimal(-held)))
    costs = fifo_costs(events)
    assert all(cost is not None and cost >= 0 for cost in costs.values())
    assert sum(cost or 0 for cost in costs.values()) == sum(cost for _, cost in lots)


def test_short_option_lots_close_fifo_and_preserve_credit_sign() -> None:
    events = [
        Event("sto-1", Decimal(-2), -1_000_000_000_000, "open"),
        Event("sto-2", Decimal(-1), -600_000_000_000, "open"),
        Event("btc-1", Decimal(1), 400_000_000_000, "close"),
        Event("exp", Decimal(2), 0, "close"),
    ]
    assert fifo_costs(events, allow_short=True) == {
        "btc-1": -500_000_000_000,
        "exp": -1_100_000_000_000,
    }
    assert open_lots(events, allow_short=True) == []


def test_short_option_pre_history_close_does_not_invent_open_lot() -> None:
    # Explicit close with no open lots yields None and leaves no phantom opposite lot.
    events = [Event("btc-pre", Decimal(1), 125_000_000_000, "close")]
    assert fifo_costs(events, allow_short=True) == {"btc-pre": None}
    assert open_lots(events, allow_short=True) == []

    # Same-side close while short (e.g. sell-to-close on an unprinted long) also yields None.
    mixed = [
        Event("sto", Decimal(-1), -500_000_000_000, "open"),
        Event("stc-pre", Decimal(-1), 0, "close"),
    ]
    assert fifo_costs(mixed, allow_short=True) == {"stc-pre": None}
    assert open_lots(mixed, allow_short=True) == [("sto", Decimal(-1), -500_000_000_000)]

    # Explicit close exceeding open lots yields None and empties the lots.
    over = [
        Event("sto", Decimal(-1), -500_000_000_000, "open"),
        Event("btc-over", Decimal(2), 400_000_000_000, "close"),
    ]
    assert fifo_costs(over, allow_short=True) == {"btc-over": None}
    assert open_lots(over, allow_short=True) == []


def test_option_flip_through_zero_opens_residual_lot() -> None:
    # Flip from -1 short to +2 long in a single +3 trade (unspecified effect, e.g. IBKR C;O).
    events = [
        Event("sto", Decimal(-1), -300_000_000_000, "open"),
        Event("flip", Decimal(3), 900_000_000_000, ""),
    ]
    assert fifo_costs(events, allow_short=True) == {"flip": None}
    assert open_lots(events, allow_short=True) == [("flip", Decimal(2), 600_000_000_000)]

    # Flip from +1 long to -2 short in a single -3 trade.
    rev = [
        Event("bto", Decimal(1), 300_000_000_000, "open"),
        Event("flip", Decimal(-3), -900_000_000_000, ""),
    ]
    assert fifo_costs(rev, allow_short=True) == {"flip": None}
    assert open_lots(rev, allow_short=True) == [("flip", Decimal(-2), -600_000_000_000)]


@given(LOTS, st.data())
def test_short_option_costs_handed_out_equal_total_credits(
    lots: list[tuple[int, int]], data: st.DataObject
) -> None:
    held = sum(quantity for quantity, _ in lots)
    closes: list[int] = []
    while held and len(closes) < 8:
        closes.append(data.draw(st.integers(1, held)))
        held -= closes[-1]
    events = [Event(f"sto{n}", Decimal(-q), -cost, "open") for n, (q, cost) in enumerate(lots)]
    events += [Event(f"btc{n}", Decimal(q), 0, "close") for n, q in enumerate(closes)]
    if held:
        events.append(Event("rest", Decimal(held), 0, "close"))
    costs = fifo_costs(events, allow_short=True)
    assert all(cost is not None and cost <= 0 for cost in costs.values())
    assert sum(cost or 0 for cost in costs.values()) == -sum(cost for _, cost in lots)


def test_order_trades_respects_carried_inventory_on_same_day_flips_and_round_trips() -> None:
    d1, d10 = date(2026, 9, 1), date(2026, 9, 10)
    # Non-option (allow_short=False): buys always precede sells.
    sell_then_buy = [(d1, Event("sell", Decimal(-5), -500)), (d1, Event("buy", Decimal(5), 500))]
    non_opt = order_trades(
        sell_then_buy,
        day=lambda item: item[0],
        quantity=lambda item: item[1].quantity,
        effect=lambda item: item[1].effect,
        allow_short=False,
    )
    assert [e.txn_id for _, e in non_opt] == ["buy", "sell"]

    # Carrying LONG (+1), same-day SELL_TO_CLOSE (-1) + SELL_TO_OPEN (-1) closes before opening.
    long_to_short = [
        (d1, Event("bto", Decimal(1), 500_000_000_000, "open")),
        (d10, Event("sto", Decimal(-1), -700_000_000_000, "open")),
        (d10, Event("stc", Decimal(-1), -800_000_000_000, "close")),
    ]
    ordered = order_trades(
        long_to_short,
        day=lambda item: item[0],
        quantity=lambda item: item[1].quantity,
        effect=lambda item: item[1].effect,
        allow_short=True,
    )
    assert [e.txn_id for _, e in ordered] == ["bto", "stc", "sto"]
    events = [e for _, e in ordered]
    assert fifo_costs(events, allow_short=True) == {"stc": 500_000_000_000}
    assert open_lots(events, allow_short=True) == [("sto", Decimal(-1), -700_000_000_000)]

    # Carrying SHORT (-1), same-day BUY_TO_CLOSE (+1) + BUY_TO_OPEN (+1) closes before opening.
    short_to_long = [
        (d1, Event("sto", Decimal(-1), -800_000_000_000, "open")),
        (d10, Event("bto", Decimal(1), 600_000_000_000, "open")),
        (d10, Event("btc", Decimal(1), 500_000_000_000, "close")),
    ]
    ordered_rev = order_trades(
        short_to_long,
        day=lambda item: item[0],
        quantity=lambda item: item[1].quantity,
        effect=lambda item: item[1].effect,
        allow_short=True,
    )
    assert [e.txn_id for _, e in ordered_rev] == ["sto", "btc", "bto"]
    rev_events = [e for _, e in ordered_rev]
    assert fifo_costs(rev_events, allow_short=True) == {"btc": -800_000_000_000}
    assert open_lots(rev_events, allow_short=True) == [("bto", Decimal(1), 600_000_000_000)]

    # Flat day with pre-history short close (+1) + new long open (+1): close precedes open.
    pre_short, carried_after = order_day(
        [Event("bto", Decimal(1), 600, "open"), Event("btc", Decimal(1), 500, "close")],
        Decimal(0),
        quantity=lambda e: e.quantity,
        effect=lambda e: e.effect,
        allow_short=True,
    )
    assert ([e.txn_id for e in pre_short], carried_after) == (["btc", "bto"], Decimal(1))

    # Flat day with pre-history long close (-1) + new short open (-1): close precedes open.
    pre_long, carried_after_short = order_day(
        [Event("sto", Decimal(-1), -600, "open"), Event("stc", Decimal(-1), -500, "close")],
        Decimal(0),
        quantity=lambda e: e.quantity,
        effect=lambda e: e.effect,
        allow_short=True,
    )
    assert ([e.txn_id for e in pre_long], carried_after_short) == (["stc", "sto"], Decimal(-1))
