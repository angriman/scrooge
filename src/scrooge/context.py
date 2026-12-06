"""One category, merchant or account over time: what the transactions page shows above the
rows when they are cut to exactly one of them.

For a category or a merchant the rows are those the cash-flow page counts, each converted at
the rate of its own day into one currency (plan decision 34), and are read as the cash flow
reads them: for a category of expenses or a spending merchant, money spent, a refund lowering it;
for a category of income or an income payer, money earned. A merchant is named as the cash flow
names it (`query.merchant`). An account is its net flow instead: money moved into it less money
moved out, each row converted at the rate of its day. Moves between one's own accounts and
exchanges count, and so do income and expenses (a salary, a purchase). What the money in it
earned or cost is left out: dividends, interest received or paid, fees, tax withheld and the
results of trading are a return, not money put in. So is buying and selling securities, a
bill's principal repaid too: that money stays inside the account, which holds what it bought.
A month above nothing is money put aside in it; one below, money taken out.

The months run up to the one of the last day committed, which is partial until its last day
is: statements come in after their month is over, so the month of today would read as
nothing spent. The usual month is the median of the twelve before it, when every person
shown has rows from the first of them on.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median

from scrooge import analysis, categories, income, networth, query, spending
from scrooge.analysis import CENT, Converted
from scrooge.cashflow import _INVESTING, Counted
from scrooge.extractors.common import month_end
from scrooge.models import Kind
from scrooge.networth import DEFAULT_CURRENCY
from scrooge.storage.money import from_nano

KINDS = ("category", "merchant", "account")  # what the transactions can be cut to
MONTHS = 24  # shown, the last one included
MERCHANTS = 5  # listed for a category, the largest first
TRANSACTIONS = 8  # latest committed rows listed for a merchant
_EARNED = "income"  # the side of the taxonomy whose categories are money earned
# Rows of an account that are no money moved in or out: what its money earned or cost, and
# securities bought and sold. Its net flow leaves them out.
_INSIDE = frozenset(
    {
        Kind.SECURITY_TRADE,
        Kind.TRADING,
        Kind.DIVIDEND,
        Kind.INTEREST,
        Kind.COMMISSION,
        Kind.TAX,
    }
)


@dataclass(frozen=True, slots=True)
class Month:
    first: date  # its first day
    amount: Decimal  # spent; earned for a category of income; the net flow for an account


@dataclass(frozen=True, slots=True)
class Merchant:
    name: str  # as last written
    amount: Decimal
    count: int


@dataclass(frozen=True, slots=True)
class Context:
    kind: str  # one of KINDS
    name: str  # as asked; a category by its key, a merchant as last written
    currency: str
    earned: bool  # the amounts are money earned, not spent
    months: tuple[Month, ...]  # MONTHS of them, oldest first; none when nothing is committed
    usual: Decimal | None  # the median of the twelve months before the last; None: not known
    through: date | None  # the last day committed for everyone shown; None: nothing is
    merchants: tuple[Merchant, ...] | None  # for a category only: the largest over the months
    transactions: tuple[query.Row, ...] | None = None  # for a merchant only: newest first
    total_transactions: int | None = None  # for a merchant only: all matching committed rows

    @property
    def net(self) -> bool:
        """Whether the amounts are a net flow, money in less money out: an account's."""
        return self.kind == "account"

    @property
    def this_month(self) -> Decimal | None:
        return self.months[-1].amount if self.months else None

    @property
    def partial(self) -> bool:
        """Whether the last month is not over in the statements committed."""
        return self.through is not None and self.through < month_end(self.through)


def run(  # noqa: PLR0913  # what to look up, whose, in what currency, and optional side
    conn: sqlite3.Connection,
    kind: str,
    name: str,
    *,
    owner: str | None = None,
    currency: str = DEFAULT_CURRENCY,
    side: str | None = None,
) -> Context:
    """`name`, a category, a merchant or an account (`kind`), of `owner` or of everyone, month
    by month in `currency`. When `side` (`expenses` or `income`) is given for a category or
    merchant, it decides whether the rows are read as spending or income (for keys on both sides,
    such as `uncategorized`, or counterparties that are both paid and received from). Raises
    `query.QueryError` for an owner, an account or a category the database does not have; a
    merchant nothing was paid to or received from is only empty."""
    if kind not in KINDS:
        msg = f"{kind!r} is not one of {', '.join(KINDS)}"
        raise ValueError(msg)
    if side is not None and side not in categories.SIDES:
        msg = f"{side!r} is not one of {', '.join(categories.SIDES)}"
        raise ValueError(msg)
    query.check_names(
        conn,
        query.Filter(
            owner=owner,
            account=name if kind == "account" else None,
            category=name if kind == "category" else None,
        ),
    )
    if kind == "category":  # named by its key or its label
        name = query.category_key(conn, name)
    # Every counted row, so that the months known are those of the history, not only those
    # of the rows that match.
    found = analysis.rows(conn, owner, currency, lambda _: True)
    earned = _earned_for(conn, found, kind, name, side)
    if found.through is None:
        return Context(
            kind,
            name,
            currency,
            earned,
            (),
            None,
            None,
            None,
            transactions=() if kind == "merchant" else None,
            total_transactions=0 if kind == "merchant" else None,
        )
    last = found.through.replace(day=1)
    starts = [analysis.add_months(last, n) for n in range(1 - MONTHS, 1)]
    written: str = name
    merchants: tuple[Merchant, ...] | None = None
    transactions: tuple[query.Row, ...] | None = None
    total_transactions: int | None = None
    if kind == "account":
        flows = _flows(conn, name, owner, currency, (starts[0], found.through))
    else:
        counts = _matches(kind, name, earned=earned)

        def value(each: Converted) -> Decimal:
            return each.amount if earned else -each.amount

        matched = [each for each in found.rows if counts(each.row)]
        inside = [each for each in found.between(starts[0], found.through) if counts(each.row)]
        flows = [(each.day, value(each)) for each in matched]
        if kind == "merchant":
            written = _written(inside, name)
            total_transactions = len(matched)
            transactions = _merchant_transactions(
                conn, [each.row.id for each in matched], TRANSACTIONS
            )
        if kind == "category":
            merchants = _merchants(inside, value)
    sums: dict[date, Decimal] = defaultdict(Decimal)
    for day, amount in flows:
        if day <= found.through:
            sums[day.replace(day=1)] += amount
    # The twelve months before the last, when every person shown has rows from the first on.
    before = [analysis.add_months(last, n) for n in range(-12, 0)]
    known = found.known is not None and before[0] >= found.known
    return Context(
        kind,
        written,
        currency,
        earned,
        tuple(Month(start, sums[start].quantize(CENT)) for start in starts),
        median(sums[start] for start in before).quantize(CENT) if known else None,
        found.through,
        merchants,
        transactions,
        total_transactions,
    )


def balance(
    conn: sqlite3.Connection,
    account: str,
    *,
    owner: str | None = None,
    currency: str = DEFAULT_CURRENCY,
) -> Decimal | None:
    """What `account` holds on the last day, in `currency`: of `owner`, or of everyone who has
    an account of that name (or multi-currency parent group), together. None when nothing is
    valued for it."""
    try:
        names = set(query.resolve_accounts(conn, account, owner))
    except query.QueryError:
        return None
    held = networth.balances(conn, networth.value(conn, owner), currency)
    found = [value for (_, name), value in held.items() if name in names]
    return sum(found, Decimal(0)) if found else None


def _folded(name: str) -> str:
    return " ".join(name.split()).casefold()


def _earned_for(
    conn: sqlite3.Connection,
    found: analysis.Rows,
    kind: str,
    name: str,
    side: str | None,
) -> bool:
    """Whether `kind`/`name` sums money earned rather than spent."""
    if kind == "category":
        return _is_earned(conn, name, side)
    if kind == "merchant":
        return _merchant_earned(found, name, side)
    return False


def _merchant_earned(found: analysis.Rows, name: str, side: str | None) -> bool:
    """Whether a merchant's context counts money earned rather than spent: explicit `side`
    wins; otherwise a merchant with income rows and no spending rows is read as earned."""
    if side is not None:
        return side == _EARNED
    if found.through is None:
        return False
    folded = _folded(name)
    has_income = False
    for each in found.rows:
        if each.day > found.through or spending.merchant(each.row).casefold() != folded:
            continue
        if spending.is_expense(each.row):
            return False
        if income.is_income(each.row):
            has_income = True
    return has_income


def _is_earned(conn: sqlite3.Connection, category: str, side: str | None = None) -> bool:
    """Whether `category` is one of income: what it adds up to is then money earned. When
    `side` is given, it overrides the default lookup (useful for keys on both sides)."""
    if side is not None:
        return side == _EARNED
    found = conn.execute(
        "SELECT 1 FROM categories WHERE key = ? AND side = ?", (category, _EARNED)
    ).fetchone()
    return found is not None


def _matches(kind: str, name: str, *, earned: bool) -> Callable[[Counted], bool]:
    """Which counted rows `name` adds up, as the cash flow counts them."""
    if kind == "category":
        if earned:
            return lambda row: income.is_income(row) and name in (row.top, row.leaf)
        return lambda row: spending.is_expense(row) and name in (row.top, row.leaf)
    if earned:
        folded = _folded(name)
        return lambda row: income.is_income(row) and spending.merchant(row).casefold() == folded
    return spending.spent_at(name)


def _flows(
    conn: sqlite3.Connection,
    account: str,
    owner: str | None,
    currency: str,
    days: tuple[date, date],
) -> list[tuple[date, Decimal]]:
    """The committed rows of `account` (of `owner`, or of everyone who has an account of that
    name) from the first to the last of `days` that move money in or out of it, oldest first:
    each day and amount in `currency`, at the rate of that day, signed as stored: money in
    above nothing, money out below. Only those days are converted, so that a rate missing
    before them leaves the chart alone."""
    wanted = query.Filter(first=days[0], last=days[1], owner=owner, account=account)
    by_currency: dict[str, list[query.Row]] = defaultdict(list)
    for row in query.run(conn, wanted).rows:
        if _moved(row):
            by_currency[row.currency].append(row)
    flows: list[tuple[date, Decimal]] = []
    for native, members in by_currency.items():
        rates = networth.rates_on(conn, [row.date for row in members])
        amounts = networth.convert([row.amount for row in members], native, currency, rates)
        flows.extend((row.date, amount) for row, amount in zip(members, amounts, strict=True))
    return sorted(flows, key=lambda flow: flow[0])


def _moved(row: query.Row) -> bool:
    """Whether `row` moves money into or out of its account (see the module)."""
    if row.kind in _INSIDE:
        return False
    # Income or an expense of investing (a bill's principal repaid) stays inside.
    return (row.category_parent or row.category) not in _INVESTING


def _written(rows: list[Converted], asked: str) -> str:
    """A merchant's name as last written; as asked when nothing was paid to it."""
    return spending.merchant(rows[-1].row) if rows else asked


def _merchants(
    rows: list[Converted], value: Callable[[Converted], Decimal]
) -> tuple[Merchant, ...]:
    """The MERCHANTS of `rows` (oldest first) that add up to the most, by `value`."""
    sums: dict[str, tuple[int, Decimal]] = {}
    names: dict[str, str] = {}
    for each in rows:  # oldest first: the last name written stays
        name = spending.merchant(each.row)
        count, total = sums.get(name.casefold(), (0, Decimal(0)))
        sums[name.casefold()] = (count + 1, total + value(each))
        names[name.casefold()] = name
    found = sorted(
        (Merchant(names[key], total.quantize(CENT), count) for key, (count, total) in sums.items()),
        key=lambda merchant: (-merchant.amount, merchant.name),
    )
    return tuple(found[:MERCHANTS])


def _merchant_transactions(
    conn: sqlite3.Connection, ids: Sequence[str], limit: int
) -> tuple[query.Row, ...]:
    """The newest `limit` committed transactions among `ids`."""
    if not ids:
        return ()
    rows = conn.execute(
        "SELECT ct.id, ct.owner, ct.account, ct.date, ct.booking_date, ct.amount_nano, "
        "ct.currency, ct.description, ct.counterparty, ct.kind, ct.category, "
        "ct.category_parent, ct.category_side, ct.counterparty_owner, "
        "t.statement_file_id AS file "
        "FROM committed_transactions ct "
        "JOIN transactions t ON t.id = ct.id "
        "WHERE ct.id IN (SELECT value FROM json_each(?)) "
        "ORDER BY ct.date DESC, ct.booking_date DESC, ct.id DESC "
        "LIMIT ?",
        (json.dumps(list(ids)), limit),
    ).fetchall()
    return tuple(
        query.Row(
            id=r["id"],
            owner=r["owner"],
            account=r["account"],
            date=date.fromisoformat(r["date"]),
            booking_date=date.fromisoformat(r["booking_date"]),
            amount=from_nano(r["amount_nano"]),
            currency=r["currency"],
            description=r["description"],
            counterparty=r["counterparty"],
            kind=Kind(r["kind"]),
            category=r["category"],
            category_parent=r["category_parent"],
            counterparty_owner=r["counterparty_owner"],
            file=r["file"],
            category_side=r["category_side"],
        )
        for r in rows
    )
