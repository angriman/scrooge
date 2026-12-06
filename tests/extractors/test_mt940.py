from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import categories, router
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors import mt940
from scrooge.models import CashBalance, Extraction, Kind, Transaction
from scrooge.validation import check_balances
from tests.extractors.golden import FIXTURES, assert_matches_golden

FOLDER = FIXTURES / "mt940"
STATEMENT = (FOLDER / "statement.sta").read_text(encoding="utf-8")
IBAN = "CH6487654000098765432"
HEAD = (":20:TEST", f":25:{IBAN}", ":28C:1/1", ":60F:C260430CHF100,00")


def _text(*fields: str, head: tuple[str, ...] = HEAD) -> str:
    return "\n".join((*head, *fields)) + "\n"


def _extract(*fields: str, head: tuple[str, ...] = HEAD) -> Extraction:
    return mt940.extract(_text(*fields, head=head), "test.sta")


def _only(result: Extraction) -> Transaction:
    (txn,) = result.transactions
    return txn


def _fixture(name: str) -> Extraction:
    loaded = router.load(FOLDER / name)
    assert loaded is not None
    assert loaded[0] == "mt940"
    return loaded[1]


@pytest.fixture(scope="module")
def result() -> Extraction:
    return mt940.extract(STATEMENT, source_file="statement.sta")


def _row(result: Extraction, ref: str) -> Transaction:
    return next(t for t in result.transactions if t.source_ref == ref)


def test_matches_golden_file(result: Extraction) -> None:
    assert_matches_golden(result, "mt940")


def test_statements_and_pages_of_one_account_chain_into_one_balance(result: Extraction) -> None:
    assert result.account_id == IBAN
    assert result.month == date(2025, 12, 1)
    # The first opening balance is dated like the closing balance before it: the day after.
    assert result.period == (date(2025, 12, 1), date(2026, 1, 31))
    assert result.balances == (
        CashBalance("MT940 5432 CHF", "CHF", Decimal("2450.00"), Decimal("10088.85")),
    )
    check_balances(result)


def test_reversals_take_the_sign_of_what_they_undo(result: Extraction) -> None:
    reversed_debit, reversed_credit = _row(result, "1:4"), _row(result, "3:3")
    assert (reversed_debit.amount, reversed_debit.kind) == (Decimal("84.35"), Kind.INCOME)
    assert (reversed_credit.amount, reversed_credit.kind) == (Decimal("-50.00"), Kind.EXPENSE)


def test_value_date_is_the_date_and_entry_date_books_it(result: Extraction) -> None:
    interest = _row(result, "2:1")  # value 31 December, entered 2 January
    assert (interest.date, interest.booking_date) == (date(2025, 12, 31), date(2026, 1, 2))
    no_entry = _row(result, "3:4")
    assert (no_entry.date, no_entry.booking_date) == (date(2026, 1, 30), date(2026, 1, 30))


def test_entry_date_of_the_year_before_the_value_date() -> None:
    txn = _only(
        _extract(
            ":61:2601021231D5,00NMSCNONREF",
            ":62F:C260131CHF95,00",
            head=(":20:T", f":25:{IBAN}", ":60F:C251230CHF100,00"),
        )
    )
    assert (txn.date, txn.booking_date) == (date(2026, 1, 2), date(2025, 12, 31))


def test_types_with_a_fixed_kind(result: Extraction) -> None:
    fee, interest = _row(result, "1:5"), _row(result, "2:1")
    assert (fee.kind, fee.category) == (Kind.COMMISSION, categories.FEES)
    assert (interest.kind, interest.category) == (Kind.INTEREST, categories.INTEREST)
    rent, salary = _row(result, "1:1"), _row(result, "1:2")
    assert (rent.kind, rent.category) == (Kind.EXPENSE, "")
    assert (salary.kind, salary.category) == (Kind.INCOME, "")


def test_free_text_lines_are_joined_and_the_first_names_the_counterparty(
    result: Extraction,
) -> None:
    rent = _row(result, "1:1")
    assert rent.description == "Dauerauftrag Miete Dezember Example Property AG, Musterstrasse 1"
    assert rent.counterparty == "Dauerauftrag Miete Dezember"


def test_structured_subfields_give_posting_text_purpose_and_name(result: Extraction) -> None:
    salary, debit = _row(result, "1:2"), _row(result, "2:3")
    assert (salary.description, salary.counterparty) == (
        "GUTSCHRIFT | Lohn Dezember 2025",
        "Example Employer GmbH",
    )
    # ?20 is full (27 characters): ?21 goes on mid-word; the name runs across two lines.
    assert debit.description == "LASTSCHRIFT | EREF+INV-2026-0042 SVWZ+Rechnung Januar Strom"
    assert debit.counterparty == "Example Utility Werke AG"


def test_shorter_subfields_are_words_of_their_own() -> None:
    txn = _only(
        _extract(
            ":61:2605040504D5,00NMSCNONREF",
            ":86:?20Rechnung 7?21Kunde 9?33",
            ":62F:C260531CHF95,00",
        )
    )
    assert (txn.description, txn.counterparty) == ("Rechnung 7 Kunde 9", "Rechnung 7 Kunde 9")


def test_without_information_the_line_describes_itself(result: Extraction) -> None:
    assert _row(result, "1:5").description == "Kontoführungsgebühr Dezember"  # supplementary
    by_reference = _extract(":61:2605040504D5,00NMSCINV-77//B1", ":62F:C260531CHF95,00")
    assert _only(by_reference).description == "INV-77"
    by_type = _extract(":61:2605040504D5,00NMSCNONREF", ":62F:C260531CHF95,00")
    assert _only(by_type).description == "MSC"


def test_amounts_without_cents_and_a_booking_on_the_opening_day() -> None:
    result = _extract(":61:2604300430C1250,NTRFNONREF", ":62F:C260531CHF1350,")
    assert _only(result).amount == Decimal(1250)
    assert result.period == (date(2026, 4, 30), date(2026, 5, 31))
    assert result.balances == (
        CashBalance("MT940 5432 CHF", "CHF", Decimal("100.00"), Decimal(1350)),
    )


def test_statement_without_bookings() -> None:
    result = _extract(":62F:C260531CHF100,00")
    assert result.transactions == ()
    assert result.period == (date(2026, 5, 1), date(2026, 5, 31))


def test_one_account_in_two_currencies() -> None:
    result = _fixture("currencies.sta")
    assert result.account_id == "CH4687654000055501234"
    assert result.balances == (
        CashBalance("MT940 1234 CHF", "CHF", Decimal("1500.00"), Decimal("1242.10")),
        CashBalance("MT940 1234 EUR", "EUR", Decimal("-15.00"), Decimal("185.00")),
    )
    assert [(t.account, t.amount) for t in result.transactions] == [
        ("MT940 1234 CHF", Decimal("-300.00")),
        ("MT940 1234 CHF", Decimal("42.10")),
        ("MT940 1234 EUR", Decimal("200.00")),
    ]
    assert result.period == (date(2026, 4, 1), date(2026, 4, 30))
    check_balances(result)


def test_swift_envelopes_funds_codes_and_an_account_without_iban() -> None:
    result = _fixture("swift.sta")
    assert result.account_id == "12345678/0099887766"
    assert result.balances == (
        CashBalance("MT940 7766 EUR", "EUR", Decimal("640.00"), Decimal("865.50")),
    )
    assert [(t.amount, t.counterparty) for t in result.transactions] == [
        (Decimal("-25.00"), "Example Sportverein e.V."),
        (Decimal("310.50"), "Example Studio"),
        (Decimal("-60.00"), "ENTGELT | Kontopaket April"),
    ]
    assert result.period == (date(2026, 4, 1), date(2026, 4, 17))
    check_balances(result)


def test_a_windows_1252_file_is_read_with_its_umlauts() -> None:
    raw = (FOLDER / "windows1252.sta").read_bytes()
    with pytest.raises(UnicodeDecodeError):
        raw.decode("utf-8")
    result = _fixture("windows1252.sta")
    assert [t.description for t in result.transactions] == [
        "Überweisung an Bäckerei Müller Example Zürich",
        "Gutschrift Jürg Example",
        "Gebühren März",
    ]
    assert result.balances == (
        CashBalance("MT940 6677 CHF", "CHF", Decimal("812.40"), Decimal("883.30")),
    )


def test_a_statement_that_does_not_add_up_is_refused() -> None:
    text = (FOLDER / "mismatch.sta").read_text(encoding="utf-8")
    with pytest.raises(ExtractionError, match=r"closing balance 950\.00 CHF.*off by 5\.00"):
        mt940.extract(text, "mismatch.sta")


def test_errors_that_cancel_out_across_statements_are_still_refused() -> None:
    second = (":20:B", f":25:{IBAN}", ":60F:C260531CHF110,00", ":62F:C260630CHF100,00")
    text = _text(":62F:C260531CHF110,00", *second)
    with pytest.raises(ExtractionError, match=r"statement 1 \(TEST\): closing balance 110\.00"):
        mt940.extract(text, "test.sta")


@pytest.mark.parametrize(
    ("opening", "closing"),
    [
        (":60F:C260531CHF90,00", ":62F:C260630CHF90,00"),
        (":60F:C260530CHF100,00", ":62F:C260630CHF100,00"),
    ],
    ids=["gap", "out of order"],
)
def test_statements_that_do_not_follow_each_other_are_refused(opening: str, closing: str) -> None:
    second = (":20:B", f":25:{IBAN}", opening, closing)
    with pytest.raises(ExtractionError, match="a statement in between is missing"):
        _extract(":62F:C260531CHF100,00", *second)


def test_a_file_of_several_accounts_is_refused() -> None:
    other = (":20:B", ":25:CH8287654000011112222", ":60F:C260531CHF5,00", ":62F:C260630CHF5,00")
    with pytest.raises(UnsupportedStatementError, match="several accounts"):
        _extract(":62F:C260531CHF100,00", *other)


def test_an_iban_with_wrong_check_digits_is_refused() -> None:
    head = (":20:T", ":25:CH6587654000098765432", ":60F:C260430CHF100,00")
    with pytest.raises(ExtractionError, match="not a valid IBAN"):
        _extract(":62F:C260531CHF100,00", head=head)


def test_a_bank_code_before_the_iban_is_left_out() -> None:
    head = (":20:T", f":25:EXAMCHZZ/{IBAN}", ":60F:C260430CHF100,00")
    assert _extract(":62F:C260531CHF100,00", head=head).account_id == IBAN


def test_statement_information_and_available_balances_are_not_booked() -> None:
    result = _extract(
        ":62F:C260531CHF100,00", ":64:C260531CHF100,00", ":65:C260601CHF100,00", ":86:Ende"
    )
    assert result.transactions == ()


def test_a_dash_line_before_the_closing_balance_is_text() -> None:
    fields = (":61:2605040504D5,00NMSCNONREF", ":86:Zahlung", "-", ":62F:C260531CHF95,00")
    txn = _only(_extract(*fields))
    assert txn.description == "Zahlung -"


def test_swift_blocks_after_the_end_of_a_message_are_skipped() -> None:
    assert _extract(":62F:C260531CHF100,00", "-}", "{5:{CHK:1}}").transactions == ()


@pytest.mark.parametrize(
    ("fields", "head", "problem"),
    [
        ((":62F:C260531CHF100,00", ":61:2605040504D5,00NMSCNONREF"), HEAD, "out of place"),
        ((":86:Hallo", ":62F:C260531CHF100,00"), HEAD, "out of place"),
        ((":64:C260531CHF100,00", ":62F:C260531CHF100,00"), HEAD, "out of place"),
        ((":60F:C260430CHF100,00", ":62F:C260531CHF100,00"), HEAD, "out of place"),
        ((":62F:C260531CHF100,00", ":62F:C260531CHF100,00"), HEAD, "out of place"),
        ((":25:CH4687654000055501234", ":62F:C260531CHF100,00"), HEAD, "out of place"),
        ((":62F:C260531CHF100,00",), (":20:T", ":25:", ":60F:C260430CHF100,00"), "out of place"),
        ((":62F:C260531CHF100,00",), (":20:T", ":62F:C260531CHF100,00"), "out of place"),
        ((), HEAD, "no closing balance"),
        ((":62F:C260531CHF100,00",), (":20:T", ":60F:C260430CHF100,00"), "no account"),
        ((":62F:C260531CHF100,00",), (*HEAD, ":34F:CHF0,"), "not supported"),
    ],
)
def test_fields_out_of_order_or_missing_are_refused(
    fields: tuple[str, ...], head: tuple[str, ...], problem: str
) -> None:
    with pytest.raises(ExtractionError, match=problem):
        _extract(*fields, head=head)


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ((":62F:C260531CHF100.00",), "cannot read balance"),
        ((":62F:C261331CHF100,00",), "cannot read date"),
        ((":61:2605040504X5,00NMSC", ":62F:C260531CHF100,00"), "cannot read statement line"),
        ((":61:2605041332D5,00NMSC", ":62F:C260531CHF95,00"), "cannot read entry date"),
        ((":61:2605040229D5,00NMSC", ":62F:C260531CHF95,00"), "cannot read entry date"),
        ((":61:2605040504DE5,00NMSC", ":62F:C260531CHF95,00"), "funds code E is not of CHF"),
        ((":61:2606010601D5,00NMSC", ":62F:C260531CHF95,00"), "outside MT940 statement 1"),
        ((":61:2604290429D5,00NMSC", ":62F:C260531CHF95,00"), "outside MT940 statement 1"),
        ((":62F:C260531EUR100,00",), "opens in CHF and closes in EUR"),
        ((":62F:C260429CHF100,00",), "before it opens"),
    ],
)
def test_what_cannot_be_read_is_refused(fields: tuple[str, ...], problem: str) -> None:
    with pytest.raises(ExtractionError, match=problem):
        _extract(*fields)


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("", "no statement"),
        (":25:CH6487654000098765432\n:20:T\n", "before the first :20:"),
        (_text(":62F:C260531CHF100,00", "-", "stray"), "text outside any field"),
        ("stray\n:20:T\n", "text outside any field"),
    ],
)
def test_text_outside_statements_is_refused(text: str, problem: str) -> None:
    with pytest.raises(ExtractionError, match=problem):
        mt940.extract(text, "test.sta")


def test_recognises_its_structure_only() -> None:
    assert mt940.recognises("﻿" + STATEMENT)
    assert mt940.recognises((FOLDER / "swift.sta").read_text(encoding="utf-8"))
    assert not mt940.recognises(_text())  # no closing balance
    assert not mt940.recognises("Date,Description\n:20:X\n:25:Y\n:60F:Z\n:62F:W\n")
    wise = (FIXTURES / "wise" / "eur.csv").read_text(encoding="utf-8")
    assert not mt940.recognises(wise)


def test_router_reads_mt940_saved_as_text(tmp_path: Path) -> None:
    saved = tmp_path / "export.txt"
    saved.write_text(STATEMENT, encoding="utf-8")
    loaded = router.load(saved)
    assert loaded is not None
    assert loaded[0] == "mt940"


def test_router_skips_other_text_files(tmp_path: Path) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text("Nothing to see\n", encoding="utf-8")
    assert router.load(notes) is None
    notes.write_bytes("Zürich\n".encode("cp1252"))
    assert router.load(notes) is None


def test_router_refuses_an_unknown_statement_file(tmp_path: Path) -> None:
    statement = tmp_path / "export.sta"
    statement.write_text("Nothing to see\n", encoding="utf-8")
    with pytest.raises(ExtractionError, match="not a statement format"):
        router.load(statement)
    statement.write_bytes(b"\x81" + STATEMENT.encode("utf-8"))  # neither UTF-8 nor Windows-1252
    with pytest.raises(ExtractionError, match="not UTF-8 text"):
        router.load(statement)
    statement.write_bytes("Zürich\n".encode("cp1252"))  # Windows-1252, but no MT940
    with pytest.raises(ExtractionError, match="not UTF-8 text"):
        router.load(statement)
