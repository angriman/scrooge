"""The JSON API for the frontend (`/app`), serialized via `web/wire.py`.

Read routes open the database read-only. A query field that cannot be read is a 400 with
`errors`, one sentence each; a figure that cannot be worked out (a rate that is missing)
leaves it `null` and says why in `errors`, with everything else the route shows.

The figures are in the currency the address names, else in the config's.
"""

from __future__ import annotations

import contextlib
import json
import secrets
import sqlite3
from collections.abc import Callable, Collection, Hashable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

import yaml
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import State, UploadFile
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from scrooge import (
    analysis,
    attention,
    benchmark,
    cashflow,
    categories,
    classification,
    closing,
    compare,
    configfile,
    context,
    costbasis,
    costs,
    debt,
    holding_detail,
    holding_returns,
    holds,
    marketdata,
    merchants,
    months,
    networth,
    overview,
    payouts,
    pensions,
    performance,
    portfolio,
    portfolio_performance,
    query,
    recap,
    recurring,
    report,
    router,
    settings,
    spending,
    staging,
    suggestions,
    together,
    typed,
)
from scrooge.classification import UnknownInstrumentError
from scrooge.errors import ConfigError
from scrooge.extractors import ocr
from scrooge.models import Kind, TypedHolding
from scrooge.storage import db, originals, store
from scrooge.storage import logos as store_logos
from scrooge.validation import ReconciliationError
from scrooge.web import cache, forms, wire
from scrooge.web import uploads as uploads_

_DIGEST = 12  # how much of a logo's digest its address carries, to change when the image does
LANGUAGE_COOKIE = "scrooge_language"
_T = TypeVar("_T")


def _cached(
    request: Request,
    key: Hashable,
    compute: Callable[[], _T],
    stamp: tuple[object, ...],
) -> _T:
    read_cache: cache.ReadCache | None = getattr(request.app.state, "cache", None)
    if read_cache is None:
        return compute()
    return read_cache.get_or_compute(stamp, key, compute)


def _market(
    request: Request,
    conn: sqlite3.Connection,
    stamp: tuple[object, ...],
) -> networth.MarketData:
    return _cached(request, ("market",), lambda: networth.load_market_data(conn), stamp)


def _valued(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    stamp: tuple[object, ...],
) -> networth.Valued | None:
    return _cached(
        request,
        ("valued", owner),
        lambda: networth.value(conn, owner, market=_market(request, conn, stamp)),
        stamp,
    )


def _rates(
    request: Request,
    conn: sqlite3.Connection,
    days: Sequence[date],
    stamp: tuple[object, ...],
) -> dict[str, list[Decimal]]:
    """Cached daily FX rates for a contiguous `days` span (`valued.days`)."""
    return _cached(
        request,
        ("rates", days[0], days[-1], len(days)),
        lambda: networth.rates_on(conn, days, market=_market(request, conn, stamp)),
        stamp,
    )


def _prepared_worth(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    stamp: tuple[object, ...],
) -> performance.Prepared:
    market = _market(request, conn, stamp)
    valued = _valued(request, conn, owner, stamp)
    rates = None if valued is None else _rates(request, conn, valued.days, stamp)
    return performance.Prepared(valued, rates, market)


def _query_result(
    request: Request,
    conn: sqlite3.Connection,
    wanted: query.Filter,
    stamp: tuple[object, ...],
) -> query.Result:
    return _cached(request, ("query", wanted), lambda: query.run(conn, wanted), stamp)


def _counted_rows(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    stamp: tuple[object, ...],
) -> tuple[cashflow.Counted, ...]:
    return _cached(request, ("counted", owner), lambda: tuple(cashflow.counted(conn, owner)), stamp)


def _recurrences(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    stamp: tuple[object, ...],
) -> tuple[query.Recurrence, ...]:
    return _cached(
        request,
        ("recurrences", owner),
        lambda: query.recurrences(
            _query_result(request, conn, query.Filter(owner=owner), stamp).rows
        ),
        stamp,
    )


def _recurring_view(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    currency: str,
    stamp: tuple[object, ...],
) -> recurring.Recurring:
    language = language_of(request)

    def compute() -> recurring.Recurring:
        query.check_names(conn, query.Filter(owner=owner))
        rows = _query_result(request, conn, query.Filter(owner=owner), stamp).rows
        groups = _recurrences(request, conn, owner, stamp)
        counted = _counted_rows(request, conn, owner, stamp)
        owners = {group.owner for group in groups}
        by_owner = {
            whose: counted if whose == owner else _counted_rows(request, conn, whose, stamp)
            for whose in owners
        }
        inputs = recurring.Inputs(
            rows,
            groups,
            counted,
            market=_market(request, conn, stamp),
            by_owner=by_owner,
        )
        return recurring.from_inputs(
            conn, inputs, owner=owner, currency=currency, language=language
        )

    return _cached(request, ("recurring", owner, currency, language), compute, stamp)


def _worth(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    currency: str,
    *,
    stamp: tuple[object, ...],
) -> networth.NetWorth:
    frozen: tuple[networth.FrozenAccount, ...] = request.app.state.frozen

    def compute() -> networth.NetWorth:
        valued = _valued(request, conn, owner, stamp)
        if valued is None:
            return networth.worth_of(conn, None, currency)
        rates = _rates(request, conn, valued.days, stamp)
        return networth.worth_of(conn, valued, currency, rates, frozen=frozen)

    return _cached(request, ("worth", owner, currency, frozen), compute, stamp)


def _checks(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    stamp: tuple[object, ...],
) -> tuple[networth.Check, ...]:
    def compute() -> tuple[networth.Check, ...]:
        valued = _valued(request, conn, owner, stamp)
        if valued is None:
            return ()
        rates = _rates(request, conn, valued.days, stamp)
        return networth.checks(conn, owner=owner, valued=valued, rates=rates)

    return _cached(request, ("checks", owner), compute, stamp)


def _overview_summary(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    currency: str,
    *,
    stamp: tuple[object, ...],
) -> overview.Overview:
    frozen: tuple[networth.FrozenAccount, ...] = request.app.state.frozen

    def compute() -> overview.Overview:
        valued = _valued(request, conn, owner, stamp)
        if valued is None:
            return overview.empty(conn, currency)
        rates = _rates(request, conn, valued.days, stamp)
        worth = _worth(request, conn, owner, currency, stamp=stamp)
        return overview.from_worth(conn, valued, worth, rates, top=overview.TOP)

    return _cached(request, ("overview", owner, currency, frozen), compute, stamp)


def language_of(request: Request) -> str:
    """The UI language the request asks for: query `lang`, then cookie, else English."""
    asked = request.query_params.get("lang") or request.cookies.get(LANGUAGE_COOKIE) or ""
    asked = asked.strip().lower()
    return asked if asked in categories.LABELS else categories.LANGUAGE


def logos(request: Request, conn: sqlite3.Connection) -> dict[str, str]:
    """Symbol -> the address of its logo, which changes with the image."""
    stamp = cache.db_stamp(request.app.state.database)
    digests = _cached(request, ("logo_digests",), lambda: store.logo_digests(conn), stamp)
    return {
        symbol: str(request.url_for("logo", symbol=symbol).include_query_params(v=digest[:_DIGEST]))
        for symbol, digest in digests.items()
    }


def _asked(request: Request) -> dict[str, str]:
    params = dict(request.query_params)
    params.setdefault("currency", request.app.state.currency)
    return params


def _refused(errors: tuple[str, ...]) -> Response:
    return JSONResponse({"errors": list(errors)}, 400)


def _instruments_file(request: Request) -> Path | None:
    """Where `instruments.yaml` lives for this app, if configured."""
    state = request.app.state
    if state.instruments_path is not None:
        return Path(state.instruments_path)
    if state.doctor_setup is not None:
        return Path(state.doctor_setup.instruments)
    if state.rules is not None:
        return Path(state.rules.shared).with_name("instruments.yaml")
    return None


def _unpriced_symbols(request: Request) -> frozenset[str]:
    """Symbols opted out of market prices in `instruments.yaml`; empty if absent or invalid."""
    path = _instruments_file(request)
    if path is None:
        return frozenset()
    try:
        return classification.unpriced_symbols(classification.read_instruments(path))
    except ConfigError:
        return frozenset()


def can_fetch_prices(request: Request) -> bool:
    """Whether missing closes, splits, dividends, and FX rates can be fetched from this app."""
    state = request.app.state
    return state.price_source is not None and not state.read_only


def price_freshness(
    request: Request,
    conn: sqlite3.Connection,
    *,
    stamp: tuple[object, ...] | None = None,
) -> marketdata.Freshness:
    """Cached market-data freshness matching `doctor._prices` for the current clock day."""
    state = request.app.state
    today = state.clock().date()
    unpriced = _unpriced_symbols(request)
    db_fingerprint = cache.db_stamp(state.database) if stamp is None else stamp
    return _cached(
        request,
        ("price_freshness", today, unpriced),
        lambda: marketdata.freshness(conn, today, networth.CURRENCIES, unpriced=unpriced),
        db_fingerprint,
    )


def prices_status_payload(
    request: Request,
    conn: sqlite3.Connection,
    *,
    stamp: tuple[object, ...] | None = None,
) -> wire.JSON:
    """Full market-data status payload shared across `/api/prices/status` and system settings."""
    state = request.app.state
    fresh = price_freshness(request, conn, stamp=stamp)
    refresh_state = store.read_market_refresh_state(conn)
    return wire.prices_status(
        config=state.prices_config,
        fresh=fresh,
        state=refresh_state,
        refreshing=bool(state.refresher.refreshing),
        editable=state.config_path is not None and not state.read_only,
        can_fetch=can_fetch_prices(request),
    )


def configured_owners(state: State) -> frozenset[str]:
    """People configured in `scrooge.yaml` (even before any statement is imported), or empty
    when running without config (e.g. a bare DB-only read-only replica)."""
    if state.imports is not None:
        return frozenset(state.imports.people)
    if state.rules is not None:
        return frozenset(state.rules.people)
    if state.doctor_setup is not None:
        return frozenset(state.doctor_setup.people)
    if state.config_path is not None:
        with contextlib.suppress(ConfigError):
            return frozenset(configfile.read_owners(state.config_path))
    return frozenset()


def _owner_state(request: Request, conn: sqlite3.Connection, owner: str | None) -> bool:
    """Return True when `owner` is configured in `scrooge.yaml` with no DB rows yet, False when
    `owner` is None or exists in SQLite's `owners` table, and raise `query.QueryError` for an
    unknown owner. Called before `_cached(...)` so live Settings -> People edits cannot serve
    stale cached views."""
    if owner is None or store.owner_id(conn, owner) is not None:
        return False
    if owner in configured_owners(request.app.state):
        return True
    msg = f"no owner named {owner!r}"
    raise query.QueryError(msg)


def _session_people(
    conn: sqlite3.Connection,
    configured: Collection[str],
    lines: Sequence[months.Coverage],
) -> list[wire.JSON]:
    """Union of DB owners and configured-but-empty owners, sorted by name."""
    by_name = {person.name: person for person in query.people(conn)}
    for name in configured:
        by_name.setdefault(name, query.Person(name, 0, None, None, 0, 0))
    return [
        wire.person(
            by_name[name],
            months.covered([line for line in lines if line.owner == name]),
        )
        for name in sorted(by_name)
    ]


def _session(request: Request) -> Response:
    """What every screen needs: who there is and up to which day each one's statements are
    all in, what the figures can be shown in, and what this app lets a browser do. `token` goes
    with every change sent, once there are any."""
    state = request.app.state
    stamp = cache.db_stamp(state.database)
    configured = configured_owners(state)
    with db.reading(state.database) as conn:
        lines = together.lines(conn)
        people = _session_people(conn, configured, lines)
        has_data = query.has_data(conn)
        fresh = price_freshness(request, conn, stamp=stamp)
        refresh_state = store.read_market_refresh_state(conn)
    prices_enabled = can_fetch_prices(request)
    return JSONResponse(
        {
            "people": people,
            "has_data": has_data,
            "currencies": list(networth.CURRENCIES),
            "currency": state.currency,
            "table_currencies": list(state.currencies),
            "default_owner": state.default_owner or None,
            "languages": list(categories.LANGUAGES),
            "language": language_of(request),
            "read_only": state.read_only,
            "signing": state.access is not None,
            # Whether a category chosen can be remembered as a rule for the next import.
            "rules": state.rules is not None,
            # Whether missing closes, splits and exchange rates can be fetched from here.
            "prices": prices_enabled,
            "price_freshness": wire.price_freshness(fresh, can_fetch=prices_enabled),
            "prices_status": wire.prices_status_summary(
                config=state.prices_config,
                state=refresh_state,
                refreshing=bool(state.refresher.refreshing),
            ),
            # Whose figures can be typed (`/api/accounts/typed`): the people the config names,
            # none over a copy or without the import page.
            "typing": [] if state.imports is None else list(state.imports.people),
            "token": state.token,
            "build": wire.build(state.build),
            "ui": wire.ui_preferences(
                state.ui,
                editable=state.config_path is not None and not state.read_only,
            ),
        }
    )


def _overview(request: Request) -> Response:
    """The first page's figures for `owner` (everyone without it) in `currency`."""
    asked = forms.networth_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    errors: list[str] = []
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        if _owner_state(request, conn, asked.owner):
            shown: overview.Overview | None = overview.empty(conn, asked.currency)
            checks: tuple[networth.Check, ...] = ()
        else:
            shown = wire.unless_rate_missing(
                errors,
                lambda: _overview_summary(request, conn, asked.owner, asked.currency, stamp=stamp),
                None,
            )
            checks = wire.unless_rate_missing(
                errors, lambda: _checks(request, conn, asked.owner, stamp), ()
            )
        found = logos(request, conn)
    return JSONResponse(
        {
            "overview": None if shown is None else wire.summary(shown),
            "checks": [wire.check(check) for check in checks],
            "logos": found,
            "errors": errors,
            "missing_rates": bool(errors),
        }
    )


def _networth(request: Request) -> Response:
    """Net worth day by day for `owner` in `currency`, cut by `by` (total, asset, owner or
    liquidity)."""
    asked = forms.networth_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    frozen: tuple[networth.FrozenAccount, ...] = request.app.state.frozen
    errors: list[str] = []
    rate_errors: list[str] = []
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        empty_owner = _owner_state(request, conn, asked.owner)
        if asked.by == "liquidity":
            errors += networth.frozen_notes(conn, frozen)
        if empty_owner:
            worth: networth.NetWorth | None = networth.worth_of(conn, None, asked.currency)
        else:
            worth = wire.unless_rate_missing(
                rate_errors,
                lambda: _worth(request, conn, asked.owner, asked.currency, stamp=stamp),
                None,
            )
    errors += rate_errors
    series = None if worth is None else wire.series(worth, asked.by)
    return JSONResponse({"series": series, "errors": errors, "missing_rates": bool(rate_errors)})


def _month(request: Request) -> Response:
    """One month (or year-to-date with `recap=ytd`) for `owner` in `currency`: `month`
    (`2026-10`), else the last one every account's statements cover. `month` is null when
    nothing is committed."""
    asked = forms.month_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    stamp = cache.db_stamp(request.app.state.database)
    frozen: tuple[networth.FrozenAccount, ...] = request.app.state.frozen

    def compute(conn: sqlite3.Connection) -> recap.Recap | None:
        worth = _worth(request, conn, asked.owner, asked.currency, stamp=stamp)
        if not worth.days:
            return None
        counted = _counted_rows(request, conn, asked.owner, stamp)
        market = _market(request, conn, stamp)
        return recap.from_worth(
            conn,
            worth,
            owner=asked.owner,
            month=asked.month,
            ytd=asked.ytd,
            counted_rows=counted,
            market=market,
        )

    with db.reading(request.app.state.database) as conn:
        if _owner_state(request, conn, asked.owner):
            shown: recap.Recap | None = None
        else:
            try:
                shown = _cached(
                    request,
                    ("month", asked.owner, asked.currency, asked.month, asked.ytd, frozen),
                    lambda: compute(conn),
                    stamp,
                )
            except networth.MissingRateError as exc:
                return JSONResponse(
                    {"month": None, "errors": [wire.sentence(exc)], "missing_rates": True}
                )
        label = store.category_labels(conn, language=language_of(request))
    month = None if shown is None else wire.month(shown, label)
    return JSONResponse({"month": month, "errors": [], "missing_rates": False})


@dataclass(frozen=True, slots=True)
class _AttentionData:
    people: tuple[query.Person, ...]
    lines: tuple[months.Coverage, ...]
    checks: tuple[networth.Check, ...]
    unsorted: tuple[attention.Uncategorised, ...]
    changed: attention.Changes | None
    unknown_cost: int
    errors: tuple[str, ...]


def _attention(request: Request) -> Response:
    """What waits for `owner`, or for everyone: statements staged and not committed, accounts
    whose statements end well before the person's others, lines of statements whose figures
    differ from those worked out here, rows still in the category of those no rule matched,
    holdings missing a cost basis, and, with `recurring=1`, recurring payments that went up or
    started lately, in `currency`: they read every committed row, which only the first page
    needs."""
    asked = forms.holdings_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    owner = asked.owner
    unmatched: str = request.app.state.unmatched
    want_recurring = request.query_params.get("recurring") == "1"
    lang = language_of(request)
    stamp = cache.db_stamp(request.app.state.database)

    def compute(conn: sqlite3.Connection) -> _AttentionData:
        errs: list[str] = []
        people = tuple(p for p in query.people(conn) if owner in (None, p.name))
        lines = together.lines(conn, owner)
        checks = wire.unless_rate_missing(errs, lambda: _checks(request, conn, owner, stamp), ())
        unsorted = attention.uncategorised(conn, owner, unmatched)
        unknown_cost = 0
        valued = _valued(request, conn, owner, stamp)
        if valued is not None:
            with contextlib.suppress(networth.MissingRateError):
                held = portfolio.positions_cached(
                    conn, valued, asked.currency, _market(request, conn, stamp)
                )
                unknown_cost = held.unknown_cost
        changed = (
            attention.changes(
                conn,
                owner=owner,
                currency=asked.currency,
                active=_recurring_view(request, conn, owner, asked.currency, stamp).active,
                market=_market(request, conn, stamp),
            )
            if want_recurring
            else None
        )
        errs += [] if changed is None else [wire.sentence(exc) for exc in changed.errors]
        return _AttentionData(people, lines, checks, unsorted, changed, unknown_cost, tuple(errs))

    with db.reading(request.app.state.database) as conn:
        if _owner_state(request, conn, owner):
            found = _AttentionData(
                (),
                (),
                (),
                (),
                attention.Changes(asked.currency, (), ()) if want_recurring else None,
                0,
                (),
            )
        else:
            found = _cached(
                request,
                ("attention", owner, asked.currency, unmatched, want_recurring),
                lambda: compute(conn),
                stamp,
            )
        label = store.category_labels(conn, language=lang)
    return JSONResponse(
        {
            **wire.needs_a_look(asked.currency, unmatched, found.unsorted, found.changed, label),
            "staged": [{"owner": p.name, "count": p.staged} for p in found.people if p.staged],
            "behind": [
                wire.account(line)
                for line, late in zip(found.lines, months.behind(found.lines), strict=True)
                if late
            ],
            "differ": sum(1 for check in found.checks if check.difference and not check.explained),
            "unknown_cost": found.unknown_cost,
            "errors": list(found.errors),
        }
    )


def _holdings(request: Request) -> Response:
    """What `owner`, or everyone, holds, in `currency`, and what each holding returned (one
    valuation serves both): `holdings` is null when nothing is committed, or a rate is missing
    (`errors` says which)."""
    asked = forms.holdings_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    today = request.app.state.clock().date()
    stamp = cache.db_stamp(request.app.state.database)

    def compute(conn: sqlite3.Connection) -> tuple[portfolio.Portfolio, holding_returns.Found]:
        market = _market(request, conn, stamp)
        valued = _valued(request, conn, asked.owner, stamp)
        held = portfolio.positions_cached(conn, valued, asked.currency, market, today)
        rates = None if valued is None else _rates(request, conn, valued.days, stamp)
        returned = holding_returns.run(conn, valued, held, rates=rates, market=market)
        return held, returned

    with db.reading(request.app.state.database) as conn:
        if _owner_state(request, conn, asked.owner):
            shown: wire.JSON | None = None
        else:
            try:
                held, returned = _cached(
                    request,
                    ("holdings", asked.owner, asked.currency, today),
                    lambda: compute(conn),
                    stamp,
                )
            except networth.MissingRateError as exc:
                return JSONResponse({"holdings": None, "logos": {}, "errors": [wire.sentence(exc)]})
            shown = wire.holdings(held, returned) if held.day else None
        found = logos(request, conn)
    return JSONResponse({"holdings": shown, "logos": found, "errors": []})


def _holding_detail(request: Request) -> Response:
    """One holding's daily value series in `currency` and latest committed transactions."""
    asked = forms.holding_detail_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    with db.reading(request.app.state.database) as conn:
        try:
            if _owner_state(request, conn, asked.owner):
                detail: holding_detail.Detail | None = None
            else:
                detail = holding_detail.run(
                    conn,
                    symbol=asked.symbol,
                    instrument_currency=asked.instrument_currency,
                    asset=asked.asset,
                    owner=asked.owner,
                    currency=asked.currency,
                    limit=asked.limit,
                )
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
        if detail is None:
            return JSONResponse({"errors": [f"No holding named {asked.symbol!r}."]}, 404)
        label = store.category_labels(conn, language=language_of(request))
        kept = _originals(request, conn, (row.file for row in detail.transactions))
    errors = (
        []
        if detail.series_error is None
        else [wire.sentence(networth.MissingRateError(detail.series_error))]
    )
    return JSONResponse({"detail": wire.holding_detail(detail, label, kept), "errors": errors})


@dataclass(frozen=True, slots=True)
class _CostRequest:
    owner: str
    account: str
    symbol: str
    currency: str | None
    cost: str
    basis: costbasis.Basis
    scope: costbasis.Scope
    day: date | None
    note: str


def _parse_cost_target(sent: dict[str, object] | None) -> tuple[str, str, str, str | None] | None:
    if sent is None:
        return None
    owner, account, symbol = sent.get("owner"), sent.get("account"), sent.get("symbol")
    currency = sent.get("currency")
    if (
        not isinstance(owner, str)
        or not isinstance(account, str)
        or not isinstance(symbol, str)
        or (currency is not None and not isinstance(currency, str))
    ):
        return None
    return owner, account, symbol, currency


def _parse_optional_day(raw: object, *, field: str = "date") -> tuple[date | None, str | None]:
    if raw is None or raw == "":
        return None, None
    if not isinstance(raw, str):
        return None, f'Send "{field}" as YYYY-MM-DD or null.'
    try:
        return date.fromisoformat(raw.strip()), None
    except ValueError:
        return None, f"{raw!r} is not a day like 2026-10-31."


def _parse_cost_modes(
    sent: dict[str, object],
) -> tuple[costbasis.Basis, costbasis.Scope] | str:
    raw_basis = sent.get("basis", "total")
    if raw_basis not in costbasis.BASES:
        return 'Send "basis" as "total" or "per_share".'
    raw_scope = sent.get("scope", "position")
    if raw_scope not in costbasis.SCOPES:
        return 'Send "scope" as "position" or "opening".'
    basis: costbasis.Basis = "per_share" if raw_basis == "per_share" else "total"
    scope: costbasis.Scope = "opening" if raw_scope == "opening" else "position"
    return basis, scope


def _parse_cost_request(sent: dict[str, object] | None) -> _CostRequest | str:
    target = _parse_cost_target(sent)
    if sent is None or target is None:
        return 'Send {"owner", "account", "symbol", "cost"} as JSON.'
    raw_cost = sent.get("cost")
    if not isinstance(raw_cost, str) or not raw_cost.strip():
        return 'Send "cost" as a decimal text string.'
    modes = _parse_cost_modes(sent)
    if isinstance(modes, str):
        return modes
    when, date_err = _parse_optional_day(sent.get("date"))
    if date_err is not None:
        return date_err
    raw_note = sent.get("note", "")
    if raw_note is not None and not isinstance(raw_note, str):
        return 'Send "note" as text.'
    basis, scope = modes
    owner, account, symbol, currency = target
    return _CostRequest(
        owner, account, symbol, currency, raw_cost, basis, scope, when, raw_note or ""
    )


async def _set_holding_cost(request: Request) -> Response:
    """Set or update the manual cost basis for a position:
    `{"owner", "account", "symbol", "currency"?, "cost", "basis"?, "scope"?, "date"?, "note"?}`."""
    sent = await _sent(request)
    parsed = _parse_cost_request(sent)
    if isinstance(parsed, str):
        return _refused((parsed,))
    state = request.app.state

    def act() -> costbasis.Entry:
        conn = db.connect(state.database)
        try:
            return costbasis.set_cost(
                conn,
                owner=parsed.owner,
                account=parsed.account,
                symbol=parsed.symbol,
                amount=parsed.cost,
                currency=parsed.currency,
                basis=parsed.basis,
                scope=parsed.scope,
                day=parsed.day,
                note=parsed.note,
                now=state.clock(),
            )
        finally:
            conn.close()

    try:
        entry = await run_in_threadpool(act)
    except costbasis.CostBasisError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({"entry": wire.cost_entry(entry), "errors": []})


def _holding_costs(request: Request) -> Response:
    """Every stored manual cost basis override of `owner` (or everyone), with holding status."""
    state = request.app.state
    owner = request.query_params.get("owner") or None
    entries: dict[str, classification.Instrument] = {}
    errors: list[str] = []
    if state.instruments_path is not None:
        try:
            entries = classification.read_instruments(state.instruments_path)
        except ConfigError as exc:
            errors.append(wire.sentence(exc))
    with db.reading(state.database) as conn:
        try:
            if _owner_state(request, conn, owner):
                listed: tuple[costbasis.DetailedEntry, ...] = ()
            else:
                listed = costbasis.list_detailed_costs(
                    conn,
                    owner=owner,
                    entries=entries,
                    show_options=state.ui.securities_show_options,
                )
        except (query.QueryError, costbasis.CostBasisError) as exc:
            return _refused((wire.sentence(exc),))
    return JSONResponse(
        {
            "costs": [wire.manual_cost(item) for item in listed],
            "errors": errors,
        }
    )


async def _clear_holding_cost(request: Request) -> Response:
    """Clear the manual cost basis override for a position (`{"owner", "account", "symbol",
    "currency"?}`) so it falls back to automatic FIFO lots."""
    sent = await _sent(request)
    target = _parse_cost_target(sent)
    if target is None:
        return _refused(('Send {"owner", "account", "symbol"} as JSON.',))
    owner, account, symbol, currency = target
    state = request.app.state

    def act() -> tuple[str, str]:
        conn = db.connect(state.database)
        try:
            return costbasis.clear_cost(
                conn, owner=owner, account=account, symbol=symbol, currency=currency
            )
        finally:
            conn.close()

    try:
        cleared_symbol, cleared_currency = await run_in_threadpool(act)
    except costbasis.CostBasisError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({"symbol": cleared_symbol, "currency": cleared_currency, "errors": []})


def _logos_now(request: Request) -> Response:
    with db.reading(request.app.state.database) as conn:
        found = logos(request, conn)
    return JSONResponse({"logos": found, "errors": []})


async def _set_logo(request: Request) -> Response:
    """Keep the image sent (`file`) as the logo of the instrument `symbol`, in place of any it
    had, and send every logo as it then is. Nothing is fetched: the image is the user's own."""
    _writable(request, request.headers.get("x-token", ""))
    try:
        async with request.form(max_files=1) as form:
            symbol = str(form.get("symbol", ""))
            part = form.get("file")
            image = await part.read() if isinstance(part, UploadFile) else b""
            name = (
                uploads_.name(part.filename)
                if isinstance(part, UploadFile) and part.filename
                else ""
            )
    except HTTPException as exc:
        return _refused((f"No logo was kept: {exc.detail}",))
    state = request.app.state

    def keep() -> None:
        conn = db.connect(state.database)
        try:
            store_logos.add(conn, symbol, image, name, state.clock())
        finally:
            conn.close()

    try:
        await run_in_threadpool(keep)
    except store_logos.LogoError as exc:
        return JSONResponse({"errors": [f"No logo was kept: {exc}."]}, 409)
    return _logos_now(request)


async def _remove_logo(request: Request) -> Response:
    """Forget the logo of the instrument `{"symbol"}`, and send every logo as it then is."""
    sent = await _sent(request)
    if sent is None:
        return _refused(('Send {"symbol": ...} as JSON.',))
    symbol = str(sent.get("symbol", ""))
    state = request.app.state

    def forget() -> None:
        conn = db.connect(state.database)
        try:
            store_logos.remove(conn, symbol)
        finally:
            conn.close()

    try:
        await run_in_threadpool(forget)
    except store_logos.LogoError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return _logos_now(request)


def _parse_logo_fetch_symbol(raw: bytes) -> tuple[str | None, str | None]:
    """Parse optional `{"symbol": "..."}` body for `/api/logos/fetch`; returns `(symbol, error)`."""
    if not raw.strip():
        return None, None
    try:
        sent = json.loads(raw)
    except ValueError:
        return None, 'Send {} or {"symbol": ...} as JSON.'
    if not isinstance(sent, dict):
        return None, 'Send {} or {"symbol": ...} as JSON.'
    if "symbol" not in sent:
        return None, None
    asked = sent["symbol"]
    if not isinstance(asked, str) or not asked.strip():
        return None, 'Send {"symbol": ...} as non-empty text.'
    return asked.strip(), None


async def _fetch_logos(request: Request) -> Response:
    """Fetch missing instrument logos, or refresh `{"symbol"}` alone, from keyless sources."""
    _writable(request, request.headers.get("x-token", ""))
    state = request.app.state
    if state.logo_source is None:
        raise HTTPException(404)
    symbol, problem = _parse_logo_fetch_symbol(await request.body())
    if problem is not None:
        return _refused((problem,))

    def fetch() -> marketdata.LogosFetched:
        typed_instruments = (
            classification.read_instruments(state.instruments_path)
            if state.instruments_path is not None
            else {}
        )
        symbols = {sym: entry.price_symbol for sym, entry in typed_instruments.items()}
        conn = db.connect(state.database)
        try:
            return marketdata.fetch_logos(
                conn,
                state.logo_source,
                now=state.clock(),
                symbol=symbol,
                symbols=symbols,
            )
        finally:
            conn.close()

    try:
        done = await run_in_threadpool(fetch)
    except (ConfigError, yaml.YAMLError, store_logos.LogoError) as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    with db.reading(state.database) as conn:
        found = logos(request, conn)
    return JSONResponse(
        {
            "logos": found,
            "fetched": list(done.fetched),
            "not_found": list(done.not_found),
            "errors": [wire.sentence(Exception(item)) for item in done.errors],
        }
    )


@dataclass(frozen=True, slots=True)
class _StatementsData:
    held: dict[tuple[str, str], holds.Holds]
    checks: tuple[networth.Check, ...]
    rows: tuple[together.Row, ...]
    coverage_lines: tuple[months.Coverage, ...]
    typed_by_account: dict[tuple[str, str], tuple[typed.Figure, ...]]
    manuals: tuple[typed.ManualAccount, ...]
    errors: tuple[str, ...]


def _statements_data(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    currency: str,
    stamp: tuple[object, ...],
) -> _StatementsData:
    def compute() -> _StatementsData:
        query.check_names(conn, query.Filter(owner=owner))
        errs: list[str] = []
        try:
            market = _market(request, conn, stamp)
            valued = _valued(request, conn, owner, stamp)
            held = holds.of(conn, valued, currency, market=market)
            checks = _checks(request, conn, owner, stamp)
        except networth.MissingRateError as exc:
            errs.append(wire.sentence(exc))
            held, checks = {}, ()
        rows = together.service_rows(conn, owner, held)
        coverage_lines = together.lines(conn, owner)
        typed_by_account = typed.figures(conn, owner)
        manuals = typed.manual_accounts(conn, owner)
        return _StatementsData(
            held, checks, rows, coverage_lines, typed_by_account, manuals, tuple(errs)
        )

    return _cached(request, ("statements", owner, currency), compute, stamp)


def _statements(request: Request) -> Response:
    """Every account a source feeds, of `owner` or of everyone: how far its statements go, what
    it holds now in `currency` (its cash by currency, its securities, its last month-ends:
    `holds`), the runs of days they cover and the statements themselves; the
    day every monthly account is covered to; and the statements' own balances against those
    worked out here. A broker's accounts in each currency are one account (`together`), with
    the names they are booked under (`parts`)."""
    asked = forms.holdings_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    state = request.app.state
    folder = originals.folder_of(state.database)
    stamp = cache.db_stamp(state.database)
    with db.reading(state.database) as conn:
        if _owner_state(request, conn, asked.owner):
            data = _StatementsData({}, (), (), (), {}, (), ())
        else:
            data = _statements_data(request, conn, asked.owner, asked.currency, stamp)
    held, checks, rows = data.held, data.checks, data.rows
    coverage_lines, typed_by_account, manuals = (
        data.coverage_lines,
        data.typed_by_account,
        data.manuals,
    )
    errors = list(data.errors)

    def listed(statement: months.Statement) -> wire.JSON:
        kept = originals.find(folder, statement.sha256, statement.filename)
        address = str(request.url_for("original", number=statement.id)) if kept else None
        return wire.statement(statement, address)

    def row(one: together.Row) -> wire.JSON:
        shown = wire.statements_account(
            one.line,
            one.behind,
            None if one.held is None else one.held.balance,
            one.spans,
            [listed(s) for s in one.statements],
        )
        figs = sorted(
            (f for part in one.parts for f in typed_by_account.get((one.line.owner, part), ())),
            key=lambda f: (-f.day.toordinal(), f.what, f.account, f.symbol or ""),
        )
        return {
            **shown,
            "holds": wire.account_holds(one.held),
            "parts": list(one.parts),
            "sub_accounts": [row(sub) for sub in one.sub_rows],
            "typed": [wire.typed_figure(f) for f in figs],
            "typable": typed.typable(
                one.line.source, unreconciled=any(not s.checked for s in one.statements)
            ),
        }

    accounts = [row(one) for one in rows]
    accounts.extend(
        wire.manual_account(
            manual,
            held.get((manual.owner, manual.account)),
            typed_by_account.get((manual.owner, manual.account), ()),
        )
        for manual in manuals
    )
    accounts.sort(key=lambda a: (str(a["owner"]), str(a["account"]), str(a["source"] or "")))
    return JSONResponse(
        {
            "currency": asked.currency,
            "covered": wire.day(months.covered(coverage_lines)),
            "total": wire.number(together.total(rows)),
            "accounts": accounts,
            "checks": [wire.check(check) for check in checks],
            "errors": errors,
        }
    )


_PAGE = 100  # rows sent at once, unless fewer or more (up to `_MOST`) are asked for
_MOST = 500


def _count(params: dict[str, str], name: str, default: int, most: int) -> int:
    text = params.get(name, "")
    return min(int(text), most) if text.isdecimal() and len(text) <= 6 else default


def _originals(
    request: Request, conn: sqlite3.Connection, numbers: Iterable[int | None]
) -> dict[int, str]:
    """Statement id -> the address its file is downloaded from, for those of `numbers` whose
    file is kept beside the database."""
    folder = originals.folder_of(request.app.state.database)
    kept: dict[int, str] = {}
    for number in {number for number in numbers if number is not None}:
        statement = months.statement(conn, number)
        if statement and originals.find(folder, statement.sha256, statement.filename):
            kept[number] = str(request.url_for("original", number=number))
    return kept


def _recurring_map(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    stamp: tuple[object, ...],
) -> dict[str, str]:
    def compute() -> dict[str, str]:
        ignored = store.dismissed_recurrence_ids(conn, owner)
        return {
            row.id: group.every
            for group in _recurrences(request, conn, owner, stamp)
            if group.id not in ignored
            for row in group.rows
        }

    return _cached(request, ("recurring_map", owner), compute, stamp)


def _spent_merchants(
    request: Request,
    conn: sqlite3.Connection,
    owner: str | None,
    stamp: tuple[object, ...],
) -> dict[str, str]:
    return _cached(
        request,
        ("spent_merchants", owner),
        lambda: {
            counted_row.id: spending.merchant(counted_row)
            for counted_row in _counted_rows(request, conn, owner, stamp)
            if spending.is_expense(counted_row)
        },
        stamp,
    )


def _transactions(request: Request) -> Response:
    """The committed rows that match the filter of the transactions page, newest first,
    `limit` of them from `offset`; what all that match add up to, in all and by category; how
    often each comes back; and what the filters can be set to."""
    params = dict(request.query_params)
    parsed = forms.transactions_filter(params)
    if parsed.errors:
        return _refused(parsed.errors)
    wanted = parsed.wanted
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        try:
            empty_owner = _owner_state(request, conn, wanted.owner)
            if empty_owner:
                result = query.run(conn, wanted, known_owners=configured_owners(request.app.state))
            else:
                result = _query_result(request, conn, wanted, stamp)
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
        every = {} if empty_owner else _recurring_map(request, conn, wanted.owner, stamp)
        found = query.choices(conn, wanted.owner, language=language_of(request))
        ranks = store.category_ranks(conn)
        offset = _count(params, "offset", 0, len(result.rows))
        limit = _count(params, "limit", _PAGE, _MOST)
        newest = result.rows[::-1][offset : offset + limit]
        kept = _originals(request, conn, (row.file for row in newest))
        spent_merchants = _spent_merchants(request, conn, wanted.owner, stamp) if newest else {}
    return JSONResponse(
        {
            "count": len(result.rows),
            "offset": offset,
            "totals": [wire.transaction_total(s) for s in result.totals],
            "by_category": [
                {
                    "key": c.name,
                    "name": found.label(c.name),
                    "currency": c.currency,
                    "count": c.count,
                    "total": wire.number(c.total),
                }
                for c in query.by_category(result.rows, ranks)
            ],
            "rows": [
                wire.transaction(
                    row,
                    every.get(row.id),
                    found.label,
                    None if row.file is None else kept.get(row.file),
                    spent_merchants.get(row.id),
                )
                for row in newest
            ],
            "choices": wire.choices(found),
            "kinds": [kind.value for kind in Kind],
            "errors": [],
        }
    )


def _origin_and_token(request: Request, token: str) -> None:
    """Refuse a request sent from another site or without the token of these pages."""
    state = request.app.state
    origin = request.headers.get("origin", "null")
    if origin != "null" and urlsplit(origin).hostname not in state.hosts:
        raise HTTPException(403)
    if not secrets.compare_digest(token.encode(), state.token.encode()):
        raise HTTPException(403)


def _writable(request: Request, token: str) -> None:
    """Refuse a change sent from another site, without the token of these pages, or to a copy
    that is only shown here."""
    _origin_and_token(request, token)
    if request.app.state.read_only:
        raise HTTPException(403)


async def _choose_language(request: Request) -> Response:
    """Remember the UI language chosen in a browser cookie (`{"language": "it"}`)."""
    _origin_and_token(request, request.headers.get("x-token", ""))
    try:
        sent = await request.json()
    except ValueError:
        sent = None
    if not isinstance(sent, dict):
        return _refused(('Send {"language": "en" | "it"} as JSON.',))
    chosen = str(sent.get("language", "")).strip().lower()
    if chosen not in categories.LABELS:
        return _refused((f"Unknown language: {chosen!r}.",))
    response = JSONResponse({"language": chosen, "errors": []})
    response.set_cookie(LANGUAGE_COOKIE, chosen, path="/", samesite="lax")
    return response


async def _sent(request: Request) -> dict[str, object] | None:
    """The JSON object a change sends, once it is known to come from these pages (`_writable`
    with its `X-Token`); None when it is no JSON object."""
    _writable(request, request.headers.get("x-token", ""))
    try:
        sent = await request.json()
    except ValueError:
        return None
    return sent if isinstance(sent, dict) else None


def _categorize_items(raw_items: object) -> list[tuple[str, list[str]]] | str:
    """Parse `items: [{"owner", "id"}, ...]` grouped by owner in insertion order."""
    if not isinstance(raw_items, list) or not raw_items:
        return 'Send "items" as a non-empty list of {"owner", "id"} objects.'
    by_owner: dict[str, list[str]] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            return 'Send "items" as a non-empty list of {"owner", "id"} objects.'
        owner, row_id = item.get("owner"), item.get("id")
        if (
            not isinstance(owner, str)
            or not owner.strip()
            or not isinstance(row_id, str)
            or not row_id.strip()
        ):
            return 'Send each item with non-empty text "owner" and "id".'
        by_owner.setdefault(owner, []).append(row_id)
    return [(owner, list(dict.fromkeys(row_ids))) for owner, row_ids in by_owner.items()]


def _categorize_groups(sent: dict[str, object]) -> list[tuple[str, list[str]]] | str:
    """Parse either `{"items": [{"owner", "id"}], ...}` or legacy `{"owner", "ids", ...}`."""
    has_items, has_ids = "items" in sent, "ids" in sent
    if has_items and has_ids:
        return 'Send either "items" or "ids", not both.'
    if has_items:
        return _categorize_items(sent.get("items"))
    listed = sent.get("ids")
    if not isinstance(listed, list):
        return "Send the owner, the ids of the rows and the category as JSON."
    return [(str(sent.get("owner", "")), [str(row) for row in listed])]


_CATEGORY_RULE_ACTIONS = frozenset({"none", "update", "add"})


def _rule_shared(state: State) -> list[Path]:
    if state.rules is None:
        return []
    return list(state.imports.rules) if state.imports is not None else [state.rules.shared]


def _rule_categories_file(state: State) -> Path | None:
    return None if state.rules is None else state.rules.shared.with_name(categories.FILE)


def _rule_context(state: State, conn: sqlite3.Connection) -> settings.RuleContext:
    return settings.RuleContext(
        conn=conn,
        database=state.database,
        shared=_rule_shared(state),
        people={} if state.rules is None else state.rules.people,
        now=state.clock(),
        unmatched=state.unmatched,
    )


def _category_preview(request: Request) -> Response:
    """Read-only preview of changing one committed transaction's category:
    `GET /api/transactions/category/preview?id=<id>&owner=<owner>`."""
    txn_id = request.query_params.get("id", "").strip()
    owner = request.query_params.get("owner", "").strip()
    if not txn_id or not owner:
        return _refused(('Send "id" and "owner" query parameters.',))
    state = request.app.state
    shared = _rule_shared(state)
    people = {} if state.rules is None else state.rules.people
    editable = state.rules is not None and not state.read_only
    with db.reading(state.database) as conn:
        try:
            preview = settings.preview_category_change(
                conn,
                owner=owner,
                txn_id=txn_id,
                shared=shared,
                people=people,
                categories_file=_rule_categories_file(state),
                editable=editable,
            )
        except settings.SettingsError as exc:
            return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
        if preview is None:
            return JSONResponse({"errors": ["Transaction not found."]}, 404)
        label = store.category_labels(conn, language=language_of(request))
    return JSONResponse({**wire.category_preview(preview, label), "errors": []})


def _parse_rule_seen(raw_rule: object, state: State) -> settings.Seen | tuple[int, str]:
    if not isinstance(raw_rule, dict):
        return 400, 'Send "rule" as {"file", "position", "version"}.'
    file_key, position, version = (
        raw_rule.get("file"),
        raw_rule.get("position"),
        raw_rule.get("version"),
    )
    if (
        not isinstance(file_key, str)
        or not file_key.strip()
        or not isinstance(position, int)
        or isinstance(position, bool)
        or position < 1
        or not isinstance(version, str)
        or not version.strip()
    ):
        return 400, 'Send "rule" with text "file", positive integer "position", and text "version".'
    if state.rules is None:
        return 409, "No rules file is configured."
    files = settings.rule_files(_rule_shared(state), list(state.rules.people), None)
    found = next((file for file in files if file.key == file_key), None)
    if found is None:
        return 400, f"There is no rules file {file_key} here."
    return settings.Seen(found.path, position, version)


@dataclass(frozen=True, slots=True)
class _CategorizeOptions:
    apply_matching: bool
    direction: str | None
    raw_action: str | None
    raw_rule: object


def _parse_categorize_options(sent: dict[str, object]) -> _CategorizeOptions | str:
    raw_apply = sent.get("apply_matching", False)
    if not isinstance(raw_apply, bool):
        return 'Send "apply_matching" as true or false.'
    raw_dir = sent.get("direction")
    if raw_dir is not None and (not isinstance(raw_dir, str) or raw_dir not in settings.DIRECTIONS):
        return 'Send "direction" as "", "in" or "out".'
    raw_action = sent.get("rule_action")
    if raw_action is not None and (
        not isinstance(raw_action, str) or raw_action not in _CATEGORY_RULE_ACTIONS
    ):
        return 'Send "rule_action" as "none", "update" or "add".'
    return _CategorizeOptions(raw_apply, raw_dir, raw_action, sent.get("rule"))


def _resolve_rule_for_action(
    action: str, raw_rule: object, state: State
) -> settings.Seen | tuple[int, str] | None:
    if action == "update":
        return _parse_rule_seen(raw_rule, state)
    if raw_rule is not None:
        return 400, 'Send "rule" only when "rule_action" is "update".'
    if action == "add" and state.rules is None:
        return 409, "No rules file is configured."
    return None


def _resolve_category_change(
    sent: dict[str, object],
    groups: list[tuple[str, list[str]]],
    opts: _CategorizeOptions,
    state: State,
) -> settings.CategoryChange | tuple[int, str] | None:
    """Return a single-row `CategoryChange` for extended/rule options, None for legacy/bulk
    `staging.categorize_many`, or `(status, message)` on invalid input."""
    if "items" in sent:
        has_extra = (
            opts.apply_matching
            or opts.raw_action not in (None, "none")
            or opts.direction is not None
            or opts.raw_rule is not None
        )
        return (
            (400, 'Bulk "items" cannot be combined with rule or matching options.')
            if has_extra
            else None
        )
    single_row = len(groups) == 1 and len(groups[0][1]) == 1
    action = (
        opts.raw_action
        if opts.raw_action is not None
        else "add"
        if (sent.get("remember") is True and state.rules is not None and single_row)
        else "none"
    )
    extended = (
        opts.apply_matching
        or opts.direction is not None
        or opts.raw_rule is not None
        or action != "none"
    )
    if not extended:
        return None
    if not single_row:
        return 400, "Send a single transaction id when applying to matching rows or changing rules."
    seen = _resolve_rule_for_action(action, opts.raw_rule, state)
    if isinstance(seen, tuple):
        return seen
    owner, ids = groups[0]
    return settings.CategoryChange(
        owner=owner,
        txn_id=ids[0],
        category=str(sent.get("category", "")),
        rule_action=action,
        apply_matching=opts.apply_matching,
        direction=opts.direction,
        rule=seen,
    )


async def _categorize(request: Request) -> Response:
    """Give committed rows of one or more people another category: either
    `{"owner", "ids", "category", "remember", "apply_matching"?, "direction"?, "rule_action"?,
    "rule"?}` or `{"items": [{"owner", "id"}], "category", "remember"?}`."""
    sent = await _sent(request)
    if sent is None:
        return _refused(("Send the owner, the ids of the rows and the category as JSON.",))
    groups = _categorize_groups(sent)
    if isinstance(groups, str):
        return _refused((groups,))
    opts = _parse_categorize_options(sent)
    if isinstance(opts, str):
        return _refused((opts,))
    state = request.app.state
    resolved = _resolve_category_change(sent, groups, opts, state)
    if isinstance(resolved, tuple):
        status, message = resolved
        body: wire.JSON = {"errors": [message]}
        if status == 409:
            body = {"changed": 0, **body}
        return JSONResponse(body, status)

    category = str(sent.get("category", ""))
    remember = sent.get("remember") is True and state.rules is not None

    def change() -> int:
        conn = db.connect(state.database)
        try:
            if resolved is not None:
                return settings.apply_transaction_category(
                    _rule_context(state, conn), resolved, _rule_categories_file(state)
                )
            batches = [
                (
                    owner,
                    [staging.Choice(ids, category, rule=remember, change=True)],
                    state.rules.of(owner) if remember and state.rules is not None else None,
                )
                for owner, ids in groups
            ]
            return staging.categorize_many(conn, batches, now=state.clock())
        finally:
            conn.close()

    try:
        changed = await run_in_threadpool(change)
    except (
        settings.SettingsError,
        staging.StagingError,
        store.UnknownCategoryError,
        ConfigError,
    ) as exc:
        return JSONResponse({"changed": 0, "errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({"changed": changed, "errors": []})


def _importable(request: Request) -> list[str]:
    """Who statements can be imported for: the people the config names. Nobody over a copy."""
    imports = request.app.state.imports
    if imports is None:
        raise HTTPException(404)
    return list(imports.people)


def _sources(_request: Request) -> Response:
    """Supported statement and pension certificate sources, plus local OCR availability."""
    return JSONResponse(
        {
            **wire.supported_sources(router.catalog(), ocr_available=ocr.is_available()),
            "errors": [],
        }
    )


def _staged(request: Request) -> Response:
    """What is staged for one person (the first one importable without `owner`), what a row
    can be given, and what this app can do about it."""
    state = request.app.state
    owners = _importable(request)
    fallback = state.default_owner if state.default_owner in owners else next(iter(owners), "")
    owner = request.query_params.get("owner") or fallback
    if owner not in owners:
        return _refused((f"{owner} is nobody the config names.",))
    with db.reading(state.database) as conn:
        staged = months.draft(conn, owner)
        found = query.choices(conn, owner, language=language_of(request))
        kept = _originals(request, conn, (file.id for file in staged.files))
        fallback_key = store.category_key(conn, state.unmatched or categories.UNSORTED)
        committed = sum(person.committed for person in query.people(conn))
    return JSONResponse(
        {
            "owners": owners,
            "owner": owner,
            **wire.draft(staged, found.label, kept),
            "choices": wire.choices(found),
            # What a new expense category can go under.
            "under": [found.label(group) for group in found.groups],
            "unmatched": found.label(fallback_key),
            "rules": state.rules is not None,
            "lookup": state.maturities is not None,
            "committed": committed,
            **wire.supported_sources(router.catalog(), ocr_available=ocr.is_available()),
            "errors": [],
        }
    )


def _instruments_editable(request: Request) -> bool:
    state = request.app.state
    return state.instruments_path is not None and not state.read_only


def _held_fields(request: Request, key: str | None, held: uploads_.Held) -> wire.JSON:
    state = request.app.state
    editable_key = key if _instruments_editable(request) else None
    body: wire.JSON = {
        "held": editable_key,
        "instruments": list(held.instruments),
        "bills": list(held.bills),
    }
    if held.bills:
        body["undated"] = {
            "bills": list(held.bills),
            "held": editable_key if (editable_key is not None and state.maturities) else None,
        }
    return body


def _blocked_instruments(
    request: Request,
    owner: str,
    uploads: list[tuple[str, bytes]],
    exc: UnknownInstrumentError,
) -> wire.JSON:
    if not exc.tickers and not exc.bills:
        return {}
    state = request.app.state
    held = uploads_.Held(
        owner,
        uploads,
        exc.bills,
        state.clock() + uploads_.HELD,
        instruments=exc.tickers,
    )
    key = uploads_.hold(state, held) if _instruments_editable(request) else None
    return _held_fields(request, key, held)


async def _stage(
    request: Request, owner: str, uploads: list[tuple[str, bytes]], notice: str | None = None
) -> Response:
    """Stage `uploads` for `owner`, and say what became of each file."""
    state = request.app.state
    try:
        done = await run_in_threadpool(uploads_.stage, state, owner, uploads)
    except UnknownInstrumentError as exc:
        return JSONResponse(
            {
                "errors": [f"Nothing was imported: {wire.sentence(exc)}"],
                "notice": notice,
                **_blocked_instruments(request, owner, uploads, exc),
            },
            409,
        )
    except uploads_.REFUSED as exc:
        body: wire.JSON = {
            "errors": [f"Nothing was imported: {wire.sentence(exc)}"],
            "notice": notice,
        }
        if notice is not None:
            body["held"] = None
        return JSONResponse(body, 409)
    return JSONResponse({"imported": wire.imported(done), "notice": notice, "errors": []})


async def _upload(request: Request) -> Response:
    """Stage the statements sent (`file`, as many as there are) for one person (`owner`):
    a file that fails stores nothing of itself and stops no other."""
    _writable(request, request.headers.get("x-token", ""))
    owners = _importable(request)
    try:
        async with request.form(max_files=uploads_.UPLOADS) as form:
            owner = str(form.get("owner", ""))
            sent = [part for part in form.getlist("file") if isinstance(part, UploadFile)]
            uploads = [
                (uploads_.name(part.filename), await part.read()) for part in sent if part.filename
            ]
    except HTTPException as exc:
        # A form the parser refuses, most often more files than one import takes.
        return _refused((f"Nothing was imported: {exc.detail}",))
    if owner not in owners:
        return _refused((f"{owner or 'Nobody'} is nobody the config names.",))
    if not uploads:
        return _refused(("Choose at least one file.",))
    return await _stage(request, owner, uploads)


async def _look_up(request: Request) -> Response:
    """Look up when the bills an import stopped on mature, write it down, and import the same
    files again: `{"held"}`, the key the import gave."""
    sent = await _sent(request)
    state = request.app.state
    _importable(request)
    if state.maturities is None:
        raise HTTPException(404)
    key = str((sent or {}).get("held", ""))
    try:
        held, notice = await run_in_threadpool(uploads_.look_up, state, key)
    except uploads_.LookupRefusedError as exc:
        body: wire.JSON = {"errors": [exc.message], "notice": exc.notice}
        if exc.held is not None:
            body.update(_held_fields(request, key, exc.held))
            body["lookup_failed"] = True
        else:
            body["held"] = None
        return JSONResponse(body, exc.status)
    return await _stage(request, held.owner, held.uploads, notice)


_RESOLVE_KEYS = frozenset({"held", "instruments", "maturities"})


def _string_map(raw: object) -> dict[str, str] | None:
    if raw is None:
        return {}
    if not isinstance(raw, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in raw.items()
    ):
        return None
    return dict(raw)


def _parse_resolve(
    sent: dict[str, object] | None,
) -> tuple[str, dict[str, str], dict[str, str]] | str:
    if sent is None:
        return 'Send {"held", "instruments", "maturities"} as JSON.'
    unknown = sorted(key for key in sent if key not in _RESOLVE_KEYS)
    if unknown:
        return f"Unknown resolve field(s): {', '.join(unknown)}."
    raw_held = sent.get("held")
    if not isinstance(raw_held, str) or not raw_held.strip():
        return "Send the held import token as text."
    tabs = _string_map(sent.get("instruments"))
    if tabs is None:
        return "Send 'instruments' as a mapping of ticker to asset tab."
    maturities = _string_map(sent.get("maturities"))
    if maturities is None:
        return "Send 'maturities' as a mapping of bill CUSIP to YYYY-MM-DD date."
    return raw_held.strip(), tabs, maturities


async def _resolve_import(request: Request) -> Response:
    """Save inline-resolved instrument tabs and/or T-bill maturities for a held import, write
    them into `instruments.yaml`, and stage the same files again."""
    sent = await _sent(request)
    state = request.app.state
    _importable(request)
    if not _instruments_editable(request):
        raise HTTPException(404)
    parsed = _parse_resolve(sent)
    if isinstance(parsed, str):
        return _refused((parsed,))
    key, tabs, maturities = parsed
    try:
        held, notice = await run_in_threadpool(uploads_.resolve, state, key, tabs, maturities)
    except uploads_.LookupRefusedError as exc:
        body: wire.JSON = {"errors": [exc.message], "notice": exc.notice}
        if exc.held is not None:
            body.update(_held_fields(request, key, exc.held))
        else:
            body["held"] = None
        return JSONResponse(body, exc.status)
    return await _stage(request, held.owner, held.uploads, notice)


class _RefusedError(Exception):
    """What was sent cannot be done; its message says why."""


class _CommitRefusedError(Exception):
    """The commit itself was refused after any category changes were applied."""


def _file_ids(sent: dict[str, object]) -> list[int] | None:
    """Optional `file_ids` list for a selective commit; None when omitted or null."""
    raw = sent.get("file_ids")
    if raw is None:
        return None
    if not isinstance(raw, list) or any(
        isinstance(item, bool) or not isinstance(item, int) for item in raw
    ):
        raise _RefusedError("Send file_ids as a list of statement ids.")
    return list(raw)


def _allow_uncategorized(sent: dict[str, object]) -> bool:
    """Optional `allow_uncategorized` boolean for filing remaining uncategorized rows under the
    configured `unmatched` category (or built-in `Uncategorized`) on commit."""
    raw = sent.get("allow_uncategorized", False)
    if not isinstance(raw, bool):
        raise _RefusedError("Send allow_uncategorized as a boolean.")
    return raw


def _defer_background(sent: dict[str, object]) -> bool:
    """Optional `defer_background` boolean suppressing post-commit price and logo refreshes."""
    raw = sent.get("defer_background", False)
    if not isinstance(raw, bool):
        raise _RefusedError("Send defer_background as a boolean.")
    return raw


def _choices(
    sent: dict[str, object], staged: months.Draft, conn: sqlite3.Connection
) -> list[staging.Choice]:
    """The categories chosen for staged rows, `[{"ids", "category", "rule"}]` (by label or key),
    as choices that give them: rows without one are given it, those with one have it
    changed."""
    rows = {row.id: row for row in staged.rows}
    chosen = sent.get("choices", [])
    if not isinstance(chosen, list) or not all(isinstance(c, dict) for c in chosen):
        raise _RefusedError("Send the choices as a list of rows and their category.")
    made: list[staging.Choice] = []
    for choice in chosen:
        listed = choice.get("ids")
        ids = [str(row) for row in listed] if isinstance(listed, list) else []
        if not ids or any(row not in rows for row in ids):
            raise _RefusedError("Those rows are not staged any more: load the page again.")
        category, rule = str(choice.get("category", "")), choice.get("rule") is True
        waiting = [row for row in ids if rows[row].waiting]
        key = store.category_key(conn, category)
        having = [row for row in ids if not rows[row].waiting and rows[row].category != key]
        if waiting:
            made.append(staging.Choice(waiting, category, rule=rule))
        if having:
            made.append(staging.Choice(having, category, rule=rule, change=True))
    return made


def rule_places(state: State) -> suggestions.Places | None:
    """Where the import reads its rules, and so where a rule offered goes; None when the app
    has nowhere to write one."""
    if state.rules is None:
        return None
    shared = list(state.imports.rules) if state.imports else [state.rules.shared]
    unmatched = state.imports.unmatched if state.imports else ""
    return suggestions.Places(shared, state.rules.people, unmatched)


def _offered(
    conn: sqlite3.Connection, state: State, owner: str, ids: list[str], language: str
) -> tuple[list[wire.JSON], str | None]:
    """The rules offered for the rows `ids` changed by hand, and why none could be, if so."""
    places = rule_places(state)
    if places is None or not ids:
        return [], None
    try:
        found = suggestions.suggest(conn, places, owner, ids)
    except (ConfigError, yaml.YAMLError) as exc:
        return [], f"No rule can be offered: {wire.sentence(exc)}"
    label = query.choices(conn, owner, language=language).label
    return [wire.suggestion(offered, label) for offered in found], None


async def _categorize_staged(request: Request) -> Response:
    """Give the categories chosen to staged rows of one person, all of them or none, and with
    `"commit": true` then commit everything staged (or only `"file_ids"` when given) for that
    person: `{"owner", "choices": [{"ids", "category", "rule"}], "commit", "file_ids",
    "allow_uncategorized"}`. Rows that had a category and were given another without a rule are
    answered with the rules to offer for them (`suggestions`, plan decision 56; `unoffered` says
    why there are none when the rules files cannot be read)."""
    sent = await _sent(request)
    owners = _importable(request)
    state = request.app.state
    if sent is None or str(sent.get("owner", "")) not in owners:
        return _refused(("Send whose rows they are and the categories chosen, as JSON.",))
    owner = str(sent["owner"])

    def apply() -> tuple[int, int | None, list[str], bool]:
        conn = db.connect(state.database)
        try:
            selected = _file_ids(sent)
            allow_uncat = _allow_uncategorized(sent)
            defer_bg = _defer_background(sent)
            made = _choices(sent, months.draft(conn, owner), conn)
            remember = None if state.rules is None else state.rules.of(owner)
            changed = (
                staging.categorize_all(
                    conn, owner=owner, choices=made, now=state.clock(), remember=remember
                )
                if made
                else 0
            )
            by_hand = [row for c in made if c.change and not c.rule for row in c.ids]
            if sent.get("commit") is not True:
                return changed, None, by_hand, defer_bg
            try:
                files, _ = staging.commit_with_copy(
                    conn,
                    state.database,
                    owner=owner,
                    now=state.clock(),
                    file_ids=selected,
                    allow_uncategorized=allow_uncat,
                    unmatched=state.unmatched,
                )
            except (
                staging.StagingError,
                ReconciliationError,
                store.UnknownCategoryError,
            ) as exc:
                raise _CommitRefusedError(f"Not committed: {wire.sentence(exc)}") from exc
            return changed, len(files), by_hand, defer_bg
        finally:
            conn.close()

    language = language_of(request)

    def offer(ids: list[str]) -> tuple[list[wire.JSON], str | None]:
        with db.reading(state.database) as conn:
            return _offered(conn, state, owner, ids, language)

    try:
        changed, committed, by_hand, defer_bg = await run_in_threadpool(apply)
    except (_RefusedError, _CommitRefusedError) as exc:
        return JSONResponse({"errors": [str(exc)]}, 409)
    except (staging.StagingError, store.UnknownCategoryError) as exc:
        return JSONResponse({"errors": [f"No category was set: {wire.sentence(exc)}"]}, 409)
    offered, unoffered = await run_in_threadpool(offer, by_hand)
    if committed and not defer_bg:
        state.refresher.schedule_post_commit()
    return JSONResponse(
        {
            "changed": changed,
            "committed": committed,
            "suggestions": offered,
            "unoffered": unoffered,
            "errors": [],
        }
    )


async def _add_rule(request: Request) -> Response:
    """Add the rule offered for a row whose category was changed by hand, first in its file
    (plan decision 56): `{"owner", "id"}`, the `id` of a suggestion. Answers the rule added."""
    sent = await _sent(request)
    owners = _importable(request)
    state = request.app.state
    places = rule_places(state)
    if places is None:  # nowhere to write it down for the next import
        raise HTTPException(404)
    if sent is None or str(sent.get("owner", "")) not in owners:
        return _refused(("Send whose row it is and the id of the row, as JSON.",))
    owner, row = str(sent["owner"]), str(sent.get("id", ""))

    language = language_of(request)

    def add() -> wire.JSON:
        with db.reading(state.database) as conn:
            added = suggestions.add(conn, places, owner, row)
            return wire.suggestion(added, query.choices(conn, owner, language=language).label)

    try:
        rule = await run_in_threadpool(add)
    except (suggestions.SuggestionError, ConfigError, yaml.YAMLError) as exc:
        return JSONResponse({"errors": [f"No rule was added: {wire.sentence(exc)}"]}, 409)
    return JSONResponse({"rule": rule, "errors": []})


def _parse_import_category(
    sent: dict[str, object] | None,
) -> tuple[str, str, str, str | None] | str:
    if sent is None:
        return "Send the name of the category and where it goes, as JSON."
    name = sent.get("name", "")
    side = sent.get("side", "")
    group = sent.get("group", "")
    new_group = sent.get("new_group")
    if not isinstance(name, str) or not isinstance(side, str) or not isinstance(group, str):
        return "Send 'name', 'side' and 'group' as text."
    if new_group is not None and not isinstance(new_group, str):
        return "Send 'new_group' as text."
    if new_group is not None and side != "expenses":
        return "Only expenses can create a new group."
    if new_group is not None and group.strip():
        return "Send either 'group' or 'new_group', not both."
    return name, side, group, new_group


def _resolve_import_group(group: str, new_group: str | None, language: str) -> str:
    if new_group is None:
        return group
    cleaned = " ".join(new_group.split())
    group_key = categories.key(cleaned)
    if not group_key:
        msg = "a group needs a name, with a letter or a digit"
        raise staging.StagingError(msg)
    if group_key in categories.SYSTEM_GROUPS:
        shown = categories.label(group_key, language=language)
        msg = f"{shown} is a built-in group: choose it from the group list instead"
        raise staging.StagingError(msg)
    return cleaned


async def _add_category(request: Request) -> Response:
    """One more category in the taxonomy, for every import from now on: `{"name", "side",
    "group", "new_group"?}`, an expense (`expenses`) under `group`, a new named group
    (`new_group`), or a group of its own, income (`income`), or between accounts (`transfer`)."""
    sent = await _sent(request)
    state = request.app.state
    _importable(request)
    if state.rules is None:  # nowhere to write it down for the next import
        raise HTTPException(404)
    parsed = _parse_import_category(sent)
    if isinstance(parsed, str):
        return _refused((parsed,))
    name, side, group, new_group = parsed
    language = language_of(request)

    def add() -> str:
        effective_group = _resolve_import_group(group, new_group, language)
        conn = db.connect(state.database)
        try:
            added = staging.add_category(
                conn,
                state.rules.shared.with_name(categories.FILE),
                name=name,
                side=side,
                group=effective_group,
                allow_new_group=True,
            )
        finally:
            conn.close()
        return added.name

    try:
        added_name = await run_in_threadpool(add)
    except (staging.StagingError, ConfigError) as exc:
        return JSONResponse({"errors": [f"No category was added: {wire.sentence(exc)}"]}, 409)
    return JSONResponse({"name": added_name, "errors": []})


def _discard_ids(sent: dict[str, object]) -> list[int] | None:
    """Statement ids to discard, or None for all staged statements of the owner."""
    all_staged = sent.get("all")
    raw_ids = sent.get("ids")
    if all_staged is not None and not isinstance(all_staged, bool):
        raise _RefusedError('Send "all": true or a non-empty list of statement "ids".')
    if all_staged is True:
        if raw_ids is not None:
            raise _RefusedError('Send either "all": true or "ids", not both.')
        return None
    if (
        not isinstance(raw_ids, list)
        or not raw_ids
        or any(isinstance(item, bool) or not isinstance(item, int) for item in raw_ids)
    ):
        raise _RefusedError('Send "all": true or a non-empty list of statement "ids".')
    return list(raw_ids)


async def _discard_staged(request: Request) -> Response:
    """Remove selected staged statements (`{"owner", "ids": [...]}`) or every staged statement
    (`{"owner", "all": true}`) of one person in one transaction. Original files are kept."""
    sent = await _sent(request)
    owners = _importable(request)
    owner = None if sent is None else sent.get("owner")
    if sent is None or not isinstance(owner, str) or owner not in owners:
        return _refused(('Send {"owner", "ids": [...]} or {"owner", "all": true} as JSON.',))
    try:
        file_ids = _discard_ids(sent)
    except _RefusedError as exc:
        return _refused((str(exc),))
    state = request.app.state

    def act() -> int:
        conn = db.connect(state.database)
        try:
            return len(staging.discard_many(conn, owner=owner, file_ids=file_ids))
        finally:
            conn.close()

    try:
        discarded = await run_in_threadpool(act)
    except staging.StagingError as exc:
        return JSONResponse({"errors": [f"Nothing was changed: {wire.sentence(exc)}"]}, 409)
    return JSONResponse({"owner": owner, "discarded": discarded, "errors": []})


async def _remove(request: Request, action: Callable[..., object]) -> Response:
    """Remove a staged statement (`staging.discard`) or take back a committed one
    (`staging.uncommit`), which stages it again; says whose it was, for the import page."""
    await _sent(request)
    state = request.app.state
    number = request.path_params["number"]
    if number >= 2**63:  # no id SQLite holds
        return JSONResponse({"errors": ["There is no such statement."]}, 404)

    def act() -> str | None:
        with db.reading(state.database) as conn:
            statement = months.statement(conn, number)
        if statement is None:
            return None
        conn = db.connect(state.database)
        try:
            action(conn, owner=statement.owner, file_id=statement.id)
        finally:
            conn.close()
        return statement.owner

    try:
        owner = await run_in_threadpool(act)
    except staging.StagingError as exc:
        return JSONResponse({"errors": [f"Nothing was changed: {wire.sentence(exc)}"]}, 409)
    if owner is None:
        return JSONResponse({"errors": ["There is no such statement."]}, 404)
    return JSONResponse({"owner": owner, "errors": []})


async def _closing(request: Request, day: bool) -> Response:
    """Close an account (`day`: on the day sent, `{"owner", "account", "day", "allow_dust"?}`)
    or open it again (`{"owner", "account"}`), each of its currencies when it is a broker's,
    which the accounts page lists as one account (`closing.booked_as`). Closing is refused unless
    the account held nothing on the day (`closing`): the reason is sent as it is, with
    `"allow_dust": true` when only negligible cash dust remains."""
    sent = await _sent(request)
    owner, account = (None, None) if sent is None else (sent.get("owner"), sent.get("account"))
    when = None
    if day and sent is not None:
        with contextlib.suppress(ValueError):  # no day, or not one: refused below
            when = date.fromisoformat(str(sent.get("day")))
    if (
        sent is None
        or not isinstance(owner, str)
        or not isinstance(account, str)
        or (day and when is None)
    ):
        sends = (
            "the owner, the account and the day (YYYY-MM-DD)"
            if day
            else "the owner and the account"
        )
        return _refused((f"Send {sends} as JSON.",))
    raw_allow_dust = sent.get("allow_dust", False) if day else False
    if not isinstance(raw_allow_dust, bool):
        return _refused(("Send allow_dust as a boolean.",))
    allow_dust = raw_allow_dust
    state = request.app.state

    def act() -> None:
        conn = db.connect(state.database)
        try:
            parts = closing.booked_as(conn, owner, account)
            if when is None:
                closing.reopen_all(conn, owner=owner, accounts=parts)
            else:
                closing.close_all(
                    conn, owner=owner, accounts=parts, day=when, allow_dust=allow_dust
                )
        finally:
            conn.close()

    try:
        await run_in_threadpool(act)
    except closing.DustBalanceError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)], "allow_dust": True}, 409)
    except staging.StagingError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({"owner": owner, "account": account, "errors": []})


async def _close(request: Request) -> Response:
    return await _closing(request, True)


def _typed_where(sent: dict[str, object], owners: list[str]) -> typed.Where:
    owner, account = str(sent.get("owner", "")), str(sent.get("account", "")).strip()
    if owner not in owners:
        msg = f"{owner or 'nobody'} is nobody the config names"
        raise staging.StagingError(msg)
    if not account:
        msg = "say which account"
        raise staging.StagingError(msg)
    try:
        day = date.fromisoformat(str(sent.get("day", "")))
    except ValueError:
        msg = f"{sent.get('day')!r} is not a day like 2026-10-31"
        raise staging.StagingError(msg) from None
    return typed.Where(owner, account, day)


class _BadFieldError(Exception):
    """A JSON field on a write route had the wrong type or format."""


def _optional_str(sent: dict[str, object], field: str, err: str) -> str | None:
    raw = sent.get(field)
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise _BadFieldError(err)
    return raw


def _parse_inline_cost(sent: dict[str, object]) -> costbasis.InlineCost | None:
    amount = _optional_str(sent, "cost_amount", 'Send "cost_amount" as a decimal text string.')
    raw_mode = sent.get("cost_mode")
    if raw_mode is not None and raw_mode not in costbasis.BASES:
        msg = 'Send "cost_mode" as "total" or "per_share".'
        raise _BadFieldError(msg)
    currency = _optional_str(sent, "cost_currency", 'Send "cost_currency" as text.')
    when, date_err = _parse_optional_day(sent.get("cost_date"), field="cost_date")
    if date_err is not None:
        raise _BadFieldError(date_err)
    note = _optional_str(sent, "cost_note", 'Send "cost_note" as text.') or ""
    if amount is None or not amount.strip():
        if when is not None or note.strip():
            msg = 'Send "cost_amount" when providing "cost_date" or "cost_note".'
            raise _BadFieldError(msg)
        return None
    mode: costbasis.Basis = "per_share" if raw_mode == "per_share" else "total"
    return costbasis.InlineCost(amount.strip(), mode, currency, when, note)


async def _type_figure(request: Request) -> Response:
    """Type what an account held at the end of a day where no statement says it, as
    `scrooge balance` and `scrooge position` do: `{"owner", "account", "day", "what"}` with
    `what` "balance" (`amount`, `currency`) or "position" (`symbol`, `quantity`, `currency`,
    optional `tab` for an instrument not known yet, and optional `cost_amount`/`cost_mode`/
    `cost_currency`/`cost_date`/`cost_note`); with `"remove": true` the figure typed for that
    day (of `symbol`, for a position) is removed instead. Refused as the command refuses it."""
    sent = await _sent(request)
    owners = _importable(request)
    if sent is None or sent.get("what") not in {"balance", "position"}:
        return _refused(('Send the owner, the account, the day and "what" as JSON.',))
    state = request.app.state
    instruments = state.imports.instruments
    position = sent["what"] == "position"
    removing = sent.get("remove") is True
    defer_bg = sent.get("defer_background", False)
    if not isinstance(defer_bg, bool):
        return _refused(('Send "defer_background" as true or false.',))
    inline_cost: costbasis.InlineCost | None = None
    if position and not removing:
        try:
            inline_cost = _parse_inline_cost(sent)
        except _BadFieldError as exc:
            return _refused((str(exc),))
    now = state.clock()
    today = now.date()

    def act() -> tuple[str, costbasis.Entry | None]:
        where = _typed_where(sent, owners)
        symbol = str(sent.get("symbol", "")).strip()
        currency = str(sent.get("currency", "")).strip()
        conn = db.connect(state.database)
        try:
            if removing:
                if position:
                    symbol = typed.remove_position(conn, where, symbol, instruments)
                else:
                    typed.remove_balance(conn, where)
                return symbol, None
            if position:
                tab = sent.get("tab")
                holding = TypedHolding(
                    symbol,
                    typed.quantity(str(sent.get("quantity", ""))),
                    currency,
                    str(tab) if tab else None,
                )
                kept, entry = costbasis.set_typed_position(
                    conn,
                    where=where,
                    holding=holding,
                    instruments_file=instruments,
                    now=now,
                    cost=inline_cost,
                )
                return kept.symbol, entry
            typed.balance(conn, where, typed.amount(str(sent.get("amount", ""))), currency, today)
            return "", None
        finally:
            conn.close()

    try:
        symbol, cost_entry = await run_in_threadpool(act)
    except uploads_.REFUSED as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    if not removing and not defer_bg:
        state.refresher.schedule_post_commit()
    body: wire.JSON = {"symbol": symbol or None, "errors": []}
    if cost_entry is not None:
        body["cost"] = wire.cost_entry(cost_entry)
    return JSONResponse(body)


async def _reopen(request: Request) -> Response:
    return await _closing(request, False)


async def _quiet(request: Request) -> Response:
    """Mark an account as used now and then (`{"owner", "account", "quiet": true}`) or as
    expected every month again (`"quiet": false`), each of its currencies when it is a
    service's, as closing does (`closing.booked_as`)."""
    sent = await _sent(request)
    owner, account, on = (
        (None, None, None)
        if sent is None
        else (sent.get("owner"), sent.get("account"), sent.get("quiet"))
    )
    if not isinstance(owner, str) or not isinstance(account, str) or not isinstance(on, bool):
        return _refused(("Send the owner, the account and quiet (true or false) as JSON.",))
    state = request.app.state

    def act() -> None:
        conn = db.connect(state.database)
        try:
            parts = closing.booked_as(conn, owner, account)
            closing.quiet(conn, owner=owner, accounts=parts, on=on)
        finally:
            conn.close()

    try:
        await run_in_threadpool(act)
    except staging.StagingError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({"owner": owner, "account": account, "errors": []})


def _ranges(through: date, start: int) -> list[dict[str, str]]:
    """The standardized ranges offered, as `from` and `to` take them: 1M, 6M, YTD, 1Y,
    every earlier calendar year of the statements in reverse chronological order, and All
    when statements reach before the current year."""
    six = analysis.add_months(through, -5)
    twelve = analysis.add_months(through, -11)
    years = range(through.year - 1, start - 1, -1)
    return [
        {"key": "1m", "label": "1M", "from": f"{through:%Y-%m}", "to": "", "range": "1m"},
        {"key": "6m", "label": "6M", "from": f"{six:%Y-%m}", "to": "", "range": "6m"},
        {"key": "ytd", "label": "YTD", "from": str(through.year), "to": "", "range": "ytd"},
        {"key": "1y", "label": "1Y", "from": f"{twelve:%Y-%m}", "to": "", "range": "1y"},
        *(
            {
                "key": str(year),
                "label": str(year),
                "from": str(year),
                "to": str(year),
                "range": str(year),
            }
            for year in years
        ),
        *(
            [{"key": "all", "label": "All", "from": str(start), "to": "", "range": "all"}]
            if start < through.year
            else []
        ),
    ]


# How many months before the last one committed each rolling preset starts, the last included:
# the month itself (1M), five before it (6M), eleven before it (1Y).
_MONTHS_BACK = {"1m": 0, "6m": 5, "1y": 11}


def _period_bounds(
    period: str | None, through: date | None, earliest: date | None
) -> tuple[date | None, date | None]:
    """The `(first, last)` days of `period` (one of `forms.PERIODS` or a calendar year), by
    whole months up to `through`, never before `earliest` when the range reaches it. `(None,
    None)` for no period."""
    if period is None or through is None:
        return None, None
    if forms.is_year(period):
        year = int(period)
        first, last = date(year, 1, 1), date(year, 12, 31)
        if earliest is not None and last >= earliest:
            first = max(first, earliest)
        return first, last
    if period == "all":
        return earliest, None
    start = (
        date(through.year, 1, 1)
        if period == "ytd"
        else analysis.add_months(through, -_MONTHS_BACK[period])
    )
    return (start if earliest is None else max(start, earliest)), None


def _cashflow(request: Request) -> Response:
    """The cash flow of `from` to `to`, by `by` (month when left out), in `currency`: the year
    to date when no range is asked for."""
    asked = forms.analysis_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        try:
            empty_owner = _owner_state(request, conn, asked.owner)
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
        through = None if empty_owner else analysis.through(conn, asked.owner)
        earliest = None if empty_owner else analysis.since(conn, asked.owner)
        first, last = asked.first, asked.last
        if first is None and last is None:
            first, last = _period_bounds(asked.range or "ytd", through, earliest)
        elif earliest is not None and (last is None or last >= earliest):
            first = earliest if first is None else max(first, earliest)

        def compute() -> tuple[report.Report | None, tuple[str, ...]]:
            errs: list[str] = []
            counted = _counted_rows(request, conn, asked.owner, stamp)
            market = _market(request, conn, stamp)
            shown = wire.unless_rate_missing(
                errs,
                lambda: report.run(
                    conn,
                    first=first,
                    last=last,
                    owner=asked.owner,
                    grouping=asked.grouping,
                    currency=asked.currency,
                    counted_rows=counted,
                    market=market,
                ),
                None,
            )
            return shown, tuple(errs)

        if empty_owner:
            shown: report.Report | None = report.empty(asked.currency)
            errs: tuple[str, ...] = ()
        else:
            shown, errs = _cached(
                request,
                ("cashflow", asked.owner, asked.currency, first, last, asked.grouping),
                compute,
                stamp,
            )
        label = store.category_labels(conn, language=language_of(request))
    return JSONResponse(
        {
            "report": None if shown is None else wire.cashflow_report(shown, label),
            "first": wire.day(first),
            "last": wire.day(last),
            "by": asked.grouping.value,
            "ranges": _ranges(through, earliest.year) if through and earliest else [],
            "errors": list(errs),
        }
    )


def _cashflow_compare(request: Request) -> Response:
    """Multi-year cash flow comparison for `owner` (or everyone) in `currency`, aligned to `ytd`
    or `full` (defaulting to `ytd` when the latest committed year is partial)."""
    asked = forms.compare_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        try:
            empty_owner = _owner_state(request, conn, asked.owner)
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))

        def compute() -> tuple[compare.Compare | None, tuple[str, ...]]:
            errs: list[str] = []
            counted = _counted_rows(request, conn, asked.owner, stamp)
            market = _market(request, conn, stamp)
            shown = wire.unless_rate_missing(
                errs,
                lambda: compare.run(
                    conn,
                    owner=asked.owner,
                    currency=asked.currency,
                    align=asked.align,
                    counted_rows=counted,
                    market=market,
                ),
                None,
            )
            return shown, tuple(errs)

        if empty_owner:
            chosen_align: compare.Align = "ytd" if asked.align == "ytd" else "full"
            shown: compare.Compare | None = compare.Compare(
                asked.currency, chosen_align, "full", None, None, (), (), ()
            )
            errs: tuple[str, ...] = ()
        else:
            shown, errs = _cached(
                request,
                ("cashflow_compare", asked.owner, asked.currency, asked.align),
                compute,
                stamp,
            )
        label = store.category_labels(conn, language=language_of(request))
    return JSONResponse(
        {
            "compare": None if shown is None else wire.cashflow_compare(shown, label),
            "errors": list(errs),
        }
    )


def _income(request: Request) -> Response:
    """What investments paid from `from` to `to`, in `currency`: the twelve months up to the
    last day committed when no range is asked for. Rows in a currency without a rate are left
    out, each such currency said in `errors`."""
    asked = forms.analysis_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        try:
            empty_owner = _owner_state(request, conn, asked.owner)
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
        through = None if empty_owner else analysis.through(conn, asked.owner)
        earliest = None if empty_owner else analysis.since(conn, asked.owner)
        first, last = asked.first, asked.last
        if first is None and last is None:
            first, last = _period_bounds(asked.range, through, earliest)
        elif earliest is not None and (last is None or last >= earliest):
            first = earliest if first is None else max(first, earliest)
        if empty_owner:
            shown = payouts.Payouts(
                asked.currency, None, None, payouts.NOTHING, None, payouts.NOTHING, (), (), None
            )
        else:
            shown = _cached(
                request,
                ("income", asked.owner, asked.currency, first, last),
                lambda: payouts.run(
                    conn, first=first, last=last, owner=asked.owner, currency=asked.currency
                ),
                stamp,
            )
        found = logos(request, conn)
    return JSONResponse(
        {
            "income": wire.payouts_report(shown),
            "logos": found,
            "ranges": _ranges(through, earliest.year) if through and earliest else [],
            "errors": [wire.sentence(networth.MissingRateError(why)) for why in shown.missing],
        }
    )


def _performance(request: Request) -> Response:
    """What the investment accounts of `owner`, or of everyone, returned over `range` (the year
    to date when left out), in `currency`, beside any baselines chosen via `compare` (none by
    default). Accounts with a currency without a rate are left out, each such currency said in
    `errors`; baselines without the closes or rate they need are named in
    `performance.missing_benchmarks`."""
    asked = forms.performance_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    state = request.app.state
    stamp = cache.db_stamp(state.database)

    def compute(conn: sqlite3.Connection, *, empty_owner: bool = False) -> performance.Performance:
        wanted = benchmark.validate_requested(conn, asked.compare, state.benchmarks)
        prepared = (
            performance.Prepared(None)
            if empty_owner
            else _prepared_worth(request, conn, asked.owner, stamp)
        )
        return performance.from_valued(
            conn,
            prepared,
            currency=asked.currency,
            range_=asked.range,
            baselines=(wanted, state.benchmarks),
        )

    with db.reading(state.database) as conn:
        try:
            if _owner_state(request, conn, asked.owner):
                shown = compute(conn, empty_owner=True)
            else:
                shown = _cached(
                    request,
                    (
                        "performance",
                        asked.owner,
                        asked.currency,
                        asked.range,
                        asked.compare,
                        state.benchmarks,
                    ),
                    lambda: compute(conn),
                    stamp,
                )
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
    errors = [wire.sentence(networth.MissingRateError(why)) for why in shown.missing]
    if shown.left_out:
        errors.append(f"Left out for want of a rate: {', '.join(shown.left_out)}.")
    return JSONResponse({"performance": wire.performance_report(shown), "errors": errors})


def _portfolio_performance(request: Request) -> Response:
    """Portfolio cumulative gain and returns over `range` in `currency`, cut by account and
    by holding, for the chosen `accounts` and optional `compare` baselines."""
    asked = forms.portfolio_performance_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    state = request.app.state
    stamp = cache.db_stamp(state.database)

    def compute(
        conn: sqlite3.Connection, *, empty_owner: bool = False
    ) -> portfolio_performance.PortfolioPerformance:
        benchmark.validate_requested(conn, asked.compare, state.benchmarks)
        prepared = (
            performance.Prepared(None)
            if empty_owner
            else _prepared_worth(request, conn, asked.owner, stamp)
        )
        spec = portfolio_performance.Spec(
            currency=asked.currency,
            range_=asked.range,
            selected=None if asked.selected is None else set(asked.selected),
            compare=asked.compare,
            extra_benchmarks=state.benchmarks,
        )
        return portfolio_performance.from_valued(conn, prepared, spec)

    with db.reading(state.database) as conn:
        try:
            if _owner_state(request, conn, asked.owner):
                shown = compute(conn, empty_owner=True)
            else:
                shown = _cached(
                    request,
                    (
                        "portfolio_perf",
                        asked.owner,
                        asked.currency,
                        asked.range,
                        asked.selected,
                        asked.compare,
                        state.benchmarks,
                    ),
                    lambda: compute(conn),
                    stamp,
                )
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
    errors = [wire.sentence(networth.MissingRateError(why)) for why in shown.missing]
    if shown.left_out:
        errors.append(f"Left out for want of a rate: {', '.join(shown.left_out)}.")
    return JSONResponse({"performance": wire.portfolio_performance_report(shown), "errors": errors})


async def _fetch_prices(request: Request) -> Response:
    """Fetch closes, splits, dividends and exchange rates not stored yet, up to yesterday."""
    sent = await _sent(request)
    state = request.app.state
    if state.price_source is None:
        raise HTTPException(404)
    raw_compare = sent.get("compare") if sent else None
    asked_compare = (
        tuple(item.strip() for item in raw_compare if isinstance(item, str) and item.strip())
        if isinstance(raw_compare, list)
        else ()
    )
    try:
        refreshed = await state.refresher.manual_refresh(asked_compare)
    except query.QueryError as exc:
        return _refused((wire.sentence(exc),))
    except (ConfigError, yaml.YAMLError) as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse(
        {
            "closes": refreshed.closes,
            "rates": refreshed.rates,
            "splits": refreshed.splits,
            "dividends": refreshed.dividends,
            "errors": [wire.sentence(Exception(problem)) for problem in refreshed.problems],
        }
    )


def _prices_status(request: Request) -> Response:
    """Read-only market-data refresh settings, freshness, and persisted last-check status."""
    with db.reading(request.app.state.database) as conn:
        payload = prices_status_payload(request, conn)
    return JSONResponse({**payload, "errors": []})


_CHECK_PRICES_KEYS = frozenset({"prices", "logos", "deferred"})


def _parse_check_prices(raw: bytes) -> tuple[bool, bool, bool] | str:
    if not raw.strip():
        return True, False, False
    try:
        sent = json.loads(raw)
    except ValueError:
        return 'Send {"prices"?, "logos"?, "deferred"?} as JSON.'
    if not isinstance(sent, dict):
        return 'Send {"prices"?, "logos"?, "deferred"?} as JSON.'
    unknown = sorted(key for key in sent if key not in _CHECK_PRICES_KEYS)
    if unknown:
        return f"Unknown check option(s): {', '.join(unknown)}."
    values: list[bool] = []
    for key, default in (("prices", True), ("logos", False), ("deferred", False)):
        val = sent.get(key, default)
        if not isinstance(val, bool):
            return f'Send "{key}" as true or false.'
        values.append(val)
    return values[0], values[1], values[2]


async def _check_prices(request: Request) -> Response:
    """Trigger a non-blocking background refresh if enabled, stale/due, and past cooldown."""
    _writable(request, request.headers.get("x-token", ""))
    parsed = _parse_check_prices(await request.body())
    if isinstance(parsed, str):
        return _refused((parsed,))
    want_prices, want_logos, deferred = parsed
    started = await request.app.state.refresher.check_and_schedule(
        prices=want_prices, logos=want_logos, deferred=deferred
    )
    with db.reading(request.app.state.database) as conn:
        payload = prices_status_payload(request, conn)
    return JSONResponse({**payload, "started": started, "errors": []})


def _costs(request: Request) -> Response:
    """What investing cost `owner`, or everyone, each year in `currency`: commissions and tax
    withheld. Rows in a currency without a rate are left out, each such currency said in
    `errors`."""
    asked = forms.holdings_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        try:
            if _owner_state(request, conn, asked.owner):
                shown = costs.Costs(asked.currency, None, (), costs.NOTHING, Decimal(0), ())
            else:
                shown = _cached(
                    request,
                    ("costs", asked.owner, asked.currency),
                    lambda: costs.run(conn, owner=asked.owner, currency=asked.currency),
                    stamp,
                )
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
    errors = [wire.sentence(networth.MissingRateError(why)) for why in shown.missing]
    return JSONResponse({"costs": wire.costs_report(shown), "errors": errors})


def _recurring(request: Request) -> Response:
    """The payments that come back at a steady pace for `owner`, or for everyone, and what
    they cost a month in `currency`."""
    asked = forms.analysis_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        try:
            if _owner_state(request, conn, asked.owner):
                found = recurring.Recurring(asked.currency, None, (), (), Decimal(0), (), ())
            else:
                found = _recurring_view(request, conn, asked.owner, asked.currency, stamp)
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
    return JSONResponse(wire.recurring_payments(found))


async def _dismiss_recurring(request: Request) -> Response:
    """Dismiss a detected recurring payment (`{"id"}`) so it is no longer listed."""
    sent = await _sent(request)
    recurrence_id = None if sent is None else sent.get("id")
    if not isinstance(recurrence_id, str) or not recurrence_id.strip():
        return _refused(('Send {"id": ...} as JSON.',))
    wanted = recurrence_id.strip()
    state = request.app.state

    def act() -> None:
        conn = db.connect(state.database)
        try:
            recurring.dismiss(conn, wanted, state.clock())
        finally:
            conn.close()

    try:
        await run_in_threadpool(act)
    except recurring.RecurringError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({"id": wanted, "errors": []})


async def _restore_recurring(request: Request) -> Response:
    """Restore a dismissed recurring payment (`{"id"}`) so it is listed again."""
    sent = await _sent(request)
    recurrence_id = None if sent is None else sent.get("id")
    if not isinstance(recurrence_id, str) or not recurrence_id.strip():
        return _refused(('Send {"id": ...} as JSON.',))
    wanted = recurrence_id.strip()
    state = request.app.state

    def act() -> None:
        conn = db.connect(state.database)
        try:
            recurring.restore(conn, wanted)
        finally:
            conn.close()

    try:
        await run_in_threadpool(act)
    except recurring.RecurringError as exc:
        return JSONResponse({"errors": [wire.sentence(exc)]}, 409)
    return JSONResponse({"id": wanted, "errors": []})


def _transactions_context(request: Request) -> Response:
    """Exactly one `category`, `merchant` or `account` of `owner`, month by month in
    `currency`: the last months up to the one of the last day committed, the usual month
    before it, and the merchants of a category or what an account holds now."""
    asked = forms.context_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    errors: list[str] = []
    empty = context.Context(
        asked.kind,
        asked.name,
        asked.currency,
        asked.kind != "account" and asked.side == "income",
        (),
        None,
        None,
        None,
    )
    with db.reading(request.app.state.database) as conn:
        try:
            shown = wire.unless_rate_missing(
                errors,
                lambda: context.run(
                    conn,
                    asked.kind,
                    asked.name,
                    owner=asked.owner,
                    currency=asked.currency,
                    side=asked.side,
                    first=asked.first,
                    last=asked.last,
                    sort=asked.sort,
                    known_owners=configured_owners(request.app.state),
                ),
                empty,
            )
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
        held = None
        if asked.kind == "account":
            held = wire.unless_rate_missing(
                errors,
                lambda: context.balance(
                    conn, asked.name, owner=asked.owner, currency=asked.currency
                ),
                None,
            )
        label = store.category_labels(conn, language=language_of(request))
        kept = (
            _originals(request, conn, (row.file for row in shown.transactions))
            if shown.transactions
            else {}
        )
    return JSONResponse({**wire.transactions_context(shown, held, label, kept), "errors": errors})


def _transactions_merchants(request: Request) -> Response:
    """Every merchant `owner` (everyone) spent money at, named as the merchant filter reads
    them, with what was spent there over the last twelve months in `currency`."""
    asked = forms.analysis_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    errors: list[str] = []
    with db.reading(request.app.state.database) as conn:
        try:
            if _owner_state(request, conn, asked.owner):
                shown = merchants.Merchants(asked.currency, None, None, (), ())
            else:
                shown = wire.unless_rate_missing(
                    errors,
                    lambda: merchants.run(conn, owner=asked.owner, currency=asked.currency),
                    merchants.Merchants(asked.currency, None, None, (), ()),
                )
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
    return JSONResponse({**wire.known_merchants(shown), "errors": errors})


async def _discard(request: Request) -> Response:
    return await _remove(request, staging.discard)


async def _uncommit(request: Request) -> Response:
    return await _remove(request, staging.uncommit)


def _networth_months(request: Request) -> Response:
    """Net worth at the end of every month for `owner`, newest first, in each currency of the
    config's `currencies`, and in `currency` too when it is not one of them."""
    asked = forms.networth_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    configured: tuple[str, ...] = request.app.state.currencies
    currencies = [*configured, *(() if asked.currency in configured else (asked.currency,))]
    frozen: tuple[networth.FrozenAccount, ...] = request.app.state.frozen
    errors: list[str] = []
    stamp = cache.db_stamp(request.app.state.database)
    with db.reading(request.app.state.database) as conn:
        empty_owner = _owner_state(request, conn, asked.owner)
        errors += networth.frozen_notes(conn, frozen)
        valued = None if empty_owner else _valued(request, conn, asked.owner, stamp)
        worths: list[networth.NetWorth] = []
        if valued is not None:
            for ccy in currencies:
                try:
                    worths.append(_worth(request, conn, asked.owner, ccy, stamp=stamp))
                except networth.MissingRateError as exc:
                    if (said := wire.sentence(exc)) not in errors:
                        errors.append(said)
        ends = networth.by_month(worths)
    return JSONResponse(
        {
            "currencies": currencies,
            "months": [wire.month_end(end) for end in ends],
            "errors": errors,
        }
    )


def _debt(request: Request) -> Response:
    """Broker margin debt, leverage, gross debit interest, and effective APR over `range` in
    `currency`. Sub-accounts in a currency without a stored FX rate are left out, each such
    currency said in `errors`."""
    asked = forms.performance_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    stamp = cache.db_stamp(request.app.state.database)

    def compute(conn: sqlite3.Connection) -> debt.Debt:
        prepared = _prepared_worth(request, conn, asked.owner, stamp)
        counted = _counted_rows(request, conn, asked.owner, stamp)
        return debt.from_valued(
            conn,
            prepared,
            currency=asked.currency,
            range_=asked.range,
            counted_rows=counted,
        )

    with db.reading(request.app.state.database) as conn:
        try:
            if _owner_state(request, conn, asked.owner):
                shown = debt.from_valued(
                    conn,
                    performance.Prepared(None),
                    currency=asked.currency,
                    range_=asked.range,
                    counted_rows=(),
                )
            else:
                shown = _cached(
                    request,
                    ("debt", asked.owner, asked.currency, asked.range),
                    lambda: compute(conn),
                    stamp,
                )
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
    errors = [wire.sentence(networth.MissingRateError(why)) for why in shown.missing]
    if shown.left_out:
        errors.append(f"Left out for want of a rate: {', '.join(shown.left_out)}.")
    return JSONResponse({"debt": wire.debt_report(shown), "errors": errors})


def _pensions(request: Request) -> Response:
    """The pension accounts of `owner`, or of everyone, in `currency`: what each is worth and
    how it changed. Accounts with a currency without a rate are left out, each such currency
    said in `errors`."""
    asked = forms.holdings_view(_asked(request))
    if asked.errors:
        return _refused(asked.errors)
    stamp = cache.db_stamp(request.app.state.database)

    def compute(conn: sqlite3.Connection) -> pensions.Pensions:
        prepared = _prepared_worth(request, conn, asked.owner, stamp)
        return pensions.from_valued(conn, prepared, currency=asked.currency)

    with db.reading(request.app.state.database) as conn:
        try:
            if _owner_state(request, conn, asked.owner):
                shown = pensions.from_valued(
                    conn, performance.Prepared(None), currency=asked.currency
                )
            else:
                shown = _cached(
                    request,
                    ("pensions", asked.owner, asked.currency),
                    lambda: compute(conn),
                    stamp,
                )
        except query.QueryError as exc:
            return _refused((wire.sentence(exc),))
    errors = [wire.sentence(networth.MissingRateError(why)) for why in shown.missing]
    if shown.left_out:
        errors.append(f"Left out for want of a rate: {', '.join(shown.left_out)}.")
    return JSONResponse({"pensions": wire.pensions_report(shown), "errors": errors})


routes = [
    Route("/session", _session, name="api_session"),
    Route("/language", _choose_language, methods=["POST"], name="api_language"),
    Route("/overview", _overview, name="api_overview"),
    Route("/networth", _networth, name="api_networth"),
    Route("/networth/months", _networth_months, name="api_networth_months"),
    Route("/month", _month, name="api_month"),
    Route("/attention", _attention, name="api_attention"),
    Route("/holdings", _holdings, name="api_holdings"),
    Route("/holdings/detail", _holding_detail, name="api_holding_detail"),
    Route("/holdings/costs", _holding_costs, name="api_holding_costs"),
    Route("/holdings/cost", _set_holding_cost, methods=["POST"], name="api_set_holding_cost"),
    Route(
        "/holdings/cost/clear",
        _clear_holding_cost,
        methods=["POST"],
        name="api_clear_holding_cost",
    ),
    Route("/logos", _set_logo, methods=["POST"], name="api_set_logo"),
    Route("/logos/remove", _remove_logo, methods=["POST"], name="api_remove_logo"),
    Route("/logos/fetch", _fetch_logos, methods=["POST"], name="api_fetch_logos"),
    Route("/statements", _statements, name="api_statements"),
    Route("/transactions", _transactions, name="api_transactions"),
    Route(
        "/transactions/category/preview",
        _category_preview,
        name="api_category_preview",
    ),
    Route("/transactions/category", _categorize, methods=["POST"], name="api_categorize"),
    Route("/transactions/context", _transactions_context, name="api_transactions_context"),
    Route("/transactions/merchants", _transactions_merchants, name="api_transactions_merchants"),
    Route("/cashflow", _cashflow, name="api_cashflow"),
    Route("/cashflow/compare", _cashflow_compare, name="api_cashflow_compare"),
    Route("/income", _income, name="api_income"),
    Route("/performance", _performance, name="api_performance"),
    Route("/portfolio-performance", _portfolio_performance, name="api_portfolio_performance"),
    Route("/prices", _fetch_prices, methods=["POST"], name="api_prices"),
    Route("/prices/status", _prices_status, methods=["GET"], name="api_prices_status"),
    Route("/prices/check", _check_prices, methods=["POST"], name="api_prices_check"),
    Route("/costs", _costs, name="api_costs"),
    Route("/debt", _debt, name="api_debt"),
    Route("/recurring", _recurring, name="api_recurring"),
    Route("/recurring/dismiss", _dismiss_recurring, methods=["POST"], name="api_recurring_dismiss"),
    Route("/recurring/restore", _restore_recurring, methods=["POST"], name="api_recurring_restore"),
    Route("/sources", _sources, name="api_sources"),
    Route("/import", _staged, name="api_staged"),
    Route("/import", _upload, methods=["POST"], name="api_upload"),
    Route("/import/maturities", _look_up, methods=["POST"], name="api_look_up"),
    Route("/import/resolve", _resolve_import, methods=["POST"], name="api_resolve_import"),
    Route("/import/categories", _categorize_staged, methods=["POST"], name="api_categorize_staged"),
    Route("/import/discard", _discard_staged, methods=["POST"], name="api_discard_staged"),
    Route("/import/category", _add_category, methods=["POST"], name="api_add_category"),
    Route("/import/rules", _add_rule, methods=["POST"], name="api_add_rule"),
    Route("/accounts/close", _close, methods=["POST"], name="api_close"),
    Route("/accounts/reopen", _reopen, methods=["POST"], name="api_reopen"),
    Route("/accounts/quiet", _quiet, methods=["POST"], name="api_quiet"),
    Route("/accounts/typed", _type_figure, methods=["POST"], name="api_type_figure"),
    Route("/statements/{number:int}/discard", _discard, methods=["POST"], name="api_discard"),
    Route("/statements/{number:int}/uncommit", _uncommit, methods=["POST"], name="api_uncommit"),
    Route("/pensions", _pensions, name="api_pensions"),
]
