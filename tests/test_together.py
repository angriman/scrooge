"""A broker's accounts in each currency as one account of the accounts page (`together`)."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

from scrooge import holds, months, networth, query, together
from scrooge.holds import Cash, Holds, MonthEnd
from scrooge.models import CashBalance
from scrooge.months import Coverage, Span
from scrooge.networth import CASH
from scrooge.storage import db, store
from tests.storage.helpers import AUGUST, OCTOBER, OWNER, PARTNER, SEPTEMBER, statement
from tests.test_networth import NOW, account, close, rate

D = Decimal
AUG, SEP, OCT = date(2026, 8, 31), date(2026, 9, 30), date(2026, 10, 31)


def file(number: int, last: date, source: str = "ibkr", committed: bool = True) -> months.Statement:
    return months.Statement(
        id=number,
        owner=OWNER,
        source=source,
        filename=f"statement {number}.csv",
        sha256=str(number),
        first=last.replace(day=1),
        last=last,
        checked=True,
        imported_at="2026-11-01T10:00:00",
        transactions=1,
        committed_at="2026-11-01T10:00:00" if committed else None,
    )


def held(code: str, amount: str, converted: str, *ends: tuple[date, str]) -> Holds:
    return Holds(
        D(converted),
        (Cash(CASH, code, D(amount), D(converted)),),
        None,
        tuple(MonthEnd(day, D(value)) for day, value in ends),
    )


# ACME, an invented broker: one statement a month lists its francs, euros and dollars; it
# stopped listing pounds after August. Migros is a bank, with a second account in euros of a
# statement of its own. Anna has dollars at ACME too.
MONTHLY = (file(1, AUG), file(2, SEP), file(3, OCT))
BROKER = {
    "ACME CHF": MONTHLY,
    "ACME EUR": MONTHLY,
    "ACME USD": (*MONTHLY, file(4, date(2026, 11, 30), committed=False)),
    "ACME GBP": MONTHLY[:1],
}
LINES = (
    Coverage(OWNER, "ACME CHF", "ibkr", OCT, None),
    Coverage(OWNER, "ACME EUR", "ibkr", OCT, None),
    Coverage(OWNER, "ACME GBP", "ibkr", AUG, None),
    Coverage(OWNER, "ACME USD", "ibkr", OCT, date(2026, 11, 30)),
    Coverage(OWNER, "Migros", "migros", OCT, None),
    Coverage(OWNER, "Migros EUR", "migros", SEP, None),
    Coverage(PARTNER, "ACME USD", "ibkr", OCT, None),
)
FILES = {
    **{(OWNER, name): listed for name, listed in BROKER.items()},
    (OWNER, "Migros"): (file(5, OCT, "migros"),),
    (OWNER, "Migros EUR"): (file(6, SEP, "migros"),),
    (PARTNER, "ACME USD"): (file(7, OCT),),
}
TRACKS = {
    (OWNER, "ACME CHF", "ibkr"): (Span(date(2026, 8, 1), OCT, True),),
    (OWNER, "ACME EUR", "ibkr"): (Span(date(2026, 8, 1), OCT, True),),
    (OWNER, "ACME GBP", "ibkr"): (Span(date(2026, 8, 1), AUG, True),),
    (OWNER, "ACME USD", "ibkr"): (
        Span(date(2026, 11, 1), date(2026, 11, 30), False),
        Span(date(2026, 8, 1), OCT, True),
    ),
    (OWNER, "Migros", "migros"): (Span(date(2026, 10, 1), OCT, True),),
}
HELD = {
    (OWNER, "ACME CHF"): held("CHF", "100", "100", (SEP, "50"), (OCT, "100")),
    (OWNER, "ACME EUR"): held("EUR", "1000", "900", (OCT, "900")),
    (OWNER, "ACME USD"): Holds(
        D("1300.00"),
        (Cash(CASH, "USD", D("1000"), D("800")),),
        D("500.00"),
        (MonthEnd(SEP, D("1200")), MonthEnd(OCT, D("1300"))),
    ),
    (OWNER, "ACME GBP"): held("GBP", "0", "0"),
    (OWNER, "Migros"): held("CHF", "700", "700", (OCT, "700")),
}


def test_a_brokers_currencies_are_one_account_and_other_accounts_stay_apart() -> None:
    rows = together.arranged(LINES, TRACKS, FILES, HELD)
    assert [(row.line.owner, row.line.account, row.parts) for row in rows] == [
        (PARTNER, "ACME USD", ("ACME USD",)),
        (OWNER, "ACME", ("ACME CHF", "ACME EUR", "ACME GBP", "ACME USD")),
        (OWNER, "Migros", ("Migros",)),
        (OWNER, "Migros EUR", ("Migros EUR",)),
    ]
    broker = rows[1]
    # Covered as far as its newest statement goes, with what is staged beyond it.
    assert broker.line == Coverage(OWNER, "ACME", "ibkr", OCT, date(2026, 11, 30))
    assert broker.spans == (
        Span(date(2026, 11, 1), date(2026, 11, 30), False),
        Span(date(2026, 8, 1), OCT, True),
    )
    # Each statement once, newest first, though it covers every currency.
    assert [s.id for s in broker.statements] == [4, 3, 2, 1]
    # What it holds is what its currencies hold together; zero GBP cash is omitted beside
    # non-zero cash and securities.
    assert broker.held == Holds(
        D("2300.00"),
        (
            Cash(CASH, "EUR", D("1000"), D("900")),
            Cash(CASH, "USD", D("1000"), D("800")),
            Cash(CASH, "CHF", D("100"), D("100")),
        ),
        D("500.00"),
        (MonthEnd(SEP, D("1250")), MonthEnd(OCT, D("2300"))),
    )
    # An account alone is as it was.
    assert rows[2].line == LINES[4]
    assert rows[2].held == HELD[OWNER, "Migros"]
    assert rows[3].held is None


def test_a_currency_the_broker_stopped_listing_does_not_leave_it_behind() -> None:
    apart = months.behind(LINES)
    assert apart[2]  # the pounds alone end in August
    rows = together.arranged(LINES, TRACKS, FILES, HELD)
    shown = [row.line for row in rows]
    assert months.behind(shown) == (False, False, False, False)
    assert months.covered(shown) == SEP  # Migros EUR, a statement of its own, ends there
    assert months.covered(LINES) == AUG


def test_accounts_named_by_a_currency_that_share_no_statement_stay_apart() -> None:
    lines: tuple[Coverage, ...] = (
        Coverage(OWNER, "ACME CHF", "ibkr", OCT, None),
        Coverage(OWNER, "ACME USD", "ibkr", OCT, None),
    )
    files = {(OWNER, "ACME CHF"): (file(1, OCT),), (OWNER, "ACME USD"): (file(2, OCT),)}
    rows = together.arranged(lines, {}, files, {})
    assert [row.line.account for row in rows] == ["ACME CHF", "ACME USD"]
    assert [(row.spans, row.held) for row in rows] == [((), None), ((), None)]
    # An account not named by a currency is never another's part, statement or not.
    lines = (Coverage(OWNER, "ACME", "ibkr", OCT, None), lines[1])
    files = {(OWNER, "ACME"): (file(2, OCT),), (OWNER, "ACME USD"): (file(2, OCT),)}
    rows = together.arranged(lines, {}, files, {})
    assert [row.parts for row in rows] == [("ACME",), ("ACME USD",)]
    # Nor are accounts of a currency joined under a name another account has: no two rows
    # would tell apart.
    lines += (Coverage(OWNER, "ACME CHF", "ibkr", OCT, None),)
    files[OWNER, "ACME CHF"] = (file(2, OCT),)
    rows = together.arranged(lines, {}, files, {})
    assert [row.parts for row in rows] == [("ACME",), ("ACME CHF",), ("ACME USD",)]


def test_a_statement_that_joins_two_groups_makes_them_one() -> None:
    # Francs and euros, then dollars and euros: the euros' statements join them all.
    lines = tuple(Coverage(OWNER, f"ACME {code}", "ibkr", OCT, None) for code in ("CHF", "USD"))
    lines += (Coverage(OWNER, "ACME EUR", "ibkr", OCT, None),)
    files = {
        (OWNER, "ACME CHF"): (file(1, SEP),),
        (OWNER, "ACME USD"): (file(2, OCT),),
        (OWNER, "ACME EUR"): (file(2, OCT), file(1, SEP)),
    }
    (row,) = together.arranged(lines, {}, files, {})
    assert (row.line.account, row.parts) == ("ACME", ("ACME CHF", "ACME EUR", "ACME USD"))
    assert [s.id for s in row.statements] == [2, 1]


def test_nothing_known_is_nothing_together() -> None:
    assert together.combined([]) is None
    one = HELD[OWNER, "Migros"]
    assert together.combined([one]) is one
    # Part of it known is not all of it: no total that looks complete and is not.
    assert together.combined([one, None]) is None
    known = {key: found for key, found in HELD.items() if key != (OWNER, "ACME GBP")}
    rows = together.arranged(LINES, TRACKS, FILES, known)
    assert (rows[1].line.account, rows[1].held) == ("ACME", None)


def test_a_brokers_currencies_are_closed_together_once_all_of_them_are() -> None:
    first, last = date(2026, 9, 30), OCT
    lines = (
        Coverage(OWNER, "ACME CHF", "ibkr", OCT, None, first),
        Coverage(OWNER, "ACME USD", "ibkr", OCT, None, None),
    )
    files = {(OWNER, "ACME CHF"): (file(1, OCT),), (OWNER, "ACME USD"): (file(1, OCT),)}
    [row] = together.arranged(lines, {}, files, {})
    assert (row.line.account, row.line.closed) == ("ACME", None)
    lines = (lines[0], Coverage(OWNER, "ACME USD", "ibkr", OCT, None, last))
    [row] = together.arranged(lines, {}, files, {})
    assert row.line.closed == last


def test_combined_and_total_round_once_from_exact_balances() -> None:
    exact = D(4) / D("0.94")  # 4.255319...: rounds up to 4.26 on its own, twice is 8.5106 -> 8.51
    part = Holds(exact.quantize(D("0.01")), (), None, (), exact=exact)
    merged = together.combined([part, part])
    assert merged is not None
    assert merged.balance == D("8.51")
    rows = (
        together.Row(LINES[0], ("A",), (), (), part),
        together.Row(LINES[1], ("B",), (), (), part),
        together.Row(LINES[2], ("C",), (), (), None),
    )
    assert together.total(rows) == D("8.51")
    assert together.total(rows[2:]) is None
    assert together.total(()) is None


def test_service_rows_aggregates_separate_file_revolut_and_merges_savings() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    # Revolut CHF (Oct), Revolut EUR (Oct, plus revolut_savings in Sep), Revolut USD (Oct)
    close(
        conn,
        account("revolut", "Revolut CHF", "CHF", "100", month=OCTOBER),
        account("revolut", "Revolut EUR", "EUR", "200", month=OCTOBER),
        account("revolut", "Revolut USD", "USD", "300", month=OCTOBER),
        month=OCTOBER,
    )
    close(
        conn,
        account("revolut_savings", "Revolut EUR", "EUR", "200", month=SEPTEMBER),
        month=SEPTEMBER,
    )
    # Anna has only one currency at Revolut: must stay standalone.
    close(conn, account("revolut", "Revolut GBP", "GBP", "50", month=OCTOBER), owner=PARTNER)
    # Migros + Migros EUR: bare stem collision must stay separate.
    close(
        conn,
        account("migros", "Migros", "CHF", "500", month=OCTOBER),
        account("migros", "Migros EUR", "EUR", "100", month=OCTOBER),
        month=OCTOBER,
    )
    rate(conn, "EUR", date(2026, 9, 1), "0.90")
    rate(conn, "USD", date(2026, 9, 1), "0.80")
    rate(conn, "GBP", date(2026, 9, 1), "1.10")

    found_held = holds.of(conn, networth.value(conn, None), "CHF")
    rows = together.service_rows(conn, held=found_held)
    by_key = {(r.line.owner, r.line.account): r for r in rows}

    assert (PARTNER, "Revolut GBP") in by_key
    assert by_key[PARTNER, "Revolut GBP"].sub_rows == ()
    assert (OWNER, "Migros") in by_key
    assert (OWNER, "Migros EUR") in by_key
    assert (OWNER, "Revolut") in by_key

    rev = by_key[OWNER, "Revolut"]
    assert rev.parts == ("Revolut CHF", "Revolut EUR", "Revolut USD")
    assert [sub.line.account for sub in rev.sub_rows] == [
        "Revolut CHF",
        "Revolut EUR",
        "Revolut USD",
    ]
    # Revolut EUR is counted ONCE despite both `revolut` and `revolut_savings` touching it:
    # 100 CHF + 200*0.90 + 300*0.80 = 100 + 180 + 240 = 520.00 CHF.
    assert rev.held is not None
    assert rev.held.balance == D("520.00")
    eur_sub = rev.sub_rows[1]
    assert len(eur_sub.statements) == 2
    assert eur_sub.held is not None
    assert eur_sub.held.balance == D("180.00")
    # Total across all rows matches net worth with no double counting:
    # Lukas: Revolut 520 + Migros 500 + Migros EUR 90 = 1110; Anna: Revolut GBP 55 -> 1165.00
    assert together.total(rows) == D("1165.00")
    conn.close()


def test_service_rows_keeps_distinct_ibans_separate() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    eur = statement(
        "migros",
        (),
        [CashBalance("Migros EUR", "EUR", D("100"), D("100"))],
        filename="eur.csv",
        month=OCTOBER,
    )
    eur = replace(eur, extraction=replace(eur.extraction, account_id="CH1100000000000000001"))
    usd = statement(
        "migros",
        (),
        [CashBalance("Migros USD", "USD", D("100"), D("100"))],
        filename="usd.csv",
        month=OCTOBER,
    )
    usd = replace(usd, extraction=replace(usd.extraction, account_id="CH2200000000000000002"))
    close(conn, eur, usd, month=OCTOBER)
    assert query.service_groups(conn) == {}
    rows = together.service_rows(conn)
    assert [(r.line.account, r.sub_rows) for r in rows] == [("Migros EUR", ()), ("Migros USD", ())]
    conn.close()


def test_service_rows_propagates_unshared_behind_and_partial_closing() -> None:
    conn = db.connect(":memory:")
    db.migrate(conn, NOW)
    # Separate-file Revolut: CHF up to Oct, EUR lagging at Aug.
    close(conn, account("revolut", "Revolut EUR", "EUR", "0", month=AUGUST), month=AUGUST)
    close(conn, account("revolut", "Revolut CHF", "CHF", "100", month=OCTOBER), month=OCTOBER)

    # `together.lines` and `months.behind` still detect lagging unshared Revolut EUR.
    lines = together.lines(conn, OWNER)
    assert dict(zip((line.account for line in lines), months.behind(lines), strict=True)) == {
        "Revolut CHF": False,
        "Revolut EUR": True,
    }
    [rev] = together.service_rows(conn, OWNER)
    assert (rev.line.account, rev.behind, rev.line.committed) == (
        "Revolut",
        True,
        date(2026, 8, 31),
    )
    assert [(s.line.account, s.behind, s.line.committed) for s in rev.sub_rows] == [
        ("Revolut CHF", False, date(2026, 10, 31)),
        ("Revolut EUR", True, date(2026, 8, 31)),
    ]

    owner_id = store.owner_id(conn, OWNER)
    assert owner_id is not None
    eur_acct = store.account_of(conn, owner_id, "Revolut EUR")
    chf_acct = store.account_of(conn, owner_id, "Revolut CHF")
    assert eur_acct is not None
    assert chf_acct is not None

    # A quiet Revolut EUR is not behind, nor is the parent, which stays not quiet.
    store.set_quiet(conn, eur_acct.id, True)
    [rev_quiet] = together.service_rows(conn, OWNER)
    assert (rev_quiet.line.quiet, rev_quiet.behind, rev_quiet.line.committed) == (
        False,
        False,
        date(2026, 10, 31),
    )
    assert [(s.line.quiet, s.behind) for s in rev_quiet.sub_rows] == [(False, False), (True, False)]
    store.set_quiet(conn, chf_acct.id, True)
    assert together.service_rows(conn, OWNER)[0].line.quiet
    store.set_quiet(conn, chf_acct.id, False)
    store.set_quiet(conn, eur_acct.id, False)

    # Closing only Revolut EUR moves it out of the active group into a standalone closed row,
    # leaving Revolut CHF as a standalone open row that is no longer behind.
    store.set_closed(conn, eur_acct.id, date(2026, 8, 31))
    chf_open, eur_closed = together.service_rows(conn, OWNER)
    assert (chf_open.line.account, chf_open.line.closed, chf_open.behind, chf_open.sub_rows) == (
        "Revolut CHF",
        None,
        False,
        (),
    )
    assert (
        eur_closed.line.account,
        eur_closed.line.closed,
        eur_closed.behind,
        eur_closed.sub_rows,
    ) == ("Revolut EUR", date(2026, 8, 31), False, ())

    # Closing both reunites them under one closed parent row on the later closing date.
    store.set_closed(conn, chf_acct.id, date(2026, 10, 31))
    [rev_closed] = together.service_rows(conn, OWNER)
    assert rev_closed.line.account == "Revolut"
    assert rev_closed.line.closed == date(2026, 10, 31)
    assert rev_closed.parts == ("Revolut CHF", "Revolut EUR")
    conn.close()


def test_combined_filters_zero_cash_lines_while_preserving_empty_single_accounts() -> None:
    zero_jpy = held("JPY", "0.00", "0.00")
    # Single empty account preserves its zero cash line and identity.
    assert together.combined([zero_jpy]) is zero_jpy
    # Single part with a redundant zero cash line beside non-zero cash is cleaned.
    dirty = Holds(
        D("100.00"),
        (Cash(CASH, "CHF", D("100.00"), D("100.00")), Cash(CASH, "JPY", D("0.00"), D("0.00"))),
        None,
        (),
    )
    cleaned = together.combined([dirty])
    assert cleaned is not None
    assert cleaned.cash == (Cash(CASH, "CHF", D("100.00"), D("100.00")),)
    # Cancelling positive/negative cash in one currency drops the resulting zero cash line when
    # securities exist.
    part_a = Holds(D("50.00"), (Cash(CASH, "USD", D("50.00"), D("50.00")),), None, ())
    part_b = Holds(D("450.00"), (Cash(CASH, "USD", D("-50.00"), D("-50.00")),), D("500.00"), ())
    merged = together.combined([part_a, part_b])
    assert merged is not None
    assert merged.cash == ()
    assert merged.securities == D("500.00")
    assert merged.balance == D("500.00")


def test_service_arranged_splits_mixed_open_and_closed_sub_accounts() -> None:
    lines = (
        Coverage(OWNER, "IBKR CHF", "ibkr", OCT, None, None),
        Coverage(OWNER, "IBKR EUR", "ibkr", OCT, None, None),
        Coverage(OWNER, "IBKR GBP", "ibkr", AUG, None, None),
        Coverage(OWNER, "IBKR JPY", "ibkr", AUG, None, AUG),
    )
    files = {
        (OWNER, "IBKR CHF"): MONTHLY,
        (OWNER, "IBKR EUR"): MONTHLY,
        (OWNER, "IBKR GBP"): MONTHLY[:1],
        (OWNER, "IBKR JPY"): MONTHLY[:1],
    }
    tracks = {
        (OWNER, "IBKR CHF", "ibkr"): (Span(date(2026, 8, 1), OCT, True),),
        (OWNER, "IBKR EUR", "ibkr"): (Span(date(2026, 8, 1), OCT, True),),
        (OWNER, "IBKR GBP", "ibkr"): (Span(date(2026, 8, 1), AUG, True),),
        (OWNER, "IBKR JPY", "ibkr"): (Span(date(2026, 8, 1), AUG, True),),
    }
    held_map = {
        (OWNER, "IBKR CHF"): held("CHF", "100.00", "100.00", (OCT, "100.00")),
        (OWNER, "IBKR EUR"): held("EUR", "200.00", "180.00", (OCT, "180.00")),
        (OWNER, "IBKR GBP"): held("GBP", "50.00", "55.00", (OCT, "55.00")),
        (OWNER, "IBKR JPY"): held("JPY", "0.00", "0.00", (AUG, "0.00")),
    }
    groups = {(OWNER, "IBKR"): ("IBKR CHF", "IBKR EUR", "IBKR GBP", "IBKR JPY")}

    # 1 closed of 4 -> 3-sub open parent + 1 standalone closed row; no double counting.
    rows = together.service_arranged(lines, tracks, files, held_map, groups)
    assert [(r.line.account, r.line.closed, r.parts, r.behind) for r in rows] == [
        ("IBKR", None, ("IBKR CHF", "IBKR EUR", "IBKR GBP"), False),
        ("IBKR JPY", AUG, ("IBKR JPY",), False),
    ]
    assert [s.line.account for s in rows[0].sub_rows] == ["IBKR CHF", "IBKR EUR", "IBKR GBP"]
    assert rows[1].sub_rows == ()
    assert rows[0].held is not None
    assert rows[0].held.balance == D("335.00")
    assert together.total(rows) == D("335.00")

    # 2 closed of 4 -> 2-sub open parent + 2 individual closed rows (no colliding closed parent).
    two_closed = (
        lines[0],
        lines[1],
        Coverage(OWNER, "IBKR GBP", "ibkr", AUG, None, AUG),
        lines[3],
    )
    rows2 = together.service_arranged(two_closed, tracks, files, held_map, groups)
    assert [(r.line.account, r.line.closed, r.parts) for r in rows2] == [
        ("IBKR", None, ("IBKR CHF", "IBKR EUR")),
        ("IBKR GBP", AUG, ("IBKR GBP",)),
        ("IBKR JPY", AUG, ("IBKR JPY",)),
    ]
    assert together.total(rows2) == D("335.00")

    # 3 closed of 4 -> 1 standalone open row + 3 individual closed rows.
    three_closed = (
        lines[0],
        Coverage(OWNER, "IBKR EUR", "ibkr", OCT, None, OCT),
        Coverage(OWNER, "IBKR GBP", "ibkr", AUG, None, AUG),
        lines[3],
    )
    rows3 = together.service_arranged(three_closed, tracks, files, held_map, groups)
    assert [(r.line.account, r.line.closed, r.sub_rows) for r in rows3] == [
        ("IBKR CHF", None, ()),
        ("IBKR EUR", OCT, ()),
        ("IBKR GBP", AUG, ()),
        ("IBKR JPY", AUG, ()),
    ]
    assert together.total(rows3) == D("335.00")

    # All 4 closed -> grouped under one closed parent row on the latest closing date.
    all_closed = (
        Coverage(OWNER, "IBKR CHF", "ibkr", OCT, None, OCT),
        Coverage(OWNER, "IBKR EUR", "ibkr", OCT, None, SEP),
        Coverage(OWNER, "IBKR GBP", "ibkr", AUG, None, AUG),
        lines[3],
    )
    [closed_parent] = together.service_arranged(all_closed, tracks, files, held_map, groups)
    assert closed_parent.line.account == "IBKR"
    assert closed_parent.line.closed == OCT
    assert closed_parent.parts == ("IBKR CHF", "IBKR EUR", "IBKR GBP", "IBKR JPY")
    assert len(closed_parent.sub_rows) == 4
