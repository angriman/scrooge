import csv
import io
import re
import sqlite3
import struct
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from scrooge import categories
from scrooge.models import Kind
from scrooge.storage import db, originals
from scrooge.web import app as webapp
from tests.storage.helpers import OWNER, PARTNER, txn
from tests.web.builders import BUILT, close, stage_rows

WEB = Path(webapp.__file__).parent
LUKAS = [
    txn("-45.20", date=date(2026, 7, 3), source_ref="1"),
    txn(
        "6000", date=date(2026, 8, 25), source_ref="2", kind=Kind.INCOME, category=categories.SALARY
    ),
    txn("-12", date=date(2026, 9, 10), source_ref="3"),
    # Bought on the last day of July, booked in August, at a shop with a name to escape.
    txn(
        "-80",
        date=date(2026, 7, 31),
        booking_date=date(2026, 8, 2),
        source_ref="4",
        category=categories.EATING_OUT,
        counterparty="<b>Bäckerei</b>",
        description="CARD 1234",
    ),
]
ANNA = [txn("-60", date=date(2026, 7, 12), source_ref="1")]
ORIGINAL_CONTENT = b"Data;Importo\n03.08.2026;-45.20\n"


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Lukas with July and August committed and September staged; Anna with July committed."""
    path = tmp_path_factory.mktemp("web") / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    july = date(2026, 7, 1)
    close(conn, OWNER, (july, date(2026, 8, 31)), ("migros", [LUKAS[0], LUKAS[1], LUKAS[3]]))
    stage_rows(
        conn,
        OWNER,
        (date(2026, 9, 1), date(2026, 9, 30)),
        ("migros", [LUKAS[2]]),
        opening="5874.80",
    )
    close(conn, PARTNER, (july, date(2026, 7, 31)), ("migros", ANNA))
    conn.close()
    return path


@pytest.fixture
def client(database: Path) -> TestClient:
    return TestClient(
        webapp.create_app(database), base_url="http://127.0.0.1:8765", follow_redirects=False
    )


def test_root_always_redirects_to_app_preserving_query(client: TestClient) -> None:
    plain = client.get("/")
    assert plain.status_code == 303
    assert plain.headers["location"] == "/app"
    filtered = client.get("/?owner=Anna&currency=USD")
    assert filtered.status_code == 303
    assert filtered.headers["location"] == "/app?owner=Anna&currency=USD"


@pytest.mark.parametrize(
    "path", ["/holdings", "/analysis", "/months", "/transactions", "/import", "/networth.json"]
)
def test_legacy_pages_are_gone(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example", "192.168.1.20"])
def test_a_request_under_another_host_name_is_refused(client: TestClient, host: str) -> None:
    assert client.get("/", headers={"host": host}).status_code == 400


def test_localhost_is_this_machine_too(client: TestClient) -> None:
    assert client.get("/api/session", headers={"host": "localhost:8765"}).status_code == 200


@pytest.mark.parametrize("path", ["/", "/static/login.css", "/api/session", "/nothing-here"])
def test_every_response_forbids_loading_from_elsewhere(client: TestClient, path: str) -> None:
    headers = client.get(path).headers
    assert headers["content-security-policy"] == "default-src 'self'; frame-ancestors 'none'"
    assert headers["x-content-type-options"] == "nosniff"


def test_the_login_stylesheet_is_served_from_the_package(client: TestClient) -> None:
    response = client.get("/static/login.css")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")


def test_no_static_asset_names_another_site() -> None:
    files = [f for f in WEB.glob("static/*") if f.is_file()]
    assert files
    for file in files:
        assert not re.search(r"https?:|//\w", file.read_text(encoding="utf-8")), file.name


def test_the_icons_are_served_and_name_no_other_site(client: TestClient) -> None:
    svg = client.get("/static/icons/icon.svg")
    assert svg.status_code == 200
    assert svg.headers["content-type"] == "image/svg+xml"
    for name in ["icon-32.png", "apple-touch-icon.png"]:
        resp = client.get(f"/static/icons/{name}")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/png"

    folder = WEB / "static" / "icons"
    assert sorted(f.name for f in folder.iterdir()) == [
        "apple-touch-icon.png",
        "icon-32.png",
        "icon.svg",
    ]
    drawing = (folder / "icon.svg").read_text(encoding="utf-8")
    # The namespace is a name, not an address anything is fetched from.
    drawing = drawing.replace('xmlns="http://www.w3.org/2000/svg"', "", 1)
    assert not re.search(r"https?:|//\w|href|<image|<script|<style|url\(", drawing)

    def png_size(path: Path) -> tuple[int, int]:
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", data[16:24])
        return width, height

    assert png_size(folder / "icon-32.png") == (32, 32)
    assert png_size(folder / "apple-touch-icon.png") == (180, 180)


def test_original_statement_file_is_served_only_when_kept(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    close(conn, OWNER, (date(2026, 7, 1), date(2026, 7, 31)), ("migros", [LUKAS[0]]))
    conn.close()
    conn = sqlite3.connect(path)
    number, digest = conn.execute("SELECT id, sha256 FROM statement_files").fetchone()
    conn.close()

    app_client = TestClient(webapp.create_app(path), base_url="http://127.0.0.1:8765")
    address = f"/statements/{number}/original"
    assert app_client.get(address).status_code == 404
    assert app_client.get("/statements/999/original").status_code == 404
    assert app_client.get("/statements/abc/original").status_code == 404

    folder = originals.folder_of(path)
    folder.mkdir()
    (folder / f"{digest}.csv").write_bytes(ORIGINAL_CONTENT)
    original = app_client.get(address)
    assert original.status_code == 200
    assert original.content == ORIGINAL_CONTENT
    assert original.headers["content-disposition"] == 'attachment; filename="migros.csv"'


@pytest.mark.parametrize("number", ["9" * 5000, "9" * 30, "9" * 19])
def test_a_statement_number_too_long_to_be_one_is_not_found(
    client: TestClient, number: str
) -> None:
    assert client.get(f"/statements/{number}/original").status_code == 404


def test_the_result_can_be_saved_as_csv_with_exact_amounts(client: TestClient) -> None:
    response = client.get("/transactions.csv", params={"owner": "Lukas", "to": "2026-07"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="transactions.csv"'
    header, *lines = csv.reader(io.StringIO(response.text))
    assert header[:6] == ["date", "booking_date", "owner", "account", "amount", "currency"]
    assert [line[:6] for line in lines] == [
        ["2026-07-03", "2026-07-03", "Lukas", "Migros", "-45.2", "CHF"],
        ["2026-07-31", "2026-08-02", "Lukas", "Migros", "-80", "CHF"],
    ]
    named = dict(zip(header, lines[1], strict=True))
    assert named["counterparty"] == "<b>Bäckerei</b>"
    assert (named["kind"], named["category"], named["category_parent"]) == (
        "expense",
        "Eating out",
        "Dining",
    )


def test_the_csv_does_not_let_statement_text_run_as_a_formula(tmp_path: Path) -> None:
    hostile = [
        txn("-12.50", counterparty='=HYPERLINK("http://x","y")', description="+SUM(A1)"),
        txn("-3", counterparty="@cmd", description="-2+3", source_ref="2"),
        txn("-4", counterparty="\tx", description="\rx", source_ref="3"),
        txn("-5", counterparty="Konsum", description="a=b", source_ref="4"),
    ]
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    close(conn, OWNER, (date(2026, 9, 1), date(2026, 9, 30)), ("migros", hostile))
    conn.close()
    app_client = TestClient(webapp.create_app(path), base_url="http://127.0.0.1:8765")
    header, *lines = csv.reader(io.StringIO(app_client.get("/transactions.csv").text, newline=""))
    named = [dict(zip(header, line, strict=True)) for line in lines]
    cells = {line["amount"]: (line["counterparty"], line["description"]) for line in named}
    assert cells == {
        "-12.5": ('\'=HYPERLINK("http://x","y")', "'+SUM(A1)"),
        "-3": ("'@cmd", "'-2+3"),
        "-4": ("'\tx", "'\rx"),
        "-5": ("Konsum", "a=b"),
    }


def test_the_csv_refuses_a_filter_it_cannot_read(client: TestClient) -> None:
    response = client.get("/transactions.csv", params={"from": "May"})
    assert response.status_code == 400
    assert response.text.startswith("'May' is not a day")
    bad_dir = client.get("/transactions.csv", params={"direction": "nope"})
    assert bad_dir.status_code == 400
    assert bad_dir.text == "'nope' is not in or out.\n"
    missing = client.get("/transactions.csv", params={"category": "Nope"})
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("text/plain")


def test_the_csv_filters_by_direction(client: TestClient) -> None:
    in_resp = client.get("/transactions.csv", params={"direction": "in"})
    assert in_resp.status_code == 200
    _, *in_lines = csv.reader(io.StringIO(in_resp.text))
    assert in_lines
    assert all(Decimal(line[4]) > 0 for line in in_lines)

    out_resp = client.get("/transactions.csv", params={"direction": "out"})
    assert out_resp.status_code == 200
    _, *out_lines = csv.reader(io.StringIO(out_resp.text))
    assert out_lines
    assert all(Decimal(line[4]) < 0 for line in out_lines)


def test_the_csv_excludes_transfers_when_requested(tmp_path: Path) -> None:
    rows = [
        txn("-45.20", date=date(2026, 9, 2), source_ref="1"),
        txn(
            "-500",
            date=date(2026, 9, 3),
            source_ref="2",
            kind=Kind.TRANSFER,
            category=categories.OWN_TRANSFER,
        ),
        txn("-100", date=date(2026, 9, 4), source_ref="3", kind=Kind.INTERNAL, category=None),
        txn(
            "200",
            date=date(2026, 9, 5),
            source_ref="4",
            kind=Kind.FX,
            category=categories.OWN_TRANSFER,
        ),
    ]
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    close(conn, OWNER, (date(2026, 9, 1), date(2026, 9, 30)), ("migros", rows))
    conn.close()
    app_client = TestClient(webapp.create_app(path), base_url="http://127.0.0.1:8765")

    all_resp = app_client.get("/transactions.csv", params={"exclude_transfers": "0"})
    assert all_resp.status_code == 200
    _, *all_lines = csv.reader(io.StringIO(all_resp.text))
    assert len(all_lines) == 4

    excl_resp = app_client.get("/transactions.csv", params={"exclude_transfers": "1"})
    assert excl_resp.status_code == 200
    header, *excl_lines = csv.reader(io.StringIO(excl_resp.text))
    assert len(excl_lines) == 1
    named = dict(zip(header, excl_lines[0], strict=True))
    assert (named["amount"], named["kind"]) == ("-45.2", "expense")


def test_the_csv_returns_header_only_for_configured_empty_owner_and_404_for_unknown(
    tmp_path: Path,
) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    close(conn, OWNER, (date(2026, 7, 1), date(2026, 7, 31)), ("migros", ANNA))
    conn.close()
    rules = webapp.Rules(tmp_path / "rules.yaml", {OWNER: [], PARTNER: []})
    app_client = TestClient(
        webapp.create_app(path, rules=rules),
        base_url="http://127.0.0.1:8765",
    )

    empty = app_client.get("/transactions.csv", params={"owner": PARTNER})
    assert empty.status_code == 200
    header, *rows = csv.reader(io.StringIO(empty.text))
    assert header[:4] == ["date", "booking_date", "owner", "account"]
    assert rows == []

    unknown = app_client.get("/transactions.csv", params={"owner": "Nobody"})
    assert unknown.status_code == 404
