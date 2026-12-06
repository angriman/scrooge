from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import categories, router
from scrooge.errors import ExtractionError, UnsupportedStatementError
from scrooge.extractors import camt053
from scrooge.models import CashBalance, Extraction, Kind
from scrooge.validation import BalanceMismatchError, check_balances
from tests.extractors.golden import FIXTURES, assert_matches_golden

FOLDER = FIXTURES / "camt053"
XML = (FOLDER / "statement.xml").read_text(encoding="utf-8")
TWO = (FOLDER / "two_accounts.xml").read_text(encoding="utf-8")
MISMATCH = (FOLDER / "mismatch.xml").read_text(encoding="utf-8")
NS = "urn:iso:std:iso:20022:tech:xsd:camt.053.001.04"
IBAN = "CH1099999000012345670"


def _balance(code: str, amount: str, day: str, side: str = "CRDT") -> str:
    return (
        f"<Bal><Tp><CdOrPrtry><Cd>{code}</Cd></CdOrPrtry></Tp>"
        f'<Amt Ccy="CHF">{amount}</Amt><CdtDbtInd>{side}</CdtDbtInd>'
        f"<Dt><Dt>{day}</Dt></Dt></Bal>"
    )


def _entry(amount: str, side: str = "DBIT", day: str = "2026-10-10", inner: str = "") -> str:
    return (
        f'<Ntry><Amt Ccy="CHF">{amount}</Amt><CdtDbtInd>{side}</CdtDbtInd><Sts>BOOK</Sts>'
        f"<BookgDt><Dt>{day}</Dt></BookgDt>{inner}</Ntry>"
    )


def _stmt(
    entries: str = "",
    opening: str = "100.00",
    closing: str = "100.00",
    period: tuple[str, str] | None = ("2026-10-01", "2026-10-31"),
    *,
    account: str = f"<IBAN>{IBAN}</IBAN>",
    currency: str = "<Ccy>CHF</Ccy>",
) -> str:
    span = (
        f"<FrToDt><FrDtTm>{period[0]}T00:00:00</FrDtTm><ToDtTm>{period[1]}T23:59:59</ToDtTm>"
        "</FrToDt>"
        if period
        else ""
    )
    first, last = period or ("2026-10-01", "2026-10-31")
    return (
        f"<Stmt><Id>S</Id>{span}<Acct><Id>{account}</Id>{currency}</Acct>"
        f"{_balance('OPBD', opening, first)}{_balance('CLBD', closing, last)}{entries}</Stmt>"
    )


def _doc(*statements: str, namespace: str = NS) -> str:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<Document xmlns="{namespace}"><BkToCstmrStmt>'
        f"<GrpHdr><MsgId>M</MsgId></GrpHdr>{''.join(statements)}</BkToCstmrStmt></Document>"
    )


def _rows(extraction: Extraction) -> list[tuple[Decimal, Kind, str, str, str]]:
    return [
        (t.amount, t.kind, t.category, t.description, t.counterparty)
        for t in extraction.transactions
    ]


@pytest.fixture(scope="module")
def result() -> Extraction:
    return camt053.extract(XML, source_file="statement.xml")


def test_matches_golden_file(result: Extraction) -> None:
    assert_matches_golden(result, "camt053")


def test_balances_period_and_account_number(result: Extraction) -> None:
    assert result.month == date(2026, 10, 1)
    assert result.period == (date(2026, 10, 1), date(2026, 10, 31))
    assert result.account_id == IBAN
    assert result.balances == (
        CashBalance("Bank 5670 CHF", "CHF", Decimal("2500.00"), Decimal("5331.90")),
    )
    check_balances(result)


def test_pending_entries_are_left_out(result: Extraction) -> None:
    assert all("reservation" not in t.description for t in result.transactions)
    assert len(result.transactions) == 10


def test_codes_classify_withdrawals_fees_interest_and_salary(result: Extraction) -> None:
    by_ref = {t.source_ref: (t.kind, t.category) for t in result.transactions}
    assert by_ref["1.3"] == (Kind.TRANSFER, categories.WITHDRAWALS)
    assert by_ref["1.8"] == (Kind.COMMISSION, categories.FEES)
    assert by_ref["1.9"] == (Kind.INTEREST, categories.INTEREST)
    assert by_ref["1.6"] == (Kind.INCOME, categories.SALARY)
    assert by_ref["1.1"] == (Kind.EXPENSE, "")
    assert by_ref["1.7"] == (Kind.EXPENSE, "")


def test_value_date_is_the_date_and_booking_date_may_be_a_date_time(result: Extraction) -> None:
    salary = next(t for t in result.transactions if t.source_ref == "1.6")
    assert (salary.date, salary.booking_date) == (date(2026, 10, 25), date(2026, 10, 24))
    card = next(t for t in result.transactions if t.source_ref == "1.1")
    assert (card.date, card.booking_date) == (date(2026, 10, 3), date(2026, 10, 5))


def test_a_batch_that_adds_up_is_one_row_per_payment(result: Extraction) -> None:
    batch = [t for t in result.transactions if t.source_ref.startswith("1.4.")]
    assert [(t.amount, t.counterparty, t.description) for t in batch] == [
        (Decimal("-180.00"), "Stadtwerke Muster", "Electricity invoice 4711"),
        (Decimal("-130.00"), "Krankenkasse Beispiel", "Premium October 2026"),
    ]


def test_a_batch_that_does_not_add_up_stays_one_row(result: Extraction) -> None:
    (row,) = [t for t in result.transactions if t.source_ref.startswith("1.5")]
    assert (row.source_ref, row.amount) == ("1.5", Decimal("-96.50"))


def test_two_accounts_in_one_file() -> None:
    extracted = camt053.extract(TWO, source_file="two_accounts.xml")
    check_balances(extracted)
    assert extracted.period == (date(2026, 11, 1), date(2026, 11, 30))
    assert extracted.account_id == ""  # two IBANs: no one label fits both
    assert extracted.balances == (
        CashBalance("Bank 3210 CHF", "CHF", Decimal("1000.00"), Decimal("1028.00")),
        CashBalance("Bank 0011 EUR", "EUR", Decimal("300.00"), Decimal("250.00")),
    )
    assert [(t.account, t.date, t.booking_date, t.amount) for t in extracted.transactions] == [
        ("Bank 3210 CHF", date(2026, 11, 6), date(2026, 11, 6), Decimal("40.00")),
        ("Bank 3210 CHF", date(2026, 11, 11), date(2026, 11, 12), Decimal("-12.00")),
        ("Bank 0011 EUR", date(2026, 11, 19), date(2026, 11, 20), Decimal("-50.00")),
    ]
    assert [t.counterparty for t in extracted.transactions][::2] == [
        "Erika Beispiel",
        "Example Travel SARL",
    ]


def test_a_balance_mismatch_raises() -> None:
    extracted = camt053.extract(MISMATCH, source_file="mismatch.xml")
    assert [(t.source_ref, t.amount, t.counterparty) for t in extracted.transactions] == [
        ("1.1", Decimal("150.00"), "Credit transfer Max Muster"),
        ("1.2.1", Decimal("-10.00"), "Example Library"),  # v2: AmtDtls/TxAmt
        ("1.2.2", Decimal("-20.00"), "Example Sports Club"),
    ]
    assert extracted.balances[0].opening == Decimal("-100.00")
    with pytest.raises(BalanceMismatchError, match=r"off by -5\.00"):
        check_balances(extracted)


def test_daily_statements_of_one_account_are_chained() -> None:
    content = _doc(
        _stmt(_entry("30.00", day="2026-10-02"), "100.00", "70.00", ("2026-10-02", "2026-10-02")),
        _stmt(
            _entry("20.00", "CRDT", "2026-10-01"), "80.00", "100.00", ("2026-10-01", "2026-10-01")
        ),
        _stmt("", "70.00", "70.00", ("2026-10-03", "2026-10-03")),
    )
    extracted = camt053.extract(content, source_file="daily.xml")
    check_balances(extracted)
    assert extracted.period == (date(2026, 10, 1), date(2026, 10, 3))
    assert extracted.balances == (
        CashBalance("Bank 5670 CHF", "CHF", Decimal("80.00"), Decimal("70.00")),
    )
    assert [t.source_ref for t in extracted.transactions] == ["2.1", "1.1"]


@pytest.mark.parametrize(
    ("second", "message"),
    [
        (("90.00", "80.00"), "opening balance 90.00 does not follow the closing 70.00"),
        (("70.00", "65.00"), "closing balance 65.00, but opening 70.00"),
    ],
)
def test_daily_statements_that_do_not_chain_raise(second: tuple[str, str], message: str) -> None:
    content = _doc(
        _stmt(_entry("30.00", day="2026-10-01"), "100.00", "70.00", ("2026-10-01", "2026-10-01")),
        _stmt(_entry("10.00", day="2026-10-02"), *second, ("2026-10-02", "2026-10-02")),
    )
    with pytest.raises(ExtractionError, match=message):
        camt053.extract(content, source_file="daily.xml")


def test_accounts_covering_different_days_are_refused() -> None:
    content = _doc(
        _stmt(period=("2026-10-01", "2026-10-31")),
        _stmt(period=("2026-10-01", "2026-10-15"), account="<Othr><Id>ACC-77</Id></Othr>"),
    )
    with pytest.raises(ExtractionError, match="cover different days"):
        camt053.extract(content, source_file="two.xml")


def test_an_account_without_iban_and_currency_is_named_by_its_number() -> None:
    content = _doc(_stmt(account="<Othr><Id>ACC-0077</Id></Othr>", currency=""))
    extracted = camt053.extract(content, source_file="other.xml")
    assert extracted.balances[0].account == "Bank 0077 CHF"
    assert extracted.account_id == "ACC-0077"


def test_a_period_without_from_to_comes_from_the_balances() -> None:
    extracted = camt053.extract(_doc(_stmt(period=None)), source_file="plain.xml")
    assert extracted.period == (date(2026, 10, 1), date(2026, 10, 31))
    assert extracted.transactions == ()


def test_batch_payments_that_cannot_be_read_keep_the_entry_whole() -> None:
    detail = '<TxDtls><Amt Ccy="{}">{}</Amt></TxDtls>'
    for parts in (("EUR", "10.00"), ("CHF", "ten")):
        inner = f"<NtryDtls>{detail.format(*parts)}{detail.format('CHF', '20.00')}</NtryDtls>"
        content = _doc(_stmt(_entry("30.00", inner=inner), "100.00", "70.00"))
        extracted = camt053.extract(content, source_file="batch.xml")
        assert [t.amount for t in extracted.transactions] == [Decimal("-30.00")]
    missing = f"<NtryDtls><TxDtls/>{detail.format('CHF', '30.00')}</NtryDtls>"
    content = _doc(_stmt(_entry("30.00", inner=missing), "100.00", "70.00"))
    assert len(camt053.extract(content, source_file="batch.xml").transactions) == 1


def test_batch_payments_without_a_side_take_the_entry_s_and_its_text() -> None:
    detail = '<TxDtls><Amt Ccy="CHF">{}</Amt></TxDtls>'
    inner = f"<NtryDtls>{detail.format('5.00')}{detail.format('7.00')}</NtryDtls>"
    content = _doc(
        _stmt(_entry("12.00", "CRDT", inner=inner + "<AddtlNtryInf>Refunds</AddtlNtryInf>"))
    )
    extracted = camt053.extract(content.replace("100.00</Amt>", "112.00</Amt>", 1), "b.xml")
    assert _rows(extracted) == [
        (Decimal("5.00"), Kind.INCOME, "", "Refunds", "Refunds"),
        (Decimal("7.00"), Kind.INCOME, "", "Refunds", "Refunds"),
    ]


def test_text_falls_back_to_the_counterparty_then_the_code() -> None:
    party = (
        "<NtryDtls><TxDtls><RltdPties><UltmtCdtr><Nm>Example Payee</Nm></UltmtCdtr>"
        "</RltdPties></TxDtls></NtryDtls>"
    )
    code = (
        "<BkTxCd><Domn><Cd>PMNT</Cd><Fmly><Cd>CCRD</Cd><SubFmlyCd>CWDL</SubFmlyCd></Fmly>"
        "</Domn></BkTxCd>"
    )
    entries = _entry("1.00", inner=party) + _entry("2.00", "CRDT", inner=code) + _entry("3.00")
    extracted = camt053.extract(_doc(_stmt(entries, "100.00", "98.00")), "fallback.xml")
    assert _rows(extracted) == [
        (Decimal("-1.00"), Kind.EXPENSE, "", "Example Payee", "Example Payee"),
        (Decimal("2.00"), Kind.TRANSFER, "", "PMNT/CCRD/CWDL", ""),
        (Decimal("-3.00"), Kind.EXPENSE, "", "Bank booking", ""),
    ]


def test_recognises_camt053_of_any_version_and_prefix() -> None:
    assert camt053.recognises(XML)
    assert camt053.recognises(TWO)
    assert camt053.recognises("﻿\n" + MISMATCH)
    prefixed = f'<c:Document xmlns:c="{NS.replace(".04", ".10")}"><c:BkToCstmrStmt/></c:Document>'
    assert camt053.recognises(prefixed)


@pytest.mark.parametrize(
    "text",
    [
        "Date,Amount\n2026-10-01,1.00\n",
        "<Document><BkToCstmrStmt/></Document>",  # no namespace
        XML.replace("camt.053.001.04", "camt.052.001.04"),
        XML.replace("BkToCstmrStmt", "BkToCstmrDbtCdtNtfctn").replace("053", "054"),
        f'<Document xmlns="{NS}"><BkToCstmrAcctRpt/></Document>',
        f'<Report xmlns="{NS}"><BkToCstmrStmt/></Report>',
        "<Document",
        '<!DOCTYPE d [<!ENTITY a "a">]><Document/>',
    ],
)
def test_does_not_recognise_other_files(text: str) -> None:
    assert not camt053.recognises(text)


def test_the_router_reads_an_xml_statement(tmp_path: Path) -> None:
    statement = tmp_path / "export.xml"
    statement.write_text(XML, encoding="utf-8")
    loaded = router.load(statement)
    assert loaded is not None
    assert loaded[0] == "camt053"
    assert loaded[1].transactions[0].source_file == "export.xml"
    notification = tmp_path / "notification.xml"
    notification.write_text(XML.replace("camt.053", "camt.054"), encoding="utf-8")
    with pytest.raises(ExtractionError, match="not a statement format"):
        router.load(notification)


ENTRY = _entry("5.00")


@pytest.mark.parametrize(
    ("content", "error", "message"),
    [
        ('<!DOCTYPE x [<!ENTITY a "aaaa">]>' + XML, ExtractionError, "declares a DTD"),
        ("<Document>", ExtractionError, "not well-formed"),
        (_doc(), ExtractionError, "no statement"),
        (_doc(_stmt(account="")), ExtractionError, "no account number"),
        (_doc(_stmt().replace("CLBD", "CLAV")), ExtractionError, "found 1 and 0"),
        (_doc(_stmt(currency="<Ccy>EUR</Ccy>")), ExtractionError, "balance 100.00 CHF on a EUR"),
        (
            _doc(_stmt(ENTRY.replace('Ccy="CHF"', 'Ccy="EUR"'), closing="95.00")),
            ExtractionError,
            "amount -5.00 EUR on a CHF account",
        ),
        (
            _doc(_stmt(_entry("5.00", day="2026-11-01"), closing="95.00")),
            ExtractionError,
            "booked on 2026-11-01, outside the statement",
        ),
        (
            _doc(_stmt(ENTRY.replace("BOOK", "HELD"), closing="95.00")),
            UnsupportedStatementError,
            "unknown status 'HELD'",
        ),
        (_doc(_stmt(ENTRY.replace("5.00", "5,00"))), ExtractionError, "cannot read amount"),
        (_doc(_stmt(ENTRY.replace("DBIT", "DEBIT"))), ExtractionError, "CdtDbtInd"),
        (
            _doc(_stmt(period=("2026-10-31", "2026-10-01"))),
            ExtractionError,
            "ends before it starts",
        ),
        (
            _doc(_stmt(ENTRY.replace("<Dt>2026-10-10</Dt>", "<Dt>10.10.2026</Dt>"))),
            ExtractionError,
            "cannot read date",
        ),
    ],
)
def test_malformed_statements_raise(content: str, error: type[Exception], message: str) -> None:
    with pytest.raises(error, match=message):
        camt053.extract(content, source_file="bad.xml")
