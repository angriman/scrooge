"""Tests for the web read cache (`scrooge.web.cache`)."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import pytest

from scrooge.storage import db
from scrooge.web import cache

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)


def test_db_stamp_missing_returns_empty(tmp_path: Path) -> None:
    assert cache.db_stamp(tmp_path / "missing.db") == ()


def test_db_stamp_changes_on_commit(tmp_path: Path) -> None:
    db_path = tmp_path / "scrooge.db"
    db.create(db_path, NOW)
    first = cache.db_stamp(db_path)
    assert first
    conn = db.connect(db_path)
    try:
        with db.transaction(conn):
            conn.execute("INSERT INTO owners (name) VALUES (?)", ("Lukas",))
    finally:
        conn.close()
    second = cache.db_stamp(db_path)
    assert second
    assert second != first


def test_db_stamp_tracks_wal_file(tmp_path: Path) -> None:
    db_path = tmp_path / "scrooge.db"
    db.create(db_path, NOW)
    without_wal = cache.db_stamp(db_path)
    wal = db_path.with_name(f"{db_path.name}-wal")
    wal.write_bytes(b"wal")
    with_wal = cache.db_stamp(db_path)
    assert with_wal != without_wal


def test_read_cache_hits_and_invalidates_on_stamp() -> None:
    rc = cache.ReadCache()
    calls = 0

    def compute() -> int:
        nonlocal calls
        calls += 1
        return calls * 10

    assert rc.get_or_compute((), "k", compute) == 10
    assert rc.get_or_compute((), "k", compute) == 20  # empty stamp never caches

    assert rc.get_or_compute(("s1",), "k", compute) == 30
    assert rc.get_or_compute(("s1",), "k", compute) == 30  # cache hit
    assert rc.get_or_compute(("s2",), "k", compute) == 40  # new stamp invalidates
    assert calls == 4


def test_read_cache_deduplicates_concurrent_misses() -> None:
    rc = cache.ReadCache()
    calls = 0
    started = threading.Event()
    release = threading.Event()

    def slow_compute() -> str:
        nonlocal calls
        calls += 1
        started.set()
        release.wait(timeout=2)
        return "value"

    results: list[str] = []

    def worker() -> None:
        results.append(rc.get_or_compute(("s1",), "k", slow_compute))

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    started.wait(timeout=2)
    t2.start()
    release.set()
    t1.join(timeout=2)
    t2.join(timeout=2)
    assert results == ["value", "value"]
    assert calls == 1


def test_read_cache_does_not_cache_errors_and_caps_size() -> None:
    rc = cache.ReadCache()

    def failing() -> int:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        rc.get_or_compute(("s1",), "bad", failing)

    assert rc.get_or_compute(("s1",), "bad", lambda: 7) == 7

    def make_val(n: int) -> int:
        return n

    for i in range(cache._MAX_ENTRIES + 5):
        assert rc.get_or_compute(("s1",), ("item", i), partial(make_val, i)) == i
