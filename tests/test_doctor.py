"""`scrooge doctor` as a service: each check, without the command line."""

import io
import re
import sqlite3
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import categories, classification, doctor, importing, migratefiles, staging
from scrooge.doctor import Check
from scrooge.models import CashBalance
from scrooge.storage import db
from tests.storage.helpers import batch, statement, trade

NOW = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
TODAY = NOW.date()


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "scrooge.db"
    db.create(path, NOW)
    return path


@pytest.fixture
def setup(tmp_path: Path) -> importing.Setup:
    rules = tmp_path / "rules.yaml"
    rules.write_text("rules:\n  - {match: 'BAKERY', category: Groceries}\n", encoding="utf-8")
    people: dict[str, list[re.Pattern[str]]] = {"Lukas": [], "Anna": []}
    return importing.Setup([rules], tmp_path / "instruments.yaml", people, {})


def by_name(checks: tuple[Check, ...]) -> dict[str, Check]:
    return {check.name: check for check in checks}


def change(database: Path, *statements: str) -> None:
    conn = db.connect(database)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        for statement in statements:
            conn.execute(statement)
    finally:
        conn.close()


def test_a_new_database_and_its_rules_are_fine(database: Path, setup: importing.Setup) -> None:
    checks = doctor.examine(database, setup, TODAY, ["EUR"])
    assert checks == (
        Check("schema", f"version {db.latest()}, the one this code expects"),
        Check("integrity", "no damage found"),
        Check("rules", "1 rule in 1 file"),
        Check("originals", "the file of each of 0 statements is kept"),
        Check("prices", "a close or a rate of the last week for all that is held"),
    )
    assert doctor.problems(checks) == 0


def test_a_database_at_an_older_schema_is_not_migrated_and_says_so(
    database: Path, setup: importing.Setup
) -> None:
    latest = db.latest()
    change(database, f"DELETE FROM schema_version WHERE version = {latest}")  # noqa: S608  # a number
    before = database.read_bytes()
    checks = by_name(doctor.examine(database, setup, TODAY))
    assert checks["schema"].problems == (f"version {latest - 1}: this code brings it to {latest}",)
    assert "after a copy in backups/" in checks["schema"].advice
    # What reads today's tables is not looked at; the file is left exactly as it was.
    skipped = f"not looked at: they read schema version {latest}"
    assert (checks["originals"].said, checks["prices"].said) == (skipped, skipped)
    assert checks["integrity"].problems == ()
    assert database.read_bytes() == before


def test_a_database_newer_than_the_code_or_no_database_of_ours_is_a_problem(
    database: Path, setup: importing.Setup, tmp_path: Path
) -> None:
    newer = db.latest() + 1
    change(database, f"INSERT INTO schema_version VALUES ({newer}, 'later')")  # noqa: S608  # a number
    (schema, *_) = doctor.examine(database, setup, TODAY)
    assert schema == Check(
        "schema",
        "newer than this code",
        (f"version {newer}: this code knows up to {db.latest()}",),
        "Update scrooge.",
    )
    other = tmp_path / "other.db"
    sqlite3.connect(other).close()
    (schema, *_) = doctor.examine(other, setup, TODAY)
    assert schema.problems == ("this is no scrooge database: it has no schema version",)


def test_a_file_that_is_no_database_cannot_be_read(tmp_path: Path, setup: importing.Setup) -> None:
    path = tmp_path / "scrooge.db"
    path.write_text("not a database, only text long enough to look like a header" * 20)
    found, rules = doctor.examine(path, setup, TODAY)
    assert (found.name, found.said) == ("database", "cannot be read")
    assert found.problems == (f"{path}: file is not a database",)
    assert rules.name == "rules"


def test_a_row_that_refers_to_a_missing_row_is_damage(
    database: Path, setup: importing.Setup
) -> None:
    change(
        database,
        "INSERT INTO accounts (owner_id, name, kind, currency) "
        "VALUES (9, 'X', 'broker_securities', NULL)",
    )
    integrity = by_name(doctor.examine(database, setup, TODAY))["integrity"]
    assert integrity.said == "the database is damaged"
    assert integrity.problems == ("a row of accounts refers to a missing row of owners",)


def test_every_problem_of_every_file_an_import_reads_is_listed(
    database: Path, setup: importing.Setup, tmp_path: Path
) -> None:
    shared = Path(setup.rules[0])
    shared.write_text("rules:\n  - {match: '(', category: Groceries}\n", encoding="utf-8")
    (tmp_path / "rules.anna.yaml").write_text(
        "rules:\n  - {match: 'x', category: Vacanze}\n  - {match: 'y', category: Holidays}\n",
        encoding="utf-8",
    )
    (tmp_path / "categories.yaml").write_text("categories: [\n", encoding="utf-8")
    setup.instruments.write_text("instruments:\n  WIDG: {tab: Shares}\n", encoding="utf-8")
    gone = tmp_path / "gone.yaml"
    wrong = importing.Setup(
        [shared, gone], setup.instruments, setup.people, {}, unmatched="nothing_like_it"
    )
    rules = by_name(doctor.examine(database, wrong, TODAY))["rules"]
    assert rules.said == "an import would be refused"
    assert rules.problems == (
        f"no rules file at {gone}",
        (
            f"{tmp_path / 'categories.yaml'}: line 2: expected the node content, but found "
            "'<stream end>'"
        ),
        f"{tmp_path / 'rules.anna.yaml'} rule 1: unknown category 'Vacanze'",
        f"{tmp_path / 'rules.anna.yaml'} rule 2: unknown category 'Holidays'",
        f"{shared} rule 1: missing ), unterminated subpattern at position 0",
        "unmatched: 'nothing_like_it' is no category",
        f"{setup.instruments}: WIDG: unknown tab 'Shares'",
    )
    assert rules.advice == ""


def test_the_rules_count_each_file_once_and_the_categories_added(
    database: Path, setup: importing.Setup, tmp_path: Path
) -> None:
    (tmp_path / "rules.lukas.yaml").write_text(
        "rules:\n  - {match: 'ANNA', category: Gifts}\n  - {match: 'BOOKS', category: Books}\n",
        encoding="utf-8",
    )
    (tmp_path / "categories.yaml").write_text(
        "categories:\n  expenses:\n    Leisure: [Books]\n", encoding="utf-8"
    )
    rules = by_name(doctor.examine(database, setup, TODAY))["rules"]
    assert rules == Check("rules", "3 rules in 2 files, 1 category added")


def test_doctor_skips_unpriced_instruments_and_handles_bad_instruments_yaml(
    database: Path, setup: importing.Setup
) -> None:
    conn = db.connect(database)
    try:
        bought = trade("0", "ACME.RTS", "100", date=date(2026, 9, 15), asset_tab="Stocks")
        balance = CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))
        staging.stage(conn, batch(statement("ibkr", [bought], [balance])), NOW)
        staging.commit(conn, owner="Lukas", now=NOW)
    finally:
        conn.close()

    # Without unpriced: true, ACME.RTS is flagged as stale.
    before = by_name(doctor.examine(database, setup, TODAY))["prices"]
    assert any("ACME.RTS" in problem for problem in before.problems)

    # With unpriced: true in instruments.yaml, ACME.RTS is skipped cleanly.
    setup.instruments.write_text("instruments:\n  ACME.RTS: {unpriced: true}\n", encoding="utf-8")
    after = by_name(doctor.examine(database, setup, TODAY))["prices"]
    assert not any("ACME.RTS" in problem for problem in after.problems)

    # Malformed instruments.yaml still reports under 'rules' without crashing '_prices'.
    setup.instruments.write_text("instruments: [\n", encoding="utf-8")
    broken = by_name(doctor.examine(database, setup, TODAY))
    assert broken["rules"].problems
    assert any("ACME.RTS" in problem for problem in broken["prices"].problems)


def test_examine_without_setup_reports_rules_not_configured(database: Path) -> None:
    checks = doctor.examine(database, None, TODAY, ["EUR"])
    assert checks == (
        Check("schema", f"version {db.latest()}, the one this code expects"),
        Check("integrity", "no damage found"),
        Check("rules", "not configured"),
        Check("originals", "the file of each of 0 statements is kept"),
        Check("prices", "a close or a rate of the last week for all that is held"),
    )
    assert doctor.problems(checks) == 0


def test_doctor_advises_migrate_files_for_legacy_leaves_and_passes_after_migration(
    database: Path, tmp_path: Path
) -> None:
    config = tmp_path / "scrooge.yaml"
    config.write_text(
        f"database: {database}\nowner: Lukas\nunmatched: Investments\n", encoding="utf-8"
    )
    cats = tmp_path / "categories.yaml"
    cats.write_text("categories:\n  uscite:\n    Investimenti: [Crypto]\n", encoding="utf-8")
    shared = tmp_path / "rules.yaml"
    shared.write_text(
        "rules:\n"
        "  - {match: 'ACME BROKER', category: Investments}\n"
        "  - {match: 'RAILWAY', category: Trains}\n"
        "  - {match: 'CITY BUS', category: Local transport}\n"
        "  - {match: 'BARBERSHOP', category: Barber}\n"
        "  - {match: 'TELECOM', category: SIM}\n"
        "  - {match: 'METAL PLAN', category: Revolut Metal}\n",
        encoding="utf-8",
    )
    people: dict[str, list[re.Pattern[str]]] = {"Lukas": []}
    legacy_setup = importing.Setup(
        [shared], tmp_path / "instruments.yaml", people, {}, unmatched="investments"
    )

    before = by_name(doctor.examine(database, legacy_setup, TODAY))["rules"]
    assert before.said == "an import would be refused"
    assert before.advice == "Run 'scrooge migrate-files --write' to rewrite retired category names."
    assert len(before.problems) == 7

    # Also advises when only unmatched references a retired/renamed leaf.
    clean_rules = tmp_path / "clean.yaml"
    clean_rules.write_text("rules:\n  - {match: 'BAKERY', category: Groceries}\n", encoding="utf-8")
    unmatched_only = importing.Setup(
        [clean_rules], tmp_path / "instruments.yaml", people, {}, unmatched="investments"
    )
    unmatched_check = by_name(doctor.examine(database, unmatched_only, TODAY))["rules"]
    assert unmatched_check.problems == ("unmatched: 'investments' is no category",)
    assert (
        unmatched_check.advice
        == "Run 'scrooge migrate-files --write' to rewrite retired category names."
    )

    # Migrating clears every problem.
    found = migratefiles.files([shared], people, config)
    assert migratefiles.run(found, io.StringIO(), apply=True) == 0
    migrated_setup = importing.Setup(
        [shared], tmp_path / "instruments.yaml", people, {}, unmatched="securities"
    )
    assert doctor.problems(doctor.examine(database, migrated_setup, TODAY)) == 0


def test_has_legacy_leaf_handles_missing_malformed_and_non_legacy_files(tmp_path: Path) -> None:
    missing = tmp_path / "missing.yaml"
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("rules: [\n", encoding="utf-8")
    bad_shape = tmp_path / "shape.yaml"
    bad_shape.write_text("rules: not-a-list\n", encoding="utf-8")
    weird_entries = tmp_path / "weird.yaml"
    weird_entries.write_text(
        "rules:\n  - just-text\n  - {match: 'X'}\n  - {match: 'Y', category: Holidays}\n",
        encoding="utf-8",
    )
    legacy = tmp_path / "legacy.yaml"
    legacy.write_text("rules:\n  - {match: 'Z', category: Trains}\n", encoding="utf-8")

    assert not classification.has_legacy_leaf(
        [missing, bad_yaml, bad_shape, weird_entries], categories.ALL
    )
    assert classification.has_legacy_leaf([missing, legacy], categories.ALL)
