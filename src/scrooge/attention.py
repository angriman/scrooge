"""What needs a look besides the statements: committed rows still in the category of those no
rule matched, and recurring payments that changed lately.

The rows to categorise are those in the config's `unmatched` category, counted per person:
an import puts there what no rule knew, so that it needs no review before it is committed,
and the rows wait there until someone gives them a category of their own.

A recurring payment changed when its price went up in the last two months, or when it came
for the first time in the last three (the cash-flow page calls it new over the same three:
a monthly payment is only known as one once it came three times). Both are judged against
the last day the person's committed statements cover, so that a person whose statements lag
behind the other's still sees their own changes, and only for payments still paid.

A rise counts only when it is a new price and not a bill that varies: a monthly payment must
have been paid at the new price at least twice (a phone or electricity bill rarely is), and
the rise must be at least 5% of the price before and at least 1 of the currency asked for a
month (a yearly payment's rise spread over twelve). When a rate is missing the 5% is all that
is asked. What changed is converted at the rate of the last day of the rows and rounded to
the cent.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from scrooge import categories, networth, query, recurring
from scrooge.analysis import CENT
from scrooge.extractors.common import month_end

UP_WITHIN = 2  # months in which a rise in price is news
NEW_WITHIN = 3  # months in which a payment that started is news
RISE_SHARE = Decimal("0.05")  # of the price before, at least, for a rise to count
RISE_MONTHLY = Decimal(1)  # of the currency asked for a month, at least
PAID_AT_NEW = 2  # monthly payments at the new price, at least


@dataclass(frozen=True, slots=True)
class Uncategorised:
    owner: str
    count: int


@dataclass(frozen=True, slots=True)
class Change:
    """A recurring payment that went up (`change` is by how much, a payment) or is new
    (`change` is what it costs, a payment); `change` is None when a rate is missing."""

    found: query.Recurrence
    kind: Literal["up", "new"]
    change: Decimal | None
    since: date  # the first payment at the new price, or the first payment of all
    alone: bool  # the transactions' merchant filter, with account and person, lists its rows


@dataclass(frozen=True, slots=True)
class Changes:
    currency: str
    changes: tuple[Change, ...]  # the latest first
    errors: tuple[networth.MissingRateError, ...]  # one per currency without a rate


def uncategorised(
    conn: sqlite3.Connection, owner: str | None, category: str
) -> tuple[Uncategorised, ...]:
    """How many committed rows of `owner`, or of each person, are still in `category` (falling
    back to `categories.UNSORTED` when `category` is empty), by name; nobody when the database
    has none of that name."""
    target = category.strip() or categories.UNSORTED
    try:
        rows = query.run(conn, query.Filter(owner=owner, category=target)).rows
    except query.QueryError:
        return ()
    counted = Counter(row.owner for row in rows)
    return tuple(Uncategorised(name, counted[name]) for name in sorted(counted))


def months_before(day: date, months: int) -> date:
    """The same day `months` months before `day`, or the last of that month when it is
    shorter."""
    index = day.year * 12 + day.month - 1 - months
    end = month_end(date(index // 12, index % 12 + 1, 1))
    return end.replace(day=min(day.day, end.day))


def _changed(
    found: query.Recurrence, through: date
) -> tuple[Literal["up", "new"], Decimal, date] | None:
    """Whether `found` went up or is new by `through`, by how much a payment (as paid,
    positive), and since when; None when neither. A rise is only judged here by its share of
    the price before; its size a month is judged once converted."""
    if found.first > months_before(through, NEW_WITHIN):
        return "new", -found.latest.amount, found.first
    # The payments at the latest price, back to the one before them; a payment in another
    # currency (from another pocket of the card) says nothing about the price.
    rows, latest = found.rows, found.latest
    same = 1
    while same < len(rows) and (rows[-same - 1].amount, rows[-same - 1].currency) == (
        latest.amount,
        latest.currency,
    ):
        same += 1
    if same == len(rows) or rows[-same - 1].currency != latest.currency:
        return None
    if found.every == "monthly" and same < PAID_AT_NEW:
        return None
    since, before = rows[-same].date, -rows[-same - 1].amount
    rise = -latest.amount - before
    if since <= months_before(through, UP_WITHIN) or rise < before * RISE_SHARE:
        return None
    return "up", rise, since


def changes(
    conn: sqlite3.Connection,
    *,
    owner: str | None,
    currency: str,
    active: Sequence[recurring.Payment] | None = None,
    market: networth.MarketData | None = None,
) -> Changes:
    """The recurring payments of `owner`, or of everyone, still paid that went up or started
    lately, with what changed in `currency`."""
    last = {person.name: person.last for person in query.people(conn)}
    payments = (
        recurring.run(conn, owner=owner, currency=currency).active if active is None else active
    )
    found = [
        (each, changed)
        for each in payments
        if (changed := _changed(each.found, last.get(each.found.owner) or each.found.through))
    ]
    listed: list[Change] = []
    errors: dict[str, networth.MissingRateError] = {}
    if found:
        rates = networth.rates_on(
            conn, [max(each.found.through for each, _ in found)], market=market
        )
        for each, (kind, paid, since) in found:
            group = each.found
            amount: Decimal | None
            try:
                amount = networth.convert([paid], group.latest.currency, currency, rates)[0]
                amount = amount.quantize(CENT)
            except networth.MissingRateError as exc:
                amount = None
                errors.setdefault(str(exc), exc)
            months = 1 if group.every == "monthly" else 12
            if kind == "up" and amount is not None and amount < RISE_MONTHLY * months:
                continue  # too small a rise to be news, once converted
            listed.append(Change(group, kind, amount, since, each.alone))
    listed.sort(key=lambda each: (each.since, each.found.name), reverse=True)
    return Changes(currency, tuple(listed), tuple(errors.values()))
