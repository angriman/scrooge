"""The app over a copy of the database (`serve: {read_only: true}`): it shows, and changes
nothing, wherever the copy lies."""

import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from scrooge import backups, importing
from scrooge.storage import db
from scrooge.web import app as webapp
from tests.web.builders import BUILT, SITE, household
from tests.web.test_login import STORED, sign_in

READS = [  # in francs, the one currency of these rows: no exchange rate is needed
    "/api/session",
    "/api/overview?currency=CHF",
    "/api/networth?currency=CHF",
    "/api/holdings?currency=CHF",
    "/api/holdings/costs",
    "/api/settings/instruments",
    "/api/cashflow?currency=CHF",
    "/api/cashflow/compare?currency=CHF",
    "/api/statements",
    "/api/transactions",
    "/api/sources",
    "/api/prices/status",
    "/api/settings/system",
    "/transactions.csv",
    "/static/login.css",
]


def fill(path: Path) -> None:
    """Lukas: August committed, September staged. Anna: September staged."""
    household(path)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "copy" / "scrooge.db"
    path.parent.mkdir()
    fill(path)
    return path


@pytest.fixture
def client(database: Path) -> TestClient:
    app = webapp.create_app(database, read_only=True)
    return TestClient(app, base_url=SITE, follow_redirects=False)


@pytest.fixture
def locked(database: Path) -> Iterator[Path]:
    """The copy where nothing can be written, neither the file nor a file next to it."""
    database.chmod(0o444)
    database.parent.chmod(0o555)
    yield database
    database.parent.chmod(0o755)
    database.chmod(0o644)


def test_a_copy_has_no_import_api_and_reports_read_only(client: TestClient) -> None:
    assert client.get("/api/session").json()["read_only"] is True
    assert client.get("/api/import").status_code == 404


def test_a_copy_behind_a_password_asks_for_it_before_it_refuses(database: Path) -> None:
    app = webapp.create_app(database, password=STORED, names=["scrooge.home"], read_only=True)
    client = TestClient(app, base_url=SITE, follow_redirects=False)
    headers = {"x-token": app.state.token}
    unknown = client.post(
        "/api/settings/preferences", json={"currency_display": "code"}, headers=headers
    )
    assert unknown.status_code == 401
    assert sign_in(client).status_code == 303
    for path in READS:
        assert client.get(path).status_code == 200, path
    refused = client.post(
        "/api/settings/preferences", json={"currency_display": "code"}, headers=headers
    )
    assert refused.status_code == 403
    out = client.post("/logout", data={"token": app.state.token})
    assert (out.status_code, out.headers["location"]) == (303, "/login")
    assert client.get("/api/session").status_code == 401


@pytest.mark.parametrize("path", READS)
def test_a_copy_is_read_where_nothing_can_be_written(locked: Path, path: str) -> None:
    assert not os.access(locked.parent, os.W_OK)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        sqlite3.connect(locked).execute("CREATE TABLE written (x INTEGER)")
    client = TestClient(webapp.create_app(locked, read_only=True), base_url=SITE)
    assert client.get(path).status_code == 200
    assert [file.name for file in locked.parent.iterdir()] == ["scrooge.db"]


def test_a_copy_replaced_while_the_app_runs_is_what_the_next_request_shows(
    client: TestClient, database: Path, tmp_path: Path
) -> None:
    assert client.get("/api/statements").json()["accounts"]
    newer = tmp_path / "newer.db"  # as `scrooge publish` brings it: whole, then renamed over
    conn = db.connect(newer)
    db.migrate(conn, BUILT)
    conn.close()
    newer.replace(database)
    assert client.get("/api/statements").json()["accounts"] == []


def test_a_copy_refuses_settings_preferences_updates_and_leaves_config_untouched(
    database: Path, tmp_path: Path
) -> None:
    # Even without a config_path, read_only enforces 403 before 404.
    no_cfg = TestClient(webapp.create_app(database, read_only=True), base_url=SITE)
    no_cfg_token = no_cfg.get("/api/session").json()["token"]
    assert (
        no_cfg.post(
            "/api/settings/preferences",
            json={"currency_display": "code"},
            headers={"x-token": no_cfg_token},
        ).status_code
        == 403
    )

    # With a config_path, read_only reports editable=False, returns 403, and never writes disk.
    cfg = tmp_path / "scrooge.yaml"
    original = f"database: {database}\nui:\n  currency_display: symbol\n"
    cfg.write_text(original, encoding="utf-8")
    with_cfg = TestClient(
        webapp.create_app(database, config_path=cfg, read_only=True),
        base_url=SITE,
    )
    session = with_cfg.get("/api/session").json()
    assert session["has_data"] is True
    assert session["ui"]["onboarding_completed"] is False
    assert session["ui"]["editable"] is False
    assert with_cfg.get("/api/settings/preferences").json()["ui"]["editable"] is False
    assert (
        with_cfg.post(
            "/api/settings/preferences",
            json={"currency_display": "code", "onboarding_completed": True},
            headers={"x-token": session["token"]},
        ).status_code
        == 403
    )
    assert cfg.read_text(encoding="utf-8") == original


def test_a_copy_refuses_settings_config_updates_and_allows_pattern_test(
    database: Path, tmp_path: Path
) -> None:
    posts: list[tuple[str, dict[str, object]]] = [
        ("/api/settings/currencies", {"currency": "CHF"}),
        ("/api/settings/people/default", {"owner": "Lukas"}),
        ("/api/settings/people/add", {"name": "Clara", "patterns": []}),
        ("/api/settings/people/update", {"name": "Lukas", "patterns": ["LUKAS"]}),
        ("/api/settings/people/remove", {"name": "Lukas"}),
        ("/api/settings/categories/unmatched", {"unmatched": "Uncategorized"}),
        ("/api/settings/categories/edit", {"name": "Groceries", "to": "Supermarket"}),
        (
            "/api/settings/categories/reorder",
            {"name": "Groceries", "side": "expenses", "by": 1},
        ),
        ("/api/settings/categories/groups/rename", {"name": "Home", "to": "Housing"}),
        ("/api/settings/categories/groups/merge", {"name": "Clothing", "into": "Shopping"}),
        ("/api/settings/categories/groups/reorder", {"name": "Home", "by": 1}),
    ]

    # Without config_path, read_only still enforces 403 before 404.
    no_cfg = TestClient(webapp.create_app(database, read_only=True), base_url=SITE)
    no_cfg_token = no_cfg.get("/api/session").json()["token"]
    for path, body in posts:
        assert no_cfg.post(path, json=body, headers={"x-token": no_cfg_token}).status_code == 403

    # With config_path, GET reports editable=False, POST returns 403 without writing disk,
    # and /api/settings/people/test remains allowed with valid X-Token.
    cfg = tmp_path / "scrooge.yaml"
    original = (
        f"database: {database}\n"
        "currency: EUR\n"
        "owner: Lukas\n"
        "owners:\n"
        "  Lukas: {match: ['LUKAS MEIER']}\n"
        "unmatched: Uncategorized\n"
    )
    cfg.write_text(original, encoding="utf-8")
    with_cfg = TestClient(
        webapp.create_app(database, config_path=cfg, default_owner="Lukas", read_only=True),
        base_url=SITE,
    )
    token = with_cfg.get("/api/session").json()["token"]
    assert with_cfg.get("/api/settings/currencies").json()["editable"] is False
    assert with_cfg.get("/api/settings/people").json()["editable"] is False
    assert with_cfg.get("/api/settings/categories").json()["unmatched_editable"] is False
    for path, body in posts:
        assert with_cfg.post(path, json=body, headers={"x-token": token}).status_code == 403
    assert cfg.read_text(encoding="utf-8") == original

    tested = with_cfg.get(
        "/api/settings/people/test",
        params={"match": "LUKAS", "sample": "Lukas Meier"},
        headers={"x-token": token},
    )
    assert tested.status_code == 200
    assert tested.json()["sample_matched"] is True


def test_a_copy_refuses_accounts_benchmarks_and_instruments_updates(
    database: Path, tmp_path: Path
) -> None:
    posts: list[tuple[str, dict[str, object]]] = [
        ("/api/settings/accounts/labels", {"labels": [{"account_id": "U1", "label": "IBKR 2"}]}),
        ("/api/settings/accounts/frozen", {"frozen": [{"account": "Migros", "owner": None}]}),
        ("/api/settings/benchmarks", {"benchmarks": ["VT"]}),
        ("/api/settings/instruments/save", {"symbol": "WIDG", "tab": "ETFs"}),
        ("/api/settings/instruments/save", {"symbol": "ACME.RTS", "unpriced": True}),
        ("/api/settings/instruments/remove", {"symbol": "WIDG"}),
        ("/api/import/maturities", {"held": "x"}),
        ("/api/import/resolve", {"held": "x", "instruments": {"WIDG": "ETFs"}}),
        ("/api/logos/fetch", {}),
        ("/api/logos/fetch", {"symbol": "WIDG"}),
    ]

    # Without config_path or instruments_path, read_only still enforces 403 before 404.
    no_paths = TestClient(webapp.create_app(database, read_only=True), base_url=SITE)
    no_paths_token = no_paths.get("/api/session").json()["token"]
    for path, body in posts:
        assert (
            no_paths.post(path, json=body, headers={"x-token": no_paths_token}).status_code == 403
        )

    # With config_path & instruments_path, GET routes still read YAML with editable=False,
    # state.imports stays None, and all POSTs return 403 without writing disk.
    cfg = tmp_path / "scrooge.yaml"
    cfg_text = (
        f"database: {database}\n"
        "account_labels:\n"
        "  U7654321: IBKR 2\n"
        "frozen: [Migros]\n"
        "benchmarks: [VT, ^GSPC]\n"
    )
    cfg.write_text(cfg_text, encoding="utf-8")
    inst = tmp_path / "instruments.yaml"
    inst_text = "instruments:\n  WIDG: {tab: ETFs, price_symbol: WIDG.DE}\n"
    inst.write_text(inst_text, encoding="utf-8")

    app = webapp.create_app(
        database,
        config_path=cfg,
        instruments_path=inst,
        benchmarks=("VT", "^GSPC"),
        read_only=True,
    )
    assert app.state.imports is None
    client = TestClient(app, base_url=SITE)
    token = client.get("/api/session").json()["token"]

    acct_body = client.get("/api/settings/accounts").json()
    assert acct_body["editable"] is False
    assert acct_body["labels"] == [{"account_id": "U7654321", "label": "IBKR 2"}]

    bench_body = client.get("/api/settings/benchmarks").json()
    assert bench_body["editable"] is False
    assert bench_body["benchmarks"] == ["VT", "^GSPC"]

    inst_body = client.get("/api/settings/instruments").json()
    assert inst_body["editable"] is False
    assert inst_body["entries"] == [
        {
            "symbol": "WIDG",
            "tab": "ETFs",
            "ticker": None,
            "maturity": None,
            "price_symbol": "WIDG.DE",
            "unpriced": False,
        }
    ]

    for path, body in posts:
        assert client.post(path, json=body, headers={"x-token": token}).status_code == 403
    assert (
        client.post(
            "/api/import",
            data={"owner": "Lukas"},
            files=[("file", ("notes.txt", b"hello"))],
            headers={"x-token": token},
        ).status_code
        == 403
    )
    assert cfg.read_text(encoding="utf-8") == cfg_text
    assert inst.read_text(encoding="utf-8") == inst_text


def test_a_copy_refuses_manual_cost_basis_updates_and_leaves_db_unchanged(
    client: TestClient, database: Path
) -> None:
    before = database.read_bytes()
    token = str(client.get("/api/session").json()["token"])
    headers = {"x-token": token, "origin": SITE}
    assert (
        client.post(
            "/api/holdings/cost",
            json={
                "owner": "Lukas",
                "account": "IBKR USD",
                "symbol": "WIDG",
                "cost": "500",
                "scope": "opening",
            },
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/holdings/cost/clear",
            json={"owner": "Lukas", "account": "IBKR USD", "symbol": "WIDG"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/accounts/typed",
            json={
                "owner": "Lukas",
                "account": "Typed",
                "day": "2026-08-31",
                "what": "position",
                "symbol": "WIDG",
                "quantity": "10",
                "currency": "USD",
                "cost_amount": "500",
            },
            headers=headers,
        ).status_code
        == 403
    )
    assert database.read_bytes() == before


def test_a_copy_refuses_bulk_category_updates_and_leaves_db_unchanged(
    client: TestClient, database: Path
) -> None:
    before = database.read_bytes()
    token = str(client.get("/api/session").json()["token"])
    rows: list[dict[str, object]] = client.get("/api/transactions").json()["rows"]
    row = next(r for r in rows if r["changeable"])
    headers = {"x-token": token, "origin": SITE}
    assert (
        client.post(
            "/api/transactions/category",
            json={"items": [{"owner": row["owner"], "id": row["id"]}], "category": "Gifts"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/transactions/category",
            json={
                "owner": row["owner"],
                "ids": [row["id"]],
                "category": "Gifts",
                "rule_action": "add",
                "apply_matching": True,
                "direction": "out",
            },
            headers=headers,
        ).status_code
        == 403
    )
    assert database.read_bytes() == before


def test_a_copy_allows_category_preview_without_writing_disk(locked: Path) -> None:
    app = webapp.create_app(locked, read_only=True)
    client = TestClient(app, base_url=SITE)
    rows: list[dict[str, object]] = client.get("/api/transactions").json()["rows"]
    row = next(r for r in rows if r["changeable"])
    res = client.get(
        "/api/transactions/category/preview",
        params={"id": str(row["id"]), "owner": str(row["owner"])},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["can_remember"] is False
    assert body["direction"] in {"in", "out"}
    assert [file.name for file in locked.parent.iterdir()] == ["scrooge.db"]


def test_a_copy_allows_system_health_and_blocks_backup_creation_and_download(
    database: Path, tmp_path: Path
) -> None:
    made = backups.take(database, BUILT)
    rules_path = tmp_path / "rules.yaml"
    rules_path.write_text("rules: []\n", encoding="utf-8")
    setup = importing.Setup([rules_path], tmp_path / "instruments.yaml", {}, {})

    app = webapp.create_app(database, imports=setup, read_only=True)
    assert app.state.imports is None
    assert app.state.doctor_setup == setup
    client = TestClient(app, base_url=SITE, follow_redirects=False)
    token = str(client.get("/api/session").json()["token"])

    system = client.get("/api/settings/system")
    assert system.status_code == 200
    body = system.json()
    assert (body["read_only"], body["can_backup"], body["can_download"]) == (True, False, False)
    assert [entry["filename"] for entry in body["backups"]] == [made.path.name]
    checks = {item["name"]: item for item in body["checks"]}
    assert checks["rules"]["said"] == "0 rules in 1 file"

    assert (
        client.post("/api/settings/system/backup", json={}, headers={"x-token": token}).status_code
        == 403
    )
    assert (
        client.post(
            "/api/settings/system/market-data",
            json={"auto_refresh": False},
            headers={"x-token": token},
        ).status_code
        == 403
    )
    assert client.post("/api/prices/check", json={}, headers={"x-token": token}).status_code == 403
    assert client.get("/api/prices/status").status_code == 200
    assert client.get("/api/prices/status").json()["can_fetch"] is False
    assert client.get("/api/prices/status").json()["editable"] is False
    assert client.get(f"/system/backups/{made.path.name}").status_code == 403

    # Behind a password, unauthenticated backup download redirects to /login before 403.
    guarded = webapp.create_app(database, password=STORED, names=["scrooge.home"], read_only=True)
    guarded_client = TestClient(guarded, base_url=SITE, follow_redirects=False)
    unauth = guarded_client.get(f"/system/backups/{made.path.name}")
    assert unauth.status_code == 303
    assert unauth.headers["location"].startswith("/login?next=")
    assert sign_in(guarded_client).status_code == 303
    assert guarded_client.get(f"/system/backups/{made.path.name}").status_code == 403


def test_a_copy_includes_configured_empty_owners_and_preserves_db_only_replicas(
    locked: Path, tmp_path: Path
) -> None:
    extra = "Elena"
    # Bare DB-only read-only replica preserves DB owners and still rejects unknown owners.
    bare = TestClient(webapp.create_app(locked, read_only=True), base_url=SITE)
    bare_names = [person["name"] for person in bare.get("/api/session").json()["people"]]
    assert bare_names == ["Anna", "Lukas"]
    assert bare.get("/api/overview", params={"owner": extra}).status_code == 404
    assert bare.get("/api/transactions", params={"owner": extra}).status_code == 400

    # Read-only with imports (stored on doctor_setup since state.imports is None) exposes Elena.
    setup = importing.Setup([], tmp_path / "instruments.yaml", {"Lukas": [], extra: []}, {})
    via_setup = TestClient(webapp.create_app(locked, imports=setup, read_only=True), base_url=SITE)
    setup_people = {p["name"]: p for p in via_setup.get("/api/session").json()["people"]}
    assert sorted(setup_people) == ["Anna", extra, "Lukas"]
    assert setup_people[extra] == {
        "name": extra,
        "committed": 0,
        "first": None,
        "last": None,
        "staged": 0,
        "transactions": 0,
        "covered": None,
    }
    assert via_setup.get("/api/overview", params={"owner": extra}).status_code == 200
    assert via_setup.get("/api/transactions", params={"owner": extra}).status_code == 200
    assert via_setup.get("/api/overview", params={"owner": "Nobody"}).status_code == 404

    # Read-only with config_path alone also resolves configured owners without writing the DB.
    cfg = tmp_path / "scrooge.yaml"
    cfg.write_text(f"owners:\n  Lukas: {{}}\n  {extra}: {{}}\n", encoding="utf-8")
    via_cfg = TestClient(webapp.create_app(locked, config_path=cfg, read_only=True), base_url=SITE)
    assert extra in {p["name"] for p in via_cfg.get("/api/session").json()["people"]}
    assert via_cfg.get("/api/statements", params={"owner": extra}).status_code == 200
    assert [file.name for file in locked.parent.iterdir()] == ["scrooge.db"]
