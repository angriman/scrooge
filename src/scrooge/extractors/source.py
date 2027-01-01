"""What every extractor module declares: the one interface the router knows them by.

Each module in `scrooge.extractors`, apart from the helpers (`common`, `ocr`, this one), ends
with `SOURCE = Source(...)` for a statement or `SOURCE = CertificateSource(...)` for a scanned
pension certificate, and `router.SOURCES` lists it. The router reads the file (`reads`), asks
each source in turn whether it `recognises` the text, and runs the first one's `extract`.
`tests/extractors/test_sources.py` refuses a module that does not follow this.

A source recognises a file by its content alone, never by its name. `extract` is a pure
function of the text: no network, no files, no global state, no `print`; it raises an
`ExtractionError` for anything it cannot read, never guesses. What a statement's `extract`
returns has something to reconcile its rows against (`balances`, `controls`, or the accounts
it prints nothing for in `unreconciled`), or the router refuses it. A source whose exports may
hold the statements of several accounts in one file (IBKR) gives `splits`, pure like `extract`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from scrooge.models import Extraction, PensionCertificate

# How the router turns the file into the text a source reads: a CSV/TSV export as UTF-8 (or the
# source's `fallback_encoding`), the text layer of a PDF (pdfplumber), or both when an
# institution exports either. A scan has no text layer: see `CertificateSource`.
Reads = Literal["text", "pdf", "both"]

# Display group for the supported institutions catalog, in presentation order.
SourceGroup = Literal["bank", "broker", "pension"]
GROUPS: tuple[SourceGroup, ...] = ("bank", "broker", "pension")


@dataclass(frozen=True, slots=True, kw_only=True)
class Source:
    """A kind of statement: an export or a PDF with its transactions and the figures to check."""

    name: str  # the module's name; stored with every statement file (never change it)
    label: str  # what its files are called on the import page and in `scrooge import`
    reads: Reads
    group: SourceGroup
    formats: tuple[str, ...]  # concise accepted export formats shown in the import guide
    recognises: Callable[[str], bool]  # whether the text is one of its statements
    extract: Callable[[str, str], Extraction]  # (text, source file name) -> what it states
    # What its text exports may be encoded in when they are not UTF-8 (MT940: Windows-1252).
    # The router reads a file so only when it is no UTF-8 and this source recognises the text.
    fallback_encoding: str | None = None
    # Optional i18n caveat key for institution-specific export or reconciliation requirements.
    note_key: str | None = None
    # The statements of several accounts one of its text exports may hold, each as
    # (account number, the text of a statement of that account alone); () for the statement
    # of one account. The import writes each as a file of its own, as it unpacks a zip.
    splits: Callable[[str], tuple[tuple[str, str], ...]] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CertificateSource:
    """A pension fund's certificate, scanned: read with OCR, it states one balance on one day."""

    name: str  # the module's name; stored with every certificate (never change it)
    label: str
    group: SourceGroup
    formats: tuple[str, ...]
    account: str  # the pension account it states the balance of
    adds_up: bool  # its own figures are checked against each other; else the reader compares
    recognises: Callable[[str], bool]
    extract: Callable[[str], PensionCertificate]
    note_key: str | None = None


def starts_with(*headers: str) -> Callable[[str], bool]:
    """Recognise an export by how its text begins: its header row (or one of its variants)."""

    def recognises(text: str) -> bool:
        return text.startswith(headers)

    return recognises
