"""The frontend names what it colours as the services name it (frontend/src/lib/design/data.ts).

A type of asset or a group of income renamed here and not there would quietly lose its colour.
"""

import re
from pathlib import Path

from scrooge import classification, configfile, income, networth, router, settings
from scrooge.extractors.source import GROUPS

DATA = Path(__file__).parents[2] / "frontend" / "src" / "lib" / "design" / "data.ts"
PALETTES = DATA.with_name("palettes.ts")
I18N = DATA.parents[1] / "i18n"


def _entries_in(path: Path, table: str) -> dict[str, str]:
    found = re.search(rf"export const {table}\b[^=]*= \{{(.*?)\}};", path.read_text(), re.DOTALL)
    assert found, f"{table} is not in {path.name}"
    return {
        key.strip("'\""): value.strip("'\" ")
        for key, value in re.findall(r"^\s*('[^']+'|\w+):\s*([^,\n]+)", found[1], re.MULTILINE)
    }


def _entries(table: str) -> dict[str, str]:
    return _entries_in(DATA, table)


def _keys(table: str) -> set[str]:
    return set(_entries(table))


def test_every_type_of_asset_has_its_colour() -> None:
    # A card, only ever owed, wears the colour of a loss instead of an asset token; Funds appears
    # in instrument listings such as Settings -> Logos (`settings._ASSET_BY_TYPE`) and Bonds is an
    # instrument classification tab (`classification.ASSET_TABS`, mapped to `--asset-bills`).
    expected = (
        (set(networth.ASSETS) - {networth.CARD})
        | set(settings._ASSET_BY_TYPE.values())
        | set(classification.ASSET_TABS)
    )
    assert expected <= _keys("ASSET_COLORS") <= (set(networth.ASSETS) | expected)


def test_what_is_liquid_and_what_frozen_have_their_colours() -> None:
    assert _keys("LIQUIDITY_COLORS") == set(networth.LIQUIDITY)


def test_what_is_liquid_wears_a_colour_no_type_of_asset_does() -> None:
    # Liquid holds shares and bills too: in the colour of one type it would read as that type.
    liquid = _entries("LIQUIDITY_COLORS")[networth.LIQUID]
    assets = set(_entries("ASSET_COLORS").values())
    assert liquid not in assets


def test_every_group_of_income_has_its_colour() -> None:
    assert _keys("INCOME_SLOTS") == set(income.GROUPS)


def test_overview_and_investments_share_asset_colour_map() -> None:
    root = DATA.parents[1]
    for relative in (
        "overview/Allocation.svelte",
        "overview/Holdings.svelte",
        "holdings/spread.ts",
        "holdings/HoldingsMap.svelte",
        "holdings/HoldingsList.svelte",
        "holdings/HoldingDetails.svelte",
        "holdings/Bills.svelte",
    ):
        text = (root / relative).read_text()
        assert "assetColor" in text, f"{relative} should colour asset types via assetColor"
        assert "bg-data-" not in text, f"{relative} should not hardcode bg-data-* classes"
    assert "bg-data-" not in (root / "holdings/Spread.svelte").read_text()


def test_asset_palette_and_color_slots_match_backend_config() -> None:
    ts_slots = {key: int(val) for key, val in _entries_in(PALETTES, "DEFAULT_ASSET_SLOTS").items()}
    assert ts_slots == configfile.DEFAULT_ASSET_COLOR_SLOTS
    assert set(configfile.DEFAULT_ASSET_COLOR_SLOTS) <= _keys("ASSET_COLORS")
    text = PALETTES.read_text()
    found = re.search(r"export const ASSET_PALETTES\b[^=]*=\s*\[(.*?)\];", text, re.DOTALL)
    assert found, "ASSET_PALETTES is not in palettes.ts"
    ts_palettes = tuple(re.findall(r"'([^']+)'", found[1]))
    assert ts_palettes == configfile.ASSET_PALETTES


def test_every_extractor_source_label_is_mapped_in_frontend_i18n() -> None:
    source_keys = _entries_in(I18N / "sources.ts", "SOURCE_KEYS")
    assert set(source_keys) == set(router.LABELS)
    en_sources = dict(
        re.findall(
            r"^\s*'sources\.(\w+)':\s*\n?\s*'([^']+)'",
            (I18N / "en.ts").read_text(),
            re.MULTILINE,
        )
    )
    assert en_sources == router.LABELS


def test_every_extractor_group_and_note_key_is_mapped_in_frontend_i18n() -> None:
    sources_ts = I18N / "sources.ts"
    en_text = (I18N / "en.ts").read_text()
    en_keys = set(re.findall(r"^\s*'([^']+)':", en_text, re.MULTILINE))

    group_keys = _entries_in(sources_ts, "SOURCE_GROUP_KEYS")
    assert set(group_keys) == set(GROUPS)
    assert set(group_keys.values()) <= en_keys

    note_keys = _entries_in(sources_ts, "SOURCE_NOTE_KEYS")
    expected_notes = {entry.note_key for entry in router.catalog() if entry.note_key is not None}
    assert set(note_keys) == expected_notes
    assert set(note_keys.values()) <= en_keys
