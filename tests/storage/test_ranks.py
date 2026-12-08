"""The taxonomy's order, which lists of categories follow: never the names, which change with
the language."""

import sqlite3

from scrooge import categories, query
from scrooge.categories import Extra
from scrooge.storage import store, taxonomy

_EXPENSES = [leaf for leaves in categories.EXPENSE_GROUPS.values() for leaf in leaves]


def _tops(ranks: store.Ranks, side: str) -> list[str]:
    return sorted((n for s, n in ranks.tops if s == side), key=lambda n: ranks.top(n, side))


def _leaves(ranks: store.Ranks, side: str) -> list[str]:
    return sorted((n for s, n in ranks.leaves if s == side), key=lambda n: ranks.leaf(n, side))


def test_the_taxonomy_ranks_as_categories_py_lists_it(conn: sqlite3.Connection) -> None:
    store.seed_categories(conn)
    ranks = store.category_ranks(conn)
    assert _tops(ranks, "expenses") == list(categories.EXPENSE_GROUPS)
    assert _leaves(ranks, "expenses") == list(dict.fromkeys(_EXPENSES))
    assert _leaves(ranks, "income") == list(categories.INCOME_LEAVES)
    assert _leaves(ranks, "transfer") == list(categories.TRANSFERS)
    # Not by name.
    assert ranks.top(categories.GROUP_FOOD, "expenses") < ranks.top(
        categories.GROUP_DINING, "expenses"
    )
    assert ranks.top(categories.UNSORTED, "expenses") < ranks.top(categories.SALARY, "income")


def test_a_name_on_both_sides_is_ranked_on_the_side_asked_first(conn: sqlite3.Connection) -> None:
    store.seed_categories(conn)
    ranks = store.category_ranks(conn)
    assert ranks.leaf(categories.INVESTMENTS, "expenses") < ranks.leaf(
        categories.TRADING, "expenses"
    )
    assert ranks.leaf(categories.TRADING, "income") < ranks.leaf(categories.INVESTMENTS, "income")
    assert ranks.leaf(categories.TRADING, "income") > ranks.leaf(categories.SALARY, "income")
    # Expenses first.
    assert ranks.leaf(categories.TRADING) == ranks.leaf(categories.TRADING, "expenses")
    # No group of that name.
    assert ranks.top(categories.TRADING) == ranks.top(categories.TRADING, "income")


def test_a_name_the_taxonomy_lacks_comes_after_every_category(conn: sqlite3.Connection) -> None:
    store.seed_categories(conn)
    ranks = store.category_ranks(conn)
    assert ranks.top("Transfers") == len(ranks.tops)
    assert ranks.leaf(categories.SALARY, "expenses") == len(ranks.leaves)
    assert ranks.leaf("", "") == len(ranks.leaves)


def test_what_categories_yaml_adds_comes_after_the_taxonomy_it_joins(
    conn: sqlite3.Connection,
) -> None:
    store.seed_categories(conn)  # a database of before the additions
    store.seed_categories(
        conn, (*categories.seed(), Extra("Loans", "expenses", categories.GROUP_HOME))
    )
    store.seed_categories(
        conn,
        (
            *categories.seed(),
            Extra("Loans", "expenses", categories.GROUP_HOME),
            Extra("Vet", "expenses", categories.GROUP_HEALTH),
            Extra("Pets food", "expenses", "Pets"),
            Extra("Rental income", "income"),
            Extra("Wise top-up", "transfer"),
        ),
    )
    ranks = store.category_ranks(conn)
    leaves = _leaves(ranks, "expenses")
    assert leaves[:8] == [
        categories.RENT,
        categories.UTILITIES,
        categories.HOUSEHOLD,
        categories.CLEANING,
        categories.INSURANCE,
        categories.TAXES,
        categories.PAPERWORK,
        "loans",
    ]
    health_start = leaves.index(categories.HEALTH_INSURANCE)
    assert leaves[health_start : health_start + 5] == [
        categories.HEALTH_INSURANCE,
        categories.DENTIST,
        categories.DOCTOR,
        categories.PERSONAL_CARE,
        "vet",  # last of its group, though its sort_order was given before Groceries had one
    ]
    assert leaves[-1] == "pets_food"
    assert _tops(ranks, "expenses") == [*categories.EXPENSE_GROUPS, "pets"]
    assert _leaves(ranks, "income") == [*categories.INCOME_LEAVES, "rental_income"]
    assert _leaves(ranks, "transfer") == [*categories.TRANSFERS, "wise_top_up"]


def test_a_group_made_by_moving_a_category_is_the_last_of_the_expenses(
    conn: sqlite3.Connection,
) -> None:
    store.seed_categories(
        conn, (*categories.seed(), Extra("Loans", "expenses", categories.GROUP_HOME))
    )
    taxonomy.move(conn, "loans", "Debts")
    ranks = store.category_ranks(conn)
    assert _tops(ranks, "expenses") == [*categories.EXPENSE_GROUPS, "debts"]
    assert ranks.top("debts", "expenses") < ranks.top(categories.SALARY, "income")


def test_taxonomy_rename_group_and_merge_group(conn: sqlite3.Connection) -> None:
    store.seed_categories(conn, (*categories.seed(), Extra("Pet food", "expenses", "Pets")))
    # Renaming an editable group updates only the top-level expense row, not child leaves.
    assert taxonomy.rename_group(conn, categories.GROUP_GIFTS, "Generosity") == 2
    assert taxonomy.rename_group(conn, categories.GROUP_HOME, "Housing") == 7
    # System groups are untouched and report 0.
    assert taxonomy.rename_group(conn, categories.GROUP_BANKING, "Banks") == 0

    tops = {
        row["key"]: row["name"]
        for row in conn.execute(
            "SELECT key, name FROM categories WHERE side = 'expenses' AND parent_id IS NULL"
        )
    }
    assert tops["generosity"] == "Generosity"
    assert tops["housing"] == "Housing"
    assert categories.GROUP_HOME not in tops
    assert categories.GROUP_GIFTS not in tops
    assert tops[categories.GROUP_BANKING] == "Banking"
    # Self-named leaf Gifts stays intact under its renamed parent Generosity.
    leaf_row = conn.execute(
        "SELECT c.key, c.name, p.key AS parent_key FROM categories c "
        "JOIN categories p ON p.id = c.parent_id "
        "WHERE c.side = 'expenses' AND c.key = ?",
        (categories.GIFTS,),
    ).fetchone()
    assert (leaf_row["key"], leaf_row["name"], leaf_row["parent_key"]) == (
        categories.GIFTS,
        "Gifts",
        "generosity",
    )

    # Merging reparents child leaves and drops the empty source group (including into Banking).
    assert taxonomy.merge_group(conn, categories.GROUP_EDUCATION, categories.GROUP_SHOPPING) == 2
    assert taxonomy.merge_group(conn, "pets", categories.GROUP_BANKING) == 1
    # No-op branches: system source, unknown source/target, self-merge.
    assert taxonomy.merge_group(conn, categories.GROUP_BANKING, "housing") == 0
    assert taxonomy.merge_group(conn, "missing", "housing") == 0
    assert taxonomy.merge_group(conn, "housing", "missing") == 0
    assert taxonomy.merge_group(conn, "housing", "housing") == 0

    parents = {
        row["key"]: row["parent_key"]
        for row in conn.execute(
            "SELECT c.key, p.key AS parent_key FROM categories c "
            "JOIN categories p ON p.id = c.parent_id WHERE c.side = 'expenses'"
        )
    }
    assert parents[categories.BOOKS] == categories.GROUP_SHOPPING
    assert parents[categories.LANGUAGE_LESSONS] == categories.GROUP_SHOPPING
    assert parents["pet_food"] == categories.GROUP_BANKING
    assert parents[categories.FEES] == categories.GROUP_BANKING
    remaining_groups = {
        row["key"]
        for row in conn.execute(
            "SELECT key FROM categories WHERE side = 'expenses' AND parent_id IS NULL"
        )
    }
    assert categories.GROUP_EDUCATION not in remaining_groups
    assert "pets" not in remaining_groups


def test_seed_categories_preserves_existing_leaf_parents_and_skips_empty_groups(
    conn: sqlite3.Connection,
) -> None:
    # A database seeded with an older layout keeps each existing leaf under its current parent
    # and does not create empty groups when every leaf of a new group already exists elsewhere.
    legacy = (
        Extra("Flights", "expenses", "Transport"),
        Extra("Accommodation", "expenses", "Travel and leisure"),
        Extra("Eating out", "expenses", "Eating out"),
    )
    store.seed_categories(conn, legacy)
    store.seed_categories(conn)
    parents = {
        row["key"]: row["parent_key"]
        for row in conn.execute(
            "SELECT c.key, p.key AS parent_key FROM categories c "
            "JOIN categories p ON p.id = c.parent_id WHERE c.side = 'expenses'"
        )
    }
    assert parents[categories.FLIGHTS] == categories.GROUP_TRANSPORT
    assert parents[categories.ACCOMMODATION] == categories.GROUP_TRAVEL_LEISURE
    assert parents[categories.EATING_OUT] == categories.GROUP_EATING_OUT
    assert parents[categories.TAKEOUT_DELIVERY] == categories.GROUP_DINING
    tops = {
        row["key"]
        for row in conn.execute(
            "SELECT key FROM categories WHERE side = 'expenses' AND parent_id IS NULL"
        )
    }
    assert categories.GROUP_TRAVEL not in tops
    dupes = conn.execute(
        "SELECT key FROM categories WHERE side = 'expenses' AND parent_id IS NOT NULL "
        "GROUP BY key HAVING count(*) > 1"
    ).fetchall()
    assert dupes == []


def test_sync_order_updates_ranks_and_choices_immediately(conn: sqlite3.Connection) -> None:
    store.seed_categories(conn)
    reordered = (
        Extra("Groceries", "expenses", "Food"),
        Extra("Utilities", "expenses", "Home"),
        Extra("Rent", "expenses", "Home"),
        Extra("Refunds", "income"),
        Extra("Cashback", "income"),
        Extra("Own transfer", "transfer"),
        Extra("Revolut top-up", "transfer"),
    )
    taxonomy.sync_order(conn, reordered)

    ranks = store.category_ranks(conn)
    assert ranks.top(categories.GROUP_FOOD, "expenses") < ranks.top(
        categories.GROUP_HOME, "expenses"
    )
    assert ranks.leaf(categories.UTILITIES, "expenses") < ranks.leaf(categories.RENT, "expenses")
    assert ranks.leaf(categories.REFUNDS, "income") < ranks.leaf(categories.CASHBACK, "income")
    assert ranks.leaf(categories.OWN_TRANSFER, "transfer") < ranks.leaf(
        categories.REVOLUT_TOP_UP, "transfer"
    )

    found = query.choices(conn)
    assert found.groups[:2] == (categories.GROUP_FOOD, categories.GROUP_HOME)
    by_heading = dict(found.leaves)
    assert by_heading[categories.GROUP_HOME][:2] == (categories.UTILITIES, categories.RENT)
    income_leaves = by_heading["Income"]
    assert income_leaves.index(categories.REFUNDS) < income_leaves.index(categories.CASHBACK)
    transfer_leaves = by_heading["Transfer"]
    assert transfer_leaves.index(categories.OWN_TRANSFER) < transfer_leaves.index(
        categories.REVOLUT_TOP_UP
    )
