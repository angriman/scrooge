"""Single-flight background market-data refresher (`web/refresher.py`), lifecycle, cooldown,
periodic timer, manual coalescing, post-commit price + logo hooks, and error resilience."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from scrooge import configfile, importing, marketdata, networth, staging
from scrooge.models import CashBalance
from scrooge.prices import History, LogoTarget, rate_symbol
from scrooge.storage import db, logos, store
from scrooge.web import app as webapp
from scrooge.web import refresher
from tests.fakes import FakeLogoSource, FakeSource
from tests.storage.helpers import OWNER, batch, migros, statement, trade
from tests.web.builders import SITE

NOW = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)  # Monday
WEEKEND = datetime(2026, 10, 11, 9, 0, tzinfo=UTC)  # Sunday (yesterday = Saturday 2026-10-10)
SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
    b'<circle cx="8" cy="8" r="6"/></svg>'
)
ALT_SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
    b'<rect width="16" height="16"/></svg>'
)


def _wait_until(predicate: Callable[[], bool], *, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    assert predicate()


def _fx(day: date) -> dict[str, list[tuple[date, str]]]:
    return {rate_symbol(cur, "CHF"): [(day, "0.90")] for cur in networth.CURRENCIES if cur != "CHF"}


def _make_stock_db(
    tmp_path: Path, *, symbol: str = "WIDG", buy_day: date = date(2026, 9, 15)
) -> Path:
    path = tmp_path / "scrooge.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = db.connect(path)
    try:
        db.migrate(conn, NOW)
        bought = trade(
            "0", symbol, "10", date=buy_day, asset_tab="Stocks", source_ref=f"buy-{symbol}"
        )
        balance = CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))
        staging.stage(conn, batch(statement("ibkr", [bought], [balance])), NOW)
        staging.commit(conn, owner=OWNER, now=NOW)
    finally:
        conn.close()
    return path


def _make_chf_only_db(tmp_path: Path) -> Path:
    path = tmp_path / "chf.db"
    conn = db.connect(path)
    try:
        db.migrate(conn, NOW)
        staging.stage(conn, batch(migros("1000", "-20")), NOW)
        staging.commit(conn, owner=OWNER, now=NOW)
    finally:
        conn.close()
    return path


def _read_state(path: Path) -> store.MarketRefreshState | None:
    with db.reading(path) as conn:
        return store.read_market_refresh_state(conn)


class _BlockingSource(FakeSource):
    """FakeSource that pauses inside `history()` until `release` is set."""

    def __init__(self, closes: dict[str, list[tuple[date, str]]]) -> None:
        super().__init__(closes)
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = 0

    def history(self, symbol: str, first: date, last: date) -> History:
        self.calls += 1
        self.entered.set()
        self.release.wait(timeout=5.0)
        return super().history(symbol, first, last)


class _CrashSource(FakeSource):
    def history(self, symbol: str, _first: date, _last: date) -> History:
        msg = f"unexpected boom for {symbol}"
        raise RuntimeError(msg)


class _CrashLogoSource(FakeLogoSource):
    def logo(self, instrument: LogoTarget) -> None:
        msg = f"logo boom for {instrument.symbol}"
        raise RuntimeError(msg)


def test_lifespan_startup_skips_empty_fresh_disabled_and_read_only(tmp_path: Path) -> None:
    # 1. Empty DB: 0 network calls and market_refresh_state stays absent.
    empty = tmp_path / "empty.db"
    db.create(empty, NOW)
    empty_source = FakeSource(_fx(date(2026, 10, 11)))
    with TestClient(
        webapp.create_app(empty, clock=lambda: NOW, price_source=empty_source), base_url=SITE
    ) as client:
        assert client.get("/api/prices/status").status_code == 200
        time.sleep(0.05)
    assert empty_source.asked == []
    assert _read_state(empty) is None

    # 2. Populated DB with background_refresh=False, read_only=True, or auto_refresh=False: 0 calls.
    db_path = _make_stock_db(tmp_path)
    for kwargs in (
        {"background_refresh": False},
        {"read_only": True},
        {"prices_config": configfile.PricesConfig(auto_refresh=False)},
    ):
        src = FakeSource({"WIDG": [(date(2026, 10, 11), "55")], **_fx(date(2026, 10, 11))})
        with TestClient(
            webapp.create_app(db_path, clock=lambda: NOW, price_source=src, **kwargs),
            base_url=SITE,
        ) as client:
            assert client.get("/api/prices/status").status_code == 200
            time.sleep(0.05)
        assert src.asked == []
    assert _read_state(db_path) is None

    # 3. Startup refreshes stale DB, then next restart sees it fresh through yesterday -> 0 calls.
    source1 = FakeSource({"WIDG": [(date(2026, 10, 11), "55")], **_fx(date(2026, 10, 11))})
    logo_src = FakeLogoSource({"WIDG": SVG})
    app1 = webapp.create_app(db_path, clock=lambda: NOW, price_source=source1, logo_source=logo_src)
    with TestClient(app1, base_url=SITE):
        _wait_until(
            lambda: _read_state(db_path) is not None and not app1.state.refresher.refreshing
        )
    state = _read_state(db_path)
    assert state is not None
    assert state.last_closes == 1
    assert state.last_rates == 4
    assert state.last_error is None
    assert logo_src.asked == []  # auto_logos never runs on startup

    source2 = FakeSource({"WIDG": [(date(2026, 10, 11), "55")], **_fx(date(2026, 10, 11))})
    with TestClient(
        webapp.create_app(db_path, clock=lambda: NOW, price_source=source2), base_url=SITE
    ):
        time.sleep(0.05)
    assert source2.asked == []


def test_weekend_cooldown_and_next_day_reset(tmp_path: Path) -> None:
    db_path = _make_stock_db(tmp_path)
    friday = date(2026, 10, 9)
    now = [WEEKEND]
    seed_src = FakeSource({"WIDG": [(friday, "55")], **_fx(friday)})
    conn = db.connect(db_path)
    try:
        marketdata.refresh(
            conn,
            seed_src,
            through=friday,
            now=datetime(2026, 10, 10, 8, 0, tzinfo=UTC),
            currencies=networth.CURRENCIES,
        )
    finally:
        conn.close()

    # First Sunday start: latest_day is Friday < Saturday -> checks Yahoo once, gets 0 new rows.
    sun1 = FakeSource({"WIDG": [], **_fx(friday)})
    app1 = webapp.create_app(db_path, clock=lambda: now[0], price_source=sun1)
    with TestClient(app1, base_url=SITE):
        _wait_until(
            lambda: (
                (_st := _read_state(db_path)) is not None
                and _st.last_checked_at == "2026-10-11T09:00:00Z"
                and not app1.state.refresher.refreshing
            )
        )
    assert len(sun1.asked) > 0

    # Restart 1 hour later on the same Sunday: 4h cooldown blocks Yahoo calls completely.
    now[0] = WEEKEND + timedelta(hours=1)
    sun2 = FakeSource({"WIDG": [], **_fx(friday)})
    with TestClient(
        webapp.create_app(db_path, clock=lambda: now[0], price_source=sun2), base_url=SITE
    ):
        time.sleep(0.05)
    assert sun2.asked == []

    # Restart 4 hours later: cooldown expired -> checks again.
    now[0] = WEEKEND + timedelta(hours=4)
    sun3 = FakeSource({"WIDG": [], **_fx(friday)})
    app3 = webapp.create_app(db_path, clock=lambda: now[0], price_source=sun3)
    with TestClient(app3, base_url=SITE):
        _wait_until(
            lambda: (
                (_st := _read_state(db_path)) is not None
                and _st.last_checked_at == "2026-10-11T13:00:00Z"
                and not app3.state.refresher.refreshing
            )
        )
    assert len(sun3.asked) > 0

    # Error late Sunday enters cooldown, then crossing to Monday 01:00 UTC resets for new day.
    now[0] = datetime(2026, 10, 11, 23, 0, tzinfo=UTC)
    app_err = webapp.create_app(db_path, clock=lambda: now[0], price_source=FakeSource({}))
    with TestClient(app_err, base_url=SITE):
        _wait_until(
            lambda: (
                (_st := _read_state(db_path)) is not None
                and _st.last_checked_at == "2026-10-11T23:00:00Z"
                and _st.last_error is not None
            )
        )

    now[0] = datetime(2026, 10, 12, 1, 0, tzinfo=UTC)
    mon = FakeSource({"WIDG": [(date(2026, 10, 11), "56")], **_fx(date(2026, 10, 11))})
    app_mon = webapp.create_app(db_path, clock=lambda: now[0], price_source=mon)
    with TestClient(app_mon, base_url=SITE):
        _wait_until(
            lambda: (
                (_st := _read_state(db_path)) is not None
                and _st.last_checked_at == "2026-10-12T01:00:00Z"
                and _st.last_error is None
            )
        )
    assert len(mon.asked) > 0


def test_chf_only_database_cooldown_window(tmp_path: Path) -> None:
    chf_db = _make_chf_only_db(tmp_path)
    chf_now = [NOW]
    chf_app = webapp.create_app(
        chf_db, clock=lambda: chf_now[0], price_source=FakeSource({}), benchmarks=()
    )
    conn = db.connect(chf_db)
    try:
        with db.transaction(conn):
            store.record_market_refresh_state(conn, checked_at=NOW)
    finally:
        conn.close()
    assert chf_app.state.refresher._should_background_refresh() is False
    chf_now[0] = NOW + timedelta(hours=1)
    assert chf_app.state.refresher._should_background_refresh() is False
    chf_now[0] = NOW + timedelta(hours=4)
    assert chf_app.state.refresher._should_background_refresh() is True


def test_periodic_loop_and_dynamic_config_wake_and_clean_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(refresher, "INTERVAL_SECONDS", {"6h": 0.05, "12h": 0.2, "24h": 60.0})
    db_path = _make_stock_db(tmp_path)
    cfg = tmp_path / "scrooge.yaml"
    cfg.write_text(
        f"database: {db_path}\nprices:\n  auto_refresh: false\n  refresh_interval: 24h\n",
        encoding="utf-8",
    )
    now = [NOW]
    source = FakeSource({"WIDG": [(date(2026, 10, 11), "55")], **_fx(date(2026, 10, 11))})
    logo_src = FakeLogoSource({"WIDG": SVG})
    app = webapp.create_app(
        db_path,
        clock=lambda: now[0],
        config_path=cfg,
        price_source=source,
        logo_source=logo_src,
        prices_config=configfile.PricesConfig(auto_refresh=False, refresh_interval="24h"),
    )
    with TestClient(app, base_url=SITE) as client:
        token = str(client.get("/api/session").json()["token"])
        time.sleep(0.08)
        assert source.asked == []

        # Flipping auto_refresh false -> true wakes the loop and runs a check immediately.
        res = client.post(
            "/api/settings/system/market-data",
            json={"auto_refresh": True, "refresh_interval": "24h"},
            headers={"x-token": token},
        )
        assert res.status_code == 200
        _wait_until(lambda: _read_state(db_path) is not None and not app.state.refresher.refreshing)
        assert len(source.asked) > 0
        assert logo_src.asked == []

        # Advance clock by 1 day and shorten interval 24h -> 6h (0.05s): wakes immediately.
        calls_before = len(source.asked)
        now[0] = NOW + timedelta(days=1)
        source.closes["WIDG"].append((date(2026, 10, 12), "56"))
        for cur in networth.CURRENCIES:
            if cur != "CHF":
                source.closes[rate_symbol(cur, "CHF")].append((date(2026, 10, 12), "0.91"))
        res2 = client.post(
            "/api/settings/system/market-data",
            json={"refresh_interval": "6h"},
            headers={"x-token": token},
        )
        assert res2.status_code == 200
        _wait_until(
            lambda: (
                len(source.asked) > calls_before
                and (_st := _read_state(db_path)) is not None
                and _st.last_checked_at == "2026-10-13T09:00:00Z"
            )
        )
        assert logo_src.asked == []
    assert app.state.refresher.refreshing is False


def test_single_flight_coalesces_background_and_manual_and_serializes_compare(
    tmp_path: Path,
) -> None:
    db_path = _make_stock_db(tmp_path)
    source = _BlockingSource(
        {
            "WIDG": [(date(2026, 10, 11), "55")],
            "GLD": [(date(2026, 9, 15), "200"), (date(2026, 10, 11), "210")],
            **_fx(date(2026, 10, 11)),
        }
    )
    app = webapp.create_app(db_path, clock=lambda: NOW, price_source=source)
    with TestClient(app, base_url=SITE) as client:
        assert source.entered.wait(timeout=3.0)
        status_mid = client.get("/api/prices/status").json()
        assert status_mid["refreshing"] is True
        session_mid = client.get("/api/session").json()
        assert session_mid["prices_status"]["refreshing"] is True
        token = str(session_mid["token"])

        nudge = client.post("/api/prices/check", headers={"x-token": token})
        assert nudge.status_code == 200
        assert nudge.json()["started"] is False
        assert nudge.json()["refreshing"] is True

        results: dict[str, dict[str, object]] = {}

        def call_manual() -> None:
            results["manual"] = client.post("/api/prices", headers={"x-token": token}).json()

        def call_compare() -> None:
            results["compare"] = client.post(
                "/api/prices", json={"compare": ["gold"]}, headers={"x-token": token}
            ).json()

        t_manual = threading.Thread(target=call_manual)
        t_compare = threading.Thread(target=call_compare)
        t_manual.start()
        t_compare.start()
        time.sleep(0.05)
        source.release.set()
        t_manual.join(timeout=5.0)
        t_compare.join(timeout=5.0)

        assert results["manual"] == {
            "closes": 1,
            "rates": 4,
            "splits": 0,
            "dividends": 0,
            "errors": [],
        }
        assert results["compare"]["closes"] == 2
        assert results["compare"]["errors"] == []
        assert sum(1 for sym, _, _ in source.asked if sym == "WIDG") == 1
        assert sum(1 for sym, _, _ in source.asked if sym == "GLD") == 1


def test_background_errors_recorded_without_crashing_refresher(tmp_path: Path) -> None:
    db_path = _make_stock_db(tmp_path)
    bad_inst = tmp_path / "instruments.yaml"
    bad_inst.write_text("instruments: [\n", encoding="utf-8")
    app = webapp.create_app(
        db_path, clock=lambda: NOW, instruments_path=bad_inst, price_source=FakeSource({})
    )
    with TestClient(app, base_url=SITE):
        _wait_until(lambda: _read_state(db_path) is not None and not app.state.refresher.refreshing)
    st = _read_state(db_path)
    assert st is not None
    assert st.last_error is not None
    assert "instruments.yaml" in st.last_error

    db_path2 = _make_stock_db(tmp_path / "sub")
    app2 = webapp.create_app(db_path2, clock=lambda: NOW, price_source=_CrashSource())
    with TestClient(app2, base_url=SITE):
        _wait_until(
            lambda: _read_state(db_path2) is not None and not app2.state.refresher.refreshing
        )
    st2 = _read_state(db_path2)
    assert st2 is not None
    assert st2.last_error is not None
    assert "unexpected boom" in st2.last_error


def _setup_commit_fixture(
    tmp_path: Path,
) -> tuple[Path, importing.Setup, webapp.Rules]:
    db_path = tmp_path / "scrooge.db"
    db.create(db_path, NOW)
    rules_path = tmp_path / "rules.yaml"
    rules_path.write_text("rules: []\n", encoding="utf-8")
    inst_path = tmp_path / "instruments.yaml"
    inst_path.write_text(
        "instruments:\n  WIDG: {tab: ETFs}\n  ACME: {tab: Stocks}\n  KEEP: {tab: Stocks}\n",
        encoding="utf-8",
    )
    setup = importing.Setup([rules_path], inst_path, {OWNER: []}, {})
    rules = webapp.Rules(rules_path, {OWNER: []})
    conn = db.connect(db_path)
    try:
        bought_keep = trade(
            "0", "KEEP", "1", date=date(2026, 9, 10), asset_tab="Stocks", source_ref="k1"
        )
        staging.stage(
            conn,
            batch(
                statement(
                    "ibkr",
                    [bought_keep],
                    [CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))],
                )
            ),
            NOW,
        )
        staging.commit(conn, owner=OWNER, now=NOW)
        logos.add(conn, "KEEP", ALT_SVG, "custom.svg", NOW)
        with db.transaction(conn):
            store.record_market_refresh_state(conn, checked_at=NOW - timedelta(minutes=10))
        bought_widg = trade(
            "0",
            "WIDG",
            "5",
            date=date(2026, 10, 2),
            asset_tab="ETFs",
            source_file="ibkr-oct.csv",
            source_ref="w1",
        )
        staging.stage(
            conn,
            batch(
                statement(
                    "ibkr",
                    [bought_widg],
                    [CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))],
                    filename="ibkr-oct.csv",
                    month=date(2026, 10, 1),
                    end=date(2026, 10, 10),
                ),
                month=date(2026, 10, 1),
                end=date(2026, 10, 10),
            ),
            NOW,
        )
    finally:
        conn.close()
    return db_path, setup, rules


def test_post_commit_and_typed_honor_defer_background_and_bypass_cooldown(tmp_path: Path) -> None:
    db_path, setup, rules = _setup_commit_fixture(tmp_path)
    price_src = FakeSource(
        {
            "KEEP": [(date(2026, 10, 11), "10")],
            "WIDG": [(date(2026, 10, 11), "55")],
            "ACME": [(date(2026, 10, 11), "25")],
            **_fx(date(2026, 10, 11)),
        }
    )
    logo_src = FakeLogoSource({"KEEP": SVG, "WIDG": SVG, "ACME": SVG})
    app = webapp.create_app(
        db_path,
        clock=lambda: NOW,
        rules=rules,
        imports=setup,
        price_source=price_src,
        logo_source=logo_src,
    )

    with TestClient(app, base_url=SITE) as client:
        token = str(client.get("/api/session").json()["token"])
        headers = {"x-token": token}
        time.sleep(0.05)  # cooldown prevented startup fetch
        assert price_src.asked == []
        assert logo_src.asked == []

        # Invalid defer_background on /api/import/categories -> 409; commit=False triggers nothing.
        assert (
            client.post(
                "/api/import/categories",
                json={"owner": OWNER, "choices": [], "commit": False, "defer_background": "yes"},
                headers=headers,
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/import/categories",
                json={"owner": OWNER, "choices": [], "commit": False},
                headers=headers,
            ).status_code
            == 200
        )
        # Commit with defer_background=True commits cleanly without firing prices or logos.
        deferred = client.post(
            "/api/import/categories",
            json={"owner": OWNER, "choices": [], "commit": True, "defer_background": True},
            headers=headers,
        )
        assert deferred.status_code == 200
        assert deferred.json()["committed"] == 1

        # Typed: bad defer_background -> 400; defer_background=True & remove=True trigger nothing.
        base_typed = {
            "owner": OWNER,
            "account": "Typed",
            "day": "2026-09-20",
            "what": "position",
            "symbol": "ACME",
            "quantity": "3",
            "currency": "USD",
        }
        assert (
            client.post(
                "/api/accounts/typed",
                json={**base_typed, "defer_background": "nope"},
                headers=headers,
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/accounts/typed",
                json={**base_typed, "defer_background": True},
                headers=headers,
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/accounts/typed",
                json={**base_typed, "remove": True},
                headers=headers,
            ).status_code
            == 200
        )
        time.sleep(0.05)
        assert price_src.asked == []
        assert logo_src.asked == []

        # Normal typed save bypasses cooldown and triggers both prices and auto_logos.
        assert (
            client.post("/api/accounts/typed", json=base_typed, headers=headers).status_code == 200
        )
        _wait_until(
            lambda: (
                (_st := _read_state(db_path)) is not None
                and _st.last_checked_at == "2026-10-12T09:00:00Z"
                and not app.state.refresher.refreshing
            )
        )
        _wait_until(lambda: len(logo_src.asked) >= 2)
        with db.reading(db_path) as conn:
            kept = store.logo(conn, "KEEP")
            widg = store.logo(conn, "WIDG")
            acme = store.logo(conn, "ACME")
        assert kept is not None
        assert kept.image == ALT_SVG  # custom logo preserved
        assert widg is not None
        assert widg.image == SVG
        assert acme is not None
        assert acme.image == SVG


def test_post_commit_triggers_prices_and_survives_logo_errors(tmp_path: Path) -> None:
    db_path, setup, rules = _setup_commit_fixture(tmp_path)
    price_src = FakeSource(
        {
            "KEEP": [(date(2026, 10, 11), "10")],
            "WIDG": [(date(2026, 10, 11), "55")],
            **_fx(date(2026, 10, 11)),
        }
    )
    app = webapp.create_app(
        db_path,
        clock=lambda: NOW,
        rules=rules,
        imports=setup,
        price_source=price_src,
        logo_source=_CrashLogoSource(),
    )
    with TestClient(app, base_url=SITE) as client:
        token = str(client.get("/api/session").json()["token"])
        committed = client.post(
            "/api/import/categories",
            json={"owner": OWNER, "choices": [], "commit": True},
            headers={"x-token": token},
        )
        assert committed.status_code == 200
        assert committed.json()["committed"] == 1
        _wait_until(
            lambda: (
                any(sym == "WIDG" for sym, _, _ in price_src.asked)
                and not app.state.refresher.refreshing
            )
        )


def _logo_count(path: Path, *symbols: str) -> int:
    with db.reading(path) as conn:
        digests = store.logo_digests(conn)
    return sum(1 for sym in symbols if sym in digests)


def test_rapid_back_to_back_typed_saves_coalesce_reruns_for_prices_and_logos(
    tmp_path: Path,
) -> None:
    db_path, setup, rules = _setup_commit_fixture(tmp_path)
    price_src = _BlockingSource(
        {
            "KEEP": [(date(2026, 10, 11), "10")],
            "ACME": [(date(2026, 10, 11), "25")],
            "WIDG": [(date(2026, 10, 11), "55")],
            **_fx(date(2026, 10, 11)),
        }
    )
    logo_entered = threading.Event()
    logo_release = threading.Event()

    def on_logo(_target: LogoTarget) -> None:
        logo_entered.set()
        logo_release.wait(timeout=5.0)

    logo_src = FakeLogoSource({"ACME": SVG, "WIDG": SVG}, on_lookup=on_logo)
    app = webapp.create_app(
        db_path,
        clock=lambda: NOW,
        rules=rules,
        imports=setup,
        price_source=price_src,
        logo_source=logo_src,
    )
    with TestClient(app, base_url=SITE) as client:
        token = str(client.get("/api/session").json()["token"])
        headers = {"x-token": token}
        r1 = client.post(
            "/api/accounts/typed",
            json={
                "owner": OWNER,
                "account": "Typed",
                "day": "2026-09-20",
                "what": "position",
                "symbol": "ACME",
                "quantity": "2",
                "currency": "USD",
            },
            headers=headers,
        )
        assert r1.status_code == 200
        assert price_src.entered.wait(timeout=3.0)
        assert logo_entered.wait(timeout=3.0)

        r2 = client.post(
            "/api/accounts/typed",
            json={
                "owner": OWNER,
                "account": "Typed",
                "day": "2026-09-21",
                "what": "position",
                "symbol": "WIDG",
                "quantity": "3",
                "currency": "USD",
            },
            headers=headers,
        )
        assert r2.status_code == 200
        price_src.release.set()
        logo_release.set()

        _wait_until(
            lambda: (
                any(sym == "WIDG" for sym, _, _ in price_src.asked)
                and not app.state.refresher.refreshing
            )
        )
        _wait_until(lambda: _logo_count(db_path, "ACME", "WIDG") == 2)


def test_check_prices_supports_deferred_cooldown_bypass_and_logos(tmp_path: Path) -> None:
    db_path, setup, rules = _setup_commit_fixture(tmp_path)
    price_src = FakeSource(
        {
            "KEEP": [(date(2026, 10, 11), "10")],
            "WIDG": [(date(2026, 10, 11), "55")],
            **_fx(date(2026, 10, 11)),
        }
    )
    logo_src = FakeLogoSource({"KEEP": SVG, "WIDG": SVG})
    app = webapp.create_app(
        db_path,
        clock=lambda: NOW,
        rules=rules,
        imports=setup,
        price_source=price_src,
        logo_source=logo_src,
    )

    with TestClient(app, base_url=SITE) as client:
        token = str(client.get("/api/session").json()["token"])
        headers = {"x-token": token}
        time.sleep(0.05)  # cooldown prevented startup fetch
        assert price_src.asked == []
        assert logo_src.asked == []

        # Commit in /welcome Step 2 with defer_background=True: zero fetches fire.
        deferred = client.post(
            "/api/import/categories",
            json={"owner": OWNER, "choices": [], "commit": True, "defer_background": True},
            headers=headers,
        )
        assert deferred.status_code == 200
        assert deferred.json()["committed"] == 1
        time.sleep(0.05)
        assert price_src.asked == []
        assert logo_src.asked == []

        # Plain check respects the 4h cooldown and does not trigger logos.
        normal = client.post("/api/prices/check", json={}, headers=headers)
        assert normal.status_code == 200
        assert normal.json()["started"] is False
        assert price_src.asked == []
        assert logo_src.asked == []

        # Deferred onboarding completion check bypasses cooldown and fetches prices + missing logos.
        catch_up = client.post(
            "/api/prices/check",
            json={"prices": True, "logos": True, "deferred": True},
            headers=headers,
        )
        assert catch_up.status_code == 200
        assert catch_up.json()["started"] is True
        _wait_until(
            lambda: (
                any(sym == "WIDG" for sym, _, _ in price_src.asked)
                and not app.state.refresher.refreshing
            )
        )
        _wait_until(lambda: _logo_count(db_path, "WIDG") == 1)
        with db.reading(db_path) as conn:
            kept = store.logo(conn, "KEEP")
            widg = store.logo(conn, "WIDG")
        assert kept is not None
        assert kept.image == ALT_SVG  # custom logo untouched
        assert widg is not None
        assert widg.image == SVG


def test_check_prices_logo_only_and_auto_logos_opt_out(tmp_path: Path) -> None:
    db_path = _make_stock_db(tmp_path)
    price_src = FakeSource({"WIDG": [(date(2026, 10, 11), "55")], **_fx(date(2026, 10, 11))})
    logo_src = FakeLogoSource({"WIDG": SVG})
    app = webapp.create_app(
        db_path,
        clock=lambda: NOW,
        price_source=price_src,
        logo_source=logo_src,
        prices_config=configfile.PricesConfig(auto_refresh=False, auto_logos=False),
    )

    with TestClient(app, base_url=SITE) as client:
        token = str(client.get("/api/session").json()["token"])
        headers = {"x-token": token}

        # auto_logos=False -> logos-only check does not start.
        skipped = client.post(
            "/api/prices/check",
            json={"prices": False, "logos": True},
            headers=headers,
        )
        assert skipped.status_code == 200
        assert skipped.json()["started"] is False
        assert price_src.asked == []
        assert logo_src.asked == []

        # Enable auto_logos: logos-only check fetches missing logos without touching price_source.
        app.state.prices_config = configfile.PricesConfig(auto_refresh=False, auto_logos=True)
        started = client.post(
            "/api/prices/check",
            json={"prices": False, "logos": True},
            headers=headers,
        )
        assert started.status_code == 200
        assert started.json()["started"] is True
        assert started.json()["refreshing"] is False
        _wait_until(lambda: _logo_count(db_path, "WIDG") == 1)
        assert price_src.asked == []
