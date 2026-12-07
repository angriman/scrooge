"""Web API tests for `/api/cashflow/compare`."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from scrooge import categories
from scrooge.models import Kind
from scrooge.storage import db, store
from scrooge.web import app as webapp
from tests.storage.helpers import CLOSED_AT, OWNER, PARTNER, close, txn

SITE = "http://127.0.0.1:8765"


@pytest.fixture(scope="module")
def compare_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path: Path = tmp_path_factory.mktemp("compare-api") / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, CLOSED_AT)
    lukas = [
        txn(
            "5000",
            date=date(2024, 9, 25),
            source_ref="24-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-1800", date=date(2024, 9, 2), source_ref="24-2", category=categories.RENT),
        txn(
            "5200",
            date=date(2025, 2, 25),
            source_ref="25-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-1800", date=date(2025, 2, 2), source_ref="25-2", category=categories.RENT),
        txn("-150", date=date(2025, 2, 10), source_ref="25-3", category=categories.UTILITIES),
        txn("-600", date=date(2025, 11, 5), source_ref="25-4", category=categories.FLIGHTS),
        txn(
            "5500",
            date=date(2026, 2, 25),
            source_ref="26-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn("-1900", date=date(2026, 2, 2), source_ref="26-2", category=categories.RENT),
        txn("-200", date=date(2026, 3, 15), source_ref="26-3", category=categories.GROCERIES),
    ]
    anna = [
        txn(
            "4000",
            date=date(2025, 2, 25),
            source_ref="a25-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
        txn(
            "4200",
            date=date(2026, 2, 25),
            source_ref="a26-1",
            kind=Kind.INCOME,
            category=categories.SALARY,
        ),
    ]
    close(conn, OWNER, (date(2024, 9, 1), date(2026, 5, 31)), date(2026, 5, 31), ("migros", lukas))
    close(conn, PARTNER, (date(2025, 1, 1), date(2026, 5, 31)), date(2026, 5, 31), ("migros", anna))
    store.set_rate(conn, date(2024, 1, 1), "EUR", Decimal("0.95"), source="fetched:yahoo")
    conn.close()
    return path


@pytest.fixture(scope="module")
def client(compare_db: Path) -> TestClient:
    return TestClient(webapp.create_app(compare_db), base_url=SITE)


def test_compare_api_returns_expected_schema_and_alignment(client: TestClient) -> None:
    res = client.get("/api/cashflow/compare", params={"owner": OWNER, "currency": "CHF"})
    assert res.status_code == 200
    body: dict[str, Any] = res.json()
    assert body["errors"] == []
    cmp = body["compare"]
    assert cmp["currency"] == "CHF"
    assert cmp["align"] == "ytd"
    assert cmp["default_align"] == "ytd"
    assert cmp["through"] == "2026-05-31"
    assert cmp["cutoff"] == {"month": 5, "day": 31}
    assert [y["year"] for y in cmp["years"]] == [2025, 2026]
    y25, y26 = cmp["years"]
    assert y25["totals"]["income"] == "5200.00"
    assert y25["totals"]["spent"] == "1950.00"
    assert y25["totals"]["saved"] == "3250.00"
    assert y26["totals"]["income"] == "5500.00"
    assert y26["totals"]["spent"] == "2100.00"
    assert y26["totals"]["saved"] == "3400.00"
    assert len(y26["monthly"]) == 5
    assert y26["monthly"][-1]["cum_saved"] == "3400.00"

    # Full alignment returns all 3 years (2024, 2025, 2026) including late-2025 flights.
    full = client.get(
        "/api/cashflow/compare", params={"owner": OWNER, "currency": "CHF", "align": "full"}
    ).json()["compare"]
    assert full["align"] == "full"
    assert [y["year"] for y in full["years"]] == [2024, 2025, 2026]
    assert any(cat["key"] == categories.GROUP_TRAVEL for cat in full["spending_categories"])


def test_compare_api_localizes_category_labels_en_and_it(client: TestClient) -> None:
    en = client.get(
        "/api/cashflow/compare", params={"owner": OWNER, "currency": "CHF", "lang": "en"}
    ).json()["compare"]
    it = client.get(
        "/api/cashflow/compare", params={"owner": OWNER, "currency": "CHF", "lang": "it"}
    ).json()["compare"]

    en_home = next(c for c in en["spending_categories"] if c["key"] == categories.GROUP_HOME)
    it_home = next(c for c in it["spending_categories"] if c["key"] == categories.GROUP_HOME)
    assert en_home["name"] == "Home"
    assert it_home["name"] == "Casa"
    assert {leaf["name"] for leaf in en_home["leaves"]} == {"Rent", "Utilities"}
    assert {leaf["name"] for leaf in it_home["leaves"]} == {"Affitto", "Utenze"}

    en_sal = next(s for s in en["income_sources"] if s["key"] == categories.SALARY)
    it_sal = next(s for s in it["income_sources"] if s["key"] == categories.SALARY)
    assert en_sal["name"] == "Salary"
    assert it_sal["name"] == "Stipendio"


def test_compare_api_validation_and_missing_rate(compare_db: Path, client: TestClient) -> None:
    bad_align = client.get("/api/cashflow/compare", params={"align": "decade"})
    assert bad_align.status_code == 400
    assert bad_align.json()["errors"] == ["'decade' is not ytd or full."]

    bad_owner = client.get("/api/cashflow/compare", params={"owner": "Ghost", "currency": "CHF"})
    assert bad_owner.status_code == 400
    assert bad_owner.json()["errors"]

    # USD has no stored FX rate -> compare is null and errors explains why.
    missing = client.get("/api/cashflow/compare", params={"owner": OWNER, "currency": "USD"})
    assert missing.status_code == 200
    body = missing.json()
    assert body["compare"] is None
    assert len(body["errors"]) == 1
    assert "USD" in body["errors"][0]

    # Empty database returns empty years without errors.
    empty_path = compare_db.parent / "empty.db"
    conn = db.connect(empty_path)
    db.migrate(conn, CLOSED_AT)
    conn.close()
    empty_client = TestClient(webapp.create_app(empty_path), base_url=SITE)
    empty_res = empty_client.get("/api/cashflow/compare", params={"currency": "CHF"})
    assert empty_res.status_code == 200
    assert empty_res.json()["compare"]["years"] == []
    assert empty_res.json()["compare"]["cutoff"] is None
    assert empty_res.json()["errors"] == []
