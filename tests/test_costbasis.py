"""Manual cost basis service: validation, total vs per-share math, multi-currency symbols."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import classification, closing, costbasis, staging, typed
from scrooge.costbasis import CostBasisError, InlineCost
from scrooge.models import Holding, OptionContract, TypedHolding
from scrooge.storage import db, store
from tests.storage.helpers import OWNER, PARTNER
from tests.test_networth import NOW, bought, close, day, ibkr

D = Decimal
TODAY = datetime(2026, 10, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = db.connect(":memory:")
    db.migrate(connection, NOW)
    yield connection
    connection.close()


def test_set_get_list_and_clear_total_cost_basis(conn: sqlite3.Connection) -> None:
    staging.type_holding(
        conn, owner=OWNER, account="Broker", day=day(1), holding=TypedHolding("WIDG", D(10), "USD")
    )
    assert costbasis.get_cost(conn, owner=OWNER, account="Broker", symbol="WIDG") is None
    assert costbasis.list_costs(conn) == ()
    assert costbasis.list_costs(conn, owner=OWNER) == ()

    entry = costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Broker",
        symbol="widg",
        amount="512.345",
        day=date(2025, 3, 10),
        note="  held before import  ",
        now=TODAY,
    )
    assert entry == costbasis.Entry(
        owner=OWNER,
        account="Broker",
        symbol="WIDG",
        currency="USD",
        cost=D("512.345"),
        day=date(2025, 3, 10),
        note="held before import",
    )
    assert costbasis.get_cost(conn, owner=OWNER, account="Broker", symbol="WIDG") == entry
    assert costbasis.list_costs(conn, owner=OWNER) == (entry,)
    assert costbasis.list_costs(conn) == (entry,)

    assert costbasis.clear_cost(conn, owner=OWNER, account="Broker", symbol="WIDG") == (
        "WIDG",
        "USD",
    )
    assert costbasis.get_cost(conn, owner=OWNER, account="Broker", symbol="WIDG") is None
    with pytest.raises(CostBasisError, match="no manual cost basis is set"):
        costbasis.clear_cost(conn, owner=OWNER, account="Broker", symbol="WIDG")


def test_per_share_cost_multiplies_in_decimal_and_rounds_to_9_decimals(
    conn: sqlite3.Connection,
) -> None:
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker",
        day=day(1),
        holding=TypedHolding("FRAC", D("3.333333"), "USD"),
    )
    entry = costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Broker",
        symbol="FRAC",
        amount="10.123456",
        basis="per_share",
        now=TODAY,
    )
    # 3.333333 * 10.123456 = 33.7448500... rounded to 9 decimals
    expected = (D("3.333333") * D("10.123456")).quantize(D("1e-9"))
    assert entry.cost == expected


def test_zero_cost_basis_is_allowed_for_gifted_or_vested_shares(conn: sqlite3.Connection) -> None:
    staging.type_holding(
        conn, owner=OWNER, account="Broker", day=day(1), holding=TypedHolding("GIFT", D(5), "USD")
    )
    total = costbasis.set_cost(
        conn, owner=OWNER, account="Broker", symbol="GIFT", amount=D(0), now=TODAY
    )
    assert total.cost == D(0)
    per_share = costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Broker",
        symbol="GIFT",
        amount="0",
        basis="per_share",
        now=TODAY,
    )
    assert per_share.cost == D(0)


def test_short_option_allows_negative_total_and_forbids_per_share(conn: sqlite3.Connection) -> None:
    contract = OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20))
    base = ibkr(
        bought(
            "NQ 16OCT26 21500 P",
            "-1",
            "910",
            day(10),
            price=D("45.5"),
            asset_tab="Options",
            option=contract,
            position_effect="open",
        )
    )
    printed = (
        Holding(
            "IBKR USD",
            "NQ 16OCT26 21500 P",
            "USD",
            D(-1),
            D("40.25"),
            D(-805),
            "Options",
            option=contract,
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))
    entry = costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="NQ 16OCT26 21500 P",
        amount="-910.00",
        currency="USD",
        now=TODAY,
    )
    assert entry.cost == D(-910)
    with pytest.raises(CostBasisError, match="enter total cost for option contracts"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="IBKR USD",
            symbol="NQ 16OCT26 21500 P",
            amount="45.5",
            basis="per_share",
            now=TODAY,
        )


def test_duplicate_symbol_across_currencies_requires_currency(conn: sqlite3.Connection) -> None:
    staging.type_holding(
        conn, owner=OWNER, account="Broker", day=day(1), holding=TypedHolding("ACME", D(10), "USD")
    )
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker EUR",
        day=day(1),
        holding=TypedHolding("ACME", D(5), "EUR"),
    )
    with pytest.raises(CostBasisError, match=r"multiple currencies \(EUR, USD\)"):
        costbasis.set_cost(
            conn, owner=OWNER, account="Broker", symbol="ACME", amount="100", now=TODAY
        )
    eur = costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Broker EUR",
        symbol="ACME",
        currency="eur",
        amount="250",
        now=TODAY,
    )
    assert eur.currency == "EUR"
    with pytest.raises(CostBasisError, match="is in EUR, USD, not CHF"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="ACME",
            currency="CHF",
            amount="100",
            now=TODAY,
        )


def test_validation_errors(conn: sqlite3.Connection) -> None:
    staging.type_holding(
        conn, owner=OWNER, account="Broker", day=day(1), holding=TypedHolding("WIDG", D(10), "USD")
    )
    staging.type_holding(
        conn, owner=OWNER, account="Broker", day=day(2), holding=TypedHolding("ZERO", D(0), "USD")
    )
    with pytest.raises(CostBasisError, match="not a valid cost basis mode"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="WIDG",
            amount="100",
            basis="invalid",  # type: ignore[arg-type]  # runtime guard test
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="after today"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="WIDG",
            amount="100",
            day=date(2026, 10, 11),
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="note is too long"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="WIDG",
            amount="100",
            note="x" * 501,
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="has no account"):
        costbasis.set_cost(
            conn, owner=PARTNER, account="Broker", symbol="WIDG", amount="100", now=TODAY
        )
    with pytest.raises(CostBasisError, match="say which instrument"):
        costbasis.set_cost(
            conn, owner=OWNER, account="Broker", symbol="   ", amount="100", now=TODAY
        )
    with pytest.raises(CostBasisError, match="no instrument named 'NOPE'"):
        costbasis.set_cost(
            conn, owner=OWNER, account="Broker", symbol="NOPE", amount="100", now=TODAY
        )
    with pytest.raises(CostBasisError, match="no instrument 'NOPE' in USD"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="NOPE",
            currency="USD",
            amount="100",
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="not a valid amount"):
        costbasis.set_cost(
            conn, owner=OWNER, account="Broker", symbol="WIDG", amount="abc", now=TODAY
        )
    with pytest.raises(CostBasisError, match="not a valid amount"):
        costbasis.set_cost(
            conn, owner=OWNER, account="Broker", symbol="WIDG", amount=D("NaN"), now=TODAY
        )
    with pytest.raises(CostBasisError, match="more than 9 decimals"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="WIDG",
            amount="1.1234567891",
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="too large to store"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="WIDG",
            amount="999999999999999",
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="too large to store"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="WIDG",
            amount="99999999999999",
            basis="per_share",
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="cannot be negative for a long position"):
        costbasis.set_cost(
            conn, owner=OWNER, account="Broker", symbol="WIDG", amount="-50", now=TODAY
        )
    with pytest.raises(CostBasisError, match="average cost per share cannot be negative"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="WIDG",
            amount="-5",
            basis="per_share",
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="requires a positive held quantity"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Broker",
            symbol="ZERO",
            amount="5",
            basis="per_share",
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="no owner named 'Nobody'"):
        costbasis.list_costs(conn, owner="Nobody")
    # Setting total cost on an unheld instrument still requires a non-negative amount
    store.instrument_id(conn, "LATER", "Stocks", "USD")
    assert costbasis.set_cost(
        conn, owner=OWNER, account="Broker", symbol="LATER", amount="100", now=TODAY
    ).cost == D(100)


def test_set_typed_position_atomic_total_per_share_and_rollback(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    instruments = tmp_path / "instruments.yaml"
    instruments.write_text("instruments:\n  WIDG: {tab: ETFs, price_symbol: WIDG.DE}\n")
    where = typed.Where(OWNER, "Typed Broker", day(1))

    # Position without inline cost basis writes position only
    kept_only, entry_only = costbasis.set_typed_position(
        conn,
        where=where,
        holding=TypedHolding("ACME", D(4), "USD", "Stocks"),
        instruments_file=instruments,
        now=TODAY,
    )
    assert kept_only.symbol == "ACME"
    assert entry_only is None
    assert costbasis.list_costs(conn) == ()

    # Total mode with date, note, and matching cost_currency
    kept_total, entry_total = costbasis.set_typed_position(
        conn,
        where=where,
        holding=TypedHolding("widg.de", D(10), "usd", "ETFs"),
        instruments_file=instruments,
        now=TODAY,
        cost=InlineCost(
            amount="1250.50",
            basis="total",
            currency="usd",
            day=date(2025, 5, 1),
            note="  opening lot  ",
        ),
    )
    assert kept_total.symbol == "WIDG"
    assert entry_total == costbasis.Entry(
        owner=OWNER,
        account="Typed Broker",
        symbol="WIDG",
        currency="USD",
        cost=D("1250.5"),
        day=date(2025, 5, 1),
        note="opening lot",
    )

    # Per-share mode multiplies quantity * per_share in Decimal
    _, entry_ps = costbasis.set_typed_position(
        conn,
        where=typed.Where(OWNER, "Typed Broker", day(2)),
        holding=TypedHolding("FRAC", D("3.5"), "CHF", "Stocks"),
        instruments_file=instruments,
        now=TODAY,
        cost=InlineCost(amount="40.2", basis="per_share"),
    )
    assert entry_ps is not None
    assert entry_ps.cost == D("140.7")
    assert entry_ps.currency == "CHF"

    # Validation / rollback failures leave zero new rows in positions or position_costs
    before_pos = conn.execute("SELECT count(*) FROM positions").fetchone()[0]
    before_costs = conn.execute("SELECT count(*) FROM position_costs").fetchone()[0]

    # Mismatched currency
    with pytest.raises(CostBasisError, match="is in USD, not EUR"):
        costbasis.set_typed_position(
            conn,
            where=typed.Where(OWNER, "Typed Broker", day(3)),
            holding=TypedHolding("BAD1", D(5), "USD"),
            instruments_file=instruments,
            now=TODAY,
            cost=InlineCost(amount="100", currency="EUR"),
        )
    # Malformed cost_currency
    with pytest.raises(CostBasisError, match="not a currency code"):
        costbasis.set_typed_position(
            conn,
            where=typed.Where(OWNER, "Typed Broker", day(3)),
            holding=TypedHolding("BAD2", D(5), "USD"),
            instruments_file=instruments,
            now=TODAY,
            cost=InlineCost(amount="100", currency="euro"),
        )
    # Per-share on zero quantity
    with pytest.raises(CostBasisError, match="requires a positive held quantity"):
        costbasis.set_typed_position(
            conn,
            where=typed.Where(OWNER, "Typed Broker", day(3)),
            holding=TypedHolding("BAD3", D(0), "USD"),
            instruments_file=instruments,
            now=TODAY,
            cost=InlineCost(amount="10", basis="per_share"),
        )
    # Per-share on existing option instrument rolls back the typed position atomically
    contract = OptionContract("SPX", date(2026, 12, 18), D(6000), "call", D(100))
    store.instrument_id(conn, "SPX 18DEC26 6000 C", "Options", "USD", option=contract)
    with pytest.raises(CostBasisError, match="enter total cost for option contracts"):
        costbasis.set_typed_position(
            conn,
            where=typed.Where(OWNER, "Typed Broker", day(3)),
            holding=TypedHolding("SPX 18DEC26 6000 C", D(1), "USD"),
            instruments_file=instruments,
            now=TODAY,
            cost=InlineCost(amount="50", basis="per_share"),
        )
    assert conn.execute("SELECT count(*) FROM positions").fetchone()[0] == before_pos
    assert conn.execute("SELECT count(*) FROM position_costs").fetchone()[0] == before_costs


def test_list_detailed_costs_reports_held_closed_hidden_and_tickers(
    conn: sqlite3.Connection,
) -> None:
    assert costbasis.list_detailed_costs(conn) == ()

    # 1. Held ETF with name & instruments.yaml display ticker
    store.ensure_currency(conn, "EUR")
    store.instrument_id(conn, "IE00B4L5Y983", "ETFs", "EUR", name="World Core ETF")
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker EUR",
        day=day(1),
        holding=TypedHolding("IE00B4L5Y983", D(10), "EUR", "ETFs"),
    )
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Broker EUR",
        symbol="IE00B4L5Y983",
        currency="EUR",
        amount="900",
        day=date(2025, 1, 15),
        note="initial",
        now=TODAY,
    )

    # 2. Closed position (quantity typed to 0) on the same account
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker EUR",
        day=day(1),
        holding=TypedHolding("SOLD", D(5), "EUR", "Stocks"),
    )
    costbasis.set_cost(
        conn, owner=OWNER, account="Broker EUR", symbol="SOLD", amount="200", now=TODAY
    )
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Broker EUR",
        day=day(2),
        holding=TypedHolding("SOLD", D(0), "EUR", "Stocks"),
    )

    # 3. Removed typed position on an account that still has a balance (qty is None -> closed)
    staging.type_balance(
        conn, owner=OWNER, account="Mixed", day=day(1), amount=D(100), currency="CHF"
    )
    staging.type_holding(
        conn, owner=OWNER, account="Mixed", day=day(1), holding=TypedHolding("GONE", D(2), "CHF")
    )
    costbasis.set_cost(conn, owner=OWNER, account="Mixed", symbol="GONE", amount="50", now=TODAY)
    staging.remove_typed(conn, owner=OWNER, account="Mixed", day=day(1), symbol="GONE")

    # 4. Closed account override -> status "closed"
    staging.type_holding(
        conn,
        owner=PARTNER,
        account="Old Broker",
        day=day(1),
        holding=TypedHolding("OLD", D(3), "USD"),
    )
    costbasis.set_cost(
        conn, owner=PARTNER, account="Old Broker", symbol="OLD", amount="150", now=TODAY
    )
    staging.type_holding(
        conn,
        owner=PARTNER,
        account="Old Broker",
        day=day(2),
        holding=TypedHolding("OLD", D(0), "USD"),
    )
    closing.close(conn, owner=PARTNER, account="Old Broker", day=day(3))

    # 5. Short option contract (qty < 0): held when show_options=True, hidden when False
    contract = OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20))
    base = ibkr(
        bought(
            "NQ 16OCT26 21500 P",
            "-1",
            "910",
            day(10),
            price=D("45.5"),
            asset_tab="Options",
            option=contract,
            position_effect="open",
        )
    )
    printed = (
        Holding(
            "IBKR USD",
            "NQ 16OCT26 21500 P",
            "USD",
            D(-1),
            D("40.25"),
            D(-805),
            "Options",
            option=contract,
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="NQ 16OCT26 21500 P",
        currency="USD",
        amount="-910",
        now=TODAY,
    )

    entries = {"IE00B4L5Y983": classification.Instrument(tab="ETFs", ticker="IWDA")}
    shown = costbasis.list_detailed_costs(conn, entries=entries, show_options=True)
    by_sym = {(e.owner, e.account, e.symbol): e for e in shown}
    assert by_sym[OWNER, "Broker EUR", "IE00B4L5Y983"] == costbasis.DetailedEntry(
        owner=OWNER,
        account="Broker EUR",
        symbol="IE00B4L5Y983",
        name="World Core ETF",
        ticker="IWDA",
        kind="etf",
        currency="EUR",
        cost=D(900),
        day=date(2025, 1, 15),
        note="initial",
        status="held",
        quantity=D(10),
    )
    assert by_sym[OWNER, "Broker EUR", "SOLD"].status == "closed"
    assert by_sym[OWNER, "Broker EUR", "SOLD"].quantity == D(0)
    assert by_sym[OWNER, "Mixed", "GONE"].status == "closed"
    assert by_sym[OWNER, "Mixed", "GONE"].quantity is None
    assert by_sym[PARTNER, "Old Broker", "OLD"].status == "closed"
    assert by_sym[OWNER, "IBKR USD", "NQ 16OCT26 21500 P"].status == "held"
    assert by_sym[OWNER, "IBKR USD", "NQ 16OCT26 21500 P"].quantity == D(-1)

    hidden_opts = costbasis.list_detailed_costs(conn, owner=OWNER, show_options=False)
    opt_entry = next(e for e in hidden_opts if e.symbol == "NQ 16OCT26 21500 P")
    assert opt_entry.status == "hidden"
    assert all(e.owner == OWNER for e in hidden_opts)

    with pytest.raises(CostBasisError, match="no owner named 'Nobody'"):
        costbasis.list_detailed_costs(conn, owner="Nobody")


def test_opening_scope_validates_against_opening_quantity_and_rejects_invalid(
    conn: sqlite3.Connection,
) -> None:
    # Statement-fed account: 100 opening ACME + 20 bought = 120 held; 5 NEWB bought (0 opening)
    base = ibkr(
        bought("ACME", "20", "-3000", day(15), asset_tab="Stocks"),
        bought("NEWB", "5", "-250", day(16), asset_tab="Stocks"),
    )
    printed = (
        Holding("IBKR USD", "ACME", "USD", D(120), D(150), D(18000), "Stocks"),
        Holding("IBKR USD", "NEWB", "USD", D(5), D(55), D(275), "Stocks"),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))

    # Typed-only account has no statement history
    staging.type_holding(
        conn,
        owner=OWNER,
        account="Typed Broker",
        day=day(1),
        holding=TypedHolding("TYPD", D(10), "USD"),
    )

    # Invalid scope string rejected
    with pytest.raises(CostBasisError, match="not a valid cost basis scope"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="IBKR USD",
            symbol="ACME",
            amount="10000",
            scope="bogus",  # type: ignore[arg-type]  # runtime guard test
            now=TODAY,
        )

    # Opening scope rejected on typed-only position and zero-opening statement position
    with pytest.raises(CostBasisError, match="no pre-history opening shares"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="Typed Broker",
            symbol="TYPD",
            amount="1000",
            scope="opening",
            now=TODAY,
        )
    with pytest.raises(CostBasisError, match="no pre-history opening shares"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="IBKR USD",
            symbol="NEWB",
            amount="250",
            scope="opening",
            now=TODAY,
        )

    # Opening per_share resolves against opening_quantity (100), NOT current held quantity (120)
    per_share = costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="ACME",
        amount="100",
        basis="per_share",
        scope="opening",
        day=date(2025, 1, 15),
        note="prior grants",
        now=TODAY,
    )
    assert per_share == costbasis.Entry(
        owner=OWNER,
        account="IBKR USD",
        symbol="ACME",
        currency="USD",
        cost=D(10000),
        day=date(2025, 1, 15),
        note="prior grants",
        scope="opening",
    )
    assert costbasis.get_cost(conn, owner=OWNER, account="IBKR USD", symbol="ACME") == per_share
    assert costbasis.list_costs(conn, owner=OWNER) == (per_share,)

    # Detailed listing exposes scope, opening_quantity, and has_trades
    costbasis.set_cost(
        conn,
        owner=OWNER,
        account="Typed Broker",
        symbol="TYPD",
        amount="500",
        scope="position",
        now=TODAY,
    )
    detailed = {e.symbol: e for e in costbasis.list_detailed_costs(conn, owner=OWNER)}
    assert (
        detailed["ACME"].scope,
        detailed["ACME"].opening_quantity,
        detailed["ACME"].has_trades,
        detailed["ACME"].quantity,
    ) == ("opening", D(100), True, D(120))
    assert (
        detailed["TYPD"].scope,
        detailed["TYPD"].opening_quantity,
        detailed["TYPD"].has_trades,
        detailed["TYPD"].quantity,
    ) == ("position", None, False, D(10))


def test_opening_scope_short_option_allows_negative_total_and_forbids_per_share(
    conn: sqlite3.Connection,
) -> None:
    contract = OptionContract("NQ", date(2026, 10, 16), D(21500), "put", D(20))
    base = ibkr()
    printed = (
        Holding(
            "IBKR USD",
            "NQ 16OCT26 21500 P",
            "USD",
            D(-2),
            D("40"),
            D(-1600),
            "Options",
            option=contract,
        ),
    )
    close(conn, replace(base, extraction=replace(base.extraction, holdings=printed)))
    entry = costbasis.set_cost(
        conn,
        owner=OWNER,
        account="IBKR USD",
        symbol="NQ 16OCT26 21500 P",
        amount="-1800",
        scope="opening",
        now=TODAY,
    )
    assert (entry.cost, entry.scope) == (D(-1800), "opening")
    with pytest.raises(CostBasisError, match="enter total cost for option contracts"):
        costbasis.set_cost(
            conn,
            owner=OWNER,
            account="IBKR USD",
            symbol="NQ 16OCT26 21500 P",
            amount="45",
            basis="per_share",
            scope="opening",
            now=TODAY,
        )
