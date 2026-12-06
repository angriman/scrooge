from datetime import date
from decimal import Decimal
from pathlib import Path
from types import TracebackType
from typing import Self

import pytest

from scrooge import categories, router
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors import swisscard
from scrooge.models import CashBalance, ControlTotal, Extraction, Kind
from scrooge.validation import check_balances
from tests.extractors.golden import FIXTURES, assert_matches_golden

TEXT = (FIXTURES / "swisscard" / "statement.txt").read_text(encoding="utf-8")
CSV = (FIXTURES / "swisscard" / "transactions.csv").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def result() -> Extraction:
    return swisscard.extract(TEXT, source_file="statement.txt")


def test_matches_golden_file(result: Extraction) -> None:
    assert_matches_golden(result, "swisscard")


def test_known_september_totals(result: Extraction) -> None:
    # D3: sum(purchases) - cashback == Migros debit
    cashback = sum(t.amount for t in result.transactions if t.category == categories.CASHBACK)
    purchases = -sum(t.amount for t in result.transactions if t.category != categories.CASHBACK)
    assert (purchases, cashback) == (Decimal("1355.98"), Decimal("67.80"))
    assert result.controls == (ControlTotal("Migros", "CHF", Decimal("-1288.18")),)
    check_balances(result)


def test_the_billing_period_is_the_period_covered(result: Extraction) -> None:
    assert result.period == (date(2026, 8, 5), date(2026, 9, 4))
    assert result.month == date(2026, 8, 1)
    assert result.account_id == "40000000000"


def test_without_a_printed_period_it_runs_from_the_earliest_row_to_the_invoice() -> None:
    bare = TEXT.replace("Periodo di fatturazione 05.08.26 \u2013 04.09.26\n", "")
    assert bare != TEXT
    assert swisscard.extract(bare, source_file="s.txt").period == (
        date(2026, 8, 4),
        date(2026, 9, 4),
    )


def test_a_partial_period_is_reported_exactly_and_reconciles() -> None:
    part = TEXT.replace("05.08.26 \u2013 04.09.26", "05.09.26 \u2013 20.09.26").replace(
        "Data della fattura 04.09.2026", "Data della fattura 20.09.2026"
    )
    for read in (swisscard.extract, swisscard.extract_account):
        extraction = read(part, source_file="s.txt")
        assert extraction.period == (date(2026, 9, 5), date(2026, 9, 20))
        assert extraction.month == date(2026, 9, 1)
        check_balances(extraction)


def test_everything_is_booked_on_migros_on_the_invoice_day(result: Extraction) -> None:
    assert {(t.account, t.currency, t.booking_date) for t in result.transactions} == {
        ("Migros", "CHF", date(2026, 9, 4))  # D4: the invoice date, not the purchase date
    }
    assert result.transactions[0].date == date(2026, 8, 4)  # D19: the day of the purchase
    assert result.transactions[0].description == "ALPENBAHN AG, BERN (04.08.2026)"
    assert result.transactions[0].counterparty == "ALPENBAHN AG"


def test_previous_payment_and_detail_lines_are_not_transactions(result: Extraction) -> None:
    descriptions = " ".join(t.description for t in result.transactions)
    assert "GRAZIE" not in descriptions
    assert "Cambio" not in descriptions
    assert len(result.transactions) == 13


def test_classification(result: Extraction) -> None:
    by_merchant = {t.counterparty: t for t in result.transactions}
    assert by_merchant["CASHBACK"].kind is Kind.INCOME
    assert (by_merchant["REVOLUT**1234*"].kind, by_merchant["REVOLUT**1234*"].category) == (
        Kind.TRANSFER,
        categories.REVOLUT_TOP_UP,
    )
    assert (by_merchant["AEROSUR"].kind, by_merchant["AEROSUR"].category) == (Kind.EXPENSE, "")
    refund = next(t for t in result.transactions if t.amount == Decimal("2.40"))
    assert refund.kind is Kind.INCOME


def test_source_refs_name_the_card_and_are_unique(result: Extraction) -> None:
    refs = [t.source_ref for t in result.transactions]
    assert len(refs) == len(set(refs))
    assert {ref.split(":")[0] for ref in refs} == {"0001", "0002", "Varie"}


def test_text_without_word_spacing_parses_the_same_markers(result: Extraction) -> None:
    glued = (
        TEXT.replace("Data della fattura", "Datadellafattura")
        .replace("Nuove transazioni", "Nuovetransazioni")
        .replace("Totale nuove transazioni", "Totalenuovetransazioni")
    )
    assert swisscard.extract(glued, source_file="statement.txt") == result


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (TEXT.replace("Data della fattura", "Invoice date"), "no invoice date"),
        (TEXT.replace("Data della fattura 04.09.2026", "Data della fattura 31.02.2026"), "date"),
        (TEXT.replace("Nuove transazioni\n", "New transactions\n"), "Nuove transazioni"),
        (TEXT.replace("Totale nuove transazioni", "Grand total"), "Totale nuove transazioni"),
        (TEXT.replace("BERN 64.00", "BERN 65.00"), "total of card 0001 is 792.33"),
        (TEXT.replace("ZÜRICH 46.50", "ZÜRICH 45.60"), "total of card 0002"),
        (TEXT.replace("CASHBACK -67.80", "CASHBACK -67.08"), "the invoice total is 1288.18"),
        (TEXT.replace("0000 00XXXX X0001 LUKAS MEIER", "Carta di LUKAS MEIER"), "before any card"),
    ],
)
def test_misread_invoices_raise(content: str, message: str) -> None:
    assert content != TEXT
    with pytest.raises(ExtractionError, match=message):
        swisscard.extract(content, source_file="statement.txt")


class _Page:
    def __init__(self, text: str | None) -> None:
        self._text = text

    def extract_text(self, x_tolerance: float) -> str | None:
        assert x_tolerance == 1.5
        return self._text


class _Pdf:
    pages = (_Page("page one"), _Page(None), _Page("page three"))

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        return None


def test_read_text_joins_the_pages_of_the_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[Path] = []

    def fake_open(path: Path) -> _Pdf:
        opened.append(path)
        return _Pdf()

    monkeypatch.setattr("pdfplumber.open", fake_open)
    assert swisscard.read_text(Path("bill.pdf")) == "page one\n\npage three"
    assert opened == [Path("bill.pdf")]


# ------------------------------------------------------------------ the card as an account


@pytest.fixture(scope="module")
def card() -> Extraction:
    return swisscard.extract_account(TEXT, source_file="statement.txt")


def test_as_an_account_the_invoice_reconciles_on_its_own_balances(card: Extraction) -> None:
    assert card.period == (date(2026, 8, 5), date(2026, 9, 4))
    assert card.account_id == "40000000000"
    assert card.controls == ()
    assert card.balances == (
        CashBalance("Swisscard", "CHF", Decimal("-1142.60"), Decimal("-1288.18")),
    )
    check_balances(card)
    assert {t.account for t in card.transactions} == {"Swisscard"}


def test_as_an_account_purchases_keep_their_day_and_are_booked_on_the_invoice(
    card: Extraction, result: Extraction
) -> None:
    purchases = [t for t in card.transactions if t.kind is not Kind.INTERNAL]
    assert len(purchases) == len(result.transactions)
    first = purchases[0]
    assert (first.date, first.booking_date) == (date(2026, 8, 4), date(2026, 9, 4))
    assert (first.amount, first.counterparty) == (Decimal("-64.00"), "ALPENBAHN AG")
    same = [(t.amount, t.kind, t.category, t.description) for t in purchases]
    assert same == [(t.amount, t.kind, t.category, t.description) for t in result.transactions]


def test_as_an_account_the_payment_received_is_the_other_side_of_the_bank_debit(
    card: Extraction,
) -> None:
    payments = [t for t in card.transactions if t.kind is Kind.INTERNAL]
    assert [(t.date, t.booking_date, t.amount, t.category) for t in payments] == [
        (date(2026, 8, 26), date(2026, 9, 4), Decimal("1142.60"), "")
    ]
    assert payments[0].description.startswith("IL SUO PAGAMENTO")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        # the payment line, the header's payments, and its new balance, each off by a cent
        ("GRAZIE 1'142.60", "GRAZIE 1'142.61", "payments 1142.61"),
        ("CHF 1'142.60 CHF 1'142.60 CHF 1'288.18", "CHF 1'142.60 CHF 1'142.61 CHF 1'288.18", "="),
        ("CHF 1'288.18 CHF 1'288.18 CHF 40.00", "CHF 1'288.18 CHF 1'288.19 CHF 40.00", "= 1288.19"),
        ("CHF 1'288.18 CHF 1'288.18 CHF 40.00", "CHF 1'288.19 CHF 1'288.19 CHF 40.00", "1288.18"),
        ("CHF 1'142.60 CHF 1'142.60 CHF", "CHF 1'142.60 1'142.60 CHF", "cannot read the balances"),
    ],
)
def test_as_an_account_the_invoice_must_add_up(old: str, new: str, message: str) -> None:
    assert old in TEXT
    with pytest.raises(ExtractionError, match=message):
        swisscard.extract_account(TEXT.replace(old, new, 1), source_file="statement.txt")


# ------------------------------------------------------------------ the Web Services CSV export


@pytest.fixture(scope="module")
def csv_card() -> Extraction:
    return swisscard.extract_account(CSV, source_file="transactions.csv")


def test_recognises_pdf_and_csv_but_not_bank_statements_mentioning_swisscard() -> None:
    migros_csv = (FIXTURES / "migros" / "migros.csv").read_text(encoding="utf-8")
    quoted_csv = CSV.replace(
        "Transaction date,Description,Merchant,Card number,Currency,Amount,",
        '"Transaction date","Description","Merchant","Card number","Currency","Amount",',
        1,
    )
    assert swisscard.recognises(TEXT)
    assert swisscard.recognises(CSV)
    assert swisscard.recognises("\ufeff" + CSV)
    assert swisscard.recognises(quoted_csv)
    assert not swisscard.recognises(migros_csv)
    assert not swisscard.recognises("Swisscard AECS GmbH marketing letter")


def test_csv_skips_pending_rows_and_reports_unreconciled_period(csv_card: Extraction) -> None:
    assert csv_card.period == (date(2026, 8, 4), date(2026, 9, 4))
    assert csv_card.month == date(2026, 8, 1)
    assert csv_card.balances == ()
    assert csv_card.controls == ()
    assert csv_card.unreconciled == ("Swisscard",)
    check_balances(csv_card)
    assert len(csv_card.transactions) == 11
    assert all("LINDENHOF" not in txn.description for txn in csv_card.transactions)
    assert all(txn.date == txn.booking_date for txn in csv_card.transactions)
    assert {txn.account for txn in csv_card.transactions} == {"Swisscard"}


def test_csv_classifies_purchases_payments_cashback_refunds_and_topups(
    csv_card: Extraction,
) -> None:
    by_ref = {txn.source_ref: txn for txn in csv_card.transactions}
    assert len(by_ref) == len(csv_card.transactions)
    # Cashback credit
    cashback = by_ref["0001:2"]
    assert (cashback.amount, cashback.kind, cashback.category, cashback.counterparty) == (
        Decimal("67.80"),
        Kind.INCOME,
        categories.CASHBACK,
        "CASHBACK",
    )
    # Purchase without a Merchant column falls back to the description before the city comma
    empty_merchant = by_ref["0002:3"]
    assert (
        empty_merchant.amount,
        empty_merchant.kind,
        empty_merchant.category,
        empty_merchant.counterparty,
    ) == (Decimal("-215.25"), Kind.EXPENSE, "", "KASSA BILLING ONLINE")
    # Foreign-currency purchase keeps the settled CHF amount
    fx = by_ref["0001:4"]
    assert (fx.amount, fx.currency, fx.counterparty) == (Decimal("-405.98"), "CHF", "Aerosur")
    # Payment credit is internal (matches the bank's card debit)
    payment = by_ref["0001:6"]
    assert (payment.amount, payment.kind, payment.category, payment.counterparty) == (
        Decimal("1142.60"),
        Kind.INTERNAL,
        "",
        "",
    )
    # Merchant refund is income without a pre-assigned category
    refund = by_ref["0001:7"]
    assert (refund.amount, refund.kind, refund.category, refund.counterparty) == (
        Decimal("2.40"),
        Kind.INCOME,
        "",
        "Veloshare",
    )
    # Revolut card top-up
    revolut = by_ref["0002:9"]
    assert (revolut.amount, revolut.kind, revolut.category, revolut.counterparty) == (
        Decimal("-100.00"),
        Kind.TRANSFER,
        categories.REVOLUT_TOP_UP,
        "Revolut",
    )
    # Duplicate same-day rows get distinct source_refs
    assert (by_ref["0001:10"].amount, by_ref["0001:11"].amount) == (
        Decimal("-41.85"),
        Decimal("-41.85"),
    )


def test_csv_supports_non_chf_currency_and_card_without_digits() -> None:
    eur_csv = (
        "Transaction date,Description,Merchant,Card number,Currency,Amount,"
        "Foreign Currency,Amount in foreign currency,Debit/Credit,Status,"
        "Merchant Category,Registered Category\n"
        '"10.09.2026","OSTERIA DEL PONTE","Osteria","CARD","EUR","24.50","","","Debit",'
        '"Posted","Food and Drink","RESTAURANTS"\n'
    )
    extracted = swisscard.extract_account(eur_csv, source_file="eur.csv")
    assert extracted.unreconciled == ("Swisscard EUR",)
    [txn] = extracted.transactions
    assert (txn.account, txn.currency, txn.amount, txn.source_ref) == (
        "Swisscard EUR",
        "EUR",
        Decimal("-24.50"),
        "csv:1",
    )


def test_router_loads_swisscard_csv(tmp_path: Path) -> None:
    path = tmp_path / "SC-Transactions_2026-09-05_12-00-00.csv"
    path.write_text(CSV, encoding="utf-8")
    loaded = router.load(path)
    assert loaded is not None
    source, extraction = loaded
    assert source == "swisscard"
    assert extraction.unreconciled == ("Swisscard",)
    assert len(extraction.transactions) == 11


@pytest.mark.parametrize(
    ("mutated", "error", "message"),
    [
        (CSV.replace(",Status,", ",State,"), ExtractionError, "missing column"),
        (CSV.replace('"Posted"', '"Declined"', 1), UnsupportedStatementError, "unsupported status"),
        (CSV.replace('"Posted"', '"Pending"'), ExtractionError, "has no rows"),
        (CSV.replace("04.09.2026", "31.02.2026", 1), ExtractionError, "cannot read date"),
        (CSV.replace('"CASHBACK"', '""', 1), ExtractionError, "empty description"),
        (
            CSV.replace('"CHF","-67.80"', '"CH","-67.80"', 1),
            ExtractionError,
            "cannot read currency",
        ),
        (CSV.replace('"46.50"', '"0.00"', 1), ExtractionError, "Debit row must have a positive"),
        (CSV.replace('"46.50"', '"-46.50"', 1), ExtractionError, "Debit row must have a positive"),
        (
            CSV.replace('"-67.80"', '"67.80"', 1),
            ExtractionError,
            "Credit row must have a negative",
        ),
        (
            CSV.replace('"-67.80"', '"0.00"', 1),
            ExtractionError,
            "Credit row must have a negative",
        ),
        (
            CSV.replace('"Debit","Posted"', '"Other","Posted"', 1),
            UnsupportedStatementError,
            "unsupported Debit/Credit",
        ),
    ],
)
def test_bad_swisscard_csv_raises(mutated: str, error: type[Exception], message: str) -> None:
    assert mutated != CSV
    with pytest.raises(error, match=message):
        swisscard.extract_csv(mutated, source_file="transactions.csv")
