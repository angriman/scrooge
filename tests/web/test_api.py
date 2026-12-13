"""The JSON of `/api`, and the frontend of its own at /app."""

import base64
import hashlib
import re
import time
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from scrooge import (
    build,
    categories,
    configfile,
    costbasis,
    importing,
    networth,
    overview,
    settings,
    staging,
)
from scrooge.models import CashBalance, Holding, Kind, OptionContract, TypedHolding
from scrooge.prices import rate_symbol
from scrooge.storage import db, store
from scrooge.storage import logos as store_logos
from scrooge.web import app as webapp
from scrooge.web import wire
from tests.fakes import FakeSource
from tests.storage.helpers import OCTOBER, OWNER, PARTNER, batch, migros, statement, trade, txn
from tests.test_income import SALARY, salaries
from tests.test_networth import (
    NOW,
    account,
    bought,
    close,
    day,
    deposit_and_pensions,
    ibkr,
    price,
    rate,
    spent,
)
from tests.test_overview import household
from tests.web import builders
from tests.web.test_login import STORED, sign_in

SITE = "http://127.0.0.1:8765"
NOVEMBER = date(2026, 11, 1)


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path: Path = tmp_path_factory.mktemp("api") / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    household(conn)
    conn.close()
    return path


@pytest.fixture(scope="module")
def client(database: Path) -> TestClient:
    return TestClient(webapp.create_app(database, currency="CHF"), base_url=SITE)


def test_the_session_names_the_people_and_the_currencies(client: TestClient) -> None:
    sent = client.get("/api/session").json()
    assert [person["name"] for person in sent["people"]] == sorted([OWNER, PARTNER])
    assert sent["currency"] == "CHF"
    assert sent["table_currencies"] == list(networth.DEFAULT_COLUMNS)
    assert sent["default_owner"] is None
    assert "EUR" in sent["currencies"]
    assert sent["language"] == "en"
    assert sent["languages"] == ["en", "it"]
    assert sent["read_only"] is False
    assert sent["signing"] is False
    assert sent["prices"] is False
    assert sent["token"]
    assert set(sent["build"]) == {"version", "sha", "date"}
    assert sent["build"]["version"] is not None
    assert sent["people"]
    assert sent["has_data"] is True
    assert sent["ui"] == {
        "currency_display": "symbol",
        "top_bar_selectors": False,
        "cashflow_salary_metrics": True,
        "securities_show_options": True,
        "investments_compare": [],
        "asset_palette": "classic",
        "asset_colors": {},
        "onboarding_completed": False,
        "editable": False,
    }

    assert {person["covered"] for person in sent["people"]} == {"2026-09-30"}


def test_the_session_exposes_ui_preferences_and_reflects_updates(
    database: Path, tmp_path: Path
) -> None:
    cfg = tmp_path / "scrooge.yaml"
    cfg.write_text(f"database: {database}\n", encoding="utf-8")
    initial = configfile.UIPreferences(
        currency_display="code",
        top_bar_selectors=True,
        cashflow_salary_metrics=False,
        securities_show_options=False,
        investments_compare=("sp500", "VTI"),
        asset_palette="nordic",
        asset_colors=(("ETFs", 3),),
    )
    app_client = TestClient(
        webapp.create_app(database, currency="CHF", config_path=cfg, ui=initial),
        base_url=SITE,
    )
    session = app_client.get("/api/session").json()
    assert session["ui"] == {
        "currency_display": "code",
        "top_bar_selectors": True,
        "cashflow_salary_metrics": False,
        "securities_show_options": False,
        "investments_compare": ["sp500", "VTI"],
        "asset_palette": "nordic",
        "asset_colors": {"ETFs": 3},
        "onboarding_completed": False,
        "editable": True,
    }

    updated = app_client.post(
        "/api/settings/preferences",
        json={
            "currency_display": "symbol",
            "top_bar_selectors": False,
            "onboarding_completed": True,
        },
        headers={"x-token": session["token"]},
    )
    assert updated.status_code == 200
    after = app_client.get("/api/session").json()
    assert after["ui"] == {
        "currency_display": "symbol",
        "top_bar_selectors": False,
        "cashflow_salary_metrics": True,
        "securities_show_options": True,
        "investments_compare": [],
        "asset_palette": "classic",
        "asset_colors": {},
        "onboarding_completed": True,
        "editable": True,
    }

    ro = TestClient(
        webapp.create_app(database, currency="CHF", config_path=cfg, ui=initial, read_only=True),
        base_url=SITE,
    )
    assert ro.get("/api/session").json()["ui"]["editable"] is False


def test_the_session_has_data_tracks_empty_staged_committed_and_manual_dbs(tmp_path: Path) -> None:
    empty_db = tmp_path / "empty.db"
    db.create(empty_db, now=NOW)
    app_client = TestClient(webapp.create_app(empty_db, currency="CHF"), base_url=SITE)
    assert app_client.get("/api/session").json()["has_data"] is False

    # Staged statement alone keeps has_data False until committed.
    conn = db.connect(empty_db)
    staging.stage(
        conn,
        batch(migros("100", "-10.00", category=categories.GROCERIES), owner=OWNER),
        NOW,
    )
    conn.close()
    assert app_client.get("/api/session").json()["has_data"] is False

    # Recording a manual balance flips has_data to True even with zero committed statements.
    conn = db.connect(empty_db)
    staging.type_balance(
        conn,
        owner=OWNER,
        account="Manual Cash",
        day=date(2026, 7, 15),
        amount=Decimal(250),
        currency="CHF",
    )
    conn.close()
    assert app_client.get("/api/session").json()["has_data"] is True

    # Removing the manual balance reverts has_data to False; committing flips it back to True.
    conn = db.connect(empty_db)
    staging.remove_typed(conn, owner=OWNER, account="Manual Cash", day=date(2026, 7, 15))
    conn.close()
    assert app_client.get("/api/session").json()["has_data"] is False

    conn = db.connect(empty_db)
    staging.commit(conn, owner=OWNER, now=NOW)
    conn.close()
    assert app_client.get("/api/session").json()["has_data"] is True


def test_the_session_exposes_build_info_across_read_only_and_auth_boundaries(
    database: Path,
) -> None:
    info = build.Info(version="0.1.0", sha=None, date="2026-11-30")
    ro = TestClient(
        webapp.create_app(database, currency="CHF", read_only=True, build=info),
        base_url=SITE,
    )
    assert ro.get("/api/session").json()["build"] == {
        "version": "0.1.0",
        "sha": None,
        "date": "2026-11-30",
    }

    guarded = TestClient(
        webapp.create_app(database, password=STORED, build=info),
        base_url=SITE,
    )
    assert guarded.get("/api/session", follow_redirects=False).status_code == 401
    sign_in(guarded)
    assert guarded.get("/api/session").json()["build"] == {
        "version": "0.1.0",
        "sha": None,
        "date": "2026-11-30",
    }


def test_the_session_says_up_to_which_day_each_persons_statements_are_in(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    builders.household(path)  # Lukas: August committed; Anna: September staged, none committed
    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    covered = {p["name"]: p["covered"] for p in client.get("/api/session").json()["people"]}
    assert covered == {OWNER: "2026-08-31", PARTNER: None}
    conn = db.connect(path)
    staging.commit(conn, owner=PARTNER, now=builders.BUILT)
    conn.close()
    covered = {p["name"]: p["covered"] for p in client.get("/api/session").json()["people"]}
    assert covered == {OWNER: "2026-08-31", PARTNER: "2026-09-30"}


def test_someone_whose_only_account_is_not_monthly_has_no_day_covered(tmp_path: Path) -> None:
    """A broker that reports quarterly says nothing of a month: there is no day up to which
    Anna's statements are all in, so the page shows no "Complete up to" for her."""
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(conn, account("migros", "Migros", "CHF", "1000"))
    close(conn, account("morganstanley", "Morgan Stanley", "USD", "5000"), owner=PARTNER)
    conn.close()
    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    covered = {p["name"]: p["covered"] for p in client.get("/api/session").json()["people"]}
    assert covered == {OWNER: "2026-09-30", PARTNER: None}


def test_the_overview_is_the_services_figures_as_text(client: TestClient, database: Path) -> None:
    sent = client.get("/api/overview").json()
    with db.reading(database) as conn:
        shown = overview.run(conn, currency="CHF")
    assert sent["errors"] == []
    figures = sent["overview"]
    assert figures["currency"] == "CHF"
    assert shown.day is not None
    assert figures["day"] == shown.day.isoformat()
    assert figures["total"] == format(shown.total, "f")
    assert [part["name"] for part in figures["assets"]] == [part.name for part in shown.assets]
    assert figures["securities"]["value"] == format(shown.securities.value, "f")
    assert [part["name"] for part in figures["people"]] == sorted([OWNER, PARTNER])
    # Shares to the tenth the app shows, rounded once from the values: each cut adds up to 100.
    for cut in ("assets", "held", "liquidity", "liquidity_held", "cash", "cash_held", "people"):
        shares = [Decimal(part["share"]) for part in figures[cut]]
        assert all(share == share.quantize(Decimal("0.1")) for share in shares)
        assert sum(shares) == 100
    assert [part["name"] for part in figures["cash"]] == ["USD", "CHF"]
    assert figures["cash"][0]["native"] == "18450.00"
    assert figures["cash"][1]["native"] == "700.00"
    exact = shown.securities.value * 100 / shown.total
    assert figures["securities"]["share"] == str(exact.quantize(Decimal("0.1")))
    assert isinstance(sent["checks"], list)
    assert set(sent) == {"overview", "checks", "logos", "errors", "missing_rates"}
    assert sent["missing_rates"] is False
    assert sent["logos"] == {}
    assert [holding["symbol"] for holding in figures["top"]] == [h.symbol for h in shown.top]
    assert figures["top"] == [
        {
            "symbol": "912797ZZ1",
            "name": "",
            "asset": "Bills",
            "type": "bill",
            "currency": "USD",
            "maturity": "2026-12-24",
            "value": format(shown.top[0].value, "f"),
            "share": "32.0",
        },
        {
            "symbol": "GADG",
            "name": "",
            "asset": "Stocks",
            "type": "stock",
            "currency": "USD",
            "maturity": None,
            "value": format(shown.top[1].value, "f"),
            "share": "2.9",
        },
        {
            "symbol": "WIDG",
            "name": "Widget Index Fund",
            "asset": "ETFs",
            "type": "etf",
            "currency": "USD",
            "maturity": None,
            "value": format(shown.top[2].value, "f"),
            "share": "2.9",
        },
    ]
    assert figures["rest"] is None


def test_overview_sends_logos_rest_and_null_shares_when_net_worth_is_negative(
    tmp_path: Path,
) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    household(conn)
    store_logos.add(conn, "WIDG", b"<svg viewBox='0 0 1 1'></svg>", "widg.svg", NOW)
    rest_view = overview.run(conn, currency="USD", top=1)
    conn.close()

    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    sent = client.get("/api/overview").json()
    assert sent["logos"]["WIDG"].startswith(f"{SITE}/logos/WIDG?v=")

    wired = wire.summary(rest_view)
    assert isinstance(wired["top"], list)
    assert len(wired["top"]) == 1
    assert wired["rest"] == {"count": 2, "value": "1800.00", "share": "5.8"}

    neg_path = tmp_path / "negative.db"
    conn = db.connect(neg_path)
    db.migrate(conn, NOW)
    close(
        conn,
        account(
            "swisscard", "Swisscard", "CHF", "-300", spent("-120", day(12), account="Swisscard")
        ),
        ibkr(bought("WIDG", "2", "-100", day(15)), opening="100"),
    )
    rate(conn, "USD", day(1), "0.8")
    neg_rest = overview.run(conn, currency="USD", top=0)
    conn.close()

    neg_client = TestClient(webapp.create_app(neg_path, currency="USD"), base_url=SITE)
    neg_ov = neg_client.get("/api/overview").json()["overview"]
    assert neg_ov["top"] == [
        {
            "symbol": "WIDG",
            "name": "",
            "asset": "ETFs",
            "type": "etf",
            "currency": "USD",
            "maturity": None,
            "value": "100.00",
            "share": None,
        }
    ]
    assert neg_ov["rest"] is None
    assert wire.summary(neg_rest)["rest"] == {"count": 1, "value": "100.00", "share": None}


def test_one_persons_overview_has_no_people(client: TestClient) -> None:
    sent = client.get("/api/overview", params={"owner": OWNER, "currency": "EUR"}).json()
    assert sent["overview"]["currency"] == "EUR"
    assert sent["overview"]["people"] == []


def test_a_field_that_cannot_be_read_is_refused(client: TestClient) -> None:
    response = client.get("/api/overview", params={"currency": "XYZ"})
    assert response.status_code == 400
    assert response.json() == {"errors": ["'XYZ' is not one of EUR, CHF, USD, GBP, JPY."]}
    assert client.get("/api/networth", params={"by": "colour"}).status_code == 400


def test_someone_unknown_is_not_found_as_json(client: TestClient) -> None:
    response = client.get("/api/networth", params={"owner": "Nobody"})
    assert response.status_code == 404
    assert response.json() == {"errors": ["No owner named 'Nobody'."]}


def test_net_worth_runs_day_by_day_with_its_parts(client: TestClient) -> None:
    series = client.get("/api/networth", params={"by": "owner"}).json()["series"]
    assert series["currency"] == "CHF"
    assert [part["name"] for part in series["parts"]] == sorted([OWNER, PARTNER])
    assert all(len(part["values"]) == len(series["total"]) for part in series["parts"])
    assert client.get("/api/networth", params={"by": "total"}).json()["series"]["parts"] == []


def test_net_worth_is_cut_into_what_is_liquid_and_what_frozen(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    deposit_and_pensions(conn)
    conn.close()
    named = (networth.FrozenAccount("Rent deposit"), networth.FrozenAccount("Rent depot"))
    client = TestClient(webapp.create_app(path, currency="CHF", frozen=named), base_url=SITE)
    sent = client.get("/api/networth", params={"by": "liquidity"}).json()
    [error] = sent["errors"]
    assert error.startswith("No account is called Rent depot")
    assert sent["missing_rates"] is False
    series = sent["series"]
    assert [part["name"] for part in series["parts"]] == ["Frozen", "Liquid"]  # frozen below
    frozen, liquid = series["parts"]
    assert (frozen["values"][-1], liquid["values"][-1]) == ("23500.00", "1890.55")
    # The second pillar came into view on 10 September, the tenth day after 31 August.
    assert (frozen["arrived"], liquid["arrived"]) == ({"10": "20000.00"}, {})
    assert series["arrived"] == frozen["arrived"]
    # Only the cut by liquidity is about what is frozen: the others say nothing of it.
    asset_sent = client.get("/api/networth", params={"by": "asset"}).json()
    assert asset_sent["errors"] == []
    assert asset_sent["missing_rates"] is False
    # Missing FX rate alongside a frozen note flags missing_rates=True while keeping both messages.
    jpy_liq = client.get("/api/networth", params={"by": "liquidity", "currency": "JPY"}).json()
    assert jpy_liq["series"] is None
    assert jpy_liq["missing_rates"] is True
    assert len(jpy_liq["errors"]) == 2
    assert jpy_liq["errors"][0].startswith("No account is called Rent depot")
    # Overview forwards configured frozen accounts so Allocation Liquidity matches NetWorthCard.
    ov = client.get("/api/overview").json()["overview"]
    assert [(part["name"], part["value"]) for part in ov["liquidity"]] == [
        ("Liquid", "1890.55"),
        ("Frozen", "23500.00"),
    ]
    assert sum(Decimal(part["share"]) for part in ov["liquidity_held"]) == 100


def test_overview_cash_held_excludes_negative_currencies(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(
        conn,
        account("revolut", "Revolut EUR", "EUR", "10"),
        account("revolut", "Revolut USD", "USD", "-100"),
    )
    rate(conn, "EUR", day(1), "0.9")
    rate(conn, "USD", day(1), "0.8")
    conn.close()
    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    ov = client.get("/api/overview").json()["overview"]
    assert ov["cash"] == [
        {"name": "EUR", "native": "10.00", "value": "9.00", "share": None},
        {"name": "USD", "native": "-100.00", "value": "-80.00", "share": None},
    ]
    assert ov["cash_held"] == [
        {"name": "EUR", "native": "10.00", "value": "9.00", "share": "100.0"},
    ]


def test_overview_cash_omits_sub_cent_native_balances(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(
        conn,
        account("migros", "Migros CHF", "CHF", "500"),
        account("revolut", "Revolut EUR", "EUR", "0.004"),
        account("revolut", "Revolut USD", "USD", "-0.004"),
    )
    rate(conn, "EUR", day(1), "0.9")
    rate(conn, "USD", day(1), "0.8")
    conn.close()
    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    ov = client.get("/api/overview").json()["overview"]
    assert ov["cash"] == [
        {"name": "CHF", "native": "500.00", "value": "500.00", "share": "100.0"},
    ]
    assert ov["cash_held"] == [
        {"name": "CHF", "native": "500.00", "value": "500.00", "share": "100.0"},
    ]


def test_an_empty_database_has_nothing_to_show(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    conn.close()
    client = TestClient(webapp.create_app(path), base_url=SITE)
    sent_empty = client.get("/api/overview").json()
    figures = sent_empty["overview"]
    assert figures["day"] is None
    assert figures["assets"] == []
    assert figures["liquidity"] == []
    assert figures["liquidity_held"] == []
    assert figures["cash"] == []
    assert figures["cash_held"] == []
    assert figures["top"] == []
    assert figures["rest"] is None
    assert sent_empty["logos"] == {}
    assert sent_empty["missing_rates"] is False
    nw_empty = client.get("/api/networth").json()
    assert nw_empty["missing_rates"] is False
    series = nw_empty["series"]
    assert series == {
        "currency": "EUR",
        "first": None,
        "total": [],
        "arrived": {},
        "parts": [],
        "notes": [],
    }
    assert client.get("/api/month").json() == {
        "month": None,
        "errors": [],
        "missing_rates": False,
    }


def test_a_missing_rate_is_said_and_the_rest_is_shown(client: TestClient) -> None:
    sent = client.get("/api/overview", params={"currency": "JPY"}).json()
    assert sent["overview"] is None
    assert sent["errors"]
    assert sent["missing_rates"] is True
    nw = client.get("/api/networth", params={"currency": "JPY"}).json()
    assert nw["series"] is None
    assert nw["errors"]
    assert nw["missing_rates"] is True
    month = client.get("/api/month", params={"currency": "JPY"}).json()
    assert month["month"] is None
    assert month["errors"]
    assert month["missing_rates"] is True

    ok = client.get("/api/overview", params={"currency": "USD"}).json()
    assert ok["overview"] is not None
    assert ok["errors"] == []
    assert ok["missing_rates"] is False


def test_a_month_is_how_net_worth_moved_and_what_was_spent_as_text(client: TestClient) -> None:
    sent = client.get("/api/month", params={"currency": "USD"}).json()
    assert sent["errors"] == []
    shown = sent["month"]
    # The last month every account covers, and the months either side of it there are.
    assert (shown["month"], shown["first"], shown["last"], shown["over"]) == (
        "2026-09",
        "2026-09-01",
        "2026-09-30",
        True,
    )
    assert (shown["earlier"], shown["later"]) == ("2026-08", None)
    assert (shown["first_month"], shown["last_month"]) == ("2026-08", "2026-09")
    assert shown["before_day"] == "2026-08-31"
    assert [shown[k] for k in ("before", "after", "moved", "income", "spent", "saved")] == [
        "30975.00",
        "30847.50",
        "-127.50",
        "0.00",
        "150.00",
        "-150.00",
    ]
    assert (shown["other"], shown["rate"], shown["rate_year"]) == ("22.50", None, None)
    assert (shown["work"], shown["rate_salary"], shown["rate_salary_year"]) == ("0.00", None, None)
    assert shown["arrived"] == "0"
    assert shown["categories"] == [
        {"name": "Food", "spent": "150.00", "usual": None, "against_usual": None}
    ]
    assert shown["missing"] == []
    # August: the history starts on its last day, so how it moved is not known.
    august = client.get("/api/month", params={"month": "2026-08"}).json()["month"]
    assert (august["month"], august["before_day"], august["before"], august["moved"]) == (
        "2026-08",
        None,
        None,
        None,
    )


def test_a_month_sends_what_was_saved_of_income_and_of_salary(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    rows = (
        spent("5000", date(2026, 9, 25), **SALARY),
        spent("1000", date(2026, 9, 26), kind=Kind.INCOME, category=categories.INTEREST),
        spent("-1500", date(2026, 9, 10)),
    )
    close(conn, account("migros", "Migros", "CHF", "1000", *rows))
    conn.close()
    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    shown = client.get("/api/month").json()["month"]
    # 4500 kept of the 6000 that came in, and of the 5000 of salary.
    assert [shown[k] for k in ("income", "work", "rate", "rate_salary")] == [
        "6000.00",
        "5000.00",
        "75.00",
        "90.0",
    ]
    assert (shown["rate_year"], shown["rate_salary_year"]) == (None, None)


def test_a_month_with_next_to_nothing_in_sends_no_savings_rate(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    rows = (
        spent("15", date(2026, 9, 26), kind=Kind.INCOME, category=categories.INTEREST),
        spent("-1015", date(2026, 9, 10)),
    )
    close(conn, account("migros", "Migros", "CHF", "2000", *rows))
    conn.close()
    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    month = client.get("/api/month").json()["month"]
    assert [month[k] for k in ("income", "spent", "saved", "rate", "rate_salary")] == [
        "15.00",
        "1015.00",
        "-1000.00",
        None,
        None,
    ]
    report = client.get("/api/cashflow", params={"currency": "CHF"}).json()["report"]
    assert (report["totals"]["rate"], report["totals"]["rate_salary"]) == (None, None)
    assert (report["periods"][0]["rate"], report["periods"][0]["rate_salary"]) == (None, None)


def test_a_month_that_cannot_be_read_is_refused(client: TestClient) -> None:
    response = client.get("/api/month", params={"month": "September"})
    assert response.status_code == 400
    assert response.json() == {"errors": ["'September' is not a month written as 2026-10."]}
    bad_recap = client.get("/api/month", params={"recap": "quarter"})
    assert bad_recap.status_code == 400
    assert bad_recap.json() == {"errors": ["'quarter' is not month or ytd."]}


def test_ytd_month_endpoint_and_price_cap(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    household(conn)
    # Prices/FX rates extend into November, beyond committed September statements.
    store.set_rate(conn, date(2026, 11, 29), "USD", Decimal("0.82"), source="fetched:x")
    conn.close()
    client = TestClient(webapp.create_app(path, currency="USD"), base_url=SITE)
    default_month = client.get("/api/month").json()["month"]
    assert (
        default_month["month"],
        default_month["later"],
        default_month["first_month"],
        default_month["last_month"],
        default_month["ytd"],
        default_month["months"],
    ) == ("2026-09", None, "2026-08", "2026-09", False, 1)
    # Explicit future month clamps to latest statement month.
    clamped = client.get("/api/month", params={"month": "2026-11"}).json()["month"]
    assert (clamped["month"], clamped["later"], clamped["last_month"]) == (
        "2026-09",
        None,
        "2026-09",
    )
    # YTD endpoint returns Jan..Sep with ytd=True, months=9, no stepping links, and history bounds.
    ytd = client.get("/api/month", params={"recap": "ytd"}).json()["month"]
    assert (
        ytd["ytd"],
        ytd["months"],
        ytd["month"],
        ytd["first"],
        ytd["last"],
        ytd["over"],
        ytd["earlier"],
        ytd["later"],
        ytd["first_month"],
        ytd["last_month"],
        ytd["before_day"],
    ) == (
        True,
        9,
        "2026-01",
        "2026-01-01",
        "2026-09-30",
        True,
        None,
        None,
        "2026-08",
        "2026-09",
        "2026-08-31",
    )
    assert [ytd[k] for k in ("before", "after", "moved", "arrived", "other", "spent")] == [
        "30975.00",
        "30847.50",
        "-127.50",
        "0",
        "22.50",
        "150.00",
    ]


def test_month_endpoint_scopes_history_bounds_by_owner(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(conn, account("migros", "Migros", "CHF", "1000"), owner="Lukas", month=date(2026, 9, 1))
    close(
        conn,
        account("migros", "Migros", "CHF", "1000", month=OCTOBER),
        owner="Lukas",
        month=OCTOBER,
    )
    staging.type_balance(
        conn,
        owner="Anna",
        account="Vault",
        day=date(2026, 10, 15),
        amount=Decimal(500),
        currency="CHF",
    )
    conn.close()
    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    everyone = client.get("/api/month").json()["month"]
    lukas = client.get("/api/month", params={"owner": "Lukas"}).json()["month"]
    anna = client.get("/api/month", params={"owner": "Anna"}).json()["month"]
    assert (everyone["first_month"], everyone["last_month"]) == ("2026-08", "2026-10")
    assert (lukas["first_month"], lukas["last_month"]) == ("2026-08", "2026-10")
    assert (anna["first_month"], anna["last_month"]) == ("2026-10", "2026-10")


def test_what_waits_is_what_is_staged_and_the_accounts_left_behind(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    household(conn)
    # Two more months of Lukas's bank account: his card and his broker end two months before.
    for month in (OCTOBER, NOVEMBER):
        close(conn, account("migros", "Migros", "CHF", "700", month=month), month=month)
    # October of Anna's Revolut account, staged and not committed.
    revolut = account("revolut", "Revolut USD", "USD", "50", month=OCTOBER)
    staging.stage(conn, batch(revolut, owner=PARTNER, month=OCTOBER), NOW)
    conn.close()
    client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    sent = client.get("/api/attention").json()
    assert sent["staged"] == [{"owner": PARTNER, "count": 1}]
    assert [(line["owner"], line["account"], line["committed"]) for line in sent["behind"]] == [
        (OWNER, "IBKR USD", "2026-09-30"),
        (OWNER, "Swisscard", "2026-09-30"),
    ]
    assert (sent["differ"], sent["errors"]) == (0, [])
    hers = client.get("/api/attention", params={"owner": PARTNER}).json()
    assert (hers["staged"], hers["behind"]) == ([{"owner": PARTNER, "count": 1}], [])


def test_without_signing_in_the_api_says_so(database: Path) -> None:
    app = webapp.create_app(database, password=STORED)
    response = TestClient(app, base_url=SITE).get("/api/overview", follow_redirects=False)
    assert response.status_code == 401
    assert response.json() == {"errors": ["Sign in first."]}


SHELL = f'<html><body><!-- {"x" * 600} --><script>start("/app")</script></body></html>'
IMMUTABLE_JS = "export const label = " + repr("scrooge-" * 200) + ";\n"
BIG_JS = "export const chunk = " + repr("overview-" * 8000) + ";\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + bytes(1024)
WOFF2_BYTES = b"wOF2" + bytes(1024)
IMMUTABLE_CACHE = "public, max-age=31536000, immutable"


@pytest.fixture
def spa(tmp_path: Path) -> Path:
    folder = tmp_path / "spa"
    (folder / "_app" / "immutable" / "entry").mkdir(parents=True)
    (folder / "_app" / "immutable" / "chunks").mkdir(parents=True)
    (folder / "_app" / "immutable" / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(SHELL)
    (folder / "_app" / "start.js").write_text("export {}")
    (folder / "_app" / "immutable" / "entry" / "app.hash.js").write_text(IMMUTABLE_JS)
    (folder / "_app" / "immutable" / "chunks" / "big.hash.js").write_text(BIG_JS)
    (folder / "_app" / "immutable" / "assets" / "icon.hash.png").write_bytes(PNG_BYTES)
    (folder / "_app" / "immutable" / "assets" / "font.hash.woff2").write_bytes(WOFF2_BYTES)
    (tmp_path / "secret.txt").write_text("not served")
    return folder


def test_every_address_under_app_is_its_page_or_one_of_its_files(database: Path, spa: Path) -> None:
    client = TestClient(webapp.create_app(database, spa=spa), base_url=SITE)
    # The old addresses too: their pages are sent on to the new ones in the browser.
    for address in ("/app", "/app/", "/app/investments", "/app/accounts", "/app/holdings"):
        assert client.get(address).text == SHELL
    assert client.get("/app/_app/start.js").text == "export {}"
    assert client.get("/app/..%2Fsecret.txt").text == SHELL  # never a file outside it
    assert client.get("/apple").status_code == 404


def test_the_page_may_run_its_own_script_and_no_other(database: Path, spa: Path) -> None:
    client = TestClient(webapp.create_app(database, spa=spa), base_url=SITE)
    digest = base64.b64encode(hashlib.sha256(b'start("/app")').digest()).decode()
    policy = (
        f"default-src 'self'; script-src 'self' 'sha256-{digest}'; "
        "style-src 'self'; style-src-attr 'unsafe-inline'; frame-ancestors 'none'"
    )
    assert client.get("/app").headers["content-security-policy"] == policy
    for address in ("/app/investments", "/app/accounts", "/app/holdings"):
        assert client.get(address).headers["content-security-policy"] == policy
    assert client.get("/app/_app/start.js").headers["content-security-policy"] == policy


def test_the_servers_own_pages_keep_the_strict_policy(database: Path, spa: Path) -> None:
    client = TestClient(webapp.create_app(database, spa=spa), base_url=SITE, follow_redirects=False)
    strict = "default-src 'self'; frame-ancestors 'none'"
    for address in ("/", "/transactions.csv", "/api/session", "/apple"):
        assert client.get(address).headers["content-security-policy"] == strict


def test_root_redirects_to_app_when_spa_is_built(database: Path, spa: Path) -> None:
    client = TestClient(webapp.create_app(database, spa=spa), base_url=SITE, follow_redirects=False)
    plain = client.get("/")
    assert plain.status_code == 303
    assert plain.headers["location"] == "/app"
    filtered = client.get("/?owner=Anna&currency=USD")
    assert filtered.status_code == 303
    assert filtered.headers["location"] == "/app?owner=Anna&currency=USD"


def test_login_defaults_next_to_app_when_spa_is_built(database: Path, spa: Path) -> None:
    app = webapp.create_app(database, password=STORED, spa=spa)
    client = TestClient(app, base_url=SITE, follow_redirects=False)
    response = client.get("/login")
    assert response.status_code == 200
    assert 'name="next" value="/app"' in response.text


def test_before_it_is_built_app_says_how_to_build_it(database: Path, tmp_path: Path) -> None:
    client = TestClient(webapp.create_app(database, spa=tmp_path / "none"), base_url=SITE)
    response = client.get("/app/")
    assert response.status_code == 404
    assert "make web" in response.text
    assert "cache-control" not in response.headers
    asset = client.get("/app/_app/immutable/entry/app.hash.js")
    assert asset.status_code == 404
    assert "cache-control" not in asset.headers
    assert client.get("/").headers["content-security-policy"] == (
        "default-src 'self'; frame-ancestors 'none'"
    )


def test_app_shell_is_not_cached_and_immutable_assets_are_cached_forever(
    database: Path, spa: Path
) -> None:
    client = TestClient(webapp.create_app(database, spa=spa), base_url=SITE)
    for address in ("/app", "/app/", "/app/investments", "/app/index.html"):
        response = client.get(address)
        assert response.status_code == 200
        assert response.text == SHELL
        assert response.headers["cache-control"] == "no-cache"

    for address in (
        "/app/_app/immutable/entry/app.hash.js",
        "/app/_app/immutable/chunks/big.hash.js",
        "/app/_app/immutable/assets/icon.hash.png",
        "/app/_app/immutable/assets/font.hash.woff2",
    ):
        response = client.get(address)
        assert response.status_code == 200
        assert response.headers["cache-control"] == IMMUTABLE_CACHE

    non_immutable = client.get("/app/_app/start.js")
    assert non_immutable.status_code == 200
    assert "cache-control" not in non_immutable.headers

    # Path traversal out of _app/immutable/ never borrows the immutable header.
    escaped_shell = client.get("/app/_app/immutable/..%2F..%2Findex.html")
    assert escaped_shell.text == SHELL
    assert escaped_shell.headers["cache-control"] == "no-cache"

    escaped_js = client.get("/app/_app/immutable/..%2Fstart.js")
    assert escaped_js.text == "export {}"
    assert "cache-control" not in escaped_js.headers

    outside = client.get("/app/..%2Fsecret.txt")
    assert outside.text == SHELL
    assert outside.headers["cache-control"] == "no-cache"


def test_text_responses_are_gzipped_and_binary_assets_are_not(database: Path, spa: Path) -> None:
    client = TestClient(webapp.create_app(database, spa=spa), base_url=SITE)
    gzip_headers = {"accept-encoding": "gzip"}
    plain_headers = {"accept-encoding": "identity"}

    for address, expected in (
        ("/app/_app/immutable/entry/app.hash.js", IMMUTABLE_JS),
        ("/app/_app/immutable/chunks/big.hash.js", BIG_JS),
        ("/app", SHELL),
    ):
        compressed = client.get(address, headers=gzip_headers)
        plain = client.get(address, headers=plain_headers)
        assert compressed.status_code == 200
        assert compressed.headers["content-encoding"] == "gzip"
        assert "accept-encoding" in compressed.headers["vary"].lower()
        assert compressed.text == expected
        assert "content-encoding" not in plain.headers
        assert "accept-encoding" in plain.headers["vary"].lower()
        assert plain.text == expected
        assert compressed.num_bytes_downloaded < plain.num_bytes_downloaded

    api_gzip = client.get("/api/transactions", headers=gzip_headers)
    api_plain = client.get("/api/transactions", headers=plain_headers)
    assert len(api_plain.content) >= 500
    assert api_gzip.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in api_gzip.headers["vary"].lower()
    assert api_gzip.json() == api_plain.json()
    assert api_gzip.num_bytes_downloaded < api_plain.num_bytes_downloaded

    tiny = client.get("/app/_app/start.js", headers=gzip_headers)
    assert "content-encoding" not in tiny.headers
    assert tiny.text == "export {}"

    png = client.get("/app/_app/immutable/assets/icon.hash.png", headers=gzip_headers)
    assert "content-encoding" not in png.headers
    assert png.content == PNG_BYTES
    assert png.headers["cache-control"] == IMMUTABLE_CACHE

    woff2 = client.get("/app/_app/immutable/assets/font.hash.woff2", headers=gzip_headers)
    assert "content-encoding" not in woff2.headers
    assert woff2.content == WOFF2_BYTES
    assert woff2.headers["cache-control"] == IMMUTABLE_CACHE


def test_immutable_assets_keep_csp_and_require_sign_in_when_password_set(
    database: Path, spa: Path
) -> None:
    app = webapp.create_app(database, password=STORED, spa=spa)
    client = TestClient(app, base_url=SITE, follow_redirects=False)
    digest = base64.b64encode(hashlib.sha256(b'start("/app")').digest()).decode()
    policy = (
        f"default-src 'self'; script-src 'self' 'sha256-{digest}'; "
        "style-src 'self'; style-src-attr 'unsafe-inline'; frame-ancestors 'none'"
    )

    asset_path = "/app/_app/immutable/entry/app.hash.js"
    blocked = client.get(asset_path)
    assert blocked.status_code == 303
    assert blocked.headers["location"].startswith("/login?next=")
    assert "cache-control" not in blocked.headers
    assert blocked.headers["content-security-policy"] == policy

    assert sign_in(client).status_code == 303
    signed = client.get(asset_path, headers={"accept-encoding": "gzip"})
    assert signed.status_code == 200
    assert signed.headers["cache-control"] == IMMUTABLE_CACHE
    assert signed.headers["content-encoding"] == "gzip"
    assert signed.headers["content-security-policy"] == policy
    assert signed.text == IMMUTABLE_JS


def test_head_request_on_spa_shell_and_immutable_asset(database: Path, spa: Path) -> None:
    client = TestClient(webapp.create_app(database, spa=spa), base_url=SITE)
    shell_head = client.head("/app", headers={"accept-encoding": "gzip"})
    assert shell_head.status_code == 200
    assert shell_head.headers["cache-control"] == "no-cache"
    assert shell_head.content == b""

    asset_head = client.head(
        "/app/_app/immutable/entry/app.hash.js", headers={"accept-encoding": "gzip"}
    )
    assert asset_head.status_code == 200
    assert asset_head.headers["cache-control"] == IMMUTABLE_CACHE
    assert asset_head.content == b""


def test_without_a_frontend_there_is_no_app(client: TestClient) -> None:
    assert client.get("/app/").status_code == 404


def test_a_page_without_a_script_of_its_own_changes_no_policy(
    database: Path, tmp_path: Path
) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    (folder / "index.html").write_text('<script src="start.js"></script>')
    client = TestClient(webapp.create_app(database, spa=folder), base_url=SITE)
    assert client.get("/app").headers["content-security-policy"] == (
        "default-src 'self'; frame-ancestors 'none'"
    )


def test_what_is_held_is_sent_with_each_instrument_its_positions_and_its_spread(
    client: TestClient,
) -> None:
    sent = client.get("/api/holdings", params={"currency": "USD"}).json()
    assert sent["errors"] == []
    held = sent["holdings"]
    assert [held[k] for k in ("total", "cost", "gain", "return_percent", "unknown_cost")] == [
        "11672.50",
        "11650.00",
        "22.50",
        "0.19",
        0,
    ]
    assert held["accounts"] == 3
    # Each instrument, largest first, with its positions account by account; its share to
    # the tenth the app shows, shared out of the exact values so that they add up to 100.
    assert [
        (
            h["symbol"],
            h["type"],
            h["maturity"],
            h["share"],
            h["price_is_trade"],
            len(h["positions"]),
        )
        for h in held["holdings"]
    ] == [
        ("912797ZZ1", "bill", "2026-12-24", "84.6", False, 1),
        ("GADG", "stock", None, "7.7", False, 1),
        ("WIDG", "etf", None, "7.7", False, 3),
    ]
    widget = held["holdings"][2]["positions"]
    assert [(p["owner"], p["account"], p["value"]) for p in widget] == [
        (OWNER, "IBKR USD", "500.00"),
        (PARTNER, "IBKR USD", "350.00"),
        (PARTNER, "Revolut USD", "50.00"),
    ]
    assert list(held["spread"]) == ["asset", "currency", "account", "owner"]
    assert held["spread"]["currency"] == [{"name": "USD", "value": "11672.50", "share": "100.0"}]
    [bill] = held["ladder"]
    assert (bill["maturity"], bill["face"], bill["interest"]) == ("2026-12-24", "10000", "150.00")


def test_holdings_api_marks_trade_priced_open_holding_and_omits_closed_warning(
    tmp_path: Path,
) -> None:
    path = tmp_path / "trade-priced.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(
        conn,
        ibkr(
            bought("WIDG", "10", "-500", day(10)),
            bought("GADG", "3", "-900", day(16), asset_tab="Stocks"),
            bought("OLDX", "5", "-250", day(10), asset_tab="Stocks"),
            bought("OLDX", "-5", "270", day(18), asset_tab="Stocks"),
        ),
    )
    price(conn, "WIDG", day(30), "55")
    conn.close()

    api_client = TestClient(webapp.create_app(path, currency="USD"), base_url=SITE)
    held = api_client.get("/api/holdings", params={"currency": "USD"}).json()["holdings"]
    assert [(h["symbol"], h["price_is_trade"]) for h in held["holdings"]] == [
        ("GADG", True),
        ("WIDG", False),
    ]
    assert held["notes"] == ["No close is stored for GADG: valued at the price of the last trade."]


def test_what_is_held_without_a_rate_says_so(client: TestClient, tmp_path: Path) -> None:
    sent = client.get("/api/holdings", params={"currency": "JPY"}).json()
    assert (sent["holdings"], sent["errors"][0][:28]) == (None, "No exchange rate is stored f")
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    conn.close()
    empty = TestClient(webapp.create_app(path), base_url=SITE)
    assert empty.get("/api/holdings").json() == {"holdings": None, "logos": {}, "errors": []}


def test_every_account_is_sent_with_its_statements_and_what_it_holds(client: TestClient) -> None:
    sent = client.get("/api/statements", params={"currency": "USD"}).json()
    assert (sent["covered"], sent["errors"], sent["checks"]) == ("2026-09-30", [], [])
    accounts = {(a["owner"], a["account"]): a for a in sent["accounts"]}
    migros = accounts[OWNER, "Migros"]
    assert (migros["committed"], migros["staged"], migros["behind"]) == ("2026-09-30", None, False)
    assert (migros["balance"], migros["monthly"]) == ("875.00", True)
    assert migros["spans"] == [{"first": "2026-09-01", "last": "2026-09-30", "committed": True}]
    [statement] = migros["statements"]
    assert (statement["filename"], statement["committed"], statement["original"]) == (
        "Migros 2026-09.csv",
        True,
        None,
    )
    assert client.get("/api/statements", params={"currency": "JPY"}).json()["errors"]
    assert client.get("/api/statements", params={"currency": "XYZ"}).status_code == 400


def test_transactions_are_sent_newest_first_with_what_they_add_up_to(client: TestClient) -> None:
    sent = client.get("/api/transactions").json()
    dates = [row["date"] for row in sent["rows"]]
    assert dates == sorted(dates, reverse=True)
    assert sent["count"] == len(sent["rows"])
    assert sum(t["count"] for t in sent["totals"]) == sent["count"]
    for item in sent["totals"]:
        assert {
            "currency",
            "count",
            "total",
            "money_in",
            "money_out",
            "cashflow_in",
            "cashflow_out",
            "transfer_in",
            "transfer_out",
            "transfers",
            "transfer_count",
        } <= set(item)
        assert Decimal(item["money_in"]) >= 0
        assert Decimal(item["money_out"]) <= 0
        assert Decimal(item["money_in"]) + Decimal(item["money_out"]) == Decimal(item["total"])
        assert Decimal(item["cashflow_in"]) + Decimal(item["transfer_in"]) == Decimal(
            item["money_in"]
        )
        assert Decimal(item["cashflow_out"]) + Decimal(item["transfer_out"]) == Decimal(
            item["money_out"]
        )
        assert Decimal(item["cashflow_in"]) + Decimal(item["cashflow_out"]) + Decimal(
            item["transfers"]
        ) == Decimal(item["total"])
    assert sum(c["count"] for c in sent["by_category"]) == sent["count"]
    assert all("key" in c for c in sent["by_category"])
    assert sent["choices"]["leaves"]
    assert {group["side"] for group in sent["choices"]["leaves"]} == {
        "expenses",
        "income",
        "transfer",
    }
    assert sent["choices"]["groups"]
    assert "Home" in sent["choices"]["groups"]
    italian_choices = client.get("/api/transactions", params={"lang": "it"}).json()["choices"]
    assert "Casa" in italian_choices["groups"]
    assert {group["side"] for group in italian_choices["leaves"]} == {
        "expenses",
        "income",
        "transfer",
    }
    assert "expense" in sent["kinds"]
    assert {"recurring", "changeable", "category_parent", "merchant", "category_context"} <= set(
        sent["rows"][0]
    )
    page = client.get("/api/transactions", params={"offset": "1", "limit": "2"}).json()
    assert (page["offset"], page["rows"]) == (1, sent["rows"][1:3])
    assert page["count"] == sent["count"]


def test_transactions_follow_the_filter_and_refuse_one_that_cannot_be_read(
    client: TestClient,
) -> None:
    hers = client.get("/api/transactions", params={"owner": PARTNER}).json()
    assert hers["rows"]
    assert {row["owner"] for row in hers["rows"]} == {PARTNER}
    refused = client.get("/api/transactions", params={"from": "yesterday"})
    assert refused.status_code == 400
    assert refused.json()["errors"]

    inflows = client.get("/api/transactions", params={"direction": "in"}).json()
    assert inflows["rows"]
    assert all(Decimal(row["amount"]) > 0 for row in inflows["rows"])
    assert sum(t["count"] for t in inflows["totals"]) == inflows["count"]
    assert sum(c["count"] for c in inflows["by_category"]) == inflows["count"]
    assert all(Decimal(t["money_out"]) == 0 for t in inflows["totals"])

    outflows = client.get("/api/transactions", params={"direction": "out"}).json()
    assert outflows["rows"]
    assert all(Decimal(row["amount"]) < 0 for row in outflows["rows"])
    assert sum(t["count"] for t in outflows["totals"]) == outflows["count"]
    assert sum(c["count"] for c in outflows["by_category"]) == outflows["count"]
    assert all(Decimal(t["money_in"]) == 0 for t in outflows["totals"])

    bad_direction = client.get("/api/transactions", params={"direction": "nope"})
    assert bad_direction.status_code == 400
    assert bad_direction.json()["errors"] == ["'nope' is not in or out."]

    full = client.get("/api/transactions").json()
    excluded = client.get("/api/transactions", params={"exclude_transfers": "1"}).json()
    kept = client.get("/api/transactions", params={"exclude_transfers": "0"}).json()
    assert kept["count"] == full["count"]
    assert excluded["rows"]
    assert all(row["kind"] not in {"transfer", "fx", "internal"} for row in excluded["rows"])
    assert sum(t["count"] for t in excluded["totals"]) == excluded["count"]
    assert sum(c["count"] for c in excluded["by_category"]) == excluded["count"]
    assert all(
        t["transfer_count"] == 0
        and Decimal(t["transfers"]) == 0
        and Decimal(t["transfer_in"]) == 0
        and Decimal(t["transfer_out"]) == 0
        for t in excluded["totals"]
    )
    transfer_rows = [row for row in full["rows"] if row["kind"] in {"transfer", "fx", "internal"}]
    if transfer_rows:
        assert excluded["count"] < full["count"]


@pytest.fixture
def writable(tmp_path: Path) -> TestClient:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    household(conn)
    conn.close()
    return TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)


def _changeable(client: TestClient) -> dict[str, str]:
    rows: list[dict[str, str]] = client.get("/api/transactions").json()["rows"]
    return next(row for row in rows if row["changeable"])


def test_a_category_is_changed_with_the_token_of_the_session(writable: TestClient) -> None:
    row = _changeable(writable)
    other = next(
        name
        for group in writable.get("/api/transactions").json()["choices"]["leaves"]
        for name in group["names"]
        if name != row["category"]
    )
    token = writable.get("/api/session").json()["token"]
    sent = {"owner": row["owner"], "ids": [row["id"]], "category": other, "remember": False}
    response = writable.post("/api/transactions/category", json=sent, headers={"X-Token": token})
    assert response.json() == {"changed": 1, "errors": []}
    rows = writable.get("/api/transactions").json()["rows"]
    assert next(r for r in rows if r["id"] == row["id"])["category"] == other


def test_remembered_category_in_single_person_setup_saves_to_shared_rules(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    household(conn)
    conn.close()
    shared = tmp_path / "rules.yaml"
    shared.write_text("rules: []\n", encoding="utf-8")
    # Pick a changeable row of OWNER and configure OWNER's counterparty pattern to match it.
    probe = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    row = next(
        r
        for r in probe.get("/api/transactions", params={"owner": OWNER}).json()["rows"]
        if r["changeable"] and (r["counterparty"] or r["description"]).strip()
    )
    needle = (row["counterparty"] or row["description"]).strip()
    single_people = {OWNER: [re.compile(re.escape(needle), re.IGNORECASE)]}

    single = TestClient(
        webapp.create_app(path, rules=webapp.Rules(shared, single_people), currency="CHF"),
        base_url=SITE,
    )
    token = single.get("/api/session").json()["token"]
    sent = {"owner": OWNER, "ids": [row["id"]], "category": categories.GIFTS, "remember": True}
    response = single.post("/api/transactions/category", json=sent, headers={"X-Token": token})
    assert response.json() == {"changed": 1, "errors": []}
    assert not (tmp_path / "rules.lukas.yaml").exists()
    assert needle in shared.read_text(encoding="utf-8")

    # Multi-person still saves person-matching rows to rules.<owner>.yaml.
    shared_multi = tmp_path / "multi" / "rules.yaml"
    shared_multi.parent.mkdir()
    shared_multi.write_text("rules: []\n", encoding="utf-8")
    multi_people = {**single_people, PARTNER: [re.compile("ANNA", re.IGNORECASE)]}
    multi = TestClient(
        webapp.create_app(path, rules=webapp.Rules(shared_multi, multi_people), currency="CHF"),
        base_url=SITE,
    )
    token_m = multi.get("/api/session").json()["token"]
    sent_m = {"owner": OWNER, "ids": [row["id"]], "category": categories.DENTIST, "remember": True}
    response_m = multi.post("/api/transactions/category", json=sent_m, headers={"X-Token": token_m})
    assert response_m.json() == {"changed": 1, "errors": []}
    assert (shared_multi.parent / "rules.lukas.yaml").exists()
    assert needle in (shared_multi.parent / "rules.lukas.yaml").read_text(encoding="utf-8")


def test_a_change_without_the_token_or_from_another_site_is_refused(writable: TestClient) -> None:
    row = _changeable(writable)
    sent = {"owner": row["owner"], "ids": [row["id"]], "category": categories.RENT}
    assert writable.post("/api/transactions/category", json=sent).status_code == 403
    token = writable.get("/api/session").json()["token"]
    elsewhere = {"X-Token": token, "Origin": "https://example.com"}
    response = writable.post("/api/transactions/category", json=sent, headers=elsewhere)
    assert response.status_code == 403
    assert _changeable(writable)["category"] == row["category"]


def test_a_change_that_cannot_be_made_says_why(writable: TestClient) -> None:
    row = _changeable(writable)
    token = {"X-Token": writable.get("/api/session").json()["token"]}
    unknown = {"owner": row["owner"], "ids": [row["id"]], "category": "Nowhere"}
    response = writable.post("/api/transactions/category", json=unknown, headers=token)
    assert response.status_code == 409
    assert response.json()["errors"]
    garbled = writable.post("/api/transactions/category", content=b"[1, 2]", headers=token)
    assert garbled.status_code == 400


def _bulk_household(tmp_path: Path) -> TestClient:
    """Two owners with committed changeable (expense, income, transfer) and non-changeable rows."""
    path = tmp_path / "bulk.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(
        conn,
        account(
            "migros",
            "Migros",
            "CHF",
            "1000",
            spent("-45", day(3), description="HOTEL"),
            spent("15", day(4), kind=Kind.INCOME, category=categories.SALARY, description="REFUND"),
            spent("-300", day(5), kind=Kind.INTERNAL, category="", description="CARD DEBIT"),
        ),
        owner=OWNER,
    )
    close(
        conn,
        account(
            "migros",
            "Migros",
            "CHF",
            "500",
            spent("-60", day(6), description="TRAIN"),
            spent(
                "-200",
                day(7),
                kind=Kind.TRANSFER,
                category=categories.OWN_TRANSFER,
                description="SAVINGS",
            ),
        ),
        owner=PARTNER,
    )
    conn.close()
    return TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)


def test_bulk_category_edit_updates_multiple_owners_and_mixed_signs_atomically(
    tmp_path: Path,
) -> None:
    bulk = _bulk_household(tmp_path)
    token = {"X-Token": bulk.get("/api/session").json()["token"]}
    rows: list[dict[str, object]] = bulk.get("/api/transactions").json()["rows"]
    lukas_expense = next(r for r in rows if r["owner"] == OWNER and r["description"] == "HOTEL")
    lukas_income = next(r for r in rows if r["owner"] == OWNER and r["description"] == "REFUND")
    anna_expense = next(r for r in rows if r["owner"] == PARTNER and r["description"] == "TRAIN")
    anna_transfer = next(r for r in rows if r["owner"] == PARTNER and r["description"] == "SAVINGS")

    # Bulk-assign single-side expense category across owners & mixed signs (deduping duplicates).
    sent = {
        "items": [
            {"owner": OWNER, "id": lukas_expense["id"]},
            {"owner": OWNER, "id": lukas_income["id"]},
            {"owner": PARTNER, "id": anna_expense["id"]},
            {"owner": PARTNER, "id": anna_expense["id"]},
        ],
        "category": categories.GIFTS,
    }
    res = bulk.post("/api/transactions/category", json=sent, headers=token)
    assert res.status_code == 200
    assert res.json() == {"changed": 3, "errors": []}

    updated = {r["id"]: r for r in bulk.get("/api/transactions").json()["rows"]}
    assert updated[lukas_expense["id"]]["category"] == "Gifts"
    assert updated[lukas_expense["id"]]["kind"] == "expense"
    assert updated[lukas_income["id"]]["category"] == "Gifts"
    assert updated[lukas_income["id"]]["kind"] == "income"
    assert updated[anna_expense["id"]]["category"] == "Gifts"

    # Dual-side category ("Fees") resolves per row sign, and transfer converts kind atomically.
    dual = bulk.post(
        "/api/transactions/category",
        json={
            "items": [
                {"owner": OWNER, "id": lukas_expense["id"]},
                {"owner": OWNER, "id": lukas_income["id"]},
            ],
            "category": categories.FEES,
        },
        headers=token,
    )
    assert dual.status_code == 200
    assert dual.json() == {"changed": 2, "errors": []}

    to_transfer = bulk.post(
        "/api/transactions/category",
        json={
            "items": [
                {"owner": OWNER, "id": lukas_expense["id"]},
                {"owner": PARTNER, "id": anna_expense["id"]},
            ],
            "category": categories.OWN_TRANSFER,
        },
        headers=token,
    )
    assert to_transfer.status_code == 200
    after_transfer = {r["id"]: r for r in bulk.get("/api/transactions").json()["rows"]}
    assert after_transfer[lukas_expense["id"]]["kind"] == "transfer"
    assert after_transfer[anna_expense["id"]]["kind"] == "transfer"

    back_to_expense = bulk.post(
        "/api/transactions/category",
        json={
            "items": [{"owner": PARTNER, "id": anna_transfer["id"]}],
            "category": categories.GROCERIES,
        },
        headers=token,
    )
    assert back_to_expense.status_code == 200
    after_back = {r["id"]: r for r in bulk.get("/api/transactions").json()["rows"]}
    assert after_back[anna_transfer["id"]]["kind"] == "expense"
    assert after_back[anna_transfer["id"]]["category"] == "Groceries"


def test_bulk_category_edit_rolls_back_on_non_changeable_or_wrong_owner_and_validates_items(
    tmp_path: Path,
) -> None:
    bulk = _bulk_household(tmp_path)
    token = {"X-Token": bulk.get("/api/session").json()["token"]}
    rows: list[dict[str, object]] = bulk.get("/api/transactions").json()["rows"]
    lukas_row = next(r for r in rows if r["owner"] == OWNER and r["description"] == "HOTEL")
    anna_row = next(r for r in rows if r["owner"] == PARTNER and r["description"] == "TRAIN")
    non_changeable = next(r for r in rows if not r["changeable"])

    before_cat = lukas_row["category"]
    # Non-changeable row in batch -> 409 and zero partial writes.
    bad_kind = bulk.post(
        "/api/transactions/category",
        json={
            "items": [
                {"owner": OWNER, "id": lukas_row["id"]},
                {"owner": non_changeable["owner"], "id": non_changeable["id"]},
            ],
            "category": categories.RENT,
        },
        headers=token,
    )
    assert bad_kind.status_code == 409
    assert bad_kind.json()["changed"] == 0
    after = {r["id"]: r for r in bulk.get("/api/transactions").json()["rows"]}
    assert after[lukas_row["id"]]["category"] == before_cat

    # Mismatched owner on second item -> 409 and zero partial writes.
    wrong_owner = bulk.post(
        "/api/transactions/category",
        json={
            "items": [
                {"owner": OWNER, "id": lukas_row["id"]},
                {"owner": OWNER, "id": anna_row["id"]},
            ],
            "category": categories.RENT,
        },
        headers=token,
    )
    assert wrong_owner.status_code == 409
    assert wrong_owner.json()["changed"] == 0
    after = {r["id"]: r for r in bulk.get("/api/transactions").json()["rows"]}
    assert after[lukas_row["id"]]["category"] == before_cat

    # Malformed or conflicting payloads -> 400.
    bad_payloads: list[dict[str, object]] = [
        {"items": [], "category": categories.RENT},
        {"items": "not-a-list", "category": categories.RENT},
        {"items": ["not-a-dict"], "category": categories.RENT},
        {"items": [{"owner": "", "id": lukas_row["id"]}], "category": categories.RENT},
        {"items": [{"owner": OWNER, "id": "   "}], "category": categories.RENT},
        {"items": [{"owner": 123, "id": lukas_row["id"]}], "category": categories.RENT},
        {
            "owner": OWNER,
            "ids": [lukas_row["id"]],
            "items": [{"owner": OWNER, "id": lukas_row["id"]}],
            "category": categories.RENT,
        },
        {"owner": OWNER, "ids": "not-a-list", "category": categories.RENT},
    ]
    for payload in bad_payloads:
        res = bulk.post("/api/transactions/category", json=payload, headers=token)
        assert res.status_code == 400, payload
        assert res.json()["errors"]


def test_a_copy_refuses_every_change(database: Path) -> None:
    copy = TestClient(webapp.create_app(database, read_only=True), base_url=SITE)
    session = copy.get("/api/session").json()
    assert session["rules"] is False
    assert session["prices"] is False
    row = _changeable(copy)
    sent = {"owner": row["owner"], "ids": [row["id"]], "category": categories.RENT}
    headers = {"X-Token": session["token"]}
    assert copy.post("/api/transactions/category", json=sent, headers=headers).status_code == 403
    assert copy.post("/api/prices", headers=headers).status_code == 403


def test_the_cash_flow_is_of_the_year_to_date_unless_a_range_is_asked(client: TestClient) -> None:
    sent = client.get("/api/cashflow").json()
    # The fixture's statements only cover September 2026, so YTD starts at the first month.
    assert (sent["first"], sent["last"], sent["by"], sent["errors"]) == (
        "2026-09-01",
        None,
        "month",
        [],
    )
    assert [r["label"] for r in sent["ranges"]] == ["1M", "6M", "YTD", "1Y"]
    assert [r["key"] for r in sent["ranges"]] == ["1m", "6m", "ytd", "1y"]
    shown = sent["report"]
    assert shown["currency"] == "CHF"
    assert [period["name"] for period in shown["periods"]] == ["2026-09"]
    assert shown["months"] == 1
    assert shown["periods"][-1]["spent_by"] == {"Food": "120.00"}
    assert [category["name"] for category in shown["categories"]] == ["Food"]
    assert shown["categories"][0]["monthly"] == "120.00"
    assert shown["totals"]["spent"] == "120.00"
    assert "as_paid" not in shown
    assert "as_paid_totals" not in shown
    quarters = client.get("/api/cashflow", params={"by": "quarter", "from": "2026-07"}).json()
    assert [period["name"] for period in quarters["report"]["periods"]] == ["2026-Q3"]


def test_a_period_of_another_page_picks_the_months_of_the_cash_flow(client: TestClient) -> None:
    def first(**params: str) -> str | None:
        found: str | None = client.get("/api/cashflow", params=params).json()["first"]
        return found

    # Statements only start in September 2026, so every broader range clamps to that month.
    assert first(range="1m") == "2026-09-01"
    assert first(range="6m") == "2026-09-01"
    assert first(range="1y") == "2026-09-01"
    assert first(range="ytd") == "2026-09-01"
    assert first(range="6m", **{"from": "2026-05"}) == "2026-09-01"
    sent = client.get("/api/cashflow").json()
    assert [r["range"] for r in sent["ranges"]] == ["1m", "6m", "ytd", "1y"]
    assert client.get("/api/cashflow", params={"range": "2w"}).status_code == 400
    assert client.get("/api/cashflow", params={"range": "3m"}).status_code == 400


def test_cash_flow_clamps_ranges_to_the_first_statement_month(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    # Statements start mid-August and run through September: 2 months in a 9-month YTD range.
    aug = date(2026, 8, 1)
    sep = date(2026, 9, 1)
    close(
        conn,
        account(
            "migros",
            "Migros",
            "CHF",
            "1000",
            spent("-100", date(2026, 8, 12)),
            month=aug,
        ),
        month=aug,
    )
    close(
        conn,
        account(
            "migros",
            "Migros",
            "CHF",
            "900",
            spent("-200", date(2026, 9, 15)),
            month=sep,
        ),
        month=sep,
    )
    conn.close()
    local = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)

    for params in ({}, {"range": "ytd"}, {"range": "1y"}):
        sent = local.get("/api/cashflow", params=params).json()
        assert sent["first"] == "2026-08-01"
        shown = sent["report"]
        assert [p["name"] for p in shown["periods"]] == ["2026-08", "2026-09"]
        assert shown["months"] == 2
        # 300 over 2 statement-covered months = 150/month (not divided by 9 or 12).
        assert shown["categories"][0]["monthly"] == "150.00"

    quarter = local.get("/api/cashflow", params={"range": "1y", "by": "quarter"}).json()
    assert [p["name"] for p in quarter["report"]["periods"]] == ["2026-Q3"]
    assert quarter["report"]["months"] == 2

    year = local.get("/api/cashflow", params={"range": "1y", "by": "year"}).json()
    assert [p["name"] for p in year["report"]["periods"]] == ["2026"]
    assert year["report"]["months"] == 2

    earlier = local.get("/api/cashflow", params={"from": "2025", "to": "2025"}).json()
    assert earlier["report"]["totals"] is None
    assert earlier["report"]["periods"] == []
    assert earlier["report"]["months"] == 0


def test_cash_flow_clamps_earlier_year_and_all_when_history_starts_mid_year(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    jul_2025 = date(2025, 7, 1)
    sep_2026 = date(2026, 9, 1)
    close(
        conn,
        account(
            "migros",
            "Migros",
            "CHF",
            "1000",
            spent("-600", date(2025, 7, 15)),
            month=jul_2025,
        ),
        month=jul_2025,
    )
    close(
        conn,
        account(
            "migros",
            "Migros",
            "CHF",
            "400",
            spent("-300", date(2026, 9, 15)),
            month=sep_2026,
        ),
        month=sep_2026,
    )
    conn.close()
    local = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)

    # Unclamped periods within the history keep their exact starts.
    assert local.get("/api/cashflow", params={"range": "1m"}).json()["first"] == "2026-09-01"
    assert local.get("/api/cashflow", params={"range": "6m"}).json()["first"] == "2026-04-01"
    assert local.get("/api/cashflow", params={"range": "ytd"}).json()["first"] == "2026-01-01"
    assert local.get("/api/cashflow", params={"range": "1y"}).json()["first"] == "2025-10-01"
    assert (
        local.get("/api/cashflow", params={"range": "6m", "from": "2026-05"}).json()["first"]
        == "2026-05-01"
    )

    # "All" and "2025" both start in July 2025 (never January 2025).
    all_sent = local.get("/api/cashflow", params={"range": "all"}).json()
    assert all_sent["first"] == "2025-07-01"
    assert all_sent["report"]["months"] == 15
    assert all_sent["report"]["periods"][0]["name"] == "2025-07"
    assert [r["key"] for r in all_sent["ranges"]] == ["1m", "6m", "ytd", "1y", "2025", "all"]
    assert [r["range"] for r in all_sent["ranges"]] == ["1m", "6m", "ytd", "1y", "2025", "all"]

    for params in ({"from": "2025", "to": "2025"}, {"range": "2025"}):
        y2025 = local.get("/api/cashflow", params=params).json()
        assert (y2025["first"], y2025["last"]) == ("2025-07-01", "2025-12-31")
        assert y2025["report"]["months"] == 6
        assert y2025["report"]["categories"][0]["monthly"] == "100.00"

    # A range ending before the first statement month is never inverted.
    for params in ({"from": "2024", "to": "2024"}, {"range": "2024"}):
        y2024 = local.get("/api/cashflow", params=params).json()
        assert (y2024["first"], y2024["last"], y2024["report"]["totals"]) == (
            "2024-01-01",
            "2024-12-31",
            None,
        )

    # An open-ended `to` within the history clamps its start to the first statement month.
    to_sep = local.get("/api/cashflow", params={"to": "2026-09"}).json()
    assert (to_sep["first"], to_sep["last"]) == ("2025-07-01", "2026-09-30")

    # Partial boundary periods clamp `first`/`last` to the active range bounds.
    by_year = local.get("/api/cashflow", params={"range": "1y", "by": "year"}).json()["report"]
    assert [(p["name"], p["first"], p["last"]) for p in by_year["periods"]] == [
        ("2025", "2025-10-01", "2025-12-31"),
        ("2026", "2026-01-01", "2026-09-30"),
    ]
    by_quarter = local.get(
        "/api/cashflow", params={"from": "2025-08", "to": "2025-11", "by": "quarter"}
    ).json()["report"]
    assert [(p["name"], p["first"], p["last"]) for p in by_quarter["periods"]] == [
        ("2025-Q3", "2025-08-01", "2025-09-30"),
        ("2025-Q4", "2025-10-01", "2025-11-30"),
    ]
    mid_month = local.get(
        "/api/cashflow", params={"from": "2026-09-05", "to": "2026-09-20"}
    ).json()["report"]
    assert [(p["name"], p["first"], p["last"]) for p in mid_month["periods"]] == [
        ("2026-09", "2026-09-05", "2026-09-20"),
    ]


def test_cash_flow_lists_all_prior_calendar_years_before_all(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    for year, opening, delta in (
        (2022, "2000", "-100"),
        (2024, "1900", "-200"),
        (2025, "1700", "-300"),
        (2026, "1400", "-400"),
    ):
        month = date(year, 9, 1)
        close(
            conn,
            account(
                "migros",
                "Migros",
                "CHF",
                opening,
                spent(delta, date(year, 9, 15)),
                month=month,
            ),
            month=month,
        )
    conn.close()
    local = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)

    sent = local.get("/api/cashflow").json()
    assert [r["label"] for r in sent["ranges"]] == [
        "1M",
        "6M",
        "YTD",
        "1Y",
        "2025",
        "2024",
        "2023",
        "2022",
        "All",
    ]
    assert [r["key"] for r in sent["ranges"]] == [
        "1m",
        "6m",
        "ytd",
        "1y",
        "2025",
        "2024",
        "2023",
        "2022",
        "all",
    ]
    assert [r["range"] for r in sent["ranges"]] == [
        "1m",
        "6m",
        "ytd",
        "1y",
        "2025",
        "2024",
        "2023",
        "2022",
        "all",
    ]

    y2025 = local.get("/api/cashflow", params={"range": "2025"}).json()
    assert (y2025["first"], y2025["last"], y2025["report"]["totals"]["spent"]) == (
        "2025-01-01",
        "2025-12-31",
        "300.00",
    )
    y2024 = local.get("/api/cashflow", params={"range": "2024"}).json()
    assert (y2024["first"], y2024["last"], y2024["report"]["totals"]["spent"]) == (
        "2024-01-01",
        "2024-12-31",
        "200.00",
    )
    # Gap year within history returns zeroed totals without inverting dates.
    y2023 = local.get("/api/cashflow", params={"range": "2023"}).json()
    assert (
        y2023["first"],
        y2023["last"],
        y2023["report"]["totals"]["income"],
        y2023["report"]["totals"]["spent"],
    ) == ("2023-01-01", "2023-12-31", "0.00", "0.00")
    # Partial first year clamps `first` to the first statement month.
    y2022 = local.get("/api/cashflow", params={"range": "2022"}).json()
    assert (y2022["first"], y2022["last"], y2022["report"]["totals"]["spent"]) == (
        "2022-09-01",
        "2022-12-31",
        "100.00",
    )


def test_cash_flow_sources_send_monthly_usual_and_year_before(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    # 12 months of 2025 salary + 2 months of 2026 (Jan-Feb), plus a cashback in Feb 2026.
    rows = [
        *salaries("5000", date(2025, 1, 1), 12),
        *salaries("6000", date(2026, 1, 1), 2),
        txn("-100", date=date(2026, 1, 10), source_ref="g1"),
        txn(
            "30",
            date=date(2026, 2, 10),
            source_ref="cb1",
            kind=Kind.INCOME,
            category=categories.CASHBACK,
        ),
    ]
    builders.close(conn, OWNER, (date(2025, 1, 1), date(2026, 2, 28)), ("migros", rows))
    conn.close()
    local = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)

    ytd = local.get("/api/cashflow", params={"range": "ytd"}).json()["report"]
    assert ytd["months"] == 2
    assert ytd["sources"] == [
        {
            "group": "Work",
            "name": "Salary",
            "count": 2,
            "total": "12000.00",
            "monthly": "6000.00",
            "usual": "5000.00",
            "year_before": "10000.00",
        },
        {
            "group": "Other",
            "name": "Cashback",
            "count": 1,
            "total": "30.00",
            "monthly": "15.00",
            "usual": "0.00",
            "year_before": "0.00",
        },
    ]

    # Before 12 months are known, usual and year_before are null while monthly uses clamped months.
    early = local.get("/api/cashflow", params={"from": "2024-01", "to": "2025-03"}).json()
    assert early["first"] == "2025-01-01"
    assert early["report"]["sources"] == [
        {
            "group": "Work",
            "name": "Salary",
            "count": 3,
            "total": "15000.00",
            "monthly": "5000.00",
            "usual": None,
            "year_before": None,
        },
    ]


def test_a_cash_flow_that_cannot_be_read_is_refused(client: TestClient) -> None:
    assert client.get("/api/cashflow", params={"by": "decade"}).status_code == 400
    assert client.get("/api/cashflow", params={"owner": "Zoe"}).status_code == 400
    assert client.get("/api/cashflow", params={"currency": "XYZ"}).status_code == 400


def test_an_empty_database_has_no_cash_flow(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    conn.close()
    sent = TestClient(webapp.create_app(path), base_url=SITE).get("/api/cashflow").json()
    assert (sent["first"], sent["ranges"], sent["errors"]) == (None, [], [])


def test_rates_and_shares_of_the_cash_flow_are_in_percent(client: TestClient) -> None:
    shown = client.get("/api/cashflow").json()["report"]
    assert shown["categories"][0]["share"] == "100"


def test_choosing_a_language_remembers_it_in_a_cookie_and_translates_categories(
    database: Path,
) -> None:
    client = TestClient(webapp.create_app(database, currency="CHF"), base_url=SITE)
    token = client.get("/api/session").json()["token"]
    assert client.post("/api/language", json={"language": "it"}).status_code == 403
    assert (
        client.post(
            "/api/language", json={"language": "fr"}, headers={"x-token": token}
        ).status_code
        == 400
    )
    assert (
        client.post("/api/language", content="not-json", headers={"x-token": token}).status_code
        == 400
    )

    chosen = client.post("/api/language", json={"language": "it"}, headers={"x-token": token})
    assert chosen.status_code == 200
    assert chosen.json()["language"] == "it"
    assert client.get("/api/session").json()["language"] == "it"

    shown = client.get("/api/cashflow").json()["report"]
    expected_food = categories.LABELS_IT[categories.GROUP_FOOD]
    assert [category["name"] for category in shown["categories"]] == [expected_food]
    assert (
        client.get("/api/cashflow", params={"lang": "en"}).json()["report"]["categories"][0]["name"]
        == categories.LABELS_EN[categories.GROUP_FOOD]
    )
    csv_it = client.get("/transactions.csv").text
    assert categories.LABELS_IT[categories.GROCERIES] in csv_it
    assert expected_food in csv_it


def test_choosing_a_language_is_allowed_in_read_only_mode(database: Path) -> None:
    client = TestClient(webapp.create_app(database, currency="CHF", read_only=True), base_url=SITE)
    token = client.get("/api/session").json()["token"]
    chosen = client.post("/api/language", json={"language": "it"}, headers={"x-token": token})
    assert chosen.status_code == 200
    assert client.get("/api/session").json()["language"] == "it"


def test_holding_detail_returns_series_and_transactions(client: TestClient, database: Path) -> None:
    response = client.get(
        "/api/holdings/detail",
        params={"symbol": "WIDG", "currency": "USD", "instrument_currency": "USD", "asset": "ETFs"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["errors"] == []
    detail = body["detail"]
    assert detail["symbol"] == "WIDG"
    assert detail["currency"] == "USD"
    assert detail["series"]
    assert detail["series"][-1]["value"] == "900.00"
    assert detail["total_transactions"] == 3
    assert len(detail["transactions"]) == 3

    # Missing FX rate leaves transactions populated while flagging the chart error.
    no_rate = client.get("/api/holdings/detail", params={"symbol": "WIDG", "currency": "JPY"})
    assert no_rate.status_code == 200
    partial = no_rate.json()
    assert partial["detail"]["series"] == []
    assert partial["detail"]["total_transactions"] == 3
    assert partial["errors"]

    # Read-only mode still serves GET /api/holdings/detail cleanly.
    ro = TestClient(webapp.create_app(database, currency="USD", read_only=True), base_url=SITE)
    assert ro.get("/api/holdings/detail", params={"symbol": "912797ZZ1"}).status_code == 200


def test_holding_detail_validation_and_not_found(client: TestClient) -> None:
    assert client.get("/api/holdings/detail").status_code == 400
    assert (
        client.get(
            "/api/holdings/detail", params={"symbol": "WIDG", "instrument_currency": "12"}
        ).status_code
        == 400
    )
    assert (
        client.get("/api/holdings/detail", params={"symbol": "WIDG", "asset": "Magic"}).status_code
        == 400
    )
    assert (
        client.get("/api/holdings/detail", params={"symbol": "WIDG", "limit": "0"}).status_code
        == 400
    )
    assert (
        client.get("/api/holdings/detail", params={"symbol": "WIDG", "owner": "Zoe"}).status_code
        == 400
    )
    assert client.get("/api/holdings/detail", params={"symbol": "UNKNOWN"}).status_code == 404


def test_portfolio_performance_returns_breakdowns_and_filters_accounts(
    client: TestClient,
) -> None:
    response = client.get("/api/portfolio-performance", params={"range": "all"})
    assert response.status_code == 200
    body = response.json()
    assert body["errors"] == []
    perf = body["performance"]
    assert perf["currency"] == "CHF"
    assert perf["range"] == "all"
    assert perf["totals"] is not None
    assert perf["values"][0] == "0.00"
    assert perf["values"][-1] == perf["totals"]["gain"]
    assert len(perf["returns"]) == len(perf["values"])
    assert perf["returns"][-1] == perf["totals"]["twr"]
    assert perf["accounts"]
    assert perf["by_account"]
    assert perf["by_holding"]
    for acct_slice in perf["by_account"]:
        assert isinstance(acct_slice["returns"], list)
        if acct_slice["returns"]:
            assert len(acct_slice["returns"]) == len(perf["values"])
            assert acct_slice["returns"][-1] == acct_slice["twr"]
    for holding_slice in perf["by_holding"]:
        assert isinstance(holding_slice["returns"], list)
        if holding_slice["kind"] in ("holding", "bills"):
            assert len(holding_slice["returns"]) == len(perf["values"])
            assert holding_slice["returns"][-1] == holding_slice["twr"]
        else:
            assert holding_slice["returns"] == []
    assert perf["baselines"] == []
    assert perf["missing_baselines"] == []
    assert any(item["key"] == "60_40" for item in perf["available_baselines"])
    assert sum(Decimal(s["gain"]) for s in perf["by_account"]) == Decimal(perf["totals"]["gain"])
    assert sum(Decimal(s["gain"]) for s in perf["by_holding"]) == Decimal(perf["totals"]["gain"])

    with_missing = client.get(
        "/api/portfolio-performance", params={"range": "all", "compare": "sp500|60_40"}
    ).json()["performance"]
    assert with_missing["baselines"] == []
    assert with_missing["missing_baselines"] == ["sp500", "60_40"]

    all_accts = client.get(
        "/api/portfolio-performance", params={"range": "all", "accounts": "*"}
    ).json()["performance"]
    assert all(acct["included"] for acct in all_accts["accounts"])
    assert all(isinstance(acct["sub_accounts"], list) for acct in all_accts["accounts"])

    ibkr = next((acct for acct in all_accts["accounts"] if acct["name"] == "IBKR"), None)
    if ibkr and len(ibkr["sub_accounts"]) > 1:
        first_sub = ibkr["sub_accounts"][0]
        sub_only = client.get(
            "/api/portfolio-performance", params={"range": "all", "accounts": first_sub["key"]}
        )
        assert sub_only.status_code == 200
        sub_perf = sub_only.json()["performance"]
        assert [s["name"] for s in sub_perf["by_account"]] == [first_sub["name"]]

    none_accts = client.get(
        "/api/portfolio-performance", params={"range": "all", "accounts": "none"}
    ).json()["performance"]
    assert none_accts["totals"] is None

    assert client.get("/api/portfolio-performance", params={"range": "9y"}).status_code == 400
    assert (
        client.get("/api/portfolio-performance", params={"accounts": "Nonexistent"}).status_code
        == 400
    )
    assert (
        client.get("/api/portfolio-performance", params={"compare": "Nonexistent"}).status_code
        == 400
    )


def test_portfolio_performance_serializes_baseline_daily_returns(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(conn, ibkr(bought("WIDG", "10", "-1000", day(5))))
    price(conn, "WIDG", day(5), "100")
    price(conn, "WIDG", day(25), "115")
    conn.execute(
        "INSERT INTO instruments (symbol, type, currency, price_symbol) "
        "VALUES ('VOO', 'etf', 'USD', 'VOO')"
    )
    price(conn, "VOO", day(28, 8), "100")
    price(conn, "VOO", day(30), "110")
    conn.close()

    local = TestClient(webapp.create_app(path, currency="USD"), base_url=SITE)
    resp = local.get("/api/portfolio-performance", params={"range": "1m", "compare": "sp500"})
    assert resp.status_code == 200
    perf = resp.json()["performance"]
    assert len(perf["returns"]) == len(perf["values"])
    assert perf["returns"][-1] == perf["totals"]["twr"]
    assert len(perf["baselines"]) == 1
    sp500 = perf["baselines"][0]
    assert sp500["key"] == "sp500"
    assert len(sp500["returns"]) == len(perf["values"])
    assert sp500["returns"][-1] == sp500["return"]
    assert perf["series"][-1]["benchmark_returns"] == [sp500["return"]]


def test_portfolio_performance_serializes_series_and_history_bounds(client: TestClient) -> None:
    perf = client.get("/api/portfolio-performance", params={"range": "all"}).json()["performance"]
    assert perf["history_first"] is not None
    assert perf["history_last"] is not None
    assert perf["series"]
    assert perf["series"][0]["day"] == perf["base"]
    assert perf["series"][-1]["day"] == perf["last"]
    assert perf["series"][-1]["value"] == perf["totals"]["end"]
    assert perf["series"][-1]["twr"] == perf["totals"]["twr"]
    assert perf["series"][-1]["benchmarks"] == []

    none_accts = client.get(
        "/api/portfolio-performance", params={"range": "all", "accounts": "none"}
    ).json()["performance"]
    assert none_accts["totals"] is None
    assert none_accts["series"] == []
    assert none_accts["history_first"] == perf["history_first"]
    assert none_accts["history_last"] == perf["history_last"]


def test_portfolio_performance_api_serializes_interest_fees_and_cash_fx_slices(
    tmp_path: Path,
) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(
        conn,
        ibkr(
            spent(
                "25",
                day(8),
                account="IBKR USD",
                currency="USD",
                kind=Kind.INTEREST,
                category=categories.INTEREST,
            ),
            spent(
                "-5",
                day(12),
                account="IBKR USD",
                currency="USD",
                kind=Kind.COMMISSION,
                category=categories.FEES,
            ),
        ),
    )
    rate(conn, "USD", day(1, 8), "0.90")
    rate(conn, "USD", day(20), "0.95")
    conn.close()

    local = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    resp = local.get("/api/portfolio-performance", params={"range": "all"})
    assert resp.status_code == 200
    perf = resp.json()["performance"]
    by_kind = {item["kind"]: item for item in perf["by_holding"]}
    assert set(by_kind) == {"interest", "fees", "cash"}
    assert by_kind["interest"]["name"] == "Interest"
    assert by_kind["interest"]["gain"] == "22.50"
    assert by_kind["fees"]["name"] == "Fees"
    assert by_kind["fees"]["gain"] == "-4.50"
    assert by_kind["cash"]["name"] == "Cash & FX"
    for item in by_kind.values():
        assert item["twr"] is None
        assert item["returns"] == []
    assert sum(Decimal(item["gain"]) for item in perf["by_holding"]) == Decimal(
        perf["totals"]["gain"]
    )


def test_options_in_holdings_and_detail_api_and_excluded_from_logos(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    contract = OptionContract("NQ", date(2026, 10, 16), Decimal(21500), "put", Decimal(20))
    sto = bought(
        "NQ 16OCT26 21500 P",
        "-1",
        "910",
        day(10),
        price=Decimal("45.5"),
        asset_tab="Options",
        option=contract,
        position_effect="open",
    )
    base = ibkr(sto)
    held = (
        Holding(
            "IBKR USD",
            "NQ 16OCT26 21500 P",
            "USD",
            Decimal(-1),
            Decimal("40.25"),
            Decimal(-805),
            "Options",
            option=contract,
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=held)))
    assert settings.listed_logos(conn) == []
    conn.close()

    client = TestClient(webapp.create_app(path, currency="USD"), base_url=SITE)
    holdings_resp = client.get("/api/holdings")
    assert holdings_resp.status_code == 200
    [item] = holdings_resp.json()["holdings"]["holdings"]
    expected_opt = {
        "underlying": "NQ",
        "expiry": "2026-10-16",
        "strike": "21500",
        "put_call": "put",
        "multiplier": "20",
    }
    assert item["asset"] == "Options"
    assert item["option"] == expected_opt
    assert item["positions"][0]["quantity"] == "-1"

    detail_resp = client.get(
        "/api/holdings/detail", params={"symbol": "NQ 16OCT26 21500 P", "asset": "Options"}
    )
    assert detail_resp.status_code == 200
    detail = detail_resp.json()["detail"]
    assert detail["option"] == expected_opt
    assert detail["series"][-1]["value"] == "-805.00"


def test_manual_cost_basis_api_sets_updates_clears_and_invalidates_cache(tmp_path: Path) -> None:
    path = tmp_path / "cost-basis.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    # 6 shares held before history, 4 bought -> unknown FIFO cost
    base = ibkr(bought("WIDG", "4", "-200", day(15)))
    printed = (Holding("IBKR USD", "WIDG", "USD", Decimal(10), Decimal(55), Decimal(550), "ETFs"),)
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))
    rate(conn, "USD", day(1), "0.80")
    rate(conn, "USD", day(25), "0.90")
    conn.close()

    api_client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    token = str(api_client.get("/api/session").json()["token"])
    headers = {"x-token": token, "origin": SITE}

    # Before: unknown_cost=1 in /api/holdings and /api/attention
    before = api_client.get("/api/holdings", params={"currency": "CHF"}).json()["holdings"]
    assert before["unknown_cost"] == 1
    assert before["holdings"][0]["cost_source"] == "unknown"
    assert before["holdings"][0]["positions"][0]["cost_source"] == "unknown"
    assert api_client.get("/api/attention", params={"currency": "CHF"}).json()["unknown_cost"] == 1

    # Auth/CSRF guards: missing token, bad token, foreign origin -> 403
    payload = {
        "owner": OWNER,
        "account": "IBKR USD",
        "symbol": "WIDG",
        "currency": "USD",
        "cost": "50",
        "basis": "per_share",
        "date": "2026-09-05",
        "note": "opening lot",
    }
    assert api_client.post("/api/holdings/cost", json=payload).status_code == 403
    bad_token = api_client.post("/api/holdings/cost", json=payload, headers={"x-token": "wrong"})
    assert bad_token.status_code == 403
    assert (
        api_client.post(
            "/api/holdings/cost",
            json=payload,
            headers={"x-token": token, "origin": "https://evil.example"},
        ).status_code
        == 403
    )

    # Validation 400 and domain error 409
    assert (
        api_client.post("/api/holdings/cost", json={"owner": OWNER}, headers=headers).status_code
        == 400
    )
    assert (
        api_client.post(
            "/api/holdings/cost",
            json={**payload, "cost": ""},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/api/holdings/cost",
            json={**payload, "basis": "bogus"},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/api/holdings/cost",
            json={**payload, "date": "not-a-date"},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/api/holdings/cost",
            json={**payload, "note": 123},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/api/holdings/cost",
            json={**payload, "scope": "bogus"},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            "/api/holdings/cost",
            json={**payload, "cost": "-10"},
            headers=headers,
        ).status_code
        == 409
    )

    # Set per-share cost (10 * 50 = 500 USD at day(5) rate 0.80 = 400 CHF)
    saved = api_client.post("/api/holdings/cost", json=payload, headers=headers)
    assert saved.status_code == 200
    assert saved.json()["entry"] == {
        "owner": OWNER,
        "account": "IBKR USD",
        "symbol": "WIDG",
        "currency": "USD",
        "cost": "500",
        "date": "2026-09-05",
        "note": "opening lot",
        "scope": "position",
    }

    # Cache invalidated immediately; /api/holdings and /api/attention reflect manual cost
    after = api_client.get("/api/holdings", params={"currency": "CHF"}).json()["holdings"]
    assert after["unknown_cost"] == 0
    assert after["cost"] == "400.00"
    assert after["gain"] == "95.00"
    h = after["holdings"][0]
    assert h["cost_source"] == "manual"
    assert h["cost_scope"] == "position"
    pos = h["positions"][0]
    assert (
        pos["cost_source"],
        pos["cost_scope"],
        pos["cost_native"],
        pos["manual_cost_native"],
        pos["opening_quantity"],
        pos["has_trades"],
        pos["cost_date"],
        pos["cost_note"],
    ) == (
        "manual",
        "position",
        "500.00",
        "500",
        "6",
        True,
        "2026-09-05",
        "opening lot",
    )
    assert api_client.get("/api/attention", params={"currency": "CHF"}).json()["unknown_cost"] == 0

    # Clear cost basis
    assert api_client.post("/api/holdings/cost/clear", json={}, headers=headers).status_code == 400
    cleared = api_client.post(
        "/api/holdings/cost/clear",
        json={"owner": OWNER, "account": "IBKR USD", "symbol": "WIDG", "currency": "USD"},
        headers=headers,
    )
    assert cleared.status_code == 200
    assert cleared.json() == {"symbol": "WIDG", "currency": "USD", "errors": []}
    # Clearing again returns 409
    assert (
        api_client.post(
            "/api/holdings/cost/clear",
            json={"owner": OWNER, "account": "IBKR USD", "symbol": "WIDG", "currency": "USD"},
            headers=headers,
        ).status_code
        == 409
    )
    reverted = api_client.get("/api/holdings", params={"currency": "CHF"}).json()["holdings"]
    assert reverted["unknown_cost"] == 1
    assert reverted["holdings"][0]["cost_source"] == "unknown"


def test_opening_cost_basis_api_accumulates_fifo_and_surfaces_scope(tmp_path: Path) -> None:
    path = tmp_path / "opening-cost.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    # 6 pre-history opening shares + 4 bought for $200 = 10 held
    base = ibkr(bought("WIDG", "4", "-200", day(15)))
    printed = (Holding("IBKR USD", "WIDG", "USD", Decimal(10), Decimal(55), Decimal(550), "ETFs"),)
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))
    rate(conn, "USD", day(1), "0.80")
    rate(conn, "USD", day(25), "0.90")
    conn.close()

    api_client = TestClient(webapp.create_app(path, currency="CHF"), base_url=SITE)
    token = str(api_client.get("/api/session").json()["token"])
    headers = {"x-token": token, "origin": SITE}

    saved = api_client.post(
        "/api/holdings/cost",
        json={
            "owner": OWNER,
            "account": "IBKR USD",
            "symbol": "WIDG",
            "currency": "USD",
            "cost": "50",
            "basis": "per_share",
            "scope": "opening",
            "date": "2026-09-05",
            "note": "prior shares",
        },
        headers=headers,
    )
    assert saved.status_code == 200
    assert saved.json()["entry"]["cost"] == "300"
    assert saved.json()["entry"]["scope"] == "opening"

    holdings_data = api_client.get("/api/holdings", params={"currency": "CHF"}).json()["holdings"]
    oh = holdings_data["holdings"][0]
    opos = oh["positions"][0]
    assert (oh["cost_source"], oh["cost_scope"]) == ("manual", "opening")
    assert (
        opos["cost_scope"],
        opos["cost_native"],
        opos["manual_cost_native"],
        opos["opening_quantity"],
        opos["has_trades"],
    ) == ("opening", "500.00", "300", "6", True)


def test_manual_cost_basis_api_requires_login_when_password_protected(database: Path) -> None:
    app = webapp.create_app(database, password=STORED, names=["scrooge.home"])
    client = TestClient(app, base_url=SITE, follow_redirects=False)
    assert client.get("/api/holdings/costs").status_code == 401
    for endpoint in ("/api/holdings/cost", "/api/holdings/cost/clear"):
        resp = client.post(
            endpoint,
            json={"owner": OWNER, "account": "IBKR USD", "symbol": "WIDG", "cost": "100"},
            headers={"x-token": app.state.token},
        )
        assert resp.status_code == 401


def test_holding_costs_list_handles_held_closed_hidden_and_editing_closed_positions(
    tmp_path: Path,
) -> None:
    path = tmp_path / "costs_list.db"
    instruments_file = tmp_path / "instruments.yaml"
    instruments_file.write_text(
        "instruments:\n  IE00B4L5Y983: {tab: ETFs, ticker: IWDA}\n",
        encoding="utf-8",
    )
    conn = db.connect(path)
    db.migrate(conn, NOW)
    store.ensure_currency(conn, "EUR")
    store.instrument_id(conn, "IE00B4L5Y983", "ETFs", "EUR", name="Core World ETF")
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker EUR",
        day=day(1),
        holding=TypedHolding("IE00B4L5Y983", Decimal(10), "EUR", "ETFs"),
    )
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker EUR",
        day=day(1),
        holding=TypedHolding("SOLD", Decimal(5), "EUR", "Stocks"),
    )
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker EUR",
        day=day(2),
        holding=TypedHolding("SOLD", Decimal(0), "EUR", "Stocks"),
    )
    contract = OptionContract("NQ", date(2026, 10, 16), Decimal(21500), "put", Decimal(20))
    base = ibkr(
        bought(
            "NQ 16OCT26 21500 P",
            "-1",
            "910",
            day(10),
            price=Decimal("45.5"),
            asset_tab="Options",
            option=contract,
            position_effect="open",
        )
    )
    printed = (
        Holding(
            "IBKR USD",
            "NQ 16OCT26 21500 P",
            "USD",
            Decimal(-1),
            Decimal("40.25"),
            Decimal(-805),
            "Options",
            option=contract,
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Broker EUR",
        symbol="IE00B4L5Y983",
        currency="EUR",
        amount="900",
        day=date(2025, 4, 1),
        note="initial",
        now=NOW,
    )
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Broker EUR",
        symbol="SOLD",
        currency="EUR",
        amount="200",
        now=NOW,
    )
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="NQ 16OCT26 21500 P",
        currency="USD",
        amount="-910",
        now=NOW,
    )
    conn.close()

    app = webapp.create_app(
        path,
        instruments_path=instruments_file,
        ui=configfile.UIPreferences(securities_show_options=False),
        clock=lambda: NOW,
    )
    client = TestClient(app, base_url=SITE)
    token = str(client.get("/api/session").json()["token"])
    headers = {"x-token": token, "origin": SITE}

    listed = client.get("/api/holdings/costs")
    assert listed.status_code == 200
    body = listed.json()
    assert body["errors"] == []
    by_sym = {item["symbol"]: item for item in body["costs"]}
    assert by_sym["IE00B4L5Y983"] == {
        "owner": OWNER,
        "account": "Broker EUR",
        "symbol": "IE00B4L5Y983",
        "name": "Core World ETF",
        "ticker": "IWDA",
        "kind": "etf",
        "currency": "EUR",
        "cost": "900",
        "date": "2025-04-01",
        "note": "initial",
        "status": "held",
        "quantity": "10",
        "scope": "position",
        "opening_quantity": None,
        "has_trades": False,
    }
    assert by_sym["SOLD"]["status"] == "closed"
    assert by_sym["SOLD"]["quantity"] == "0"
    assert by_sym["NQ 16OCT26 21500 P"]["status"] == "hidden"
    assert by_sym["NQ 16OCT26 21500 P"]["quantity"] == "-1"

    # Owner filtering and 400 on unknown owner
    assert len(client.get("/api/holdings/costs", params={"owner": OWNER}).json()["costs"]) == 3
    bad_owner = client.get("/api/holdings/costs", params={"owner": "Nobody"})
    assert bad_owner.status_code == 400
    assert bad_owner.json()["errors"]

    # Editing (total mode) and clearing a closed (quantity == 0) position both succeed
    edited = client.post(
        "/api/holdings/cost",
        json={
            "owner": OWNER,
            "account": "Broker EUR",
            "symbol": "SOLD",
            "currency": "EUR",
            "cost": "225",
            "basis": "total",
            "note": "corrected",
        },
        headers=headers,
    )
    assert edited.status_code == 200
    assert edited.json()["entry"]["cost"] == "225"

    cleared = client.post(
        "/api/holdings/cost/clear",
        json={"owner": OWNER, "account": "Broker EUR", "symbol": "SOLD", "currency": "EUR"},
        headers=headers,
    )
    assert cleared.status_code == 200
    remaining = [item["symbol"] for item in client.get("/api/holdings/costs").json()["costs"]]
    assert "SOLD" not in remaining

    # Broken instruments.yaml surfaces errors while still listing DB cost overrides
    instruments_file.write_text("instruments: [\n", encoding="utf-8")
    broken = client.get("/api/holdings/costs")
    assert broken.status_code == 200
    assert broken.json()["errors"]
    assert len(broken.json()["costs"]) == 2


def test_debt_api_returns_metrics_errors_and_refuses_invalid_params(tmp_path: Path) -> None:
    path = tmp_path / "debt.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    stmts = [
        statement(
            "ibkr",
            [
                txn(
                    "-30",
                    date=date(2026, 2, 3),
                    account="IBKR CHF",
                    currency="CHF",
                    kind=Kind.INTEREST,
                    category=categories.INTEREST,
                    source_file="ibkr_q1.csv",
                    source_ref="d1",
                ),
                txn(
                    "-5",
                    date=date(2026, 2, 3),
                    account="IBKR GBP",
                    currency="GBP",
                    kind=Kind.INTEREST,
                    category=categories.INTEREST,
                    source_file="ibkr_q1.csv",
                    source_ref="d2",
                ),
            ],
            [
                CashBalance("IBKR CHF", "CHF", Decimal(-2000), Decimal(-2030)),
                CashBalance("IBKR GBP", "GBP", Decimal(-100), Decimal(-105)),
            ],
            filename="ibkr_q1.csv",
            month=date(2026, 1, 1),
            end=date(2026, 3, 31),
        )
    ]
    staging.stage(
        conn,
        batch(*stmts, owner=OWNER, month=date(2026, 1, 1), end=date(2026, 3, 31)),
        NOW,
    )
    staging.commit(conn, owner=OWNER, now=NOW)
    conn.close()

    api_client = TestClient(
        webapp.create_app(path, clock=lambda: NOW, currency="CHF"), base_url=SITE
    )
    res = api_client.get("/api/debt", params={"owner": OWNER, "currency": "CHF", "range": "ytd"})
    assert res.status_code == 200
    body = res.json()
    assert body["errors"] == [
        "No exchange rate is stored for GBP.",
        f"Left out for want of a rate: IBKR GBP ({OWNER}).",
    ]
    shown = body["debt"]
    assert shown["active"] is True
    assert shown["currency"] == "CHF"
    assert shown["range"] == "ytd"
    assert (shown["first"], shown["last"]) == ("2026-01-01", "2026-03-31")
    assert shown["current_debt"] == "2030.00"
    assert shown["interest_paid"] == "30.00"
    assert shown["apr_trailing"] is False
    assert shown["apr"] is not None
    assert len(shown["daily"]) == 90
    assert shown["months"] == [
        {"month": "2026-01", "interest": "0.00"},
        {"month": "2026-02", "interest": "30.00"},
        {"month": "2026-03", "interest": "0.00"},
    ]
    assert len(shown["accounts"]) == 1
    assert shown["accounts"][0]["account"] == "IBKR CHF"
    assert shown["accounts"][0]["currency"] == "CHF"

    # Short range flips apr_trailing to True
    short = api_client.get("/api/debt", params={"owner": OWNER, "currency": "CHF", "range": "1m"})
    assert short.status_code == 200
    assert short.json()["debt"]["apr_trailing"] is True

    # Invalid parameters return 400
    for bad in ({"owner": "Nobody"}, {"currency": "ZZZ"}, {"range": "9y"}):
        refused = api_client.get("/api/debt", params=bad)
        assert refused.status_code == 400
        assert refused.json()["errors"]


def _category_api_fixture(tmp_path: Path) -> tuple[Path, Path, TestClient]:
    path = tmp_path / "cat.db"
    shared = tmp_path / "rules.yaml"
    shared.write_text(
        "rules:\n"
        "  - {match: 'KONSUM', category: Groceries, direction: out}\n"
        "  - {match: 'LOCKED',\n"
        "     # comment blocks editing\n"
        "     category: Gifts}\n",
        encoding="utf-8",
    )
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(
        conn,
        account(
            "migros",
            "Migros",
            "CHF",
            "1000",
            spent("-45", day(3), description="KONSUM"),
            spent("-25", day(4), description="KONSUM"),
            spent(
                "12", day(5), kind=Kind.INCOME, category=categories.GROCERIES, description="KONSUM"
            ),
            spent("-20", day(6), description="LOCKED", category=categories.GIFTS),
            spent("-35", day(7), description="NEWSHOP", category=categories.GIFTS),
            spent("-15", day(8), description="NEWSHOP", category=categories.GIFTS),
            spent("-300", day(9), kind=Kind.INTERNAL, category="", description="CARD"),
        ),
        owner=OWNER,
    )
    conn.close()
    people = {
        OWNER: [re.compile("LUKAS", re.IGNORECASE)],
        PARTNER: [re.compile("ANNA", re.IGNORECASE)],
    }
    api_client = TestClient(
        webapp.create_app(
            path, rules=webapp.Rules(shared, people), clock=lambda: NOW, currency="CHF"
        ),
        base_url=SITE,
    )
    return path, shared, api_client


def test_category_preview_and_extended_category_update_api(tmp_path: Path) -> None:
    path, shared, api_client = _category_api_fixture(tmp_path)
    token = {"X-Token": api_client.get("/api/session").json()["token"]}
    rows: list[dict[str, object]] = api_client.get("/api/transactions").json()["rows"]
    konsum_out = next(r for r in rows if r["description"] == "KONSUM" and r["amount"] == "-45")
    newshop = next(r for r in rows if r["description"] == "NEWSHOP" and r["amount"] == "-35")

    # Preview returns localized matched rule in EN and IT, plus accurate counts.
    en_prev = api_client.get(
        "/api/transactions/category/preview",
        params={"id": str(konsum_out["id"]), "owner": OWNER},
    )
    assert en_prev.status_code == 200
    body = en_prev.json()
    assert (body["direction"], body["counterparty"], body["can_remember"]) == (
        "out",
        "KONSUM",
        True,
    )
    assert body["manual_matches"] == {"out": 1, "in": 1, "both": 2}
    assert body["rule_matches"] == {"out": 1, "in": 1, "both": 2}
    assert body["matched_rule"]["file"] == "rules.yaml"
    assert body["matched_rule"]["category"] == "Groceries"
    assert body["matched_rule"]["direction"] == "out"
    assert body["matched_rule"]["fixed"] is None
    assert body["matched_rule"]["matches"] == 2
    assert body["matched_rule"]["other_matches"] == {"out": 1, "in": 1, "both": 2}

    it_prev = api_client.get(
        "/api/transactions/category/preview",
        params={"id": str(konsum_out["id"]), "owner": OWNER, "lang": "it"},
    )
    assert it_prev.status_code == 200
    assert it_prev.json()["matched_rule"]["category"] == "Spesa"

    # Update matched rule in place across both directions with apply_matching=True.
    rule_ref = {
        "file": body["matched_rule"]["file"],
        "position": body["matched_rule"]["position"],
        "version": body["matched_rule"]["version"],
    }
    res_update = api_client.post(
        "/api/transactions/category",
        json={
            "owner": OWNER,
            "ids": [konsum_out["id"]],
            "category": "Eating out",
            "rule_action": "update",
            "apply_matching": True,
            "direction": "",
            "rule": rule_ref,
        },
        headers=token,
    )
    assert res_update.status_code == 200
    assert res_update.json() == {"changed": 3, "errors": []}
    refreshed = api_client.get("/api/transactions").json()["rows"]
    assert all(r["category"] == "Eating out" for r in refreshed if r["description"] == "KONSUM")

    # Add new rule with apply_matching=True updates both NEWSHOP rows and leaves no override.
    res_add = api_client.post(
        "/api/transactions/category",
        json={
            "owner": OWNER,
            "ids": [newshop["id"]],
            "category": "Groceries",
            "rule_action": "add",
            "apply_matching": True,
            "direction": "out",
        },
        headers=token,
    )
    assert res_add.status_code == 200
    assert res_add.json() == {"changed": 2, "errors": []}
    with db.reading(path) as ro:
        assert ro.execute("SELECT count(*) FROM overrides").fetchone()[0] == 0

    # `none` mode with apply_matching=True updates matching rows manually without touching YAML.
    yaml_before = shared.read_text(encoding="utf-8")
    res_none = api_client.post(
        "/api/transactions/category",
        json={
            "owner": OWNER,
            "ids": [newshop["id"]],
            "category": "Gifts",
            "rule_action": "none",
            "apply_matching": True,
            "direction": "out",
        },
        headers=token,
    )
    assert res_none.status_code == 200
    assert res_none.json() == {"changed": 2, "errors": []}
    assert shared.read_text(encoding="utf-8") == yaml_before


def test_category_preview_and_extended_update_validation_errors(tmp_path: Path) -> None:
    path, _, api_client = _category_api_fixture(tmp_path)
    token = {"X-Token": api_client.get("/api/session").json()["token"]}
    rows: list[dict[str, object]] = api_client.get("/api/transactions").json()["rows"]
    konsum_out = next(r for r in rows if r["description"] == "KONSUM" and r["amount"] == "-45")
    locked = next(r for r in rows if r["description"] == "LOCKED")
    newshop = next(r for r in rows if r["description"] == "NEWSHOP" and r["amount"] == "-35")
    internal = next(r for r in rows if not r["changeable"])

    # Preview validation & error status codes (400 / 404 / 409).
    assert api_client.get("/api/transactions/category/preview").status_code == 400
    assert (
        api_client.get(
            "/api/transactions/category/preview", params={"id": "missing", "owner": OWNER}
        ).status_code
        == 404
    )
    assert (
        api_client.get(
            "/api/transactions/category/preview",
            params={"id": str(internal["id"]), "owner": OWNER},
        ).status_code
        == 409
    )

    # Stale version and fixed rule return 409.
    stale_ref = {"file": "rules.yaml", "position": 1, "version": "staleversion0000"}
    stale = api_client.post(
        "/api/transactions/category",
        json={
            "owner": OWNER,
            "ids": [konsum_out["id"]],
            "category": "Gifts",
            "rule_action": "update",
            "apply_matching": False,
            "direction": "out",
            "rule": stale_ref,
        },
        headers=token,
    )
    assert stale.status_code == 409

    locked_prev = api_client.get(
        "/api/transactions/category/preview", params={"id": str(locked["id"]), "owner": OWNER}
    ).json()
    assert locked_prev["matched_rule"]["fixed"]
    fixed_res = api_client.post(
        "/api/transactions/category",
        json={
            "owner": OWNER,
            "ids": [locked["id"]],
            "category": "Groceries",
            "rule_action": "update",
            "apply_matching": False,
            "direction": "out",
            "rule": {
                "file": locked_prev["matched_rule"]["file"],
                "position": locked_prev["matched_rule"]["position"],
                "version": locked_prev["matched_rule"]["version"],
            },
        },
        headers=token,
    )
    assert fixed_res.status_code == 409

    # Malformed extended fields or conflicting `items` return 400.
    bad_bodies: list[dict[str, object]] = [
        {"owner": OWNER, "ids": [newshop["id"]], "category": "Gifts", "apply_matching": "yes"},
        {"owner": OWNER, "ids": [newshop["id"]], "category": "Gifts", "direction": "sideways"},
        {"owner": OWNER, "ids": [newshop["id"]], "category": "Gifts", "rule_action": "delete"},
        {"owner": OWNER, "ids": [newshop["id"]], "category": "Gifts", "rule_action": "update"},
        {
            "owner": OWNER,
            "ids": [newshop["id"]],
            "category": "Gifts",
            "rule_action": "update",
            "rule": {"file": "missing.yaml", "position": 1, "version": "abc"},
        },
        {
            "owner": OWNER,
            "ids": [newshop["id"]],
            "category": "Gifts",
            "rule_action": "add",
            "rule": stale_ref,
        },
        {
            "owner": OWNER,
            "ids": [newshop["id"], locked["id"]],
            "category": "Gifts",
            "apply_matching": True,
        },
        {
            "items": [{"owner": OWNER, "id": newshop["id"]}],
            "category": "Gifts",
            "apply_matching": True,
        },
        {
            "items": [{"owner": OWNER, "id": newshop["id"]}],
            "category": "Gifts",
            "rule_action": "add",
        },
    ]
    for bad in bad_bodies:
        resp = api_client.post("/api/transactions/category", json=bad, headers=token)
        assert resp.status_code == 400, bad
        assert resp.json()["errors"]

    # Without rules configured, explicit rule_action="add"/"update" returns 409.
    no_rules = TestClient(webapp.create_app(path, clock=lambda: NOW, currency="CHF"), base_url=SITE)
    nr_token = {"X-Token": no_rules.get("/api/session").json()["token"]}
    for payload in (
        {"owner": OWNER, "ids": [newshop["id"]], "category": "Gifts", "rule_action": "add"},
        {
            "owner": OWNER,
            "ids": [newshop["id"]],
            "category": "Gifts",
            "rule_action": "update",
            "rule": stale_ref,
        },
    ):
        resp = no_rules.post("/api/transactions/category", json=payload, headers=nr_token)
        assert resp.status_code == 409


def test_session_price_freshness_tracks_empty_stale_refresh_unpriced_and_read_only(
    tmp_path: Path,
) -> None:
    empty_path = tmp_path / "empty.db"
    conn = db.connect(empty_path)
    db.migrate(conn, NOW)
    conn.close()

    oct_first = datetime(2026, 10, 1, 12, tzinfo=UTC)
    empty_client = TestClient(
        webapp.create_app(empty_path, clock=lambda: oct_first, price_source=FakeSource()),
        base_url=SITE,
    )
    empty_session = empty_client.get("/api/session").json()
    assert empty_session["prices"] is True
    assert empty_session["price_freshness"] == {
        "latest_price_date": None,
        "stale": False,
        "missing_count": 0,
        "problems": [],
        "can_fetch": True,
    }

    # Populate a holding with no stored prices or FX rates yet.
    path = tmp_path / "held.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(
        conn,
        ibkr(bought("WIDG", "10", "-500", day(15)), bought("UNPR", "5", "-10", day(15))),
    )
    conn.close()

    instruments = tmp_path / "instruments.yaml"
    instruments.write_text("instruments:\n  UNPR: {unpriced: true}\n", encoding="utf-8")
    fx = {
        rate_symbol(cur, "CHF"): [(day(15), "0.90"), (day(30), "0.91")]
        for cur in networth.CURRENCIES
        if cur != "CHF"
    }
    source = FakeSource({"WIDG": [(day(15), "50"), (day(30), "55")], **fx})
    web = TestClient(
        webapp.create_app(
            path,
            clock=lambda: oct_first,
            instruments_path=instruments,
            price_source=source,
            benchmarks=(),
        ),
        base_url=SITE,
    )

    before = web.get("/api/session").json()
    assert before["prices"] is True
    assert before["price_freshness"]["latest_price_date"] is None
    assert before["price_freshness"]["stale"] is True
    assert before["price_freshness"]["can_fetch"] is True
    assert any(item.startswith("WIDG:") for item in before["price_freshness"]["problems"])
    assert not any(item.startswith("UNPR:") for item in before["price_freshness"]["problems"])

    # Refreshing prices via POST /api/prices invalidates ReadCache and flips stale -> False.
    refreshed = web.post("/api/prices", headers={"X-Token": before["token"]})
    assert refreshed.status_code == 200
    assert refreshed.json()["errors"] == []

    after = web.get("/api/session").json()
    assert after["price_freshness"] == {
        "latest_price_date": "2026-09-30",
        "stale": False,
        "missing_count": 0,
        "problems": [],
        "can_fetch": True,
    }

    # Read-only mode and missing price_source both set can_fetch=False.
    ro = TestClient(
        webapp.create_app(
            path,
            clock=lambda: oct_first,
            instruments_path=instruments,
            price_source=source,
            read_only=True,
        ),
        base_url=SITE,
    )
    assert ro.get("/api/session").json()["price_freshness"]["can_fetch"] is False
    assert ro.get("/api/session").json()["prices"] is False

    no_source = TestClient(
        webapp.create_app(path, clock=lambda: oct_first, instruments_path=instruments),
        base_url=SITE,
    )
    assert no_source.get("/api/session").json()["price_freshness"]["can_fetch"] is False
    assert no_source.get("/api/session").json()["prices"] is False

    # Rules-derived instruments.yaml and malformed instruments.yaml degrade gracefully.
    rules_dir = tmp_path / "rules_fallback"
    rules_dir.mkdir()
    shared_rules = rules_dir / "rules.yaml"
    shared_rules.write_text("rules: []\n", encoding="utf-8")
    (rules_dir / "instruments.yaml").write_text("instruments: [\n", encoding="utf-8")
    broken_yaml = TestClient(
        webapp.create_app(
            path,
            clock=lambda: oct_first,
            rules=webapp.Rules(shared_rules, {OWNER: []}),
        ),
        base_url=SITE,
    )
    # Malformed YAML falls back to empty unpriced set so UNPR shows up as missing without crashing.
    broken_fresh = broken_yaml.get("/api/session").json()["price_freshness"]
    assert broken_fresh["stale"] is True
    assert broken_fresh["problems"] == ["UNPR: no close stored"]

    # doctor_setup fallback when instruments_path is cleared on app state.
    setup = importing.Setup([], instruments, {OWNER: []}, {}, "")
    via_setup = TestClient(
        webapp.create_app(path, clock=lambda: oct_first, imports=setup, read_only=True),
        base_url=SITE,
    )
    via_setup.app.state.instruments_path = None  # type: ignore[attr-defined]  # Starlette TestClient exposes app.state
    assert via_setup.get("/api/session").json()["price_freshness"]["stale"] is False


def test_missing_rates_flag_clears_after_price_fetch_and_respects_read_only(
    tmp_path: Path,
) -> None:
    path = tmp_path / "fx_gap.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    close(conn, account("revolut", "Revolut USD", "USD", "1000"))
    conn.close()

    oct_first = datetime(2026, 10, 1, 12, tzinfo=UTC)
    fx = {
        rate_symbol(cur, "CHF"): [(day(1), "0.90"), (day(30), "0.92")]
        for cur in networth.CURRENCIES
        if cur != "CHF"
    }
    source = FakeSource(fx)
    web = TestClient(
        webapp.create_app(
            path,
            currency="CHF",
            clock=lambda: oct_first,
            price_source=source,
            benchmarks=(),
        ),
        base_url=SITE,
    )

    # Before fetching prices, all three Overview endpoints report missing_rates=True.
    ov_before = web.get("/api/overview").json()
    nw_before = web.get("/api/networth").json()
    month_before = web.get("/api/month").json()
    assert (ov_before["overview"], ov_before["missing_rates"]) == (None, True)
    assert ov_before["errors"]
    assert (nw_before["series"], nw_before["missing_rates"]) == (None, True)
    assert (month_before["month"], month_before["missing_rates"]) == (None, True)

    # Read-only replica reports missing_rates=True, disables prices in session, and blocks POST.
    ro = TestClient(
        webapp.create_app(
            path,
            currency="CHF",
            clock=lambda: oct_first,
            price_source=source,
            read_only=True,
        ),
        base_url=SITE,
    )
    ro_session = ro.get("/api/session").json()
    assert ro_session["prices"] is False
    assert ro.get("/api/overview").json()["missing_rates"] is True
    assert ro.post("/api/prices", headers={"X-Token": ro_session["token"]}).status_code == 403

    # Explicit POST /api/prices populates FX rates and clears missing_rates across Overview.
    token = web.get("/api/session").json()["token"]
    fetched = web.post("/api/prices", headers={"X-Token": token})
    assert fetched.status_code == 200
    assert fetched.json()["errors"] == []
    assert fetched.json()["rates"] > 0

    ov_after = web.get("/api/overview").json()
    nw_after = web.get("/api/networth").json()
    month_after = web.get("/api/month").json()
    assert (ov_after["missing_rates"], ov_after["errors"]) == (False, [])
    assert ov_after["overview"] is not None
    assert (nw_after["missing_rates"], nw_after["errors"]) == (False, [])
    assert nw_after["series"] is not None
    assert (month_after["missing_rates"], month_after["errors"]) == (False, [])
    assert month_after["month"] is not None


_READ_ENDPOINTS_404_ON_UNKNOWN = (
    "/api/overview",
    "/api/networth",
    "/api/networth?by=liquidity",
    "/api/networth/months",
    "/api/month",
    "/api/attention",
    "/api/attention?recurring=1",
    "/api/holdings",
    "/api/statements",
)
_READ_ENDPOINTS_400_ON_UNKNOWN = (
    "/api/cashflow",
    "/api/cashflow/compare",
    "/api/cashflow/compare?align=ytd",
    "/api/income",
    "/api/performance",
    "/api/portfolio-performance",
    "/api/costs",
    "/api/debt",
    "/api/pensions",
    "/api/recurring",
    "/api/transactions",
    "/api/transactions?merchant=Coop",
    "/api/transactions/context?category=groceries",
    "/api/transactions/context?merchant=Coop",
    "/api/transactions/merchants",
    "/api/holdings/costs",
)


def _assert_empty_owner_reads(app_client: TestClient, empty_owner: str) -> None:
    for path in _READ_ENDPOINTS_404_ON_UNKNOWN:
        sep = "&" if "?" in path else "?"
        ok = app_client.get(f"{path}{sep}owner={empty_owner}")
        assert ok.status_code == 200, (path, ok.text)
        bad = app_client.get(f"{path}{sep}owner=Nobody")
        assert bad.status_code == 404, (path, bad.text)

    for path in _READ_ENDPOINTS_400_ON_UNKNOWN:
        sep = "&" if "?" in path else "?"
        ok = app_client.get(f"{path}{sep}owner={empty_owner}")
        assert ok.status_code == 200, (path, ok.text)
        bad = app_client.get(f"{path}{sep}owner=Nobody")
        assert bad.status_code == 400, (path, bad.text)

    # Holding detail returns 404 (no holding) for empty owner, 400 for unknown owner.
    empty_detail = app_client.get(
        "/api/holdings/detail", params={"symbol": "ACME", "owner": empty_owner}
    )
    assert empty_detail.status_code == 404
    unknown_detail = app_client.get(
        "/api/holdings/detail", params={"symbol": "ACME", "owner": "Nobody"}
    )
    assert unknown_detail.status_code == 400


def test_configured_but_empty_owners_on_empty_and_partial_household_db(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    store.seed_categories(conn)
    conn.commit()
    conn.close()
    setup = importing.Setup([], tmp_path / "instruments.yaml", {OWNER: [], PARTNER: []}, {})
    app_client = TestClient(
        webapp.create_app(path, currency="CHF", imports=setup),
        base_url=SITE,
    )

    # 0-of-2 imported: /api/session lists both configured owners with zero counts and null dates.
    session_empty = app_client.get("/api/session").json()
    assert session_empty["people"] == [
        {
            "name": PARTNER,
            "committed": 0,
            "first": None,
            "last": None,
            "staged": 0,
            "transactions": 0,
            "covered": None,
        },
        {
            "name": OWNER,
            "committed": 0,
            "first": None,
            "last": None,
            "staged": 0,
            "transactions": 0,
            "covered": None,
        },
    ]
    _assert_empty_owner_reads(app_client, PARTNER)
    empty_overview = app_client.get("/api/overview", params={"owner": PARTNER}).json()["overview"]
    assert empty_overview["day"] is None
    assert app_client.get("/api/attention", params={"owner": PARTNER}).json()["recurring"] is None
    assert (
        app_client.get("/api/attention", params={"owner": PARTNER, "recurring": "1"}).json()[
            "recurring"
        ]
        == []
    )
    assert app_client.get("/api/statements", params={"owner": PARTNER}).json()["accounts"] == []
    assert app_client.get("/api/transactions", params={"owner": PARTNER}).json()["count"] == 0
    assert app_client.get("/api/holdings/costs", params={"owner": PARTNER}).json() == {
        "costs": [],
        "errors": [],
    }

    # 1-of-2 imported: Lukas has committed data, Anna is configured-but-empty.
    conn = db.connect(path)
    builders.close(
        conn,
        OWNER,
        (date(2026, 8, 1), date(2026, 8, 31)),
        ("migros", [txn("-45.20", date=date(2026, 8, 5), source_ref="1")]),
    )
    conn.close()

    session_partial = {p["name"]: p for p in app_client.get("/api/session").json()["people"]}
    assert sorted(session_partial) == [PARTNER, OWNER]
    assert session_partial[OWNER]["committed"] == 1
    assert session_partial[OWNER]["covered"] == "2026-08-31"
    assert session_partial[PARTNER] == {
        "name": PARTNER,
        "committed": 0,
        "first": None,
        "last": None,
        "staged": 0,
        "transactions": 0,
        "covered": None,
    }
    _assert_empty_owner_reads(app_client, PARTNER)

    # Invalid non-owner filters paired with a configured-but-empty owner still return 400.
    for bad_query in (
        f"/api/transactions?owner={PARTNER}&account=Migros",
        f"/api/transactions?owner={PARTNER}&category=Nope",
        f"/api/transactions/context?owner={PARTNER}&account=Migros",
        f"/api/transactions/context?owner={PARTNER}&category=Nope",
        f"/api/performance?owner={PARTNER}&compare=Nope",
        f"/api/portfolio-performance?owner={PARTNER}&accounts=Nope",
        f"/api/portfolio-performance?owner={PARTNER}&compare=Nope",
    ):
        resp = app_client.get(bad_query)
        assert resp.status_code == 400, (bad_query, resp.text)


def test_settings_people_add_and_remove_bypasses_read_cache_immediately(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    conn.close()
    cfg = tmp_path / "scrooge.yaml"
    cfg.write_text(f"database: {path}\nowners:\n  {OWNER}: {{}}\n", encoding="utf-8")
    rules_file = tmp_path / "rules.yaml"
    rules_file.write_text("rules: []\n", encoding="utf-8")
    setup = importing.Setup([rules_file], tmp_path / "instruments.yaml", {OWNER: []}, {})
    rules = webapp.Rules(rules_file, {OWNER: []})
    app_client = TestClient(
        webapp.create_app(path, currency="CHF", rules=rules, imports=setup, config_path=cfg),
        base_url=SITE,
    )
    token = str(app_client.get("/api/session").json()["token"])
    headers = {"x-token": token}

    # Before adding Elena, requests for Elena are rejected.
    assert app_client.get("/api/overview", params={"owner": "Elena"}).status_code == 404
    assert app_client.get("/api/cashflow", params={"owner": "Elena"}).status_code == 400

    # Add Elena via Settings -> People (scrooge.yaml changes, scrooge.db stamp unchanged).
    added = app_client.post(
        "/api/settings/people/add", json={"name": "Elena", "match": []}, headers=headers
    )
    assert added.status_code == 200
    assert [p["name"] for p in app_client.get("/api/session").json()["people"]] == ["Elena", OWNER]
    assert app_client.get("/api/overview", params={"owner": "Elena"}).status_code == 200
    assert app_client.get("/api/cashflow", params={"owner": "Elena"}).status_code == 200

    # Remove Elena: even with unchanged db_stamp, ReadCache must not serve stale 200 views.
    removed = app_client.post(
        "/api/settings/people/remove", json={"name": "Elena"}, headers=headers
    )
    assert removed.status_code == 200
    assert [p["name"] for p in app_client.get("/api/session").json()["people"]] == [OWNER]
    assert app_client.get("/api/overview", params={"owner": "Elena"}).status_code == 404
    assert app_client.get("/api/cashflow", params={"owner": "Elena"}).status_code == 400


def test_configured_owners_ignores_malformed_config_file(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, NOW)
    conn.close()
    bad_cfg = tmp_path / "scrooge.yaml"
    bad_cfg.write_text("owners: [\n", encoding="utf-8")
    app_client = TestClient(
        webapp.create_app(path, currency="CHF", config_path=bad_cfg),
        base_url=SITE,
    )
    assert app_client.get("/api/session").json()["people"] == []


def test_prices_status_check_and_session_summary(tmp_path: Path) -> None:
    clock_now = datetime(2026, 10, 6, 12, 0, tzinfo=UTC)
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    try:
        db.migrate(conn, clock_now)
        bought_row = trade(
            "0", "WIDG", "10", date=date(2026, 9, 15), asset_tab="Stocks", source_ref="w1"
        )
        staging.stage(
            conn,
            batch(
                statement(
                    "ibkr", [bought_row], [CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))]
                )
            ),
            clock_now,
        )
        staging.commit(conn, owner=OWNER, now=clock_now)
    finally:
        conn.close()

    cfg = tmp_path / "scrooge.yaml"
    cfg.write_text(f"database: {path}\n", encoding="utf-8")
    fx = {
        rate_symbol(cur, "CHF"): [(date(2026, 10, 5), "0.90")]
        for cur in networth.CURRENCIES
        if cur != "CHF"
    }
    source = FakeSource({"WIDG": [(date(2026, 10, 5), "55")], **fx})
    app = webapp.create_app(
        path,
        clock=lambda: clock_now,
        config_path=cfg,
        price_source=source,
        prices_config=configfile.PricesConfig(auto_refresh=False, refresh_interval="12h"),
    )
    with TestClient(app, base_url=SITE) as app_client:
        session = app_client.get("/api/session").json()
        token = str(session["token"])
        assert session["prices_status"] == {
            "refreshing": False,
            "auto_refresh": False,
            "refresh_interval": "12h",
            "auto_logos": True,
            "last_checked_at": None,
            "last_succeeded_at": None,
            "last_error": None,
        }

        status_before = app_client.get("/api/prices/status").json()
        assert status_before == {
            "refreshing": False,
            "auto_refresh": False,
            "refresh_interval": "12h",
            "auto_logos": True,
            "editable": True,
            "can_fetch": True,
            "latest_day": None,
            "stale": True,
            "last_checked_at": None,
            "last_succeeded_at": None,
            "last_error": None,
            "last_updated": {"closes": 0, "rates": 0, "splits": 0, "dividends": 0},
            "errors": [],
        }

        # POST /api/prices/check enforces CSRF and skips while auto_refresh=False.
        assert app_client.post("/api/prices/check").status_code == 403
        skipped = app_client.post("/api/prices/check", headers={"x-token": token})
        assert skipped.status_code == 200
        assert skipped.json()["started"] is False
        assert source.asked == []

        # Enable auto_refresh at runtime, then POST /api/prices/check starts a background fetch.
        app.state.prices_config = configfile.PricesConfig(auto_refresh=True, refresh_interval="6h")
        started = app_client.post("/api/prices/check", headers={"x-token": token})
        assert started.status_code == 200
        assert started.json()["started"] is True

        # Wait for completion and verify persisted status + session summary.
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and app.state.refresher.refreshing:
            time.sleep(0.01)

        status_after = app_client.get("/api/prices/status").json()
        assert status_after["refreshing"] is False
        assert status_after["latest_day"] == "2026-10-05"
        assert status_after["stale"] is False
        assert status_after["last_checked_at"] == "2026-10-06T12:00:00Z"
        assert status_after["last_succeeded_at"] == "2026-10-06T12:00:00Z"
        assert status_after["last_error"] is None
        assert status_after["last_updated"] == {
            "closes": 1,
            "rates": 4,
            "splits": 0,
            "dividends": 0,
        }
        assert app_client.get("/api/session").json()["prices_status"]["last_succeeded_at"] == (
            "2026-10-06T12:00:00Z"
        )


def test_check_prices_validates_optional_json_flags(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    db.create(path, datetime(2026, 10, 6, 12, 0, tzinfo=UTC))
    app = webapp.create_app(
        path,
        clock=lambda: datetime(2026, 10, 6, 12, 0, tzinfo=UTC),
        price_source=FakeSource({}),
    )
    with TestClient(app, base_url=SITE) as app_client:
        token = str(app_client.get("/api/session").json()["token"])
        headers = {"x-token": token}

        assert (
            app_client.post(
                "/api/prices/check",
                content=b"{not-json",
                headers={**headers, "content-type": "application/json"},
            ).status_code
            == 400
        )
        for bad_payload in (["bad"], {"unknown": True}, {"prices": "yes"}, {"deferred": 1}):
            assert (
                app_client.post("/api/prices/check", json=bad_payload, headers=headers).status_code
                == 400
            )
        noop = app_client.post(
            "/api/prices/check", json={"prices": False, "logos": False}, headers=headers
        )
        assert noop.status_code == 200
        assert noop.json()["started"] is False
