"""`/api/recurring`: the recurring payments of the cash-flow page."""

from pathlib import Path

from starlette.testclient import TestClient

from scrooge.web import api
from scrooge.web import app as webapp
from tests.test_recurring import BUILT, build

SITE = "http://127.0.0.1:8765"


def _client(path: Path, *, rate: bool, read_only: bool = False) -> TestClient:
    db_path = path / "scrooge.db"
    if not db_path.exists():
        build(db_path, rate=rate)
    return TestClient(
        webapp.create_app(db_path, clock=lambda: BUILT, read_only=read_only), base_url=SITE
    )


def _token(client: TestClient) -> str:
    return str(client.get("/api/session").json()["token"])


def test_recurring_payments_are_amounts_paid_with_their_monthly_cost(tmp_path: Path) -> None:
    sent = _client(tmp_path, rate=True).get("/api/recurring", params={"currency": "CHF"}).json()
    assert (sent["currency"], sent["through"], sent["monthly"], sent["errors"]) == (
        "CHF",
        "2026-10-25",
        "1562.00",
        [],
    )
    assert sent["dismissed"] == []
    assert [p["name"] for p in sent["active"]] == ["Landlord AG", "Insurer", "Streamio"]
    ids = [p.pop("id") for p in sent["active"] + sent["ended"]]
    assert len(set(ids)) == len(ids) == 4
    assert all(isinstance(each, str) and each for each in ids)
    assert sent["active"][1]["monthly"] == "50.00"
    assert sent["active"][1]["converted"] == "600.00"
    assert sent["active"][2] == {
        "name": "Streamio",
        "owner": "Lukas",
        "account": "Migros",
        "category": "Digital subscriptions",
        "every": "monthly",
        "amount": "12",
        "currency": "CHF",
        "previous": "10",
        "count": 6,
        "first": "2026-05-03",
        "last": "2026-10-03",
        "next": "2026-11-03",
        "monthly": "12.00",
        "converted": "12.00",
        "alone": True,
    }
    assert [(p["name"], p["category"]) for p in sent["ended"]] == [("Gym", "Sport")]


def test_recurring_categories_respect_query_and_cookie_language(tmp_path: Path) -> None:
    client = _client(tmp_path, rate=True)
    it = client.get("/api/recurring", params={"currency": "CHF", "lang": "it"}).json()
    assert [(p["name"], p["category"]) for p in it["active"]] == [
        ("Landlord AG", "Affitto"),
        ("Insurer", "Assicurazione sanitaria"),
        ("Streamio", "Abbonamenti digitali"),
    ]
    client.cookies.set(api.LANGUAGE_COOKIE, "it")
    via_cookie = client.get("/api/recurring", params={"currency": "CHF"}).json()
    assert via_cookie["active"][0]["category"] == "Affitto"


def test_dismiss_and_restore_update_recurring_and_transactions(tmp_path: Path) -> None:
    client = _client(tmp_path, rate=True)
    headers = {"x-token": _token(client), "origin": SITE}
    initial = client.get("/api/recurring", params={"currency": "CHF"}).json()
    stream = next(p for p in initial["active"] if p["name"] == "Streamio")

    before_txns = client.get("/api/transactions", params={"text": "Streamio"}).json()["rows"]
    assert before_txns
    assert all(row["recurring"] == "monthly" for row in before_txns)

    res = client.post("/api/recurring/dismiss", json={"id": stream["id"]}, headers=headers)
    assert res.status_code == 200
    assert res.json() == {"id": stream["id"], "errors": []}

    after = client.get("/api/recurring", params={"currency": "CHF"}).json()
    assert [p["name"] for p in after["active"]] == ["Landlord AG", "Insurer"]
    assert after["monthly"] == "1550.00"
    assert after["dismissed"] == [
        {
            "id": stream["id"],
            "name": "Streamio",
            "owner": "Lukas",
            "account": "Migros",
            "every": "monthly",
            "dismissed_at": "2026-11-02",
        }
    ]
    after_txns = client.get("/api/transactions", params={"text": "Streamio"}).json()["rows"]
    assert after_txns
    assert all(row["recurring"] is None for row in after_txns)

    restored = client.post("/api/recurring/restore", json={"id": stream["id"]}, headers=headers)
    assert restored.status_code == 200
    assert restored.json() == {"id": stream["id"], "errors": []}

    final = client.get("/api/recurring", params={"currency": "CHF"}).json()
    assert [p["name"] for p in final["active"]] == ["Landlord AG", "Insurer", "Streamio"]
    assert final["dismissed"] == []
    final_txns = client.get("/api/transactions", params={"text": "Streamio"}).json()["rows"]
    assert final_txns
    assert all(row["recurring"] == "monthly" for row in final_txns)


def test_dismiss_and_restore_enforce_validation_csrf_and_read_only(tmp_path: Path) -> None:
    client = _client(tmp_path, rate=True)
    token = _token(client)
    headers = {"x-token": token, "origin": SITE}
    stream_id = client.get("/api/recurring", params={"currency": "CHF"}).json()["active"][2]["id"]

    # Bad payloads -> 400
    for endpoint in ("/api/recurring/dismiss", "/api/recurring/restore"):
        assert client.post(endpoint, content=b"not-json", headers=headers).status_code == 400
        assert client.post(endpoint, json={"id": "  "}, headers=headers).status_code == 400
        assert client.post(endpoint, json={"id": 123}, headers=headers).status_code == 400
        # Unknown id -> 409
        assert client.post(endpoint, json={"id": "missing"}, headers=headers).status_code == 409
        # Missing/bad token or foreign origin -> 403
        assert client.post(endpoint, json={"id": stream_id}).status_code == 403
        assert (
            client.post(endpoint, json={"id": stream_id}, headers={"x-token": "wrong"}).status_code
            == 403
        )
        assert (
            client.post(
                endpoint,
                json={"id": stream_id},
                headers={"x-token": token, "origin": "https://evil.example"},
            ).status_code
            == 403
        )

    # Read-only copy refuses both mutations without modifying DB bytes.
    db_path = tmp_path / "scrooge.db"
    before_bytes = db_path.read_bytes()
    ro = _client(tmp_path, rate=True, read_only=True)
    ro_headers = {"x-token": _token(ro), "origin": SITE}
    assert (
        ro.post("/api/recurring/dismiss", json={"id": stream_id}, headers=ro_headers).status_code
        == 403
    )
    assert (
        ro.post("/api/recurring/restore", json={"id": stream_id}, headers=ro_headers).status_code
        == 403
    )
    assert db_path.read_bytes() == before_bytes


def test_a_missing_rate_is_a_sentence(tmp_path: Path) -> None:
    sent = _client(tmp_path, rate=False).get("/api/recurring", params={"currency": "EUR"}).json()
    assert sent["monthly"] is None
    assert all(p["monthly"] is None and p["converted"] is None for p in sent["active"])
    assert len(sent["errors"]) == 1
    assert sent["errors"][0].endswith(".")


def test_foreign_currency_payments_include_exact_converted_amounts(tmp_path: Path) -> None:
    sent = _client(tmp_path, rate=True).get("/api/recurring", params={"currency": "EUR"}).json()
    assert [(p["name"], p["every"], p["monthly"], p["converted"]) for p in sent["active"]] == [
        ("Landlord AG", "monthly", "1875.00", "1875.00"),
        ("Insurer", "yearly", "62.50", "750.00"),
        ("Streamio", "monthly", "15.00", "15.00"),
    ]


def test_recurring_payments_that_cannot_be_read_are_refused(tmp_path: Path) -> None:
    client = _client(tmp_path, rate=True)
    assert client.get("/api/recurring", params={"owner": "Zoe"}).status_code == 400
    assert client.get("/api/recurring", params={"currency": "XYZ"}).status_code == 400
