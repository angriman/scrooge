"""Change the categories the database holds, for the settings page: rename one, move the rows
of one to another, take out one nothing carries.

A row points to its category by id, so a new name is one row of `categories` and the whole
history follows. Each category is named here by its key; an added one renamed gets the key of
its new name. The built-in taxonomy (`categories.py`) is never renamed or taken out here:
`seed_categories` would only put it back. The caller runs each in a transaction of its own,
with what it changes in the YAML files.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence

from scrooge import categories

# The categories a row can carry, by key: leaves, never the top-level expense categories.
_LEAVES = (
    "SELECT id, side, parent_id FROM categories "
    "WHERE key = ? AND (side <> 'expenses' OR parent_id IS NOT NULL)"
)


def _groups() -> str:
    return json.dumps(list(categories.SYSTEM_GROUPS))


def _leaves(conn: sqlite3.Connection, name: str) -> dict[str, int]:
    """Side -> id of every leaf category of key `name`."""
    return {row["side"]: int(row["id"]) for row in conn.execute(_LEAVES, (name,))}


def carried(conn: sqlite3.Connection, name: str) -> int:
    """How many rows, staged or committed, carry the category of key `name`, or keep it as a choice
    made by hand that a new import puts back."""
    ids = json.dumps(list(_leaves(conn, name).values()))
    found = conn.execute(
        "SELECT (SELECT count(*) FROM transactions WHERE category_id IN "
        "(SELECT value FROM json_each(?1))) + (SELECT count(*) FROM overrides WHERE category_id "
        "IN (SELECT value FROM json_each(?1)))",
        (ids,),
    ).fetchone()
    return int(found[0])


def rename(conn: sqlite3.Connection, old: str, new: str) -> int:
    """Call the added category of key `old` `new`, and so the added group of that key, if
    any: each gets the key of its new name. Returns how many rows carry it."""
    rows = carried(conn, old)
    conn.execute(
        "UPDATE categories SET name = ?2, key = ?4 WHERE key = ?1 AND (side <> 'expenses' "
        "OR parent_id IS NOT NULL OR key NOT IN (SELECT value FROM json_each(?3)))",
        (old, new, _groups(), categories.key(new)),
    )
    return rows


def merge(conn: sqlite3.Connection, source: str, target: str) -> int:
    """Give every row of the key `source` the category `target` on the same side, which the caller
    made sure it has. Choices made by hand follow. Returns how many rows were moved."""
    into = _leaves(conn, target)
    moved = 0
    for side, number in _leaves(conn, source).items():
        moved += conn.execute(
            "UPDATE transactions SET category_id = ? WHERE category_id = ?", (into[side], number)
        ).rowcount
        conn.execute(
            "UPDATE overrides SET category_id = ? WHERE category_id = ?", (into[side], number)
        )
    return moved


def move(conn: sqlite3.Connection, name: str, group: str) -> int:
    """Put the expense category of key `name` under the top-level category `group` (one of
    that key, else a new one of that name), and take out the added group it leaves empty.
    Returns how many rows carry it."""
    leaf, before = conn.execute(
        "SELECT id, parent_id FROM categories WHERE side = 'expenses' AND parent_id IS NOT NULL "
        "AND key = ?",
        (name,),
    ).fetchone()
    conn.execute(
        "INSERT OR IGNORE INTO categories (key, name, parent_id, side, sort_order) "
        "SELECT ?, ?, NULL, 'expenses', coalesce(max(sort_order), 0) + 1 FROM categories",
        (categories.key(group), group),
    )
    (parent,) = conn.execute(
        "SELECT id FROM categories WHERE side = 'expenses' AND parent_id IS NULL AND key = ?",
        (categories.key(group),),
    ).fetchone()
    conn.execute("UPDATE categories SET parent_id = ? WHERE id = ?", (parent, leaf))
    _drop_if_empty(conn, before)
    return carried(conn, name)


def drop(conn: sqlite3.Connection, name: str) -> None:
    """Take out the added category of key `name`, which nothing carries, and the added group it
    leaves empty."""
    groups = [row["parent_id"] for row in conn.execute(_LEAVES, (name,)) if row["parent_id"]]
    conn.execute(
        "DELETE FROM categories WHERE key = ? AND (side <> 'expenses' OR parent_id IS NOT NULL)",
        (name,),
    )
    for group in groups:
        _drop_if_empty(conn, group)


def rename_group(conn: sqlite3.Connection, old: str, new: str) -> int:
    """Call the non-system top-level expense group of key `old` `new`, leaving child leaves
    untouched. Returns how many leaf categories sit under that group."""
    found = conn.execute(
        "SELECT count(*) FROM categories c JOIN categories p ON p.id = c.parent_id "
        "WHERE p.side = 'expenses' AND p.parent_id IS NULL AND p.key = ? "
        "AND p.key NOT IN (SELECT value FROM json_each(?))",
        (old, _groups()),
    ).fetchone()
    conn.execute(
        "UPDATE categories SET name = ?2, key = ?4 "
        "WHERE side = 'expenses' AND parent_id IS NULL AND key = ?1 "
        "AND key NOT IN (SELECT value FROM json_each(?3))",
        (old, new, _groups(), categories.key(new)),
    )
    return int(found[0])


def merge_group(conn: sqlite3.Connection, source: str, target: str) -> int:
    """Move every leaf category under the non-system expense group `source` to expense group
    `target`, and drop the empty `source` group row. Returns how many leaf categories moved."""
    src_row = conn.execute(
        "SELECT id FROM categories WHERE side = 'expenses' AND parent_id IS NULL AND key = ? "
        "AND key NOT IN (SELECT value FROM json_each(?))",
        (source, _groups()),
    ).fetchone()
    dst_row = conn.execute(
        "SELECT id FROM categories WHERE side = 'expenses' AND parent_id IS NULL AND key = ?",
        (target,),
    ).fetchone()
    if src_row is None or dst_row is None or int(src_row["id"]) == int(dst_row["id"]):
        return 0
    src_id, dst_id = int(src_row["id"]), int(dst_row["id"])
    moved = conn.execute(
        "UPDATE categories SET parent_id = ? WHERE parent_id = ?", (dst_id, src_id)
    ).rowcount
    _drop_if_empty(conn, src_id)
    return moved


_RETIRED_SORT_OFFSET = 1_000_000


def sync_order(conn: sqlite3.Connection, extras: Sequence[categories.Extra]) -> None:
    """Update `categories.sort_order` in SQLite to match the resolved taxonomy order of `extras`."""
    tax = categories.taxonomy(extras)
    # Keep any unlisted/retired DB rows after active categories without growing on repeat calls.
    conn.execute(
        "UPDATE categories SET sort_order = sort_order + ?1 WHERE sort_order < ?1",
        (_RETIRED_SORT_OFFSET,),
    )
    order = 0
    for parent, leaves in tax.expenses.items():
        conn.execute(
            "UPDATE categories SET sort_order = ? "
            "WHERE side = 'expenses' AND parent_id IS NULL AND key = ?",
            (order, parent),
        )
        for leaf in leaves:
            order += 1
            conn.execute(
                "UPDATE categories SET sort_order = ? "
                "WHERE side = 'expenses' AND parent_id IS NOT NULL AND key = ?",
                (order, leaf),
            )
        order += 1
    for side, keys in (("income", tax.income), ("transfer", tax.transfer)):
        for key in keys:
            order += 1
            conn.execute(
                "UPDATE categories SET sort_order = ? WHERE side = ? AND key = ?",
                (order, side, key),
            )


def _drop_if_empty(conn: sqlite3.Connection, group: int) -> None:
    """Take out the top-level category `group` when it was added and has nothing under it."""
    conn.execute(
        "DELETE FROM categories WHERE id = ? AND key NOT IN (SELECT value FROM json_each(?)) "
        "AND NOT EXISTS (SELECT 1 FROM categories c WHERE c.parent_id = categories.id)",
        (group, _groups()),
    )
