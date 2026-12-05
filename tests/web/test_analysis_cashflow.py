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
from tests import test_savings as year
from tests.storage import helpers
from tests.storage.helpers import OWNER, PARTNER, txn
from tests.web.builders import BUILT, close

SALARY = {"kind": Kind.INCOME, "category": categories.SALARY}
SHARES = {"kind": Kind.SECURITY_TRADE, "category": categories.INVESTMENTS}
GIFT = "Anna Meier"  # the other person: recognised whatever the case
SITE = "http://127.0.0.1:8765"
EUR = {"account": "Revolut EUR", "currency": "EUR", "source_file": "revolut.tsv"}
LUKAS = [
    txn("-45.20", date=date(2026, 7, 3), source_ref="1"),
    txn("-1850", date=date(2026, 7, 20), source_ref="2", category=categories.RENT),
    txn("6000", date=date(2026, 7, 25), source_ref="3", **SALARY),
    txn("-500", date=date(2026, 8, 10), source_ref="4", **SHARES),
    txn("6100", date=date(2026, 8, 25), source_ref="5", **SALARY),
    txn(
        "-200", date=date(2026, 8, 26), source_ref="6", category=categories.GIFTS, counterparty=GIFT
    ),
]
LUKAS_EUR = [
    txn("-30", date=date(2026, 8, 5), source_ref="1", category=categories.EATING_OUT, **EUR)
]
ANNA = [
    txn("-60", date=date(2026, 8, 12), source_ref="1"),
    txn(
        "200",
        date=date(2026, 8, 26),
        source_ref="2",
        kind=Kind.INCOME,
        category=categories.REFUNDS,
        counterparty="LUKAS MEIER",
    ),
]


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    """July and August 2026, committed for both."""
    path: Path = tmp_path_factory.mktemp("analysis-cashflow") / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    span = (date(2026, 7, 1), date(2026, 8, 31))
    close(conn, OWNER, span, ("migros", LUKAS), ("revolut", LUKAS_EUR))
    close(conn, PARTNER, span, ("migros", ANNA))
    store.set_rate(conn, date(2026, 7, 1), "EUR", Decimal("0.95"), source="fetched:yahoo")
    conn.close()
    return TestClient(webapp.create_app(path), base_url="http://127.0.0.1:8765")


def hundredths(percent: str) -> Decimal:
    """A percent as sent, unrounded, to the hundredth."""
    return Decimal(percent).quantize(Decimal("0.01"))


def test_what_was_saved_is_sent_as_a_part_of_income_and_of_salary(client: TestClient) -> None:
    def report(**params: str) -> dict[str, Any]:
        sent: dict[str, Any] = client.get("/api/cashflow", params=params).json()["report"]
        return sent

    his = report(owner=OWNER, currency="CHF", **{"from": "2026-07"})
    # All he earned was salary: both rates are the same.
    assert his["totals"]["work"] == "12100.00"
    assert his["totals"]["rate"] == his["totals"]["rate_salary"]
    # Sent as it is: the app rounds it once.
    assert hundredths(his["totals"]["rate"]) == Decimal("82.45")
    assert hundredths(his["periods"][-1]["rate_salary"]) == Decimal("96.25")
    # Two months of history: no twelve months to measure either rate over.
    assert (his["periods"][-1]["rate_12"], his["periods"][-1]["rate_salary_12"]) == (None, None)
    # She was paid no salary: there is nothing to measure what she kept against.
    hers = report(owner=PARTNER, currency="CHF", **{"from": "2026-07"})["totals"]
    assert (hers["work"], hers["rate"], hers["rate_salary"]) == ("0.00", None, None)


@pytest.fixture(scope="module")
def years(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    """The twenty months of the savings tests: enough for the twelve before July 2026."""
    path: Path = tmp_path_factory.mktemp("analysis-years") / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, helpers.CLOSED_AT)
    helpers.close(conn, OWNER, (year.START, year.END), year.END, ("migros", year.LUKAS))
    helpers.close(conn, PARTNER, (date(2026, 1, 1), year.END), year.END, ("migros", year.ANNA))
    conn.close()
    return TestClient(webapp.create_app(path), base_url=SITE)


def test_the_twelve_months_are_measured_against_income_and_salary(years: TestClient) -> None:
    params = {"owner": OWNER, "currency": "CHF"}
    sent = years.get("/api/cashflow", params={**params, "from": "2026-07", "to": "2026-07"})
    july = sent.json()["report"]["periods"][0]
    # August 2025 to July 2026: 39400 kept of the 60300 that came in, and of 60000 of salary.
    assert july["name"] == "2026-07"
    assert (hundredths(july["rate_12"]), hundredths(july["rate_salary_12"])) == (
        Decimal("65.34"),
        Decimal("65.67"),
    )
    month = years.get("/api/month", params={**params, "month": "2026-07"}).json()["month"]
    assert (month["rate_year"], month["rate_salary_year"]) == (
        july["rate_12"],
        july["rate_salary_12"],
    )


def test_the_household_is_sent_who_paid(client: TestClient) -> None:
    # What the two paid each other stays in the household; his 30 EUR count at 0.95.
    params = {"from": "2026-07", "currency": "CHF"}
    sent: dict[str, Any] = client.get("/api/cashflow", params=params).json()
    paid = sent["report"]["paid_by"]
    assert paid["spent"] == sent["report"]["totals"]["spent"] == "1983.70"
    assert paid["people"] == [
        {
            "name": "Anna",
            "spent": "60.00",
            "share": "3",
            "settled": "-140.00",
            "settled_share": "-7",
        },
        {
            "name": "Lukas",
            "spent": "1923.70",
            "share": "97",
            "settled": "2123.70",
            "settled_share": "107",
        },
    ]
    # His gift to her, as his statements have it.
    assert paid["moves"] == [{"sender": "Lukas", "receiver": "Anna", "amount": "200.00"}]
    assert paid["categories"][0] == {
        "name": "Home",
        "spent": "1850.00",
        "by": {"Anna": "0.00", "Lukas": "1850.00"},
    }
    alone = client.get("/api/cashflow", params={**params, "owner": OWNER}).json()
    assert alone["report"]["paid_by"] is None


def test_cashflow_api_keeps_stock_vesting_under_work_and_excludes_it_from_salary_metrics(
    tmp_path: Path,
) -> None:
    path = tmp_path / "vesting.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    rows = [
        txn("5000", date=date(2026, 8, 25), source_ref="1", **SALARY),
        txn(
            "3000",
            date=date(2026, 8, 26),
            source_ref="2",
            kind=Kind.INCOME,
            category=categories.STOCK_VESTING,
        ),
        txn("-2000", date=date(2026, 8, 10), source_ref="3", category=categories.RENT),
    ]
    close(conn, OWNER, (date(2026, 8, 1), date(2026, 8, 31)), ("migros", rows))
    conn.close()
    app_client = TestClient(webapp.create_app(path), base_url=SITE)
    report = app_client.get(
        "/api/cashflow", params={"owner": OWNER, "currency": "CHF", "from": "2026-08"}
    ).json()["report"]
    # Totals.work / rate_salary use cash Salary (5000); total income includes the 3000 vest (8000).
    assert report["totals"]["income"] == "8000.00"
    assert report["totals"]["work"] == "5000.00"
    assert hundredths(report["totals"]["rate"]) == Decimal("75.00")
    assert hundredths(report["totals"]["rate_salary"]) == Decimal("120.00")
    # Sources list both Salary and RSU separately under Work.
    assert [(s["group"], s["name"], s["total"]) for s in report["sources"]] == [
        ("Work", "Salary", "5000.00"),
        ("Work", "RSU", "3000.00"),
    ]
