"""What the services return, as the JSON of `/api` (`web/api.py`). Nothing here reads the
database or knows about HTTP.

An amount, a share or a quantity is text, written as it is (`"1234.50"`, never a float, which
would lose the cents); a day is ISO text (`"2026-09-30"`); what is not known is `null`. A
category is sent by its label (`categories.Labels`), as people read it: the services name
categories by their keys, and the translation is made here, once.
Nothing is laid out here: no colours, no shapes, no rounding for the eye. Those are the
frontend's. Shares of one whole are the exception: rounded on its own, each could make the
parts add up to 101, so they are sent shared out at the precision the app shows them
(`whole_percents`, `tenths`), from the exact values, and the app rounds nothing again.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import TypeVar

from scrooge import (
    attention,
    benchmark,
    categories,
    classification,
    compare,
    configfile,
    costbasis,
    costs,
    debt,
    doctor,
    holding_returns,
    holds,
    importing,
    marketdata,
    months,
    networth,
    overview,
    paidby,
    payouts,
    pensions,
    performance,
    portfolio,
    portfolio_performance,
    query,
    recap,
    recurring,
    report,
    savings,
    settings,
    staging,
    suggestions,
    typed,
)
from scrooge import build as build_
from scrooge import holding_detail as holding_detail_
from scrooge.context import Context, PeriodSummary
from scrooge.extractors.source import CertificateSource, Source
from scrooge.merchants import Merchants
from scrooge.models import Kind, OptionContract
from scrooge.storage import store

JSON = dict[str, object]
_T = TypeVar("_T")
_F = TypeVar("_F")

_WHOLE = Decimal(1)  # a whole percent
_TENTH = Decimal("0.1")  # a tenth of a percent


def number(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def day(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def sentence(exc: Exception) -> str:
    """What went wrong, as a page says it."""
    message = str(exc)
    return f"{message[0].upper()}{message[1:]}."


def unless_rate_missing(errors: list[str], compute: Callable[[], _T], fallback: _F) -> _T | _F:
    """What `compute` returns; when a currency has no stored rate, `fallback`, and the reason
    is added to `errors`."""
    try:
        return compute()
    except networth.MissingRateError as exc:
        errors.append(sentence(exc))
        return fallback


def build(info: build_.Info) -> JSON:
    """Which version, commit, and build date this app is running."""
    return {
        "version": info.version,
        "sha": info.sha,
        "date": info.date,
    }


def doctor_check(item: doctor.Check) -> JSON:
    """One setup health check from `doctor.examine`."""
    skipped = item.said.startswith("not looked at:")
    return {
        "name": item.name,
        "said": item.said,
        "problems": list(item.problems),
        "advice": item.advice,
        "ok": not item.problems and not skipped,
    }


def price_freshness(fresh: marketdata.Freshness, *, can_fetch: bool) -> JSON:
    """How up to date stored market closes and exchange rates are."""
    return {
        "latest_price_date": day(fresh.latest_day),
        "stale": fresh.stale,
        "missing_count": len(fresh.problems),
        "problems": list(fresh.problems),
        "can_fetch": can_fetch,
    }


def prices_status(  # noqa: PLR0913  # explicit status components
    *,
    config: configfile.PricesConfig,
    fresh: marketdata.Freshness,
    state: store.MarketRefreshState | None,
    refreshing: bool,
    editable: bool,
    can_fetch: bool,
) -> JSON:
    """Market-data auto-refresh settings, freshness, and persisted last-check status."""
    return {
        "refreshing": refreshing,
        "auto_refresh": config.auto_refresh,
        "refresh_interval": config.refresh_interval,
        "auto_logos": config.auto_logos,
        "editable": editable,
        "can_fetch": can_fetch,
        "latest_day": day(fresh.latest_day),
        "stale": fresh.stale,
        "last_checked_at": None if state is None else state.last_checked_at,
        "last_succeeded_at": None if state is None else state.last_succeeded_at,
        "last_error": None if state is None else state.last_error,
        "last_updated": {
            "closes": 0 if state is None else state.last_closes,
            "rates": 0 if state is None else state.last_rates,
            "splits": 0 if state is None else state.last_splits,
            "dividends": 0 if state is None else state.last_dividends,
        },
    }


def prices_status_summary(
    *,
    config: configfile.PricesConfig,
    state: store.MarketRefreshState | None,
    refreshing: bool,
) -> JSON:
    """Lightweight market-data refresh summary included on `/api/session`."""
    return {
        "refreshing": refreshing,
        "auto_refresh": config.auto_refresh,
        "refresh_interval": config.refresh_interval,
        "auto_logos": config.auto_logos,
        "last_checked_at": None if state is None else state.last_checked_at,
        "last_succeeded_at": None if state is None else state.last_succeeded_at,
        "last_error": None if state is None else state.last_error,
    }


def backup_entry(moment: datetime, path: Path, size_bytes: int) -> JSON:
    """One verified SQLite backup from `backups.found` or `backups.take`."""
    return {
        "filename": path.name,
        "created_at": moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "size_bytes": size_bytes,
    }


def ui_preferences(prefs: configfile.UIPreferences, *, editable: bool) -> JSON:
    """Shared UI display preferences stored in `scrooge.yaml`."""
    return {
        "currency_display": prefs.currency_display,
        "top_bar_selectors": prefs.top_bar_selectors,
        "cashflow_salary_metrics": prefs.cashflow_salary_metrics,
        "securities_show_options": prefs.securities_show_options,
        "investments_compare": list(prefs.investments_compare),
        "asset_palette": prefs.asset_palette,
        "asset_colors": dict(prefs.asset_colors),
        "onboarding_completed": prefs.onboarding_completed,
        "editable": editable,
    }


def person(shown: query.Person, covered: date | None = None) -> JSON:
    """`covered`: the day up to which every monthly account of theirs is committed; None when
    not known, or when none of their accounts reports monthly."""
    return {
        "name": shown.name,
        "committed": shown.committed,
        "first": day(shown.first),
        "last": day(shown.last),
        "staged": shown.staged,
        "transactions": shown.transactions,
        "covered": day(covered),
    }


def _parts(parts: Sequence[overview.Part], whole: Decimal) -> list[JSON]:
    """`parts` with their shares of `whole` to the tenth (`tenths`)."""
    return [
        {
            "name": part.name,
            "value": number(part.value),
            "share": share,
            "then": [number(value) for value in part.then],
        }
        for part, share in zip(parts, tenths([p.value for p in parts], whole), strict=True)
    ]


def _cash_parts(parts: Sequence[overview.CashPart], whole: Decimal) -> list[JSON]:
    """Cash currencies with their shares of `whole` to the tenth (`tenths`)."""
    return [
        {
            "name": part.name,
            "native": number(part.native),
            "value": number(part.value),
            "share": share,
        }
        for part, share in zip(parts, tenths([p.value for p in parts], whole), strict=True)
    ]


def _holding(holding: overview.Holding, share: str | None) -> JSON:
    return {
        "symbol": holding.symbol,
        "name": holding.name,
        "asset": holding.asset,
        "type": holding.type,
        "currency": holding.currency,
        "maturity": day(holding.maturity),
        "value": number(holding.value),
        "share": share,
    }


def _top_and_rest(shown: overview.Overview) -> tuple[list[JSON], JSON | None]:
    """The largest holdings and what is left, with shares of net worth to the tenth (`tenths`)."""
    rest = shown.rest
    values = [holding.value for holding in shown.top]
    if rest is not None:
        values.append(rest.value)
    values.append(shown.total - shown.securities.value)
    shares = tenths(values, shown.total)
    top = [
        _holding(holding, share)
        for holding, share in zip(shown.top, shares[: len(shown.top)], strict=True)
    ]
    if rest is None:
        return top, None
    return top, {
        "count": rest.count,
        "value": number(rest.value),
        "share": shares[len(shown.top)],
    }


def _change(change: overview.Change) -> JSON:
    return {
        "days": change.days,
        "before": number(change.before),
        "amount": number(change.amount),
        "percent": number(change.percent),
    }


def summary(shown: overview.Overview) -> JSON:
    """The first page's figures; the days behind them are `series`'."""
    liquidity_held = overview.positive(shown.liquidity)
    cash_held = [part for part in shown.cash if part.value > 0]
    top, rest = _top_and_rest(shown)
    return {
        "currency": shown.currency,
        "day": day(shown.day),
        "through": day(shown.through),
        "total": number(shown.total),
        "changes": [_change(change) for change in shown.changes],
        "assets": _parts(shown.assets, shown.total),
        "held": _parts(shown.held, sum((part.value for part in shown.held), Decimal(0))),
        "liquidity": _parts(shown.liquidity, shown.total),
        "liquidity_held": _parts(
            liquidity_held, sum((part.value for part in liquidity_held), Decimal(0))
        ),
        "cash": _cash_parts(shown.cash, sum((part.value for part in shown.cash), Decimal(0))),
        "cash_held": _cash_parts(cash_held, sum((part.value for part in cash_held), Decimal(0))),
        "people": _parts(shown.people, shown.total),
        "top": top,
        "rest": rest,
        "securities": _parts([shown.securities], shown.total)[0],
    }


def check(found: networth.Check) -> JSON:
    return {
        "owner": found.owner,
        "accounts": found.accounts,
        "day": day(found.day),
        "label": found.label,
        "currency": found.currency,
        "printed": number(found.printed),
        "derived": number(found.derived),
        "difference": number(found.difference),
        "explained": found.explained,
    }


def _days_of(values: Sequence[Decimal]) -> dict[str, str | None]:
    """The days on which `values` are not zero, by their index from the first day."""
    return {str(index): number(value) for index, value in enumerate(values) if value}


def series(worth: networth.NetWorth, by: str) -> JSON:
    """Net worth day by day from `first`, and its parts by `by` ("asset" in the order of
    `networth.STACK`, "liquidity" frozen first, which moves least, "owner" by name, "total"
    none). `arrived` is what came into view on the days anything did
    (`networth.NetWorth.arrivals`), by the index of the day."""
    parts = worth.by(by) if by != "total" else {}
    came = worth.by(by, arrivals=True) if by != "total" else {}
    if by == "asset":
        names: Sequence[str] = [name for name in networth.STACK if name in parts]
    elif by == "liquidity":
        names = [name for name in reversed(networth.LIQUIDITY) if name in parts]
    else:
        names = sorted(parts)
    return {
        "currency": worth.currency,
        "first": day(worth.days[0]) if worth.days else None,
        "total": [number(value) for value in worth.total] if worth.days else [],
        "arrived": _days_of(worth.arrived) if worth.days else {},
        "parts": [
            {
                "name": name,
                "values": [number(value) for value in parts[name]],
                "arrived": _days_of(came.get(name, ())),
            }
            for name in names
        ],
        "notes": list(worth.notes),
    }


def _percent(fraction: Decimal | None) -> str | None:
    """A part of a whole sent as a fraction (`0.372`), in percent (`"37.2"`), not rounded: the
    app rounds it once, where it shows it."""
    return number(None if fraction is None else fraction * 100)


def whole_percents(fractions: Sequence[Decimal | None]) -> list[str | None]:
    """Parts of one whole sent as fractions, in whole percents shared out so that they add up
    as the parts do (to 100 when they are all of it): the app shows them so, and each rounded
    on its own could make 101. None for each when the whole is not above zero."""
    known = [fraction for fraction in fractions if fraction is not None]
    if len(known) < len(fractions):
        return [None] * len(fractions)
    return [number(part) for part in portfolio.shared_out([f * 100 for f in known], _WHOLE)]


def tenths(values: Sequence[Decimal], whole: Decimal) -> list[str | None]:
    """Each of `values` in percent of `whole`, to the tenth the app shows, shared out so that
    they add up as the values do (to 100 when they are all of it); rounded once, from the
    values. None for each when `whole` is not above zero."""
    if whole <= 0:
        return [None] * len(values)
    return [number(p) for p in portfolio.shared_out([v * 100 / whole for v in values], _TENTH)]


def _month(first: date | None) -> str | None:
    return None if first is None else f"{first:%Y-%m}"


def account(line: months.Coverage) -> JSON:
    """An account a source feeds, its cadence, and the last day committed of it."""
    return {
        "owner": line.owner,
        "account": line.account,
        "label": line.label,
        "committed": day(line.committed),
        "quiet": line.quiet,
        "monthly": months.monthly(line),
    }


def month(shown: recap.Recap, label: categories.Labels) -> JSON:
    """One month (or year-to-date) at a glance: how net worth moved over it, what was saved,
    what was spent by category against the usual month(s); rates in percent."""
    return {
        "currency": shown.currency,
        "month": _month(shown.month),
        "first": day(shown.month),
        "last": day(shown.last),
        "over": shown.over,
        "ytd": shown.ytd,
        "months": shown.months,
        "before_day": day(shown.before_day),
        "before": number(shown.before),
        "after": number(shown.after),
        "moved": number(shown.moved),
        "income": number(shown.income),
        "spent": number(shown.spent),
        "arrived": number(shown.arrived),
        "saved": number(shown.saved),
        "other": number(shown.other),
        "rate": _percent(shown.rate),
        "rate_year": _percent(shown.rate_year),
        "work": number(shown.work),
        "rate_salary": _percent(shown.rate_salary),
        "rate_salary_year": _percent(shown.rate_salary_year),
        "categories": [
            {
                "name": label(c.name),
                "spent": number(c.spent),
                "usual": number(c.usual),
                "against_usual": number(c.against_usual),
            }
            for c in shown.categories
        ],
        "missing": [account(line) for line in shown.missing],
        "earlier": _month(shown.earlier),
        "later": _month(shown.later),
        "first_month": _month(shown.first_month),
        "last_month": _month(shown.last_month),
    }


def _option(contract: OptionContract | None) -> JSON | None:
    if contract is None:
        return None
    return {
        "underlying": contract.underlying,
        "expiry": day(contract.expiry),
        "strike": number(contract.strike),
        "put_call": contract.put_call,
        "multiplier": number(contract.multiplier),
    }


def _position(position: portfolio.Position) -> JSON:
    return {
        "owner": position.owner,
        "account": position.account,
        "quantity": number(position.quantity),
        "price": number(position.price),
        "price_day": day(position.price_day),
        "price_is_trade": position.price_is_trade,
        "value_native": number(position.value_native),
        "value": number(position.value),
        "cost_native": number(position.cost_native),
        "gain_native": number(position.gain_native),
        "gain_percent": number(position.gain_percent),
        "cost_source": position.cost_source,
        "cost_scope": position.cost_scope,
        "cost_date": day(position.cost_date),
        "cost_note": position.cost_note,
        "opening_quantity": number(position.opening_quantity),
        "manual_cost_native": number(position.manual_cost_native),
        "has_trades": position.has_trades,
    }


def _returns(returned: holding_returns.Returns | None) -> JSON | None:
    if returned is None:
        return None
    return {
        "periods": [
            {"range": name, "first": None, "percent": None, "amount": None}
            if period is None
            else {
                "range": name,
                "first": day(period.first),
                "percent": number(period.percent),
                "amount": number(period.amount),
            }
            for name, period in returned.periods.items()
        ],
        "realised": number(returned.realised),
        "unrealised": number(returned.unrealised),
        "dividends": number(returned.dividends),
        "tax": number(returned.tax),
        "sold": returned.sold,
        "too_small": returned.too_small,
    }


def _of_securities(values: Sequence[Decimal], total: Decimal) -> list[str]:
    """`tenths` of what all securities are worth; zero, as `portfolio` has it, when that is
    not above zero (no holding is then sent without a share)."""
    return [share or "0" for share in tenths(values, total)]


def _spread(slices: Sequence[portfolio.Slice], total: Decimal) -> list[JSON]:
    return [
        {"name": s.name, "value": number(s.value), "share": share}
        for s, share in zip(slices, _of_securities([s.value for s in slices], total), strict=True)
    ]


def holdings(held: portfolio.Portfolio, returned: holding_returns.Found | None = None) -> JSON:
    """What is held on `day`: the totals, each instrument with its positions account by
    account and what each returned (`holding_returns`), how it is spread
    (`portfolio.SPREADS`), and the bills by maturity. The API asks it without the 3a fund units,
    which the pensions (`pensions_report`) count instead."""
    returned = returned or holding_returns.Found()
    instruments = held.holdings
    # Of all securities, to the tenth the app shows (`tenths`).
    shares = _of_securities([h.value for h in instruments], held.total)
    positions: dict[tuple[str, str, str], list[portfolio.Position]] = {}
    for position in held.positions:
        key = (position.symbol, position.currency, position.asset)
        positions.setdefault(key, []).append(position)
    return {
        "currency": held.currency,
        "day": day(held.day),
        "through": day(held.through),
        "total": number(held.total),
        "cost": number(held.cost),
        "gain": number(held.gain),
        "return_percent": number(held.return_percent),
        "unknown_cost": held.unknown_cost,
        "accounts": len({(p.owner, p.account) for p in held.positions}),
        "holdings": [
            {
                "symbol": h.symbol,
                "name": h.name,
                "asset": h.asset,
                "type": h.type,
                "currency": h.currency,
                "maturity": day(h.maturity),
                "option": _option(h.option),
                "price_is_trade": h.price_is_trade,
                "value": number(h.value),
                "share": share,
                "cost": number(h.cost),
                "gain": number(h.gain),
                "return_percent": number(h.return_percent),
                "cost_source": h.cost_source,
                "cost_scope": h.cost_scope,
                "returns": _returns(returned.holdings.get((h.symbol, h.currency, h.asset))),
                "positions": [
                    {**_position(p), "returns": _returns(returned.positions.get(p))}
                    for p in sorted(
                        positions[h.symbol, h.currency, h.asset],
                        key=lambda p: (-p.value, p.owner, p.account),
                    )
                ],
            }
            for h, share in zip(instruments, shares, strict=True)
        ],
        "spread": {by: _spread(held.spread(by), held.total) for by in portfolio.SPREADS},
        "ladder_day": day(held.ladder_day),
        "ladder": [
            {
                "symbol": rung.position.symbol,
                "name": rung.position.name,
                "owner": rung.position.owner,
                "account": rung.position.account,
                "currency": rung.position.currency,
                "maturity": day(rung.position.maturity),
                "days": rung.days,
                "face": number(rung.position.quantity),
                "value_native": number(rung.value_native),
                "value": number(rung.value),
                "interest": number(rung.interest),
            }
            for rung in held.ladder
        ],
        "notes": list(held.notes),
    }


def cost_entry(entry: costbasis.Entry) -> JSON:
    """One stored manual cost basis override (`costbasis.Entry`)."""
    return {
        "owner": entry.owner,
        "account": entry.account,
        "symbol": entry.symbol,
        "currency": entry.currency,
        "cost": number(entry.cost),
        "date": day(entry.day),
        "note": entry.note,
        "scope": entry.scope,
    }


def manual_cost(entry: costbasis.DetailedEntry) -> JSON:
    """One manual cost basis override enriched with instrument metadata and holding status."""
    return {
        "owner": entry.owner,
        "account": entry.account,
        "symbol": entry.symbol,
        "name": entry.name,
        "ticker": entry.ticker,
        "kind": entry.kind,
        "currency": entry.currency,
        "cost": number(entry.cost),
        "date": day(entry.day),
        "note": entry.note,
        "status": entry.status,
        "quantity": number(entry.quantity),
        "scope": entry.scope,
        "opening_quantity": number(entry.opening_quantity),
        "has_trades": entry.has_trades,
    }


def holding_detail(
    detail: holding_detail_.Detail, label: categories.Labels, kept: Mapping[int, str]
) -> JSON:
    """One holding's daily value history and latest committed transactions."""
    return {
        "symbol": detail.symbol,
        "currency": detail.currency,
        "option": _option(detail.option),
        "series": [
            {"day": day(point.day), "value": number(point.value)} for point in detail.series
        ],
        "transactions": [
            transaction(row, None, label, None if row.file is None else kept.get(row.file))
            for row in detail.transactions
        ],
        "total_transactions": detail.total_transactions,
    }


def statement(file: months.Statement, original: str | None) -> JSON:
    """One statement file; `original` is the address its file can be downloaded from, when it
    is kept."""
    return {
        "id": file.id,
        "filename": file.filename,
        "label": file.label,
        "first": day(file.first),
        "last": day(file.last),
        "checked": file.checked,
        "transactions": file.transactions,
        "committed": file.committed_at is not None,
        "imported": file.imported_at[:10],
        "original": original,
    }


def statements_account(
    line: months.Coverage,
    late: bool,
    balance: Decimal | None,
    spans: Sequence[months.Span],
    files: Sequence[JSON],
) -> JSON:
    """An account a source feeds: how far it is committed and staged, whether it is behind, the
    day it was closed, whether it is quiet (`closing.quiet`), what it holds now, the runs of days
    its statements cover, and the statements themselves."""
    return {
        **account(line),
        "source": line.source,
        "staged": day(line.staged),
        "behind": late,
        "closed": day(line.closed),
        "can_quiet": months.can_quiet(line),
        "balance": number(balance),
        "spans": [
            {"first": day(span.first), "last": day(span.last), "committed": span.committed}
            for span in spans
        ],
        "statements": list(files),
    }


def account_holds(held: holds.Holds | None) -> JSON | None:
    """What an account holds by part, beside its balance (`statements_account`): its cash in
    each currency, as it is and converted, its securities together, and its balance at the last
    month-ends. None when its balance is not known."""
    if held is None:
        return None
    return {
        "cash": [
            {
                "asset": c.asset,
                "currency": c.currency,
                "amount": number(c.amount),
                "converted": number(c.converted),
            }
            for c in held.cash
        ],
        "securities": number(held.securities),
        "months": [{"day": day(m.day), "balance": number(m.balance)} for m in held.months],
    }


def typed_figure(figure: typed.Figure) -> JSON:
    """One balance or position typed by hand for an account (`typed.Figure`)."""
    return {
        "account": figure.account,
        "day": day(figure.day),
        "what": figure.what,
        "currency": figure.currency,
        "amount": number(figure.amount),
        "symbol": figure.symbol,
        "quantity": number(figure.quantity),
    }


def manual_account(
    found: typed.ManualAccount,
    held: holds.Holds | None,
    figures: Sequence[typed.Figure],
) -> JSON:
    """An account fed only by typed figures (no statements)."""
    return {
        "owner": found.owner,
        "account": found.account,
        "label": "",
        "committed": None,
        "source": None,
        "staged": None,
        "behind": False,
        "closed": day(found.closed),
        "quiet": False,
        "can_quiet": False,
        "monthly": False,
        "balance": number(None if held is None else held.balance),
        "spans": [],
        "statements": [],
        "holds": account_holds(held),
        "parts": [found.account],
        "sub_accounts": [],
        "typed": [typed_figure(figure) for figure in figures],
        "typable": typed.typable(None),
    }


_CHANGEABLE = frozenset({"income", "expense", "transfer"})  # `store.CHANGEABLE`, for a row
_NO_CATEGORY_CONTEXT = frozenset({Kind.TRANSFER, Kind.FX, Kind.INTERNAL, Kind.SECURITY_TRADE})


def _has_category_context(row: query.Row) -> bool:
    """Whether `row`'s category has spending or income history in `context.py`."""
    if row.category is None or row.kind in _NO_CATEGORY_CONTEXT or row.category_side == "transfer":
        return False
    return row.category != categories.INVESTMENTS


def transaction_total(found: query.Sum) -> JSON:
    """One currency's total for the transactions list, with regular flows and transfers apart."""
    return {
        "currency": found.currency,
        "count": found.count,
        "total": number(found.total),
        "money_in": number(found.money_in),
        "money_out": number(found.money_out),
        "cashflow_in": number(found.cashflow_in),
        "cashflow_out": number(found.cashflow_out),
        "transfer_in": number(found.transfer_in),
        "transfer_out": number(found.transfer_out),
        "transfers": number(found.transfers),
        "transfer_count": found.transfer_count,
    }


def transaction(
    row: query.Row,
    every: str | None,
    label: categories.Labels,
    original: str | None = None,
    merchant: str | None = None,
) -> JSON:
    """One committed row; `every` says how often it comes back ("monthly", "yearly"), when it
    does; `changeable` whether its category can be changed; `original` the address its
    statement's file is downloaded from, when that file is kept; `merchant` who was paid as the
    cash flow counts spending there; `category_context` whether its category has history in
    `/api/transactions/context`."""
    return {
        "id": row.id,
        "owner": row.owner,
        "account": row.account,
        "date": day(row.date),
        "booking_date": day(row.booking_date),
        "amount": number(row.amount),
        "currency": row.currency,
        "description": row.description,
        "counterparty": row.counterparty,
        "kind": row.kind.value,
        "category": row.category and label(row.category),
        "category_parent": row.category_parent and label(row.category_parent),
        "file": row.file,
        "original": original,
        "recurring": every,
        "changeable": row.category is not None and row.kind.value in _CHANGEABLE,
        "merchant": merchant,
        "category_context": _has_category_context(row),
    }


def _direction_counts(counts: settings.DirectionCounts) -> JSON:
    return {"out": counts.out, "in": counts.in_, "both": counts.both}


def category_preview(preview: settings.CategoryPreview, label: categories.Labels) -> JSON:
    """Preview of changing one transaction's category (`/api/transactions/category/preview`)."""
    matched = preview.matched_rule
    return {
        "direction": preview.direction,
        "counterparty": preview.counterparty,
        "can_remember": preview.can_remember,
        "matched_rule": None
        if matched is None
        else {
            "file": matched.file.key,
            "owner": matched.file.owner,
            "position": matched.position,
            "version": matched.version,
            "match": matched.match,
            "category": label(matched.category),
            "direction": matched.direction,
            "account": matched.account,
            "fixed": matched.fixed or None,
            "matches": matched.matches,
            "other_matches": _direction_counts(matched.other_matches),
        },
        "manual_matches": _direction_counts(preview.manual_matches),
        "rule_matches": _direction_counts(preview.rule_matches),
    }


_SIDE_BY_HEADING: Mapping[str, str] = {heading: side for side, heading in query.HEADINGS.items()}


def _headed(groups: Sequence[tuple[str, tuple[str, ...]]], label: categories.Labels) -> list[JSON]:
    return [
        {"heading": label(heading), "names": [label(name) for name in names]}
        for heading, names in groups
    ]


def choices(found: query.Choices) -> JSON:
    """What the filters can be set to, and the categories a row can be given."""
    return {
        "accounts": list(found.accounts),
        "account_groups": [
            {"name": group.name, "parts": list(group.parts)} for group in found.account_groups
        ],
        "categories": _headed(found.categories, found.label),
        "leaves": [
            {
                "heading": found.label(heading),
                "side": _SIDE_BY_HEADING.get(heading, "expenses"),
                "names": [found.label(name) for name in names],
            }
            for heading, names in found.leaves
        ],
        "groups": [found.label(group) for group in found.groups],
    }


def _pending(row: months.Pending, label: categories.Labels, kept: Mapping[int, str]) -> JSON:
    return {
        "id": row.id,
        "date": day(row.date),
        "account": row.account,
        "amount": number(row.amount),
        "currency": row.currency,
        "counterparty": row.counterparty,
        "description": row.description,
        "category": label(row.category) or None,
        "side": row.side or None,
        # Whether a category can be given here: it has none yet, or one a rule or a choice gave.
        "choosable": row.waiting or row.changeable,
        "statement": row.statement,
        "original": None if row.statement is None else kept.get(row.statement),
    }


def suggestion(offered: suggestions.Suggestion, label: categories.Labels) -> JSON:
    """A rule offered for a row whose category was changed by hand (plan decision 56): the
    row it was offered for (`id`, what accepting it names), the merchant's words, the pattern
    written, the money it is for (`in`, `out`), the category and the rules file it goes
    first in."""
    return {
        "id": offered.row,
        "merchant": offered.merchant,
        "match": offered.match,
        "direction": offered.direction,
        "category": label(offered.category),
        "file": offered.file.name,
    }


def _file_ready(
    file_id: int,
    by_id: Mapping[int, staging.FileReadiness],
    uncat: Mapping[int, int],
) -> bool:
    seen: set[int] = set()
    stack = [file_id]
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        if uncat.get(current, 0):
            return False
        info = by_id.get(current)
        if info is None:
            continue
        if info.reasons:
            return False
        stack.extend(info.requires)
    return True


def draft(staged: months.Draft, label: categories.Labels, kept: Mapping[int, str]) -> JSON:
    """What is staged for one person: its statements, every row with the category it has,
    the waiting rows by counterparty (`groups`), what they add up to, and what stands in the
    way of committing them (`gaps`, `waiting`). `kept` is statement id -> the address its file
    is downloaded from, for the files kept."""
    by_id = {item.file_id: item for item in staged.readiness}
    uncat = Counter(row.statement for row in staged.uncategorized if row.statement is not None)
    files: list[JSON] = []
    for file in staged.files:
        info = by_id.get(file.id)
        files.append(
            {
                "id": file.id,
                "label": file.label,
                "filename": file.filename,
                "first": day(file.first),
                "last": day(file.last),
                "checked": file.checked,
                "transactions": file.transactions,
                "original": kept.get(file.id),
                "ready": _file_ready(file.id, by_id, uncat),
                "reasons": list(info.reasons) if info is not None else [],
                "requires": list(info.requires) if info is not None else [],
                "uncategorized": uncat.get(file.id, 0),
            }
        )
    return {
        "files": files,
        "rows": [_pending(row, label, kept) for row in staged.rows],
        "groups": [
            {"name": group.name, "incoming": group.incoming, "ids": [r.id for r in group.rows]}
            for group in staged.groups
        ],
        "totals": [
            {
                "side": line.side or None,
                "category": label(line.category) or None,
                "currency": line.currency,
                "count": line.count,
                "total": number(line.total),
            }
            for line in staged.totals
        ],
        # What stands in the way of committing: only another statement settles a gap, and a
        # category the rows that wait for one.
        "gaps": list(staged.gaps),
        "waiting": len(staged.uncategorized),
    }


def imported(done: importing.Read) -> JSON:
    """What became of each file of an import, and what the import found on the way."""
    staged = done.staged
    return {
        "files": [
            {
                "name": file.name,
                "label": file.label,
                "problem": file.problem or None,
                "staged": file.staged,
                "nothing_new": file.nothing_new,
            }
            for file in done.files
        ],
        "certificates": [
            {
                "account": certificate.account,
                "filename": certificate.filename,
                "balance": number(certificate.stated.balance),
                "currency": certificate.stated.currency,
                "as_of": day(certificate.stated.as_of),
                "adds_up": certificate.adds_up,
            }
            for certificate in done.certificates
        ],
        "unreconciled": list(done.month.unreconciled),
        "already": staged.already if staged else 0,
        "differences": list(staged.differences) if staged else [],
        "later": staged.later if staged else 0,
    }


def _totals(totals: savings.Totals | None) -> JSON | None:
    if totals is None:
        return None
    return {
        "income": number(totals.income),
        "spent": number(totals.spent),
        "saved": number(totals.saved),
        "rate": _percent(totals.rate),
        "from_work": _percent(totals.from_work),
        "work": number(totals.work),
        "rate_salary": _percent(totals.rate_salary),
    }


def _period_bounds(
    period: savings.Period, range_first: date | None, range_last: date | None
) -> tuple[date, date]:
    """Clamp a period's calendar bounds to the active range so partial boundary periods
    carry the exact dates counted inside them."""
    first = period.first if range_first is None else max(period.first, range_first)
    last = period.last if range_last is None else min(period.last, range_last)
    return first, last


def cashflow_report(shown: report.Report, label: categories.Labels) -> JSON:
    """The cash flow of a range: what was saved, where the money went and where it came from,
    period by period and in all, converted into one currency."""
    spent, earned, kept = shown.spending, shown.income, shown.savings
    # The same periods, by name: one of them may leave out those it has nothing for.
    spent_in = {period.name: period.parts for period in spent.periods}
    earned_in = {period.name: period.groups for period in earned.periods}
    periods = []
    for period in kept.periods:
        period_first, period_last = _period_bounds(period, kept.first, kept.last)
        periods.append(
            {
                "name": period.name,
                "first": day(period_first),
                "last": day(period_last),
                **(_totals(period.totals) or {}),
                "rate_12": _percent(period.rate),
                "rate_salary_12": _percent(period.rate_salary),
                "spent_by": {
                    label(name): number(value)
                    for name, value in spent_in.get(period.name, {}).items()
                },
                "earned_by": {
                    name: number(value) for name, value in earned_in.get(period.name, {}).items()
                },
            }
        )
    return {
        "currency": spent.currency,
        "totals": _totals(kept.totals),
        "year_before": _totals(kept.year_before),
        "periods": periods,
        "parts": [label(name) for name in spent.parts],
        "months": spent.months,
        "paid_back": number(spent.paid_back),
        "categories": [
            {
                "name": label(category.name),
                "count": category.count,
                "spent": number(category.spent),
                "share": _percent(category.share),
                "monthly": number(category.monthly),
                "usual": number(category.usual),
                "year_before": number(category.year_before),
                "leaves": [
                    {"name": label(leaf.name), "count": leaf.count, "spent": number(leaf.spent)}
                    for leaf in category.leaves
                ],
            }
            for category in spent.categories
        ],
        "merchants": [
            {
                "name": merchant.name,
                "category": label(merchant.category),
                "count": merchant.count,
                "spent": number(merchant.spent),
                "first": day(merchant.first),
                "last": day(merchant.last),
            }
            for merchant in spent.merchants
        ],
        "other_merchants": {"count": spent.other_merchants, "spent": number(spent.other_spent)},
        "sources": [
            {
                "group": s.group,
                "name": label(s.leaf),
                "count": s.count,
                "total": number(s.total),
                "monthly": number(s.monthly),
                "usual": number(s.usual),
                "year_before": number(s.year_before),
            }
            for s in earned.sources
        ],
        "through": day(kept.through),
        "paid_by": _paid_by(shown.paid_by, label),
    }


def _compare_cells(years: Mapping[int, compare.Cell]) -> dict[str, JSON]:
    return {
        str(year): {"amount": number(cell.amount), "count": cell.count}
        for year, cell in years.items()
    }


def cashflow_compare(shown: compare.Compare, label: categories.Labels) -> JSON:
    """Multi-year cash flow comparison: headline totals, monthly/cumulative pace, income
    sources, and spending categories (with subcategories), with localized category labels."""
    return {
        "currency": shown.currency,
        "align": shown.align,
        "default_align": shown.default_align,
        "through": day(shown.through),
        "cutoff": None
        if shown.cutoff is None
        else {"month": shown.cutoff[0], "day": shown.cutoff[1]},
        "years": [
            {
                "year": item.year,
                "first": day(item.first),
                "last": day(item.last),
                "months": item.months,
                "partial": item.partial,
                "totals": _totals(item.totals),
                "paid_back": number(item.paid_back),
                "income_groups": {
                    group: number(amount) for group, amount in item.income_groups.items()
                },
                "monthly": [
                    {
                        "month": pt.month,
                        "income": number(pt.income),
                        "spent": number(pt.spent),
                        "saved": number(pt.saved),
                        "cum_income": number(pt.cum_income),
                        "cum_spent": number(pt.cum_spent),
                        "cum_saved": number(pt.cum_saved),
                    }
                    for pt in item.monthly
                ],
            }
            for item in shown.years
        ],
        "income_sources": [
            {
                "group": src.group,
                "key": src.leaf,
                "name": label(src.leaf),
                "years": _compare_cells(src.years),
            }
            for src in shown.income_sources
        ],
        "spending_categories": [
            {
                "key": cat.top,
                "name": label(cat.top),
                "years": _compare_cells(cat.years),
                "leaves": [
                    {
                        "key": leaf.leaf,
                        "name": label(leaf.leaf),
                        "years": _compare_cells(leaf.years),
                    }
                    for leaf in cat.leaves
                ],
            }
            for cat in shown.spending_categories
        ],
    }


def _paid_by(shown: paidby.PaidBy | None, label: categories.Labels) -> JSON | None:
    """Who paid what the household spent: each person, before and after settling up, each
    category split between them, and the net of what they paid each other."""
    if shown is None:
        return None
    shares = whole_percents([payer.share for payer in shown.people])
    settled = whole_percents([payer.settled_share for payer in shown.people])
    return {
        "spent": number(shown.spent),
        "people": [
            {
                "name": payer.name,
                "spent": number(payer.spent),
                "share": share,
                "settled": number(payer.settled),
                "settled_share": settled_share,
            }
            for payer, share, settled_share in zip(shown.people, shares, settled, strict=True)
        ],
        "categories": [
            {
                "name": label(split.name),
                "spent": number(split.spent),
                "by": {name: number(amount) for name, amount in split.by.items()},
            }
            for split in shown.categories
        ],
        "moves": [
            {"sender": move.sender, "receiver": move.receiver, "amount": number(move.amount)}
            for move in shown.moves
        ],
    }


def _paid(paid: payouts.Paid) -> JSON:
    return {
        "dividends": number(paid.dividends),
        "interest": number(paid.interest),
        "tax": number(paid.tax),
    }


def payouts_report(shown: payouts.Payouts) -> JSON:
    """What investments paid over a range, in one currency: in all and against the same
    months a year before, month by month, and holding by holding; and over the twelve months
    up to the last day committed, whatever the range. Tax withheld is negative."""
    return {
        "currency": shown.currency,
        "first": day(shown.first),
        "last": day(shown.last),
        "through": day(shown.through),
        "totals": {**_paid(shown.totals), "net": number(shown.totals.net)},
        "year_before": None
        if shown.year_before is None
        else {**_paid(shown.year_before), "net": number(shown.year_before.net)},
        "trailing": {**_paid(shown.trailing), "net": number(shown.trailing.net)},
        "months": [{"month": month.name, **_paid(month.paid)} for month in shown.months],
        "holdings": [
            {
                "key": holding.key,
                "name": holding.name,
                "symbol": holding.symbol,
                "type": holding.type,
                "maturity": day(holding.maturity),
                "account": holding.account,
                "owner": holding.owner,
                **_paid(holding.paid),
                "count": holding.count,
                "last": day(holding.last),
            }
            for holding in shown.holdings
        ],
    }


def month_end(end: networth.MonthEnd) -> JSON:
    """Net worth at a month's end, by currency: its total, how it moved since the month
    before (`networth.by_month`) and what came into view besides, and what of it is liquid and
    what frozen."""
    return {
        "month": f"{end.month:%Y-%m}",
        "day": day(end.day),
        "partial": end.partial,
        "values": {
            currency: {
                "total": number(figure.total),
                "change": number(figure.change),
                "percent": number(figure.percent),
                "liquid": number(figure.liquid),
                "frozen": number(figure.frozen),
                "arrived": number(figure.arrived),
            }
            for currency, figure in end.values.items()
        },
    }


def recurring_payment(shown: recurring.Payment) -> JSON:
    found = shown.found
    return {
        "id": found.id,
        "name": found.name,
        "owner": found.owner,
        "account": found.account,
        "category": shown.category,
        "every": found.every,
        "amount": number(-found.latest.amount),
        "currency": found.latest.currency,
        "previous": number(None if found.previous is None else -found.previous),
        "count": len(found.rows),
        "first": day(found.first),
        "last": day(found.last),
        "next": day(found.next),
        "monthly": number(shown.monthly),
        "converted": number(shown.converted),
        "alone": shown.alone,
    }


def recurring_payments(shown: recurring.Recurring) -> JSON:
    """The recurring payments, as amounts paid (positive), and what the active ones cost a
    month."""
    return {
        "currency": shown.currency,
        "through": day(shown.through),
        "monthly": number(shown.monthly),
        "active": [recurring_payment(each) for each in shown.active],
        "ended": [recurring_payment(each) for each in shown.ended],
        "dismissed": [
            {
                "id": each.id,
                "name": each.name,
                "owner": each.owner,
                "account": each.account,
                "every": each.every,
                "dismissed_at": each.dismissed_at[:10],
            }
            for each in shown.dismissed
        ],
        "errors": [sentence(exc) for exc in shown.errors],
    }


def _context_period(period: PeriodSummary | None) -> JSON | None:
    if period is None:
        return None
    return {
        "first": day(period.first),
        "last": day(period.last),
        "total": number(period.total),
        "count": period.count,
        "monthly": number(period.monthly),
        "usual": number(period.usual),
        "year_before": number(period.year_before),
    }


def transactions_context(
    shown: Context,
    balance: Decimal | None,
    label: categories.Labels,
    kept: Mapping[int, str] | None = None,
) -> JSON:
    """`shown` as `/api/transactions/context` sends it; `balance` is an account's, now."""
    originals = kept or {}
    return {
        "kind": shown.kind,
        "key": shown.name if shown.kind == "category" else None,
        "name": label(shown.name) if shown.kind == "category" else shown.name,
        "currency": shown.currency,
        "earned": shown.earned,
        "net": shown.net,
        "dual_side": shown.dual_side,
        "range_first": day(shown.range_first),
        "range_last": day(shown.range_last),
        "period": _context_period(shown.period),
        "leaves": None
        if shown.leaves is None
        else [
            {
                "key": leaf.name,
                "name": label(leaf.name),
                "count": leaf.count,
                "amount": number(leaf.amount),
            }
            for leaf in shown.leaves
        ],
        "months": [
            {"month": _month(month.first), "amount": number(month.amount)} for month in shown.months
        ],
        "usual": number(shown.usual),
        "this_month": number(shown.this_month),
        "through": day(shown.through),
        "partial": shown.partial,
        "merchants": None
        if shown.merchants is None
        else [
            {"name": merchant.name, "amount": number(merchant.amount), "count": merchant.count}
            for merchant in shown.merchants
        ],
        "balance": number(balance),
        "transactions": None
        if shown.transactions is None
        else [
            transaction(row, None, label, None if row.file is None else originals.get(row.file))
            for row in shown.transactions
        ],
        "total_transactions": shown.total_transactions,
    }


def needs_a_look(
    currency: str,
    unmatched: str,
    unsorted: Sequence[attention.Uncategorised],
    changed: attention.Changes | None,
    label: categories.Labels,
) -> JSON:
    """The rows still in the category `unmatched` (null: there is none), per person, and the
    recurring payments that went up or are new, what changed in `currency` (as paid,
    positive; null when a rate is missing); `recurring` is null when they were not asked for."""
    return {
        "currency": currency,
        "unmatched": label(unmatched) or None,
        "uncategorised": [{"owner": each.owner, "count": each.count} for each in unsorted],
        "recurring": None
        if changed is None
        else [
            {
                "id": each.found.id,
                "name": each.found.name,
                "account": each.found.account,
                "owner": each.found.owner,
                "every": each.found.every,
                "kind": each.kind,
                "change": number(each.change),
                "since": day(each.since),
                "alone": each.alone,
            }
            for each in changed.changes
        ],
    }


def known_merchants(shown: Merchants) -> JSON:
    """`shown` as `/api/transactions/merchants` sends it."""
    return {
        "currency": shown.currency,
        "since": day(shown.since),
        "through": day(shown.through),
        "merchants": [
            {
                "name": merchant.name,
                "spent": number(merchant.spent),
                "count": merchant.count,
                "last": day(merchant.last),
            }
            for merchant in shown.merchants
        ],
        "others": list(shown.others),
    }


def listed_rule(rule: settings.ListedRule, label: categories.Labels) -> JSON:
    """One rule of the settings page: what it gives, in which file, how many committed rows
    it would match on its own (null when its pattern is none, or `counted` is false: time ran
    out before it was counted), what a change of it sends back
    (`version`) and why it cannot be changed here (`fixed`, null when it can)."""
    return {
        "file": rule.file.key,
        "owner": rule.file.owner,
        "position": rule.position,
        "match": rule.match,
        "category": label(rule.category),
        "direction": rule.direction,
        "account": rule.account,
        "kind": None if rule.kind is None else rule.kind.value,
        "matches": rule.matches,
        "version": rule.version,
        "fixed": rule.fixed or None,
        "counted": rule.counted,
    }


def listed_category(category: settings.ListedCategory) -> JSON:
    """One category of the settings page, and how many committed rows carry it."""
    return {
        "name": category.name,
        "side": category.side,
        "parent": category.parent,
        "built_in": category.built_in,
        "rows": category.rows,
    }


def listed_person(person: settings.ListedPerson) -> JSON:
    """One person on the settings page: their name, counterparty patterns, and owned accounts."""
    return {
        "name": person.name,
        "patterns": list(person.patterns),
        "committed": person.committed,
        "staged": person.staged,
        "configured": person.configured,
        "accounts": [
            {
                "name": acct.name,
                "source": acct.source,
                "label": acct.label or None,
                "parts": list(acct.parts),
                "closed": day(acct.closed),
            }
            for acct in person.accounts
        ],
    }


def listed_logo(instrument: settings.ListedLogo) -> JSON:
    """One holding instrument on the logos settings subpage."""
    return {
        "symbol": instrument.symbol,
        "name": instrument.name,
        "asset": instrument.asset,
        "currencies": list(instrument.currencies),
    }


def account_label(account_id: str, label: str) -> JSON:
    """One `account_labels` mapping from `scrooge.yaml`."""
    return {"account_id": account_id, "label": label}


def frozen_account(entry: networth.FrozenAccount) -> JSON:
    """One `frozen` entry from `scrooge.yaml`."""
    return {"account": entry.account, "owner": entry.owner}


def booked_account(acct: settings.BookedAccount) -> JSON:
    """One exact booked account row in the database, for the `frozen` settings picker."""
    return {
        "owner": acct.owner,
        "name": acct.name,
        "kind": acct.kind,
        "currency": acct.currency,
        "source": acct.source,
        "label": acct.label or None,
        "closed": day(acct.closed),
        "always_frozen": acct.always_frozen,
    }


def known_account_id(item: settings.KnownAccountId) -> JSON:
    """One statement account number/IBAN observed in the database."""
    return {
        "account_id": item.account_id,
        "owner": item.owner,
        "source": item.source,
        "label": item.label,
    }


def instrument_entry(symbol: str, item: classification.Instrument) -> JSON:
    """One entry from `instruments.yaml`."""
    return {
        "symbol": symbol,
        "tab": item.tab or None,
        "ticker": item.ticker or None,
        "maturity": day(item.maturity),
        "price_symbol": item.price_symbol or None,
        "unpriced": item.unpriced,
    }


def known_instrument(item: settings.KnownInstrument) -> JSON:
    """One database instrument suggestion for the `instruments.yaml` settings page."""
    return {
        "symbol": item.symbol,
        "name": item.name,
        "kind": item.kind,
        "currencies": list(item.currencies),
        "price_symbol": item.price_symbol,
        "maturity": day(item.maturity),
    }


def _measured(measured: performance.Measured) -> JSON:
    return {
        "start": number(measured.start),
        "end": number(measured.end),
        "net_flows": number(measured.net_flows),
        "gain": number(measured.gain),
        "twr": number(measured.twr),
        "mwr": number(measured.mwr),
        "mwr_a_year": measured.a_year,
        "twr_since": day(measured.since),
    }


def baseline_spec(spec: benchmark.BaselineSpec) -> JSON:
    return {
        "key": spec.key,
        "kind": spec.kind,
        "symbols": list(spec.symbols),
    }


def _point(point: performance.Point) -> JSON:
    return {
        "day": point.day.isoformat(),
        "value": number(point.value),
        "invested": number(point.invested),
        "benchmarks": [number(value) for value in point.benchmarks],
        "twr": number(point.twr),
        "benchmark_returns": [number(value) for value in point.benchmark_returns],
    }


def performance_report(shown: performance.Performance) -> JSON:
    """What the investment accounts returned over a range, in one currency: in all and account
    by account, and day by day (week by week over a long range) what they were worth against
    the money put in, alongside cumulative time-weighted returns in percent. `twr` is in percent
    over the range, from `twr_since` when that is later than `first`; `mwr` in percent a year
    when `mwr_a_year`, over the range otherwise. `benchmarks` are what holding each returned in
    percent over the days `twr` counts; each day's `benchmarks` are their simulated worth lines
    and `benchmark_returns` their cumulative TWR % lines, in the same order (`scrooge.benchmark`).
    `missing_benchmarks` names those left out for want of stored closes or rates."""
    return {
        "currency": shown.currency,
        "range": shown.range,
        "first": day(shown.first),
        "last": day(shown.last),
        "history_first": day(shown.history_first),
        "history_last": day(shown.history_last),
        "totals": None if shown.totals is None else _measured(shown.totals),
        "series": [_point(point) for point in shown.points],
        "accounts": [
            {
                "owner": holder.owner,
                "name": holder.name,
                "accounts": list(holder.accounts),
                **_measured(holder.measured),
            }
            for holder in shown.holders
        ],
        "benchmarks": [
            {"symbol": each.symbol, "return": number(each.returned)} for each in shown.benchmarks
        ],
        "missing_benchmarks": list(shown.missing_benchmarks),
        "available_baselines": [baseline_spec(spec) for spec in shown.available_baselines],
    }


def _portfolio_slice(item: portfolio_performance.Slice) -> JSON:
    return {
        "key": item.key,
        "kind": item.kind,
        "name": item.name,
        "symbol": item.symbol,
        "asset": item.asset,
        "currency": item.currency,
        "owner": item.owner,
        "gain": number(item.gain),
        "twr": number(item.twr),
        "twr_since": day(item.twr_since),
        "values": [number(value) for value in item.values],
        "returns": [number(value) for value in item.returns],
        "contributions": [number(value) for value in item.contributions],
    }


def portfolio_performance_report(shown: portfolio_performance.PortfolioPerformance) -> JSON:
    """Portfolio cumulative gain and returns over a range, by account and by holding."""
    return {
        "currency": shown.currency,
        "range": shown.range,
        "first": day(shown.first),
        "base": day(shown.base),
        "last": day(shown.last),
        "through": day(shown.through),
        "history_first": day(shown.history_first),
        "history_last": day(shown.history_last),
        "accounts": [
            {
                "key": acct.key,
                "owner": acct.owner,
                "name": acct.name,
                "accounts": list(acct.accounts),
                "kind": acct.kind,
                "default_included": acct.default_included,
                "included": acct.included,
                "sub_accounts": [
                    {
                        "key": sub.key,
                        "name": sub.name,
                        "currency": sub.currency,
                        "included": sub.included,
                    }
                    for sub in acct.sub_accounts
                ],
            }
            for acct in shown.accounts
        ],
        "totals": None
        if shown.totals is None
        else {
            "start": number(shown.totals.start),
            "end": number(shown.totals.end),
            "net_flows": number(shown.totals.net_flows),
            "gain": number(shown.totals.gain),
            "twr": number(shown.totals.twr),
            "mwr": number(shown.totals.mwr),
            "mwr_a_year": shown.totals.a_year,
            "twr_since": day(shown.totals.since),
        },
        "values": [number(value) for value in shown.values],
        "returns": [number(value) for value in shown.returns],
        "series": [_point(point) for point in shown.series],
        "by_account": [_portfolio_slice(item) for item in shown.by_account],
        "by_holding": [_portfolio_slice(item) for item in shown.by_holding],
        "baselines": [
            {
                "key": item.key,
                "kind": item.kind,
                "return": number(item.returned),
                "gain": number(item.gain),
                "end": number(item.end),
                "values": [number(value) for value in item.values],
                "returns": [number(value) for value in item.returns],
            }
            for item in shown.baselines
        ],
        "missing_baselines": list(shown.missing_baselines),
        "available_baselines": [baseline_spec(spec) for spec in shown.available_baselines],
        "notes": list(shown.notes),
    }


def _cost(cost: costs.Cost) -> JSON:
    return {
        "commissions": number(cost.commissions),
        "tax": number(cost.tax),
        "interest": number(cost.interest),
        "total": number(cost.total),
    }


def debt_report(shown: debt.Debt) -> JSON:
    """Broker margin debt, leverage, gross debit interest, and effective APR over a range."""
    return {
        "currency": shown.currency,
        "range": shown.range,
        "first": day(shown.first),
        "last": day(shown.last),
        "active": shown.active,
        "current_debt": number(shown.current_debt),
        "gross_securities": number(shown.gross_securities),
        "net_broker_cash": number(shown.net_broker_cash),
        "net_broker_equity": number(shown.net_broker_equity),
        "ltv": _percent(shown.ltv),
        "leverage": number(shown.leverage),
        "interest_paid": number(shown.interest_paid),
        "interest_trailing_12m": number(shown.interest_trailing_12m),
        "apr": _percent(shown.apr),
        "apr_trailing": shown.apr_trailing,
        "daily": [
            {"day": point.day.isoformat(), "debt": number(point.debt)} for point in shown.daily
        ],
        "months": [
            {"month": item.month, "interest": number(item.interest)} for item in shown.months
        ],
        "accounts": [
            {
                "owner": row.owner,
                "account": row.account,
                "currency": row.currency,
                "current_debt_native": number(row.current_debt_native),
                "current_debt": number(row.current_debt),
                "interest_native": number(row.interest_native),
                "interest": number(row.interest),
                "apr": _percent(row.apr),
                "apr_trailing": row.apr_trailing,
            }
            for row in shown.accounts
        ],
    }


def costs_report(shown: costs.Costs) -> JSON:
    """What investing cost, year by year, every year together and account by account, in one
    currency: commissions and tax withheld above zero. `tax_share` is the tax in percent of
    what investments paid (`paid`); a year is `whole` unless it is counted so far."""
    return {
        "currency": shown.currency,
        "through": day(shown.through),
        "years": [
            {
                "year": year.year,
                **_cost(year.cost),
                "paid": number(year.paid),
                "tax_share": _percent(year.tax_share),
                "last": day(year.last),
                "whole": year.whole,
            }
            for year in shown.years
        ],
        "totals": {
            **_cost(shown.totals),
            "paid": number(shown.paid),
            "tax_share": _percent(shown.tax_share),
        },
        "accounts": [
            {
                "owner": each.owner,
                "account": each.account,
                "name": each.name,
                "broker": each.broker,
                **_cost(each.cost),
            }
            for each in shown.accounts
        ],
    }


def source_entry(source: Source | CertificateSource) -> JSON:
    """One supported statement or certificate source for `/api/sources` and `/api/import`."""
    return {
        "name": source.name,
        "label": source.label,
        "group": source.group,
        "formats": list(source.formats),
        "ocr": isinstance(source, CertificateSource),
        "note_key": source.note_key,
    }


def supported_sources(
    sources: Sequence[Source | CertificateSource], *, ocr_available: bool
) -> JSON:
    """Ordered catalog of supported statement sources alongside local OCR availability."""
    return {
        "sources": [source_entry(source) for source in sources],
        "ocr_available": ocr_available,
    }


def pensions_report(shown: pensions.Pensions) -> JSON:
    """The pension accounts, each with what it is worth on `day` and its change over each range
    the investments page's time picker offers, keyed as its `range` (`1m`, `6m`, `ytd`, `1y`,
    `all`, or a calendar year such as `2025`). Pillar 3a has its cash and its money paid in,
    and its returns as the performance view gives them; Pillar 2 the day of the figure it is
    carried at, and nothing paid in or returned (`null`): a certificate does not tell them
    apart. `start` is null when nothing was known of the account on `since`; `end` is its worth
    at the end of `until`, the range's last day."""
    return {
        "currency": shown.currency,
        "day": day(shown.day),
        "pensions": [
            {
                "owner": pension.owner,
                "account": pension.account,
                "pillar": pension.pillar,
                "value": number(pension.value),
                "cash": number(pension.cash),
                "stated": day(pension.stated),
                "typed": pension.typed,
                "changes": {
                    change.range: {
                        "since": change.since.isoformat(),
                        "until": change.until.isoformat(),
                        "start": number(change.start),
                        "end": number(change.end),
                        "paid_in": number(change.paid_in),
                        "twr": number(change.twr),
                        "mwr": number(change.mwr),
                        "mwr_a_year": change.mwr_a_year,
                        "twr_since": day(change.twr_since),
                    }
                    for change in pension.changes
                },
            }
            for pension in shown.pensions
        ],
    }
