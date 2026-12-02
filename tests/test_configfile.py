"""Shared `scrooge.yaml` UI preference parsing and atomic section updates."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
import yaml

from scrooge import configfile, yamlfiles
from scrooge.errors import ConfigError


class TestParseUI:
    def test_defaults_when_omitted_or_null(self) -> None:
        path = Path("scrooge.yaml")
        assert configfile.parse_ui({}, path) == configfile.UIPreferences(
            currency_display="symbol",
            top_bar_selectors=False,
            cashflow_salary_metrics=True,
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
                    "investments_compare": ["SP500", " vti ", "sp500", "60_40", "aapl", "VTI"],
                }
            },
            path,
        )
        assert parsed == configfile.UIPreferences(
            currency_display="code",
            top_bar_selectors=True,
            cashflow_salary_metrics=False,
            investments_compare=("sp500", "VTI", "60_40", "AAPL"),
        )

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
            ({"investments_compare": "sp500"}, "investments_compare"),
            ({"investments_compare": None}, "investments_compare"),
            ({"investments_compare": [""]}, "investments_compare"),
            ({"investments_compare": ["  "]}, "investments_compare"),
            ({"investments_compare": [123]}, "investments_compare"),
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

        updated = configfile.update_ui(cfg, currency_display="code", top_bar_selectors=True)
        assert updated == configfile.UIPreferences(
            currency_display="code",
            top_bar_selectors=True,
            cashflow_salary_metrics=True,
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

        updated = configfile.update_ui(cfg, cashflow_salary_metrics=False)
        assert updated == configfile.UIPreferences(
            currency_display="symbol",
            top_bar_selectors=False,
            cashflow_salary_metrics=False,
            investments_compare=("sp500",),
        )
        text = cfg.read_text(encoding="utf-8")
        assert "# top\n" in text
        assert "# ui section comment\n" in text
        assert "# trailing comment after ui\ncurrency: EUR\n" in text
        assert text.index("database:") < text.index("ui:") < text.index("currency:")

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

        updated = configfile.update_ui(cfg, top_bar_selectors=True)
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
        updated = configfile.update_ui(cfg, investments_compare=[])
        assert updated.investments_compare == ()
        loaded = yaml.safe_load(cfg.read_text(encoding="utf-8"))
        assert "investments_compare" not in loaded["ui"]
        assert configfile.parse_ui(loaded, cfg).investments_compare == ()

    def test_handles_empty_or_comment_only_file(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty.yaml"
        empty.write_text("", encoding="utf-8")
        configfile.update_ui(empty, currency_display="code")
        assert yaml.safe_load(empty.read_text(encoding="utf-8"))["ui"]["currency_display"] == "code"

        comments = tmp_path / "comments.yaml"
        comments.write_text("# only comments\n", encoding="utf-8")
        configfile.update_ui(comments, top_bar_selectors=True)
        text = comments.read_text(encoding="utf-8")
        assert text.startswith("# only comments\n")
        assert yaml.safe_load(text)["ui"]["top_bar_selectors"] is True

        no_nl = tmp_path / "no_nl.yaml"
        no_nl.write_text("database: scrooge.db", encoding="utf-8")
        configfile.update_ui(no_nl, top_bar_selectors=True)
        assert yaml.safe_load(no_nl.read_text(encoding="utf-8")) == {
            "database": "scrooge.db",
            "ui": {
                "currency_display": "symbol",
                "top_bar_selectors": True,
                "cashflow_salary_metrics": True,
            },
        }

    def test_preserves_symlink_and_file_mode(self, tmp_path: Path) -> None:
        real = tmp_path / "real.yaml"
        real.write_text("database: scrooge.db\n", encoding="utf-8")
        real.chmod(0o600)
        link = tmp_path / "scrooge.yaml"
        link.symlink_to(real)

        configfile.update_ui(link, currency_display="code")
        assert link.is_symlink()
        assert link.resolve() == real.resolve()
        assert (real.stat().st_mode & 0o777) == 0o600
        assert yaml.safe_load(real.read_text(encoding="utf-8"))["ui"]["currency_display"] == "code"

    def test_rejects_broken_anchor_without_modifying_file(self, tmp_path: Path) -> None:
        cfg = tmp_path / "scrooge.yaml"
        original = "ui: &shared\n  currency_display: symbol\nother: *shared\n"
        cfg.write_text(original, encoding="utf-8")

        with pytest.raises(ConfigError):
            configfile.update_ui(cfg, currency_display="code")
        assert cfg.read_text(encoding="utf-8") == original

    def test_rejects_flow_root_duplicate_keys_non_mapping_and_missing_file(
        self, tmp_path: Path
    ) -> None:
        missing = tmp_path / "missing.yaml"
        with pytest.raises(ConfigError, match="no such config file"):
            configfile.update_section(missing, "ui", {})
        with pytest.raises(ConfigError, match="no such config file"):
            configfile.update_ui(missing, top_bar_selectors=True)

        flow = tmp_path / "flow.yaml"
        flow.write_text("{database: scrooge.db}\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="flow-style"):
            configfile.update_ui(flow, top_bar_selectors=True)

        dup = tmp_path / "dup.yaml"
        dup.write_text("ui: {}\nui: {}\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="duplicate"):
            configfile.update_ui(dup, top_bar_selectors=True)

        non_map = tmp_path / "list.yaml"
        non_map.write_text("- a\n- b\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="YAML mapping"):
            configfile.update_ui(non_map, top_bar_selectors=True)

        bad_utf8 = tmp_path / "bad.yaml"
        bad_utf8.write_bytes(b"\xff\xfe")
        with pytest.raises(ConfigError):
            configfile.update_ui(bad_utf8, top_bar_selectors=True)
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
            configfile.update_ui(cfg, currency_display="code")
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
                target=run, args=(lambda: configfile.update_ui(cfg, currency_display="code"),)
            ),
            threading.Thread(
                target=run, args=(lambda: configfile.update_ui(cfg, top_bar_selectors=True),)
            ),
            threading.Thread(
                target=run,
                args=(lambda: configfile.update_ui(cfg, cashflow_salary_metrics=False),),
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
