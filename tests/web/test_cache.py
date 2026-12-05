"""Tests for the web read cache (`scrooge.web.cache`)."""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, date, datetime
from functools import partial
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from scrooge import networth, staging
from scrooge.storage import db
from scrooge.web import app as webapp
from scrooge.web import cache
from tests.storage.helpers import OWNER, PARTNER, txn
from tests.web.builders import AUGUST_DAYS, SITE, close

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

    for i in range(cache._MAX_ENTRIES):
        assert rc.get_or_compute(("s1",), ("item", i), partial(make_val, i)) == i

    calls = 0

    def recompute() -> int:
        nonlocal calls
        calls += 1
        return -1

    assert rc.get_or_compute(("s1",), ("item", 0), recompute) == 0
    assert rc.get_or_compute(("s1",), ("item", "overflow"), lambda: 999) == 999
    assert rc.get_or_compute(("s1",), ("item", 0), recompute) == 0
    assert calls == 0
    assert rc.get_or_compute(("s1",), ("item", 1), recompute) == -1
    assert calls == 1
    assert rc._inflight == {}


def test_read_cache_retired_stamp_does_not_rollback_newer_stamp() -> None:
    rc = cache.ReadCache()
    entered_outer = threading.Event()
    proceed_outer = threading.Event()

    def outer_s1() -> str:
        entered_outer.set()
        proceed_outer.wait(timeout=2)
        inner = rc.get_or_compute(("s1",), "inner", lambda: "inner-s1")
        return f"outer-{inner}"

    out: list[str] = []
    t = threading.Thread(target=lambda: out.append(rc.get_or_compute(("s1",), "outer", outer_s1)))
    t.start()
    entered_outer.wait(timeout=2)

    assert rc.get_or_compute(("s2",), "fresh", lambda: "v2") == "v2"
    proceed_outer.set()
    t.join(timeout=2)

    assert out == ["outer-inner-s1"]
    assert rc._stamp == ("s2",)
    assert rc._inflight == {}
    fresh_hits = 0

    def unexpected() -> str:
        nonlocal fresh_hits
        fresh_hits += 1
        return "recomputed"

    assert rc.get_or_compute(("s2",), "fresh", unexpected) == "v2"
    assert fresh_hits == 0


def test_api_shares_market_and_valuation_across_tabs_and_owners(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "scrooge.db"
    conn = db.connect(db_path)
    db.migrate(conn, NOW)
    close(
        conn,
        OWNER,
        AUGUST_DAYS,
        ("migros", [txn("-45.20", date=date(2026, 8, 3), source_ref="1")]),
        opening="500",
    )
    close(
        conn,
        PARTNER,
        AUGUST_DAYS,
        ("migros", [txn("-20.00", date=date(2026, 8, 5), source_ref="2")]),
        opening="300",
    )
    conn.close()

    market_calls = 0
    orig_market = networth.load_market_data

    def counted_market(c: sqlite3.Connection) -> networth.MarketData:
        nonlocal market_calls
        market_calls += 1
        return orig_market(c)

    monkeypatch.setattr(networth, "load_market_data", counted_market)

    value_calls: list[str | None] = []
    orig_value = networth.value

    def counted_value(
        c: sqlite3.Connection,
        owner: str | None,
        *,
        market: networth.MarketData | None = None,
    ) -> networth.Valued | None:
        value_calls.append(owner)
        return orig_value(c, owner, market=market)

    monkeypatch.setattr(networth, "value", counted_value)

    app = webapp.create_app(db_path, clock=lambda: NOW, currency="CHF")
    client = TestClient(app, base_url=SITE)

    endpoints = [
        "/api/overview?currency=CHF",
        "/api/networth?currency=CHF&by=asset",
        "/api/month?currency=CHF",
        "/api/attention?currency=CHF&recurring=1",
        "/api/holdings?currency=CHF",
        "/api/pensions?currency=CHF",
        "/api/debt?currency=CHF",
        "/api/performance?currency=CHF",
        "/api/portfolio-performance?currency=CHF",
        "/api/cashflow?currency=CHF",
        "/api/recurring?currency=CHF",
        "/api/transactions",
        "/api/statements?currency=CHF",
        "/api/networth/months?currency=CHF",
    ]
    for url in endpoints:
        assert client.get(url).status_code == 200
    for url in endpoints:
        sep = "&" if "?" in url else "?"
        assert client.get(f"{url}{sep}owner={OWNER}").status_code == 200
    for url in endpoints:
        assert client.get(url).status_code == 200

    assert market_calls == 1
    assert value_calls == [None, OWNER]

    conn = db.connect(db_path)
    try:
        row_id = str(conn.execute("SELECT id FROM transactions LIMIT 1").fetchone()[0])
        staging.categorize(
            conn, owner=OWNER, ids=[row_id], category="Rent", now=NOW, remember=None, change=True
        )
    finally:
        conn.close()

    assert client.get("/api/overview?currency=CHF").status_code == 200
    assert market_calls == 2
    assert value_calls == [None, OWNER, None]
