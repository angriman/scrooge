"""Read and atomically update sections of `scrooge.yaml`.

The config file remains the user's: unrelated sections, comments, blank lines, and key ordering
are preserved. Every edit holds `yamlfiles.LOCK` from snapshot through round-trip validation and
atomic replacement (`yamlfiles.write`), rolling back with `yamlfiles.put_back` if anything fails.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from scrooge import benchmark, categories, classification, networth, yamlfiles
from scrooge.errors import ConfigError

CurrencyDisplay = Literal["symbol", "code"]
CURRENCY_DISPLAYS: tuple[CurrencyDisplay, ...] = ("symbol", "code")

AssetPalette = Literal[
    "classic",
    "botanical",
    "nordic",
    "mineral",
    "colorblind",
    "quiet",
]
ASSET_PALETTES: tuple[AssetPalette, ...] = (
    "classic",
    "botanical",
    "nordic",
    "mineral",
    "colorblind",
    "quiet",
)
DEFAULT_ASSET_PALETTE: AssetPalette = "classic"
DEFAULT_ASSET_COLOR_SLOTS: dict[str, int] = {
    "Cash": 1,
    "Bills": 2,
    "Pillar 3a": 3,
    "Pillar 2": 4,
    "ETFs": 5,
    "Funds": 6,
    "Stocks": 7,
    "Options": 8,
}
_ASSET_PALETTE_MAP: dict[str, AssetPalette] = {name: name for name in ASSET_PALETTES}

_UI_KEYS = frozenset(
    {
        "currency_display",
        "top_bar_selectors",
        "cashflow_salary_metrics",
        "securities_show_options",
        "investments_compare",
        "asset_palette",
        "asset_colors",
        "onboarding_completed",
    }
)


class UnsetType:
    """Sentinel distinguishing an omitted field in a partial update from an explicit value."""


UNSET = UnsetType()


@dataclass(frozen=True, slots=True)
class UIPreferences:
    """Shared UI display preferences stored under `ui` in `scrooge.yaml`."""

    currency_display: CurrencyDisplay = "symbol"
    top_bar_selectors: bool = False
    cashflow_salary_metrics: bool = True
    securities_show_options: bool = True
    investments_compare: tuple[str, ...] = ()
    asset_palette: AssetPalette = DEFAULT_ASSET_PALETTE
    asset_colors: tuple[tuple[str, int], ...] = ()
    onboarding_completed: bool = False

    def to_yaml(self) -> dict[str, object]:
        """Serialize preferences into a plain mapping suitable for `yaml.safe_dump`."""
        data: dict[str, object] = {
            "currency_display": self.currency_display,
            "top_bar_selectors": self.top_bar_selectors,
            "cashflow_salary_metrics": self.cashflow_salary_metrics,
            "securities_show_options": self.securities_show_options,
        }
        if self.investments_compare:
            data["investments_compare"] = list(self.investments_compare)
        if self.asset_palette != DEFAULT_ASSET_PALETTE:
            data["asset_palette"] = self.asset_palette
        if self.asset_colors:
            data["asset_colors"] = dict(self.asset_colors)
        if self.onboarding_completed:
            data["onboarding_completed"] = True
        return data


def normalize_asset_palette(raw: object, *, where: str) -> AssetPalette:
    """Validate an asset colour palette preset name."""
    if isinstance(raw, str) and raw in _ASSET_PALETTE_MAP:
        return _ASSET_PALETTE_MAP[raw]
    allowed = ", ".join(ASSET_PALETTES)
    msg = f"{where}: expected one of {allowed}, not {raw!r}"
    raise ConfigError(msg)


def normalize_asset_colors(
    raw: object,
    *,
    where: str,
) -> tuple[tuple[str, int], ...]:
    """Validate per-asset swatch slot overrides (`1`-`8` of the active palette).

    Entries matching an asset's default slot are dropped so `scrooge.yaml` only stores
    overrides; the result is ordered canonically by `DEFAULT_ASSET_COLOR_SLOTS`.
    """
    if not isinstance(raw, Mapping):
        msg = f"{where}: expected a mapping of asset type to swatch number (1-8)"
        raise ConfigError(msg)
    cleaned: dict[str, int] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or key not in DEFAULT_ASSET_COLOR_SLOTS:
            allowed = ", ".join(DEFAULT_ASSET_COLOR_SLOTS)
            msg = f"{where}: unknown asset type {key!r} (allowed: {allowed})"
            raise ConfigError(msg)
        if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 8):
            msg = f"{where}: {key}: expected swatch number 1-8, not {value!r}"
            raise ConfigError(msg)
        if value != DEFAULT_ASSET_COLOR_SLOTS[key]:
            cleaned[key] = value
    return tuple((name, cleaned[name]) for name in DEFAULT_ASSET_COLOR_SLOTS if name in cleaned)


def normalize_compare_tickers(
    raw: object,
    *,
    where: str,
) -> tuple[str, ...]:
    """Validate and normalize `investments_compare` entries.

    Built-in preset keys (`benchmark.PRESET_BY_KEY`) are lowercased; custom ticker symbols are
    uppercased; duplicates are removed while preserving order.
    """
    if not isinstance(raw, list | tuple):
        msg = f"{where}: expected a list of benchmark keys or ticker symbols"
        raise ConfigError(msg)
    normalized: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            msg = f"{where}: each entry must be a non-empty benchmark key or ticker symbol"
            raise ConfigError(msg)
        cleaned = item.strip()
        lower = cleaned.lower()
        normalized.append(lower if lower in benchmark.PRESET_BY_KEY else cleaned.upper())
    return tuple(dict.fromkeys(normalized))


def parse_ui(config: Mapping[str, object], path: Path) -> UIPreferences:
    """Parse and validate the optional `ui` section of `scrooge.yaml`."""
    raw = config.get("ui")
    if raw is None:
        return UIPreferences()
    if not isinstance(raw, Mapping):
        msg = f"{path}: 'ui' must be a mapping"
        raise ConfigError(msg)
    unknown = sorted(str(key) for key in raw if key not in _UI_KEYS)
    if unknown:
        allowed = ", ".join(sorted(_UI_KEYS))
        msg = f"{path}: 'ui' has unknown key(s) {', '.join(unknown)} (allowed: {allowed})"
        raise ConfigError(msg)
    display = _parse_currency_display(raw.get("currency_display", "symbol"), path)
    top_bar = _parse_bool(raw.get("top_bar_selectors", False), "top_bar_selectors", path)
    salary = _parse_bool(
        raw.get("cashflow_salary_metrics", True),
        "cashflow_salary_metrics",
        path,
    )
    options = _parse_bool(
        raw.get("securities_show_options", True),
        "securities_show_options",
        path,
    )
    compare = normalize_compare_tickers(
        raw.get("investments_compare", []),
        where=f"{path}: ui: investments_compare",
    )
    palette = normalize_asset_palette(
        raw.get("asset_palette", DEFAULT_ASSET_PALETTE),
        where=f"{path}: ui: asset_palette",
    )
    colors = normalize_asset_colors(
        raw.get("asset_colors", {}),
        where=f"{path}: ui: asset_colors",
    )
    onboarding_completed = _parse_bool(
        raw.get("onboarding_completed", False),
        "onboarding_completed",
        path,
    )
    return UIPreferences(
        currency_display=display,
        top_bar_selectors=top_bar,
        cashflow_salary_metrics=salary,
        securities_show_options=options,
        investments_compare=compare,
        asset_palette=palette,
        asset_colors=colors,
        onboarding_completed=onboarding_completed,
    )


def _parse_currency_display(raw: object, path: Path) -> CurrencyDisplay:
    if raw == "symbol":
        return "symbol"
    if raw == "code":
        return "code"
    msg = f"{path}: ui: currency_display: expected 'symbol' or 'code', not {raw!r}"
    raise ConfigError(msg)


def _parse_section_bool(raw: object, section: str, field: str, path: Path) -> bool:
    if not isinstance(raw, bool):
        msg = f"{path}: {section}: {field}: expected true or false, not {raw!r}"
        raise ConfigError(msg)
    return raw


def _parse_bool(raw: object, field: str, path: Path) -> bool:
    return _parse_section_bool(raw, "ui", field, path)


def _load_yaml(text: str, path: Path) -> dict[str, object]:
    try:
        loaded: object = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        msg = f"{path}: {exc}"
        raise ConfigError(msg) from None
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        msg = f"{path}: expected a YAML mapping"
        raise ConfigError(msg)
    return loaded


def _compose(text: str, path: Path) -> Node | None:
    try:
        root: Node | None = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as exc:
        msg = f"{path}: {exc}"
        raise ConfigError(msg) from None
    return root


def _content_end(node: Node) -> int:
    """Index right after the last token of `node`, without trailing comments PyYAML attaches to
    block collections."""
    if isinstance(node, MappingNode) and not node.flow_style and node.value:
        return _content_end(node.value[-1][1])
    if isinstance(node, SequenceNode) and not node.flow_style and node.value:
        return _content_end(node.value[-1])
    return int(node.end_mark.index)


def _line_end(text: str, index: int) -> int:
    """End of the line containing `index`, including its newline when present."""
    if index > 0 and text[index - 1] == "\n":
        return index
    newline = text.find("\n", index)
    return len(text) if newline == -1 else newline + 1


def _append_section(text: str, rendered: str) -> str:
    if not text:
        return rendered
    if text.endswith("\n\n"):
        return text + rendered
    if text.endswith("\n"):
        return f"{text}\n{rendered}" if text.strip() else text + rendered
    return f"{text}\n\n{rendered}"


def _find_section(
    text: str, root: Node | None, key: str, path: Path, *, action: str
) -> tuple[int, int, str] | None:
    """Return `(line_start, end, indent_prefix)` for top-level `key`, or `None` when absent."""
    if root is None:
        return None
    if not isinstance(root, MappingNode):
        msg = f"{path}: expected a YAML mapping"
        raise ConfigError(msg)
    if root.flow_style:
        msg = f"{path}: flow-style top-level mapping cannot be edited automatically"
        raise ConfigError(msg)
    matches = [
        (key_node, val_node)
        for key_node, val_node in root.value
        if isinstance(key_node, ScalarNode) and key_node.value == key
    ]
    if not matches:
        return None
    if len(matches) > 1:
        msg = f"{path}: duplicate top-level key {key!r}"
        raise ConfigError(msg)
    key_node, val_node = matches[0]
    line_start = text.rfind("\n", 0, int(key_node.start_mark.index)) + 1
    prefix = text[line_start : int(key_node.start_mark.index)]
    if prefix and prefix.strip():
        msg = f"{path}: cannot {action} inline key {key!r}"
        raise ConfigError(msg)
    end = _line_end(text, max(int(key_node.end_mark.index), _content_end(val_node)))
    return line_start, end, prefix


def _splice_section(text: str, root: Node | None, key: str, rendered: str, path: Path) -> str:
    found = _find_section(text, root, key, path, action="replace")
    if found is None:
        return _append_section(text, rendered)
    line_start, end, prefix = found
    if prefix:
        rendered = "".join(f"{prefix}{line}" for line in rendered.splitlines(keepends=True))
    return text[:line_start] + rendered + text[end:]


def _delete_section(text: str, root: Node | None, key: str, path: Path) -> str:
    found = _find_section(text, root, key, path, action="remove")
    if found is None:
        return text
    line_start, end, _ = found
    return text[:line_start] + text[end:]


def _read_config_text(path: Path) -> tuple[bytes, str]:
    before = yamlfiles.snapshot(path)
    if before is None:
        msg = f"{path}: no such config file"
        raise ConfigError(msg)
    try:
        text = before.decode("utf-8")
    except UnicodeDecodeError as exc:
        msg = f"{path}: {exc}"
        raise ConfigError(msg) from None
    return before, text


def update_sections(
    path: Path,
    updates: Mapping[str, object] | None = None,
    *,
    removals: Sequence[str] = (),
    validate: Callable[[dict[str, object]], None] | None = None,
) -> dict[str, object]:
    """Atomically replace/append `updates` and delete `removals` among top-level keys of `path`
    while preserving all other sections and comments. Holds `yamlfiles.LOCK` throughout."""
    to_update = dict(updates or {})
    to_remove = tuple(dict.fromkeys(removals))
    overlap = sorted(set(to_update) & set(to_remove))
    if overlap:
        msg = f"{path}: cannot both update and remove {', '.join(overlap)}"
        raise ConfigError(msg)
    with yamlfiles.LOCK:
        before, text = _read_config_text(path)
        old_data = _load_yaml(text, path)
        new_text = text
        for key in to_remove:
            new_text = _delete_section(new_text, _compose(new_text, path), key, path)
        for key, value in to_update.items():
            rendered = yaml.safe_dump({key: value}, sort_keys=False, allow_unicode=True)
            new_text = _splice_section(new_text, _compose(new_text, path), key, rendered, path)

        new_data = _load_yaml(new_text, path)
        touched = set(to_update) | set(to_remove)
        expected_others = {k: v for k, v in old_data.items() if k not in touched}
        actual_others = {k: v for k, v in new_data.items() if k not in touched}
        updated_ok = all(key in new_data and new_data[key] == val for key, val in to_update.items())
        removed_ok = all(key not in new_data for key in to_remove)
        if actual_others != expected_others or not updated_ok or not removed_ok:
            keys = ", ".join(repr(k) for k in (*to_update, *to_remove))
            msg = f"{path}: refusing to update {keys}: round-trip check failed"
            raise ConfigError(msg)
        if validate is not None:
            validate(new_data)

        try:
            yamlfiles.write(path, new_text)
        except BaseException:
            yamlfiles.put_back({path: before})
            raise
        return new_data


def update_section(
    path: Path,
    key: str,
    value: object,
    *,
    validate: Callable[[dict[str, object]], None] | None = None,
) -> dict[str, object]:
    """Atomically replace (or append) top-level `key` in `path` while preserving all other
    sections and comments. Holds `yamlfiles.LOCK` throughout."""
    return update_sections(path, {key: value}, validate=validate)


def remove_section(
    path: Path,
    key: str,
    *,
    validate: Callable[[dict[str, object]], None] | None = None,
) -> dict[str, object]:
    """Atomically delete top-level `key` from `path` (no-op if absent) while preserving all
    other sections and comments. Holds `yamlfiles.LOCK` throughout."""
    return update_sections(path, removals=(key,), validate=validate)


@dataclass(frozen=True, slots=True)
class UIUpdate:
    """Partial update to `UIPreferences`; omitted fields stay unchanged."""

    currency_display: CurrencyDisplay | UnsetType = UNSET
    top_bar_selectors: bool | UnsetType = UNSET
    cashflow_salary_metrics: bool | UnsetType = UNSET
    securities_show_options: bool | UnsetType = UNSET
    investments_compare: Sequence[str] | UnsetType = UNSET
    asset_palette: AssetPalette | UnsetType = UNSET
    asset_colors: Mapping[str, int] | UnsetType = UNSET
    onboarding_completed: bool | UnsetType = UNSET


def update_ui(path: Path, changes: UIUpdate) -> UIPreferences:
    """Merge partial `changes` into the `ui` section of `path` and persist atomically."""
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        current = parse_ui(_load_yaml(text, path), path)
        merged: dict[str, object] = {
            "currency_display": (
                current.currency_display
                if isinstance(changes.currency_display, UnsetType)
                else changes.currency_display
            ),
            "top_bar_selectors": (
                current.top_bar_selectors
                if isinstance(changes.top_bar_selectors, UnsetType)
                else changes.top_bar_selectors
            ),
            "cashflow_salary_metrics": (
                current.cashflow_salary_metrics
                if isinstance(changes.cashflow_salary_metrics, UnsetType)
                else changes.cashflow_salary_metrics
            ),
            "securities_show_options": (
                current.securities_show_options
                if isinstance(changes.securities_show_options, UnsetType)
                else changes.securities_show_options
            ),
            "investments_compare": (
                list(current.investments_compare)
                if isinstance(changes.investments_compare, UnsetType)
                else list(changes.investments_compare)
            ),
            "asset_palette": (
                current.asset_palette
                if isinstance(changes.asset_palette, UnsetType)
                else changes.asset_palette
            ),
            "asset_colors": (
                dict(current.asset_colors)
                if isinstance(changes.asset_colors, UnsetType)
                else dict(changes.asset_colors)
            ),
            "onboarding_completed": (
                current.onboarding_completed
                if isinstance(changes.onboarding_completed, UnsetType)
                else changes.onboarding_completed
            ),
        }
        updated = parse_ui({"ui": merged}, path)
        update_section(
            path,
            "ui",
            updated.to_yaml(),
            validate=lambda cfg: _validate_ui_section(cfg, path),
        )
        return updated


def _validate_ui_section(config: dict[str, object], path: Path) -> None:
    parse_ui(config, path)


def normalize_currency(raw: object, *, where: str) -> str:
    """Validate and uppercase a single currency code against `networth.CURRENCIES`."""
    if not isinstance(raw, str) or raw.strip().upper() not in networth.CURRENCIES:
        msg = f"{where}: 'currency' must be one of {', '.join(networth.CURRENCIES)}"
        raise ConfigError(msg)
    return raw.strip().upper()


def parse_currency(config: Mapping[str, object], path: Path) -> str:
    """Parse and validate `currency` from `scrooge.yaml`."""
    named = config.get("currency", networth.DEFAULT_CURRENCY)
    return normalize_currency(named, where=str(path))


def normalize_currencies(raw: object, *, where: str) -> tuple[str, ...]:
    """Validate, uppercase, and deduplicate (preserving order) month-end table currencies."""
    if not isinstance(raw, list | tuple) or not raw:
        msg = f"{where}: 'currencies' must be a list of {', '.join(networth.CURRENCIES)}"
        raise ConfigError(msg)
    codes: list[str] = []
    for item in raw:
        code = item.strip().upper() if isinstance(item, str) else ""
        if code not in networth.CURRENCIES:
            msg = f"{where}: 'currencies' must be a list of {', '.join(networth.CURRENCIES)}"
            raise ConfigError(msg)
        codes.append(code)
    return tuple(dict.fromkeys(codes))


def parse_currencies(config: Mapping[str, object], path: Path) -> tuple[str, ...]:
    """Parse and validate `currencies` from `scrooge.yaml`."""
    named = config.get("currencies", list(networth.DEFAULT_COLUMNS))
    return normalize_currencies(named, where=str(path))


def update_currency(path: Path, currency: str) -> str:
    """Persist `currency` in `path` atomically."""
    return update_currencies(path, currency=currency)[0]


def update_currencies(
    path: Path,
    *,
    currency: str | UnsetType = UNSET,
    currencies: Sequence[str] | UnsetType = UNSET,
) -> tuple[str, tuple[str, ...]]:
    """Atomically update `currency` and/or `currencies` in `path`."""
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        current = _load_yaml(text, path)
        next_currency = (
            parse_currency(current, path)
            if isinstance(currency, UnsetType)
            else normalize_currency(currency, where=str(path))
        )
        next_currencies = (
            parse_currencies(current, path)
            if isinstance(currencies, UnsetType)
            else normalize_currencies(list(currencies), where=str(path))
        )
        updates: dict[str, object] = {}
        if not isinstance(currency, UnsetType):
            updates["currency"] = next_currency
        if not isinstance(currencies, UnsetType):
            updates["currencies"] = list(next_currencies)
        if updates:
            update_sections(
                path,
                updates,
                validate=lambda cfg: _validate_currencies_sections(cfg, path),
            )
        return next_currency, next_currencies


def _validate_currencies_sections(config: dict[str, object], path: Path) -> None:
    parse_currency(config, path)
    parse_currencies(config, path)


def validate_owner_name(raw: object, *, where: str) -> str:
    """Validate a person/owner name for `scrooge.yaml` and personal rule filenames."""
    if not isinstance(raw, str) or not raw.strip():
        msg = f"{where}: person name must be a non-empty string"
        raise ConfigError(msg)
    cleaned = raw.strip()
    if any(ch in cleaned for ch in "/\\\x00") or cleaned in {".", ".."} or ".." in cleaned:
        msg = f"{where}: person name {cleaned!r} cannot contain path separators"
        raise ConfigError(msg)
    return cleaned


def parse_owner(config: Mapping[str, object], path: Path) -> str:
    """Parse and validate the optional default `owner` from `scrooge.yaml`."""
    raw = config.get("owner")
    if raw is None:
        return ""
    if not isinstance(raw, str) or not raw.strip():
        msg = f"{path}: 'owner' must be a non-empty person name"
        raise ConfigError(msg)
    return raw.strip()


def normalize_patterns(raw: object, *, where: str) -> tuple[str, ...]:
    """Validate a list of counterparty regex patterns (Python `re`, case-insensitive)."""
    if not isinstance(raw, list | tuple):
        msg = f"{where}: expected a list of regex patterns"
        raise ConfigError(msg)
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            msg = f"{where}: each pattern must be non-empty text"
            raise ConfigError(msg)
        if len(item) > classification.LONGEST:
            msg = f"{where}: a pattern is at most {classification.LONGEST} characters long"
            raise ConfigError(msg)
        try:
            re.compile(item, re.IGNORECASE)
        except re.error as exc:
            msg = f"{where}: {item!r} is no pattern: {exc}"
            raise ConfigError(msg) from None
        cleaned.append(item)
    return tuple(dict.fromkeys(cleaned))


def parse_owners(config: Mapping[str, object], path: Path) -> dict[str, list[re.Pattern[str]]]:
    """Parse `owners: {Name: {match: [regex, ...]}}` into compiled patterns per person."""
    owners = config.get("owners", {})
    if owners is None:
        return {}
    if not isinstance(owners, dict):
        msg = f"{path}: 'owners' must map each person to their 'match' list"
        raise ConfigError(msg)
    people: dict[str, list[re.Pattern[str]]] = {}
    for name, raw_entry in owners.items():
        entry = {} if raw_entry is None else raw_entry
        if not isinstance(entry, dict):
            msg = f"{path}: owners: {name}: expected 'match' with a list of names or IBANs"
            raise ConfigError(msg)
        matches = entry.get("match", [])
        if not isinstance(matches, list):
            msg = f"{path}: owners: {name}: expected 'match' with a list of names or IBANs"
            raise ConfigError(msg)
        try:
            people[str(name)] = [re.compile(str(match), re.IGNORECASE) for match in matches]
        except re.error as exc:
            msg = f"{path}: owners: {name}: {exc}"
            raise ConfigError(msg) from None
    return people


def read_owners(path: Path) -> dict[str, list[re.Pattern[str]]]:
    """Read and parse `owners` from `path` under `yamlfiles.LOCK`."""
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        return parse_owners(_load_yaml(text, path), path)


def _owners_yaml(
    people: Mapping[str, Sequence[re.Pattern[str]]],
) -> dict[str, dict[str, list[str]]]:
    return {
        name: {"match": [pattern.pattern for pattern in patterns]}
        for name, patterns in people.items()
    }


def _validate_owners_sections(config: dict[str, object], path: Path) -> None:
    parse_owners(config, path)
    parse_owner(config, path)


def update_owner(path: Path, owner: str) -> str:
    """Atomically set the default import `owner` in `path`."""
    cleaned = validate_owner_name(owner, where=str(path))
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        data = _load_yaml(text, path)
        people = parse_owners(data, path)
        if people and cleaned not in people:
            msg = f"{path}: default owner {cleaned!r} is not one of the configured people"
            raise ConfigError(msg)
        update_section(
            path,
            "owner",
            cleaned,
            validate=lambda cfg: _validate_owners_sections(cfg, path),
        )
        return cleaned


def add_owner(
    path: Path, name: str, patterns: Sequence[str] = ()
) -> dict[str, list[re.Pattern[str]]]:
    """Atomically add a new person with optional counterparty regex patterns to `owners`."""
    cleaned = validate_owner_name(name, where=str(path))
    normalized = normalize_patterns(list(patterns), where=f"{path}: owners: {cleaned}")
    compiled = [re.compile(pattern, re.IGNORECASE) for pattern in normalized]
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        people = parse_owners(_load_yaml(text, path), path)
        if any(existing.casefold() == cleaned.casefold() for existing in people):
            msg = f"a person named {cleaned!r} already exists"
            raise ConfigError(msg)
        updated = {**people, cleaned: compiled}
        update_section(
            path,
            "owners",
            _owners_yaml(updated),
            validate=lambda cfg: _validate_owners_sections(cfg, path),
        )
        return updated


def update_owner_patterns(
    path: Path, name: str, patterns: Sequence[str]
) -> dict[str, list[re.Pattern[str]]]:
    """Atomically replace counterparty regex patterns for an existing person in `owners`."""
    cleaned = validate_owner_name(name, where=str(path))
    normalized = normalize_patterns(list(patterns), where=f"{path}: owners: {cleaned}")
    compiled = [re.compile(pattern, re.IGNORECASE) for pattern in normalized]
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        people = parse_owners(_load_yaml(text, path), path)
        if cleaned not in people:
            msg = f"there is no person {cleaned!r} in {path.name}"
            raise ConfigError(msg)
        updated = {key: (compiled if key == cleaned else value) for key, value in people.items()}
        update_section(
            path,
            "owners",
            _owners_yaml(updated),
            validate=lambda cfg: _validate_owners_sections(cfg, path),
        )
        return updated


def remove_owner(path: Path, name: str) -> tuple[dict[str, list[re.Pattern[str]]], str]:
    """Atomically remove `name` from `owners`.

    Refuses removing the current default `owner` while other people remain; clears `owner`
    atomically if removing the sole remaining person. Returns `(updated_people, default_owner)`.
    """
    cleaned = validate_owner_name(name, where=str(path))
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        data = _load_yaml(text, path)
        people = parse_owners(data, path)
        default_owner = parse_owner(data, path)
        if cleaned not in people:
            msg = f"there is no person {cleaned!r} in {path.name}"
            raise ConfigError(msg)
        remaining = {key: value for key, value in people.items() if key != cleaned}
        if default_owner == cleaned:
            if remaining:
                msg = f"{cleaned} is the default owner: choose another default owner first"
                raise ConfigError(msg)
            update_sections(
                path,
                {"owners": _owners_yaml(remaining)},
                removals=("owner",),
                validate=lambda cfg: _validate_owners_sections(cfg, path),
            )
            return remaining, ""
        update_section(
            path,
            "owners",
            _owners_yaml(remaining),
            validate=lambda cfg: _validate_owners_sections(cfg, path),
        )
        return remaining, default_owner


def parse_unmatched(config: Mapping[str, object], path: Path) -> str:
    """Parse and validate `unmatched` from `scrooge.yaml` (returning category key or `""`)."""
    named = config.get("unmatched", "")
    if not isinstance(named, str):
        msg = f"{path}: 'unmatched' must be the name of a category"
        raise ConfigError(msg)
    return categories.key(named)


def update_unmatched(
    path: Path,
    category: str | None,
    *,
    extras: Sequence[categories.Extra] | None = None,
) -> str:
    """Atomically set `unmatched` to a valid category label or remove it when cleared.

    Returns the normalized category key, or `""` when cleared.
    """
    with yamlfiles.LOCK:
        if category is None or not category.strip():
            remove_section(
                path,
                "unmatched",
                validate=lambda cfg: _validate_unmatched_section(cfg, path),
            )
            return ""
        extra_tuple = categories.seed() if extras is None else tuple(extras)
        key = categories.key(category)
        if key not in categories.names(extra_tuple):
            msg = f"there is no category {category!r}"
            raise ConfigError(msg)
        written = categories.Labels.of(extra_tuple).written(key)
        update_section(
            path,
            "unmatched",
            written,
            validate=lambda cfg: _validate_unmatched_section(cfg, path),
        )
        return key


def _validate_unmatched_section(config: dict[str, object], path: Path) -> None:
    parse_unmatched(config, path)


def _has_control(text: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in text)


def parse_account_labels(config: Mapping[str, object], path: Path) -> dict[str, str]:
    """Parse `account_labels: {<account number>: <name>}` from `scrooge.yaml`."""
    labels = config.get("account_labels", {})
    if labels is None:
        return {}
    if not isinstance(labels, dict):
        msg = f"{path}: 'account_labels' must map account numbers to names"
        raise ConfigError(msg)
    return {str(number): str(label) for number, label in labels.items()}


def normalize_account_labels(raw: object, *, where: str) -> dict[str, str]:
    """Validate and trim `account_labels` mappings, rejecting blanks, control chars, and dupes."""
    if isinstance(raw, Mapping):
        pairs: Sequence[object] = list(raw.items())
    elif isinstance(raw, list | tuple):
        pairs = raw
    else:
        msg = f"{where}: 'account_labels' must map account numbers to names"
        raise ConfigError(msg)
    normalized: dict[str, str] = {}
    for pair in pairs:
        if not isinstance(pair, tuple) or len(pair) != 2:
            msg = f"{where}: 'account_labels' must map account numbers to names"
            raise ConfigError(msg)
        raw_id, raw_label = pair
        if not isinstance(raw_id, str) or not isinstance(raw_label, str):
            msg = f"{where}: each account identifier and label must be text"
            raise ConfigError(msg)
        account_id = raw_id.strip()
        label = raw_label.strip()
        if not account_id or _has_control(raw_id):
            msg = f"{where}: account identifier must be non-empty single-line text"
            raise ConfigError(msg)
        if not label or _has_control(raw_label):
            msg = f"{where}: label for {account_id!r} must be non-empty single-line text"
            raise ConfigError(msg)
        if account_id in normalized:
            msg = f"{where}: duplicate account identifier {account_id!r}"
            raise ConfigError(msg)
        normalized[account_id] = label
    return normalized


def read_account_labels(path: Path) -> dict[str, str]:
    """Read and parse `account_labels` from `path` under `yamlfiles.LOCK`."""
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        return parse_account_labels(_load_yaml(text, path), path)


def update_account_labels(
    path: Path,
    labels: Mapping[str, str] | Sequence[tuple[str, str]],
) -> dict[str, str]:
    """Atomically replace `account_labels` in `path` (or remove the key when empty)."""
    normalized = normalize_account_labels(labels, where=str(path))
    with yamlfiles.LOCK:
        if not normalized:
            remove_section(
                path,
                "account_labels",
                validate=lambda cfg: _validate_account_labels_section(cfg, path),
            )
            return {}
        update_section(
            path,
            "account_labels",
            normalized,
            validate=lambda cfg: _validate_account_labels_section(cfg, path),
        )
        return normalized


def _validate_account_labels_section(config: dict[str, object], path: Path) -> None:
    parse_account_labels(config, path)


def _frozen_entry(entry: object, msg: str) -> networth.FrozenAccount:
    if isinstance(entry, networth.FrozenAccount):
        owner: object = entry.owner
        account: object = entry.account
    elif isinstance(entry, Mapping) and len(entry) == 1:
        [(owner, account)] = entry.items()
    else:
        owner, account = None, entry
    if not isinstance(account, str) or not account.strip() or _has_control(account):
        raise ConfigError(msg)
    if owner is not None and (
        not isinstance(owner, str) or not owner.strip() or _has_control(owner)
    ):
        raise ConfigError(msg)
    return networth.FrozenAccount(account.strip(), owner.strip() if owner is not None else None)


def normalize_frozen(raw: object, *, where: str) -> tuple[networth.FrozenAccount, ...]:
    """Validate, trim, and deduplicate `frozen` entries preserving order."""
    msg = f"{where}: 'frozen' must list accounts as the pages name them, or as {{owner: account}}"
    if not isinstance(raw, list | tuple):
        raise ConfigError(msg)
    return tuple(dict.fromkeys(_frozen_entry(entry, msg) for entry in raw))


def parse_frozen(config: Mapping[str, object], path: Path) -> tuple[networth.FrozenAccount, ...]:
    """Parse `frozen: [<account>, {<owner>: <account>}, ...]` from `scrooge.yaml`."""
    named = config.get("frozen", [])
    if named is None:
        return ()
    return normalize_frozen(named, where=str(path))


def read_frozen(path: Path) -> tuple[networth.FrozenAccount, ...]:
    """Read and parse `frozen` from `path` under `yamlfiles.LOCK`."""
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        return parse_frozen(_load_yaml(text, path), path)


def _frozen_yaml(entries: Sequence[networth.FrozenAccount]) -> list[str | dict[str, str]]:
    return [
        entry.account if entry.owner is None else {entry.owner: entry.account} for entry in entries
    ]


def update_frozen(
    path: Path,
    entries: Sequence[networth.FrozenAccount | str | Mapping[str, str]],
) -> tuple[networth.FrozenAccount, ...]:
    """Atomically replace `frozen` in `path` (or remove the key when empty)."""
    normalized = normalize_frozen(list(entries), where=str(path))
    with yamlfiles.LOCK:
        if not normalized:
            remove_section(
                path,
                "frozen",
                validate=lambda cfg: _validate_frozen_section(cfg, path),
            )
            return ()
        update_section(
            path,
            "frozen",
            _frozen_yaml(normalized),
            validate=lambda cfg: _validate_frozen_section(cfg, path),
        )
        return normalized


def _validate_frozen_section(config: dict[str, object], path: Path) -> None:
    parse_frozen(config, path)


def normalize_benchmarks(raw: object, *, where: str) -> tuple[str, ...]:
    """Validate, uppercase, and deduplicate Yahoo Finance benchmark ticker symbols."""
    msg = f"{where}: 'benchmarks' must list symbols as Yahoo knows them, like [VT, VOO]"
    if not isinstance(raw, list | tuple):
        raise ConfigError(msg)
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str) or _has_control(item):
            raise ConfigError(msg)
        symbol = item.strip()
        if not symbol or any(ch.isspace() for ch in symbol):
            raise ConfigError(msg)
        cleaned.append(symbol.upper())
    return tuple(dict.fromkeys(cleaned))


def parse_benchmarks(config: Mapping[str, object], path: Path) -> tuple[str, ...]:
    """Parse `benchmarks` from `scrooge.yaml`; defaults to `benchmark.DEFAULT` when omitted."""
    named = config.get("benchmarks", list(benchmark.DEFAULT))
    return normalize_benchmarks(named, where=str(path))


def read_benchmarks(path: Path) -> tuple[tuple[str, ...], bool]:
    """Read `benchmarks` from `path` under `yamlfiles.LOCK`; returns `(symbols, configured)`."""
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        data = _load_yaml(text, path)
        return parse_benchmarks(data, path), "benchmarks" in data


def update_benchmarks(path: Path, symbols: Sequence[str] | None) -> tuple[str, ...]:
    """Atomically update `benchmarks` in `path`.

    Passing `None` removes the key so `benchmark.DEFAULT` applies; passing an empty sequence
    writes `benchmarks: []` explicitly so zero benchmarks are fetched.
    """
    with yamlfiles.LOCK:
        if symbols is None:
            remove_section(
                path,
                "benchmarks",
                validate=lambda cfg: _validate_benchmarks_section(cfg, path),
            )
            return benchmark.DEFAULT
        normalized = normalize_benchmarks(list(symbols), where=str(path))
        update_section(
            path,
            "benchmarks",
            list(normalized),
            validate=lambda cfg: _validate_benchmarks_section(cfg, path),
        )
        return normalized


def _validate_benchmarks_section(config: dict[str, object], path: Path) -> None:
    parse_benchmarks(config, path)


RefreshInterval = Literal["6h", "12h", "24h"]
REFRESH_INTERVALS: tuple[RefreshInterval, ...] = ("6h", "12h", "24h")
_REFRESH_INTERVAL_MAP: dict[str, RefreshInterval] = {name: name for name in REFRESH_INTERVALS}
_PRICES_KEYS = frozenset({"auto_refresh", "refresh_interval", "auto_logos"})


@dataclass(frozen=True, slots=True)
class PricesConfig:
    """Automatic market-data refresh settings stored under `prices` in `scrooge.yaml`."""

    auto_refresh: bool = True
    refresh_interval: RefreshInterval = "6h"
    auto_logos: bool = True

    def is_default(self) -> bool:
        return self == PricesConfig()

    def to_yaml(self) -> dict[str, object]:
        return {
            "auto_refresh": self.auto_refresh,
            "refresh_interval": self.refresh_interval,
            "auto_logos": self.auto_logos,
        }


def normalize_refresh_interval(raw: object, *, where: str) -> RefreshInterval:
    """Validate a `prices.refresh_interval` value (`6h`, `12h`, or `24h`)."""
    if isinstance(raw, str) and raw in _REFRESH_INTERVAL_MAP:
        return _REFRESH_INTERVAL_MAP[raw]
    allowed = ", ".join(REFRESH_INTERVALS)
    msg = f"{where}: expected one of {allowed}, not {raw!r}"
    raise ConfigError(msg)


def parse_prices(config: Mapping[str, object], path: Path) -> PricesConfig:
    """Parse and validate the optional `prices` section of `scrooge.yaml`."""
    raw = config.get("prices")
    if raw is None:
        return PricesConfig()
    if not isinstance(raw, Mapping):
        msg = f"{path}: 'prices' must be a mapping"
        raise ConfigError(msg)
    unknown = sorted(str(key) for key in raw if key not in _PRICES_KEYS)
    if unknown:
        allowed = ", ".join(sorted(_PRICES_KEYS))
        msg = f"{path}: 'prices' has unknown key(s) {', '.join(unknown)} (allowed: {allowed})"
        raise ConfigError(msg)
    auto_refresh = _parse_section_bool(
        raw.get("auto_refresh", True), "prices", "auto_refresh", path
    )
    refresh_interval = normalize_refresh_interval(
        raw.get("refresh_interval", "6h"),
        where=f"{path}: prices: refresh_interval",
    )
    auto_logos = _parse_section_bool(raw.get("auto_logos", True), "prices", "auto_logos", path)
    return PricesConfig(
        auto_refresh=auto_refresh,
        refresh_interval=refresh_interval,
        auto_logos=auto_logos,
    )


def read_prices(path: Path) -> PricesConfig:
    """Read and parse `prices` from `path` under `yamlfiles.LOCK`."""
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        return parse_prices(_load_yaml(text, path), path)


def update_prices_config(
    path: Path,
    *,
    auto_refresh: bool | UnsetType = UNSET,
    refresh_interval: str | UnsetType = UNSET,
    auto_logos: bool | UnsetType = UNSET,
) -> PricesConfig:
    """Merge partial changes into `prices` in `path` and persist atomically.

    Removes the `prices` section when all fields match `PricesConfig()` defaults.
    """
    with yamlfiles.LOCK:
        _, text = _read_config_text(path)
        current = parse_prices(_load_yaml(text, path), path)
        merged: dict[str, object] = {
            "auto_refresh": (
                current.auto_refresh if isinstance(auto_refresh, UnsetType) else auto_refresh
            ),
            "refresh_interval": (
                current.refresh_interval
                if isinstance(refresh_interval, UnsetType)
                else refresh_interval
            ),
            "auto_logos": (current.auto_logos if isinstance(auto_logos, UnsetType) else auto_logos),
        }
        updated = parse_prices({"prices": merged}, path)
        if updated.is_default():
            remove_section(
                path,
                "prices",
                validate=lambda cfg: _validate_prices_section(cfg, path),
            )
            return updated
        update_section(
            path,
            "prices",
            updated.to_yaml(),
            validate=lambda cfg: _validate_prices_section(cfg, path),
        )
        return updated


def _validate_prices_section(config: dict[str, object], path: Path) -> None:
    parse_prices(config, path)
