"""The rules and the categories as the settings page changes them: in their YAML files where
they are, and on the committed rows."""

import dataclasses
import re
import sqlite3
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from scrooge import cashflow, categories, patterns, query, rulesfile, settings, staging, yamlfiles
from scrooge.models import CashBalance, Kind, TypedHolding
from scrooge.storage import db, store
from scrooge.storage import logos as store_logos
from tests.storage import helpers
from tests.storage.helpers import OWNER, PARTNER, PEOPLE, txn

NOW = datetime(2026, 11, 2, 10, 0, tzinfo=UTC)
AUGUST = (date(2026, 8, 1), date(2026, 8, 31))
SHARED = """# Rules both share.
rules:
  # --- Shops
  - {match: 'KONSUM', category: Groceries}  # food
  - {match: 'POSTA', category: Shipping}
  - {match: 'ACME', category: Salary, direction: in}
"""
OWN = """rules:
  - {match: 'Anna Meier', category: Prestiti}
"""
CATEGORIES = """# Added by hand.
categories:
  uscite: {}
  income: []
"""


@pytest.fixture
def places(tmp_path: Path) -> settings.Places:
    shared = tmp_path / "rules.yaml"
    shared.write_text(SHARED, encoding="utf-8")
    (tmp_path / "rules.lukas.yaml").write_text(OWN, encoding="utf-8")
    file = tmp_path / categories.FILE
    file.write_text(CATEGORIES, encoding="utf-8")
    files = settings.rule_files([shared], [OWNER, PARTNER], None)
    return settings.Places(tmp_path / "scrooge.db", file, [f.path for f in files])


@pytest.fixture
def conn(places: settings.Places) -> Iterator[sqlite3.Connection]:
    """Lukas and Anna with August committed; Lukas has rows of two added categories."""
    connection = db.connect(places.database)
    db.migrate(connection, NOW)
    for name, group in (("Shipping", categories.GROUP_TRANSPORT), ("Prestiti", "")):
        staging.add_category(
            connection, places.categories_file, name=name, side="expenses", group=group
        )
    day = date(2026, 8, 10)
    lukas = [
        txn("-45", date=day, source_ref="1", description="KONSUM"),
        txn("-10", date=day, source_ref="2", description="POSTA", category="shipping"),
        txn("-200", date=day, source_ref="3", description="Anna Meier", category="prestiti"),
        txn(
            "6000",
            date=day,
            source_ref="4",
            description="ACME",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
    ]
    helpers.close(connection, OWNER, AUGUST, AUGUST[1], ("migros", lukas))
    anna = [txn("-20", source_ref="1", description="KONSUM", date=date(2026, 8, 20))]
    helpers.close(connection, PARTNER, AUGUST, AUGUST[1], ("migros", anna))
    yield connection
    connection.close()


def _shared(places: settings.Places) -> Path:
    return places.rule_files[-1]


def _own(places: settings.Places) -> Path:
    return places.rule_files[0]


def _categories_of(conn: sqlite3.Connection) -> list[tuple[str, str | None]]:
    """Each row of Lukas and its category's label."""
    rows = query.run(conn, query.Filter(owner=OWNER)).rows
    label = store.category_labels(conn)
    return [(row.description, label(row.category)) for row in rows]


def test_rule_files_go_in_the_order_an_import_tries_them(tmp_path: Path) -> None:
    shared = [tmp_path / "rules.yaml", tmp_path / "more" / "rules.yaml"]
    files = settings.rule_files(shared, [OWNER, PARTNER], None)
    assert [(f.key, f.owner) for f in files] == [
        ("rules.lukas.yaml", OWNER),
        ("rules.anna.yaml", PARTNER),
        ("rules.yaml", None),
        (str(shared[1]), None),
    ]
    assert [f.key for f in settings.rule_files(shared[:1], [OWNER, PARTNER], PARTNER)] == [
        "rules.anna.yaml",
        "rules.yaml",
    ]


def test_rules_say_how_many_committed_rows_each_matches(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    files = settings.rule_files([_shared(places)], [OWNER, PARTNER], None)
    listed, problems = settings.rules(conn, files)
    assert problems == []
    assert [(r.file.key, r.position, r.match, r.matches) for r in listed] == [
        ("rules.lukas.yaml", 1, "Anna Meier", 1),
        ("rules.yaml", 1, "KONSUM", 2),  # Lukas's and Anna's
        ("rules.yaml", 2, "POSTA", 1),
        ("rules.yaml", 3, "ACME", 1),
    ]
    assert listed[3].direction == "in"


def test_a_rule_that_is_no_pattern_matches_nothing_and_a_broken_file_is_said(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    _shared(places).write_text("rules:\n  - {match: '(', category: Groceries}\n", encoding="utf-8")
    _own(places).write_text("rules: [\n", encoding="utf-8")
    files = settings.rule_files([_shared(places)], [OWNER], None)
    listed, problems = settings.rules(conn, files)
    assert [(r.match, r.matches) for r in listed] == [("(", None)]
    assert len(problems) == 1
    assert "rules.lukas.yaml" in problems[0]


def test_a_pattern_tried_lists_the_rows_it_matches_newest_first(
    conn: sqlite3.Connection,
) -> None:
    tried = settings.try_pattern(conn, "konsum|acme")
    assert (tried.count, tried.tried, tried.complete) == (3, 5, True)
    assert tried.rows[0].owner == PARTNER  # 20 August, the newest
    tried = settings.try_pattern(conn, "konsum|acme", direction="in", owner=OWNER)
    assert (tried.count, [row.description for row in tried.rows]) == (1, ["ACME"])


def test_a_pattern_tried_can_filter_by_exact_account(
    conn: sqlite3.Connection,
) -> None:
    rev = [
        txn(
            "-18",
            date=date(2026, 9, 5),
            account="Revolut CHF",
            source_file="revolut.csv",
            source_ref="r1",
            description="KONSUM",
        ),
        txn(
            "18",
            date=date(2026, 9, 6),
            account="Revolut CHF",
            source_file="revolut.csv",
            source_ref="r2",
            description="KONSUM REFUND",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
    ]
    helpers.close(
        conn, OWNER, (date(2026, 9, 1), date(2026, 9, 30)), date(2026, 9, 30), ("revolut", rev)
    )

    scoped = settings.try_pattern(
        conn, "konsum", direction="out", owner=OWNER, account="Revolut CHF"
    )
    assert (scoped.count, scoped.complete) == (1, True)
    assert [(r.account, r.description) for r in scoped.rows] == [("Revolut CHF", "KONSUM")]

    # Unknown or multi-currency stem account returns 0 rows cleanly rather than raising QueryError.
    missing = settings.try_pattern(conn, "konsum", account="Revolut")
    assert (missing.count, missing.rows, missing.complete) == (0, [], True)

    # Leading/trailing whitespace is trimmed; blank whitespace means unscoped; control chars fail.
    padded = settings.try_pattern(
        conn, "konsum", direction="out", owner=OWNER, account=" Revolut CHF "
    )
    assert padded.count == 1
    assert settings.try_pattern(conn, "konsum", owner=OWNER, account="   ").count == 3
    with pytest.raises(settings.SettingsError, match="single-line text"):
        settings.try_pattern(conn, "konsum", account="Revolut\nCHF")


def test_a_pattern_cut_short_counts_the_newest_rows_it_decided(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Anna's KONSUM (the newest), then Lukas's rows: time ran out after the first text.
    monkeypatch.setattr(patterns, "bounded", lambda *_: ([(1, [0])], False))
    tried = settings.try_pattern(conn, "konsum")
    assert (tried.count, tried.tried, tried.complete) == (1, 1, False)
    assert tried.rows[0].owner == PARTNER


def test_rules_time_did_not_reach_are_listed_uncounted(
    conn: sqlite3.Connection, places: settings.Places, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(patterns, "bounded", lambda *_: ([(0, 1), (1, None)], False))
    files = settings.rule_files([_shared(places)], [OWNER], None)
    listed, problems = settings.rules(conn, files)
    assert [(r.matches, r.counted) for r in listed] == [
        (1, True),
        (None, True),
        (None, False),
        (None, False),
    ]
    assert problems == [
        (
            "counting the rules took too long: 2 of them, from the first left out, "
            "say no number of rows"
        )
    ]


@pytest.mark.parametrize(
    ("match", "direction", "problem"),
    [
        ("", "", "needs a pattern"),
        ("(", "", "is no pattern"),
        ("a", "up", "direction"),
        ("a" * 201, "", "at most 200 characters"),
    ],
)
def test_a_pattern_that_cannot_be_tried_says_why(
    conn: sqlite3.Connection, match: str, direction: str, problem: str
) -> None:
    with pytest.raises(settings.SettingsError, match=problem):
        settings.try_pattern(conn, match, direction=direction)


def _move(places: settings.Places, position: int, by: int, categories_file: Path | None) -> None:
    """Move rule `position` of the shared file as the page would: with the rule it passes as
    shown now."""
    found = rulesfile.read(_shared(places))[1]
    at = position - 1 + by
    beside = found[at].version if 0 <= at < len(found) else ""
    settings.move_rule(_seen(places, position), by, beside, categories_file)


def _seen(places: settings.Places, position: int, path: Path | None = None) -> settings.Seen:
    """Rule `position` of the shared file (or of `path`) as the page would show it now."""
    file = path or _shared(places)
    return settings.Seen(file, position, rulesfile.read(file)[1][position - 1].version)


@pytest.mark.usefixtures("conn")  # which adds the categories the other rules give
def test_a_rule_added_writes_at_start_or_end_and_creates_missing_file(
    places: settings.Places,
) -> None:
    # Existing shared file: add at top using an Italian label, and at bottom with direction.
    settings.add_rule(
        _shared(places),
        settings.NewRule(match="COOP|MIGROS", category="Spesa", direction="out", first=True),
        places.categories_file,
    )
    settings.add_rule(
        _shared(places),
        settings.NewRule(match="BONUS", category="Salary", direction="in", first=False),
        places.categories_file,
    )
    _, entries = rulesfile.read(_shared(places))
    assert (entries[0].match, entries[0].category, entries[0].direction) == (
        "COOP|MIGROS",
        categories.GROCERIES,
        "out",
    )
    assert (entries[-1].match, entries[-1].category, entries[-1].direction) == (
        "BONUS",
        categories.SALARY,
        "in",
    )
    # Missing personal file (Anna): created cleanly.
    anna_file = places.rule_files[1]
    assert not anna_file.exists()
    settings.add_rule(
        anna_file,
        settings.NewRule(match="CAFE", category="Eating out"),
        places.categories_file,
    )
    assert anna_file.read_text(encoding="utf-8") == (
        "rules:\n  - {match: CAFE, category: Eating out}\n"
    )


@pytest.mark.parametrize(
    ("match", "category", "direction", "problem"),
    [
        (" ", categories.GROCERIES, "", "needs a pattern"),
        ("[", categories.GROCERIES, "", "is no pattern"),
        ("COOP", "Nothing", "", "no category 'Nothing'"),
        ("COOP", categories.GROCERIES, "sideways", "direction"),
    ],
)
def test_a_rule_add_that_cannot_be_made_leaves_disk_untouched(
    places: settings.Places, match: str, category: str, direction: str, problem: str
) -> None:
    anna_file = places.rule_files[1]
    with pytest.raises(settings.SettingsError, match=problem):
        settings.add_rule(
            anna_file,
            settings.NewRule(match=match, category=category, direction=direction),
            None,
        )
    assert not anna_file.exists()


def test_a_rule_add_refuses_broken_yaml_and_leaves_file(places: settings.Places) -> None:
    broken = "rules: [\n"
    _shared(places).write_text(broken, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match=r"rules\.yaml"):
        settings.add_rule(
            _shared(places),
            settings.NewRule(match="COOP", category=categories.GROCERIES),
            None,
        )
    assert _shared(places).read_text(encoding="utf-8") == broken


@pytest.mark.usefixtures("conn")  # which adds the categories the other rules give
def test_a_rule_edited_keeps_the_comments_of_its_file(places: settings.Places) -> None:
    settings.edit_rule(
        _seen(places, 1),
        match="KONSUM|COOP",
        category=categories.EATING_OUT,
        direction="out",
        categories_file=places.categories_file,
    )
    assert _shared(places).read_text(encoding="utf-8") == SHARED.replace(
        "{match: 'KONSUM', category: Groceries}  # food",
        "{match: 'KONSUM|COOP', category: Eating out, direction: out}  # food",
    )


@pytest.mark.parametrize(
    ("match", "category", "direction", "problem"),
    [
        (" ", categories.GROCERIES, "", "needs a pattern"),
        ("[", categories.GROCERIES, "", "is no pattern"),
        ("KONSUM", "Nothing", "", "no category 'Nothing'"),
        ("KONSUM", categories.GROCERIES, "sideways", "direction"),
    ],
)
def test_an_edit_that_cannot_be_made_leaves_the_file(
    places: settings.Places, match: str, category: str, direction: str, problem: str
) -> None:
    with pytest.raises(settings.SettingsError, match=problem):
        settings.edit_rule(
            _seen(places, 1),
            match=match,
            category=category,
            direction=direction,
            categories_file=None,
        )
    assert _shared(places).read_text(encoding="utf-8") == SHARED


def test_a_change_of_a_rule_shown_before_another_change_is_refused(
    places: settings.Places,
) -> None:
    shown = _seen(places, 1)
    # Only the direction changed since: the rule is not as the page showed it.
    text = SHARED.replace(
        "{match: 'KONSUM', category: Groceries}",
        "{match: 'KONSUM', category: Groceries, direction: out}",
    )
    _shared(places).write_text(text, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="changed since"):
        settings.remove_rule(shown, None)
    with pytest.raises(settings.SettingsError, match="no rule 4"):
        settings.remove_rule(settings.Seen(_shared(places), 4, shown.version), None)
    assert _shared(places).read_text(encoding="utf-8") == text


def test_a_change_that_would_not_load_is_not_saved(places: settings.Places) -> None:
    broken = (
        "rules:\n  - {match: 'KONSUM', category: Groceries, kind: nonsense}\n"
        "  - {match: a, category: Groceries}\n"
    )
    _shared(places).write_text(broken, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="left as it was"):
        settings.edit_rule(
            _seen(places, 1),
            match="KONSUM",
            category=categories.GROCERIES,
            direction="in",
            categories_file=None,
        )
    with pytest.raises(settings.SettingsError, match="left as it was"):
        _move(places, 2, -1, None)
    assert _shared(places).read_text(encoding="utf-8") == broken


@pytest.mark.usefixtures("conn")
def test_a_rule_removed_or_moved_keeps_the_comments(places: settings.Places) -> None:
    file = places.categories_file
    _move(places, 3, -1, file)
    _move(places, 1, 1, file)
    lines = _shared(places).read_text(encoding="utf-8").splitlines()
    assert lines[:3] == SHARED.splitlines()[:3]
    assert [line.split(",")[0] for line in lines[3:]] == [
        "  - {match: 'ACME'",
        "  - {match: 'KONSUM'",
        "  - {match: 'POSTA'",
    ]
    assert lines[4].endswith("# food")
    settings.remove_rule(_seen(places, 2), file)
    assert "KONSUM" not in _shared(places).read_text(encoding="utf-8")
    assert "# --- Shops" in _shared(places).read_text(encoding="utf-8")


BLOCKS = """rules:
  - match: KONSUM
    category: Groceries
  - match: ACME  # the employer
    category: Salary
  -
    match: POSTA
    category: Groceries
  - {match: '.', category: Gifts}
"""


def test_rules_on_lines_of_their_own_are_changed_only_when_it_is_safe(
    places: settings.Places,
) -> None:
    path = _shared(places)
    path.write_text(BLOCKS, encoding="utf-8")
    # A dash on a line of its own: neither removed nor moved, nor passed by a move.
    changes: list[Callable[[], None]] = [
        lambda: settings.remove_rule(_seen(places, 3), None),
        lambda: _move(places, 3, -1, None),
        lambda: _move(places, 4, -1, None),
    ]
    for change in changes:
        with pytest.raises(settings.SettingsError, match="cannot be"):
            change()
    # Comments among its keys: not written again, but moved and removed whole.
    with pytest.raises(settings.SettingsError, match="comments among its keys"):
        settings.edit_rule(
            _seen(places, 2),
            match="ACME",
            category=categories.GROCERIES,
            direction="",
            categories_file=None,
        )
    assert path.read_text(encoding="utf-8") == BLOCKS
    _move(places, 2, -1, None)
    moved = "  - match: ACME  # the employer\n    category: Salary\n  - match: KONSUM\n"
    assert moved in path.read_text(encoding="utf-8")
    settings.remove_rule(_seen(places, 1), None)
    settings.edit_rule(
        _seen(places, 1),
        match="KONSUM",
        category=categories.GROCERIES,
        direction="out",
        categories_file=None,
    )
    assert path.read_text(encoding="utf-8") == (
        "rules:\n"
        "  - {match: KONSUM, category: Groceries, direction: out}\n"
        "  -\n    match: POSTA\n    category: Groceries\n"
        "  - {match: '.', category: Gifts}\n"
    )


@pytest.mark.parametrize(
    ("position", "by", "problem"),
    [(1, -1, "is the first"), (3, 1, "is the last"), (1, 2, "one place")],
)
def test_a_rule_moves_one_place_within_its_file(
    places: settings.Places, position: int, by: int, problem: str
) -> None:
    with pytest.raises(settings.SettingsError, match=problem):
        _move(places, position, by, None)


@pytest.mark.usefixtures("conn")
def test_move_rule_to_moves_between_shared_and_personal_files(places: settings.Places) -> None:
    shared, lukas, anna = places.rule_files[2], places.rule_files[0], places.rule_files[1]
    assert not anna.exists()

    # Shared -> existing personal file (appended at end, keeping inline comment).
    settings.move_rule_to(_seen(places, 1, shared), lukas, places.categories_file, first=False)
    assert lukas.read_text(encoding="utf-8") == (
        "rules:\n"
        "  - {match: 'Anna Meier', category: Prestiti}\n"
        "  - {match: 'KONSUM', category: Groceries}  # food\n"
    )
    assert "KONSUM" not in shared.read_text(encoding="utf-8")
    assert "# --- Shops" in shared.read_text(encoding="utf-8")

    # Shared -> missing personal file (creates rules.anna.yaml).
    settings.move_rule_to(_seen(places, 2, shared), anna, places.categories_file, first=False)
    assert anna.read_text(encoding="utf-8") == (
        "rules:\n  - {match: 'ACME', category: Salary, direction: in}\n"
    )

    # Personal -> shared (first, ahead of section comments; removing last rule leaves rules:).
    settings.move_rule_to(_seen(places, 1, anna), shared, places.categories_file, first=True)
    assert anna.read_text(encoding="utf-8") == "rules:\n"
    assert shared.read_text(encoding="utf-8").startswith(
        "# Rules both share.\nrules:\n"
        "  - {match: 'ACME', category: Salary, direction: in}\n"
        "  # --- Shops\n"
    )


def test_rule_files_single_person_omits_missing_and_empty_personal_file(tmp_path: Path) -> None:
    shared = tmp_path / "rules.yaml"
    shared.write_text(SHARED, encoding="utf-8")
    own = tmp_path / "rules.lukas.yaml"

    # Empty shared list -> no files.
    assert settings.rule_files([], [OWNER], None) == []

    # Zero people -> only shared.
    assert [f.key for f in settings.rule_files([shared], [], None)] == ["rules.yaml"]

    # Single person, missing personal file -> omitted (both owner=None and owner=OWNER).
    assert [f.key for f in settings.rule_files([shared], [OWNER], None)] == ["rules.yaml"]
    assert [f.key for f in settings.rule_files([shared], [OWNER], OWNER)] == ["rules.yaml"]

    # Single person, empty / comment-only personal file -> omitted.
    for empty in ("", "rules:\n", "rules: []\n", "# header\nrules: null\n"):
        own.write_text(empty, encoding="utf-8")
        assert [f.key for f in settings.rule_files([shared], [OWNER], None)] == ["rules.yaml"]

    # Single person, personal file with >= 1 rule -> included ahead of shared.
    own.write_text(OWN, encoding="utf-8")
    assert [(f.key, f.owner) for f in settings.rule_files([shared], [OWNER], None)] == [
        ("rules.lukas.yaml", OWNER),
        ("rules.yaml", None),
    ]

    # Single person, broken personal YAML -> still included so errors are reported.
    own.write_text("rules: [\n", encoding="utf-8")
    assert [(f.key, f.owner) for f in settings.rule_files([shared], [OWNER], None)] == [
        ("rules.lukas.yaml", OWNER),
        ("rules.yaml", None),
    ]

    # Multi-person (even as a generator) -> keeps missing personal files unchanged.
    own.unlink()
    multi = settings.rule_files([shared], (p for p in (OWNER, PARTNER)), None)
    assert [(f.key, f.owner) for f in multi] == [
        ("rules.lukas.yaml", OWNER),
        ("rules.anna.yaml", PARTNER),
        ("rules.yaml", None),
    ]


@pytest.mark.usefixtures("conn")
def test_consolidate_rules_prepends_in_order_preserves_comments_and_removes_personal(
    places: settings.Places,
) -> None:
    shared, own = _shared(places), _own(places)
    own.write_text(
        "# Personal rules\n"
        "rules:\n"
        "    - {match: 'Anna Meier', category: Prestiti}  # family\n"
        "    # --- Dining\n"
        "    - match: 'CAFE'\n"
        "      # coffee shop\n"
        "      category: Eating out\n",
        encoding="utf-8",
    )
    moved = settings.consolidate_rules(own, shared, places.categories_file)
    assert moved == 2
    assert not own.exists()
    assert shared.read_text(encoding="utf-8") == (
        "# Rules both share.\n"
        "rules:\n"
        "  - {match: 'Anna Meier', category: Prestiti}  # family\n"
        "  # --- Dining\n"
        "  - match: 'CAFE'\n"
        "    # coffee shop\n"
        "    category: Eating out\n"
        "  # --- Shops\n"
        "  - {match: 'KONSUM', category: Groceries}  # food\n"
        "  - {match: 'POSTA', category: Shipping}\n"
        "  - {match: 'ACME', category: Salary, direction: in}\n"
    )
    _, entries = rulesfile.read(shared)
    assert [e.match for e in entries] == ["Anna Meier", "CAFE", "KONSUM", "POSTA", "ACME"]


def test_consolidate_rules_creates_missing_and_populates_empty_shared(tmp_path: Path) -> None:
    own = tmp_path / "rules.lukas.yaml"
    shared = tmp_path / "rules.yaml"

    own.write_text("rules:\n  - {match: 'CAFE', category: Eating out}\n", encoding="utf-8")
    assert settings.consolidate_rules(own, shared, None) == 1
    assert not own.exists()
    assert shared.read_text(encoding="utf-8") == (
        "rules:\n  - {match: 'CAFE', category: Eating out}\n"
    )

    for empty in ("rules: []\n", "rules: null\n"):
        shared.write_text(empty, encoding="utf-8")
        own.write_text("rules:\n  - {match: 'CAFE', category: Eating out}\n", encoding="utf-8")
        assert settings.consolidate_rules(own, shared, None) == 1
        assert not own.exists()
        assert shared.read_text(encoding="utf-8") == (
            "rules:\n  - {match: 'CAFE', category: Eating out}\n"
        )


def test_consolidate_rules_refuses_invalid_inputs_and_rolls_back(tmp_path: Path) -> None:
    shared = tmp_path / "rules.yaml"
    own = tmp_path / "rules.lukas.yaml"
    shared_text = "rules:\n  - {match: 'KONSUM', category: Groceries}\n"
    shared.write_text(shared_text, encoding="utf-8")

    # Same file and symlink to shared file.
    with pytest.raises(settings.SettingsError, match="already the main rules file"):
        settings.consolidate_rules(shared, shared, None)
    link = tmp_path / "rules.link.yaml"
    link.symlink_to(shared)
    with pytest.raises(settings.SettingsError, match="already the main rules file"):
        settings.consolidate_rules(link, shared, None)

    # Missing personal file.
    with pytest.raises(settings.SettingsError, match="has no rules to move"):
        settings.consolidate_rules(own, shared, None)

    # Comment-only / empty personal file is refused and NOT deleted.
    comment_only = "# keep me\nrules:\n"
    own.write_text(comment_only, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="has no rules to move"):
        settings.consolidate_rules(own, shared, None)
    assert own.read_text(encoding="utf-8") == comment_only

    # Broken personal YAML.
    broken = "rules: [\n"
    own.write_text(broken, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match=r"rules\.lukas\.yaml"):
        settings.consolidate_rules(own, shared, None)
    assert own.read_text(encoding="utf-8") == broken

    # Lone-dash rule refused before touching disk.
    lone = "rules:\n  -\n    match: POSTA\n    category: Groceries\n"
    own.write_text(lone, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="cannot be moved here"):
        settings.consolidate_rules(own, shared, None)
    assert own.read_text(encoding="utf-8") == lone
    assert shared.read_text(encoding="utf-8") == shared_text

    # Invalid category in personal file rolls back both files byte-for-byte.
    bad_cat = "rules:\n  - {match: 'CAFE', category: NoSuchCategory}\n"
    own.write_text(bad_cat, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="left as they were"):
        settings.consolidate_rules(own, shared, None)
    assert own.read_text(encoding="utf-8") == bad_cat
    assert shared.read_text(encoding="utf-8") == shared_text

    # Dangling YAML anchor defined above `rules:` rolls back both files byte-for-byte.
    dangling = "defaults: &cat Groceries\nrules:\n  - {match: 'CAFE', category: *cat}\n"
    own.write_text(dangling, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="left as they were"):
        settings.consolidate_rules(own, shared, None)
    assert own.read_text(encoding="utf-8") == dangling
    assert shared.read_text(encoding="utf-8") == shared_text

    # Broken shared file rolls back cleanly.
    valid_own = "rules:\n  - {match: 'CAFE', category: Eating out}\n"
    own.write_text(valid_own, encoding="utf-8")
    shared.write_text("rules: [\n", encoding="utf-8")
    with pytest.raises(settings.SettingsError, match=r"rules\.yaml"):
        settings.consolidate_rules(own, shared, None)
    assert own.read_text(encoding="utf-8") == valid_own
    assert shared.read_text(encoding="utf-8") == "rules: [\n"


def test_move_rule_to_moves_commented_block_rule_whole(places: settings.Places) -> None:
    shared, lukas = _shared(places), _own(places)
    shared.write_text(
        "rules:\n  - match: ACME  # employer\n    category: Salary\n    account: Migros\n",
        encoding="utf-8",
    )
    lukas.write_text("rules:\n", encoding="utf-8")
    settings.move_rule_to(_seen(places, 1, shared), lukas, None, first=False)
    assert shared.read_text(encoding="utf-8") == "rules:\n"
    assert lukas.read_text(encoding="utf-8") == (
        "rules:\n  - match: ACME  # employer\n    category: Salary\n    account: Migros\n"
    )


def test_move_rule_to_rolls_back_both_files_and_unlinks_new_target_on_load_error(
    places: settings.Places,
) -> None:
    shared, anna = _shared(places), places.rule_files[1]
    broken = "rules:\n  - {match: 'KONSUM', category: Groceries, kind: nonsense}\n"
    shared.write_text(broken, encoding="utf-8")
    assert not anna.exists()
    with pytest.raises(settings.SettingsError, match="left as they were"):
        settings.move_rule_to(_seen(places, 1, shared), anna, None, first=False)
    assert shared.read_text(encoding="utf-8") == broken
    assert not anna.exists()


def test_move_rule_to_rolls_back_on_yaml_error_from_dangling_alias(
    places: settings.Places,
) -> None:
    shared, anna = _shared(places), places.rule_files[1]
    anchored = (
        "rules:\n"
        "  - {match: 'KONSUM', category: &food Groceries}\n"
        "  - {match: 'COOP', category: *food}\n"
    )
    shared.write_text(anchored, encoding="utf-8")
    assert not anna.exists()
    with pytest.raises(settings.SettingsError, match="left as they were"):
        settings.move_rule_to(_seen(places, 1, shared), anna, None, first=False)
    assert shared.read_text(encoding="utf-8") == anchored
    assert not anna.exists()


@pytest.mark.parametrize("first", [True, False])
def test_move_rule_to_into_file_starting_with_lone_dash_rule(
    places: settings.Places, first: bool
) -> None:
    shared, lukas = _shared(places), _own(places)
    shared.write_text("rules:\n  - {match: 'KONSUM', category: Groceries}\n", encoding="utf-8")
    lukas.write_text("rules:\n  -\n    match: 'POSTA'\n    category: Gifts\n", encoding="utf-8")
    settings.move_rule_to(_seen(places, 1, shared), lukas, None, first=first)
    assert shared.read_text(encoding="utf-8") == "rules:\n"
    matches = [entry.match for entry in rulesfile.read(lukas)[1]]
    assert matches == (["KONSUM", "POSTA"] if first else ["POSTA", "KONSUM"])


def test_move_rule_to_refuses_invalid_moves_without_touching_files(
    places: settings.Places, tmp_path: Path
) -> None:
    shared, lukas, anna = places.rule_files[2], places.rule_files[0], places.rule_files[1]
    # Same-file move (direct and via symlink).
    with pytest.raises(settings.SettingsError, match="already in"):
        settings.move_rule_to(_seen(places, 1, shared), shared, None)
    link = tmp_path / "rules.link.yaml"
    link.symlink_to(shared)
    with pytest.raises(settings.SettingsError, match="already in"):
        settings.move_rule_to(_seen(places, 1, shared), link, None)

    # Stale rule digest.
    with pytest.raises(settings.SettingsError, match="changed since"):
        settings.move_rule_to(settings.Seen(shared, 1, "stale"), lukas, None)

    # Lone dash rule.
    shared.write_text(BLOCKS, encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="cannot be moved here"):
        settings.move_rule_to(_seen(places, 3, shared), lukas, None)

    # Malformed destination (invalid YAML and non-mapping root).
    anna.write_text("rules: [\n", encoding="utf-8")
    with pytest.raises(settings.SettingsError, match=r"rules\.anna\.yaml"):
        settings.move_rule_to(_seen(places, 1, shared), anna, None)
    anna.write_text("- a list\n", encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="expected a mapping"):
        settings.move_rule_to(_seen(places, 1, shared), anna, None)
    assert shared.read_text(encoding="utf-8") == BLOCKS
    assert lukas.read_text(encoding="utf-8") == OWN


def test_categories_list_the_taxonomy_then_what_is_added(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    listed = {(c.key, c.side): c for c in settings.listed_categories(conn, places.categories_file)}
    assert listed[categories.GROCERIES, "expenses"].rows == 2
    assert not listed[categories.GROCERIES, "expenses"].built_in
    assert listed[categories.GROCERIES, "expenses"].name == "Groceries"  # its label
    assert listed[categories.FEES, "expenses"].built_in
    assert listed[categories.SALARY, "income"].built_in
    assert listed[categories.STOCK_VESTING, "income"].built_in
    assert listed[categories.STOCK_VESTING, "income"].name == "RSU"
    assert not listed[categories.OWN_TRANSFER, "transfer"].built_in
    assert listed["shipping", "expenses"] == settings.ListedCategory(
        "shipping", "Shipping", "expenses", "Transport", False, 1
    )
    assert listed["prestiti", "expenses"].parent == "Prestiti"
    assert listed[categories.SALARY, "income"].rows == 1
    assert listed[categories.OWN_TRANSFER, "transfer"].rows == 0
    assert len(settings.listed_categories(conn, None)) == len(listed) - 2


def test_a_category_renamed_follows_on_rows_rules_and_file(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    rows = settings.rename_category(conn, places, name="Prestiti", to=" Mutuo  casa ", now=NOW)
    assert rows == 1
    assert ("Anna Meier", "Mutuo casa") in _categories_of(conn)
    added = categories.load(places.categories_file)
    assert categories.Extra("Mutuo casa", "expenses", "Mutuo casa") in added
    assert places.categories_file.read_text(encoding="utf-8").startswith("# Added by hand.\n")
    assert _own(places).read_text(encoding="utf-8") == OWN.replace(
        "category: Prestiti", "category: Mutuo casa"
    )
    assert len(list((places.database.parent / "backups").iterdir())) == 1


def test_seeded_expense_and_transfer_categories_can_be_renamed_moved_merged_and_removed(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    assert (
        settings.rename_category(conn, places, name=categories.GROCERIES, to="Supermarket", now=NOW)
        == 2
    )
    assert ("KONSUM", "Supermarket") in _categories_of(conn)
    assert "category: Supermarket}" in _shared(places).read_text(encoding="utf-8")
    assert settings.move_category(conn, places, name="Supermarket", under="Gifts", now=NOW) == 2
    assert categories.Extra("Supermarket", "expenses", "Gifts") in categories.load(
        places.categories_file
    )
    assert (
        settings.rename_category(
            conn, places, name=categories.REVOLUT_TOP_UP, to="Revolut funding", now=NOW
        )
        == 0
    )
    assert (
        settings.merge_category(
            conn, places, name="Revolut funding", into=categories.OWN_TRANSFER, now=NOW
        )
        == 0
    )
    assert "revolut_funding" not in categories.transfers(categories.load(places.categories_file))
    settings.remove_category(conn, places, name=categories.CLEANING)
    assert categories.CLEANING not in categories.names(categories.load(places.categories_file))


@pytest.mark.parametrize(
    ("name", "to", "problem"),
    [
        (categories.FEES, "Commissioni", "is built in"),
        (categories.SALARY, "Pay", "is built in"),
        (categories.STOCK_VESTING, "Equity", "is built in"),
        ("RSU", "Equity", "is built in"),
        ("RSU / Stock vesting", "Equity", "is built in"),
        ("Nothing", "Cibo", "no category 'Nothing'"),
        ("Prestiti", categories.GROCERIES, "already a category 'Groceries'"),
        ("Prestiti", "  ", "needs a name"),
    ],
)
def test_a_rename_that_cannot_be_made_says_why(
    conn: sqlite3.Connection, places: settings.Places, name: str, to: str, problem: str
) -> None:
    with pytest.raises(settings.SettingsError, match=problem):
        settings.rename_category(conn, places, name=name, to=to, now=NOW)


def test_a_rename_that_fails_leaves_rows_files_and_no_copy(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    before = places.categories_file.read_text(encoding="utf-8")
    _shared(places).write_text("rules: [{match: a, category: Groceries}]\n", encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="could not be changed"):
        settings.rename_category(conn, places, name="Prestiti", to="Mutuo", now=NOW)
    assert ("Anna Meier", "Prestiti") in _categories_of(conn)
    assert places.categories_file.read_text(encoding="utf-8") == before
    assert _own(places).read_text(encoding="utf-8") == OWN
    assert list((places.database.parent / "backups").iterdir()) == []


def test_a_category_merged_gives_its_rows_and_rules_the_other(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    rows = settings.merge_category(
        conn, places, name="Shipping", into=categories.OTHER_SHOPPING, now=NOW
    )
    assert rows == 1
    assert ("POSTA", "Other shopping") in _categories_of(conn)
    assert "Shipping" not in [e.name for e in categories.load(places.categories_file)]
    assert "category: Other shopping}" in _shared(places).read_text(encoding="utf-8")
    assert "# --- Shops" in _shared(places).read_text(encoding="utf-8")
    assert "Shipping" not in [c.name for c in settings.listed_categories(conn, None)]


def test_a_seeded_category_merged_is_removed_and_system_category_can_be_merged_into(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    assert (
        settings.merge_category(conn, places, name=categories.GROCERIES, into="Prestiti", now=NOW)
        == 2
    )
    assert [c for d, c in _categories_of(conn) if d == "KONSUM"] == ["Prestiti"]
    listed = settings.listed_categories(conn, places.categories_file)
    assert categories.GROCERIES not in [c.key for c in listed]
    # An editable expense can be merged into a built-in system category.
    assert (
        settings.merge_category(conn, places, name="Shipping", into=categories.FEES, now=NOW) == 1
    )
    assert ("POSTA", "Fees") in _categories_of(conn)


@pytest.mark.parametrize(
    ("name", "into", "problem"),
    [
        ("Nothing", categories.GROCERIES, "no category 'Nothing'"),
        (categories.GROCERIES, categories.GROCERIES, "into another one"),
        (categories.SALARY, categories.GROCERIES, "is built in"),
        (categories.STOCK_VESTING, categories.SALARY, "is built in"),
        (categories.TRADING, categories.GROCERIES, "is built in"),
        (
            categories.GROCERIES,
            categories.OWN_TRANSFER,
            "Groceries is an expense and Own transfer is not",
        ),
        (categories.REFUNDS, categories.GROCERIES, "Refunds is income and Groceries is not"),
        (
            categories.UNSORTED,
            categories.GROCERIES,
            "Uncategorized is income and Groceries is not",
        ),  # on both sides
    ],
)
def test_a_merge_that_cannot_be_made_says_why(
    conn: sqlite3.Connection, places: settings.Places, name: str, into: str, problem: str
) -> None:
    with pytest.raises(settings.SettingsError, match=problem):
        settings.merge_category(conn, places, name=name, into=into, now=NOW)


def test_an_added_category_nothing_gives_can_be_removed(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    staging.add_category(conn, places.categories_file, name="Mance", side="income", group="")
    staging.add_category(conn, places.categories_file, name="Gatto", side="expenses", group="")
    staging.add_category(
        conn, places.categories_file, name="Wise top-up", side="transfer", group=""
    )
    settings.remove_category(conn, places, name="Mance")
    settings.remove_category(conn, places, name="Gatto")
    settings.remove_category(conn, places, name="Wise top-up")
    names = [e.name for e in categories.load(places.categories_file)]
    assert {"Mance", "Gatto", "Wise top-up"}.isdisjoint(names)
    assert {"Shipping", "Prestiti"} <= set(names)
    assert "Gatto" not in categories.groups(categories.load(places.categories_file))
    found = conn.execute(
        "SELECT count(*) FROM categories WHERE name IN ('Mance', 'Gatto', 'Wise top-up')"
    )
    assert found.fetchone()[0] == 0


@pytest.mark.parametrize(
    ("name", "problem"),
    [("Shipping", "1 rows carry"), (categories.FEES, "is built in")],
)
def test_a_category_in_use_is_not_removed(
    conn: sqlite3.Connection, places: settings.Places, name: str, problem: str
) -> None:
    with pytest.raises(settings.SettingsError, match=problem):
        settings.remove_category(conn, places, name=name)
    assert "Shipping" in [e.name for e in categories.load(places.categories_file)]


def test_a_category_a_rule_gives_is_not_removed(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    staging.add_category(conn, places.categories_file, name="Mance", side="income", group="")
    _own(places).write_text("rules:\n  - {match: 'TIP', category: Mance}\n", encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="1 rules give Mance"):
        settings.remove_category(conn, places, name="Mance")
    assert "Mance" in [e.name for e in categories.load(places.categories_file)]


@pytest.mark.parametrize(
    "change",
    [
        lambda conn, places: settings.rename_category(
            conn, places, name="Prestiti", to="Mutuo", now=NOW
        ),
        lambda conn, places: settings.merge_category(
            conn, places, name="Prestiti", into=categories.GIFTS, now=NOW
        ),
        lambda conn, places: settings.remove_category(conn, places, name="Prestiti"),
    ],
)
def test_the_category_of_what_no_rule_matches_stays(
    conn: sqlite3.Connection, places: settings.Places, change: Any
) -> None:
    kept = dataclasses.replace(places, unmatched="Prestiti")
    with pytest.raises(settings.SettingsError, match="change it there first"):
        change(conn, kept)
    assert "Prestiti" in [e.name for e in categories.load(places.categories_file)]


def test_a_category_moved_under_another_keeps_its_rows(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    assert (
        settings.move_category(conn, places, name="Prestiti", under=categories.GROUP_HOME, now=NOW)
        == 1
    )
    added = categories.load(places.categories_file)
    assert categories.Extra("Prestiti", "expenses", "Home") in added  # by its label
    assert "prestiti" not in categories.groups(added)  # the group of its own went
    listed = settings.listed_categories(conn, places.categories_file)
    assert ("Prestiti", "Home", 1) in [(c.name, c.parent, c.rows) for c in listed]
    found = conn.execute("SELECT count(*) FROM categories WHERE key = 'prestiti'").fetchone()
    assert found[0] == 1  # the leaf, and no empty group
    settings.move_category(conn, places, name="Prestiti", under=" Debiti ", now=NOW)
    assert categories.Extra("Prestiti", "expenses", "Debiti") in categories.load(
        places.categories_file
    )
    query.check_names(conn, query.Filter(category="Debiti"))


@pytest.mark.parametrize(
    ("name", "under", "problem"),
    [
        (categories.FEES, categories.GROUP_HOME, "is built in"),
        ("Mance", categories.GROUP_HOME, "is income"),
        (categories.OWN_TRANSFER, categories.GROUP_HOME, "is a transfer"),
        ("Shipping", categories.GROUP_TRANSPORT, "under Transport already"),
        ("Shipping", " ", "which top-level category"),
        ("Shipping", categories.GROCERIES, "a category of its own"),
    ],
)
def test_a_move_that_cannot_be_made_says_why(
    conn: sqlite3.Connection, places: settings.Places, name: str, under: str, problem: str
) -> None:
    staging.add_category(conn, places.categories_file, name="Mance", side="income", group="")
    with pytest.raises(settings.SettingsError, match=problem):
        settings.move_category(conn, places, name=name, under=under, now=NOW)


def test_edit_category_renames_moves_and_combines_atomically(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    # No-op creates 0 backup copies and returns carried rows.
    assert settings.edit_category(conn, places, name="Prestiti", now=NOW) == 1
    assert (
        settings.edit_category(
            conn, places, name="Prestiti", to="  Prestiti ", under="Prestiti", now=NOW
        )
        == 1
    )
    assert not (places.database.parent / "backups").exists()

    # Combined rename + move into an existing group runs in 1 transaction with 1 backup copy.
    rows = settings.edit_category(
        conn, places, name="Prestiti", to=" Loans ", under=categories.GROUP_HOME, now=NOW
    )
    assert rows == 1
    assert ("Anna Meier", "Loans") in _categories_of(conn)
    assert "category: Loans" in _own(places).read_text(encoding="utf-8")
    added = categories.load(places.categories_file)
    assert categories.Extra("Loans", "expenses", "Home") in added
    assert "prestiti" not in categories.groups(added)
    assert len(list((places.database.parent / "backups").iterdir())) == 1

    # Move non-own-group category into own group while renaming it.
    assert (
        settings.edit_category(conn, places, name="Loans", to="Debts", under="Debts", now=NOW) == 1
    )
    assert categories.Extra("Debts", "expenses", "Debts") in categories.load(places.categories_file)

    # Rename an own-group category with a sibling leaf while keeping own group: sibling stays.
    staging.add_category(
        conn, places.categories_file, name="Car loan", side="expenses", group="Debts"
    )
    assert (
        settings.edit_category(
            conn, places, name="Debts", to="Borrowing", under="Borrowing", now=NOW
        )
        == 1
    )
    after_sibling = categories.load(places.categories_file)
    assert categories.Extra("Borrowing", "expenses", "Borrowing") in after_sibling
    assert categories.Extra("Car loan", "expenses", "Borrowing") in after_sibling

    # Move into a brand-new group name (move-only) and rename an income category (rename-only).
    assert settings.edit_category(conn, places, name="Borrowing", under=" Finance ", now=NOW) == 1
    assert categories.Extra("Borrowing", "expenses", "Finance") in categories.load(
        places.categories_file
    )
    staging.add_category(conn, places.categories_file, name="Mance", side="income", group="")
    assert settings.edit_category(conn, places, name="Mance", to="Tips", now=NOW) == 0
    assert categories.Extra("Tips", "income") in categories.load(places.categories_file)


def test_edit_category_handles_localized_labels_and_unmatched_move(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    # Unchanged localized Italian label ("Spesa") does not collide with key "groceries".
    assert (
        settings.edit_category(conn, places, name="Spesa", to="Spesa", under="Casa", now=NOW) == 2
    )
    assert categories.Extra("Groceries", "expenses", "Home") in categories.load(
        places.categories_file
    )
    # Explicit rename from English label to Italian alias of the same key is still rejected.
    with pytest.raises(settings.SettingsError, match="already a category 'Groceries'"):
        settings.edit_category(conn, places, name="Groceries", to="Spesa", now=NOW)

    # Unmatched expense category cannot be renamed, but can still be moved to another group.
    kept = dataclasses.replace(places, unmatched="Prestiti")
    with pytest.raises(settings.SettingsError, match="change it there first"):
        settings.edit_category(conn, kept, name="Prestiti", to="Loans", now=NOW)
    assert (
        settings.edit_category(conn, kept, name="Prestiti", to="Prestiti", under="Home", now=NOW)
        == 1
    )
    assert categories.Extra("Prestiti", "expenses", "Home") in categories.load(kept.categories_file)


@pytest.mark.parametrize(
    ("wanted", "problem"),
    [
        ((categories.FEES, "Commissioni", None), "is built in"),
        (("Nothing", "Other", None), "no category 'Nothing'"),
        (("Prestiti", "  ", None), "needs a name"),
        (("Prestiti", categories.GROCERIES, None), "already a category 'Groceries'"),
        (("Mance", None, categories.GROUP_HOME), "is income"),
        ((categories.OWN_TRANSFER, None, categories.GROUP_HOME), "is a transfer"),
        (("Shipping", None, " "), "which top-level category"),
        (("Shipping", None, categories.GROCERIES), "a category of its own"),
    ],
)
def test_edit_category_refuses_invalid_changes(
    conn: sqlite3.Connection,
    places: settings.Places,
    wanted: tuple[str, str | None, str | None],
    problem: str,
) -> None:
    name, to, under = wanted
    staging.add_category(conn, places.categories_file, name="Mance", side="income", group="")
    with pytest.raises(settings.SettingsError, match=problem):
        settings.edit_category(conn, places, name=name, to=to, under=under, now=NOW)


def test_edit_category_rolls_back_db_and_yaml_when_rules_fail(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    before = places.categories_file.read_text(encoding="utf-8")
    _shared(places).write_text("rules: [{match: a, category: Groceries}]\n", encoding="utf-8")
    with pytest.raises(settings.SettingsError, match="could not be changed"):
        settings.edit_category(
            conn, places, name="Prestiti", to="Mutuo", under=categories.GROUP_HOME, now=NOW
        )
    assert ("Anna Meier", "Prestiti") in _categories_of(conn)
    assert places.categories_file.read_text(encoding="utf-8") == before
    assert _own(places).read_text(encoding="utf-8") == OWN
    assert list((places.database.parent / "backups").iterdir()) == []


def test_rename_group_updates_yaml_and_db_atomically_and_permits_own_leaf_name(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    staging.add_category(
        conn,
        places.categories_file,
        name="Loans",
        side="expenses",
        group="Debts",
        allow_new_group=True,
    )
    # Renaming a seeded group (including via Italian label) keeps leaf names and rules intact.
    assert settings.rename_group(conn, places, name="Casa", to="Housing", now=NOW) == 7
    assert len(list((places.database.parent / "backups").iterdir())) == 1
    assert _shared(places).read_text(encoding="utf-8") == SHARED
    assert _own(places).read_text(encoding="utf-8") == OWN
    loaded = categories.load(places.categories_file)
    assert categories.Extra("Rent", "expenses", "Housing") in loaded
    assert categories.GROUP_HOME not in categories.groups(loaded)
    assert ("housing", "Housing") in {
        (row["key"], row["name"])
        for row in conn.execute(
            "SELECT key, name FROM categories WHERE side = 'expenses' AND parent_id IS NULL"
        )
    }

    # Renaming a group to match one of its own leaves (self-named group model) is allowed.
    assert settings.rename_group(conn, places, name="Debts", to="Loans", now=NOW) == 1
    assert settings.rename_group(conn, places, name="Gifts", to="Donations", now=NOW) == 2
    assert categories.Extra("Loans", "expenses", "Loans") in categories.load(places.categories_file)
    assert categories.Extra("Gifts", "expenses", "Donations") in categories.load(
        places.categories_file
    )

    # Renaming a group whose leaf is configured as `unmatched` succeeds (leaf key is unchanged).
    kept = dataclasses.replace(places, unmatched="Prestiti")
    assert settings.rename_group(conn, kept, name="Prestiti", to="Borrowing", now=NOW) == 1
    assert categories.Extra("Prestiti", "expenses", "Borrowing") in categories.load(
        kept.categories_file
    )


def test_rename_group_initializes_missing_categories_yaml_and_rolls_back_on_error(
    conn: sqlite3.Connection, places: settings.Places, monkeypatch: pytest.MonkeyPatch
) -> None:
    places.categories_file.unlink()

    def boom(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(categories, "rename_group", boom)
    with pytest.raises(OSError, match="disk full"):
        settings.rename_group(conn, places, name="Home", to="Housing", now=NOW)
    assert not places.categories_file.exists()
    assert list((places.database.parent / "backups").iterdir()) == []
    assert conn.execute(
        "SELECT key FROM categories WHERE side = 'expenses' AND parent_id IS NULL AND key = 'home'"
    ).fetchone()

    monkeypatch.undo()
    assert settings.rename_group(conn, places, name="Home", to="Housing", now=NOW) == 7
    assert places.categories_file.exists()
    assert categories.Extra("Rent", "expenses", "Housing") in categories.load(
        places.categories_file
    )


@pytest.mark.parametrize(
    ("name", "to", "problem"),
    [
        ("Banking", "Banks", "is built in"),
        ("Investments", "Investing", "is built in"),
        ("Banca e broker", "Banks", "is built in"),
        ("Investimenti", "Investing", "is built in"),
        ("Unknown", "Other", "no expense group 'Unknown'"),
        ("Home", "   ", "needs a name"),
        ("Home", "---", "needs a name"),
        ("Home", "Casa", "already has that name"),
        ("Home", "  home  ", "already has that name"),
        ("Home", "Food", "already a group 'Food': merge into it instead"),
        ("Home", "Groceries", "already a category 'Groceries'"),
        ("Home", "Salary", "already a category 'Salary'"),
        ("Home", "Own transfer", "already a category 'Own transfer'"),
        ("Home", "Interest charged", "already a category 'Interest charged'"),
    ],
)
def test_rename_group_refuses_invalid_targets(
    conn: sqlite3.Connection, places: settings.Places, name: str, to: str, problem: str
) -> None:
    with pytest.raises(settings.SettingsError, match=problem):
        settings.rename_group(conn, places, name=name, to=to, now=NOW)


def test_merge_group_moves_leaves_including_into_system_groups_and_refuses_invalid(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    # Merging Education into Shopping moves its leaves and drops Education; rules stay intact.
    assert settings.merge_group(conn, places, name="Education", into="Shopping", now=NOW) == 2
    loaded = categories.load(places.categories_file)
    assert categories.GROUP_EDUCATION not in categories.groups(loaded)
    assert categories.Extra("Books", "expenses", "Shopping") in loaded
    assert categories.Extra("Language lessons", "expenses", "Shopping") in loaded
    assert _shared(places).read_text(encoding="utf-8") == SHARED

    # Merging an editable group (even one holding `unmatched`) into Banking succeeds.
    kept = dataclasses.replace(places, unmatched="Prestiti")
    assert settings.merge_group(conn, kept, name="Prestiti", into="Banking", now=NOW) == 1
    loaded_bank = categories.load(kept.categories_file)
    assert "prestiti" not in categories.groups(loaded_bank)
    assert categories.Extra("Prestiti", "expenses", "Banking") in loaded_bank
    # Transactions carrying Prestiti now report Banking as their category_parent.
    rows = query.run(conn, query.Filter(category="prestiti")).rows
    assert rows
    assert all(row.category_parent == categories.GROUP_BANKING for row in rows)
    # Built-in leaves in Banking remain built-in.
    listed = {
        (item.key, item.side): item
        for item in settings.listed_categories(conn, kept.categories_file)
    }
    assert listed[categories.FEES, "expenses"].built_in is True
    assert listed["prestiti", "expenses"].built_in is False
    assert listed["prestiti", "expenses"].parent == "Banking"

    for bad_name, bad_into, problem in (
        ("Banking", "Home", "is built in"),
        ("Investments", "Home", "is built in"),
        ("Banca e broker", "Home", "is built in"),
        ("Missing", "Home", "no expense group 'Missing'"),
        ("Home", "Missing", "no expense group 'Missing'"),
        ("Home", "Home", "merged into another one"),
        ("Home", "Casa", "merged into another one"),
    ):
        with pytest.raises(settings.SettingsError, match=problem):
            settings.merge_group(conn, places, name=bad_name, into=bad_into, now=NOW)


def test_reorder_group_and_category_sync_yaml_ranks_and_views(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    # Add an extra income leaf and two custom leaves under Banking to cover mixed sections.
    staging.add_category(
        conn, places.categories_file, name="Wire fee", side="expenses", group="Banking"
    )
    staging.add_category(
        conn, places.categories_file, name="FX fee", side="expenses", group="Banking"
    )
    staging.add_category(conn, places.categories_file, name="Prestiti", side="income", group="")

    # Reorder Food above Home -> updates YAML, SQLite ranks, query.choices, listed_categories,
    # and cashflow ordering immediately.
    assert settings.reorder_group(conn, places, name="Food", by=-1, now=NOW) == 1
    assert len(list((places.database.parent / "backups").iterdir())) == 1
    assert query.choices(conn).groups[:2] == (categories.GROUP_FOOD, categories.GROUP_HOME)
    listed = settings.listed_categories(conn, places.categories_file)
    seen_parents = list(dict.fromkeys(item.parent for item in listed if item.parent is not None))
    assert seen_parents[:2] == ["Food", "Home"]
    flow = cashflow.run(conn)
    exp_order = [line.category for line in flow.lines if line.side == cashflow.EXPENSES]
    assert exp_order.index(categories.GROUP_FOOD) < exp_order.index(categories.GROUP_TRANSPORT)

    # Reorder expense leaf inside Home, custom leaf inside Banking, income leaf (dual-side
    # Prestiti), and transfer leaf.
    assert (
        settings.reorder_category(conn, places, name="Utilities", side="expenses", by=-1, now=NOW)
        == 0
    )
    assert (
        settings.reorder_category(conn, places, name="FX fee", side="expenses", by=-1, now=NOW) == 0
    )
    assert (
        settings.reorder_category(conn, places, name="Prestiti", side="income", by=-1, now=NOW) == 1
    )
    assert (
        settings.reorder_category(conn, places, name="IBKR top-up", side="transfer", by=-1, now=NOW)
        == 0
    )

    by_heading = dict(query.choices(conn).leaves)
    assert by_heading[categories.GROUP_HOME][:2] == (categories.UTILITIES, categories.RENT)
    assert by_heading[categories.GROUP_BANKING] == (categories.FEES, "fx_fee", "wire_fee")
    assert by_heading["Transfer"][:2] == (categories.IBKR_TOP_UP, categories.REVOLUT_TOP_UP)
    income_leaves = by_heading["Income"]
    assert income_leaves.index("prestiti") < income_leaves.index(categories.UNSORTED)

    # Subsequent add_category, move_category, and merge_group preserve prior reordered sort_order.
    staging.add_category(
        conn,
        places.categories_file,
        name="Dog food",
        side="expenses",
        group="Pets",
        allow_new_group=True,
    )
    assert settings.move_category(conn, places, name="Shipping", under="Home", now=NOW) == 1
    assert settings.merge_group(conn, places, name="Education", into="Shopping", now=NOW) == 2
    choices_after = query.choices(conn)
    assert choices_after.groups[:2] == (categories.GROUP_FOOD, categories.GROUP_HOME)
    assert dict(choices_after.leaves)[categories.GROUP_HOME][:2] == (
        categories.UTILITIES,
        categories.RENT,
    )
    assert dict(choices_after.leaves)[categories.GROUP_HOME][-1] == "shipping"


def test_reorder_refusals_and_missing_yaml_rollback(
    conn: sqlite3.Connection, places: settings.Places, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Refusals for group reordering: invalid/bool by, built-in, unknown, boundary.
    for name, by, problem in (
        ("Home", 0, "one place up or down"),
        ("Home", True, "one place up or down"),
        ("Banking", -1, "is built in"),
        ("Investments", 1, "is built in"),
        ("Unknown", 1, "no expense group"),
        ("Home", -1, "already the first group"),
        ("Prestiti", 1, "already the last group"),
    ):
        with pytest.raises(settings.SettingsError, match=problem):
            settings.reorder_group(conn, places, name=name, by=by, now=NOW)

    # Refusals for category reordering: invalid/bool by, invalid side, built-in, wrong side,
    # missing, boundary (first/last & single-leaf group).
    for name, side, by, problem in (
        ("Rent", "expenses", 2, "one place up or down"),
        ("Rent", "expenses", False, "one place up or down"),
        ("Rent", "other", 1, "expenses, income or transfers"),
        ("Fees", "expenses", 1, "is built in"),
        ("Salary", "income", 1, "is built in"),
        ("Groceries", "income", 1, "no category 'Groceries'"),
        ("Cashback", "expenses", 1, "no category 'Cashback'"),
        ("Missing", "transfer", 1, "no category 'Missing'"),
        ("Rent", "expenses", -1, "already first"),
        ("Paperwork", "expenses", 1, "already last"),
        ("Groceries", "expenses", -1, "already first"),
        ("Groceries", "expenses", 1, "already last"),
        ("Cashback", "income", -1, "already first"),
        ("Uncategorized", "income", 1, "already last"),
        ("Revolut top-up", "transfer", -1, "already first"),
        ("Own transfer", "transfer", 1, "already last"),
    ):
        with pytest.raises(settings.SettingsError, match=problem):
            settings.reorder_category(conn, places, name=name, side=side, by=by, now=NOW)

    # Missing categories.yaml initializes cleanly and rolls back atomically on failure.
    places.categories_file.unlink()

    def boom(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(categories, "reorder_group", boom)
    with pytest.raises(OSError, match="disk full"):
        settings.reorder_group(conn, places, name="Food", by=-1, now=NOW)
    assert not places.categories_file.exists()
    assert list((places.database.parent / "backups").iterdir()) == []
    monkeypatch.undo()

    assert settings.reorder_group(conn, places, name="Food", by=-1, now=NOW) == 1
    assert places.categories_file.exists()
    assert query.choices(conn).groups[:2] == (categories.GROUP_FOOD, categories.GROUP_HOME)


def test_a_move_past_a_rule_changed_since_is_refused(places: settings.Places) -> None:
    with pytest.raises(settings.SettingsError, match=r"rule 2 of rules\.yaml changed since"):
        settings.move_rule(_seen(places, 1), 1, "an older digest", None)
    assert _shared(places).read_text(encoding="utf-8") == SHARED


def test_a_change_whose_files_cannot_be_put_back_keeps_the_copy(
    conn: sqlite3.Connection, places: settings.Places, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unwritable(*_: object) -> None:
        raise PermissionError("read-only folder")

    def fail(*_: object) -> int:
        monkeypatch.setattr(yamlfiles, "write_bytes", unwritable)  # categories.yaml was written
        raise settings.SettingsError("the rules could not be changed")

    monkeypatch.setattr(settings, "_recategorize", fail)
    with pytest.raises(settings.SettingsError, match="kept in") as raised:
        settings.rename_category(conn, places, name="Prestiti", to="Mutuo", now=NOW)
    said = str(raised.value)
    assert said.startswith("the rules could not be changed; and categories.yaml (read-only")
    (copy,) = (places.database.parent / "backups").iterdir()
    assert str(copy) in said
    assert ("Anna Meier", "Prestiti") in _categories_of(conn)  # the database rolled back


def test_listed_categories_uses_the_requested_language(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    listed = {
        c.key: c for c in settings.listed_categories(conn, places.categories_file, language="it")
    }
    assert listed[categories.GROCERIES].name == categories.LABELS_IT[categories.GROCERIES]
    assert listed[categories.GROCERIES].parent == categories.LABELS_IT[categories.GROUP_FOOD]
    assert listed["shipping"].name == "Shipping"
    assert listed["shipping"].parent == categories.LABELS_IT[categories.GROUP_TRANSPORT]


def test_listed_people_unites_config_db_grouped_typed_and_closed_accounts(
    tmp_path: Path,
) -> None:
    conn = db.connect(tmp_path / "people.db")
    db.migrate(conn, NOW)
    try:
        # Empty DB and no config patterns -> empty list.
        assert settings.listed_people(conn, None) == []

        # Lukas has Migros, a multi-currency IBKR statement (grouped by together),
        # and a closed typed-only manual account.
        migros_rows = [txn("-40", date=date(2026, 8, 10), source_ref="1")]
        helpers.close(conn, OWNER, AUGUST, AUGUST[1], ("migros", migros_rows))

        ibkr_txns = [
            txn(
                "-100",
                date=date(2026, 8, 12),
                account="IBKR CHF",
                currency="CHF",
                source_file="ibkr.csv",
                source_ref="1",
            ),
            txn(
                "-50",
                date=date(2026, 8, 12),
                account="IBKR USD",
                currency="USD",
                source_file="ibkr.csv",
                source_ref="2",
            ),
        ]
        ibkr_stmt = helpers.statement(
            "ibkr",
            ibkr_txns,
            [
                CashBalance("IBKR CHF", "CHF", Decimal(0), Decimal(-100)),
                CashBalance("IBKR USD", "USD", Decimal(0), Decimal(-50)),
            ],
            month=AUGUST[0],
            end=AUGUST[1],
        )
        staging.stage(
            conn,
            helpers.batch(ibkr_stmt, owner=OWNER, month=AUGUST[0], end=AUGUST[1]),
            NOW,
        )
        staging.commit(conn, owner=OWNER, now=NOW)

        staging.type_balance(
            conn,
            owner=OWNER,
            account="Savings Jar",
            day=date(2026, 8, 31),
            amount=Decimal(0),
            currency="CHF",
        )
        conn.execute("UPDATE accounts SET closed_on = '2026-08-31' WHERE name = 'Savings Jar'")
        conn.commit()

        # Anna is only in config (no DB rows yet), and Clara is DB-only (absent from config).
        staging.type_balance(
            conn,
            owner="Clara",
            account="Cash Box",
            day=date(2026, 8, 31),
            amount=Decimal(500),
            currency="EUR",
        )

        patterns = {OWNER: ["Lukas Keller"], PARTNER: ["Anna Meier", "A. Meier"]}
        listed = settings.listed_people(conn, patterns)
        assert [p.name for p in listed] == [OWNER, PARTNER, "Clara"]

        lukas, anna, clara = listed
        assert lukas.patterns == ("Lukas Keller",)
        assert lukas.committed == 2
        assert lukas.staged == 0
        # Open accounts sorted alphabetically before closed accounts.
        assert [(a.name, a.source, a.parts, a.closed) for a in lukas.accounts] == [
            ("IBKR", "ibkr", ("IBKR CHF", "IBKR USD"), None),
            ("Migros", "migros", ("Migros",), None),
            ("Savings Jar", None, ("Savings Jar",), date(2026, 8, 31)),
        ]
        assert lukas.accounts[0].label != ""
        assert lukas.accounts[2].label == ""

        assert anna.patterns == ("Anna Meier", "A. Meier")
        assert anna.accounts == ()
        assert (anna.committed, anna.staged) == (0, 0)

        assert clara.patterns == ()
        assert [(a.name, a.source, a.closed) for a in clara.accounts] == [("Cash Box", None, None)]
    finally:
        conn.close()


def test_listed_logos_deduplicates_excludes_bills_and_benchmarks_and_keeps_logo_only(
    tmp_path: Path,
) -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"></svg>'
    conn = db.connect(tmp_path / "logos.db")
    db.migrate(conn, NOW)
    try:
        assert settings.listed_logos(conn) == []

        for code in ("CHF", "EUR", "USD"):
            store.ensure_currency(conn, code)

        # Held ETF across two currencies (first row has empty name, second has a name).
        store.instrument_id(conn, "VWRL", "ETFs", "CHF", name="")
        store.instrument_id(conn, "VWRL", "ETFs", "EUR", name="Vanguard FTSE All-World")
        staging.type_holding(
            conn,
            owner=OWNER,
            account="IBKR",
            day=date(2026, 8, 31),
            holding=TypedHolding("VWRL", Decimal(10), "CHF", "ETFs"),
        )
        staging.type_holding(
            conn,
            owner=OWNER,
            account="IBKR",
            day=date(2026, 8, 31),
            holding=TypedHolding("VWRL", Decimal(5), "EUR", "ETFs"),
        )

        # Held stock and fund.
        store.instrument_id(conn, "ACME", "Stocks", "USD", name="Acme Corp")
        staging.type_holding(
            conn,
            owner=OWNER,
            account="IBKR",
            day=date(2026, 8, 31),
            holding=TypedHolding("ACME", Decimal(2), "USD", "Stocks"),
        )
        fund_id = store.instrument_id(conn, "FPCH", "Funds", "CHF", name="Finpension Equity")
        acct_id = store.ensure_account(
            conn,
            store.ensure_owner(conn, OWNER),
            name="3a",
            kind="manual",
            currency="CHF",
            source=None,
        )
        conn.execute(
            "INSERT INTO positions (account_id, instrument_id, date, quantity, source) "
            "VALUES (?, ?, '2026-08-31', '1', 'manual')",
            (acct_id, fund_id),
        )

        # Bill and bond must be excluded even when held.
        bill_id = store.instrument_id(conn, "912797XX1", "Bonds", "USD", name="US T-Bill")
        bond_row = conn.execute(
            "INSERT INTO instruments (symbol, name, type, currency) "
            "VALUES ('CH000123', 'Swiss Bond', 'bond', 'CHF') RETURNING id"
        ).fetchone()
        bond_id = int(bond_row[0])
        conn.execute(
            "INSERT INTO positions (account_id, instrument_id, date, quantity, source) "
            "VALUES (?, ?, '2026-08-31', '1000', 'manual'), (?, ?, '2026-08-31', '1000', 'manual')",
            (acct_id, bill_id, acct_id, bond_id),
        )

        # Benchmark-only instrument (never held, never traded, no logo) must be excluded.
        store.instrument_id(conn, "VT", "ETFs", "USD", name="Vanguard Total World")

        # Instrument with a logo stored even with no positions/trades must still appear.
        store.instrument_id(conn, "SOLD", "Stocks", "CHF", name="Sold Stock")
        store_logos.add(conn, "SOLD", svg, "sold.svg", NOW)
        conn.commit()

        listed = settings.listed_logos(conn)
        assert [(i.symbol, i.name, i.asset, i.currencies) for i in listed] == [
            ("ACME", "Acme Corp", "Stocks", ("USD",)),
            ("FPCH", "Finpension Equity", "Funds", ("CHF",)),
            ("SOLD", "Sold Stock", "Stocks", ("CHF",)),
            ("VWRL", "Vanguard FTSE All-World", "ETFs", ("CHF", "EUR")),
        ]
    finally:
        conn.close()


def test_listed_booked_accounts_account_ids_and_instruments(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    db.create(path, NOW)
    conn = db.connect(path)
    try:
        for code in ("CHF", "USD", "EUR"):
            store.ensure_currency(conn, code)
        lukas = store.ensure_owner(conn, OWNER)
        anna = store.ensure_owner(conn, PARTNER)

        store.ensure_account(
            conn, lukas, name="Migros", kind="bank", currency="CHF", source="migros"
        )
        store.ensure_account(conn, lukas, name="AXA", kind="manual", currency="CHF", source="axa")
        store.ensure_account(
            conn, anna, name="Pillar 3a", kind="manual", currency="CHF", source="finpension"
        )
        closed_id = store.ensure_account(
            conn, anna, name="Old Bank", kind="bank", currency="CHF", source=None
        )
        conn.execute("UPDATE accounts SET closed_on = '2026-07-31' WHERE id = ?", (closed_id,))

        conn.execute(
            "INSERT INTO statement_files "
            "(owner_id, source, filename, sha256, period_start, period_end, reconciled, "
            "imported_at, account_number) VALUES "
            "(?, 'migros', 'a.csv', 'sha1', '2026-08-01', '2026-08-31', 'yes', ?, 'CH930076'),"
            "(?, 'ibkr', 'b.csv', 'sha2', '2026-08-01', '2026-08-31', 'yes', ?, 'U7654321'),"
            "(?, 'revolut', 'c.tsv', 'sha3', '2026-08-01', '2026-08-31', 'yes', ?, '')",
            (lukas, NOW.isoformat(), anna, NOW.isoformat(), lukas, NOW.isoformat()),
        )

        vwrl_chf = store.instrument_id(conn, "VWRL", "ETFs", "CHF", name="")
        conn.execute("UPDATE instruments SET price_symbol = 'VWRL.SW' WHERE id = ?", (vwrl_chf,))
        store.instrument_id(conn, "VWRL", "ETFs", "EUR", name="Vanguard All-World")
        store.instrument_id(
            conn, "912797ZZ1", "Bonds", "USD", name="US T-Bill", maturity=date(2026, 12, 24)
        )
        conn.execute(
            "INSERT INTO instruments "
            "(symbol, name, type, currency, underlying, expiry, strike, put_call, multiplier) "
            "VALUES ('NQ OPT', 'NQ Put', 'option', 'USD', 'NQ', '2026-10-16', '21500', 'put', '20')"
        )
        conn.commit()

        booked = settings.listed_booked_accounts(conn)
        assert [(a.owner, a.name, a.always_frozen, a.closed) for a in booked] == [
            (PARTNER, "Pillar 3a", True, None),
            (OWNER, "AXA", True, None),
            (OWNER, "Migros", False, None),
            (PARTNER, "Old Bank", False, date(2026, 7, 31)),
        ]

        ids = settings.listed_account_ids(conn)
        assert [(item.account_id, item.owner, item.source) for item in ids] == [
            ("CH930076", OWNER, "migros"),
            ("U7654321", PARTNER, "ibkr"),
        ]

        instruments = settings.listed_instruments(conn)
        assert [
            (i.symbol, i.name, i.kind, i.currencies, i.price_symbol, i.maturity)
            for i in instruments
        ] == [
            ("912797ZZ1", "US T-Bill", "bill", ("USD",), None, date(2026, 12, 24)),
            ("VWRL", "Vanguard All-World", "etf", ("CHF", "EUR"), "VWRL.SW", None),
        ]
    finally:
        conn.close()


def _ctx(
    conn: sqlite3.Connection,
    places: settings.Places,
    *,
    people: dict[str, list[re.Pattern[str]]] | None = None,
    unmatched: str = "",
) -> settings.RuleContext:
    return settings.RuleContext(
        conn=conn,
        database=places.database,
        shared=[_shared(places)],
        people=PEOPLE if people is None else people,
        now=NOW,
        unmatched=unmatched,
    )


def _row_state(
    conn: sqlite3.Connection, owner: str
) -> dict[str, tuple[str | None, str, str | None, bool]]:
    rows = conn.execute(
        "SELECT t.description, c.key, t.kind, co.name, t.counterparty_paired "
        "FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id "
        "JOIN owners o ON o.id = a.owner_id "
        "LEFT JOIN categories c ON c.id = t.category_id "
        "LEFT JOIN owners co ON co.id = t.counterparty_owner_id "
        "WHERE o.name = ? ORDER BY t.id",
        (owner,),
    ).fetchall()
    return {str(r[0]): (r[1], str(r[2]), r[3], bool(r[4])) for r in rows}


def test_reapply_add_rule_respects_priority_overrides_protected_and_between_people(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    day = date(2026, 9, 12)
    extra_rows = [
        txn(
            "-100",
            date=day,
            source_ref="10",
            description="KONSUM INVEST",
            category=categories.INVESTMENTS,
        ),
        txn(
            "500",
            date=day,
            source_ref="11",
            description="KONSUM RSU",
            kind=Kind.INCOME,
            category=categories.STOCK_VESTING,
        ),
        txn(
            "-30",
            date=day,
            source_ref="12",
            description="KONSUM MANUAL",
            category=categories.GROCERIES,
        ),
        txn(
            "15",
            date=day,
            source_ref="13",
            description="KONSUM REFUND",
            kind=Kind.INCOME,
            category=categories.REFUNDS,
        ),
        txn(
            "-60",
            date=day,
            source_ref="14",
            description="TRANSFER TO ANNA MEIER",
            category=categories.GIFTS,
        ),
        txn(
            "-12",
            date=day,
            source_ref="15",
            description="FEE CHARGE",
            category=categories.OTHER_SHOPPING,
        ),
        txn(
            "12",
            date=day,
            source_ref="16",
            description="FEE REFUND",
            kind=Kind.INCOME,
            category=categories.REFUNDS,
        ),
    ]
    helpers.stage_rows(
        conn,
        OWNER,
        (date(2026, 9, 1), date(2026, 9, 30)),
        ("migros", extra_rows),
        opening="5745",
        now=NOW,
    )
    staging.commit(conn, owner=OWNER, now=NOW)
    # Mark KONSUM MANUAL with a manual override.
    manual_id = conn.execute(
        "SELECT id FROM transactions WHERE description = 'KONSUM MANUAL'"
    ).fetchone()[0]
    groceries_id = store.leaf_categories(conn)["expenses", categories.GROCERIES]
    store.set_category(conn, manual_id, groceries_id, "manual", "expense")
    store.set_override(conn, manual_id, groceries_id, None, db.timestamp(NOW))
    conn.commit()

    ctx = _ctx(conn, places)

    # Adding at the end (first=False) behind existing KONSUM -> Groceries leaves rows unchanged.
    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(match="KONSUM", category=categories.EATING_OUT, first=False),
            places.categories_file,
            reapply=ctx,
        )
        == 0
    )

    # Adding at top (first=True) updates Lukas + Anna KONSUM rows and refund (keeping income kind),
    # while skipping manual override and extractor-assigned Investments/RSU.
    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(match="KONSUM", category=categories.EATING_OUT, first=True),
            places.categories_file,
            reapply=ctx,
        )
        == 3
    )
    lukas_state = _row_state(conn, OWNER)
    assert lukas_state["KONSUM"][:2] == (categories.EATING_OUT, "expense")
    assert lukas_state["KONSUM REFUND"][:2] == (categories.EATING_OUT, "income")
    assert lukas_state["KONSUM MANUAL"][:2] == (categories.GROCERIES, "expense")
    assert lukas_state["KONSUM INVEST"][:2] == (categories.INVESTMENTS, "expense")
    assert lukas_state["KONSUM RSU"][:2] == (categories.STOCK_VESTING, "income")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")

    # Personal rule overrides shared rule for Lukas only, leaving Anna unchanged.
    assert (
        settings.add_rule(
            _own(places),
            settings.NewRule(match="^KONSUM$", category=categories.GIFTS, first=True),
            places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.GIFTS, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")

    # Transfer rule respects `between_people`: does NOT turn a flow naming Anna into a transfer.
    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(match="TRANSFER", category=categories.OWN_TRANSFER, first=True),
            places.categories_file,
            reapply=ctx,
        )
        == 0
    )
    assert _row_state(conn, OWNER)["TRANSFER TO ANNA MEIER"][:2] == (categories.GIFTS, "expense")

    # Dual-sided category (Fees) picks expense side for negative and income side for positive.
    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(match="^FEE", category=categories.FEES, first=True),
            places.categories_file,
            reapply=ctx,
        )
        == 2
    )
    sides = dict(
        conn.execute(
            "SELECT t.description, c.side FROM transactions t "
            "JOIN categories c ON c.id = t.category_id "
            "WHERE t.description IN ('FEE CHARGE', 'FEE REFUND')"
        ).fetchall()
    )
    assert sides == {"FEE CHARGE": "expenses", "FEE REFUND": "income"}


def test_reapply_edit_rule_handles_fallbacks_transfers_paired_and_protected(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    # Add a staged file for Lukas to verify staged vs committed clearing, plus transfers & pairs.
    sep = (date(2026, 9, 1), date(2026, 9, 30))
    staged_txns = [
        txn(
            "-25",
            date=date(2026, 9, 5),
            source_ref="s1",
            description="POSTA STAGED",
            category="shipping",
        ),
        txn(
            "-40",
            date=date(2026, 9, 6),
            source_ref="s2",
            description="WIRE OWN",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
        txn(
            "-50",
            date=date(2026, 9, 7),
            source_ref="s3",
            description="CLARA WIRE",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
    ]
    stmt = helpers.statement(
        "migros",
        staged_txns,
        [CashBalance("Migros", "CHF", Decimal(5745), Decimal(5630))],
        month=sep[0],
        end=sep[1],
    )
    staging.stage(conn, helpers.batch(stmt, owner=OWNER, month=sep[0], end=sep[1]), NOW)

    # Mark Lukas's committed KONSUM row as paired with Anna.
    anna_id = store.ensure_owner(conn, PARTNER)
    conn.execute(
        "UPDATE transactions SET counterparty_owner_id = ?, counterparty_paired = 1 "
        "WHERE description = 'KONSUM' AND account_id IN "
        "(SELECT a.id FROM accounts a JOIN owners o ON o.id = a.owner_id WHERE o.name = ?)",
        (anna_id, OWNER),
    )
    conn.commit()

    # Include unimported configured person Clara so lazy ensure_owner is exercised.
    people_with_clara = {
        **PEOPLE,
        "Clara": [re.compile(r"CLARA", re.IGNORECASE)],
    }
    ctx = _ctx(conn, places, people=people_with_clara)

    # Edit KONSUM -> Eating out: preserves counterparty_paired=1 when kind stays expense.
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="KONSUM",
            category=categories.EATING_OUT,
            direction="",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 2
    )
    assert _row_state(conn, OWNER)["KONSUM"] == (categories.EATING_OUT, "expense", PARTNER, True)

    # Edit KONSUM -> Own transfer: Lukas's row does not name Anna so it becomes a transfer and
    # clears paired; Anna's row also becomes a transfer.
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="KONSUM",
            category=categories.OWN_TRANSFER,
            direction="",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 2
    )
    assert _row_state(conn, OWNER)["KONSUM"] == (categories.OWN_TRANSFER, "transfer", None, False)

    # Edit rule 2 (POSTA -> Shipping) so it no longer matches POSTA with unmatched="":
    # committed POSTA keeps Shipping (never nulled); staged POSTA STAGED clears to NULL.
    assert (
        settings.edit_rule(
            _seen(places, 2),
            match="NOMATCH",
            category="Shipping",
            direction="",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    state = _row_state(conn, OWNER)
    assert state["POSTA"][:2] == ("shipping", "expense")
    assert state["POSTA STAGED"][:2] == (None, "expense")

    # Edit rule 2 back to POSTA -> Shipping, then edit away with unmatched configured:
    # both committed POSTA and staged POSTA STAGED fall back to Uncategorized.
    assert (
        settings.edit_rule(
            _seen(places, 2),
            match="POSTA",
            category="Shipping",
            direction="",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    ctx_unmatched = _ctx(conn, places, people=people_with_clara, unmatched=categories.UNSORTED)
    assert (
        settings.edit_rule(
            _seen(places, 2),
            match="NOMATCH",
            category="Shipping",
            direction="",
            categories_file=places.categories_file,
            reapply=ctx_unmatched,
        )
        == 2
    )
    state = _row_state(conn, OWNER)
    assert state["POSTA"][:2] == (categories.UNSORTED, "expense")
    assert state["POSTA STAGED"][:2] == (categories.UNSORTED, "expense")

    # Add a transfer rule matching WIRE, then edit it to Gifts: switches kind transfer -> expense
    # and resolves counterparty_owner_id for Clara (lazily ensuring Clara in owners).
    settings.add_rule(
        _shared(places),
        settings.NewRule(match="WIRE", category=categories.OWN_TRANSFER, first=True),
        places.categories_file,
        reapply=ctx,
    )
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="WIRE",
            category=categories.GIFTS,
            direction="",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 2
    )
    state = _row_state(conn, OWNER)
    assert state["WIRE OWN"] == (categories.GIFTS, "expense", None, False)
    assert state["CLARA WIRE"] == (categories.GIFTS, "expense", "Clara", False)

    # Edit a rule that previously assigned `securities`: allowed to re-categorize rows it assigned!
    _shared(places).write_text(
        "rules:\n  - {match: 'WIRE OWN', category: Securities}\n", encoding="utf-8"
    )
    inv_id = store.leaf_categories(conn)["expenses", categories.INVESTMENTS]
    wire_id = conn.execute("SELECT id FROM transactions WHERE description = 'WIRE OWN'").fetchone()[
        0
    ]
    store.apply_rule_category(conn, wire_id, inv_id, "expense", None)
    conn.commit()
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="WIRE OWN",
            category=categories.GIFTS,
            direction="",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert _row_state(conn, OWNER)["WIRE OWN"][:2] == (categories.GIFTS, "expense")

    # Editing an existing rule on Anna Meier to Own transfer is rejected by between_people
    # on Lukas's row naming Anna Meier and falls back to unmatched.
    assert (
        settings.edit_rule(
            _seen(places, 1, _own(places)),
            match="Anna Meier",
            category=categories.OWN_TRANSFER,
            direction="",
            categories_file=places.categories_file,
            reapply=ctx_unmatched,
        )
        == 1
    )
    assert _row_state(conn, OWNER)["Anna Meier"][:2] == (categories.UNSORTED, "expense")

    # Editing a staged transfer rule away clears category and flips kind back to expense.
    _shared(places).write_text(
        "rules:\n  - {match: 'WIRE OWN', category: Own transfer}\n", encoding="utf-8"
    )
    own_tr_id = store.leaf_categories(conn)["transfer", categories.OWN_TRANSFER]
    store.apply_rule_category(conn, wire_id, own_tr_id, "transfer", None)
    conn.commit()
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="OTHER",
            category=categories.OWN_TRANSFER,
            direction="",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert _row_state(conn, OWNER)["WIRE OWN"][:2] == (None, "expense")

    # Editing a previously broken regex into a valid rule succeeds cleanly.
    _shared(places).write_text("rules:\n  - {match: '(', category: Groceries}\n", encoding="utf-8")
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="WIRE OWN",
            category=categories.GROCERIES,
            direction="",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert _row_state(conn, OWNER)["WIRE OWN"][:2] == (categories.GROCERIES, "expense")


def test_reapply_move_move_to_and_remove_rules(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    ctx = _ctx(conn, places)
    _shared(places).write_text(
        "rules:\n"
        "  - {match: 'KONSUM', category: Groceries}\n"
        "  - {match: 'KONSUM', category: Eating out}\n"
        "  - {match: 'POSTA', category: Shipping}\n",
        encoding="utf-8",
    )
    # Move rule 2 (Eating out) above rule 1 (Groceries): both Lukas and Anna update.
    beside = rulesfile.read(_shared(places))[1][0].version
    assert (
        settings.move_rule(_seen(places, 2), -1, beside, places.categories_file, reapply=ctx) == 2
    )
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")

    # Move rule 1 (Eating out) from shared -> rules.lukas.yaml:
    # Lukas keeps Eating out (personal > shared); Anna falls through to rule 1 (Groceries).
    assert (
        settings.move_rule_to(
            _seen(places, 1), _own(places), places.categories_file, first=False, reapply=ctx
        )
        == 1
    )
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")

    # Move Eating out from rules.lukas.yaml -> rules.anna.yaml (personal -> personal):
    # Lukas falls through to shared Groceries; Anna gains Eating out over shared Groceries.
    anna_file = places.rule_files[1]
    assert (
        settings.move_rule_to(
            _seen(places, 2, _own(places)),
            anna_file,
            places.categories_file,
            first=False,
            reapply=ctx,
        )
        == 2
    )
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")

    # Move Eating out from rules.anna.yaml -> shared (first=True):
    # Anna keeps Eating out (priority change); Lukas gains Eating out (add semantics).
    assert (
        settings.move_rule_to(
            _seen(places, 1, anna_file),
            _shared(places),
            places.categories_file,
            first=True,
            reapply=ctx,
        )
        == 1
    )
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")

    # Remove top rule (Eating out): both Lukas and Anna fall back to Groceries.
    assert settings.remove_rule(_seen(places, 1), places.categories_file, reapply=ctx) == 2
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")

    # Remove the last KONSUM rule (Groceries): no remaining rule matches, so both keep Groceries.
    assert settings.remove_rule(_seen(places, 1), places.categories_file, reapply=ctx) == 0
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")

    # Removing a broken rule succeeds cleanly with 0 rows updated.
    _shared(places).write_text("rules:\n  - {match: '(', category: Groceries}\n", encoding="utf-8")
    assert settings.remove_rule(_seen(places, 1), places.categories_file, reapply=ctx) == 0


def test_rules_account_and_kind_listing_and_validation(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    # Listing exposes valid Kind (including hand-edited non-flow kinds) and tolerates nonsense.
    _shared(places).write_text(
        "rules:\n"
        "  - {match: 'KONSUM', category: Groceries, kind: transfer, account: Revolut CHF}  # keep\n"
        "  - {match: 'FEE', category: Fees, kind: commission}\n"
        "  - {match: 'BROKEN', category: Gifts, kind: nonsense}\n",
        encoding="utf-8",
    )
    files = settings.rule_files([_shared(places)], [OWNER, PARTNER], None)
    listed, problems = settings.rules(conn, files)
    assert problems == []
    shared_listed = [r for r in listed if r.file.key == "rules.yaml"]
    assert [(r.match, r.account, r.kind) for r in shared_listed] == [
        ("KONSUM", "Revolut CHF", Kind.TRANSFER),
        ("FEE", "", Kind.COMMISSION),
        ("BROKEN", "", None),
    ]

    # Editing a hand-edited non-flow kind rule with kind=KEEP preserves YAML and never drops rows
    # out of store.rule_rows; clearing kind=None removes the override cleanly.
    _shared(places).write_text(
        "rules:\n  - {match: 'FEE', category: Fees, kind: commission}\n",
        encoding="utf-8",
    )
    ctx = _ctx(conn, places)
    settings.edit_rule(
        _seen(places, 1),
        match="KONSUM",
        category=categories.FEES,
        direction="",
        categories_file=places.categories_file,
        reapply=ctx,
    )
    _, after_keep = rulesfile.read(_shared(places))
    assert after_keep[0].kind == "commission"
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.FEES, "expense")
    settings.edit_rule(
        _seen(places, 1),
        match="KONSUM",
        category=categories.GROCERIES,
        direction="",
        kind=None,
        categories_file=places.categories_file,
        reapply=ctx,
    )
    _, after_clear = rulesfile.read(_shared(places))
    assert after_clear[0].kind == ""

    # Validation refusals (unknown + non-flow/non-transfer kinds) leave disk untouched.
    _shared(places).write_text(SHARED, encoding="utf-8")
    before = _shared(places).read_text(encoding="utf-8")
    for bad_rule in (
        settings.NewRule(match="X", category=categories.GROCERIES, kind="bogus"),
        settings.NewRule(match="X", category=categories.GROCERIES, kind=Kind.COMMISSION),
        settings.NewRule(match="X", category=categories.GROCERIES, kind="internal"),
        settings.NewRule(match="X", category=categories.GROCERIES, kind="fx"),
        settings.NewRule(match="X", category=categories.GROCERIES, account="Bank\n1"),
    ):
        with pytest.raises(settings.SettingsError):
            settings.add_rule(_shared(places), bad_rule, places.categories_file)
    for bad_kind in ("bogus", Kind.COMMISSION, "internal", "fx"):
        with pytest.raises(settings.SettingsError, match="kind must be one of"):
            settings.edit_rule(
                _seen(places, 1),
                match="KONSUM",
                category=categories.GROCERIES,
                direction="",
                kind=bad_kind,
                categories_file=places.categories_file,
            )
    with pytest.raises(settings.SettingsError, match="single-line text"):
        settings.edit_rule(
            _seen(places, 1),
            match="KONSUM",
            category=categories.GROCERIES,
            direction="",
            account="Bank\x00",
            categories_file=places.categories_file,
        )
    assert _shared(places).read_text(encoding="utf-8") == before


def test_rules_account_and_kind_editing_and_reapply(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    # Add a second account for Lukas so account scoping and kind overrides can be tested cleanly.
    sep = (date(2026, 9, 1), date(2026, 9, 30))
    rev_rows = [
        txn(
            "-18",
            date=date(2026, 9, 5),
            account="Revolut CHF",
            source_file="revolut.csv",
            source_ref="r1",
            description="KONSUM",
        ),
        txn(
            "18",
            date=date(2026, 9, 6),
            account="Revolut CHF",
            source_file="revolut.csv",
            source_ref="r2",
            description="KONSUM REFUND",
            kind=Kind.INCOME,
            category=categories.REFUNDS,
        ),
    ]
    helpers.close(conn, OWNER, sep, sep[1], ("revolut", rev_rows))
    staged_stmt = helpers.statement(
        "migros",
        [
            txn(
                "-22",
                date=date(2026, 9, 10),
                source_ref="s1",
                description="STAGED FEE",
                category=categories.OTHER_SHOPPING,
            )
        ],
        [CashBalance("Migros", "CHF", Decimal(5745), Decimal(5723))],
        month=sep[0],
        end=sep[1],
    )
    staging.stage(conn, helpers.batch(staged_stmt, owner=OWNER, month=sep[0], end=sep[1]), NOW)

    def lukas_rows() -> dict[tuple[str, str], tuple[str | None, str]]:
        return {
            (r.account, r.description): (r.category, r.kind)
            for r in store.rule_rows(conn, owner=OWNER)
        }

    # Add rule with account scope (trimmed) and explicit kind.
    ctx = _ctx(conn, places)
    updated = settings.add_rule(
        _shared(places),
        settings.NewRule(
            match="KONSUM",
            category=categories.EATING_OUT,
            direction="out",
            first=True,
            account=" Revolut CHF ",
            kind=Kind.TRANSFER,
        ),
        places.categories_file,
        reapply=ctx,
    )
    assert updated == 1
    assert (
        "  - {match: KONSUM, category: Eating out, kind: transfer, account: Revolut CHF, "
        "direction: out}\n"
    ) in _shared(places).read_text(encoding="utf-8")
    rows = lukas_rows()
    assert rows[("Revolut CHF", "KONSUM")] == (categories.EATING_OUT, "transfer")
    assert rows[("Migros", "KONSUM")] == (categories.GROCERIES, "expense")
    assert rows[("Revolut CHF", "KONSUM REFUND")] == (categories.REFUNDS, "income")

    # Legacy edit_rule omitting account and kind preserves both existing YAML fields.
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="^KONSUM$",
            category=categories.EATING_OUT,
            direction="out",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 0
    )
    _, entries = rulesfile.read(_shared(places))
    assert (entries[0].account, entries[0].kind) == ("Revolut CHF", "transfer")

    # Clearing kind=None and account="" expands to Migros + Anna and resets kind -> expense.
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="^KONSUM$",
            category=categories.EATING_OUT,
            direction="out",
            account="",
            kind=None,
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 3
    )
    _, entries = rulesfile.read(_shared(places))
    assert (entries[0].account, entries[0].kind) == ("", "")
    rows = lukas_rows()
    assert rows[("Revolut CHF", "KONSUM")] == (categories.EATING_OUT, "expense")
    assert rows[("Migros", "KONSUM")] == (categories.EATING_OUT, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.EATING_OUT, "expense")

    # Narrowing account to Revolut CHF + kind=income falls back Migros/Anna to Groceries;
    # removing the rule resets Revolut CHF back to expense.
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="^KONSUM$",
            category=categories.EATING_OUT,
            direction="out",
            account="Revolut CHF",
            kind=Kind.INCOME,
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 3
    )
    assert lukas_rows()[("Revolut CHF", "KONSUM")] == (categories.EATING_OUT, "income")
    assert lukas_rows()[("Migros", "KONSUM")] == (categories.GROCERIES, "expense")
    assert settings.remove_rule(_seen(places, 1), places.categories_file, reapply=ctx) == 1
    assert lukas_rows()[("Revolut CHF", "KONSUM")] == (categories.GROCERIES, "expense")

    # Staged fallback clears category and resets overridden kind; explicit kind=expense overrides
    # Own transfer until kind="" clears it back to transfer.
    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(
                match="STAGED FEE", category=categories.FEES, first=True, kind="income"
            ),
            places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert _row_state(conn, OWNER)["STAGED FEE"][:2] == (categories.FEES, "income")
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="NO_LONGER_MATCHES",
            category=categories.FEES,
            direction="",
            account="",
            kind=None,
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert _row_state(conn, OWNER)["STAGED FEE"][:2] == (None, "expense")

    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(
                match="^KONSUM$",
                category=categories.OWN_TRANSFER,
                first=True,
                account="Revolut CHF",
                kind=Kind.EXPENSE,
            ),
            places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert lukas_rows()[("Revolut CHF", "KONSUM")] == (categories.OWN_TRANSFER, "expense")
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="^KONSUM$",
            category=categories.OWN_TRANSFER,
            direction="",
            account="Revolut CHF",
            kind="   ",
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert lukas_rows()[("Revolut CHF", "KONSUM")] == (categories.OWN_TRANSFER, "transfer")


def _seed_kind_reset_rows(conn: sqlite3.Connection) -> None:
    sep = (date(2026, 9, 1), date(2026, 9, 30))
    rows = [
        txn(
            "-18",
            date=date(2026, 9, 5),
            account="Revolut CHF",
            source_file="revolut.csv",
            source_ref="r1",
            description="CAFE OUT",
        ),
        txn(
            "18",
            date=date(2026, 9, 6),
            account="Revolut CHF",
            source_file="revolut.csv",
            source_ref="r2",
            description="CAFE REFUND",
            kind=Kind.INCOME,
            category=categories.REFUNDS,
        ),
    ]
    helpers.close(conn, OWNER, sep, sep[1], ("revolut", rows))


def test_superseding_kind_override_via_add_move_and_broadening_edit(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    _seed_kind_reset_rows(conn)
    ctx = _ctx(conn, places)

    def cafe_kinds() -> tuple[tuple[str | None, str], tuple[str | None, str]]:
        rows = _row_state(conn, OWNER)
        return (rows["CAFE OUT"][:2], rows["CAFE REFUND"][:2])

    # Seed lower-priority rules that invert both statement kinds:
    # negative CAFE OUT -> kind=income, positive CAFE REFUND -> kind=expense.
    _shared(places).write_text("rules: []\n", encoding="utf-8")
    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(
                match="CAFE OUT", category=categories.FEES, direction="out", kind=Kind.INCOME
            ),
            places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(
                match="CAFE REFUND",
                category=categories.REFUNDS,
                direction="in",
                kind=Kind.EXPENSE,
            ),
            places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert cafe_kinds() == ((categories.FEES, "income"), (categories.REFUNDS, "expense"))

    # 1. add_rule(first=True) with kind=None supersedes both and resets kinds to statement flow.
    assert (
        settings.add_rule(
            _shared(places),
            settings.NewRule(match="^CAFE", category=categories.EATING_OUT, first=True),
            places.categories_file,
            reapply=ctx,
        )
        == 2
    )
    assert cafe_kinds() == ((categories.EATING_OUT, "expense"), (categories.EATING_OUT, "income"))

    # 2. move_rule swapping the kind-overriding rules above ^CAFE and back resets stale kinds.
    def move_up(pos: int) -> int:
        beside = _seen(places, pos - 1).version
        return settings.move_rule(
            _seen(places, pos), -1, beside, places.categories_file, reapply=ctx
        )

    assert move_up(2) == 1
    assert move_up(3) == 1
    assert cafe_kinds() == ((categories.FEES, "income"), (categories.REFUNDS, "expense"))
    # Now order is: 1=CAFE OUT(income), 2=CAFE REFUND(expense), 3=^CAFE(None).
    assert move_up(3) == 1
    assert cafe_kinds() == ((categories.FEES, "income"), (categories.EATING_OUT, "income"))
    assert move_up(2) == 1
    assert cafe_kinds() == ((categories.EATING_OUT, "expense"), (categories.EATING_OUT, "income"))

    # 3. Broadening edit (matched_old=False): narrow top rule to Migros (so CAFE falls back to
    #    overridden kinds), then clear account="" so top kind=None rule re-captures and resets both.
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="^CAFE",
            category=categories.EATING_OUT,
            direction="",
            account="Migros",
            kind=None,
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 2
    )
    assert cafe_kinds() == ((categories.FEES, "income"), (categories.REFUNDS, "expense"))
    assert (
        settings.edit_rule(
            _seen(places, 1),
            match="^CAFE",
            category=categories.EATING_OUT,
            direction="",
            account="",
            kind=None,
            categories_file=places.categories_file,
            reapply=ctx,
        )
        == 2
    )
    assert cafe_kinds() == ((categories.EATING_OUT, "expense"), (categories.EATING_OUT, "income"))


def test_superseding_kind_override_via_move_file_and_category_change(
    conn: sqlite3.Connection, places: settings.Places
) -> None:
    _seed_kind_reset_rows(conn)
    ctx = _ctx(conn, places)
    lukas_file = places.rule_files[0]

    def cafe_kinds() -> tuple[tuple[str | None, str], tuple[str | None, str]]:
        rows = _row_state(conn, OWNER)
        return (rows["CAFE OUT"][:2], rows["CAFE REFUND"][:2])

    # Place kind-overriding rules in Lukas's personal file and a kind=None rule in shared.
    lukas_file.write_text("rules: []\n", encoding="utf-8")
    _shared(places).write_text("rules: []\n", encoding="utf-8")
    settings.add_rule(
        lukas_file,
        settings.NewRule(match="CAFE OUT", category=categories.FEES, kind=Kind.INCOME),
        places.categories_file,
        reapply=ctx,
    )
    settings.add_rule(
        lukas_file,
        settings.NewRule(match="CAFE REFUND", category=categories.REFUNDS, kind=Kind.EXPENSE),
        places.categories_file,
        reapply=ctx,
    )
    settings.add_rule(
        _shared(places),
        settings.NewRule(match="^CAFE", category=categories.EATING_OUT),
        places.categories_file,
        reapply=ctx,
    )
    assert cafe_kinds() == ((categories.FEES, "income"), (categories.REFUNDS, "expense"))

    # 1. move_rule_to moving shared kind=None rule to personal (first=True) supersedes & resets.
    assert (
        settings.move_rule_to(
            _seen(places, 1),
            lukas_file,
            places.categories_file,
            first=True,
            reapply=ctx,
        )
        == 2
    )
    assert cafe_kinds() == ((categories.EATING_OUT, "expense"), (categories.EATING_OUT, "income"))

    # Move ^CAFE back to shared -> personal overrides win again.
    assert (
        settings.move_rule_to(
            _seen(places, 1, lukas_file),
            _shared(places),
            places.categories_file,
            reapply=ctx,
        )
        == 2
    )
    assert cafe_kinds() == ((categories.FEES, "income"), (categories.REFUNDS, "expense"))

    # 2. Moving a personal kind-overriding rule below shared ^CAFE (shared bottom) resets its row.
    assert (
        settings.move_rule_to(
            _seen(places, 1, lukas_file),
            _shared(places),
            places.categories_file,
            reapply=ctx,
        )
        == 1
    )
    assert cafe_kinds() == ((categories.EATING_OUT, "expense"), (categories.REFUNDS, "expense"))

    # 3. apply_transaction_category(rule_action="add" and "update") reset superseded kinds too.
    refund_id = next(
        r.id for r in store.rule_rows(conn, owner=OWNER) if r.description == "CAFE REFUND"
    )
    assert (
        settings.apply_transaction_category(
            ctx,
            settings.CategoryChange(
                owner=OWNER,
                txn_id=refund_id,
                category=categories.GIFTS,
                rule_action="add",
                apply_matching=True,
            ),
            places.categories_file,
        )
        == 1
    )
    assert cafe_kinds()[1] == (categories.GIFTS, "income")

    # Broaden top rule via rule_action="update" from direction="in" -> "" to capture CAFE OUT
    # previously matched by lower CAFE OUT(kind=income) rule.
    _shared(places).write_text("rules: []\n", encoding="utf-8")
    lukas_file.write_text("rules: []\n", encoding="utf-8")
    settings.add_rule(
        _shared(places),
        settings.NewRule(match="^CAFE", category=categories.EATING_OUT, direction="in"),
        places.categories_file,
        reapply=ctx,
    )
    settings.add_rule(
        _shared(places),
        settings.NewRule(match="CAFE OUT", category=categories.FEES, kind=Kind.INCOME),
        places.categories_file,
        reapply=ctx,
    )
    assert cafe_kinds()[0] == (categories.FEES, "income")
    out_id = next(r.id for r in store.rule_rows(conn, owner=OWNER) if r.description == "CAFE OUT")
    assert (
        settings.apply_transaction_category(
            ctx,
            settings.CategoryChange(
                owner=OWNER,
                txn_id=out_id,
                category=categories.EATING_OUT,
                direction="",
                rule_action="update",
                rule=_seen(places, 1),
                apply_matching=True,
            ),
            places.categories_file,
        )
        == 1
    )
    assert cafe_kinds()[0] == (categories.EATING_OUT, "expense")


def test_reapply_rolls_back_db_yaml_and_backup_on_failure(
    conn: sqlite3.Connection, places: settings.Places, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _ctx(conn, places)
    anna_file = places.rule_files[1]
    before_shared = _shared(places).read_text(encoding="utf-8")
    assert not anna_file.exists()

    # 1. Invalid `unmatched` rolls back newly created personal file + DB and removes backup copy.
    bad_ctx = _ctx(conn, places, unmatched="NoSuchCategory")
    with pytest.raises(settings.SettingsError, match="unmatched"):
        settings.add_rule(
            anna_file,
            settings.NewRule(match="KONSUM", category=categories.EATING_OUT),
            places.categories_file,
            reapply=bad_ctx,
        )
    assert not anna_file.exists()
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")
    assert list((places.database.parent / "backups").iterdir()) == []

    # 2. Failure mid-reapply (after updating Lukas, before Anna) rolls back DB + YAML + backup.
    real_apply = store.apply_rule_category
    calls = 0

    def fail_second(*args: Any, **kwargs: Any) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            msg = "simulated db failure"
            raise sqlite3.OperationalError(msg)
        real_apply(*args, **kwargs)

    monkeypatch.setattr(store, "apply_rule_category", fail_second)
    with pytest.raises(sqlite3.OperationalError, match="simulated db failure"):
        settings.add_rule(
            _shared(places),
            settings.NewRule(match="KONSUM", category=categories.EATING_OUT, first=True),
            places.categories_file,
            reapply=ctx,
        )
    monkeypatch.undo()
    assert _shared(places).read_text(encoding="utf-8") == before_shared
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")
    assert _row_state(conn, PARTNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")
    assert list((places.database.parent / "backups").iterdir()) == []

    # 3. Unrestorable YAML keeps backup copy and names it in SettingsError.
    def unwritable(*_: object) -> None:
        raise PermissionError("read-only folder")

    def fail_reapply(*_: object, **__: object) -> int:
        monkeypatch.setattr(yamlfiles, "write_bytes", unwritable)
        msg = "apply exploded"
        raise settings.SettingsError(msg)

    monkeypatch.setattr(settings, "_reapply_for_owners", fail_reapply)
    with pytest.raises(settings.SettingsError, match="kept in") as raised:
        settings.add_rule(
            _shared(places),
            settings.NewRule(match="KONSUM", category=categories.EATING_OUT, first=True),
            places.categories_file,
            reapply=ctx,
        )
    (copy,) = (places.database.parent / "backups").iterdir()
    assert str(copy) in str(raised.value)
    assert _row_state(conn, OWNER)["KONSUM"][:2] == (categories.GROCERIES, "expense")


def _row_id(
    conn: sqlite3.Connection, owner: str, description: str, amount: str | None = None
) -> str:
    rows = query.run(conn, query.Filter(owner=owner)).rows
    return next(
        row.id
        for row in rows
        if row.description == description and (amount is None or str(row.amount) == amount)
    )


def test_preview_category_change_detects_matched_rule_counts_and_edge_cases(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "scrooge.db"
    shared = tmp_path / "rules.yaml"
    personal = tmp_path / "rules.lukas.yaml"
    cats = tmp_path / categories.FILE
    cats.write_text(CATEGORIES, encoding="utf-8")
    shared.write_text(
        "rules:\n"
        "  - {match: '(', category: Groceries}\n"
        "  - {match: 'KONSUM', category: Groceries, direction: out}\n"
        "  - {match: 'Anna Meier', category: Own transfer}\n"
        "  - {match: 'LOCKED',\n"
        "     # inline comment makes editing fixed\n"
        "     category: Gifts}\n"
        "  - {match: 'CARDONLY', category: Dining, account: Card}\n",
        encoding="utf-8",
    )
    personal.write_text("rules:\n  - {match: 'Anna Meier', category: Gifts}\n", encoding="utf-8")

    conn = db.connect(db_path)
    db.migrate(conn, NOW)
    day = date(2026, 8, 10)
    long_name = "X" * 210
    lukas_rows = [
        txn("-45", date=day, source_ref="1", description="KONSUM"),
        txn("-30", date=day, source_ref="2", description="KONSUM"),
        txn("15", date=day, source_ref="3", description="KONSUM", kind=Kind.INCOME),
        txn("-99", date=day, source_ref="4", description="KONSUM", category=categories.INVESTMENTS),
        txn("-200", date=day, source_ref="5", description="Anna Meier", category=categories.GIFTS),
        txn("-25", date=day, source_ref="6", description="LOCKED", category=categories.GIFTS),
        txn("-10", date=day, source_ref="7", description=long_name, category=categories.GIFTS),
        txn(
            "-12",
            date=day,
            source_ref="8",
            description="   ",
            counterparty="",
            category=categories.GIFTS,
        ),
        txn(
            "-50", date=day, source_ref="9", description="INTERNAL", kind=Kind.INTERNAL, category=""
        ),
    ]
    helpers.close(conn, OWNER, AUGUST, AUGUST[1], ("migros", lukas_rows))
    anna_rows = [
        txn("-20", date=day, source_ref="1", description="KONSUM"),
        txn("10", date=day, source_ref="2", description="KONSUM", kind=Kind.INCOME),
    ]
    helpers.close(conn, PARTNER, AUGUST, AUGUST[1], ("migros", anna_rows))

    # Give Lukas's second KONSUM row a manual override (excluded from rule counts, kept in manual).
    manual_id = _row_id(conn, OWNER, "KONSUM", "-30")
    staging.categorize_all(
        conn,
        owner=OWNER,
        choices=[staging.Choice([manual_id], categories.EATING_OUT, change=True)],
        now=NOW,
        remember=None,
    )

    target_id = _row_id(conn, OWNER, "KONSUM", "-45")
    preview = settings.preview_category_change(
        conn,
        owner=OWNER,
        txn_id=target_id,
        shared=[shared],
        people=PEOPLE,
        categories_file=cats,
    )
    assert preview is not None
    assert (preview.direction, preview.counterparty, preview.can_remember) == (
        "out",
        "KONSUM",
        True,
    )
    # Lukas has 3 other changeable KONSUM rows: -30 (manual), -99 (Investments), +15 (in).
    assert preview.manual_matches == settings.DirectionCounts(out=2, in_=1, both=3)
    # New shared rule skips manual (-30) and protected (-99), keeps Lukas +15 and Anna -20, +10.
    assert preview.rule_matches == settings.DirectionCounts(out=1, in_=2, both=3)
    assert preview.matched_rule is not None
    assert (
        preview.matched_rule.file.key,
        preview.matched_rule.position,
        preview.matched_rule.match,
        preview.matched_rule.category,
        preview.matched_rule.direction,
        preview.matched_rule.fixed,
    ) == ("rules.yaml", 2, "KONSUM", categories.GROCERIES, "out", "")
    # Matched rule excludes manual (-30) and protected (-99), keeping Lukas +15 and Anna -20, +10.
    assert preview.matched_rule.other_matches == settings.DirectionCounts(out=1, in_=2, both=3)
    assert preview.matched_rule.matches == 2  # direction=out: target (-45) + Anna (-20)

    # Personal rule wins over shared transfer rule for Anna Meier.
    anna_row = _row_id(conn, OWNER, "Anna Meier")
    anna_preview = settings.preview_category_change(
        conn,
        owner=OWNER,
        txn_id=anna_row,
        shared=[shared],
        people=PEOPLE,
        categories_file=cats,
    )
    assert anna_preview is not None
    assert anna_preview.matched_rule is not None
    assert (anna_preview.matched_rule.file.key, anna_preview.matched_rule.file.owner) == (
        "rules.lukas.yaml",
        OWNER,
    )

    # Fixed rule (comments among keys) exposes `fixed` reason.
    locked_preview = settings.preview_category_change(
        conn,
        owner=OWNER,
        txn_id=_row_id(conn, OWNER, "LOCKED"),
        shared=[shared],
        people=PEOPLE,
        categories_file=cats,
    )
    assert locked_preview is not None
    assert locked_preview.matched_rule is not None
    assert "comments" in locked_preview.matched_rule.fixed

    # Long/empty counterparty, unconfigured rules, or read-only -> can_remember=False.
    for row_desc, extra_kwargs in (
        (long_name, {"shared": [shared], "editable": True}),
        ("   ", {"shared": [shared], "editable": True}),
        ("KONSUM", {"shared": [], "editable": True}),
        ("KONSUM", {"shared": [shared], "editable": False}),
    ):
        row_id = _row_id(conn, OWNER, row_desc, "-45" if row_desc == "KONSUM" else None)
        p = settings.preview_category_change(
            conn,
            owner=OWNER,
            txn_id=row_id,
            shared=extra_kwargs["shared"],  # type: ignore[arg-type]  # test tuple values
            people=PEOPLE,
            categories_file=cats,
            editable=bool(extra_kwargs["editable"]),
        )
        assert p is not None
        assert p.can_remember is False

    # Broken YAML file is skipped cleanly without crashing preview.
    broken = tmp_path / "broken.yaml"
    broken.write_text("rules: [unterminated", encoding="utf-8")
    p_broken = settings.preview_category_change(
        conn,
        owner=OWNER,
        txn_id=target_id,
        shared=[broken],
        people=PEOPLE,
        categories_file=cats,
    )
    assert p_broken is not None
    assert p_broken.matched_rule is None

    # Non-changeable row raises SettingsError; missing row returns None.
    internal_id = _row_id(conn, OWNER, "INTERNAL")
    with pytest.raises(settings.SettingsError, match="cannot be given another category"):
        settings.preview_category_change(
            conn,
            owner=OWNER,
            txn_id=internal_id,
            shared=[shared],
            people=PEOPLE,
            categories_file=cats,
        )
    assert (
        settings.preview_category_change(
            conn,
            owner=OWNER,
            txn_id="missing",
            shared=[shared],
            people=PEOPLE,
            categories_file=cats,
        )
        is None
    )
    conn.close()


def _category_change_fixture(
    tmp_path: Path,
) -> tuple[sqlite3.Connection, Path, Path, Path, Path]:
    db_path = tmp_path / "scrooge.db"
    shared = tmp_path / "rules.yaml"
    personal = tmp_path / "rules.lukas.yaml"
    cats = tmp_path / categories.FILE
    cats.write_text(CATEGORIES, encoding="utf-8")
    shared.write_text(
        "rules:\n"
        "  - {match: 'KONSUM', category: Groceries, direction: out}\n"
        "  - {match: 'SHOP', category: Groceries}\n",
        encoding="utf-8",
    )
    personal.write_text("rules:\n  - {match: 'PERSONALSHOP', category: Gifts}\n", encoding="utf-8")

    conn = db.connect(db_path)
    db.migrate(conn, NOW)
    day = date(2026, 8, 10)
    lukas_rows = [
        txn("-45", date=day, source_ref="1", description="KONSUM"),
        txn("-30", date=day, source_ref="2", description="KONSUM"),
        txn("15", date=day, source_ref="3", description="KONSUM", kind=Kind.INCOME),
        txn("-25", date=day, source_ref="4", description="SHOP"),
        txn("10", date=day, source_ref="5", description="SHOP", kind=Kind.INCOME),
        txn("-18", date=day, source_ref="6", description="PERSONALSHOP", category=categories.GIFTS),
        txn("-200", date=day, source_ref="7", description="Anna Meier", category=categories.GIFTS),
    ]
    helpers.close(conn, OWNER, AUGUST, AUGUST[1], ("migros", lukas_rows))
    anna_rows = [
        txn("-20", date=day, source_ref="1", description="KONSUM"),
        txn("5", date=day, source_ref="2", description="KONSUM", kind=Kind.INCOME),
    ]
    helpers.close(conn, PARTNER, AUGUST, AUGUST[1], ("migros", anna_rows))
    return conn, db_path, shared, personal, cats


def test_apply_transaction_category_none_and_update_modes(tmp_path: Path) -> None:
    conn, db_path, shared, _, cats = _category_change_fixture(tmp_path)
    ctx = settings.RuleContext(conn, db_path, [shared], PEOPLE, NOW)

    # 1. `none` mode with apply_matching=True updates matching rows across both directions.
    shop_out = _row_id(conn, OWNER, "SHOP", "-25")
    shop_in = _row_id(conn, OWNER, "SHOP", "10")
    changed = settings.apply_transaction_category(
        ctx,
        settings.CategoryChange(
            OWNER, shop_out, categories.FEES, rule_action="none", apply_matching=True, direction=""
        ),
        cats,
    )
    assert changed == 2
    shop_states = {
        r.id: (r.category, r.kind)
        for r in query.run(conn, query.Filter(owner=OWNER)).rows
        if r.description == "SHOP"
    }
    assert shop_states == {
        shop_out: (categories.FEES, Kind.EXPENSE),
        shop_in: (categories.FEES, Kind.INCOME),
    }

    # 2. `update` mode edits matched rule in place, deletes target override (even keeping same
    # category), and applies to other matching non-manual rows when apply_matching=True.
    konsum_target = _row_id(conn, OWNER, "KONSUM", "-45")
    staging.categorize_all(
        conn,
        owner=OWNER,
        choices=[staging.Choice([konsum_target], categories.EATING_OUT, change=True)],
        now=NOW,
        remember=None,
    )
    assert conn.execute(
        "SELECT 1 FROM overrides WHERE transaction_id = ?", (konsum_target,)
    ).fetchone()
    preview = settings.preview_category_change(
        conn,
        owner=OWNER,
        txn_id=konsum_target,
        shared=[shared],
        people=PEOPLE,
        categories_file=cats,
    )
    assert preview is not None
    assert preview.matched_rule is not None
    seen = settings.Seen(shared, preview.matched_rule.position, preview.matched_rule.version)

    updated = settings.apply_transaction_category(
        ctx,
        settings.CategoryChange(
            OWNER,
            konsum_target,
            categories.EATING_OUT,
            rule_action="update",
            apply_matching=True,
            direction="",
            rule=seen,
        ),
        cats,
    )
    assert updated == 5
    assert (
        conn.execute(
            "SELECT 1 FROM overrides WHERE transaction_id = ?", (konsum_target,)
        ).fetchone()
        is None
    )
    assert (
        conn.execute(
            "SELECT category_source FROM transactions WHERE id = ?", (konsum_target,)
        ).fetchone()[0]
        == "rule"
    )
    assert "direction:" not in shared.read_text(encoding="utf-8").splitlines()[1]
    assert all(
        r.category == categories.EATING_OUT
        for r in query.run(conn, query.Filter()).rows
        if r.description == "KONSUM"
    )

    # 3. Stale rule version is refused without modifying YAML or DB.
    with pytest.raises(settings.SettingsError, match="changed since"):
        settings.apply_transaction_category(
            ctx,
            settings.CategoryChange(
                OWNER,
                konsum_target,
                categories.GIFTS,
                rule_action="update",
                apply_matching=True,
                direction="out",
                rule=seen,
            ),
            cats,
        )

    # 4. Opposite direction in `update` keeps target as manual override while updating matches.
    fresh_entries = rulesfile.read(shared)[1]
    fresh_seen = settings.Seen(shared, 1, fresh_entries[0].version)
    opp = settings.apply_transaction_category(
        ctx,
        settings.CategoryChange(
            OWNER,
            konsum_target,
            categories.GIFTS,
            rule_action="update",
            apply_matching=True,
            direction="in",
            rule=fresh_seen,
        ),
        cats,
    )
    assert opp == 3
    assert (
        conn.execute(
            "SELECT category_source FROM transactions WHERE id = ?", (konsum_target,)
        ).fetchone()[0]
        == "manual"
    )
    assert conn.execute(
        "SELECT 1 FROM overrides WHERE transaction_id = ?", (konsum_target,)
    ).fetchone()
    conn.close()


def test_apply_transaction_category_add_routing_d14_and_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, db_path, shared, personal, cats = _category_change_fixture(tmp_path)
    ctx = settings.RuleContext(conn, db_path, [shared], PEOPLE, NOW)

    # 1. `add` mode on a row matched in personal rules routes new rule to rules.<owner>.yaml.
    personal_row = _row_id(conn, OWNER, "PERSONALSHOP")
    added = settings.apply_transaction_category(
        ctx,
        settings.CategoryChange(
            OWNER,
            personal_row,
            categories.GROCERIES,
            rule_action="add",
            apply_matching=True,
            direction="out",
        ),
        cats,
    )
    assert added == 1
    personal_entries = rulesfile.read(personal)[1]
    assert personal_entries[0].match == r"(?m)^PERSONALSHOP$"
    assert personal_entries[0].category == categories.GROCERIES

    # 2. Single-person setup routes `add` to shared rules.yaml and never creates personal file.
    single_shared = tmp_path / "single" / "rules.yaml"
    single_shared.parent.mkdir()
    single_shared.write_text("rules: []\n", encoding="utf-8")
    single_ctx = settings.RuleContext(
        conn, db_path, [single_shared], {OWNER: [re.compile("PERSONALSHOP", re.IGNORECASE)]}, NOW
    )
    settings.apply_transaction_category(
        single_ctx,
        settings.CategoryChange(
            OWNER, personal_row, categories.GIFTS, rule_action="add", apply_matching=False
        ),
        cats,
    )
    assert not (single_shared.parent / "rules.lukas.yaml").exists()
    assert "PERSONALSHOP" in single_shared.read_text(encoding="utf-8")

    # 3. D14: transfer category on row naming another person is refused in both `add` and `update`.
    anna_row = _row_id(conn, OWNER, "Anna Meier")
    with pytest.raises(settings.SettingsError, match="another person"):
        settings.apply_transaction_category(
            ctx,
            settings.CategoryChange(
                OWNER, anna_row, categories.OWN_TRANSFER, rule_action="add", apply_matching=False
            ),
            cats,
        )
    latest_entries = rulesfile.read(shared)[1]
    with pytest.raises(settings.SettingsError, match="another person"):
        settings.apply_transaction_category(
            ctx,
            settings.CategoryChange(
                OWNER,
                anna_row,
                categories.OWN_TRANSFER,
                rule_action="update",
                apply_matching=False,
                rule=settings.Seen(shared, 1, latest_entries[0].version),
            ),
            cats,
        )

    # 4. Mid-operation failure in `update` rolls back YAML + DB + backup cleanly.
    konsum_target = _row_id(conn, OWNER, "KONSUM", "-45")
    before_yaml = shared.read_text(encoding="utf-8")
    before_backups = list((db_path.parent / "backups").iterdir())

    def boom(*_: object, **__: object) -> int:
        msg = "simulated failure"
        raise sqlite3.OperationalError(msg)

    monkeypatch.setattr(settings, "_reapply_for_owners", boom)
    with pytest.raises(sqlite3.OperationalError, match="simulated failure"):
        settings.apply_transaction_category(
            ctx,
            settings.CategoryChange(
                OWNER,
                konsum_target,
                categories.RENT,
                rule_action="update",
                apply_matching=True,
                direction="out",
                rule=settings.Seen(shared, 1, latest_entries[0].version),
            ),
            cats,
        )
    monkeypatch.undo()
    assert shared.read_text(encoding="utf-8") == before_yaml
    assert list((db_path.parent / "backups").iterdir()) == before_backups
    conn.close()
