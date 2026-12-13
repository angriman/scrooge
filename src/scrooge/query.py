"""Find stored transactions: the one function behind `scrooge query` and the transactions page.

Only committed statements (and rows typed by hand) are read. Amounts stay in their own
currency, so every total is per currency: nothing is converted here.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from itertools import pairwise

from scrooge import categories
from scrooge.categories import Labels  # by its name: `Choices.categories` hides the module
from scrooge.extractors.common import month_end
from scrooge.models import CERTIFICATE_SOURCES, Kind
from scrooge.storage import store
from scrooge.storage.money import from_nano, to_nano

# Inside `Row`, `date` names the field: later annotations need another name for the type.
_Date = date


class QueryError(Exception):
    """A filter names an owner, an account or a category the database does not have."""


# The directions a filter can narrow to: inflows (`amount > 0`) or outflows (`amount < 0`).
DIRECTIONS: tuple[str, ...] = ("in", "out")
# Kinds that represent moves between accounts, FX exchanges, or internal settlements
# (kept in lockstep with `cashflow._NOT_COUNTED`).
TRANSFER_KINDS: tuple[Kind, ...] = (Kind.TRANSFER, Kind.FX, Kind.INTERNAL)
_TRANSFER_KINDS = frozenset(TRANSFER_KINDS)
_TRANSFER_KIND_JSON = json.dumps([kind.value for kind in TRANSFER_KINDS])
_TRANSFER_SIDE = "transfer"


@dataclass(frozen=True, slots=True)
class Filter:
    """What to look for; every field left alone matches everything.

    `first` and `last` are both included and are compared with the real date, or with the
    booking date when `booking` is set. `category` is a name at either level of the taxonomy:
    a top-level category stands for all its leaves. `kinds` keeps the rows of any of them, as
    `kind` does those of one. `at_least` and `at_most` bound the size of the amount, whatever
    its sign. `account_kinds` keeps the rows of the accounts of those kinds (`ACCOUNTS` names
    them in groups). `text` is looked for in the counterparty and the description, ignoring case.
    `merchant` is who was paid as the cash flow names them (`merchant`), ignoring case, and
    keeps only what the cash flow counts as spent there: no income, transfer, trade or money
    paid back. `direction` keeps only inflows (`"in"`, `amount > 0`) or outflows (`"out"`,
    `amount < 0`). `exclude_transfers` leaves out moves between accounts, FX exchanges,
    internal settlements, and rows whose category has side `"transfer"`.
    """

    first: date | None = None
    last: date | None = None
    booking: bool = False
    owner: str | None = None
    account: str | None = None
    category: str | None = None
    kind: Kind | None = None
    kinds: tuple[Kind, ...] = ()
    at_least: Decimal | None = None
    at_most: Decimal | None = None
    text: str = ""
    merchant: str | None = None
    account_kinds: tuple[str, ...] = ()
    direction: str = ""
    exclude_transfers: bool = False

    def __post_init__(self) -> None:
        if self.direction not in ("", *DIRECTIONS):
            msg = f"direction must be one of {DIRECTIONS} or ''"
            raise ValueError(msg)


# The kinds of account a filter can be cut to, by the name the address gives them: a broker's
# statements feed two kinds, one for its cash and one for what it holds.
ACCOUNTS: dict[str, tuple[str, ...]] = {
    "broker": ("broker_cash", "broker_securities"),
    "bank": ("bank",),
    "card": ("card",),
}

_FEES = frozenset({Kind.COMMISSION, Kind.TAX, Kind.INTEREST})
_KINDS = {kind.value: kind for kind in Kind}


def merchant(kind: Kind, account: str, counterparty: str) -> str:
    """Who was paid: the counterparty up to its first comma, without digits or signs; the
    account for a fee, a tax, interest, or a row that names nobody."""
    if kind in _FEES:
        return account
    return " ".join(merchant_words(counterparty)) or account


def merchant_words(text: str) -> list[str]:
    """The words of `text` that name who was paid: its runs of letters, up to its first comma
    (an address or a place follows it)."""
    return re.findall(r"[^\W\d_]+", text.partition(",")[0])


@dataclass(frozen=True, slots=True)
class Row:
    id: str
    owner: str
    account: str
    date: date
    booking_date: _Date
    amount: Decimal
    currency: str
    description: str
    counterparty: str
    kind: Kind
    category: str | None  # None only for rows of kind `internal`
    category_parent: str | None
    counterparty_owner: str | None
    file: int | None = None  # the statement file it came from; None for a row typed by hand
    category_side: str | None = None


def is_transfer(row: Row) -> bool:
    """Whether `row` is a move between accounts, FX exchange, or internal settlement."""
    return row.kind in _TRANSFER_KINDS or row.category_side == _TRANSFER_SIDE


@dataclass(frozen=True, slots=True)
class Sum:
    """What the rows of one period and one currency add up to."""

    period: str  # "2025", "2025-05", or "" for the whole result
    currency: str
    count: int
    total: Decimal
    money_in: Decimal = Decimal(0)
    money_out: Decimal = Decimal(0)
    transfer_in: Decimal = Decimal(0)
    transfer_out: Decimal = Decimal(0)
    transfer_count: int = 0

    @property
    def cashflow_in(self) -> Decimal:
        """Non-transfer positive inflows (`>= 0`)."""
        return self.money_in - self.transfer_in

    @property
    def cashflow_out(self) -> Decimal:
        """Non-transfer negative outflows (`<= 0`)."""
        return self.money_out - self.transfer_out

    @property
    def transfers(self) -> Decimal:
        """Signed net of transfer, FX, and internal rows (`transfer_in + transfer_out`)."""
        return self.transfer_in + self.transfer_out


@dataclass(frozen=True, slots=True)
class Result:
    rows: tuple[Row, ...]  # by the date the filter compares, oldest first
    totals: tuple[Sum, ...]  # one per currency
    by_year: tuple[Sum, ...]
    by_month: tuple[Sum, ...]


@dataclass(frozen=True, slots=True)
class Person:
    """One person and how much of their history the pages can show."""

    name: str
    committed: int  # statements
    # The first and last day committed statements cover, a pension certificate's one day not
    # counted; None: there is none.
    first: date | None
    last: date | None
    staged: int  # statements staged and not yet committed
    transactions: int  # of committed statements


def has_data(conn: sqlite3.Connection) -> bool:
    """Whether any committed statement or manual balance/position exists in the database."""
    row = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM statement_files WHERE committed_at IS NOT NULL) "
        "OR EXISTS (SELECT 1 FROM balances WHERE source = 'manual') "
        "OR EXISTS (SELECT 1 FROM positions WHERE source = 'manual')"
    ).fetchone()
    return bool(row and row[0])


def people(conn: sqlite3.Connection) -> tuple[Person, ...]:
    """Everyone in the database, by name."""
    found = conn.execute(
        "SELECT o.name, "
        "count(f.id) FILTER (WHERE f.committed_at IS NOT NULL) AS committed, "
        "min(f.period_start) FILTER (WHERE f.committed_at IS NOT NULL "
        "AND f.source NOT IN (?, ?)) AS first, "
        "max(f.period_end) FILTER (WHERE f.committed_at IS NOT NULL "
        "AND f.source NOT IN (?, ?)) AS last, "
        "count(f.id) FILTER (WHERE f.committed_at IS NULL) AS staged, "
        "(SELECT count(*) FROM committed_transactions t WHERE t.owner = o.name) AS transactions "
        "FROM owners o LEFT JOIN statement_files f ON f.owner_id = o.id "
        "GROUP BY o.id ORDER BY o.name",
        CERTIFICATE_SOURCES * 2,
    ).fetchall()
    return tuple(
        Person(
            name=r["name"],
            committed=r["committed"],
            first=r["first"] and date.fromisoformat(r["first"]),
            last=r["last"] and date.fromisoformat(r["last"]),
            staged=r["staged"],
            transactions=r["transactions"],
        )
        for r in found
    )


_BUILT_IN = categories.Labels()  # the labels of the taxonomy alone
_CODE = re.compile(r"(.+) [A-Z]{3}")  # an account named by its stem and a currency's code
# Sources whose rows are booked on another institution's account (matches staging._BOOKED_ON).
_CANONICAL_SOURCE = {"revolut_savings": "revolut"}


def canonical_source(source: str | None) -> str | None:
    """The institution source that owns `source` (e.g. `revolut_savings` -> `revolut`)."""
    if source is None:
        return None
    return _CANONICAL_SOURCE.get(source, source)


def service_groups(
    conn: sqlite3.Connection, owner: str | None = None
) -> dict[tuple[str, str], tuple[str, ...]]:
    """Multi-currency service account groups, keyed by `(owner, stem)` -> sorted member names.

    Accounts of one `(owner, stem, canonical_source)` named `<stem> <CCC>` (three capitals)
    group under `stem` when at least two currencies exist, `(owner, stem)` is not itself a
    booked account of that owner, no other canonical source shares `(owner, stem)`, and their
    statement files do not carry conflicting non-empty `account_number`s.
    """
    acct_rows = conn.execute(
        "SELECT o.name, a.name, a.source FROM accounts a JOIN owners o ON o.id = a.owner_id "
        "WHERE o.name = coalesce(?, o.name) ORDER BY o.name, a.name",
        (owner,),
    ).fetchall()
    num_rows = conn.execute(
        "SELECT DISTINCT o.name, a.name, f.account_number "
        "FROM statement_accounts s JOIN statement_files f ON f.id = s.statement_file_id "
        "JOIN accounts a ON a.id = s.account_id JOIN owners o ON o.id = a.owner_id "
        "WHERE o.name = coalesce(?, o.name) AND f.account_number <> ''",
        (owner,),
    ).fetchall()
    raw_names = {(str(r[0]), str(r[1])) for r in acct_rows}
    numbers: dict[tuple[str, str], set[str]] = {}
    for acct_owner, acct_name, number in num_rows:
        numbers.setdefault((str(acct_owner), str(acct_name)), set()).add(str(number))
    candidates: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for acct_owner, acct_name, source in acct_rows:
        canon = canonical_source(source)
        matched = _CODE.fullmatch(str(acct_name)) if canon is not None else None
        if matched is None:
            continue
        stem = matched[1]
        if (str(acct_owner), stem) in raw_names:
            continue
        candidates.setdefault((str(acct_owner), stem), []).append((str(acct_name), canon or ""))
    found: dict[tuple[str, str], tuple[str, ...]] = {}
    for (acct_owner, stem), items in candidates.items():
        names = tuple(sorted({name for name, _ in items}))
        if len(names) < 2 or len({src for _, src in items}) != 1:
            continue
        acct_nums = {num for name in names for num in numbers.get((acct_owner, name), ())}
        if len(acct_nums) > 1:
            continue
        found[acct_owner, stem] = names
    return found


def resolve_accounts(
    conn: sqlite3.Connection, name: str, owner: str | None = None
) -> tuple[str, ...]:
    """The booked account names `name` stands for (for `owner`, or everyone without one):
    an exact booked account, a multi-currency service parent group, or both across owners.
    Raises `QueryError` when nothing matches."""
    exact = (
        conn.execute(
            "SELECT 1 FROM accounts a JOIN owners o ON o.id = a.owner_id "
            "WHERE a.name = ?1 AND o.name = coalesce(?2, o.name)",
            (name, owner),
        ).fetchone()
        is not None
    )
    matched: set[str] = {name} if exact else set()
    for (_, stem), parts in service_groups(conn, owner).items():
        if stem == name:
            matched.update(parts)
    if not matched:
        whose = f" of {owner}" if owner else ""
        msg = f"no account named {name!r}{whose}"
        raise QueryError(msg)
    return tuple(sorted(matched))


@dataclass(frozen=True, slots=True)
class AccountGroup:
    """One selectable account or multi-currency parent group for filters."""

    name: str
    parts: tuple[str, ...]  # booked account names; `(name,)` when standalone


@dataclass(frozen=True, slots=True)
class Choices:
    """What the account and category filters can be set to."""

    accounts: tuple[str, ...]
    # A heading and the keys under it: each top-level expense category followed by its
    # leaves, then income, then transfers (`HEADINGS`, headings of their own).
    categories: tuple[tuple[str, tuple[str, ...]], ...]
    # The same without the top-level keys: what a transaction can be given.
    leaves: tuple[tuple[str, tuple[str, ...]], ...]
    # The top-level categories of the expenses: what a new expense category can go under.
    groups: tuple[str, ...] = ()
    # The label of each key, and of each heading.
    label: Labels = _BUILT_IN
    # Grouped account choices (multi-currency parent -> parts, plus standalone accounts).
    account_groups: tuple[AccountGroup, ...] = ()


HEADINGS = {"income": "Income", "transfer": "Transfer"}  # the sides without groups


def _account_groups(conn: sqlite3.Connection, owner: str | None) -> tuple[AccountGroup, ...]:
    """Selectable accounts grouped by multi-currency service parent, keeping ungrouped
    single-currency accounts visible even when another owner has a grouped service."""
    acct_rows = conn.execute(
        "SELECT o.name, a.name FROM accounts a JOIN owners o ON o.id = a.owner_id "
        "WHERE o.name = coalesce(?, o.name) ORDER BY o.name, a.name",
        (owner,),
    ).fetchall()
    groups = service_groups(conn, owner)
    grouped_members = {
        (acct_owner, part) for (acct_owner, _), parts in groups.items() for part in parts
    }
    by_name: dict[str, set[str]] = {}
    for (_, stem), parts in groups.items():
        by_name.setdefault(stem, set()).update(parts)
    covered_parts = {part for parts in by_name.values() for part in parts}
    for acct_owner, acct_name in acct_rows:
        pair = (str(acct_owner), str(acct_name))
        name = str(acct_name)
        if pair not in grouped_members and name not in covered_parts:
            by_name.setdefault(name, set()).add(name)
    return tuple(
        AccountGroup(name, tuple(sorted(parts))) for name, parts in sorted(by_name.items())
    )


def _insert_after(target: list[str], after: str, items: Sequence[str]) -> None:
    """Insert `items` right after `after` in `target`, or at the end when `after` is absent."""
    pos = target.index(after) + 1 if after in target else len(target)
    target[pos:pos] = items


def choices(
    conn: sqlite3.Connection, owner: str | None = None, language: str = categories.LANGUAGE
) -> Choices:
    """The accounts of `owner` (of everyone without one) and the whole taxonomy, by key."""
    accounts = conn.execute(
        "SELECT DISTINCT a.name FROM accounts a JOIN owners o ON o.id = a.owner_id "
        "WHERE o.name = coalesce(?, o.name) ORDER BY a.name",
        (owner,),
    ).fetchall()
    found = conn.execute(
        "SELECT c.key AS name, c.side, p.key AS parent FROM categories c "  # noqa: S608  # only fixed text is interpolated
        f"LEFT JOIN categories p ON p.id = c.parent_id ORDER BY {store.TAXONOMY_ORDER}"
    ).fetchall()
    groups: dict[str, list[str]] = {}
    leaves: dict[str, list[str]] = {}
    inv_income: list[str] = []
    for r in found:
        name, side, parent = str(r["name"]), str(r["side"]), r["parent"]
        if side == "income" and name in categories.DUAL_SIDE_SYSTEM_LEAVES:
            continue
        if side == "income" and name in categories.INVESTMENT_INCOME_LEAVES:
            inv_income.append(name)
            continue
        top = side == "expenses" and parent is None
        heading = str(parent) if parent is not None else (name if top else HEADINGS[side])
        names = groups.setdefault(heading, [])
        if name not in names:  # a leaf of the key of its parent is one choice
            names.append(name)
        if not top:
            leaves.setdefault(heading, []).append(name)
    if inv_income:
        _insert_after(
            groups.setdefault(categories.GROUP_INVESTMENTS, []), categories.INVESTMENTS, inv_income
        )
        _insert_after(
            leaves.setdefault(categories.GROUP_INVESTMENTS, []), categories.INVESTMENTS, inv_income
        )
    # Found under Banking, as the cash flow counts it, though no row is given it.
    groups.get(categories.GROUP_BANKING, []).append(categories.INTEREST_CHARGED)
    return Choices(
        tuple(r["name"] for r in accounts),
        tuple((heading, tuple(names)) for heading, names in groups.items()),
        tuple((heading, tuple(names)) for heading, names in leaves.items()),
        tuple(r["name"] for r in found if r["side"] == "expenses" and r["parent"] is None),
        store.category_labels(conn, language=language),
        _account_groups(conn, owner),
    )


def span(text: str) -> tuple[date, date]:
    """The first and last day of `2025`, of `2025-05`, or `2025-05-17` twice.

    Raises ValueError for anything else.
    """
    if len(text) == 4:
        return date(int(text), 1, 1), date(int(text), 12, 31)
    if len(text) == 7:
        first = date.fromisoformat(f"{text}-01")
        return first, month_end(first)
    day = date.fromisoformat(text)
    return day, day


_CHARGED = f"(c.key = '{categories.INTEREST}' AND t.amount_nano < 0)"
_INVESTMENT_LEAVES = (
    f"c.key IN ('{categories.INVESTMENTS}', '{categories.DIVIDENDS}', "
    f"'{categories.INTEREST}', '{categories.TRADING}', '{categories.WITHHOLDING_TAX}')"
)
_CATEGORY = f"CASE WHEN {_CHARGED} THEN '{categories.INTEREST_CHARGED}' ELSE c.key END"
_PARENT = (
    f"CASE WHEN {_CHARGED} THEN '{categories.GROUP_BANKING}' "
    f"WHEN {_INVESTMENT_LEAVES} THEN '{categories.GROUP_INVESTMENTS}' "
    "ELSE p.key END"
)


def category_key(conn: sqlite3.Connection, name: str) -> str:
    """The key of the category `name` means, by its key or its label (`store.category_key`):
    `categories.INTEREST_CHARGED` too, which no row is given but the cash flow counts by."""
    if categories.key(name) == categories.INTEREST_CHARGED:
        return categories.INTEREST_CHARGED
    return store.category_key(conn, name)


def _fetch_rows(
    conn: sqlite3.Connection,
    wanted: Filter,
    resolved_accounts: tuple[str, ...] | None,
    column: str,
) -> list[sqlite3.Row]:
    conditions: list[tuple[str, object]] = [
        (f"t.{column} >= ?", wanted.first and wanted.first.isoformat()),
        (f"t.{column} <= ?", wanted.last and wanted.last.isoformat()),
        ("o.name = ?", wanted.owner),
        (
            "a.name IN (SELECT value FROM json_each(?))",
            json.dumps(list(resolved_accounts)) if resolved_accounts is not None else None,
        ),
        (f"? IN ({_CATEGORY}, {_PARENT})", wanted.category),
        ("t.kind = ?", wanted.kind and wanted.kind.value),
        (
            "t.kind IN (SELECT value FROM json_each(?))",
            json.dumps([kind.value for kind in wanted.kinds]) if wanted.kinds else None,
        ),
        (
            "a.kind IN (SELECT value FROM json_each(?))",
            json.dumps(list(wanted.account_kinds)) if wanted.account_kinds else None,
        ),
        ("abs(t.amount_nano) >= ?", None if wanted.at_least is None else to_nano(wanted.at_least)),
        ("abs(t.amount_nano) <= ?", None if wanted.at_most is None else to_nano(wanted.at_most)),
        ("t.amount_nano > ?", 0 if wanted.direction == "in" else None),
        ("t.amount_nano < ?", 0 if wanted.direction == "out" else None),
        (
            "t.kind NOT IN (SELECT value FROM json_each(?))",
            _TRANSFER_KIND_JSON if wanted.exclude_transfers else None,
        ),
        (
            "coalesce(c.side, '') <> ?",
            _TRANSFER_SIDE if wanted.exclude_transfers else None,
        ),
    ]
    used = [(sql, value) for sql, value in conditions if value is not None]
    where = " AND ".join(
        ["(t.statement_file_id IS NULL OR f.committed_at IS NOT NULL)", *(sql for sql, _ in used)]
    )
    return conn.execute(
        "SELECT t.id, o.name, a.name, t.date, t.booking_date, t.amount_nano, t.currency, "  # noqa: S608  # only fixed conditions above are interpolated
        "t.description, t.counterparty, t.kind, c.key, p.key, co.name, "
        "t.statement_file_id, c.side "
        "FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id "
        "JOIN owners o ON o.id = a.owner_id "
        "LEFT JOIN statement_files f ON f.id = t.statement_file_id "
        "LEFT JOIN categories c ON c.id = t.category_id "
        "LEFT JOIN categories p ON p.id = c.parent_id "
        "LEFT JOIN owners co ON co.id = t.counterparty_owner_id "
        f"WHERE {where} ORDER BY t.{column}, t.id",
        [value for _, value in used],
    ).fetchall()


def _parse_day(text: str, seen: dict[str, date]) -> date:
    found = seen.get(text)
    if found is None:
        found = date.fromisoformat(text)
        seen[text] = found
    return found


def _hydrate_rows(found: Sequence[sqlite3.Row], needle: str) -> tuple[Row, ...]:
    seen_days: dict[str, date] = {}
    out: list[Row] = []
    for r in found:
        description = str(r[7])
        counterparty = str(r[8])
        if (
            needle
            and needle not in counterparty.casefold()
            and needle not in description.casefold()
        ):
            continue
        d_str = str(r[3])
        b_str = str(r[4])
        tx_date = _parse_day(d_str, seen_days)
        bk_date = tx_date if b_str == d_str else _parse_day(b_str, seen_days)
        out.append(
            Row(
                id=r[0],
                owner=r[1],
                account=r[2],
                date=tx_date,
                booking_date=bk_date,
                amount=from_nano(r[5]),
                currency=r[6],
                description=description,
                counterparty=counterparty,
                kind=_KINDS[r[9]],
                category=r[10],
                category_parent=r[11],
                counterparty_owner=r[12],
                file=r[13],
                category_side=r[14],
            )
        )
    return tuple(out)


def run(
    conn: sqlite3.Connection,
    wanted: Filter,
    *,
    known_owners: Collection[str] = (),
) -> Result:
    """The committed transactions that match `wanted`, with what they add up to. Its category
    may be named by its key or its label (`category_key`), and finds the rows the cash flow
    counts under it: Interest those at or above nothing, Banking and Interest charged those
    below (plan decision 52)."""
    if wanted.category is not None:
        wanted = replace(wanted, category=category_key(conn, wanted.category))
    check_names(conn, wanted, known_owners=known_owners)
    resolved_accounts = (
        resolve_accounts(conn, wanted.account, wanted.owner) if wanted.account is not None else None
    )
    column = "booking_date" if wanted.booking else "date"
    found = _fetch_rows(conn, wanted, resolved_accounts, column)
    rows = _hydrate_rows(found, wanted.text.casefold())
    if wanted.merchant is not None and rows:
        rows = _spent_at(conn, wanted.merchant, wanted.owner, rows, direction=wanted.direction)
    totals, by_year, by_month = _all_sums(rows, wanted.booking)
    return Result(rows, totals=totals, by_year=by_year, by_month=by_month)


def check_names(
    conn: sqlite3.Connection,
    wanted: Filter,
    *,
    known_owners: Collection[str] = (),
) -> None:
    """Refuse a name nothing can match: a typo would otherwise read as "no transactions". A
    category may be named by its key or its label. Owners in `known_owners` are accepted even
    before any statement has created a row in `owners` (used by web read routes, never the CLI)."""
    category = wanted.category and category_key(conn, wanted.category)
    if (
        wanted.owner is not None
        and wanted.owner not in known_owners
        and conn.execute("SELECT 1 FROM owners WHERE name = ?", (wanted.owner,)).fetchone() is None
    ):
        msg = f"no owner named {wanted.owner!r}"
        raise QueryError(msg)
    if wanted.account is not None:
        resolve_accounts(conn, wanted.account, wanted.owner)
    if (
        wanted.category is not None
        and category != categories.INTEREST_CHARGED
        and conn.execute("SELECT 1 FROM categories WHERE key = ?", (category,)).fetchone() is None
    ):
        msg = f"no category named {wanted.category!r}"
        raise QueryError(msg)


def _spent_at(
    conn: sqlite3.Connection,
    name: str,
    owner: str | None,
    rows: tuple[Row, ...],
    *,
    direction: str = "",
) -> tuple[Row, ...]:
    """The `rows` the cash flow counts as money spent at (or, when `direction == 'in'`, earned
    from) the merchant `name`, of `owner` or of everyone."""
    from scrooge import cashflow, income, spending  # noqa: PLC0415  # cashflow imports query

    at = spending.spent_at(name)
    folded = " ".join(name.split()).casefold()

    def matches(row: cashflow.Counted) -> bool:
        if at(row):
            return True
        return direction == "in" and (
            income.is_income(row) and spending.merchant(row).casefold() == folded
        )

    matched = {row.id for row in cashflow.counted(conn, owner) if matches(row)}
    return tuple(row for row in rows if row.id in matched)


_SumAcc = tuple[int, Decimal, Decimal, Decimal, Decimal, Decimal, int]
_ZERO_SUM: _SumAcc = (0, Decimal(0), Decimal(0), Decimal(0), Decimal(0), Decimal(0), 0)


def _add_sum(acc: _SumAcc, amt: Decimal, *, transfer: bool) -> _SumAcc:
    count, total, money_in, money_out, transfer_in, transfer_out, transfer_count = acc
    pos = amt if amt > 0 else Decimal(0)
    neg = amt if amt < 0 else Decimal(0)
    return (
        count + 1,
        total + amt,
        money_in + pos,
        money_out + neg,
        transfer_in + pos if transfer else transfer_in,
        transfer_out + neg if transfer else transfer_out,
        transfer_count + (1 if transfer else 0),
    )


def _all_sums(
    rows: Sequence[Row], booking: bool
) -> tuple[tuple[Sum, ...], tuple[Sum, ...], tuple[Sum, ...]]:
    """Compute `(totals, by_year, by_month)` in a single pass."""
    totals: dict[str, _SumAcc] = {}
    years: dict[tuple[int, str], _SumAcc] = {}
    months: dict[tuple[int, int, str], _SumAcc] = {}
    for row in rows:
        on = row.booking_date if booking else row.date
        ccy, amt, transfer = row.currency, row.amount, is_transfer(row)
        totals[ccy] = _add_sum(totals.get(ccy, _ZERO_SUM), amt, transfer=transfer)
        yk = (on.year, ccy)
        years[yk] = _add_sum(years.get(yk, _ZERO_SUM), amt, transfer=transfer)
        mk = (on.year, on.month, ccy)
        months[mk] = _add_sum(months.get(mk, _ZERO_SUM), amt, transfer=transfer)
    return (
        tuple(Sum("", ccy, *totals[ccy]) for ccy in sorted(totals)),
        tuple(Sum(f"{y:04d}", ccy, *years[y, ccy]) for y, ccy in sorted(years)),
        tuple(Sum(f"{y:04d}-{m:02d}", ccy, *months[y, m, ccy]) for y, m, ccy in sorted(months)),
    )


@dataclass(frozen=True, slots=True)
class CategorySum:
    """What the rows of one top-level category and one currency add up to."""

    name: str  # the key of the top-level category; `TRANSFERS` for the rows that have none
    currency: str
    count: int
    total: Decimal


TRANSFERS = "Transfers"  # what the rows of kind `internal`, which have no category, are summed as


def by_category(rows: Iterable[Row], ranks: store.Ranks) -> tuple[CategorySum, ...]:
    """What `rows` add up to by top-level category and currency, the largest first; equal
    ones in the taxonomy's order (`ranks`). Interest charged is of Banking (`run`)."""
    sums: dict[tuple[str, str], tuple[int, Decimal]] = {}
    for row in rows:
        charged = categories.charged(row.category, to_nano(row.amount))
        top = categories.GROUP_BANKING if charged else row.category_parent or row.category
        key = (top or TRANSFERS, row.currency)
        count, total = sums.get(key, (0, Decimal(0)))
        sums[key] = (count + 1, total + row.amount)
    return tuple(
        sorted(
            (CategorySum(name, currency, *sums[name, currency]) for name, currency in sums),
            key=lambda found: (-abs(found.total), ranks.top(found.name), found.currency),
        )
    )


_PAID = frozenset({Kind.INCOME, Kind.EXPENSE, Kind.TRANSFER})
_MONTHLY = range(26, 36)  # days between two payments of a month apart, give or take
_MONTHLY_TIGHT = range(27, 35)
_YEARLY = range(350, 381)
_YEARLY_TIGHT = range(358, 374)
_DISCRETIONARY = frozenset(
    {
        categories.EATING_OUT,
        categories.TAKEOUT_DELIVERY,
        categories.GROCERIES,
        categories.CLOTHES,
        categories.ELECTRONICS,
        categories.OTHER_SHOPPING,
        categories.BARBER,
        categories.PERSONAL_CARE,
        categories.ACCOMMODATION,
        categories.ACTIVITIES,
        categories.BOOKS,
        categories.GIFTS,
        categories.FUEL,
        categories.PARKING,
        categories.LOCAL_TRANSPORT,
        categories.TRAINS,
        categories.PUBLIC_TRANSPORT,
        categories.TAXI_RIDESHARE,
        categories.FLIGHTS,
        categories.DOCTOR,
        categories.DENTIST,
    }
)


def _paced(gaps: list[int], pace: range) -> bool:
    """Whether three gaps in four are of `pace`: a payment skipped or made twice is allowed."""
    return sum(gap in pace for gap in gaps) * 4 >= len(gaps) * 3


def _steady_rows(ordered: list[Row], middle: Decimal, discretionary: bool) -> list[Row]:
    """The rows within the allowed amount band around `middle` when they cover most visits."""
    scale = 20 if discretionary else 5  # +-5% for discretionary, +-20% otherwise
    steady = [row for row in ordered if abs(abs(row.amount) - middle) * scale <= middle]
    if discretionary:
        covered = len(steady) * 10 >= len(ordered) * 9
    else:
        covered = len(steady) * 4 >= len(ordered) * 3
    return steady if covered else []


def _consistent_amounts(steady: list[Row], middle: Decimal) -> bool:
    """Whether `steady` amounts stay within +-10% of `middle`, or move in flat steps."""
    if all(abs(abs(row.amount) - middle) * 10 <= middle for row in steady):
        return True
    same = sum(a.amount == b.amount for a, b in pairwise(steady))
    return same * 2 >= len(steady) - 1


def _pace(ordered: list[Row], steady: list[Row], discretionary: bool) -> str | None:
    """Whether `steady` (and all visits `ordered`) repeat monthly or yearly; None otherwise."""
    gaps = [(b.date - a.date).days for a, b in pairwise(steady)]
    all_gaps = [(b.date - a.date).days for a, b in pairwise(ordered)]
    if not gaps:
        return None
    min_monthly = 4 if discretionary else 3
    monthly = _MONTHLY_TIGHT if discretionary else _MONTHLY
    if len(steady) >= min_monthly and _paced(gaps, monthly) and _paced(all_gaps, monthly):
        return "monthly"
    if len(steady) >= 3:
        yearly = _YEARLY_TIGHT if discretionary else _YEARLY
        if _paced(gaps, yearly) and _paced(all_gaps, yearly):
            return "yearly"
        return None
    if not discretionary and len(ordered) == 2 and gaps[0] in _YEARLY_TIGHT:
        lo, hi = sorted((abs(steady[0].amount), abs(steady[1].amount)))
        if (hi - lo) * 10 <= lo:
            return "yearly"
    return None


@dataclass(frozen=True, slots=True)
class Recurrence:
    """Payments that come back at a steady pace: those of one person to one name, from one
    account or, when the payment moved between accounts, from several (`account` is the latest
    payment's).

    `name` is who was paid as the cash flow names them (`merchant`), so the merchant filter of
    the transactions finds them; two groups can have the same one. `rows` are the payments
    themselves, oldest first; `ended` when none came for an interval and a half before
    `through`, the last day of the rows of the same person and account looked at: an account
    whose statements stop earlier than the others' does not make its payments look ended.
    """

    name: str
    owner: str
    account: str
    every: str  # "monthly" or "yearly"
    rows: tuple[Row, ...]
    through: date

    @property
    def id(self) -> str:
        """The first payment's id: it stays the same while the group grows, and no two groups
        share it, even when they share a name."""
        return self.rows[0].id

    @property
    def latest(self) -> Row:
        return self.rows[-1]

    @property
    def previous(self) -> Decimal | None:
        """What the payment before the latest was, when the price changed between the two: a
        rise of years ago is the price now, not a change. Two payments in different currencies
        are not compared."""
        before = self.rows[-2]
        if before.currency != self.latest.currency or before.amount == self.latest.amount:
            return None
        return before.amount

    @property
    def first(self) -> date:
        return self.rows[0].date

    @property
    def last(self) -> date:
        return self.latest.date

    @property
    def next(self) -> date:
        """When the next payment is due: a month or a year after the last, on the same day
        where the month has it."""
        months = 1 if self.every == "monthly" else 12
        year, month = divmod(self.last.year * 12 + self.last.month - 1 + months, 12)
        end = month_end(date(year, month + 1, 1))
        return end.replace(day=min(self.last.day, end.day))

    @property
    def monthly(self) -> Decimal:
        """The latest amount spread over a month: a yearly one is a twelfth of it."""
        return self.latest.amount if self.every == "monthly" else self.latest.amount / 12

    @property
    def ended(self) -> bool:
        return (self.through - self.last).days * 2 > 3 * _INTERVAL[self.every]


_INTERVAL = {"monthly": 30, "yearly": 365}
_PACES = {"monthly": _MONTHLY, "yearly": _YEARLY}


def recurrences(rows: Iterable[Row]) -> tuple[Recurrence, ...]:
    """The groups of rows that come back at a steady pace.

    Rows go together when they are of the same person and account, the same counterparty (or
    description, without one), the same category and the same direction; such groups of different
    accounts are then one when together they keep the pace (`_joined`). Most visits must stay
    close to the middle amount with consistent spacing across the full visit history — tighter
    still for discretionary categories (restaurants, groceries, retail) and two-visit yearly
    candidates — so irregular visits with a cherry-picked subset are never flagged. Grouping by
    category keeps a steady subscription or insurance premium separate from irregular one-off
    bills to the same payee (e.g. health insurance premiums vs. doctor deductibles). Only money
    in and out (`_PAID`) is a payment: trades, fees, dividends and moves between one's own
    accounts are never recurring.
    """
    groups: dict[tuple[str, str, str, str | None, bool], list[Row]] = {}
    through: dict[tuple[str, str], date] = {}
    for row in rows:
        whose = (row.owner, row.account)
        through[whose] = max(through.get(whose, row.date), row.date)
        name = (row.counterparty or row.description).strip().casefold()
        if name and row.kind in _PAID:
            key = (row.owner, row.account, name, row.category, row.amount > 0)
            groups.setdefault(key, []).append(row)
    by_payee: dict[tuple[str, str, str | None, bool], list[Recurrence]] = {}
    for (owner, account, payee, category, incoming), listed in groups.items():
        group = _group(owner, account, listed, through[owner, account])
        if group is not None:
            by_payee.setdefault((owner, payee, category, incoming), []).append(group)
    return tuple(each for found in by_payee.values() for each in _joined(found))


def _group(owner: str, account: str, listed: list[Row], through: date) -> Recurrence | None:
    """The rows of one person, account, payee and direction that come back at a steady pace;
    None when they do not."""
    ordered = sorted(listed, key=lambda row: row.date)
    sizes = sorted(abs(row.amount) for row in ordered)
    middle = sizes[len(sizes) // 2]
    if not middle:
        return None
    discretionary = ordered[-1].category in _DISCRETIONARY
    steady = _steady_rows(ordered, middle, discretionary)
    if not steady or not _consistent_amounts(steady, middle):
        return None
    every = _pace(ordered, steady, discretionary)
    if not every:
        return None
    name = merchant(steady[-1].kind, account, steady[-1].counterparty)
    return Recurrence(name, owner, account, every, tuple(steady), through)


def _joined(found: list[Recurrence]) -> list[Recurrence]:
    """`found`, the groups of one person, payee and direction, with those kept on different
    accounts folded into one when their payments together still keep the pace: a payment that
    moved to another account, or that a multi-currency card takes from whichever pocket has the
    money, has not stopped. Two payments to the same payee that run side by side stay apart.
    The folded group is named, and its end judged, as the account of its latest payment."""
    joined: list[Recurrence] = []
    for group in sorted(found, key=lambda each: (each.first, each.account)):
        for at, kept in enumerate(joined):
            if kept.every == group.every and _keep_pace(kept.rows, group.rows, group.every):
                rows = tuple(sorted((*kept.rows, *group.rows), key=lambda row: row.date))
                newer = group if group.last >= kept.last else kept
                joined[at] = replace(newer, rows=rows)
                break
        else:
            joined.append(group)
    return joined


def _keep_pace(one: Sequence[Row], other: Sequence[Row], every: str) -> bool:
    """Whether the payments of two groups, together, keep the pace `every`: all of them, and
    those where the payment moves between `one` and `other`. Two plans paid side by side
    switch account between payments much closer together."""
    rows = sorted((*one, *other), key=lambda row: row.date)
    pairs = list(pairwise(rows))
    gaps = [(b.date - a.date).days for a, b in pairs]
    added = {row.account for row in other}
    switches = [
        gap
        for gap, (a, b) in zip(gaps, pairs, strict=True)
        if (a.account in added) != (b.account in added)
    ]
    pace = _PACES[every]
    return _paced(gaps, pace) and _paced(switches, pace)


def recurring(rows: Iterable[Row], dismissed: Collection[str] = ()) -> dict[str, str]:
    """The rows that come back at a steady pace: row id -> "monthly" or "yearly" (see
    `recurrences`), excluding any group whose id is in `dismissed`."""
    ignored = set(dismissed)
    return {
        row.id: group.every
        for group in recurrences(rows)
        if group.id not in ignored
        for row in group.rows
    }
