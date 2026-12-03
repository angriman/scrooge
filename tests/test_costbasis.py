"""Manual cost basis service: validation, total vs per-share math, multi-currency symbols."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from scrooge import costbasis, staging
from scrooge.costbasis import CostBasisError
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
