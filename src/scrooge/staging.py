"""Stage reconciled statements in the database, then commit them (D16, decided 2026-10-16).

There is no month to close: a person imports statements whenever they have them, of any
period, and commits what was staged. `stage` stores what the pipeline produced for one person.
Of each account a statement covers, what statements of its source have committed already is
left as it is: the rows the statement books there are only compared with what is stored, and
every uncovered day before, between, or after is staged. A staged statement replaces what an
earlier staged import of the same source stored for the same accounts and days. The dashboards
see nothing of it until `commit`. A day is staged only once it is over: what a statement books
on the day of the import or later waits for the next import.

A pension certificate is a statement of the one day it is dated and gives its account a
balance and no rows. The balance a yearly certificate says its year began with is stored like
the one a bank statement opens with: for a day before its own, and only where no certificate
has that day. Each function runs in one database transaction: any failure leaves the database
as it was.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

from scrooge import categories, classification, yamlfiles
from scrooge.categories import Extra
from scrooge.classification import Patterns, names
from scrooge.models import CashBalance, Kind, Transaction, TypedHolding
from scrooge.pipeline import Certificate, Month, Statement
from scrooge.storage import bills, db, holdings, pairs, store, taxonomy
from scrooge.storage.ids import transaction_ids
from scrooge.storage.money import from_nano, to_nano
from scrooge.validation import (
    CertificatesDisagreeError,
    ChainMismatchError,
    MissingStatementError,
    ReconciliationError,
)

# Sources whose rows are booked on an account that another source's statement reconciles:
# savings interest on the Revolut account (D8).
_BOOKED_ON = {"revolut_savings": "revolut"}
_BROKERS = ("ibkr", "tastytrade", "finpension", "morganstanley", "schwab")
_KINDS = dict.fromkeys(_BROKERS, "broker_cash")
_KINDS |= {"swisscard": "card"}
# Only what is income or expense for one person can be internal to the family (D14).
_BETWEEN_OWNERS = frozenset({Kind.EXPENSE, Kind.INCOME})
_NOT_WAITING = "are no longer waiting for a category"
# An account that only certificates feed: carried flat from each balance to the next, as a
# typed account is, and outside the chain of balances (`store.anchors`).
_CARRIED_FLAT = "manual"
# Sources whose export states neither a balance nor what is held, and reaches back only so far:
# what was held before its first row is typed, once, after the import (decided 2026-11-21).
_TYPED_INTO = frozenset({"schwab"})
# Sources whose balance (not holdings) may be typed when their export prints none (Swisscard CSV).
_TYPED_BALANCE = frozenset({"swisscard"})
_RATES_IN = "CHF"
_FINPENSION_SOURCE = "finpension"
_FINPENSION_ACCOUNT = "Finpension 3a"
# How many days apart an older import may have booked a row it shares with a newer one.
_MOVED = timedelta(days=7)

People = Mapping[str, Patterns]


class StagingError(Exception):
    """The statements cannot be staged, committed or taken back as asked."""


class CommittedError(StagingError):
    """What was asked would change what is committed."""


class NothingStagedError(StagingError):
    """There is no such staged statement for this person in the database."""


class UncategorizedRowsError(StagingError):
    """Staged rows still have no category: they cannot be committed."""


class DuplicateStatementError(StagingError):
    """Two statements of one source cover the same days of an account: counted twice."""


class OtherOwnerError(StagingError):
    """The statement is of an account whose statements were imported for another person."""


class ClosedAccountError(StagingError):
    """Something is booked, stated or typed for a closed account after the day it was closed."""


@dataclass(frozen=True, slots=True)
class Batch:
    """Statements of one person, as the pipeline produced them.

    `month` is the pipeline's result for exactly these `statements`: reconciled and classified.
    `people` maps each person to the patterns that recognise them as a counterparty (D14).
    """

    owner: str
    statements: Sequence[Statement]
    month: Month
    people: People
    categories: Sequence[Extra] | None = None  # editable categories from `categories.yaml`
    # Pension certificates: not part of `month`, which may then be empty.
    certificates: Sequence[Certificate] = ()


@dataclass(frozen=True, slots=True)
class Staged:
    """What an import left in the database."""

    files: tuple[int, ...]  # the statement files it staged
    transactions: int  # rows it staged
    uncategorized: int  # of the owner's staged rows, from this import or an earlier one
    # What an earlier statement would settle: it blocks the commit, not the import.
    gaps: tuple[str, ...] = ()
    # Rows of the statements on days already committed: found there and left alone.
    already: int = 0
    # Where the statements and what is committed disagree. Nothing was changed there.
    differences: tuple[str, ...] = ()
    later: int = 0  # rows booked on the day of the import or after: for the next import
    # Statements with nothing new: every day of them is committed (or not over yet).
    nothing_new: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Part:
    """What of one statement can be staged."""

    statement: Statement
    accounts: Mapping[str, int]  # name -> id of every account it touches
    period: tuple[date, date]  # up to the last day that is over
    balances: tuple[CashBalance, ...]  # their closing on that day
    # account name -> disjoint uncovered (start, end) spans to stage; () when all are committed
    spans: Mapping[str, tuple[tuple[date, date], ...]]
    # account name -> committed (low, high) spans overlapped by `period`
    committed: Mapping[str, tuple[tuple[date, date], ...]]

    @property
    def staged(self) -> bool:
        return any(self.spans.values())

    @property
    def first(self) -> date:
        return min(span[0] for spans in self.spans.values() for span in spans)

    @property
    def last(self) -> date:
        return max(span[1] for spans in self.spans.values() for span in spans)

    def covers(self, account: str, day: date) -> bool:
        return any(low <= day <= high for low, high in self.spans[account])


def stage(conn: sqlite3.Connection, batch: Batch, now: datetime) -> Staged:
    """Store the statements for their owner, replacing an earlier staged import of the same.

    A statement may overlap days that are committed — at its start, its end, or in the middle,
    as a wider re-export does: committed days are left as they are, rows booked in them are
    only compared with what is stored (`Staged.differences`), and every uncovered range before,
    between, or after them is staged. A certificate of a day another committed certificate
    states is refused.
    """
    owner, people = batch.owner, batch.people
    statements = in_date_order(batch.statements)
    over = now.date() - timedelta(days=1)  # the last day that is over
    with db.transaction(conn):
        owner_id = store.ensure_owner(conn, owner)
        _refuse_other_owners(conn, owner, statements, people)
        store.seed_categories(conn, batch.categories)
        others = {
            store.ensure_owner(conn, name): patterns
            for name, patterns in people.items()
            if name != owner
        }

        by_file: dict[str, list[Transaction]] = {s.filename: [] for s in statements}
        for txn in batch.month.transactions:
            by_file[txn.source_file].append(txn)
        statements, by_file = _match_finpension(conn, owner, owner_id, statements, by_file)
        accounts = {
            s.filename: _accounts(conn, owner_id, s, by_file[s.filename]) for s in statements
        }
        _refuse_clashes(conn, statements, accounts)
        parts = {
            s.filename: _part(conn, s, accounts[s.filename], by_file[s.filename], over)
            for s in statements
        }
        rows = [(s.source, txn) for s in statements for txn in by_file[s.filename]]
        # Ids come from all the rows: the counter among identical ones must not depend on
        # which days are committed or over.
        numbered = list(zip(transaction_ids(owner, rows), (txn for _, txn in rows), strict=True))
        new, old, later = _partition(parts, numbered)
        already, differences = _compare_all(conn, parts, old)

        staged = [part for part in parts.values() if part.staged]
        replaced = _clear_staged(conn, staged)
        files = {part.statement.filename: _store_file(conn, owner_id, part, now) for part in staged}

        leaves = store.leaf_categories(conn)
        for txn_id, txn in new:
            store.insert_transaction(
                conn,
                txn_id,
                txn,
                account=accounts[txn.source_file][txn.account],
                category=store.category_for(leaves, txn.category, txn.amount),
                counterparty_owner=_counterparty_owner(txn, others),
                statement_file=files[txn.source_file],
            )
        for part in staged:
            file_rows = by_file[part.statement.filename]
            _store_balances(conn, part, files[part.statement.filename], file_rows)
            _store_valuation(conn, part, files[part.statement.filename])
        stored, dropped, unchanged = _store_certificates(conn, owner_id, batch.certificates, now)
        replaced |= dropped

        store.drop_unused_files(conn, replaced - set(files.values()) - stored)
        gaps = tuple(str(gap) for gap in _unsettled(conn, owner_id))
        for part in staged:
            _check_overlap(conn, part, by_file[part.statement.filename])
        store.apply_overrides(conn)
        pairs.mark(conn)
        refuse_after_closing(conn, owner_id)
        return Staged(
            files=tuple(sorted({*files.values(), *stored})),
            transactions=len(new),
            uncategorized=store.uncategorized(conn, owner_id),
            gaps=gaps,
            already=already,
            differences=tuple(differences),
            later=later,
            nothing_new=tuple(
                sorted(
                    [*(p.statement.filename for p in parts.values() if not p.staged), *unchanged]
                )
            ),
        )


def _partition(
    parts: Mapping[str, _Part], numbered: Sequence[tuple[str, Transaction]]
) -> tuple[
    list[tuple[str, Transaction]],
    dict[tuple[str, str], list[tuple[str, Transaction]]],
    int,
]:
    """Split rows into new (to stage), old (on committed days), and later (not over yet)."""
    new: list[tuple[str, Transaction]] = []
    old: dict[tuple[str, str], list[tuple[str, Transaction]]] = defaultdict(list)
    later = 0
    for txn_id, txn in numbered:
        part = parts[txn.source_file]
        if txn.booking_date > part.period[1]:
            later += 1
        elif part.covers(txn.account, txn.booking_date):
            new.append((txn_id, txn))
        else:
            old[txn.source_file, txn.account].append((txn_id, txn))
    return new, old, later


def _clear_staged(conn: sqlite3.Connection, staged: Sequence[_Part]) -> set[int]:
    """Remove earlier staged rows that `staged` replaces; committed rows are never touched."""
    replaced: set[int] = set()
    for part in staged:
        file_period = (part.first, part.last)
        for name, account_id in part.accounts.items():
            for span in part.spans[name]:
                replaced |= store.delete_statement_rows(
                    conn, part.statement.source, [account_id], span, file_period=file_period
                )
    return replaced


def in_date_order(statements: Iterable[Statement]) -> list[Statement]:
    """The statements by the days they cover, the earliest first, then by name: each is
    staged after the ones its opening balance follows from, whatever the files are called."""
    return sorted(statements, key=lambda s: (*s.extraction.period, s.filename))


def _refuse_other_owners(
    conn: sqlite3.Connection, owner: str, statements: Sequence[Statement], people: People
) -> None:
    """A statement whose account number was imported for another person, or that the
    patterns of another person recognise (an IBAN in `owners` of the config), is theirs."""
    for statement in statements:
        number = statement.extraction.account_id
        if not number:
            continue
        other = store.owner_of_number(conn, number)
        if other is None and not any(p.search(number) for p in people.get(owner, ())):
            other = next(
                (
                    name
                    for name, patterns in people.items()
                    if name != owner and any(p.search(number) for p in patterns)
                ),
                None,
            )
        if other is not None and other != owner:
            msg = f"{statement.filename} is of {other}'s account {number}, not of {owner}'s"
            raise OtherOwnerError(msg)


def _part(
    conn: sqlite3.Connection,
    statement: Statement,
    accounts: Mapping[str, int],
    rows: Sequence[Transaction],
    over: date,
) -> _Part:
    """What of the statement is new: each account's uncovered spans around what is committed of it,
    up to the last day that is over."""
    extraction = statement.extraction
    first, last = extraction.period
    balances = extraction.balances
    if extraction.balances_on_export and last <= over:
        msg = (
            f"{statement.filename} has no bookings and runs to {last}: its balance is the one when "
            f"it was exported, which may have changed after {last}. Export it up to today"
        )
        raise StagingError(msg)
    if last > over:
        if extraction.holdings is not None or extraction.values:
            msg = (
                f"{statement.filename} runs to {last}, which is not over yet, and says what was "
                f"held on that day: export it up to {over}"
            )
            raise StagingError(msg)
        moved: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for txn in rows:
            if txn.booking_date > over:
                moved[txn.account, txn.currency] += txn.amount
        balances = tuple(
            replace(b, closing=b.closing - moved[b.account, b.currency]) for b in balances
        )
        last = over
    committed = {
        name: tuple(
            (low, high)
            for low, high in store.committed_spans(conn, statement.source, account)
            if low <= last and high >= first
        )
        for name, account in accounts.items()
    }
    spans = {name: _uncovered((first, last), committed[name]) for name in accounts}
    return _Part(statement, accounts, (first, last), balances, spans, committed)


def _uncovered(
    period: tuple[date, date], committed: Sequence[tuple[date, date]]
) -> tuple[tuple[date, date], ...]:
    """Sub-ranges of `period` not covered by any of the merged `committed` spans."""
    first, last = period
    if first > last:
        return ()
    spans: list[tuple[date, date]] = []
    cursor = first
    for low, high in committed:
        if cursor < low:
            spans.append((cursor, low - timedelta(days=1)))
        cursor = high + timedelta(days=1)
        if cursor > last:
            return tuple(spans)
    spans.append((cursor, last))
    return tuple(spans)


def _store_file(conn: sqlite3.Connection, owner_id: int, part: _Part, now: datetime) -> int:
    statement = part.statement
    if store.is_committed(conn, owner_id, statement.sha256):
        # The same bytes, committed when their last days were not over: the days staged
        # now would be counted as committed under the file committed then.
        msg = (
            f"{statement.filename} is committed up to the day before it was imported: "
            "download it again to import the days after"
        )
        raise CommittedError(msg)
    file_id = store.upsert_statement_file(
        conn,
        owner_id,
        source=statement.source,
        filename=statement.filename,
        sha256=statement.sha256,
        period=(part.first, part.last),
        reconciled="yes" if _has_figures(statement) else "nothing_to_check",
        imported_at=db.timestamp(now),
        holdings=statement.extraction.holdings is not None and part.last == part.period[1],
        account_number=statement.extraction.account_id,
    )
    staged = [part.accounts[name] for name, spans in part.spans.items() if spans]
    store.link_accounts(conn, file_id, staged)
    return file_id


def _balance_on(balance: CashBalance, rows: Sequence[Transaction], day: date) -> Decimal:
    """The statement's running balance for `balance.account` at the end of `day`."""
    return balance.opening + sum(
        (
            txn.amount
            for txn in rows
            if txn.account == balance.account
            and txn.currency == balance.currency
            and txn.booking_date <= day
        ),
        Decimal(0),
    )


def _store_balances(
    conn: sqlite3.Connection, part: _Part, file_id: int, rows: Sequence[Transaction]
) -> None:
    """Store the opening and closing balances of the statement's staged spans.

    An account covered from its first day stores its opening balance; one covered to its last
    day stores its closing balance; one whose staged span ends before committed days keeps
    any committed balance already on that boundary (and is checked against it by
    `_check_overlap`).
    """
    first, last = part.period
    for balance in part.balances:
        spans = part.spans[balance.account]
        if not spans:
            continue
        account = part.accounts[balance.account]
        if spans[0][0] == first:
            store.set_opening_balance(
                conn, account, first - timedelta(days=1), balance.opening, file_id
            )
        if spans[-1][1] == last:
            store.set_closing_balance(conn, account, last, balance.closing, file_id)
        else:
            end = spans[-1][1]
            store.set_opening_balance(conn, account, end, _balance_on(balance, rows, end), file_id)


def _check_overlap(conn: sqlite3.Connection, part: _Part, rows: Sequence[Transaction]) -> None:
    """A balance statement that stages days before committed ones must agree with every
    committed balance it passes through."""
    first, last = part.period
    for balance in part.balances:
        spans = part.spans[balance.account]
        committed = part.committed[balance.account]
        if not spans or not committed or spans[0][0] >= committed[-1][0]:
            continue
        account = part.accounts[balance.account]
        for day, standing in store.committed_balances(
            conn, account, (first - timedelta(days=1), last)
        ):
            reached = _balance_on(balance, rows, day)
            if reached != standing:
                raise ChainMismatchError(
                    balance.account,
                    balance.currency,
                    (first - timedelta(days=1), day),
                    standing,
                    reached,
                )


def _compare_all(
    conn: sqlite3.Connection,
    parts: Mapping[str, _Part],
    old: Mapping[tuple[str, str], Sequence[tuple[str, Transaction]]],
) -> tuple[int, list[str]]:
    already = sum(len(found) for found in old.values())
    differences: list[str] = []
    for part in parts.values():
        filename = part.statement.filename
        for account, committed in part.committed.items():
            found = old.get((filename, account), ())
            for span in committed:
                in_span = [
                    (tid, txn) for tid, txn in found if span[0] <= txn.booking_date <= span[1]
                ]
                unknown, absent = _compare(conn, part, account, span, in_span)
                already -= len(unknown)
                differences += [*unknown, *absent]
    return already, differences


def _compare(
    conn: sqlite3.Connection,
    part: _Part,
    account: str,
    span: tuple[date, date],
    old: Sequence[tuple[str, Transaction]],
) -> tuple[list[str], list[str]]:
    """How the statement's rows booked on committed days of the account differ from what is
    stored there: the rows of the statement that are not stored, and the stored rows it does
    not have.

    A row is the same row when its id is (D15), or when it happened on the same day with the
    same amount and text: an older import may have booked it on another day (before
    2026-10-16 a Migros row was booked on its value date and a Revolut row on the day it
    started). When the statement begins inside what is committed, what is stored is looked at
    from the day of its first row in that span.
    """
    statement = part.statement
    low, high = span
    if part.period[0] < low:
        first, last = low, min(part.period[1], high)
    elif not old:
        return [], []
    else:
        first = min(txn.booking_date for _, txn in old)
        last = high if part.period[1] > high else max(txn.booking_date for _, txn in old)
    window = (first - _MOVED, last + _MOVED)
    stored = store.statement_rows(
        conn, statement.source, [part.accounts[account]], window, committed_only=True
    )
    found = {txn_id for txn_id, _ in old}
    unmatched = [(txn_id, txn) for txn_id, txn in old if txn_id not in stored]
    absent = {
        txn_id: row
        for txn_id, row in stored.items()
        if txn_id not in found and first <= row.booked <= last
    }
    loose = Counter(row.same for txn_id, row in stored.items() if txn_id not in found)
    unknown: list[str] = []
    for _, txn in unmatched:
        same = store.transaction_same_row(txn)
        if loose[same]:
            loose[same] -= 1
            continue
        unknown.append(
            f"{txn.account} {txn.booking_date}: {txn.description} ({txn.amount} "
            f"{txn.currency}) is in {statement.filename} and is not among the committed rows"
        )
    moved = Counter(store.transaction_same_row(txn) for _, txn in unmatched)
    missing: list[str] = []
    for row in absent.values():
        if moved[row.same]:
            moved[row.same] -= 1
            continue
        missing.append(f"{row.text} is committed and is not in {statement.filename}")
    return unknown, missing


def _store_certificates(
    conn: sqlite3.Connection, owner_id: int, certificates: Sequence[Certificate], now: datetime
) -> tuple[set[int], set[int], list[str]]:
    """Give each certificate's account the balance it states for its day.

    A certificate read again, or a new scan of it, replaces what it stored while it is
    staged; once committed, the same file read again changes nothing and another one of that
    day is refused. One of another day adds a balance and leaves the others. The balance its
    year began with goes on that earlier day unless the certificate of that day is stored,
    which keeps it; two that state a day differently are refused. Returns the files now
    stored, the files whose balances were replaced and the certificates already committed.
    """
    seen: dict[tuple[str, date], str] = {}
    stored: set[int] = set()
    replaced: set[int] = set()
    unchanged: list[str] = []
    for certificate in sorted(certificates, key=lambda c: (c.stated.as_of, c.filename)):
        stated = certificate.stated
        other = seen.setdefault((certificate.account, stated.as_of), certificate.filename)
        if other != certificate.filename:
            msg = (
                f"{other} and {certificate.filename} are both certificates of "
                f"{certificate.account} for {stated.as_of}"
            )
            raise DuplicateStatementError(msg)
        account = store.ensure_account(
            conn,
            owner_id,
            name=certificate.account,
            kind=_CARRIED_FLAT,
            currency=stated.currency,
            source=stated.source,
        )
        committed = store.committed_file(conn, stated.source, account, stated.as_of)
        if committed == certificate.sha256:
            unchanged.append(certificate.filename)
            continue
        if committed is not None:
            msg = (
                f"a certificate of {certificate.account} for {stated.as_of} is committed: "
                f"take it back before {certificate.filename} replaces it"
            )
            raise CommittedError(msg)
        day = (stated.as_of, stated.as_of)
        replaced |= store.delete_statement_rows(conn, stated.source, [account], day)
        file_id = store.upsert_statement_file(
            conn,
            owner_id,
            source=stated.source,
            filename=certificate.filename,
            sha256=certificate.sha256,
            period=day,
            reconciled="yes" if certificate.adds_up else "nothing_to_check",
            imported_at=db.timestamp(now),
        )
        store.link_accounts(conn, file_id, [account])
        days = [(stated.as_of, stated.balance), *([stated.opened] if stated.opened else [])]
        for on, balance in days:  # what is left on a day now is another certificate's
            if store.typed_on(conn, account, on):
                # Never replaced: a discarded certificate would take the typed figure with it.
                msg = (
                    f"{certificate.filename} states {certificate.account} on {on}, for which a "
                    f"figure was typed: remove it with `scrooge balance --remove "
                    f'"{certificate.account}" {on}`, then import it again'
                )
                raise CommittedError(msg)
            standing = store.balance_on(conn, account, on, stated=True)
            if standing is not None and standing != balance:
                raise CertificatesDisagreeError(
                    certificate.account, stated.currency, on, balance, standing
                )
        if not store.is_committed_balance(conn, account, stated.as_of):
            # A day a committed certificate states as its year's opening stays its own: the
            # figure was checked above and discarding this file must not take it away.
            store.set_closing_balance(conn, account, stated.as_of, stated.balance, file_id)
        if stated.opened:
            store.set_opening_balance(conn, account, *stated.opened, file_id)
        stored.add(file_id)
    return stored, replaced, unchanged


def _store_valuation(conn: sqlite3.Connection, part: _Part, file_id: int) -> None:
    """What the statement says its accounts held and were worth at the end of its period.

    Stored only when the statement's end is staged (`part.last == part.period[1]`): when it
    falls inside committed days, those days already hold their own valuation.
    """
    extraction, last = part.statement.extraction, part.period[1]
    if part.last < last:
        return
    store.set_statement_values(conn, file_id, extraction.values)
    # the only rates the database keeps; they go with the statement, as its holdings do
    kept = {rate.currency: rate.rate for rate in extraction.rates if rate.base == _RATES_IN}
    store.set_statement_rates(conn, file_id, last, kept)
    for holding in extraction.holdings or ():
        spans = part.spans[holding.account]
        if spans and spans[-1][1] == last:
            store.set_holding(conn, part.accounts[holding.account], last, holding, file_id)


@dataclass(frozen=True, slots=True)
class FileReadiness:
    """Structural readiness of one staged file: reconciliation or overlap issues on this file,
    and the staged files that must be committed with or before it."""

    file_id: int
    reasons: tuple[str, ...] = ()
    requires: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class _TrackRules:
    """Overlap errors and direct prerequisites across all `(account_id, source)` tracks."""

    overlaps: dict[int, list[str]]
    requires: dict[int, dict[int, str]]


def _selected_files(
    conn: sqlite3.Connection, owner: str, owner_id: int | None, file_ids: Sequence[int]
) -> list[store.StatementFile]:
    wanted = list(dict.fromkeys(file_ids))
    if not wanted:
        return []
    owned = {} if owner_id is None else {f.id: f for f in store.statement_files(conn, owner_id)}
    chosen: list[store.StatementFile] = []
    for file_id in wanted:
        found = owned.get(file_id)
        if found is None:
            msg = f"{owner} has no statement {file_id}"
            raise NothingStagedError(msg)
        if found.committed_at is not None:
            msg = f"{found.filename} is already committed"
            raise CommittedError(msg)
        chosen.append(found)
    chosen.sort(key=lambda f: (*f.period, f.source, f.id))
    return chosen


def _assign_unmatched(
    conn: sqlite3.Connection, owner_id: int, file_ids: Sequence[int], unmatched: str
) -> None:
    """Assign remaining uncategorized rows in `file_ids` to `unmatched` (or `categories.UNSORTED`),
    preserving each row's kind (so transfers remain excluded from cash flow) and writing no
    override."""
    rows = store.waiting_in_files(conn, owner_id, file_ids)
    if not rows:
        return
    fallback = unmatched.strip() or categories.UNSORTED
    category = store.category_key(conn, fallback)
    leaves = store.leaf_categories(conn)
    for row in rows:
        chosen = store.category_id_for(leaves, category, from_nano(row.amount_nano), fallback)
        store.set_category(conn, row.id, chosen, "rule", row.kind)


def commit(  # noqa: PLR0913  # owner, time, selection, and uncategorized fallback
    conn: sqlite3.Connection,
    *,
    owner: str,
    now: datetime,
    file_ids: Sequence[int] | None = None,
    allow_uncategorized: bool = False,
    unmatched: str = "",
) -> list[store.StatementFile]:
    """Make every statement staged for `owner` (or only `file_ids` when given) visible to the
    dashboards; returns them.

    Refused while a selected staged row has no category (unless `allow_uncategorized` is True,
    which files remaining uncategorized rows under `unmatched` or `categories.UNSORTED` atomically
    inside the commit transaction), while a selected subset introduces a chronological hole or
    touches overlapping staged files, or while a statement balance does not follow from the one
    before it (a missing statement), or holdings do not.
    """
    with db.transaction(conn):
        owner_id = store.owner_id(conn, owner)
        if file_ids is None:
            files = [] if owner_id is None else store.statement_files(conn, owner_id, staged=True)
            selected_ids: list[int] | None = None
        else:
            files = _selected_files(conn, owner, owner_id, file_ids)
            selected_ids = [f.id for f in files]
        if owner_id is None or not files:
            return []
        if not allow_uncategorized:
            pending = store.uncategorized(conn, owner_id, file_ids=selected_ids)
            if pending:
                msg = f"{pending} staged transactions still need a category"
                raise UncategorizedRowsError(msg)
        if selected_ids is not None:
            _check_order(conn, owner_id, set(selected_ids))
        for gap in _unsettled(conn, owner_id, file_ids=selected_ids):
            raise gap
        committed_ids = [f.id for f in files]
        if allow_uncategorized:
            _assign_unmatched(conn, owner_id, committed_ids, unmatched)
        store.commit_files(conn, committed_ids, db.timestamp(now))
        return files


def uncommit(conn: sqlite3.Connection, *, owner: str, file_id: int) -> store.StatementFile:
    """Take a committed statement back: it is staged again, to be removed or committed.

    Only one at either end of what is committed of its accounts: one in between would leave
    a hole in what the dashboards see.
    """
    with db.transaction(conn):
        found = _file_of(conn, owner, file_id)
        if found.committed_at is None:
            msg = f"{found.filename} is not committed"
            raise StagingError(msg)
        around = store.later_committed(conn, file_id)
        if around:
            msg = (
                f"{found.filename} is between other committed statements ({', '.join(around)}): "
                "take back the later ones first"
            )
            raise CommittedError(msg)
        store.uncommit_file(conn, file_id)
        return found


def _drop_staged(conn: sqlite3.Connection, owner_id: int, file_ids: Iterable[int]) -> None:
    for file_id in file_ids:
        store.delete_file(conn, file_id)
    _unsettled(conn, owner_id)  # the derived rows, without what they gave
    pairs.mark(conn)


def discard(conn: sqlite3.Connection, *, owner: str, file_id: int) -> store.StatementFile:
    """Remove a staged statement and everything it staged. Its original file is kept."""
    with db.transaction(conn):
        found = _file_of(conn, owner, file_id)
        if found.committed_at is not None:
            msg = f"{found.filename} is committed: take it back first"
            raise CommittedError(msg)
        owner_id = store.ensure_owner(conn, owner)
        _drop_staged(conn, owner_id, (file_id,))
        return found


def discard_many(
    conn: sqlite3.Connection, *, owner: str, file_ids: Sequence[int] | None = None
) -> list[store.StatementFile]:
    """Remove staged statements of `owner` (or all of them when `file_ids` is None) and
    everything they staged, in one transaction. Original files on disk are kept.

    Refuses committed statements (`CommittedError`) or statements not belonging to `owner`
    (`NothingStagedError`) before deleting anything.
    """
    with db.transaction(conn):
        owner_id = store.owner_id(conn, owner)
        if file_ids is None:
            files = [] if owner_id is None else store.statement_files(conn, owner_id, staged=True)
        else:
            files = _selected_files(conn, owner, owner_id, file_ids)
        if owner_id is None or not files:
            return []
        _drop_staged(conn, owner_id, (f.id for f in files))
        return files


def _file_of(conn: sqlite3.Connection, owner: str, file_id: int) -> store.StatementFile:
    owner_id = store.owner_id(conn, owner)
    files = [] if owner_id is None else store.statement_files(conn, owner_id)
    found = next((f for f in files if f.id == file_id), None)
    if found is None:
        msg = f"{owner} has no statement {file_id}"
        raise NothingStagedError(msg)
    return found


@contextmanager
def _rules_kept() -> Iterator[dict[Path, bytes | None]]:
    """Yields a place for what each rules file held before it was touched, byte for byte
    (None: no file; `yamlfiles.snapshot`).

    Whatever raises inside, those files that changed are put back: a rule is never saved for a
    choice the database did not keep. The lock of every writer of these files (`yamlfiles`) is
    held throughout, so that what is put back is never another change made meanwhile. When a
    file cannot be put back, the others still are, and the error says which could not, after
    what went wrong first.
    """
    before: dict[Path, bytes | None] = {}
    with yamlfiles.LOCK:
        try:
            yield before
        except BaseException as exc:
            failed = yamlfiles.put_back(before)
            if failed:
                msg = f"{exc}; and {', '.join(failed)} could not be put back as it was"
                raise StagingError(msg) from exc
            raise


BACKUPS = "backups"  # the folder of the copies, next to the database
# Of the copies made before a commit, a change of categories or a new schema (`copy_before`)
# this many, the newest, are kept once the operation has succeeded; the rest are removed. The
# backups of `scrooge backup` are another kind and never counted or removed here.
COPIES_KEPT = 10


def copy_before(conn: sqlite3.Connection, database: Path, now: datetime) -> Path:
    """Save a copy of the database in `backups/` next to it, under a name no copy has yet.

    Two commits in one second get two files: dropping the copy of the one that changed
    nothing never takes away the copy the other one kept.
    """
    folder = database.parent / BACKUPS
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{database.stem}-{now:%Y%m%dT%H%M%S}"
    taken = 0
    while True:
        copy = folder / (f"{stem}-{taken + 1}.db" if taken else f"{stem}.db")
        try:
            copy.open("xb").close()  # claimed here: a commit in another thread takes the next
        except FileExistsError:
            taken += 1
        else:
            break
    db.backup(conn, copy)
    return copy


def copies(database: Path) -> list[Path]:
    """The copies `copy_before` made of `database`, oldest first.

    Only files named exactly as it names them: `<stem>-YYYYmmddTHHMMSS.db`, with `-2`, `-3`...
    for the further ones of a second. Ordered by that moment and number, never by mtime: a
    copy restored or touched later is no newer for it.
    """
    folder = database.parent / BACKUPS
    pattern = re.compile(rf"{re.escape(database.stem)}-(\d{{8}}T\d{{6}})(?:-(\d+))?\.db")
    found: list[tuple[str, int, Path]] = []
    for path in folder.iterdir() if folder.is_dir() else ():
        match = pattern.fullmatch(path.name)
        if not match or not path.is_file():
            continue
        try:
            datetime.fromisoformat(match[1])
        except ValueError:  # digits of no real moment: a file of someone else's
            continue
        found.append((match[1], int(match[2] or 1), path))
    return [path for _, _, path in sorted(found)]


def prune_copies(database: Path, *, keep: Path) -> list[Path]:
    """Remove all but the newest `COPIES_KEPT` copies of `database`, and `keep` whichever its
    age: the one just made. Call it only once the operation that made `keep` has succeeded,
    so that a copy a failed one needs is never among those removed.

    A copy that cannot be removed is left, and the others still are: pruning is housekeeping
    and never fails what it follows. Returns the copies removed, oldest first.
    """
    removed: list[Path] = []
    for path in copies(database)[:-COPIES_KEPT]:
        if path == keep:
            continue
        try:
            path.unlink()
        except OSError:  # locked, read-only folder, gone already: left for the next time
            continue
        removed.append(path)
    return removed


def commit_with_copy(  # noqa: PLR0913  # owner, time, selection, and uncategorized fallback
    conn: sqlite3.Connection,
    database: Path,
    *,
    owner: str,
    now: datetime,
    file_ids: Sequence[int] | None = None,
    allow_uncategorized: bool = False,
    unmatched: str = "",
) -> tuple[list[store.StatementFile], Path | None]:
    """Commit what is staged for `owner` (or only `file_ids` when given) after saving a copy of
    the database next to it.

    Returns the statements committed and the copy, None when nothing was staged or selected. The
    copy is dropped when nothing changed, including when the commit is refused; when it is kept,
    the older copies beyond the newest `COPIES_KEPT` are removed.
    """
    copy = copy_before(conn, database, now)
    try:
        done = commit(
            conn,
            owner=owner,
            now=now,
            file_ids=file_ids,
            allow_uncategorized=allow_uncategorized,
            unmatched=unmatched,
        )
    except BaseException:
        copy.unlink()
        raise
    if not done:
        copy.unlink()
        return done, None
    prune_copies(database, keep=copy)
    return done, copy


@dataclass(frozen=True, slots=True)
class Remember:
    """Where a choice of category is saved as a rule, as `--review` does (plan 5.4)."""

    shared: Path  # the rules both people share
    own: Path  # the owner's rules, for rows that name a person
    people: Patterns  # what recognises a person, anybody
    # What recognises the people other than the owner: on import a rule giving a transfer
    # category does not apply to a row naming one of them (`classification.between_people`).
    others: Patterns = ()


@dataclass(frozen=True, slots=True)
class Choice:
    """One category for some rows, as `categorize` gives it."""

    ids: Collection[str]
    category: str
    rule: bool = False  # remembered as a rule, where there is a place for rules
    change: bool = False  # the rows have a category, which was wrong


def categorize(  # noqa: PLR0913  # whose rows, which, what for, and how it is remembered
    conn: sqlite3.Connection,
    *,
    owner: str,
    ids: Collection[str],
    category: str,
    now: datetime,
    remember: Remember | None,
    change: bool = False,
) -> int:
    """Give `category` to staged rows of `owner` that have none. Returns how many. It is named
    by its key or its label (`store.category_key`); a rule names it by its label.

    With `remember` the choice also becomes a rule for each counterparty and direction among
    the rows, so the next import makes it again. Without, it is kept as an override of these
    rows alone. A transfer category makes an income or expense a transfer, as a rule would.
    Rule files are left as they were when anything fails.

    With `change` the rows are instead ones that have a category, which was wrong, staged or
    committed (the dashboards follow at once): money in or out, nothing a statement
    categorizes itself. The choice is always kept as an override
    of these rows, and a rule to remember it goes before the rules already there, the wrong
    one among them. A transfer given another kind of category is income or an expense again.
    """
    choice = Choice(ids, category, rule=remember is not None, change=change)
    return categorize_all(conn, owner=owner, choices=[choice], now=now, remember=remember)


def categorize_all(
    conn: sqlite3.Connection,
    *,
    owner: str,
    choices: Sequence[Choice],
    now: datetime,
    remember: Remember | None,
) -> int:
    """Make each choice as `categorize` does, all together: when one cannot be made, none is,
    and the rule files are left as they were. A choice to remember is remembered in
    `remember`, and kept for its rows alone without it. Returns how many rows were given one.
    """
    return categorize_many(conn, [(owner, choices, remember)], now=now)


def categorize_many(
    conn: sqlite3.Connection,
    batches: Sequence[tuple[str, Sequence[Choice], Remember | None]],
    *,
    now: datetime,
) -> int:
    """Make every choice across one or more owners in a single transaction: when any fails,
    none is kept and every modified rule file is put back as it was. Returns how many rows were
    given a category.
    """
    with _rules_kept() as before, db.transaction(conn):
        return sum(
            _categorize(
                conn,
                before,
                owner=owner,
                choice=choice,
                now=now,
                remember=remember if choice.rule else None,
            )
            for owner, choices, remember in batches
            for choice in choices
        )


def _rule_target(
    row: store.Waiting, remember: Remember, *, transfer: bool
) -> tuple[str, str, Path]:
    name = (row.counterparty or row.description).strip()
    if not name:
        msg = "a row without any text cannot become a rule: choose 'just these rows'"
        raise StagingError(msg)
    if len(classification.exact_match(name)) > classification.LONGEST:
        msg = "that text is too long to become a rule: choose 'just these rows'"
        raise StagingError(msg)
    text = f"{row.description}\n{row.counterparty}"
    if transfer and any(pattern.search(text) for pattern in remember.others):
        msg = (
            f"a rule cannot make money to or from another person a transfer ({name}): "
            "choose 'just these rows'"
        )
        raise StagingError(msg)
    named = any(pattern.search(text) for pattern in remember.people)
    flow = "in" if row.amount_nano > 0 else "out"
    return name, flow, remember.own if named else remember.shared


def _categorize(  # noqa: PLR0913  # categorize_all's arguments, with the rule files' state
    conn: sqlite3.Connection,
    before: dict[Path, bytes | None],
    *,
    owner: str,
    choice: Choice,
    now: datetime,
    remember: Remember | None,
) -> int:
    ids, change = choice.ids, choice.change
    category = store.category_key(conn, choice.category)
    owner_id = store.owner_id(conn, owner)
    rows = [] if owner_id is None else store.waiting(conn, owner_id, ids, change=change)
    if not rows or len(rows) != len(set(ids)):
        state = "cannot be given another category" if change else _NOT_WAITING
        msg = f"those rows {state}: load the page again"
        raise StagingError(msg)
    leaves = store.leaf_categories(conn)
    flows = {kind.value for kind in _BETWEEN_OWNERS}
    rules: dict[tuple[str, str], Path] = {}
    for row in rows:
        chosen = store.category_for(leaves, category, from_nano(row.amount_nano), choice.category)
        if chosen is None:
            msg = "no category was chosen"
            raise StagingError(msg)
        transfer = ("transfer", category) in leaves
        kind = row.kind
        if transfer and row.kind in flows:
            kind = Kind.TRANSFER.value
        elif not transfer and row.kind == Kind.TRANSFER.value:
            kind = (Kind.INCOME if row.amount_nano > 0 else Kind.EXPENSE).value
        kept = remember is None or change  # as an override of this row
        store.set_category(conn, row.id, chosen, "manual" if kept else "rule", kind)
        if kept:
            changed = kind if kind != row.kind else None
            store.set_override(conn, row.id, chosen, changed, db.timestamp(now))
        if remember is not None:
            name, flow, where = _rule_target(row, remember, transfer=transfer)
            rules[name, flow] = where
    written = store.category_labels(conn).written(category)
    for (name, flow), where in rules.items():
        if where not in before:
            before[where] = yamlfiles.snapshot(where)
        classification.append_rule(where, name, flow, written, first=change)
    return len(rows)


def _resolve_add_group(
    extras: Sequence[Extra], *, name: str, group: str, allow_new_group: bool
) -> str:
    """Resolve the expense group for `add_category`: empty uses `name` (own group), existing
    groups normalize to their written label, and new group names require `allow_new_group=True`."""
    if not group:
        return name
    cleaned = " ".join(group.split())
    group_key = categories.key(cleaned)
    if group_key in categories.groups(extras):
        return categories.Labels.of(extras).written(group_key)
    if not allow_new_group:
        msg = f"no group of categories named {group!r}"
        raise StagingError(msg)
    if not group_key:
        msg = "a group needs a name, with a letter or a digit"
        raise StagingError(msg)
    if group_key != categories.key(name) and group_key in categories.names(extras):
        msg = f"{cleaned} is a category of its own, not one that others go under"
        raise StagingError(msg)
    return cleaned


def add_category(  # noqa: PLR0913  # db, file, category fields, and new-group flag
    conn: sqlite3.Connection,
    file: Path,
    *,
    name: str,
    side: str,
    group: str,
    allow_new_group: bool = False,
) -> Extra:
    """Add a category to the taxonomy: in `file` (`categories.yaml`), which every import
    reads, and in the database. Returns it.

    `side` is `expenses`, `income` or `transfer`. An expense goes under `group`, one of the
    top-level categories there are (or a new named group when `allow_new_group=True`), or under
    a new one named like itself when no group is given.
    """
    name = " ".join(name.split())
    if not categories.key(name):
        msg = "a category needs a name, with a letter or a digit"
        raise StagingError(msg)
    if side not in categories.CATEGORY_SIDES:
        msg = "a category is added to expenses, income or transfers"
        raise StagingError(msg)
    with _rules_kept() as before, db.transaction(conn):
        extras = categories.load(file)
        store.seed_categories(conn, extras)
        leaves = store.leaf_categories(conn)
        new = categories.key(name)
        conflict = (
            new in categories.SYSTEM
            or (side, new) in leaves
            or ("transfer", new) in leaves
            or (side == "transfer" and any(key == new for _, key in leaves))
        )
        if conflict:
            msg = f"there is already a category {name!r}"
            raise StagingError(msg)
        group_name = (
            _resolve_add_group(extras, name=name, group=group, allow_new_group=allow_new_group)
            if side == "expenses"
            else ""
        )
        extra = Extra(name, side, group_name)
        before[file] = yamlfiles.snapshot(file)
        categories.add(file, extra)
        loaded = categories.load(file)
        store.seed_categories(conn, loaded)
        taxonomy.sync_order(conn, loaded)
        return extra


def type_balance(  # noqa: PLR0913  # one fact: who, which account, when, how much
    conn: sqlite3.Connection, *, owner: str, account: str, day: date, amount: Decimal, currency: str
) -> None:
    """Record what an account held at the end of `day`, where no statement says it.

    For accounts that are only ever typed (a closed bank): the account is created on first
    use, and can never also be fed from statements. A pension fund's account, fed by its
    certificates, takes typed balances too (decided 2026-11-21): what the fund shows online
    between two certificates, from its first certificate's day on. A day a certificate states
    cannot be typed; and a certificate of a day typed is refused until that figure is removed
    (`remove_typed`), so that discarding it never takes the figure with it.
    """
    with db.transaction(conn):
        owner_id = store.ensure_owner(conn, owner)
        found = store.account_of(conn, owner_id, account)
        if found is not None and found.source in _TYPED_INTO | _TYPED_BALANCE:
            account_id = store.ensure_account(
                conn,
                owner_id,
                name=account,
                kind=found.kind,
                currency=currency,
                source=found.source,
            )
            _refuse_stated_day(conn, account, account_id, day, currency)
            store.set_typed_balance(conn, account_id, day, amount)
            _refuse_unfollowed_balances(conn, account, account_id)
            refuse_after_closing(conn, owner_id)
            return
        source = found.source if found is not None and found.kind == _CARRIED_FLAT else None
        account_id = store.ensure_account(
            conn, owner_id, name=account, kind=_CARRIED_FLAT, currency=currency, source=source
        )
        if source is not None:
            _refuse_certified_day(conn, account, account_id, day, currency)
        store.set_typed_balance(conn, account_id, day, amount)
        refuse_after_closing(conn, owner_id)


def _refuse_unfollowed_balances(conn: sqlite3.Connection, name: str, account: int) -> None:
    """Each balance typed into an account its export feeds must follow from the one before,
    with what the export booked in between: a figure that does not is refused as it is typed,
    not found later by a check that would block every commit of its owner."""
    known = store.balances_of(conn, account)
    for (before, held), (day, now) in pairwise(known):
        reached = held + from_nano(store.own_flow(conn, account, before, day))
        if reached != now:
            msg = (
                f"{name}: {now} on {day} does not follow from {held} on {before} and what its "
                f"export booked in between ({reached}): type the figure the broker shows"
            )
            raise store.AccountMismatchError(msg)


def _refuse_unfollowed_holdings(
    conn: sqlite3.Connection, name: str, owner_id: int, account: int
) -> None:
    """A quantity typed into an account its export feeds must follow from the one typed before
    and the export's rows in between, as a statement's printed holdings must."""
    for holding in holdings.held(conn, owner_id=owner_id):
        if holding.account_id == account and holding.mismatches:
            first = holding.mismatches[0]
            msg = (
                f"{name}: {first.printed} on {first.day} does not follow from what was typed "
                f"before and what its export booked ({first.derived}): type the figure the "
                "broker shows"
            )
            raise store.AccountMismatchError(msg)


def _refuse_stated_day(
    conn: sqlite3.Connection, name: str, account: int, day: date, currency: str
) -> None:
    """A day a statement already states a balance for cannot be overwritten by a typed one."""
    stated = store.balance_on(conn, account, day, stated=True)
    if stated is not None:
        msg = (
            f"{name} has a statement balance for {day} ({stated:,.2f} {currency}): type "
            "the figures of other days"
        )
        raise CommittedError(msg)


def _refuse_certified_day(
    conn: sqlite3.Connection, name: str, account: int, day: date, currency: str
) -> None:
    """A pension fund's figure is typed only between its certificates' days, from the first."""
    stated = store.balance_on(conn, account, day, stated=True)
    if stated is not None:
        msg = (
            f"{name} has a certificate for {day}, which says {stated:,.2f} {currency}: type "
            "the figures of other days"
        )
        raise store.AccountMismatchError(msg)
    first = store.first_stated_day(conn, account)
    if first is not None and day < first:
        msg = f"{name} counts from its first certificate's day, {first}: type a later day"
        raise store.AccountMismatchError(msg)


def remove_typed(
    conn: sqlite3.Connection, *, owner: str, account: str, day: date, symbol: str = ""
) -> None:
    """Remove the balance typed for `account` on `day`, or what was typed of `symbol` then.

    An account only ever typed that is left with nothing is removed too, so that its name can
    be fed by statements or certificates after all.
    """
    with db.transaction(conn):
        owner_id = store.owner_id(conn, owner)
        found = None if owner_id is None else store.account_of(conn, owner_id, account)
        removed = found is not None and (
            store.remove_typed_holding(conn, found.id, symbol, day)
            if symbol
            else store.remove_typed_balance(conn, found.id, day)
        )
        if not removed or found is None:
            what = f"{symbol} " if symbol else ""
            msg = f"nothing {what}was typed for {account} of {owner} on {day}"
            raise NothingStagedError(msg)
        if found.source is None:
            store.drop_if_empty(conn, found.id)


def apply_typed_holding(
    conn: sqlite3.Connection,
    *,
    owner: str,
    account: str,
    day: date,
    holding: TypedHolding,
) -> None:
    """Record a typed holding within the caller's active transaction."""
    if not holding.quantity.is_finite() or holding.quantity < 0:
        msg = f"{holding.quantity} is no number of shares held"
        raise StagingError(msg)
    owner_id = store.ensure_owner(conn, owner)
    found = store.account_of(conn, owner_id, account)
    if found is not None and found.kind == _CARRIED_FLAT and found.source is not None:
        msg = f"{account} is a pension fund's account: it holds no shares"
        raise store.AccountMismatchError(msg)
    if found is not None and found.source in _TYPED_INTO:
        if holding.currency != found.currency:
            msg = f"account {account!r} is in {found.currency}, not {holding.currency}"
            raise store.AccountMismatchError(msg)
        store.set_typed_holding(conn, found.id, day, holding)
        _refuse_unfollowed_holdings(conn, account, owner_id, found.id)
        refuse_after_closing(conn, owner_id)
        return
    if found is not None and found.source is None and found.kind == "manual":
        account_id = found.id
    else:
        account_id = store.ensure_account(
            conn, owner_id, name=account, kind="manual", currency=holding.currency, source=None
        )
    store.set_typed_holding(conn, account_id, day, holding)
    refuse_after_closing(conn, owner_id)


def type_holding(
    conn: sqlite3.Connection,
    *,
    owner: str,
    account: str,
    day: date,
    holding: TypedHolding,
) -> None:
    """Record how many of one instrument an account held at the end of `day`, where no
    statement says it: shares at a broker with no statement this reads (decided 2026-11-21).

    The account is a typed one, as `type_balance` makes, and never has statements. Made by
    this, it is in the instrument's currency; it may hold instruments in other currencies
    too. What it holds of the instrument counts from the first day typed, at each day's close,
    and stays until another quantity is typed: the other instruments are not touched.

    Or the account is fed by an export that says neither what it holds nor its balance, and
    reaches back only so far (`_TYPED_INTO`: Schwab's): the quantity typed is a known point of
    its instrument, as a statement that printed it would be. What the export books runs from
    it, backward too, and a quantity typed later must follow from it: one that does not is
    refused. Its cash is typed with `type_balance`, under the same rule.
    """
    with db.transaction(conn):
        apply_typed_holding(conn, owner=owner, account=account, day=day, holding=holding)


def _closing_balance(
    conn: sqlite3.Connection, account: int, day: date, balances: Sequence[tuple[date, Decimal]]
) -> Decimal:
    anchor = next(((when, amount) for when, amount in reversed(balances) if when <= day), None)
    if anchor is None:
        return Decimal(0)
    return anchor[1] + from_nano(store.own_flow(conn, account, anchor[0], day))


def refuse_after_closing(
    conn: sqlite3.Connection,
    owner_id: int,
    advice: str = "open it again ('scrooge close --reopen') if it is in use",
) -> None:
    """Of each closed account of the owner, nothing is booked after the day it was closed, and
    no balance other than zero or the unchanged closing balance, nor any non-zero security
    quantity, is stated or typed for a later day: a statement or a figure that says otherwise
    is refused, until the account is opened again."""
    closed = store.closed_accounts(conn, owner_id)
    if not closed:
        return
    held = holdings.held(conn, owner_id=owner_id)
    symbols = store.symbols(conn)
    for account, name, day in closed:
        found: list[str] = []
        if (last := store.booked_after(conn, account, day)) is not None:
            found.append(f"rows are booked up to {last}")
        balances = store.balances_of(conn, account)
        closing_balance = _closing_balance(conn, account, day, balances)
        found += [
            f"it held {amount:,.2f} on {when}"
            for when, amount in balances
            if when > day and amount and amount != closing_balance
        ]
        found += [
            f"it held {step.quantity.normalize():f} {symbols[holding.instrument_id]} on {step.day}"
            for holding in held
            if holding.account_id == account
            for step in holding.steps
            if step.day > day and step.quantity
        ]
        if found:
            msg = f"{name} was closed on {day}, and after it {found[0]}: {advice}"
            raise ClosedAccountError(msg)


def _periods_overlap(first: store.AccountFile, second: store.AccountFile) -> bool:
    return first.period[0] <= second.period[1] and second.period[0] <= first.period[1]


def _record_overlaps(staged: Sequence[store.AccountFile], overlaps: dict[int, list[str]]) -> None:
    for idx, first in enumerate(staged):
        for second in staged[idx + 1 :]:
            if _periods_overlap(first, second):
                overlaps[first.file_id].append(
                    f"{first.filename} overlaps staged statement {second.filename} "
                    f"for {first.account}: discard one first"
                )
                overlaps[second.file_id].append(
                    f"{second.filename} overlaps staged statement {first.filename} "
                    f"for {second.account}: discard one first"
                )


def _chain_prerequisites(
    ordered: Sequence[store.AccountFile], requires: dict[int, dict[int, str]]
) -> None:
    for prev, curr in pairwise(ordered):
        if _periods_overlap(prev, curr):
            continue
        requires[curr.file_id].setdefault(
            prev.file_id,
            f"{curr.filename} needs {prev.filename} to be committed first ({curr.account})",
        )


def _track_rules(conn: sqlite3.Connection, owner_id: int) -> _TrackRules:
    tracks: dict[tuple[int, str], list[store.AccountFile]] = defaultdict(list)
    for item in store.account_files(conn, owner_id):
        tracks[item.account_id, item.source].append(item)
    overlaps: dict[int, list[str]] = defaultdict(list)
    requires: dict[int, dict[int, str]] = defaultdict(dict)
    for items in tracks.values():
        staged = [item for item in items if not item.committed]
        if not staged:
            continue
        _record_overlaps(staged, overlaps)
        committed = [item for item in items if item.committed]
        if not committed:
            _chain_prerequisites(staged, requires)
            continue
        c_min = min(item.period[0] for item in committed)
        c_max = max(item.period[1] for item in committed)
        after = [item for item in staged if item.period[1] > c_max]
        before = sorted(
            (item for item in staged if item.period[1] < c_min),
            key=lambda item: (
                -item.period[1].toordinal(),
                -item.period[0].toordinal(),
                item.file_id,
            ),
        )
        _chain_prerequisites(after, requires)
        _chain_prerequisites(before, requires)
    return _TrackRules(overlaps, requires)


def _check_order(conn: sqlite3.Connection, owner_id: int, selected: set[int]) -> None:
    """Refuse a selective commit that touches overlapping staged files or skips an earlier
    staged statement on any `(account_id, source)` track."""
    rules = _track_rules(conn, owner_id)
    for file_id in sorted(selected):
        if file_id in rules.overlaps:
            raise DuplicateStatementError(rules.overlaps[file_id][0])
    for file_id in sorted(selected):
        for req_id, msg in rules.requires.get(file_id, {}).items():
            if req_id not in selected:
                raise StagingError(msg)


def _closure(file_id: int, requires: Mapping[int, Mapping[int, str]]) -> frozenset[int]:
    """`file_id` together with every staged prerequisite it transitively requires."""
    seen = {file_id}
    stack = [file_id]
    while stack:
        for req in requires.get(stack.pop(), ()):
            if req not in seen:
                seen.add(req)
                stack.append(req)
    return frozenset(seen)


def _refusals(
    conn: sqlite3.Connection, owner_id: int, file_ids: Collection[int]
) -> list[tuple[type[ReconciliationError], str]]:
    """Reconciliation errors for `committed + file_ids`, keyed by `(type, message)`."""
    try:
        return [(type(err), str(err)) for err in would_refuse(conn, owner_id, file_ids=file_ids)]
    except ReconciliationError as exc:
        return [(type(exc), str(exc))]


def readiness(conn: sqlite3.Connection, owner_id: int) -> tuple[FileReadiness, ...]:
    """Structural readiness of each staged file of `owner_id`, in staged file order.

    Evaluates each file over `committed + closure(file_id)` so reconciliation errors on one
    account or later period do not taint unrelated accounts or earlier clean prefixes.
    """
    staged = store.statement_files(conn, owner_id, staged=True)
    if not staged:
        return ()
    rules = _track_rules(conn, owner_id)
    cache: dict[frozenset[int], list[tuple[type[ReconciliationError], str]]] = {}

    def errors_for(subset: frozenset[int]) -> list[tuple[type[ReconciliationError], str]]:
        if subset not in cache:
            cache[subset] = _refusals(conn, owner_id, subset)
        return cache[subset]

    results: list[FileReadiness] = []
    for file in staged:
        file_id = file.id
        direct_reqs = tuple(sorted(rules.requires.get(file_id, ())))
        closure = _closure(file_id, rules.requires)
        if any(fid in rules.overlaps for fid in closure):
            reasons = tuple(rules.overlaps.get(file_id, ()))
        else:
            prev = closure - {file_id}
            prior = set(errors_for(prev)) if prev else set()
            reasons = tuple(msg for key, msg in errors_for(closure) if (key, msg) not in prior)
        results.append(FileReadiness(file_id, reasons, direct_reqs))
    return tuple(results)


def would_refuse(
    conn: sqlite3.Connection, owner_id: int, *, file_ids: Collection[int] | None = None
) -> list[ReconciliationError]:
    """What a commit of the owner's months (or `committed + file_ids`) would refuse, without
    changing anything."""
    return [
        *check_chain(conn, owner_id, file_ids=file_ids),
        *bills.missing(conn, owner_id, file_ids=file_ids),
        *holdings.check(conn, owner_id, file_ids=file_ids),
    ]


def _unsettled(
    conn: sqlite3.Connection, owner_id: int, *, file_ids: Collection[int] | None = None
) -> list[ReconciliationError]:
    """Bring the derived rows up to date; returns what only an earlier statement can settle."""
    return [
        *check_chain(conn, owner_id, file_ids=file_ids),
        *bills.split(conn, owner_id, file_ids=file_ids),
        *holdings.check(conn, owner_id, file_ids=file_ids),
    ]


def check_chain(
    conn: sqlite3.Connection, owner_id: int, *, file_ids: Collection[int] | None = None
) -> list[MissingStatementError]:
    """Every statement balance must follow from the one before it plus what was booked between.

    This is what ties statements together. Two statements that disagree raise at once. A balance
    that changed over days no statement covers is a missing statement: those are returned,
    since the statement may simply not be imported yet, and it is the commit that refuses them.
    """
    gaps: list[MissingStatementError] = []
    for earlier, later in pairwise(store.anchors(conn, owner_id, file_ids=file_ids)):
        if earlier.account_id != later.account_id:
            continue
        span = (earlier.day, later.day)
        reached = earlier.amount_nano + store.own_flow(
            conn, later.account_id, *span, file_ids=file_ids
        )
        if reached == later.amount_nano:
            continue
        expected, actual = from_nano(later.amount_nano), from_nano(reached)
        if not later.opening:
            raise ChainMismatchError(later.account, later.currency, span, expected, actual)
        gaps.append(MissingStatementError(later.account, later.currency, span, (actual, expected)))
    return gaps


# Sources whose account number names one account for good (not a card's, renewed).
_NUMBERED = frozenset({"ibkr", "migros"})


def _has_figures(statement: Statement) -> bool:
    """Whether the statement prints figures its rows were checked against. The balance of an
    export without bookings is stored, but nothing in it was checked."""
    extraction = statement.extraction
    return bool(extraction.balances or extraction.controls) and not extraction.balances_on_export


def _named(statement: Statement, rows: Sequence[Transaction]) -> set[tuple[str, str]]:
    """(account, currency) of every account the statement touches."""
    extraction = statement.extraction
    named = {(txn.account, txn.currency) for txn in rows}
    named |= {(b.account, b.currency) for b in extraction.balances}
    named |= {(c.account, c.currency) for c in extraction.controls}
    named |= {(h.account, h.currency) for h in extraction.holdings or ()}
    return named


def _accounts(
    conn: sqlite3.Connection, owner_id: int, statement: Statement, rows: Sequence[Transaction]
) -> dict[str, int]:
    """name -> id of every account the statement touches, created on first sight."""
    named = _named(statement, rows)
    source = _BOOKED_ON.get(statement.source, statement.source)
    kind = _KINDS.get(source, "bank")
    return {
        name: store.ensure_account(
            conn, owner_id, name=name, kind=kind, currency=currency, source=source
        )
        for name, currency in sorted(named)
    }


def _overlaps(
    statements: Sequence[Statement], accounts: Mapping[str, Iterable[str]]
) -> Iterator[tuple[Statement, Statement, str]]:
    """Each pair of statements of one source that cover the same days of an account, with the
    account's name. `accounts` names the accounts of each statement by its file."""
    seen: dict[tuple[str, str], list[Statement]] = {}
    for statement in statements:
        first, last = statement.extraction.period
        for account in accounts[statement.filename]:
            others = seen.setdefault((statement.source, account), [])
            for other in others:
                start, end = other.extraction.period
                if first <= end and start <= last:
                    yield other, statement, account
            others.append(statement)


def _both(other: Statement, statement: Statement, account: str) -> str:
    both = f"{other.filename} and {statement.filename}"
    return f"{both} are both {statement.source} statements of {account}"


def _refuse_duplicates(
    statements: Sequence[Statement], accounts: Mapping[str, Mapping[str, int]]
) -> None:
    for other, statement, account in _overlaps(statements, accounts):
        raise DuplicateStatementError(_both(other, statement, account))


def _is_unnumbered_finpension(statement: Statement, rows: Sequence[Transaction]) -> bool:
    return statement.source == _FINPENSION_SOURCE and {
        name for name, _ in _named(statement, rows)
    } == {_FINPENSION_ACCOUNT}


def _relabel_finpension(
    statement: Statement, rows: Sequence[Transaction], account: str
) -> tuple[Statement, list[Transaction]]:
    extraction = statement.extraction
    relabelled = replace(
        extraction,
        transactions=tuple(replace(txn, account=account) for txn in extraction.transactions),
        balances=tuple(replace(bal, account=account) for bal in extraction.balances),
    )
    return (
        replace(statement, extraction=relabelled),
        [replace(txn, account=account) for txn in rows],
    )


def _classify_finpension_match(
    conn: sqlite3.Connection,
    owner: str,
    statement: Statement,
    rows: Sequence[Transaction],
    account: tuple[int, str],
) -> str | None:
    account_id, account_name = account
    first, last = statement.extraction.period
    stored = store.statement_rows(
        conn, _FINPENSION_SOURCE, [account_id], (date.min, date.max), committed_only=True
    )
    first_booked = min((row.booked for row in stored.values()), default=date.max)
    if not (first <= first_booked <= last):
        return None
    renamed = [replace(txn, account=account_name) for txn in rows]
    balances_ok = all(
        _balance_on(replace(balance, account=account_name), renamed, day) == standing
        for balance in statement.extraction.balances
        for day, standing in store.committed_balances(
            conn, account_id, (first - timedelta(days=1), last)
        )
    )
    if not balances_ok:
        return None
    spans = store.committed_spans(conn, _FINPENSION_SOURCE, account_id)
    ids = transaction_ids(owner, [(_FINPENSION_SOURCE, txn) for txn in renamed])
    in_committed = {
        tid
        for tid, txn in zip(ids, renamed, strict=True)
        if any(low <= txn.booking_date <= high for low, high in spans)
    }
    expected = {tid for tid, row in stored.items() if row.booked <= last}
    if in_committed == expected:
        return "exact"
    found_flows = Counter(
        (txn.booking_date, txn.date.isoformat(), txn.currency, to_nano(txn.amount))
        for txn in renamed
        if any(low <= txn.booking_date <= high for low, high in spans)
    )
    stored_flows = Counter(
        (row.booked, row.same[0], row.same[1], row.same[2])
        for row in stored.values()
        if row.booked <= last
    )
    return "flows" if found_flows == stored_flows else None


def _resolve_finpension_account(
    conn: sqlite3.Connection,
    owner: str,
    owner_id: int,
    statement: Statement,
    rows: Sequence[Transaction],
) -> str:
    known = store.committed_accounts(conn, owner_id, _FINPENSION_SOURCE)
    if not known:
        return _FINPENSION_ACCOUNT
    by_kind: dict[str, list[str]] = {"exact": [], "flows": []}
    for account in known:
        kind = _classify_finpension_match(conn, owner, statement, rows, account)
        if kind is not None:
            by_kind[kind].append(account[1])
    matches = by_kind["exact"] or by_kind["flows"]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        msg = (
            f"{statement.filename} matches more than one finpension portfolio "
            f"({', '.join(matches)}): number the file (e.g. -1, -2) to say which one it is"
        )
        raise StagingError(msg)
    names_list = ", ".join(name for _, name in known)
    msg = (
        f"{statement.filename} does not match any committed finpension portfolio "
        f"({names_list}): number the file (e.g. -1, -2) to name its portfolio"
    )
    raise StagingError(msg)


def _match_finpension(
    conn: sqlite3.Connection,
    owner: str,
    owner_id: int,
    statements: Sequence[Statement],
    by_file: Mapping[str, list[Transaction]],
) -> tuple[list[Statement], dict[str, list[Transaction]]]:
    matched_statements: list[Statement] = []
    matched_rows: dict[str, list[Transaction]] = {}
    for statement in statements:
        rows = by_file[statement.filename]
        resolved = statement
        if _is_unnumbered_finpension(statement, rows):
            target = _resolve_finpension_account(conn, owner, owner_id, statement, rows)
            resolved, rows = _relabel_finpension(statement, rows, target)
        matched_statements.append(resolved)
        matched_rows[statement.filename] = rows
    return matched_statements, matched_rows


def _twin_accounts(
    statement: Statement,
    rows: Sequence[Transaction],
    conn: sqlite3.Connection | None,
    owner: str,
    owner_id: int | None,
) -> set[str]:
    if conn is not None and owner_id is not None and _is_unnumbered_finpension(statement, rows):
        try:
            return {_resolve_finpension_account(conn, owner, owner_id, statement, rows)}
        except StagingError:
            return set()
    return {name for name, _ in _named(statement, rows)}


def twins(
    statements: Sequence[Statement],
    rows: Sequence[Transaction],
    conn: sqlite3.Connection | None = None,
    owner: str = "",
) -> dict[str, str]:
    """Why each statement is refused that shares days of an account with another of the same
    import, by file: neither can be told from the other, so none is taken. What the
    database holds is not looked at: a file imported again replaces the one it is."""
    owner_id = store.owner_id(conn, owner) if conn is not None and owner else None
    named: dict[str, set[str]] = {}
    for statement in statements:
        mine = [txn for txn in rows if txn.source_file == statement.filename]
        named[statement.filename] = _twin_accounts(statement, mine, conn, owner, owner_id)
    problems: dict[str, str] = {}
    for other, statement, account in _overlaps(statements, named):
        msg = _both(other, statement, account)
        problems.setdefault(other.filename, msg)
        problems.setdefault(statement.filename, msg)
    return problems


def _refuse_shared_accounts(
    conn: sqlite3.Connection,
    statements: Sequence[Statement],
    accounts: Mapping[str, Mapping[str, int]],
) -> None:
    """Statements of two account numbers of one bank that land on the same account (a savings
    account named like the private one) would mix their bookings and balances: refused, among
    the statements of the import and against the committed ones. Only sources
    whose number names one account for good are checked: a card's number changes when it is
    renewed."""
    printed: dict[int, set[str]] = {}
    for statement in statements:
        number = statement.extraction.account_id
        if statement.source not in _NUMBERED or not number:
            continue
        for name, account in accounts[statement.filename].items():
            if account not in printed:
                printed[account] = store.numbers_of(conn, account)
            known = printed[account]
            if known - {number}:
                msg = (
                    f"{statement.filename} is of account number {number}, and {name} already "
                    f"holds the statements of another: give the number a name of its own in "
                    f"account_labels of scrooge.yaml"
                )
                raise DuplicateStatementError(msg)
            known.add(number)


def _refuse_clashes(
    conn: sqlite3.Connection,
    statements: Sequence[Statement],
    accounts: Mapping[str, Mapping[str, int]],
) -> None:
    """Statements that would land on an account together with what they cannot share it with."""
    _refuse_duplicates(statements, accounts)
    _refuse_shared_accounts(conn, statements, accounts)
    _refuse_stated_over_typed(conn, statements, accounts)


def _refuse_stated_over_typed(
    conn: sqlite3.Connection,
    statements: Sequence[Statement],
    accounts: Mapping[str, Mapping[str, int]],
) -> None:
    """A statement that says an account's balance or holdings, for an account figures were
    typed into (its export said neither before): the two would stand side by side unchecked.
    What was typed is removed first."""
    for statement in statements:
        extraction = statement.extraction
        if not extraction.balances and extraction.holdings is None:
            continue
        for name, account in accounts[statement.filename].items():
            if store.has_typed(conn, account):
                msg = (
                    f"{statement.filename} says what {name} has, and figures were typed for "
                    "it: remove them with `scrooge balance --remove` and `scrooge position "
                    "--remove`, then import it again"
                )
                raise StagingError(msg)


def _counterparty_owner(txn: Transaction, others: Mapping[int, Patterns]) -> int | None:
    if txn.kind not in _BETWEEN_OWNERS:
        return None
    return next((other for other, patterns in others.items() if names(txn, patterns)), None)
