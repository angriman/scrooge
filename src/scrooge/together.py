"""Accounts as their institutions keep them: a broker's currencies are one account there, not
one each.

A statement that keeps cash in several currencies is read into one account per currency, named
by the account and the currency's code: IBKR's become `IBKR CHF`, `IBKR EUR` and `IBKR USD`
(`IBKR 2 USD` for a second account, which `account_labels` names), the pockets of one Revolut
export `Revolut EUR` and so on. Transactions, income and rules keep them apart, as they are
booked. The accounts page lists such accounts as one, and how far the statements go is judged
of that one, wherever it is (the day a person's statements are all in, the accounts behind,
the month the first page recaps): those of one person and one source whose names are one stem
and a currency's code (three capitals) and that the same statement files cover, file to file,
are one, under the stem. Two accounts of one bank with one statement each (`Migros EUR`,
`Migros USD`, an IBAN each) share no file, so they stay apart; an account alone keeps its name,
and so do accounts whose stem is the name of another account of the person.

The one account holds what its parts hold together, and its statements are theirs: a day is
covered when a statement of any of them covers it, since one statement covers them all, so a
currency the broker stops listing does not leave it behind.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from scrooge import holds, months, query

_CODE = re.compile(r"(.+) [A-Z]{3}")  # an account named by its stem and a currency's code
_CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class Row:
    """One account of the accounts page: one the books keep, or a service's currencies together."""

    line: months.Coverage  # how far it is committed and staged, named as the page shows it
    parts: tuple[str, ...]  # the accounts the books keep it as, by name; itself alone when one
    spans: tuple[months.Span, ...]  # the runs of days its statements cover, staged ones first
    statements: tuple[months.Statement, ...]  # newest first, each once
    held: holds.Holds | None  # what it holds now; None when its balance is not known
    sub_rows: tuple[Row, ...] = ()  # per-currency sub-accounts when aggregated (> 1 part)
    behind: bool = False  # whether this row (or an open unshared sub-account) is behind


def lines(conn: sqlite3.Connection, owner: str | None = None) -> tuple[months.Coverage, ...]:
    """`months.coverage` with a broker's currencies as one account: what every page that says
    how far the statements go, or which account is behind, judges."""
    found = months.coverage(conn, owner)
    return tuple(line for line, _ in grouped(found, months.statement_ids(conn, owner)))


def arranged(
    lines: Sequence[months.Coverage],
    tracks: Mapping[tuple[str, str, str], Sequence[months.Span]],
    files: Mapping[tuple[str, str], Sequence[months.Statement]],
    held: Mapping[tuple[str, str], holds.Holds],
) -> tuple[Row, ...]:
    """The rows of `lines`, by person and name: `tracks` are their runs of days by person,
    account and source (`months.timeline`), `files` their statements by person and account
    (`months.by_account`) and `held` what they hold (`holds.of`)."""
    ids = {
        (line.owner, line.account, line.source): {
            s.id for s in files.get((line.owner, line.account), ()) if s.source == line.source
        }
        for line in lines
    }
    return tuple(_row(line, parts, tracks, files, held) for line, parts in grouped(lines, ids))


def grouped(
    lines: Sequence[months.Coverage], ids: Mapping[tuple[str, str, str], AbstractSet[int]]
) -> list[tuple[months.Coverage, tuple[months.Coverage, ...]]]:
    """Each account of `lines` as it is listed, and the accounts it is together, by person and
    name; `ids` are the statement files of each by person, account and source
    (`months.statement_ids`). A stem that is itself the name of an account of the person is
    not one: such accounts stay apart, so that no two are listed under one name."""
    names = {(line.owner, line.account) for line in lines}
    # By stem (None: not named by a currency), the accounts together and their statements.
    groups: list[tuple[str | None, list[months.Coverage], set[int]]] = []
    for line in lines:
        coded = _CODE.fullmatch(line.account)
        stem = coded[1] if coded and (line.owner, coded[1]) not in names else None
        covered = set(ids.get((line.owner, line.account, line.source), ()))
        # The groups it shares a statement with become one, with it.
        meets = [
            group
            for group in groups
            if stem is not None
            and group[0] == stem
            and group[1][0].owner == line.owner
            and group[1][0].source == line.source
            and group[2] & covered
        ]
        gone = {id(met) for met in meets}
        groups = [group for group in groups if id(group) not in gone]
        parts = [line, *(part for met in meets for part in met[1])]
        groups.append((stem, parts, covered.union(*(met[2] for met in meets))))
    found = [
        (_together(stem, parts), tuple(sorted(parts, key=lambda part: part.account)))
        for stem, parts, _ in groups
    ]
    return sorted(found, key=lambda each: (each[0].owner, each[0].account, each[0].source))


def _together(stem: str | None, parts: Sequence[months.Coverage]) -> months.Coverage:
    """The line of accounts together: committed as far as the furthest, staged beyond that,
    closed when every one of them is, on the last of their days, and quiet when every one is."""
    first = parts[0]
    if stem is None or len(parts) == 1:
        return first
    committed = max((part.committed for part in parts if part.committed), default=None)
    staged = max((part.staged for part in parts if part.staged), default=None)
    ahead = staged if staged and (not committed or staged > committed) else None
    days = [part.closed for part in parts if part.closed]
    closed = max(days) if len(days) == len(parts) else None
    quiet = all(part.quiet for part in parts)
    return months.Coverage(first.owner, stem, first.source, committed, ahead, closed, quiet)


def _row(
    line: months.Coverage,
    parts: Sequence[months.Coverage],
    tracks: Mapping[tuple[str, str, str], Sequence[months.Span]],
    files: Mapping[tuple[str, str], Sequence[months.Statement]],
    held: Mapping[tuple[str, str], holds.Holds],
) -> Row:
    names = tuple(part.account for part in parts)
    spans = [span for name in names for span in tracks.get((line.owner, name, line.source), ())]
    statements = {
        s.id: s
        for name in names
        for s in files.get((line.owner, name), ())
        if s.source == line.source
    }
    return Row(
        line,
        names,
        tuple(
            span
            for committed in (False, True)
            for span in months.joined(
                [(span.first, span.last) for span in spans if span.committed == committed],
                committed,
            )
        ),
        tuple(sorted(statements.values(), key=lambda s: (s.last, s.first, s.id), reverse=True)),
        combined([held.get((line.owner, name)) for name in names]),
    )


def combined(found: Sequence[holds.Holds | None]) -> holds.Holds | None:
    """What accounts hold together: their balances added up, their cash by kind and currency,
    their securities, and their month-ends day by day (one that held nothing yet on a day adds
    nothing to it). None unless every one of them is known: part of it is not all of it."""
    parts = [part for part in found if part is not None]
    if not parts or len(parts) < len(found):
        return None
    if len(parts) == 1:
        one = parts[0]
        kept = holds.visible_cash(one.cash, has_securities=one.securities is not None)
        return one if kept == one.cash else replace(one, cash=kept)
    cash: dict[tuple[str, str], tuple[Decimal, Decimal]] = {}
    for each in (c for part in parts for c in part.cash):
        amount, converted = cash.get((each.asset, each.currency), (Decimal(0), Decimal(0)))
        cash[each.asset, each.currency] = amount + each.amount, converted + each.converted
    securities = [part.securities for part in parts if part.securities is not None]
    ends: dict[date, Decimal] = {}
    for end in (m for part in parts for m in part.months):
        ends[end.day] = ends.get(end.day, Decimal(0)) + end.balance
    exact = sum((part.balance if part.exact is None else part.exact for part in parts), Decimal(0))
    sec = sum(securities, Decimal(0)) if securities else None
    raw_cash = sorted(
        (holds.Cash(asset, code, *cash[asset, code]) for asset, code in cash),
        key=lambda each: (-each.converted, each.currency, each.asset),
    )
    return holds.Holds(
        exact.quantize(_CENT),
        holds.visible_cash(raw_cash, has_securities=sec is not None),
        sec,
        tuple(holds.MonthEnd(day, ends[day]) for day in sorted(ends)),
        exact=exact,
    )


def total(rows: Sequence[Row]) -> Decimal | None:
    """What the accounts of `rows` whose balance is known hold together, rounded once to the cent;
    None when none is known."""
    known = [row.held for row in rows if row.held is not None]
    if not known:
        return None
    return sum(
        (held.balance if held.exact is None else held.exact for held in known), Decimal(0)
    ).quantize(_CENT)


def service_rows(
    conn: sqlite3.Connection,
    owner: str | None = None,
    held: Mapping[tuple[str, str], holds.Holds] | None = None,
) -> tuple[Row, ...]:
    """The accounts of `owner` (or everyone) for the Accounts page, aggregating multi-currency
    services (both shared-statement brokers and separate-file services like Revolut) into
    parent rows with expandable `sub_rows`."""
    tracks = {(t.owner, t.account, t.source): t.spans for t in months.timeline(conn, owner)}
    return service_arranged(
        months.coverage(conn, owner),
        tracks,
        months.by_account(conn, owner),
        held or {},
        query.service_groups(conn, owner),
    )


def service_arranged(
    lines: Sequence[months.Coverage],
    tracks: Mapping[tuple[str, str, str], Sequence[months.Span]],
    files: Mapping[tuple[str, str], Sequence[months.Statement]],
    held: Mapping[tuple[str, str], holds.Holds],
    groups: Mapping[tuple[str, str], Sequence[str]],
) -> tuple[Row, ...]:
    """Pure form of `service_rows`: preserves statement-sharing `behind` semantics via `grouped`,
    deduplicates same-account sources (e.g. `revolut` + `revolut_savings`), and aggregates
    multi-currency `groups` into parent rows carrying `sub_rows`."""
    part_behind = _cluster_behind(lines, files)
    indiv = _account_rows(lines, tracks, files, held, part_behind)
    member_to_stem = {
        (acct_owner, part): stem for (acct_owner, stem), parts in groups.items() for part in parts
    }
    buckets: dict[tuple[str, str], list[Row]] = {}
    result: list[Row] = []
    for each in indiv:
        stem = member_to_stem.get((each.line.owner, each.line.account))
        if stem is not None:
            buckets.setdefault((each.line.owner, stem), []).append(each)
        else:
            result.append(each)
    for (acct_owner, stem), bucket in buckets.items():
        open_members = [r for r in bucket if r.line.closed is None]
        closed_members = [r for r in bucket if r.line.closed is not None]
        if open_members and closed_members:
            if len(open_members) > 1:
                result.append(_parent_row(acct_owner, stem, open_members))
            else:
                result.extend(open_members)
            result.extend(closed_members)
        elif len(bucket) > 1:
            result.append(_parent_row(acct_owner, stem, bucket))
        else:
            result.extend(bucket)
    return tuple(sorted(result, key=lambda r: (r.line.owner, r.line.account, r.line.source)))


def _spans_of(spans: Sequence[months.Span]) -> tuple[months.Span, ...]:
    return tuple(
        span
        for committed in (False, True)
        for span in months.joined(
            [(s.first, s.last) for s in spans if s.committed == committed], committed
        )
    )


def _dedup_statements(items: Sequence[months.Statement]) -> tuple[months.Statement, ...]:
    unique = {s.id: s for s in items}
    return tuple(sorted(unique.values(), key=lambda s: (s.last, s.first, s.id), reverse=True))


def _cluster_behind(
    lines: Sequence[months.Coverage],
    files: Mapping[tuple[str, str], Sequence[months.Statement]],
) -> dict[tuple[str, str, str], bool]:
    """Map each `(owner, account, source)` to whether its statement-sharing cluster is behind."""
    ids = {
        (line.owner, line.account, line.source): {
            s.id for s in files.get((line.owner, line.account), ()) if s.source == line.source
        }
        for line in lines
    }
    clusters = grouped(lines, ids)
    lates = months.behind([line for line, _ in clusters])
    return {
        (part.owner, part.account, part.source): (late and part.closed is None)
        for (_, parts), late in zip(clusters, lates, strict=True)
        for part in parts
    }


def _account_rows(
    lines: Sequence[months.Coverage],
    tracks: Mapping[tuple[str, str, str], Sequence[months.Span]],
    files: Mapping[tuple[str, str], Sequence[months.Statement]],
    held: Mapping[tuple[str, str], holds.Holds],
    part_behind: Mapping[tuple[str, str, str], bool],
) -> list[Row]:
    """Merge coverage lines of the same `(owner, account, canonical_source)` so an account fed
    by both `revolut` and `revolut_savings` appears once without double-counting its balance."""
    by_acct: dict[tuple[str, str, str], list[months.Coverage]] = {}
    for line in lines:
        canon = query.canonical_source(line.source) or line.source
        by_acct.setdefault((line.owner, line.account, canon), []).append(line)
    rows_out: list[Row] = []
    for (acct_owner, acct_name, canon), entries in by_acct.items():
        sources = {e.source for e in entries}
        source = canon if canon in sources else entries[0].source
        behinds = [part_behind[e.owner, e.account, e.source] for e in entries]
        is_behind = any(b for e, b in zip(entries, behinds, strict=True) if e.closed is None)
        if is_behind:
            committed = min(
                (e.committed for e, b in zip(entries, behinds, strict=True) if b and e.committed),
                default=None,
            )
        else:
            committed = max((e.committed for e in entries if e.committed), default=None)
        staged = max((e.staged for e in entries if e.staged), default=None)
        ahead = staged if staged and (not committed or staged > committed) else None
        spans = _spans_of(
            [s for e in entries for s in tracks.get((acct_owner, acct_name, e.source), ())]
        )
        stmts = _dedup_statements(
            [s for s in files.get((acct_owner, acct_name), ()) if s.source in sources]
        )
        line = months.Coverage(
            acct_owner,
            acct_name,
            source,
            committed,
            ahead,
            entries[0].closed,
            all(e.quiet for e in entries),
        )
        rows_out.append(
            Row(line, (acct_name,), spans, stmts, held.get((acct_owner, acct_name)), (), is_behind)
        )
    return rows_out


def _parent_row(acct_owner: str, stem: str, members: Sequence[Row]) -> Row:
    """Aggregate multi-currency sub-account rows into one service parent row."""
    ordered = tuple(sorted(members, key=lambda r: r.line.account))
    canon = query.canonical_source(ordered[0].line.source) or ordered[0].line.source
    days = [r.line.closed for r in ordered if r.line.closed is not None]
    closed = max(days) if len(days) == len(ordered) else None
    open_behind = [r for r in ordered if r.behind]
    is_behind = bool(open_behind)
    if is_behind:
        committed = min((r.line.committed for r in open_behind if r.line.committed), default=None)
    else:
        committed = max((r.line.committed for r in ordered if r.line.committed), default=None)
    staged = max((r.line.staged for r in ordered if r.line.staged), default=None)
    ahead = staged if staged and (not committed or staged > committed) else None
    quiet = all(r.line.quiet for r in ordered)
    line = months.Coverage(acct_owner, stem, canon, committed, ahead, closed, quiet)
    return Row(
        line,
        tuple(r.line.account for r in ordered),
        _spans_of([s for r in ordered for s in r.spans]),
        _dedup_statements([s for r in ordered for s in r.statements]),
        combined([r.held for r in ordered]),
        ordered,
        is_behind,
    )
