import io
import re
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import categories, review
from scrooge.categories import Extra
from scrooge.classification import load_rules
from scrooge.errors import ConfigError
from scrooge.models import Kind, Transaction

HEADER = "# Categories added to the taxonomy.\n# Second line.\n"
LENT = Transaction(
    date=date(2026, 9, 1),
    account="Revolut CHF",
    amount=Decimal("-50.00"),
    currency="CHF",
    description="To Jonas Example",
    kind=Kind.EXPENSE,
    source_file="Revolut CHF.tsv",
    source_ref="1",
)


def test_a_missing_or_empty_file_uses_the_default_seed(tmp_path: Path) -> None:
    path = tmp_path / "categories.yaml"
    assert categories.load(path) == categories.seed()
    path.write_text(HEADER, encoding="utf-8")
    assert categories.load(path) == categories.seed()
    assert categories.names(categories.seed()) == categories.ORDER
    assert categories.groups(categories.seed()) == tuple(categories.EXPENSE_GROUPS)
    assert categories.transfers(categories.seed()) == categories.TRANSFERS
    # Removing every editable category still keeps the built-in system categories.
    path.write_text("categories:\n  expenses: {}\n  income: []\n  transfer: []\n", encoding="utf-8")
    assert categories.load(path) == ()
    assert set(categories.names(())) == categories.SYSTEM
    assert categories.groups(()) == tuple(categories.SYSTEM_EXPENSE_GROUPS)
    assert categories.transfers(()) == ()


def test_added_categories_are_saved_under_the_comments_and_read_back(tmp_path: Path) -> None:
    path = tmp_path / "categories.yaml"
    path.write_text(HEADER, encoding="utf-8")
    added = (
        Extra("Prestiti", "expenses", "Prestiti"),
        Extra("Garden", "expenses", "Home"),
        Extra("Prestiti", "income"),
        Extra("Wise top-up", "transfer"),
    )
    for extra in (*added, added[0]):  # saving one twice changes nothing
        categories.add(path, extra)
    assert path.read_text(encoding="utf-8").startswith(HEADER + "categories:\n  expenses:\n")
    loaded = categories.load(path)
    for extra in added:
        assert extra in loaded
    assert set(categories.names(loaded)) == set(categories.ORDER) | {
        "prestiti",
        "garden",
        "wise_top_up",
    }
    assert categories.groups(loaded) == (*categories.EXPENSE_GROUPS, "prestiti")
    assert categories.transfers(loaded) == (*categories.TRANSFERS, "wise_top_up")
    assert categories.Labels.of(loaded)("garden") == "Garden"
    assert categories.Labels.of(loaded)("wise_top_up") == "Wise top-up"
    assert categories.Labels.of(loaded)(categories.GROUP_HOME) == "Home"


def test_seeded_categories_can_be_renamed_moved_and_dropped_in_file(tmp_path: Path) -> None:
    path = tmp_path / "categories.yaml"
    categories.rename(path, categories.GROCERIES, "Supermarket")
    categories.rename(path, categories.REVOLUT_TOP_UP, "Revolut funding")
    categories.move(path, "supermarket", "Home")
    categories.drop(path, categories.FLIGHTS)
    categories.drop(path, categories.ACCOMMODATION)
    categories.drop(path, categories.IBKR_TOP_UP)
    loaded = categories.load(path)
    assert Extra("Supermarket", "expenses", "Home") in loaded
    assert Extra("Revolut funding", "transfer") in loaded
    assert categories.GROCERIES not in categories.names(loaded)
    assert categories.GROUP_FOOD not in categories.groups(loaded)
    assert categories.FLIGHTS not in categories.names(loaded)
    assert categories.ACCOMMODATION not in categories.names(loaded)
    assert categories.GROUP_TRAVEL not in categories.groups(loaded)
    assert categories.IBKR_TOP_UP not in categories.transfers(loaded)
    assert "revolut_funding" in categories.transfers(loaded)


def test_a_rule_may_name_an_added_category(tmp_path: Path) -> None:
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules:\n  - {match: Jonas, category: Prestiti}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="unknown category 'Prestiti'"):
        load_rules([rules])
    known = categories.names((*categories.seed(), Extra("Prestiti", "income")))
    assert load_rules([rules], known)[0].category == "prestiti"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("- Prestiti\n", "top-level 'categories'"),
        ("categories: [Prestiti]\n", "top-level 'categories'"),
        ("categories: {other: [Own transfer]}\n", "top-level 'categories'"),
        ("categories: {uscite: [Prestiti]}\n", "'expenses' maps each top-level category"),
        ("categories: {uscite: {Home: Garden}}\n", "'expenses' maps each top-level category"),
        ("categories: {entrate: [1]}\n", "'income' and 'transfer' are lists of names"),
        ("categories: {entrate: ['']}\n", "'income' and 'transfer' are lists of names"),
        ("categories: {transfer: [1]}\n", "'income' and 'transfer' are lists of names"),
    ],
)
def test_a_malformed_file_is_refused(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "categories.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        categories.load(path)


def test_review_adds_categories_on_the_side_the_money_went(tmp_path: Path) -> None:
    rules, added = tmp_path / "rules.local.yaml", tmp_path / "categories.yaml"
    pending = [
        LENT,
        replace(LENT, description="From Jonas Example", amount=Decimal("50.00")),
        replace(LENT, description="Garden Centre"),
        replace(LENT, description="Another Friend"),
        replace(LENT, description="Hardware Store"),
        replace(LENT, description="Wise Account"),
    ]
    answers = iter(
        [
            "+",
            "+ home: ",
            "+Prestiti",
            "+Other:Prestiti",
            "+home:Garden",
            "prestiti",
            "garden",
            "+transfer:Wise top-up",
        ]
    )
    asked: list[str] = []

    def ask(question: str) -> str:
        asked.append(question)
        return next(answers)

    out = io.StringIO()
    review.ask_categories(pending, rules, out, ask)
    text = out.getvalue()
    assert "+Name        a new category; +Group:Name puts an expense under" in text
    assert "unknown category '+'" in asked[1]
    assert "unknown category '+ home:'" in asked[2]
    loaded = categories.load(added)
    known = categories.names(loaded)
    prestiti_num = known.index("prestiti") + 1
    garden_num = known.index("garden") + 1
    wise_num = known.index("wise_top_up") + 1
    # Prestiti was added before Garden shifted it down by 1 in Home.
    assert f"new category {prestiti_num - 1}=Prestiti (expenses under Prestiti) in {added}" in text
    assert f"new category {prestiti_num - 1}=Prestiti (income) in {added}" in text
    assert f"new category {garden_num}=Garden (expenses under Home) in {added}" in text
    assert f"new category {wise_num}=Wise top-up (transfer) in {added}" in text
    assert Extra("Prestiti", "expenses", "Prestiti") in loaded
    assert Extra("Garden", "expenses", "Home") in loaded
    assert Extra("Prestiti", "income") in loaded
    assert Extra("Wise top-up", "transfer") in loaded
    saved = [line.partition("category: ")[2] for line in rules.read_text("utf-8").splitlines()[1:]]
    assert saved == [
        '"Prestiti", direction: out}',
        '"Prestiti", direction: in}',
        '"Garden", direction: out}',
        '"Prestiti", direction: out}',
        '"Garden", direction: out}',
        '"Wise top-up", direction: out}',
    ]

    # the menu of the next session lists them
    out = io.StringIO()
    review.ask_categories([replace(LENT, description="New")], rules, out, lambda _: "q")
    listed = out.getvalue()
    rows = [re.split(r" {2,}", line.strip()) for line in listed.splitlines()]
    home_idx = next(i for i, row in enumerate(rows) if row[0] == "Home")
    home_entries = [cell for row in rows[home_idx : home_idx + 2] for cell in row]
    assert f"{garden_num} Garden" in home_entries
    assert rows[rows.index(["Income"]) - 1] == ["Prestiti", f"{prestiti_num} Prestiti"]
    assert f"   {prestiti_num} Prestiti\nTransfers\n" in listed  # the same number on both sides
    assert f"{wise_num} Wise top-up" in listed


def review_one(tmp_path: Path, *answers: str) -> tuple[str, list[str], str]:
    """Answer the question about one row: what was printed, what was asked, the rules saved."""
    rules = tmp_path / "rules.local.yaml"
    left = iter(answers)
    asked: list[str] = []

    def ask(question: str) -> str:
        asked.append(question)
        return next(left)

    out = io.StringIO()
    review.ask_categories([LENT], rules, out, ask)
    return out.getvalue(), asked, rules.read_text("utf-8") if rules.exists() else ""


def test_review_takes_a_part_of_a_name_when_only_one_category_has_it(tmp_path: Path) -> None:
    text, asked, saved = review_one(tmp_path, "eating")
    assert len(asked) == 1
    assert "To Jonas Example -> Eating out" in text
    assert 'category: "Eating out"' in saved


def test_review_ignores_case_and_accents(tmp_path: Path) -> None:
    assert 'category: "Activities"' in review_one(tmp_path, "ÁCTÌVITIES")[2]


def test_review_prefers_the_whole_name_to_a_part(tmp_path: Path) -> None:
    assert 'category: "Gifts"' in review_one(tmp_path, "gifts")[2]  # not Gifts received


def test_review_asks_which_one_when_several_categories_match(tmp_path: Path) -> None:
    text, asked, saved = review_one(tmp_path, "top-up", "ibkr")
    first = categories.ORDER.index(categories.REVOLUT_TOP_UP) + 1
    assert f"  'top-up' could be: {first} Revolut top-up   {first + 1} IBKR top-up\n" in text
    assert asked[1] == "  which one -> "
    assert 'category: "IBKR top-up"' in saved


def test_review_lists_the_categories_again_on_a_question_mark(tmp_path: Path) -> None:
    text, asked, saved = review_one(tmp_path, "?", "999", "q")
    assert text.count(f"\n{review.menu()}\n") == 2
    assert text.count("  ?            list the categories again\n") == 2
    assert asked[0] == asked[1]  # the same row is asked again
    assert asked[2] == "  unknown category '999', try again (? lists them) -> "
    assert saved == ""


def test_the_list_of_categories_fits_the_screen() -> None:
    lines = review.menu().splitlines()
    assert max(map(len, lines)) <= 100
    assert lines[0] == "Expenses"
    assert "Income" in lines
    assert "Transfers" in lines
    for n, name in enumerate(categories.ORDER, start=1):
        assert any(f" {n} {categories.LABELS_EN[name]}" in line for line in lines)


def test_the_answer_for_a_row_naming_a_person_goes_to_the_owners_own_file(tmp_path: Path) -> None:
    rules, own = tmp_path / "rules.local.yaml", tmp_path / "rules.lukas.yaml"
    pending = [replace(LENT, description="Transfer to ANNA MEIER"), LENT]
    out = io.StringIO()
    personal = (own, [re.compile("anna meier", re.IGNORECASE)])
    review.ask_categories(pending, rules, out, lambda _: categories.GIFTS, personal)
    assert "ANNA" in own.read_text("utf-8")
    assert len(own.read_text("utf-8").splitlines()) == 2
    assert "Jonas" in rules.read_text("utf-8")
    assert len(rules.read_text("utf-8").splitlines()) == 2
    assert f"saved to {own}: Transfer to ANNA MEIER -> Gifts\n" in out.getvalue()
    assert f"saved to {rules}: To Jonas Example -> Gifts\n" in out.getvalue()


def test_review_never_saves_a_rule_for_rows_without_text(tmp_path: Path) -> None:
    blank = replace(LENT, description="")
    rules = tmp_path / "rules.local.yaml"
    out = io.StringIO()
    asked: list[str] = []

    def ask(question: str) -> str:
        asked.append(question)
        return categories.GIFTS

    review.ask_categories([blank, replace(blank, description=" ")], rules, out, ask)
    assert asked == []
    assert not rules.exists()
    assert "2 rows have no text to match" in out.getvalue()


def test_a_category_is_named_by_its_key_its_english_label_or_its_italian_name() -> None:
    for name in ("groceries", "Groceries", "Spesa", " Spesa "):
        assert categories.key(name) == categories.GROCERIES
    assert categories.key("Casa") == categories.GROUP_HOME
    assert categories.key("Spedizioni") == "spedizioni"  # added by someone: its slug
    assert categories.key("Attività extra!") == "attivita_extra"
    assert categories.key("?!") == ""
    for name in categories.LABELS_EN:
        assert categories.key(name) == name  # a key means itself


def test_legacy_leaf_aliases_and_leaf_key_resolution() -> None:
    assert categories.LEGACY_LEAF_ALIASES == {
        categories.GROUP_INVESTMENTS: categories.INVESTMENTS,
        categories.TRAINS: categories.PUBLIC_TRANSPORT,
        categories.LOCAL_TRANSPORT: categories.PUBLIC_TRANSPORT,
        categories.SIM: categories.PHONE,
        categories.REVOLUT_METAL: categories.DIGITAL_SUBSCRIPTIONS,
        categories.BARBER: categories.PERSONAL_CARE,
    }
    assert categories.key("Investments") == categories.GROUP_INVESTMENTS
    assert categories.key("Investimenti") == categories.GROUP_INVESTMENTS

    cases = [
        ("Investments", categories.INVESTMENTS),
        ("Investimenti", categories.INVESTMENTS),
        ("investments", categories.INVESTMENTS),
        ("Trains", categories.PUBLIC_TRANSPORT),
        ("Treni", categories.PUBLIC_TRANSPORT),
        ("trains", categories.PUBLIC_TRANSPORT),
        ("Local transport", categories.PUBLIC_TRANSPORT),
        ("Trasporti locali", categories.PUBLIC_TRANSPORT),
        ("local_transport", categories.PUBLIC_TRANSPORT),
        ("SIM", categories.PHONE),
        ("sim", categories.PHONE),
        ("Revolut Metal", categories.DIGITAL_SUBSCRIPTIONS),
        ("revolut_metal", categories.DIGITAL_SUBSCRIPTIONS),
        ("Barber", categories.PERSONAL_CARE),
        ("Barbiere", categories.PERSONAL_CARE),
        ("barber", categories.PERSONAL_CARE),
    ]
    for raw, expected in cases:
        assert categories.leaf_key(raw) == expected

    # Kept leaves and missing replacement targets stay unmapped.
    kept_trains = frozenset({*categories.ALL, categories.TRAINS})
    assert categories.leaf_key("Trains", kept_trains) == categories.TRAINS
    assert categories.leaf_key("Treni", kept_trains) == categories.TRAINS
    without_public = categories.ALL - {categories.PUBLIC_TRANSPORT}
    assert categories.leaf_key("Trains", without_public) == categories.TRAINS
    assert categories.leaf_key("Treni", without_public) == categories.TRAINS

    # Non-aliased categories pass through unchanged.
    assert categories.leaf_key("Groceries") == categories.GROCERIES
    assert categories.leaf_key("Spesa") == categories.GROCERIES
    assert categories.leaf_key("Holidays") == "holidays"
    assert categories.leaf_key("?!") == ""


@pytest.mark.parametrize("language", sorted(categories.LABELS))
def test_every_key_has_a_label_in_every_language(language: str) -> None:
    table = categories.LABELS[language]
    assert categories.LEGACY_KEYS.isdisjoint(categories.ALL | categories.GROUPS)
    shown = (
        categories.ALL | categories.GROUPS | categories.LEGACY_KEYS | {categories.INTEREST_CHARGED}
    )
    assert set(table) == shown
    assert all(label.strip() for label in table.values())
    for key in shown:
        assert categories.key(table[key]) == key  # no label of one key means another


def test_each_key_is_the_slug_of_its_english_label() -> None:
    # STOCK_VESTING keeps the stable key "stock_vesting" for the display label "RSU"; every
    # English label still resolves back to its own key via `key()`.
    for key, label in categories.LABELS_EN.items():
        assert categories.key(label) == key
        if key != categories.STOCK_VESTING:
            assert categories.slug(label) == key


def test_stock_vesting_is_a_built_in_system_income_category_after_salary() -> None:
    assert categories.STOCK_VESTING == "stock_vesting"
    assert categories.STOCK_VESTING in categories.INCOME_LEAVES
    assert categories.STOCK_VESTING in categories.SYSTEM_INCOME_LEAVES
    assert categories.STOCK_VESTING in categories.SYSTEM
    assert categories.STOCK_VESTING not in categories.SEED_INCOME_LEAVES
    assert categories.LABELS_EN[categories.STOCK_VESTING] == "RSU"
    assert categories.LABELS_IT[categories.STOCK_VESTING] == "RSU"
    for name in (
        "stock_vesting",
        "Stock vesting",
        "RSU",
        "RSU / Stock vesting",
        "Vesting RSU / azioni",
    ):
        assert categories.key(name) == categories.STOCK_VESTING
    assert not categories.legacy("RSU")
    assert categories.legacy("RSU / Stock vesting")
    assert categories.legacy("Vesting RSU / azioni")
    tax = categories.taxonomy()
    assert tax.income[:3] == (categories.SALARY, categories.STOCK_VESTING, categories.DIVIDENDS)


def test_labels_show_a_key_by_its_label_and_an_added_one_by_its_name() -> None:
    label = categories.Labels({"spedizioni": "Spedizioni", "groceries_2": "Groceries"})
    assert label(categories.GROCERIES) == "Groceries"
    assert label("spedizioni") == "Spedizioni"
    assert label("unknown_key") == "unknown_key"
    assert label(None) == label("") == ""
    assert categories.Labels(language="it")(categories.GROCERIES) == "Spesa"
    assert label.written(categories.GROCERIES) == "Groceries"
    assert label.written("spedizioni") == "Spedizioni"
    assert label.written("groceries_2") == "groceries_2"  # its name would mean the built-in one


def test_a_file_of_before_is_read_and_written_again_with_the_new_side_names(tmp_path: Path) -> None:
    path = tmp_path / "categories.yaml"
    path.write_text(
        HEADER + "categories:\n  uscite:\n    Trasporti: [Spedizioni]\n    Prestiti: [Prestiti]\n"
        "  entrate: [Prestiti]\n",
        encoding="utf-8",
    )
    loaded = categories.load(path)
    assert Extra("Spedizioni", "expenses", "Transport") in loaded
    assert Extra("Prestiti", "expenses", "Prestiti") in loaded
    assert Extra("Prestiti", "income") in loaded
    assert Extra("Rent", "expenses", "Home") in loaded  # merged onto the default seed
    categories.add(path, Extra("Pets", "expenses", "Home"))
    categories.add(path, Extra("Couriers", "expenses", "Transport"))
    written = path.read_text(encoding="utf-8")
    assert written.startswith(HEADER + "categories:\n  expenses:\n")
    assert "\n  transfer:\n" in written
    after = categories.load(path)
    assert Extra("Pets", "expenses", "Home") in after
    assert Extra("Couriers", "expenses", "Transport") in after
    assert Extra("Spedizioni", "expenses", "Transport") in after


def test_both_names_of_one_side_are_refused_unless_one_is_empty(tmp_path: Path) -> None:
    path = tmp_path / "categories.yaml"
    path.write_text("categories: {expenses: {}, uscite: {Casa: [Pets]}}\n", encoding="utf-8")
    assert Extra("Pets", "expenses", "Home") in categories.load(path)
    path.write_text("categories: {income: [A], entrate: [B]}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="'entrate' and the other name of that side"):
        categories.load(path)


def test_a_rule_naming_a_category_by_its_italian_name_gives_the_english_one(
    tmp_path: Path,
) -> None:
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules:\n  - match: KONSUM\n    category: Spesa\n", encoding="utf-8")
    assert load_rules([rules])[0].category == categories.GROCERIES


def test_rename_group_and_merge_group_preserve_order_comments_and_leaves(tmp_path: Path) -> None:
    path = tmp_path / "categories.yaml"
    path.write_text(HEADER, encoding="utf-8")
    categories.add(path, Extra("Vet", "expenses", "Pets"))
    categories.add(path, Extra("Pet food", "expenses", "Pets"))

    # Renaming a group preserves its order, leading comments, and untouched leaf names
    # (including self-named groups like Gifts).
    categories.rename_group(path, categories.GROUP_HOME, "Housing")
    categories.rename_group(path, categories.GROUP_GIFTS, "Generosity")
    # System groups are ignored.
    categories.rename_group(path, categories.GROUP_BANKING, "Banks")

    text = path.read_text(encoding="utf-8")
    assert text.startswith(HEADER + "categories:\n  expenses:\n")
    loaded = categories.load(path)
    groups = categories.groups(loaded)
    assert groups[0] == "housing"
    assert categories.GROUP_HOME not in groups
    assert Extra("Rent", "expenses", "Housing") in loaded
    assert Extra("Gifts", "expenses", "Generosity") in loaded
    assert categories.GROUP_BANKING in groups

    # Merging appends leaves onto target, drops source, and deduplicates by key.
    categories.add(path, Extra("Books", "expenses", "Shopping"))
    categories.merge_group(path, categories.GROUP_EDUCATION, categories.GROUP_SHOPPING)
    loaded_after = categories.load(path)
    assert categories.GROUP_EDUCATION not in categories.groups(loaded_after)
    shopping_leaves = [e.name for e in loaded_after if e.group_key == categories.GROUP_SHOPPING]
    assert shopping_leaves == [
        "Clothes",
        "Electronics",
        "Other shopping",
        "Books",
        "Language lessons",
    ]

    # Merging into Banking when absent from YAML creates the canonical English "Banking" key.
    categories.merge_group(path, "Pets", categories.LABELS_IT[categories.GROUP_BANKING])
    loaded_bank = categories.load(path)
    assert "pets" not in categories.groups(loaded_bank)
    assert Extra("Vet", "expenses", "Banking") in loaded_bank
    assert Extra("Pet food", "expenses", "Banking") in loaded_bank

    # Merging an empty source group into Investments drops source without writing an empty entry.
    path.write_text(
        HEADER + "categories:\n  expenses:\n    Empty: []\n    Food: [Groceries]\n"
        "  income: []\n  transfer: []\n",
        encoding="utf-8",
    )
    categories.merge_group(path, "Empty", categories.GROUP_INVESTMENTS)
    cleaned = path.read_text(encoding="utf-8")
    assert "Empty" not in cleaned
    assert "Investments" not in cleaned
    # No-ops: system source, self-merge, unknown source.
    categories.merge_group(path, categories.GROUP_BANKING, categories.GROUP_FOOD)
    categories.merge_group(path, categories.GROUP_FOOD, categories.GROUP_FOOD)
    categories.merge_group(path, "Missing", categories.GROUP_FOOD)
    assert path.read_text(encoding="utf-8") == cleaned


def test_reorder_group_and_category_preserve_comments_system_items_and_sides(
    tmp_path: Path,
) -> None:
    path = tmp_path / "categories.yaml"
    path.write_text(
        HEADER
        + "categories:\n"
        + "  expenses:\n"
        + "    Home: [Rent, Utilities, Household]\n"
        + "    Empty: []\n"
        + "    Banking: [Fees, Wire fee, FX fee]\n"
        + "    Food: [Groceries]\n"
        + "    Prestiti: [Prestiti]\n"
        + "  income: [Cashback, Salary, Refunds, Prestiti]\n"
        + "  transfer: [Revolut top-up, IBKR top-up, Own transfer]\n",
        encoding="utf-8",
    )

    # Reorder editable expense groups: skips empty and system groups, preserves leading comments.
    categories.reorder_group(path, "Casa", 1)  # Home <-> Food (skipping Empty and Banking)
    text = path.read_text(encoding="utf-8")
    assert text.startswith(HEADER + "categories:\n  expenses:\n")
    loaded = categories.load(path)
    assert categories.groups(loaded)[:3] == (
        categories.GROUP_FOOD,
        categories.GROUP_HOME,
        "prestiti",
    )
    # Banking stays untouched in YAML with its leaves intact.
    assert Extra("Wire fee", "expenses", "Banking") in loaded
    assert Extra("FX fee", "expenses", "Banking") in loaded

    # Move Food back down (Food <-> Home), then move Prestiti up (Prestiti <-> Food).
    categories.reorder_group(path, "Alimentari", 1)
    categories.reorder_group(path, "Prestiti", -1)
    assert categories.groups(categories.load(path))[:3] == (
        categories.GROUP_HOME,
        "prestiti",
        categories.GROUP_FOOD,
    )

    # Group boundary, system, unknown, and invalid step are no-ops.
    snapshot = path.read_text(encoding="utf-8")
    for name, by in (
        ("Home", -1),
        ("Food", 1),
        ("Banking", -1),
        ("Investments", 1),
        ("Empty", 1),
        ("Missing", 1),
        ("Home", 2),
        ("Home", True),
    ):
        categories.reorder_group(path, name, by)
    assert path.read_text(encoding="utf-8") == snapshot

    # Reorder expense leaves inside a regular group and inside a system group (skipping Fees).
    categories.reorder_category(path, "Utilities", "expenses", -1)
    categories.reorder_category(path, "FX fee", "expenses", -1)
    tax = categories.taxonomy(categories.load(path))
    assert tax.expenses[categories.GROUP_HOME] == (
        categories.UTILITIES,
        categories.RENT,
        categories.HOUSEHOLD,
    )
    assert tax.expenses[categories.GROUP_BANKING] == (categories.FEES, "fx_fee", "wire_fee")

    # Reorder income leaves skipping hand-edited system Salary, and disambiguate dual-side Prestiti.
    categories.reorder_category(path, "Refunds", "income", -1)
    categories.reorder_category(path, "Prestiti", "income", -1)
    tax_income = categories.taxonomy(categories.load(path))
    user_income = [k for k in tax_income.income if k not in categories.SYSTEM]
    assert user_income == [categories.REFUNDS, "prestiti", categories.CASHBACK]
    assert tax_income.expenses["prestiti"] == ("prestiti",)

    # Reorder transfer leaves.
    categories.reorder_category(path, "Own transfer", "transfer", -1)
    assert categories.transfers(categories.load(path)) == (
        categories.REVOLUT_TOP_UP,
        categories.OWN_TRANSFER,
        categories.IBKR_TOP_UP,
    )

    # Category boundary, system, invalid side/step, and missing targets are no-ops.
    cat_snapshot = path.read_text(encoding="utf-8")
    for name, side, by in (
        ("Utilities", "expenses", -1),
        ("Household", "expenses", 1),
        ("Groceries", "expenses", -1),
        ("Prestiti", "expenses", -1),
        ("FX fee", "expenses", -1),
        ("Fees", "expenses", 1),
        ("Salary", "income", 1),
        ("Refunds", "income", -1),
        ("Cashback", "income", 1),
        ("Revolut top-up", "transfer", -1),
        ("IBKR top-up", "transfer", 1),
        ("Missing", "expenses", 1),
        ("Missing", "income", 1),
        ("Missing", "transfer", 1),
        ("Rent", "other", 1),
        ("Rent", "expenses", 0),
    ):
        categories.reorder_category(path, name, side, by)
    assert path.read_text(encoding="utf-8") == cat_snapshot
