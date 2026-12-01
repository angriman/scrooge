"""The settings page's API: the rules and the categories, read and changed."""

import dataclasses
import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from starlette.testclient import TestClient

from scrooge import categories, networth, settings, staging
from scrooge.models import TypedHolding
from scrooge.storage import db, store
from scrooge.web import app as webapp
from scrooge.web import auth
from tests.storage.helpers import OWNER, PARTNER, PEOPLE, txn
from tests.web.builders import AUGUST_DAYS, Site, close

OWN = "rules:\n  - {match: 'ANNA MEIER', category: Gifts}  # birthdays\n"


@pytest.fixture
def site(folder: Path) -> Site:
    """The app with its rules, and Lukas's August committed: two rows of KONSUM, one of an
    added category, one of Anna."""
    made = Site(folder)
    (folder / "rules.lukas.yaml").write_text(OWN, encoding="utf-8")
    conn = db.connect(made.database)
    staging.add_category(conn, folder / categories.FILE, name="Prestiti", side="expenses", group="")
    day = date(2026, 8, 10)
    rows = [
        txn("-45", date=day, source_ref="1"),
        txn("-15", date=day, source_ref="2"),
        txn("-300", date=day, source_ref="3", description="ANNA MEIER", category="prestiti"),
    ]
    close(conn, OWNER, AUGUST_DAYS, ("migros", rows))
    conn.close()
    made.client = _app(made)
    return made


def _app(site: Site, **settings: Any) -> TestClient:
    rules = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    return site.app(imports=site.setup, rules=rules, **settings)


def _post(site: Site, path: str, sent: object, client: TestClient | None = None) -> Any:
    headers = {"x-token": site.token}
    return (client or site.client).post(f"/api/settings/{path}", json=sent, headers=headers)


def test_the_rules_are_listed_in_the_order_they_are_tried(site: Site) -> None:
    sent = site.client.get("/api/settings/rules").json()
    assert sent["people"] == [OWNER, PARTNER]
    assert sent["files"] == [
        {"key": "rules.lukas.yaml", "owner": OWNER},
        {"key": "rules.anna.yaml", "owner": PARTNER},
        {"key": "rules.yaml", "owner": None},
    ]
    assert sent["rules"][0] == {
        "file": "rules.lukas.yaml",
        "owner": OWNER,
        "position": 1,
        "match": "ANNA MEIER",
        "category": categories.label(categories.GIFTS),
        "direction": "",
        "account": "",
        "matches": 1,
        "version": sent["rules"][0]["version"],
        "fixed": None,
        "counted": True,
    }
    assert [(r["match"], r["matches"]) for r in sent["rules"][1:4]] == [
        ("Hans Muster", 0),
        ("ACME SWITZERLAND", 0),
        ("KONSUM|FRISCHMARKT", 2),
    ]
    assert sent["editable"] is True
    assert "Income" in [group["heading"] for group in sent["leaves"]]
    assert sent["errors"] == []
    anna = site.client.get("/api/settings/rules", params={"owner": PARTNER}).json()
    assert [f["key"] for f in anna["files"]] == ["rules.anna.yaml", "rules.yaml"]
    # Anna has no rows: the shared rules match none of hers.
    assert {r["matches"] for r in anna["rules"]} == {0}


def _try(site: Site, client: TestClient | None = None, **params: str) -> Any:
    headers = {"x-token": site.token}
    return (client or site.client).get("/api/settings/rules/test", params=params, headers=headers)


def test_rules_of_nobody_are_refused(site: Site) -> None:
    for path in ("rules", "rules/test"):
        refused = site.client.get(
            f"/api/settings/{path}",
            params={"owner": "Bob", "match": "a"},
            headers={"x-token": site.token},
        )
        assert refused.status_code == 400
        assert refused.json()["errors"] == ["Bob is nobody the config names."]


def test_without_a_place_for_rules_there_are_none(site: Site) -> None:
    client = site.app()
    sent = client.get("/api/settings/rules").json()
    assert (sent["files"], sent["rules"], sent["editable"]) == ([], [], False)
    listed = client.get("/api/settings/categories").json()
    assert "Prestiti" not in [c["name"] for c in listed["categories"]]
    assert _post(site, "rules/remove", {}, client).status_code == 404


def test_a_broken_rules_file_is_said(site: Site) -> None:
    (site.folder / "rules.anna.yaml").write_text("rules: [\n", encoding="utf-8")
    sent = site.client.get("/api/settings/rules").json()
    assert len(sent["errors"]) == 1
    assert "rules.anna.yaml" in sent["errors"][0]


def test_a_pattern_is_tried_on_the_committed_rows(site: Site) -> None:
    sent = _try(site, match="anna").json()
    assert (sent["count"], sent["errors"]) == (1, [])
    assert sent["rows"][0]["category"] == "Prestiti"
    refused = _try(site, match="(")
    assert refused.status_code == 400
    assert refused.json()["errors"][0].startswith("'(' is no pattern")
    # A copy only shown here tries patterns too.
    assert _try(site, _app(site, read_only=True), match="anna").json()["count"] == 1


def test_a_pattern_is_tried_only_for_these_pages(site: Site) -> None:
    answer = site.client.get("/api/settings/rules/test", params={"match": "(a+)+$"})
    assert answer.status_code == 403
    elsewhere = site.client.get(
        "/api/settings/rules/test",
        params={"match": "a"},
        headers={"x-token": site.token, "origin": "https://example.com"},
    )
    assert elsewhere.status_code == 403


def test_a_pattern_tried_too_long_says_how_far_it_got(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "BUDGET", -1.0)
    sent = _try(site, match="konsum").json()
    assert sent["errors"] == ["It took too long: only the 0 newest rows were tried."]


def _rule(site: Site, position: int, **fields: object) -> dict[str, object]:
    rule = site.client.get("/api/settings/rules").json()["rules"][position]
    return {
        "file": rule["file"],
        "position": rule["position"],
        "version": rule["version"],
        **fields,
    }


def test_a_rule_is_edited_moved_and_removed(site: Site) -> None:
    shared = site.folder / "rules.yaml"
    edit = _rule(site, 3, match="KONSUM", category=categories.GROCERIES, direction="out")
    assert _post(site, "rules/edit", edit).json() == {"errors": []}
    written = shared.read_text(encoding="utf-8")
    assert "  - {match: 'KONSUM', category: Groceries, direction: out}\n" in written
    above = site.client.get("/api/settings/rules").json()["rules"][2]["version"]
    assert _post(site, "rules/move", _rule(site, 3, by=-1)).status_code == 409  # no "beside"
    moved = _post(site, "rules/move", _rule(site, 3, by=-1, beside=above))
    assert moved.json() == {"errors": []}
    assert [r["match"] for r in site.client.get("/api/settings/rules").json()["rules"][1:4]] == [
        "Hans Muster",
        "KONSUM",
        "ACME SWITZERLAND",
    ]
    assert _post(site, "rules/remove", _rule(site, 0)).json() == {"errors": []}
    assert (site.folder / "rules.lukas.yaml").read_text(encoding="utf-8") == "rules:\n"


def test_a_rule_is_moved_between_personal_and_shared_files(site: Site) -> None:
    # Move a shared rule (KONSUM|FRISCHMARKT) to Anna, creating rules.anna.yaml.
    anna_file = site.folder / "rules.anna.yaml"
    assert not anna_file.exists()
    moved_to_anna = _post(site, "rules/file", _rule(site, 3, to="rules.anna.yaml"))
    assert moved_to_anna.status_code == 200
    assert moved_to_anna.json() == {"errors": []}
    assert "KONSUM|FRISCHMARKT" in anna_file.read_text(encoding="utf-8")
    listed = site.client.get("/api/settings/rules").json()["rules"]
    anna_rules = [r for r in listed if r["file"] == "rules.anna.yaml"]
    assert [(r["position"], r["owner"], r["match"], r["matches"]) for r in anna_rules] == [
        (1, PARTNER, "KONSUM|FRISCHMARKT", 0)
    ]

    # Move Lukas's personal rule to shared: inserted first, keeping its inline comment.
    moved_to_shared = _post(site, "rules/file", _rule(site, 0, to="rules.yaml"))
    assert moved_to_shared.status_code == 200
    assert moved_to_shared.json() == {"errors": []}
    assert (site.folder / "rules.lukas.yaml").read_text(encoding="utf-8") == "rules:\n"
    shared_text = (site.folder / "rules.yaml").read_text(encoding="utf-8")
    assert "# birthdays\n" in shared_text
    listed_after = site.client.get("/api/settings/rules").json()["rules"]
    shared_rules = [r for r in listed_after if r["file"] == "rules.yaml"]
    assert (shared_rules[0]["position"], shared_rules[0]["match"], shared_rules[0]["matches"]) == (
        1,
        "ANNA MEIER",
        1,
    )


def test_move_rule_file_refuses_bad_requests_and_read_only(site: Site) -> None:
    sent = _rule(site, 0)
    assert _post(site, "rules/file", {**sent}).status_code == 400  # missing "to"
    assert _post(site, "rules/file", {**sent, "to": "rules.bob.yaml"}).status_code == 400
    assert _post(site, "rules/file", {**sent, "to": 123}).status_code == 400
    assert _post(site, "rules/file", {**sent, "to": "rules.lukas.yaml"}).status_code == 409
    assert (
        _post(site, "rules/file", {**sent, "version": "stale", "to": "rules.yaml"}).status_code
        == 409
    )

    payload = {**sent, "to": "rules.yaml"}
    assert site.client.post("/api/settings/rules/file", json=payload).status_code == 403
    assert (
        site.client.post(
            "/api/settings/rules/file",
            json=payload,
            headers={"x-token": site.token, "origin": "https://example.com"},
        ).status_code
        == 403
    )
    copy = _app(site, read_only=True)
    assert _post(site, "rules/file", payload, copy).status_code == 403
    assert _post(site, "rules/file", payload, site.app()).status_code == 404
    assert "ANNA MEIER" in (site.folder / "rules.lukas.yaml").read_text(encoding="utf-8")

    # Moving a rule that defines a YAML anchor used by another rule rolls back with 409 (not 500).
    anchored = (
        "rules:\n"
        "  - {match: 'KONSUM', category: &food Groceries}\n"
        "  - {match: 'COOP', category: *food}\n"
    )
    (site.folder / "rules.lukas.yaml").write_text(anchored, encoding="utf-8")
    refused = _post(site, "rules/file", _rule(site, 0, to="rules.yaml"))
    assert refused.status_code == 409
    assert refused.json()["errors"][0].startswith("The rules files were left as they were:")
    assert (site.folder / "rules.lukas.yaml").read_text(encoding="utf-8") == anchored


@pytest.mark.parametrize(
    ("sent", "status", "problem"),
    [
        ({"file": "rules.bob.yaml", "position": 1}, 400, "There is no rules file rules.bob.yaml"),
        ({"file": "rules.yaml", "position": "1"}, 400, "Send the place of the rule"),
        ({"file": "rules.yaml", "position": True}, 400, "Send the place of the rule"),
        ({"file": 1}, 400, "Send 'file' as text."),
        ([1], 400, "Send the change as JSON."),
        (
            {"file": "rules.yaml", "position": 1, "version": "0"},
            409,
            "Rule 1 of rules.yaml changed since",
        ),
    ],
)
def test_a_change_of_a_rule_that_cannot_be_made_says_why(
    site: Site, sent: object, status: int, problem: str
) -> None:
    answer = _post(site, "rules/remove", sent)
    assert answer.status_code == status
    assert answer.json()["errors"][0].startswith(problem)


def test_a_change_needs_the_token_and_a_writable_database(site: Site) -> None:
    sent = _rule(site, 0)
    assert site.client.post("/api/settings/rules/remove", json=sent).status_code == 403
    copy = _app(site, read_only=True)
    assert copy.get("/api/settings/rules").json()["editable"] is False
    assert _post(site, "rules/remove", sent, copy).status_code == 403
    assert "ANNA MEIER" in (site.folder / "rules.lukas.yaml").read_text(encoding="utf-8")


def test_the_categories_are_listed_with_their_rows(site: Site) -> None:
    sent = site.client.get("/api/settings/categories").json()
    listed = {(c["name"], c["side"]): c for c in sent["categories"]}
    assert listed["Prestiti", "expenses"] == {
        "name": "Prestiti",
        "side": "expenses",
        "parent": "Prestiti",
        "built_in": False,
        "rows": 1,
    }
    assert listed["Groceries", "expenses"]["rows"] == 2
    assert "Prestiti" in sent["groups"]
    assert sent["editable"] is True


def test_categories_are_added_renamed_merged_and_removed(site: Site) -> None:
    added = _post(site, "categories/add", {"name": "Mance", "side": "income", "group": ""})
    assert added.json() == {"name": "Mance", "errors": []}
    conn = sqlite3.connect(site.database)
    stored = conn.execute("SELECT side FROM categories WHERE name = 'Mance'").fetchall()
    conn.close()
    assert stored == [("income",)]  # the side as the server names it
    assert _post(site, "categories/add", {"name": "Mance", "side": "income"}).status_code == 409
    renamed = _post(site, "categories/rename", {"name": "Prestiti", "to": "Mutuo"})
    assert renamed.json() == {"rows": 1, "errors": []}
    merged = _post(site, "categories/merge", {"name": "Mutuo", "into": "Gifts"})
    assert merged.json() == {"rows": 1, "errors": []}
    assert _post(site, "categories/remove", {"name": "Mance"}).json() == {"errors": []}
    names = [c["name"] for c in site.client.get("/api/settings/categories").json()["categories"]]
    assert {"Prestiti", "Mutuo", "Mance"}.isdisjoint(names)
    refused = _post(site, "categories/remove", {"name": "Groceries"})
    assert refused.status_code == 409
    assert refused.json()["errors"][0].startswith("Groceries is built in")


def test_a_rename_the_database_cannot_take_is_refused(site: Site) -> None:
    conn = sqlite3.connect(site.database)
    conn.execute(
        "INSERT INTO categories (key, name, parent_id, side, sort_order) SELECT 'mutuo', "
        "'Mutuo', id, 'expenses', 999 FROM categories WHERE key = 'prestiti' AND parent_id IS NULL"
    )
    conn.commit()
    conn.close()
    refused = _post(site, "categories/rename", {"name": "Prestiti", "to": "Mutuo"})
    assert refused.status_code == 409
    assert refused.json()["errors"] == ["The database already has a category of that name."]
    assert "Prestiti" in (site.folder / categories.FILE).read_text(encoding="utf-8")


def test_a_category_is_moved_under_another(site: Site) -> None:
    moved = _post(site, "categories/move", {"name": "Prestiti", "under": "Home"})
    assert moved.json() == {"rows": 1, "errors": []}
    listed = site.client.get("/api/settings/categories").json()
    found = [c for c in listed["categories"] if c["name"] == "Prestiti"]
    assert [(c["parent"], c["rows"]) for c in found] == [("Home", 1)]
    assert listed["unmatched"] is None
    refused = _post(site, "categories/merge", {"name": "Salary", "into": "Groceries"})
    assert refused.status_code == 409
    assert refused.json()["errors"] == [
        "Salary is income and Groceries is not: they cannot be merged."
    ]


def test_settings_api_uses_the_chosen_language(site: Site) -> None:
    setup = dataclasses.replace(site.setup, unmatched=categories.UNSORTED)
    rules = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    client = site.app(imports=setup, rules=rules)
    assert (
        client.post(
            "/api/language", json={"language": "it"}, headers={"x-token": site.token}
        ).status_code
        == 200
    )

    rules_json = client.get("/api/settings/rules").json()
    assert rules_json["rules"][0]["category"] == categories.LABELS_IT[categories.GIFTS]
    headings = [group["heading"] for group in rules_json["leaves"]]
    assert categories.LABELS_IT[categories.GROUP_FOOD] in headings

    cats_json = client.get("/api/settings/categories").json()
    listed = {(c["name"], c["side"]): c for c in cats_json["categories"]}
    groceries_it = categories.LABELS_IT[categories.GROCERIES]
    assert listed[groceries_it, "expenses"]["parent"] == categories.LABELS_IT[categories.GROUP_FOOD]
    assert cats_json["unmatched"] == categories.LABELS_IT[categories.UNSORTED]
    assert (cats_json["unmatched"], "expenses") in listed
    assert categories.LABELS_IT[categories.GROUP_FOOD] in cats_json["groups"]

    cur_json = client.get("/api/settings/currencies").json()
    assert cur_json["language"] == "it"


def test_settings_people_currencies_and_logos_endpoints(site: Site) -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"></svg>'

    conn = db.connect(site.database)
    store.ensure_currency(conn, "USD")
    store.instrument_id(conn, "ACME", "Stocks", "USD", name="Acme Corp")
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker",
        day=date(2026, 8, 31),
        holding=TypedHolding("ACME", Decimal(3), "USD", "Stocks"),
    )
    conn.close()

    # People endpoint lists configured people, their patterns, and owned accounts.
    people = site.client.get("/api/settings/people").json()
    assert people["errors"] == []
    assert [p["name"] for p in people["people"]] == [OWNER, PARTNER]
    lukas = people["people"][0]
    assert lukas["patterns"] == [p.pattern for p in PEOPLE[OWNER]]
    assert [(a["name"], a["source"], a["closed"]) for a in lukas["accounts"]] == [
        ("Broker", None, None),
        ("Migros", "migros", None),
    ]

    # Works when state.rules is None (still returns DB owners sorted, without patterns).
    no_rules = site.app()
    no_rules_people = no_rules.get("/api/settings/people").json()["people"]
    assert [p["name"] for p in no_rules_people] == [PARTNER, OWNER]
    assert all(p["patterns"] == [] for p in no_rules_people)

    # Currencies endpoint exposes configured default, offered currencies, table columns, language.
    custom = _app(site, currency="CHF", currencies=("EUR", "CHF"))
    cur = custom.get("/api/settings/currencies").json()
    assert cur == {
        "currency": "CHF",
        "currencies": list(networth.CURRENCIES),
        "table_currencies": ["EUR", "CHF"],
        "language": "en",
        "languages": list(categories.LANGUAGES),
        "errors": [],
    }

    # Language switch remains allowed over read_only=True.
    copy = _app(site, read_only=True)
    copy_token = copy.get("/api/session").json()["token"]
    assert (
        copy.post(
            "/api/language", json={"language": "it"}, headers={"x-token": copy_token}
        ).status_code
        == 200
    )
    assert copy.get("/api/settings/currencies").json()["language"] == "it"

    # Logos endpoint lists instruments, updates via /api/logos & /api/logos/remove,
    # and respects read_only.
    before = site.client.get("/api/settings/logos").json()
    assert before == {
        "instruments": [
            {"symbol": "ACME", "name": "Acme Corp", "asset": "Stocks", "currencies": ["USD"]}
        ],
        "logos": {},
        "editable": True,
        "errors": [],
    }
    upload = site.client.post(
        "/api/logos",
        data={"symbol": "ACME"},
        files={"file": ("acme.svg", svg, "image/svg+xml")},
        headers={"x-token": site.token},
    )
    assert upload.status_code == 200
    after_upload = site.client.get("/api/settings/logos").json()
    assert "ACME" in after_upload["logos"]
    assert copy.get("/api/settings/logos").json()["editable"] is False
    assert (
        copy.post(
            "/api/logos/remove", json={"symbol": "ACME"}, headers={"x-token": copy_token}
        ).status_code
        == 403
    )
    removed = site.client.post(
        "/api/logos/remove", json={"symbol": "ACME"}, headers={"x-token": site.token}
    )
    assert removed.status_code == 200
    assert site.client.get("/api/settings/logos").json()["logos"] == {}

    # Unauthenticated requests to new endpoints return 401 when password is set.
    locked = _app(site, password=auth.digest("secret"))
    for path in ("people", "currencies", "logos", "preferences"):
        assert locked.get(f"/api/settings/{path}").status_code == 401


def test_settings_preferences_read_update_validation_and_guards(site: Site) -> None:
    cfg = site.folder / "scrooge.yaml"
    cfg.write_text(
        f"# user config\ndatabase: {site.database}\ncurrency: CHF\n",
        encoding="utf-8",
    )
    client = _app(site, config_path=cfg)
    token = client.get("/api/session").json()["token"]

    initial = client.get("/api/settings/preferences").json()
    assert initial == {
        "ui": {
            "currency_display": "symbol",
            "top_bar_selectors": False,
            "cashflow_salary_metrics": True,
            "investments_compare": [],
            "editable": True,
        },
        "errors": [],
    }

    # Partial updates persist to scrooge.yaml and update in-memory state immediately.
    first = client.post(
        "/api/settings/preferences",
        json={"currency_display": "code", "top_bar_selectors": True},
        headers={"x-token": token},
    )
    assert first.status_code == 200
    assert first.json() == {
        "ui": {
            "currency_display": "code",
            "top_bar_selectors": True,
            "cashflow_salary_metrics": True,
            "investments_compare": [],
            "editable": True,
        },
        "errors": [],
    }

    second = client.post(
        "/api/settings/preferences",
        json={
            "cashflow_salary_metrics": False,
            "investments_compare": ["SP500", "vti", "sp500"],
        },
        headers={"x-token": token},
    )
    assert second.status_code == 200
    expected_ui = {
        "currency_display": "code",
        "top_bar_selectors": True,
        "cashflow_salary_metrics": False,
        "investments_compare": ["sp500", "VTI"],
        "editable": True,
    }
    assert second.json() == {"ui": expected_ui, "errors": []}
    assert client.get("/api/settings/preferences").json()["ui"] == expected_ui
    assert client.get("/api/session").json()["ui"] == expected_ui
    raw = cfg.read_text(encoding="utf-8")
    assert raw.startswith("# user config\n")
    assert yaml.safe_load(raw)["ui"] == {
        "currency_display": "code",
        "top_bar_selectors": True,
        "cashflow_salary_metrics": False,
        "investments_compare": ["sp500", "VTI"],
    }

    # CSRF origin and X-Token checks return 403.
    assert (
        client.post(
            "/api/settings/preferences",
            json={"top_bar_selectors": False},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/settings/preferences",
            json={"top_bar_selectors": False},
            headers={"x-token": token, "origin": "https://evil.example"},
        ).status_code
        == 403
    )

    # Validation errors return 400 without touching scrooge.yaml.
    before_bytes = cfg.read_bytes()
    for bad in (
        {},
        {"unknown": True},
        {"currency_display": "full"},
        {"currency_display": 1},
        {"top_bar_selectors": "true"},
        {"top_bar_selectors": 1},
        {"cashflow_salary_metrics": 0},
        {"investments_compare": "sp500"},
        {"investments_compare": [""]},
    ):
        refused = client.post(
            "/api/settings/preferences",
            json=bad,
            headers={"x-token": token},
        )
        assert refused.status_code == 400, bad
        assert refused.json()["errors"]
    not_json = client.post(
        "/api/settings/preferences",
        content="not json",
        headers={"x-token": token, "content-type": "application/json"},
    )
    assert not_json.status_code == 400
    assert cfg.read_bytes() == before_bytes

    # Broken YAML on disk returns 409.
    cfg.write_text("ui: [\n", encoding="utf-8")
    broken = client.post(
        "/api/settings/preferences",
        json={"top_bar_selectors": False},
        headers={"x-token": token},
    )
    assert broken.status_code == 409
    assert broken.json()["errors"]

    # Without a config_path, GET reports editable=False and POST returns 404.
    no_cfg = _app(site, config_path=None)
    no_cfg_token = no_cfg.get("/api/session").json()["token"]
    assert no_cfg.get("/api/settings/preferences").json()["ui"]["editable"] is False
    assert (
        no_cfg.post(
            "/api/settings/preferences",
            json={"top_bar_selectors": True},
            headers={"x-token": no_cfg_token},
        ).status_code
        == 404
    )
