"""Holding logos: served from `/logos/{symbol}` and managed through `/api/logos`."""

from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from scrooge.storage import db, logos
from scrooge.web import app as webapp
from tests.fakes import FakeLogoSource
from tests.test_networth import NOW
from tests.test_overview import household

SITE = "http://127.0.0.1:8765"
LOGO = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><rect width="1" height="1"/></svg>'
)


@pytest.fixture
def database(tmp_path: Path) -> Path:
    """The household of the overview's tests, a logo for its fund and none for its share."""
    conn = db.connect(tmp_path / "scrooge.db")
    db.migrate(conn, NOW)
    household(conn)
    logos.add(conn, "WIDG", LOGO, "widg.svg", NOW)
    conn.close()
    return tmp_path / "scrooge.db"


def _client(app: Starlette) -> TestClient:
    return TestClient(app, base_url=SITE)


def test_a_logo_is_served_from_the_database_and_runs_nothing(database: Path) -> None:
    client = _client(webapp.create_app(database))
    response = client.get("/logos/WIDG")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/svg+xml"
    assert response.content == LOGO
    policies = response.headers.get_list("content-security-policy")
    assert "default-src 'none'; style-src 'unsafe-inline'; sandbox" in policies
    for symbol in ("GADG", "..%2Fscrooge.db"):
        assert client.get(f"/logos/{symbol}").status_code == 404


def _token(client: TestClient) -> dict[str, str]:
    return {"X-Token": client.get("/api/session").json()["token"]}


def test_a_logo_is_uploaded_through_the_api_and_every_logo_is_sent_back(database: Path) -> None:
    client = _client(webapp.create_app(database, lambda: NOW))
    sent = client.post(
        "/api/logos",
        data={"symbol": "GADG"},
        files={"file": ("../gadg.svg", LOGO, "image/svg+xml")},
        headers=_token(client),
    )
    assert sent.status_code == 200
    assert sent.json()["errors"] == []
    assert sorted(sent.json()["logos"]) == ["GADG", "WIDG"]
    assert client.get("/logos/GADG").content == LOGO
    conn = db.connect(database)
    where = "SELECT source FROM logos WHERE symbol = 'GADG'"
    assert conn.execute(where).fetchone()[0] == "gadg.svg"
    conn.close()


@pytest.mark.parametrize(
    ("symbol", "files", "why"),
    [
        ("GADG", {"file": ("x.svg", b"not an image", "image/svg+xml")}, "neither a PNG nor an SVG"),
        ("GADG", {"other": ("x", b"x")}, "the file is empty"),
        ("NOPE", {"file": ("x.svg", LOGO, "image/svg+xml")}, "no instrument has this symbol"),
    ],
)
def test_an_image_the_api_cannot_keep_says_why(
    database: Path, symbol: str, files: dict[str, tuple[str, bytes]], why: str
) -> None:
    client = _client(webapp.create_app(database, lambda: NOW))
    sent = client.post("/api/logos", data={"symbol": symbol}, files=files, headers=_token(client))
    assert sent.status_code == 409
    (error,) = sent.json()["errors"]
    assert error.startswith("No logo was kept: ")
    assert why in error


def test_a_form_the_api_cannot_read_keeps_no_logo(database: Path) -> None:
    client = _client(webapp.create_app(database, lambda: NOW))
    files = [("file", ("a.svg", LOGO, "image/svg+xml")), ("file", ("b.svg", LOGO, "image/svg+xml"))]
    sent = client.post("/api/logos", data={"symbol": "GADG"}, files=files, headers=_token(client))
    assert sent.status_code == 400
    assert sent.json()["errors"][0].startswith("No logo was kept: ")
    assert client.get("/logos/GADG").status_code == 404


def test_a_logo_is_removed_through_the_api(database: Path) -> None:
    client = _client(webapp.create_app(database, lambda: NOW))
    token = _token(client)
    gone = client.post("/api/logos/remove", json={"symbol": "WIDG"}, headers=token)
    assert gone.json() == {"logos": {}, "errors": []}
    assert client.get("/logos/WIDG").status_code == 404
    again = client.post("/api/logos/remove", json={"symbol": "WIDG"}, headers=token)
    assert again.status_code == 409
    assert again.json()["errors"] == ["WIDG: no logo to remove."]
    garbled = client.post("/api/logos/remove", content=b"[1]", headers=token)
    assert garbled.status_code == 400


def test_the_api_keeps_no_logo_without_the_token_or_over_a_copy(database: Path) -> None:
    client = _client(webapp.create_app(database, lambda: NOW))
    files = {"file": ("x.svg", LOGO, "image/svg+xml")}
    assert client.post("/api/logos", data={"symbol": "GADG"}, files=files).status_code == 403
    assert client.post("/api/logos/remove", json={"symbol": "WIDG"}).status_code == 403
    copy = _client(webapp.create_app(database, lambda: NOW, read_only=True))
    token = _token(copy)
    sent = copy.post("/api/logos", data={"symbol": "GADG"}, files=files, headers=token)
    assert sent.status_code == 403
    assert copy.post("/api/logos/remove", json={"symbol": "WIDG"}, headers=token).status_code == 403
    assert client.get("/logos/WIDG").status_code == 200


def test_logos_fetch_api_bulk_single_overrides_and_errors(database: Path, tmp_path: Path) -> None:
    alt = LOGO.replace(b"1 1", b"2 2")
    inst = tmp_path / "instruments.yaml"
    inst.write_text(
        "instruments:\n  GADG: {tab: Stocks, price_symbol: GADG.DE}\n", encoding="utf-8"
    )
    source = FakeLogoSource({"GADG": alt, "WIDG": alt}, provider="elbstream")
    client = _client(
        webapp.create_app(database, lambda: NOW, logo_source=source, instruments_path=inst)
    )
    token = _token(client)

    # Bulk fetch with empty body fetches GADG without overwriting WIDG's existing logo.
    bulk = client.post("/api/logos/fetch", headers=token)
    assert bulk.status_code == 200
    body = bulk.json()
    assert body["fetched"] == ["GADG"]
    assert body["not_found"] == []
    assert body["errors"] == []
    assert sorted(body["logos"]) == ["GADG", "WIDG"]
    assert [target.price_symbol for target in source.asked] == ["GADG.DE"]
    assert client.get("/logos/WIDG").content == LOGO
    assert client.get("/logos/GADG").content == alt

    # Bulk fetch with `{}` when all logos already exist is a no-op.
    idle = client.post("/api/logos/fetch", json={}, headers=token)
    assert idle.status_code == 200
    assert idle.json()["fetched"] == []
    assert idle.json()["not_found"] == []
    assert idle.json()["errors"] == []

    # Single-symbol fetch refreshes an existing logo.
    single = client.post("/api/logos/fetch", json={"symbol": "WIDG"}, headers=token)
    assert single.status_code == 200
    assert single.json()["fetched"] == ["WIDG"]
    assert client.get("/logos/WIDG").content == alt

    # Unknown symbol returns 409; invalid JSON / blank symbol returns 400.
    unknown = client.post("/api/logos/fetch", json={"symbol": "NOPE"}, headers=token)
    assert unknown.status_code == 409
    assert "no instrument has this symbol" in unknown.json()["errors"][0]
    for bad in (b"not json", b"[1]"):
        assert client.post("/api/logos/fetch", headers=token, content=bad).status_code == 400
    for bad_json in ({"symbol": ""}, {"symbol": "   "}, {"symbol": 42}, {"symbol": None}):
        assert client.post("/api/logos/fetch", headers=token, json=bad_json).status_code == 400

    # Malformed instruments.yaml returns 409.
    inst.write_text("instruments: [broken\n", encoding="utf-8")
    assert client.post("/api/logos/fetch", json={}, headers=token).status_code == 409


def test_logos_fetch_api_isolates_per_symbol_errors_and_enforces_guards(database: Path) -> None:
    # Remove WIDG logo so both GADG and WIDG are missing.
    conn = db.connect(database)
    logos.remove(conn, "WIDG")
    conn.close()

    source = FakeLogoSource({"WIDG": LOGO}, failing={"GADG": "upstream 503"}, provider="parqet")
    client = _client(webapp.create_app(database, lambda: NOW, logo_source=source))
    token = _token(client)
    res = client.post("/api/logos/fetch", json={}, headers=token)
    assert res.status_code == 200
    assert res.json()["fetched"] == ["WIDG"]
    assert res.json()["not_found"] == []
    assert res.json()["errors"] == ["GADG: upstream 503."]
    assert sorted(res.json()["logos"]) == ["WIDG"]

    # Missing token, wrong token, untrusted Origin -> 403.
    assert client.post("/api/logos/fetch", json={}).status_code == 403
    assert client.post("/api/logos/fetch", json={}, headers={"X-Token": "wrong"}).status_code == 403
    assert (
        client.post(
            "/api/logos/fetch", json={}, headers={**token, "Origin": "https://evil.example"}
        ).status_code
        == 403
    )

    # No logo_source configured -> 404.
    no_source = _client(webapp.create_app(database, lambda: NOW))
    assert no_source.post("/api/logos/fetch", json={}, headers=_token(no_source)).status_code == 404

    # read_only=True returns 403 even when logo_source is None or configured.
    for ro_source in (None, source):
        copy = _client(
            webapp.create_app(database, lambda: NOW, logo_source=ro_source, read_only=True)
        )
        assert copy.post("/api/logos/fetch", json={}, headers=_token(copy)).status_code == 403
