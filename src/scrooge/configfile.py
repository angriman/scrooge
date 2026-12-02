"""Read and atomically update sections of `scrooge.yaml`.

The config file remains the user's: unrelated sections, comments, blank lines, and key ordering
are preserved. Every edit holds `yamlfiles.LOCK` from snapshot through round-trip validation and
atomic replacement (`yamlfiles.write`), rolling back with `yamlfiles.put_back` if anything fails.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

from scrooge import benchmark, yamlfiles
from scrooge.errors import ConfigError

CurrencyDisplay = Literal["symbol", "code"]
CURRENCY_DISPLAYS: tuple[CurrencyDisplay, ...] = ("symbol", "code")

_UI_KEYS = frozenset(
    {
        "currency_display",
        "top_bar_selectors",
        "cashflow_salary_metrics",
        "investments_compare",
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
    investments_compare: tuple[str, ...] = ()

    def to_yaml(self) -> dict[str, object]:
        """Serialize preferences into a plain mapping suitable for `yaml.safe_dump`."""
        data: dict[str, object] = {
            "currency_display": self.currency_display,
            "top_bar_selectors": self.top_bar_selectors,
            "cashflow_salary_metrics": self.cashflow_salary_metrics,
        }
        if self.investments_compare:
            data["investments_compare"] = list(self.investments_compare)
        return data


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
    compare = normalize_compare_tickers(
        raw.get("investments_compare", []),
        where=f"{path}: ui: investments_compare",
    )
    return UIPreferences(
        currency_display=display,
        top_bar_selectors=top_bar,
        cashflow_salary_metrics=salary,
        investments_compare=compare,
    )


def _parse_currency_display(raw: object, path: Path) -> CurrencyDisplay:
    if raw == "symbol":
        return "symbol"
    if raw == "code":
        return "code"
    msg = f"{path}: ui: currency_display: expected 'symbol' or 'code', not {raw!r}"
    raise ConfigError(msg)


def _parse_bool(raw: object, field: str, path: Path) -> bool:
    if not isinstance(raw, bool):
        msg = f"{path}: ui: {field}: expected true or false, not {raw!r}"
        raise ConfigError(msg)
    return raw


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


def _splice_section(text: str, root: Node | None, key: str, rendered: str, path: Path) -> str:
    if root is None:
        return _append_section(text, rendered)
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
        return _append_section(text, rendered)
    if len(matches) > 1:
        msg = f"{path}: duplicate top-level key {key!r}"
        raise ConfigError(msg)
    key_node, val_node = matches[0]
    line_start = text.rfind("\n", 0, int(key_node.start_mark.index)) + 1
    prefix = text[line_start : int(key_node.start_mark.index)]
    if prefix and prefix.strip():
        msg = f"{path}: cannot replace inline key {key!r}"
        raise ConfigError(msg)
    if prefix:
        rendered = "".join(f"{prefix}{line}" for line in rendered.splitlines(keepends=True))
    end = _line_end(text, max(int(key_node.end_mark.index), _content_end(val_node)))
    return text[:line_start] + rendered + text[end:]


def update_section(
    path: Path,
    key: str,
    value: object,
    *,
    validate: Callable[[dict[str, object]], None] | None = None,
) -> dict[str, object]:
    """Atomically replace (or append) top-level `key` in `path` while preserving all other
    sections and comments. Holds `yamlfiles.LOCK` throughout."""
    with yamlfiles.LOCK:
        before = yamlfiles.snapshot(path)
        if before is None:
            msg = f"{path}: no such config file"
            raise ConfigError(msg)
        try:
            text = before.decode("utf-8")
        except UnicodeDecodeError as exc:
            msg = f"{path}: {exc}"
            raise ConfigError(msg) from None

        old_data = _load_yaml(text, path)
        root = _compose(text, path)
        rendered = yaml.safe_dump({key: value}, sort_keys=False, allow_unicode=True)
        new_text = _splice_section(text, root, key, rendered, path)

        new_data = _load_yaml(new_text, path)
        expected_others = {k: v for k, v in old_data.items() if k != key}
        actual_others = {k: v for k, v in new_data.items() if k != key}
        if actual_others != expected_others or new_data.get(key) != value:
            msg = f"{path}: refusing to update {key!r}: round-trip check failed"
            raise ConfigError(msg)
        if validate is not None:
            validate(new_data)

        try:
            yamlfiles.write(path, new_text)
        except BaseException:
            yamlfiles.put_back({path: before})
            raise
        return new_data


def update_ui(
    path: Path,
    *,
    currency_display: CurrencyDisplay | UnsetType = UNSET,
    top_bar_selectors: bool | UnsetType = UNSET,
    cashflow_salary_metrics: bool | UnsetType = UNSET,
    investments_compare: Sequence[str] | UnsetType = UNSET,
) -> UIPreferences:
    """Merge partial updates into the `ui` section of `path` and persist atomically."""
    with yamlfiles.LOCK:
        before = yamlfiles.snapshot(path)
        if before is None:
            msg = f"{path}: no such config file"
            raise ConfigError(msg)
        try:
            text = before.decode("utf-8")
        except UnicodeDecodeError as exc:
            msg = f"{path}: {exc}"
            raise ConfigError(msg) from None

        current = parse_ui(_load_yaml(text, path), path)
        merged: dict[str, object] = {
            "currency_display": (
                current.currency_display
                if isinstance(currency_display, UnsetType)
                else currency_display
            ),
            "top_bar_selectors": (
                current.top_bar_selectors
                if isinstance(top_bar_selectors, UnsetType)
                else top_bar_selectors
            ),
            "cashflow_salary_metrics": (
                current.cashflow_salary_metrics
                if isinstance(cashflow_salary_metrics, UnsetType)
                else cashflow_salary_metrics
            ),
            "investments_compare": (
                list(current.investments_compare)
                if isinstance(investments_compare, UnsetType)
                else list(investments_compare)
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
