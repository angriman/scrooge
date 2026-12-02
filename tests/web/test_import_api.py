"""The import of the app's own pages, through `/api/import`: from the files to what is
committed."""

import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from scrooge import categories, classification
from scrooge.web import app as webapp
from scrooge.web import uploads as uploads_
from tests.conftest import INSTRUMENTS_YAML, MATURED
from tests.fakes import FakeMaturities
from tests.storage.helpers import PEOPLE
from tests.web.builders import CLICKED, Site
from tests.web.test_maturity_lookup import BILL, MATURES, undated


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
