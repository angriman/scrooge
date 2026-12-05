"""`make demo`: two years of invented history, imported and committed as real statements are."""

import io
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scrooge import networth, overview, portfolio, portfolio_performance
from scrooge.storage import db
from tests import make_demo_db, make_dev_db

NOW = datetime(2026, 10, 22, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def nothing_real(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No test here can see the user's data (as in test_make_dev_db), nor needs Tesseract."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(make_demo_db, "SETUPS", tmp_path / "no setups")
    monkeypatch.setattr(make_demo_db, "can_read_scans", lambda: False)


def build(folder: Path, tmp_path: Path) -> tuple[make_dev_db.Built, str]:
    out = io.StringIO()
    real = (tmp_path / "real",)
    built = make_demo_db.build(folder, out, now=NOW, real=real, config=tmp_path / "none.yaml")
    return built, out.getvalue()


def test_two_years_for_both_people_all_committed(tmp_path: Path) -> None:
    built, said = build(tmp_path / "demo", tmp_path)
    with db.reading(built.database) as conn:
        shown = overview.run(conn, currency="EUR")
        files = conn.execute(
            "SELECT min(period_start), max(period_end), count(*), count(committed_at) "
            "FROM statement_files"
        ).fetchone()
        currencies = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT i.currency FROM positions p "
                "JOIN instruments i ON i.id = p.instrument_id"
            )
        }
        uncategorized = conn.execute("SELECT 1 FROM transactions WHERE category_id IS NULL")
        assert not uncategorized.fetchall()
    assert files[:2] == ("2024-10-01", "2026-09-30")
    assert files[2] == files[3]
    assert {"EUR", "USD"} <= currencies
    assert {part.name for part in shown.people} == {"Lukas", "Anna"}
    assert {part.name for part in shown.assets} == {
        networth.CASH,
        networth.OPTIONS,
        networth.PENSION,
        networth.ETFS,
        networth.STOCKS,
    }
    assert f"net worth {shown.total:,.2f} EUR on {shown.day}" in said


def test_options_trades_reconcile_and_surface_in_holdings_and_performance(tmp_path: Path) -> None:
    built, _ = build(tmp_path / "demo", tmp_path)
    with db.reading(built.database) as conn:
        instruments = conn.execute(
            "SELECT symbol, currency, underlying, multiplier FROM instruments WHERE type = 'option'"
        ).fetchall()
        effects = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT tr.position_effect FROM trades tr "
                "JOIN instruments i ON i.id = tr.instrument_id "
                "WHERE i.type = 'option'"
            )
        }
        expired = conn.execute(
            "SELECT count(*) FROM trades tr "
            "JOIN instruments i ON i.id = tr.instrument_id "
            "WHERE i.type = 'option' AND tr.position_effect = 'close' AND tr.price = '0'"
        ).fetchone()[0]
        closed_early = conn.execute(
            "SELECT count(*) FROM trades tr "
            "JOIN instruments i ON i.id = tr.instrument_id "
            "WHERE i.type = 'option' AND tr.position_effect = 'close' AND tr.price != '0'"
        ).fetchone()[0]
        negative_cash = conn.execute(
            "SELECT count(*) FROM balances WHERE amount_nano < 0"
        ).fetchone()[0]
        held = portfolio.run(conn, currency="EUR")
        perf = portfolio_performance.run(conn, currency="EUR", range_="all")
    underlyings = {row[2] for row in instruments}
    currencies = {row[1] for row in instruments}
    assert underlyings == {"ACME", "DAX", "MES"}
    assert currencies == {"EUR", "USD"}
    assert effects == {"open", "close"}
    assert expired > 0
    assert closed_early > 0
    assert negative_cash == 0
    open_options = [p for p in held.positions if p.option is not None]
    assert len(open_options) == 3
    assert {p.option.underlying for p in open_options if p.option is not None} == {"ACME", "DAX"}
    assert any(p.quantity < 0 for p in open_options)
    assert any(p.quantity > 0 for p in open_options)
    holding_names = {s.name for s in perf.by_holding}
    assert {"ACME", "ACME options", "DAX options", "MES options"} <= holding_names


def test_the_same_on_every_run(tmp_path: Path) -> None:
    _, first = build(tmp_path / "demo", tmp_path)
    _, again = build(tmp_path / "demo", tmp_path)
    assert first == again


def test_a_folder_it_did_not_make_is_left_alone(tmp_path: Path) -> None:
    folder = tmp_path / "mine"
    folder.mkdir()
    (folder / "notes.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(make_dev_db.RefusedError, match="not made by make demo"):
        build(folder, tmp_path)
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "keep"
