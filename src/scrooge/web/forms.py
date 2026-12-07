"""Query strings into what the services take. Nothing here touches the database."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from scrooge import categories, compare, context, holding_detail, networth, performance, query
from scrooge.cashflow import Grouping
from scrooge.models import Kind
from scrooge.storage import money


@dataclass(frozen=True, slots=True)
class Parsed:
    wanted: query.Filter
    errors: tuple[str, ...]  # one sentence per field that could not be read; it is then unset


@dataclass(frozen=True, slots=True)
class CashFlowRange:
    first: date | None
    last: date | None
    owner: str | None
    grouping: Grouping
    errors: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AnalysisView:
    first: date | None
    last: date | None
    owner: str | None
    grouping: Grouping
    currency: str
    errors: tuple[str, ...]
    range: str | None = None  # one of PERIODS, used only when neither `from` nor `to` is given


@dataclass(frozen=True, slots=True)
class CompareView:
    owner: str | None
    currency: str
    align: str | None  # one of `compare.ALIGNS`; None lets the service choose the default
    errors: tuple[str, ...]


# The periods every page of the app is looked at over, by the same names (`range` in an
# address): the named presets shared across tabs (plus 4-digit calendar years via `is_range`),
# so that a period chosen on one page goes along to the next.
PERIODS = performance.RANGES
is_year = performance.is_year
is_range = performance.is_range


BREAKDOWNS = ("total", "asset", "owner", "liquidity")  # how the chart of net worth cuts its line
DEFAULT_BREAKDOWN = "asset"  # the parts by asset type unless asked otherwise


@dataclass(frozen=True, slots=True)
class NetWorthView:
    owner: str | None
    currency: str
    by: str  # one of BREAKDOWNS
    errors: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class HoldingsView:
    owner: str | None
    currency: str
    errors: tuple[str, ...]


RECAPS = ("month", "ytd")  # single month or year-to-date recap on /api/month


@dataclass(frozen=True, slots=True)
class MonthView:
    owner: str | None
    currency: str
    month: date | None  # its first day; None: the last one every account covers
    errors: tuple[str, ...]
    recap: str = "month"  # one of RECAPS

    @property
    def ytd(self) -> bool:
        return self.recap == "ytd"


_FALSY = frozenset({"0", "false", "no", "off"})


def _text(params: Mapping[str, str], name: str) -> str | None:
    return params.get(name, "").strip() or None


def _flag(params: Mapping[str, str], name: str) -> bool:
    """Whether a boolean query flag is enabled: absent, blank, or explicitly falsy (`0`,
    `false`, `no`, `off`) is False; any other non-empty value (`1`, `true`, …) is True."""
    value = _text(params, name)
    return value is not None and value.lower() not in _FALSY


def _day(params: Mapping[str, str], name: str, end: int, errors: list[str]) -> date | None:
    """The first (`end` 0) or last (`end` 1) day of what the field names."""
    value = _text(params, name)
    try:
        return None if value is None else query.span(value)[end]
    except ValueError:
        errors.append(f"'{value}' is not a day, a month or a year like 2025-05-17 or 2025-05.")
        return None


def cashflow_range(params: Mapping[str, str]) -> CashFlowRange:
    """`from`, `to`, `owner` and `by` (week, month, quarter or year; month when left out)."""
    errors: list[str] = []
    by = _text(params, "by")
    if by is not None and by not in set(Grouping):
        errors.append(f"'{by}' is not week, month, quarter or year.")
        by = None
    return CashFlowRange(
        first=_day(params, "from", 0, errors),
        last=_day(params, "to", 1, errors),
        owner=_text(params, "owner"),
        grouping=Grouping.MONTH if by is None else Grouping(by),
        errors=tuple(errors),
    )


def analysis_view(params: Mapping[str, str]) -> AnalysisView:
    """`from`, `to`, `owner` and `by` as for the cash flow, `currency` (euros when left out),
    and `range`, one of PERIODS or a calendar year, for when neither `from` nor `to` is given."""
    span = cashflow_range(params)
    errors = list(span.errors)
    currency = _currency(params, errors)
    period = _text(params, "range")
    if period is not None:
        period = period.lower()
        if not is_range(period):
            errors.append(f"'{period}' is not one of {', '.join(PERIODS)} or a year.")
            period = None
    return AnalysisView(
        span.first, span.last, span.owner, span.grouping, currency, tuple(errors), period
    )


def compare_view(params: Mapping[str, str]) -> CompareView:
    """`owner`, `currency` (euros when left out), and optional `align` (`ytd` or `full`)."""
    errors: list[str] = []
    currency = _currency(params, errors)
    raw_align = _text(params, "align")
    align: str | None = None
    if raw_align is not None:
        align = raw_align.lower()
        if align not in compare.ALIGNS:
            errors.append(f"'{align}' is not {' or '.join(compare.ALIGNS)}.")
            align = None
    return CompareView(_text(params, "owner"), currency, align, tuple(errors))


def _direction(params: Mapping[str, str], errors: list[str]) -> str:
    value = _text(params, "direction")
    if value is None:
        return ""
    direction = value.lower()
    if direction not in query.DIRECTIONS:
        errors.append(f"'{direction}' is not {' or '.join(query.DIRECTIONS)}.")
        return ""
    return direction


def transactions_filter(params: Mapping[str, str]) -> Parsed:
    """`from`, `to`, `booking`, `owner`, `account`, `accounts`, `category`, `kind`, `min`,
    `max`, `text`, `merchant`, `direction`, `exclude_transfers`.

    `from` and `to` are a day, a month or a year, as for `scrooge query`. `accounts` is a kind
    of account, as `query.ACCOUNTS` names them (`broker`). `kind` may name several kinds,
    separated by commas. `direction` is `in` or `out`. `exclude_transfers` is a boolean flag.
    An empty field is the same as a missing one.
    """
    errors: list[str] = []

    def text(name: str) -> str | None:
        return _text(params, name)

    def amount(name: str) -> Decimal | None:
        value = text(name)
        try:
            number = None if value is None else Decimal(value.replace(",", "").replace("'", ""))
        except InvalidOperation:
            number = Decimal("NaN")
        if number is not None and not (number.is_finite() and money.fits(number)):
            errors.append(f"'{value}' is not an amount like 1234.56.")
            return None
        return None if number is None else number.copy_abs()

    kinds: list[Kind] = []
    for name in filter(None, (part.strip() for part in (text("kind") or "").split(","))):
        if name in set(Kind):
            kinds.append(Kind(name))
        else:
            errors.append(f"'{name}' is not a kind of transaction.")
    group = text("accounts")
    if group is not None and group not in query.ACCOUNTS:
        names = list(query.ACCOUNTS)
        errors.append(f"'{group}' is not {', '.join(names[:-1])} or {names[-1]} accounts.")
        group = None
    wanted = query.Filter(
        first=_day(params, "from", 0, errors),
        last=_day(params, "to", 1, errors),
        booking=text("booking") is not None,
        owner=text("owner"),
        account=text("account"),
        category=text("category"),
        kind=kinds[0] if len(kinds) == 1 else None,
        kinds=tuple(kinds) if len(kinds) > 1 else (),
        at_least=amount("min"),
        at_most=amount("max"),
        text=text("text") or "",
        merchant=text("merchant"),
        account_kinds=query.ACCOUNTS[group] if group else (),
        direction=_direction(params, errors),
        exclude_transfers=_flag(params, "exclude_transfers"),
    )
    return Parsed(wanted, tuple(errors))


@dataclass(frozen=True, slots=True)
class ContextView:
    owner: str | None
    currency: str
    kind: str  # one of `context.KINDS`; "" when it cannot be read
    name: str
    errors: tuple[str, ...]
    side: str | None = None  # optional `expenses` or `income` for dual-side categories
    first: date | None = None
    last: date | None = None
    sort: str = context.DEFAULT_SORT


def context_view(params: Mapping[str, str]) -> ContextView:
    """`owner`, `currency` (euros when left out), optional `side` (`expenses` or `income`),
    optional `from`/`to` range bounds, optional `sort` (`latest` or `largest`), and exactly one
    of `category`, `merchant` and `account`, which says what the context is of."""
    errors: list[str] = []
    currency = _currency(params, errors)
    given = [(kind, name) for kind in context.KINDS if (name := _text(params, kind))]
    if len(given) != 1:
        errors.append("Ask for exactly one of category, merchant and account.")
    kind, name = given[0] if len(given) == 1 else ("", "")
    side = _text(params, "side")
    if side is not None:
        side = side.lower()
        if side not in categories.SIDES:
            errors.append(f"'{side}' is not {' or '.join(categories.SIDES)}.")
            side = None
    first = _day(params, "from", 0, errors)
    last = _day(params, "to", 1, errors)
    if first is not None and last is not None and first > last:
        errors.append("'from' must not be after 'to'.")
        first, last = None, None
    sort = context.DEFAULT_SORT
    sort_raw = _text(params, "sort")
    if sort_raw is not None:
        sort = sort_raw.lower()
        if sort not in context.SORTS:
            errors.append(f"'{sort}' is not {' or '.join(context.SORTS)}.")
            sort = context.DEFAULT_SORT
    return ContextView(
        _text(params, "owner"), currency, kind, name, tuple(errors), side, first, last, sort
    )


def _currency(params: Mapping[str, str], errors: list[str]) -> str:
    """The currency figures are shown in: euros when left out or unreadable."""
    currency = (_text(params, "currency") or networth.DEFAULT_CURRENCY).upper()
    if currency not in networth.CURRENCIES:
        errors.append(f"'{currency}' is not one of {', '.join(networth.CURRENCIES)}.")
        return networth.DEFAULT_CURRENCY
    return currency


def holdings_view(params: Mapping[str, str]) -> HoldingsView:
    """`owner` and `currency` (euros when left out)."""
    errors: list[str] = []
    currency = _currency(params, errors)
    return HoldingsView(_text(params, "owner"), currency, tuple(errors))


@dataclass(frozen=True, slots=True)
class HoldingDetailView:
    owner: str | None
    currency: str
    symbol: str
    instrument_currency: str | None
    asset: str | None
    limit: int
    errors: tuple[str, ...]


def holding_detail_view(params: Mapping[str, str]) -> HoldingDetailView:
    """`owner`, `currency`, `symbol`, optional `instrument_currency`, `asset`, and `limit`."""
    errors: list[str] = []
    currency = _currency(params, errors)
    symbol = _text(params, "symbol") or ""
    if not symbol:
        errors.append("Ask for a holding symbol.")
    instrument_currency = _text(params, "instrument_currency")
    if instrument_currency is not None:
        instrument_currency = instrument_currency.upper()
        if (
            len(instrument_currency) != 3
            or not instrument_currency.isascii()
            or not instrument_currency.isalpha()
        ):
            errors.append(f"'{instrument_currency}' is not a three-letter currency code.")
            instrument_currency = None
    asset = _text(params, "asset")
    if asset is not None and asset not in networth.ASSETS:
        errors.append(f"'{asset}' is not a kind of asset.")
        asset = None
    limit_text = _text(params, "limit")
    limit = holding_detail.DEFAULT_LIMIT
    if limit_text is not None:
        if limit_text.isdecimal() and len(limit_text) <= 6 and int(limit_text) >= 1:
            limit = min(int(limit_text), holding_detail.MAX_LIMIT)
        else:
            errors.append(f"'{limit_text}' is not a positive count.")
    return HoldingDetailView(
        _text(params, "owner"),
        currency,
        symbol,
        instrument_currency,
        asset,
        limit,
        tuple(errors),
    )


def networth_view(params: Mapping[str, str]) -> NetWorthView:
    """`owner`, `currency` (euros when left out) and `by`: one of `BREAKDOWNS`,
    asset when left out or unreadable."""
    errors: list[str] = []
    currency = _currency(params, errors)
    by = _text(params, "by") or DEFAULT_BREAKDOWN
    if by not in BREAKDOWNS:
        errors.append(f"'{by}' is not {', '.join(BREAKDOWNS[:-1])} or {BREAKDOWNS[-1]}.")
        by = DEFAULT_BREAKDOWN
    return NetWorthView(_text(params, "owner"), currency, by, tuple(errors))


def month_view(params: Mapping[str, str]) -> MonthView:
    """`owner`, `currency` (euros when left out), `month` (`2026-10`; the last complete
    one when left out; an unreadable one is an error), and `recap` (`month` or `ytd`)."""
    errors: list[str] = []
    currency = _currency(params, errors)
    asked = _text(params, "month")
    month = None
    if asked:
        try:
            month = date.fromisoformat(f"{asked}-01")
        except ValueError:
            errors.append(f"'{asked}' is not a month written as 2026-10.")
    kind = (_text(params, "recap") or RECAPS[0]).lower()
    if kind not in RECAPS:
        errors.append(f"'{kind}' is not {' or '.join(RECAPS)}.")
        kind = RECAPS[0]
    return MonthView(_text(params, "owner"), currency, month, tuple(errors), kind)


def _compare_list(params: Mapping[str, str]) -> tuple[str, ...]:
    raw = _text(params, "compare")
    if raw is None:
        return ()
    return tuple(
        dict.fromkeys(part.strip() for part in raw.replace(",", "|").split("|") if part.strip())
    )


@dataclass(frozen=True, slots=True)
class PerformanceView:
    owner: str | None
    currency: str
    range: str  # one of `performance.RANGES`
    errors: tuple[str, ...]
    compare: tuple[str, ...] = ()


def performance_view(params: Mapping[str, str]) -> PerformanceView:
    """`owner`, `currency` (euros when left out), `range`, and optional `compare`."""
    errors: list[str] = []
    currency = _currency(params, errors)
    asked = (_text(params, "range") or performance.DEFAULT_RANGE).lower()
    if not is_range(asked):
        errors.append(f"'{asked}' is not one of {', '.join(performance.RANGES)} or a year.")
        asked = performance.DEFAULT_RANGE
    return PerformanceView(
        _text(params, "owner"), currency, asked, tuple(errors), _compare_list(params)
    )


@dataclass(frozen=True, slots=True)
class PortfolioPerformanceView:
    owner: str | None
    currency: str
    range: str
    selected: tuple[str, ...] | None
    errors: tuple[str, ...]
    compare: tuple[str, ...] = ()


def portfolio_performance_view(params: Mapping[str, str]) -> PortfolioPerformanceView:
    """`owner`, `currency`, `range`, optional `accounts`, and optional `compare`."""
    base = performance_view(params)
    raw = _text(params, "accounts")
    selected: tuple[str, ...] | None
    if raw is None:
        selected = None
    elif raw == "none":
        selected = ()
    elif raw == "*":
        selected = ("*",)
    else:
        parts = tuple(part.strip() for part in raw.split("|") if part.strip())
        selected = parts or None
    return PortfolioPerformanceView(
        base.owner, base.currency, base.range, selected, base.errors, base.compare
    )
