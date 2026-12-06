"""`/api/attention`: the rows to categorise and the recurring payments that changed, besides
what the statements wait for."""

from datetime import date
from pathlib import Path

from starlette.testclient import TestClient

from scrooge import categories, closing, importing
from scrooge.storage import db
from scrooge.web import app as webapp
from tests.storage.helpers import OWNER, PARTNER, txn
from tests.test_attention import build
from tests.web.builders import BUILT, close

SITE = "http://127.0.0.1:8765"
ASKED = {"recurring": "1"}


def _client(path: Path, *, unmatched: str = categories.UNSORTED, rate: bool = True) -> TestClient:
    setup = importing.Setup(
        [path / "rules.yaml"], path / "instruments.yaml", {}, {}, unmatched=unmatched
    )
    database = build(path / "scrooge.db", rate=rate)
    return TestClient(webapp.create_app(database, imports=setup, currency="CHF"), base_url=SITE)


def test_rows_to_categorise_and_payments_that_changed_are_listed(tmp_path: Path) -> None:
    sent = _client(tmp_path).get("/api/attention", params={"owner": OWNER, **ASKED}).json()
    assert (sent["currency"], sent["unmatched"]) == ("CHF", categories.label(categories.UNSORTED))
    assert sent["uncategorised"] == [{"owner": OWNER, "count": 2}]
    ids = [payment.pop("id") for payment in sent["recurring"]]
    assert len(set(ids)) == 2
    assert sent["recurring"] == [
        {
            "name": "Cloudy",
            "account": "Migros",
            "owner": OWNER,
            "every": "monthly",
            "kind": "up",
            "change": "1.20",
            "since": "2026-09-03",
            "alone": True,
        },
        {
            "name": "Gymly",
            "account": "Migros",
            "owner": OWNER,
            "every": "monthly",
            "kind": "new",
            "change": "50.00",
            "since": "2026-08-03",
            "alone": True,
        },
    ]
    assert sent["errors"] == []


def test_recurring_payments_are_only_looked_at_when_asked_for(tmp_path: Path) -> None:
    sent = _client(tmp_path).get("/api/attention").json()
    assert sent["recurring"] is None
    assert sent["uncategorised"] == [{"owner": PARTNER, "count": 1}, {"owner": OWNER, "count": 2}]


def test_one_person_and_another_currency(tmp_path: Path) -> None:
    client = _client(tmp_path)
    asked = {"owner": PARTNER, "currency": "EUR", "recurring": "1"}
    hers = client.get("/api/attention", params=asked).json()
    assert (hers["currency"], hers["uncategorised"]) == ("EUR", [{"owner": PARTNER, "count": 1}])
    assert [(p["name"], p["change"]) for p in hers["recurring"]] == [("Phonio", "3.75")]
    everyone = client.get("/api/attention", params={"currency": "EUR", **ASKED}).json()
    assert [p["change"] for p in everyone["recurring"]] == ["1.50", "62.50", "3.75"]


def test_a_missing_rate_is_a_sentence_and_the_change_is_unknown(tmp_path: Path) -> None:
    asked = {"currency": "EUR", "owner": OWNER, **ASKED}
    sent = _client(tmp_path, rate=False).get("/api/attention", params=asked).json()
    assert [p["change"] for p in sent["recurring"]] == [None, None, None]
    assert len(sent["errors"]) == 1
    assert sent["errors"][0].endswith(".")


def test_without_unmatched_committed_unsorted_rows_still_surface(tmp_path: Path) -> None:
    sent = _client(tmp_path, unmatched="").get("/api/attention").json()
    assert sent["unmatched"] is None
    assert sent["uncategorised"] == [{"owner": PARTNER, "count": 1}, {"owner": OWNER, "count": 2}]


def test_nobody_of_that_name_is_not_found(tmp_path: Path) -> None:
    response = _client(tmp_path).get("/api/attention", params={"owner": "Zoe"})
    assert response.status_code == 404
    assert response.json() == {"errors": ["No owner named 'Zoe'."]}


def test_a_currency_that_cannot_be_read_is_refused(tmp_path: Path) -> None:
    response = _client(tmp_path).get("/api/attention", params={"currency": "XYZ"})
    assert response.status_code == 400
    assert response.json()["errors"]


def test_dismissing_a_recurring_payment_suppresses_its_attention_notice(tmp_path: Path) -> None:
    client = _client(tmp_path)
    token = str(client.get("/api/session").json()["token"])
    headers = {"x-token": token, "origin": SITE}
    before = client.get("/api/attention", params={"owner": OWNER, **ASKED}).json()["recurring"]
    cloudy = next(p for p in before if p["name"] == "Cloudy")

    assert (
        client.post(
            "/api/recurring/dismiss", json={"id": cloudy["id"]}, headers=headers
        ).status_code
        == 200
    )
    after = client.get("/api/attention", params={"owner": OWNER, **ASKED}).json()["recurring"]
    assert [p["name"] for p in after] == ["Gymly"]

    assert (
        client.post(
            "/api/recurring/restore", json={"id": cloudy["id"]}, headers=headers
        ).status_code
        == 200
    )
    restored = client.get("/api/attention", params={"owner": OWNER, **ASKED}).json()["recurring"]
    assert [p["name"] for p in restored] == ["Cloudy", "Gymly"]


def test_behind_accounts_expose_quiet_and_monthly_cadence(tmp_path: Path) -> None:
    database = tmp_path / "behind.db"
    conn = db.connect(database)
    db.migrate(conn, BUILT)
    # Newest committed day for OWNER is 2026-10-31.
    close(
        conn,
        OWNER,
        (date(2026, 10, 1), date(2026, 10, 31)),
        ("migros", [txn("-10", account="Migros", date=date(2026, 10, 5), source_ref="m1")]),
        now=BUILT,
    )
    # Monthly source >35 days behind -> quiet=False, monthly=True.
    close(
        conn,
        OWNER,
        (date(2026, 8, 1), date(2026, 8, 31)),
        ("swisscard", [txn("-20", account="Swisscard", date=date(2026, 8, 12), source_ref="c1")]),
        now=BUILT,
    )
    # Quiet account >200 days behind -> quiet=True, monthly=False.
    close(
        conn,
        OWNER,
        (date(2026, 2, 1), date(2026, 2, 28)),
        ("revolut", [txn("-15", account="Revolut", date=date(2026, 2, 10), source_ref="r1")]),
        now=BUILT,
    )
    closing.quiet(conn, owner=OWNER, accounts=("Revolut",), on=True)
    # Slower non-monthly source (schwab threshold 100 days) >100 days behind -> quiet=False,
    # monthly=False.
    close(
        conn,
        OWNER,
        (date(2026, 5, 1), date(2026, 5, 31)),
        (
            "schwab",
            [txn("-5", account="Schwab", currency="USD", date=date(2026, 5, 15), source_ref="s1")],
        ),
        now=BUILT,
    )
    conn.commit()
    conn.close()

    setup = importing.Setup([tmp_path / "rules.yaml"], tmp_path / "instruments.yaml", {}, {})
    client = TestClient(webapp.create_app(database, imports=setup, currency="CHF"), base_url=SITE)
    sent = client.get("/api/attention", params={"owner": OWNER}).json()
    by_account = {entry["account"]: entry for entry in sent["behind"]}

    assert set(by_account) == {"Swisscard", "Revolut", "Schwab"}
    assert (by_account["Swisscard"]["quiet"], by_account["Swisscard"]["monthly"]) == (False, True)
    assert (by_account["Revolut"]["quiet"], by_account["Revolut"]["monthly"]) == (True, False)
    assert (by_account["Schwab"]["quiet"], by_account["Schwab"]["monthly"]) == (False, False)
