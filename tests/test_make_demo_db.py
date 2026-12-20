"""`make demo`: two years of invented history, imported and committed as real statements are."""

import io
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import (
    costs,
    debt,
    importing,
    networth,
    overview,
    portfolio,
    portfolio_performance,
    query,
    staging,
)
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
        uncategorized = conn.execute(
            "SELECT 1 FROM transactions WHERE category_id IS NULL AND kind <> 'internal'"
        )
        assert not uncategorized.fetchall()
        groups = query.service_groups(conn)
        wise_fx = {
            (row[0], row[1])
            for row in conn.execute(
                "SELECT a.name, c.key FROM transactions t "
                "JOIN accounts a ON a.id = t.account_id "
                "JOIN categories c ON c.id = t.category_id "
                "WHERE a.source = 'wise' AND t.kind = 'fx'"
            )
        }
    assert groups["Lukas", "Wise"] == ("Wise CHF", "Wise EUR")
    assert wise_fx == {("Wise CHF", "buy_eur"), ("Wise EUR", "buy_eur")}
    assert files[:2] == ("2024-08-01", "2026-07-31")
    assert files[2] == files[3]
    assert {"EUR", "USD"} <= currencies
    assert {part.name for part in shown.people} == {"Lukas", "Anna"}
    assert {part.name for part in shown.assets} == {
        networth.CARD,
        networth.CASH,
        networth.OPTIONS,
        networth.PENSION,
        networth.ETFS,
        networth.STOCKS,
    }
    assert f"net worth {shown.total:,.2f} EUR on {shown.day}" in said
    assert "16 unimported synthetic statements" in said
    with db.reading(built.database) as conn:
        card = conn.execute(
            "SELECT a.kind, a.currency, a.source, count(t.id), sum(t.amount_nano) "
            "FROM accounts a JOIN transactions t ON t.account_id = a.id "
            "WHERE a.name = 'Swisscard' GROUP BY a.id"
        ).fetchone()
    assert card[:3] == ("card", "CHF", "swisscard")
    assert card[3] > 100
    assert card[4] < 0  # unpaid current month's card balance


def test_options_strategies_reconcile_and_surface_in_holdings_and_performance(
    tmp_path: Path,
) -> None:
    built, _ = build(tmp_path / "demo", tmp_path)
    with db.reading(built.database) as conn:
        instruments = conn.execute(
            "SELECT symbol, currency, underlying, multiplier, put_call "
            "FROM instruments WHERE type = 'option'"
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
        ratio_legs = conn.execute(
            "SELECT count(*) FROM trades tr "
            "JOIN instruments i ON i.id = tr.instrument_id "
            "WHERE i.type = 'option' AND abs(CAST(tr.quantity AS INTEGER)) = 2"
        ).fetchone()[0]
        leaps_snapshots = conn.execute(
            "SELECT i.symbol, count(DISTINCT p.date), count(DISTINCT p.price) "
            "FROM positions p JOIN instruments i ON i.id = p.instrument_id "
            "WHERE i.type = 'option' GROUP BY i.id HAVING count(DISTINCT p.date) >= 8"
        ).fetchall()
        negative_non_margin = conn.execute(
            "SELECT count(*) FROM balances b JOIN accounts a ON a.id = b.account_id "
            "WHERE b.amount_nano < 0 AND a.name != 'IBKR USD'"
        ).fetchone()[0]
        credit_currencies = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT currency FROM transactions "
                "WHERE kind = 'interest' AND amount_nano > 0"
            )
        }
        debit_currencies = {
            row[0]
            for row in conn.execute(
                "SELECT DISTINCT currency FROM transactions "
                "WHERE kind = 'interest' AND amount_nano < 0"
            )
        }
        margin = debt.run(conn, currency="EUR", range_="1y")
        cost_report = costs.run(conn, currency="EUR")
        held = portfolio.run(conn, currency="EUR")
        perf = portfolio_performance.run(conn, currency="EUR", range_="all")
    assert {row[2] for row in instruments} == {"AAPL", "DAX", "GOOG", "MES", "SAP"}
    assert {row[1] for row in instruments} == {"EUR", "USD"}
    assert {row[4] for row in instruments} == {"call", "put"}
    assert effects == {"open", "close"}
    assert expired > 0
    assert closed_early > 0
    assert ratio_legs > 0
    assert len(leaps_snapshots) == 2
    assert all(distinct_prices > 1 for _, _, distinct_prices in leaps_snapshots)
    assert negative_non_margin == 0
    assert credit_currencies == {"EUR", "USD"}
    assert debit_currencies == {"USD"}
    assert margin.active
    assert margin.current_debt > Decimal(0)
    assert margin.interest_paid > Decimal(0)
    assert margin.ltv is not None
    assert Decimal(0) < margin.ltv < Decimal("0.5")
    assert margin.leverage is not None
    assert margin.leverage > Decimal(1)
    assert margin.apr is not None
    assert Decimal("0.03") < margin.apr < Decimal("0.10")
    assert any(a.account == "IBKR USD" and a.currency == "USD" for a in margin.accounts)
    assert cost_report.totals.interest > Decimal(0)
    open_options = [p for p in held.positions if p.option is not None]
    assert len(open_options) == 4
    assert {p.option.underlying for p in open_options if p.option is not None} == {"AAPL", "DAX"}
    assert any(p.quantity == Decimal(-2) for p in open_options)
    assert any(p.quantity == Decimal(1) for p in open_options)
    holding_names = {s.name for s in perf.by_holding}
    assert {"AAPL", "GOOG", "SAP", "Trading"} <= holding_names
    assert all(not name.endswith(" options") for name in holding_names)
    assert all(s.asset != networth.OPTIONS for s in perf.by_holding)


def test_to_import_statements_import_and_reconcile_cleanly(tmp_path: Path) -> None:
    folder = tmp_path / "demo"
    built, _ = build(folder, tmp_path)
    to_import = folder / make_demo_db.TO_IMPORT
    lukas_files = sorted((to_import / "Lukas").iterdir())
    anna_files = sorted((to_import / "Anna").iterdir())
    assert [p.name for p in lukas_files] == [
        "IBKR 2026-08.csv",
        "IBKR 2026-09.csv",
        "Migros 2026-08.csv",
        "Migros 2026-09.csv",
        "Revolut 2026-08.tsv",
        "Revolut 2026-09.tsv",
        "Swisscard.csv",
        "Wise CHF 2026-08.csv",
        "Wise CHF 2026-09.csv",
        "Wise EUR 2026-08.csv",
        "Wise EUR 2026-09.csv",
    ]
    assert [p.name for p in anna_files] == [
        "Migros 2026-08.csv",
        "Migros 2026-09.csv",
        "Revolut 2026-08.tsv",
        "Revolut 2026-09.tsv",
        "finpension.tsv",
    ]
    setup = importing.Setup([built.rules], built.instruments, make_dev_db._people(), {})
    conn = db.connect(built.database)
    try:
        for owner, files in (("Lukas", lukas_files), ("Anna", anna_files)):
            found = importing.stage(
                conn, built.database, importing.read(owner, files, setup), setup, NOW
            )
            assert not found.refused
            assert found.staged is not None
            assert not found.staged.uncategorized
            assert not found.staged.differences
            staging.commit_with_copy(conn, built.database, owner=owner, now=NOW)
        span = conn.execute(
            "SELECT min(period_start), max(period_end), count(*), count(committed_at) "
            "FROM statement_files"
        ).fetchone()
        negative_non_margin = conn.execute(
            "SELECT count(*) FROM balances b JOIN accounts a ON a.id = b.account_id "
            "WHERE b.amount_nano < 0 AND a.name != 'IBKR USD'"
        ).fetchone()[0]
        margin = debt.run(conn, currency="EUR", range_="1y")
        held = portfolio.run(conn, currency="EUR")
    finally:
        conn.close()
    assert span[:2] == ("2024-08-01", "2026-09-30")
    assert span[2] == span[3]
    assert negative_non_margin == 0
    assert margin.active
    assert margin.current_debt > Decimal(0)
    open_options = [p for p in held.positions if p.option is not None]
    assert len(open_options) == 3
    assert {p.option.underlying for p in open_options if p.option is not None} == {"AAPL", "DAX"}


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
