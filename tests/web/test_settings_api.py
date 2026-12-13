"""The settings page's API: the rules and the categories, read and changed."""

import dataclasses
import sqlite3
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from starlette.testclient import TestClient

from scrooge import (
    backups,
    benchmark,
    categories,
    classification,
    configfile,
    costbasis,
    networth,
    settings,
    staging,
)
from scrooge.models import CashBalance, TypedHolding
from scrooge.prices import rate_symbol
from scrooge.storage import db, store
from scrooge.web import app as webapp
from scrooge.web import auth
from tests.fakes import FakeSource
from tests.storage.helpers import OWNER, PARTNER, PEOPLE, batch, statement, trade, txn
from tests.web.builders import AUGUST_DAYS, BUILT, CLICKED, SITE, Site, close
from tests.web.test_login import STORED, sign_in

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
        "kind": None,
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
    assert sent["accounts"] == ["Migros"]
    assert sent["kinds"] == [kind.value for kind in settings.RULE_KINDS]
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


def test_a_pattern_test_filters_by_account_owner_and_direction(site: Site) -> None:
    conn = db.connect(site.database)
    rev_rows = [
        txn(
            "-12",
            date=date(2026, 9, 4),
            account="Revolut CHF",
            source_file="revolut.csv",
            source_ref="r1",
            description="KONSUM",
        ),
    ]
    close(conn, OWNER, (date(2026, 9, 1), date(2026, 9, 30)), ("revolut", rev_rows))
    conn.close()

    all_hits = _try(site, match="konsum").json()
    assert all_hits["count"] == 3

    revolut_hits = _try(
        site, match="konsum", direction="out", owner=OWNER, account="Revolut CHF"
    ).json()
    assert (revolut_hits["count"], revolut_hits["errors"]) == (1, [])
    assert [row["account"] for row in revolut_hits["rows"]] == ["Revolut CHF"]

    # Unknown account returns zero matches cleanly; read-only replicas allow account-scoped tests.
    unknown = _try(site, match="konsum", account="Unknown Bank").json()
    assert (unknown["count"], unknown["rows"], unknown["errors"]) == (0, [], [])
    ro_hits = _try(
        site, _app(site, read_only=True), match="konsum", owner=OWNER, account="Revolut CHF"
    ).json()
    assert ro_hits["count"] == 1

    # Control characters in account filter are rejected with 400.
    bad_acct = _try(site, match="konsum", account="Revolut\nCHF")
    assert bad_acct.status_code == 400


def test_rules_api_supports_account_scope_kind_override_and_account_choices(site: Site) -> None:
    # Configure a pre-import account label alongside booked accounts.
    imports_with_labels = dataclasses.replace(
        site.setup, labels={"CH99": "Neon CHF", "CH01": "Migros"}
    )
    rules_cfg = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    client = site.app(imports=imports_with_labels, rules=rules_cfg)

    conn = db.connect(site.database)
    rev_rows = [
        txn(
            "-19",
            date=date(2026, 9, 4),
            account="Revolut CHF",
            source_file="revolut.csv",
            source_ref="r1",
            description="KONSUM",
        ),
    ]
    close(conn, OWNER, (date(2026, 9, 1), date(2026, 9, 30)), ("revolut", rev_rows))
    conn.close()

    listed = client.get("/api/settings/rules").json()
    assert listed["accounts"] == ["Migros", "Neon CHF", "Revolut CHF"]
    assert listed["kinds"] == [kind.value for kind in settings.RULE_KINDS]

    # Add a rule scoped to Revolut CHF with kind override "transfer": only Revolut KONSUM updates.
    added = _post(
        site,
        "rules/add",
        {
            "file": "rules.yaml",
            "match": "KONSUM",
            "category": "Eating out",
            "direction": "out",
            "account": " Revolut CHF ",
            "kind": "transfer",
            "first": True,
        },
        client,
    )
    assert added.status_code == 200
    assert added.json() == {"rows": 1, "errors": []}

    after_add = client.get("/api/settings/rules").json()["rules"]
    shared_first = next(r for r in after_add if r["file"] == "rules.yaml" and r["position"] == 1)
    assert (shared_first["account"], shared_first["kind"], shared_first["matches"]) == (
        "Revolut CHF",
        "transfer",
        1,
    )
    rev_txn = next(
        r
        for r in client.get("/api/transactions", params={"account": "Revolut CHF"}).json()["rows"]
        if r["description"] == "KONSUM"
    )
    assert (rev_txn["category"], rev_txn["kind"]) == ("Eating out", "transfer")

    # Legacy edit payload omitting account/kind preserves existing YAML account and kind.
    legacy_edit = _post(
        site,
        "rules/edit",
        {
            "file": shared_first["file"],
            "position": shared_first["position"],
            "version": shared_first["version"],
            "match": "^KONSUM$",
            "category": "Eating out",
            "direction": "out",
        },
        client,
    )
    assert legacy_edit.status_code == 200
    after_legacy = next(
        r
        for r in client.get("/api/settings/rules").json()["rules"]
        if r["file"] == "rules.yaml" and r["position"] == 1
    )
    assert (after_legacy["account"], after_legacy["kind"]) == ("Revolut CHF", "transfer")

    # Explicit edit clearing account="" and kind=None updates Revolut (resets kind) + 2 Migros rows.
    cleared = _post(
        site,
        "rules/edit",
        {
            "file": after_legacy["file"],
            "position": after_legacy["position"],
            "version": after_legacy["version"],
            "match": "^KONSUM$",
            "category": "Eating out",
            "direction": "out",
            "account": "",
            "kind": None,
        },
        client,
    )
    assert cleared.status_code == 200
    assert cleared.json() == {"rows": 3, "errors": []}
    after_clear = next(
        r
        for r in client.get("/api/settings/rules").json()["rules"]
        if r["file"] == "rules.yaml" and r["position"] == 1
    )
    assert (after_clear["account"], after_clear["kind"]) == ("", None)
    # Whitespace-only kind also clears/keeps unset cleanly.
    blank_kind = _post(
        site,
        "rules/edit",
        {
            "file": after_clear["file"],
            "position": after_clear["position"],
            "version": after_clear["version"],
            "match": "^KONSUM$",
            "category": "Eating out",
            "direction": "out",
            "account": "",
            "kind": "   ",
        },
        client,
    )
    assert blank_kind.status_code == 200
    after_clear = next(
        r
        for r in client.get("/api/settings/rules").json()["rules"]
        if r["file"] == "rules.yaml" and r["position"] == 1
    )
    rev_txn_after = next(
        r
        for r in client.get("/api/transactions", params={"account": "Revolut CHF"}).json()["rows"]
        if r["description"] == "KONSUM"
    )
    assert (rev_txn_after["category"], rev_txn_after["kind"]) == ("Eating out", "expense")

    # Validation errors on add and edit return 400 (unknown/non-flow kind/types) or 409 (account).
    for bad in (
        {"file": "rules.yaml", "match": "A", "category": "Groceries", "kind": "invalid_kind"},
        {"file": "rules.yaml", "match": "A", "category": "Groceries", "kind": "commission"},
        {"file": "rules.yaml", "match": "A", "category": "Groceries", "kind": "internal"},
        {"file": "rules.yaml", "match": "A", "category": "Groceries", "kind": "fx"},
        {"file": "rules.yaml", "match": "A", "category": "Groceries", "kind": 123},
        {"file": "rules.yaml", "match": "A", "category": "Groceries", "account": 123},
    ):
        resp = _post(site, "rules/add", bad, client)
        assert resp.status_code == 400
    assert (
        _post(
            site,
            "rules/add",
            {"file": "rules.yaml", "match": "A", "category": "Groceries", "account": "Bad\nAcct"},
            client,
        ).status_code
        == 409
    )

    edit_base = {
        "file": after_clear["file"],
        "position": after_clear["position"],
        "version": after_clear["version"],
        "match": "^KONSUM$",
        "category": "Eating out",
        "direction": "out",
    }
    for bad_edit in (
        {**edit_base, "kind": "nonsense"},
        {**edit_base, "kind": "commission"},
        {**edit_base, "kind": "internal"},
        {**edit_base, "kind": True},
        {**edit_base, "account": 42},
    ):
        assert _post(site, "rules/edit", bad_edit, client).status_code == 400
    assert _post(site, "rules/edit", {**edit_base, "account": "Bad\x00"}, client).status_code == 409

    # A hand-edited non-flow kind in YAML stays listed, is preserved when kind is omitted,
    # and can be cleared back to None cleanly.
    (site.folder / "rules.yaml").write_text(
        "rules:\n  - {match: 'KONSUM', category: Fees, kind: commission}\n", encoding="utf-8"
    )
    hand = next(
        r for r in client.get("/api/settings/rules").json()["rules"] if r["file"] == "rules.yaml"
    )
    assert hand["kind"] == "commission"
    keep_resp = _post(
        site,
        "rules/edit",
        {
            "file": hand["file"],
            "position": hand["position"],
            "version": hand["version"],
            "match": "^KONSUM$",
            "category": "Fees",
            "direction": "",
            "account": "",
        },
        client,
    )
    assert keep_resp.status_code == 200
    kept = next(
        r for r in client.get("/api/settings/rules").json()["rules"] if r["file"] == "rules.yaml"
    )
    assert kept["kind"] == "commission"
    clear_resp = _post(
        site,
        "rules/edit",
        {
            "file": kept["file"],
            "position": kept["position"],
            "version": kept["version"],
            "match": "^KONSUM$",
            "category": "Groceries",
            "direction": "",
            "account": "",
            "kind": None,
        },
        client,
    )
    assert clear_resp.status_code == 200
    cleared_hand = next(
        r for r in client.get("/api/settings/rules").json()["rules"] if r["file"] == "rules.yaml"
    )
    assert cleared_hand["kind"] is None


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


def test_a_rule_is_added_and_validated(site: Site) -> None:
    # Add at the top of the shared file using an Italian category label.
    added = _post(
        site,
        "rules/add",
        {
            "file": "rules.yaml",
            "match": "KONSUM",
            "category": "Spesa",
            "direction": "out",
            "first": True,
        },
    )
    assert added.status_code == 200
    assert added.json() == {"rows": 0, "errors": []}
    listed = site.client.get("/api/settings/rules").json()["rules"]
    shared_rules = [r for r in listed if r["file"] == "rules.yaml"]
    assert (
        shared_rules[0]["position"],
        shared_rules[0]["match"],
        shared_rules[0]["category"],
        shared_rules[0]["direction"],
        shared_rules[0]["matches"],
    ) == (1, "KONSUM", categories.label(categories.GROCERIES), "out", 2)

    # Add to Anna's not-yet-existing personal file with default first=False and direction="".
    anna_file = site.folder / "rules.anna.yaml"
    assert not anna_file.exists()
    added_anna = _post(
        site,
        "rules/add",
        {"file": "rules.anna.yaml", "match": "CAFE", "category": "Eating out"},
    )
    assert added_anna.status_code == 200
    assert added_anna.json() == {"rows": 0, "errors": []}
    assert "CAFE" in anna_file.read_text(encoding="utf-8")

    # Bad requests (400)
    assert _post(site, "rules/add", {"match": "A", "category": "Groceries"}).status_code == 400
    assert (
        _post(
            site,
            "rules/add",
            {"file": "rules.bob.yaml", "match": "A", "category": "Groceries"},
        ).status_code
        == 400
    )
    assert (
        _post(
            site,
            "rules/add",
            {"file": "rules.yaml", "match": 123, "category": "Groceries"},
        ).status_code
        == 400
    )
    assert (
        _post(
            site,
            "rules/add",
            {"file": "rules.yaml", "match": "A", "category": "Groceries", "first": "yes"},
        ).status_code
        == 400
    )
    assert (
        _post(
            site,
            "rules/add",
            {"file": "rules.yaml", "match": "A", "category": "Groceries", "apply": "yes"},
        ).status_code
        == 400
    )

    # Refused domain errors (409)
    assert (
        _post(
            site,
            "rules/add",
            {"file": "rules.yaml", "match": "(", "category": "Groceries"},
        ).status_code
        == 409
    )
    assert (
        _post(
            site,
            "rules/add",
            {"file": "rules.yaml", "match": "A", "category": "NoSuch"},
        ).status_code
        == 409
    )

    # Auth, CSRF, read-only, and missing rules config
    payload = {"file": "rules.yaml", "match": "B", "category": "Groceries"}
    assert site.client.post("/api/settings/rules/add", json=payload).status_code == 403
    assert (
        site.client.post(
            "/api/settings/rules/add",
            json=payload,
            headers={"x-token": site.token, "origin": "https://example.com"},
        ).status_code
        == 403
    )
    assert _post(site, "rules/add", payload, _app(site, read_only=True)).status_code == 403
    assert _post(site, "rules/add", payload, site.app()).status_code == 404


def test_a_rule_is_edited_moved_and_removed(site: Site) -> None:
    shared = site.folder / "rules.yaml"
    edit = _rule(site, 3, match="KONSUM", category=categories.GROCERIES, direction="out")
    assert _post(site, "rules/edit", edit).json() == {"rows": 0, "errors": []}
    written = shared.read_text(encoding="utf-8")
    assert "  - {match: 'KONSUM', category: Groceries, direction: out}\n" in written
    above = site.client.get("/api/settings/rules").json()["rules"][2]["version"]
    assert _post(site, "rules/move", _rule(site, 3, by=-1)).status_code == 409  # no "beside"
    moved = _post(site, "rules/move", _rule(site, 3, by=-1, beside=above))
    assert moved.json() == {"rows": 0, "errors": []}
    assert [r["match"] for r in site.client.get("/api/settings/rules").json()["rules"][1:4]] == [
        "Hans Muster",
        "KONSUM",
        "ACME SWITZERLAND",
    ]
    assert _post(site, "rules/remove", _rule(site, 0)).json() == {"rows": 0, "errors": []}
    assert (site.folder / "rules.lukas.yaml").read_text(encoding="utf-8") == "rules:\n"


def test_a_rule_is_moved_between_personal_and_shared_files(site: Site) -> None:
    # Move a shared rule (KONSUM|FRISCHMARKT) to Anna, creating rules.anna.yaml.
    # Lukas's 2 KONSUM rows fall through to the catch-all '.' -> Gifts rule.
    anna_file = site.folder / "rules.anna.yaml"
    assert not anna_file.exists()
    moved_to_anna = _post(site, "rules/file", _rule(site, 3, to="rules.anna.yaml"))
    assert moved_to_anna.status_code == 200
    assert moved_to_anna.json() == {"rows": 2, "errors": []}
    assert "KONSUM|FRISCHMARKT" in anna_file.read_text(encoding="utf-8")
    listed = site.client.get("/api/settings/rules").json()["rules"]
    anna_rules = [r for r in listed if r["file"] == "rules.anna.yaml"]
    assert [(r["position"], r["owner"], r["match"], r["matches"]) for r in anna_rules] == [
        (1, PARTNER, "KONSUM|FRISCHMARKT", 0)
    ]

    # Move Lukas's personal rule to shared: inserted first, keeping its inline comment,
    # and updating Lukas's ANNA MEIER row from Prestiti -> Gifts.
    moved_to_shared = _post(site, "rules/file", _rule(site, 0, to="rules.yaml"))
    assert moved_to_shared.status_code == 200
    assert moved_to_shared.json() == {"rows": 1, "errors": []}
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


def test_rule_mutations_reapply_and_respect_apply_flag(site: Site) -> None:
    def categories_by_desc() -> list[tuple[str, str]]:
        rows = site.client.get("/api/transactions").json()["rows"]
        return sorted((r["description"], r["category"]) for r in rows)

    # Add with apply=False leaves existing KONSUM rows as Groceries and returns rows=0.
    skipped = _post(
        site,
        "rules/add",
        {
            "file": "rules.yaml",
            "match": "KONSUM",
            "category": "Eating out",
            "first": True,
            "apply": False,
        },
    )
    assert skipped.status_code == 200
    assert skipped.json() == {"rows": 0, "errors": []}
    assert categories_by_desc().count(("KONSUM", "Groceries")) == 2

    # Edit with invalid non-bool apply returns 400.
    bad_apply = _rule(site, 1, match="KONSUM", category="Eating out", direction="", apply="no")
    assert _post(site, "rules/edit", bad_apply).status_code == 400

    # Edit with apply=False updates YAML only.
    edit_skip = _rule(site, 1, match="KONSUM", category="Gifts", direction="", apply=False)
    assert _post(site, "rules/edit", edit_skip).json() == {"rows": 0, "errors": []}
    assert categories_by_desc().count(("KONSUM", "Groceries")) == 2

    # Edit with default apply=True updates both KONSUM rows to Eating out.
    edit_apply = _rule(site, 1, match="KONSUM", category="Eating out", direction="")
    assert _post(site, "rules/edit", edit_apply).json() == {"rows": 2, "errors": []}
    assert categories_by_desc().count(("KONSUM", "Eating out")) == 2

    # Move rule down past Hans Muster (0 rows), then move down past ACME SWITZERLAND (0 rows),
    # then down past KONSUM|FRISCHMARKT -> Groceries (reverts both KONSUM rows to Groceries!).
    for pos in (1, 2, 3):
        rules = site.client.get("/api/settings/rules").json()["rules"]
        moved = _post(site, "rules/move", _rule(site, pos, by=1, beside=rules[pos + 1]["version"]))
        assert moved.status_code == 200
        expected_rows = 2 if pos == 3 else 0
        assert moved.json() == {"rows": expected_rows, "errors": []}
    assert categories_by_desc().count(("KONSUM", "Groceries")) == 2

    # Move Eating out into Lukas's personal file -> overrides shared Groceries.
    moved_file = _post(site, "rules/file", _rule(site, 4, to="rules.lukas.yaml"))
    assert moved_file.status_code == 200
    assert moved_file.json() == {"rows": 2, "errors": []}
    assert categories_by_desc().count(("KONSUM", "Eating out")) == 2

    # Remove Eating out from Lukas's personal file -> shared Groceries rule takes over again!
    removed = _post(site, "rules/remove", _rule(site, 1))
    assert removed.status_code == 200
    assert removed.json() == {"rows": 2, "errors": []}
    assert categories_by_desc().count(("KONSUM", "Groceries")) == 2

    # Add with default apply=True at top of rules.yaml updates both KONSUM rows immediately.
    added_apply = _post(
        site,
        "rules/add",
        {"file": "rules.yaml", "match": "KONSUM", "category": "Gifts", "first": True},
    )
    assert added_apply.status_code == 200
    assert added_apply.json() == {"rows": 2, "errors": []}
    assert categories_by_desc().count(("KONSUM", "Gifts")) == 2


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


def _single_app(site: Site, **kwargs: Any) -> TestClient:
    one = {OWNER: PEOPLE[OWNER]}
    rules = webapp.Rules(site.folder / "rules.yaml", one)
    imports = dataclasses.replace(site.setup, people=one)
    return site.app(imports=imports, rules=rules, **kwargs)


def test_single_person_rules_listing_and_target_guards(site: Site) -> None:
    own = site.folder / "rules.lukas.yaml"
    client = _single_app(site)

    # Missing or empty personal file is omitted from GET /api/settings/rules.
    own.unlink()
    clean = client.get("/api/settings/rules").json()
    assert clean["people"] == [OWNER]
    assert clean["files"] == [{"key": "rules.yaml", "owner": None}]
    assert clean["errors"] == []

    own.write_text("rules:\n", encoding="utf-8")
    assert client.get("/api/settings/rules").json()["files"] == [
        {"key": "rules.yaml", "owner": None}
    ]

    # Broken personal YAML is still reported as an error.
    own.write_text("rules: [\n", encoding="utf-8")
    broken = client.get("/api/settings/rules").json()
    assert [f["key"] for f in broken["files"]] == ["rules.lukas.yaml", "rules.yaml"]
    assert len(broken["errors"]) == 1
    assert "rules.lukas.yaml" in broken["errors"][0]

    # Leftover personal rules remain visible, cannot be targeted by add/move,
    # and moving the last rule out collapses the listing back to rules.yaml.
    own.write_text(OWN, encoding="utf-8")
    listed = client.get("/api/settings/rules").json()
    assert [f["key"] for f in listed["files"]] == ["rules.lukas.yaml", "rules.yaml"]

    add_own = _post(
        site,
        "rules/add",
        {"file": "rules.lukas.yaml", "match": "CAFE", "category": "Eating out"},
        client,
    )
    assert add_own.status_code == 409
    assert "more than one person" in add_own.json()["errors"][0]

    shared_rule = next(r for r in listed["rules"] if r["file"] == "rules.yaml")
    move_to_own = _post(
        site,
        "rules/file",
        {
            "file": shared_rule["file"],
            "position": shared_rule["position"],
            "version": shared_rule["version"],
            "to": "rules.lukas.yaml",
        },
        client,
    )
    assert move_to_own.status_code == 409
    assert "more than one person" in move_to_own.json()["errors"][0]

    own_rule = next(r for r in listed["rules"] if r["file"] == "rules.lukas.yaml")
    move_to_shared = _post(
        site,
        "rules/file",
        {
            "file": own_rule["file"],
            "position": own_rule["position"],
            "version": own_rule["version"],
            "to": "rules.yaml",
        },
        client,
    )
    assert move_to_shared.status_code == 200
    assert client.get("/api/settings/rules").json()["files"] == [
        {"key": "rules.yaml", "owner": None}
    ]


def test_consolidate_rules_endpoint_moves_rules_and_enforces_guards(site: Site) -> None:
    own = site.folder / "rules.lukas.yaml"
    shared = site.folder / "rules.yaml"
    own.write_text(
        "rules:\n"
        "  - {match: 'FIRST RULE', category: Gifts}  # keep me\n"
        "  - {match: 'SECOND RULE', category: Groceries}\n",
        encoding="utf-8",
    )
    client = _single_app(site)

    # Auth, CSRF, origin, read-only, missing rules config, invalid JSON, and multi-person guards.
    assert client.post("/api/settings/rules/consolidate", json={}).status_code == 403
    assert (
        client.post(
            "/api/settings/rules/consolidate",
            json={},
            headers={"x-token": site.token, "origin": "https://example.com"},
        ).status_code
        == 403
    )
    readonly = _single_app(site, read_only=True)
    assert _post(site, "rules/consolidate", {}, readonly).status_code == 403
    assert _post(site, "rules/consolidate", {}, site.app()).status_code == 404
    assert _post(site, "rules/consolidate", [1], client).status_code == 400
    assert _post(site, "rules/consolidate", {}, site.client).status_code == 409  # multi-person
    no_shared = site.app(
        imports=dataclasses.replace(site.setup, people={OWNER: PEOPLE[OWNER]}, rules=()),
        rules=webapp.Rules(shared, {OWNER: PEOPLE[OWNER]}),
    )
    assert _post(site, "rules/consolidate", {}, no_shared).status_code == 409

    # Rollback error returns 409 and leaves both files untouched.
    bad = "rules:\n  - {match: 'BROKEN', category: NoSuchCategory}\n"
    before_shared = shared.read_text(encoding="utf-8")
    own.write_text(bad, encoding="utf-8")
    failed = _post(site, "rules/consolidate", {}, client)
    assert failed.status_code == 409
    assert own.read_text(encoding="utf-8") == bad
    assert shared.read_text(encoding="utf-8") == before_shared

    # Successful consolidation prepends rules in order, preserves comments, and deletes own file.
    own.write_text(
        "rules:\n"
        "  - {match: 'FIRST RULE', category: Gifts}  # keep me\n"
        "  - {match: 'SECOND RULE', category: Groceries}\n",
        encoding="utf-8",
    )
    done = _post(site, "rules/consolidate", {}, client)
    assert done.status_code == 200
    assert done.json() == {"moved": 2, "errors": []}
    assert not own.exists()
    assert "# keep me" in shared.read_text(encoding="utf-8")
    after = client.get("/api/settings/rules").json()
    assert after["files"] == [{"key": "rules.yaml", "owner": None}]
    assert [r["match"] for r in after["rules"][:2]] == ["FIRST RULE", "SECOND RULE"]

    # Calling consolidate again when personal file is gone returns 409.
    again = _post(site, "rules/consolidate", {}, client)
    assert again.status_code == 409
    assert "has no rules to move" in again.json()["errors"][0]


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
    transfer = _post(
        site, "categories/add", {"name": "Wise top-up", "side": "transfer", "group": ""}
    )
    assert transfer.json() == {"name": "Wise top-up", "errors": []}
    conn = sqlite3.connect(site.database)
    stored = conn.execute(
        "SELECT name, side FROM categories WHERE name IN ('Mance', 'Wise top-up') ORDER BY name"
    ).fetchall()
    conn.close()
    assert stored == [("Mance", "income"), ("Wise top-up", "transfer")]
    assert _post(site, "categories/add", {"name": "Mance", "side": "income"}).status_code == 409
    renamed = _post(site, "categories/rename", {"name": "Prestiti", "to": "Mutuo"})
    assert renamed.json() == {"rows": 1, "errors": []}
    merged = _post(site, "categories/merge", {"name": "Mutuo", "into": "Gifts"})
    assert merged.json() == {"rows": 1, "errors": []}
    assert _post(site, "categories/remove", {"name": "Mance"}).json() == {"errors": []}
    assert _post(site, "categories/remove", {"name": "Wise top-up"}).json() == {"errors": []}
    names = [c["name"] for c in site.client.get("/api/settings/categories").json()["categories"]]
    assert {"Prestiti", "Mutuo", "Mance", "Wise top-up"}.isdisjoint(names)
    refused = _post(site, "categories/remove", {"name": "Fees"})
    assert refused.status_code == 409
    assert refused.json()["errors"][0].startswith("Fees is built in")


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
    refused = _post(site, "categories/merge", {"name": "Refunds", "into": "Groceries"})
    assert refused.status_code == 409
    assert refused.json()["errors"] == [
        "Refunds is income and Groceries is not: they cannot be merged."
    ]
    system_refused = _post(site, "categories/merge", {"name": "Salary", "into": "Refunds"})
    assert system_refused.status_code == 409
    assert system_refused.json()["errors"][0].startswith("Salary is built in")


def test_categories_edit_and_add_new_group_endpoints(site: Site) -> None:
    # Add an expense category inside a brand-new named group in one step.
    created = _post(
        site,
        "categories/add",
        {"name": "Dog food", "side": "expenses", "group": " Pets care "},
    )
    assert created.status_code == 200
    assert created.json() == {"name": "Dog food", "errors": []}
    listed = site.client.get("/api/settings/categories").json()
    assert "Pets care" in listed["groups"]
    assert any(c["name"] == "Dog food" and c["parent"] == "Pets care" for c in listed["categories"])
    # Leaf-only collision on add returns 409.
    assert (
        _post(
            site,
            "categories/add",
            {"name": "Vet", "side": "expenses", "group": "Groceries"},
        ).status_code
        == 409
    )

    # Atomic rename + move via /categories/edit.
    edited = _post(
        site,
        "categories/edit",
        {"name": "Prestiti", "to": "Loans", "under": "Finance"},
    )
    assert edited.status_code == 200
    assert edited.json() == {"rows": 1, "errors": []}
    after = site.client.get("/api/settings/categories").json()
    assert any(
        c["name"] == "Loans" and c["parent"] == "Finance" and c["rows"] == 1
        for c in after["categories"]
    )

    # No-op with null/omitted fields succeeds cleanly.
    assert _post(site, "categories/edit", {"name": "Loans"}).json() == {"rows": 1, "errors": []}
    assert _post(site, "categories/edit", {"name": "Loans", "to": None, "under": None}).json() == {
        "rows": 1,
        "errors": [],
    }

    # Bad types -> 400; domain refusals -> 409; read-only -> 403; no rules -> 404.
    assert _post(site, "categories/edit", {"name": "Loans", "to": 123}).status_code == 400
    assert _post(site, "categories/edit", {"name": "Loans", "under": 123}).status_code == 400
    assert _post(site, "categories/edit", {"name": "Fees", "to": "X"}).status_code == 409
    assert (
        _post(site, "categories/edit", {"name": "Loans", "under": "Groceries"}).status_code == 409
    )
    assert (
        _post(
            site,
            "categories/edit",
            {"name": "Loans", "to": "Other"},
            _app(site, read_only=True),
        ).status_code
        == 403
    )
    assert (
        _post(site, "categories/edit", {"name": "Loans", "to": "Other"}, site.app()).status_code
        == 404
    )


def test_categories_group_rename_merge_and_system_groups_endpoints(site: Site) -> None:
    listed = site.client.get("/api/settings/categories").json()
    assert listed["system_groups"] == ["Banking", "Investments"]
    by_parent: dict[str | None, list[str]] = {}
    for entry in listed["categories"]:
        by_parent.setdefault(entry["parent"], []).append(entry["name"])
    assert by_parent["Banking"] == ["Fees"]
    assert by_parent["Investments"] == [
        "Securities",
        "Dividends",
        "Interest",
        "Trading",
        "Withholding tax",
    ]
    assert "Fees" not in by_parent[None]
    assert "Trading" not in by_parent[None]
    assert "Securities" not in by_parent[None]
    assert "Dividends" not in by_parent[None]
    assert "Interest" not in by_parent[None]

    # Rename an editable expense group; Cash Flow and Transactions immediately reflect it.
    renamed = _post(site, "categories/groups/rename", {"name": "Food", "to": "Groceries & food"})
    assert renamed.status_code == 200
    assert renamed.json() == {"categories": 1, "errors": []}

    after_rename = site.client.get("/api/settings/categories").json()
    assert "Groceries & food" in after_rename["groups"]
    assert "Food" not in after_rename["groups"]
    assert any(
        c["name"] == "Groceries" and c["parent"] == "Groceries & food"
        for c in after_rename["categories"]
    )
    txns = site.client.get("/api/transactions", params={"category": "Groceries"}).json()
    assert txns["rows"]
    assert all(row["category"] == "Groceries" for row in txns["rows"])
    filter_headings = [group["heading"] for group in txns["choices"]["leaves"]]
    assert "Groceries & food" in filter_headings
    assert "Food" not in filter_headings
    cf = site.client.get("/api/cashflow", params={"range": "all", "currency": "CHF"}).json()
    expense_groups = {g["name"] for g in cf["report"]["categories"]}
    assert "Groceries & food" in expense_groups
    assert "Food" not in expense_groups

    # Merge the renamed group into Shopping; leaf Groceries moves under Shopping.
    merged = _post(
        site, "categories/groups/merge", {"name": "Groceries & food", "into": "Shopping"}
    )
    assert merged.status_code == 200
    assert merged.json() == {"categories": 1, "errors": []}
    after_merge = site.client.get("/api/settings/categories").json()
    assert "Groceries & food" not in after_merge["groups"]
    assert any(
        c["name"] == "Groceries" and c["parent"] == "Shopping" for c in after_merge["categories"]
    )

    # Validation, domain refusals, read-only, missing token, and unconfigured rules boundaries.
    assert _post(site, "categories/groups/rename", {"name": "Home", "to": 123}).status_code == 400
    assert _post(site, "categories/groups/merge", {"name": "Home", "into": 123}).status_code == 400
    assert (
        _post(site, "categories/groups/rename", {"name": "Banking", "to": "Banks"}).status_code
        == 409
    )
    assert (
        _post(site, "categories/groups/merge", {"name": "Investments", "into": "Home"}).status_code
        == 409
    )
    assert (
        _post(
            site,
            "categories/groups/rename",
            {"name": "Home", "to": "Housing"},
            _app(site, read_only=True),
        ).status_code
        == 403
    )
    assert (
        _post(
            site,
            "categories/groups/merge",
            {"name": "Home", "into": "Shopping"},
            _app(site, read_only=True),
        ).status_code
        == 403
    )
    assert (
        site.client.post(
            "/api/settings/categories/groups/rename", json={"name": "Home", "to": "Housing"}
        ).status_code
        == 403
    )
    assert (
        _post(
            site, "categories/groups/rename", {"name": "Home", "to": "Housing"}, site.app()
        ).status_code
        == 404
    )
    assert (
        _post(
            site, "categories/groups/merge", {"name": "Home", "into": "Shopping"}, site.app()
        ).status_code
        == 404
    )


def test_categories_and_groups_reorder_endpoints_sync_views_and_enforce_guards(
    site: Site,
) -> None:
    # Prime ReadCache on /api/transactions and /api/cashflow before reordering.
    before_txns = site.client.get("/api/transactions").json()
    before_headings = [g["heading"] for g in before_txns["choices"]["leaves"]]
    assert before_headings[:2] == ["Home", "Food"]
    assert (
        site.client.get("/api/cashflow", params={"range": "all", "currency": "CHF"}).status_code
        == 200
    )
    assert site.client.get("/api/overview", params={"currency": "CHF"}).status_code == 200

    # Move Food up above Home via /api/settings/categories/groups/reorder.
    moved_group = _post(site, "categories/groups/reorder", {"name": "Food", "by": -1})
    assert moved_group.status_code == 200
    assert moved_group.json() == {"categories": 1, "errors": []}

    after_settings = site.client.get("/api/settings/categories").json()
    assert after_settings["groups"][:2] == ["Food", "Home"]

    # ReadCache invalidates immediately via DB stamp: Transactions, Cash Flow, and Overview reflect
    # the new order right away.
    after_txns = site.client.get("/api/transactions").json()
    after_headings = [g["heading"] for g in after_txns["choices"]["leaves"]]
    assert after_headings[:2] == ["Food", "Home"]
    assert (
        site.client.get("/api/cashflow", params={"range": "all", "currency": "CHF"}).status_code
        == 200
    )
    assert site.client.get("/api/overview", params={"currency": "CHF"}).status_code == 200

    # Reorder categories within expenses (Home), income, and transfer.
    moved_exp = _post(
        site, "categories/reorder", {"name": "Utilities", "side": "expenses", "by": -1}
    )
    assert moved_exp.status_code == 200
    assert moved_exp.json() == {"rows": 0, "errors": []}

    moved_inc = _post(site, "categories/reorder", {"name": "Refunds", "side": "income", "by": -1})
    assert moved_inc.status_code == 200
    assert moved_inc.json() == {"rows": 0, "errors": []}

    moved_xfer = _post(
        site, "categories/reorder", {"name": "IBKR top-up", "side": "transfer", "by": -1}
    )
    assert moved_xfer.status_code == 200
    assert moved_xfer.json() == {"rows": 0, "errors": []}

    leaves_by_heading = {
        g["heading"]: g["names"]
        for g in site.client.get("/api/transactions").json()["choices"]["leaves"]
    }
    assert leaves_by_heading["Home"][:2] == ["Utilities", "Rent"]
    assert leaves_by_heading["Income"].index("Refunds") < leaves_by_heading["Income"].index(
        "Cashback"
    )
    assert leaves_by_heading["Transfer"][:2] == ["IBKR top-up", "Revolut top-up"]

    # Validation errors return 400.
    for path, bad in (
        ("categories/groups/reorder", {"name": 123, "by": -1}),
        ("categories/groups/reorder", {"name": "Home", "by": 0}),
        ("categories/groups/reorder", {"name": "Home", "by": 2}),
        ("categories/groups/reorder", {"name": "Home", "by": True}),
        ("categories/groups/reorder", {"name": "Home", "by": "-1"}),
        ("categories/reorder", {"name": 123, "side": "expenses", "by": -1}),
        ("categories/reorder", {"name": "Rent", "side": 123, "by": -1}),
        ("categories/reorder", {"name": "Rent", "side": "other", "by": -1}),
        ("categories/reorder", {"name": "Rent", "side": "expenses", "by": False}),
        ("categories/reorder", {"name": "Rent", "side": "expenses", "by": 0}),
    ):
        assert _post(site, path, bad).status_code == 400, (path, bad)

    # Boundary, built-in, and unknown refusals return 409.
    for path, refused in (
        ("categories/groups/reorder", {"name": "Food", "by": -1}),
        ("categories/groups/reorder", {"name": "Banking", "by": -1}),
        ("categories/groups/reorder", {"name": "Missing", "by": 1}),
        ("categories/reorder", {"name": "Utilities", "side": "expenses", "by": -1}),
        ("categories/reorder", {"name": "Fees", "side": "expenses", "by": 1}),
        ("categories/reorder", {"name": "Salary", "side": "income", "by": 1}),
        ("categories/reorder", {"name": "Groceries", "side": "income", "by": 1}),
    ):
        assert _post(site, path, refused).status_code == 409, (path, refused)

    # CSRF, read_only -> 403; unconfigured rules -> 404.
    assert (
        site.client.post(
            "/api/settings/categories/groups/reorder", json={"name": "Home", "by": -1}
        ).status_code
        == 403
    )
    assert (
        site.client.post(
            "/api/settings/categories/reorder",
            json={"name": "Rent", "side": "expenses", "by": -1},
        ).status_code
        == 403
    )
    ro = _app(site, read_only=True)
    assert (
        _post(site, "categories/groups/reorder", {"name": "Home", "by": -1}, ro).status_code == 403
    )
    assert (
        _post(
            site, "categories/reorder", {"name": "Rent", "side": "expenses", "by": -1}, ro
        ).status_code
        == 403
    )
    assert (
        _post(site, "categories/groups/reorder", {"name": "Home", "by": -1}, site.app()).status_code
        == 404
    )
    assert (
        _post(
            site, "categories/reorder", {"name": "Rent", "side": "expenses", "by": -1}, site.app()
        ).status_code
        == 404
    )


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
    assert cats_json["system_groups"] == [
        categories.LABELS_IT[categories.GROUP_BANKING],
        categories.LABELS_IT[categories.GROUP_INVESTMENTS],
    ]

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
        "editable": False,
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
            "securities_show_options": True,
            "investments_compare": [],
            "asset_palette": "classic",
            "asset_colors": {},
            "onboarding_completed": False,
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
            "securities_show_options": True,
            "investments_compare": [],
            "asset_palette": "classic",
            "asset_colors": {},
            "onboarding_completed": False,
            "editable": True,
        },
        "errors": [],
    }

    second = client.post(
        "/api/settings/preferences",
        json={
            "cashflow_salary_metrics": False,
            "securities_show_options": False,
            "investments_compare": ["SP500", "vti", "sp500"],
            "asset_palette": "mineral",
            "asset_colors": {"ETFs": 3, "Cash": 1},
            "onboarding_completed": True,
        },
        headers={"x-token": token},
    )
    assert second.status_code == 200
    expected_ui = {
        "currency_display": "code",
        "top_bar_selectors": True,
        "cashflow_salary_metrics": False,
        "securities_show_options": False,
        "investments_compare": ["sp500", "VTI"],
        "asset_palette": "mineral",
        "asset_colors": {"ETFs": 3},
        "onboarding_completed": True,
        "editable": True,
    }
    assert second.json() == {"ui": expected_ui, "errors": []}
    bad_onboarding = client.post(
        "/api/settings/preferences",
        json={"onboarding_completed": "yes"},
        headers={"x-token": token},
    )
    assert bad_onboarding.status_code == 400
    assert client.get("/api/settings/preferences").json()["ui"] == expected_ui
    assert client.get("/api/session").json()["ui"] == expected_ui
    raw = cfg.read_text(encoding="utf-8")
    assert raw.startswith("# user config\n")
    assert yaml.safe_load(raw)["ui"] == {
        "currency_display": "code",
        "top_bar_selectors": True,
        "cashflow_salary_metrics": False,
        "securities_show_options": False,
        "investments_compare": ["sp500", "VTI"],
        "asset_palette": "mineral",
        "asset_colors": {"ETFs": 3},
        "onboarding_completed": True,
    }

    # Resetting asset_colors to {} clears overrides while keeping the chosen palette.
    cleared = client.post(
        "/api/settings/preferences",
        json={"asset_colors": {}},
        headers={"x-token": token},
    )
    assert cleared.status_code == 200
    assert cleared.json()["ui"]["asset_palette"] == "mineral"
    assert cleared.json()["ui"]["asset_colors"] == {}
    assert "asset_colors" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))["ui"]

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
        {"securities_show_options": "false"},
        {"investments_compare": "sp500"},
        {"investments_compare": [""]},
        {"asset_palette": "neon"},
        {"asset_palette": 1},
        {"asset_colors": "ETFs"},
        {"asset_colors": {"Card": 1}},
        {"asset_colors": {"ETFs": 9}},
        {"asset_colors": {"ETFs": True}},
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


def test_settings_currencies_update_live_reload_and_guards(site: Site) -> None:
    cfg = site.folder / "scrooge.yaml"
    cfg.write_text(
        f"# currency config\ndatabase: {site.database}\ncurrency: EUR\ncurrencies: [EUR, CHF]\n",
        encoding="utf-8",
    )
    client = _app(site, currency="EUR", currencies=("EUR", "CHF"), config_path=cfg)
    token = client.get("/api/session").json()["token"]

    assert client.get("/api/settings/currencies").json()["editable"] is True

    # Update default currency and reorder/expand month-end table currencies.
    updated = client.post(
        "/api/settings/currencies",
        json={"currency": "chf", "table_currencies": ["USD", "CHF", "EUR", "USD"]},
        headers={"x-token": token},
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "currency": "CHF",
        "currencies": list(networth.CURRENCIES),
        "table_currencies": ["USD", "CHF", "EUR"],
        "editable": True,
        "errors": [],
    }

    # In-memory state, /api/session, and /api/networth/months reflect changes immediately.
    session = client.get("/api/session").json()
    assert session["currency"] == "CHF"
    assert session["table_currencies"] == ["USD", "CHF", "EUR"]
    assert client.get("/api/networth/months").json()["currencies"] == ["USD", "CHF", "EUR"]

    text = cfg.read_text(encoding="utf-8")
    assert text.startswith("# currency config\n")
    loaded = yaml.safe_load(text)
    assert loaded["currency"] == "CHF"
    assert loaded["currencies"] == ["USD", "CHF", "EUR"]

    # Validation errors return 400 without modifying scrooge.yaml.
    before_bytes = cfg.read_bytes()
    bad_payloads: tuple[dict[str, object], ...] = (
        {},
        {"other": "CHF"},
        {"currency": "BTC"},
        {"currency": 123},
        {"table_currencies": []},
        {"table_currencies": ["BTC"]},
        {"table_currencies": "CHF"},
    )
    for bad in bad_payloads:
        refused = client.post("/api/settings/currencies", json=bad, headers={"x-token": token})
        assert refused.status_code == 400, bad
        assert refused.json()["errors"]
    assert (
        client.post(
            "/api/settings/currencies",
            content="not json",
            headers={"x-token": token, "content-type": "application/json"},
        ).status_code
        == 400
    )
    assert cfg.read_bytes() == before_bytes

    # CSRF check returns 403.
    assert client.post("/api/settings/currencies", json={"currency": "EUR"}).status_code == 403

    # Broken YAML returns 409.
    cfg.write_text("currencies: [\n", encoding="utf-8")
    assert (
        client.post(
            "/api/settings/currencies", json={"currency": "EUR"}, headers={"x-token": token}
        ).status_code
        == 409
    )

    # Without config_path, POST returns 404.
    no_cfg = _app(site, config_path=None)
    no_cfg_token = no_cfg.get("/api/session").json()["token"]
    assert (
        no_cfg.post(
            "/api/settings/currencies", json={"currency": "CHF"}, headers={"x-token": no_cfg_token}
        ).status_code
        == 404
    )


def _write_people_config(site: Site) -> Path:
    cfg = site.folder / "scrooge.yaml"
    cfg.write_text(
        f"database: {site.database}\n"
        f"owner: {OWNER}\n"
        "owners:\n"
        f"  {OWNER}: {{match: ['LUKAS MEIER']}}\n"
        f"  {PARTNER}: {{match: ['ANNA MEIER']}}\n",
        encoding="utf-8",
    )
    return cfg


def test_settings_people_crud_and_pattern_test(site: Site) -> None:
    cfg = _write_people_config(site)
    client = _app(site, config_path=cfg, default_owner=OWNER)
    token = client.get("/api/session").json()["token"]

    initial = client.get("/api/settings/people").json()
    assert initial["default_owner"] == OWNER
    assert initial["editable"] is True
    assert [p["name"] for p in initial["people"]] == [OWNER, PARTNER]
    assert all(p["configured"] is True for p in initial["people"])

    # Add a new person and verify live reload on /api/session (typing) and /api/settings/people.
    added = client.post(
        "/api/settings/people/add",
        json={"name": "Clara", "patterns": ["CLARA MEIER", "CH930076"]},
        headers={"x-token": token},
    )
    assert added.status_code == 200
    assert added.json() == {"name": "Clara", "patterns": ["CLARA MEIER", "CH930076"], "errors": []}
    assert "Clara" in client.get("/api/session").json()["typing"]

    # Case-insensitive duplicate returns 409; invalid name or regex returns 400.
    assert (
        client.post(
            "/api/settings/people/add",
            json={"name": "clara", "patterns": []},
            headers={"x-token": token},
        ).status_code
        == 409
    )
    for bad_add in (
        {"name": "", "patterns": []},
        {"name": "bad/name", "patterns": []},
        {"name": "Marco", "patterns": ["("]},
        {"name": "Marco", "patterns": [""]},
    ):
        assert (
            client.post(
                "/api/settings/people/add", json=bad_add, headers={"x-token": token}
            ).status_code
            == 400
        )

    # Update patterns for Clara.
    updated = client.post(
        "/api/settings/people/update",
        json={"name": "Clara", "patterns": ["(?m)^CLARA$", "CLARA MEIER"]},
        headers={"x-token": token},
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "name": "Clara",
        "patterns": ["(?m)^CLARA$", "CLARA MEIER"],
        "errors": [],
    }
    assert (
        client.post(
            "/api/settings/people/update",
            json={"name": "Clara"},
            headers={"x-token": token},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/settings/people/update",
            json={"name": "Ghost", "patterns": ["GHOST"]},
            headers={"x-token": token},
        ).status_code
        == 409
    )

    # Pattern testing checks committed rows and optional sample text, requires X-Token.
    assert client.get("/api/settings/people/test", params={"match": "ANNA"}).status_code == 403
    tested = client.get(
        "/api/settings/people/test",
        params={"match": "ANNA MEIER", "sample": "Transfer to Anna Meier"},
        headers={"x-token": token},
    )
    assert tested.status_code == 200
    body = tested.json()
    assert body["count"] == 1
    assert len(body["rows"]) == 1
    assert body["sample_matched"] is True
    assert body["errors"] == []

    no_match = client.get(
        "/api/settings/people/test",
        params={"match": "ANNA MEIER", "sample": "Grocery store"},
        headers={"x-token": token},
    ).json()
    assert no_match["sample_matched"] is False

    bad_rx = client.get(
        "/api/settings/people/test",
        params={"match": "("},
        headers={"x-token": token},
    )
    assert bad_rx.status_code == 400
    assert bad_rx.json()["errors"]


def test_settings_people_default_owner_and_remove_safeguards(site: Site) -> None:
    cfg = _write_people_config(site)
    client = _app(site, config_path=cfg, default_owner=OWNER)
    token = client.get("/api/session").json()["token"]

    assert (
        client.post(
            "/api/settings/people/add",
            json={"name": "Clara", "patterns": ["CLARA MEIER"]},
            headers={"x-token": token},
        ).status_code
        == 200
    )

    # Switch default owner to Clara and verify /api/session and /api/import default to Clara.
    switched = client.post(
        "/api/settings/people/default",
        json={"owner": "Clara"},
        headers={"x-token": token},
    )
    assert switched.status_code == 200
    assert switched.json() == {"default_owner": "Clara", "errors": []}
    assert client.get("/api/session").json()["default_owner"] == "Clara"
    assert client.get("/api/import").json()["owner"] == "Clara"

    # Cannot remove current default owner while other owners remain (409).
    refused_default = client.post(
        "/api/settings/people/remove",
        json={"name": "Clara"},
        headers={"x-token": token},
    )
    assert refused_default.status_code == 409
    assert "default owner" in refused_default.json()["errors"][0].lower()

    # Cannot remove owner with committed statements (409).
    refused_committed = client.post(
        "/api/settings/people/remove",
        json={"name": OWNER},
        headers={"x-token": token},
    )
    assert refused_committed.status_code == 409
    assert "committed" in refused_committed.json()["errors"][0].lower()

    # Cannot remove owner with a typed account (409).
    conn = db.connect(site.database)
    staging.type_balance(
        conn,
        owner=PARTNER,
        account="Cashbox",
        day=date(2026, 8, 31),
        amount=Decimal(100),
        currency="CHF",
    )
    conn.close()
    refused_account = client.post(
        "/api/settings/people/remove",
        json={"name": PARTNER},
        headers={"x-token": token},
    )
    assert refused_account.status_code == 409
    assert "account" in refused_account.json()["errors"][0].lower()

    # Switch default owner back to OWNER, then remove Clara cleanly.
    assert (
        client.post(
            "/api/settings/people/default",
            json={"owner": OWNER},
            headers={"x-token": token},
        ).status_code
        == 200
    )
    removed = client.post(
        "/api/settings/people/remove",
        json={"name": "Clara"},
        headers={"x-token": token},
    )
    assert removed.status_code == 200
    assert removed.json() == {"name": "Clara", "default_owner": OWNER, "errors": []}
    assert "Clara" not in client.get("/api/session").json()["typing"]
    assert "Clara" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))["owners"]

    # When state.rules is None but config_path is set, GET /api/settings/people still reads owners.
    no_rules = site.app(config_path=cfg, default_owner=OWNER)
    listed = no_rules.get("/api/settings/people").json()
    assert [p["name"] for p in listed["people"]] == [OWNER, PARTNER]
    assert listed["people"][0]["patterns"] == ["LUKAS MEIER"]


def test_settings_categories_unmatched_update_and_clear(site: Site) -> None:
    cfg = site.folder / "scrooge.yaml"
    cfg.write_text(
        f"# categories\ndatabase: {site.database}\nunmatched: Uncategorized\n",
        encoding="utf-8",
    )
    setup = dataclasses.replace(site.setup, unmatched=categories.UNSORTED)
    rules = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    client = site.app(imports=setup, rules=rules, config_path=cfg)
    token = client.get("/api/session").json()["token"]

    initial = client.get("/api/settings/categories").json()
    assert initial["unmatched"] == categories.label(categories.UNSORTED)
    assert initial["unmatched_editable"] is True

    # Set to custom category "Prestiti", verify it becomes protected from rename/remove.
    set_custom = client.post(
        "/api/settings/categories/unmatched",
        json={"unmatched": "Prestiti"},
        headers={"x-token": token},
    )
    assert set_custom.status_code == 200
    assert set_custom.json() == {"unmatched": "Prestiti", "errors": []}
    assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["unmatched"] == "Prestiti"
    assert client.get("/api/attention").json()["unmatched"] == "Prestiti"
    assert (
        client.post(
            "/api/settings/categories/rename",
            json={"name": "Prestiti", "to": "Loans"},
            headers={"x-token": token},
        ).status_code
        == 409
    )

    # Italian UI label resolves to canonical English in scrooge.yaml and localized label in JSON.
    lang_res = client.post("/api/language", json={"language": "it"}, headers={"x-token": token})
    assert lang_res.status_code == 200
    set_it = client.post(
        "/api/settings/categories/unmatched",
        json={"unmatched": categories.LABELS_IT[categories.UNSORTED]},
        headers={"x-token": token},
    )
    assert set_it.status_code == 200
    assert set_it.json() == {
        "unmatched": categories.LABELS_IT[categories.UNSORTED],
        "errors": [],
    }
    assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["unmatched"] == "Uncategorized"

    # Unknown category or invalid types return 400.
    for bad in ({}, {"unmatched": "NoSuchCategory"}, {"unmatched": 42}):
        assert (
            client.post(
                "/api/settings/categories/unmatched", json=bad, headers={"x-token": token}
            ).status_code
            == 400
        )

    # Clear unmatched to null: removes key from scrooge.yaml and updates live state + attention.
    cleared = client.post(
        "/api/settings/categories/unmatched",
        json={"unmatched": None},
        headers={"x-token": token},
    )
    assert cleared.status_code == 200
    assert cleared.json() == {"unmatched": None, "errors": []}
    assert "unmatched" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert client.get("/api/settings/categories").json()["unmatched"] is None
    assert client.get("/api/attention").json()["unmatched"] is None

    # Clearing unmatched unblocks renaming "Prestiti".
    assert (
        client.post(
            "/api/settings/categories/rename",
            json={"name": "Prestiti", "to": "Loans"},
            headers={"x-token": token},
        ).status_code
        == 200
    )


def test_settings_accounts_labels_and_frozen_live_updates(site: Site) -> None:
    cfg = site.folder / "scrooge.yaml"
    cfg.write_text(
        f"# accounts\ndatabase: {site.database}\nowner: {OWNER}\n"
        f"owners:\n  {OWNER}: {{match: ['LUKAS MEIER']}}\n"
        f"  {PARTNER}: {{match: ['ANNA MEIER']}}\n",
        encoding="utf-8",
    )
    setup = dataclasses.replace(site.setup, labels={"U1000": "IBKR Main"})
    rules = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    client = site.app(imports=setup, rules=rules, config_path=cfg, default_owner=OWNER)
    token = client.get("/api/session").json()["token"]

    initial = client.get("/api/settings/accounts").json()
    assert initial["editable"] is True
    assert initial["labels"] == [{"account_id": "U1000", "label": "IBKR Main"}]
    assert initial["frozen"] == []
    assert initial["frozen_notes"] == []
    assert any(a["owner"] == OWNER and a["name"] == "Migros" for a in initial["accounts"])
    assert initial["owners"] == [OWNER, PARTNER]
    # Sensitive config keys and filesystem paths are never exposed.
    raw_text = str(initial)
    assert str(site.database) not in raw_text
    assert str(cfg) not in raw_text

    # Update account labels and verify both YAML and live state.imports.labels sync immediately.
    saved_labels = client.post(
        "/api/settings/accounts/labels",
        json={
            "labels": [
                {"account_id": " U7654321 ", "label": " IBKR 2 "},
                {"account_id": "CH930076", "label": "Savings"},
            ]
        },
        headers={"x-token": token},
    )
    assert saved_labels.status_code == 200
    assert saved_labels.json() == {
        "labels": [
            {"account_id": "U7654321", "label": "IBKR 2"},
            {"account_id": "CH930076", "label": "Savings"},
        ],
        "errors": [],
    }
    assert client.app.state.imports.labels == {"U7654321": "IBKR 2", "CH930076": "Savings"}  # type: ignore[attr-defined]  # Starlette app state
    assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["account_labels"] == {
        "U7654321": "IBKR 2",
        "CH930076": "Savings",
    }

    # Invalid account label payloads return 400; missing token returns 403.
    assert client.post("/api/settings/accounts/labels", json={"labels": []}).status_code == 403
    for bad_labels in (
        {},
        {"labels": "bad"},
        {"labels": [{"account_id": "U1"}]},
        {"labels": [{"account_id": " ", "label": "A"}]},
        {"labels": [{"account_id": "U1", "label": "A"}, {"account_id": " U1 ", "label": "B"}]},
    ):
        assert (
            client.post(
                "/api/settings/accounts/labels", json=bad_labels, headers={"x-token": token}
            ).status_code
            == 400
        )

    # Clear account labels removes key from scrooge.yaml.
    cleared_labels = client.post(
        "/api/settings/accounts/labels",
        json={"labels": []},
        headers={"x-token": token},
    )
    assert cleared_labels.status_code == 200
    assert "account_labels" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))

    # Freezing Lukas's Migros account immediately updates Liquidity on overview & networth.
    before_overview = client.get("/api/overview", params={"currency": "CHF"}).json()["overview"]
    before_liquidity = {
        part["name"]: Decimal(part["value"]) for part in before_overview["liquidity"]
    }
    assert before_liquidity.get("Frozen", Decimal(0)) == Decimal(0)
    assert before_liquidity["Liquid"] != Decimal(0)

    frozen_res = client.post(
        "/api/settings/accounts/frozen",
        json={
            "frozen": [
                {"account": "Migros", "owner": OWNER},
                {"account": "Unknown Deposit", "owner": None},
            ]
        },
        headers={"x-token": token},
    )
    assert frozen_res.status_code == 200
    frozen_body = frozen_res.json()
    assert frozen_body["frozen"] == [
        {"account": "Migros", "owner": OWNER},
        {"account": "Unknown Deposit", "owner": None},
    ]
    assert any("Unknown Deposit" in note for note in frozen_body["frozen_notes"])

    after_overview = client.get("/api/overview", params={"currency": "CHF"}).json()["overview"]
    after_liquidity = {part["name"]: Decimal(part["value"]) for part in after_overview["liquidity"]}
    assert after_liquidity["Frozen"] == before_liquidity["Liquid"]
    assert after_liquidity.get("Liquid", Decimal(0)) == Decimal(0)

    nw_liquidity = client.get("/api/networth", params={"currency": "CHF", "by": "liquidity"}).json()
    assert any(part["name"] == "Frozen" for part in nw_liquidity["series"]["parts"])

    # Invalid frozen payloads return 400.
    for bad_frozen in (
        {},
        {"frozen": "Migros"},
        {"frozen": [{"owner": OWNER}]},
        {"frozen": [{"account": "", "owner": None}]},
        {"frozen": [{"account": "Migros", "owner": 123}]},
        {"frozen": [{"account": "Migros", "extra": True}]},
    ):
        assert (
            client.post(
                "/api/settings/accounts/frozen", json=bad_frozen, headers={"x-token": token}
            ).status_code
            == 400
        )

    # Clearing frozen removes the key and restores Liquidity on /api/overview.
    assert (
        client.post(
            "/api/settings/accounts/frozen", json={"frozen": []}, headers={"x-token": token}
        ).status_code
        == 200
    )
    assert "frozen" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))
    restored = client.get("/api/overview", params={"currency": "CHF"}).json()["overview"]
    restored_frozen = {part["name"]: Decimal(part["value"]) for part in restored["liquidity"]}
    assert restored_frozen.get("Frozen", Decimal(0)) == Decimal(0)


def test_settings_benchmarks_crud_empty_reset_and_live_baselines(site: Site) -> None:
    cfg = site.folder / "scrooge.yaml"
    cfg.write_text(f"# benchmarks\ndatabase: {site.database}\n", encoding="utf-8")
    client = site.app(config_path=cfg, benchmarks=benchmark.DEFAULT)
    token = client.get("/api/session").json()["token"]

    initial = client.get("/api/settings/benchmarks").json()
    assert initial["benchmarks"] == list(benchmark.DEFAULT)
    assert initial["defaults"] == list(benchmark.DEFAULT)
    assert initial["configured"] is False
    assert initial["editable"] is True
    assert initial["presets"]

    # Add custom tickers (reordered) and verify /api/performance available_baselines updates live.
    updated = client.post(
        "/api/settings/benchmarks",
        json={"benchmarks": ["^gspc", "vwrl.l", "VT"]},
        headers={"x-token": token},
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "benchmarks": ["^GSPC", "VWRL.L", "VT"],
        "configured": True,
        "errors": [],
    }
    perf_keys = [
        spec["key"]
        for spec in client.get("/api/performance", params={"currency": "CHF"}).json()[
            "performance"
        ]["available_baselines"]
    ]
    assert "^GSPC" in perf_keys
    assert "VWRL.L" in perf_keys
    port_keys = [
        spec["key"]
        for spec in client.get("/api/portfolio-performance", params={"currency": "CHF"}).json()[
            "performance"
        ]["available_baselines"]
    ]
    assert "^GSPC" in port_keys

    # Empty list writes `benchmarks: []` explicitly.
    emptied = client.post(
        "/api/settings/benchmarks",
        json={"benchmarks": []},
        headers={"x-token": token},
    )
    assert emptied.status_code == 200
    assert emptied.json() == {"benchmarks": [], "configured": True, "errors": []}
    assert "benchmarks: []" in cfg.read_text(encoding="utf-8")
    assert client.get("/api/settings/benchmarks").json()["configured"] is True

    # Reset removes key and restores benchmark.DEFAULT.
    reset = client.post(
        "/api/settings/benchmarks",
        json={"reset": True},
        headers={"x-token": token},
    )
    assert reset.status_code == 200
    assert reset.json() == {
        "benchmarks": list(benchmark.DEFAULT),
        "configured": False,
        "errors": [],
    }
    assert "benchmarks" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))

    # Validation checks (400 / 403 / 404).
    assert client.post("/api/settings/benchmarks", json={"reset": True}).status_code == 403
    for bad in (
        {},
        {"unknown": 1},
        {"reset": "yes"},
        {"reset": True, "benchmarks": ["VT"]},
        {"reset": False},
        {"benchmarks": "VT"},
        {"benchmarks": ["BAD TICKER"]},
        {"benchmarks": [""]},
    ):
        assert (
            client.post(
                "/api/settings/benchmarks", json=bad, headers={"x-token": token}
            ).status_code
            == 400
        )

    no_cfg = _app(site, config_path=None)
    no_cfg_token = no_cfg.get("/api/session").json()["token"]
    assert (
        no_cfg.post(
            "/api/settings/benchmarks",
            json={"benchmarks": ["VT"]},
            headers={"x-token": no_cfg_token},
        ).status_code
        == 404
    )


def test_settings_instruments_crud_validation_and_live_reload(site: Site) -> None:
    instruments_file = site.folder / "instruments.yaml"
    instruments_file.write_text("# My instruments\ninstruments: {}\n", encoding="utf-8")
    setup = dataclasses.replace(site.setup, instruments=instruments_file)
    client = site.app(imports=setup)
    token = client.get("/api/session").json()["token"]

    initial = client.get("/api/settings/instruments").json()
    assert initial["entries"] == []
    assert initial["costs"] == []
    assert initial["tabs"] == ["ETFs", "Stocks", "Bonds"]
    assert initial["editable"] is True
    assert str(instruments_file) not in str(initial)

    # Add an instrument entry (ETF with Yahoo price symbol) and a T-bill with maturity date.
    added = client.post(
        "/api/settings/instruments/save",
        json={"symbol": "WIDG", "tab": "ETFs", "price_symbol": "WIDG.DE"},
        headers={"x-token": token},
    )
    assert added.status_code == 200
    assert added.json()["entry"] == {
        "symbol": "WIDG",
        "tab": "ETFs",
        "ticker": None,
        "maturity": None,
        "price_symbol": "WIDG.DE",
        "unpriced": False,
    }
    added_unpriced = client.post(
        "/api/settings/instruments/save",
        json={"symbol": "ACME.RTS", "unpriced": True},
        headers={"x-token": token},
    )
    assert added_unpriced.status_code == 200
    assert added_unpriced.json()["entry"] == {
        "symbol": "ACME.RTS",
        "tab": None,
        "ticker": None,
        "maturity": None,
        "price_symbol": None,
        "unpriced": True,
    }
    # Toggle unpriced off while adding tab.
    toggled = client.post(
        "/api/settings/instruments/save",
        json={
            "symbol": "ACME.RTS",
            "previous_symbol": "ACME.RTS",
            "tab": "Stocks",
            "unpriced": False,
        },
        headers={"x-token": token},
    )
    assert toggled.status_code == 200
    assert toggled.json()["entry"]["unpriced"] is False
    # Clean up ACME.RTS so remaining assertions below match the original list.
    assert (
        client.post(
            "/api/settings/instruments/remove",
            json={"symbol": "ACME.RTS"},
            headers={"x-token": token},
        ).status_code
        == 200
    )
    added_bill = client.post(
        "/api/settings/instruments/save",
        json={"symbol": "912797ZZ1", "tab": "Bonds", "maturity": "2026-12-24"},
        headers={"x-token": token},
    )
    assert added_bill.status_code == 200
    assert "# My instruments\n" in instruments_file.read_text(encoding="utf-8")
    loaded = classification.load_instruments(instruments_file)
    assert loaded["912797ZZ1"].maturity == date(2026, 12, 24)
    assert loaded["WIDG"].price_symbol == "WIDG.DE"

    # Edit & rename an existing entry.
    edited = client.post(
        "/api/settings/instruments/save",
        json={
            "symbol": "WIDG2",
            "previous_symbol": "WIDG",
            "tab": "Stocks",
            "ticker": "WDG",
            "price_symbol": "WIDG.SW",
        },
        headers={"x-token": token},
    )
    assert edited.status_code == 200
    assert [e["symbol"] for e in edited.json()["entries"]] == ["WIDG2", "912797ZZ1"]

    # Duplicate add -> 409; missing previous_symbol -> 409; validation errors -> 400.
    assert (
        client.post(
            "/api/settings/instruments/save",
            json={"symbol": "WIDG2", "tab": "Stocks"},
            headers={"x-token": token},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/settings/instruments/save",
            json={"symbol": "NEW", "previous_symbol": "GHOST", "tab": "Stocks"},
            headers={"x-token": token},
        ).status_code
        == 409
    )
    for bad in (
        {},
        {"symbol": ""},
        {"symbol": "ACME"},  # no metadata fields set
        {"symbol": "ACME", "unpriced": False},  # no metadata fields set
        {"symbol": "ACME", "unpriced": "yes"},
        {"symbol": "ACME", "unpriced": 1},
        {"symbol": "ACME", "unpriced": None},
        {"symbol": "ACME", "price_symbol": "ACME.DE", "unpriced": True},
        {"symbol": "ACME", "tab": "Crypto"},
        {"symbol": "ACME", "maturity": "not-a-date"},
        {"symbol": "ACME", "price_symbol": "BAD SYM"},
        {"symbol": "ACME", "tab": "Stocks", "extra": 1},
    ):
        assert (
            client.post(
                "/api/settings/instruments/save", json=bad, headers={"x-token": token}
            ).status_code
            == 400
        )

    # Remove entry and verify 409 when removing absent symbol, 400 on bad payload.
    removed = client.post(
        "/api/settings/instruments/remove",
        json={"symbol": "WIDG2"},
        headers={"x-token": token},
    )
    assert removed.status_code == 200
    assert [e["symbol"] for e in removed.json()["entries"]] == ["912797ZZ1"]
    assert (
        client.post(
            "/api/settings/instruments/remove",
            json={"symbol": "WIDG2"},
            headers={"x-token": token},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/settings/instruments/remove",
            json={"extra": "x"},
            headers={"x-token": token},
        ).status_code
        == 400
    )

    # Without instruments_path, POST returns 404 while GET still lists DB manual cost bases.
    conn = db.connect(site.database)
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Typed Broker",
        day=date(2026, 8, 31),
        holding=TypedHolding("WIDG2", Decimal(5), "USD", "Stocks"),
    )
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Typed Broker",
        symbol="WIDG2",
        currency="USD",
        amount="320",
        day=date(2025, 1, 10),
        note="opening",
        now=BUILT,
    )
    conn.close()

    with_costs = client.get("/api/settings/instruments").json()["costs"]
    assert with_costs == [
        {
            "owner": OWNER,
            "account": "Typed Broker",
            "symbol": "WIDG2",
            "name": "",
            "ticker": None,
            "kind": "stock",
            "currency": "USD",
            "cost": "320",
            "date": "2025-01-10",
            "note": "opening",
            "status": "held",
            "quantity": "5",
            "scope": "position",
            "opening_quantity": None,
            "has_trades": False,
        }
    ]

    no_inst = site.app()
    assert no_inst.get("/api/settings/instruments").json()["costs"] == with_costs
    no_inst_token = no_inst.get("/api/session").json()["token"]
    assert (
        no_inst.post(
            "/api/settings/instruments/save",
            json={"symbol": "ACME", "tab": "Stocks"},
            headers={"x-token": no_inst_token},
        ).status_code
        == 404
    )


def test_settings_api_edge_cases_and_fallbacks(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    # _sync_people with rules=None and imports=None, plus _configured_people / _benchmarks /
    # _configured_account_labels / _instruments error fallbacks.
    bare = site.app(config_path=None, benchmarks=benchmark.DEFAULT)
    assert bare.get("/api/settings/accounts").json()["labels"] == []
    assert bare.get("/api/settings/benchmarks").json()["configured"] is False
    assert bare.get("/api/settings/instruments").json()["entries"] == []

    # Account labels from state.account_labels when imports is None.
    with_labels = site.app()
    with_labels.app.state.account_labels = {"Migros": "Migros Bank"}  # type: ignore[attr-defined]  # Starlette TestClient exposes app.state
    assert with_labels.get("/api/settings/accounts").json()["labels"] == [
        {"account_id": "Migros", "label": "Migros Bank"}
    ]

    # Corrupted scrooge.yaml / instruments.yaml surface errors on GET endpoints.
    cfg = site.folder / "scrooge.yaml"
    cfg.write_text("owners: [\n", encoding="utf-8")
    broken_cfg = site.app(config_path=cfg)
    assert broken_cfg.get("/api/settings/people").json()["errors"]
    assert broken_cfg.get("/api/settings/accounts").json()["errors"]
    assert broken_cfg.get("/api/settings/benchmarks").json()["errors"]
    _write_people_config(site)

    inst_file = site.folder / "instruments.yaml"
    inst_file.write_text("instruments: [\n", encoding="utf-8")
    broken_inst = site.app(imports=dataclasses.replace(site.setup, instruments=inst_file))
    assert broken_inst.get("/api/settings/instruments").json()["errors"]

    # _test_person_pattern timeout notices when tried/sample are incomplete.
    monkeypatch.setattr(
        settings,
        "try_counterparty_pattern",
        lambda *_a, **_kw: settings.CounterpartyTest(
            tried=settings.Tried(count=0, rows=[], tried=1, complete=False),
            sample_matched=None,
            sample_complete=False,
        ),
    )
    timeout_res = site.client.get(
        "/api/settings/people/test",
        params={"match": "KONSUM", "sample": "KONSUM"},
        headers={"x-token": site.token},
    )
    assert timeout_res.status_code == 200
    assert len(timeout_res.json()["errors"]) == 2

    # Validation errors on default-owner, update-person, remove-person, account-labels, frozen,
    # and instrument removal.
    cfg_client = _app(site, config_path=cfg)
    cfg_token = cfg_client.get("/api/session").json()["token"]
    assert _post(site, "people/default", {"owner": ""}, client=cfg_client).status_code == 400
    assert (
        cfg_client.post(
            "/api/settings/people/default",
            json={"owner": ""},
            headers={"x-token": cfg_token},
        ).status_code
        == 400
    )
    assert (
        cfg_client.post(
            "/api/settings/people/update",
            json={"name": OWNER, "patterns": ["[bad"]},
            headers={"x-token": cfg_token},
        ).status_code
        == 400
    )
    assert (
        cfg_client.post(
            "/api/settings/people/remove",
            json={"name": ""},
            headers={"x-token": cfg_token},
        ).status_code
        == 400
    )
    assert (
        cfg_client.post(
            "/api/settings/accounts/frozen",
            json={"frozen": [{"account": 123}]},
            headers={"x-token": cfg_token},
        ).status_code
        == 400
    )

    # Removing a person with staged statements fails with 409.
    monkeypatch.setattr(settings, "owner_usage", lambda _conn, _name: (0, 2, 0))
    staged_err = cfg_client.post(
        "/api/settings/people/remove",
        json={"name": OWNER},
        headers={"x-token": cfg_token},
    )
    assert staged_err.status_code == 409
    assert "staged statements" in staged_err.json()["errors"][0]

    # Mapping payload for account_labels is accepted; updates work when imports is None.
    _check_settings_api_post_fallbacks(site, cfg, cfg_client, cfg_token, inst_file)


def _check_settings_api_post_fallbacks(
    site: Site, cfg: Path, cfg_client: TestClient, cfg_token: str, inst_file: Path
) -> None:
    no_imports = site.app(config_path=cfg, rules=None, imports=None)
    no_imp_token = no_imports.get("/api/session").json()["token"]
    no_imp_hdr = {"x-token": no_imp_token}
    assert (
        no_imports.post(
            "/api/settings/accounts/labels",
            json={"labels": {"Migros": "Migros CHF"}},
            headers=no_imp_hdr,
        ).status_code
        == 200
    )
    assert (
        no_imports.post(
            "/api/settings/people/add",
            json={"name": "Max", "patterns": []},
            headers=no_imp_hdr,
        ).status_code
        == 200
    )
    assert (
        cfg_client.post(
            "/api/settings/categories/unmatched",
            json={"unmatched": None},
            headers={"x-token": cfg_token},
        ).status_code
        == 200
    )
    # Also test _update_unmatched when imports is None.
    only_rules = site.app(
        config_path=cfg,
        rules=webapp.Rules(site.folder / "rules.yaml", PEOPLE),
        imports=None,
    )
    only_rules_token = only_rules.get("/api/session").json()["token"]
    assert (
        only_rules.post(
            "/api/settings/categories/unmatched",
            json={"unmatched": None},
            headers={"x-token": only_rules_token},
        ).status_code
        == 200
    )

    # _update_unmatched with categories_file=None falls back to imports.categories_file.
    no_cat_app = site.app(config_path=cfg, imports=site.setup)
    no_cat_app.app.state.categories_file = None  # type: ignore[attr-defined]  # Starlette TestClient exposes app.state
    no_cat_token = no_cat_app.get("/api/session").json()["token"]
    assert (
        no_cat_app.post(
            "/api/settings/categories/unmatched",
            json={"unmatched": None},
            headers={"x-token": no_cat_token},
        ).status_code
        == 200
    )

    # _change_instruments with invalid JSON body and _remove_instrument with invalid symbol.
    inst_file.write_text("instruments: {}\n", encoding="utf-8")
    inst_client = site.app(imports=dataclasses.replace(site.setup, instruments=inst_file))
    inst_token = inst_client.get("/api/session").json()["token"]
    assert (
        inst_client.post(
            "/api/settings/instruments/save",
            content=b"not json",
            headers={"x-token": inst_token, "content-type": "application/json"},
        ).status_code
        == 400
    )
    assert (
        inst_client.post(
            "/api/settings/instruments/remove",
            json={"symbol": ""},
            headers={"x-token": inst_token},
        ).status_code
        == 400
    )


def test_system_reports_doctor_checks_and_newest_first_verified_backups(folder: Path) -> None:
    site = Site(folder)
    client = _app(site)
    backups_dir = site.database.parent / "backups"
    assert not backups_dir.exists()

    initial = client.get("/api/settings/system")
    assert initial.status_code == 200
    body = initial.json()
    assert not backups_dir.exists()
    assert [item["name"] for item in body["checks"]] == [
        "schema",
        "integrity",
        "rules",
        "originals",
        "prices",
    ]
    assert all(item["ok"] is True for item in body["checks"])
    assert body["backups"] == []
    assert body["retention"] == {
        "daily": backups.DAILY,
        "weekly": backups.WEEKLY,
        "monthly": backups.MONTHLY,
    }
    assert (body["read_only"], body["can_backup"], body["can_download"], body["errors"]) == (
        False,
        True,
        True,
        [],
    )
    assert body["prices"] == {
        "latest_price_date": None,
        "stale": False,
        "missing_count": 0,
        "problems": [],
        "can_fetch": False,
    }

    older_moment = datetime(2026, 10, 10, 8, 15, 0, tzinfo=UTC)
    newer_moment = datetime(2026, 10, 12, 9, 30, 0, tzinfo=UTC)
    older = backups.take(site.database, older_moment)
    newer = backups.take(site.database, newer_moment)
    # Non-backup artifacts in backups/ must be ignored.
    (backups_dir / f".{newer.path.name}.part").write_bytes(b"partial")
    (backups_dir / "scrooge-20261011T000000.db").write_bytes(b"pre-commit")
    (backups_dir / "other-backup-20261011T000000Z.db").write_bytes(b"other-db")

    listed = client.get("/api/settings/system").json()["backups"]
    assert listed == [
        {
            "filename": newer.path.name,
            "created_at": "2026-10-12T09:30:00Z",
            "size_bytes": newer.path.stat().st_size,
        },
        {
            "filename": older.path.name,
            "created_at": "2026-10-10T08:15:00Z",
            "size_bytes": older.path.stat().st_size,
        },
    ]

    # Bare create_app without rules/imports reports rules as not configured without crashing.
    bare = site.app()
    bare_checks = {item["name"]: item for item in bare.get("/api/settings/system").json()["checks"]}
    assert bare_checks["rules"]["said"] == "not configured"
    assert bare_checks["rules"]["ok"] is True

    # App with rules only (no imports) synthesizes setup and checks rules.
    rules_only = site.app(rules=webapp.Rules(site.folder / "rules.yaml", PEOPLE))
    ro_checks = {
        item["name"]: item for item in rules_only.get("/api/settings/system").json()["checks"]
    }
    assert ro_checks["rules"]["ok"] is True
    assert "rule" in ro_checks["rules"]["said"]

    # Broken config_path is surfaced in errors without crashing doctor checks.
    bad_cfg = folder / "broken.yaml"
    bad_cfg.write_text("owners: [\n", encoding="utf-8")
    cfg_body = _app(site, config_path=bad_cfg).get("/api/settings/system").json()
    assert len(cfg_body["errors"]) == 1
    assert "broken.yaml" in cfg_body["errors"][0]


def test_system_surfaces_degraded_doctor_checks(folder: Path) -> None:
    site = Site(folder)
    conn = db.connect(site.database)
    try:
        bought = trade("0", "ACME", "10", date=date(2026, 9, 15), asset_tab="Stocks")
        balance = CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))
        staging.stage(conn, batch(statement("ibkr", [bought], [balance])), CLICKED)
        staging.commit(conn, owner=OWNER, now=CLICKED)
    finally:
        conn.close()
    (folder / "rules.yaml").write_text("rules: [\n", encoding="utf-8")

    client = _app(site)
    checks = {item["name"]: item for item in client.get("/api/settings/system").json()["checks"]}
    assert checks["rules"]["ok"] is False
    assert checks["rules"]["problems"]
    assert checks["originals"]["ok"] is False
    assert checks["originals"]["problems"]
    assert "scrooge keep" in checks["originals"]["advice"]
    assert checks["prices"]["ok"] is False
    assert any("ACME" in problem for problem in checks["prices"]["problems"])
    assert "scrooge prices" in checks["prices"]["advice"]

    # Older schema causes originals & prices to be skipped (ok=False, empty problems).
    conn = db.connect(site.database)
    try:
        latest = db.latest()
        conn.execute(f"DELETE FROM schema_version WHERE version = {latest}")  # noqa: S608  # int version
    finally:
        conn.close()
    older_body = client.get("/api/settings/system").json()
    older = {item["name"]: item for item in older_body["checks"]}
    assert older["schema"]["ok"] is False
    assert older["originals"]["ok"] is False
    assert older["originals"]["problems"] == []
    assert older["originals"]["said"].startswith("not looked at:")
    assert older["prices"]["ok"] is False
    assert older["prices"]["problems"] == []
    assert older_body["prices"] == {
        "latest_price_date": None,
        "stale": False,
        "missing_count": 0,
        "problems": [],
        "can_fetch": False,
    }

    # Unreadable DB returns the database check alongside rules and safe prices fallback.
    site.database.write_text("not a sqlite file" * 20, encoding="utf-8")
    broken_body = client.get("/api/settings/system").json()
    broken_list = broken_body["checks"]
    assert [item["name"] for item in broken_list] == ["database", "rules"]
    assert broken_list[0]["ok"] is False
    assert broken_list[0]["problems"]
    assert broken_body["prices"] == {
        "latest_price_date": None,
        "stale": False,
        "missing_count": 0,
        "problems": [],
        "can_fetch": False,
    }


def test_system_price_freshness_and_on_demand_refresh(folder: Path) -> None:
    site = Site(folder)
    conn = db.connect(site.database)
    try:
        bought_ok = trade(
            "0", "ACME", "10", date=date(2026, 9, 15), asset_tab="Stocks", source_ref="acme"
        )
        bought_bad = trade(
            "0", "BADD", "5", date=date(2026, 9, 15), asset_tab="Stocks", source_ref="badd"
        )
        balance = CashBalance("IBKR USD", "USD", Decimal(0), Decimal(0))
        staging.stage(
            conn,
            batch(statement("ibkr", [bought_ok, bought_bad], [balance])),
            CLICKED,
        )
        staging.commit(conn, owner=OWNER, now=CLICKED)
    finally:
        conn.close()

    fx = {
        rate_symbol(cur, "CHF"): [(date(2026, 9, 15), "0.90"), (date(2026, 10, 11), "0.91")]
        for cur in networth.CURRENCIES
        if cur != "CHF"
    }
    source = FakeSource(
        {"ACME": [(date(2026, 9, 15), "50"), (date(2026, 10, 11), "55")], **fx},
    )
    client = _app(site, price_source=source)
    token = str(client.get("/api/session").json()["token"])

    # Before refresh: stale=True, latest_price_date=None, can_fetch=True, matches doctor._prices.
    before = client.get("/api/settings/system").json()
    before_check = {item["name"]: item for item in before["checks"]}["prices"]
    assert before["prices"]["latest_price_date"] is None
    assert before["prices"]["stale"] is True
    assert before["prices"]["can_fetch"] is True
    assert before["prices"]["problems"] == before_check["problems"]
    assert before["prices"]["missing_count"] == len(before_check["problems"])

    # Read-only copy with price_source still suppresses can_fetch.
    ro_client = _app(site, price_source=source, read_only=True)
    ro_prices = ro_client.get("/api/settings/system").json()["prices"]
    assert ro_prices["stale"] is True
    assert ro_prices["can_fetch"] is False

    # Partial refresh: ACME + FX rates stored, BADD fails cleanly in errors[].
    partial = client.post("/api/prices", json={}, headers={"x-token": token})
    assert partial.status_code == 200
    partial_body = partial.json()
    assert partial_body["closes"] == 2
    assert partial_body["rates"] == len(fx) * 2
    assert len(partial_body["errors"]) == 1
    assert "BADD" in partial_body["errors"][0]

    mid = client.get("/api/settings/system").json()
    assert mid["prices"]["latest_price_date"] == "2026-10-11"
    assert mid["prices"]["stale"] is True
    assert mid["prices"]["missing_count"] == 1
    assert mid["prices"]["problems"] == ["BADD: no close stored"]

    # Provide BADD closes and refresh again -> healthy, up to date, and repeat returns zeros.
    source.closes["BADD"] = [(date(2026, 9, 15), "12"), (date(2026, 10, 11), "14")]
    finished = client.post("/api/prices", json={}, headers={"x-token": token})
    assert finished.status_code == 200
    assert finished.json() == {"closes": 2, "rates": 0, "splits": 0, "dividends": 0, "errors": []}

    after = client.get("/api/settings/system").json()
    after_check = {item["name"]: item for item in after["checks"]}["prices"]
    assert after_check["ok"] is True
    assert after["prices"] == {
        "latest_price_date": "2026-10-11",
        "stale": False,
        "missing_count": 0,
        "problems": [],
        "can_fetch": True,
    }

    already = client.post("/api/prices", json={}, headers={"x-token": token})
    assert already.status_code == 200
    assert already.json() == {"closes": 0, "rates": 0, "splits": 0, "dividends": 0, "errors": []}


def test_system_backup_creates_verifies_prunes_and_handles_errors(folder: Path) -> None:
    site = Site(folder)
    now = [CLICKED]
    app = webapp.create_app(
        site.database,
        clock=lambda: now[0],
        imports=site.setup,
        rules=webapp.Rules(site.folder / "rules.yaml", PEOPLE),
    )
    client = TestClient(app, base_url=SITE)
    token = str(client.get("/api/session").json()["token"])

    # CSRF & origin protection.
    assert client.post("/api/settings/system/backup", json={}).status_code == 403
    assert (
        client.post(
            "/api/settings/system/backup",
            json={},
            headers={"x-token": token, "origin": "https://evil.example"},
        ).status_code
        == 403
    )

    # First verified backup succeeds.
    first = client.post("/api/settings/system/backup", json={}, headers={"x-token": token})
    assert first.status_code == 200
    body = first.json()
    assert body["backup"] == {
        "filename": "scrooge-backup-20261012T093000Z.db",
        "created_at": "2026-10-12T09:30:00Z",
        "size_bytes": (site.database.parent / "backups" / "scrooge-backup-20261012T093000Z.db")
        .stat()
        .st_size,
    }
    assert (body["pruned"], body["damage"], body["errors"]) == (0, [], [])

    # Repeating in the same second returns 409 BackupError cleanly.
    dup = client.post("/api/settings/system/backup", json={}, headers={"x-token": token})
    assert dup.status_code == 409
    assert dup.json()["errors"]
    assert "second already" in dup.json()["errors"][0]

    # Retention pruning when > 7 backups exist on the same day.
    for step in range(1, 9):
        now[0] = CLICKED + timedelta(seconds=step)
        res = client.post("/api/settings/system/backup", json={}, headers={"x-token": token})
        assert res.status_code == 200
    assert res.json()["pruned"] >= 1

    # Damaged database: snapshot kept, damage reported, nothing pruned.
    backups_dir = site.database.parent / "backups"
    extra_old = backups_dir / backups.name(site.database, CLICKED - timedelta(days=400))
    extra_old.write_bytes(b"old")
    conn = db.connect(site.database)
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            "INSERT INTO accounts (owner_id, name, kind, currency) "
            "VALUES (99, 'Orphan', 'broker_securities', NULL)"
        )
    finally:
        conn.close()
    now[0] = CLICKED + timedelta(seconds=30)
    damaged = client.post("/api/settings/system/backup", json={}, headers={"x-token": token})
    assert damaged.status_code == 200
    damaged_body = damaged.json()
    assert damaged_body["pruned"] == 0
    assert damaged_body["damage"] == ["a row of accounts refers to a missing row of owners"]
    assert extra_old.exists()

    # Unreadable database surfaces 409 BackupError cleanly.
    site.database.write_text("corrupt header" * 20, encoding="utf-8")
    now[0] = CLICKED + timedelta(seconds=60)
    failed = client.post("/api/settings/system/backup", json={}, headers={"x-token": token})
    assert failed.status_code == 409
    assert failed.json()["errors"]


def test_system_backup_download_serves_only_verified_backups_and_requires_auth(
    folder: Path,
) -> None:
    site = Site(folder)
    client = _app(site)
    made = backups.take(site.database, CLICKED)
    backups_dir = site.database.parent / "backups"
    (backups_dir / f".{made.path.name}.part").write_bytes(b"partial")
    (backups_dir / "scrooge-20261012T093000.db").write_bytes(b"pre-commit")
    (backups_dir / "other-backup-20261012T093000Z.db").write_bytes(b"other-db")

    ok = client.get(f"/system/backups/{made.path.name}")
    assert ok.status_code == 200
    assert ok.content == made.path.read_bytes()
    assert ok.headers["content-type"] == "application/vnd.sqlite3"
    assert ok.headers["content-disposition"] == f'attachment; filename="{made.path.name}"'

    # Reject unknown, traversal, .part, pre-commit, and other-DB names.
    for bad in (
        "missing.db",
        "../scrooge.db",
        "%2e%2e%2fscrooge.db",
        f".{made.path.name}.part",
        "scrooge-20261012T093000.db",
        "other-backup-20261012T093000Z.db",
    ):
        assert client.get(f"/system/backups/{bad}").status_code == 404, bad

    # Password-protected app redirects unauthenticated requests to /login.
    guarded = webapp.create_app(site.database, password=STORED, names=["scrooge.home"])
    guarded_client = TestClient(guarded, base_url=SITE, follow_redirects=False)
    unauth = guarded_client.get(f"/system/backups/{made.path.name}")
    assert unauth.status_code == 303
    assert unauth.headers["location"].startswith("/login?next=")
    assert sign_in(guarded_client).status_code == 303
    authed = guarded_client.get(f"/system/backups/{made.path.name}")
    assert authed.status_code == 200
    assert authed.content == made.path.read_bytes()


def test_settings_rules_and_pattern_test_allow_configured_but_empty_owner(site: Site) -> None:
    empty_owner = "Elena"
    rules = webapp.Rules(site.folder / "rules.yaml", {**PEOPLE, empty_owner: []})
    setup = dataclasses.replace(site.setup, people={**PEOPLE, empty_owner: []})
    client = site.app(imports=setup, rules=rules)
    token = str(client.get("/api/session").json()["token"])

    listed = client.get("/api/settings/rules", params={"owner": empty_owner})
    assert listed.status_code == 200
    body = listed.json()
    assert body["errors"] == []
    assert empty_owner in body["people"]
    assert body["rules"]
    assert all(rule["matches"] == 0 for rule in body["rules"])

    tested = client.get(
        "/api/settings/rules/test",
        params={"owner": empty_owner, "match": "Coop"},
        headers={"x-token": token},
    )
    assert tested.status_code == 200
    assert tested.json() == {"count": 0, "rows": [], "errors": []}

    # Truly unknown owners remain rejected with 400.
    assert client.get("/api/settings/rules", params={"owner": "Nobody"}).status_code == 400
    assert (
        client.get(
            "/api/settings/rules/test",
            params={"owner": "Nobody", "match": "Coop"},
            headers={"x-token": token},
        ).status_code
        == 400
    )


def test_system_market_data_get_and_post_settings_and_degraded_fallback(folder: Path) -> None:
    site = Site(folder)
    cfg = folder / "scrooge.yaml"
    cfg.write_text(f"# keep comment\ndatabase: {site.database}\ncurrency: CHF\n", encoding="utf-8")

    # Without config_path: POST /api/settings/system/market-data returns 409 with clear error.
    no_cfg = _app(site)
    no_cfg_token = str(no_cfg.get("/api/session").json()["token"])
    assert no_cfg.get("/api/settings/system").json()["market_data"]["editable"] is False
    missing_cfg = no_cfg.post(
        "/api/settings/system/market-data",
        json={"auto_refresh": False},
        headers={"x-token": no_cfg_token},
    )
    assert missing_cfg.status_code == 409
    assert missing_cfg.json()["errors"]

    # With config_path: validates input (400), persists atomically, updates live state, omits
    # `prices:` when reverted to defaults.
    app = webapp.create_app(
        site.database,
        clock=lambda: CLICKED,
        imports=site.setup,
        rules=webapp.Rules(site.folder / "rules.yaml", PEOPLE),
        config_path=cfg,
        price_source=FakeSource(),
    )
    client = TestClient(app, base_url=SITE)
    token = str(client.get("/api/session").json()["token"])
    headers = {"x-token": token}

    # CSRF check.
    no_csrf = client.post("/api/settings/system/market-data", json={"auto_refresh": False})
    assert no_csrf.status_code == 403

    # Invalid payloads -> 400.
    for bad in (
        {},
        {"unknown": True},
        {"auto_refresh": "yes"},
        {"auto_logos": 1},
        {"refresh_interval": "2h"},
    ):
        resp = client.post("/api/settings/system/market-data", json=bad, headers=headers)
        assert resp.status_code == 400, bad
        assert resp.json()["errors"]
    assert (
        client.post(
            "/api/settings/system/market-data",
            content=b"not-json",
            headers={**headers, "content-type": "application/json"},
        ).status_code
        == 400
    )

    # Valid update persists to scrooge.yaml and updates app.state.prices_config immediately.
    saved = client.post(
        "/api/settings/system/market-data",
        json={"auto_refresh": False, "refresh_interval": "12h", "auto_logos": False},
        headers=headers,
    )
    assert saved.status_code == 200
    md = saved.json()["market_data"]
    assert (md["auto_refresh"], md["refresh_interval"], md["auto_logos"], md["editable"]) == (
        False,
        "12h",
        False,
        True,
    )
    assert app.state.prices_config == configfile.PricesConfig(
        auto_refresh=False, refresh_interval="12h", auto_logos=False
    )
    assert "# keep comment" in cfg.read_text(encoding="utf-8")
    assert "prices:" in cfg.read_text(encoding="utf-8")

    # GET /api/settings/system mirrors market_data alongside prices.
    sys_body = client.get("/api/settings/system").json()
    assert sys_body["market_data"] == md

    # Reverting all fields to defaults removes `prices:` from scrooge.yaml.
    reverted = client.post(
        "/api/settings/system/market-data",
        json={"auto_refresh": True, "refresh_interval": "6h", "auto_logos": True},
        headers=headers,
    )
    assert reverted.status_code == 200
    assert "prices:" not in cfg.read_text(encoding="utf-8")
    assert app.state.prices_config == configfile.PricesConfig()

    # Degraded DB (corrupt file) still serves GET /api/settings/system with market_data fallback.
    site.database.write_text("not sqlite" * 20, encoding="utf-8")
    degraded = client.get("/api/settings/system")
    assert degraded.status_code == 200
    assert degraded.json()["market_data"]["can_fetch"] is False
    assert degraded.json()["market_data"]["last_checked_at"] is None
