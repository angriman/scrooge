"""The app over a copy of the database (`serve: {read_only: true}`): it shows, and changes
nothing, wherever the copy lies."""

import os
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from scrooge import categories
from scrooge.storage import db
from scrooge.web import app as webapp
from tests.web.builders import BUILT, SITE, committed_files, file_id, household
from tests.web.test_app import text
from tests.web.test_login import STORED, sign_in

COPY = "This is a copy: changes are made on the machine that holds the data."
PAGES = [  # in francs, the one currency of these rows: no exchange rate is needed
    "/?currency=CHF",
    "/networth.json?currency=CHF",
    "/holdings?currency=CHF",
    "/analysis?currency=CHF",
    "/months",
]
MONTHS = ["/months/Lukas/2026-08", "/months/Lukas/2026-09", "/months/Anna/2026-09"]
FORMS = [
    "/import/maturities",
    "/import/save",
    "/import/commit",
    "/import/category",
    "/holdings/logo",
    "/months/Lukas/2026-08/categorize",
    "/months/Lukas/2026-08/category",
    "/statements/1/discard",
    "/statements/1/uncommit",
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


@pytest.mark.parametrize("path", MONTHS)
def test_a_copy_shows_a_month_without_the_forms_that_change_it(
    client: TestClient, path: str
) -> None:
    response = client.get(path)
    assert response.status_code == 200
    page = response.text.partition("<main>")[2]  # the header chooses a currency, nothing more
    assert "<form" not in page
    assert "<button" not in page
    assert "<select" not in page
    assert "Add a category" not in response.text


def test_a_copy_has_no_import_page_and_no_link_to_one(client: TestClient) -> None:
    assert client.get("/import").status_code == 404
    assert "Import</a>" not in client.get("/months").text
    assert client.post("/import", data={"token": "x"}).status_code == 404


def test_a_copy_shows_a_statement_without_the_forms_that_change_it(
    client: TestClient, database: Path
) -> None:
    for committed in (True, False):
        page = client.get(f"/statements/{file_id(database, 'Lukas', committed=committed)}")
        assert page.status_code == 200
        assert "<form" not in page.text.partition("<main>")[2]
        assert "Take it back" not in page.text
        assert "Remove it" not in page.text


def test_a_copy_still_says_how_far_each_account_is_committed(client: TestClient) -> None:
    page = text(client.get("/months").text)
    assert "Lukas Migros Migros Bank account statement 2026-08-31 staged to 2026-09-30" in page
    assert "Committed on 2026-10-08" in text(client.get(f"/statements/{1}").text)


def test_the_app_that_holds_the_data_does_not_call_itself_a_copy(database: Path) -> None:
    client = TestClient(webapp.create_app(database), base_url=SITE)
    assert "<form" in client.get("/import?owner=Lukas").text
    assert "Import</a>" in client.get("/months").text
    assert "copy:" not in client.get("/import?owner=Lukas").text


@pytest.mark.parametrize("path", FORMS)
def test_a_copy_refuses_every_form_that_would_change_it(
    client: TestClient, database: Path, path: str
) -> None:
    before = committed_files(database), database.read_bytes()
    good = {"token": client.app.state.token}  # type: ignore[attr-defined]  # the Starlette app
    form = good | {"id": "x", "category": categories.GIFTS, "remember": "rows", "owner": "Lukas"}
    response = client.post(path, data=form)
    assert response.status_code == 403
    assert response.text == f"{COPY}\n"
    # The token is still asked for first: a page of another site learns nothing either way.
    assert client.post(path, data=form | {"token": "guessed"}).text == "Forbidden"
    elsewhere = client.post(path, data=form, headers={"origin": "https://evil.example"})
    assert elsewhere.text == "Forbidden"
    assert (committed_files(database), database.read_bytes()) == before
    assert [file.name for file in database.parent.iterdir()] == ["scrooge.db"]  # no backup


def test_a_copy_behind_a_password_asks_for_it_before_it_refuses(database: Path) -> None:
    app = webapp.create_app(database, password=STORED, names=["scrooge.home"], read_only=True)
    client = TestClient(app, base_url=SITE, follow_redirects=False)
    form = {"token": app.state.token}
    for path in FORMS:
        unknown = client.post(path, data=form)
        assert (unknown.status_code, unknown.text) == (401, "sign in first\n")
    assert sign_in(client).status_code == 303
    for path in [*PAGES, *MONTHS]:
        assert client.get(path).status_code == 200, path
    for path in FORMS:
        assert client.post(path, data=form).status_code == 403
    page = client.get("/months/Lukas/2026-08").text
    assert page.count('<form method="post"') == 1  # signing out is all that is left to send
    out = client.post("/logout", data=form)
    assert (out.status_code, out.headers["location"]) == (303, "/login")
    assert client.get("/months").status_code == 303


@pytest.mark.parametrize(
    "path", [*PAGES, *MONTHS, "/transactions", "/transactions.csv", "/static/app.css"]
)
def test_a_copy_is_read_where_nothing_can_be_written(locked: Path, path: str) -> None:
    assert not os.access(locked.parent, os.W_OK)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        sqlite3.connect(locked).execute("CREATE TABLE written (x INTEGER)")
    client = TestClient(webapp.create_app(locked, read_only=True), base_url=SITE)
    assert client.get(path).status_code == 200
    assert [file.name for file in locked.parent.iterdir()] == ["scrooge.db"]


def test_a_copy_replaced_while_the_app_runs_is_what_the_next_page_shows(
    client: TestClient, database: Path, tmp_path: Path
) -> None:
    assert "Lukas" in client.get("/months").text
    newer = tmp_path / "newer.db"  # as `scrooge publish` brings it: whole, then renamed over
    conn = db.connect(newer)
    db.migrate(conn, BUILT)
    conn.close()
    newer.replace(database)
    after = client.get("/months").text
    assert "Lukas" not in after
    assert "Nothing is committed yet" in after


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
    assert session["ui"]["editable"] is False
    assert with_cfg.get("/api/settings/preferences").json()["ui"]["editable"] is False
    assert (
        with_cfg.post(
            "/api/settings/preferences",
            json={"currency_display": "code"},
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
            json={"owner": "Lukas", "account": "IBKR USD", "symbol": "WIDG", "cost": "500"},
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
    assert database.read_bytes() == before
