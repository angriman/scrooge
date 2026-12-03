"""The payments that come back at a steady pace, subscriptions among them, and what they cost
a month: the panel of the cash-flow page.

Only money spent, as the cash-flow page counts it, is listed: a salary comes back each month
too, but it is not something one pays for, and neither is a standing transfer to one's own
broker or pension fund, or (for both people together) what the two pay each other. What each
costs a month is converted at the rate of the last day of the statements, the day the list is
as of, and rounded to the cent. Each payment is named as the cash flow names its merchant, so
the transactions page can list its rows by that name, when no other payee shares it.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from scrooge import cashflow, categories, networth, query, spending
from scrooge.analysis import CENT
from scrooge.storage import db, store
from scrooge.storage.money import to_nano


class RecurringError(Exception):
    """A recurring payment cannot be dismissed or restored."""


@dataclass(frozen=True, slots=True)
class Payment:
    """One recurrence, what its latest amount costs a month and per payment in the currency asked
    for; None when a rate is missing. `alone` when the merchant filter of the transactions, with
    its account and person, lists its own counterparty's rows and nobody else's."""

    found: query.Recurrence
    monthly: Decimal | None
    alone: bool = False
    category: str | None = None
    converted: Decimal | None = None


@dataclass(frozen=True, slots=True)
class Recurring:
    currency: str
    through: date | None  # the last day of the rows looked at; None: there are none
    active: tuple[Payment, ...]  # the most a month first
    ended: tuple[Payment, ...]  # the last paid most recently first
    monthly: Decimal | None  # what the active ones cost a month; None when a rate is missing
    errors: tuple[networth.MissingRateError, ...]  # one per currency without a rate
    dismissed: tuple[store.DismissedRecurrence, ...] = ()


def _category_label(row: query.Row, label: categories.Labels) -> str | None:
    """The localized label of `row`'s category as cash flow counts it; None when uncategorized."""
    if row.category is None:
        return None
    key = (
        categories.INTEREST_CHARGED
        if categories.charged(row.category, to_nano(row.amount))
        else row.category
    )
    return label(key)


@dataclass(frozen=True, slots=True)
class Inputs:
    """Pre-loaded transaction rows, detected recurrences, and counted cash-flow rows."""

    rows: Sequence[query.Row]
    recurrences: Sequence[query.Recurrence]
    counted: Sequence[cashflow.Counted]
    market: networth.MarketData | None = None
    by_owner: Mapping[str, Sequence[cashflow.Counted]] | None = None


def run(
    conn: sqlite3.Connection,
    *,
    owner: str | None,
    currency: str,
    language: str = categories.LANGUAGE,
) -> Recurring:
    """The recurring payments of `owner`, or of everyone, with their monthly cost in
    `currency`."""
    rows = query.run(conn, query.Filter(owner=owner)).rows
    inputs = Inputs(rows, query.recurrences(rows), cashflow.counted(conn, owner))
    return from_inputs(conn, inputs, owner=owner, currency=currency, language=language)


def from_inputs(
    conn: sqlite3.Connection,
    inputs: Inputs,
    *,
    owner: str | None,
    currency: str,
    language: str = categories.LANGUAGE,
) -> Recurring:
    """`run` reusing pre-loaded `inputs`."""
    dismissed = store.dismissed_recurrences(conn, owner)
    dismissed_ids = {each.id for each in dismissed}
    spent = {row.id for row in inputs.counted if spending.is_spent(row)}
    found = [
        group
        for group in inputs.recurrences
        if group.id not in dismissed_ids and group.latest.amount < 0 and group.latest.id in spent
    ]
    through = max((row.date for row in inputs.rows), default=None)
    errors: dict[str, networth.MissingRateError] = {}
    payments = []
    if found and through is not None:
        rates = networth.rates_on(conn, [through], market=inputs.market)
        alone = _alone(conn, found, inputs.by_owner)
        label = store.category_labels(conn, language=language)
        for group in found:
            cost: Decimal | None
            converted: Decimal | None
            try:
                cost = networth.convert([-group.monthly], group.latest.currency, currency, rates)[
                    0
                ].quantize(CENT)
                converted = networth.convert(
                    [-group.latest.amount], group.latest.currency, currency, rates
                )[0].quantize(CENT)
            except networth.MissingRateError as exc:
                cost = None
                converted = None
                errors.setdefault(str(exc), exc)
            payments.append(
                Payment(
                    group,
                    cost,
                    group.id in alone,
                    _category_label(group.latest, label),
                    converted,
                )
            )
    active = [each for each in payments if not each.found.ended]
    active.sort(key=lambda each: (each.monthly is None, -(each.monthly or 0), each.found.name))
    ended = sorted(
        (each for each in payments if each.found.ended), key=lambda each: each.found.last
    )[::-1]
    costs = [each.monthly for each in active]
    total = None if None in costs else sum((c for c in costs if c is not None), Decimal(0))
    return Recurring(
        currency, through, tuple(active), tuple(ended), total, tuple(errors.values()), dismissed
    )


def dismiss(conn: sqlite3.Connection, recurrence_id: str, now: datetime) -> query.Recurrence:
    """Mark the detected recurring payment `recurrence_id` as not recurring."""
    rows = query.run(conn, query.Filter()).rows
    group = next((each for each in query.recurrences(rows) if each.id == recurrence_id), None)
    if group is None:
        msg = f"no recurring payment with id {recurrence_id!r}"
        raise RecurringError(msg)
    with db.transaction(conn):
        owner = store.ensure_owner(conn, group.owner)
        store.dismiss_recurrence(
            conn,
            group.id,
            owner,
            account=group.account,
            name=group.name,
            every=group.every,
            dismissed_at=db.timestamp(now),
        )
    return group


def restore(conn: sqlite3.Connection, recurrence_id: str) -> None:
    """Restore a previously dismissed recurring payment."""
    with db.transaction(conn):
        if not store.restore_recurrence(conn, recurrence_id):
            msg = f"no dismissed recurring payment with id {recurrence_id!r}"
            raise RecurringError(msg)


def _alone(
    conn: sqlite3.Connection,
    found: list[query.Recurrence],
    by_owner: Mapping[str, Sequence[cashflow.Counted]] | None = None,
) -> set[str]:
    """The ids of the groups whose rows the transactions page lists by merchant, account and
    person: those whose name no other counterparty of that account is paid under. A name that is
    the account's own is never one: every expense that names nobody is given it."""
    payees: dict[tuple[str, str, str], set[str]] = {}
    for whose in {group.owner for group in found}:
        rows = (
            by_owner[whose]
            if by_owner is not None and whose in by_owner
            else cashflow.counted(conn, whose)
        )
        for row in rows:
            if spending.is_expense(row):
                key = (whose, row.account, spending.merchant(row).casefold())
                payees.setdefault(key, set()).add(row.counterparty.strip().casefold())
    return {
        group.id
        for group in found
        if group.name.casefold() != group.account.casefold()
        and payees.get((group.owner, group.account, group.name.casefold()))
        == {group.latest.counterparty.strip().casefold()}
    }
