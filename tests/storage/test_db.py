import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import categories, staging
from scrooge.models import CashBalance, Kind, Transaction
from scrooge.storage import db, pairs, store
from scrooge.storage.ids import transaction_ids
from tests.storage.conftest import NOW
from tests.storage.helpers import CLOSED_AT, OWNER, batch, dump, migros, statement, txn

_EVERY = db.migrations  # every migration, whatever a test puts in its place


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row["name"] for row in rows}


def _migrate_up_to(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch, last: int
) -> list[int]:
    """Migrate as the code whose newest migration is `last` did: no later one ever runs.

    A migration's test stays as it was written when migrations are added after it.
    """
    monkeypatch.setattr(db, "migrations", lambda: [m for m in _EVERY() if m[0] <= last])
    return db.migrate(conn, NOW)


def test_a_new_database_gets_the_whole_schema(conn: sqlite3.Connection) -> None:
    assert {"owners", "accounts", "transactions", "trades", "balances", "prices"} <= _tables(conn)
    assert conn.execute("SELECT version, applied_at FROM schema_version").fetchall()[0][:] == (
        1,
        "2026-10-06T12:00:00+00:00",
    )


def test_migrating_again_changes_nothing(conn: sqlite3.Connection) -> None:
    assert db.migrate(conn, NOW) == []
    applied = conn.execute("SELECT count(*) FROM schema_version").fetchone()[0]
    assert applied == len(db.migrations())


def test_no_column_can_hold_a_float(conn: sqlite3.Connection) -> None:
    for table in _tables(conn):
        strict = conn.execute("SELECT strict FROM pragma_table_list(?)", (table,)).fetchone()[0]
        assert strict == 1, table
        columns = conn.execute("SELECT name, type FROM pragma_table_info(?)", (table,))
        for column in columns.fetchall():
            # a logo is an image, kept as the bytes it came as
            kinds = {"INTEGER", "TEXT"}
            if (table, column["name"]) == ("logos", "image"):
                kinds = {*kinds, "BLOB"}
            assert column["type"] in kinds, (table, column["name"])


def test_foreign_keys_are_enforced(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        conn.execute(
            "INSERT INTO accounts (owner_id, name, kind, currency) VALUES (9, 'x', 'bank', 'CHF')"
        )


def test_dates_must_be_real_iso_dates(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO owners (id, name) VALUES (1, 'A')")
    for bad in ("2026-09-31", "30.09.2026"):
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            conn.execute(
                "INSERT INTO statement_files (owner_id, source, filename, sha256, period_start, "
                "period_end, reconciled, imported_at) VALUES (1, 'x', 'f', 's', ?, '2026-10-01', "
                "'yes', 'x')",
                (bad,),
            )


def test_a_failing_migration_leaves_nothing_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    broken = [(1, "CREATE TABLE a (x INTEGER) STRICT;\nCREATE TABLE a (x INTEGER) STRICT;")]
    monkeypatch.setattr(db, "migrations", lambda: broken)
    conn = db.connect(":memory:")
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        db.migrate(conn, NOW)
    assert _tables(conn) == {"schema_version"}
    assert conn.execute("SELECT count(*) FROM schema_version").fetchone()[0] == 0


def test_a_database_from_newer_code_is_refused(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO schema_version VALUES (99, 'x')")
    with pytest.raises(db.MigrationError, match="version 99"):
        db.migrate(conn, NOW)


@pytest.mark.parametrize("name", ["first.sql", "fix.py"])
def test_a_misnamed_migration_file_is_an_error(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    class Entry:
        def __init__(self, name: str) -> None:
            self.name = name

    class Folder:
        def iterdir(self) -> list[Entry]:
            return [Entry("__init__.py"), Entry("__pycache__"), Entry("notes.txt"), Entry(name)]

    monkeypatch.setattr("importlib.resources.files", lambda package: Folder())
    with pytest.raises(db.MigrationError, match=f"NNNN_description.{name.rpartition('.')[2]}"):
        db.migrations()


def test_a_python_migration_runs_in_its_own_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    def add_owner(conn: sqlite3.Connection) -> None:
        conn.execute("INSERT INTO a VALUES ('A')")

    def failing(conn: sqlite3.Connection) -> None:
        conn.execute("INSERT INTO a VALUES ('B')")
        raise db.MigrationError("stop")

    steps: list[tuple[int, db.Migration]] = [
        (1, "CREATE TABLE a (name TEXT) STRICT;"),
        (2, add_owner),
        (3, failing),
    ]
    monkeypatch.setattr(db, "migrations", lambda: steps)
    conn = db.connect(":memory:")
    with pytest.raises(db.MigrationError, match="stop"):
        db.migrate(conn, NOW)
    assert [row[0] for row in conn.execute("SELECT name FROM a")] == ["A"]
    assert db.version(conn) == 2


_PARENT_AND_CHILD = """
CREATE TABLE parent (id INTEGER PRIMARY KEY, side TEXT NOT NULL CHECK (side IN ('a'))) STRICT;
CREATE TABLE child (parent_id INTEGER REFERENCES parent (id)) STRICT;
INSERT INTO parent VALUES (1, 'a');
INSERT INTO child VALUES (1);
"""


def _rebuild_parent(conn: sqlite3.Connection, *, keep: bool = True) -> None:
    """Build `parent` again with another CHECK, as a table others refer to is changed."""
    conn.execute("CREATE TABLE new (id INTEGER PRIMARY KEY, side TEXT NOT NULL) STRICT")
    if keep:
        conn.execute("INSERT INTO new SELECT id, 'b' FROM parent")
    conn.execute("DROP TABLE parent")
    conn.execute("ALTER TABLE new RENAME TO parent")


def test_a_rebuild_runs_with_foreign_keys_off_and_turns_them_back_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    steps: list[tuple[int, db.Migration]] = [
        (1, _PARENT_AND_CHILD),
        (2, db.Rebuild(_rebuild_parent)),
    ]
    monkeypatch.setattr(db, "migrations", lambda: steps)
    conn = db.connect(":memory:")
    assert db.migrate(conn, NOW) == [1, 2]
    assert conn.execute("SELECT side FROM parent").fetchone()[0] == "b"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        conn.execute("INSERT INTO child VALUES (9)")


def test_a_rebuild_that_breaks_a_reference_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def losing(conn: sqlite3.Connection) -> None:
        _rebuild_parent(conn, keep=False)

    steps: list[tuple[int, db.Migration]] = [(1, _PARENT_AND_CHILD), (2, db.Rebuild(losing))]
    monkeypatch.setattr(db, "migrations", lambda: steps)
    conn = sqlite3.connect(":memory:", isolation_level=None)  # foreign keys left off
    with pytest.raises(db.MigrationError, match="rows of child without their parent"):
        db.migrate(conn, NOW)
    assert conn.execute("SELECT side FROM parent").fetchone()[0] == "a"
    assert db.version(conn) == 1
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 0  # as it was


def test_a_transaction_is_all_or_nothing(conn: sqlite3.Connection) -> None:
    def failing() -> None:
        with db.transaction(conn):
            conn.execute("INSERT INTO owners (name) VALUES ('A')")
            raise RuntimeError

    with pytest.raises(RuntimeError):
        failing()
    assert conn.execute("SELECT count(*) FROM owners").fetchone()[0] == 0
    with db.transaction(conn):
        conn.execute("INSERT INTO owners (name) VALUES ('A')")
    assert conn.execute("SELECT count(*) FROM owners").fetchone()[0] == 1


def test_timestamps_must_carry_a_timezone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        db.timestamp(datetime(2026, 10, 6, 12, 0))  # noqa: DTZ001  # the naive value under test


def test_backup_copies_the_database(conn: sqlite3.Connection, tmp_path: Path) -> None:
    conn.execute("INSERT INTO owners (name) VALUES ('A')")
    target = tmp_path / "backups" / "copy.db"
    db.backup(conn, target)
    copy = db.connect(target)
    assert copy.execute("SELECT name FROM owners").fetchone()[0] == "A"
    copy.close()


def test_the_schema_version_can_be_read_without_changing_anything(
    conn: sqlite3.Connection,
) -> None:
    assert db.latest() == db.migrations()[-1][0]  # numbers may skip: other branches take some
    assert db.version(conn) == db.latest()
    empty = db.connect(":memory:")
    assert db.version(empty) == 0  # no migration has run on it
    assert _tables(empty) == set()
    empty.close()


def test_a_snapshot_is_the_whole_database_in_one_file_that_stays_one(tmp_path: Path) -> None:
    # In WAL mode a database is three files, and cannot be read where nothing can be written.
    live = db.connect(tmp_path / "live.db")
    assert live.execute("PRAGMA journal_mode = WAL").fetchone()[0] == "wal"
    db.migrate(live, NOW)
    live.execute("INSERT INTO owners (name) VALUES ('A')")
    folder = tmp_path / "copy"
    folder.mkdir()
    db.snapshot(live, folder / "scrooge.db")
    live.close()
    assert [file.name for file in folder.iterdir()] == ["scrooge.db"]
    with db.reading(folder / "scrooge.db") as copy:
        assert copy.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert copy.execute("SELECT name FROM owners").fetchone()[0] == "A"
        assert db.version(copy) == db.latest()
    assert [file.name for file in folder.iterdir()] == ["scrooge.db"]


def test_create_makes_a_database_with_the_whole_schema_and_its_folder(tmp_path: Path) -> None:
    path = tmp_path / "new" / "scrooge.db"
    db.create(path, NOW)
    with db.reading(path) as conn:
        assert db.version(conn) == db.latest()
        assert conn.execute("SELECT count(*) FROM owners").fetchone()[0] == 0


def test_create_never_touches_a_database_that_is_there(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    path.write_bytes(b"what was there")
    with pytest.raises(FileExistsError):
        db.create(path, NOW)
    assert path.read_bytes() == b"what was there"


def test_a_reading_connection_cannot_change_the_database(tmp_path: Path) -> None:
    path = tmp_path / "with space" / "scrooge.db"
    path.parent.mkdir()
    writer = db.connect(path)
    db.migrate(writer, NOW)
    writer.close()
    with db.reading(path) as conn:
        assert conn.execute("SELECT count(*) FROM owners").fetchone()[0] == 0
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("INSERT INTO owners (name) VALUES ('Lukas')")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        conn.execute("SELECT 1")


def test_migration_0003_commits_the_statements_of_committed_months(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 2) == [1, 2]

    conn.execute("INSERT INTO owners (id, name) VALUES (1, 'A')")
    conn.execute("INSERT INTO currencies VALUES ('CHF', 2)")
    conn.execute(
        "INSERT INTO accounts (id, owner_id, name, kind, currency, source) "
        "VALUES (1, 1, 'Migros', 'bank', 'CHF', 'migros')"
    )
    conn.executescript(
        """
        INSERT INTO months VALUES (1, '2026-08-01', 'committed', '2026-09-02T08:00:00+00:00');
        INSERT INTO months VALUES (1, '2026-09-01', 'committed', '2026-10-02T08:00:00+00:00');
        INSERT INTO months VALUES (1, '2026-10-01', 'open', NULL);
        INSERT INTO source_waivers VALUES (1, '2026-10-01', 'revolut', '');
        INSERT INTO statement_files (id, owner_id, source, filename, sha256, period_start,
            period_end, reconciled, imported_at) VALUES
            (1, 1, 'migros', 'august', 'a', '2026-08-01', '2026-08-31', 'yes', 'x'),
            (2, 1, 'migros', 'both', 'b', '2026-08-15', '2026-09-30', 'yes', 'x'),
            (3, 1, 'migros', 'open', 'c', '2026-10-01', '2026-10-31', 'yes', 'x'),
            (4, 1, 'migros', 'across', 'd', '2026-09-20', '2026-10-10', 'yes', 'x');
        INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency,
            description, kind, statement_file_id) VALUES
            ('t1', 1, '2026-08-05', '2026-08-05', -1000000000, 'CHF', 'x', 'expense', 1),
            ('t3', 1, '2026-10-05', '2026-10-05', -2000000000, 'CHF', 'y', 'expense', 3);
        INSERT INTO balances VALUES (1, '2026-09-30', 5, 'statement', 2);
        """
    )

    assert _migrate_up_to(conn, monkeypatch, 3) == [3]
    stored = conn.execute("SELECT filename, committed_at FROM statement_files ORDER BY id")
    assert [tuple(row) for row in stored] == [
        ("august", "2026-09-02T08:00:00+00:00"),
        ("both", "2026-10-02T08:00:00+00:00"),  # the latest commit of the months it covers
        ("open", None),  # October is open: staged
        ("across", None),  # touches it
    ]
    linked = conn.execute("SELECT statement_file_id FROM statement_accounts ORDER BY 1")
    assert [row[0] for row in linked] == [1, 2, 3]  # the accounts the files fed
    visible = conn.execute("SELECT id FROM committed_transactions")
    assert [row[0] for row in visible] == ["t1"]
    assert _tables(conn).isdisjoint({"months", "source_waivers"})
    conn.close()


def test_migration_0004_gives_the_restaurants_category_the_name_of_its_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 3) == [1, 2, 3]

    conn.executescript(
        """
        INSERT INTO categories (id, name, parent_id, side) VALUES
            (1, 'Ristoranti e bar', NULL, 'uscite'),
            (2, 'Ristoranti', 1, 'uscite'),
            (3, 'Viaggi e svago', NULL, 'uscite'),
            (4, 'Ristoranti', 3, 'uscite');
        INSERT INTO overrides VALUES ('t1', 2, NULL, '', 'x');
        """
    )

    assert _migrate_up_to(conn, monkeypatch, 4) == [4]
    names = conn.execute("SELECT id, name FROM categories ORDER BY id")
    assert [tuple(row) for row in names] == [
        (1, "Ristoranti e bar"),
        (2, "Ristoranti e bar"),  # same row: what pointed to it follows
        (3, "Viaggi e svago"),
        (4, "Ristoranti"),  # only the one under its own group
    ]
    conn.close()


TWICE = "Caff\u00c3\u00a8 \u00c3\u0096lberg"  # Caffè Ölberg, as Revolut's export spells it
LOOKS_IT = "Konsum \u00e0\u0080\u0080"  # but is no UTF-8 read as Latin-1


def _revolut_rows() -> list[Transaction]:
    fields = {"account": "Revolut EUR", "currency": "EUR", "source_file": "revolut.tsv"}
    return [
        txn("-4.5", description=TWICE, counterparty=TWICE, source_ref="1", **fields),
        txn("-4.5", description=TWICE, counterparty=TWICE, source_ref="2", **fields),  # alike
        txn("-3", description=LOOKS_IT, counterparty="Konsum", source_ref="3", **fields),
    ]


def _staged_before_0005(monkeypatch: pytest.MonkeyPatch) -> sqlite3.Connection:
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 4) == [1, 2, 3, 4]
    monkeypatch.undo()
    # pairing is of the schema of today (migration 0007) and nothing here is paired
    monkeypatch.setattr(pairs, "mark", lambda conn: 0)
    # the categories are found by their key since 0011: it is there while today's code stages
    conn.execute("ALTER TABLE categories ADD COLUMN key TEXT NOT NULL DEFAULT ''")
    # and it looks for closed accounts (0013): none is
    conn.execute("ALTER TABLE accounts ADD COLUMN closed_on TEXT")
    # and holdings reads position_effect on trades (0016): empty here
    conn.execute("ALTER TABLE trades ADD COLUMN position_effect TEXT NOT NULL DEFAULT ''")
    # and it names the sides in English (0012): the CHECK of then waits while it stages
    conn.execute("PRAGMA ignore_check_constraints = ON")
    rows = _revolut_rows()
    revolut = statement(
        "revolut", rows, [CashBalance("Revolut EUR", "EUR", Decimal(20), Decimal(8))]
    )
    staging.stage(conn, batch(revolut, migros("100", "-1", description=TWICE)), CLOSED_AT)
    conn.execute(
        "UPDATE categories SET side = CASE side WHEN 'expenses' THEN 'uscite' "
        "WHEN 'income' THEN 'entrate' ELSE side END"
    )
    conn.execute("PRAGMA ignore_check_constraints = OFF")
    conn.execute("ALTER TABLE categories DROP COLUMN key")
    conn.execute("ALTER TABLE accounts DROP COLUMN closed_on")
    conn.execute("ALTER TABLE trades DROP COLUMN position_effect")
    monkeypatch.undo()
    return conn


def test_migration_0005_reads_revolut_accents_as_the_extractor_now_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = _staged_before_0005(monkeypatch)
    before = transaction_ids(OWNER, [("revolut", row) for row in _revolut_rows()])
    conn.execute("INSERT INTO overrides VALUES (?, NULL, 'expense', '', 'x')", (before[1],))

    assert _migrate_up_to(conn, monkeypatch, 5) == [5]
    meant = [
        replace(row, description="Caffè Ölberg", counterparty="Caffè Ölberg")
        if row.description == TWICE
        else row
        for row in _revolut_rows()
    ]
    after = transaction_ids(OWNER, [("revolut", row) for row in meant])
    assert after[2] == before[2]  # nothing to repair
    stored = conn.execute(
        "SELECT id, description, counterparty FROM transactions WHERE account_id = "
        "(SELECT id FROM accounts WHERE name = 'Revolut EUR') ORDER BY source_ref"
    )
    assert [tuple(row) for row in stored] == [
        (after[0], "Caffè Ölberg", "Caffè Ölberg"),
        (after[1], "Caffè Ölberg", "Caffè Ölberg"),
        (after[2], LOOKS_IT, "Konsum"),
    ]
    moved = conn.execute("SELECT transaction_id FROM overrides").fetchall()
    assert [row[0] for row in moved] == [after[1]]
    other = conn.execute("SELECT description FROM transactions WHERE description = ?", (TWICE,))
    assert len(other.fetchall()) == 1  # Migros's own text is not Revolut's to repair
    conn.close()


def test_migration_0005_stops_at_a_row_whose_id_does_not_follow_from_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = _staged_before_0005(monkeypatch)
    first = transaction_ids(OWNER, [("revolut", _revolut_rows()[0])])[0]
    conn.execute("UPDATE transactions SET id = 'typed' WHERE id = ?", (first,))
    was = dump(conn)
    with pytest.raises(db.MigrationError, match="transaction typed: its id does not follow"):
        _migrate_up_to(conn, monkeypatch, 5)
    assert dump(conn) == was
    assert db.version(conn) == 4
    conn.close()


def test_migration_0007_marks_nothing_as_made_by_pairing(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 6) == [1, 2, 3, 4, 5, 6]
    conn.executescript(
        """
        INSERT INTO owners (id, name) VALUES (1, 'Lukas'), (2, 'Anna');
        INSERT INTO currencies (code, decimals) VALUES ('EUR', 2);
        INSERT INTO accounts (id, owner_id, name, kind, currency, source)
            VALUES (1, 1, 'Revolut EUR', 'bank', 'EUR', 'revolut');
        INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency,
                                  description, kind, counterparty_owner_id)
            VALUES ('t1', 1, '2026-09-07', '2026-09-07', -1000000000, 'EUR', 'x', 'expense', 2);
        """
    )
    assert _migrate_up_to(conn, monkeypatch, 7) == [7]
    row = conn.execute("SELECT counterparty_owner_id, counterparty_paired FROM transactions")
    assert tuple(row.fetchone()) == (2, 0)  # a mark made before is kept as the statement's own
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE transactions SET counterparty_paired = 2")
    conn.close()


def test_migration_0008_takes_stored_closes_as_asked_for_as_the_old_rule_did(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 7) == [1, 2, 3, 4, 5, 6, 7]
    monkeypatch.undo()
    conn.executescript(
        """
        INSERT INTO currencies VALUES ('CHF', 2);
        INSERT INTO currencies VALUES ('USD', 2);
        INSERT INTO instruments (id, symbol, type, currency) VALUES (1, 'WIDG', 'etf', 'USD');
        INSERT INTO prices VALUES (1, '2026-09-30', '55', 'fetched:fake', 'x');
        INSERT INTO prices VALUES (1, '2026-09-28', '54', 'fetched:fake', 'x');
        INSERT INTO prices VALUES (1, '2026-09-01', '50', 'manual', NULL);
        INSERT INTO fx_rates VALUES ('2026-09-29', 'USD', '0.8', 'fetched:fake', 'x');
        INSERT INTO fx_rates VALUES ('2026-09-05', 'USD', '0.8', 'manual', NULL);
        """
    )
    assert _migrate_up_to(conn, monkeypatch, 8) == [8]
    stored = conn.execute("SELECT series, source, first_day FROM asked_from ORDER BY 1")
    assert [tuple(row) for row in stored] == [
        ("close:1", "fetched:fake", "2026-09-08"),  # 20 days before the first close
        ("rate:USD", "fetched:fake", "2026-09-09"),
    ]
    conn.close()


def test_migration_0009_moves_printed_rates_to_their_statement_and_drops_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 8) == [1, 2, 3, 4, 5, 6, 7, 8]
    conn.execute("INSERT INTO owners (id, name) VALUES (1, 'A')")
    conn.execute("INSERT OR IGNORE INTO currencies (code, decimals) VALUES ('USD', 2)")
    for source, name, end in (("ibkr", "i", "2026-09-30"), ("migros", "m", "2026-09-30")):
        conn.execute(
            "INSERT INTO statement_files (owner_id, source, filename, sha256, period_start, "
            "period_end, reconciled, imported_at) VALUES (1, ?, ?, ?, '2026-09-01', ?, 'yes', 'x')",
            (source, name, name, end),
        )
    conn.execute("INSERT INTO instruments (symbol, type, currency) VALUES ('WIDG', 'stock', 'USD')")
    for day, source, rate in (
        ("2026-09-30", "statement", "0.8"),
        ("2026-10-31", "statement", "0.9"),  # of a statement discarded: nothing has it
        ("2026-09-30", "fetched:x", "0.7"),
    ):
        conn.execute("INSERT INTO fx_rates VALUES (?, 'USD', ?, ?, NULL)", (day, rate, source))
    for source in ("statement", "manual"):
        conn.execute("INSERT INTO prices VALUES (1, '2026-09-30', '50', ?, NULL)", (source,))

    assert _migrate_up_to(conn, monkeypatch, 9) == [9]
    kept = conn.execute(
        "SELECT f.source, r.currency, r.date, r.rate_to_chf FROM statement_rates r "
        "JOIN statement_files f ON f.id = r.statement_file_id"
    ).fetchall()
    assert [tuple(row) for row in kept] == [("ibkr", "USD", "2026-09-30", "0.8")]
    left = conn.execute("SELECT source FROM fx_rates").fetchall()
    assert [row[0] for row in left] == ["fetched:x"]
    assert [row[0] for row in conn.execute("SELECT source FROM prices")] == ["manual"]
    conn.execute("DELETE FROM statement_files WHERE source = 'ibkr'")
    assert conn.execute("SELECT count(*) FROM statement_rates").fetchone()[0] == 0
    conn.close()


# Historical pre-0010 expense taxonomy migrated by 0010_english_categories.sql and
# 0011_category_keys.py (frozen here so migration tests stay true to those migrations).
_PRE_0010_EXPENSE_GROUPS: dict[str, tuple[str, ...]] = {
    categories.GROUP_HOME: (categories.RENT, categories.UTILITIES, categories.HOUSEHOLD),
    categories.GROUP_HEALTH: (categories.HEALTH_INSURANCE, categories.DENTIST, categories.DOCTOR),
    categories.GROUP_FOOD: (categories.GROCERIES,),
    categories.GROUP_EATING_OUT: (categories.EATING_OUT,),
    categories.GROUP_TRANSPORT: (
        categories.TRAINS,
        categories.FUEL,
        categories.LOCAL_TRANSPORT,
        categories.FLIGHTS,
        categories.PARKING,
    ),
    categories.GROUP_PHONE: (categories.SIM,),
    categories.GROUP_SUBSCRIPTIONS: (categories.DIGITAL_SUBSCRIPTIONS, categories.REVOLUT_METAL),
    categories.GROUP_PERSONAL_CARE: (categories.BARBER,),
    categories.GROUP_CLOTHING: (categories.CLOTHES,),
    categories.GROUP_SHOPPING: (categories.ELECTRONICS, categories.OTHER_SHOPPING),
    categories.GROUP_TRAVEL_LEISURE: (
        categories.ACCOMMODATION,
        categories.ACTIVITIES,
        categories.SPORT,
    ),
    categories.GROUP_EDUCATION: (categories.LANGUAGE_LESSONS, categories.BOOKS),
    categories.GROUP_GIFTS: (categories.GIFTS, categories.DONATIONS),
    categories.GROUP_TAXES: (categories.TAXES, categories.PAPERWORK),
    categories.GROUP_BANKING: (categories.FEES, categories.WITHHOLDING_TAX),
    categories.GROUP_INVESTMENTS: (categories.TRADING, categories.INVESTMENTS),
    categories.UNSORTED: (categories.UNSORTED,),
}


# Historical pre-0010 labels/keys frozen for 0010 and 0011 migration tests.
_PRE_0010_LABELS_IT = {
    **categories.LABELS_IT,
    categories.GROUP_BANKING: "Banca e broker",
    categories.INVESTMENTS: "Investimenti",
}
_PRE_0010_LABELS_EN = {
    **categories.LABELS_EN,
    categories.INVESTMENTS: "Investments",
}
_PRE_0020_KEYS = {categories.INVESTMENTS: "investments"}


def test_migration_0010_gives_the_taxonomy_its_english_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 9) == list(range(1, 10))
    monkeypatch.undo()
    italian, english = _PRE_0010_LABELS_IT, _PRE_0010_LABELS_EN
    insert = "INSERT INTO categories (name, parent_id, side) VALUES (?, ?, ?)"
    expected: list[tuple[str, str, str | None]] = []

    def add(key: str, side: str, parent: int | None = None, group: str | None = None) -> int:
        expected.append((side, english[key], group and english[group]))
        row = conn.execute(insert, (italian[key], parent, side)).lastrowid
        assert row is not None
        return row

    groups = {group: add(group, "uscite") for group in _PRE_0010_EXPENSE_GROUPS}
    for group, leaves in _PRE_0010_EXPENSE_GROUPS.items():
        for leaf in leaves:
            add(leaf, "uscite", groups[group], group)
    pre_0017_income = tuple(
        name for name in categories.INCOME_LEAVES if name != categories.STOCK_VESTING
    )
    for side, names in (("entrate", pre_0017_income), ("transfer", categories.TRANSFERS)):
        for name in names:
            add(name, side)
    # added by hand: under a group of the taxonomy, and a name of the taxonomy under one's own
    conn.execute(insert, ("Spedizioni", groups[categories.GROUP_TRANSPORT], "uscite"))
    own = conn.execute(insert, ("Prestiti", None, "uscite")).lastrowid
    conn.execute(insert, ("Affitto", own, "uscite"))
    expected += [
        ("uscite", "Spedizioni", english[categories.GROUP_TRANSPORT]),
        ("uscite", "Prestiti", None),
        ("uscite", "Affitto", "Prestiti"),  # not the taxonomy's Affitto: left alone
    ]

    assert _migrate_up_to(conn, monkeypatch, 10) == [10]
    tree = conn.execute(
        "SELECT c.side, c.name, p.name FROM categories c "
        "LEFT JOIN categories p ON p.id = c.parent_id ORDER BY c.id"
    )
    assert [tuple(row) for row in tree] == expected
    conn.close()


def _italian_taxonomy(conn: sqlite3.Connection) -> dict[str, int]:
    """The taxonomy as a database had it before 0010, by the Italian names: id of each key,
    a top-level category of the expenses under `group:` and its key."""
    insert = "INSERT INTO categories (name, parent_id, side) VALUES (?, ?, ?)"
    ids: dict[str, int] = {}
    for group, leaves in _PRE_0010_EXPENSE_GROUPS.items():
        top = conn.execute(insert, (_PRE_0010_LABELS_IT[group], None, "uscite")).lastrowid
        assert top is not None
        ids[f"group:{group}"] = top
        for leaf in leaves:
            row = conn.execute(insert, (_PRE_0010_LABELS_IT[leaf], top, "uscite")).lastrowid
            assert row is not None
            ids[f"uscite:{leaf}"] = row
    pre_0017_income = tuple(
        name for name in categories.INCOME_LEAVES if name != categories.STOCK_VESTING
    )
    for side, names in (("entrate", pre_0017_income), ("transfer", categories.TRANSFERS)):
        for name in names:
            row = conn.execute(insert, (_PRE_0010_LABELS_IT[name], None, side)).lastrowid
            assert row is not None
            ids[f"{side}:{name}"] = row
    return ids


def test_migration_0011_gives_each_category_a_key_and_the_rows_their_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    # as the database of the NAS: at schema 6, then every migration since in one go
    assert _migrate_up_to(conn, monkeypatch, 6) == list(range(1, 7))
    ids = _italian_taxonomy(conn)
    insert = "INSERT INTO categories (name, parent_id, side) VALUES (?, ?, ?)"

    def added(name: str, side: str = "uscite", parent: int | None = None) -> int:
        row = conn.execute(insert, (name, parent, side)).lastrowid
        assert row is not None
        return row

    transport = ids[f"group:{categories.GROUP_TRANSPORT}"]
    own = added("Prestiti")
    mine = {
        "Spedizioni": added("Spedizioni", parent=transport),  # added in categories.yaml
        "Corriere espresso": added("Corriere espresso", parent=transport),  # renamed on a page
        "Prestiti": added("Prestiti", parent=own),  # a leaf of its group's name
        "Spesa": added("Spesa", parent=own),  # a name of the taxonomy under a group of one's own
        "Groceries": added("Groceries", parent=own),  # in English, the same
        "Car-wash": added("Car-wash", parent=transport),
        "Car wash": added("Car wash", parent=transport),  # another name, the same key
        "Attività extra": added("Attività extra", parent=own),
        "?!": added("?!", parent=own),  # no letter at all
        "Affitti": added("Affitti", "entrate"),
    }
    conn.executescript(
        """
        INSERT INTO owners (id, name) VALUES (1, 'Lukas');
        INSERT INTO currencies (code, decimals) VALUES ('CHF', 2);
        INSERT INTO accounts (id, owner_id, name, kind, currency, source)
            VALUES (1, 1, 'Migros', 'bank', 'CHF', 'migros');
        """
    )
    carried = (ids[f"uscite:{categories.GROCERIES}"], mine["Spedizioni"])
    for n, category in enumerate(carried):
        conn.execute(
            "INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency, "
            "description, kind, category_id, category_source) VALUES (?, 1, '2026-09-01', "
            "'2026-09-01', -1, 'CHF', 'x', 'expense', ?, 'rule')",
            (f"t{n}", category),
        )

    assert _migrate_up_to(conn, monkeypatch, 11) == list(range(7, 12))
    keys = {row["id"]: row["key"] for row in conn.execute("SELECT id, key FROM categories")}
    for name, number in ids.items():
        expected_key = name.partition(":")[2]
        assert keys[number] == _PRE_0020_KEYS.get(expected_key, expected_key)
    assert {name: keys[number] for name, number in mine.items()} == {
        "Spedizioni": "spedizioni",
        "Corriere espresso": "corriere_espresso",
        "Prestiti": "prestiti",
        "Spesa": "spesa",
        "Groceries": "groceries_2",  # never mistaken for the taxonomy's
        "Car-wash": "car_wash",
        "Car wash": "car_wash_2",
        "Attività extra": "attivita_extra",
        "?!": f"category_{mine['?!']}",
        "Affitti": "affitti",
    }
    assert keys[own] == "prestiti"
    names = conn.execute("SELECT name FROM categories WHERE id = ?", (mine["Car wash"],))
    assert names.fetchone()[0] == "Car wash"  # an added category keeps its name: its label
    shown = conn.execute("SELECT id, category, category_parent FROM committed_transactions")
    assert [tuple(row) for row in shown] == [
        ("t0", categories.GROCERIES, categories.GROUP_FOOD),
        ("t1", "spedizioni", categories.GROUP_TRANSPORT),
    ]
    with pytest.raises(sqlite3.IntegrityError):  # a key is unique where the name was
        conn.execute(
            "INSERT INTO categories (key, name, parent_id, side) VALUES ('spedizioni', 'Ship', ?, "
            "'uscite')",
            (transport,),
        )
    monkeypatch.undo()
    db.migrate(conn, NOW)
    store.seed_categories(conn)  # reseeding adds new defaults without duplicating existing leaves
    dupes = conn.execute(
        "SELECT key FROM categories WHERE side = 'expenses' AND parent_id IS NOT NULL "
        "GROUP BY key HAVING count(*) > 1"
    ).fetchall()
    assert dupes == []
    count = "SELECT count(*) FROM categories"
    after_seed = conn.execute(count).fetchone()[0]
    store.seed_categories(conn)  # a second seed is a no-op
    assert conn.execute(count).fetchone()[0] == after_seed
    conn.close()


def test_a_python_migration_says_when_it_rebuilds_a_table() -> None:
    steps = dict(db.migrations())
    assert isinstance(steps[12], db.Rebuild)
    assert not isinstance(steps[11], db.Rebuild)


def _household_at_6(conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Schema 6, as the NAS is: the taxonomy, categories of the user's own, committed rows of
    each side and an override. Returns the ids of the categories, the user's by name."""
    assert _migrate_up_to(conn, monkeypatch, 6) == list(range(1, 7))
    ids = _italian_taxonomy(conn)
    insert = "INSERT INTO categories (name, parent_id, side, sort_order) VALUES (?, ?, ?, ?)"

    def added(name: str, side: str, parent: int | None, order: int) -> int:
        row = conn.execute(insert, (name, parent, side, order)).lastrowid
        assert row is not None
        return row

    own = added("Prestiti", "uscite", None, 90)
    loan = added("Prestiti", "uscite", own, 91)  # its own group's leaf, of the same name
    rent = added("Affitti", "entrate", None, 92)
    conn.executescript(
        """
        INSERT INTO owners (id, name) VALUES (1, 'Lukas');
        INSERT INTO currencies (code, decimals) VALUES ('CHF', 2);
        INSERT INTO accounts (id, owner_id, name, kind, currency, source)
            VALUES (1, 1, 'Migros', 'bank', 'CHF', 'migros');
        INSERT INTO statement_files (id, owner_id, source, filename, sha256, period_start,
            period_end, reconciled, imported_at, committed_at)
            VALUES (1, 1, 'migros', 'm.csv', 'x', '2026-09-01', '2026-09-30', 'yes', 'x', 'x');
        """
    )
    carried = {
        "t0": ids[f"uscite:{categories.GROCERIES}"],
        "t1": loan,
        "t2": rent,
        "t3": ids[f"entrate:{categories.SALARY}"],
        "t4": ids[f"transfer:{categories.OWN_TRANSFER}"],
    }
    for number, category in carried.items():
        conn.execute(
            "INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency, "
            "description, kind, category_id, category_source, statement_file_id) VALUES (?, 1, "
            "'2026-09-01', '2026-09-01', -1, 'CHF', 'x', 'expense', ?, 'manual', 1)",
            (number, category),
        )
    conn.execute(
        "INSERT INTO overrides (transaction_id, category_id, created_at) VALUES ('t1', ?, 'x')",
        (loan,),
    )
    return {**ids, "own": own, "loan": loan, "rent": rent}


_TREE = "SELECT id, name, parent_id, side, sort_order, key FROM categories ORDER BY id"
_ENGLISH = {"uscite": "expenses", "entrate": "income", "transfer": "transfer"}


def test_migration_0012_names_the_sides_in_english_and_keeps_everything_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    _household_at_6(conn, monkeypatch)
    assert _migrate_up_to(conn, monkeypatch, 11) == list(range(7, 12))
    before = [tuple(row) for row in conn.execute(_TREE)]
    indexes = "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = 'categories'"
    index = [tuple(row) for row in conn.execute(indexes)]

    assert _migrate_up_to(conn, monkeypatch, 12) == [12]
    after = [tuple(row) for row in conn.execute(_TREE)]
    assert after == [
        (n, name, up, _ENGLISH[side], at, key) for n, name, up, side, at, key in before
    ]
    assert [tuple(row) for row in conn.execute(indexes)] == index
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


def test_migration_0012_keeps_every_reference_of_a_database_at_schema_6(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    ids = _household_at_6(conn, monkeypatch)
    sides = "SELECT id, side FROM categories ORDER BY id"
    before = [tuple(row) for row in conn.execute(sides)]

    assert _migrate_up_to(conn, monkeypatch, 12) == list(range(7, 13))  # as the NAS will
    assert [tuple(row) for row in conn.execute(sides)] == [(n, _ENGLISH[s]) for n, s in before]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    keys = {row["id"]: row["key"] for row in conn.execute("SELECT id, key FROM categories")}
    assert (keys[ids["own"]], keys[ids["loan"]], keys[ids["rent"]]) == (
        "prestiti",
        "prestiti",
        "affitti",
    )
    shown = conn.execute(
        "SELECT id, category, category_parent, category_side FROM committed_transactions "
        "ORDER BY id"
    )
    assert [tuple(row) for row in shown] == [
        ("t0", categories.GROCERIES, categories.GROUP_FOOD, "expenses"),
        ("t1", "prestiti", "prestiti", "expenses"),
        ("t2", "affitti", None, "income"),
        ("t3", categories.SALARY, None, "income"),
        ("t4", categories.OWN_TRANSFER, None, "transfer"),
    ]
    overridden = conn.execute("SELECT category_id FROM overrides WHERE transaction_id = 't1'")
    assert overridden.fetchone()[0] == ids["loan"]
    add = "INSERT INTO categories (key, name, parent_id, side) VALUES (?, ?, ?, ?)"
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):  # the old names are gone
        conn.execute(add, ("x", "X", None, "uscite"))
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):  # a key is still unique
        conn.execute(add, ("prestiti", "P", ids["own"], "expenses"))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):  # and a parent real
        conn.execute(add, ("y", "Y", 999, "expenses"))
    monkeypatch.undo()
    assert db.migrate(conn, NOW) == list(range(13, db.latest() + 1))  # those after it
    store.seed_categories(conn)  # reseeding adds new defaults without duplicating existing leaves
    dupes = conn.execute(
        "SELECT key FROM categories WHERE side = 'expenses' AND parent_id IS NOT NULL "
        "GROUP BY key HAVING count(*) > 1"
    ).fetchall()
    assert dupes == []
    count = "SELECT count(*) FROM categories"
    after_seed = conn.execute(count).fetchone()[0]
    store.seed_categories(conn)  # a second seed is a no-op
    assert conn.execute(count).fetchone()[0] == after_seed
    conn.close()


def test_migrations_another_process_applies_meanwhile_are_left_to_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The pages and the prices of one deployment start together on a new database: both read
    # version 0, and one waits for the lock while the other applies every migration.
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    read = db.version
    raced: list[bool] = []

    def stale(seen: sqlite3.Connection) -> int:
        if seen is conn and not raced:
            raced.append(True)
            other = db.connect(path)
            db.migrate(other, NOW)
            other.close()
            return 0
        return read(seen)

    monkeypatch.setattr(db, "version", stale)
    assert db.migrate(conn, NOW) == []
    assert read(conn) == db.latest()
    assert conn.execute("SELECT count(*) FROM schema_version").fetchone()[0] == db.latest()
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_migrations_can_be_applied_up_to_a_version_and_each_is_named_by_its_file() -> None:
    conn = db.connect(":memory:")
    every = [number for number, _ in db.migrations()]
    assert [number for number, _ in db.pending(conn)] == every
    assert db.migrate(conn, NOW, through=2) == [1, 2]
    assert [number for number, _ in db.pending(conn)] == every[2:]
    assert db.migrate(conn, NOW) == every[2:]
    assert db.pending(conn) == []
    names = db.names()
    assert sorted(names) == every
    assert names[1] == "0001_initial"


def test_dividends_enforce_instrument_reference_and_iso_date_and_ignore_duplicates(
    conn: sqlite3.Connection,
) -> None:
    store.ensure_currency(conn, "USD")
    inst_id = store.instrument_id(conn, "BIL", "ETFs", "USD")
    ex_day = datetime(2026, 9, 1, tzinfo=NOW.tzinfo).date()
    assert store.add_dividend(conn, inst_id, ex_day, Decimal("0.38")) == 1
    assert store.add_dividend(conn, inst_id, ex_day, Decimal("0.99")) == 0
    stored = conn.execute(
        "SELECT date, amount FROM dividends WHERE instrument_id = ?", (inst_id,)
    ).fetchall()
    assert [tuple(row) for row in stored] == [("2026-09-01", "0.38")]
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        conn.execute("INSERT INTO dividends VALUES (999, '2026-09-02', '0.10')")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute("INSERT INTO dividends VALUES (?, '2026-09-31', '0.10')", (inst_id,))


def test_dismissed_recurrences_round_trip_and_constraints(conn: sqlite3.Connection) -> None:
    lukas = store.ensure_owner(conn, OWNER)
    anna = store.ensure_owner(conn, "Anna")
    store.dismiss_recurrence(
        conn,
        "r1",
        lukas,
        account="Migros",
        name="Trattoria",
        every="monthly",
        dismissed_at="2026-10-01T10:00:00+00:00",
    )
    # Re-dismissing the same id updates metadata idempotently.
    store.dismiss_recurrence(
        conn,
        "r1",
        lukas,
        account="Migros",
        name="Trattoria Roma",
        every="monthly",
        dismissed_at="2026-10-02T10:00:00+00:00",
    )
    store.dismiss_recurrence(
        conn,
        "r2",
        anna,
        account="Card",
        name="Bistro",
        every="yearly",
        dismissed_at="2026-10-03T10:00:00+00:00",
    )
    assert store.dismissed_recurrences(conn) == (
        store.DismissedRecurrence(
            "r2", "Anna", "Card", "Bistro", "yearly", "2026-10-03T10:00:00+00:00"
        ),
        store.DismissedRecurrence(
            "r1", OWNER, "Migros", "Trattoria Roma", "monthly", "2026-10-02T10:00:00+00:00"
        ),
    )
    assert store.dismissed_recurrences(conn, OWNER) == (
        store.DismissedRecurrence(
            "r1", OWNER, "Migros", "Trattoria Roma", "monthly", "2026-10-02T10:00:00+00:00"
        ),
    )
    assert store.dismissed_recurrence_ids(conn) == {"r1", "r2"}
    assert store.dismissed_recurrence_ids(conn, "Anna") == {"r2"}
    assert store.restore_recurrence(conn, "r1") is True
    assert store.restore_recurrence(conn, "r1") is False
    assert store.dismissed_recurrence_ids(conn) == {"r2"}
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        store.dismiss_recurrence(
            conn,
            "bad-owner",
            999,
            account="Migros",
            name="X",
            every="monthly",
            dismissed_at="2026-10-01T10:00:00+00:00",
        )
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        store.dismiss_recurrence(
            conn,
            "bad-pace",
            lukas,
            account="Migros",
            name="X",
            every="weekly",
            dismissed_at="2026-10-01T10:00:00+00:00",
        )


def test_migration_0016_upgrades_instruments_and_enforces_option_constraints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 15) == list(range(1, 16))
    monkeypatch.undo()
    conn.execute("INSERT INTO currencies (code, decimals) VALUES ('USD', 2)")
    conn.execute(
        "INSERT INTO instruments (symbol, name, type, currency) "
        "VALUES ('ACME', 'Acme Corp', 'stock', 'USD')"
    )
    assert _migrate_up_to(conn, monkeypatch, 16) == [16]
    monkeypatch.undo()
    row = conn.execute(
        "SELECT symbol, name, type, underlying, expiry, strike, put_call, multiplier "
        "FROM instruments WHERE symbol = 'ACME'"
    ).fetchone()
    assert tuple(row) == ("ACME", "Acme Corp", "stock", None, None, None, None, None)

    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute(
            "INSERT INTO instruments (symbol, type, currency) "
            "VALUES ('NQ 16OCT26 21500 P', 'option', 'USD')"
        )
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute(
            "INSERT INTO instruments (symbol, type, currency, underlying) "
            "VALUES ('BAD', 'stock', 'USD', 'BAD')"
        )
    conn.execute(
        "INSERT INTO instruments (symbol, type, currency, underlying, expiry, strike, "
        "put_call, multiplier) "
        "VALUES ('NQ 16OCT26 21500 P', 'option', 'USD', 'NQ', '2026-10-16', '21500', 'put', '20')"
    )
    assert conn.execute("SELECT * FROM committed_closes").fetchall() == []
    conn.close()


def test_migration_0017_seeds_stock_vesting_and_migrates_non_manual_vests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. A fresh empty DB stays unseeded through migration 0017 so seed_categories orders all rows.
    fresh = db.connect(":memory:")
    db.migrate(fresh, CLOSED_AT)
    assert fresh.execute("SELECT count(*) FROM categories").fetchone()[0] == 0
    store.seed_categories(fresh)
    ranks = store.category_ranks(fresh)
    assert ranks.leaf(categories.SALARY, "income") + 1 == ranks.leaf(
        categories.STOCK_VESTING, "income"
    )
    fresh.close()

    # 2. Existing populated DB at schema 16 (without stock_vesting).
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 16) == list(range(1, 17))
    monkeypatch.undo()
    store.seed_categories(conn)
    conn.execute(
        "DELETE FROM categories WHERE side = 'income' AND key = ?", (categories.STOCK_VESTING,)
    )
    salary_id = conn.execute(
        "SELECT id FROM categories WHERE side = 'income' AND key = ?", (categories.SALARY,)
    ).fetchone()[0]
    conn.executescript(
        """
        INSERT INTO owners (id, name) VALUES (1, 'Lukas');
        INSERT INTO currencies (code, decimals) VALUES ('USD', 2), ('CHF', 2);
        INSERT INTO accounts (id, owner_id, name, kind, currency, source)
            VALUES (1, 1, 'Morgan Stanley', 'broker_cash', 'USD', 'morganstanley'),
                   (2, 1, 'Migros', 'bank', 'CHF', 'migros');
        INSERT INTO statement_files (id, owner_id, source, filename, sha256, period_start,
            period_end, reconciled, imported_at, committed_at)
            VALUES (1, 1, 'morganstanley', 'q3.pdf', 'a', '2026-07-01', '2026-09-30',
                    'yes', '2026-10-01T00:00:00+00:00', '2026-10-01T00:00:00+00:00'),
                   (2, 1, 'morganstanley', 'q4.pdf', 'b', '2026-10-01', '2026-12-31',
                    'yes', '2027-01-01T00:00:00+00:00', NULL);
        """
    )
    rows = [
        # Committed rule-classified share vest -> migrated to stock_vesting
        ("vest_committed", 1, "USD", "Release of 4 GOOG @ 150: salary in shares", "rule", 1),
        # Staged (uncommitted) rule-classified share vest -> migrated to stock_vesting
        ("vest_staged", 1, "USD", "Release of 2 GOOG @ 160: salary in shares", "rule", 2),
        # Manually categorized share vest -> preserved as salary
        ("vest_manual", 1, "USD", "Release of 1 GOOG @ 150: salary in shares", "manual", 1),
        # Share vest with category override row -> preserved as salary
        ("vest_override", 1, "USD", "Release of 1 GOOG @ 155: salary in shares", "rule", 1),
        # Share vest with kind-only override -> still migrated to stock_vesting
        ("vest_kind_ovr", 1, "USD", "Release of 3 GOOG @ 155: salary in shares", "rule", 1),
        # Regular cash salary -> preserved as salary
        ("cash_salary", 2, "CHF", "ACME SWITZERLAND SALARY", "rule", 1),
    ]
    for txn_id, acc_id, cur, desc, source, file_id in rows:
        conn.execute(
            "INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency, "
            "description, kind, category_id, category_source, statement_file_id) "
            "VALUES (?, ?, '2026-07-25', '2026-07-25', 1000000000, ?, ?, 'income', ?, ?, ?)",
            (txn_id, acc_id, cur, desc, salary_id, source, file_id),
        )
    conn.execute(
        "INSERT INTO overrides (transaction_id, category_id, kind, created_at) "
        "VALUES ('vest_override', ?, NULL, '2026-10-01T00:00:00+00:00')",
        (salary_id,),
    )
    conn.execute(
        "INSERT INTO overrides (transaction_id, category_id, kind, created_at) "
        "VALUES ('vest_kind_ovr', NULL, 'income', '2026-10-01T00:00:00+00:00')"
    )

    assert db.migrate(conn, CLOSED_AT, through=17) == [17]
    by_id = {
        row["id"]: row["key"]
        for row in conn.execute(
            "SELECT t.id, c.key FROM transactions t JOIN categories c ON c.id = t.category_id"
        )
    }
    assert by_id == {
        "vest_committed": categories.STOCK_VESTING,
        "vest_staged": categories.STOCK_VESTING,
        "vest_manual": categories.SALARY,
        "vest_override": categories.SALARY,
        "vest_kind_ovr": categories.STOCK_VESTING,
        "cash_salary": categories.SALARY,
    }
    # stock_vesting sits right after salary and seed_categories adds nothing afterward.
    migrated_ranks = store.category_ranks(conn)
    assert migrated_ranks.leaf(categories.SALARY, "income") + 1 == migrated_ranks.leaf(
        categories.STOCK_VESTING, "income"
    )
    assert migrated_ranks.leaf(categories.STOCK_VESTING, "income") + 1 == migrated_ranks.leaf(
        categories.DIVIDENDS, "income"
    )
    before_seed = conn.execute("SELECT count(*) FROM categories").fetchone()[0]
    store.seed_categories(conn)
    assert conn.execute("SELECT count(*) FROM categories").fetchone()[0] == before_seed
    conn.close()


def test_migration_0017_preserves_existing_stock_vesting_and_handles_missing_salary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Existing DB where user already created a custom 'Stock vesting' income category:
    # preserves its id, sort_order, and overrides while still migrating rule vests.
    existing = db.connect(":memory:")
    assert _migrate_up_to(existing, monkeypatch, 16) == list(range(1, 17))
    monkeypatch.undo()
    store.seed_categories(existing)
    existing.execute(
        "UPDATE categories SET name = 'Stock vesting', sort_order = 999 "
        "WHERE side = 'income' AND key = ?",
        (categories.STOCK_VESTING,),
    )
    existing_vest_id, existing_order = existing.execute(
        "SELECT id, sort_order FROM categories WHERE side = 'income' AND key = ?",
        (categories.STOCK_VESTING,),
    ).fetchone()
    existing_salary_id = existing.execute(
        "SELECT id FROM categories WHERE side = 'income' AND key = ?", (categories.SALARY,)
    ).fetchone()[0]
    existing.executescript(
        """
        INSERT INTO owners (id, name) VALUES (1, 'Lukas');
        INSERT INTO currencies (code, decimals) VALUES ('USD', 2);
        INSERT INTO accounts (id, owner_id, name, kind, currency, source)
            VALUES (1, 1, 'Schwab', 'broker_cash', 'USD', 'schwab');
        """
    )
    existing.execute(
        "INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency, "
        "description, kind, category_id, category_source) "
        "VALUES ('sv1', 1, '2026-10-28', '2026-10-28', 1000000000, 'USD', "
        "'Deposit of 5 ACME @ 100: salary in shares', 'income', ?, 'rule')",
        (existing_salary_id,),
    )
    assert db.migrate(existing, CLOSED_AT, through=17) == [17]
    row = existing.execute(
        "SELECT id, sort_order FROM categories WHERE side = 'income' AND key = ?",
        (categories.STOCK_VESTING,),
    ).fetchone()
    assert tuple(row) == (existing_vest_id, existing_order)
    moved_cat = existing.execute(
        "SELECT category_id FROM transactions WHERE id = 'sv1'"
    ).fetchone()[0]
    assert moved_cat == existing_vest_id
    existing.close()

    # 4. Populated DB without a `salary` row still gets `stock_vesting` via the fallback insert.
    partial = db.connect(":memory:")
    assert _migrate_up_to(partial, monkeypatch, 16) == list(range(1, 17))
    monkeypatch.undo()
    partial.execute(
        "INSERT INTO categories (key, name, parent_id, side, sort_order) "
        "VALUES ('dividends', 'Dividends', NULL, 'income', 10)"
    )
    assert db.migrate(partial, CLOSED_AT, through=17) == [17]
    fallback = partial.execute(
        "SELECT key, name, side, sort_order FROM categories WHERE key = ?",
        (categories.STOCK_VESTING,),
    ).fetchone()
    assert tuple(fallback) == (categories.STOCK_VESTING, "RSU / Stock vesting", "income", 11)
    partial.close()


def test_waiting_in_files_and_category_id_for(conn: sqlite3.Connection) -> None:
    store.seed_categories(conn)
    leaves = store.leaf_categories(conn)
    # category_id_for picks by sign, falls back across sides, handles transfers, and rejects unknown
    assert (
        store.category_id_for(leaves, categories.UNSORTED, Decimal(-10))
        == (leaves["expenses", categories.UNSORTED])
    )
    assert (
        store.category_id_for(leaves, categories.UNSORTED, Decimal(10))
        == (leaves["income", categories.UNSORTED])
    )
    assert (
        store.category_id_for(leaves, categories.GROCERIES, Decimal(5))
        == (leaves["expenses", categories.GROCERIES])
    )
    assert (
        store.category_id_for(leaves, categories.OWN_TRANSFER, Decimal(-50))
        == (leaves["transfer", categories.OWN_TRANSFER])
    )
    with pytest.raises(store.UnknownCategoryError, match="'Nope'"):
        store.category_id_for(leaves, "nope", Decimal(-1), "Nope")

    owner_id = store.ensure_owner(conn, OWNER)
    assert store.waiting_in_files(conn, owner_id, []) == []

    first_rows = [
        txn("-10", description="waiting expense", category="", source_file="first.csv"),
        txn(
            "25",
            description="waiting transfer",
            kind=Kind.TRANSFER,
            category="",
            source_file="first.csv",
        ),
        txn(
            "-5",
            description="internal row",
            kind=Kind.INTERNAL,
            category="",
            source_file="first.csv",
        ),
        txn(
            "-15", description="categorized", category=categories.GROCERIES, source_file="first.csv"
        ),
    ]
    second_rows = [
        txn("-20", description="other file waiting", category="", source_file="second.tsv")
    ]
    first = staging.stage(conn, batch(statement("migros", first_rows, filename="first.csv")), NOW)
    second = staging.stage(
        conn, batch(statement("revolut", second_rows, filename="second.tsv")), NOW
    )
    found = store.waiting_in_files(conn, owner_id, first.files)
    assert [(row.description, row.kind) for row in found] == sorted(
        [("waiting expense", "expense"), ("waiting transfer", "transfer")],
        key=lambda item: next(r.id for r in found if r.description == item[0]),
    )
    assert [row.description for row in store.waiting_in_files(conn, owner_id, second.files)] == [
        "other file waiting"
    ]


def test_migration_0018_position_costs_schema_constraints_and_store_helpers(
    conn: sqlite3.Connection,
) -> None:
    assert "position_costs" in _tables(conn)
    assert conn.execute("SELECT strict FROM pragma_table_list('position_costs')").fetchone()[0] == 1
    owner_a = store.ensure_owner(conn, OWNER)
    owner_b = store.ensure_owner(conn, "Anna")
    acct_a = store.ensure_account(
        conn, owner_a, name="Broker", kind="manual", currency="USD", source=None
    )
    acct_b = store.ensure_account(
        conn, owner_b, name="IBKR USD", kind="broker_cash", currency="USD", source="ibkr"
    )
    store.ensure_currency(conn, "EUR")
    widg_usd = store.instrument_id(conn, "WIDG", "ETFs", "USD")
    widg_eur = store.instrument_id(conn, "WIDG", "ETFs", "EUR")
    assert [i.currency for i in store.instruments_by_symbol(conn, "WIDG")] == ["EUR", "USD"]
    assert store.instruments_by_symbol(conn, "MISSING") == []

    # Empty reads
    assert store.position_cost(conn, acct_a, widg_usd) is None
    assert store.position_costs(conn) == {}
    assert store.position_costs(conn, owner_a) == {}
    assert store.remove_position_cost(conn, acct_a, widg_usd) is False

    # Bad ISO date and bad FK are refused by SQLite constraints
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute(
            "INSERT INTO position_costs "
            "(account_id, instrument_id, cost_nano, currency, date, note, updated_at) "
            "VALUES (?, ?, 1000000000, 'USD', '2026-02-30', '', '2026-10-06T12:00:00+00:00')",
            (acct_a, widg_usd),
        )
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        conn.execute(
            "INSERT INTO position_costs "
            "(account_id, instrument_id, cost_nano, currency, date, note, updated_at) "
            "VALUES (999, ?, 1000000000, 'USD', NULL, '', '2026-10-06T12:00:00+00:00')",
            (widg_usd,),
        )

    # Set without date, then upsert with date & note
    store.set_position_cost(
        conn,
        acct_a,
        widg_usd,
        cost=Decimal("500.25"),
        currency="USD",
        updated_at="2026-10-06T12:00:00+00:00",
    )
    found = store.position_cost(conn, acct_a, widg_usd)
    assert found == store.ManualCost(
        acct_a, widg_usd, Decimal("500.25"), "USD", None, "", "2026-10-06T12:00:00+00:00"
    )
    store.set_position_cost(
        conn,
        acct_a,
        widg_usd,
        cost=Decimal("525.5"),
        currency="USD",
        day=date(2025, 6, 15),
        note="opening lot",
        updated_at="2026-10-07T12:00:00+00:00",
    )
    updated = store.position_cost(conn, acct_a, widg_usd)
    assert updated == store.ManualCost(
        acct_a,
        widg_usd,
        Decimal("525.5"),
        "USD",
        date(2025, 6, 15),
        "opening lot",
        "2026-10-07T12:00:00+00:00",
    )
    store.set_position_cost(
        conn,
        acct_b,
        widg_eur,
        cost=Decimal(300),
        currency="EUR",
        day=None,
        note="",
        updated_at="2026-10-07T12:00:00+00:00",
    )
    assert set(store.position_costs(conn)) == {(acct_a, widg_usd), (acct_b, widg_eur)}
    assert list(store.position_costs(conn, owner_a)) == [(acct_a, widg_usd)]
    assert list(store.position_costs(conn, owner_b)) == [(acct_b, widg_eur)]

    # ON DELETE CASCADE ensures drop_if_empty deletes manual account cleanly with position_costs
    assert store.drop_if_empty(conn, acct_a) is True
    assert store.position_cost(conn, acct_a, widg_usd) is None

    # Explicit remove
    assert store.remove_position_cost(conn, acct_b, widg_eur) is True
    assert store.remove_position_cost(conn, acct_b, widg_eur) is False


def test_migration_0019_quiet_accounts_default_to_expected_every_month(
    conn: sqlite3.Connection,
) -> None:
    owner = store.ensure_owner(conn, OWNER)
    acct = store.ensure_account(
        conn, owner, name="Revolut USD", kind="bank", currency="USD", source="revolut"
    )
    found = store.account_of(conn, owner, "Revolut USD")
    assert found is not None
    assert found.quiet is False
    store.set_quiet(conn, acct, True)
    found = store.account_of(conn, owner, "Revolut USD")
    assert found is not None
    assert found.quiet is True
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        conn.execute("UPDATE accounts SET quiet = 2 WHERE id = ?", (acct,))


def test_rule_rows_and_apply_rule_category_filter_and_update_cleanly(
    conn: sqlite3.Connection,
) -> None:
    store.seed_categories(conn)
    leaves = store.leaf_categories(conn)
    lukas = store.ensure_owner(conn, OWNER)
    anna = store.ensure_owner(conn, "Anna")
    lukas_acct = store.ensure_account(
        conn, lukas, name="Migros", kind="bank", currency="CHF", source="migros"
    )
    anna_acct = store.ensure_account(
        conn, anna, name="Migros", kind="bank", currency="CHF", source="migros"
    )
    committed_file = store.upsert_statement_file(
        conn,
        lukas,
        source="migros",
        filename="aug.csv",
        sha256="sha-committed",
        period=(date(2026, 8, 1), date(2026, 8, 31)),
        reconciled="yes",
        imported_at="2026-09-01T10:00:00+00:00",
    )
    store.commit_files(conn, [committed_file], "2026-09-01T10:05:00+00:00")
    staged_file = store.upsert_statement_file(
        conn,
        lukas,
        source="migros",
        filename="sep.csv",
        sha256="sha-staged",
        period=(date(2026, 9, 1), date(2026, 9, 30)),
        reconciled="yes",
        imported_at="2026-10-01T10:00:00+00:00",
    )

    groceries = leaves["expenses", categories.GROCERIES]
    eating_out = leaves["expenses", categories.EATING_OUT]
    own_transfer = leaves["transfer", categories.OWN_TRANSFER]

    # Eligible rows: committed rule row, staged uncategorized row, typed row, Anna's row.
    conn.execute(
        "INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency, "
        "description, counterparty, kind, category_id, category_source, counterparty_owner_id, "
        "counterparty_paired, statement_file_id) VALUES "
        "('t1', ?, '2026-08-10', '2026-08-10', -50000000000, 'CHF', 'KONSUM', 'Shop', "
        "'expense', ?, 'rule', ?, 1, ?), "
        "('t2', ?, '2026-09-10', '2026-09-10', -20000000000, 'CHF', 'CAFE', '', "
        "'expense', NULL, NULL, NULL, 0, ?), "
        "('t3', ?, '2026-08-11', '2026-08-11', -10000000000, 'CHF', 'CASH', '', "
        "'expense', ?, 'rule', NULL, 0, NULL), "
        "('t4', ?, '2026-08-12', '2026-08-12', -30000000000, 'CHF', 'ANNA SHOP', '', "
        "'expense', ?, 'rule', NULL, 0, NULL), "
        # Excluded: manual category_source, override row, non-flow kind, split_of child.
        "('t_manual', ?, '2026-08-13', '2026-08-13', -10000000000, 'CHF', 'MAN', '', "
        "'expense', ?, 'manual', NULL, 0, ?), "
        "('t_ov', ?, '2026-08-14', '2026-08-14', -10000000000, 'CHF', 'OV', '', "
        "'expense', ?, 'rule', NULL, 0, ?), "
        "('t_div', ?, '2026-08-15', '2026-08-15', 10000000000, 'CHF', 'DIV', '', "
        "'dividend', ?, 'rule', NULL, 0, ?), "
        "('t_split', ?, '2026-08-16', '2026-08-16', 1000000000, 'CHF', 'SPLIT', '', "
        "'income', ?, 'rule', NULL, 0, ?)",
        (
            lukas_acct,
            groceries,
            anna,
            committed_file,
            lukas_acct,
            staged_file,
            lukas_acct,
            groceries,
            anna_acct,
            groceries,
            lukas_acct,
            groceries,
            committed_file,
            lukas_acct,
            groceries,
            committed_file,
            lukas_acct,
            leaves["income", categories.DIVIDENDS],
            committed_file,
            lukas_acct,
            leaves["income", categories.INTEREST],
            committed_file,
        ),
    )
    conn.execute("UPDATE transactions SET split_of = 't1' WHERE id = 't_split'")
    store.set_override(conn, "t_ov", groceries, None, "2026-09-01T10:00:00+00:00")

    all_rows = store.rule_rows(conn)
    assert [row.id for row in all_rows] == ["t1", "t2", "t3", "t4"]
    assert all_rows[0] == store.RuleRow(
        id="t1",
        owner=OWNER,
        account="Migros",
        amount_nano=-50000000000,
        kind="expense",
        description="KONSUM",
        counterparty="Shop",
        category_id=groceries,
        category=categories.GROCERIES,
        category_source="rule",
        counterparty_owner_id=anna,
        counterparty_paired=True,
        committed=True,
    )
    assert all_rows[1].category_id is None
    assert all_rows[1].category is None
    assert all_rows[1].category_source is None
    assert all_rows[1].committed is False
    assert all_rows[2].committed is True  # typed row (statement_file_id IS NULL)

    assert [row.id for row in store.rule_rows(conn, OWNER)] == ["t1", "t2", "t3"]
    assert [row.id for row in store.rule_rows(conn, "Anna")] == ["t4"]

    # Switch to transfer: clears counterparty_owner_id and counterparty_paired.
    store.apply_rule_category(conn, "t1", own_transfer, "transfer", anna, paired=True)
    row = next(r for r in store.rule_rows(conn, OWNER) if r.id == "t1")
    assert (row.category, row.category_source, row.kind, row.counterparty_owner_id) == (
        categories.OWN_TRANSFER,
        "rule",
        "transfer",
        None,
    )
    assert row.counterparty_paired is False

    # Switch back to expense with counterparty_owner and paired=True.
    store.apply_rule_category(conn, "t1", eating_out, "expense", anna, paired=True)
    row = next(r for r in store.rule_rows(conn, OWNER) if r.id == "t1")
    assert (row.category, row.kind, row.counterparty_owner_id, row.counterparty_paired) == (
        categories.EATING_OUT,
        "expense",
        anna,
        True,
    )

    # Clear staged row to NULL category/source and clear paired when counterparty_owner is None.
    store.apply_rule_category(conn, "t1", None, "expense", None, paired=True)
    row = next(r for r in store.rule_rows(conn, OWNER) if r.id == "t1")
    assert (
        row.category_id,
        row.category,
        row.category_source,
        row.counterparty_owner_id,
        row.counterparty_paired,
    ) == (None, None, None, None, False)


def test_committed_row_changeable_rows_and_delete_override(conn: sqlite3.Connection) -> None:
    store.seed_categories(conn)
    leaves = store.leaf_categories(conn)
    groceries = leaves["expenses", categories.GROCERIES]
    lukas = store.ensure_owner(conn, OWNER)
    anna = store.ensure_owner(conn, "Anna")
    acct_l = store.ensure_account(
        conn, lukas, name="Migros", kind="bank", currency="CHF", source="migros"
    )
    acct_a = store.ensure_account(
        conn, anna, name="Migros", kind="bank", currency="CHF", source="migros"
    )
    committed_file = store.upsert_statement_file(
        conn,
        lukas,
        source="migros",
        filename="aug.csv",
        sha256="c1",
        period=(date(2026, 8, 1), date(2026, 8, 31)),
        reconciled="yes",
        imported_at=db.timestamp(NOW),
    )
    staged_file = store.upsert_statement_file(
        conn,
        lukas,
        source="migros",
        filename="sep.csv",
        sha256="s1",
        period=(date(2026, 9, 1), date(2026, 9, 30)),
        reconciled="yes",
        imported_at=db.timestamp(NOW),
    )
    store.commit_files(conn, [committed_file], db.timestamp(NOW))

    store.insert_transaction(
        conn,
        "c-exp",
        txn("-45", description="KONSUM"),
        account=acct_l,
        category=groceries,
        counterparty_owner=None,
        statement_file=committed_file,
    )
    store.insert_transaction(
        conn,
        "c-typed",
        txn("12", kind=Kind.INCOME, description="KONSUM"),
        account=acct_l,
        category=groceries,
        counterparty_owner=None,
        statement_file=None,
    )
    store.insert_transaction(
        conn,
        "c-internal",
        txn("-300", kind=Kind.INTERNAL, category="", description="CARD"),
        account=acct_l,
        category=None,
        counterparty_owner=None,
        statement_file=committed_file,
    )
    store.insert_transaction(
        conn,
        "c-uncat",
        txn("-10", description="WAIT"),
        account=acct_l,
        category=None,
        counterparty_owner=None,
        statement_file=committed_file,
    )
    store.insert_transaction(
        conn,
        "c-split",
        txn("-5", description="SPLIT"),
        account=acct_l,
        category=groceries,
        counterparty_owner=None,
        statement_file=committed_file,
    )
    conn.execute("UPDATE transactions SET split_of = 'c-exp' WHERE id = 'c-split'")
    store.insert_transaction(
        conn,
        "s-exp",
        txn("-15", description="KONSUM"),
        account=acct_l,
        category=groceries,
        counterparty_owner=None,
        statement_file=staged_file,
    )
    store.insert_transaction(
        conn,
        "a-exp",
        txn("-20", description="KONSUM"),
        account=acct_a,
        category=groceries,
        counterparty_owner=None,
        statement_file=None,
    )

    # `committed_row` returns (RuleRow, changeable) for committed/typed rows, None otherwise.
    found = store.committed_row(conn, OWNER, "c-exp")
    assert found is not None
    assert (found[0].id, found[0].committed, found[1]) == ("c-exp", True, True)

    for non_changeable in ("c-internal", "c-uncat", "c-split"):
        row_info = store.committed_row(conn, OWNER, non_changeable)
        assert row_info is not None
        assert row_info[1] is False

    assert store.committed_row(conn, OWNER, "s-exp") is None
    assert store.committed_row(conn, OWNER, "a-exp") is None
    assert store.committed_row(conn, OWNER, "missing") is None

    # `committed_changeable_rows` includes only committed/typed changeable rows of the owner.
    assert [row.id for row in store.committed_changeable_rows(conn, OWNER)] == ["c-exp", "c-typed"]
    assert [row.id for row in store.committed_changeable_rows(conn, "Anna")] == ["a-exp"]

    # `delete_override` returns True when present and False when absent.
    assert store.delete_override(conn, "c-exp") is False
    store.set_override(conn, "c-exp", groceries, None, db.timestamp(NOW))
    assert store.delete_override(conn, "c-exp") is True
    assert store.delete_override(conn, "c-exp") is False


def test_migration_0020_separates_securities_leaf_and_moves_withholding_tax(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Empty DB stays empty through migration 0020 so seed_categories populates cleanly.
    empty = db.connect(":memory:")
    assert _migrate_up_to(empty, monkeypatch, 20) == list(range(1, 21))
    assert empty.execute("SELECT count(*) FROM categories").fetchone()[0] == 0
    empty.close()
    monkeypatch.undo()

    # 2. Populated schema-19 DB upgrades cleanly: `investments` leaves become `securities`
    #    (Securities), `withholding_tax` moves under `investments`, and rows/overrides follow.
    conn = db.connect(":memory:")
    assert _migrate_up_to(conn, monkeypatch, 19) == list(range(1, 20))
    monkeypatch.undo()
    conn.executescript(
        """
        INSERT INTO categories (id, key, name, parent_id, side, sort_order) VALUES
            (1, 'banking', 'Banca e broker', NULL, 'expenses', 1),
            (2, 'fees', 'Fees', 1, 'expenses', 2),
            (3, 'withholding_tax', 'Withholding tax', 1, 'expenses', 3),
            (4, 'investments', 'Investments', NULL, 'expenses', 4),
            (5, 'trading', 'Trading', 4, 'expenses', 5),
            (6, 'investments', 'Investments', 4, 'expenses', 6),
            (7, 'investments', 'Investments', NULL, 'income', 7);
        INSERT INTO owners (id, name) VALUES (1, 'Lukas');
        INSERT INTO currencies (code, decimals) VALUES ('USD', 2);
        INSERT INTO accounts (id, owner_id, name, kind, currency, source)
            VALUES (1, 1, 'IBKR USD', 'broker_cash', 'USD', 'ibkr');
        INSERT INTO transactions (id, account_id, date, booking_date, amount_nano, currency,
            description, kind, category_id, category_source) VALUES
            ('buy1', 1, '2026-08-01', '2026-08-01', -100000000000, 'USD',
                'Buy 1 ACME', 'security_trade', 6, 'rule'),
            ('sell1', 1, '2026-08-02', '2026-08-02', 110000000000, 'USD',
                'Sell 1 ACME', 'security_trade', 7, 'rule'),
            ('wht1', 1, '2026-08-03', '2026-08-03', -15000000000, 'USD',
                'ACME Tax', 'tax', 3, 'rule');
        INSERT INTO overrides (transaction_id, category_id, kind, created_at)
            VALUES ('wht1', 3, NULL, '2026-08-03T10:00:00+00:00');
        """
    )

    assert _migrate_up_to(conn, monkeypatch, 20) == [20]
    cats = {
        row["id"]: (row["key"], row["name"], row["parent_id"], row["side"])
        for row in conn.execute("SELECT id, key, name, parent_id, side FROM categories")
    }
    assert cats[1] == ("banking", "Banking", None, "expenses")
    assert cats[3] == ("withholding_tax", "Withholding tax", 4, "expenses")
    assert cats[4] == ("investments", "Investments", None, "expenses")
    assert cats[6] == ("securities", "Securities", 4, "expenses")
    assert cats[7] == ("securities", "Securities", None, "income")

    committed = {
        row["id"]: (row["category_parent"], row["category"])
        for row in conn.execute("SELECT id, category_parent, category FROM committed_transactions")
    }
    assert committed == {
        "buy1": ("investments", "securities"),
        "sell1": (None, "securities"),
        "wht1": ("investments", "withholding_tax"),
    }
    # Re-seeding is a no-op for the migrated rows.
    store.seed_categories(conn)
    assert (
        conn.execute("SELECT count(*) FROM categories WHERE key = 'securities'").fetchone()[0] == 2
    )
    conn.close()


def test_migration_21_creates_single_row_market_refresh_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    try:
        assert _migrate_up_to(conn, monkeypatch, 20) == list(range(1, 21))
        assert "market_refresh_state" not in _tables(conn)
        monkeypatch.undo()
        assert 21 in db.migrate(conn, NOW)
        assert "market_refresh_state" in _tables(conn)
        assert store.read_market_refresh_state(conn) is None

        # STRICT table rejects invalid types and non-1 row ids.
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            conn.execute("INSERT INTO market_refresh_state (id) VALUES (2)")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO market_refresh_state (id, last_closes) VALUES (1, 'bad')")

        # Nullable timestamps are read cleanly when NULL in SQLite.
        conn.execute("INSERT INTO market_refresh_state (id) VALUES (1)")
        assert store.read_market_refresh_state(conn) == store.MarketRefreshState(
            last_checked_at=None,
            last_succeeded_at=None,
            last_error=None,
            last_closes=0,
            last_rates=0,
            last_splits=0,
            last_dividends=0,
        )

        # First failure with no prior success leaves last_succeeded_at None.
        t1 = datetime(2026, 10, 6, 10, 0, tzinfo=UTC)
        failed_first = store.record_market_refresh_state(
            conn, checked_at=t1, error="ACME: timed out", closes=1
        )
        assert failed_first == store.MarketRefreshState(
            last_checked_at="2026-10-06T10:00:00Z",
            last_succeeded_at=None,
            last_error="ACME: timed out",
            last_closes=1,
            last_rates=0,
            last_splits=0,
            last_dividends=0,
        )
        assert store.read_market_refresh_state(conn) == failed_first

        # Success updates both timestamps (normalizing non-UTC tz to Z) and clears last_error.
        cet = timezone(timedelta(hours=2))
        t2 = datetime(2026, 10, 6, 14, 30, tzinfo=cet)
        succeeded = store.record_market_refresh_state(
            conn, checked_at=t2, closes=5, rates=4, splits=1, dividends=2
        )
        assert succeeded == store.MarketRefreshState(
            last_checked_at="2026-10-06T12:30:00Z",
            last_succeeded_at="2026-10-06T12:30:00Z",
            last_error=None,
            last_closes=5,
            last_rates=4,
            last_splits=1,
            last_dividends=2,
        )
        assert store.read_market_refresh_state(conn) == succeeded

        # Subsequent failure preserves the prior last_succeeded_at timestamp.
        t3 = datetime(2026, 10, 7, 8, 15, tzinfo=UTC)
        failed_later = store.record_market_refresh_state(
            conn, checked_at=t3, error="USD: no rates", closes=0, rates=0
        )
        assert failed_later == store.MarketRefreshState(
            last_checked_at="2026-10-07T08:15:00Z",
            last_succeeded_at="2026-10-06T12:30:00Z",
            last_error="USD: no rates",
            last_closes=0,
            last_rates=0,
            last_splits=0,
            last_dividends=0,
        )
        assert store.read_market_refresh_state(conn) == failed_later

        # Naive datetimes are refused.
        naive = datetime(2026, 10, 7, 8, 15)  # noqa: DTZ001  # intentionally naive to test guard
        with pytest.raises(ValueError, match="timezone-aware"):
            store.record_market_refresh_state(conn, checked_at=naive)
    finally:
        conn.close()


def test_migration_22_position_cost_scope_default_constraint_and_store_helpers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = db.connect(":memory:")
    try:
        assert _migrate_up_to(conn, monkeypatch, 21) == list(range(1, 22))
        owner = store.ensure_owner(conn, OWNER)
        acct = store.ensure_account(
            conn, owner, name="IBKR USD", kind="broker_cash", currency="USD", source="ibkr"
        )
        widg = store.instrument_id(conn, "WIDG", "ETFs", "USD")
        acme = store.instrument_id(conn, "ACME", "Stocks", "USD")
        # Insert a pre-migration row without scope
        conn.execute(
            "INSERT INTO position_costs "
            "(account_id, instrument_id, cost_nano, currency, date, note, updated_at) "
            "VALUES (?, ?, 500000000000, 'USD', '2025-01-01', 'legacy', '2026-10-01T00:00:00Z')",
            (acct, widg),
        )
        monkeypatch.undo()
        assert db.migrate(conn, NOW) == [22]

        # Pre-existing row defaults to 'position'
        legacy = store.position_cost(conn, acct, widg)
        assert legacy is not None
        assert legacy.scope == "position"

        # Invalid scope value is refused by CHECK constraint
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            conn.execute(
                "INSERT INTO position_costs "
                "(account_id, instrument_id, cost_nano, currency, date, note, updated_at, scope) "
                "VALUES (?, ?, 1000000000, 'USD', NULL, '', '2026-10-01T00:00:00Z', 'bogus')",
                (acct, acme),
            )

        # Round-trip 'opening' scope across set/get/dict/list helpers
        store.set_position_cost(
            conn,
            acct,
            acme,
            cost=Decimal(10000),
            currency="USD",
            day=date(2024, 6, 1),
            note="prior shares",
            updated_at="2026-10-06T12:00:00+00:00",
            scope="opening",
        )
        opened = store.position_cost(conn, acct, acme)
        assert opened is not None
        assert opened.scope == "opening"
        all_costs = store.position_costs(conn, owner)
        assert all_costs[acct, widg].scope == "position"
        assert all_costs[acct, acme].scope == "opening"
        listed = {row.symbol: row.scope for row in store.list_position_costs(conn, owner)}
        assert listed == {"ACME": "opening", "WIDG": "position"}
    finally:
        conn.close()
