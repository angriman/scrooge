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
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median

from scrooge import analysis, cashflow, categories, income, networth, query, spending
from scrooge.analysis import CENT, Converted
from scrooge.cashflow import _INVESTING, Counted
from scrooge.extractors.common import month_end
from scrooge.models import Kind
from scrooge.networth import DEFAULT_CURRENCY
from scrooge.storage import store
from scrooge.storage.money import from_nano

KINDS = ("category", "merchant", "account")  # what the transactions can be cut to
SORTS = ("latest", "largest")  # how context transactions can be ordered
DEFAULT_SORT = "latest"
MONTHS = 24  # shown, the last one included
MERCHANTS = 5  # listed for a category, the largest first
TRANSACTIONS = 8  # latest committed rows listed for an unscoped merchant
PERIOD_TRANSACTIONS = 20  # committed rows listed when scoped to a date range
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
class Leaf:
    name: str  # leaf category key
    count: int
    amount: Decimal


@dataclass(frozen=True, slots=True)
class PeriodSummary:
    """Totals and comparisons for a category or merchant over a selected `[first, last]` span."""

    first: date
    last: date
    total: Decimal
    count: int
    monthly: Decimal
    usual: Decimal | None  # median of the 12 months before `first`; None when not all known
    year_before: Decimal | None  # same span a year earlier; None when not all known


@dataclass(frozen=True, slots=True)
class Context:
    kind: str  # one of KINDS
    name: str  # as asked; a category by its key, a merchant as last written
    currency: str
    earned: bool  # the amounts are money earned, not spent
    months: tuple[Month, ...]  # oldest first; none when nothing is committed
    usual: Decimal | None  # the median of the twelve months before the last; None: not known
    through: date | None  # the last day committed for everyone shown; None: nothing is
    merchants: tuple[Merchant, ...] | None  # for a category only: the largest over the window/span
    transactions: tuple[query.Row, ...] | None = None
    total_transactions: int | None = None
    dual_side: bool = False  # category key on both expenses and income (excluding investing)
    range_first: date | None = None  # resolved active range start when scoped
    range_last: date | None = None  # resolved active range end when scoped
    period: PeriodSummary | None = None  # period summary when scoped (category or merchant)
    leaves: tuple[Leaf, ...] | None = None  # period-scoped subcategories for a parent category

    @property
    def net(self) -> bool:
        """Whether the amounts are a net flow, money in less money out: an account's."""
        return self.kind == "account"

    @property
    def this_month(self) -> Decimal | None:
        return self.months[-1].amount if self.months else None

    @property
    def partial(self) -> bool:
        """Whether the last month shown is not over in the statements committed."""
        return (
            self.through is not None
            and bool(self.months)
            and self.months[-1].first == self.through.replace(day=1)
            and self.through < month_end(self.through)
        )


def _validate_args(
    kind: str,
    side: str | None,
    first: date | None,
    last: date | None,
    sort: str,
) -> None:
    if kind not in KINDS:
        msg = f"{kind!r} is not one of {', '.join(KINDS)}"
        raise ValueError(msg)
    if side is not None and side not in categories.SIDES:
        msg = f"{side!r} is not one of {', '.join(categories.SIDES)}"
        raise ValueError(msg)
    if sort not in SORTS:
        msg = f"{sort!r} is not one of {', '.join(SORTS)}"
        raise ValueError(msg)
    if first is not None and last is not None and first > last:
        msg = "'from' must not be after 'to'"
        raise ValueError(msg)


def _is_dual_side(conn: sqlite3.Connection, kind: str, name: str) -> bool:
    """Whether a category key exists on both `expenses` and `income` (excluding investing keys
    like `trading` and `fees`, whose income side includes broker charges and rebates together)."""
    if kind != "category" or name in _INVESTING or name == categories.FEES:
        return False
    rows = conn.execute(
        "SELECT DISTINCT side FROM categories WHERE key = ? AND side IN ('expenses', 'income')",
        (name,),
    ).fetchall()
    return len(rows) > 1


def _resolve_range(
    first: date | None,
    last: date | None,
    earliest: date,
    through: date,
) -> tuple[date, date]:
    """Clamp optional `[first, last]` against committed history `[earliest, through]` without
    inverting spans outside history."""
    start = earliest if first is None else first
    if first is not None and (last is None or last >= earliest):
        start = max(start, earliest)
    end = through if last is None else last
    if last is not None and start <= through:
        end = min(end, through)
    if start > end:
        if first is None:
            start = end
        else:
            end = start
    return start, end


def _chart_months(
    earliest_month: date,
    through_month: date,
    range_first: date | None,
    range_last: date | None,
) -> list[date]:
    """Monthly chart buckets (oldest first): latest `MONTHS` when unscoped or when the active
    range fits inside them; anchored `MONTHS` around an earlier span; or full span if > `MONTHS`."""
    default_start = analysis.add_months(through_month, 1 - MONTHS)
    if range_first is None or range_last is None:
        return [analysis.add_months(through_month, n) for n in range(1 - MONTHS, 1)]
    r_start = range_first.replace(day=1)
    r_end = range_last.replace(day=1)
    if r_end < earliest_month or r_start > through_month:
        return [analysis.add_months(through_month, n) for n in range(1 - MONTHS, 1)]
    if r_start >= default_start and r_end <= through_month:
        return [analysis.add_months(through_month, n) for n in range(1 - MONTHS, 1)]
    span = analysis.months(r_start, r_end)
    if span > MONTHS:
        return [analysis.add_months(r_start, n) for n in range(span)]
    pad_before = (MONTHS - span) // 2
    win_start = analysis.add_months(r_start, -pad_before)
    win_end = analysis.add_months(win_start, MONTHS - 1)
    if win_start < earliest_month:
        win_start = earliest_month
        win_end = min(through_month, analysis.add_months(win_start, MONTHS - 1))
    total = analysis.months(win_start, win_end)
    return [analysis.add_months(win_start, n) for n in range(total)]


def _usual_before(
    sums: Mapping[date, Decimal],
    month: date,
    known: date | None,
    through: date,
) -> Decimal | None:
    """Median of the twelve complete months before `month`, or None when not all known."""
    first = month.replace(day=1)
    before = [analysis.add_months(first, n) for n in range(-12, 0)]
    if known is None or before[0] < known or month_end(before[-1]) > through:
        return None
    return median(sums.get(start, Decimal(0)) for start in before).quantize(CENT)


def _period_summary(
    found: analysis.Rows,
    sums: Mapping[date, Decimal],
    span: tuple[date, date],
    counts: Callable[[Counted], bool],
    *,
    earned: bool,
) -> tuple[list[Converted], PeriodSummary]:
    range_first, range_last = span
    through = found.through or range_last
    period_rows = [
        each
        for each in found.between(range_first, range_last)
        if each.day <= through and counts(each.row)
    ]

    def signed(each: Converted) -> Decimal:
        return each.amount if earned else -each.amount

    raw_total = sum((signed(each) for each in period_rows), Decimal(0))
    months_count = max(1, analysis.months(range_first, range_last))
    period_usual = _usual_before(sums, range_first, found.known, through)
    yb_start, yb_end = analysis.year_before(range_first), analysis.year_before(range_last)
    period_year_before: Decimal | None = None
    if found.known is not None and yb_start >= found.known and yb_end <= through:
        yb_rows = [each for each in found.between(yb_start, yb_end) if counts(each.row)]
        period_year_before = sum((signed(each) for each in yb_rows), Decimal(0)).quantize(CENT)
    return period_rows, PeriodSummary(
        first=range_first,
        last=range_last,
        total=raw_total.quantize(CENT),
        count=len(period_rows),
        monthly=(raw_total / months_count).quantize(CENT),
        usual=period_usual,
        year_before=period_year_before,
    )


def _leaves(
    conn: sqlite3.Connection,
    name: str,
    rows: Sequence[Converted],
    value: Callable[[Converted], Decimal],
    *,
    earned: bool,
) -> tuple[Leaf, ...] | None:
    """Period-scoped subcategory breakdown for a parent category, largest first; omitted when
    empty or when only a single leaf shares `name`."""
    by_leaf: dict[str, tuple[int, Decimal]] = {}
    for each in rows:
        count, total = by_leaf.get(each.row.leaf, (0, Decimal(0)))
        by_leaf[each.row.leaf] = (count + 1, total + value(each))
    if not by_leaf or (len(by_leaf) == 1 and name in by_leaf):
        return None
    ranks = store.category_ranks(conn)
    side_name = cashflow.INCOME if earned else cashflow.EXPENSES
    return tuple(
        sorted(
            (Leaf(leaf, count, total.quantize(CENT)) for leaf, (count, total) in by_leaf.items()),
            key=lambda leaf: (-leaf.amount, ranks.leaf(leaf.name, side_name)),
        )
    )


def _sum_by_month(flows: Sequence[tuple[date, Decimal]], through: date) -> dict[date, Decimal]:
    sums: dict[date, Decimal] = defaultdict(Decimal)
    for day, amount in flows:
        if day <= through:
            sums[day.replace(day=1)] += amount
    return sums


def run(  # noqa: PLR0913  # target, owner, currency, optional side, range, sort, and known owners
    conn: sqlite3.Connection,
    kind: str,
    name: str,
    *,
    owner: str | None = None,
    currency: str = DEFAULT_CURRENCY,
    side: str | None = None,
    first: date | None = None,
    last: date | None = None,
    sort: str = DEFAULT_SORT,
    known_owners: Collection[str] = (),
) -> Context:
    """`name`, a category, a merchant or an account (`kind`), of `owner` or of everyone, month
    by month in `currency`. When `side` (`expenses` or `income`) is given for a category or
    merchant, it decides whether the rows are read as spending or income (for keys on both sides,
    such as `uncategorized`, or counterparties that are both paid and received from). When
    `first` and/or `last` are given for a category or merchant, period totals, subcategories,
    top payees, and transactions are scoped to that span and the chart window is anchored so the
    span stays visible. Raises `query.QueryError` for an owner, an account or a category the
    database does not have; a merchant nothing was paid to or received from is only empty."""
    _validate_args(kind, side, first, last, sort)
    query.check_names(
        conn,
        query.Filter(
            owner=owner,
            account=name if kind == "account" else None,
            category=name if kind == "category" else None,
        ),
        known_owners=known_owners,
    )
    if kind == "category":  # named by its key or its label
        name = query.category_key(conn, name)
    dual_side = _is_dual_side(conn, kind, name)
    # Every counted row, so that the months known are those of the history, not only those
    # of the rows that match.
    found = analysis.rows(conn, owner, currency, lambda _: True, known_owners=known_owners)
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
            dual_side=dual_side,
        )
    through = found.through
    earliest = analysis.since(conn, owner) or through
    scoped = first is not None or last is not None
    range_first, range_last = (
        _resolve_range(first, last, earliest, through) if scoped else (None, None)
    )
    earliest_month = earliest.replace(day=1)
    starts = _chart_months(earliest_month, through.replace(day=1), range_first, range_last)
    window_end = min(through, month_end(starts[-1]))
    if kind == "account":
        flows = _flows(conn, name, owner, currency, (starts[0], window_end))
        sums = _sum_by_month(flows, through)
        return Context(
            kind,
            name,
            currency,
            earned,
            tuple(Month(start, sums[start].quantize(CENT)) for start in starts),
            _usual_before(sums, starts[-1], found.known, through),
            through,
            None,
            dual_side=dual_side,
            range_first=range_first,
            range_last=range_last,
        )

    counts = _matches(kind, name, earned=earned)

    def value(each: Converted) -> Decimal:
        return each.amount if earned else -each.amount

    matched = [each for each in found.rows if counts(each.row)]
    inside = [each for each in found.between(starts[0], window_end) if counts(each.row)]
    sums = _sum_by_month([(each.day, value(each)) for each in matched], through)
    written: str = name
    merchants: tuple[Merchant, ...] | None = None
    transactions: tuple[query.Row, ...] | None = None
    total_transactions: int | None = None
    period: PeriodSummary | None = None
    leaves: tuple[Leaf, ...] | None = None

    if range_first is not None and range_last is not None:
        period_rows, period = _period_summary(
            found, sums, (range_first, range_last), counts, earned=earned
        )
        total_transactions = len(period_rows)
        transactions = _context_transactions(conn, period_rows, PERIOD_TRANSACTIONS, sort=sort)
        if kind == "merchant":
            written = _written(period_rows or inside or matched, name)
        else:
            merchants = _merchants(period_rows, value)
            leaves = _leaves(conn, name, period_rows, value, earned=earned)
    elif kind == "merchant":
        written = _written(inside, name)
        total_transactions = len(matched)
        transactions = _context_transactions(conn, matched, TRANSACTIONS, sort=sort)
    else:
        merchants = _merchants(inside, value)

    return Context(
        kind,
        written,
        currency,
        earned,
        tuple(Month(start, sums[start].quantize(CENT)) for start in starts),
        _usual_before(sums, starts[-1], found.known, through),
        through,
        merchants,
        transactions,
        total_transactions,
        dual_side=dual_side,
        range_first=range_first,
        range_last=range_last,
        period=period,
        leaves=leaves,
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
    if category == categories.WITHHOLDING_TAX:
        return True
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


def _fetch_transactions(
    conn: sqlite3.Connection, ids: Sequence[str], *, limit: int | None
) -> tuple[query.Row, ...]:
    """Committed transactions among `ids`, newest first (optionally capped at `limit`)."""
    limit_sql = " LIMIT ?" if limit is not None else ""
    params: list[object] = [json.dumps(list(ids))]
    if limit is not None:
        params.append(limit)
    rows = conn.execute(
        "SELECT ct.id, ct.owner, ct.account, ct.date, ct.booking_date, ct.amount_nano, "  # noqa: S608  # only fixed LIMIT clause is interpolated
        "ct.currency, ct.description, ct.counterparty, ct.kind, ct.category, "
        "ct.category_parent, ct.category_side, ct.counterparty_owner, "
        "t.statement_file_id AS file "
        "FROM committed_transactions ct "
        "JOIN transactions t ON t.id = ct.id "
        "WHERE ct.id IN (SELECT value FROM json_each(?)) "
        "ORDER BY ct.date DESC, ct.booking_date DESC, ct.id DESC"
        f"{limit_sql}",
        params,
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


def _context_transactions(
    conn: sqlite3.Connection,
    rows: Sequence[Converted],
    limit: int,
    *,
    sort: str,
) -> tuple[query.Row, ...]:
    """Up to `limit` committed transactions among `rows`, ordered by `sort` (`latest` or
    `largest` by absolute converted amount)."""
    if not rows:
        return ()
    if sort == "latest":
        return _fetch_transactions(conn, [each.row.id for each in rows], limit=limit)
    ranked = sorted(rows, key=lambda each: (abs(each.amount), each.day), reverse=True)
    if len(ranked) > limit:
        cutoff = (abs(ranked[limit - 1].amount), ranked[limit - 1].day)
        ranked = [each for each in ranked if (abs(each.amount), each.day) >= cutoff]
    magnitudes = {each.row.id: abs(each.amount) for each in ranked}
    fetched = _fetch_transactions(conn, [each.row.id for each in ranked], limit=None)
    ordered = sorted(
        fetched,
        key=lambda row: (magnitudes[row.id], row.date, row.booking_date, row.id),
        reverse=True,
    )
    return tuple(ordered[:limit])
