"""Fill in categories from `rules.yaml` (step 5 of the flow) and asset tabs from `instruments.yaml`.

Rules are regular expressions matched, case-insensitively, against a transaction's description
and counterparty; the first match wins. Extractors already set the deterministic categories
(Trading, Fees, top-ups...), so rules only apply to rows still without one.

A rule that gives a transfer category (Revolut top-up, Own transfer...) to a row the extractor took
for income or an expense also makes it a transfer, which is never income or an expense: the
answers of `--review` need no `kind`.

Two people share the rules about shops (D14), and each has a file of their own for the rows
that name either of them: what a name means depends on whose account it is read on (my wife's
name on my account is a refund, on hers a move between her own accounts). And no rule makes a
transfer of a row that names the other person: money between the two is income or an expense
of each.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from scrooge import categories, yamlfiles
from scrooge.errors import ConfigError, not_yaml
from scrooge.models import Holding, Kind, OptionContract, SecurityTrade, Transaction

ASSET_TABS = frozenset({"ETFs", "Stocks", "Bonds"})
ASSET_TAB_ORDER: tuple[str, ...] = ("ETFs", "Stocks", "Bonds")
_FLOWS = frozenset({Kind.EXPENSE, Kind.INCOME})

Patterns = Sequence[re.Pattern[str]]  # what recognises a person: names, IBANs


class UnknownInstrumentError(Exception):
    """Security trades or holdings have no asset tab (D12) or bills lack a maturity date:
    the write is blocked until the user maps them."""

    def __init__(
        self,
        message: str = "",
        *,
        tickers: Sequence[str] = (),
        bills: Sequence[str] = (),
    ) -> None:
        self.tickers = tuple(dict.fromkeys(tickers))
        self.bills = tuple(dict.fromkeys(bills))
        if not message:
            parts: list[str] = []
            if self.tickers:
                names = ", ".join(self.tickers)
                parts.append(
                    f"{names}: no asset tab; add it to instruments.yaml (ETFs/Stocks/Bonds)"
                )
            if self.bills:
                names = ", ".join(self.bills)
                parts.append(f"{names}: no maturity date; add 'maturity' to instruments.yaml")
            message = "; ".join(parts) or "unknown instrument"
        super().__init__(message)


class UnknownMaturityError(UnknownInstrumentError):
    """T-bills were traded whose maturity neither the statement nor `instruments.yaml` gives."""

    def __init__(self, bills: Sequence[str]) -> None:
        deduped = tuple(dict.fromkeys(bills))
        names = ", ".join(deduped)
        super().__init__(
            f"{names}: no maturity date; add 'maturity' to instruments.yaml",
            bills=deduped,
        )


@dataclass(frozen=True, slots=True)
class Rule:
    pattern: re.Pattern[str]
    category: str
    kind: Kind | None = None  # overrides the extractor's income/expense guess when set
    account: str = ""  # restricts the rule to one account when set
    direction: str = ""  # "in" or "out": restricts the rule to money received or spent
    # Set by `between_people` on rules giving a transfer category: who the other people are.
    unless: Patterns = ()

    def matches(self, txn: Transaction) -> bool:
        if self.account and self.account != txn.account:
            return False
        if self.direction and self.direction != direction(txn):
            return False
        if self.unless and txn.kind in _FLOWS and names(txn, self.unless):
            return False  # money between two people is not a move between one's own accounts
        # Stripped: statements pad some texts with spaces, and --review saves the name stripped
        # as a whole-text rule, which would otherwise never match the row it was made for.
        return bool(self.pattern.search(f"{txn.description.strip()}\n{txn.counterparty.strip()}"))


@dataclass(frozen=True, slots=True)
class Instrument:
    tab: str = ""  # ETFs | Stocks | Bonds; empty keeps what the statement says
    ticker: str = ""  # name used in the sheet when it differs from the broker's symbol
    maturity: date | None = None  # for bills, when the statement does not give it (Tastytrade)
    price_symbol: str = ""  # where its prices are fetched under another symbol than its own
    unpriced: bool = False  # True: skip market price fetches (delisted / unquoted)


# Characters YAML refuses even inside quotes; JSON leaves them as they are. Some statements hold
# them (a name encoded twice), and one would make the whole rules file unreadable.
_UNREADABLE = re.compile("[\x7f-\x84\x86-\x9f\ufffe\uffff]")


def direction(txn: Transaction) -> str:
    return "in" if txn.amount > 0 else "out"


def quoted(text: str) -> str:
    """`text` as a YAML string: JSON strings are valid YAML, and quote whatever a merchant name
    or a pattern may contain."""
    return _UNREADABLE.sub(
        lambda found: f"\\u{ord(found[0]):04x}", json.dumps(text, ensure_ascii=False)
    )


LONGEST = 200  # characters of a pattern the app writes or tries


def exact_match(counterparty: str) -> str:
    """The pattern that matches `counterparty` as a whole line."""
    return f"(?m)^{re.escape(counterparty)}$"


def append_rule(
    path: Path, counterparty: str, flow: str, category: str, *, first: bool = False
) -> None:
    """Save a reviewed choice as a rule at the end of `path` (created if missing).

    The rule matches `counterparty` as a whole description or counterparty, not as a substring,
    so it covers the rows the user was shown and nothing else. `first` puts it before the
    rules already in the file instead: the first rule to match wins, so that is where a
    choice that corrects one of them belongs. The file is read and written under the lock
    of every writer of rules (`yamlfiles`).
    """
    append_match(path, exact_match(counterparty), flow, category, first=first)


# Between two words of a merchant: what is not a letter (digits, signs, spaces), short of a
# comma or the end of the line.
_BETWEEN = r"(?:[\d_]|[^\w\n,])"


def merchant_match(words: Sequence[str]) -> str:
    """The pattern of a rule for the merchant named by `words` (`query.merchant_words`): a
    line of the text that starts with them, in this order, whatever digits or signs come
    before, between and after them, up to its end or a comma. So it matches the rows the cash
    flow names after that merchant, whatever their shop numbers or addresses."""
    joined = f"{_BETWEEN}+".join(re.escape(word) for word in words)
    return f"(?m)^{_BETWEEN}*{joined}{_BETWEEN}*(?:,.*)?$"


def append_match(path: Path, match: str, flow: str, category: str, *, first: bool = False) -> None:
    """Save the rule `match` -> `category` for money going `flow`, as `append_rule` does."""
    rule = f"  - {{match: {quoted(match)}, category: {quoted(category)}, direction: {flow}}}\n"
    with yamlfiles.LOCK:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if "rules:" not in text:
            text += "rules:\n"
        text = text.rstrip().removesuffix("[]").rstrip() + "\n"
        head, key, rest = text.partition("rules:\n") if first else (text, "", "")
        yamlfiles.write(path, head + key + rule + rest)


def _load(path: Path, key: str) -> object:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        msg = f"{path}: expected a mapping with a top-level '{key}' entry"
        raise ConfigError(msg)
    return data.get(key)


def load_rules(paths: Iterable[Path], known: Collection[str] = categories.ALL) -> tuple[Rule, ...]:
    """Read rules from each existing file, in order: earlier files take precedence.

    `known` is the key of every category a rule may name: the taxonomy plus what
    `categories.yaml` adds. A rule may name one by its key, its English label or its Italian
    name (`categories.key`; the Italian can go once `scrooge migrate-files` has been out for a
    release or two); the rule keeps its key.
    """
    rules: list[Rule] = []
    for path in paths:
        for where, entry in _entries(path):
            rules.append(_rule(entry, where, known))
    return tuple(rules)


def problems(paths: Iterable[Path], known: Collection[str] = categories.ALL) -> list[str]:
    """What `load_rules` would refuse in each existing file, every rule of it, not only the
    first: a file that cannot be read at all is one problem."""
    found: list[str] = []
    for path in paths:
        try:
            entries = _entries(path)
        except ConfigError as exc:
            found.append(str(exc))
            continue
        except yaml.YAMLError as exc:
            found.append(not_yaml(path, exc))
            continue
        for where, entry in entries:
            try:
                _rule(entry, where, known)
            except ConfigError as exc:
                found.append(str(exc))
    return found


def has_legacy_leaf(paths: Iterable[Path], known: Collection[str]) -> bool:
    """Whether any rule in `paths` names a retired/renamed default leaf whose replacement is in
    `known`."""
    for path in paths:
        try:
            entries = _entries(path)
        except (ConfigError, yaml.YAMLError):
            continue
        for _, entry in entries:
            if not isinstance(entry, dict) or "category" not in entry:
                continue
            raw = str(entry["category"])
            if categories.leaf_key(raw, known) != categories.key(raw):
                return True
    return False


def _entries(path: Path) -> list[tuple[str, object]]:
    """Each rule of the file, named as messages name it; none when the file is not there."""
    if not path.exists():
        return []
    entries = _load(path, "rules") or []
    if not isinstance(entries, list):
        msg = f"{path}: expected a top-level 'rules' list"
        raise ConfigError(msg)
    return [(f"{path} rule {n}", entry) for n, entry in enumerate(entries, start=1)]


def _rule(entry: object, where: str, known: Collection[str]) -> Rule:
    if not isinstance(entry, dict) or not {"match", "category"} <= entry.keys():
        msg = f"{where}: needs 'match' and 'category'"
        raise ConfigError(msg)
    category = categories.key(str(entry["category"]))
    if category not in known:
        msg = f"{where}: unknown category {str(entry['category'])!r}"
        raise ConfigError(msg)
    try:
        pattern = re.compile(str(entry["match"]), re.IGNORECASE)
        kind = Kind(entry["kind"]) if "kind" in entry else None
    except (re.error, ValueError) as exc:
        msg = f"{where}: {exc}"
        raise ConfigError(msg) from None
    flow = str(entry.get("direction", ""))
    if flow not in {"", "in", "out"}:
        msg = f"{where}: direction must be 'in' or 'out', not {flow!r}"
        raise ConfigError(msg)
    return Rule(pattern, category, kind, str(entry.get("account", "")), flow)


def _parse_unpriced(raw: object, where: str, price_symbol: str) -> bool:
    if not isinstance(raw, bool):
        msg = f"{where}: unpriced must be true or false"
        raise ConfigError(msg)
    if raw and price_symbol:
        msg = f"{where}: cannot set both unpriced and price_symbol"
        raise ConfigError(msg)
    return raw


def _load_instrument(path: Path, symbol: object, entry: object) -> Instrument:
    if entry is not None and not isinstance(entry, dict):
        msg = f"{path}: {symbol}: expected a mapping of instrument fields"
        raise ConfigError(msg)
    fields = entry or {}
    tab = str(fields.get("tab", ""))
    if tab and tab not in ASSET_TABS:
        msg = f"{path}: {symbol}: unknown tab {tab!r}"
        raise ConfigError(msg)
    maturity = fields.get("maturity")
    if maturity is not None and (isinstance(maturity, datetime) or not isinstance(maturity, date)):
        msg = f"{path}: {symbol}: maturity must be a date like 2026-12-24"
        raise ConfigError(msg)
    price_symbol = str(fields.get("price_symbol", ""))
    unpriced = _parse_unpriced(
        fields.get("unpriced", False), f"{path}: {symbol}", price_symbol.strip()
    )
    return Instrument(tab, str(fields.get("ticker", "")), maturity, price_symbol, unpriced)


def load_instruments(path: Path) -> dict[str, Instrument]:
    if not path.exists():
        return {}
    entries = _load(path, "instruments") or {}
    if not isinstance(entries, dict):
        msg = f"{path}: expected a top-level 'instruments' dict"
        raise ConfigError(msg)
    return {str(symbol): _load_instrument(path, symbol, entry) for symbol, entry in entries.items()}


def unpriced_symbols(instruments: Mapping[str, Instrument]) -> frozenset[str]:
    """Symbols opted out of market price fetches (`unpriced: true`), including renamed display
    tickers unless those tickers have an entry of their own."""
    skipped: set[str] = set()
    for symbol, item in instruments.items():
        if not item.unpriced:
            continue
        skipped.add(symbol)
        if item.ticker and item.ticker not in instruments:
            skipped.add(item.ticker)
    return frozenset(skipped)


def _has_control(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def normalize_instrument_symbol(raw: object, *, where: str = "symbol") -> str:
    """Validate and trim an instrument symbol/ISIN/CUSIP key for `instruments.yaml`."""
    if not isinstance(raw, str) or not raw.strip() or _has_control(raw):
        msg = f"{where}: symbol must be non-empty single-line text"
        raise ConfigError(msg)
    return raw.strip()


def _parse_maturity(raw: object, symbol: str) -> date | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        msg = f"{symbol}: maturity must be a date like 2026-12-24"
        raise ConfigError(msg)
    if isinstance(raw, date):
        return raw
    if not isinstance(raw, str):
        msg = f"{symbol}: maturity must be a date like 2026-12-24"
        raise ConfigError(msg)
    cleaned = raw.strip()
    if not cleaned:
        return None
    if len(cleaned) != 10 or cleaned[4] != "-" or cleaned[7] != "-":
        msg = f"{symbol}: maturity must be a date like 2026-12-24"
        raise ConfigError(msg)
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        msg = f"{symbol}: maturity must be a date like 2026-12-24"
        raise ConfigError(msg) from None


def _parse_tab(raw: object, symbol: str) -> str:
    tab_text = "" if raw is None else raw
    if not isinstance(tab_text, str):
        msg = f"{symbol}: tab must be one of ETFs, Stocks or Bonds"
        raise ConfigError(msg)
    cleaned_tab = tab_text.strip()
    if cleaned_tab and cleaned_tab not in ASSET_TABS:
        msg = f"{symbol}: unknown tab {cleaned_tab!r}"
        raise ConfigError(msg)
    return cleaned_tab


def _parse_price_symbol(raw: object, symbol: str) -> str:
    price_text = "" if raw is None else raw
    if not isinstance(price_text, str) or _has_control(price_text):
        msg = f"{symbol}: price_symbol must be a single Yahoo Finance symbol"
        raise ConfigError(msg)
    cleaned_price = price_text.strip()
    if any(ch.isspace() for ch in cleaned_price):
        msg = f"{symbol}: price_symbol cannot contain spaces"
        raise ConfigError(msg)
    return cleaned_price


def normalize_instrument(  # noqa: PLR0913  # one keyword argument per instrument field
    symbol: str,
    *,
    tab: object = "",
    ticker: object = "",
    maturity: object = None,
    price_symbol: object = "",
    unpriced: object = False,
) -> Instrument:
    """Validate and normalize one `instruments.yaml` entry."""
    cleaned_tab = _parse_tab(tab, symbol)
    ticker_text = "" if ticker is None else ticker
    if not isinstance(ticker_text, str) or _has_control(ticker_text):
        msg = f"{symbol}: ticker must be single-line text"
        raise ConfigError(msg)
    cleaned_ticker = ticker_text.strip()
    cleaned_price = _parse_price_symbol(price_symbol, symbol)
    parsed_maturity = _parse_maturity(maturity, symbol)
    parsed_unpriced = _parse_unpriced(unpriced, symbol, cleaned_price)
    if not (cleaned_tab or cleaned_ticker or cleaned_price or parsed_maturity or parsed_unpriced):
        msg = f"{symbol}: set at least one of tab, ticker, maturity, price_symbol or unpriced"
        raise ConfigError(msg)
    return Instrument(cleaned_tab, cleaned_ticker, parsed_maturity, cleaned_price, parsed_unpriced)


def read_instruments(path: Path) -> dict[str, Instrument]:
    """Read and parse `instruments.yaml` under `yamlfiles.LOCK`."""
    with yamlfiles.LOCK:
        try:
            return load_instruments(path)
        except yaml.YAMLError as exc:
            raise ConfigError(not_yaml(path, exc)) from None


def _instrument_fields(item: Instrument) -> dict[str, object]:
    fields: dict[str, object] = {}
    if item.tab:
        fields["tab"] = item.tab
    if item.ticker:
        fields["ticker"] = item.ticker
    if item.maturity is not None:
        fields["maturity"] = item.maturity
    if item.price_symbol:
        fields["price_symbol"] = item.price_symbol
    if item.unpriced:
        fields["unpriced"] = True
    return fields


def _node_content_end(node: Node) -> int:
    if isinstance(node, MappingNode) and not node.flow_style and node.value:
        return _node_content_end(node.value[-1][1])
    if isinstance(node, SequenceNode) and not node.flow_style and node.value:
        return _node_content_end(node.value[-1])
    return int(node.end_mark.index)


def _line_end(text: str, index: int) -> int:
    if index > 0 and text[index - 1] == "\n":
        return index
    newline = text.find("\n", index)
    return len(text) if newline == -1 else newline + 1


def _splice_instruments(text: str, rendered: str, path: Path) -> str:
    try:
        root: Node | None = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        raise ConfigError(not_yaml(path, exc)) from None
    if root is None:
        if not text:
            return rendered
        return text + ("" if text.endswith("\n") else "\n") + rendered
    if not isinstance(root, MappingNode):
        msg = f"{path}: expected a mapping with a top-level 'instruments' entry"
        raise ConfigError(msg)
    if root.flow_style:
        msg = f"{path}: flow-style top-level mapping cannot be edited automatically"
        raise ConfigError(msg)
    matches = [
        (key_node, val_node)
        for key_node, val_node in root.value
        if isinstance(key_node, ScalarNode) and key_node.value == "instruments"
    ]
    if not matches:
        sep = "" if text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
        return f"{text}{sep}{rendered}"
    if len(matches) > 1:
        msg = f"{path}: duplicate top-level key 'instruments'"
        raise ConfigError(msg)
    key_node, val_node = matches[0]
    line_start = text.rfind("\n", 0, int(key_node.start_mark.index)) + 1
    prefix = text[line_start : int(key_node.start_mark.index)]
    if prefix and prefix.strip():
        msg = f"{path}: cannot replace inline key 'instruments'"
        raise ConfigError(msg)
    end = _line_end(text, max(int(key_node.end_mark.index), _node_content_end(val_node)))
    if prefix:
        rendered = "".join(f"{prefix}{line}" for line in rendered.splitlines(keepends=True))
    return text[:line_start] + rendered + text[end:]


def _verify_instruments_roundtrip(path: Path, expected: Mapping[str, Instrument]) -> None:
    if load_instruments(path) != expected:
        msg = f"{path}: refusing to update instruments: round-trip check failed"
        raise ConfigError(msg)


def _write_instruments(path: Path, entries: Mapping[str, Instrument]) -> dict[str, Instrument]:
    """Atomically write `entries` into `path` while preserving header comments and validating
    round-trip loading. Caller holds `yamlfiles.LOCK`."""
    before = yamlfiles.snapshot(path)
    serialized = {symbol: _instrument_fields(item) for symbol, item in entries.items()}
    rendered = yaml.safe_dump({"instruments": serialized}, sort_keys=False, allow_unicode=True)
    if before is None:
        if not path.parent.is_dir():
            msg = f"{path}: parent folder does not exist"
            raise ConfigError(msg)
        new_text = rendered
    else:
        try:
            text = before.decode("utf-8")
        except UnicodeDecodeError as exc:
            msg = f"{path}: {exc}"
            raise ConfigError(msg) from None
        new_text = _splice_instruments(text, rendered, path)

    expected = dict(entries)
    try:
        yamlfiles.write(path, new_text)
        _verify_instruments_roundtrip(path, expected)
    except BaseException:
        yamlfiles.put_back({path: before})
        raise
    return expected


def upsert_instrument(
    path: Path,
    symbol: str,
    instrument: Instrument,
    *,
    previous_symbol: str | None = None,
) -> dict[str, Instrument]:
    """Atomically add or update one entry in `instruments.yaml` under `yamlfiles.LOCK`."""
    cleaned = normalize_instrument_symbol(symbol, where="symbol")
    validated = normalize_instrument(
        cleaned,
        tab=instrument.tab,
        ticker=instrument.ticker,
        maturity=instrument.maturity,
        price_symbol=instrument.price_symbol,
        unpriced=instrument.unpriced,
    )
    prev = (
        None
        if previous_symbol is None
        else normalize_instrument_symbol(previous_symbol, where="previous_symbol")
    )
    with yamlfiles.LOCK:
        current = read_instruments(path)
        if prev is None:
            if cleaned in current:
                msg = f"{cleaned} is already listed in {path.name}"
                raise ConfigError(msg)
            updated = {**current, cleaned: validated}
        else:
            if prev not in current:
                msg = f"{prev} is not listed in {path.name}"
                raise ConfigError(msg)
            if cleaned != prev and cleaned in current:
                msg = f"{cleaned} is already listed in {path.name}"
                raise ConfigError(msg)
            updated = {
                (cleaned if key == prev else key): (validated if key == prev else value)
                for key, value in current.items()
            }
        return _write_instruments(path, updated)


def parse_maturity(raw: object, symbol: str) -> date:
    """Validate a required `YYYY-MM-DD` maturity date for `symbol`."""
    parsed = _parse_maturity(raw, symbol)
    if parsed is None:
        msg = f"{symbol}: maturity must be a date like 2026-12-24"
        raise ConfigError(msg)
    return parsed


def merge_instruments(
    path: Path,
    tabs: Mapping[str, str] | None = None,
    maturities: Mapping[str, date | str] | None = None,
) -> dict[str, Instrument]:
    """Atomically merge asset tabs and/or T-bill maturities into `instruments.yaml` under
    `yamlfiles.LOCK`, preserving existing fields and file comments."""
    cleaned_tabs: dict[str, str] = {}
    for raw_symbol, raw_tab in (tabs or {}).items():
        symbol = normalize_instrument_symbol(raw_symbol, where="symbol")
        cleaned_tab = raw_tab.strip()
        if cleaned_tab not in ASSET_TABS:
            msg = f"{symbol}: tab must be one of ETFs, Stocks or Bonds"
            raise ConfigError(msg)
        cleaned_tabs[symbol] = cleaned_tab

    cleaned_maturities: dict[str, date] = {}
    for raw_symbol, raw_maturity in (maturities or {}).items():
        symbol = normalize_instrument_symbol(raw_symbol, where="symbol")
        cleaned_maturities[symbol] = parse_maturity(raw_maturity, symbol)

    if not cleaned_tabs and not cleaned_maturities:
        msg = "no instrument tabs or maturities to save"
        raise ConfigError(msg)

    with yamlfiles.LOCK:
        current = read_instruments(path)
        updated = dict(current)
        for symbol in dict.fromkeys((*cleaned_tabs, *cleaned_maturities)):
            existing = updated.get(symbol, Instrument())
            updated[symbol] = normalize_instrument(
                symbol,
                tab=cleaned_tabs.get(symbol, existing.tab),
                ticker=existing.ticker,
                maturity=cleaned_maturities.get(symbol, existing.maturity),
                price_symbol=existing.price_symbol,
                unpriced=existing.unpriced,
            )
        return _write_instruments(path, updated)


def remove_instrument(path: Path, symbol: str) -> dict[str, Instrument]:
    """Atomically remove one entry from `instruments.yaml` under `yamlfiles.LOCK`."""
    cleaned = normalize_instrument_symbol(symbol, where="symbol")
    with yamlfiles.LOCK:
        current = read_instruments(path)
        if cleaned not in current:
            msg = f"{cleaned} is not listed in {path.name}"
            raise ConfigError(msg)
        remaining = {key: value for key, value in current.items() if key != cleaned}
        return _write_instruments(path, remaining)


def add_maturities(path: Path, found: Mapping[str, date]) -> None:
    """Write when each bill of `found` matures into `path` (`instruments.yaml`, created if
    missing): one line each, first under `instruments:`, the rest of the file as it was."""
    with yamlfiles.LOCK:
        text = path.read_text(encoding="utf-8") if path.exists() else "instruments:\n"
        lines = text.splitlines(keepends=True)
        heads = [
            n
            for n, line in enumerate(lines)
            if line.rstrip() in ("instruments:", "instruments: {}")
        ]
        if not heads:
            msg = f"{path}: no line 'instruments:' to write the maturities under"
            raise ConfigError(msg)
        listed = sorted(set(found) & set(load_instruments(path))) if path.exists() else []
        if listed:
            msg = f"{path}: {', '.join(listed)} listed without a maturity; add it there"
            raise ConfigError(msg)
        head = heads[0]
        if lines[head].rstrip() == "instruments: {}":
            lines[head] = "instruments:\n"
        entries = (line for line in lines[head + 1 :] if line.strip() and line[0] in " \t")
        first = next((line for line in entries if not line.lstrip().startswith("#")), "  ")
        indent = first[: len(first) - len(first.lstrip())]
        added = [
            f"{indent}{bill}: {{maturity: {day.isoformat()}}}\n" for bill, day in found.items()
        ]
        at = head + 1
        yamlfiles.write(path, "".join([*lines[:at], *added, *lines[at:]]))


PERSONAL = "rules.{owner}.yaml"  # one person's own rules, next to the first rules file


def personal_file(rules_file: Path, owner: str) -> Path:
    """Where the rules of `owner` alone are kept: tried before the rules both people share."""
    return rules_file.with_name(PERSONAL.format(owner=owner.lower()))


def between_people(
    rules: Iterable[Rule],
    others: Patterns,
    transfers: Collection[str] = categories.TRANSFERS,
) -> tuple[Rule, ...]:
    """The rules as they apply to one person's statements when `others` recognise the rest.

    Those giving a transfer category no longer match a row naming one of the others (D14).
    """
    return tuple(
        replace(rule, unless=others) if rule.category in transfers else rule for rule in rules
    )


def names(txn: Transaction, people: Patterns) -> bool:
    """Whether the text of `txn` holds one of the names or IBANs of `people`."""
    text = f"{txn.description}\n{txn.counterparty}"
    return any(pattern.search(text) for pattern in people)


def classify(
    transactions: Iterable[Transaction],
    rules: Sequence[Rule],
    transfers: Collection[str] = categories.TRANSFERS,
    known: Collection[str] | None = None,
) -> tuple[Transaction, ...]:
    """Give every uncategorized transaction the category of the first rule that matches it.

    When `known` is given, an extractor-assigned category that the setup removed or renamed is
    cleared first so the user's rules (or review) can categorize the row instead.
    """
    return tuple(_classify(txn, rules, transfers, known) for txn in transactions)


def _classify(
    txn: Transaction,
    rules: Sequence[Rule],
    transfers: Collection[str],
    known: Collection[str] | None,
) -> Transaction:
    if txn.kind is Kind.INTERNAL:
        return txn
    if txn.category and (known is None or txn.category in known):
        return txn
    if txn.category:
        txn = replace(txn, category="")
    for rule in rules:
        if rule.matches(txn):
            return replace(
                txn, category=rule.category, kind=rule.kind or _kind(txn, rule, transfers)
            )
    return txn


def _kind(txn: Transaction, rule: Rule, transfers: Collection[str]) -> Kind:
    """The extractor's kind, unless the category says its income or expense is a transfer."""
    if rule.category in transfers and txn.kind in _FLOWS:
        return Kind.TRANSFER
    return txn.kind


def unmatched(transactions: Iterable[Transaction], category: str) -> tuple[Transaction, ...]:
    """Give `category` to every expense and income that no rule matched.

    Only those: a row an extractor leaves without a category on purpose (a deposit at a
    broker, money between accounts) is of another kind, and still goes to review (D9).
    """
    return tuple(
        replace(t, category=category) if not t.category and t.kind in _FLOWS else t
        for t in transactions
    )


def uncategorized(transactions: Iterable[Transaction]) -> tuple[Transaction, ...]:
    """Rows still needing the user's decision; they block the write."""
    return tuple(t for t in transactions if not t.category and t.kind is not Kind.INTERNAL)


def _check_option_tab(ticker: str, tab: str, option: OptionContract | None) -> None:
    if option is not None and tab != "Options":
        msg = f"{ticker}: option contract cannot be mapped to tab {tab!r}"
        raise ConfigError(msg)
    if option is None and tab == "Options":
        msg = f"{ticker}: tab 'Options' requires option contract metadata"
        raise ConfigError(msg)


def resolve_holding(holding: Holding, instruments: Mapping[str, Instrument]) -> Holding:
    """Apply `instruments.yaml` to a holding; one left without a tab is an error."""
    override = instruments.get(holding.ticker, Instrument())
    tab = override.tab or holding.asset_tab
    if not tab:
        raise UnknownInstrumentError(tickers=(holding.ticker,))
    _check_option_tab(holding.ticker, tab, holding.option)
    return replace(holding, asset_tab=tab, ticker=override.ticker or holding.ticker)


def resolve_instruments(
    transactions: Iterable[Transaction], instruments: dict[str, Instrument]
) -> tuple[Transaction, ...]:
    """Apply `instruments.yaml` to security trades; trades left without a tab and bills left
    without a maturity are all collected and named at once."""
    resolved: list[Transaction] = []
    missing_tabs: list[str] = []
    undated: list[str] = []
    for txn in transactions:
        if isinstance(txn, SecurityTrade):
            override = instruments.get(txn.ticker, Instrument())
            tab = override.tab or txn.asset_tab
            if not tab:
                if txn.ticker not in missing_tabs:
                    missing_tabs.append(txn.ticker)
                continue
            _check_option_tab(txn.ticker, tab, txn.option)
            maturity = txn.maturity or override.maturity
            if tab == "Bonds" and maturity is None and txn.ticker not in undated:
                undated.append(txn.ticker)
            ticker = override.ticker or txn.ticker
            resolved.append(replace(txn, asset_tab=tab, ticker=ticker, maturity=maturity))
        else:
            resolved.append(txn)
    if missing_tabs:
        raise UnknownInstrumentError(tickers=missing_tabs, bills=undated)
    if undated:
        raise UnknownMaturityError(undated)
    return tuple(resolved)
