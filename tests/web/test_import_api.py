"""The import of the app's own pages, through `/api/import`: from the files to what is
committed."""

import dataclasses
import hashlib
import io
import re
import zipfile
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from scrooge import categories, classification, router, staging
from scrooge.extractors import ocr
from scrooge.models import CashBalance, Kind
from scrooge.storage import db
from scrooge.web import app as webapp
from scrooge.web import uploads as uploads_
from tests.conftest import INSTRUMENTS_YAML, MATURED
from tests.fakes import FakeMaturities
from tests.storage.helpers import PEOPLE, batch, statement, txn
from tests.web.builders import BUILT, CLICKED, Site

BILL = "912797ZZ1"  # the bill the Tastytrade fixture buys
MATURES = date(2026, 12, 24)


def undated(site: Site, source: FakeMaturities | None) -> TestClient:
    """The app of `site`, with an instruments file that does not date the bill bought."""
    site.setup.instruments.write_text(
        INSTRUMENTS_YAML.replace(f"  {BILL}: {{maturity: 2026-12-24}}\n", "") + MATURED,
        encoding="utf-8",
    )
    site.client = site.app(imports=site.setup, maturities=source)
    return site.client


def _headers(site: Site) -> dict[str, str]:
    return {"X-Token": site.token}


def _upload(site: Site, *names: str, owner: str = "Lukas") -> dict[str, Any]:
    response = site.client.post(
        "/api/import", data={"owner": owner}, files=site.uploads(*names), headers=_headers(site)
    )
    sent: dict[str, Any] = response.json()
    sent["status"] = response.status_code
    return sent


def _draft(site: Site, owner: str = "Lukas") -> dict[str, Any]:
    sent: dict[str, Any] = site.client.get("/api/import", params={"owner": owner}).json()
    return sent


def _leaf(draft: dict[str, Any], incoming: bool) -> str:
    """A category for money coming in, or one for money going out."""
    for group in draft["choices"]["leaves"]:
        if (group["heading"] == "Income") == incoming:
            return str(group["names"][0])
    raise AssertionError


def test_the_draft_is_empty_until_statements_are_sent(site: Site) -> None:
    sent = site.client.get("/api/import").json()
    assert sent["owner"] == sent["owners"][0]
    assert (sent["files"], sent["rows"], sent["groups"], sent["gaps"]) == ([], [], [], [])
    assert sent["waiting"] == 0
    assert (sent["rules"], sent["lookup"]) == (False, False)
    assert site.client.get("/api/import", params={"owner": "Zoe"}).status_code == 400
    copy = site.app(imports=site.setup, read_only=True)
    assert copy.get("/api/import").status_code == 404


def test_every_file_sent_says_what_became_of_it_and_is_staged(site: Site) -> None:
    sent = _upload(site, "Migros.csv", "Revolut Savings.tsv", "notes.txt")
    assert sent["status"] == 200
    files = sent["imported"]["files"]
    assert [(f["name"], f["staged"], f["problem"]) for f in files] == [
        ("Migros.csv", True, None),
        ("Revolut Savings.tsv", True, None),
        ("notes.txt", False, None),
    ]
    draft = _draft(site)
    assert [f["filename"] for f in draft["files"]] == ["Migros.csv", "Revolut Savings.tsv"]
    assert draft["rows"]
    assert site.count("committed_transactions") == 0


def test_a_statement_and_its_rows_say_where_its_file_is_downloaded_from(site: Site) -> None:
    _upload(site, "Migros.csv")
    draft = _draft(site)
    (file,) = draft["files"]
    address = f"/statements/{file['id']}/original"
    assert file["original"].endswith(address)
    assert {row["original"] for row in draft["rows"]} == {file["original"]}
    assert site.client.get(file["original"]).content == (site.folder / "Migros.csv").read_bytes()
    for kept in (site.database.parent / "originals").iterdir():
        kept.unlink()
    draft = _draft(site)
    assert draft["files"][0]["original"] is None
    assert {row["original"] for row in draft["rows"]} == {None}


def test_a_committed_row_says_where_its_statements_file_is_downloaded_from(site: Site) -> None:
    _upload(site, "Migros.csv")
    draft = _draft(site)
    choices = [
        {"ids": group["ids"], "category": _leaf(draft, bool(group["incoming"])), "rule": False}
        for group in draft["groups"]
    ]
    sent = {"owner": "Lukas", "choices": choices, "commit": True}
    assert site.client.post("/api/import/categories", json=sent, headers=_headers(site)).is_success
    rows = site.client.get("/api/transactions").json()["rows"]
    assert rows
    assert {row["original"] for row in rows} == {draft["files"][0]["original"]}
    for kept in (site.database.parent / "originals").iterdir():
        kept.unlink()
    rows = site.client.get("/api/transactions").json()["rows"]
    assert {row["original"] for row in rows} == {None}


def test_an_upload_needs_the_token_a_person_and_a_file(site: Site) -> None:
    files = site.uploads("Migros.csv")
    assert site.client.post("/api/import", data={"owner": "Lukas"}, files=files).status_code == 403
    nobody = site.client.post(
        "/api/import", data={"owner": "Zoe"}, files=files, headers=_headers(site)
    )
    assert nobody.status_code == 400
    empty = site.client.post("/api/import", data={"owner": "Lukas"}, headers=_headers(site))
    assert empty.json()["errors"] == ["Choose at least one file."]
    assert site.count("statement_files") == 0


def _unruled(site: Site) -> None:
    """No rule gives the rows of Migros a category: they wait for one."""
    (site.folder / "rules.yaml").write_text("rules: []\n", encoding="utf-8")


def test_categories_are_given_and_what_is_staged_is_committed(site: Site) -> None:
    _unruled(site)
    _upload(site, "Migros.csv", "Revolut Savings.tsv")
    draft = _draft(site)
    assert draft["groups"]
    assert draft["waiting"] == sum(len(group["ids"]) for group in draft["groups"])
    early = {"owner": "Lukas", "choices": [], "commit": True}
    refused = site.client.post("/api/import/categories", json=early, headers=_headers(site))
    assert refused.status_code == 409
    assert refused.json()["errors"][0].startswith("Not committed:")
    choices = [
        {"ids": group["ids"], "category": _leaf(draft, bool(group["incoming"])), "rule": False}
        for group in draft["groups"]
    ]
    sent = {"owner": "Lukas", "choices": choices, "commit": True}
    response = site.client.post("/api/import/categories", json=sent, headers=_headers(site))
    assert response.status_code == 200
    assert response.json()["committed"] == 2
    assert response.json()["changed"] > 0
    assert site.count("committed_transactions") > 0
    assert _draft(site)["files"] == []


def test_a_choice_for_rows_no_longer_staged_changes_nothing(site: Site) -> None:
    _upload(site, "Migros.csv")
    choices = [{"ids": ["not-a-row"], "category": categories.GROCERIES}]
    sent = {"owner": "Lukas", "choices": choices}
    response = site.client.post("/api/import/categories", json=sent, headers=_headers(site))
    assert response.status_code == 409
    assert "load the page again" in response.json()["errors"][0]
    garbled = {"owner": "Lukas", "choices": "Groceries"}
    assert (
        site.client.post("/api/import/categories", json=garbled, headers=_headers(site)).status_code
        == 409
    )


def test_a_staged_statement_is_removed_and_a_committed_one_taken_back(site: Site) -> None:
    _upload(site, "Revolut Savings.tsv")
    [staged] = _draft(site)["files"]
    path = f"/api/statements/{staged['id']}"
    assert site.client.post(f"{path}/discard").status_code == 403
    removed = site.client.post(f"{path}/discard", headers=_headers(site))
    assert removed.json() == {"owner": "Lukas", "errors": []}
    assert _draft(site)["files"] == []
    assert site.client.post(f"{path}/discard", headers=_headers(site)).status_code == 404
    huge = site.client.post(f"/api/statements/{'9' * 30}/uncommit", headers=_headers(site))
    assert huge.status_code == 404

    _upload(site, "Revolut Savings.tsv")
    [again] = _draft(site)["files"]
    assert (
        site.client.post(
            f"/api/statements/{again['id']}/uncommit", headers=_headers(site)
        ).status_code
        == 409
    )


def test_bills_without_a_maturity_are_looked_up_and_the_same_files_imported(site: Site) -> None:
    source = FakeMaturities({BILL: MATURES})
    undated(site, source)
    stopped = _upload(site, "tastytrade.csv")
    assert stopped["status"] == 409
    held = stopped["undated"]["held"]
    assert stopped["undated"]["bills"] == [BILL]
    response = site.client.post(
        "/api/import/maturities", json={"held": held}, headers=_headers(site)
    )
    assert response.status_code == 200
    assert response.json()["notice"].startswith(f"{BILL} matures on 2026-12-24")
    assert site.count("statement_files") == 1
    gone = site.client.post("/api/import/maturities", json={"held": held}, headers=_headers(site))
    assert gone.status_code == 409


def test_a_category_is_added_where_rules_are_kept(site: Site) -> None:
    sent = {"name": "Garden", "side": "expenses", "group": ""}
    assert (
        site.client.post("/api/import/category", json=sent, headers=_headers(site)).status_code
        == 404
    )
    rules = webapp.Rules(site.folder / "rules.local.yaml", PEOPLE)
    client: TestClient = site.app(imports=site.setup, rules=rules)
    added = client.post("/api/import/category", json=sent, headers=_headers(site))
    assert added.json() == {"name": "Garden", "errors": []}
    again = client.post("/api/import/category", json=sent, headers=_headers(site))
    assert again.status_code == 409
    assert client.get("/api/import").json()["rules"] is True


def test_import_category_allows_new_named_expense_groups_and_refuses_conflicts(site: Site) -> None:
    rules = webapp.Rules(site.folder / "rules.local.yaml", PEOPLE)
    client: TestClient = site.app(imports=site.setup, rules=rules)

    # Create a category under a brand-new named expense group via `new_group`.
    created = client.post(
        "/api/import/category",
        json={"name": "Vet", "side": "expenses", "group": "", "new_group": " Pets  care "},
        headers=_headers(site),
    )
    assert created.status_code == 200
    assert created.json() == {"name": "Vet", "errors": []}

    draft = client.get("/api/import").json()
    assert "Pets care" in draft["under"]
    leaves_by_heading = {g["heading"]: g["names"] for g in draft["choices"]["leaves"]}
    assert leaves_by_heading["Pets care"] == ["Vet"]

    # Direct `group` creation (`allow_new_group=True`) and adding under `Banking` both work.
    direct = client.post(
        "/api/import/category",
        json={"name": "Piano", "side": "expenses", "group": "Hobbies"},
        headers=_headers(site),
    )
    assert direct.status_code == 200
    assert direct.json() == {"name": "Piano", "errors": []}
    under_bank = client.post(
        "/api/import/category",
        json={"name": "Wire fee", "side": "expenses", "group": "Banking"},
        headers=_headers(site),
    )
    assert under_bank.status_code == 200
    assert under_bank.json() == {"name": "Wire fee", "errors": []}
    after = client.get("/api/import").json()
    assert "Hobbies" in after["under"]
    after_leaves = {g["heading"]: g["names"] for g in after["choices"]["leaves"]}
    assert "Wire fee" in after_leaves["Banking"]

    # Malformed payloads and invalid combinations return 400.
    bad_400: list[Any] = [
        ["not", "a", "dict"],
        {"name": 123, "side": "expenses", "group": ""},
        {"name": "Toy", "side": 123, "group": ""},
        {"name": "Toy", "side": "expenses", "group": 123},
        {"name": "Toy", "side": "expenses", "group": "", "new_group": 123},
        {"name": "Toy", "side": "expenses", "group": "Home", "new_group": "Pets"},
        {"name": "Bonus", "side": "income", "group": "", "new_group": "Extra"},
        {"name": "Wise", "side": "transfer", "group": "", "new_group": "Extra"},
    ]
    for bad in bad_400:
        resp = client.post("/api/import/category", json=bad, headers=_headers(site))
        assert resp.status_code == 400, bad

    # Blank/punctuation new_group, system-group collisions via new_group, leaf collisions, and
    # duplicates return 409.
    bad_409 = [
        {"name": "Toy", "side": "expenses", "group": "", "new_group": "   "},
        {"name": "Toy", "side": "expenses", "group": "", "new_group": "---"},
        {"name": "Toy", "side": "expenses", "group": "", "new_group": "Banking"},
        {"name": "Toy", "side": "expenses", "group": "", "new_group": "Investments"},
        {"name": "Toy", "side": "expenses", "group": "", "new_group": "Banca e broker"},
        {"name": "Toy", "side": "expenses", "group": "", "new_group": "Groceries"},
        {"name": "Vet", "side": "expenses", "group": "", "new_group": "Other"},
    ]
    for conflict in bad_409:
        resp = client.post("/api/import/category", json=conflict, headers=_headers(site))
        assert resp.status_code == 409, conflict
        assert resp.json()["errors"][0].startswith("No category was added:")

    # Read-only and missing X-Token return 403.
    assert (
        client.post(
            "/api/import/category",
            json={"name": "Cat food", "side": "expenses", "group": "", "new_group": "Cats"},
        ).status_code
        == 403
    )
    copy = site.app(imports=site.setup, rules=rules, read_only=True)
    assert (
        copy.post(
            "/api/import/category",
            json={"name": "Cat food", "side": "expenses", "group": "", "new_group": "Cats"},
            headers=_headers(site),
        ).status_code
        == 403
    )


def test_a_bill_that_cannot_be_looked_up_says_why_and_keeps_the_files(site: Site) -> None:
    for source, status, words in (
        (FakeMaturities(down=True), 502, "TreasuryDirect could not tell"),
        (FakeMaturities(), 409, f"TreasuryDirect knows no bill {BILL}"),
    ):
        undated(site, source)
        held = _upload(site, "tastytrade.csv")["undated"]["held"]
        response = site.client.post(
            "/api/import/maturities", json={"held": held}, headers=_headers(site)
        )
        assert response.status_code == status
        assert response.json()["errors"][0].startswith(words)
        assert response.json()["undated"] == {"bills": [BILL], "held": held}
    assert site.count("statement_files") == 0
    undated(site, None)
    stopped = _upload(site, "tastytrade.csv")
    assert stopped["undated"] == {"bills": [BILL], "held": None}
    nowhere = site.client.post("/api/import/maturities", json={}, headers=_headers(site))
    assert nowhere.status_code == 404


def test_a_folder_of_hundreds_of_files_is_taken_in_one_import(site: Site) -> None:
    folder = [("file", (f"{number}.txt", b"not a statement")) for number in range(300)]
    files = [*site.uploads("Migros.csv"), *folder]
    response = site.client.post(
        "/api/import", data={"owner": "Lukas"}, files=files, headers=_headers(site)
    )
    assert response.status_code == 200
    assert len(response.json()["imported"]["files"]) == 301


def test_more_files_than_one_import_takes_are_refused_and_say_so(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(uploads_, "UPLOADS", 2)
    files = site.uploads("Migros.csv", "Revolut Savings.tsv", "notes.txt")
    response = site.client.post(
        "/api/import", data={"owner": "Lukas"}, files=files, headers=_headers(site)
    )
    assert response.status_code == 400
    assert response.json()["errors"] == [
        "Nothing was imported: Too many files. Maximum number of files is 2."
    ]
    assert site.count("statement_files") == 0


def test_a_zip_sent_is_opened_and_each_of_its_files_staged(site: Site) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in ("Migros.csv", "Revolut Savings.tsv", "notes.txt"):
            archive.writestr(f"September/{name}", (site.folder / name).read_bytes())
        archive.writestr("September/inner.zip", b"PK")
    files = [("file", ("statements.zip", buffer.getvalue())), ("file", ("bad.zip", b"no zip"))]
    response = site.client.post(
        "/api/import", data={"owner": "Lukas"}, files=files, headers=_headers(site)
    )
    assert response.status_code == 200
    outcomes = [(f["name"], f["staged"]) for f in response.json()["imported"]["files"]]
    assert outcomes == [
        ("bad.zip", False),
        ("statements.zip/Migros.csv", True),
        ("statements.zip/Revolut Savings.tsv", True),
        ("statements.zip/inner.zip", False),
        ("statements.zip/notes.txt", False),
    ]
    assert [f["filename"] for f in _draft(site)["files"]] == [
        "statements.zip/Migros.csv",
        "statements.zip/Revolut Savings.tsv",
    ]
    kept = {path.name for path in (site.database.parent / "originals").iterdir()}
    assert kept == {
        hashlib.sha256((site.folder / name).read_bytes()).hexdigest() + Path(name).suffix
        for name in ("Migros.csv", "Revolut Savings.tsv")
    }


def _changeable(draft: dict[str, Any]) -> dict[str, Any]:
    """A row paid out whose category a rule gave, named by letters."""
    for row in draft["rows"]:
        named = row["counterparty"] or row["description"]
        paid = row["amount"].startswith("-")
        if row["choosable"] and row["category"] and paid and any(c.isalpha() for c in named):
            return dict(row)
    raise AssertionError


def test_a_category_changed_by_hand_is_answered_with_a_rule_to_offer(site: Site) -> None:
    rules = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    client: TestClient = site.app(imports=site.setup, rules=rules)
    _upload(site, "Migros.csv")
    row = _changeable(_draft(site))
    other = next(
        name
        for group in _draft(site)["choices"]["leaves"]
        if group["heading"] != "Income"
        for name in group["names"]
        if name != row["category"]
    )
    sent = {"owner": "Lukas", "choices": [{"ids": [row["id"]], "category": other, "rule": False}]}
    response = client.post("/api/import/categories", json=sent, headers=_headers(site))
    assert response.status_code == 200
    (offered,) = response.json()["suggestions"]
    assert (offered["id"], offered["direction"], offered["category"]) == (row["id"], "out", other)
    assert (offered["file"], response.json()["unoffered"]) == ("rules.yaml", None)
    before = rules.shared.read_text(encoding="utf-8")
    adding = {"owner": "Lukas", "id": row["id"]}
    added = client.post("/api/import/rules", json=adding, headers=_headers(site))
    assert added.json() == {"rule": offered, "errors": []}
    written = rules.shared.read_text(encoding="utf-8")
    assert written.startswith("rules:\n  - {match: ")
    assert written.endswith(before.removeprefix("rules:\n"))
    again = client.post("/api/import/rules", json=adding, headers=_headers(site))
    assert again.status_code == 409
    assert again.json()["errors"][0].startswith("No rule was added: That rule is not needed")


def test_no_rule_is_offered_for_a_choice_saved_as_a_rule_or_without_rules(site: Site) -> None:
    _upload(site, "Migros.csv")
    row = _changeable(_draft(site))
    choice = {"ids": [row["id"]], "category": categories.GIFTS, "rule": False}
    sent = {"owner": "Lukas", "choices": [choice]}
    response = site.client.post("/api/import/categories", json=sent, headers=_headers(site))
    assert (response.json()["suggestions"], response.json()["unoffered"]) == ([], None)
    adding = {"owner": "Lukas", "id": row["id"]}
    assert (
        site.client.post("/api/import/rules", json=adding, headers=_headers(site)).status_code
        == 404
    )
    rules = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    client: TestClient = site.app(imports=site.setup, rules=rules)
    remembered = choice | {"category": categories.DENTIST, "rule": True}
    saved = {"owner": "Lukas", "choices": [remembered]}
    response = client.post("/api/import/categories", json=saved, headers=_headers(site))
    assert response.json()["suggestions"] == []


def test_single_person_import_remember_and_suggest_save_to_shared_rules(site: Site) -> None:
    _upload(site, "Migros.csv")
    row = _changeable(_draft(site))
    needle = (row["counterparty"] or row["description"]).strip()
    one = {"Lukas": [re.compile(re.escape(needle), re.IGNORECASE)]}
    setup = replace(site.setup, people=one)
    rules = webapp.Rules(site.folder / "rules.yaml", one)
    client: TestClient = site.app(imports=setup, rules=rules)

    # Suggesting a rule for a row naming the single owner targets rules.yaml,
    # never rules.lukas.yaml.
    sent = {
        "owner": "Lukas",
        "choices": [{"ids": [row["id"]], "category": categories.GIFTS, "rule": False}],
    }
    response = client.post("/api/import/categories", json=sent, headers=_headers(site))
    assert response.status_code == 200
    (offered,) = response.json()["suggestions"]
    assert offered["file"] == "rules.yaml"
    added = client.post(
        "/api/import/rules", json={"owner": "Lukas", "id": row["id"]}, headers=_headers(site)
    )
    assert added.status_code == 200
    assert not (site.folder / "rules.lukas.yaml").exists()

    # Remembering a rule directly via /api/import/categories also targets rules.yaml.
    remembered = {
        "owner": "Lukas",
        "choices": [{"ids": [row["id"]], "category": categories.DENTIST, "rule": True}],
    }
    saved = client.post("/api/import/categories", json=remembered, headers=_headers(site))
    assert saved.status_code == 200
    assert not (site.folder / "rules.lukas.yaml").exists()
    assert classification.load_rules([rules.shared])[0].category == categories.DENTIST


def test_a_rules_file_that_cannot_be_read_is_said_and_adds_nothing(site: Site) -> None:
    rules = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    client: TestClient = site.app(imports=site.setup, rules=rules)
    _upload(site, "Migros.csv")
    row = _changeable(_draft(site))
    (site.folder / "rules.yaml").write_text("rules: [\n", encoding="utf-8")
    choice = {"ids": [row["id"]], "category": categories.GIFTS, "rule": False}
    sent = {"owner": "Lukas", "choices": [choice]}
    response = client.post("/api/import/categories", json=sent, headers=_headers(site))
    assert response.json()["suggestions"] == []
    assert response.json()["unoffered"].startswith("No rule can be offered:")
    adding = {"owner": "Lukas", "id": row["id"]}
    refused = client.post("/api/import/rules", json=adding, headers=_headers(site))
    assert refused.status_code == 409
    assert refused.json()["errors"][0].startswith("No rule was added:")


def test_a_rule_is_added_only_for_someone_the_config_names_and_never_on_a_copy(
    site: Site,
) -> None:
    rules = webapp.Rules(site.folder / "rules.yaml", PEOPLE)
    client: TestClient = site.app(imports=site.setup, rules=rules)
    for sent in [{"owner": "Zoe", "id": "x"}, ["Lukas"]]:
        refused = client.post("/api/import/rules", json=sent, headers=_headers(site))
        assert refused.status_code == 400
    assert client.post("/api/import/rules", json={"owner": "Lukas"}).status_code == 403
    copy = site.app(imports=site.setup, rules=rules, read_only=True)
    sent = {"owner": "Lukas", "id": "x"}
    assert copy.post("/api/import/rules", json=sent, headers=_headers(site)).status_code == 403


def _tasty_with_extra_trade(site: Site, symbol: str, instrument_type: str = "Equity") -> None:
    tasty = site.folder / "tastytrade.csv"
    extra = (
        f"2026-09-05T14:00:00+0200,Trade,Buy to Open,BUY_TO_OPEN,{symbol},{instrument_type},"
        f'Bought 5 {symbol} @ 10.00,"-50.00",5,-10.00,0.00,0.00,,,,,,,900000099,"-50.00",USD\n'
    )
    tasty.write_text(tasty.read_text(encoding="utf-8") + extra, encoding="utf-8")


def test_unknown_instrument_tabs_are_resolved_inline_and_restaged(site: Site) -> None:
    # Existing entry for WIDG has price_symbol but no tab; BETA is completely unlisted.
    site.setup.instruments.write_text(
        "# Keep comment\n"
        "instruments:\n"
        "  WIDG: {price_symbol: WIDG.DE}\n"
        f"  {BILL}: {{maturity: 2026-12-24}}\n" + MATURED,
        encoding="utf-8",
    )
    _tasty_with_extra_trade(site, "BETA")
    stopped = _upload(site, "tastytrade.csv")
    assert stopped["status"] == 409
    assert stopped["instruments"] == ["WIDG", "BETA"]
    assert stopped["bills"] == []
    assert "undated" not in stopped
    key = stopped["held"]
    assert isinstance(key, str)
    assert key

    # Attempting TreasuryDirect lookup on a tab-only held batch returns 409 and keeps the token.
    with_lookup = site.app(imports=site.setup, maturities=FakeMaturities({BILL: MATURES}))
    stopped2 = with_lookup.post(
        "/api/import",
        data={"owner": "Lukas"},
        files=site.uploads("tastytrade.csv"),
        headers=_headers(site),
    ).json()
    no_bills = with_lookup.post(
        "/api/import/maturities", json={"held": stopped2["held"]}, headers=_headers(site)
    )
    assert no_bills.status_code == 409
    assert no_bills.json()["held"] == stopped2["held"]

    resolved = site.client.post(
        "/api/import/resolve",
        json={"held": key, "instruments": {"WIDG": "ETFs", "BETA": "Stocks"}},
        headers=_headers(site),
    )
    assert resolved.status_code == 200
    body = resolved.json()
    assert body["errors"] == []
    assert "WIDG (ETFs)" in body["notice"]
    assert "BETA (Stocks)" in body["notice"]
    assert body["imported"]["files"][0]["staged"] is True
    assert site.count("statement_files") == 1

    # Merged without clobbering existing price_symbol or header comment.
    loaded = classification.load_instruments(site.setup.instruments)
    assert loaded["WIDG"] == classification.Instrument(tab="ETFs", price_symbol="WIDG.DE")
    assert loaded["BETA"] == classification.Instrument(tab="Stocks")
    assert "# Keep comment\n" in site.setup.instruments.read_text(encoding="utf-8")

    # Token is consumed after successful resolution.
    again = site.client.post(
        "/api/import/resolve",
        json={"held": key, "instruments": {"WIDG": "ETFs"}},
        headers=_headers(site),
    )
    assert again.status_code == 409
    assert again.json()["held"] is None
    assert "no longer kept" in again.json()["errors"][0]


def test_ticker_classified_as_bonds_triggers_maturity_prompt_then_manual_resolve(
    site: Site,
) -> None:
    site.setup.instruments.write_text(
        f"instruments:\n  {BILL}: {{maturity: 2026-12-24}}\n" + MATURED,
        encoding="utf-8",
    )
    stopped = _upload(site, "tastytrade.csv")
    assert stopped["status"] == 409
    assert stopped["instruments"] == ["WIDG"]
    first_key = stopped["held"]

    # Classify WIDG as Bonds: saving succeeds, re-staging hits UnknownMaturityError for WIDG.
    next_step = site.client.post(
        "/api/import/resolve",
        json={"held": first_key, "instruments": {"WIDG": "Bonds"}},
        headers=_headers(site),
    )
    assert next_step.status_code == 409
    body = next_step.json()
    assert "WIDG (Bonds)" in body["notice"]
    assert body["instruments"] == []
    assert body["bills"] == ["WIDG"]
    assert body["undated"] == {"bills": ["WIDG"], "held": None}
    second_key = body["held"]
    assert isinstance(second_key, str)
    assert second_key != first_key

    # Now supply the maturity inline; merges into {tab: Bonds} and stages cleanly.
    done = site.client.post(
        "/api/import/resolve",
        json={"held": second_key, "maturities": {"WIDG": "2027-06-15"}},
        headers=_headers(site),
    )
    assert done.status_code == 200
    assert site.count("statement_files") == 1
    assert classification.load_instruments(site.setup.instruments)["WIDG"] == (
        classification.Instrument(tab="Bonds", maturity=date(2027, 6, 15))
    )


def test_partial_treasurydirect_lookup_saves_found_and_falls_back_to_manual_maturity(
    site: Site,
) -> None:
    bill2 = "912797XX3"
    _tasty_with_extra_trade(site, bill2, instrument_type="Fixed Income Security")
    # Only BILL is known to TreasuryDirect; bill2 is unknown.
    undated(site, FakeMaturities({BILL: MATURES}))
    stopped = _upload(site, "tastytrade.csv")
    assert stopped["status"] == 409
    assert stopped["bills"] == [BILL, bill2]
    key = stopped["held"]
    assert stopped["undated"] == {"bills": [BILL, bill2], "held": key}

    partial = site.client.post("/api/import/maturities", json={"held": key}, headers=_headers(site))
    assert partial.status_code == 409
    body = partial.json()
    assert body["held"] == key
    assert body["bills"] == [bill2]
    assert body["undated"] == {"bills": [bill2], "held": key}
    assert body["lookup_failed"] is True
    assert f"{BILL} matures on 2026-12-24" in body["notice"]
    assert classification.load_instruments(site.setup.instruments)[BILL].maturity == MATURES

    # Enter the remaining unknown bill's maturity manually without re-uploading.
    done = site.client.post(
        "/api/import/resolve",
        json={"held": key, "maturities": {bill2: "2027-03-18"}},
        headers=_headers(site),
    )
    assert done.status_code == 200
    assert site.count("statement_files") == 1
    assert classification.load_instruments(site.setup.instruments)[bill2].maturity == date(
        2027, 3, 18
    )


def test_manual_maturity_works_when_treasurydirect_is_disabled(site: Site) -> None:
    undated(site, None)
    stopped = _upload(site, "tastytrade.csv")
    assert stopped["status"] == 409
    assert stopped["undated"] == {"bills": [BILL], "held": None}
    key = stopped["held"]
    assert isinstance(key, str)
    assert key

    done = site.client.post(
        "/api/import/resolve",
        json={"held": key, "maturities": {BILL: "2026-12-24"}},
        headers=_headers(site),
    )
    assert done.status_code == 200
    assert site.count("statement_files") == 1


def test_resolve_validation_config_and_expiry_errors_preserve_or_clear_held(site: Site) -> None:
    site.setup.instruments.write_text("instruments:\n" + MATURED, encoding="utf-8")
    stopped = _upload(site, "tastytrade.csv")
    assert stopped["status"] == 409
    assert stopped["instruments"] == ["WIDG"]
    assert stopped["bills"] == [BILL]
    key = stopped["held"]

    # Bad JSON shapes return 400 and leave held intact.
    for bad in (
        {"held": key, "extra": 1},
        {"held": ""},
        {"held": key, "instruments": "ETFs"},
        {"held": key, "maturities": ["2026-12-24"]},
    ):
        resp = site.client.post("/api/import/resolve", json=bad, headers=_headers(site))
        assert resp.status_code == 400
    resp_list = site.client.post("/api/import/resolve", json=["nope"], headers=_headers(site))
    assert resp_list.status_code == 400

    # Domain validation errors return 400 with held prompt still attached.
    for invalid in (
        {"held": key, "instruments": {}, "maturities": {}},
        {"held": key, "instruments": {"OTHER": "Stocks"}},
        {"held": key, "instruments": {"WIDG": "Crypto"}},
        {"held": key, "maturities": {"OTHER": "2026-12-24"}},
        {"held": key, "maturities": {BILL: "2026-02-30"}},
    ):
        resp = site.client.post("/api/import/resolve", json=invalid, headers=_headers(site))
        assert resp.status_code == 400
        assert resp.json()["held"] == key
        assert resp.json()["instruments"] == ["WIDG"]
        assert resp.json()["bills"] == [BILL]

    # Malformed instruments.yaml returns 409 while preserving held so fixing & retrying works.
    site.setup.instruments.write_text("instruments: [\n", encoding="utf-8")
    broken = site.client.post(
        "/api/import/resolve",
        json={"held": key, "instruments": {"WIDG": "ETFs"}, "maturities": {BILL: "2026-12-24"}},
        headers=_headers(site),
    )
    assert broken.status_code == 409
    assert broken.json()["held"] == key

    # Restore valid instruments.yaml and retry with the same held key -> succeeds.
    site.setup.instruments.write_text("instruments:\n" + MATURED, encoding="utf-8")
    ok = site.client.post(
        "/api/import/resolve",
        json={"held": key, "instruments": {"WIDG": "ETFs"}, "maturities": {BILL: "2026-12-24"}},
        headers=_headers(site),
    )
    assert ok.status_code == 200
    assert site.count("statement_files") == 1

    # Expired held token returns 409 with held=None.
    site.setup.instruments.write_text(
        INSTRUMENTS_YAML.replace("  WIDG: {tab: ETFs}\n", "") + MATURED, encoding="utf-8"
    )
    stopped2 = _upload(site, "tastytrade.csv")
    key2 = stopped2["held"]
    kept = site.client.app.state.held  # type: ignore[attr-defined]  # Starlette app behind client
    kept[key2] = replace(kept[key2], until=CLICKED)
    expired = site.client.post(
        "/api/import/resolve",
        json={"held": key2, "instruments": {"WIDG": "ETFs"}},
        headers=_headers(site),
    )
    assert expired.status_code == 409
    assert expired.json()["held"] is None
    assert "no longer kept" in expired.json()["errors"][0]
    assert key2 not in kept


def test_resolve_enforces_token_origin_and_configuration(site: Site) -> None:
    # Missing X-Token -> 403.
    assert site.client.post("/api/import/resolve", json={"held": "x"}).status_code == 403
    # Wrong Origin -> 403.
    assert (
        site.client.post(
            "/api/import/resolve",
            json={"held": "x"},
            headers={**_headers(site), "Origin": "https://evil.example"},
        ).status_code
        == 403
    )
    # App without imports -> 404.
    no_imports = site.app()
    assert (
        no_imports.post(
            "/api/import/resolve", json={"held": "x"}, headers=_headers(site)
        ).status_code
        == 404
    )
    # App with imports but instruments_path=None -> 404 and upload emits held=None.
    no_inst = site.app(imports=site.setup)
    no_inst.app.state.instruments_path = None  # type: ignore[attr-defined]  # Starlette app state
    site.setup.instruments.write_text(
        INSTRUMENTS_YAML.replace("  WIDG: {tab: ETFs}\n", "") + MATURED, encoding="utf-8"
    )
    stopped = no_inst.post(
        "/api/import",
        data={"owner": "Lukas"},
        files=site.uploads("tastytrade.csv"),
        headers=_headers(site),
    )
    assert stopped.status_code == 409
    assert stopped.json()["held"] is None
    assert (
        no_inst.post("/api/import/resolve", json={"held": "x"}, headers=_headers(site)).status_code
        == 404
    )


def test_post_resolve_and_post_lookup_staging_refusal_clears_held_and_keeps_notice(
    site: Site,
) -> None:
    # 1. Post-resolve staging refusal (malformed categories.yaml) returns 409 with held=None,
    # preserving the saved-metadata notice alongside the refusal error.
    site.setup.instruments.write_text(
        f"instruments:\n  {BILL}: {{maturity: 2026-12-24}}\n" + MATURED,
        encoding="utf-8",
    )
    stopped = _upload(site, "tastytrade.csv")
    assert stopped["status"] == 409
    key = stopped["held"]
    assert isinstance(key, str)

    (site.folder / "categories.yaml").write_text("categories: 5\n", encoding="utf-8")
    refused = site.client.post(
        "/api/import/resolve",
        json={"held": key, "instruments": {"WIDG": "ETFs"}},
        headers=_headers(site),
    )
    assert refused.status_code == 409
    body = refused.json()
    assert body["held"] is None
    assert "WIDG (ETFs)" in body["notice"]
    assert body["errors"][0].startswith("Nothing was imported:")
    assert site.count("statement_files") == 0

    # 2. Post-lookup staging refusal returns 409 with held=None, notice, and refusal error.
    (site.folder / "categories.yaml").unlink()
    undated(site, FakeMaturities({BILL: MATURES}))
    stopped2 = _upload(site, "tastytrade.csv")
    assert stopped2["status"] == 409
    key2 = stopped2["held"]
    assert isinstance(key2, str)

    (site.folder / "categories.yaml").write_text("categories: 5\n", encoding="utf-8")
    refused2 = site.client.post(
        "/api/import/maturities", json={"held": key2}, headers=_headers(site)
    )
    assert refused2.status_code == 409
    body2 = refused2.json()
    assert body2["held"] is None
    assert f"{BILL} matures on 2026-12-24" in body2["notice"]
    assert body2["errors"][0].startswith("Nothing was imported:")
    assert site.count("statement_files") == 0


def test_draft_reports_per_file_readiness_and_selective_commit_commits_subset(site: Site) -> None:
    _unruled(site)
    _upload(site, "Migros.csv", "Revolut Savings.tsv")
    draft = _draft(site)
    by_name = {f["filename"]: f for f in draft["files"]}
    migros_file = by_name["Migros.csv"]
    revolut_file = by_name["Revolut Savings.tsv"]

    # Revolut Savings has only interest (auto-categorized) -> ready; Migros has waiting rows.
    assert revolut_file["ready"] is True
    assert revolut_file["reasons"] == []
    assert revolut_file["requires"] == []
    assert revolut_file["uncategorized"] == 0

    assert migros_file["ready"] is False
    assert migros_file["reasons"] == []
    assert migros_file["uncategorized"] > 0

    # Malformed file_ids payloads are refused with 409 without mutating anything
    for bad_ids in ("not-a-list", [True], ["1"]):
        bad = site.client.post(
            "/api/import/categories",
            json={"owner": "Lukas", "choices": [], "commit": True, "file_ids": bad_ids},
            headers=_headers(site),
        )
        assert bad.status_code == 409
        assert "file_ids" in bad.json()["errors"][0]

    # Attempting to commit the blocked file returns 409 with "Not committed: ..."
    blocked = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": True, "file_ids": [migros_file["id"]]},
        headers=_headers(site),
    )
    assert blocked.status_code == 409
    assert blocked.json()["errors"][0].startswith("Not committed:")

    # Attempting to commit an unknown statement id returns 409 with "Not committed: ..."
    unknown = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": True, "file_ids": [999999]},
        headers=_headers(site),
    )
    assert unknown.status_code == 409
    assert unknown.json()["errors"][0].startswith("Not committed:")

    # Selective commit of only Revolut Savings succeeds while Migros remains staged
    partial = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": True, "file_ids": [revolut_file["id"]]},
        headers=_headers(site),
    )
    assert partial.status_code == 200
    assert partial.json()["committed"] == 1
    assert [f["filename"] for f in _draft(site)["files"]] == ["Migros.csv"]
    assert site.count("committed_transactions") > 0

    # Attempting to re-commit already committed file_id returns 409 "Not committed: ..."
    again = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": True, "file_ids": [revolut_file["id"]]},
        headers=_headers(site),
    )
    assert again.status_code == 409
    assert again.json()["errors"][0].startswith("Not committed:")

    # Read-only copy still returns 403 on POST and 404 on GET /api/import
    copy = site.app(imports=site.setup, read_only=True)
    assert copy.get("/api/import").status_code == 404
    assert (
        copy.post(
            "/api/import/categories",
            json={"owner": "Lukas", "choices": [], "commit": True, "file_ids": [migros_file["id"]]},
            headers=_headers(site),
        ).status_code
        == 403
    )


def test_bulk_discard_selected_and_all_keeps_originals(site: Site) -> None:
    _upload(site, "Migros.csv", "Revolut Savings.tsv")
    originals_dir = site.database.parent / "originals"
    kept_before = sorted(p.name for p in originals_dir.iterdir())
    assert len(kept_before) == 2

    by_name = {f["filename"]: f["id"] for f in _draft(site)["files"]}
    partial = site.client.post(
        "/api/import/discard",
        json={"owner": "Lukas", "ids": [by_name["Migros.csv"]]},
        headers=_headers(site),
    )
    assert partial.status_code == 200
    assert partial.json() == {"owner": "Lukas", "discarded": 1, "errors": []}
    assert [f["filename"] for f in _draft(site)["files"]] == ["Revolut Savings.tsv"]
    assert sorted(p.name for p in originals_dir.iterdir()) == kept_before

    # Stage Migros again, then discard all staged statements at once
    _upload(site, "Migros.csv")
    assert len(_draft(site)["files"]) == 2
    cleared = site.client.post(
        "/api/import/discard",
        json={"owner": "Lukas", "all": True},
        headers=_headers(site),
    )
    assert cleared.status_code == 200
    assert cleared.json() == {"owner": "Lukas", "discarded": 2, "errors": []}
    assert _draft(site)["files"] == []
    assert sorted(p.name for p in originals_dir.iterdir()) == kept_before

    # Calling discard all again when nothing is staged succeeds idempotently with 0
    empty = site.client.post(
        "/api/import/discard",
        json={"owner": "Lukas", "all": True},
        headers=_headers(site),
    )
    assert empty.status_code == 200
    assert empty.json() == {"owner": "Lukas", "discarded": 0, "errors": []}


def test_bulk_discard_refuses_bad_payloads_committed_other_owner_csrf_and_readonly(
    site: Site,
) -> None:
    _upload(site, "Revolut Savings.tsv")
    [revolut_file] = _draft(site)["files"]
    assert site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": True, "file_ids": [revolut_file["id"]]},
        headers=_headers(site),
    ).is_success

    _upload(site, "Migros.csv")
    [migros_file] = _draft(site)["files"]
    _upload(site, "Revolut Savings.tsv", owner="Anna")
    [anna_file] = _draft(site, owner="Anna")["files"]

    # Refuses committed, other owner's, and unknown IDs with 409 and zero partial deletion
    for bad_batch in (
        [migros_file["id"], revolut_file["id"]],
        [migros_file["id"], anna_file["id"]],
        [migros_file["id"], 999999],
    ):
        refused = site.client.post(
            "/api/import/discard",
            json={"owner": "Lukas", "ids": bad_batch},
            headers=_headers(site),
        )
        assert refused.status_code == 409
        assert refused.json()["errors"][0].startswith("Nothing was changed:")
        assert [f["id"] for f in _draft(site)["files"]] == [migros_file["id"]]

    # Refuses malformed payloads and unknown owners with 400
    bad_payloads: list[Any] = [
        {"owner": "Zoe", "all": True},
        {"owner": 123, "all": True},
        {"owner": "Lukas"},
        {"owner": "Lukas", "all": "yes"},
        {"owner": "Lukas", "all": True, "ids": [migros_file["id"]]},
        {"owner": "Lukas", "all": False},
        {"owner": "Lukas", "ids": []},
        {"owner": "Lukas", "ids": [True]},
        {"owner": "Lukas", "ids": ["1"]},
        {"owner": "Lukas", "ids": "1"},
        ["Lukas"],
    ]
    for payload in bad_payloads:
        bad = site.client.post("/api/import/discard", json=payload, headers=_headers(site))
        assert bad.status_code == 400
    assert (
        site.client.post(
            "/api/import/discard",
            content=b"not-json",
            headers={**_headers(site), "content-type": "application/json"},
        ).status_code
        == 400
    )

    # CSRF protection: missing token, bad token, cross-site Origin -> 403
    assert (
        site.client.post("/api/import/discard", json={"owner": "Lukas", "all": True}).status_code
        == 403
    )
    assert (
        site.client.post(
            "/api/import/discard",
            json={"owner": "Lukas", "all": True},
            headers={"X-Token": "wrong"},
        ).status_code
        == 403
    )
    assert (
        site.client.post(
            "/api/import/discard",
            json={"owner": "Lukas", "all": True},
            headers={**_headers(site), "Origin": "https://evil.example"},
        ).status_code
        == 403
    )

    # Read-only copy -> 403; writable app with imports=None -> 404
    copy = site.app(imports=site.setup, read_only=True)
    assert (
        copy.post(
            "/api/import/discard",
            json={"owner": "Lukas", "all": True},
            headers=_headers(site),
        ).status_code
        == 403
    )
    no_imports = site.app(imports=None)
    assert (
        no_imports.post(
            "/api/import/discard",
            json={"owner": "Lukas", "all": True},
            headers=_headers(site),
        ).status_code
        == 404
    )
    # Migros is still staged after all refused requests
    assert [f["id"] for f in _draft(site)["files"]] == [migros_file["id"]]


def test_draft_includes_localized_unmatched_fallback_label(site: Site) -> None:
    en = site.client.get("/api/import").json()
    assert en["unmatched"] == categories.LABELS_EN[categories.UNSORTED]
    it = site.client.get("/api/import", params={"lang": "it"}).json()
    assert it["unmatched"] == categories.LABELS_IT[categories.UNSORTED]

    custom_setup = dataclasses.replace(site.setup, unmatched=categories.GROCERIES)
    client = site.app(imports=custom_setup)
    assert (
        client.get("/api/import").json()["unmatched"] == categories.LABELS_EN[categories.GROCERIES]
    )
    assert (
        client.get("/api/import", params={"lang": "it"}).json()["unmatched"]
        == categories.LABELS_IT[categories.GROCERIES]
    )


def test_commit_with_allow_uncategorized_commits_mixed_rows_surfaces_attention_and_allows_recat(
    site: Site,
) -> None:
    # Stage a reconciled statement with uncategorized expense, income, and transfer rows.
    conn = db.connect(site.database)
    try:
        mixed = [
            txn(
                "-42",
                date=date(2026, 9, 4),
                description="Corner Shop",
                counterparty="Corner Shop",
                category="",
                source_file="mixed.csv",
                source_ref="m1",
            ),
            txn(
                "-18",
                date=date(2026, 9, 5),
                description="Coffee Stand",
                counterparty="Coffee Stand",
                category="",
                source_file="mixed.csv",
                source_ref="m2",
            ),
            txn(
                "250",
                date=date(2026, 9, 6),
                description="Broker Transfer",
                counterparty="Broker Transfer",
                kind=Kind.TRANSFER,
                category="",
                source_file="mixed.csv",
                source_ref="m3",
            ),
        ]
        stmt = statement(
            "migros",
            mixed,
            [CashBalance("Migros", "CHF", Decimal(1000), Decimal(1190))],
            filename="mixed.csv",
        )
        staging.stage(conn, batch(stmt), BUILT)
    finally:
        conn.close()

    draft = _draft(site)
    [file] = draft["files"]
    assert file["ready"] is False
    assert file["uncategorized"] == 3

    # Non-boolean allow_uncategorized is refused with 409 without mutating.
    bad_flag = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": True, "allow_uncategorized": "yes"},
        headers=_headers(site),
    )
    assert bad_flag.status_code == 409
    assert "allow_uncategorized" in bad_flag.json()["errors"][0]

    # allow_uncategorized=True with commit=False does not commit or assign Uncategorized.
    no_commit = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": False, "allow_uncategorized": True},
        headers=_headers(site),
    )
    assert no_commit.status_code == 200
    assert no_commit.json()["committed"] is None
    assert _draft(site)["waiting"] == 3

    # Default/False allow_uncategorized still refuses commit.
    strict = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": True, "allow_uncategorized": False},
        headers=_headers(site),
    )
    assert strict.status_code == 409
    assert strict.json()["errors"][0].startswith("Not committed:")

    # Categorize 1 row inline and commit the remaining 2 (expense + transfer) as Uncategorized.
    shop_id = next(r["id"] for r in draft["rows"] if r["description"] == "Corner Shop")
    done = site.client.post(
        "/api/import/categories",
        json={
            "owner": "Lukas",
            "choices": [{"ids": [shop_id], "category": "Groceries", "rule": False}],
            "commit": True,
            "file_ids": [file["id"]],
            "allow_uncategorized": True,
        },
        headers=_headers(site),
    )
    assert done.status_code == 200
    assert (done.json()["changed"], done.json()["committed"]) == (1, 1)
    assert _draft(site)["files"] == []

    # Attention surfaces both committed Uncategorized rows even though unmatched is unset ("").
    attn = site.client.get("/api/attention").json()
    assert attn["unmatched"] is None
    assert attn["uncategorised"] == [{"owner": "Lukas", "count": 2}]

    # Transactions filter lists both rows and marks both changeable (including Kind.TRANSFER).
    listed = site.client.get("/api/transactions", params={"category": "Uncategorized"}).json()
    assert listed["count"] == 2
    by_desc = {row["description"]: row for row in listed["rows"]}
    assert by_desc["Coffee Stand"]["kind"] == "expense"
    assert by_desc["Coffee Stand"]["changeable"] is True
    assert by_desc["Broker Transfer"]["kind"] == "transfer"
    assert by_desc["Broker Transfer"]["changeable"] is True

    # Re-categorizing the deferred Kind.TRANSFER row on /api/transactions/category succeeds.
    recat = site.client.post(
        "/api/transactions/category",
        json={
            "owner": "Lukas",
            "ids": [by_desc["Broker Transfer"]["id"]],
            "category": "Own transfer",
            "remember": False,
        },
        headers=_headers(site),
    )
    assert recat.status_code == 200
    assert recat.json()["changed"] == 1
    assert site.client.get("/api/attention").json()["uncategorised"] == [
        {"owner": "Lukas", "count": 1}
    ]


def test_commit_allow_uncategorized_refuses_reconciliation_gap_and_unknown_unmatched(
    site: Site,
) -> None:
    conn = db.connect(site.database)
    try:
        # Committed Aug closing 100, staged Oct opening 50 -> MissingStatementError
        aug = statement(
            "migros",
            [
                txn(
                    "-10",
                    date=date(2026, 8, 5),
                    category=categories.GROCERIES,
                    source_file="aug.csv",
                    source_ref="a1",
                )
            ],
            [CashBalance("Migros", "CHF", Decimal(110), Decimal(100))],
            filename="aug.csv",
            month=date(2026, 8, 1),
        )
        staging.stage(conn, batch(aug, month=date(2026, 8, 1)), BUILT)
        staging.commit(conn, owner="Lukas", now=BUILT)
        oct_stmt = statement(
            "migros",
            [
                txn(
                    "-5",
                    date=date(2026, 10, 5),
                    category="",
                    source_file="oct.csv",
                    source_ref="o1",
                )
            ],
            [CashBalance("Migros", "CHF", Decimal(50), Decimal(45))],
            filename="oct.csv",
            month=date(2026, 10, 1),
        )
        staging.stage(conn, batch(oct_stmt, month=date(2026, 10, 1)), BUILT)
    finally:
        conn.close()

    gap = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": [], "commit": True, "allow_uncategorized": True},
        headers=_headers(site),
    )
    assert gap.status_code == 409
    assert gap.json()["errors"][0].startswith("Not committed:")
    assert _draft(site)["waiting"] == 1

    # Reconciled file on another account with invalid `unmatched` returns 409 Not committed.
    conn = db.connect(site.database)
    try:
        sep_stmt = statement(
            "revolut",
            [
                txn(
                    "-10",
                    account="Revolut EUR",
                    currency="EUR",
                    date=date(2026, 9, 5),
                    category="",
                    source_file="sep.tsv",
                    source_ref="s1",
                )
            ],
            [CashBalance("Revolut EUR", "EUR", Decimal(100), Decimal(90))],
            filename="sep.tsv",
            month=date(2026, 9, 1),
        )
        staging.stage(conn, batch(sep_stmt, month=date(2026, 9, 1)), BUILT)
    finally:
        conn.close()

    sep_id = next(f["id"] for f in _draft(site)["files"] if f["filename"] == "sep.tsv")
    bad_unmatched = site.app(imports=dataclasses.replace(site.setup, unmatched="NoSuchCategory"))
    refused = bad_unmatched.post(
        "/api/import/categories",
        json={
            "owner": "Lukas",
            "choices": [],
            "commit": True,
            "file_ids": [sep_id],
            "allow_uncategorized": True,
        },
        headers=_headers(site),
    )
    assert refused.status_code == 409
    assert refused.json()["errors"][0].startswith("Not committed:")


def test_sources_catalog_and_committed_count_are_exposed_on_sources_and_import(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected_names = [source.name for source in router.catalog()]

    monkeypatch.setattr(ocr, "is_available", lambda: True)
    catalog_res = site.client.get("/api/sources")
    assert catalog_res.status_code == 200
    catalog_body = catalog_res.json()
    assert catalog_body["errors"] == []
    assert catalog_body["ocr_available"] is True
    assert [item["name"] for item in catalog_body["sources"]] == expected_names
    by_name = {item["name"]: item for item in catalog_body["sources"]}
    assert by_name["axa"] == {
        "name": "axa",
        "label": "AXA pension certificate",
        "group": "pension",
        "formats": ["PDF (OCR)"],
        "ocr": True,
        "note_key": "ocr",
    }
    assert by_name["schwab"] == {
        "name": "schwab",
        "label": "Schwab Equity Awards transactions",
        "group": "broker",
        "formats": ["CSV"],
        "ocr": False,
        "note_key": "schwab",
    }
    assert by_name["migros"]["ocr"] is False
    assert by_name["migros"]["note_key"] is None

    # Reflects ocr_available=False and tracks committed count across /api/import.
    monkeypatch.setattr(ocr, "is_available", lambda: False)
    draft_before = _draft(site)
    assert draft_before["committed"] == 0
    assert draft_before["ocr_available"] is False
    assert draft_before["sources"] == catalog_body["sources"]

    # Read-only mode exposes /api/sources (200) while keeping /api/import disabled (404).
    copy = site.app(imports=site.setup, read_only=True)
    ro_sources = copy.get("/api/sources")
    assert ro_sources.status_code == 200
    assert ro_sources.json()["ocr_available"] is False
    assert [item["name"] for item in ro_sources.json()["sources"]] == expected_names
    assert copy.get("/api/import").status_code == 404

    # Committing a statement increments `committed` on /api/import immediately.
    _upload(site, "Migros.csv")
    draft_staged = _draft(site)
    choices = [
        {
            "ids": group["ids"],
            "category": _leaf(draft_staged, bool(group["incoming"])),
            "rule": False,
        }
        for group in draft_staged["groups"]
    ]
    commit_res = site.client.post(
        "/api/import/categories",
        json={"owner": "Lukas", "choices": choices, "commit": True},
        headers=_headers(site),
    )
    assert commit_res.status_code == 200
    draft_after = _draft(site)
    assert draft_after["committed"] == 1
    assert draft_after["files"] == []
