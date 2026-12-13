"""The SQL behind the import and commit service: small typed functions over one connection.

Nothing here begins or commits a transaction, and nothing decides anything: callers do both.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from scrooge import categories
from scrooge.models import (
    Holding,
    OptionContract,
    PrintedValue,
    SecurityTrade,
    Transaction,
    TypedHolding,
)
from scrooge.storage.money import from_nano, to_nano, to_text

_CURRENCY_DECIMALS = 2
_INSTRUMENT_TYPES = {
    "ETFs": "etf",
    "Stocks": "stock",
    "Bonds": "bill",
    "Funds": "fund",
    "Options": "option",
}
_SIDES = ("expenses", "income")


class UnknownCategoryError(Exception):
    """A transaction names a category that is not in the taxonomy."""


class AccountMismatchError(Exception):
    """An account already exists with another currency, or is fed another way, under this name."""


@dataclass(frozen=True, slots=True)
class Anchor:
    """A statement balance: what an account held at the end of `day`."""

    account_id: int
    account: str
    currency: str
    day: date
    amount_nano: int
    opening: bool  # only known as what the next statement started from: nothing covers `day`


def marks(count: int) -> str:
    """`?, ?, ?`: one parameter mark per value, for `IN (...)`; the values go as parameters."""
    return ", ".join("?" * count)


def ensure_owner(conn: sqlite3.Connection, name: str) -> int:
    conn.execute("INSERT OR IGNORE INTO owners (name) VALUES (?)", (name,))
    return int(conn.execute("SELECT id FROM owners WHERE name = ?", (name,)).fetchone()[0])


def owner_id(conn: sqlite3.Connection, name: str) -> int | None:
    row = conn.execute("SELECT id FROM owners WHERE name = ?", (name,)).fetchone()
    return None if row is None else int(row[0])


def ensure_currency(conn: sqlite3.Connection, code: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO currencies (code, decimals) VALUES (?, ?)",
        (code, _CURRENCY_DECIMALS),
    )


def ensure_account(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    owner: int,
    *,
    name: str,
    kind: str,
    currency: str,
    source: str | None,
) -> int:
    """The account's id, creating it on first sight. `source` is None for a typed account.

    Kind `manual` is an account carried flat between the days a balance is known for: typed,
    or with a `source`, stated by that source's certificates.
    """
    ensure_currency(conn, currency)
    conn.execute(
        "INSERT OR IGNORE INTO accounts (owner_id, name, kind, currency, source) "
        "VALUES (?, ?, ?, ?, ?)",
        (owner, name, kind, currency, source),
    )
    row = conn.execute(
        "SELECT id, currency, source FROM accounts WHERE owner_id = ? AND name = ?", (owner, name)
    ).fetchone()
    if row["currency"] != currency:
        msg = f"account {name!r} is in {row['currency']}, not {currency}"
        raise AccountMismatchError(msg)
    if (row["source"] is None) != (source is None):
        msg = (
            f"account {name!r} cannot have both statements and typed balances (what was typed "
            "is removed with `scrooge balance --remove` and `scrooge position --remove`)"
        )
        raise AccountMismatchError(msg)
    return int(row["id"])


@dataclass(frozen=True, slots=True)
class Account:
    """An account as it is stored: `source` None for one only ever typed."""

    id: int
    kind: str
    currency: str
    source: str | None
    closed: date | None = None  # the day it was closed; None while it is open
    quiet: bool = False  # used now and then, not every month (`months.QUIET`)


def account_of(conn: sqlite3.Connection, owner: int, name: str) -> Account | None:
    """The owner's account `name`, if there is one."""
    row = conn.execute(
        "SELECT id, kind, currency, source, closed_on, quiet FROM accounts "
        "WHERE owner_id = ? AND name = ?",
        (owner, name),
    ).fetchone()
    if row is None:
        return None
    closed = None if row[4] is None else date.fromisoformat(row[4])
    return Account(int(row[0]), row[1], row[2], row[3], closed, bool(row[5]))


def set_closed(conn: sqlite3.Connection, account: int, day: date | None) -> None:
    """Close the account on `day`, or open it again with None."""
    conn.execute(
        "UPDATE accounts SET closed_on = ? WHERE id = ?",
        (None if day is None else day.isoformat(), account),
    )


def set_quiet(conn: sqlite3.Connection, account: int, quiet: bool) -> None:
    """Mark the account as used now and then (`quiet`), or as expected every month again."""
    conn.execute("UPDATE accounts SET quiet = ? WHERE id = ?", (int(quiet), account))


def closed_accounts(conn: sqlite3.Connection, owner: int) -> list[tuple[int, str, date]]:
    """The owner's closed accounts: id, name and the day each was closed."""
    rows = conn.execute(
        "SELECT id, name, closed_on FROM accounts WHERE owner_id = ? AND closed_on IS NOT NULL "
        "ORDER BY id",
        (owner,),
    )
    return [(int(r[0]), str(r[1]), date.fromisoformat(r[2])) for r in rows]


def has_staged(conn: sqlite3.Connection, account: int) -> bool:
    """Whether a statement not committed yet covers the account."""
    found = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM statement_accounts s "
        "JOIN statement_files f ON f.id = s.statement_file_id "
        "WHERE s.account_id = ? AND f.committed_at IS NULL)",
        (account,),
    ).fetchone()[0]
    return bool(found)


def booked_after(conn: sqlite3.Connection, account: int, day: date) -> date | None:
    """The last day a row of the account is booked on after `day`, staged or committed."""
    last = conn.execute(
        "SELECT max(booking_date) FROM transactions WHERE account_id = ? AND booking_date > ?",
        (account, day.isoformat()),
    ).fetchone()[0]
    return None if last is None else date.fromisoformat(last)


def seed_categories(
    conn: sqlite3.Connection, extras: Sequence[categories.Extra] | None = None
) -> None:
    """Make sure the system categories and the setup's editable categories (`categories.yaml`,
    or the default seed when `extras` is None) are in the database, each by its key.

    Existing rows are left alone.
    """
    insert = (
        "INSERT OR IGNORE INTO categories (key, name, parent_id, side, sort_order) "
        "VALUES (?, ?, ?, ?, ?)"
    )
    items = categories.seed() if extras is None else extras
    tax = categories.taxonomy(items)
    names = {**categories.LABELS_EN}
    for extra in items:
        names.setdefault(extra.key, extra.name)
        if extra.side == "expenses":
            names.setdefault(extra.group_key, extra.group)
    existing = {
        str(row[0])
        for row in conn.execute(
            "SELECT key FROM categories WHERE side = 'expenses' AND parent_id IS NOT NULL"
        )
    }
    order = 0
    for parent, leaves in tax.expenses.items():
        missing = [leaf for leaf in leaves if leaf not in existing]
        if not missing and parent not in categories.SYSTEM_GROUPS:
            order += len(leaves) + 1
            continue
        conn.execute(insert, (parent, names[parent], None, "expenses", order))
        parent_id = conn.execute(
            "SELECT id FROM categories WHERE side = 'expenses' AND parent_id IS NULL AND key = ?",
            (parent,),
        ).fetchone()[0]
        for leaf in leaves:
            order += 1
            if leaf not in existing:
                conn.execute(insert, (leaf, names[leaf], parent_id, "expenses", order))
                existing.add(leaf)
        order += 1
    for side, keys in (("income", tax.income), ("transfer", tax.transfer)):
        for key in keys:
            order += 1
            conn.execute(insert, (key, names[key], None, side, order))


def category_key(conn: sqlite3.Connection, name: str) -> str:
    """The key of the category `name` means: a key the database holds, else the key of a
    label (`categories.key`), else that of an added category named so; `name` itself when
    none is."""
    for each in (name, categories.key(name)):
        if conn.execute("SELECT 1 FROM categories WHERE key = ?", (each,)).fetchone():
            return each
    found = conn.execute("SELECT key FROM categories WHERE name = ?", (name.strip(),)).fetchone()
    return str(found[0]) if found else name


def category_labels(
    conn: sqlite3.Connection, language: str = categories.LANGUAGE
) -> categories.Labels:
    """The label of every category the database holds: a built-in one's from its key, an added
    one's the name it was given."""
    rows = conn.execute("SELECT key, name FROM categories ORDER BY id").fetchall()
    return categories.Labels({row["key"]: row["name"] for row in rows}, language=language)


# The taxonomy's own order, never the names (which change with the language): expenses, then
# income, then transfers; each top-level category by its sort_order, its leaves right after
# it by theirs; the id breaks a tie. For `categories c LEFT JOIN categories p` (the parent).
TAXONOMY_ORDER = (
    "CASE c.side WHEN 'expenses' THEN 0 WHEN 'income' THEN 1 ELSE 2 END, "
    "coalesce(p.sort_order, c.sort_order), coalesce(p.id, c.id), c.parent_id IS NOT NULL, "
    "c.sort_order, c.id"
)
_ALL_SIDES = (*_SIDES, "transfer")


@dataclass(frozen=True, slots=True)
class Ranks:
    """Where each category stands in `TAXONOMY_ORDER`: what lists of categories sort by."""

    tops: Mapping[tuple[str, str], int]  # (side, key) of each top-level category
    leaves: Mapping[tuple[str, str], int]  # (side, key) of each category a row can carry

    def top(self, name: str, *sides: str) -> int:
        """The place of the top-level category of key `name`, on the first of `sides` (of all
        sides, expenses first) that has one; after every category when none has."""
        return _rank(self.tops, name, sides)

    def leaf(self, name: str, *sides: str) -> int:
        """The place of the category of key `name` a row carries, as `top` finds it."""
        return _rank(self.leaves, name, sides)


def _rank(ranks: Mapping[tuple[str, str], int], name: str, sides: Sequence[str]) -> int:
    found = (ranks[side, name] for side in sides or _ALL_SIDES if (side, name) in ranks)
    return next(found, len(ranks))


def category_ranks(conn: sqlite3.Connection) -> Ranks:
    """The place in the taxonomy of every category the database holds."""
    tops: dict[tuple[str, str], int] = {}
    leaves: dict[tuple[str, str], int] = {}
    found = conn.execute(
        "SELECT c.side, c.key, c.parent_id IS NULL, c.side = 'expenses' AND c.parent_id IS NULL "  # noqa: S608  # only fixed text is interpolated
        f"FROM categories c LEFT JOIN categories p ON p.id = c.parent_id ORDER BY {TAXONOMY_ORDER}"
    )
    for side, name, top, group in found:
        if top:
            tops[side, name] = len(tops)
        if not group:
            leaves[side, name] = len(leaves)
    return Ranks(tops, leaves)


def leaf_categories(conn: sqlite3.Connection) -> dict[tuple[str, str], int]:
    """(side, key) -> id of every category a transaction can carry."""
    rows = conn.execute(
        "SELECT id, side, key FROM categories WHERE side <> 'expenses' OR parent_id IS NOT NULL"
    ).fetchall()
    return {(row["side"], row["key"]): int(row["id"]) for row in rows}


def category_id_for(
    leaves: dict[tuple[str, str], int], name: str, amount: Decimal, said: str = ""
) -> int:
    """The category of key `name` on the side the sign points to, or on the other one;
    `said` is how it was asked for, which an error repeats (the key without it).

    Several keys exist on both sides (Trading, Fees, Investments): the sign decides,
    as in D1. A refund keeps its expense category although it is money coming in.
    """
    if ("transfer", name) in leaves:
        return leaves["transfer", name]
    for side in _SIDES if amount < 0 else _SIDES[::-1]:
        if (side, name) in leaves:
            return leaves[side, name]
    msg = f"unknown category {said or name!r}"
    raise UnknownCategoryError(msg)


def category_for(
    leaves: dict[tuple[str, str], int], name: str, amount: Decimal, said: str = ""
) -> int | None:
    """Like `category_id_for`, returning None when `name` is empty."""
    if not name:
        return None
    return category_id_for(leaves, name, amount, said)


def upsert_statement_file(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    owner: int,
    *,
    source: str,
    filename: str,
    sha256: str,
    period: tuple[date, date],
    reconciled: str,
    imported_at: str,
    holdings: bool = False,
    account_number: str = "",
) -> int:
    """The row of this exact file; importing the same bytes again keeps its id and timestamp.

    `holdings` says that the statement lists what its accounts held at the end of its period.
    A new file is staged; one staged or committed before stays so.
    """
    row = conn.execute(
        "INSERT INTO statement_files (owner_id, source, filename, sha256, period_start, "
        "period_end, reconciled, imported_at, holdings, account_number) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (owner_id, sha256) DO UPDATE SET source = excluded.source, "
        "filename = excluded.filename, period_start = excluded.period_start, "
        "period_end = excluded.period_end, reconciled = excluded.reconciled, "
        "holdings = excluded.holdings, account_number = excluded.account_number "
        "RETURNING id",
        (
            owner,
            source,
            filename,
            sha256,
            period[0].isoformat(),
            period[1].isoformat(),
            reconciled,
            imported_at,
            "printed" if holdings else "not_printed",
            account_number,
        ),
    ).fetchone()
    return int(row[0])


def is_committed(conn: sqlite3.Connection, owner: int, sha256: str) -> bool:
    """Whether the file with these bytes is stored for the owner and committed."""
    row = conn.execute(
        "SELECT 1 FROM statement_files WHERE owner_id = ? AND sha256 = ? "
        "AND committed_at IS NOT NULL",
        (owner, sha256),
    ).fetchone()
    return row is not None


def link_accounts(conn: sqlite3.Connection, statement_file: int, accounts: Iterable[int]) -> None:
    """Record the accounts the statement covers."""
    conn.executemany(
        "INSERT OR IGNORE INTO statement_accounts (statement_file_id, account_id) VALUES (?, ?)",
        [(statement_file, account) for account in accounts],
    )


def committed_accounts(conn: sqlite3.Connection, owner: int, source: str) -> list[tuple[int, str]]:
    rows = conn.execute(
        "SELECT a.id, a.name FROM accounts a "
        "WHERE a.owner_id = ? AND a.source = ? "
        "AND EXISTS ("
        "SELECT 1 FROM statement_accounts s "
        "JOIN statement_files f ON f.id = s.statement_file_id "
        "WHERE s.account_id = a.id AND f.source = ? AND f.committed_at IS NOT NULL"
        ") ORDER BY a.id",
        (owner, source, source),
    ).fetchall()
    return [(int(r[0]), str(r[1])) for r in rows]


def committed_spans(conn: sqlite3.Connection, source: str, account: int) -> list[tuple[date, date]]:
    """Merged committed date ranges of `source` for `account`, oldest first."""
    rows = conn.execute(
        "SELECT f.period_start, f.period_end FROM statement_files f "
        "JOIN statement_accounts s ON s.statement_file_id = f.id "
        "WHERE f.source = ? AND s.account_id = ? AND f.committed_at IS NOT NULL "
        "ORDER BY f.period_start, f.period_end",
        (source, account),
    ).fetchall()
    merged: list[tuple[date, date]] = []
    for raw_start, raw_end in rows:
        first, last = date.fromisoformat(raw_start), date.fromisoformat(raw_end)
        if merged and first <= merged[-1][1] + timedelta(days=1):
            merged[-1] = (merged[-1][0], max(merged[-1][1], last))
        else:
            merged.append((first, last))
    return merged


def committed_file(conn: sqlite3.Connection, source: str, account: int, day: date) -> str | None:
    """The digest of a committed statement of `source` covering the account on `day`."""
    row = conn.execute(
        "SELECT f.sha256 FROM statement_files f "
        "JOIN statement_accounts s ON s.statement_file_id = f.id "
        "WHERE f.source = ? AND s.account_id = ? AND f.committed_at IS NOT NULL "
        "AND ? BETWEEN f.period_start AND f.period_end ORDER BY f.id",
        (source, account, day.isoformat()),
    ).fetchone()
    return None if row is None else str(row[0])


def owner_of_number(conn: sqlite3.Connection, account_number: str) -> str | None:
    """Whose statements print this account number, if any were imported."""
    row = conn.execute(
        "SELECT o.name FROM statement_files f JOIN owners o ON o.id = f.owner_id "
        "WHERE f.account_number = ? ORDER BY f.id",
        (account_number,),
    ).fetchone()
    return None if row is None else str(row[0])


def numbers_of(conn: sqlite3.Connection, account_id: int) -> set[str]:
    """The account numbers printed by the committed statements of an account."""
    found = conn.execute(
        "SELECT DISTINCT f.account_number FROM statement_files f "
        "JOIN statement_accounts s ON s.statement_file_id = f.id "
        "WHERE s.account_id = ? AND f.account_number != '' AND f.committed_at IS NOT NULL",
        (account_id,),
    )
    return {str(number) for (number,) in found}


@dataclass(frozen=True, slots=True)
class StatementFile:
    """A statement file as stored."""

    id: int
    owner: str
    source: str
    filename: str
    period: tuple[date, date]
    imported_at: str
    committed_at: str | None  # None: staged


def statement_files(
    conn: sqlite3.Connection, owner: int | None = None, *, staged: bool | None = None
) -> list[StatementFile]:
    """The statement files of `owner` (or everyone's): only staged ones, only committed ones,
    or both when `staged` is None. Oldest period first."""
    rows = conn.execute(
        "SELECT f.id, o.name, f.source, f.filename, f.period_start, f.period_end, "
        "f.imported_at, f.committed_at FROM statement_files f "
        "JOIN owners o ON o.id = f.owner_id WHERE f.owner_id = coalesce(?1, f.owner_id) "
        "AND (?2 IS NULL OR (f.committed_at IS NULL) = ?2) "
        "ORDER BY f.period_start, f.period_end, f.source, f.id",
        (owner, staged),
    ).fetchall()
    return [
        StatementFile(
            int(r[0]),
            str(r[1]),
            str(r[2]),
            str(r[3]),
            (date.fromisoformat(r[4]), date.fromisoformat(r[5])),
            str(r[6]),
            r[7],
        )
        for r in rows
    ]


@dataclass(frozen=True, slots=True)
class AccountFile:
    """One statement file paired with one of the accounts it covers."""

    file_id: int
    source: str
    filename: str
    period: tuple[date, date]
    committed: bool
    account_id: int
    account: str


def account_files(conn: sqlite3.Connection, owner: int) -> list[AccountFile]:
    """Every statement file of `owner`, paired with each account it covers."""
    rows = conn.execute(
        "SELECT f.id, f.source, f.filename, f.period_start, f.period_end, "
        "f.committed_at IS NOT NULL, a.id, a.name "
        "FROM statement_files f "
        "JOIN statement_accounts s ON s.statement_file_id = f.id "
        "JOIN accounts a ON a.id = s.account_id "
        "WHERE f.owner_id = ? "
        "ORDER BY a.id, f.source, f.period_start, f.period_end, f.id",
        (owner,),
    ).fetchall()
    return [
        AccountFile(
            int(r[0]),
            str(r[1]),
            str(r[2]),
            (date.fromisoformat(r[3]), date.fromisoformat(r[4])),
            bool(r[5]),
            int(r[6]),
            str(r[7]),
        )
        for r in rows
    ]


def commit_files(conn: sqlite3.Connection, files: Collection[int], committed_at: str) -> None:
    conn.executemany(
        "UPDATE statement_files SET committed_at = ? WHERE id = ? AND committed_at IS NULL",
        [(committed_at, file_id) for file_id in files],
    )


def uncommit_file(conn: sqlite3.Connection, file_id: int) -> None:
    conn.execute("UPDATE statement_files SET committed_at = NULL WHERE id = ?", (file_id,))


def later_committed(conn: sqlite3.Connection, file_id: int) -> list[str]:
    """Committed files of the same source and accounts that block taking this one back:
    a file inside what is committed (other files on both sides, or one that wraps it) cannot
    be taken back alone."""
    rows = conn.execute(
        "SELECT DISTINCT o.filename, o.period_start < f.period_start, "
        "o.period_start > f.period_start, o.period_end < f.period_end, "
        "o.period_end > f.period_end FROM statement_files f "
        "JOIN statement_accounts s ON s.statement_file_id = f.id "
        "JOIN statement_accounts os ON os.account_id = s.account_id "
        "JOIN statement_files o ON o.id = os.statement_file_id AND o.id <> f.id "
        "AND o.source = f.source AND o.committed_at IS NOT NULL "
        "WHERE f.id = ? ORDER BY o.period_start",
        (file_id,),
    ).fetchall()
    after = [str(r[0]) for r in rows if r[4]]
    before = [str(r[0]) for r in rows if r[1]]
    if after and (before or any(r[3] for r in rows)):
        return after
    if before and any(r[2] for r in rows):
        return before
    return []


def delete_file(conn: sqlite3.Connection, file_id: int) -> None:
    """Remove a statement file and everything it gave the accounts.

    A balance is stored once per account and day, under one file; where another file of the
    same source and account states that day too (it closes on it, or opens from it) the
    balance is kept and becomes that file's.
    """
    for table in ("transactions", "positions"):
        conn.execute(f"DELETE FROM {table} WHERE statement_file_id = ?", (file_id,))  # noqa: S608  # the table names are the literals above
    owned = conn.execute(
        "SELECT account_id, date FROM balances WHERE statement_file_id = ?", (file_id,)
    ).fetchall()
    for account, day in owned:
        heir = conn.execute(
            "SELECT o.id FROM statement_files o "
            "JOIN statement_accounts s ON s.statement_file_id = o.id AND s.account_id = ?1 "
            "WHERE o.id <> ?2 AND o.source = (SELECT source FROM statement_files WHERE id = ?2) "
            "AND (o.period_end = ?3 OR date(o.period_start, '-1 day') = ?3) ORDER BY o.id",
            (account, file_id, day),
        ).fetchone()
        if heir is not None:
            conn.execute(
                "UPDATE balances SET statement_file_id = ? WHERE account_id = ? AND date = ?",
                (heir[0], account, day),
            )
    conn.execute("DELETE FROM balances WHERE statement_file_id = ?", (file_id,))
    conn.execute("DELETE FROM statement_files WHERE id = ?", (file_id,))


def statement_names(conn: sqlite3.Connection) -> dict[str, str]:
    """The digest and the name of every statement file stored, whoever it belongs to."""
    found = conn.execute("SELECT sha256, filename FROM statement_files ORDER BY id").fetchall()
    return {str(row[0]): str(row[1]) for row in found}


def delete_statement_rows(
    conn: sqlite3.Connection,
    source: str,
    accounts: Collection[int],
    period: tuple[date, date],
    *,
    file_period: tuple[date, date] | None = None,
) -> set[int]:
    """Remove what earlier staged imports of `source` stored for these accounts in this period.

    Transactions go by booking date, which always lies inside the statement period; balances
    and holdings go with the earlier staged file of `file_period` (defaults to `period`).
    Committed rows are never touched. Returns the files those rows came from.
    """
    in_accounts = marks(len(accounts))
    first, last = period[0].isoformat(), period[1].isoformat()
    f_start, f_end = (file_period or period)[0].isoformat(), (file_period or period)[1].isoformat()
    transactions = (
        f"FROM transactions WHERE account_id IN ({in_accounts}) AND booking_date BETWEEN ? AND ? "  # noqa: S608  # only "?" marks are interpolated
        "AND statement_file_id IN "
        "(SELECT id FROM statement_files WHERE source = ? AND committed_at IS NULL)"
    )
    balances = (
        f"FROM balances WHERE account_id IN ({in_accounts}) AND statement_file_id IN "  # noqa: S608  # only "?" marks are interpolated
        "(SELECT id FROM statement_files WHERE source = ? AND period_start = ? AND period_end = ? "
        "AND committed_at IS NULL)"
    )
    touched: set[int] = set()
    for rows, args in (
        (transactions, (*accounts, first, last, source)),
        (balances, (*accounts, source, f_start, f_end)),
        (balances.replace("FROM balances", "FROM positions"), (*accounts, source, f_start, f_end)),
    ):
        found = conn.execute(f"SELECT DISTINCT statement_file_id {rows}", args).fetchall()
        touched |= {int(row[0]) for row in found}
        conn.execute(f"DELETE {rows}", args)
    return touched


SameRow = tuple[str, str, int, str]  # the day it happened, currency, amount and description


def same_row(day: str, currency: str, amount_nano: int, description: str) -> SameRow:
    """What makes two rows the same one when their ids differ: the day it happened (ISO),
    currency, amount (billionths) and description."""
    return (day, currency, amount_nano, description)


def transaction_same_row(txn: Transaction) -> SameRow:
    """`same_row` of a statement's row."""
    return same_row(txn.date.isoformat(), txn.currency, to_nano(txn.amount), txn.description)


@dataclass(frozen=True, slots=True)
class StoredRow:
    """A stored row as an import compares it with its own."""

    text: str  # what it is, to be read
    booked: date
    same: SameRow


def statement_rows(
    conn: sqlite3.Connection,
    source: str,
    accounts: Collection[int],
    period: tuple[date, date],
    *,
    committed_only: bool = False,
) -> dict[str, StoredRow]:
    """The rows statements of `source` gave these accounts, booked in the period, by id.
    Without the interest split off a bill, which no statement prints."""
    committed = " AND committed_at IS NOT NULL" if committed_only else ""
    found = conn.execute(
        "SELECT t.id, a.name, t.booking_date, t.description, t.date, t.currency, t.amount_nano "  # noqa: S608  # only "?" marks and fixed text are interpolated
        "FROM transactions t JOIN accounts a ON a.id = t.account_id "
        f"WHERE t.account_id IN ({marks(len(accounts))}) AND t.booking_date BETWEEN ? AND ? "
        "AND t.split_of IS NULL "
        f"AND t.statement_file_id IN (SELECT id FROM statement_files WHERE source = ?{committed}) "
        "ORDER BY t.booking_date, t.id",
        (*accounts, period[0].isoformat(), period[1].isoformat(), source),
    ).fetchall()
    return {
        str(r[0]): StoredRow(
            f"{r[1]} {r[2]}: {r[3]}",
            date.fromisoformat(r[2]),
            same_row(str(r[4]), str(r[5]), int(r[6]), str(r[3])),
        )
        for r in found
    }


def drop_unused_files(conn: sqlite3.Connection, files: Iterable[int]) -> None:
    """Forget statement files that nothing points to any more (a re-export replaced them)."""
    for file_id in files:
        conn.execute(
            "DELETE FROM statement_files WHERE id = ? "
            "AND NOT EXISTS (SELECT 1 FROM transactions WHERE statement_file_id = ?1) "
            "AND NOT EXISTS (SELECT 1 FROM balances WHERE statement_file_id = ?1) "
            "AND NOT EXISTS (SELECT 1 FROM positions WHERE statement_file_id = ?1)",
            (file_id,),
        )


def insert_transaction(  # noqa: PLR0913  # the row plus what only the caller knows
    conn: sqlite3.Connection,
    txn_id: str,
    txn: Transaction,
    *,
    account: int,
    category: int | None,
    counterparty_owner: int | None,
    statement_file: int | None,
) -> None:
    conn.execute(
        "INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency, "
        "description, counterparty, kind, category_id, category_source, counterparty_owner_id, "
        "statement_file_id, source_ref, confidence) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            txn_id,
            account,
            txn.date.isoformat(),
            txn.booking_date.isoformat(),
            to_nano(txn.amount),
            txn.currency,
            txn.description,
            txn.counterparty,
            txn.kind.value,
            category,
            None if category is None else "rule",
            counterparty_owner,
            statement_file,
            txn.source_ref,
            to_text(txn.confidence),
        ),
    )
    if isinstance(txn, SecurityTrade):
        _insert_trade(conn, txn_id, txn)


def instrument_id(  # noqa: PLR0913  # which instrument, and what a statement says of it
    conn: sqlite3.Connection,
    symbol: str,
    tab: str,
    currency: str,
    maturity: date | None = None,
    *,
    name: str = "",
    option: OptionContract | None = None,
    keep_multiplier: bool = False,
) -> int:
    """The instrument's id, creating it on first sight; what is said now replaces its type.

    `name` is kept only while the instrument has none: the first statement to name it wins.
    With `keep_multiplier`, an existing option keeps its stored multiplier when a later
    zero-proceeds expiration row only carries an inferred fallback.
    """
    opt_cols = (
        (
            option.underlying,
            option.expiry.isoformat(),
            to_text(option.strike),
            option.put_call,
            to_text(option.multiplier),
        )
        if option is not None
        else (None, None, None, None, None)
    )
    mult_update = (
        "coalesce(multiplier, excluded.multiplier)" if keep_multiplier else "excluded.multiplier"
    )
    row = conn.execute(
        "INSERT INTO instruments (symbol, name, type, currency, maturity, "  # noqa: S608  # `mult_update` is one of two fixed SQL expressions
        "underlying, expiry, strike, put_call, multiplier) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (symbol, currency) DO UPDATE SET type = excluded.type, "
        "maturity = coalesce(excluded.maturity, maturity), "
        "name = CASE name WHEN '' THEN excluded.name ELSE name END, "
        "underlying = excluded.underlying, "
        "expiry = excluded.expiry, "
        "strike = excluded.strike, "
        "put_call = excluded.put_call, "
        f"multiplier = {mult_update} RETURNING id",
        (
            symbol,
            name,
            _INSTRUMENT_TYPES[tab],
            currency,
            maturity and maturity.isoformat(),
            *opt_cols,
        ),
    ).fetchone()
    return int(row[0])


def _insert_trade(conn: sqlite3.Connection, txn_id: str, trade: SecurityTrade) -> None:
    instrument = instrument_id(
        conn,
        trade.ticker,
        trade.asset_tab,
        trade.currency,
        trade.maturity,
        name=trade.name,
        option=trade.option,
        keep_multiplier=trade.option is not None and trade.price == 0,
    )
    conn.execute(
        "INSERT INTO trades (transaction_id, instrument_id, quantity, price, cost_nano, "
        "position_effect) VALUES (?, ?, ?, ?, ?, ?)",
        (
            txn_id,
            instrument,
            to_text(trade.quantity),
            None if trade.price is None else to_text(trade.price),
            to_nano(trade.cost),
            trade.position_effect,
        ),
    )


def apply_overrides(conn: sqlite3.Connection) -> None:
    """Put every manual category and kind back on its transaction (after a re-import)."""
    conn.execute(
        "UPDATE transactions SET category_id = o.category_id, category_source = 'manual' "
        "FROM overrides o WHERE o.transaction_id = transactions.id AND o.category_id IS NOT NULL"
    )
    conn.execute(
        "UPDATE transactions SET kind = o.kind, "
        "counterparty_owner_id = CASE WHEN o.kind IN ('income', 'expense') "
        "THEN transactions.counterparty_owner_id END "  # a transfer is nobody else's money (D14)
        "FROM overrides o WHERE o.transaction_id = transactions.id AND o.kind IS NOT NULL"
    )


def balance_on(
    conn: sqlite3.Connection, account: int, day: date, *, stated: bool = False
) -> Decimal | None:
    """The balance stored for the account on `day`, if any; with `stated`, only one that a
    statement or a certificate gives, not one typed."""
    only = "AND source = 'statement'" if stated else ""
    row = conn.execute(
        f"SELECT amount_nano FROM balances WHERE account_id = ? AND date = ? {only}",  # noqa: S608  # only fixed text is joined
        (account, day.isoformat()),
    ).fetchone()
    return None if row is None else from_nano(int(row[0]))


def set_closing_balance(
    conn: sqlite3.Connection, account: int, day: date, amount: Decimal, statement_file: int
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO balances (account_id, date, amount_nano, source, "
        "statement_file_id) VALUES (?, ?, ?, 'statement', ?)",
        (account, day.isoformat(), to_nano(amount), statement_file),
    )


def committed_balances(
    conn: sqlite3.Connection, account: int, period: tuple[date, date]
) -> list[tuple[date, Decimal]]:
    """Stated balances owned by committed statements of `account` inside `period`, oldest first."""
    rows = conn.execute(
        "SELECT b.date, b.amount_nano FROM balances b "
        "JOIN statement_files f ON f.id = b.statement_file_id "
        "WHERE b.account_id = ? AND b.source = 'statement' "
        "AND f.committed_at IS NOT NULL AND b.date BETWEEN ? AND ? "
        "ORDER BY b.date",
        (account, period[0].isoformat(), period[1].isoformat()),
    ).fetchall()
    return [(date.fromisoformat(day), from_nano(int(amount))) for day, amount in rows]


def is_committed_balance(conn: sqlite3.Connection, account: int, day: date) -> bool:
    """Whether the balance stored for the account on `day` is owned by a committed file."""
    found = conn.execute(
        "SELECT 1 FROM balances b JOIN statement_files f ON f.id = b.statement_file_id "
        "WHERE b.account_id = ? AND b.date = ? AND f.committed_at IS NOT NULL",
        (account, day.isoformat()),
    ).fetchone()
    return found is not None


def set_opening_balance(
    conn: sqlite3.Connection, account: int, day: date, amount: Decimal, statement_file: int
) -> None:
    """The balance a statement started from, unless an earlier statement already closed on it."""
    conn.execute(
        "INSERT OR IGNORE INTO balances (account_id, date, amount_nano, source, "
        "statement_file_id) VALUES (?, ?, ?, 'statement', ?)",
        (account, day.isoformat(), to_nano(amount), statement_file),
    )


def balances_of(conn: sqlite3.Connection, account: int) -> list[tuple[date, Decimal]]:
    """Every balance known of the account, stated or typed, oldest first."""
    rows = conn.execute(
        "SELECT date, amount_nano FROM balances WHERE account_id = ? ORDER BY date", (account,)
    )
    return [(date.fromisoformat(day), from_nano(int(amount))) for day, amount in rows]


def has_typed(conn: sqlite3.Connection, account: int) -> bool:
    """Whether a balance or a position was typed for the account."""
    found = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM balances WHERE account_id = ?1 AND source = 'manual') "
        "OR EXISTS (SELECT 1 FROM positions WHERE account_id = ?1 AND source = 'manual')",
        (account,),
    ).fetchone()
    return bool(found[0])


def typed_on(conn: sqlite3.Connection, account: int, day: date) -> bool:
    """Whether a balance was typed for the account on `day`."""
    found = conn.execute(
        "SELECT 1 FROM balances WHERE account_id = ? AND date = ? AND source = 'manual'",
        (account, day.isoformat()),
    ).fetchone()
    return found is not None


def first_stated_day(conn: sqlite3.Connection, account: int) -> date | None:
    """The first day a statement or a certificate gives the account a balance for."""
    first = conn.execute(
        "SELECT min(date) FROM balances WHERE account_id = ? AND source = 'statement'",
        (account,),
    ).fetchone()[0]
    return None if first is None else date.fromisoformat(first)


def remove_typed_balance(conn: sqlite3.Connection, account: int, day: date) -> bool:
    """Remove the balance typed for the account on `day`; False when there was none."""
    gone = conn.execute(
        "DELETE FROM balances WHERE account_id = ? AND date = ? AND source = 'manual'",
        (account, day.isoformat()),
    )
    return gone.rowcount > 0


def remove_typed_holding(conn: sqlite3.Connection, account: int, symbol: str, day: date) -> bool:
    """Remove what was typed of `symbol` for the account on `day`; False when nothing was."""
    gone = conn.execute(
        "DELETE FROM positions WHERE account_id = ? AND date = ? AND source = 'manual' "
        "AND instrument_id IN (SELECT id FROM instruments WHERE symbol = ?)",
        (account, day.isoformat(), symbol),
    )
    return gone.rowcount > 0


def drop_if_empty(conn: sqlite3.Connection, account: int) -> bool:
    """Remove an account that only ever was typed once nothing is left of it, so that its
    name can be fed by statements or certificates after all."""
    left = conn.execute(
        "SELECT (SELECT count(*) FROM balances WHERE account_id = :a) "
        "+ (SELECT count(*) FROM positions WHERE account_id = :a) "
        "+ (SELECT count(*) FROM transactions WHERE account_id = :a) "
        "+ (SELECT count(*) FROM statement_accounts WHERE account_id = :a)",
        {"a": account},
    ).fetchone()[0]
    if left:
        return False
    conn.execute("DELETE FROM accounts WHERE id = ? AND source IS NULL", (account,))
    return True


def set_typed_balance(conn: sqlite3.Connection, account: int, day: date, amount: Decimal) -> None:
    """What a typed account held at the end of `day`, replacing an earlier figure for that day."""
    conn.execute(
        "INSERT OR REPLACE INTO balances (account_id, date, amount_nano, source) "
        "VALUES (?, ?, ?, 'manual')",
        (account, day.isoformat(), to_nano(amount)),
    )


def set_typed_holding(
    conn: sqlite3.Connection, account: int, day: date, holding: TypedHolding
) -> None:
    """What a typed account held of one instrument at the end of `day`, replacing an earlier
    figure for that day. Valued at the closes `scrooge prices` fetches for its symbol.

    An instrument already known (from a statement, or typed before) is kept as it is: typing
    never changes its type.
    """
    ensure_currency(conn, holding.currency)
    known = conn.execute(
        "SELECT id FROM instruments WHERE symbol = ? AND currency = ?",
        (holding.symbol, holding.currency),
    ).fetchone()
    instrument = (
        int(known[0])
        if known is not None
        else instrument_id(conn, holding.symbol, holding.tab or "Stocks", holding.currency)
    )
    conn.execute(
        "INSERT OR REPLACE INTO positions (account_id, instrument_id, date, quantity, source) "
        "VALUES (?, ?, ?, ?, 'manual')",
        (account, instrument, day.isoformat(), to_text(holding.quantity)),
    )


def set_holding(
    conn: sqlite3.Connection, account: int, day: date, holding: Holding, statement_file: int
) -> None:
    """What the statement says the account held of one instrument at the end of `day`.

    The row's price is the share's close that day, as far as net worth is concerned, for as
    long as the statement is committed. A bill's is a percentage of its face, and no price of
    the bill: its worth is the value on the row.
    """
    instrument = instrument_id(
        conn, holding.ticker, holding.asset_tab, holding.currency, option=holding.option
    )
    conn.execute(
        "INSERT OR REPLACE INTO positions (account_id, instrument_id, date, quantity, price, "
        "value_nano, source, statement_file_id, unvested) "
        "VALUES (?, ?, ?, ?, ?, ?, 'statement', ?, ?)",
        (
            account,
            instrument,
            day.isoformat(),
            to_text(holding.quantity),
            to_text(holding.price),
            to_nano(holding.value),
            statement_file,
            int(holding.unvested),
        ),
    )


def set_price(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    instrument: int,
    day: date,
    close: Decimal,
    *,
    source: str,
    fetched_at: str | None = None,
) -> None:
    """The instrument's close on `day` as `source` gives it, as it traded that day."""
    conn.execute(
        "INSERT OR REPLACE INTO prices (instrument_id, date, close, source, fetched_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (instrument, day.isoformat(), to_text(close), source, fetched_at),
    )


def set_rate(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    day: date,
    currency: str,
    rate: Decimal,
    *,
    source: str,
    fetched_at: str | None = None,
) -> None:
    """What one unit of `currency` was worth in francs at the close of `day`."""
    ensure_currency(conn, currency)
    conn.execute(
        "INSERT OR REPLACE INTO fx_rates (date, currency, rate_to_chf, source, fetched_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (day.isoformat(), currency, to_text(rate), source, fetched_at),
    )


@dataclass(frozen=True, slots=True)
class Instrument:
    id: int
    symbol: str
    type: str
    currency: str
    price_symbol: str | None  # where its prices are fetched; None until that is known


def account_names(conn: sqlite3.Connection) -> dict[int, str]:
    """Each account's name, by its id."""
    return {int(r[0]): str(r[1]) for r in conn.execute("SELECT id, name FROM accounts")}


def symbols(conn: sqlite3.Connection) -> dict[int, str]:
    """Each instrument's symbol, by its id."""
    return {int(r[0]): str(r[1]) for r in conn.execute("SELECT id, symbol FROM instruments")}


def instruments(conn: sqlite3.Connection) -> list[Instrument]:
    rows = conn.execute(
        "SELECT id, symbol, type, currency, price_symbol FROM instruments ORDER BY id"
    ).fetchall()
    return [Instrument(int(r[0]), r[1], r[2], r[3], r[4]) for r in rows]


def instruments_by_symbol(conn: sqlite3.Connection, symbol: str) -> list[Instrument]:
    """Every stored instrument with `symbol`, ordered by currency and id."""
    rows = conn.execute(
        "SELECT id, symbol, type, currency, price_symbol FROM instruments "
        "WHERE symbol = ? ORDER BY currency, id",
        (symbol,),
    ).fetchall()
    return [Instrument(int(r[0]), str(r[1]), str(r[2]), str(r[3]), r[4]) for r in rows]


def zero_valued_instruments(conn: sqlite3.Connection) -> set[int]:
    """Ids of instruments whose recorded trades and statement positions all have zero price,
    cost and value, and that have no typed (`manual`) positions."""
    seen: set[int] = set()
    excluded: set[int] = set()
    for inst_id, price, cost_nano in conn.execute(
        "SELECT instrument_id, price, cost_nano FROM trades"
    ):
        iid = int(inst_id)
        seen.add(iid)
        if price is None or Decimal(str(price)) != 0 or int(cost_nano) != 0:
            excluded.add(iid)
    for inst_id, source, price, value_nano in conn.execute(
        "SELECT instrument_id, source, price, value_nano FROM positions"
    ):
        iid = int(inst_id)
        if source != "statement":
            excluded.add(iid)
            continue
        seen.add(iid)
        if price is None or value_nano is None or Decimal(str(price)) != 0 or int(value_nano) != 0:
            excluded.add(iid)
    return seen - excluded


def set_price_symbol(conn: sqlite3.Connection, instrument: int, price_symbol: str) -> None:
    conn.execute("UPDATE instruments SET price_symbol = ? WHERE id = ?", (price_symbol, instrument))


def price_days(conn: sqlite3.Connection, instrument: int, source: str) -> tuple[date, date] | None:
    """The first and the latest day `source` has given a close of the instrument for."""
    row = conn.execute(
        "SELECT min(date), max(date) FROM prices WHERE instrument_id = ? AND source = ?",
        (instrument, source),
    ).fetchone()
    return None if row[0] is None else (date.fromisoformat(row[0]), date.fromisoformat(row[1]))


def rate_days(conn: sqlite3.Connection, currency: str, source: str) -> tuple[date, date] | None:
    """The first and the latest day `source` has given a rate of the currency for."""
    row = conn.execute(
        "SELECT min(date), max(date) FROM fx_rates WHERE currency = ? AND source = ?",
        (currency, source),
    ).fetchone()
    return None if row[0] is None else (date.fromisoformat(row[0]), date.fromisoformat(row[1]))


def newest_price(conn: sqlite3.Connection, instrument: int) -> date | None:
    """The latest day a close of the instrument is stored for, from any source."""
    row = conn.execute("SELECT max(date) FROM prices WHERE instrument_id = ?", (instrument,))
    found = row.fetchone()[0]
    return None if found is None else date.fromisoformat(found)


def newest_rate(conn: sqlite3.Connection, currency: str) -> date | None:
    """The latest day a rate of the currency is stored for, from any source."""
    found = conn.execute("SELECT max(date) FROM fx_rates WHERE currency = ?", (currency,))
    day = found.fetchone()[0]
    return None if day is None else date.fromisoformat(day)


def newest_market_day(conn: sqlite3.Connection) -> date | None:
    """The latest day any close or exchange rate is stored for, from any source."""
    row = conn.execute(
        "SELECT max(day) FROM ("
        "SELECT max(date) AS day FROM prices "
        "UNION ALL "
        "SELECT max(date) AS day FROM fx_rates"
        ")"
    ).fetchone()
    found = row[0]
    return None if found is None else date.fromisoformat(found)


def asked_from(conn: sqlite3.Connection, series: str, source: str) -> date | None:
    """The earliest day a request to `source` for the series began on, if one was made."""
    row = conn.execute(
        "SELECT first_day FROM asked_from WHERE series = ? AND source = ?", (series, source)
    ).fetchone()
    return None if row is None else date.fromisoformat(row[0])


def set_asked_from(conn: sqlite3.Connection, series: str, source: str, day: date) -> None:
    """Remember that the series was asked for from `day`, unless it was from an earlier one."""
    conn.execute(
        "INSERT INTO asked_from (series, source, first_day) VALUES (?, ?, ?) "
        "ON CONFLICT (series, source) DO UPDATE SET first_day = min(first_day, excluded.first_day)",
        (series, source, day.isoformat()),
    )


def add_price(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    instrument: int,
    day: date,
    close: Decimal,
    *,
    source: str,
    fetched_at: str,
) -> int:
    """Keep a fetched close, unless that source already gave one for the day: a close that
    is stored is never fetched again (D10). Returns how many rows were added."""
    return conn.execute(
        "INSERT OR IGNORE INTO prices (instrument_id, date, close, source, fetched_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (instrument, day.isoformat(), to_text(close), source, fetched_at),
    ).rowcount


def add_rate(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    day: date,
    currency: str,
    rate: Decimal,
    *,
    source: str,
    fetched_at: str,
) -> int:
    """Keep a fetched rate, unless that source already gave one for the day."""
    ensure_currency(conn, currency)
    return conn.execute(
        "INSERT OR IGNORE INTO fx_rates (date, currency, rate_to_chf, source, fetched_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (day.isoformat(), currency, to_text(rate), source, fetched_at),
    ).rowcount


def add_split(
    conn: sqlite3.Connection, instrument: int, day: date, numerator: int, denominator: int
) -> int:
    """Keep a split, unless one is stored for that day already."""
    return conn.execute(
        "INSERT OR IGNORE INTO splits (instrument_id, date, numerator, denominator) "
        "VALUES (?, ?, ?, ?)",
        (instrument, day.isoformat(), numerator, denominator),
    ).rowcount


def add_dividend(conn: sqlite3.Connection, instrument: int, day: date, amount: Decimal) -> int:
    """Keep a cash dividend per share, unless one is stored for that day already."""
    return conn.execute(
        "INSERT OR IGNORE INTO dividends (instrument_id, date, amount) VALUES (?, ?, ?)",
        (instrument, day.isoformat(), to_text(amount)),
    ).rowcount


def currencies(conn: sqlite3.Connection) -> list[str]:
    return [str(row[0]) for row in conn.execute("SELECT code FROM currencies ORDER BY code")]


def first_day(conn: sqlite3.Connection) -> date | None:
    """The earliest day anything is known for: a transaction or a balance."""
    row = conn.execute(
        "SELECT min(day) FROM (SELECT min(booking_date) AS day FROM transactions "
        "UNION ALL SELECT min(date) FROM transactions UNION ALL SELECT min(date) FROM balances)"
    ).fetchone()
    return None if row[0] is None else date.fromisoformat(row[0])


def set_statement_values(
    conn: sqlite3.Connection, statement_file: int, values: Iterable[PrintedValue]
) -> None:
    """The statement's own valuation, replacing what an earlier import of the file stored."""
    conn.execute("DELETE FROM statement_values WHERE statement_file_id = ?", (statement_file,))
    for value in values:
        ensure_currency(conn, value.currency)
        conn.execute(
            "INSERT INTO statement_values (statement_file_id, label, currency, value_nano) "
            "VALUES (?, ?, ?, ?)",
            (statement_file, value.label, value.currency, to_nano(value.value)),
        )


def set_statement_rates(
    conn: sqlite3.Connection, statement_file: int, day: date, rates: Mapping[str, Decimal]
) -> None:
    """The rates the statement prints for `day` (currency to francs per unit); an import of
    the same file again replaces them. They go with the file."""
    for currency, rate in rates.items():
        ensure_currency(conn, currency)
        conn.execute(
            "INSERT OR REPLACE INTO statement_rates "
            "(statement_file_id, currency, date, rate_to_chf) VALUES (?, ?, ?, ?)",
            (statement_file, currency, day.isoformat(), to_text(rate)),
        )


def file_scope(
    file_column: str, file_ids: Collection[int] | None, *, include_null: bool = False
) -> tuple[str, tuple[int, ...]]:
    """SQL `AND ...` condition and parameters keeping rows of committed statements and `file_ids`
    (plus rows without a statement when `include_null` is True). Empty when `file_ids` is None.
    """
    if file_ids is None:
        return "", ()
    ids = tuple(file_ids)
    parts: list[str] = []
    if include_null:
        parts.append(f"{file_column} IS NULL")
    parts.append(
        f"EXISTS (SELECT 1 FROM statement_files cf "  # noqa: S608  # `file_column` is a column name given by the callers
        f"WHERE cf.id = {file_column} AND cf.committed_at IS NOT NULL)"
    )
    if ids:
        parts.append(f"{file_column} IN ({marks(len(ids))})")
    return f"AND ({' OR '.join(parts)}) ", ids


def anchors(
    conn: sqlite3.Connection, owner: int, *, file_ids: Collection[int] | None = None
) -> list[Anchor]:
    """Every statement balance of the owner's accounts, by account and then by day.

    Not those of an account that is carried flat (kind `manual`): what a pension certificate
    states does not follow from the one before it, and nothing is booked in between. With
    `file_ids`, only committed statements and `file_ids` are read.
    """
    scope, args = file_scope("b.statement_file_id", file_ids)
    rows = conn.execute(
        "SELECT b.account_id, a.name, a.currency, b.date, b.amount_nano, f.period_start > b.date "  # noqa: S608  # only fixed SQL and "?" marks are interpolated
        "FROM balances b JOIN accounts a ON a.id = b.account_id "
        "JOIN statement_files f ON f.id = b.statement_file_id "
        f"WHERE a.owner_id = ? AND b.source = 'statement' AND a.kind <> 'manual' {scope}"
        "ORDER BY b.account_id, b.date",
        (owner, *args),
    ).fetchall()
    return [
        Anchor(int(r[0]), str(r[1]), str(r[2]), date.fromisoformat(r[3]), int(r[4]), bool(r[5]))
        for r in rows
    ]


def own_flow(
    conn: sqlite3.Connection,
    account: int,
    after: date,
    until: date,
    *,
    file_ids: Collection[int] | None = None,
) -> int:
    """What the account's own statements moved after `after`, up to and including `until`.

    Rows another source books on the account are left out: they stand for rows the account's
    own statement already has (D3: the card purchases behind the card debit on the bank). With
    `file_ids`, only committed statements and `file_ids` are counted.
    """
    scope, args = file_scope("t.statement_file_id", file_ids)
    row = conn.execute(
        "SELECT coalesce(sum(t.amount_nano), 0) FROM transactions t "  # noqa: S608  # only fixed SQL and "?" marks are interpolated
        "JOIN accounts a ON a.id = t.account_id "
        "JOIN statement_files f ON f.id = t.statement_file_id AND f.source = a.source "
        f"WHERE t.account_id = ? AND t.booking_date > ? AND t.booking_date <= ? {scope}",
        (account, after.isoformat(), until.isoformat(), *args),
    ).fetchone()
    return int(row[0])


# What makes a row of `transactions t` wait for a category: the one condition behind the count
# that blocks a commit, the rows the month page lists and the rows a category can be given to.
WAITING = "t.category_id IS NULL AND t.kind <> 'internal'"


def uncategorized(
    conn: sqlite3.Connection, owner: int, *, file_ids: Collection[int] | None = None
) -> int:
    """How many of the owner's rows still need a category; with `file_ids`, only those in
    committed statements and `file_ids`."""
    scope, args = file_scope("t.statement_file_id", file_ids, include_null=True)
    row = conn.execute(
        "SELECT count(*) FROM transactions t JOIN accounts a ON a.id = t.account_id "  # noqa: S608  # only fixed SQL and "?" marks are interpolated
        f"WHERE a.owner_id = ? AND {WAITING} {scope}",
        (owner, *args),
    ).fetchone()
    return int(row[0])


@dataclass(frozen=True, slots=True)
class Waiting:
    """A row to give a category to, with what a choice for it depends on."""

    id: str
    amount_nano: int
    kind: str
    description: str
    counterparty: str


def committed_or_typed(file_column: str) -> str:
    """The SQL condition that keeps a row whose statement is committed, or that no statement
    gave (typed by hand). `file_column` is the row's `statement_file_id`, with its table's alias.

    One rule for every reader of transactions, balances and positions that shows committed
    data only; a staged or discarded statement's rows fail it.
    """
    return (
        f"({file_column} IS NULL OR EXISTS (SELECT 1 FROM statement_files cf "  # noqa: S608  # `file_column` is a column name given by the callers
        f"WHERE cf.id = {file_column} AND cf.committed_at IS NOT NULL))"
    )


# What can be given another category: money in or out as the statement books it, whose
# category a rule or a choice gave. The rest (trades, dividends, the interest split off a
# bill) is categorized by what it is.
CHANGEABLE = (
    "t.category_id IS NOT NULL AND t.kind IN ('income', 'expense', 'transfer') "
    "AND t.split_of IS NULL"
)


def waiting(
    conn: sqlite3.Connection, owner: int, ids: Collection[str], *, change: bool = False
) -> list[Waiting]:
    """Those of `ids` that are rows of the owner and still need a category; with `change`,
    those that have one which can be changed, staged or committed."""
    rows = conn.execute(
        "SELECT t.id, t.amount_nano, t.kind, t.description, t.counterparty "  # noqa: S608  # only "?" marks and the fixed text above are interpolated
        "FROM transactions t JOIN accounts a ON a.id = t.account_id "
        f"WHERE a.owner_id = ? AND {CHANGEABLE if change else WAITING} "
        f"AND t.id IN ({marks(len(ids))}) ORDER BY t.id",
        (owner, *ids),
    ).fetchall()
    return [Waiting(r[0], int(r[1]), r[2], r[3], r[4]) for r in rows]


def waiting_in_files(
    conn: sqlite3.Connection, owner: int, file_ids: Collection[int]
) -> list[Waiting]:
    """Rows of `owner` in `file_ids` that still need a category (`WAITING`), in id order."""
    if not file_ids:
        return []
    rows = conn.execute(
        "SELECT t.id, t.amount_nano, t.kind, t.description, t.counterparty "  # noqa: S608  # only "?" marks and the fixed text above are interpolated
        "FROM transactions t JOIN accounts a ON a.id = t.account_id "
        f"WHERE a.owner_id = ? AND {WAITING} "
        f"AND t.statement_file_id IN ({marks(len(file_ids))}) ORDER BY t.id",
        (owner, *file_ids),
    ).fetchall()
    return [Waiting(r[0], int(r[1]), r[2], r[3], r[4]) for r in rows]


@dataclass(frozen=True, slots=True)
class Categorized:
    """A row whose category can be changed, with what a rule reads of it."""

    id: str
    account: str
    amount_nano: int
    kind: str
    description: str
    counterparty: str
    category: str  # the key
    side: str  # of the category: expenses, income or transfer


def categorized(conn: sqlite3.Connection, owner: int, ids: Collection[str]) -> list[Categorized]:
    """Those of `ids` that are rows of the owner whose category can be changed (`CHANGEABLE`),
    staged or committed, in the order of their ids."""
    rows = conn.execute(
        "SELECT t.id, a.name, t.amount_nano, t.kind, t.description, t.counterparty, c.key, "  # noqa: S608  # only "?" marks and the fixed text above are interpolated
        "c.side FROM transactions t JOIN accounts a ON a.id = t.account_id "
        f"JOIN categories c ON c.id = t.category_id WHERE a.owner_id = ? AND {CHANGEABLE} "
        f"AND t.id IN ({marks(len(ids))}) ORDER BY t.id",
        (owner, *ids),
    ).fetchall()
    return [Categorized(r[0], r[1], int(r[2]), r[3], r[4], r[5], r[6], r[7]) for r in rows]


def set_category(
    conn: sqlite3.Connection, txn_id: str, category: int, source: str, kind: str
) -> None:
    """Set the category and kind of a row. Only an income or expense is money between two people
    (D14): with another kind the row stops naming the other person, as it would after an import.
    """
    conn.execute(
        "UPDATE transactions SET category_id = ?1, category_source = ?2, kind = ?3, "
        "counterparty_owner_id = CASE WHEN ?3 IN ('income', 'expense') "
        "THEN counterparty_owner_id END WHERE id = ?4",
        (category, source, kind, txn_id),
    )


@dataclass(frozen=True, slots=True)
class RuleRow:
    """A non-manual flow or transfer row eligible for rule re-application."""

    id: str
    owner: str
    account: str
    amount_nano: int
    kind: str
    description: str
    counterparty: str
    category_id: int | None
    category: str | None  # the key, or None when uncategorized
    category_source: str | None
    counterparty_owner_id: int | None
    counterparty_paired: bool
    committed: bool


def _rule_row(row: sqlite3.Row, *, committed: bool) -> RuleRow:
    return RuleRow(
        id=str(row[0]),
        owner=str(row[1]),
        account=str(row[2]),
        amount_nano=int(row[3]),
        kind=str(row[4]),
        description=str(row[5]),
        counterparty=str(row[6]),
        category_id=None if row[7] is None else int(row[7]),
        category=None if row[8] is None else str(row[8]),
        category_source=None if row[9] is None else str(row[9]),
        counterparty_owner_id=None if row[10] is None else int(row[10]),
        counterparty_paired=bool(row[11]),
        committed=committed,
    )


def rule_rows(conn: sqlite3.Connection, owner: str | None = None) -> list[RuleRow]:
    """Every changeable non-manual row of `owner` (or everyone), in id order."""
    rows = conn.execute(
        "SELECT t.id, o.name, a.name, t.amount_nano, t.kind, t.description, t.counterparty, "
        "t.category_id, c.key, t.category_source, t.counterparty_owner_id, "
        "t.counterparty_paired, (t.statement_file_id IS NULL OR f.committed_at IS NOT NULL) "
        "FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id "
        "JOIN owners o ON o.id = a.owner_id "
        "LEFT JOIN categories c ON c.id = t.category_id "
        "LEFT JOIN statement_files f ON f.id = t.statement_file_id "
        "WHERE o.name = coalesce(?, o.name) "
        "AND t.kind IN ('income', 'expense', 'transfer') "
        "AND t.split_of IS NULL "
        "AND (t.category_source IS NULL OR t.category_source = 'rule') "
        "AND NOT EXISTS (SELECT 1 FROM overrides ov WHERE ov.transaction_id = t.id) "
        "ORDER BY t.id",
        (owner,),
    ).fetchall()
    return [_rule_row(r, committed=bool(r[12])) for r in rows]


def committed_row(conn: sqlite3.Connection, owner: str, txn_id: str) -> tuple[RuleRow, bool] | None:
    """The committed or typed row `(owner, txn_id)` and whether it is `CHANGEABLE`, or None."""
    row = conn.execute(
        "SELECT t.id, o.name, a.name, t.amount_nano, t.kind, t.description, t.counterparty, "  # noqa: S608  # only fixed SQL fragments are interpolated
        "t.category_id, c.key, t.category_source, t.counterparty_owner_id, "
        f"t.counterparty_paired, ({CHANGEABLE}) "
        "FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id "
        "JOIN owners o ON o.id = a.owner_id "
        "LEFT JOIN categories c ON c.id = t.category_id "
        f"WHERE o.name = ? AND t.id = ? AND {committed_or_typed('t.statement_file_id')}",
        (owner, txn_id),
    ).fetchone()
    if row is None:
        return None
    return _rule_row(row, committed=True), bool(row[12])


def committed_changeable_rows(conn: sqlite3.Connection, owner: str) -> list[RuleRow]:
    """Every committed or typed changeable row of `owner`, in id order."""
    rows = conn.execute(
        "SELECT t.id, o.name, a.name, t.amount_nano, t.kind, t.description, t.counterparty, "  # noqa: S608  # only fixed SQL fragments are interpolated
        "t.category_id, c.key, t.category_source, t.counterparty_owner_id, "
        "t.counterparty_paired "
        "FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id "
        "JOIN owners o ON o.id = a.owner_id "
        "LEFT JOIN categories c ON c.id = t.category_id "
        f"WHERE o.name = ? AND {CHANGEABLE} AND {committed_or_typed('t.statement_file_id')} "
        "ORDER BY t.id",
        (owner,),
    ).fetchall()
    return [_rule_row(r, committed=True) for r in rows]


def apply_rule_category(  # noqa: PLR0913  # the row and its updated rule-assigned fields
    conn: sqlite3.Connection,
    txn_id: str,
    category: int | None,
    kind: str,
    counterparty_owner: int | None,
    *,
    paired: bool = False,
) -> None:
    """Update a non-manual row's rule-assigned category, kind, and counterparty owner.

    Only income/expense rows may carry a counterparty owner (D14); transfers clear both
    `counterparty_owner_id` and `counterparty_paired`.
    """
    source = None if category is None else "rule"
    conn.execute(
        "UPDATE transactions SET category_id = ?1, category_source = ?2, kind = ?3, "
        "counterparty_owner_id = CASE WHEN ?3 IN ('income', 'expense') THEN ?4 END, "
        "counterparty_paired = CASE WHEN ?3 IN ('income', 'expense') AND ?4 IS NOT NULL "
        "THEN ?5 ELSE 0 END "
        "WHERE id = ?6",
        (category, source, kind, counterparty_owner, int(paired), txn_id),
    )


def set_override(
    conn: sqlite3.Connection, txn_id: str, category: int, kind: str | None, created_at: str
) -> None:
    """Remember a choice made for this row alone: `apply_overrides` restores it after an import.

    `kind` is None unless the choice changed it: the row then keeps whatever kind a later
    import gives it. A kind an earlier choice stored stays until a choice gives another: the
    kind the import gives is still the one that choice changed.
    """
    conn.execute(
        "INSERT INTO overrides (transaction_id, category_id, kind, created_at) "
        "VALUES (?, ?, ?, ?) ON CONFLICT (transaction_id) DO UPDATE SET "
        "category_id = excluded.category_id, kind = COALESCE(excluded.kind, kind), "
        "created_at = excluded.created_at",
        (txn_id, category, kind, created_at),
    )


def delete_override(conn: sqlite3.Connection, txn_id: str) -> bool:
    """Remove any per-row manual override for `txn_id`; True when one existed."""
    return conn.execute("DELETE FROM overrides WHERE transaction_id = ?", (txn_id,)).rowcount > 0


@dataclass(frozen=True, slots=True)
class Logo:
    media_type: str
    image: bytes
    digest: str  # SHA-256 of `image`, hex


@dataclass(frozen=True, slots=True)
class LogoInstrument:
    """One non-bill, non-bond, non-option instrument eligible for a logo, deduplicated by symbol."""

    symbol: str
    name: str
    type: str
    price_symbol: str | None


def logo_targets(conn: sqlite3.Connection, symbol: str | None = None) -> list[LogoInstrument]:
    """Eligible non-bill, non-bond, non-option instruments, deduplicated by symbol.

    Without `symbol`, only instruments held or traded are returned (excluding benchmark-only rows).
    """
    rows = conn.execute(
        "SELECT i.symbol, i.name, i.type, i.price_symbol FROM instruments i "
        "WHERE i.type NOT IN ('bill', 'bond', 'option') "
        "AND (?1 IS NOT NULL AND i.symbol = ?1 "
        "OR ?1 IS NULL AND (EXISTS (SELECT 1 FROM positions p WHERE p.instrument_id = i.id) "
        "OR EXISTS (SELECT 1 FROM trades t WHERE t.instrument_id = i.id))) "
        "ORDER BY i.symbol, i.id",
        (symbol,),
    ).fetchall()
    grouped: dict[str, LogoInstrument] = {}
    for sym, name, kind, price_symbol in rows:
        key = str(sym)
        ps = str(price_symbol) if price_symbol else None
        prev = grouped.get(key)
        if prev is None:
            grouped[key] = LogoInstrument(key, str(name), str(kind), ps)
        else:
            grouped[key] = LogoInstrument(
                key, prev.name or str(name), prev.type, prev.price_symbol or ps
            )
    return list(grouped.values())


def set_logo(conn: sqlite3.Connection, symbol: str, logo: Logo, source: str, added_at: str) -> None:
    """Keep `logo` for the instrument `symbol`, in place of any it had."""
    conn.execute(
        "INSERT OR REPLACE INTO logos (symbol, media_type, image, digest, source, added_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (symbol, logo.media_type, logo.image, logo.digest, source, added_at),
    )


def add_logo(conn: sqlite3.Connection, symbol: str, logo: Logo, source: str, added_at: str) -> int:
    """Keep `logo` for `symbol` only when it has none yet; returns 1 when stored, else 0."""
    return conn.execute(
        "INSERT OR IGNORE INTO logos (symbol, media_type, image, digest, source, added_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (symbol, logo.media_type, logo.image, logo.digest, source, added_at),
    ).rowcount


def remove_logo(conn: sqlite3.Connection, symbol: str) -> bool:
    """Forget the logo of `symbol`; False when it had none."""
    return conn.execute("DELETE FROM logos WHERE symbol = ?", (symbol,)).rowcount > 0


def logo_digests(conn: sqlite3.Connection) -> dict[str, str]:
    """Symbol -> the digest of its logo, for every symbol that has one."""
    return dict(conn.execute("SELECT symbol, digest FROM logos ORDER BY symbol").fetchall())


def logo(conn: sqlite3.Connection, symbol: str) -> Logo | None:
    row = conn.execute(
        "SELECT media_type, image, digest FROM logos WHERE symbol = ?", (symbol,)
    ).fetchone()
    return None if row is None else Logo(row[0], bytes(row[1]), row[2])


@dataclass(frozen=True, slots=True)
class DismissedRecurrence:
    """A detected recurring payment that was dismissed as not recurring."""

    id: str
    owner: str
    account: str
    name: str
    every: str  # "monthly" or "yearly"
    dismissed_at: str


def dismiss_recurrence(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    recurrence_id: str,
    owner: int,
    *,
    account: str,
    name: str,
    every: str,
    dismissed_at: str,
) -> None:
    """Remember that `recurrence_id` was dismissed as not recurring."""
    conn.execute(
        "INSERT INTO dismissed_recurrences (id, owner_id, account, name, every, dismissed_at) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (id) DO UPDATE SET owner_id = excluded.owner_id, account = excluded.account, "
        "name = excluded.name, every = excluded.every, dismissed_at = excluded.dismissed_at",
        (recurrence_id, owner, account, name, every, dismissed_at),
    )


def restore_recurrence(conn: sqlite3.Connection, recurrence_id: str) -> bool:
    """Remove a dismissed recurrence so it is listed again; False when it was not dismissed."""
    return (
        conn.execute("DELETE FROM dismissed_recurrences WHERE id = ?", (recurrence_id,)).rowcount
        > 0
    )


def dismissed_recurrences(
    conn: sqlite3.Connection, owner: str | None = None
) -> tuple[DismissedRecurrence, ...]:
    """The dismissed recurrences of `owner`, or of everyone, most recently dismissed first."""
    rows = conn.execute(
        "SELECT d.id, o.name, d.account, d.name, d.every, d.dismissed_at "
        "FROM dismissed_recurrences d JOIN owners o ON o.id = d.owner_id "
        "WHERE o.name = coalesce(?, o.name) "
        "ORDER BY d.dismissed_at DESC, d.name, d.id",
        (owner,),
    ).fetchall()
    return tuple(
        DismissedRecurrence(str(r[0]), str(r[1]), str(r[2]), str(r[3]), str(r[4]), str(r[5]))
        for r in rows
    )


def dismissed_recurrence_ids(conn: sqlite3.Connection, owner: str | None = None) -> set[str]:
    """The ids of dismissed recurrences of `owner`, or of everyone."""
    rows = conn.execute(
        "SELECT d.id FROM dismissed_recurrences d JOIN owners o ON o.id = d.owner_id "
        "WHERE o.name = coalesce(?, o.name)",
        (owner,),
    ).fetchall()
    return {str(r[0]) for r in rows}


CostScope = Literal["position", "opening"]


def _cost_scope(raw: object) -> CostScope:
    return "opening" if str(raw) == "opening" else "position"


@dataclass(frozen=True, slots=True)
class ManualCost:
    """User-supplied manual cost basis override for one position (`account_id`, `instrument_id`)."""

    account_id: int
    instrument_id: int
    cost: Decimal
    currency: str
    day: date | None
    note: str
    updated_at: str
    scope: CostScope = "position"


def set_position_cost(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    account: int,
    instrument: int,
    *,
    cost: Decimal,
    currency: str,
    day: date | None = None,
    note: str = "",
    updated_at: str,
    scope: CostScope = "position",
) -> None:
    """Store or replace the manual cost basis override for `(account, instrument)`."""
    ensure_currency(conn, currency)
    conn.execute(
        "INSERT INTO position_costs "
        "(account_id, instrument_id, cost_nano, currency, date, note, updated_at, scope) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (account_id, instrument_id) DO UPDATE SET "
        "cost_nano = excluded.cost_nano, currency = excluded.currency, "
        "date = excluded.date, note = excluded.note, updated_at = excluded.updated_at, "
        "scope = excluded.scope",
        (
            account,
            instrument,
            to_nano(cost),
            currency,
            None if day is None else day.isoformat(),
            note,
            updated_at,
            scope,
        ),
    )


def remove_position_cost(conn: sqlite3.Connection, account: int, instrument: int) -> bool:
    """Remove the manual cost basis override for `(account, instrument)`; False when none."""
    return (
        conn.execute(
            "DELETE FROM position_costs WHERE account_id = ? AND instrument_id = ?",
            (account, instrument),
        ).rowcount
        > 0
    )


def position_cost(conn: sqlite3.Connection, account: int, instrument: int) -> ManualCost | None:
    """The manual cost basis override for `(account, instrument)`, if any."""
    row = conn.execute(
        "SELECT account_id, instrument_id, cost_nano, currency, date, note, updated_at, scope "
        "FROM position_costs WHERE account_id = ? AND instrument_id = ?",
        (account, instrument),
    ).fetchone()
    if row is None:
        return None
    return ManualCost(
        int(row[0]),
        int(row[1]),
        from_nano(int(row[2])),
        str(row[3]),
        None if row[4] is None else date.fromisoformat(str(row[4])),
        str(row[5]),
        str(row[6]),
        _cost_scope(row[7]),
    )


def position_costs(
    conn: sqlite3.Connection, owner_id: int | None = None
) -> dict[tuple[int, int], ManualCost]:
    """Manual cost basis overrides of `owner_id` (or everyone), by `(account_id, instrument_id)`."""
    rows = conn.execute(
        "SELECT pc.account_id, pc.instrument_id, pc.cost_nano, pc.currency, pc.date, pc.note, "
        "pc.updated_at, pc.scope FROM position_costs pc "
        "JOIN accounts a ON a.id = pc.account_id "
        "WHERE a.owner_id = coalesce(?, a.owner_id) "
        "ORDER BY pc.account_id, pc.instrument_id",
        (owner_id,),
    ).fetchall()
    return {
        (int(r[0]), int(r[1])): ManualCost(
            int(r[0]),
            int(r[1]),
            from_nano(int(r[2])),
            str(r[3]),
            None if r[4] is None else date.fromisoformat(str(r[4])),
            str(r[5]),
            str(r[6]),
            _cost_scope(r[7]),
        )
        for r in rows
    }


@dataclass(frozen=True, slots=True)
class NamedManualCost:
    """Manual cost basis override joined with owner, account, and instrument details."""

    owner: str
    account: str
    account_id: int
    instrument_id: int
    symbol: str
    name: str
    kind: str
    currency: str
    cost: Decimal
    day: date | None
    note: str
    account_closed: bool
    scope: CostScope = "position"


def list_position_costs(
    conn: sqlite3.Connection, owner_id: int | None = None
) -> tuple[NamedManualCost, ...]:
    """All manual cost basis overrides of `owner_id` (or everyone),
    sorted by owner/account/symbol."""
    rows = conn.execute(
        "SELECT o.name, a.name, pc.account_id, pc.instrument_id, i.symbol, i.name, i.type, "
        "pc.currency, pc.cost_nano, pc.date, pc.note, a.closed_on IS NOT NULL, pc.scope "
        "FROM position_costs pc "
        "JOIN accounts a ON a.id = pc.account_id "
        "JOIN owners o ON o.id = a.owner_id "
        "JOIN instruments i ON i.id = pc.instrument_id "
        "WHERE a.owner_id = coalesce(?, a.owner_id) "
        "ORDER BY o.name, a.name, i.symbol, pc.currency",
        (owner_id,),
    ).fetchall()
    return tuple(
        NamedManualCost(
            owner=str(r[0]),
            account=str(r[1]),
            account_id=int(r[2]),
            instrument_id=int(r[3]),
            symbol=str(r[4]),
            name=str(r[5]),
            kind=str(r[6]),
            currency=str(r[7]),
            cost=from_nano(int(r[8])),
            day=None if r[9] is None else date.fromisoformat(str(r[9])),
            note=str(r[10]),
            account_closed=bool(r[11]),
            scope=_cost_scope(r[12]),
        )
        for r in rows
    )


@dataclass(frozen=True, slots=True)
class MarketRefreshState:
    """Persisted status of the last market-data refresh attempt (single-row table)."""

    last_checked_at: str | None
    last_succeeded_at: str | None
    last_error: str | None
    last_closes: int
    last_rates: int
    last_splits: int
    last_dividends: int


def _utc_iso(moment: datetime) -> str:
    """Format a timezone-aware datetime as canonical UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`)."""
    if moment.tzinfo is None:
        msg = "timestamps must be timezone-aware"
        raise ValueError(msg)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_market_refresh_state(conn: sqlite3.Connection) -> MarketRefreshState | None:
    """Return the persisted market refresh state, or None before any refresh has run."""
    row = conn.execute(
        "SELECT last_checked_at, last_succeeded_at, last_error, "
        "last_closes, last_rates, last_splits, last_dividends "
        "FROM market_refresh_state WHERE id = 1"
    ).fetchone()
    if row is None:
        return None
    return MarketRefreshState(
        last_checked_at=None if row[0] is None else str(row[0]),
        last_succeeded_at=None if row[1] is None else str(row[1]),
        last_error=None if row[2] is None else str(row[2]),
        last_closes=int(row[3]),
        last_rates=int(row[4]),
        last_splits=int(row[5]),
        last_dividends=int(row[6]),
    )


def record_market_refresh_state(  # noqa: PLR0913  # one argument per column
    conn: sqlite3.Connection,
    *,
    checked_at: datetime,
    error: str | None = None,
    closes: int = 0,
    rates: int = 0,
    splits: int = 0,
    dividends: int = 0,
) -> MarketRefreshState:
    """Persist the outcome of a market-data refresh attempt.

    When `error` is None, updates both `last_checked_at` and `last_succeeded_at` and clears
    `last_error`. When `error` is set, preserves any prior `last_succeeded_at` timestamp.
    """
    checked = _utc_iso(checked_at)
    succeeded = checked if error is None else None
    row = conn.execute(
        "INSERT INTO market_refresh_state "
        "(id, last_checked_at, last_succeeded_at, last_error, "
        "last_closes, last_rates, last_splits, last_dividends) "
        "VALUES (1, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (id) DO UPDATE SET "
        "last_checked_at = excluded.last_checked_at, "
        "last_succeeded_at = coalesce(excluded.last_succeeded_at, "
        "market_refresh_state.last_succeeded_at), "
        "last_error = excluded.last_error, "
        "last_closes = excluded.last_closes, "
        "last_rates = excluded.last_rates, "
        "last_splits = excluded.last_splits, "
        "last_dividends = excluded.last_dividends "
        "RETURNING last_succeeded_at",
        (checked, succeeded, error, closes, rates, splits, dividends),
    ).fetchone()
    last_succeeded = None if row[0] is None else str(row[0])
    return MarketRefreshState(
        last_checked_at=checked,
        last_succeeded_at=last_succeeded,
        last_error=error,
        last_closes=closes,
        last_rates=rates,
        last_splits=splits,
        last_dividends=dividends,
    )
