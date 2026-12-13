"""Shared `scrooge.yaml` UI preference parsing and atomic section updates."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
import yaml

from scrooge import benchmark, categories, classification, configfile, networth, yamlfiles
from scrooge.errors import ConfigError


class TestParseUI:
    def test_defaults_when_omitted_or_null(self) -> None:
        path = Path("scrooge.yaml")
        assert configfile.parse_ui({}, path) == configfile.UIPreferences(
            currency_display="symbol",
            top_bar_selectors=False,
            cashflow_salary_metrics=True,
            securities_show_options=True,
            investments_compare=(),
        )
        assert configfile.parse_ui({"ui": None}, path) == configfile.UIPreferences()

    def test_parses_custom_values_and_normalizes_compare_tickers(self) -> None:
        path = Path("scrooge.yaml")
        parsed = configfile.parse_ui(
            {
                "ui": {
                    "currency_display": "code",
                    "top_bar_selectors": True,
                    "cashflow_salary_metrics": False,
                    "securities_show_options": False,
                    "investments_compare": ["SP500", " vti ", "sp500", "60_40", "aapl", "VTI"],
                    "asset_palette": "botanical",
                    "asset_colors": {"ETFs": 3, "Cash": 1, "Stocks": 5},
                }
            },
            path,
        )
        assert parsed == configfile.UIPreferences(
            currency_display="code",
            top_bar_selectors=True,
            cashflow_salary_metrics=False,
            securities_show_options=False,
            investments_compare=("sp500", "VTI", "60_40", "AAPL"),
            asset_palette="botanical",
            # Cash: 1 matches its default slot so it is normalized out; order is canonical.
            asset_colors=(("ETFs", 3), ("Stocks", 5)),
            onboarding_completed=False,
        )
        assert "onboarding_completed" not in parsed.to_yaml()
        assert parsed.to_yaml()["asset_palette"] == "botanical"
        assert parsed.to_yaml()["asset_colors"] == {"ETFs": 3, "Stocks": 5}

        completed = configfile.parse_ui({"ui": {"onboarding_completed": True}}, path)
        assert completed.onboarding_completed is True
        assert completed.to_yaml()["onboarding_completed"] is True
        not_completed = configfile.parse_ui({"ui": {"onboarding_completed": False}}, path)
        assert not_completed.onboarding_completed is False
        assert "onboarding_completed" not in not_completed.to_yaml()

    @pytest.mark.parametrize(
        ("ui_value", "match"),
        [
            ("symbol", "'ui' must be a mapping"),
            (["symbol"], "'ui' must be a mapping"),
            ({"unknown_flag": True}, "unknown key"),
            ({"currency_display": "full"}, "currency_display"),
            ({"currency_display": None}, "currency_display"),
            ({"currency_display": 1}, "currency_display"),
            ({"top_bar_selectors": "true"}, "top_bar_selectors"),
            ({"top_bar_selectors": 1}, "top_bar_selectors"),
            ({"top_bar_selectors": 0}, "top_bar_selectors"),
            ({"cashflow_salary_metrics": "false"}, "cashflow_salary_metrics"),
            ({"cashflow_salary_metrics": 1}, "cashflow_salary_metrics"),
            ({"securities_show_options": "false"}, "securities_show_options"),
            ({"securities_show_options": 1}, "securities_show_options"),
            ({"investments_compare": "sp500"}, "investments_compare"),
            ({"investments_compare": None}, "investments_compare"),
            ({"investments_compare": [""]}, "investments_compare"),
            ({"investments_compare": ["  "]}, "investments_compare"),
            ({"investments_compare": [123]}, "investments_compare"),
            ({"asset_palette": "neon"}, "asset_palette"),
            ({"asset_palette": 1}, "asset_palette"),
            ({"asset_colors": ["ETFs"]}, "asset_colors"),
            ({"asset_colors": None}, "asset_colors"),
            ({"asset_colors": {"Card": 1}}, "unknown asset type"),
            ({"asset_colors": {"Crypto": 2}}, "unknown asset type"),
            ({"asset_colors": {"ETFs": 0}}, "swatch number 1-8"),
            ({"asset_colors": {"ETFs": 9}}, "swatch number 1-8"),
            ({"asset_colors": {"ETFs": True}}, "swatch number 1-8"),
            ({"asset_colors": {"ETFs": "3"}}, "swatch number 1-8"),
            ({"onboarding_completed": "true"}, "onboarding_completed"),
            ({"onboarding_completed": 1}, "onboarding_completed"),
            ({"onboarding_completed": None}, "onboarding_completed"),
        ],
    )
    def test_rejects_invalid_ui_configs(self, ui_value: object, match: str) -> None:
        with pytest.raises(ConfigError, match=match):
            configfile.parse_ui({"ui": ui_value}, Path("scrooge.yaml"))


class TestUpdateSectionAndUI:
    def test_appends_ui_when_absent_and_preserves_comments(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        original = "# Header comment\ndatabase: scrooge.db\n# Middle comment\ncurrency: CHF\n"
        cfg.write_text(original, encoding="utf-8")

        updated = configfile.update_ui(
            cfg, configfile.UIUpdate(currency_display="code", top_bar_selectors=True)
        )
        assert updated == configfile.UIPreferences(
            currency_display="code",
            top_bar_selectors=True,
            cashflow_salary_metrics=True,
            securities_show_options=True,
            investments_compare=(),
        )
        text = cfg.read_text(encoding="utf-8")
        assert text.startswith(original)
        loaded = yaml.safe_load(text)
        assert loaded["database"] == "scrooge.db"
        assert loaded["currency"] == "CHF"
        assert loaded["ui"] == {
            "currency_display": "code",
            "top_bar_selectors": True,
            "cashflow_salary_metrics": True,
            "securities_show_options": True,
        }

    def test_replaces_block_ui_preserving_surrounding_comments_and_order(
        self, tmp_path: Path
    ) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text(
            "# top\n"
            "database: scrooge.db\n"
            "# ui section comment\n"
            "ui:\n"
            "  currency_display: symbol\n"
            "  investments_compare:\n"
            "    - sp500\n"
            "# trailing comment after ui\n"
            "currency: EUR\n",
            encoding="utf-8",
        )

        updated = configfile.update_ui(
            cfg,
            configfile.UIUpdate(cashflow_salary_metrics=False, securities_show_options=False),
        )
        assert updated == configfile.UIPreferences(
            currency_display="symbol",
            top_bar_selectors=False,
            cashflow_salary_metrics=False,
            securities_show_options=False,
            investments_compare=("sp500",),
        )
        text = cfg.read_text(encoding="utf-8")
        assert "# top\n" in text
        assert "# ui section comment\n" in text
        assert "# trailing comment after ui\ncurrency: EUR\n" in text
        assert text.index("database:") < text.index("ui:") < text.index("currency:")

    def test_update_ui_toggles_onboarding_completed_preserving_comments(
        self, tmp_path: Path
    ) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text("# keep comment\ndatabase: scrooge.db\ncurrency: CHF\n", encoding="utf-8")

        done = configfile.update_ui(cfg, configfile.UIUpdate(onboarding_completed=True))
        assert done.onboarding_completed is True
        assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["ui"]["onboarding_completed"] is True
        assert "# keep comment\n" in cfg.read_text(encoding="utf-8")

        reverted = configfile.update_ui(cfg, configfile.UIUpdate(onboarding_completed=False))
        assert reverted.onboarding_completed is False
        assert "onboarding_completed" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))["ui"]
        assert "# keep comment\n" in cfg.read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        "before",
        [
            "database: scrooge.db\nui: {currency_display: code}\n# keep\ncurrency: CHF\n",
            "database: scrooge.db\nui:\n# keep\ncurrency: CHF\n",
            "database: scrooge.db\nui: null\n# keep\ncurrency: CHF\n",
            "database: scrooge.db\nui:   # inline\n# keep\ncurrency: CHF\n",
            "database: scrooge.db\nui:\n  currency_display: |-\n    code\n# keep\ncurrency: CHF\n",
            "database: scrooge.db\nui:\n  currency_display: symbol",
        ],
    )
    def test_replaces_flow_empty_block_scalar_and_eof_variants(
        self, tmp_path: Path, before: str
    ) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text(before, encoding="utf-8")

        updated = configfile.update_ui(cfg, configfile.UIUpdate(top_bar_selectors=True))
        assert updated.top_bar_selectors is True
        after = cfg.read_text(encoding="utf-8")
        if "# keep" in before:
            assert "# keep\ncurrency: CHF\n" in after
        loaded = yaml.safe_load(after)
        assert loaded["database"] == "scrooge.db"
        assert loaded["ui"]["top_bar_selectors"] is True

    def test_update_section_handles_literal_block_scalar_and_blank_line_append(
        self, tmp_path: Path
    ) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text(
            "database: scrooge.db\nnote: |\n  hello\n# keep\ncurrency: CHF\n\n",
            encoding="utf-8",
        )
        configfile.update_section(cfg, "note", "updated")
        after = cfg.read_text(encoding="utf-8")
        assert "# keep\ncurrency: CHF\n" in after
        assert yaml.safe_load(after)["note"] == "updated"

        configfile.update_section(cfg, "extra", {"flag": True})
        assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["extra"] == {"flag": True}

    def test_clears_investments_compare_when_set_empty(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text(
            "database: scrooge.db\nui:\n  investments_compare: [sp500]\n", encoding="utf-8"
        )
        updated = configfile.update_ui(cfg, configfile.UIUpdate(investments_compare=[]))
        assert updated.investments_compare == ()
        loaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert "investments_compare" not in loaded["ui"]
        assert configfile.parse_ui(loaded, cfg).investments_compare == ()

    def test_handles_empty_or_comment_only_file(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty.yaml"
        empty.write_text("", encoding="utf-8")
        configfile.update_ui(empty, configfile.UIUpdate(currency_display="code"))
        assert yaml.safe_load(empty.read_text(encoding="utf-8"))["ui"]["currency_display"] == "code"

        comments = tmp_path / "comments.yaml"
        comments.write_text("# only comments\n", encoding="utf-8")
        configfile.update_ui(comments, configfile.UIUpdate(top_bar_selectors=True))
        text = comments.read_text(encoding="utf-8")
        assert text.startswith("# only comments\n")
        assert yaml.safe_load(text)["ui"]["top_bar_selectors"] is True

        no_nl = tmp_path / "no_nl.yaml"
        no_nl.write_text("database: scrooge.db", encoding="utf-8")
        configfile.update_ui(no_nl, configfile.UIUpdate(top_bar_selectors=True))
        assert yaml.safe_load(no_nl.read_text(encoding="utf-8")) == {
            "database": "scrooge.db",
            "ui": {
                "currency_display": "symbol",
                "top_bar_selectors": True,
                "cashflow_salary_metrics": True,
                "securities_show_options": True,
            },
        }

    def test_preserves_symlink_and_file_mode(self, tmp_path: Path) -> None:
        real = tmp_path / "real.yaml"
        real.write_text("database: scrooge.db\n", encoding="utf-8")
        real.chmod(0o600)
        link = tmp_path / "scrooge.yaml"
        link.symlink_to(real)

        configfile.update_ui(link, configfile.UIUpdate(currency_display="code"))
        assert link.is_symlink()
        assert link.resolve() == real.resolve()
        assert (real.stat().st_mode & 0o777) == 0o600
        assert yaml.safe_load(real.read_text(encoding="utf-8"))["ui"]["currency_display"] == "code"

    def test_rejects_broken_anchor_without_modifying_file(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        original = "ui: &shared\n  currency_display: symbol\nother: *shared\n"
        cfg.write_text(original, encoding="utf-8")

        with pytest.raises(ConfigError):
            configfile.update_ui(cfg, configfile.UIUpdate(currency_display="code"))
        assert cfg.read_text(encoding="utf-8") == original

    def test_rejects_flow_root_duplicate_keys_non_mapping_and_missing_file(
        self, tmp_path: Path
    ) -> None:
        missing = tmp_path / "missing.yaml"
        with pytest.raises(ConfigError, match="no such config file"):
            configfile.update_section(missing, "ui", {})
        with pytest.raises(ConfigError, match="no such config file"):
            configfile.update_ui(missing, configfile.UIUpdate(top_bar_selectors=True))

        flow = tmp_path / "flow.yaml"
        flow.write_text("{database: scrooge.db}\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="flow-style"):
            configfile.update_ui(flow, configfile.UIUpdate(top_bar_selectors=True))

        dup = tmp_path / "dup.yaml"
        dup.write_text("ui: {}\nui: {}\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="duplicate"):
            configfile.update_ui(dup, configfile.UIUpdate(top_bar_selectors=True))

        non_map = tmp_path / "list.yaml"
        non_map.write_text("- a\n- b\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="YAML mapping"):
            configfile.update_ui(non_map, configfile.UIUpdate(top_bar_selectors=True))

        bad_utf8 = tmp_path / "bad.yaml"
        bad_utf8.write_bytes(b"\xff\xfe")
        with pytest.raises(ConfigError):
            configfile.update_ui(bad_utf8, configfile.UIUpdate(top_bar_selectors=True))
        with pytest.raises(ConfigError):
            configfile.update_section(bad_utf8, "ui", {})

    def test_rolls_back_when_write_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cfg = tmp_path / "scrooge.yaml"
        original = "database: scrooge.db\n"
        cfg.write_text(original, encoding="utf-8")

        def fail_write(path: Path, _text: str) -> None:
            path.write_text("corrupted", encoding="utf-8")
            msg = "disk full"
            raise OSError(msg)

        monkeypatch.setattr(yamlfiles, "write", fail_write)
        with pytest.raises(OSError, match="disk full"):
            configfile.update_ui(cfg, configfile.UIUpdate(currency_display="code"))
        assert cfg.read_text(encoding="utf-8") == original

    def test_rolls_back_or_refuses_when_validator_fails(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        original = "database: scrooge.db\n"
        cfg.write_text(original, encoding="utf-8")

        def refuse(_data: dict[str, object]) -> None:
            msg = "invalid section"
            raise ConfigError(msg)

        with pytest.raises(ConfigError, match="invalid section"):
            configfile.update_section(cfg, "ui", {"currency_display": "code"}, validate=refuse)
        assert cfg.read_text(encoding="utf-8") == original

    def test_serializes_concurrent_updates_under_lock(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text("database: scrooge.db\n", encoding="utf-8")
        errors: list[BaseException] = []
        barrier = threading.Barrier(3)

        def run(fn: object) -> None:
            try:
                barrier.wait()
                assert callable(fn)
                fn()
            except BaseException as exc:  # noqa: BLE001  # test thread error capture
                errors.append(exc)

        threads = [
            threading.Thread(
                target=run,
                args=(
                    lambda: configfile.update_ui(cfg, configfile.UIUpdate(currency_display="code")),
                ),
            ),
            threading.Thread(
                target=run,
                args=(
                    lambda: configfile.update_ui(cfg, configfile.UIUpdate(top_bar_selectors=True)),
                ),
            ),
            threading.Thread(
                target=run,
                args=(
                    lambda: configfile.update_ui(
                        cfg, configfile.UIUpdate(cashflow_salary_metrics=False)
                    ),
                ),
            ),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert errors == []
        loaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert configfile.parse_ui(loaded, cfg) == configfile.UIPreferences(
            currency_display="code",
            top_bar_selectors=True,
            cashflow_salary_metrics=False,
            investments_compare=(),
        )


class TestCurrenciesOwnerPeopleUnmatched:
    def test_currency_and_currencies_parse_normalize_and_update(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text(
            "# header\ndatabase: scrooge.db\ncurrency: eur\ncurrencies: [EUR, CHF]\n# footer\n",
            encoding="utf-8",
        )
        assert configfile.parse_currency({}, cfg) == "EUR"
        assert configfile.parse_currencies({}, cfg) == ("CHF", "USD", "EUR")

        assert configfile.update_currency(cfg, " chf ") == "CHF"
        assert configfile.update_currencies(cfg, currencies=["usd", "EUR", "USD", "gbp"]) == (
            "CHF",
            ("USD", "EUR", "GBP"),
        )
        text = cfg.read_text(encoding="utf-8")
        assert "# header\n" in text
        assert "# footer\n" in text
        loaded = yaml.safe_load(text)
        assert loaded["currency"] == "CHF"
        assert loaded["currencies"] == ["USD", "EUR", "GBP"]

        for bad_currency in ("", "BTC", 123, None):
            with pytest.raises(ConfigError, match="'currency'"):
                configfile.normalize_currency(bad_currency, where="test")
        for bad_list in ([], "EUR", ["BTC"], [123], None):
            with pytest.raises(ConfigError, match="'currencies'"):
                configfile.normalize_currencies(bad_list, where="test")

    def test_owners_add_update_remove_and_default_owner(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text(
            "# people config\ndatabase: scrooge.db\nowner: Lukas\nowners:\n  Lukas:\n  Anna: {}\n",
            encoding="utf-8",
        )
        loaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert configfile.parse_owner(loaded, cfg) == "Lukas"
        assert list(configfile.parse_owners(loaded, cfg)) == ["Lukas", "Anna"]
        assert configfile.parse_owners({"owners": None}, cfg) == {}

        # Add person with regex patterns and reject case-insensitive duplicates / invalid names.
        added = configfile.add_owner(cfg, " Clara ", ["CLARA MEIER", "CH930076"])
        assert list(added) == ["Lukas", "Anna", "Clara"]
        assert [p.pattern for p in added["Clara"]] == ["CLARA MEIER", "CH930076"]
        with pytest.raises(ConfigError, match="already exists"):
            configfile.add_owner(cfg, "clara", [])
        for bad_name in ("", "  ", "../evil", "a/b", "a\\b", 42):
            with pytest.raises(ConfigError):
                configfile.validate_owner_name(bad_name, where="test")

        # Update patterns validates syntax, non-empty, and max length.
        updated = configfile.update_owner_patterns(cfg, "Anna", ["ANNA MEIER", "(?m)^ANNA$"])
        assert [p.pattern for p in updated["Anna"]] == ["ANNA MEIER", "(?m)^ANNA$"]
        with pytest.raises(ConfigError, match="no person"):
            configfile.update_owner_patterns(cfg, "Ghost", ["GHOST"])
        for bad_patterns in (
            "not-a-list",
            [""],
            ["   "],
            [123],
            ["("],
            ["a" * (classification.LONGEST + 1)],
        ):
            with pytest.raises(ConfigError):
                configfile.normalize_patterns(bad_patterns, where="test")

        # Default owner update requires membership when owners is non-empty.
        assert configfile.update_owner(cfg, "Anna") == "Anna"
        with pytest.raises(ConfigError, match="not one of the configured people"):
            configfile.update_owner(cfg, "Unknown")

        # Cannot remove current default owner while others exist.
        with pytest.raises(ConfigError, match="default owner"):
            configfile.remove_owner(cfg, "Anna")
        remaining, default_owner = configfile.remove_owner(cfg, "Clara")
        assert list(remaining) == ["Lukas", "Anna"]
        assert default_owner == "Anna"
        remaining, default_owner = configfile.remove_owner(cfg, "Lukas")
        assert list(remaining) == ["Anna"]
        assert default_owner == "Anna"

        # Removing the sole remaining owner atomically clears `owner` too.
        remaining, default_owner = configfile.remove_owner(cfg, "Anna")
        assert remaining == {}
        assert default_owner == ""
        after = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert "owner" not in after
        assert after["owners"] == {}
        assert "# people config\n" in cfg.read_text(encoding="utf-8")

        with pytest.raises(ConfigError, match="no person"):
            configfile.remove_owner(cfg, "Anna")

    def test_unmatched_set_italian_custom_and_remove_section(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text(
            "# top\ndatabase: scrooge.db\nunmatched: Uncategorized\n# bottom\n",
            encoding="utf-8",
        )
        extras = (*categories.seed(), categories.Extra("Side Hustle", "income"))

        # Italian label resolves and writes canonical English label.
        key = configfile.update_unmatched(cfg, "Non classificato", extras=extras)
        assert key == "uncategorized"
        assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["unmatched"] == "Uncategorized"

        # Custom category works.
        assert configfile.update_unmatched(cfg, "Side Hustle", extras=extras) == "side_hustle"
        assert yaml.safe_load(cfg.read_text(encoding="utf-8"))["unmatched"] == "Side Hustle"

        # Unknown category is rejected without modifying the file.
        before = cfg.read_text(encoding="utf-8")
        with pytest.raises(ConfigError, match="no category"):
            configfile.update_unmatched(cfg, "Nonexistent", extras=extras)
        assert cfg.read_text(encoding="utf-8") == before

        # Clearing removes the key rather than writing `unmatched: null`.
        assert configfile.update_unmatched(cfg, None, extras=extras) == ""
        text = cfg.read_text(encoding="utf-8")
        assert "unmatched" not in text
        assert "# top\n" in text
        assert "# bottom\n" in text
        loaded = yaml.safe_load(text)
        assert configfile.parse_unmatched(loaded, cfg) == ""

        # Removing an already-absent section is a clean no-op.
        assert configfile.update_unmatched(cfg, "", extras=extras) == ""

        # Overlapping update/remove keys are refused.
        with pytest.raises(ConfigError, match="both update and remove"):
            configfile.update_sections(cfg, {"currency": "CHF"}, removals=("currency",))

    def test_concurrent_mixed_config_updates_under_lock(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text(
            "database: scrooge.db\nowner: Lukas\nowners:\n  Lukas: {match: [LUKAS]}\n",
            encoding="utf-8",
        )
        errors: list[BaseException] = []
        barrier = threading.Barrier(4)

        def run(fn: object) -> None:
            try:
                barrier.wait()
                assert callable(fn)
                fn()
            except BaseException as exc:  # noqa: BLE001  # test thread error capture
                errors.append(exc)

        threads = [
            threading.Thread(
                target=run, args=(lambda: configfile.update_currencies(cfg, currency="CHF"),)
            ),
            threading.Thread(
                target=run,
                args=(lambda: configfile.update_currencies(cfg, currencies=["CHF", "EUR"]),),
            ),
            threading.Thread(
                target=run, args=(lambda: configfile.add_owner(cfg, "Anna", ["ANNA"]),)
            ),
            threading.Thread(
                target=run, args=(lambda: configfile.update_unmatched(cfg, "Uncategorized"),)
            ),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert errors == []
        loaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert loaded["currency"] == "CHF"
        assert loaded["currencies"] == ["CHF", "EUR"]
        assert set(loaded["owners"]) == {"Lukas", "Anna"}
        assert loaded["unmatched"] == "Uncategorized"


class TestAccountLabelsFrozenBenchmarks:
    def test_account_labels_parse_normalize_update_and_remove(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text("# header\ndatabase: scrooge.db\n# footer\n", encoding="utf-8")
        assert configfile.parse_account_labels({}, cfg) == {}
        assert configfile.parse_account_labels({"account_labels": None}, cfg) == {}
        assert configfile.read_account_labels(cfg) == {}

        updated = configfile.update_account_labels(
            cfg,
            {" U7654321 ": " IBKR 2 ", "CH930076": "Savings"},
        )
        assert updated == {"U7654321": "IBKR 2", "CH930076": "Savings"}
        assert configfile.read_account_labels(cfg) == updated
        text = cfg.read_text(encoding="utf-8")
        assert "# header\n" in text
        assert "# footer\n" in text

        # Whitespace-padded duplicates, empty keys/labels, and control chars are rejected.
        for bad in (
            "not-a-dict",
            [("only-one",)],
            {123: "IBKR 2"},
            {"U7654321": 123},
            {"   ": "IBKR 2"},
            {"U7654321": "   "},
            {"U765\n4321": "IBKR 2"},
            {"U7654321": "IBKR\x002"},
            {" U7654321 ": "A", "U7654321": "B"},
            [("U7654321", "A"), (" U7654321 ", "B")],
        ):
            with pytest.raises(ConfigError):
                configfile.normalize_account_labels(bad, where="test")
        with pytest.raises(ConfigError, match="'account_labels'"):
            configfile.parse_account_labels({"account_labels": ["x"]}, cfg)

        # Emptying removes the key cleanly.
        assert configfile.update_account_labels(cfg, {}) == {}
        assert "account_labels" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert "# header\n" in cfg.read_text(encoding="utf-8")

    def test_frozen_parse_normalize_update_and_remove(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text("# header\ndatabase: scrooge.db\n# footer\n", encoding="utf-8")
        assert configfile.parse_frozen({}, cfg) == ()
        assert configfile.parse_frozen({"frozen": None}, cfg) == ()
        assert configfile.read_frozen(cfg) == ()

        entries = [
            networth.FrozenAccount(" Rent deposit "),
            networth.FrozenAccount("Migros", " Anna "),
            networth.FrozenAccount("Rent deposit"),
        ]
        updated = configfile.update_frozen(cfg, entries)
        assert updated == (
            networth.FrozenAccount("Rent deposit"),
            networth.FrozenAccount("Migros", "Anna"),
        )
        assert configfile.read_frozen(cfg) == updated
        loaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert loaded["frozen"] == ["Rent deposit", {"Anna": "Migros"}]
        assert "# header\n" in cfg.read_text(encoding="utf-8")
        assert "# footer\n" in cfg.read_text(encoding="utf-8")

        for bad in (
            "Rent deposit",
            [""],
            ["bad\nname"],
            [{"Anna": ""}],
            [{"Anna\t": "Migros"}],
            [{"Anna": "A", "Lukas": "B"}],
            [123],
        ):
            with pytest.raises(ConfigError, match="'frozen'"):
                configfile.normalize_frozen(bad, where="test")

        # Emptying removes the key cleanly.
        assert configfile.update_frozen(cfg, []) == ()
        assert "frozen" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))

    def test_benchmarks_default_empty_custom_and_reset(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text("# header\ndatabase: scrooge.db\n# footer\n", encoding="utf-8")

        # Omitted key resolves to benchmark.DEFAULT with configured=False.
        assert configfile.parse_benchmarks({}, cfg) == benchmark.DEFAULT
        assert configfile.read_benchmarks(cfg) == (benchmark.DEFAULT, False)

        # Custom list uppercases, deduplicates, and accepts Yahoo punctuation.
        updated = configfile.update_benchmarks(
            cfg, [" ^gspc ", "vwrl.l", "BRK-B", "eurchf=x", "VWRL.L"]
        )
        assert updated == ("^GSPC", "VWRL.L", "BRK-B", "EURCHF=X")
        assert configfile.read_benchmarks(cfg) == (updated, True)

        # Explicit empty list writes `benchmarks: []` and stays distinct from omitted defaults.
        assert configfile.update_benchmarks(cfg, []) == ()
        text = cfg.read_text(encoding="utf-8")
        assert "benchmarks: []" in text
        assert configfile.read_benchmarks(cfg) == ((), True)

        # Reset (None) removes the key so benchmark.DEFAULT applies again.
        assert configfile.update_benchmarks(cfg, None) == benchmark.DEFAULT
        assert "benchmarks" not in yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert configfile.read_benchmarks(cfg) == (benchmark.DEFAULT, False)
        assert "# header\n" in cfg.read_text(encoding="utf-8")
        assert "# footer\n" in cfg.read_text(encoding="utf-8")

        for bad in ("VT", [1], [""], ["   "], ["VT VOO"], ["VT\n"], None):
            with pytest.raises(ConfigError, match="'benchmarks'"):
                configfile.normalize_benchmarks(bad, where="test")

    def test_concurrent_account_and_benchmark_updates_under_lock(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text("database: scrooge.db\n", encoding="utf-8")
        errors: list[BaseException] = []
        barrier = threading.Barrier(3)

        def run(fn: object) -> None:
            try:
                barrier.wait()
                assert callable(fn)
                fn()
            except BaseException as exc:  # noqa: BLE001  # test thread error capture
                errors.append(exc)

        threads = [
            threading.Thread(
                target=run, args=(lambda: configfile.update_account_labels(cfg, {"U1": "IBKR 2"}),)
            ),
            threading.Thread(
                target=run,
                args=(lambda: configfile.update_frozen(cfg, [networth.FrozenAccount("Deposit")]),),
            ),
            threading.Thread(
                target=run, args=(lambda: configfile.update_benchmarks(cfg, ["VT", "^GSPC"]),)
            ),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert errors == []
        loaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert loaded["account_labels"] == {"U1": "IBKR 2"}
        assert loaded["frozen"] == ["Deposit"]
        assert loaded["benchmarks"] == ["VT", "^GSPC"]

    def test_section_splice_and_owner_edge_cases(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        cfg = tmp_path / "scrooge.yaml"
        cfg.write_text("database: scrooge.db\ncurrency: CHF\n", encoding="utf-8")

        # _compose on invalid YAML, _find_section on non-mapping and inline key.
        with pytest.raises(ConfigError):
            configfile._compose("[unclosed", cfg)
        with pytest.raises(ConfigError, match="expected a YAML mapping"):
            configfile._find_section(
                "- item\n", yaml.compose("- item\n"), "k", cfg, action="replace"
            )
        inline = "? currency\n: CHF\n"
        with pytest.raises(ConfigError, match="cannot replace inline key"):
            configfile._find_section(
                inline, yaml.compose(inline), "currency", cfg, action="replace"
            )

        # _splice_section preserves indentation on indented top-level key.
        indented = "  currency: EUR\n"
        assert (
            configfile._splice_section(
                indented, yaml.compose(indented), "currency", "currency: CHF\n", cfg
            )
            == "  currency: CHF\n"
        )

        # update_sections rejects round-trip mismatch without touching disk.
        before = cfg.read_text(encoding="utf-8")
        calls = 0
        real_load = configfile._load_yaml

        def mismatch_on_second(text: str, path: Path) -> dict[str, object]:
            nonlocal calls
            calls += 1
            if calls == 2:
                return {"database": "other.db"}
            return real_load(text, path)

        monkeypatch.setattr(configfile, "_load_yaml", mismatch_on_second)
        with pytest.raises(ConfigError, match="round-trip check failed"):
            configfile.update_sections(cfg, {"currency": "USD"})
        assert cfg.read_text(encoding="utf-8") == before
        monkeypatch.undo()

        # update_currencies with both arguments UNSET is a no-op returning current settings.
        assert configfile.update_currencies(cfg) == ("CHF", ("CHF", "USD", "EUR"))

        # parse_owner rejects non-string or blank owner.
        for bad_owner in ("", "   ", 123):
            with pytest.raises(ConfigError, match="must be a non-empty person name"):
                configfile.parse_owner({"owner": bad_owner}, cfg)


def test_prices_config_parsing_validation_and_atomic_updates(tmp_path: Path) -> None:
    cfg = tmp_path / "scrooge.yaml"
    original = (
        "# Setup header comment\ndatabase: scrooge.db\n# Keep currency comment\ncurrency: CHF\n"
    )
    cfg.write_text(original, encoding="utf-8")

    # Omitted or null `prices` returns defaults.
    assert configfile.parse_prices({}, cfg) == configfile.PricesConfig()
    assert configfile.parse_prices({"prices": None}, cfg) == configfile.PricesConfig()
    assert configfile.read_prices(cfg) == configfile.PricesConfig(
        auto_refresh=True, refresh_interval="6h", auto_logos=True
    )

    # Validation errors on malformed `prices` values.
    with pytest.raises(ConfigError, match="must be a mapping"):
        configfile.parse_prices({"prices": "6h"}, cfg)
    with pytest.raises(ConfigError, match="unknown key"):
        configfile.parse_prices({"prices": {"bogus": True}}, cfg)
    with pytest.raises(ConfigError, match="auto_refresh"):
        configfile.parse_prices({"prices": {"auto_refresh": "yes"}}, cfg)
    with pytest.raises(ConfigError, match="auto_logos"):
        configfile.parse_prices({"prices": {"auto_logos": 1}}, cfg)
    with pytest.raises(ConfigError, match="refresh_interval"):
        configfile.parse_prices({"prices": {"refresh_interval": "1h"}}, cfg)

    # Atomic partial update writes `prices:` while preserving comments and other keys.
    updated = configfile.update_prices_config(cfg, refresh_interval="12h", auto_logos=False)
    assert updated == configfile.PricesConfig(
        auto_refresh=True, refresh_interval="12h", auto_logos=False
    )
    text = cfg.read_text(encoding="utf-8")
    assert "# Setup header comment" in text
    assert "# Keep currency comment" in text
    assert "prices:" in text
    assert configfile.read_prices(cfg) == updated

    # Partial update preserves untouched fields.
    second = configfile.update_prices_config(cfg, auto_refresh=False)
    assert second == configfile.PricesConfig(
        auto_refresh=False, refresh_interval="12h", auto_logos=False
    )
    assert configfile.read_prices(cfg) == second

    # Reverting all fields to defaults omits the `prices:` block cleanly.
    reverted = configfile.update_prices_config(
        cfg, auto_refresh=True, refresh_interval="6h", auto_logos=True
    )
    assert reverted == configfile.PricesConfig()
    final_text = cfg.read_text(encoding="utf-8")
    assert "prices:" not in final_text
    assert "# Setup header comment" in final_text
    assert "currency: CHF" in final_text
