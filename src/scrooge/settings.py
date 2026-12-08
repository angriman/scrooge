"""The rules and the categories as the settings page of the app shows and changes them.

YAML stays where they are kept: `rules.yaml` and each person's `rules.<owner>.yaml`, which
every import reads again, and `categories.yaml`, which adds to the built-in taxonomy. A rule
is changed in its file in place (`rulesfile`); the next import classifies with it, as nothing
keeps the rules in memory. A rules file written here is read back as an import reads it, and
put back as it was when it would not load.

A category renamed, merged or moved changes the rows that carry it too, in one database
transaction, after the copy of the database that a commit also makes. When anything fails, the
database and every file that changed are put back as they were, byte for byte; when a file
cannot be, the others still are, the copy is kept and the error says where. Every change holds
the lock of the writers of these files (`yamlfiles`) from its first read to its last write,
and each file is written whole or not at all.

Patterns are run on the committed rows in a process of their own (`patterns`), killed when its
time is up: a pattern that would take for ever never holds the server. How many committed rows
a rule matches is counted with its pattern, account and direction alone, whatever rule before
it takes them first: what it would match on its own.

A category is asked for by its key or its label (`categories.key`), and shown and written into
the files by its label (`categories.Labels`).
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import overload

import yaml

from scrooge import (
    categories,
    classification,
    patterns,
    query,
    router,
    rulesfile,
    staging,
    together,
    yamlfiles,
)
from scrooge.errors import ConfigError
from scrooge.models import CERTIFICATE_SOURCES, Kind, Transaction
from scrooge.storage import db, store, taxonomy
from scrooge.storage.money import from_nano

SHOWN = 50  # rows a test of a pattern lists; how many match is counted all the same
LONGEST = classification.LONGEST  # characters of a pattern tried or saved here
BUDGET = 2.0  # seconds a pattern is tried for, newest rows first
COUNTING = 5.0  # seconds the rules of the page are counted for, in their order
DIRECTIONS = ("", "in", "out")
# Kinds a rule edited through settings may assign: the same flow and transfer kinds that
# `store.rule_rows` and `store.CHANGEABLE` can re-apply and revert cleanly.
RULE_KINDS: tuple[Kind, ...] = (Kind.EXPENSE, Kind.INCOME, Kind.TRANSFER)


class SettingsError(Exception):
    """What was asked cannot be done; the message says why, as a sentence for the page."""


class KeepType:
    """Sentinel meaning keep an existing rule field unchanged when editing."""


KEEP = KeepType()


@dataclass(frozen=True, slots=True)
class RulesFile:
    """A file of rules, as the page names it."""

    key: str  # its name: what a change sent names it by
    path: Path
    owner: str | None  # whose own rules; None for those everybody shares


@dataclass(frozen=True, slots=True)
class ListedRule:
    file: RulesFile
    position: int  # from 1, in its file
    match: str
    category: str  # its key
    direction: str
    account: str
    # Committed rows it would match on its own; None when its pattern is none, or when time
    # ran out before it was counted (`counted`).
    matches: int | None
    version: str  # what a change of it sends back (`rulesfile.Entry.version`)
    fixed: str  # why it cannot be changed here at all; "" when it can
    counted: bool = True
    kind: Kind | None = None


@dataclass(frozen=True, slots=True)
class ListedCategory:
    key: str
    name: str  # its label
    side: str  # expenses | income | transfer
    parent: str | None  # the label of the top-level category of an expense
    built_in: bool
    rows: int  # committed rows that carry it


@dataclass(frozen=True, slots=True)
class ListedAccount:
    """One account owned by a person: grouped like the accounts page, or a typed-only account."""

    name: str
    source: str | None  # extractor name, or None for typed-only accounts
    label: str  # source label, or "" for typed-only accounts
    parts: tuple[str, ...]  # booked account names; itself alone unless grouped
    closed: date | None


@dataclass(frozen=True, slots=True)
class ListedPerson:
    """One person in the config or database, their counterparty patterns, and their accounts."""

    name: str
    patterns: tuple[str, ...]
    accounts: tuple[ListedAccount, ...]
    committed: int
    staged: int
    configured: bool = True


_ASSET_BY_TYPE = {"etf": "ETFs", "stock": "Stocks", "fund": "Funds"}
_ALWAYS_FROZEN_SOURCES = frozenset((*CERTIFICATE_SOURCES, "finpension"))


@dataclass(frozen=True, slots=True)
class BookedAccount:
    """One exact booked account row `(owner, accounts.name)`, as `frozen` matches it."""

    owner: str
    name: str
    kind: str
    currency: str | None
    source: str | None
    label: str
    closed: date | None
    always_frozen: bool


@dataclass(frozen=True, slots=True)
class KnownAccountId:
    """One statement account number or IBAN seen in imported statements."""

    account_id: str
    owner: str
    source: str
    label: str


@dataclass(frozen=True, slots=True)
class KnownInstrument:
    """One non-option instrument stored in the database, deduplicated by symbol."""

    symbol: str
    name: str
    kind: str
    currencies: tuple[str, ...]
    price_symbol: str | None
    maturity: date | None


@dataclass(frozen=True, slots=True)
class ListedLogo:
    """One non-bill holding instrument that can wear a logo, deduplicated by symbol."""

    symbol: str
    name: str
    asset: str  # ETFs | Stocks | Funds
    currencies: tuple[str, ...]


def _has_rules_or_error(path: Path) -> bool:
    """Whether a leftover personal rules file still has rules or fails to read cleanly."""
    if not path.exists():
        return False
    try:
        _, entries = rulesfile.read(path)
    except ConfigError:
        return True
    return bool(entries)


def rule_files(shared: Sequence[Path], people: Iterable[str], owner: str | None) -> list[RulesFile]:
    """The files of rules in the order an import of `owner` tries them: their own, then the
    shared ones. Without an owner every person's own file comes first, then the shared ones.
    With at most one person configured, a missing or empty personal file is omitted."""
    if not shared:
        return []
    owners = tuple(people)
    single = len(owners) <= 1
    listed = [
        RulesFile(path.name, path, person)
        for person in owners
        if owner in (None, person)
        for path in [classification.personal_file(shared[0], person)]
        if not single or _has_rules_or_error(path)
    ]
    for path in shared:
        named = {kept.key for kept in listed}
        listed.append(RulesFile(path.name if path.name not in named else str(path), path, None))
    return listed


def _text(row: query.Row) -> patterns.Text:
    """What a rule reads of a committed row."""
    return (row.account, row.amount > 0, row.description, row.counterparty)


def _compiled(match: str) -> re.Pattern[str]:
    if not match.strip():
        msg = "a rule needs a pattern"
        raise SettingsError(msg)
    if len(match) > LONGEST:
        msg = f"a pattern is at most {LONGEST} characters long"
        raise SettingsError(msg)
    try:
        return re.compile(match, re.IGNORECASE)
    except re.error as exc:
        msg = f"{match!r} is no pattern: {exc}"
        raise SettingsError(msg) from None


def _direction(direction: str) -> str:
    if direction not in DIRECTIONS:
        msg = f"the direction is 'in' or 'out', not {direction!r}"
        raise SettingsError(msg)
    return direction


def _account(raw: str) -> str:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        msg = "account name must be single-line text"
        raise SettingsError(msg)
    return raw.strip()


def _kind(raw: Kind | str | None) -> Kind | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, Kind):
        parsed: Kind | None = raw
    else:
        cleaned = raw.strip()
        if not cleaned:
            return None
        try:
            parsed = Kind(cleaned)
        except ValueError:
            parsed = None
    if parsed not in RULE_KINDS:
        allowed = ", ".join(kind.value for kind in RULE_KINDS)
        msg = f"kind must be one of {allowed}, not {raw!r}"
        raise SettingsError(msg)
    return parsed


def _listed_kind(raw: str) -> Kind | None:
    if not raw:
        return None
    try:
        return Kind(raw)
    except ValueError:
        return None


def rules(
    conn: sqlite3.Connection,
    files: Sequence[RulesFile],
    owner: str | None = None,
    budget: float = COUNTING,
    *,
    known_owners: Collection[str] = (),
) -> tuple[list[ListedRule], list[str]]:
    """Every rule of `files`, in the order they are tried, with the committed rows of `owner`
    (of everyone without one) each one would match on its own; and what could not be read, a
    sentence for each file. The rules are counted in their order, away from the server, for
    `budget` seconds at most: those time did not reach are listed uncounted, and a sentence
    says so."""
    texts = Counter(
        (row.owner, _text(row))
        for row in query.run(conn, query.Filter(owner=owner), known_owners=known_owners).rows
    )
    found: list[tuple[RulesFile, int, rulesfile.Entry]] = []
    problems: list[str] = []
    for file in files:
        try:
            _, entries = rulesfile.read(file.path)
        except ConfigError as exc:
            problems.append(str(exc))
            continue
        found.extend((file, position, entry) for position, entry in enumerate(entries, start=1))
    specs = [(entry.match, entry.account, entry.direction, file.owner) for file, _, entry in found]
    counts: dict[int, int | None] = {}
    if specs:
        rows = [(whose, text, count) for (whose, text), count in texts.items()]
        got, complete = patterns.bounded(patterns.counting, (specs, rows), budget)
        counts = dict(got)
        if not complete:
            problems.append(
                f"counting the rules took too long: {len(found) - len(counts)} of them, from "
                "the first left out, say no number of rows"
            )
    listed = [
        ListedRule(
            file,
            position,
            entry.match,
            entry.category,
            entry.direction,
            entry.account,
            counts.get(n),
            entry.version,
            entry.refusal(editing=False),
            n in counts,
            kind=_listed_kind(entry.kind),
        )
        for n, (file, position, entry) in enumerate(found)
    ]
    return listed, problems


@dataclass(frozen=True, slots=True)
class Tried:
    """What a pattern matches among the committed rows."""

    count: int
    rows: list[query.Row]  # the newest `SHOWN` of them
    tried: int  # rows it was tried on, newest first
    complete: bool  # False when time ran out before the oldest


def try_pattern(  # noqa: PLR0913  # query filters, known owners, and matching budget
    conn: sqlite3.Connection,
    match: str,
    *,
    direction: str = "",
    owner: str | None = None,
    account: str = "",
    budget: float = BUDGET,
    known_owners: Collection[str] = (),
) -> Tried:
    """The committed rows of `owner` (of everyone without one) that the pattern `match`
    matches in `direction` (and `account`, when given), newest first. Nothing is saved. The
    pattern runs away from the server for `budget` seconds at most; when time is up the newest
    rows it decided are those counted (`Tried.tried`)."""
    _compiled(match)
    _direction(direction)
    cleaned_account = _account(account)
    rows = query.run(conn, query.Filter(owner=owner), known_owners=known_owners).rows[::-1]
    order: dict[patterns.Text, int] = {}  # each text once, in the order of its newest row
    for row in rows:
        order.setdefault(_text(row), len(order))
    batches, _ = patterns.bounded(
        patterns.matching, (match, direction, list(order), cleaned_account), budget
    )
    decided = max((upto for upto, _ in batches), default=0)
    matched = {n for _, found in batches for n in found}
    reached = next((n for n, row in enumerate(rows) if order[_text(row)] >= decided), len(rows))
    hits = [row for row in rows[:reached] if order[_text(row)] in matched]
    return Tried(len(hits), hits[:SHOWN], reached, reached == len(rows))


@dataclass(frozen=True, slots=True)
class CounterpartyTest:
    """Result of testing a counterparty regex against committed rows and optional sample text."""

    tried: Tried
    sample_matched: bool | None  # None when no sample text was sent or matching timed out
    sample_complete: bool = True


def try_counterparty_pattern(
    conn: sqlite3.Connection,
    match: str,
    *,
    sample: str = "",
    budget: float = BUDGET,
) -> CounterpartyTest:
    """Test a counterparty regex against committed rows and an optional sample string inside
    the bounded worker subprocess."""
    tried = try_pattern(conn, match, budget=budget)
    if not sample:
        return CounterpartyTest(tried, None, True)
    got, complete = patterns.bounded(patterns.matches_sample, (match, sample), budget)
    matched = got[0] if (complete and got) else None
    return CounterpartyTest(tried, matched, complete)


class _UnrestoredError(SettingsError):
    """A change failed, and a file it had written could not be put back."""


@contextmanager
def _kept(paths: Iterable[Path]) -> Iterator[None]:
    """Whatever raises inside, those of `paths` that changed are put back as they were, byte
    for byte (gone, if they were). When one cannot be, the others still are, and
    `_UnrestoredError` says which, after what went wrong first. The caller holds the lock."""
    before = {path: yamlfiles.snapshot(path) for path in paths}
    try:
        yield
    except BaseException as exc:
        failed = yamlfiles.put_back(before)
        if failed:
            msg = f"{exc}; and {', '.join(failed)} could not be put back as it was"
            raise _UnrestoredError(msg) from exc
        raise


def _extras(categories_file: Path | None) -> tuple[categories.Extra, ...]:
    return categories.load(categories_file) if categories_file else categories.seed()


def _known(categories_file: Path | None) -> tuple[str, ...]:
    """The key of every category a rule may give."""
    return categories.names(_extras(categories_file))


_PROTECTED_RULE_CATEGORIES = frozenset({categories.INVESTMENTS, categories.STOCK_VESTING})
_FLOW_KINDS = frozenset({Kind.INCOME.value, Kind.EXPENSE.value})


@dataclass(frozen=True, slots=True)
class RuleContext:
    """Database and household context for re-applying rule changes atomically."""

    conn: sqlite3.Connection
    database: Path
    shared: Sequence[Path]
    people: Mapping[str, classification.Patterns]
    now: datetime
    unmatched: str = ""


@dataclass(frozen=True, slots=True)
class _TaggedRule:
    """A compiled classification rule tagged with its resolved file and 1-based position."""

    file: Path
    position: int
    rule: classification.Rule


@dataclass(frozen=True, slots=True)
class _ReapplyEnv:
    """Shared lookup tables for one rule re-application pass."""

    conn: sqlite3.Connection
    leaves: dict[tuple[str, str], int]
    known: frozenset[str]
    transfers: frozenset[str]
    people: Mapping[str, classification.Patterns]
    unmatched: str


@dataclass(frozen=True, slots=True)
class _OwnerState:
    """Compiled pre- and post-change rules and candidate rows for one owner."""

    owner: str
    paths: tuple[Path, ...]
    others: classification.Patterns
    before_rules: tuple[_TaggedRule, ...]
    after_rules: tuple[_TaggedRule, ...]
    rows: list[store.RuleRow]


def _write_and_validate(writes: Sequence[tuple[Path, str]], known: Sequence[str]) -> None:
    """Write every `(path, text)` in `writes` and verify each file loads cleanly."""
    for path, text in writes:
        yamlfiles.write(path, text)
    try:
        classification.load_rules([path for path, _ in writes], known)
    except (ConfigError, yaml.YAMLError) as exc:
        msg = (
            f"the rules file was left as it was: {exc}"
            if len(writes) == 1
            else f"the rules files were left as they were: {exc}"
        )
        raise SettingsError(msg) from None


def _row_txn(row: store.RuleRow) -> Transaction:
    return Transaction(
        date=date.min,
        account=row.account,
        amount=from_nano(row.amount_nano),
        currency="",
        description=row.description,
        counterparty=row.counterparty,
        kind=Kind(row.kind),
        source_file="",
        source_ref="",
    )


def _file_owner(path: Path, shared: Sequence[Path], people: Iterable[str]) -> str | None:
    resolved = path.resolve()
    if not shared or any(item.resolve() == resolved for item in shared):
        return None
    for person in people:
        if classification.personal_file(shared[0], person).resolve() == resolved:
            return person
    return None


def _owner_rule_paths(shared: Sequence[Path], owner: str) -> tuple[Path, ...]:
    if not shared:
        return ()
    return (classification.personal_file(shared[0], owner), *shared)


def _others_for(
    owner: str, people: Mapping[str, classification.Patterns]
) -> tuple[re.Pattern[str], ...]:
    return tuple(p for name, pats in people.items() if name != owner for p in pats)


def _tagged_rules(
    paths: Sequence[Path],
    others: classification.Patterns,
    known: Collection[str],
    transfers: Collection[str],
) -> tuple[_TaggedRule, ...]:
    tagged: list[_TaggedRule] = []
    for path in paths:
        resolved = path.resolve()
        try:
            loaded = classification.load_rules([path], known)
        except (ConfigError, yaml.YAMLError) as exc:
            msg = f"the rules could not be applied: {exc}"
            raise SettingsError(msg) from None
        scoped = classification.between_people(loaded, others, transfers=transfers)
        tagged.extend(_TaggedRule(resolved, pos, rule) for pos, rule in enumerate(scoped, start=1))
    return tuple(tagged)


def _entry_rule(
    entry: rulesfile.Entry,
    others: classification.Patterns,
    transfers: Collection[str],
) -> classification.Rule | None:
    if entry.direction not in DIRECTIONS:
        return None
    try:
        pattern = re.compile(entry.match, re.IGNORECASE)
        kind = Kind(entry.kind) if entry.kind else None
    except (re.error, ValueError):
        return None
    rule = classification.Rule(pattern, entry.category, kind, entry.account, entry.direction)
    return classification.between_people((rule,), others, transfers=transfers)[0]


def _winner(rules: Sequence[_TaggedRule], txn: Transaction) -> _TaggedRule | None:
    return next((tagged for tagged in rules if tagged.rule.matches(txn)), None)


def _counterparty_owner_name(
    txn: Transaction, owner: str, people: Mapping[str, classification.Patterns]
) -> str | None:
    return next(
        (
            name
            for name, pats in people.items()
            if name != owner and classification.names(txn, pats)
        ),
        None,
    )


def _reset_kind(rule: classification.Rule | None, row: store.RuleRow) -> bool:
    return rule is not None and rule.kind is not None and row.kind == rule.kind.value


def _winner_resets_kind(rules: Sequence[_TaggedRule], row: store.RuleRow, txn: Transaction) -> bool:
    winner = _winner(rules, txn)
    return winner is not None and _reset_kind(winner.rule, row)


def _before_reset_kind(state: _OwnerState, row: store.RuleRow, txn: Transaction) -> bool:
    return _winner_resets_kind(state.before_rules, row, txn)


def _snapshot_entries(paths: Iterable[Path]) -> dict[Path, tuple[rulesfile.Entry, ...]]:
    return {path.resolve(): _safe_file_entries(path) for path in paths}


def _tagged_before_rules(
    paths: Sequence[Path],
    before_entries: Mapping[Path, tuple[rulesfile.Entry, ...]],
    others: classification.Patterns,
    transfers: Collection[str],
) -> tuple[_TaggedRule, ...]:
    tagged: list[_TaggedRule] = []
    for path in paths:
        resolved = path.resolve()
        entries = (
            before_entries[resolved] if resolved in before_entries else _safe_file_entries(path)
        )
        for pos, entry in enumerate(entries, start=1):
            rule = _entry_rule(entry, others, transfers)
            if rule is not None:
                tagged.append(_TaggedRule(resolved, pos, rule))
    return tuple(tagged)


def _target_kind(
    row: store.RuleRow,
    category_key: str,
    explicit_kind: Kind | None,
    transfers: Collection[str],
    *,
    reset_kind: bool = False,
) -> str:
    if explicit_kind is not None and explicit_kind in RULE_KINDS:
        return explicit_kind.value
    if category_key in transfers:
        return Kind.TRANSFER.value
    if row.kind == Kind.TRANSFER.value or reset_kind:
        return Kind.INCOME.value if row.amount_nano > 0 else Kind.EXPENSE.value
    return row.kind


def _resolve_unmatched(unmatched: str, known: Collection[str]) -> str:
    if not unmatched.strip():
        return ""
    resolved = categories.key(unmatched)
    if resolved not in known:
        msg = f"unmatched: {unmatched!r} is no category"
        raise SettingsError(msg)
    return resolved


def _update_row(  # noqa: PLR0913  # row context plus target category and kind
    env: _ReapplyEnv,
    row: store.RuleRow,
    txn: Transaction,
    *,
    category_key: str | None,
    explicit_kind: Kind | None = None,
    from_transfer: bool = False,
    reset_kind: bool = False,
) -> int:
    """Apply a target category (or clear to None) to `row`; returns 1 if stored fields changed."""
    if category_key is None:
        new_category_id: int | None = None
        new_kind = (
            (Kind.INCOME.value if row.amount_nano > 0 else Kind.EXPENSE.value)
            if ((from_transfer and row.kind == Kind.TRANSFER.value) or reset_kind)
            else row.kind
        )
    else:
        new_category_id = store.category_id_for(
            env.leaves, category_key, from_nano(row.amount_nano)
        )
        new_kind = _target_kind(
            row, category_key, explicit_kind, env.transfers, reset_kind=reset_kind
        )

    if new_kind not in _FLOW_KINDS:
        new_cp: int | None = None
        new_paired = False
    elif row.kind in _FLOW_KINDS and row.counterparty_paired:
        new_cp = row.counterparty_owner_id
        new_paired = True
    else:
        other = _counterparty_owner_name(txn, row.owner, env.people)
        new_cp = None if other is None else store.ensure_owner(env.conn, other)
        new_paired = False

    new_source = None if new_category_id is None else "rule"
    before = (
        row.category_id,
        row.category_source,
        row.kind,
        row.counterparty_owner_id,
        row.counterparty_paired,
    )
    after = (new_category_id, new_source, new_kind, new_cp, new_paired)
    if after == before:
        return 0
    store.apply_rule_category(
        env.conn, row.id, new_category_id, new_kind, new_cp, paired=new_paired
    )
    return 1


def _make_reapply_env(reapply: RuleContext, extras: Sequence[categories.Extra]) -> _ReapplyEnv:
    known = frozenset(categories.names(extras))
    transfers = frozenset(categories.transfers(extras))
    return _ReapplyEnv(
        conn=reapply.conn,
        leaves=store.leaf_categories(reapply.conn),
        known=known,
        transfers=transfers,
        people=reapply.people,
        unmatched=_resolve_unmatched(reapply.unmatched, known),
    )


def _reapply_for_owners(  # noqa: PLR0913  # context, extras, paths, pre-change entries, owner filter, evaluator
    reapply: RuleContext,
    extras: Sequence[categories.Extra],
    touched_paths: Sequence[Path],
    *,
    before_entries: Mapping[Path, tuple[rulesfile.Entry, ...]],
    owner_filter: str | None,
    evaluate: Callable[[_OwnerState, _ReapplyEnv], int],
) -> int:
    rows = store.rule_rows(reapply.conn, owner=owner_filter)
    if not rows:
        return 0
    by_owner: dict[str, list[store.RuleRow]] = defaultdict(list)
    for row in rows:
        by_owner[row.owner].append(row)
    env = _make_reapply_env(reapply, extras)
    relevant = {path.resolve() for path in touched_paths}
    updated = 0
    for owner, owner_rows in by_owner.items():
        paths = _owner_rule_paths(reapply.shared, owner)
        if not any(path.resolve() in relevant for path in paths):
            continue
        others = _others_for(owner, reapply.people)
        before_rules = _tagged_before_rules(paths, before_entries, others, env.transfers)
        after_rules = _tagged_rules(paths, others, env.known, env.transfers)
        updated += evaluate(
            _OwnerState(owner, paths, others, before_rules, after_rules, owner_rows), env
        )
    return updated


def _apply_added(
    state: _OwnerState,
    env: _ReapplyEnv,
    target_resolved: Path,
    added_pos: int,
    *,
    skip_ids: Collection[str] = (),
) -> int:
    updated = 0
    for row in state.rows:
        if row.id in skip_ids or row.category in _PROTECTED_RULE_CATEGORIES:
            continue
        txn = _row_txn(row)
        winner = _winner(state.after_rules, txn)
        if winner is not None and (winner.file, winner.position) == (target_resolved, added_pos):
            updated += _update_row(
                env,
                row,
                txn,
                category_key=winner.rule.category,
                explicit_kind=winner.rule.kind,
                reset_kind=_before_reset_kind(state, row, txn),
            )
    return updated


def _apply_edit_fallback(
    env: _ReapplyEnv,
    row: store.RuleRow,
    txn: Transaction,
    winner: _TaggedRule | None,
    old_rule: classification.Rule,
) -> int:
    reset_kind = _reset_kind(old_rule, row)
    if winner is not None:
        return _update_row(
            env,
            row,
            txn,
            category_key=winner.rule.category,
            explicit_kind=winner.rule.kind,
            reset_kind=reset_kind,
        )
    if env.unmatched:
        return _update_row(env, row, txn, category_key=env.unmatched, reset_kind=reset_kind)
    if not row.committed:
        return _update_row(
            env,
            row,
            txn,
            category_key=None,
            from_transfer=old_rule.category in env.transfers,
            reset_kind=reset_kind,
        )
    return 0


def _apply_edited(  # noqa: PLR0913  # owner state, env, edited rule position, old entry, and skip set
    state: _OwnerState,
    env: _ReapplyEnv,
    seen_resolved: Path,
    position: int,
    old_entry: rulesfile.Entry,
    *,
    skip_ids: Collection[str] = (),
) -> int:
    old_rule = _entry_rule(old_entry, state.others, env.transfers)
    updated = 0
    for row in state.rows:
        if row.id in skip_ids:
            continue
        txn = _row_txn(row)
        matched_old = (
            old_rule is not None and old_rule.matches(txn) and row.category == old_rule.category
        )
        if row.category in _PROTECTED_RULE_CATEGORIES and not matched_old:
            continue
        winner = _winner(state.after_rules, txn)
        if winner is not None and (winner.file, winner.position) == (seen_resolved, position):
            reset_kind = (matched_old and _reset_kind(old_rule, row)) or _before_reset_kind(
                state, row, txn
            )
            updated += _update_row(
                env,
                row,
                txn,
                category_key=winner.rule.category,
                explicit_kind=winner.rule.kind,
                reset_kind=reset_kind,
            )
        elif matched_old and old_rule is not None:
            updated += _apply_edit_fallback(env, row, txn, winner, old_rule)
    return updated


def _apply_removed(state: _OwnerState, env: _ReapplyEnv, removed_entry: rulesfile.Entry) -> int:
    removed_rule = _entry_rule(removed_entry, state.others, env.transfers)
    if removed_rule is None:
        return 0
    updated = 0
    for row in state.rows:
        if row.category != removed_rule.category:
            continue
        txn = _row_txn(row)
        if not removed_rule.matches(txn):
            continue
        winner = _winner(state.after_rules, txn)
        if winner is not None:
            updated += _update_row(
                env,
                row,
                txn,
                category_key=winner.rule.category,
                explicit_kind=winner.rule.kind,
                reset_kind=_reset_kind(removed_rule, row),
            )
    return updated


def _apply_reevaluated(
    state: _OwnerState, env: _ReapplyEnv, file_resolved: Path, positions: Collection[int]
) -> int:
    candidates = tuple(
        tagged.rule
        for tagged in state.after_rules
        if tagged.file == file_resolved and tagged.position in positions
    )
    if not candidates:
        return 0
    updated = 0
    for row in state.rows:
        txn = _row_txn(row)
        hits = [rule for rule in candidates if rule.matches(txn)]
        if not hits:
            continue
        if row.category in _PROTECTED_RULE_CATEGORIES and not any(
            rule.category == row.category for rule in hits
        ):
            continue
        winner = _winner(state.after_rules, txn)
        if winner is not None:
            updated += _update_row(
                env,
                row,
                txn,
                category_key=winner.rule.category,
                explicit_kind=winner.rule.kind,
                reset_kind=_before_reset_kind(state, row, txn),
            )
    return updated


@dataclass(frozen=True, slots=True)
class _MovedFile:
    src: Path
    dst: Path
    dst_pos: int
    entry: rulesfile.Entry


def _apply_moved_file(state: _OwnerState, env: _ReapplyEnv, moved: _MovedFile) -> int:
    resolved_paths = {path.resolve() for path in state.paths}
    had_before = moved.src in resolved_paths
    has_after = moved.dst in resolved_paths
    if had_before and has_after:
        return _apply_reevaluated(state, env, moved.dst, {moved.dst_pos})
    if had_before:
        return _apply_removed(state, env, moved.entry)
    if has_after:
        return _apply_added(state, env, moved.dst, moved.dst_pos)
    return 0


def _commit_rule_change(
    writes: Sequence[tuple[Path, str]],
    categories_file: Path | None,
    extras: Sequence[categories.Extra],
    reapply: RuleContext | None,
    apply_rows: Callable[[RuleContext, Mapping[Path, tuple[rulesfile.Entry, ...]]], int],
) -> int | None:
    known = categories.names(extras)
    paths = [path for path, _ in writes]
    if reapply is None:
        with _kept(paths):
            _write_and_validate(writes, known)
        return None

    def act() -> int:
        before_entries = _snapshot_entries(paths)
        _write_and_validate(writes, known)
        return apply_rows(reapply, before_entries)

    return _with_copy_files(
        reapply.conn,
        reapply.database,
        reapply.now,
        categories_file=categories_file,
        files=paths,
        change=act,
    )


@dataclass(frozen=True, slots=True)
class Seen:
    """A rule as the page showed it: where, and the digest of its lines then."""

    file: Path
    position: int
    version: str


def _find_editable(
    seen: Seen, *, editing: bool = False
) -> tuple[str, tuple[rulesfile.Entry, ...], rulesfile.Entry]:
    try:
        text, found, entry = rulesfile.find(seen.file, seen.position, seen.version)
    except ConfigError as exc:
        raise SettingsError(str(exc)) from None
    refusal = entry.refusal(editing=editing)
    if refusal:
        msg = f"rule {seen.position} of {seen.file.name} cannot be changed here: {refusal}"
        raise SettingsError(msg)
    return text, found, entry


@dataclass(frozen=True, slots=True)
class NewRule:
    """A new classification rule to add to a rules file."""

    match: str
    category: str
    direction: str = ""
    first: bool = False
    account: str = ""
    kind: Kind | str | None = None


@overload
def add_rule(
    target: Path, rule: NewRule, categories_file: Path | None, *, reapply: None = None
) -> None: ...


@overload
def add_rule(
    target: Path, rule: NewRule, categories_file: Path | None, *, reapply: RuleContext
) -> int: ...


def add_rule(
    target: Path,
    rule: NewRule,
    categories_file: Path | None,
    *,
    reapply: RuleContext | None = None,
) -> int | None:
    """Add `rule` to `target` (first when `rule.first`, last otherwise), creating the file if
    needed. Written and checked under the lock, and put back as it was if anything fails.
    With `reapply`, updates matching non-manual transactions atomically and returns the count."""
    _compiled(rule.match)
    _direction(rule.direction)
    account = _account(rule.account)
    kind = _kind(rule.kind)
    with yamlfiles.LOCK:
        extras = _extras(categories_file)
        known = categories.names(extras)
        cat_key = categories.key(rule.category)
        if cat_key not in known:
            msg = f"there is no category {rule.category!r}"
            raise SettingsError(msg)
        written = categories.Labels.of(extras).written(cat_key)
        block = rulesfile.formatted_rule(
            rule.match,
            written,
            kind="" if kind is None else kind.value,
            account=account,
            direction=rule.direction,
        )
        try:
            text, before_entries = rulesfile.read(target)
            updated = rulesfile.inserted(text, target, block, first=rule.first)
        except ConfigError as exc:
            raise SettingsError(str(exc)) from None
        added_pos = 1 if rule.first else len(before_entries) + 1
        target_resolved = target.resolve()
        return _commit_rule_change(
            [(target, updated)],
            categories_file,
            extras,
            reapply,
            lambda ctx, before: _reapply_for_owners(
                ctx,
                extras,
                [target],
                before_entries=before,
                owner_filter=_file_owner(target, ctx.shared, ctx.people),
                evaluate=lambda state, env: _apply_added(state, env, target_resolved, added_pos),
            ),
        )


@overload
def edit_rule(
    seen: Seen,
    *,
    match: str,
    category: str,
    direction: str,
    categories_file: Path | None,
    account: str | KeepType = KEEP,
    kind: Kind | str | KeepType | None = KEEP,
    reapply: None = None,
) -> None: ...


@overload
def edit_rule(
    seen: Seen,
    *,
    match: str,
    category: str,
    direction: str,
    categories_file: Path | None,
    account: str | KeepType = KEEP,
    kind: Kind | str | KeepType | None = KEEP,
    reapply: RuleContext,
) -> int: ...


def edit_rule(  # noqa: PLR0913  # rule identity, new fields, categories file, and reapply context
    seen: Seen,
    *,
    match: str,
    category: str,
    direction: str,
    categories_file: Path | None,
    account: str | KeepType = KEEP,
    kind: Kind | str | KeepType | None = KEEP,
    reapply: RuleContext | None = None,
) -> int | None:
    """Give the rule `seen` another pattern, category, direction ("" for both), account scope, or
    kind override. Omitting `account` or `kind` keeps the existing YAML value; passing `""` or
    `None` clears it. With `reapply`, updates affected non-manual transactions atomically and
    returns the count."""
    _compiled(match)
    _direction(direction)
    cleaned_account = None if isinstance(account, KeepType) else _account(account)
    cleaned_kind: Kind | KeepType | None = KEEP if isinstance(kind, KeepType) else _kind(kind)
    with yamlfiles.LOCK:
        extras = _extras(categories_file)
        cat_key = categories.key(category)
        if cat_key not in categories.names(extras):
            msg = f"there is no category {category!r}"
            raise SettingsError(msg)
        written = categories.Labels.of(extras).written(cat_key)
        changes = {"match": match, "category": written, "direction": direction}
        if cleaned_account is not None:
            changes["account"] = cleaned_account
        if not isinstance(cleaned_kind, KeepType):
            changes["kind"] = "" if cleaned_kind is None else cleaned_kind.value
        text, _, entry = _find_editable(seen, editing=True)
        updated = rulesfile.rewritten(text, entry, changes)
        seen_resolved = seen.file.resolve()
        return _commit_rule_change(
            [(seen.file, updated)],
            categories_file,
            extras,
            reapply,
            lambda ctx, before: _reapply_for_owners(
                ctx,
                extras,
                [seen.file],
                before_entries=before,
                owner_filter=_file_owner(seen.file, ctx.shared, ctx.people),
                evaluate=lambda state, env: _apply_edited(
                    state, env, seen_resolved, seen.position, entry
                ),
            ),
        )


@overload
def remove_rule(seen: Seen, categories_file: Path | None, *, reapply: None = None) -> None: ...


@overload
def remove_rule(seen: Seen, categories_file: Path | None, *, reapply: RuleContext) -> int: ...


def remove_rule(
    seen: Seen, categories_file: Path | None, *, reapply: RuleContext | None = None
) -> int | None:
    """Take the rule `seen` out of its file. With `reapply`, re-evaluates non-manual rows
    that matched it against remaining rules atomically and returns how many changed."""
    with yamlfiles.LOCK:
        extras = _extras(categories_file)
        text, _, entry = _find_editable(seen, editing=False)
        updated = rulesfile.removed(text, entry)
        return _commit_rule_change(
            [(seen.file, updated)],
            categories_file,
            extras,
            reapply,
            lambda ctx, before: _reapply_for_owners(
                ctx,
                extras,
                [seen.file],
                before_entries=before,
                owner_filter=_file_owner(seen.file, ctx.shared, ctx.people),
                evaluate=lambda state, env: _apply_removed(state, env, entry),
            ),
        )


@overload
def move_rule(
    seen: Seen, by: int, beside: str, categories_file: Path | None, *, reapply: None = None
) -> None: ...


@overload
def move_rule(
    seen: Seen, by: int, beside: str, categories_file: Path | None, *, reapply: RuleContext
) -> int: ...


def move_rule(
    seen: Seen,
    by: int,
    beside: str,
    categories_file: Path | None,
    *,
    reapply: RuleContext | None = None,
) -> int | None:
    """Move the rule `seen` one place up (`by` -1) or down (1) in its file, past the rule
    there, which must still be as the page showed it too (`beside`, its digest): of two rules
    that both match a row, the one tried first gives the category. A rule stays in its file.
    With `reapply`, re-evaluates rows matching either swapped rule atomically."""
    if by not in {-1, 1}:
        msg = "a rule moves one place up or down"
        raise SettingsError(msg)
    with yamlfiles.LOCK:
        extras = _extras(categories_file)
        text, found, entry = _find_editable(seen, editing=False)
        at = seen.position - 1 + by
        if not 0 <= at < len(found):
            where = "first" if by < 0 else "last"
            msg = f"rule {seen.position} is the {where} of {seen.file.name}"
            raise SettingsError(msg)
        if found[at].version != beside:
            msg = (
                f"rule {at + 1} of {seen.file.name} changed since the page was shown: load it again"
            )
            raise SettingsError(msg)
        if found[at].refusal(editing=False):
            msg = f"rule {at + 1} of {seen.file.name}, next to it, cannot be moved here"
            raise SettingsError(msg)
        upper, lower = (found[at], entry) if by < 0 else (entry, found[at])
        updated = rulesfile.swapped(text, upper, lower)
        seen_resolved = seen.file.resolve()
        other_pos = at + 1
        return _commit_rule_change(
            [(seen.file, updated)],
            categories_file,
            extras,
            reapply,
            lambda ctx, before: _reapply_for_owners(
                ctx,
                extras,
                [seen.file],
                before_entries=before,
                owner_filter=_file_owner(seen.file, ctx.shared, ctx.people),
                evaluate=lambda state, env: _apply_reevaluated(
                    state, env, seen_resolved, {seen.position, other_pos}
                ),
            ),
        )


@overload
def move_rule_to(
    seen: Seen,
    target: Path,
    categories_file: Path | None,
    *,
    first: bool = False,
    reapply: None = None,
) -> None: ...


@overload
def move_rule_to(
    seen: Seen,
    target: Path,
    categories_file: Path | None,
    *,
    first: bool = False,
    reapply: RuleContext,
) -> int: ...


def move_rule_to(
    seen: Seen,
    target: Path,
    categories_file: Path | None,
    *,
    first: bool = False,
    reapply: RuleContext | None = None,
) -> int | None:
    """Move the rule `seen` into another rules file `target`, keeping its lines, comments and
    formatting intact. Both files are written and checked together under the lock, and put back
    byte for byte (with a newly created `target` removed) if anything fails. With `reapply`,
    updates affected non-manual transactions atomically and returns the count."""
    with yamlfiles.LOCK:
        if seen.file == target or seen.file.resolve() == target.resolve():
            msg = f"rule {seen.position} is already in {target.name}"
            raise SettingsError(msg)
        try:
            src_text, _, entry = rulesfile.find(seen.file, seen.position, seen.version)
        except ConfigError as exc:
            raise SettingsError(str(exc)) from None
        refusal = entry.refusal(editing=False)
        if refusal:
            msg = f"rule {seen.position} of {seen.file.name} cannot be moved here: {refusal}"
            raise SettingsError(msg)
        try:
            dest_text, dest_entries = rulesfile.read(target)
            block = src_text[entry.lines[0] : entry.lines[1]]
            updated_dest = rulesfile.inserted(dest_text, target, block, first=first)
        except ConfigError as exc:
            raise SettingsError(str(exc)) from None
        updated_src = rulesfile.removed(src_text, entry)
        extras = _extras(categories_file)
        moved = _MovedFile(
            seen.file.resolve(), target.resolve(), 1 if first else len(dest_entries) + 1, entry
        )
        return _commit_rule_change(
            [(target, updated_dest), (seen.file, updated_src)],
            categories_file,
            extras,
            reapply,
            lambda ctx, before: _reapply_for_owners(
                ctx,
                extras,
                [seen.file, target],
                before_entries=before,
                owner_filter=None,
                evaluate=lambda state, env: _apply_moved_file(state, env, moved),
            ),
        )


def _movable_rules(personal: Path) -> tuple[str, tuple[rulesfile.Entry, ...]]:
    """Read `personal` and verify it has rules that can all be moved intact."""
    if not personal.exists():
        msg = f"{personal.name} has no rules to move"
        raise SettingsError(msg)
    try:
        src_text, entries = rulesfile.read(personal)
    except ConfigError as exc:
        raise SettingsError(str(exc)) from None
    if not entries:
        msg = f"{personal.name} has no rules to move"
        raise SettingsError(msg)
    for position, entry in enumerate(entries, start=1):
        refusal = entry.refusal(editing=False)
        if refusal:
            msg = f"rule {position} of {personal.name} cannot be moved here: {refusal}"
            raise SettingsError(msg)
    return src_text, entries


def consolidate_rules(personal: Path, shared: Path, categories_file: Path | None) -> int:
    """Move every rule from `personal` to the top of `shared` in order, keeping comments and
    formatting intact, and remove `personal`. Both files are changed and checked together under
    the lock, and put back byte for byte if anything fails. Returns how many rules moved."""
    with yamlfiles.LOCK:
        if personal == shared or personal.resolve() == shared.resolve():
            msg = f"{personal.name} is already the main rules file"
            raise SettingsError(msg)
        src_text, entries = _movable_rules(personal)
        try:
            dest_text, _ = rulesfile.read(shared)
            block = src_text[entries[0].lines[0] : entries[-1].lines[1]]
            updated_shared = rulesfile.inserted(dest_text, shared, block, first=True)
        except ConfigError as exc:
            raise SettingsError(str(exc)) from None
        known = _known(categories_file)
        with _kept([personal, shared]):
            yamlfiles.write(shared, updated_shared)
            personal.unlink()
            try:
                classification.load_rules([shared], known)
            except (ConfigError, yaml.YAMLError) as exc:
                msg = f"the rules files were left as they were: {exc}"
                raise SettingsError(msg) from None
        return len(entries)


@dataclass(frozen=True, slots=True)
class DirectionCounts:
    """Counts of other matching committed transactions split by direction."""

    out: int
    in_: int
    both: int


@dataclass(frozen=True, slots=True)
class MatchedRule:
    """The currently winning rule for a transaction, with edit metadata and match counts."""

    file: RulesFile
    position: int
    version: str
    match: str
    category: str  # key
    direction: str
    account: str
    fixed: str  # "" when editable
    matches: int  # committed rows currently matching (including target)
    other_matches: DirectionCounts


@dataclass(frozen=True, slots=True)
class CategoryPreview:
    """Read-only preview of changing one committed transaction's category."""

    direction: str  # "in" | "out"
    counterparty: str
    can_remember: bool
    matched_rule: MatchedRule | None
    manual_matches: DirectionCounts
    rule_matches: DirectionCounts


@dataclass(frozen=True, slots=True)
class CategoryChange:
    """Parameters for changing one committed transaction's category and optional rule."""

    owner: str
    txn_id: str
    category: str
    rule_action: str = "none"  # "none" | "update" | "add"
    apply_matching: bool = False
    direction: str | None = None  # None -> target row's direction; else "" | "in" | "out"
    rule: Seen | None = None  # required when rule_action == "update"


_RULE_ACTIONS = frozenset({"none", "update", "add"})
_ZERO_COUNTS = DirectionCounts(0, 0, 0)


def _row_direction(row: store.RuleRow) -> str:
    return "in" if row.amount_nano > 0 else "out"


def _counterparty_of(row: store.RuleRow) -> str:
    return (row.counterparty or row.description).strip()


def _matches_exact(row: store.RuleRow, pattern: re.Pattern[str]) -> bool:
    return bool(pattern.search(f"{row.description.strip()}\n{row.counterparty.strip()}"))


def _count_directions(rows: Iterable[store.RuleRow]) -> DirectionCounts:
    out_count = 0
    in_count = 0
    for row in rows:
        if row.amount_nano > 0:
            in_count += 1
        else:
            out_count += 1
    return DirectionCounts(out=out_count, in_=in_count, both=out_count + in_count)


def _safe_file_entries(path: Path) -> tuple[rulesfile.Entry, ...]:
    try:
        _, entries = rulesfile.read(path)
    except ConfigError:
        return ()
    return entries


def _safe_rules_before(
    paths: Sequence[Path],
    stop: tuple[Path, int] | None,
    others: classification.Patterns,
    transfers: Collection[str],
) -> tuple[classification.Rule, ...]:
    collected: list[classification.Rule] = []
    for path in paths:
        resolved = path.resolve()
        for position, entry in enumerate(_safe_file_entries(path), start=1):
            if stop is not None and (resolved, position) == stop:
                return tuple(collected)
            rule = _entry_rule(entry, others, transfers)
            if rule is not None:
                collected.append(rule)
    return tuple(collected)


def _find_winning_rule(
    files: Sequence[RulesFile],
    target_txn: Transaction,
    others: classification.Patterns,
    transfers: Collection[str],
) -> tuple[RulesFile, int, rulesfile.Entry] | None:
    for file in files:
        for position, entry in enumerate(_safe_file_entries(file.path), start=1):
            rule = _entry_rule(entry, others, transfers)
            if rule is not None and rule.matches(target_txn):
                return file, position, entry
    return None


def _choose_add_path(
    shared: Sequence[Path],
    people: Mapping[str, classification.Patterns],
    owner: str,
    target_txn: Transaction,
    transfers: Collection[str],
) -> Path:
    """Pick personal vs shared rules file for adding a rule for `(owner, target_txn)`."""
    if len(people) <= 1:
        return shared[0]
    personal = classification.personal_file(shared[0], owner)
    everyone = tuple(p for pats in people.values() for p in pats)
    if classification.names(target_txn, everyone):
        return personal
    others = _others_for(owner, people)
    personal_rules = _safe_rules_before([personal], None, others, transfers)
    if any(rule.matches(target_txn) for rule in personal_rules):
        return personal
    return shared[0]


@dataclass(frozen=True, slots=True)
class _PreviewScope:
    """Shared read-only context for previewing rule matches."""

    conn: sqlite3.Connection
    shared: Sequence[Path]
    people: Mapping[str, classification.Patterns]
    transfers: frozenset[str]


def _matched_rule_preview(
    scope: _PreviewScope,
    target: store.RuleRow,
    matched: tuple[RulesFile, int, rulesfile.Entry],
) -> MatchedRule:
    file, position, entry = matched
    stop = (file.path.resolve(), position)
    by_owner: dict[str, list[store.RuleRow]] = defaultdict(list)
    for row in store.rule_rows(scope.conn, owner=file.owner):
        if row.committed and row.id != target.id:
            by_owner[row.owner].append(row)
    hits: list[store.RuleRow] = []
    for row_owner, owner_rows in by_owner.items():
        row_others = _others_for(row_owner, scope.people)
        before_rules = _safe_rules_before(
            _owner_rule_paths(scope.shared, row_owner), stop, row_others, scope.transfers
        )
        old_rule = _entry_rule(entry, row_others, scope.transfers)
        dir_free = _entry_rule(replace(entry, direction=""), row_others, scope.transfers)
        if dir_free is None:
            continue
        for row in owner_rows:
            txn = _row_txn(row)
            matched_old = (
                old_rule is not None and old_rule.matches(txn) and row.category == old_rule.category
            )
            if row.category in _PROTECTED_RULE_CATEGORIES and not matched_old:
                continue
            if any(rule.matches(txn) for rule in before_rules):
                continue
            if dir_free.matches(txn):
                hits.append(row)
    other_counts = _count_directions(hits)
    same_dir = (
        other_counts.out
        if entry.direction == "out"
        else other_counts.in_
        if entry.direction == "in"
        else other_counts.both
    )
    return MatchedRule(
        file=file,
        position=position,
        version=entry.version,
        match=entry.match,
        category=entry.category,
        direction=entry.direction,
        account=entry.account,
        fixed=entry.refusal(editing=True),
        matches=same_dir + 1,
        other_matches=other_counts,
    )


def _add_rule_matches(
    scope: _PreviewScope,
    target: store.RuleRow,
    target_txn: Transaction,
    exact_re: re.Pattern[str],
) -> DirectionCounts:
    target_path = _choose_add_path(
        scope.shared, scope.people, target.owner, target_txn, scope.transfers
    )
    owner_scope = _file_owner(target_path, scope.shared, scope.people)
    by_owner: dict[str, list[store.RuleRow]] = defaultdict(list)
    for row in store.rule_rows(scope.conn, owner=owner_scope):
        if row.committed and row.id != target.id and row.category not in _PROTECTED_RULE_CATEGORIES:
            by_owner[row.owner].append(row)
    hits: list[store.RuleRow] = []
    for row_owner, owner_rows in by_owner.items():
        before_rules: tuple[classification.Rule, ...] = ()
        if owner_scope is None:
            personal = classification.personal_file(scope.shared[0], row_owner)
            before_rules = _safe_rules_before(
                [personal], None, _others_for(row_owner, scope.people), scope.transfers
            )
        for row in owner_rows:
            if not _matches_exact(row, exact_re):
                continue
            if before_rules and any(rule.matches(_row_txn(row)) for rule in before_rules):
                continue
            hits.append(row)
    return _count_directions(hits)


def preview_category_change(  # noqa: PLR0913  # db, target identity, and rule configuration
    conn: sqlite3.Connection,
    *,
    owner: str,
    txn_id: str,
    shared: Sequence[Path],
    people: Mapping[str, classification.Patterns],
    categories_file: Path | None,
    editable: bool = True,
) -> CategoryPreview | None:
    """Preview rule matching and bulk match counts for changing one committed transaction."""
    found = store.committed_row(conn, owner, txn_id)
    if found is None:
        return None
    target, changeable = found
    if not changeable:
        msg = "that transaction cannot be given another category"
        raise SettingsError(msg)
    row_dir = _row_direction(target)
    counterparty = _counterparty_of(target)
    exact_pattern = classification.exact_match(counterparty) if counterparty else ""
    can_remember = (
        editable and bool(shared) and bool(counterparty) and len(exact_pattern) <= LONGEST
    )
    exact_re = re.compile(exact_pattern, re.IGNORECASE) if counterparty else None
    manual_matches = (
        _count_directions(
            row
            for row in store.committed_changeable_rows(conn, owner)
            if row.id != target.id and _matches_exact(row, exact_re)
        )
        if exact_re is not None
        else _ZERO_COUNTS
    )
    if not shared:
        return CategoryPreview(row_dir, counterparty, False, None, manual_matches, _ZERO_COUNTS)
    extras = _extras(categories_file)
    scope = _PreviewScope(conn, shared, people, frozenset(categories.transfers(extras)))
    target_txn = _row_txn(target)
    files = rule_files(shared, people, owner)
    winning = _find_winning_rule(files, target_txn, _others_for(owner, people), scope.transfers)
    matched = _matched_rule_preview(scope, target, winning) if winning is not None else None
    rule_matches = (
        _add_rule_matches(scope, target, target_txn, exact_re)
        if can_remember and exact_re is not None
        else _ZERO_COUNTS
    )
    return CategoryPreview(
        row_dir, counterparty, can_remember, matched, manual_matches, rule_matches
    )


def _target_for_category_change(conn: sqlite3.Connection, owner: str, txn_id: str) -> store.RuleRow:
    found = store.committed_row(conn, owner, txn_id)
    if found is None or not found[1]:
        msg = "that transaction cannot be given another category: load the page again"
        raise SettingsError(msg)
    return found[0]


def _set_manual_override(
    conn: sqlite3.Connection,
    env: _ReapplyEnv,
    row: store.RuleRow,
    category_key: str,
    now: datetime,
) -> None:
    chosen = store.category_id_for(env.leaves, category_key, from_nano(row.amount_nano))
    kind = _target_kind(row, category_key, None, env.transfers)
    store.set_category(conn, row.id, chosen, "manual", kind)
    changed_kind = kind if kind != row.kind else None
    store.set_override(conn, row.id, chosen, changed_kind, db.timestamp(now))


def _apply_target_row(  # noqa: PLR0913  # context, env, target row, category, and coverage flag
    ctx: RuleContext,
    env: _ReapplyEnv,
    target: store.RuleRow,
    target_txn: Transaction,
    *,
    category_key: str,
    covers: bool,
    explicit_kind: Kind | None = None,
    reset_kind: bool = False,
) -> int:
    if not covers:
        _set_manual_override(ctx.conn, env, target, category_key, ctx.now)
        return 1
    removed_override = store.delete_override(ctx.conn, target.id)
    updated = _update_row(
        env,
        target,
        target_txn,
        category_key=category_key,
        explicit_kind=explicit_kind,
        reset_kind=reset_kind,
    )
    return 1 if (updated or removed_override) else 0


def _apply_none_mode(ctx: RuleContext, change: CategoryChange) -> int:
    target = _target_for_category_change(ctx.conn, change.owner, change.txn_id)
    chosen_dir = _row_direction(target) if change.direction is None else change.direction
    ids = [target.id]
    if change.apply_matching:
        counterparty = _counterparty_of(target)
        if counterparty:
            exact_re = re.compile(classification.exact_match(counterparty), re.IGNORECASE)
            ids.extend(
                row.id
                for row in store.committed_changeable_rows(ctx.conn, change.owner)
                if row.id != target.id
                and (not chosen_dir or _row_direction(row) == chosen_dir)
                and _matches_exact(row, exact_re)
            )
    choice = staging.Choice(ids, change.category, rule=False, change=True)
    return staging.categorize_many(ctx.conn, [(change.owner, [choice], None)], now=ctx.now)


def _apply_update_mode(
    ctx: RuleContext, change: CategoryChange, categories_file: Path | None
) -> int:
    seen = change.rule
    if seen is None:
        msg = "choose which rule to update"
        raise SettingsError(msg)
    with yamlfiles.LOCK:
        extras = _extras(categories_file)
        known = categories.names(extras)
        transfers = frozenset(categories.transfers(extras))
        cat_key = store.category_key(ctx.conn, change.category)
        if cat_key not in known:
            msg = f"there is no category {change.category!r}"
            raise SettingsError(msg)
        target = _target_for_category_change(ctx.conn, change.owner, change.txn_id)
        chosen_dir = _row_direction(target) if change.direction is None else change.direction
        target_txn = _row_txn(target)
        others = _others_for(change.owner, ctx.people)
        if cat_key in transfers and classification.names(target_txn, others):
            name = _counterparty_of(target) or target.id
            msg = f"a rule cannot make money to or from another person a transfer ({name})"
            raise SettingsError(msg)
        text, _, entry = _find_editable(seen, editing=True)
        written = categories.Labels.of(extras).written(cat_key)
        updated_text = rulesfile.rewritten(
            text, entry, {"category": written, "direction": chosen_dir}
        )
        edited_rule = _entry_rule(
            replace(entry, category=cat_key, direction=chosen_dir), others, transfers
        )
        covers = edited_rule is not None and edited_rule.matches(target_txn)
        seen_resolved = seen.file.resolve()

        def act() -> int:
            before_entries = _snapshot_entries([seen.file])
            before_rules = _tagged_before_rules(
                _owner_rule_paths(ctx.shared, change.owner), before_entries, others, transfers
            )
            _write_and_validate([(seen.file, updated_text)], known)
            env = _make_reapply_env(ctx, extras)
            changed = _apply_target_row(
                ctx,
                env,
                target,
                target_txn,
                category_key=cat_key,
                covers=covers,
                explicit_kind=edited_rule.kind if edited_rule is not None else None,
                reset_kind=_winner_resets_kind(before_rules, target, target_txn),
            )
            if change.apply_matching:
                changed += _reapply_for_owners(
                    ctx,
                    extras,
                    [seen.file],
                    before_entries=before_entries,
                    owner_filter=_file_owner(seen.file, ctx.shared, ctx.people),
                    evaluate=lambda state, env_: _apply_edited(
                        state, env_, seen_resolved, seen.position, entry, skip_ids={target.id}
                    ),
                )
            return changed

        return _with_copy_files(
            ctx.conn,
            ctx.database,
            ctx.now,
            categories_file=categories_file,
            files=[seen.file],
            change=act,
        )


def _apply_add_mode(ctx: RuleContext, change: CategoryChange, categories_file: Path | None) -> int:
    with yamlfiles.LOCK:
        if not ctx.shared:
            msg = "no rules file is configured"
            raise SettingsError(msg)
        extras = _extras(categories_file)
        known = categories.names(extras)
        transfers = frozenset(categories.transfers(extras))
        cat_key = store.category_key(ctx.conn, change.category)
        if cat_key not in known:
            msg = f"there is no category {change.category!r}"
            raise SettingsError(msg)
        target = _target_for_category_change(ctx.conn, change.owner, change.txn_id)
        counterparty = _counterparty_of(target)
        if not counterparty:
            msg = "a row without any text cannot become a rule"
            raise SettingsError(msg)
        pattern = classification.exact_match(counterparty)
        if len(pattern) > LONGEST:
            msg = f"that text is too long to become a rule (at most {LONGEST} characters)"
            raise SettingsError(msg)
        row_dir = _row_direction(target)
        chosen_dir = row_dir if change.direction is None else change.direction
        target_txn = _row_txn(target)
        others = _others_for(change.owner, ctx.people)
        if cat_key in transfers and classification.names(target_txn, others):
            msg = f"a rule cannot make money to or from another person a transfer ({counterparty})"
            raise SettingsError(msg)
        target_path = _choose_add_path(ctx.shared, ctx.people, change.owner, target_txn, transfers)
        written = categories.Labels.of(extras).written(cat_key)
        block = rulesfile.formatted_rule(pattern, written, direction=chosen_dir)
        try:
            text, _ = rulesfile.read(target_path)
            updated_text = rulesfile.inserted(text, target_path, block, first=True)
        except ConfigError as exc:
            raise SettingsError(str(exc)) from None
        covers = chosen_dir in ("", row_dir)
        target_resolved = target_path.resolve()

        def act() -> int:
            before_entries = _snapshot_entries([target_path])
            before_rules = _tagged_before_rules(
                _owner_rule_paths(ctx.shared, change.owner), before_entries, others, transfers
            )
            _write_and_validate([(target_path, updated_text)], known)
            env = _make_reapply_env(ctx, extras)
            changed = _apply_target_row(
                ctx,
                env,
                target,
                target_txn,
                category_key=cat_key,
                covers=covers,
                reset_kind=_winner_resets_kind(before_rules, target, target_txn),
            )
            if change.apply_matching:
                changed += _reapply_for_owners(
                    ctx,
                    extras,
                    [target_path],
                    before_entries=before_entries,
                    owner_filter=_file_owner(target_path, ctx.shared, ctx.people),
                    evaluate=lambda state, env_: _apply_added(
                        state, env_, target_resolved, 1, skip_ids={target.id}
                    ),
                )
            return changed

        return _with_copy_files(
            ctx.conn,
            ctx.database,
            ctx.now,
            categories_file=categories_file,
            files=[target_path],
            change=act,
        )


def apply_transaction_category(
    ctx: RuleContext, change: CategoryChange, categories_file: Path | None
) -> int:
    """Change a committed transaction's category, optionally updating/adding a rule and
    applying to matching rows atomically. Returns how many transactions changed."""
    if change.rule_action not in _RULE_ACTIONS:
        msg = f"unknown rule action {change.rule_action!r}"
        raise SettingsError(msg)
    if change.direction is not None:
        _direction(change.direction)
    if change.rule_action == "none":
        return _apply_none_mode(ctx, change)
    if change.rule_action == "update":
        return _apply_update_mode(ctx, change, categories_file)
    return _apply_add_mode(ctx, change, categories_file)


def _taxonomy(extras: Sequence[categories.Extra]) -> list[tuple[str, str, str | None, bool]]:
    """Key, side, the key of its parent and whether it is built in, of every leaf category."""
    tax = categories.taxonomy(extras)
    return [
        *(
            (leaf, "expenses", group, leaf in categories.SYSTEM)
            for group, leaves in tax.expenses.items()
            for leaf in leaves
        ),
        *((name, "income", None, name in categories.SYSTEM) for name in tax.income),
        *((name, "transfer", None, False) for name in tax.transfer),
    ]


def _listed_taxonomy(extras: Sequence[categories.Extra]) -> list[tuple[str, str, str | None, bool]]:
    """Display order for Settings -> Categories: dual-side system leaves appear once (under their
    expense group) and Dividends / Interest sit under Investments."""
    tax = categories.taxonomy(extras)
    inv_income = [
        (name, "income", categories.GROUP_INVESTMENTS, True)
        for name in categories.INVESTMENT_INCOME_LEAVES
        if name in tax.income
    ]
    out: list[tuple[str, str, str | None, bool]] = []
    for group, leaves in tax.expenses.items():
        for leaf in leaves:
            out.append((leaf, "expenses", group, leaf in categories.SYSTEM))
            if group == categories.GROUP_INVESTMENTS and leaf == categories.INVESTMENTS:
                out.extend(inv_income)
    for name in tax.income:
        if (
            name in categories.DUAL_SIDE_SYSTEM_LEAVES
            or name in categories.INVESTMENT_INCOME_LEAVES
        ):
            continue
        out.append((name, "income", None, name in categories.SYSTEM))
    out.extend((name, "transfer", None, False) for name in tax.transfer)
    return out


def listed_categories(
    conn: sqlite3.Connection,
    categories_file: Path | None,
    *,
    language: str = categories.LANGUAGE,
) -> list[ListedCategory]:
    """The taxonomy, then what `categories.yaml` adds, with the committed rows of each."""
    extras = _extras(categories_file)
    label = categories.Labels.of(extras, language=language)
    rows = Counter((r.category, r.category_parent) for r in query.run(conn, query.Filter()).rows)

    def count(name: str, side: str, parent: str | None) -> int:
        if name in categories.DUAL_SIDE_SYSTEM_LEAVES:
            return rows[name, parent] + rows[name, None]
        if side == "income":
            return rows[name, None]
        return rows[name, parent]

    return [
        ListedCategory(
            name,
            label(name),
            side,
            parent and label(parent),
            built_in,
            count(name, side, parent),
        )
        for name, side, parent, built_in in _listed_taxonomy(extras)
    ]


@dataclass(frozen=True, slots=True)
class Places:
    """Where a change of the categories is written: the database and the YAML files."""

    database: Path
    categories_file: Path
    rule_files: Sequence[Path]
    unmatched: str = ""  # the category the config gives rows no rule matches


def _label(places: Places) -> categories.Labels:
    return categories.Labels.of(categories.load(places.categories_file))


def _added(places: Places, name: str) -> categories.Extra:
    """The editable category `name` (its key or its name); built-in system categories cannot
    be changed."""
    extras = categories.load(places.categories_file)
    wanted = categories.key(name)
    if wanted in categories.SYSTEM:
        shown = _label(places)(wanted)
        msg = f"{shown} is built in: it cannot be renamed, moved, merged or removed"
        raise SettingsError(msg)
    found = next((extra for extra in extras if extra.key == wanted), None)
    if found is None:
        msg = f"there is no category {name!r}"
        raise SettingsError(msg)
    return found


def _not_unmatched(places: Places, name: str) -> None:
    """Refuse to take away the category the config gives what no rule matches: every import
    would then fail."""
    if name == categories.key(places.unmatched):
        msg = (
            f"{_label(places)(name)} is what scrooge.yaml gives rows no rule matches "
            "('unmatched'): change it there first"
        )
        raise SettingsError(msg)


def _recategorize(places: Places, old: str, new: str) -> int:
    """Have every rule that gives the key `old` give `new`, as written. Returns how many there
    were."""
    changed = 0
    for path in places.rule_files:
        try:
            text, found = rulesfile.read(path)
        except ConfigError as exc:
            msg = f"the rules could not be changed: {exc}"
            raise SettingsError(msg) from None
        text, count = rulesfile.recategorized(text, found, old, new)
        if count:
            yamlfiles.write(path, text)
            changed += count
    return changed


def _with_copy_files(  # noqa: PLR0913  # db connection, path, clock, files, and callback
    conn: sqlite3.Connection,
    database: Path,
    now: datetime,
    *,
    categories_file: Path | None,
    files: Sequence[Path],
    change: Callable[[], int],
) -> int:
    """Make `change` in one transaction, after a copy of the database, with every file put
    back when anything raises and the lock held throughout. The copy is dropped when the change
    fails and everything was put back; it is kept, and named, when a file could not be. After a
    change that succeeded the older copies beyond the newest `staging.COPIES_KEPT` are removed."""
    kept_paths = [*([] if categories_file is None else [categories_file]), *files]
    with yamlfiles.LOCK:
        copy = staging.copy_before(conn, database, now)
        try:
            with _kept(kept_paths), db.transaction(conn):
                store.seed_categories(conn, _extras(categories_file))
                changed = change()
        except _UnrestoredError as exc:
            msg = f"{exc}; the database as it was before is kept in {copy}"
            raise SettingsError(msg) from exc
        except BaseException:
            copy.unlink()
            raise
        staging.prune_copies(database, keep=copy)
        return changed


def _with_copy(
    conn: sqlite3.Connection, places: Places, now: datetime, change: Callable[[], int]
) -> int:
    return _with_copy_files(
        conn,
        places.database,
        now,
        categories_file=places.categories_file,
        files=places.rule_files,
        change=change,
    )


def _fresh_name(places: Places, name: str) -> str:
    name = " ".join(name.split())
    if not categories.key(name):
        msg = "a category needs a name, with a letter or a digit"
        raise SettingsError(msg)
    if categories.key(name) in _known(places.categories_file):
        shown = _label(places)(categories.key(name))
        msg = f"there is already a category {shown!r}: merge into it instead"
        raise SettingsError(msg)
    return name


def rename_category(
    conn: sqlite3.Connection, places: Places, *, name: str, to: str, now: datetime
) -> int:
    """Call the added category `name` `to`, in `categories.yaml`, in every rule that gives it
    and on every row that carries it: its key becomes that of `to`. Returns how many rows do."""
    with yamlfiles.LOCK:
        name = _added(places, name).key
        _not_unmatched(places, name)
        new = _fresh_name(places, to)

        def act() -> int:
            rows = taxonomy.rename(conn, name, new)
            categories.rename(places.categories_file, name, new)
            _recategorize(places, name, new)
            return rows

        return _with_copy(conn, places, now, act)


def _sides(places: Places, name: str) -> set[str]:
    """The sides the category of key `name` is on."""
    extras = categories.load(places.categories_file)
    return {side for each, side, _, _ in _taxonomy(extras) if each == name}


def merge_category(
    conn: sqlite3.Connection, places: Places, *, name: str, into: str, now: datetime
) -> int:
    """Give the rows and the rules of `name` the category `into`, and take `name` out. `into`
    is on every side `name` is on: income is not merged into an expense, nor money between
    accounts into either. Built-in system categories stay as they are (they can be merged into,
    never merged away). Returns how many rows moved."""
    with yamlfiles.LOCK:
        asked = {name: categories.key(name), into: categories.key(into)}
        source, target = _sides(places, asked[name]), _sides(places, asked[into])
        for each, sides in ((name, source), (into, target)):
            if not sides:
                msg = f"there is no category {each!r}"
                raise SettingsError(msg)
        label = _label(places)
        name, into = asked[name], asked[into]
        if name in categories.SYSTEM:
            msg = f"{label(name)} is built in: it cannot be renamed, moved, merged or removed"
            raise SettingsError(msg)
        if name == into:
            msg = "a category is merged into another one"
            raise SettingsError(msg)
        if not source <= target:
            words = {"expenses": "an expense", "income": "income", "transfer": "a transfer"}
            missing = ", ".join(words[side] for side in sorted(source - target))
            msg = f"{label(name)} is {missing} and {label(into)} is not: they cannot be merged"
            raise SettingsError(msg)
        _not_unmatched(places, name)

        def act() -> int:
            moved = taxonomy.merge(conn, name, into)
            _recategorize(places, name, label.written(into))
            taxonomy.drop(conn, name)
            categories.drop(places.categories_file, name)
            return moved

        return _with_copy(conn, places, now, act)


def _validate_rename(places: Places, extra: categories.Extra, name: str, to: str) -> str | None:
    """Return the normalized new name for `extra`, or None if `to` leaves its name unchanged."""
    cleaned = " ".join(to.split())
    if cleaned in (extra.name, " ".join(name.split())):
        return None
    _not_unmatched(places, extra.key)
    return _fresh_name(places, cleaned)


def _validate_move_group(
    places: Places, extra: categories.Extra, under: str, *, final_key: str
) -> str:
    """Validate and resolve `under` for moving expense `extra` (final key `final_key`)."""
    if extra.side != "expenses":
        what = "a transfer" if extra.side == "transfer" else extra.side
        msg = f"{extra.name} is {what}: only an expense sits under a top-level category"
        raise SettingsError(msg)
    group = " ".join(under.split())
    group_key = categories.key(group)
    if not group_key:
        msg = "say which top-level category it goes under"
        raise SettingsError(msg)
    extras = categories.load(places.categories_file)
    existing_groups = categories.groups(extras)
    if (
        group_key != final_key
        and group_key not in existing_groups
        and group_key in categories.names(extras)
    ):
        msg = f"{group} is a category of its own, not one that others go under"
        raise SettingsError(msg)
    return _label(places)(group_key) if group_key in existing_groups else group


def edit_category(  # noqa: PLR0913  # db, places, target name, optional rename/move fields, and clock
    conn: sqlite3.Connection,
    places: Places,
    *,
    name: str,
    to: str | None = None,
    under: str | None = None,
    now: datetime,
) -> int:
    """Rename (`to`) and/or move (`under`) an editable category in a single atomic transaction
    and single database backup copy. Unchanged fields are treated as no-ops. Returns how many
    rows carry the category."""
    with yamlfiles.LOCK:
        extra = _added(places, name)
        new_name = _validate_rename(places, extra, name, to) if to is not None else None
        final_key = categories.key(new_name) if new_name is not None else extra.key
        own_renamed = (
            new_name is not None
            and extra.group_key == extra.key
            and extra.group_key not in categories.SYSTEM_GROUPS
        )
        current_group_key = final_key if own_renamed else extra.group_key
        target_group: str | None = None
        if under is not None:
            resolved = _validate_move_group(places, extra, under, final_key=final_key)
            if categories.key(resolved) != current_group_key:
                target_group = resolved
        if new_name is None and target_group is None:
            return taxonomy.carried(conn, extra.key)

        def act() -> int:
            current = extra.key
            rows = 0
            if new_name is not None:
                rows = taxonomy.rename(conn, current, new_name)
                categories.rename(places.categories_file, current, new_name)
                _recategorize(places, current, new_name)
                current = final_key
            if target_group is not None:
                rows = taxonomy.move(conn, current, target_group)
                categories.move(places.categories_file, current, target_group)
                taxonomy.sync_order(conn, categories.load(places.categories_file))
            return rows

        return _with_copy(conn, places, now, act)


def move_category(
    conn: sqlite3.Connection, places: Places, *, name: str, under: str, now: datetime
) -> int:
    """Put the editable expense category `name` under the top-level category `under`, one there
    is or a new one. Its rows and rules keep it. Returns how many rows carry it."""
    with yamlfiles.LOCK:
        extra = _added(places, name)
        group = _validate_move_group(places, extra, under, final_key=extra.key)
        if categories.key(group) == extra.group_key:
            msg = f"{extra.name} is under {_label(places)(extra.group_key)} already"
            raise SettingsError(msg)

        def act() -> int:
            rows = taxonomy.move(conn, extra.key, group)
            categories.move(places.categories_file, extra.key, group)
            taxonomy.sync_order(conn, categories.load(places.categories_file))
            return rows

        return _with_copy(conn, places, now, act)


def remove_category(conn: sqlite3.Connection, places: Places, *, name: str) -> None:
    """Take out the added category `name`, which no row and no rule gives."""
    with yamlfiles.LOCK:
        name = _added(places, name).key
        _not_unmatched(places, name)
        rules_giving = sum(
            1
            for path in places.rule_files
            for entry in rulesfile.read(path)[1]
            if entry.category == name
        )
        with _kept([places.categories_file]), db.transaction(conn):
            rows = taxonomy.carried(conn, name)
            shown = _label(places)(name)
            if rows:
                msg = f"{rows} rows carry {shown}: merge it into another category instead"
                raise SettingsError(msg)
            if rules_giving:
                msg = f"{rules_giving} rules give {shown}: change them first, or merge it"
                raise SettingsError(msg)
            taxonomy.drop(conn, name)
            categories.drop(places.categories_file, name)


def _editable_group(
    places: Places, name: str
) -> tuple[str, tuple[categories.Extra, ...], categories.Taxonomy, categories.Labels]:
    """Resolve `name` to an editable expense group key, refusing built-in and missing groups."""
    extras = categories.load(places.categories_file)
    tax = categories.taxonomy(extras)
    label = categories.Labels.of(extras)
    group_key = categories.key(name)
    if group_key in categories.SYSTEM_GROUPS:
        msg = f"{label(group_key)} is built in: it cannot be renamed, merged or moved"
        raise SettingsError(msg)
    if group_key not in tax.expenses:
        msg = f"there is no expense group {name!r}"
        raise SettingsError(msg)
    return group_key, extras, tax, label


def rename_group(
    conn: sqlite3.Connection, places: Places, *, name: str, to: str, now: datetime
) -> int:
    """Rename the editable expense group `name` to `to` in `categories.yaml` and SQLite,
    leaving its leaf categories and rules untouched. Returns how many categories sit under it."""
    with yamlfiles.LOCK:
        group_key, extras, tax, label = _editable_group(places, name)
        cleaned = " ".join(to.split())
        new_key = categories.key(cleaned)
        if not new_key:
            msg = "a group needs a name, with a letter or a digit"
            raise SettingsError(msg)
        if new_key == group_key:
            msg = f"{label(group_key)} already has that name"
            raise SettingsError(msg)
        if new_key in tax.expenses:
            msg = f"there is already a group {label(new_key)!r}: merge into it instead"
            raise SettingsError(msg)
        own_leaves = set(tax.expenses[group_key])
        all_leaves = {*categories.names(extras), categories.INTEREST_CHARGED}
        if new_key in all_leaves and new_key not in own_leaves:
            msg = f"there is already a category {label(new_key)!r}: choose another group name"
            raise SettingsError(msg)

        def act() -> int:
            count = taxonomy.rename_group(conn, group_key, cleaned)
            categories.rename_group(places.categories_file, group_key, cleaned)
            return count

        return _with_copy(conn, places, now, act)


def merge_group(
    conn: sqlite3.Connection, places: Places, *, name: str, into: str, now: datetime
) -> int:
    """Move every leaf category of editable expense group `name` under expense group `into`
    (which may be a system group like Banking or Investments) and remove `name`. Returns how
    many leaf categories moved."""
    with yamlfiles.LOCK:
        source_key, _, tax, _ = _editable_group(places, name)
        target_key = categories.key(into)
        if target_key not in tax.expenses:
            msg = f"there is no expense group {into!r}"
            raise SettingsError(msg)
        if source_key == target_key:
            msg = "a group is merged into another one"
            raise SettingsError(msg)

        def act() -> int:
            moved = taxonomy.merge_group(conn, source_key, target_key)
            categories.merge_group(places.categories_file, source_key, target_key)
            taxonomy.sync_order(conn, categories.load(places.categories_file))
            return moved

        return _with_copy(conn, places, now, act)


def reorder_group(
    conn: sqlite3.Connection, places: Places, *, name: str, by: int, now: datetime
) -> int:
    """Move editable expense group `name` one place up (`by=-1`) or down (`by=1`) among editable
    expense groups in `categories.yaml` and sync SQLite `sort_order`. Returns its category count."""
    if isinstance(by, bool) or by not in {-1, 1}:
        msg = "a group moves one place up or down"
        raise SettingsError(msg)
    with yamlfiles.LOCK:
        group_key, _, tax, label = _editable_group(places, name)
        editable = [g for g in tax.expenses if g not in categories.SYSTEM_GROUPS]
        pos = editable.index(group_key)
        if not 0 <= pos + by < len(editable):
            where = "first" if by < 0 else "last"
            msg = f"{label(group_key)} is already the {where} group"
            raise SettingsError(msg)

        def act() -> int:
            categories.reorder_group(places.categories_file, group_key, by)
            taxonomy.sync_order(conn, categories.load(places.categories_file))
            return len(tax.expenses[group_key])

        return _with_copy(conn, places, now, act)


def _editable_siblings(tax: categories.Taxonomy, side: str, cat_key: str, name: str) -> list[str]:
    """Editable sibling category keys sharing `cat_key`'s group or side in display order."""
    if side == "expenses":
        found = next((leaves for leaves in tax.expenses.values() if cat_key in leaves), None)
        if found is None:
            msg = f"there is no category {name!r}"
            raise SettingsError(msg)
        return [leaf for leaf in found if leaf not in categories.SYSTEM]
    if side == "income":
        if cat_key not in tax.income:
            msg = f"there is no category {name!r}"
            raise SettingsError(msg)
        return [leaf for leaf in tax.income if leaf not in categories.SYSTEM]
    if cat_key not in tax.transfer:
        msg = f"there is no category {name!r}"
        raise SettingsError(msg)
    return list(tax.transfer)


def reorder_category(  # noqa: PLR0913  # db, places, target identity, step, and clock
    conn: sqlite3.Connection,
    places: Places,
    *,
    name: str,
    side: str,
    by: int,
    now: datetime,
) -> int:
    """Move editable category `name` on `side` one place up (`by=-1`) or down (`by=1`) within its
    group or side in `categories.yaml` and sync SQLite `sort_order`. Returns how many rows carry
    it."""
    if isinstance(by, bool) or by not in {-1, 1}:
        msg = "a category moves one place up or down"
        raise SettingsError(msg)
    if side not in categories.CATEGORY_SIDES:
        msg = "a category belongs to expenses, income or transfers"
        raise SettingsError(msg)
    with yamlfiles.LOCK:
        extras = categories.load(places.categories_file)
        tax = categories.taxonomy(extras)
        label = categories.Labels.of(extras)
        cat_key = categories.key(name)
        if cat_key in categories.SYSTEM:
            msg = f"{label(cat_key)} is built in: it cannot be renamed, moved, merged or removed"
            raise SettingsError(msg)
        editable = _editable_siblings(tax, side, cat_key, name)
        pos = editable.index(cat_key)
        if not 0 <= pos + by < len(editable):
            where = "first" if by < 0 else "last"
            msg = f"{label(cat_key)} is already {where}"
            raise SettingsError(msg)

        def act() -> int:
            categories.reorder_category(places.categories_file, cat_key, side, by)
            taxonomy.sync_order(conn, categories.load(places.categories_file))
            return taxonomy.carried(conn, cat_key)

        return _with_copy(conn, places, now, act)


def listed_people(
    conn: sqlite3.Connection,
    counterparties: Mapping[str, Sequence[re.Pattern[str] | str]] | None = None,
) -> list[ListedPerson]:
    """Every person named in the config or stored in the database, with their counterparty
    patterns and the accounts they own (grouped broker currencies and typed-only accounts)."""
    in_db = {person.name: person for person in query.people(conn)}
    configured = counterparties or {}
    names = list(dict.fromkeys([*configured, *sorted(in_db)]))
    by_owner: dict[str, list[ListedAccount]] = defaultdict(list)
    for row in together.service_rows(conn):
        line = row.line
        by_owner[line.owner].append(
            ListedAccount(line.account, line.source, line.label, row.parts, line.closed)
        )
    typed_rows = conn.execute(
        "SELECT o.name, a.name, a.closed_on FROM accounts a "
        "JOIN owners o ON o.id = a.owner_id "
        "WHERE a.source IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM statement_accounts s WHERE s.account_id = a.id) "
        "ORDER BY o.name, a.name"
    ).fetchall()
    for owner, account_name, closed_on in typed_rows:
        closed = date.fromisoformat(closed_on) if closed_on else None
        by_owner[owner].append(ListedAccount(account_name, None, "", (account_name,), closed))
    listed: list[ListedPerson] = []
    for name in names:
        accounts = sorted(
            by_owner.get(name, ()),
            key=lambda acct: (acct.closed is not None, acct.name, acct.source or ""),
        )
        person = in_db.get(name)
        patterns_of = tuple(
            p.pattern if isinstance(p, re.Pattern) else p for p in configured.get(name, ())
        )
        listed.append(
            ListedPerson(
                name=name,
                patterns=patterns_of,
                accounts=tuple(accounts),
                committed=person.committed if person else 0,
                staged=person.staged if person else 0,
                configured=name in configured,
            )
        )
    return listed


def owner_usage(conn: sqlite3.Connection, name: str) -> tuple[int, int, int]:
    """Return `(committed_statements, staged_statements, accounts_count)` stored for `name`."""
    person = next((item for item in query.people(conn) if item.name == name), None)
    committed = person.committed if person else 0
    staged = person.staged if person else 0
    row = conn.execute(
        "SELECT COUNT(*) FROM accounts a JOIN owners o ON o.id = a.owner_id WHERE o.name = ?",
        (name,),
    ).fetchone()
    accounts = int(row[0]) if row is not None else 0
    return committed, staged, accounts


def listed_logos(conn: sqlite3.Connection) -> list[ListedLogo]:
    """Every non-bill, non-bond instrument held, traded, or already carrying a logo,
    deduplicated by symbol (since logos are keyed by symbol across currencies)."""
    found = conn.execute(
        "SELECT i.symbol, i.name, i.type, i.currency FROM instruments i "
        "WHERE i.type NOT IN ('bill', 'bond', 'option') "
        "AND (EXISTS (SELECT 1 FROM positions p WHERE p.instrument_id = i.id) "
        "OR EXISTS (SELECT 1 FROM trades t WHERE t.instrument_id = i.id) "
        "OR EXISTS (SELECT 1 FROM logos l WHERE l.symbol = i.symbol)) "
        "ORDER BY i.symbol, i.currency"
    ).fetchall()
    grouped: dict[str, tuple[str, str, list[str]]] = {}
    for symbol, name, kind, currency in found:
        if symbol not in grouped:
            grouped[symbol] = (name, _ASSET_BY_TYPE.get(kind, kind), [currency])
        else:
            prev_name, prev_asset, currencies = grouped[symbol]
            currencies.append(currency)
            grouped[symbol] = (prev_name or name, prev_asset, currencies)
    items = [
        ListedLogo(symbol, name, asset, tuple(currencies))
        for symbol, (name, asset, currencies) in grouped.items()
    ]
    return sorted(items, key=lambda item: ((item.name or item.symbol).casefold(), item.symbol))


def listed_booked_accounts(conn: sqlite3.Connection) -> list[BookedAccount]:
    """Every account row in the database by exact `(owner, name)` for `frozen` selection."""
    rows = conn.execute(
        "SELECT o.name, a.name, a.kind, a.currency, a.source, a.closed_on "
        "FROM accounts a JOIN owners o ON o.id = a.owner_id "
        "ORDER BY a.closed_on IS NOT NULL, o.name, a.name"
    ).fetchall()
    return [
        BookedAccount(
            owner=str(owner),
            name=str(name),
            kind=str(kind),
            currency=None if currency is None else str(currency),
            source=None if source is None else str(source),
            label=router.LABELS.get(str(source), str(source)) if source else "",
            closed=date.fromisoformat(str(closed_on)) if closed_on else None,
            always_frozen=source in _ALWAYS_FROZEN_SOURCES,
        )
        for owner, name, kind, currency, source, closed_on in rows
    ]


def listed_account_ids(conn: sqlite3.Connection) -> list[KnownAccountId]:
    """Every distinct non-empty statement `account_number` seen in the database."""
    rows = conn.execute(
        "SELECT DISTINCT f.account_number, o.name, f.source "
        "FROM statement_files f JOIN owners o ON o.id = f.owner_id "
        "WHERE f.account_number <> '' "
        "ORDER BY f.account_number, o.name, f.source"
    ).fetchall()
    return [
        KnownAccountId(
            account_id=str(account_number),
            owner=str(owner),
            source=str(source),
            label=router.LABELS.get(str(source), str(source)),
        )
        for account_number, owner, source in rows
    ]


def listed_instruments(conn: sqlite3.Connection) -> list[KnownInstrument]:
    """Every non-option instrument stored in the database, deduplicated by symbol."""
    rows = conn.execute(
        "SELECT symbol, name, type, currency, price_symbol, maturity "
        "FROM instruments "
        "WHERE type <> 'option' "
        "ORDER BY symbol, currency"
    ).fetchall()
    grouped: dict[str, tuple[str, str, list[str], str | None, date | None]] = {}
    for symbol, name, kind, currency, price_symbol, maturity in rows:
        sym = str(symbol)
        mat = date.fromisoformat(str(maturity)) if maturity else None
        ps = str(price_symbol) if price_symbol else None
        if sym not in grouped:
            grouped[sym] = (str(name), str(kind), [str(currency)], ps, mat)
        else:
            prev_name, prev_kind, currencies, prev_ps, prev_mat = grouped[sym]
            currencies.append(str(currency))
            grouped[sym] = (
                prev_name or str(name),
                prev_kind,
                currencies,
                prev_ps or ps,
                prev_mat or mat,
            )
    items = [
        KnownInstrument(symbol, name, kind, tuple(currencies), price_symbol, maturity)
        for symbol, (name, kind, currencies, price_symbol, maturity) in grouped.items()
    ]
    return sorted(items, key=lambda item: (item.symbol.casefold(), item.symbol))
