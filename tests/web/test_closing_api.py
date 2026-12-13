"""Closing an account and opening it again, through `/api/accounts/close` and `.../reopen`, and
marking one quiet through `/api/accounts/quiet`."""

from datetime import date
from decimal import Decimal

import pytest
from httpx2 import Response

from scrooge import months
from scrooge.models import CashBalance
from scrooge.storage import db
from tests.storage.helpers import AUGUST, OCTOBER, OWNER, SEPTEMBER, statement
from tests.test_networth import account, close, rate, spent
from tests.web.builders import Site

D = Decimal
END = "2026-09-30"


def _bank(site: Site, opening: str, *amounts: str) -> None:
    """Migros, committed for September: it opens with `opening` and books `amounts` on the 10th."""
    rows = [spent(amount, date(2026, 9, 10)) for amount in amounts]
    conn = db.connect(site.database)
    close(conn, account("migros", "Migros", "CHF", opening, *rows))
    conn.close()


def _broker(site: Site, chf: str, usd: str) -> None:
    """ACME, an invented broker, lists cash in francs and dollars in one statement."""
    balances = [
        CashBalance("ACME CHF", "CHF", D(chf), D(chf)),
        CashBalance("ACME USD", "USD", D(usd), D(usd)),
    ]
    made = statement("ibkr", (), balances, filename="ACME 2026-09.csv", month=SEPTEMBER)
    conn = db.connect(site.database)
    rate(conn, "USD", date(2026, 9, 1), "0.9")
    close(conn, made)
    conn.close()


def _closed(site: Site) -> list[tuple[str, date | None]]:
    conn = db.connect(site.database)
    try:
        return [(line.account, line.closed) for line in months.coverage(conn, OWNER)]
    finally:
        conn.close()


def _post(site: Site, what: str, **sent: object) -> Response:
    return site.client.post(f"/api/accounts/{what}", json=sent, headers={"X-Token": site.token})


def test_an_account_that_held_nothing_is_closed_and_opened_again(site: Site) -> None:
    _bank(site, "100", "-100")
    sent = {"owner": OWNER, "account": "Migros"}
    closed = _post(site, "close", **sent, day=END)
    assert (closed.status_code, closed.json()) == (200, {**sent, "errors": []})
    assert _closed(site) == [("Migros", date(2026, 9, 30))]
    assert site.client.get("/api/statements").json()["accounts"][0]["closed"] == END
    assert _post(site, "reopen", **sent).json() == {**sent, "errors": []}
    assert _closed(site) == [("Migros", None)]


def test_an_account_that_held_money_is_refused_with_the_reason(site: Site) -> None:
    _bank(site, "100", "-1")
    refused = _post(site, "close", owner=OWNER, account="Migros", day=END)
    assert refused.status_code == 409
    assert refused.json() == {
        "errors": [
            (
                "Migros of Lukas held 99.00 CHF at the end of 2026-09-30: "
                "close it on a day it held nothing."
            )
        ]
    }
    assert _closed(site) == [("Migros", None)]
    again = _post(site, "reopen", owner=OWNER, account="Migros")
    assert (again.status_code, again.json()["errors"]) == (409, ["Migros of Lukas is not closed."])
    unknown = _post(site, "close", owner=OWNER, account="Nowhere", day=END)
    assert unknown.json()["errors"] == ["Lukas has no account 'Nowhere'."]


def test_an_account_that_is_behind_is_closed_all_the_same(site: Site) -> None:
    conn = db.connect(site.database)
    rows = [spent("-100", date(2026, 8, 10))]
    close(conn, account("migros", "Migros", "CHF", "100", *rows, month=AUGUST), month=AUGUST)
    later = account("revolut", "Revolut", "CHF", "5", month=OCTOBER)
    close(conn, later, month=OCTOBER)  # two months on: Migros is behind
    conn.close()
    shown = {
        a["account"]: a["behind"] for a in site.client.get("/api/statements").json()["accounts"]
    }
    assert shown == {"Migros": True, "Revolut": False}
    assert _post(site, "close", owner=OWNER, account="Migros", day="2026-08-31").status_code == 200
    shown = {
        a["account"]: a["behind"] for a in site.client.get("/api/statements").json()["accounts"]
    }
    assert shown == {"Migros": False, "Revolut": False}
    assert site.client.get("/api/attention").json()["behind"] == []


def test_a_broker_is_closed_in_every_currency_or_in_none(site: Site) -> None:
    _broker(site, "0", "5")
    refused = _post(site, "close", owner=OWNER, account="ACME", day=END)
    assert "ACME USD of Lukas held" in refused.json()["errors"][0]
    assert _closed(site) == [("ACME CHF", None), ("ACME USD", None)]


def test_a_broker_is_closed_and_opened_again_in_every_currency(site: Site) -> None:
    _broker(site, "0", "0")
    assert _post(site, "close", owner=OWNER, account="ACME", day=END).status_code == 200
    closed = date(2026, 9, 30)
    assert _closed(site) == [("ACME CHF", closed), ("ACME USD", closed)]
    assert site.client.get("/api/statements").json()["accounts"][0]["closed"] == END
    assert _post(site, "reopen", owner=OWNER, account="ACME").status_code == 200
    assert _closed(site) == [("ACME CHF", None), ("ACME USD", None)]
    # Closing one currency moves it out of the 2-currency group; reopening it reunites the broker.
    assert _post(site, "close", owner=OWNER, account="ACME USD", day=END).status_code == 200
    listed = site.client.get("/api/statements").json()["accounts"]
    assert [(a["account"], a["closed"], a["parts"]) for a in listed] == [
        ("ACME CHF", None, ["ACME CHF"]),
        ("ACME USD", END, ["ACME USD"]),
    ]
    assert _post(site, "reopen", owner=OWNER, account="ACME USD").status_code == 200
    assert _closed(site) == [("ACME CHF", None), ("ACME USD", None)]
    [reunited] = site.client.get("/api/statements").json()["accounts"]
    assert (reunited["account"], reunited["parts"]) == ("ACME", ["ACME CHF", "ACME USD"])


def test_closing_one_sub_account_of_three_currency_broker_splits_and_allows_parent_close(
    site: Site,
) -> None:
    balances = [
        CashBalance("IBKR CHF", "CHF", D("0"), D("0")),
        CashBalance("IBKR EUR", "EUR", D("0"), D("0")),
        CashBalance("IBKR JPY", "JPY", D("0"), D("0")),
    ]
    made = statement("ibkr", (), balances, filename="IBKR 2026-09.csv", month=SEPTEMBER)
    conn = db.connect(site.database)
    rate(conn, "EUR", date(2026, 9, 1), "0.95")
    rate(conn, "JPY", date(2026, 9, 1), "0.006")
    close(conn, made)
    conn.close()

    # Closing IBKR JPY moves it out of open IBKR's parts/sub_accounts into Closed accounts.
    early = "2026-09-20"
    assert _post(site, "close", owner=OWNER, account="IBKR JPY", day=early).status_code == 200
    listed = site.client.get("/api/statements").json()["accounts"]
    assert [(a["account"], a["closed"], a["parts"]) for a in listed] == [
        ("IBKR", None, ["IBKR CHF", "IBKR EUR"]),
        ("IBKR JPY", early, ["IBKR JPY"]),
    ]
    assert [s["account"] for s in listed[0]["sub_accounts"]] == ["IBKR CHF", "IBKR EUR"]
    assert listed[1]["sub_accounts"] == []

    # Reopening IBKR JPY returns it to the active IBKR group.
    assert _post(site, "reopen", owner=OWNER, account="IBKR JPY").status_code == 200
    [reopened] = site.client.get("/api/statements").json()["accounts"]
    assert reopened["parts"] == ["IBKR CHF", "IBKR EUR", "IBKR JPY"]

    # Closing open IBKR while IBKR JPY is already closed closes only the remaining open parts
    # and groups all three under one closed IBKR parent row.
    assert _post(site, "close", owner=OWNER, account="IBKR JPY", day=early).status_code == 200
    assert _post(site, "close", owner=OWNER, account="IBKR", day=END).status_code == 200
    assert _closed(site) == [
        ("IBKR CHF", date(2026, 9, 30)),
        ("IBKR EUR", date(2026, 9, 30)),
        ("IBKR JPY", date(2026, 9, 20)),
    ]
    [closed_parent] = site.client.get("/api/statements").json()["accounts"]
    assert (closed_parent["account"], closed_parent["closed"], closed_parent["parts"]) == (
        "IBKR",
        END,
        ["IBKR CHF", "IBKR EUR", "IBKR JPY"],
    )


def test_separate_file_revolut_closes_whole_parent_or_individual_sub_account(site: Site) -> None:
    conn = db.connect(site.database)
    rate(conn, "EUR", date(2026, 9, 1), "0.90")
    close(
        conn,
        account("revolut", "Revolut CHF", "CHF", "0", month=SEPTEMBER),
        account("revolut", "Revolut EUR", "EUR", "0", month=SEPTEMBER),
        month=SEPTEMBER,
    )
    conn.close()

    # Closing individual sub-account moves it out into a standalone closed row; the sole remaining
    # open currency stays standalone open until the closed currency is reopened.
    assert _post(site, "close", owner=OWNER, account="Revolut EUR", day=END).status_code == 200
    assert _closed(site) == [("Revolut CHF", None), ("Revolut EUR", date(2026, 9, 30))]
    listed = site.client.get("/api/statements").json()["accounts"]
    assert [(a["account"], a["closed"], a["parts"], a["sub_accounts"]) for a in listed] == [
        ("Revolut CHF", None, ["Revolut CHF"], []),
        ("Revolut EUR", END, ["Revolut EUR"], []),
    ]
    assert _post(site, "reopen", owner=OWNER, account="Revolut EUR").status_code == 200
    assert _closed(site) == [("Revolut CHF", None), ("Revolut EUR", None)]
    [reunited] = site.client.get("/api/statements").json()["accounts"]
    assert (reunited["account"], reunited["parts"]) == ("Revolut", ["Revolut CHF", "Revolut EUR"])

    # Closing parent closes all currencies atomically; reopening parent reopens all.
    assert _post(site, "close", owner=OWNER, account="Revolut", day=END).status_code == 200
    assert _closed(site) == [("Revolut CHF", date(2026, 9, 30)), ("Revolut EUR", date(2026, 9, 30))]
    assert site.client.get("/api/statements").json()["accounts"][0]["closed"] == END
    assert _post(site, "reopen", owner=OWNER, account="Revolut").status_code == 200
    assert _closed(site) == [("Revolut CHF", None), ("Revolut EUR", None)]


@pytest.mark.parametrize(
    "sent",
    [
        {"owner": OWNER, "account": "Migros"},
        {"owner": OWNER, "account": "Migros", "day": "30/09/2026"},
        {"owner": OWNER, "account": "Migros", "day": 5},
        {"owner": 1, "account": "Migros", "day": END},
        {"account": "Migros", "day": END},
    ],
)
def test_a_close_without_an_owner_an_account_and_a_day_is_refused(
    site: Site, sent: dict[str, object]
) -> None:
    refused = _post(site, "close", **sent)
    assert refused.status_code == 400
    assert "Send the owner, the account and the day" in refused.json()["errors"][0]


def test_a_reopen_without_an_owner_and_an_account_is_refused(site: Site) -> None:
    assert _post(site, "reopen", owner=OWNER).status_code == 400
    headers = {"X-Token": site.token}
    assert (
        site.client.post("/api/accounts/reopen", content="[1]", headers=headers).status_code == 400
    )
    assert site.client.post("/api/accounts/close", content="{", headers=headers).status_code == 400


def test_only_these_pages_may_change_an_account(site: Site) -> None:
    _bank(site, "100", "-100")
    sent = {"owner": OWNER, "account": "Migros", "day": END}
    copy = site.app(read_only=True)
    for what in ("close", "reopen", "quiet"):
        path = f"/api/accounts/{what}"
        assert site.client.post(path, json=sent).status_code == 403
        assert site.client.post(path, json=sent, headers={"X-Token": "other"}).status_code == 403
        foreign = {"X-Token": site.token, "Origin": "https://elsewhere.example"}
        assert site.client.post(path, json=sent, headers=foreign).status_code == 403
        assert site.client.get(path).status_code == 405
        assert copy.post(path, json=sent, headers={"X-Token": site.token}).status_code == 403
    assert _closed(site) == [("Migros", None)]


def _quiet(site: Site) -> list[tuple[str, bool]]:
    conn = db.connect(site.database)
    try:
        return [(line.account, line.quiet) for line in months.coverage(conn, OWNER)]
    finally:
        conn.close()


def test_a_currency_is_marked_quiet_alone_and_a_broker_with_all_of_them(site: Site) -> None:
    _broker(site, "100", "50")
    usd = {"owner": OWNER, "account": "ACME USD"}
    assert _post(site, "quiet", **usd, quiet=True).json() == {**usd, "errors": []}
    assert _quiet(site) == [("ACME CHF", False), ("ACME USD", True)]
    [listed] = site.client.get("/api/statements").json()["accounts"]
    assert listed["quiet"] is False
    assert listed["can_quiet"] is True
    assert [(sub["account"], sub["quiet"], sub["can_quiet"]) for sub in listed["sub_accounts"]] == [
        ("ACME CHF", False, True),
        ("ACME USD", True, True),
    ]
    broker = {"owner": OWNER, "account": "ACME"}
    assert _post(site, "quiet", **broker, quiet=True).json() == {**broker, "errors": []}
    assert _quiet(site) == [("ACME CHF", True), ("ACME USD", True)]
    assert site.client.get("/api/statements").json()["accounts"][0]["quiet"] is True
    again = _post(site, "quiet", **broker, quiet=True)
    assert again.status_code == 409
    assert "ACME CHF of Lukas is quiet already" in again.json()["errors"][0]
    assert _post(site, "quiet", **broker, quiet=False).json() == {**broker, "errors": []}
    assert _quiet(site) == [("ACME CHF", False), ("ACME USD", False)]


@pytest.mark.parametrize(
    "sent",
    [
        {"owner": OWNER, "account": "Migros"},
        {"owner": OWNER, "account": "Migros", "quiet": "yes"},
        {"owner": OWNER, "quiet": True},
        {"account": "Migros", "quiet": True},
    ],
)
def test_a_quiet_without_an_owner_an_account_and_true_or_false_is_refused(
    site: Site, sent: dict[str, object]
) -> None:
    refused = _post(site, "quiet", **sent)
    assert refused.status_code == 400
    assert "Send the owner, the account and quiet" in refused.json()["errors"][0]


def test_finpension_reports_can_quiet_false_and_allows_unsetting_legacy_quiet_flag(
    site: Site,
) -> None:
    conn = db.connect(site.database)
    close(conn, account("finpension", "Finpension 3a", "CHF", "100", month=SEPTEMBER))
    # Simulate a legacy database row previously marked quiet.
    conn.execute("UPDATE accounts SET quiet = 1 WHERE name = 'Finpension 3a'")
    conn.commit()
    conn.close()

    [fin] = site.client.get("/api/statements").json()["accounts"]
    assert (fin["account"], fin["source"], fin["can_quiet"], fin["quiet"]) == (
        "Finpension 3a",
        "finpension",
        False,
        True,
    )

    cleared = _post(site, "quiet", owner=OWNER, account="Finpension 3a", quiet=False)
    assert cleared.status_code == 200
    [after] = site.client.get("/api/statements").json()["accounts"]
    assert (after["can_quiet"], after["quiet"]) == (False, False)


def test_dust_close_prompts_allow_dust_and_succeeds_when_confirmed(site: Site) -> None:
    balances = [
        CashBalance("IBKR CHF", "CHF", D("100"), D("100")),
        CashBalance("IBKR JPY", "JPY", D("1"), D("1")),
    ]
    made = statement("ibkr", (), balances, filename="IBKR 2026-09.csv", month=SEPTEMBER)
    conn = db.connect(site.database)
    rate(conn, "JPY", date(2026, 9, 1), "0.006")
    close(conn, made)
    conn.close()

    refused = _post(site, "close", owner=OWNER, account="IBKR JPY", day=END)
    assert refused.status_code == 409
    body = refused.json()
    assert body["allow_dust"] is True
    assert "IBKR JPY of Lukas held 1.00 JPY" in body["errors"][0]
    assert _closed(site) == [("IBKR CHF", None), ("IBKR JPY", None)]

    confirmed = _post(site, "close", owner=OWNER, account="IBKR JPY", day=END, allow_dust=True)
    assert confirmed.status_code == 200
    assert confirmed.json() == {"owner": OWNER, "account": "IBKR JPY", "errors": []}
    assert _closed(site) == [("IBKR CHF", None), ("IBKR JPY", date(2026, 9, 30))]


def test_non_dust_and_mixed_parent_refuse_without_allow_dust_flag(site: Site) -> None:
    _broker(site, "0.01", "5")
    refused = _post(site, "close", owner=OWNER, account="ACME", day=END)
    assert refused.status_code == 409
    body = refused.json()
    assert "allow_dust" not in body
    assert "ACME USD of Lukas held 5.00 USD" in body["errors"][0]
    assert _closed(site) == [("ACME CHF", None), ("ACME USD", None)]


@pytest.mark.parametrize("bad_allow_dust", ["yes", 1, None, []])
def test_non_boolean_allow_dust_is_refused_with_400(site: Site, bad_allow_dust: object) -> None:
    _bank(site, "100", "-100")
    refused = _post(
        site, "close", owner=OWNER, account="Migros", day=END, allow_dust=bad_allow_dust
    )
    assert refused.status_code == 400
    assert "allow_dust" in refused.json()["errors"][0]
