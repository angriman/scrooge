from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from scrooge import categories
from scrooge.models import Kind
from scrooge.storage import db, originals, store
from scrooge.web import app as webapp
from tests.storage.helpers import OWNER, PARTNER, txn
from tests.web.builders import BUILT, SITE, close

SPAN = (date(2025, 7, 1), date(2026, 8, 31))  # fourteen months, the last one over
SHOP = "KONSUM-1 ZUERICH"
USD = {"account": "IBKR USD", "currency": "USD", "source_file": "ibkr.csv"}


def month(n: int, day: int) -> date:
    """The `day` of the `n`th month of SPAN."""
    return date(2025 + (6 + n) // 12, (6 + n) % 12 + 1, day)


LUKAS = [
    *(txn("-100", date=month(n, 5), source_ref=f"f{n}", counterparty=SHOP) for n in range(14)),
    *(
        txn(
            "6000",
            date=month(n, 25),
            source_ref=f"p{n}",
            kind=Kind.INCOME,
            category=categories.SALARY,
        )
        for n in range(14)
    ),
    txn("-30", date=date(2026, 8, 9), source_ref="1", counterparty="Coop-3 Bern"),
]
LUKAS_USD = [
    txn(
        "-10",
        date=date(2026, 3, 2),
        source_ref="1",
        kind=Kind.COMMISSION,
        category=categories.FEES,
        **USD,
    ),
    txn(
        "-10",
        date=date(2026, 3, 2),
        source_ref="2",
        kind=Kind.TRANSFER,
        category=categories.OWN_TRANSFER,
        **USD,
    ),
]
LUKAS_BANK_FEE = [
    txn(
        "-10",
        date=date(2026, 3, 2),
        source_ref="1",
        kind=Kind.COMMISSION,
        category=categories.FEES,
        account="Revolut USD",
        currency="USD",
        source_file="revolut.tsv",
    ),
]
ANNA = [txn("-60", date=date(2026, 8, 12), source_ref="1", counterparty=SHOP)]


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    path: Path = tmp_path_factory.mktemp("transactions-context") / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    close(
        conn,
        OWNER,
        SPAN,
        ("migros", LUKAS),
        ("ibkr", LUKAS_USD),
        ("revolut", LUKAS_BANK_FEE),
    )
    close(conn, PARTNER, (date(2026, 8, 1), SPAN[1]), ("migros", ANNA))
    store.set_rate(conn, SPAN[0], "USD", Decimal("0.80"), source="fetched:yahoo")
    store.set_rate(conn, SPAN[0], "EUR", Decimal("0.95"), source="fetched:yahoo")
    conn.close()
    return TestClient(webapp.create_app(path), base_url=SITE)


def asked(client: TestClient, **params: str) -> dict[str, object]:
    response = client.get("/api/transactions/context", params={"currency": "CHF", **params})
    assert response.status_code == 200, response.text
    sent: dict[str, object] = response.json()
    return sent


def test_a_category_is_its_last_two_years_its_usual_month_and_its_merchants(
    client: TestClient,
) -> None:
    sent = asked(client, owner=OWNER, category=categories.GROUP_FOOD)
    months = sent.pop("months")
    assert isinstance(months, list)
    assert len(months) == 24
    assert months[0] == {"month": "2024-09", "amount": "0.00"}
    assert months[10] == {"month": "2025-07", "amount": "100.00"}
    assert months[-1] == {"month": "2026-08", "amount": "130.00"}
    assert sent == {
        "kind": "category",
        "key": "food",
        "name": "Food",
        "currency": "CHF",
        "earned": False,
        "net": False,
        "dual_side": False,
        "range_first": None,
        "range_last": None,
        "period": None,
        "leaves": None,
        "usual": "100.00",
        "this_month": "130.00",
        "through": "2026-08-31",
        "partial": False,
        "merchants": [
            {"name": "KONSUM ZUERICH", "amount": "1400.00", "count": 14},
            {"name": "Coop Bern", "amount": "30.00", "count": 1},
        ],
        "balance": None,
        "transactions": None,
        "total_transactions": None,
        "errors": [],
    }


def test_an_income_category_is_money_earned(client: TestClient) -> None:
    sent = asked(client, owner=OWNER, category=categories.SALARY)
    assert (sent["earned"], sent["usual"], sent["this_month"]) == (True, "6000.00", "6000.00")


def test_a_merchant_is_named_as_the_cash_flow_names_it(client: TestClient) -> None:
    sent = asked(client, owner=OWNER, merchant="Konsum Zuerich", text="ignored")
    assert (sent["kind"], sent["name"], sent["this_month"]) == (
        "merchant",
        "KONSUM ZUERICH",
        "100.00",
    )
    assert (sent["merchants"], sent["balance"]) == (None, None)
    assert sent["total_transactions"] == 14
    txns = sent["transactions"]
    assert isinstance(txns, list)
    assert len(txns) == 8
    assert (txns[0]["date"], txns[0]["amount"], txns[0]["category"], txns[0]["owner"]) == (
        "2026-08-05",
        "-100",
        "Groceries",
        OWNER,
    )
    # Localized category label in Italian.
    italian = asked(client, owner=OWNER, merchant="Konsum Zuerich", lang="it")
    assert isinstance(italian["transactions"], list)
    assert italian["transactions"][0]["category"] == "Spesa"
    # Both people together: Anna's too, and no usual month before twelve of hers.
    both = asked(client, merchant="Konsum Zuerich")
    assert (both["this_month"], both["usual"], both["total_transactions"]) == ("160.00", None, 15)
    assert isinstance(both["transactions"], list)
    assert [(row["date"], row["owner"], row["amount"]) for row in both["transactions"][:2]] == [
        ("2026-08-12", PARTNER, "-60"),
        ("2026-08-05", OWNER, "-100"),
    ]
    # Unknown merchant returns empty transactions list and 0 total.
    unknown = asked(client, owner=OWNER, merchant="Nowhere")
    assert (unknown["transactions"], unknown["total_transactions"]) == ([], 0)


def test_an_account_is_its_net_flow_and_what_it_holds(client: TestClient) -> None:
    sent = asked(client, owner=OWNER, account="IBKR USD")
    months = sent["months"]
    assert isinstance(months, list)
    # 10 dollars moved out at 0.80; the fee is what the money cost, not money taken out.
    assert months[18] == {"month": "2026-03", "amount": "-8.00"}
    assert (sent["net"], sent["earned"]) == (True, False)
    assert (sent["balance"], sent["merchants"], sent["usual"]) == ("-16.00", None, "0.00")
    assert (sent["transactions"], sent["total_transactions"]) == (None, None)
    # The salary less the shops: money put aside every month.
    shop = asked(client, owner=OWNER, account="Migros")
    assert (shop["usual"], shop["this_month"]) == ("5900.00", "5870.00")


def test_a_missing_rate_leaves_the_figures_out_and_says_why(client: TestClient) -> None:
    sent = asked(client, owner=OWNER, account="IBKR USD", currency="GBP")
    assert (sent["name"], sent["months"], sent["usual"], sent["balance"]) == (
        "IBKR USD",
        [],
        None,
        None,
    )
    errors = sent["errors"]
    assert isinstance(errors, list)
    assert errors
    assert all("GBP" in error for error in errors)


@pytest.mark.parametrize(
    ("params", "error"),
    [
        ({}, "Ask for exactly one of category, merchant and account."),
        (
            {"category": categories.GROUP_HOME, "merchant": "Coop"},
            "Ask for exactly one of category, merchant and account.",
        ),
        ({"category": "Alimentar"}, "No category named 'Alimentar'."),
        ({"account": "IBKR USD", "owner": PARTNER}, "No account named 'IBKR USD' of Anna."),
        ({"merchant": "Coop", "owner": "Nobody"}, "No owner named 'Nobody'."),
        ({"merchant": "Coop", "currency": "XYZ"}, "'XYZ' is not one of EUR, CHF, USD, GBP, JPY."),
        (
            {"category": categories.GROUP_FOOD, "side": "other"},
            "'other' is not expenses or income.",
        ),
        (
            {"category": categories.GROUP_FOOD, "sort": "random"},
            "'random' is not latest or largest.",
        ),
        (
            {"category": categories.GROUP_FOOD, "from": "2026-08", "to": "2026-01"},
            "'from' must not be after 'to'.",
        ),
    ],
)
def test_what_cannot_be_read_is_a_400_with_a_sentence(
    client: TestClient, params: dict[str, str], error: str
) -> None:
    response = client.get("/api/transactions/context", params={"currency": "CHF", **params})
    assert (response.status_code, response.json()) == (400, {"errors": [error]})


def test_the_transactions_can_be_cut_to_a_merchant(client: TestClient) -> None:
    sent = client.get("/api/transactions", params={"merchant": "coop bern"}).json()
    assert sent["count"] == 1
    assert sent["rows"][0]["counterparty"] == "Coop-3 Bern"


def test_a_merchant_named_after_its_account_lists_only_what_was_spent(client: TestClient) -> None:
    # The salary names nobody, so it is Migros's, but nothing was spent there.
    salary = client.get("/api/transactions", params={"merchant": "migros", "owner": OWNER})
    assert (salary.json()["count"], salary.json()["totals"]) == (0, [])
    # Broker commissions reduce investment income rather than appearing as a spending merchant.
    broker_fee = client.get("/api/transactions", params={"merchant": "ibkr usd"}).json()
    assert (broker_fee["count"], broker_fee["totals"]) == (0, [])
    # A bank fee is the account's, as on the cash flow.
    fee = client.get("/api/transactions", params={"merchant": "revolut usd"}).json()
    assert fee["totals"] == [
        {
            "currency": "USD",
            "count": 1,
            "total": "-10",
            "money_in": "0",
            "money_out": "-10",
            "cashflow_in": "0",
            "cashflow_out": "-10",
            "transfer_in": "0",
            "transfer_out": "0",
            "transfers": "0",
            "transfer_count": 0,
        }
    ]


def test_transaction_rows_send_canonical_merchant_and_category_context(
    client: TestClient,
) -> None:
    rows = client.get("/api/transactions", params={"owner": OWNER}).json()["rows"]
    coop = next(r for r in rows if r["counterparty"] == "Coop-3 Bern")
    assert (coop["merchant"], coop["category_context"]) == ("Coop Bern", True)

    bank_fee = next(r for r in rows if r["account"] == "Revolut USD" and r["kind"] == "commission")
    assert (bank_fee["merchant"], bank_fee["category_context"]) == ("Revolut USD", True)

    broker_fee = next(r for r in rows if r["account"] == "IBKR USD" and r["kind"] == "commission")
    assert (broker_fee["merchant"], broker_fee["category_context"]) == (None, True)

    salary = next(r for r in rows if r["kind"] == "income")
    assert (salary["merchant"], salary["category_context"]) == (None, True)

    transfer = next(r for r in rows if r["kind"] == "transfer")
    assert (transfer["merchant"], transfer["category_context"]) == (None, False)


def test_transaction_row_context_excludes_inter_person_household_and_investment_principal(
    tmp_path: Path,
) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    lukas_migros = [
        txn("-50", date=date(2026, 8, 5), source_ref="1", counterparty="ANNA MEIER"),
        txn(
            "-100",
            date=date(2026, 8, 8),
            source_ref="4",
            kind=Kind.INTERNAL,
            category=None,
        ),
        txn(
            "-20",
            date=date(2026, 8, 9),
            source_ref="5",
            kind=Kind.EXPENSE,
            category=categories.OWN_TRANSFER,
        ),
    ]
    lukas_ibkr = [
        txn(
            "-500",
            date=date(2026, 8, 6),
            source_ref="2",
            kind=Kind.SECURITY_TRADE,
            category=categories.INVESTMENTS,
            **USD,
        ),
        txn(
            "40",
            date=date(2026, 8, 7),
            source_ref="3",
            kind=Kind.TRADING,
            category=categories.TRADING,
            **USD,
        ),
    ]
    close(
        conn,
        OWNER,
        (date(2026, 8, 1), date(2026, 8, 31)),
        ("migros", lukas_migros),
        ("ibkr", lukas_ibkr),
    )
    close(
        conn,
        PARTNER,
        (date(2026, 8, 1), date(2026, 8, 31)),
        ("migros", [txn("50", date=date(2026, 8, 5), source_ref="1", counterparty="LUKAS MEIER")]),
    )
    conn.close()
    app_client = TestClient(webapp.create_app(path), base_url=SITE)

    # Household view drops inter-person spending from merchant context; single-owner view keeps it.
    household_rows = app_client.get("/api/transactions").json()["rows"]
    to_partner_household = next(
        r for r in household_rows if r["owner"] == OWNER and r["counterparty"] == "ANNA MEIER"
    )
    assert to_partner_household["merchant"] is None
    lukas_only = app_client.get("/api/transactions", params={"owner": OWNER}).json()["rows"]
    to_partner_single = next(r for r in lukas_only if r["counterparty"] == "ANNA MEIER")
    assert to_partner_single["merchant"] == "ANNA MEIER"

    # Investment principal, internal, and transfer-side rows have no category context; Trading does.
    by_kind = {r["kind"]: r for r in lukas_only if r["counterparty"] != "ANNA MEIER"}
    assert by_kind["security_trade"]["category_context"] is False
    assert by_kind["trading"]["category_context"] is True
    assert by_kind["internal"]["category_context"] is False
    assert by_kind["expense"]["category_context"] is False  # categorized as own_transfer


def test_context_api_disambiguates_dual_side_category_with_side_param(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    span = (date(2026, 8, 1), date(2026, 8, 31))
    rows = [
        txn(
            "-45",
            date=date(2026, 8, 4),
            source_ref="1",
            kind=Kind.EXPENSE,
            category=categories.UNSORTED,
            counterparty="Corner Shop",
        ),
        txn(
            "90",
            date=date(2026, 8, 10),
            source_ref="2",
            kind=Kind.INCOME,
            category=categories.UNSORTED,
            counterparty="Side Gig",
        ),
    ]
    close(conn, OWNER, span, ("migros", rows))
    conn.close()
    app_client = TestClient(webapp.create_app(path), base_url=SITE)

    spent = asked(app_client, owner=OWNER, category=categories.UNSORTED, side="expenses")
    assert (spent["earned"], spent["this_month"]) == (False, "45.00")

    earned = asked(app_client, owner=OWNER, category=categories.UNSORTED, side="income")
    assert (earned["earned"], earned["this_month"]) == (True, "90.00")


def test_context_api_income_payer_and_dual_side_merchant(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    span = (date(2026, 8, 1), date(2026, 8, 31))
    rows = [
        txn(
            "5200",
            date=date(2026, 8, 25),
            source_ref="1",
            kind=Kind.INCOME,
            category=categories.SALARY,
            counterparty="ACME SWITZERLAND GMBH",
        ),
        txn(
            "-60",
            date=date(2026, 8, 4),
            source_ref="2",
            kind=Kind.EXPENSE,
            category=categories.GROCERIES,
            counterparty="Dual Party",
        ),
        txn(
            "250",
            date=date(2026, 8, 15),
            source_ref="3",
            kind=Kind.INCOME,
            category=categories.SALARY,
            counterparty="Dual Party",
        ),
    ]
    close(conn, OWNER, span, ("migros", rows))
    conn.close()
    app_client = TestClient(webapp.create_app(path), base_url=SITE)

    # Income-only payer works both without and with side=income.
    payer_auto = asked(app_client, owner=OWNER, merchant="ACME SWITZERLAND GMBH")
    assert (payer_auto["earned"], payer_auto["this_month"], payer_auto["total_transactions"]) == (
        True,
        "5200.00",
        1,
    )
    assert isinstance(payer_auto["transactions"], list)
    assert payer_auto["transactions"][0]["amount"] == "5200"
    payer_explicit = asked(app_client, owner=OWNER, merchant="ACME SWITZERLAND GMBH", side="income")
    assert (
        payer_explicit["earned"],
        payer_explicit["this_month"],
        payer_explicit["total_transactions"],
    ) == (True, "5200.00", 1)
    payer_expenses = asked(
        app_client, owner=OWNER, merchant="ACME SWITZERLAND GMBH", side="expenses"
    )
    assert (payer_expenses["transactions"], payer_expenses["total_transactions"]) == ([], 0)

    # Dual-side merchant defaults to spending and disambiguates via side param.
    dual_default = asked(app_client, owner=OWNER, merchant="Dual Party")
    assert (
        dual_default["earned"],
        dual_default["this_month"],
        dual_default["total_transactions"],
    ) == (False, "60.00", 1)
    assert isinstance(dual_default["transactions"], list)
    assert dual_default["transactions"][0]["amount"] == "-60"
    dual_income = asked(app_client, owner=OWNER, merchant="Dual Party", side="income")
    assert (
        dual_income["earned"],
        dual_income["this_month"],
        dual_income["total_transactions"],
    ) == (True, "250.00", 1)
    assert isinstance(dual_income["transactions"], list)
    assert dual_income["transactions"][0]["amount"] == "250"
    dual_expenses = asked(app_client, owner=OWNER, merchant="Dual Party", side="expenses")
    assert (
        dual_expenses["earned"],
        dual_expenses["this_month"],
        dual_expenses["total_transactions"],
    ) == (False, "60.00", 1)

    # Missing-rate fallback preserves earned=True and keeps transactions=None.
    missing = asked(
        app_client, owner=OWNER, merchant="ACME SWITZERLAND GMBH", side="income", currency="GBP"
    )
    assert (
        missing["earned"],
        missing["months"],
        missing["transactions"],
        missing["total_transactions"],
    ) == (True, [], None, None)
    assert missing["errors"]


def test_multi_currency_parent_account_filter_and_context(tmp_path: Path) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    close(
        conn,
        OWNER,
        (date(2026, 8, 1), date(2026, 8, 31)),
        (
            "revolut",
            [
                txn(
                    "-50",
                    date=date(2026, 8, 5),
                    account="Revolut CHF",
                    currency="CHF",
                    source_file="rev_chf.tsv",
                    source_ref="r1",
                )
            ],
        ),
        (
            "revolut",
            [
                txn(
                    "-100",
                    date=date(2026, 8, 10),
                    account="Revolut EUR",
                    currency="EUR",
                    source_file="rev_eur.tsv",
                    source_ref="r2",
                )
            ],
        ),
    )
    store.set_rate(conn, date(2026, 8, 1), "EUR", Decimal("0.90"), source="fetched:yahoo")
    conn.close()
    app_client = TestClient(webapp.create_app(path), base_url=SITE)

    listed = app_client.get("/api/transactions", params={"owner": OWNER, "account": "Revolut"})
    assert listed.status_code == 200
    body = listed.json()
    assert body["count"] == 2
    assert {r["account"] for r in body["rows"]} == {"Revolut CHF", "Revolut EUR"}
    assert body["choices"]["account_groups"] == [
        {"name": "Revolut", "parts": ["Revolut CHF", "Revolut EUR"]}
    ]

    ctx = app_client.get(
        "/api/transactions/context",
        params={"owner": OWNER, "account": "Revolut", "currency": "CHF"},
    ).json()
    # -50 CHF + (-100 EUR * 0.90) = -140.00 CHF combined monthly flow and balance.
    assert (ctx["kind"], ctx["name"], ctx["this_month"], ctx["balance"]) == (
        "account",
        "Revolut",
        "-140.00",
        "-140.00",
    )

    eur_ctx = app_client.get(
        "/api/transactions/context",
        params={"owner": OWNER, "account": "Revolut EUR", "currency": "CHF"},
    ).json()
    assert (eur_ctx["name"], eur_ctx["this_month"], eur_ctx["balance"]) == (
        "Revolut EUR",
        "-90.00",
        "-90.00",
    )


def test_merchant_context_links_kept_originals_and_works_in_read_only_mode(
    tmp_path: Path,
) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    close(
        conn,
        OWNER,
        (date(2026, 8, 1), date(2026, 8, 31)),
        ("migros", [txn("-42", date=date(2026, 8, 15), source_ref="1", counterparty=SHOP)]),
    )
    file_id, digest = conn.execute("SELECT id, sha256 FROM statement_files").fetchone()
    conn.close()

    app_client = TestClient(webapp.create_app(path), base_url=SITE)
    before = asked(app_client, owner=OWNER, merchant="Konsum Zuerich")
    assert isinstance(before["transactions"], list)
    assert before["transactions"][0]["original"] is None

    folder = originals.folder_of(path)
    folder.mkdir()
    (folder / f"{digest}.csv").write_bytes(b"statement bytes")

    after = asked(app_client, owner=OWNER, merchant="Konsum Zuerich")
    assert isinstance(after["transactions"], list)
    original_url = after["transactions"][0]["original"]
    assert isinstance(original_url, str)
    assert original_url.endswith(f"/statements/{file_id}/original")
    download = app_client.get(f"/statements/{file_id}/original")
    assert download.status_code == 200
    assert download.content == b"statement bytes"

    # Read-only mode serves merchant context transactions normally.
    ro_client = TestClient(webapp.create_app(path, read_only=True), base_url=SITE)
    ro_sent = asked(ro_client, owner=OWNER, merchant="Konsum Zuerich")
    assert ro_sent["total_transactions"] == 1
    assert isinstance(ro_sent["transactions"], list)
    assert ro_sent["transactions"][0]["amount"] == "-42"


def test_scoped_context_api_returns_localized_leaves_period_transactions_and_read_only_parity(
    tmp_path: Path,
) -> None:
    path = tmp_path / "scrooge.db"
    conn = db.connect(path)
    db.migrate(conn, BUILT)
    rows = [
        txn(
            "-1500",
            date=date(2025, 1, 5),
            source_ref="r0",
            category=categories.RENT,
            counterparty="Landlord AG",
        ),
        txn(
            "-1500",
            date=date(2025, 11, 1),
            source_ref="r1",
            category=categories.RENT,
            counterparty="Landlord AG",
        ),
        txn(
            "-1600",
            date=date(2026, 2, 1),
            source_ref="r2",
            category=categories.RENT,
            counterparty="Landlord AG",
        ),
        txn(
            "-180",
            date=date(2026, 2, 10),
            source_ref="u1",
            category=categories.UTILITIES,
            counterparty="EWZ",
        ),
    ]
    close(conn, OWNER, (date(2025, 1, 1), date(2026, 2, 28)), ("migros", rows))
    file_id, digest = conn.execute("SELECT id, sha256 FROM statement_files").fetchone()
    conn.close()
    folder = originals.folder_of(path)
    folder.mkdir()
    (folder / f"{digest}.csv").write_bytes(b"home statement")

    app_client = TestClient(webapp.create_app(path), base_url=SITE)
    sent = asked(
        app_client,
        owner=OWNER,
        category=categories.GROUP_HOME,
        **{"from": "2026-01-01", "to": "2026-02-28", "sort": "largest"},
    )
    assert (sent["key"], sent["name"], sent["dual_side"]) == ("home", "Home", False)
    assert (sent["range_first"], sent["range_last"]) == ("2026-01-01", "2026-02-28")
    assert sent["period"] == {
        "first": "2026-01-01",
        "last": "2026-02-28",
        "total": "1780.00",
        "count": 2,
        "monthly": "890.00",
        "usual": "0.00",
        "year_before": "1500.00",
    }
    assert sent["leaves"] == [
        {"key": "rent", "name": "Rent", "count": 1, "amount": "1600.00"},
        {"key": "utilities", "name": "Utilities", "count": 1, "amount": "180.00"},
    ]
    assert sent["total_transactions"] == 2
    txns = sent["transactions"]
    assert isinstance(txns, list)
    assert [row["amount"] for row in txns] == ["-1600", "-180"]
    assert isinstance(txns[0]["original"], str)
    assert txns[0]["original"].endswith(f"/statements/{file_id}/original")

    # Italian localization translates parent name and leaf names.
    it_sent = asked(
        app_client,
        owner=OWNER,
        category=categories.GROUP_HOME,
        lang="it",
        **{"from": "2026-01-01", "to": "2026-02-28", "sort": "latest"},
    )
    assert it_sent["name"] == "Casa"
    assert it_sent["leaves"] == [
        {"key": "rent", "name": "Affitto", "count": 1, "amount": "1600.00"},
        {"key": "utilities", "name": "Utenze", "count": 1, "amount": "180.00"},
    ]
    assert isinstance(it_sent["transactions"], list)
    assert [row["amount"] for row in it_sent["transactions"]] == ["-180", "-1600"]

    # Merchant scoped to 2026 excludes 2025 row from total_transactions.
    landlord = asked(
        app_client,
        owner=OWNER,
        merchant="Landlord AG",
        **{"from": "2026-01-01", "to": "2026-02-28"},
    )
    assert landlord["total_transactions"] == 1
    assert isinstance(landlord["transactions"], list)
    assert [row["date"] for row in landlord["transactions"]] == ["2026-02-01"]

    # Read-only mode parity.
    ro_client = TestClient(webapp.create_app(path, read_only=True), base_url=SITE)
    ro_sent = asked(
        ro_client,
        owner=OWNER,
        category=categories.GROUP_HOME,
        **{"from": "2026-01-01", "to": "2026-02-28", "sort": "largest"},
    )
    assert ro_sent["period"] == sent["period"]
    assert ro_sent["leaves"] == sent["leaves"]
