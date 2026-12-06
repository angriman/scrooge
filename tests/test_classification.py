import re
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from scrooge import categories, classification, yamlfiles
from scrooge.classification import (
    Instrument,
    UnknownInstrumentError,
    UnknownMaturityError,
    add_maturities,
    append_rule,
    between_people,
    classify,
    load_instruments,
    load_rules,
    merge_instruments,
    normalize_instrument,
    normalize_instrument_symbol,
    parse_maturity,
    personal_file,
    problems,
    read_instruments,
    remove_instrument,
    resolve_holding,
    resolve_instruments,
    uncategorized,
    unmatched,
    unpriced_symbols,
    upsert_instrument,
)
from scrooge.errors import ConfigError
from scrooge.models import Holding, Kind, OptionContract, SecurityTrade, Transaction


def _txn(
    description: str,
    amount: str = "-10",
    *,
    kind: Kind = Kind.EXPENSE,
    category: str = "",
    account: str = "Migros",
    counterparty: str = "",
) -> Transaction:
    return Transaction(
        date=date(2026, 9, 1),
        account=account,
        amount=Decimal(amount),
        currency="CHF",
        description=description,
        kind=kind,
        source_file="f",
        source_ref="1",
        counterparty=counterparty,
        category=category,
    )


def _trade(ticker: str, asset_tab: str = "") -> SecurityTrade:
    return SecurityTrade(
        date=date(2026, 9, 1),
        account="IBKR USD",
        amount=Decimal(-100),
        currency="USD",
        description="Buy",
        kind=Kind.SECURITY_TRADE,
        source_file="f",
        source_ref="1",
        category=categories.INVESTMENTS,
        ticker=ticker,
        quantity=Decimal(1),
        price=Decimal(100),
        cost=Decimal(100),
        asset_tab=asset_tab,
    )


def _rules(tmp_path: Path, text: str, name: str = "rules.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_taxonomy_names_are_unique_where_they_must_be_and_keep_sheet_order() -> None:
    expense_leaves = [leaf for leaves in categories.EXPENSE_GROUPS.values() for leaf in leaves]
    # A leaf sits under one top-level category only, or its group would be ambiguous.
    assert len(expense_leaves) == len(set(expense_leaves))
    assert len(categories.INCOME_LEAVES) == len(set(categories.INCOME_LEAVES))
    assert len(categories.TRANSFERS) == len(set(categories.TRANSFERS))
    assert all(leaves for leaves in categories.EXPENSE_GROUPS.values())
    # Transfers are neither expenses nor income; a few leaves are both, and only those.
    assert not set(categories.TRANSFERS) & (set(expense_leaves) | set(categories.INCOME_LEAVES))
    both = set(expense_leaves) & set(categories.INCOME_LEAVES)
    assert both == {
        categories.TRADING,
        categories.FEES,
        categories.INVESTMENTS,
        categories.UNSORTED,
    }
    # ORDER lists every leaf once: a leaf on both sides is written once, where it first appears.
    assert len(categories.ORDER) == len(set(categories.ORDER))
    assert set(categories.ORDER) == set(expense_leaves) | set(categories.INCOME_LEAVES) | set(
        categories.TRANSFERS
    )
    assert len(categories.ORDER) == len(expense_leaves) + len(categories.INCOME_LEAVES) + len(
        categories.TRANSFERS
    ) - len(both)
    assert categories.ORDER[:3] == (categories.RENT, categories.UTILITIES, categories.HOUSEHOLD)
    assert categories.ORDER.index(categories.TRADING) < categories.ORDER.index(categories.SALARY)
    assert categories.ORDER[-1] == categories.OWN_TRANSFER
    assert frozenset(categories.ORDER) == categories.ALL
    assert {
        categories.ELECTRONICS,
        categories.FLIGHTS,
        categories.DONATIONS,
        categories.TAXES,
        categories.SPORT,
    } <= categories.ALL
    assert {
        categories.TRADING,
        categories.FEES,
        categories.CASHBACK,
        categories.IBKR_TOP_UP,
    } <= categories.ALL


def test_first_matching_rule_wins_and_matching_ignores_case(tmp_path: Path) -> None:
    rules = load_rules(
        [
            _rules(
                tmp_path,
                "rules:\n"
                "  - {match: 'frischmarkt|konsum', category: Groceries}\n"
                "  - {match: 'FRISCHMARKT', category: Eating out}\n"
                "  - {match: 'acme', category: Salary, kind: income}\n",
            )
        ]
    )
    out = classify([_txn("FRISCHMARKT ZENTRUM"), _txn("x", counterparty="Konsum-12")], rules)
    assert [t.category for t in out] == [categories.GROCERIES, categories.GROCERIES]
    salary = classify([_txn("ACME AG", "7200", kind=Kind.EXPENSE)], rules)[0]
    assert (salary.category, salary.kind) == (categories.SALARY, Kind.INCOME)


def test_rules_never_touch_categorized_or_internal_rows(tmp_path: Path) -> None:
    rules = load_rules([_rules(tmp_path, "rules:\n  - {match: '.', category: Groceries}\n")])
    kept = _txn("x", category=categories.TRADING, kind=Kind.TRADING)
    internal = _txn("Swisscard AECS", kind=Kind.INTERNAL)
    assert classify([kept, internal], rules) == (kept, internal)


def test_rule_can_be_limited_to_an_account(tmp_path: Path) -> None:
    text = "rules:\n  - {match: 'x', category: Groceries, account: Revolut EUR}\n"
    rules = load_rules([_rules(tmp_path, text)])
    out = classify([_txn("x"), _txn("x", account="Revolut EUR")], rules)
    assert [t.category for t in out] == ["", categories.GROCERIES]


def test_earlier_rule_files_take_precedence_and_missing_files_are_skipped(tmp_path: Path) -> None:
    local = _rules(tmp_path, "rules:\n  - {match: 'bar', category: Gifts}\n", "local.yaml")
    shared = _rules(tmp_path, "rules:\n  - {match: 'bar', category: Eating out}\n")
    rules = load_rules([tmp_path / "missing.yaml", local, shared])
    assert classify([_txn("Bar Sport")], rules)[0].category == categories.GIFTS


def test_uncategorized_lists_rows_that_block_the_write() -> None:
    rows = [_txn("a"), _txn("b", category=categories.GROCERIES), _txn("c", kind=Kind.INTERNAL)]
    assert [t.description for t in uncategorized(rows)] == ["a"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("- not a mapping\n", "expected a mapping"),
        ("rules: {a: 1}\n", "top-level 'rules' list"),
        ("rules:\n  - {match: 'x'}\n", "needs 'match' and 'category'"),
        ("rules:\n  - just text\n", "needs 'match' and 'category'"),
        ("rules:\n  - {match: 'x', category: Vacanze}\n", "unknown category 'Vacanze'"),
        ("rules:\n  - {match: '(', category: Groceries}\n", "rule 1"),
        ("rules:\n  - {match: 'x', category: Groceries, kind: gift}\n", "rule 1"),
    ],
)
def test_malformed_rules_raise(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_rules([_rules(tmp_path, text)])


def test_problems_lists_every_rule_load_rules_would_refuse_in_every_file(tmp_path: Path) -> None:
    bad = _rules(
        tmp_path,
        "rules:\n  - {match: 'x', category: Vacanze}\n  - {match: 'y', category: Groceries}\n"
        "  - {match: '(', category: Groceries}\n",
    )
    other = _rules(tmp_path, "rules: {a: 1}\n", "other.yaml")
    broken = _rules(tmp_path, "rules: [\n", "broken.yaml")
    found = problems([bad, other, broken, tmp_path / "missing.yaml"])
    assert found[:3] == [
        f"{bad} rule 1: unknown category 'Vacanze'",
        f"{bad} rule 3: missing ), unterminated subpattern at position 0",
        f"{other}: expected a top-level 'rules' list",
    ]
    # A file that is not there is no rules yet, as for `load_rules`.
    assert found[3:] == [f"{broken}: line 2: expected the node content, but found '<stream end>'"]
    assert problems([_rules(tmp_path, "rules: []\n")]) == []


def test_empty_rules_file_is_fine(tmp_path: Path) -> None:
    assert load_rules([_rules(tmp_path, "# nothing yet\n")]) == ()
    assert load_rules([_rules(tmp_path, "rules: []\n")]) == ()


def test_instruments_override_the_tab_and_the_sheet_ticker(tmp_path: Path) -> None:
    path = _rules(
        tmp_path,
        "instruments:\n  B26A: {tab: ETFs, ticker: CEBE}\n  VT:\n  GOOG: {tab: Stocks}\n",
        "instruments.yaml",
    )
    instruments = load_instruments(path)
    assert instruments == {
        "B26A": Instrument("ETFs", "CEBE"),
        "VT": Instrument(),
        "GOOG": Instrument("Stocks"),
    }
    plain = _txn("x", category=categories.GROCERIES)
    out = resolve_instruments(
        [_trade("B26A", "Stocks"), _trade("VT", "ETFs"), _trade("GOOG"), plain], instruments
    )
    assert [(t.ticker, t.asset_tab) for t in out if isinstance(t, SecurityTrade)] == [
        ("CEBE", "ETFs"),
        ("VT", "ETFs"),
        ("GOOG", "Stocks"),
    ]
    assert out[3] is plain


def test_bill_maturity_comes_from_instruments_when_the_statement_lacks_it(
    tmp_path: Path,
) -> None:
    path = _rules(tmp_path, "instruments:\n  912797ZZ1: {maturity: 2026-12-24}\n", "i.yaml")
    instruments = load_instruments(path)
    out = resolve_instruments([_trade("912797ZZ1", "Bonds")], instruments)[0]
    assert isinstance(out, SecurityTrade)
    assert out.maturity == date(2026, 12, 24)
    with pytest.raises(UnknownInstrumentError, match="no maturity date"):
        resolve_instruments([_trade("912797YY2", "Bonds")], instruments)
    with pytest.raises(ConfigError, match="maturity must be a date"):
        load_instruments(_rules(tmp_path, "instruments:\n  X: {maturity: soon}\n", "bad.yaml"))


def test_every_bill_without_a_maturity_is_named_at_once() -> None:
    trades = [
        _trade("912797YY2", "Bonds"),
        _trade("912797XX3", "Bonds"),
        _trade("912797YY2", "Bonds"),
    ]
    with pytest.raises(UnknownMaturityError, match="912797YY2, 912797XX3: no maturity") as error:
        resolve_instruments(trades, {})
    assert error.value.bills == ("912797YY2", "912797XX3")


COMMENTED = """\
# What is held.
instruments:
    BIL: {tab: ETFs}   # an ETF
    # A bill:
    912797ZZ1: {maturity: 2026-12-24}
"""


def test_maturities_are_written_first_under_instruments_and_the_rest_is_kept(
    tmp_path: Path,
) -> None:
    path = _rules(tmp_path, COMMENTED, "instruments.yaml")
    add_maturities(path, {"912797XX3": date(2026, 11, 27), "912797YY2": date(2027, 2, 9)})
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[:4] == [
        "# What is held.",
        "instruments:",
        "    912797XX3: {maturity: 2026-11-27}",  # indented like the entries already there
        "    912797YY2: {maturity: 2027-02-09}",
    ]
    assert lines[4:] == COMMENTED.splitlines()[2:]
    instruments = load_instruments(path)
    assert instruments["912797YY2"].maturity == date(2027, 2, 9)
    assert instruments["BIL"].tab == "ETFs"


def test_maturities_start_a_missing_instruments_file(tmp_path: Path) -> None:
    path = tmp_path / "instruments.yaml"
    add_maturities(path, {"912797XX3": date(2026, 11, 27)})
    assert path.read_text(encoding="utf-8") == "instruments:\n  912797XX3: {maturity: 2026-11-27}\n"
    empty = _rules(tmp_path, "# nothing yet\ninstruments:\n", "empty.yaml")
    add_maturities(empty, {"912797XX3": date(2026, 11, 27)})
    assert load_instruments(empty)["912797XX3"].maturity == date(2026, 11, 27)


def test_maturities_are_not_written_where_they_would_not_be_read(tmp_path: Path) -> None:
    flow = _rules(tmp_path, "instruments: {BIL: {tab: ETFs}}\n", "flow.yaml")
    with pytest.raises(ConfigError, match="no line 'instruments:'"):
        add_maturities(flow, {"912797XX3": date(2026, 11, 27)})
    listed = _rules(tmp_path, "instruments:\n  912797XX3: {tab: Bonds}\n", "listed.yaml")
    with pytest.raises(ConfigError, match="912797XX3 listed without a maturity"):
        add_maturities(listed, {"912797XX3": date(2026, 11, 27)})
    assert listed.read_text(encoding="utf-8") == "instruments:\n  912797XX3: {tab: Bonds}\n"


def test_trade_without_a_tab_blocks(tmp_path: Path) -> None:
    assert load_instruments(tmp_path / "missing.yaml") == {}
    with pytest.raises(UnknownInstrumentError, match="XYZ"):
        resolve_instruments([_trade("XYZ")], {})


def test_malformed_instruments_raise(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="unknown tab 'Crypto'"):
        load_instruments(_rules(tmp_path, "instruments:\n  BTC: {tab: Crypto}\n"))
    with pytest.raises(ConfigError, match="top-level 'instruments' dict"):
        load_instruments(_rules(tmp_path, "instruments: [VT]\n"))


def test_rule_can_be_limited_to_a_direction(tmp_path: Path) -> None:
    text = "rules:\n  - {match: 'rossi', category: Refunds, direction: in}\n"
    rules = load_rules([_rules(tmp_path, text)])
    out = classify([_txn("TWINT Rossi", "65"), _txn("TWINT Rossi", "-20")], rules)
    assert [t.category for t in out] == [categories.REFUNDS, ""]
    with pytest.raises(ConfigError, match="direction must be 'in' or 'out'"):
        load_rules(
            [_rules(tmp_path, "rules:\n  - {match: x, category: Groceries, direction: up}\n")]
        )


@pytest.mark.parametrize(
    "existing",
    [None, "", "# mine\n", "rules: []\n", "rules:\n  - {match: a, category: Groceries}\n"],
)
def test_appended_rules_load_and_match_literally(tmp_path: Path, existing: str | None) -> None:
    path = tmp_path / "rules.local.yaml"
    if existing is not None:
        path.write_text(existing, encoding="utf-8")
    name = 'SUMUP *CAFÉ (1+1) "X"'
    append_rule(path, name, "out", categories.ACTIVITIES)
    append_rule(path, "Rossi, Maria", "in", categories.REFUNDS)
    rules = load_rules([path])
    assert [(r.category, r.direction) for r in rules[-2:]] == [
        (categories.ACTIVITIES, "out"),
        (categories.REFUNDS, "in"),
    ]
    assert classify([_txn(name)], rules[-2:])[0].category == categories.ACTIVITIES
    assert classify([_txn("SUMUP XCAFÉ 111 X")], rules[-2:])[0].category == ""
    # the whole text must match: a reviewed name is not a substring rule
    assert classify([_txn(f"{name} ZURICH")], rules[-2:])[0].category == ""
    # ...but spaces the statement pads the text with do not count
    padded = _txn(f"{name}   ", counterparty=f" {name}  ")
    assert classify([padded], rules[-2:])[0].category == categories.ACTIVITIES


def test_a_transfer_category_makes_the_row_a_transfer(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_text(
        "rules:\n"
        "  - {match: 'own account', category: Own transfer}\n"
        "  - {match: 'cash machine', category: Withdrawals, kind: expense}\n"
        "  - {match: 'shop', category: Groceries}\n",
        encoding="utf-8",
    )
    rules = load_rules([path])
    rows = [
        _txn("to my own account", "-500", kind=Kind.EXPENSE),
        _txn("from my own account", "500", kind=Kind.INCOME),
        _txn("own account, exchanged", "-3", kind=Kind.FX),  # only income and expense change
        _txn("cash machine", "-100", kind=Kind.EXPENSE),  # what the rule says wins
        _txn("shop", "-20", kind=Kind.EXPENSE),
    ]
    assert [(t.category, t.kind) for t in classify(rows, rules)] == [
        (categories.OWN_TRANSFER, Kind.TRANSFER),
        (categories.OWN_TRANSFER, Kind.TRANSFER),
        (categories.OWN_TRANSFER, Kind.FX),
        (categories.WITHDRAWALS, Kind.EXPENSE),
        (categories.GROCERIES, Kind.EXPENSE),
    ]


def test_custom_transfer_categories_and_removed_extractor_categories(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_text(
        "rules:\n  - {match: 'wise', category: Wise top-up}\n",
        encoding="utf-8",
    )
    known = (*categories.SYSTEM, "wise_top_up")
    transfers = ("wise_top_up",)
    rules = between_people(load_rules([path], known), ANNA, transfers=transfers)
    rows = [
        _txn("Transfer to Wise", "-300", kind=Kind.EXPENSE),
        _txn("Transfer to Wise", "-300", counterparty="Anna Meier", kind=Kind.EXPENSE),
        # Extractor gave revolut_top_up, which the user removed: cleared and sent to review.
        _txn("Revolut top-up", "-100", kind=Kind.TRANSFER, category=categories.REVOLUT_TOP_UP),
        # Extractor gave wise, which matched a user rule after clearing its removed category.
        _txn("Wise funding", "-50", kind=Kind.TRANSFER, category=categories.REVOLUT_TOP_UP),
    ]
    classified = classify(rows, rules, transfers=transfers, known=known)
    assert [(t.category, t.kind) for t in classified] == [
        ("wise_top_up", Kind.TRANSFER),
        ("", Kind.EXPENSE),
        ("", Kind.TRANSFER),
        ("wise_top_up", Kind.TRANSFER),
    ]


def test_an_appended_rule_loads_whatever_characters_the_name_holds(tmp_path: Path) -> None:
    path = tmp_path / "rules.local.yaml"
    # A name encoded twice in the statement holds characters YAML refuses raw.
    name = "B\u00c3\x96R \x7f\ufffe"
    append_rule(path, name, "out", categories.PUBLIC_TRANSPORT)
    rules = load_rules([path])
    assert classify([_txn(name)], rules)[0].category == categories.PUBLIC_TRANSPORT
    assert classify([_txn("B\u00c3R")], rules)[0].category == ""


ANNA = (re.compile("ANNA MEIER", re.IGNORECASE),)


def test_each_person_has_a_rules_file_of_their_own_read_first(tmp_path: Path) -> None:
    shared = _rules(
        tmp_path,
        "rules:\n"
        "  - {match: 'from lukas meier', category: Revolut top-up}\n"
        "  - {match: 'konsum', category: Groceries}\n",
    )
    hers = personal_file(shared, "Anna")
    assert hers == tmp_path / "rules.anna.yaml"
    hers.write_text("rules:\n  - {match: 'from lukas meier', category: Refunds}\n", "utf-8")
    rows = [_txn("Transfer from LUKAS MEIER", "50", kind=Kind.INCOME), _txn("Konsum")]
    his = classify(rows, load_rules([personal_file(shared, "Lukas"), shared]))
    assert [t.category for t in his] == [categories.REVOLUT_TOP_UP, categories.GROCERIES]
    her = classify(rows, load_rules([hers, shared]))
    assert [(t.category, t.kind) for t in her] == [
        (categories.REFUNDS, Kind.INCOME),
        (categories.GROCERIES, Kind.EXPENSE),
    ]


def test_no_rule_makes_a_transfer_of_money_from_the_other_person(tmp_path: Path) -> None:
    text = (
        "rules:\n"
        "  - {match: 'revolut', category: Revolut top-up}\n"
        "  - {match: 'exchanged', category: Own transfer}\n"
        "  - {match: 'anna', category: Refunds}\n"
    )
    rules = between_people(load_rules([_rules(tmp_path, text)]), ANNA)
    rows = [
        _txn("REVOLUT LTD, London", "-200"),
        _txn("REVOLUT LTD, London", "-200", counterparty="12345, Anna Meier"),
        _txn("Exchanged, ref Anna Meier", "-3", kind=Kind.FX),  # not income or an expense
    ]
    assert [(t.category, t.kind) for t in classify(rows, rules)] == [
        (categories.REVOLUT_TOP_UP, Kind.TRANSFER),
        (categories.REFUNDS, Kind.EXPENSE),
        (categories.OWN_TRANSFER, Kind.FX),
    ]


@pytest.mark.parametrize(
    ("existing", "expected"),
    [
        (None, 'rules:\n  - {match: "(?m)^KIOSK$", category: "Gifts", direction: out}\n'),
        ("rules: []\n", 'rules:\n  - {match: "(?m)^KIOSK$", category: "Gifts", direction: out}\n'),
        (
            "# mine\nrules:\n  - {match: 'KIOSK', category: Groceries}\n",
            (
                '# mine\nrules:\n  - {match: "(?m)^KIOSK$", category: "Gifts", direction: out}\n'
                "  - {match: 'KIOSK', category: Groceries}\n"
            ),
        ),
    ],
)
def test_a_rule_can_be_put_before_the_ones_already_there(
    tmp_path: Path, existing: str | None, expected: str
) -> None:
    path = tmp_path / "rules.yaml"
    if existing is not None:
        path.write_text(existing, encoding="utf-8")
    append_rule(path, "KIOSK", "out", "Gifts", first=True)  # as the app writes it
    assert path.read_text(encoding="utf-8") == expected
    assert load_rules([path])[0].category == categories.GIFTS  # the first to match wins


def test_unmatched_takes_only_expenses_and_income_no_rule_matched() -> None:
    rows = (
        _txn("A SHOP"),
        _txn("A SALARY", "100", kind=Kind.INCOME),
        _txn("DEPOSIT", "1000", kind=Kind.TRANSFER),  # left blank on purpose: review
        _txn("A BAR", category=categories.EATING_OUT),
        _txn("CARD BILL", kind=Kind.INTERNAL),
    )
    filled = unmatched(rows, categories.UNSORTED)
    assert [t.category for t in filled] == [
        categories.UNSORTED,
        categories.UNSORTED,
        "",
        categories.EATING_OUT,
        "",
    ]
    assert [t.kind for t in filled] == [t.kind for t in rows]
    assert uncategorized(filled) == (rows[2],)


def test_unsorted_is_a_built_in_category_for_expenses_and_income() -> None:
    assert categories.UNSORTED in categories.EXPENSE_GROUPS[categories.UNSORTED]
    assert categories.UNSORTED in categories.INCOME_LEAVES


@pytest.mark.parametrize("named", ["Spesa", "Groceries", categories.GROCERIES])
def test_a_rule_names_its_category_by_italian_name_english_label_or_key(
    tmp_path: Path, named: str
) -> None:
    rules = load_rules([_rules(tmp_path, f"rules:\n  - {{match: konsum, category: {named}}}\n")])
    assert classify([_txn("KONSUM 12")], rules)[0].category == categories.GROCERIES


def test_option_tab_cannot_be_set_in_instruments_yaml_or_mismatched_with_contract(
    tmp_path: Path,
) -> None:
    with pytest.raises(ConfigError, match="unknown tab 'Options'"):
        load_instruments(_rules(tmp_path, "instruments:\n  ACME: {tab: Options}\n"))

    opt = OptionContract("NQ", date(2026, 10, 16), Decimal(21500), "put", Decimal(20))
    opt_trade = SecurityTrade.from_transaction(
        _txn("Sell NQ put", "910", kind=Kind.SECURITY_TRADE, account="IBKR USD"),
        ticker="NQ 16OCT26 21500 P",
        quantity=Decimal(-1),
        price=Decimal("45.5"),
        cost=Decimal(-910),
        asset_tab="Options",
        option=opt,
    )
    opt_holding = Holding(
        "IBKR USD",
        "NQ 16OCT26 21500 P",
        "USD",
        Decimal(-1),
        Decimal("40.25"),
        Decimal(-805),
        "Options",
        option=opt,
    )
    # Overriding an option's tab to a non-option asset class is rejected before staging.
    override_stocks = {"NQ 16OCT26 21500 P": Instrument(tab="Stocks")}
    with pytest.raises(ConfigError, match="option contract cannot be mapped to tab 'Stocks'"):
        resolve_instruments([opt_trade], override_stocks)
    with pytest.raises(ConfigError, match="option contract cannot be mapped to tab 'Stocks'"):
        resolve_holding(opt_holding, override_stocks)

    # Non-option rows carrying asset_tab="Options" without OptionContract are also rejected.
    bad_trade = SecurityTrade.from_transaction(
        _txn("Buy ACME", "-100", kind=Kind.SECURITY_TRADE, account="IBKR USD"),
        ticker="ACME",
        quantity=Decimal(1),
        price=Decimal(100),
        cost=Decimal(100),
        asset_tab="Options",
    )
    bad_holding = Holding(
        "IBKR USD", "ACME", "USD", Decimal(1), Decimal(100), Decimal(100), "Options"
    )
    with pytest.raises(ConfigError, match="tab 'Options' requires option contract metadata"):
        resolve_instruments([bad_trade], {})
    with pytest.raises(ConfigError, match="tab 'Options' requires option contract metadata"):
        resolve_holding(bad_holding, {})

    # Valid option rows pass when instruments.yaml does not override tab.
    [resolved_trade] = resolve_instruments(
        [opt_trade], {"NQ 16OCT26 21500 P": Instrument(ticker="NQ_PUT")}
    )
    assert isinstance(resolved_trade, SecurityTrade)
    assert (resolved_trade.asset_tab, resolved_trade.ticker, resolved_trade.option) == (
        "Options",
        "NQ_PUT",
        opt,
    )
    resolved_holding = resolve_holding(opt_holding, {})
    assert (resolved_holding.asset_tab, resolved_holding.option) == ("Options", opt)


def test_upsert_and_remove_instruments_preserve_comments_and_unquoted_dates(tmp_path: Path) -> None:
    path = tmp_path / "instruments.yaml"
    # Creating a brand new instruments.yaml when absent works cleanly.
    created = upsert_instrument(
        path,
        " 912797ZZ1 ",
        Instrument(tab="Bonds", maturity=date(2026, 12, 24)),
    )
    assert created == {"912797ZZ1": Instrument(tab="Bonds", maturity=date(2026, 12, 24))}
    text = path.read_text(encoding="utf-8")
    assert "maturity: 2026-12-24\n" in text
    assert "'2026-12-24'" not in text

    # Preserves header comments and edits/renames in place.
    path.write_text(
        "# Instrument metadata\ninstruments:\n"
        "  WIDG: {tab: ETFs, price_symbol: WIDG.DE}\n"
        "  OLDW: {ticker: WIDG}\n"
        "# Footer comment\n",
        encoding="utf-8",
    )
    updated = upsert_instrument(
        path,
        "NEWW",
        Instrument(tab="Stocks", ticker="WIDG", price_symbol="WIDG.SW"),
        previous_symbol="OLDW",
    )
    assert list(updated) == ["WIDG", "NEWW"]
    assert updated["NEWW"] == Instrument(tab="Stocks", ticker="WIDG", price_symbol="WIDG.SW")
    saved_text = path.read_text(encoding="utf-8")
    assert "# Instrument metadata\n" in saved_text
    assert "# Footer comment\n" in saved_text

    # Removing an entry leaves the rest intact; removing all leaves `instruments: {}`.
    remaining = remove_instrument(path, "WIDG")
    assert list(remaining) == ["NEWW"]
    assert remove_instrument(path, "NEWW") == {}
    assert read_instruments(path) == {}
    # `add_maturities` works cleanly after emptying to `instruments: {}`.
    add_maturities(path, {"912797YY2": date(2027, 2, 9)})
    assert load_instruments(path)["912797YY2"].maturity == date(2027, 2, 9)


def test_instrument_validation_errors_and_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for bad_sym in ("", "  ", "BAD\nSYM", 123):
        with pytest.raises(ConfigError):
            normalize_instrument_symbol(bad_sym)

    for kwargs in (
        {"tab": "Crypto"},
        {"tab": 123},
        {"ticker": "BAD\x00"},
        {"price_symbol": "BAD SYM"},
        {"price_symbol": "BAD\nSYM"},
        {"maturity": "20261224"},
        {"maturity": "soon"},
        {"maturity": 20261224},
        {"maturity": datetime(2026, 12, 24, tzinfo=UTC)},
        {},  # all metadata fields empty
    ):
        with pytest.raises(ConfigError):
            normalize_instrument("ACME", **kwargs)

    # load_instruments rejects datetime maturities and non-mapping entries.
    with pytest.raises(ConfigError, match="maturity must be a date"):
        load_instruments(_rules(tmp_path, "instruments:\n  B: {maturity: 2026-12-24T00:00:00Z}\n"))
    with pytest.raises(ConfigError, match="expected a mapping"):
        load_instruments(_rules(tmp_path, "instruments:\n  B: just-text\n"))

    # Duplicate symbol / unknown previous_symbol / unknown remove target fail without touching disk.
    path = tmp_path / "instruments.yaml"
    upsert_instrument(path, "ACME", Instrument(tab="Stocks"))
    upsert_instrument(path, "WIDG", Instrument(tab="ETFs"))
    before = path.read_text(encoding="utf-8")
    with pytest.raises(ConfigError, match="already listed"):
        upsert_instrument(path, "ACME", Instrument(tab="ETFs"))
    with pytest.raises(ConfigError, match="not listed"):
        upsert_instrument(path, "NEW", Instrument(tab="ETFs"), previous_symbol="GHOST")
    with pytest.raises(ConfigError, match="already listed"):
        upsert_instrument(path, "WIDG", Instrument(tab="ETFs"), previous_symbol="ACME")
    with pytest.raises(ConfigError, match="not listed"):
        remove_instrument(path, "GHOST")
    assert path.read_text(encoding="utf-8") == before

    # Missing parent directory fails cleanly.
    with pytest.raises(ConfigError, match="parent folder"):
        upsert_instrument(tmp_path / "nope" / "instruments.yaml", "ACME", Instrument(tab="Stocks"))

    # Write failure rolls back byte-for-byte (and removes newly created files).
    def fail_write(target: Path, _text: str) -> None:
        target.write_text("corrupted", encoding="utf-8")
        msg = "disk full"
        raise OSError(msg)

    monkeypatch.setattr(yamlfiles, "write", fail_write)
    with pytest.raises(OSError, match="disk full"):
        upsert_instrument(path, "NEW", Instrument(tab="Stocks"))
    assert path.read_text(encoding="utf-8") == before

    fresh = tmp_path / "fresh.yaml"
    with pytest.raises(OSError, match="disk full"):
        upsert_instrument(fresh, "NEW", Instrument(tab="Stocks"))
    assert not fresh.exists()


def test_resolve_instruments_collects_every_missing_tab_and_undated_bill_together() -> None:
    trades = [
        _trade("ALFA"),
        _trade("BETA"),
        _trade("ALFA"),
        _trade("912797ZZ1", "Bonds"),
        _trade("912797XX3", "Bonds"),
        _trade("912797ZZ1", "Bonds"),
    ]
    with pytest.raises(UnknownInstrumentError) as error:
        resolve_instruments(trades, {})
    assert not isinstance(error.value, UnknownMaturityError)
    assert error.value.tickers == ("ALFA", "BETA")
    assert error.value.bills == ("912797ZZ1", "912797XX3")
    assert "ALFA, BETA: no asset tab" in str(error.value)
    assert "912797ZZ1, 912797XX3: no maturity date" in str(error.value)


def test_merge_instruments_merges_fields_preserves_comments_and_validates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "instruments.yaml"
    # Creates a new file cleanly when absent, with unquoted ISO dates.
    created = merge_instruments(
        path,
        tabs={" ALFA ": "Stocks"},
        maturities={"912797ZZ1": "2026-12-24"},
    )
    assert created == {
        "ALFA": Instrument(tab="Stocks"),
        "912797ZZ1": Instrument(maturity=date(2026, 12, 24)),
    }
    assert "maturity: 2026-12-24\n" in path.read_text(encoding="utf-8")

    # Merges into existing entries without wiping existing ticker/price_symbol/tab fields.
    path.write_text(
        "# Header comment\n"
        "instruments:\n"
        "  ALFA: {ticker: ALFA_X, price_symbol: ALFA.DE}\n"
        "  912797ZZ1: {tab: Bonds}\n"
        "# Footer comment\n",
        encoding="utf-8",
    )
    merged = merge_instruments(
        path,
        tabs={"ALFA": "ETFs", "BETA": "Bonds"},
        maturities={"912797ZZ1": date(2026, 12, 24), "BETA": "2027-03-15"},
    )
    assert merged["ALFA"] == Instrument(tab="ETFs", ticker="ALFA_X", price_symbol="ALFA.DE")
    assert merged["912797ZZ1"] == Instrument(tab="Bonds", maturity=date(2026, 12, 24))
    assert merged["BETA"] == Instrument(tab="Bonds", maturity=date(2027, 3, 15))
    text = path.read_text(encoding="utf-8")
    assert "# Header comment\n" in text
    assert "# Footer comment\n" in text

    # Validation failures never touch disk.
    before = text
    with pytest.raises(ConfigError, match="no instrument tabs or maturities"):
        merge_instruments(path)
    with pytest.raises(ConfigError, match="tab must be one of"):
        merge_instruments(path, tabs={"ALFA": "Crypto"})
    with pytest.raises(ConfigError, match="maturity must be a date"):
        merge_instruments(path, maturities={"912797ZZ1": ""})
    with pytest.raises(ConfigError, match="maturity must be a date"):
        parse_maturity("2026-02-30", "912797ZZ1")
    assert path.read_text(encoding="utf-8") == before

    # Rollback on write error.
    def fail_write(target: Path, _text: str) -> None:
        target.write_text("broken", encoding="utf-8")
        msg = "disk full"
        raise OSError(msg)

    monkeypatch.setattr(yamlfiles, "write", fail_write)
    with pytest.raises(OSError, match="disk full"):
        merge_instruments(path, tabs={"GAMMA": "Stocks"})
    assert path.read_text(encoding="utf-8") == before


def test_unpriced_instruments_validation_roundtrip_merge_and_symbols(tmp_path: Path) -> None:
    # Standalone unpriced: true and combinations with tab/ticker/maturity are valid.
    assert normalize_instrument("ACME.RTS", unpriced=True) == Instrument(unpriced=True)
    assert normalize_instrument(
        "OLDX", tab="Stocks", ticker="NEWX", maturity="2026-12-24", unpriced=True
    ) == Instrument(tab="Stocks", ticker="NEWX", maturity=date(2026, 12, 24), unpriced=True)

    # Reject non-bool unpriced, unpriced: false alone, and unpriced + price_symbol.
    for kwargs in (
        {"unpriced": "yes"},
        {"unpriced": 1},
        {"unpriced": None},
        {"unpriced": False},
        {"unpriced": True, "price_symbol": "ACME.DE"},
    ):
        with pytest.raises(ConfigError):
            normalize_instrument("ACME.RTS", **kwargs)

    for bad_yaml, match in (
        ("instruments:\n  A: {unpriced: 'yes'}\n", "unpriced must be true or false"),
        ("instruments:\n  A: {unpriced: 1}\n", "unpriced must be true or false"),
        ("instruments:\n  A: {unpriced: null}\n", "unpriced must be true or false"),
        (
            "instruments:\n  A: {unpriced: true, price_symbol: A.DE}\n",
            "cannot set both unpriced and price_symbol",
        ),
    ):
        with pytest.raises(ConfigError, match=match):
            load_instruments(_rules(tmp_path, bad_yaml))

    # Upsert writes unpriced: true cleanly, omits it when False, and preserves comments.
    path = tmp_path / "instruments.yaml"
    path.write_text("# Header\ninstruments: {}\n", encoding="utf-8")
    upsert_instrument(path, "ACME.RTS", Instrument(unpriced=True))
    upsert_instrument(path, "WIDG", Instrument(tab="ETFs"))
    text = path.read_text(encoding="utf-8")
    assert "# Header\n" in text
    assert "unpriced: true" in text
    assert "unpriced: false" not in text
    assert load_instruments(path) == {
        "ACME.RTS": Instrument(unpriced=True),
        "WIDG": Instrument(tab="ETFs"),
    }

    # merge_instruments preserves existing unpriced: true when adding tab/maturity.
    merged = merge_instruments(path, tabs={"ACME.RTS": "Stocks"})
    assert merged["ACME.RTS"] == Instrument(tab="Stocks", unpriced=True)
    assert load_instruments(path)["ACME.RTS"] == Instrument(tab="Stocks", unpriced=True)

    # unpriced_symbols includes renamed ticker unless that ticker has an explicit entry.
    mapping = {
        "ACME.RTS": Instrument(unpriced=True),
        "OLD1": Instrument(ticker="NEW1", unpriced=True),
        "OLD2": Instrument(ticker="NEW2", unpriced=True),
        "NEW2": Instrument(tab="Stocks"),
        "WIDG": Instrument(tab="ETFs"),
    }
    assert unpriced_symbols(mapping) == frozenset({"ACME.RTS", "OLD1", "NEW1", "OLD2"})


def test_classification_instrument_splice_and_maturity_edge_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # UnknownInstrumentError with only bills (no tickers).
    err = UnknownInstrumentError(bills=["912797ZZ1"])
    assert err.tickers == ()
    assert err.bills == ("912797ZZ1",)
    assert "912797ZZ1: no maturity date" in str(err)

    # Whitespace-only maturity parses to None.
    assert classification._parse_maturity("   ", "ACME") is None

    # _node_content_end handles block SequenceNode and _line_end handles trailing newline.
    rendered = "instruments:\n  ACME:\n    tab: Stocks\n"
    seq_text = "instruments:\n  - a\n  - b\n"
    assert classification._splice_instruments(seq_text, rendered, tmp_path / "i.yaml") == rendered
    assert classification._line_end("abc\n", 4) == 4

    # Empty and comment-only files.
    assert classification._splice_instruments("", rendered, tmp_path / "i.yaml") == rendered
    assert (
        classification._splice_instruments("# header", rendered, tmp_path / "i.yaml")
        == f"# header\n{rendered}"
    )

    # File with other top-level keys but no `instruments` key appends with a blank line.
    assert (
        classification._splice_instruments("other: 1", rendered, tmp_path / "i.yaml")
        == f"other: 1\n\n{rendered}"
    )

    # Indented `instruments` key preserves its indentation.
    indented = "  instruments:\n    OLD: {tab: ETFs}\n"
    spliced_indented = classification._splice_instruments(indented, rendered, tmp_path / "i.yaml")
    assert spliced_indented == "  instruments:\n    ACME:\n      tab: Stocks\n"

    # Malformed or unsupported YAML structures raise ConfigError.
    for bad_text, match in (
        ("[unclosed", "expected ',' or ']'"),
        ("- item\n", "expected a mapping"),
        ("{instruments: {}}\n", "flow-style"),
        ("instruments: {}\ninstruments: {}\n", "duplicate top-level key"),
        ("? instruments\n: {}\n", "cannot replace inline key"),
    ):
        with pytest.raises(ConfigError, match=match):
            classification._splice_instruments(bad_text, rendered, tmp_path / "i.yaml")

    # Non-UTF-8 existing instruments.yaml raises ConfigError without overwriting.
    bad_utf8 = tmp_path / "bad_utf8.yaml"
    bad_utf8.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigError):
        classification._write_instruments(bad_utf8, {"ACME": Instrument(tab="Stocks")})

    # Round-trip verification failure rolls back the write.
    rt_path = tmp_path / "rt.yaml"
    upsert_instrument(rt_path, "OLD", Instrument(tab="ETFs"))
    before_rt = rt_path.read_text(encoding="utf-8")
    monkeypatch.setattr(classification, "load_instruments", lambda _p: {})
    with pytest.raises(ConfigError, match="round-trip check failed"):
        classification._write_instruments(rt_path, {"ACME": Instrument(tab="Stocks")})
    assert rt_path.read_text(encoding="utf-8") == before_rt
